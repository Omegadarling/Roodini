# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Magnific's 0.51 models: their descriptions, the exact requests, reply parsing, polling, sizes and errors.

Offline: a fake client (unittest.mock.Mock) or the real cloud_http.Client with a fake opener. No key, no network.
Reply shapes are from the Magnific docs (docs.magnific.com, read 2026-12-20: magnific-api-v1-openapi.yaml and
magnific-api-v2-projects-openapi.yaml). ``Recorded`` holds the real
v1 replies of the live checks of 2026-12-20: Magnific One, Nano Banana 2.1 and Ideogram Edit.

"""

import base64
import io
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT.parent / "gimp-roodini")]
from roodini_photocraft import cloud_catalog, cloud_http, cloud_magnific, cloud_menu, outcome  # noqa: E402
from roodini_photocraft import cloud_models as cm  # noqa: E402

KEY = "offline-magnific-key"
SIZE = (832, 416)
HEADERS = {"x-magnific-api-key": KEY}
V1 = "https://api.magnific.com/v1/ai/"
V2 = "https://api.magnific.com/v2/"
DONE = "https://ai-statics.magnific.com/result.png"
COLOURS = ((200, 10, 10), (10, 200, 10), (10, 10, 200), (200, 200, 10), (10, 200, 200))


def model(path):
    found = cm.find("cloud:magnific:" + path)
    assert found is not None, path
    return found


def decoded(value):
    data = value.split(",", 1)[1] if value.startswith("data:") else value
    image = Image.open(io.BytesIO(base64.b64decode(data, validate=True)))
    image.load()
    return image


def task(status="COMPLETED", uid="8c1d2e3f-0000-4000-8000-00000000abcd", generated=(DONE,), **extra):
    # Reply shape from the v1 docs, 2026-12-20 (GET /v1/ai/<endpoint>/{task-id}: data.task_id, status, generated[]),
    # with one field Roodini does not read.
    return {"data": {"task_id": uid, "status": status, "generated": list(generated), "request_id": "r-1", **extra}}


def queued(uid="ab12CdE", status="queued"):
    # Reply shape from the v2 docs, 2026-12-20 (POST /v2/images/generate/<model>: 202 {"data": [{creation_id, status}],
    # "meta": {}}).
    return {"data": [{"creation_id": uid, "status": status}], "meta": {}}


def creation(status="completed", uid="ab12CdE", url="https://ai-statics.magnific.com/creation.png"):
    # Reply shape from the v2 docs, 2026-12-20 (GET /v2/creations/{creation_id}: data.creation_id, status, url).
    data = {"creation_id": uid, "status": status, "title": "harbour"}
    if status == "completed":
        data["url"] = url
    return {"data": data}


class Case(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.notes = []
        self.picture = Image.new("RGBA", SIZE, (90, 60, 40, 255))
        self.picture.paste((250, 250, 250, 255), (640, 0, SIZE[0], SIZE[1]))
        self.picture.info["exif"] = b"private"
        self.selection = Image.new("L", SIZE, 0)
        self.selection.paste(255, (100, 100, 300, 300))
        self.references = [Image.new("RGB", (300, 200), colour) for colour in COLOURS]
        self.drawn = Image.new("RGB", (1024, 512), "green")
        self.client.image.return_value = self.drawn

    def run_model(self, path, task, *, references=(), size=SIZE, prompt="A quiet harbour at dawn", picture=None,
                  selection=None):
        if task == "generate":
            picture = selection = None
        else:
            picture = picture if picture is not None else self.picture.resize(size)
            if task == "instruct":
                selection = None
            elif selection is None:
                selection = self.selection.resize(size)
        return cm.render(model(path), KEY, task, prompt, size, picture, selection, self.client,
                         references=references)

    def first(self):
        call = self.client.json.call_args_list[0]
        self.assertEqual(call.kwargs["headers"], HEADERS)
        return call.args[0], call.kwargs["data"]

    def polls(self):
        return [(c.args, c.kwargs) for c in self.client.json.call_args_list[1:]]

    def assert_no_key_outside_header(self):
        for call in self.client.json.call_args_list:
            self.assertNotIn(KEY, json.dumps(call.kwargs.get("data")))
            self.assertNotIn(KEY, call.args[0])
        self.assertNotIn(KEY, repr(self.client.image.call_args_list))


class Catalog(Case):
    NEW = {
        "magnific-one": (("generate",), {}, "white", ("generate",)),
        "text-to-image/nano-banana-2-1": (("generate", "instruct"), {"generate": 14, "instruct": 13}, "white",
                                          ("edit",)),
        "text-to-image/seedream-v5-pro": (("generate", "instruct"), {"generate": 10, "instruct": 9}, "white", ()),
        "text-to-image/gpt-image-2-5": (("generate", "instruct"), {"generate": 16, "instruct": 15}, "white", ()),
        "ideogram-image-edit": (("edit", "remove"), {"edit": 3}, "black", ("edit", "remove")),
        "image-expand/ideogram": (("outpaint",), {}, "white", ()),
        "image-expand/seedream-v4-5": (("outpaint",), {}, "white", ()),
        "v2/imagen-nano-banana-3": (("generate", "instruct"), {"generate": 6, "instruct": 5}, "white", ()),
        "v2/seedream-5-5": (("generate", "instruct"), {"generate": 6, "instruct": 5}, "white", ()),
        "v2/mystic-2-5": (("generate",), {}, "white", ()),
        "v2/mystic-2-5-flexible": (("generate",), {}, "white", ()),
        "v2/mystic-2-5-fluid": (("generate",), {}, "white", ()),
    }
    LIVE = ("magnific-one", "text-to-image/nano-banana-2-1", "ideogram-image-edit", "v2/seedream-5-5")
    OLD = ("mystic/realism", "mystic/super_real", "mystic/editorial_portraits", "mystic/fluid", "mystic/zen",
           "mystic/flexible", "image-expand/flux-pro")

    def test_every_new_model_is_described(self):
        models = {m.model: m for m in cloud_magnific.catalog()}
        self.assertEqual(set(models), set(self.NEW) | set(self.OLD))
        for path, (tasks, references, mask, on) in self.NEW.items():
            with self.subTest(path=path):
                found = models[path]
                self.assertEqual((found.tasks, dict(found.references), found.mask, found.default_on),
                                 (tasks, references, mask, on))
                self.assertTrue(found.price)
                # Checked live, 2026-12-20 and 2026-12-22: no note left; every other new model says what is not checked.
                self.assertEqual(not found.unconfirmed, path in self.LIVE)
                self.assertTrue(found.sends_pictures)
        self.assertEqual(models["mystic/realism"].references, {"generate": 1})
        self.assertEqual(models["image-expand/flux-pro"].default_on, ("outpaint",))

    def test_the_models_of_0_50_keep_their_tasks_and_automatic(self):
        for path in self.OLD:
            self.assertEqual(model(path).tasks, ("outpaint",) if "expand" in path else ("generate",))
        self.assertEqual(cloud_magnific.AUTOMATIC, {"generate": "mystic/realism", "outpaint": "image-expand/flux-pro"})

    def test_best_of_is_short(self):
        for tool in cm.TOOLS:
            on = [m.model for m in cloud_magnific.catalog() if tool in m.default_on]
            self.assertLessEqual(len(on), 2, tool)
            self.assertTrue(on, tool)
        # Edit's two: one inside a selection, one for the whole picture.
        edit = [m for m in cloud_magnific.catalog() if "edit" in m.default_on]
        self.assertEqual({t for m in edit for t in m.tasks if t in ("edit", "instruct")}, {"edit", "instruct"})

    def test_rows_round_trip_and_menus_show_the_best_of(self):
        for found in cloud_magnific.catalog():
            row = found.row()
            self.assertEqual(cloud_catalog.validate(json.loads(json.dumps(row))), row)
        with tempfile.TemporaryDirectory() as folder:
            rows = {row["id"]: row for row in cloud_menu.CloudMenu(folder).status()}
        for path, (_tasks, _refs, _mask, on) in self.NEW.items():
            self.assertEqual(rows["cloud:magnific:" + path]["modes"], list(on), path)
        self.assertEqual(rows["cloud:magnific:image-expand/flux-pro"]["modes"], ["outpaint"])
        self.assertEqual(rows["cloud:magnific:mystic/realism"]["modes"], [])


class MagnificOne(Case):
    def test_generate(self):
        self.client.json.side_effect = [task("CREATED"), task("IN_PROGRESS"), task()]
        self.assertEqual(self.run_model("magnific-one", "generate").size, SIZE)
        url, body = self.first()
        self.assertEqual(url, V1 + "magnific-one")
        self.assertEqual(body, {"mode": "quality", "quality": "high", "resolution": "1k", "aspect_ratio": "2:1",
                                "prompt": "A quiet harbour at dawn"})
        for args, kwargs in self.polls():
            self.assertEqual(args, (V1 + "magnific-one/8c1d2e3f-0000-4000-8000-00000000abcd",))
            self.assertEqual(kwargs, {"headers": HEADERS})
        self.assertEqual(self.client.pause.call_count, 2)
        self.assertEqual(self.client.image.call_args.args, (DONE,))
        self.assertEqual(self.client.image.call_args.kwargs["hosts"], cloud_magnific.RESULT_HOSTS)
        self.assertEqual(self.client.notes, [])  # 832 x 416 is 2:1 exactly
        self.assert_no_key_outside_header()

    def test_sizes_are_rounded_to_its_ratios_and_tiers(self):
        self.client.json.return_value = task()
        self.client.image.return_value = Image.new("RGB", (2048, 1365))
        self.assertEqual(self.run_model("magnific-one", "generate", size=(2400, 1640)).size, (2400, 1640))
        _url, body = self.first()
        self.assertEqual((body["aspect_ratio"], body["resolution"]), ("3:2", "2k"))
        self.assertEqual(self.client.notes, ["Magnific draws set shapes, so it drew 3:2; Roodini fitted the result "
                                             "to 2400 × 1640."])
        with self.assertRaisesRegex(ValueError, "elongated"):
            self.run_model("magnific-one", "generate", size=(1300, 400))

    def test_takes_no_references(self):
        with self.assertRaisesRegex(ValueError, "no reference pictures"):
            self.run_model("magnific-one", "generate", references=self.references[:1])
        self.assertEqual(self.client.mock_calls, [])


class NanoBanana21(Case):
    PATH = "text-to-image/nano-banana-2-1"

    def test_generate_with_references_in_order(self):
        self.client.json.return_value = task()
        self.run_model(self.PATH, "generate", references=self.references[:3])
        url, body = self.first()
        self.assertEqual(url, V1 + self.PATH)
        self.assertEqual((body["resolution"], body["aspect_ratio"]), ("1K", "16:9"))
        self.assertEqual([item["mime_type"] for item in body["reference_images"]], ["image/png"] * 3)
        sent = [decoded(item["image"]) for item in body["reference_images"]]
        self.assertEqual([image.getpixel((5, 5)) for image in sent], list(COLOURS[:3]))
        self.assertEqual(sent[0].size, (300, 200))
        self.assertEqual(self.polls(), [])  # COMPLETED at once: no poll
        self.assertEqual(self.client.notes, ["Magnific draws set shapes, so it drew 16:9; Roodini fitted the result "
                                             "to 832 × 416."])

    def test_generate_without_references_sends_none(self):
        self.client.json.return_value = task()
        self.run_model(self.PATH, "generate")
        self.assertNotIn("reference_images", self.first()[1])

    def test_whole_picture_edit_sends_the_canvas_first_and_no_mask(self):
        self.client.json.return_value = task()
        self.client.image.return_value = Image.new("RGB", (1024, 512), "blue")
        result = self.run_model(self.PATH, "instruct", references=self.references[:2], prompt="Make it night")
        self.assertEqual(result.size, SIZE)
        _url, body = self.first()
        self.assertEqual(body["aspect_ratio"], "auto")
        self.assertEqual(body["prompt"], "Make it night")
        self.assertNotIn("mask", json.dumps(sorted(body)))
        sent = [decoded(item["image"]) for item in body["reference_images"]]
        self.assertEqual(len(sent), 3)
        self.assertEqual(sent[0].size, SIZE)
        self.assertEqual(sent[0].getpixel((700, 10)), (250, 250, 250))
        self.assertNotIn("exif", sent[0].info)
        self.assertEqual([image.getpixel((5, 5)) for image in sent[1:]], list(COLOURS[:2]))
        self.assertEqual(self.client.notes, [])

    def test_a_whole_picture_edit_of_another_shape_is_cropped_and_said(self):
        self.client.json.return_value = task()
        self.client.image.return_value = Image.new("RGB", (1024, 1024), "blue")
        self.assertEqual(self.run_model(self.PATH, "instruct").size, SIZE)
        self.assertEqual(self.client.notes, ["Magnific changed the picture's shape, so Roodini cropped the result "
                                             "to fit it."])

    def test_reference_limits_are_kept_before_anything_is_sent(self):
        many = self.references * 3
        with self.assertRaisesRegex(ValueError, "takes 14 references"):
            self.run_model(self.PATH, "generate", references=many)
        with self.assertRaisesRegex(ValueError, "takes 13 references"):
            self.run_model(self.PATH, "instruct", references=many[:14])
        with self.assertRaises(ValueError):
            self.run_model(self.PATH, "edit")
        self.assertEqual(self.client.mock_calls, [])

    def test_many_references_stay_inside_one_request(self):
        self.client.json.return_value = task()
        big = [Image.new("RGB", (3000, 2000), COLOURS[n % 5]) for n in range(14)]
        self.run_model(self.PATH, "generate", references=big)
        body = self.first()[1]
        self.assertLess(len(json.dumps(body)), cloud_http.MAX_JSON)
        for item in body["reference_images"]:
            width, height = decoded(item["image"]).size
            self.assertLessEqual(width * height, 12 * 1024 * 1024 / 14 + 4000)
            self.assertAlmostEqual(width / height, 1.5, delta=0.01)


class Seedream5Pro(Case):
    PATH = "text-to-image/seedream-v5-pro"

    def test_generate_takes_named_ratios(self):
        self.client.json.return_value = task()
        self.run_model(self.PATH, "generate", size=(1600, 900))
        url, body = self.first()
        self.assertEqual(url, V1 + self.PATH)
        self.assertEqual(body, {"resolution": "1.5k", "aspect_ratio": "widescreen_16_9",
                                "prompt": "A quiet harbour at dawn"})

    def test_references_and_whole_picture_edits_go_to_its_edit_endpoint(self):
        self.client.json.side_effect = [task("IN_PROGRESS", uid="t-1"), task(uid="t-1")]
        self.client.image.return_value = Image.new("RGB", (2048, 1024))
        self.run_model(self.PATH, "instruct", references=self.references[:1], size=(2400, 1200))
        url, body = self.first()
        self.assertEqual(url, V1 + self.PATH + "-edit")
        self.assertEqual(self.polls()[0][0], (V1 + self.PATH + "-edit/t-1",))
        self.assertEqual((body["resolution"], body["aspect_ratio"]), ("2k", "widescreen_16_9"))
        canvas, reference = (decoded(item) for item in body["reference_images"])
        self.assertAlmostEqual(canvas.width / canvas.height, 2, delta=0.01)
        self.assertLessEqual(canvas.width * canvas.height, 1.6 * 1024 * 1024 + 4000)
        self.assertEqual(reference.getpixel((1, 1)), COLOURS[0])
        # Seedream draws only its named shapes: 2:1 was asked as 16:9 and fitted, and the note says so.
        self.assertEqual(self.client.notes, ["Magnific draws set shapes, so it drew 16:9; Roodini fitted the result "
                                             "to 2400 × 1200."])

    def test_generate_with_references(self):
        self.client.json.return_value = task()
        self.run_model(self.PATH, "generate", references=self.references[:2])
        url, body = self.first()
        self.assertEqual(url, V1 + self.PATH + "-edit")
        self.assertEqual([decoded(item).getpixel((0, 0)) for item in body["reference_images"]], list(COLOURS[:2]))


class GptImage25(Case):
    PATH = "text-to-image/gpt-image-2-5"

    def test_generate(self):
        self.client.json.return_value = task()
        self.run_model(self.PATH, "generate")
        url, body = self.first()
        self.assertEqual(url, V1 + self.PATH)
        self.assertEqual(body, {"quality": "medium", "output_format": "png", "num_images": 1, "variant": "flare",
                                "resolution": "1k", "aspect_ratio": "horizontal_2_1",
                                "prompt": "A quiet harbour at dawn"})

    def test_generate_with_references_uses_its_edit_endpoint(self):
        self.client.json.return_value = task()
        self.run_model(self.PATH, "generate", references=self.references)
        url, body = self.first()
        self.assertEqual(url, V1 + self.PATH + "-edit")
        self.assertEqual((body["variant"], body["aspect_ratio"]), ("flare", "horizontal_2_1"))
        self.assertEqual(len(body["reference_images"]), 5)

    def test_whole_picture_edit(self):
        self.client.json.return_value = task()
        self.run_model(self.PATH, "instruct", references=self.references[:1], prompt="Add snow")
        url, body = self.first()
        self.assertEqual(url, V1 + self.PATH + "-edit")
        self.assertEqual((body["variant"], body["resolution"], body["aspect_ratio"]), ("sunburst", "1k", "auto"))
        self.assertEqual(decoded(body["reference_images"][0]).size, SIZE)
        self.assertEqual(decoded(body["reference_images"][1]).getpixel((0, 0)), COLOURS[0])
        with self.assertRaisesRegex(ValueError, "takes 15 references"):
            self.run_model(self.PATH, "instruct", references=self.references * 4)


class IdeogramEdit(Case):
    PATH = "ideogram-image-edit"

    def test_edit_sends_a_black_mask_where_the_selection_is(self):
        self.client.json.return_value = task()
        self.client.image.return_value = Image.new("RGB", (1152, 576))
        soft = self.selection.copy()
        soft.paste(40, (300, 100, 310, 300))  # a partly selected edge is still edited
        self.assertEqual(self.run_model(self.PATH, "edit", selection=soft, prompt="A red boat").size, SIZE)
        url, body = self.first()
        self.assertEqual(url, V1 + self.PATH)
        self.assertEqual((body["prompt"], body["magic_prompt"], body["rendering_speed"]), ("A red boat", "OFF",
                                                                                          "DEFAULT"))
        image, mask = decoded(body["image"]), decoded(body["mask"])
        self.assertEqual(image.size, mask.size)
        self.assertEqual(image.size, cm.FREE.frame(SIZE))
        sx, sy = image.width / SIZE[0], image.height / SIZE[1]
        self.assertEqual(mask.getpixel((int(200 * sx), int(200 * sy))), 0)  # black: edit
        self.assertEqual(mask.getpixel((int(305 * sx), int(200 * sy))), 0)
        self.assertEqual(mask.getpixel((int(600 * sx), int(50 * sy))), 255)  # white: keep
        self.assertNotIn("exif", image.info)
        self.assertNotIn("style_reference_images", body)
        self.assertEqual(self.polls(), [])

    def test_style_references(self):
        self.client.json.return_value = task()
        self.run_model(self.PATH, "edit", references=[Image.new("RGB", (3000, 3000), c) for c in COLOURS[:3]])
        sent = [decoded(item) for item in self.first()[1]["style_reference_images"]]
        self.assertEqual([image.getpixel((0, 0)) for image in sent], list(COLOURS[:3]))
        self.assertTrue(all(image.width * image.height <= 0.5 * 1024 * 1024 + 2000 for image in sent))
        self.assertLess(sum(len(item) for item in self.first()[1]["style_reference_images"]), 10_000_000)
        with self.assertRaisesRegex(ValueError, "takes 3 references"):
            self.run_model(self.PATH, "edit", references=self.references[:4])

    def test_remove_says_what_to_do(self):
        self.client.json.return_value = task()
        self.run_model(self.PATH, "remove", prompt="Remove the selected object completely.")
        self.assertEqual(self.first()[1]["prompt"], "Remove the selected object completely.")
        self.client.json.reset_mock()
        self.run_model(self.PATH, "remove", prompt="")
        self.assertEqual(self.first()[1]["prompt"], cloud_magnific._REMOVE)
        self.client.reset_mock()
        with self.assertRaisesRegex(ValueError, "no reference pictures"):
            self.run_model(self.PATH, "remove", references=self.references[:1])
        self.assertEqual(self.client.mock_calls, [])

    def test_a_result_of_another_shape_is_refused(self):
        self.client.json.return_value = task()
        self.client.image.return_value = Image.new("RGB", (1024, 1024))
        with self.assertRaisesRegex(ValueError, "proportions"):
            self.run_model(self.PATH, "edit")


class Expand(Case):
    def setUp(self):
        super().setUp()
        self.selection = Image.new("L", SIZE, 0)
        self.selection.paste(255, (640, 0, SIZE[0], SIZE[1]))

    def test_ideogram_and_seedream_take_the_kept_rectangle_and_all_four_sides(self):
        for path in ("image-expand/ideogram", "image-expand/seedream-v4-5"):
            with self.subTest(path=path):
                self.client.json.reset_mock()
                self.client.json.return_value = task()
                self.client.image.return_value = Image.new("RGB", (1472, 736))
                self.assertEqual(self.run_model(path, "outpaint", prompt="Continue the beach").size, SIZE)
                url, body = self.first()
                self.assertEqual(url, V1 + path)
                self.assertEqual([body[k] for k in ("left", "top", "right", "bottom")], [0, 0, 192, 0])
                self.assertEqual(decoded(body["image"]).size, (640, 416))
                self.assertEqual(body["prompt"], "Continue the beach")

    def test_a_large_canvas_is_made_smaller_first(self):
        size = (4000, 2000)
        selection = Image.new("L", size, 0)
        selection.paste(255, (3000, 0, 4000, 2000))
        self.client.json.return_value = task()
        self.client.image.return_value = Image.new("RGB", (1440, 720))
        result = self.run_model("image-expand/ideogram", "outpaint", size=size, selection=selection,
                                picture=Image.new("RGBA", size, "grey"))
        self.assertEqual(result.size, size)
        body = self.first()[1]
        width, height = decoded(body["image"]).size
        total = (width + body["left"] + body["right"]) * (height + body["top"] + body["bottom"])
        self.assertLessEqual(total, 2 * 1024 * 1024 + 4000)
        self.assertAlmostEqual((width + body["right"]) / height, 2, delta=0.01)
        self.assertAlmostEqual(body["right"] / (width + body["right"]), 0.25, delta=0.01)

    def test_flux_pro_expand_is_unchanged(self):
        self.client.json.return_value = task()
        self.run_model("image-expand/flux-pro", "outpaint")
        url, body = self.first()
        self.assertEqual(url, V1 + "image-expand/flux-pro")
        self.assertEqual(sorted(body), ["bottom", "image", "left", "prompt", "right", "top"])


class Mystic(Case):
    def test_one_style_reference(self):
        self.client.json.return_value = task()
        self.run_model("mystic/zen", "generate", references=self.references[:1])
        url, body = self.first()
        self.assertEqual(url, V1 + "mystic")
        self.assertEqual(decoded(body["style_reference"]).getpixel((0, 0)), COLOURS[0])
        self.assertEqual((body["model"], body["aspect_ratio"], body["resolution"]), ("zen", "horizontal_2_1", "1k"))
        with self.assertRaisesRegex(ValueError, "takes 1 reference"):
            self.run_model("mystic/zen", "generate", references=self.references[:2])

    def test_without_references_mystic_sends_what_0_50_sent(self):
        self.client.json.return_value = task()
        self.run_model("mystic/realism", "generate")
        self.assertEqual(self.first()[1], {"model": "realism", "aspect_ratio": "horizontal_2_1", "resolution": "1k",
                                           "prompt": "A quiet harbour at dawn"})


class ApiV2(Case):
    def test_nano_banana_3_generate_with_references(self):
        self.client.json.side_effect = [queued(), creation("processing"), creation()]
        self.assertEqual(self.run_model("v2/imagen-nano-banana-3", "generate",
                                        references=self.references[:2]).size, SIZE)
        url, body = self.first()
        self.assertEqual(url, V2 + "images/generate/imagen-nano-banana-3")
        self.assertEqual((body["count"], body["aspect_ratio"], body["resolution"]), (1, "16:9", "1k"))
        self.assertEqual([item["type"] for item in body["references"]], ["image", "image"])
        self.assertTrue(all(item["base64"].startswith("data:image/png;base64,") for item in body["references"]))
        self.assertEqual([decoded(item["base64"]).getpixel((0, 0)) for item in body["references"]],
                         list(COLOURS[:2]))
        self.assertEqual([args for args, _ in self.polls()], [(V2 + "creations/ab12CdE",)] * 2)
        self.assertEqual([kwargs for _, kwargs in self.polls()], [{"headers": HEADERS}] * 2)
        self.assertEqual(self.client.image.call_args.args, ("https://ai-statics.magnific.com/creation.png",))
        self.assertEqual(self.client.image.call_args.kwargs["hosts"], cloud_magnific.RESULT_HOSTS_V2)
        self.assert_no_key_outside_header()

    def test_whole_picture_edit_and_limits(self):
        self.client.json.side_effect = [{"data": [{"creation_id": "ab12CdE", "status": "completed",
                                                   "url": "https://ai-statics.magnific.com/creation.png"}],
                                         "meta": {}}]
        self.run_model("v2/seedream-5-5", "instruct", references=self.references[:1])
        url, body = self.first()
        self.assertEqual(url, V2 + "images/generate/seedream-5-5")
        self.assertEqual(body["aspect_ratio"], "auto")
        self.assertEqual(decoded(body["references"][0]["base64"]).size, SIZE)
        self.assertEqual(len(body["references"]), 2)
        self.client.reset_mock()
        with self.assertRaisesRegex(ValueError, "takes 5 references"):
            self.run_model("v2/imagen-nano-banana-3", "instruct", references=self.references + self.references[:1])
        self.assertEqual(self.client.mock_calls, [])

    def test_a_picture_squeezed_into_a_set_shape_is_stretched_back(self):
        # Seedream 5.5 answered a 2:1 canvas at 16:9 with the whole picture squeezed in (live check, 2026-12-22).
        done = {"data": [{"creation_id": "ab12CdE", "status": "completed", "url": "https://pikaso.cdnpk.net/x.png"}]}
        drawn = Image.new("RGBA", (1376, 768), "green")
        drawn.paste((255, 0, 0, 255), (0, 0, 1376, 38))  # a band along the top edge: cropping would cut it off
        for path, kept in (("v2/seedream-5-5", True), ("v2/imagen-nano-banana-3", False)):
            with self.subTest(path=path):
                self.client.notes = []
                self.client.json.side_effect = [done]
                self.client.image.side_effect, self.client.image.return_value = None, drawn
                result = cm.render(model(path), KEY, "instruct", "Make it night", (832, 416),
                                   Image.new("RGB", (832, 416), "blue"), None, self.client)
                self.assertEqual(result.size, (832, 416))
                self.assertEqual(result.getpixel((400, 4))[0] > 200, kept)
                self.assertIn("stretched the result back" if kept else "cropped the result", self.client.notes[0])

    def test_mystic_2_5_has_no_resolution(self):
        self.client.json.side_effect = [queued(), creation()]
        self.run_model("v2/mystic-2-5-fluid", "generate", size=(900, 1200))
        url, body = self.first()
        self.assertEqual(url, V2 + "images/generate/mystic-2-5-fluid")
        self.assertEqual(body, {"count": 1, "aspect_ratio": "3:4", "prompt": "A quiet harbour at dawn"})

    def test_failed_and_strange_creations_end_without_a_retry(self):
        for replies, polls in (([queued(), creation("failed")], 1),
                               ([queued(uid="../../account")], 0),
                               ([queued(), creation(uid="another")], 1),
                               ([{"data": []}], 0)):
            self.client.reset_mock()
            self.client.json.side_effect = replies
            with self.assertRaisesRegex(ValueError, "^No usable cloud image was returned"):
                self.run_model("v2/imagen-nano-banana-3", "generate")
            self.assertEqual(self.client.json.call_count, 1 + polls)
            self.client.image.assert_not_called()

    def test_cancel_stops_polling(self):
        self.client.json.return_value = queued()
        self.client.pause.side_effect = InterruptedError
        with self.assertRaises(InterruptedError):
            self.run_model("v2/mystic-2-5", "generate")
        self.client.json.assert_called_once()

    def test_real_client_keeps_the_key_on_the_api_host(self):
        client = cloud_http.Client("magnific", lambda: None)
        client.opener = Mock()
        picture = io.BytesIO()
        Image.new("RGB", (1024, 448), "#204060").save(picture, "PNG")
        answers = [json.dumps(queued()).encode(),
                   json.dumps(creation(url="https://cdn.freepik.com/creations/ab12CdE.png")).encode(),
                   picture.getvalue()]
        client.opener.open.side_effect = [io.BytesIO(a) for a in answers]
        client.pause = Mock()
        result = cm.render(model("v2/imagen-nano-banana-3"), KEY, "generate", "harbour", SIZE, None, None, client)
        self.assertEqual(result.size, SIZE)
        post, poll, download = (c.args[0] for c in client.opener.open.call_args_list)
        self.assertEqual((post.full_url, post.get_method()), (V2 + "images/generate/imagen-nano-banana-3", "POST"))
        self.assertEqual(post.get_header("X-magnific-api-key"), KEY)
        self.assertEqual((poll.full_url, poll.get_method()), (V2 + "creations/ab12CdE", "GET"))
        self.assertEqual(download.full_url, "https://cdn.freepik.com/creations/ab12CdE.png")
        self.assertIsNone(download.get_header("X-magnific-api-key"))
        self.assertNotIn(KEY.encode(), post.data)

    def test_a_result_on_another_host_is_never_fetched(self):
        client = cloud_http.Client("magnific", lambda: None)
        client.opener = Mock()
        answers = [queued(), creation(url="https://cdn.freepik.com.example.invalid/x.png")]
        client.opener.open.side_effect = [io.BytesIO(json.dumps(a).encode()) for a in answers]
        client.pause = Mock()
        with self.assertRaisesRegex(cloud_http.CloudError, "Unexpected result host"):
            cm.render(model("v2/seedream-5-5"), KEY, "generate", "harbour", SIZE, None, None, client)
        self.assertEqual(client.opener.open.call_count, 2)


class Recorded(Case):
    """The v1 replies of the live checks of 2026-12-20 (calls 17 to 54) through the real Client:
    the task id and statuses as sent, the signed result link replaced by a plain one on the same host, one field
    Roodini does not read added. Every task's picture was on cdn-magnific.freepik.com, which 0.51 first allowed."""

    UID = "22070057-4da0-43aa-9331-4d67215d9d6c"
    DONE = "https://cdn-magnific.freepik.com/result.png"

    def reply(self, status):
        return {"data": {"task_id": self.UID, "status": status, "error": None,
                         "generated": [self.DONE] if status == "COMPLETED" else [], "unknown": 1}}

    def live(self, path, task, size, drawn, **kw):
        client = cloud_http.Client("magnific", lambda: None)
        client.opener = Mock()
        picture = io.BytesIO()
        Image.new("RGB", drawn, "#204060").save(picture, "PNG")
        answers = [self.reply(s) for s in ("CREATED", "IN_PROGRESS", "IN_PROGRESS", "COMPLETED")]
        client.opener.open.side_effect = [io.BytesIO(json.dumps(a).encode()) for a in answers] + \
            [io.BytesIO(picture.getvalue())]
        client.pause = Mock()
        self.client = client
        result = self.run_model(path, task, size=size, **kw)
        self.assertEqual(result.size, size)
        post, *polls, download = (c.args[0] for c in client.opener.open.call_args_list)
        self.assertEqual((post.full_url, post.get_method()), (V1 + path, "POST"))
        self.assertEqual([(p.full_url, p.get_method()) for p in polls], [(V1 + path + "/" + self.UID, "GET")] * 3)
        self.assertEqual(download.full_url, self.DONE)
        self.assertIsNone(download.get_header("X-magnific-api-key"))
        self.assertNotIn(KEY.encode(), post.data)
        return json.loads(post.data), client

    def test_magnific_one(self):
        # Asked 2:1 at 1k: drawn at 1536 x 768.
        body, client = self.live("magnific-one", "generate", (832, 416), (1536, 768))
        self.assertEqual((body["aspect_ratio"], body["resolution"]), ("2:1", "1k"))
        self.assertEqual(client.notes, [])

    def test_nano_banana_2_1_whole_picture_edit_keeps_the_shape(self):
        # The 832 x 416 canvas as the one inline reference with "auto": drawn at 1440 x 720, the same 2:1.
        body, client = self.live("text-to-image/nano-banana-2-1", "instruct", (832, 416), (1440, 720),
                                 prompt="make it night")
        self.assertEqual(body["aspect_ratio"], "auto")
        self.assertEqual([decoded(r["image"]).size for r in body["reference_images"]], [(832, 416)])
        self.assertEqual(client.notes, [])

    def test_ideogram_edit_changes_the_black_of_its_mask_at_the_pictures_size(self):
        # Sent black where the selection was: it changed only there (mean change 78 inside, 0.5 outside) and answered
        # the 1024 x 1024 picture at 1024 x 1024; the style reference was accepted.
        selection = Image.new("L", (1024, 1024), 0)
        selection.paste(255, (600, 120, 860, 380))
        body, _client = self.live("ideogram-image-edit", "edit", (1024, 1024), (1024, 1024),
                                  picture=Image.new("RGB", (1024, 1024), "#6090c0"), selection=selection,
                                  references=[Image.new("RGB", (512, 512), "red")])
        mask = decoded(body["mask"])
        self.assertEqual((mask.size, mask.getpixel((700, 200)), mask.getpixel((50, 50))), ((1024, 1024), 0, 255))
        self.assertEqual(len(body["style_reference_images"]), 1)

    def test_the_result_host_is_allowed_for_v1_and_v2(self):
        self.assertIn("cdn-magnific.freepik.com", cloud_magnific.RESULT_HOSTS)
        self.assertIn("cdn-magnific.freepik.com", cloud_magnific.RESULT_HOSTS_V2)
        self.assertIn("pikaso.cdnpk.net", cloud_magnific.RESULT_HOSTS_V2)  # API v2, live check of 2026-12-22
        self.assertNotIn("pikaso.cdnpk.net", cloud_magnific.RESULT_HOSTS)
        # Prices from Magnific's credit list (GET /v2/credit-prices, 2026-12-20).
        self.assertTrue(model("magnific-one").price.startswith("325 Magnific credits at 1K"))
        self.assertTrue(model("mystic/realism").price.startswith("50 Magnific credits"))


class Errors(Case):
    def test_moderation_is_said_plainly(self):
        self.client.json.side_effect = cloud_http.CloudError("Provider returned HTTP 451.")
        with self.assertRaises(cloud_http.CloudError) as caught:
            self.run_model("v2/imagen-nano-banana-3", "generate")
        said = outcome.cloud("Magnific", "Nano Banana 3", str(caught.exception))
        self.assertTrue(str(said).startswith("Magnific refused the prompt as sensitive."), str(said))
        self.client.json.assert_called_once()

    def test_a_flagged_v1_picture_is_not_downloaded(self):
        for flagged in ([True], True):
            self.client.reset_mock()
            self.client.json.return_value = task(has_nsfw=flagged)
            with self.assertRaisesRegex(cloud_http.CloudError, "as sensitive"):
                self.run_model("magnific-one", "generate")
            self.client.image.assert_not_called()

    def test_failed_tasks_and_provider_errors_are_not_retried(self):
        self.client.json.return_value = task("FAILED")
        with self.assertRaisesRegex(ValueError, "^No usable cloud image was returned"):
            self.run_model("text-to-image/gpt-image-2-5", "generate")
        self.client.json.assert_called_once()
        for status, words in ((401, "did not accept your key"), (402, "needs credit"), (429, "limiting requests")):
            self.client.reset_mock()
            self.client.json.side_effect = cloud_http.CloudError(f"Provider returned HTTP {status}.")
            with self.assertRaises(cloud_http.CloudError) as caught:
                self.run_model("ideogram-image-edit", "edit")
            self.assertIn(words, str(outcome.cloud("Magnific", "Ideogram Edit", str(caught.exception))))
            self.client.json.assert_called_once()

    def test_task_ids_from_replies_are_checked(self):
        self.client.json.return_value = task("IN_PROGRESS", uid="../../other")
        with self.assertRaises(ValueError):
            self.run_model("text-to-image/nano-banana-2-1", "generate")
        self.client.json.assert_called_once()
        self.client.image.assert_not_called()

    def test_polling_ends_at_its_limit(self):
        self.client.json.return_value = task("IN_PROGRESS")
        with self.assertRaises(ValueError):
            self.run_model("magnific-one", "generate")
        self.assertEqual(self.client.json.call_count, 86)
        self.assertEqual(self.client.pause.call_count, 85)


class SizeRules(unittest.TestCase):
    def test_each_ratio_model_chooses_a_listed_ratio_near_the_canvas(self):
        for found in cloud_magnific.catalog():
            if found.size.kind != "ratios":
                continue
            for size in ((832, 416), (1024, 1024), (900, 1600), (2400, 1000), (600, 900)):
                with self.subTest(model=found.model, size=size):
                    shape = found.size.ratio(size)
                    self.assertIn(shape, found.size.ratios)
                    a, b = map(float, shape.split(":"))
                    self.assertLess(abs(math.log(size[0] * b / (size[1] * a))), 0.35)


if __name__ == "__main__":
    unittest.main()
