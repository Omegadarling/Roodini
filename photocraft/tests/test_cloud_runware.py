# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Runware with recorded replies only: no account, no network, no paid request.

The real cloud_http.Client runs against a fake HTTPS opener (``Wire``) that records every request and answers from
the test, so the request bodies, the HTTP errors, the polling and the time-outs are the code's own."""

from __future__ import annotations

import base64
import io
import json
import logging
import math
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import uuid
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "tests"), str(ROOT.parent / "gimp-roodini")]

import key_ring  # noqa: E402, F401  (no test asks for real keys)
from roodini_photocraft import (  # noqa: E402
    cloud_catalog,
    cloud_http,
    cloud_images,
    cloud_jobs,
    cloud_menu,
    cloud_route,
    cloud_runware,
    generate,
    outcome,
)
from roodini_photocraft import cloud_models as cm  # noqa: E402
from roodini_photocraft.bridge import PCImage, PCLayer, PhotoCraftBridge  # noqa: E402
from roodini_photocraft.cloud_settings import PROVIDERS, SENDS, CloudSettings  # noqa: E402
from roodini_photocraft.service import AUTO_EDIT, AUTO_REMOVAL, JobState, Service  # noqa: E402

from roodini.backend import GenerationCancelled  # noqa: E402
from roodini.geometry import Rect  # noqa: E402

KEY = "rw-unit-only-0123456789"
URL = "https://api.runware.ai/v1"


def png(color, size):
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    return out.getvalue()


def b64(color, size):
    return base64.b64encode(png(color, size)).decode("ascii")


def decoded(uri):
    prefix, _, data = uri.partition(",")
    assert prefix == "data:image/png;base64", prefix
    image = Image.open(io.BytesIO(base64.b64decode(data, validate=True)))
    image.load()
    return image


class Wire:
    """A fake HTTPS opener. ``answer(method, url, body)`` returns (status, reply); a status other than 200 is raised
    as urllib's HTTPError with the reply as its body, as a real server's error would be."""

    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def open(self, request, timeout=None):
        body = json.loads(request.data) if request.data else None
        self.calls.append(SimpleNamespace(method=request.get_method(), url=request.full_url,
                                          headers=dict(request.header_items()), body=body, raw=request.data))
        status, reply = self.answer(request.get_method(), request.full_url, body)
        if isinstance(reply, Exception):
            raise reply
        data = reply if isinstance(reply, bytes) else json.dumps(reply).encode("utf-8")
        if status != 200:
            raise urllib.error.HTTPError(request.full_url, status, "error", {}, io.BytesIO(data))
        return io.BytesIO(data)


def finished(body, color="#4182c8"):
    """Runware's reply to one imageInference task: a PNG of the size it was asked for (or of the input picture)."""
    task = body[0]
    if "width" in task:
        size = task["width"], task["height"]
    else:
        size = decoded(task["inputs"]["image"]).size
    return {"data": [{"taskType": task["taskType"], "taskUUID": task["taskUUID"], "imageBase64Data": b64(color, size),
                      "seed": 7, "cost": 0.0042}]}


class Base(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.answer = lambda method, url, body: (200, finished(body))
        self.wire = Wire(lambda *args: self.answer(*args))
        self.stack.enter_context(patch.object(cloud_http.urllib.request, "build_opener", lambda *_a: self.wire))
        self.stack.enter_context(patch.object(cloud_runware, "POLL_SECONDS", 0.01))
        self.cancel = False

    def check(self):
        if self.cancel:
            raise GenerationCancelled("cancel")

    def client(self, timeout=30):
        return cloud_http.Client("runware", self.check, timeout=timeout)

    def picture(self, size=(1000, 750)):
        image = Image.new("RGBA", size, "#b4b49c")
        ImageDraw.Draw(image).ellipse((300, 200, 700, 550), fill="#c41825")
        mask = Image.new("L", size)
        mask.paste(255, (280, 180, 720, 570))
        return image, mask

    def render(self, task, size=(1000, 750), client=None, model=None, image=None, mask=None):
        client = client or self.client()
        if task != "generate" and image is None:
            image, mask = self.picture(size)
        return cloud_images.render("runware", KEY, task, "a glass bowl", size, image, mask, client, model=model), client

    def task(self, index=0):
        call = self.wire.calls[index]
        self.assertEqual((call.method, call.url), ("POST", URL))
        self.assertEqual(call.headers["Authorization"], "Bearer " + KEY)
        self.assertEqual(call.headers["Content-type"], "application/json")
        self.assertIsInstance(call.body, list)
        self.assertEqual(len(call.body), 1)
        task = call.body[0]
        self.assertEqual(str(uuid.UUID(task["taskUUID"], version=4)), task["taskUUID"])
        return task


class RequestBodies(Base):
    def test_generate(self):
        result, client = self.render("generate", size=(1024, 768))
        task = self.task()
        uid = task.pop("taskUUID")
        self.assertEqual(task, {"taskType": "imageInference", "model": "runware:101@1",
                                "positivePrompt": "a glass bowl", "width": 1152, "height": 896, "numberResults": 1,
                                "includeCost": True, "outputType": "base64Data", "outputFormat": "PNG"})
        self.assertTrue(uid)
        self.assertEqual(result.size, (1024, 768))
        self.assertEqual(client.cost, (0.0042, None))
        self.assertEqual(client.notes, ["Runware works in steps of 64 pixels, so it drew 1152 × 896; Roodini fitted "
                                        "the result to 1024 × 768."])

    def test_generate_sizes_are_multiples_of_64_within_limits(self):
        for size in ((1024, 1024), (1920, 1080), (300, 900), (4000, 3000), (64, 64), (1536, 512)):
            w, h = cloud_runware.frame(size)
            self.assertEqual((w % 64, h % 64), (0, 0), size)
            self.assertTrue(min(w, h) >= 128 and max(w, h) <= 2048, size)
            self.assertLess(abs(math.log(w * size[1] / (h * size[0]))), 0.06, size)

    def test_a_catalog_model_is_sent_as_chosen(self):
        self.render("generate", size=(1024, 1024), model="bfl:flux@3-image-klein")
        self.assertEqual(self.task()["model"], "bfl:flux@3-image-klein")
        self.assertEqual(self.wire.calls[0].body[0]["width"], 1024)

    def test_edit_sends_the_picture_inline_and_white_marks_the_change(self):
        result, client = self.render("edit")
        task = self.task()
        self.assertEqual(set(task), {"taskType", "taskUUID", "model", "positivePrompt", "width", "height", "strength",
                                     "inputs", "includeCost", "outputType", "outputFormat"})
        # 1.0, not the docs' 0.8: at 0.8 the live check drew only a faint ghost of what was asked inside the mask.
        self.assertEqual((task["model"], task["strength"], task["outputType"]), ("runware:102@1", 1.0, "base64Data"))
        self.assertEqual((task["width"] % 64, task["height"] % 64), (0, 0))
        self.assertEqual(set(task["inputs"]), {"seedImage", "maskImage"})
        seed, mask = decoded(task["inputs"]["seedImage"]), decoded(task["inputs"]["maskImage"])
        self.assertEqual(seed.size, (task["width"], task["height"]))
        self.assertEqual(mask.size, seed.size)
        # Mask polarity: white is what changes, black what is kept.
        w, h = mask.size
        self.assertEqual(mask.convert("L").getpixel((w // 2, h // 2)), 255)
        self.assertEqual(mask.convert("L").getpixel((5, 5)), 0)
        self.assertEqual(seed.mode, "RGB")
        self.assertNotIn("exif", seed.info)
        self.assertEqual(result.size, (1000, 750))
        self.assertEqual(client.cost, (0.0042, None))

    def test_the_flat_shape_is_one_switch_away(self):
        with patch.object(cloud_runware, "NESTED_INPUTS", False):
            self.render("edit")
        task = self.task()
        self.assertNotIn("inputs", task)
        self.assertEqual(decoded(task["maskImage"]).size, decoded(task["seedImage"]).size)

    def test_remove_uses_flux_erase_with_no_prompt_and_no_size(self):
        result, _ = self.render("remove")
        task = self.task()
        task.pop("taskUUID")
        image, mask = task["inputs"].pop("image"), task["inputs"].pop("mask")
        self.assertEqual(task, {"taskType": "imageInference", "model": "bfl:flux@erase", "inputs": {},
                                "settings": {"dilatePixels": 10}, "outputFormat": "PNG", "includeCost": True,
                                "outputType": "base64Data"})
        mask = decoded(mask).convert("L")
        self.assertEqual(decoded(image).size, mask.size)
        self.assertEqual(mask.getpixel((mask.width // 2, mask.height // 2)), 255)
        self.assertEqual(mask.getpixel((0, 0)), 0)
        self.assertEqual(result.size, (1000, 750))

    def test_inputs_over_20_mib_are_refused_before_sending(self):
        with patch.object(cloud_runware, "MAX_INPUT", 100), self.assertRaises(ValueError):
            self.render("edit")
        self.assertEqual(self.wire.calls, [])

    def test_base64_in_png_out(self):
        result, _client = self.render("generate", size=(512, 512))
        self.assertEqual(result.mode, "RGBA")
        self.assertEqual(result.getpixel((10, 10))[:3], (0x41, 0x82, 0xC8))
        # Asked for inline base64, never a link to fetch afterwards.
        self.assertEqual(len(self.wire.calls), 1)

    def test_a_link_instead_of_the_picture_is_never_fetched(self):
        self.answer = lambda m, u, body: (200, {"data": [{"taskUUID": body[0]["taskUUID"],
                                                          "imageURL": "https://im.runware.ai/x.png"}]})
        with self.assertRaises(ValueError):
            self.render("generate", size=(512, 512))
        self.assertEqual(len(self.wire.calls), 1)


class Expand(Base):
    def canvas(self, size, kept):
        image = Image.new("RGBA", size, (255, 255, 255, 255))
        image.paste((30, 90, 200, 255), kept)
        mask = Image.new("L", size, 255)
        mask.paste(0, kept)
        return image, mask

    def test_margins_round_up_to_64_and_the_result_is_cropped_back(self):
        size, kept = (1000, 700), (130, 40, 900, 700)
        image, mask = self.canvas(size, kept)

        def draw(method, url, body):
            task = body[0]
            out = Image.new("RGB", (task["width"], task["height"]), (220, 40, 40))
            seed = decoded(task["inputs"]["seedImage"])
            pad = task["outpaint"]
            out.paste(seed, (pad["left"], pad["top"]))
            data = io.BytesIO()
            out.save(data, "PNG")
            return 200, {"data": [{"taskUUID": task["taskUUID"], "cost": 0.01,
                                   "imageBase64Data": base64.b64encode(data.getvalue()).decode()}]}

        self.answer = draw
        result, client = self.render("outpaint", size=size, image=image, mask=mask)
        task = self.task()
        self.assertNotIn("maskImage", task["inputs"])
        self.assertEqual(set(task["inputs"]), {"seedImage"})
        pad = task["outpaint"]
        self.assertEqual(set(pad), {"top", "right", "bottom", "left"})
        self.assertTrue(all(v % 64 == 0 and v >= 0 for v in pad.values()))
        self.assertEqual(pad["bottom"], 0)
        seed = decoded(task["inputs"]["seedImage"])
        self.assertEqual((seed.width % 64, seed.height % 64), (0, 0))
        self.assertEqual(task["width"], seed.width + pad["left"] + pad["right"])
        self.assertEqual(task["height"], seed.height + pad["top"] + pad["bottom"])
        self.assertLessEqual(max(task["width"], task["height"]), 2048)
        self.assertEqual((task["model"], task["strength"]), ("runware:102@1", 0.9))
        # Each margin covers at least what was asked for.
        sx, sy = seed.width / (kept[2] - kept[0]), seed.height / (kept[3] - kept[1])
        self.assertGreaterEqual(pad["left"], kept[0] * sx)
        self.assertGreaterEqual(pad["right"], (size[0] - kept[2]) * sx)
        self.assertGreaterEqual(pad["top"], kept[1] * sy)
        # Cropped back: the kept picture sits where it was on the canvas.
        self.assertEqual(result.size, size)
        rgb = result.convert("RGB")
        for x, inside in ((kept[0] - 6, False), (kept[0] + 6, True), (kept[2] - 6, True), (kept[2] + 6, False)):
            self.assertEqual(rgb.getpixel((x, 400))[2] > 150, inside, x)
        self.assertEqual(rgb.getpixel((500, kept[1] - 6))[2] > 150, False)
        self.assertEqual(rgb.getpixel((500, kept[1] + 6))[2] > 150, True)
        self.assertIn("cropped the result back to 1000 × 700", client.notes[0])

    def test_strength_is_one_switch_away_from_left_out(self):
        image, mask = self.canvas((1000, 700), (130, 40, 900, 700))
        self.answer = lambda m, u, body: (200, finished(body))
        with patch.object(cloud_runware, "OUTPAINT_STRENGTH", None):
            self.render("outpaint", size=(1000, 700), image=image, mask=mask)
        self.assertNotIn("strength", self.task())

    def test_plan_keeps_every_side_within_2048(self):
        for size, kept in (((3000, 1000), (1000, 0, 2000, 1000)), ((400, 400), (100, 100, 300, 300)),
                           ((2048, 2048), (0, 0, 1024, 2048))):
            seed, pad, total, box = cloud_runware.outpaint_plan(size, kept)
            self.assertTrue(all(v % 64 == 0 for v in (*seed, *pad.values(), *total)), size)
            self.assertLessEqual(max(total), 2048)
            self.assertEqual(total, (seed[0] + pad["left"] + pad["right"], seed[1] + pad["top"] + pad["bottom"]))
            self.assertTrue(box[0] >= 0 and box[1] >= 0 and box[2] <= total[0] + 1e-6 and box[3] <= total[1] + 1e-6)

    def test_a_selection_that_is_not_a_frame_around_the_picture_is_refused(self):
        image, mask = self.picture()
        with self.assertRaises(ValueError):
            self.render("outpaint", image=image, mask=mask)
        self.assertEqual(self.wire.calls, [])
        self.assertEqual(cloud_route.options({"runware"}, "outpaint", "", rectangular=False)[1], "local")


class Polling(Base):
    def test_processing_is_polled_with_get_response(self):
        replies = []

        def answer(method, url, body):
            task = body[0]
            if task["taskType"] == "imageInference":
                replies.append(task["taskUUID"])
                return 200, {"data": [{"taskType": "imageInference", "taskUUID": task["taskUUID"],
                                       "status": "processing"}]}
            self.assertEqual(task, {"taskType": "getResponse", "taskUUID": replies[0]})
            if len(self.wire.calls) < 4:
                return 200, {"data": []}
            return 200, {"data": [{"taskUUID": replies[0], "imageBase64Data": b64("green", (1152, 896)),
                                   "cost": 0.003}]}

        self.answer = answer
        result, client = self.render("generate", size=(1024, 768))
        self.assertEqual(len(self.wire.calls), 4)
        self.assertEqual(replies, [self.wire.calls[0].body[0]["taskUUID"]])  # the task was sent once
        self.assertEqual(client.cost, (0.003, None))
        self.assertEqual(result.size, (1024, 768))

    def test_cancel_ends_the_wait_without_sending_again(self):
        def answer(method, url, body):
            if len(self.wire.calls) >= 3:
                self.cancel = True
            return 200, {"data": [{"taskUUID": body[0]["taskUUID"], "status": "processing"}]}

        self.answer = answer
        with self.assertRaises(GenerationCancelled):
            self.render("generate", size=(512, 512))
        sent = [c.body[0]["taskType"] for c in self.wire.calls]
        self.assertEqual(sent[0], "imageInference")
        self.assertEqual(set(sent[1:]), {"getResponse"})
        self.assertEqual(len(sent), 3)

    def test_a_task_that_never_finishes_times_out_cleanly(self):
        self.answer = lambda m, u, body: (200, {"data": [{"taskUUID": body[0]["taskUUID"], "status": "processing"}]})
        with self.assertRaises(cloud_http.CloudError) as caught:
            self.render("generate", size=(512, 512), client=self.client(timeout=0.4))
        self.assertEqual(str(caught.exception), "Cloud request timed out.")
        self.assertEqual(outcome.cloud("Runware", "FLUX.1 Dev", str(caught.exception)).args[0],
                         "Runware gave no result in time. No other model was run.")
        self.assertEqual(sum(c.body[0]["taskType"] == "imageInference" for c in self.wire.calls), 1)


class Recorded(Base):
    """Replies as Runware sent them in the live check of 2026-12-20 (pictures replaced, nothing else changed)."""

    def test_a_finished_task_has_no_status_field(self):
        def answer(method, url, body):
            task = body[0]
            return 200, {"data": [{"taskType": "imageInference", "imageUUID": "acc15a23-351b-4b68-b561-f3266aeca5f3",
                                   "taskUUID": task["taskUUID"], "cost": 0.00377, "seed": 731401474,
                                   "imageBase64Data": b64("green", (task["width"], task["height"]))}]}

        self.answer = answer
        result, client = self.render("generate", size=(1024, 768))
        self.assertEqual(result.size, (1024, 768))
        self.assertEqual(client.cost, (0.00377, None))
        self.assertEqual(cloud_jobs.cost_words(client.cost), " It cost $0.0038.")
        self.assertEqual(len(self.wire.calls), 1)

    def test_get_response_answers_processing_in_its_own_name(self):
        # Asked about a task, getResponse answered with its own taskType while the picture was not there for it.
        replies = []

        def answer(method, url, body):
            task = body[0]
            if task["taskType"] == "imageInference":
                replies.append(task["taskUUID"])
                return 200, {"data": [{"taskType": "imageInference", "taskUUID": task["taskUUID"],
                                       "status": "processing"}]}
            if len(self.wire.calls) < 3:
                return 200, {"data": [{"taskUUID": replies[0], "taskType": "getResponse", "status": "processing"}]}
            return 200, {"data": [{"taskType": "imageInference", "taskUUID": replies[0], "status": "success",
                                   "imageBase64Data": b64("green", (1152, 896)), "cost": 0.0045}]}

        self.answer = answer
        result, client = self.render("generate", size=(1024, 768))
        self.assertEqual([c.body[0]["taskType"] for c in self.wire.calls],
                         ["imageInference", "getResponse", "getResponse"])
        self.assertEqual(client.cost, (0.0045, None))
        self.assertEqual(result.size, (1024, 768))

    def test_a_wrong_key(self):
        error = {"code": "invalidApiKey", "message": "Invalid API key. Get one at https://my.runware.ai/signup",
                 "parameter": "apiKey", "type": "string", "taskType": "authentication",
                 "connectionDetails": "(rest call)", "taskUUID": "N/A"}
        self.answer = lambda m, u, body: (401, {"errors": [error]})
        with self.assertRaises(cloud_http.CloudError) as caught:
            self.render("generate", size=(512, 512))
        self.assertEqual(str(caught.exception), "Provider returned HTTP 401 (invalidApiKey).")
        self.assertEqual(outcome.cloud("Runware", "FLUX.1 Dev", str(caught.exception)).args[0],
                         "Runware did not accept your key. Replace it in Cloud services. No other model was run.")

    def test_remove_comes_back_at_the_size_it_was_sent(self):
        # FLUX Erase answered a 1184 x 880 picture (Roodini's working size for 1024 x 768) at 1184 x 880.
        result, _client = self.render("remove", size=(1024, 768))
        self.assertEqual(decoded(self.task()["inputs"]["image"]).size, (1184, 880))
        self.assertEqual(result.size, (1024, 768))

    def test_every_request_names_the_app(self):
        self.render("generate", size=(512, 512))
        self.assertEqual(self.wire.calls[0].headers["User-agent"], cloud_http.USER_AGENT)
        self.assertEqual(cloud_http.USER_AGENT, "Roodini")


class Recorded051(Base):
    """Replies as Runware sent them in the 0.51 live checks of 2026-12-20 (calls 1 to 5): each
    finished at once, with no status field and no getResponse; pictures replaced by plain ones of the same size,
    nothing else changed but one unknown field added. Each request is the one the live check sent."""

    def reply(self, task, size, cost, seed=None):
        item = {"taskType": "imageInference", "imageUUID": "5c8d207e-cacc-4439-8d8d-9fd24d8cb822",
                "taskUUID": task["taskUUID"], "cost": cost, "imageBase64Data": b64("green", size), "unknown": 1}
        if seed is not None:
            item["seed"] = seed
        return {"data": [item]}

    def live(self, model, task, size, picture=None, mask=None, refs=(), reply_size=None, cost=0.0, seed=None,
             prompt="a red hot-air balloon"):
        self.answer = lambda m, u, body: (200, self.reply(body[0], reply_size, cost, seed))
        client = self.client()
        result = cm.render(cm.find("cloud:runware:" + model), KEY, task, prompt, size, picture, mask, client,
                           references=refs)
        self.assertEqual(len(self.wire.calls), 1)
        self.assertEqual(result.size, size)
        self.assertEqual(client.cost, (cost, None))
        return self.task(), client

    def test_flux_31_edit_with_a_reference(self):
        # FLUX 3.1 painted only where the mask was white (mean change 32 inside, 0.05 outside) and drew the
        # reference's balloon; it answered at the width and height sent with the mask, with no seed field.
        image, mask = self.picture((1024, 768))
        sent, client = self.live("bfl:flux@3.1-image", "edit", (1024, 768), image, mask,
                                 [Image.new("RGB", (512, 512), "red")], (1184, 880), 0.0225)
        self.assertEqual((sent["width"], sent["height"]), (1184, 880))
        canvas, ref = (decoded(u) for u in sent["inputs"]["referenceImages"])
        self.assertEqual((canvas.size, ref.size), ((1184, 880), (512, 512)))
        self.assertEqual(decoded(sent["inputs"]["maskImage"]).size, (1184, 880))
        self.assertEqual(client.notes, [])

    def test_flux_2_klein_9b_generate_with_two_references(self):
        sent, _client = self.live("runware:400@2", "generate", (1024, 768), refs=[
            Image.new("RGB", (512, 512), "red"), Image.new("RGB", (512, 512), "blue")], reply_size=(1184, 880),
            cost=0.00273, seed=896314356)
        self.assertEqual((sent["width"], sent["height"]), (1184, 880))
        self.assertEqual(len(sent["inputs"]["referenceImages"]), 2)

    def test_flux_3_klein_whole_picture_edit_with_a_reference(self):
        image, _mask = self.picture((1024, 768))
        sent, client = self.live("bfl:flux@3-image-klein", "instruct", (1024, 768), image,
                                 refs=[Image.new("RGB", (512, 512), "yellow")], reply_size=(1152, 896), cost=0.0024,
                                 seed=1415177606, prompt="Make it night")
        self.assertEqual((sent["width"], sent["height"]), (1152, 896))
        self.assertEqual([decoded(u).size for u in sent["inputs"]["referenceImages"]], [(1152, 896), (512, 512)])
        self.assertEqual(len(client.notes), 1)  # steps of 64: 1152 x 896 fitted back to 1024 x 768

    def test_object_eraser_answers_at_the_size_it_was_sent(self):
        image, mask = self.picture((1024, 768))
        sent, _client = self.live("runware:300@1", "remove", (1024, 768), image, mask, reply_size=(1184, 880),
                                  cost=0.0045, seed=662454226, prompt="")
        self.assertEqual(decoded(sent["inputs"]["image"]).size, (1184, 880))
        self.assertNotIn("width", sent)

    def test_flux_outpainting_answers_the_picture_plus_its_margins(self):
        # 770 x 660 sent with margins 40 / 100 / 0 / 130: a 1000 x 700 result, the picture in place (mean change
        # 0.01 in the kept area), for $0.10.
        size, kept = (1000, 700), (130, 40, 900, 700)
        picture = Image.new("RGBA", size, (0, 0, 0, 0))
        picture.paste((30, 90, 200, 255), kept)
        mask = Image.new("L", size, 255)
        mask.paste(0, kept)
        sent, _client = self.live("bfl:flux@outpainting", "outpaint", size, picture, mask, reply_size=(1000, 700),
                                  cost=0.1, seed=1307801311, prompt="")
        self.assertEqual(decoded(sent["inputs"]["image"]).size, (770, 660))
        self.assertEqual(sent["outpaint"], {"top": 40, "right": 100, "bottom": 0, "left": 130})


class Errors(Base):
    CASES = (
        (401, "invalidApiKey", "Runware did not accept your key. Replace it in Cloud services."),
        (402, "", "Your Runware account needs credit."),
        (403, "", "Runware did not let this key make pictures. Make a key that may run image tasks and replace it "
                  "in Cloud services."),
        (400, "rejectedContent", "Runware refused the words or the picture. Change the prompt or the selection and "
                                 "try again."),
        (400, "rejectedRequest", "Runware refused this request. Change the prompt or the selection and try again."),
        (429, "serviceOverloaded", "Runware is too busy right now. Try again in a minute."),
        (429, "inferenceRateLimitExceeded", "Runware is limiting how many pictures this account asks for. Wait a "
                                            "minute and try again."),
        (502, "failedGeneration", "Runware could not make the picture this time. Try again; it does not charge for "
                                  "failed pictures."),
        (502, "unavailableProvider", "Runware could not make the picture this time. Try again; it does not charge "
                                     "for failed pictures."),
        (504, "timedOutTask", "Runware could not make the picture this time. Try again; it does not charge for "
                              "failed pictures."),
        (500, "", "Runware had a problem of its own. Try again later."),
    )

    def failure(self, status, code, retry=None):
        error = {"code": code, "message": "private words " + KEY, "parameter": "model", "retryable": False,
                 "taskUUID": "x"}
        if retry is not None:
            error["retryAfter"] = retry
        self.answer = lambda m, u, body: (status, {"errors": [error] if code else []})
        with self.assertRaises(cloud_http.CloudError) as caught:
            self.render("generate", size=(512, 512))
        return caught.exception

    def test_each_error_has_its_own_sentence(self):
        for status, code, words in self.CASES:
            with self.subTest(code=code or status):
                self.wire.calls.clear()
                exc = self.failure(status, code, retry=60 if code == "serviceOverloaded" else None)
                said = outcome.cloud("Runware", "FLUX.1 Dev", str(exc))
                self.assertEqual(said.args[0], f"{words} No other model was run.")
                self.assertNotIn(KEY, said.detail + str(exc))
                self.assertNotIn("private", said.detail + str(exc))

    def test_errors_in_a_200_reply_say_the_same(self):
        self.answer = lambda m, u, body: (200, {"data": [], "errors": [{"code": "rejectedContent", "message": "x"}]})
        with self.assertRaises(cloud_http.CloudError) as caught:
            self.render("generate", size=(512, 512))
        self.assertEqual(outcome.cloud("Runware", "FLUX.1 Dev", str(caught.exception)).args[0],
                         "Runware refused the words or the picture. Change the prompt or the selection and try again. "
                         "No other model was run.")

    def test_wrong_key_no_credit_refused_and_no_internet_never_sound_the_same(self):
        lines = {outcome.cloud("Runware", "FLUX.1 Dev", str(self.failure(status, code))).args[0]
                 for status, code in ((401, "invalidApiKey"), (402, ""), (400, "rejectedContent"))}
        self.answer = lambda m, u, body: (200, urllib.error.URLError("no network in tests"))
        with self.assertRaises(cloud_http.CloudError) as caught:
            self.render("generate", size=(512, 512))
        offline = outcome.cloud("Runware", "FLUX.1 Dev", str(caught.exception)).args[0]
        self.assertEqual(offline, "Could not reach Runware. Check the internet connection. No other model was run.")
        lines.add(offline)
        self.assertEqual(len(lines), 4)

    def test_overloaded_is_sent_once_more_after_its_wait(self):
        tries = []

        def answer(method, url, body):
            tries.append(body[0]["taskUUID"])
            if len(tries) == 1:
                return 429, {"errors": [{"code": "serviceOverloaded", "retryAfter": 0.05}]}
            return 200, finished(body)

        self.answer = answer
        result, _client = self.render("generate", size=(512, 512))
        self.assertEqual(result.size, (512, 512))
        self.assertEqual(len(tries), 2)
        self.assertNotEqual(tries[0], tries[1])  # a new task id for the repeat

    def test_overloaded_twice_or_with_a_long_wait_is_not_repeated_again(self):
        self.failure(429, "serviceOverloaded", retry=0.05)
        self.assertEqual(len(self.wire.calls), 2)
        self.wire.calls.clear()
        self.failure(429, "serviceOverloaded", retry=60)
        self.assertEqual(len(self.wire.calls), 1)
        self.wire.calls.clear()
        self.failure(429, "inferenceRateLimitExceeded", retry=0.05)
        self.assertEqual(len(self.wire.calls), 1)

    def test_unknown_codes_never_reach_the_message(self):
        exc = self.failure(400, "somethingNew")
        self.assertEqual(str(exc), "Provider returned HTTP 400.")
        self.assertEqual(cloud_http.error_code(b"not json"), ("", None))
        self.assertEqual(cloud_http.error_code(b'{"errors":[{"code":"invalidApiKey","retryAfter":"soon"}]}'),
                         ("invalidApiKey", None))


# Every Runware model as the test expects it, written from Runware's model schemas (2026-12-20):
# (model, request shape, tasks, references per task, the size it draws a 1000 x 750 canvas at). Shapes: "classic"
# seedImage + maskImage in steps of 64; "refs" referenceImages (the picture first) + maskImage; "refs-seed" the
# picture as seedImage; "refs-input" no size sent; "fill" / "expand" / "margins" / "seed" / "image" / "erase" as
# cloud_runware._Spec says.
G, E, I, R, O = "generate", "edit", "instruct", "remove", "outpaint"  # noqa: E741
TABLE = (
    ("bfl:flux@3.1-image", "refs", (G, E, I), {G: 10, E: 8, I: 9}, (1184, 880)),
    ("bfl:flux@3-image-klein", "refs", (G, I), {G: 4, I: 3}, (1152, 896)),
    ("runware:102@1", "classic", (E, O), {}, (1152, 896)),
    ("bfl:flux@erase", "erase", (R,), {}, (1184, 880)),
    ("runware:300@1", "erase", (R,), {}, (1184, 880)),
    ("bfl:flux@outpainting", "margins", (O,), {}, None),
    ("runware:101@1", "classic", (G,), {}, (1152, 896)),
    ("bfl:1@2", "fill", (E,), {}, (1184, 880)),
    ("bfl:1@3", "expand", (O,), {}, None),
    ("bfl:3@1", "refs", (G, I), {G: 2, I: 1}, (1184, 880)),
    ("bfl:5@1", "refs", (G, I), {G: 9, I: 8}, (1184, 880)),
    ("bfl:6@1", "refs", (G, I), {G: 10, I: 9}, (1184, 880)),
    ("runware:400@1", "refs", (G, I), {G: 4, I: 3}, (1184, 880)),
    ("runware:400@2", "refs", (G, I), {G: 4, I: 3}, (1184, 880)),
    ("google:gemini-nano-banana@3", "refs", (G, E, I), {G: 14, E: 13, I: 13}, (1184, 880)),
    ("openai:gpt-image@2.6-sunburst", "refs", (G, E, I), {G: 16, E: 15, I: 15}, (1184, 880)),
    ("alibaba:qwen-image@3.0-pro", "refs", (G, I), {G: 3, I: 2}, (1184, 880)),
    ("alibaba:qwen-image@2.1-pro", "refs", (G, I), {G: 10, I: 9}, (1184, 880)),
    ("alibaba:qwen-image@2512", "classic", (G, E, O), {}, (1152, 896)),
    ("alibaba:qwen-image-edit@2511", "refs", (I,), {I: 2}, (1184, 880)),
    ("alibaba:wan@2.7-image-pro", "refs", (G, I), {G: 9, I: 8}, (1184, 880)),
    ("runware:z-image@0", "classic", (G, E, O), {}, (1152, 896)),
    ("bytedance:seedream@5.5", "refs", (G, I), {G: 10, I: 9}, (1184, 880)),
    ("bria:20@1", "refs", (G,), {}, (1152, 864)),
    ("bria:21@1", "image", (E, I), {}, (1152, 864)),
    ("bria:21@2", "margins", (O,), {}, None),
    ("boogu:image@0.1-edit", "refs-input", (I,), {}, (1184, 880)),
    ("ideogram:4.6@0", "refs", (G, I), {G: 5, I: 4}, (1184, 896)),
    ("ideogram:4.6@precise-edit", "seed", (E, I), {E: 3, I: 4}, (1184, 880)),
    ("ideogram:object-remover@0", "erase", (R,), {}, (1184, 880)),
    ("runware:kandinsky-5.0-image-lite@1", "refs", (G, I), {G: 1}, (1152, 896)),
    ("klingai:kling-image@4.0", "refs", (G, I), {G: 10, I: 9}, (2336, 1760)),
    ("klingai:kling-image@o3", "refs", (G, I), {G: 10, I: 9}, (1168, 880)),
    ("krea:krea@3", "refs", (G, I), {G: 8, I: 7}, (1184, 880)),
    ("luma:uni@1", "refs-seed", (G, I), {G: 9, I: 9}, (2464, 1696)),
    ("meta:muse@image-2", "refs", (G, I), {G: 10, I: 9}, (1184, 880)),
    ("minimax:h3@image", "refs", (G, I), {G: 16, I: 15}, (1184, 880)),
    ("prunaai:p-image@2", "refs", (G, E, I), {G: 10, E: 9, I: 9}, (1184, 896)),
    ("recraft:v4.1@0", "refs", (G,), {}, (1152, 896)),
    ("sourceful:riverflow-2.5@pro", "refs", (G, I), {G: 10, I: 9}, (1152, 864)),
    ("runway:4@1", "refs", (G,), {G: 3}, (960, 720)),
    ("xai:grok-imagine@image-2.0", "refs", (G, I), {G: 5, I: 4}, (1152, 864)),
    ("vidu:q1@image", "refs", (G,), {G: 7}, (1440, 1440)),
    ("runware:97@1", "refs", (G,), {}, (1184, 880)),
    ("baidu:ernie-image@0", "refs", (G,), {}, (1184, 880)),
    ("runware:5@1", "classic", (G, E, O), {}, (1152, 896)),
    ("civitai:101055@128078", "classic", (G, E, O), {}, (1152, 896)),
    ("rundiffusion:200@100", "classic", (G, E, O), {}, (1152, 896)),
)
# Fixed fields a model's task carries (Runware's schema).
EXTRA = {"bfl:flux@erase": {"settings": {"dilatePixels": 10}},
         "bria:21@2": {"providerSettings": {"bria": {"edit": "expand"}}}}
# Nano Banana 3 edits inside a mask only at its listed sizes.
MASK_WORK = {("google:gemini-nano-banana@3", E): (1152, 864)}
COMMON = {"taskType", "taskUUID", "model", "includeCost", "outputType", "outputFormat"}
COLORS = ("#ff0000", "#00ff00", "#0000ff", "#ffff00", "#ff00ff", "#00ffff", "#800000", "#008000", "#000080",
          "#808000", "#800080", "#008080", "#c0c0c0", "#404040", "#ff8000", "#0080ff")
CANVAS = (1000, 750)


def expected(shape, task, refs):
    """(task fields, input fields) a model's request carries, beside COMMON and its EXTRA."""
    sized = {"width", "height"}
    if shape == "classic":
        return {G: ({"positivePrompt", "numberResults"} | sized, set()),
                E: ({"positivePrompt", "strength", "inputs"} | sized, {"seedImage", "maskImage"}),
                O: ({"positivePrompt", "strength", "outpaint", "inputs"} | sized, {"seedImage"})}[task]
    if shape.startswith("refs"):
        if shape == "refs-input":
            sized = set()
        if task == G:
            return ({"positivePrompt"} | sized | ({"inputs"} if refs else set()),
                    {"referenceImages"} if refs else set())
        if task == E:
            return ({"positivePrompt", "inputs"} | sized, {"referenceImages", "maskImage"})
        if shape == "refs-seed":
            return ({"positivePrompt", "inputs"} | sized, {"seedImage"} | ({"referenceImages"} if refs else set()))
        return ({"positivePrompt", "inputs"} | sized, {"referenceImages"})
    if shape == "fill":
        return {"positivePrompt", "inputs"}, {"seedImage", "maskImage"}
    if shape == "expand":
        return {"positivePrompt", "inputs", "outpaint"}, {"seedImage"}
    if shape == "margins":
        return {"inputs", "outpaint"}, {"image"}
    if shape == "seed":
        return ({"positivePrompt", "inputs"},
                {"seedImage"} | ({"maskImage"} if task == E else set()) | ({"referenceImages"} if refs else set()))
    if shape == "image":
        return {"positivePrompt", "inputs"} | sized, {"image"} | ({"mask"} if task == E else set())
    return {"inputs"}, {"image", "mask"}


def drawn(body, color="#4182c8"):
    """Runware's reply to one imageInference task, drawn at the size asked for, or at the picture's size (plus its
    margins for an Expand) for a model that takes no size. Reply shape from the live check of 2026-12-20
    (no status field, cost, seed, imageBase64Data), which Runware's docs give for every
    imageInference task."""
    task = body[0]
    inputs = task.get("inputs", {})
    if "width" in task:
        size = task["width"], task["height"]
    else:
        first = inputs.get("seedImage") or inputs.get("image") or inputs["referenceImages"][0]
        size = decoded(first).size
        pad = task.get("outpaint")
        if pad:
            size = size[0] + pad["left"] + pad["right"], size[1] + pad["top"] + pad["bottom"]
    return {"data": [{"taskType": "imageInference", "imageUUID": "acc15a23-351b-4b68-b561-f3266aeca5f3",
                      "taskUUID": task["taskUUID"], "cost": 0.0042, "seed": 7, "imageBase64Data": b64(color, size)}]}


def colour(uri):
    return "#{:02x}{:02x}{:02x}".format(*decoded(uri).convert("RGB").getpixel((0, 0)))


class Models(Base):
    """Each model of 0.51 on each of its tasks, through the real client: the exact fields, the picture first and the
    references after it in order, the mask's colour, the size asked for and the result at the canvas's size."""

    def setUp(self):
        super().setUp()
        self.answer = lambda method, url, body: (200, drawn(body))

    def send(self, model, task, *, size=CANVAS, refs=0, ref_size=(300, 200), prompt="a glass bowl"):
        if task == O:
            picture = Image.new("RGBA", size, (255, 255, 255, 255))
            kept = (130, 40, size[0] - 100, size[1])
            picture.paste((30, 90, 200, 255), kept)
            mask = Image.new("L", size, 255)
            mask.paste(0, kept)
        elif task == G:
            picture = mask = None
        else:
            picture, mask = self.picture(size)
            if task == I:
                mask = None
        references = [Image.new("RGB", ref_size, c) for c in COLORS[:refs]]
        client = self.client()
        found = cm.find("cloud:runware:" + model)
        result = cm.render(found, KEY, task, prompt, size, picture, mask, client, references=references)
        return result, client, self.task(len(self.wire.calls) - 1)

    def test_every_model_and_task(self):
        for model, shape, tasks, refs, work in TABLE:
            for task in tasks:
                with self.subTest(model=model, task=task):
                    self.wire.calls.clear()
                    n = refs.get(task, 0)
                    result, client, sent = self.send(model, task, refs=n)
                    self.assertEqual(len(self.wire.calls), 1)
                    self.assertEqual(sent["model"], model)
                    self.assertEqual((sent["outputType"], sent["outputFormat"], sent["includeCost"]),
                                     ("base64Data", "PNG", True))
                    fields, inputs = expected(shape, task, n)
                    extra = dict(EXTRA.get(model, {}))
                    if model.startswith("openai:") and task == I:
                        # "auto" may leave it transparent. Inside a selection, opaque left a black strip.
                        extra["settings"] = {"background": "opaque"}
                    self.assertEqual(set(sent), COMMON | fields | set(extra))
                    for name, value in extra.items():
                        self.assertEqual(sent[name], value)
                    self.assertEqual(set(sent.get("inputs", {})), inputs)
                    if "positivePrompt" in fields:
                        self.assertEqual(sent["positivePrompt"], "a glass bowl")
                    drawn_at = MASK_WORK.get((model, task), work)
                    if "width" in sent and task != O:
                        self.assertEqual((sent["width"], sent["height"]), drawn_at)
                    self.pictures(sent, shape, task, n, drawn_at)
                    self.assertEqual(result.size, CANVAS)
                    self.assertEqual(client.cost, (0.0042, None))

    def pictures(self, sent, shape, task, n, work):
        inputs = sent.get("inputs", {})
        given = inputs.get("referenceImages", [])
        if task in (E, I) and shape.startswith("refs") and shape != "refs-seed":
            picture, given = given[0], given[1:]
        else:
            picture = inputs.get("seedImage") or inputs.get("image")
        # The references in the artist's order, after the picture.
        self.assertEqual([colour(uri) for uri in given], list(COLORS[:n]))
        if task in (E, I, R) and work is not None:
            self.assertEqual(decoded(picture).size, work)
            self.assertEqual(decoded(picture).mode, "RGB")
        mask = inputs.get("maskImage") or inputs.get("mask")
        if task in (E, R):
            mask = decoded(mask)
            self.assertEqual(mask.size, decoded(picture).size)
            w, h = mask.size
            # White is what the model changes, black what it keeps.
            self.assertEqual(mask.convert("L").getpixel((w // 2, h // 2)), 255)
            self.assertEqual(mask.convert("L").getpixel((3, 3)), 0)
        else:
            self.assertIsNone(mask)

    def test_generate_without_references_sends_none(self):
        for model in ("bfl:flux@3.1-image", "google:gemini-nano-banana@3", "recraft:v4.1@0", "runware:97@1"):
            with self.subTest(model=model):
                self.wire.calls.clear()
                _result, _client, sent = self.send(model, G)
                self.assertNotIn("inputs", sent)
                self.assertNotIn(b"data:image", self.wire.calls[0].raw)
        # FLUX 3 Klein's Generate with no references is 0.50's request, unchanged.
        _result, _client, sent = self.send("bfl:flux@3-image-klein", G)
        self.assertEqual(sent["numberResults"], 1)
        self.assertNotIn("inputs", sent)

    def test_flux_31_edit_exactly(self):
        result, client, sent = self.send("bfl:flux@3.1-image", E, refs=2)
        sent.pop("taskUUID")
        inputs = sent.pop("inputs")
        self.assertEqual(sent, {"taskType": "imageInference", "model": "bfl:flux@3.1-image",
                                "positivePrompt": "a glass bowl", "width": 1184, "height": 880,
                                "includeCost": True, "outputType": "base64Data", "outputFormat": "PNG"})
        picture, red, green = inputs["referenceImages"]
        self.assertEqual(decoded(picture).getpixel((5, 5))[:3], (0xb4, 0xb4, 0x9c))  # the canvas, flattened
        self.assertEqual((colour(red), colour(green)), ("#ff0000", "#00ff00"))
        self.assertEqual(decoded(inputs["maskImage"]).mode, "L")
        # 1184 x 880 is the canvas's shape within 1 %: the result is fitted back with no note.
        self.assertEqual(result.size, CANVAS)
        self.assertEqual(client.notes, [])

    def test_nano_banana_3_masks_at_a_listed_size_in_red(self):
        result, _, sent = self.send("google:gemini-nano-banana@3", E, refs=1)
        self.assertEqual((sent["width"], sent["height"]), (1152, 864))
        mask = decoded(sent["inputs"]["maskImage"])
        self.assertEqual(mask.mode, "RGB")  # Nano Banana 3 reads the red channel
        self.assertEqual(mask.getpixel((576, 432)), (255, 255, 255))
        self.assertEqual(mask.getpixel((3, 3)), (0, 0, 0))
        self.assertEqual(decoded(sent["inputs"]["referenceImages"][0]).size, (1152, 864))
        self.assertEqual(result.size, CANVAS)
        # Its Generate and instruction edits take sizes of their own, 512 to 2048.
        self.wire.calls.clear()
        _result, _client, sent = self.send("google:gemini-nano-banana@3", I, size=(1920, 1080))
        self.assertEqual((sent["width"], sent["height"]), (1680, 944))

    def test_set_sizes_are_cropped_for_generate_and_stretched_back_for_edits(self):
        result, client, sent = self.send("luma:uni@1", G)
        self.assertEqual((sent["width"], sent["height"]), (2464, 1696))
        self.assertEqual(result.size, CANVAS)
        self.assertEqual(client.notes, ["This model draws set sizes only, so it drew 2464 × 1696; Roodini cropped the "
                                        "result to fill 1000 × 750."])
        self.wire.calls.clear()
        result, client, sent = self.send("luma:uni@1", I, refs=1)
        self.assertEqual(decoded(sent["inputs"]["seedImage"]).size, (2464, 1696))
        self.assertEqual([colour(u) for u in sent["inputs"]["referenceImages"]], ["#ff0000"])
        self.assertEqual(result.size, CANVAS)
        self.assertEqual(client.notes, ["This model draws set sizes only, so it drew 2464 × 1696; Roodini fitted the "
                                        "result to 1000 × 750."])

    def test_sizes_keep_each_models_rules(self):
        rules = {"bfl:flux@3.1-image": (16, 192, 4096), "bfl:5@1": (16, 256, 2048), "runware:400@1": (16, 512, 2048),
                 "openai:gpt-image@2.6-sunburst": (16, 256, 3840), "alibaba:wan@2.7-image-pro": (16, 768, 4096),
                 "ideogram:4.6@0": (32, 256, 4096), "prunaai:p-image@2": (32, 256, 3584),
                 "bytedance:seedream@5.5": (16, 256, 4096), "minimax:h3@image": (16, 480, 4096)}
        areas = {"openai:gpt-image@2.6-sunburst": (655_360, 8_294_400), "bytedance:seedream@5.5": (921_600, 8_294_400),
                 "minimax:h3@image": (655_360, 20_000_000), "prunaai:p-image@2": (0, 4_403_200)}
        for model, (multiple, low, high) in rules.items():
            for size in ((1024, 1024), (1920, 1080), (300, 900), (4000, 3000), (640, 480), (1500, 520)):
                with self.subTest(model=model, size=size):
                    self.wire.calls.clear()
                    result, _client, sent = self.send(model, G, size=size)
                    w, h = sent["width"], sent["height"]
                    self.assertEqual((w % multiple, h % multiple), (0, 0))
                    self.assertTrue(low <= min(w, h) and max(w, h) <= high)
                    fewest, most = areas.get(model, (0, math.inf))
                    self.assertTrue(fewest <= w * h <= most)
                    self.assertLess(abs(math.log(w * size[1] / (h * size[0]))), 0.06)
                    self.assertEqual(result.size, size)

    def test_references_are_scaled_to_each_models_limits(self):
        _r, _c, sent = self.send("alibaba:qwen-image@3.0-pro", G, refs=1)  # at least 384 a side
        self.assertEqual(decoded(sent["inputs"]["referenceImages"][0]).size, (576, 384))
        self.wire.calls.clear()
        _r, _c, sent = self.send("bfl:5@1", G, refs=1)  # at least 256
        self.assertEqual(decoded(sent["inputs"]["referenceImages"][0]).size, (384, 256))
        self.wire.calls.clear()
        _r, _c, sent = self.send("bfl:5@1", G, refs=1, ref_size=(4000, 3000))  # at most about 2 MP
        self.assertEqual(decoded(sent["inputs"]["referenceImages"][0]).size, (1672, 1254))

    def test_flux_outpainting_sends_margins_of_any_size_and_no_words(self):
        size, kept = (1000, 700), (130, 40, 900, 700)

        def draw(method, url, body):
            task = body[0]
            seed = decoded(task["inputs"]["image"])
            pad = task["outpaint"]
            out = Image.new("RGB", (seed.width + pad["left"] + pad["right"], seed.height + pad["top"] + pad["bottom"]),
                            (220, 40, 40))
            out.paste(seed, (pad["left"], pad["top"]))
            data = io.BytesIO()
            out.save(data, "PNG")
            return 200, {"data": [{"taskUUID": task["taskUUID"], "cost": 0.07,
                                   "imageBase64Data": base64.b64encode(data.getvalue()).decode()}]}

        self.answer = draw
        result, client, sent = self.send("bfl:flux@outpainting", O, size=size)
        sent.pop("taskUUID")
        image = decoded(sent.pop("inputs").pop("image"))
        self.assertEqual(sent, {"taskType": "imageInference", "model": "bfl:flux@outpainting",
                                "outpaint": {"top": 40, "right": 100, "bottom": 0, "left": 130},
                                "includeCost": True, "outputType": "base64Data", "outputFormat": "PNG"})
        self.assertEqual(image.size, (kept[2] - kept[0], kept[3] - kept[1]))
        rgb = result.convert("RGB")
        self.assertEqual(result.size, size)
        for x, inside in ((kept[0] - 6, False), (kept[0] + 6, True), (kept[2] - 6, True), (kept[2] + 6, False)):
            self.assertEqual(rgb.getpixel((x, 400))[2] > 150, inside, x)
        self.assertEqual(client.cost, (0.07, None))
        # A large canvas is drawn at about 1.5 MP at most.
        seed, pad, total, box = cloud_runware.margins_plan((4000, 3000), (1000, 500, 3000, 2500))
        self.assertLessEqual(total[0] * total[1], 1.01 * cloud_runware.MARGIN_PIXELS)
        self.assertEqual(total, (seed[0] + pad["left"] + pad["right"], seed[1] + pad["top"] + pad["bottom"]))
        self.assertTrue(abs(box[0]) < 1 and abs(box[2] - total[0]) < 1)

    def test_flux_1_expand_pro_steps_of_64_and_no_size(self):
        _result, client, sent = self.send("bfl:1@3", O, size=(1000, 700))
        self.assertNotIn("width", sent)
        pad = sent["outpaint"]
        self.assertTrue(all(v % 64 == 0 for v in pad.values()))
        seed = decoded(sent["inputs"]["seedImage"])
        self.assertEqual((seed.width % 64, seed.height % 64), (0, 0))
        self.assertIn("cropped the result back to 1000 × 700", client.notes[0])

    def test_bria_expand_and_classic_expand(self):
        _result, _client, sent = self.send("bria:21@2", O, size=(1000, 700))
        self.assertEqual(sent["providerSettings"], {"bria": {"edit": "expand"}})
        self.assertEqual(sent["outpaint"], {"top": 40, "right": 100, "bottom": 0, "left": 130})
        self.wire.calls.clear()
        _result, _client, sent = self.send("alibaba:qwen-image@2512", O, size=(1000, 700))
        self.assertTrue(all(v % 64 == 0 for v in sent["outpaint"].values()))
        self.assertGreaterEqual(min(sent["width"], sent["height"]), 256)
        self.assertEqual(sent["strength"], 0.9)

    def test_classic_edits_take_strength_one(self):
        for model in ("alibaba:qwen-image@2512", "runware:z-image@0", "runware:5@1", "civitai:101055@128078",
                      "rundiffusion:200@100"):
            with self.subTest(model=model):
                self.wire.calls.clear()
                _result, _client, sent = self.send(model, E)
                self.assertEqual(sent["strength"], 1.0)

    def test_refused_before_anything_is_sent(self):
        cases = (
            ("vidu:q1@image", G, {}, "This model makes pictures from reference pictures only"),
            ("klingai:kling-image@4.0", G, {"refs": 1, "ref_size": (900, 300)}, "at most 2.5 to 1"),
            ("bfl:3@1", I, {"size": (1600, 400)}, "This model draws set shapes only"),
            ("openai:gpt-image@2.6-sunburst", G, {"size": (1600, 400)}, "too elongated for this model"),
            ("bfl:3@1", G, {"refs": 3}, "This model takes 2 references"),
            ("runware:kandinsky-5.0-image-lite@1", I, {"refs": 1}, "takes no reference pictures"),
        )
        for model, task, options, words in cases:
            with self.subTest(model=model, words=words):
                self.wire.calls.clear()
                with self.assertRaises(ValueError) as caught:
                    self.send(model, task, **options)
                self.assertIn(words, str(caught.exception))
                self.assertEqual(self.wire.calls, [])

    def test_errors_and_polling_are_the_same_for_every_model(self):
        self.answer = lambda m, u, body: (400, {"errors": [{"code": "rejectedContent", "message": "x " + KEY}]})
        with self.assertRaises(cloud_http.CloudError) as caught:
            self.send("google:gemini-nano-banana@3", I)
        said = outcome.cloud("Runware", "Nano Banana 3", str(caught.exception))
        self.assertEqual(said.args[0], "Runware refused the words or the picture. Change the prompt or the selection "
                                       "and try again. No other model was run.")
        self.assertNotIn(KEY, said.detail)
        self.wire.calls.clear()
        first = []

        def slow(method, url, body):
            task = body[0]
            if task["taskType"] == "imageInference":
                first.append(task)
                return 200, {"data": [{"taskType": "imageInference", "taskUUID": task["taskUUID"],
                                       "status": "processing"}]}
            self.assertEqual(task, {"taskType": "getResponse", "taskUUID": first[0]["taskUUID"]})
            return 200, drawn(first)

        self.answer = slow
        result, client, _sent = self.send("openai:gpt-image@2.6-sunburst", E)
        self.assertEqual([c.body[0]["taskType"] for c in self.wire.calls], ["imageInference", "getResponse"])
        self.assertEqual(result.size, CANVAS)
        self.assertEqual(client.cost, (0.0042, None))

    def test_automatic_whole_picture_edit_uses_flux_31(self):
        picture = Image.new("RGBA", CANVAS, "#b4b49c")
        result = cloud_images.render("runware", KEY, I, "Make it night", CANVAS, picture, None, self.client())
        sent = self.task()
        self.assertEqual(sent["model"], "bfl:flux@3.1-image")
        self.assertEqual(len(sent["inputs"]["referenceImages"]), 1)  # Automatic never sends references
        self.assertEqual(result.size, CANVAS)


class BestOf(unittest.TestCase):
    """The menus' best-of list for Runware: at most two models a tool, the newest best and a much cheaper one."""

    def test_default_on(self):
        on = {tool: sorted(m.model for m in cloud_runware.catalog() if tool in m.default_on) for tool in cm.TOOLS}
        self.assertEqual(on, {"generate": sorted(["bfl:flux@3.1-image", "bfl:flux@3-image-klein"]),
                              "edit": sorted(["bfl:flux@3.1-image", "runware:102@1"]),
                              "remove": sorted(["bfl:flux@erase", "runware:300@1"]),
                              "outpaint": sorted(["bfl:flux@outpainting", "runware:102@1"])})

    def test_the_menus_show_them_until_the_artist_chooses(self):
        with tempfile.TemporaryDirectory() as folder:
            rows = {row["id"]: row for row in cloud_menu.CloudMenu(Path(folder)).status()}
        self.assertEqual(rows["cloud:runware:bfl:flux@3.1-image"]["modes"], ["generate", "edit"])
        self.assertEqual(rows["cloud:runware:bfl:flux@erase"]["modes"], ["remove"])
        self.assertEqual(rows["cloud:runware:runware:102@1"]["modes"], ["edit", "outpaint"])
        self.assertEqual(rows["cloud:runware:openai:gpt-image@2.6-sunburst"]["modes"], [])
        self.assertTrue(rows["cloud:runware:openai:gpt-image@2.6-sunburst"]["available"])


class Catalog(unittest.TestCase):
    def test_rows_and_tasks(self):
        rows = {r["id"]: r for r in cloud_catalog.builtin() if r["provider"] == "runware"}
        self.assertEqual({k: v["tasks"] for k, v in rows.items()},
                         {"cloud:runware:" + model: list(tasks) for model, _shape, tasks, _refs, _work in TABLE})
        self.assertEqual({k: v["references"] for k, v in rows.items()},
                         {"cloud:runware:" + model: refs for model, _shape, _tasks, refs, _work in TABLE})
        for row in rows.values():
            self.assertEqual(cloud_catalog.validate(row), row)
            self.assertEqual(row["mask"], "white")  # every Runware model paints where its mask is white
            self.assertTrue(row["price"], row["id"])
        self.assertEqual((cloud_runware.GENERATE, cloud_runware.FILL, cloud_runware.ERASE),
                         ("runware:101@1", "runware:102@1", "bfl:flux@erase"))
        self.assertEqual(PROVIDERS["runware"], ("Runware", "RUNWARE_API_KEY"))
        self.assertIn("runware", cloud_images.SENDS_PICTURES)
        self.assertEqual(SENDS["runware"], "Sends your prompt, and the picture, selection and reference pictures when "
                                           "you allow sending them.")
        self.assertEqual(cloud_http.HOSTS["runware"], "api.runware.ai")
        self.assertEqual(cloud_http.TIMEOUTS["runware"], 300)  # the newest models draw for longer
        # Only the requests checked live carry no "unconfirmed" note (2026-12-20 and 2026-12-22).
        sure = {m.model for m in cloud_runware.catalog() if not m.unconfirmed}
        self.assertEqual(sure, {"runware:101@1", "runware:102@1", "bfl:flux@erase", "bfl:flux@3.1-image",
                                "bfl:flux@3-image-klein", "runware:300@1", "bfl:flux@outpainting",
                                "google:gemini-nano-banana@3", "alibaba:qwen-image@3.0-pro", "bytedance:seedream@5.5",
                                "ideogram:4.6@0", "ideogram:4.6@precise-edit", "klingai:kling-image@4.0",
                                "klingai:kling-image@o3", "krea:krea@3", "meta:muse@image-2", "minimax:h3@image",
                                "sourceful:riverflow-2.5@pro", "xai:grok-imagine@image-2.0"})

    def test_routing_offers_runware_where_its_models_fit(self):
        for task in ("generate", "edit", "remove", "outpaint", "instruct"):
            pool, chosen = cloud_route.options({"runware"}, task, "Replace the bench with a lamp")
            self.assertEqual(chosen, "runware", task)
            self.assertIn("runware", pool)
        # Behind the providers Automatic already used, so their choices stay as they were.
        self.assertEqual(cloud_route.options({"fal", "runware"}, "remove", "")[1], "fal")
        self.assertEqual(cloud_route.options({"magnific", "runware"}, "outpaint", "")[1], "magnific")
        self.assertEqual(cloud_route.options({"openai", "runware"}, "instruct", "Make it night")[1], "openai")
        self.assertEqual(cloud_route.options({"runware"}, "edit", "a", shape=(100, 500))[1], "local")
        # A whole-picture edit by Automatic goes to FLUX 3.1 Image; nothing runs on the computer instead.
        self.assertEqual(cloud_images.MODELS["runware", "instruct"], "FLUX 3.1 · best quality")
        self.assertEqual(cloud_route.options({"runware"}, "instruct", "x", shape=(100, 500))[1], "local")


class Logged(logging.Handler):
    """Every log record while it is open, at every level, formatted."""

    def __enter__(self):
        self.lines = []
        self.setLevel(logging.DEBUG)
        root = logging.getLogger()
        self.level_before = root.level
        root.addHandler(self)
        root.setLevel(logging.DEBUG)
        return self

    def __exit__(self, *exc):
        root = logging.getLogger()
        root.removeHandler(self)
        root.setLevel(self.level_before)

    def emit(self, record):
        self.lines.append(record.getMessage() + " " + str(record.args) + " " + str(record.exc_info))


def runware_reply(method, url, body):
    return 200, finished(body)


class Job(unittest.TestCase):
    """A real Service and CloudSettings; the editor in memory; Runware behind the fake opener."""

    SIZE = (320, 256)
    BOX = (80, 48, 240, 208)

    def build(self, *, automatic=False, images=True):
        stack = ExitStack()
        self.addCleanup(stack.close)
        profile = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.dict(os.environ, {env: "" for _, env in PROVIDERS.values()}))
        stack.enter_context(patch.dict(os.environ, {"RUNWARE_API_KEY": KEY}))
        self.wire = Wire(runware_reply)
        stack.enter_context(patch.object(cloud_http.urllib.request, "build_opener", lambda *_a: self.wire))
        stack.enter_context(patch.object(urllib.request.OpenerDirector, "open", Mock(side_effect=OSError("network"))))
        svc = self.svc = Service.__new__(Service)
        svc._warm = Mock()
        svc._thread = None
        svc._operation_lock = threading.Lock()
        svc.cloud = CloudSettings(profile)
        svc.configure_cloud({"enabled": True, "allow_images": images, "allow_automatic": automatic,
                             "providers": {"runware": {"enabled": True}}})
        svc.state = JobState(state="running")
        svc.layers = []
        svc.app = self.app = Mock()
        self.app.paths.temp = profile
        self.app.settings = SimpleNamespace(remote_fibo=True, hidden_models=[], fibo_source="studio")
        self.app.installed_models.return_value = []
        svc.bridge = self.bridge = Mock()
        self.image = PCImage(self.bridge, "test", 0)
        self.source = Image.new("RGBA", self.SIZE, "#b4b49c")
        ImageDraw.Draw(self.source).ellipse((84, 52, 236, 204), fill="#c41825")
        self.mask = Image.new("L", self.SIZE)
        self.mask.paste(255, self.BOX)
        self.bridge.active_image.return_value = self.image
        self.bridge._revision.return_value = 42
        self.bridge.history.return_value = ["Open"]
        self.bridge._read_snapshot.side_effect = lambda image: (self.source, self.mask)
        self.bridge._snapshot.side_effect = lambda image: PhotoCraftBridge._snapshot(self.bridge, image)
        self.bridge.finish.side_effect = self.finish
        self.local = PCLayer(None, "Local", Rect(0, 0, *self.SIZE), bytes(self.SIZE[0] * self.SIZE[1] * 4),
                             label="FIBO Edit")
        for name in ("_remove_auto", "_edit_auto", "_remove_with"):
            setattr(svc, name, Mock(return_value=[self.local]))
        svc._outpaint = Mock(return_value=None)
        return svc

    def finish(self, image):
        self.bridge.history.return_value = ["Open", "OpenFill"]
        self.bridge._revision.return_value = 43

    def test_a_picked_model_edits_and_says_what_it_cost(self):
        self.build()
        row = next(r for r in cloud_catalog.builtin() if r["id"] == "cloud:runware:runware:102@1")
        self.svc.cloud.set_model(row["id"], ["edit"])
        with Logged() as logged:
            self.svc.start("fill", {"model": row["id"], "prompt": "A glass bowl.", "variations": 1, "seed": -1})
            self.svc._thread.join(10)
        self.assertEqual(self.svc.state.state, "done", self.svc.state.message)
        (layer,) = self.svc.layers
        self.assertEqual(layer.label, "Runware · FLUX.1 Fill Dev · paid")
        self.assertIn("Used Runware (FLUX.1 Fill Dev), a paid service. It cost $0.0042.", self.svc.state.notices)
        self.assertEqual([c.url for c in self.wire.calls], [URL])
        everything = json.dumps([self.svc.state.notices, self.svc.state.message, self.svc.cloud.status()])
        self.assertNotIn(KEY, everything)
        self.assertNotIn(KEY, self.svc.cloud.path.read_text("utf-8"))
        self.assertNotIn(KEY, "\n".join(logged.lines))
        # The key went only to Runware's own host, in its Authorization header.
        self.assertEqual([c.headers.get("Authorization") for c in self.wire.calls], ["Bearer " + KEY])

    def test_automatic_may_choose_runware_and_names_it(self):
        self.build(automatic=True)
        self.svc._job("fill", {"model": AUTO_EDIT, "prompt": "Replace the apple with a glass sculpture."})
        self.assertEqual(self.svc.state.state, "done", self.svc.state.message)
        self.assertEqual([layer.label for layer in self.svc.layers], ["Made by Runware · paid"])
        self.assertIn("Automatic used Runware (FLUX.1 Fill Dev), a paid service. It cost $0.0042.",
                      self.svc.state.notices)
        self.assertEqual(cloud_jobs.automatic_providers(("runware",), "remove", ""), ("runware",))

    def test_without_the_send_pictures_switch_nothing_goes_to_runware(self):
        self.build(automatic=True, images=False)
        self.svc._job("fill", {"remove": True, "removal": AUTO_REMOVAL, "cast": False})
        self.assertEqual(self.svc.state.state, "done", self.svc.state.message)
        self.assertEqual(self.wire.calls, [])
        self.svc._remove_auto.assert_called_once()
        row = next(r for r in cloud_catalog.builtin() if r["id"] == "cloud:runware:bfl:flux@erase")
        self.svc.cloud.set_model(row["id"], ["remove"])
        with self.assertRaises(ValueError):
            self.svc.cloud.manual(row["id"], "remove")
        self.assertEqual(self.svc.cloud.choices("remove"), [])

    def test_generate_sends_only_words(self):
        self.build(automatic=True)
        self.bridge.active_image.return_value = None
        self.svc._job(generate.KIND, {"model": generate.AUTO, "width": 320, "height": 256,
                                      "prompt": "A still life by a window."})
        self.assertEqual(self.svc.state.state, "done", self.svc.state.message)
        (call,) = self.wire.calls
        self.assertNotIn("inputs", call.body[0])
        self.assertNotIn(b"data:image", call.raw)


if __name__ == "__main__":
    unittest.main()
