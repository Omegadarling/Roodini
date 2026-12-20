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
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT.parent / "gimp-roodini")]

from roodini_photocraft import (  # noqa: E402
    cloud_catalog,
    cloud_http,
    cloud_images,
    cloud_jobs,
    cloud_route,
    cloud_runware,
    generate,
    outcome,
)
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
        self.assertEqual((task["model"], task["strength"], task["outputType"]), ("runware:102@1", 0.8, "base64Data"))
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


class Catalog(unittest.TestCase):
    def test_rows_and_tasks(self):
        rows = {r["id"]: r for r in cloud_catalog.builtin() if r["provider"] == "runware"}
        self.assertEqual({k: v["tasks"] for k, v in rows.items()}, {
            "cloud:runware:runware:101@1": ["generate"],
            "cloud:runware:bfl:flux@3-image-klein": ["generate"],
            "cloud:runware:runware:102@1": ["edit", "outpaint"],
            "cloud:runware:bfl:flux@erase": ["remove"],
        })
        for row in rows.values():
            self.assertEqual(cloud_catalog.validate(row), row)
        self.assertEqual((cloud_runware.GENERATE, cloud_runware.FILL, cloud_runware.ERASE),
                         ("runware:101@1", "runware:102@1", "bfl:flux@erase"))
        self.assertEqual(PROVIDERS["runware"], ("Runware", "RUNWARE_API_KEY"))
        self.assertIn("runware", cloud_images.SENDS_PICTURES)
        self.assertEqual(SENDS["runware"], "Sends your prompt, and the picture and selection when you allow sending "
                                           "them.")
        self.assertEqual(cloud_http.HOSTS["runware"], "api.runware.ai")

    def test_routing_offers_runware_where_its_models_fit(self):
        for task in ("generate", "edit", "remove", "outpaint"):
            pool, chosen = cloud_route.options({"runware"}, task, "Replace the bench with a lamp")
            self.assertEqual(chosen, "runware", task)
            self.assertIn("runware", pool)
        # Behind the providers Automatic already used, so their choices stay as they were.
        self.assertEqual(cloud_route.options({"fal", "runware"}, "remove", "")[1], "fal")
        self.assertEqual(cloud_route.options({"magnific", "runware"}, "outpaint", "")[1], "magnific")
        self.assertEqual(cloud_route.options({"runware"}, "edit", "a", shape=(100, 500))[1], "local")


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
