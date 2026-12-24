# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""fal.ai's 0.51 models: the exact request of each model and task, its reply, errors and the best-of defaults.

Offline: a fake client, or the real cloud_http.Client with a fake opener. No key, no network, no paid call. The reply
shapes are from each endpoint's public schema (fal.ai/api/openapi/queue/openapi.json?endpoint_id=..., read
2026-12-20); ``Recorded`` holds the real replies of the live checks of 2026-12-20.
"""

import base64
import io
import json
import math
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT.parent / "gimp-roodini")]
try:
    from roodini_photocraft import cloud_fal, cloud_images, cloud_jobs, cloud_route
    from roodini_photocraft import cloud_models as cm
    from roodini_photocraft.cloud_http import Client, CloudError
finally:
    del sys.path[:3]

KEY = "offline-placeholder"
SIZE = (832, 416)
PROMPT = "A quiet harbour at dawn"
# Reply shape from the fal schemas, 2026-12-20 (``images[0].url``; with sync_mode the url is a data URI), as the live
# checks of 2026-12-20 confirmed (``Recorded``). The extra field stands for anything else a reply carries.
REPLY = {"images": [{"url": "data:image/png;base64,AA==", "content_type": "image/png"}], "unknown": 1}
# Single-picture endpoints (Ideogram Object Removal, Pixelcut, Bria): ``image.url``. Schemas, 2026-12-20.
SINGLE = {"image": {"url": "data:image/png;base64,AA=="}, "seed": 7}


def decoded(uri):
    assert uri.startswith("data:image/png;base64,"), uri[:40]
    image = Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1], validate=True)))
    image.load()
    return image


def ratio_size(shape, area=1024 * 1024):
    a, b = map(float, shape.split(":"))
    return round(math.sqrt(area * a / b)), round(math.sqrt(area * b / a))


class Fal:
    """A fake cloud_http.Client: records each call and draws at the size the request asks for, as fal would."""

    def __init__(self, reply=None, draw=None):
        self.calls, self.images, self.notes, self.cost = [], [], [], None
        self.reply = REPLY if reply is None else reply
        self.draw = draw

    def json(self, url, *, headers=None, data=None):
        self.calls.append((url, dict(headers or {}), data))
        return self.reply

    def image(self, value, *, hosts=()):
        self.images.append((value, tuple(hosts)))
        body = self.calls[-1][2]
        if self.draw:
            return self.draw(body)
        return Image.new("RGBA", self.shape(body), (10, 200, 30, 255))

    @staticmethod
    def shape(body):
        if isinstance(body.get("image_size"), dict):
            return body["image_size"]["width"], body["image_size"]["height"]
        if body.get("canvas_size"):
            return tuple(body["canvas_size"])
        if isinstance(body.get("aspect_ratio"), str) and body["aspect_ratio"] != "auto":
            return ratio_size(body["aspect_ratio"])
        first = body.get("image_url") or (body.get("image_urls") or [None])[0]
        w, h = decoded(first).size
        left, right, top, bottom = (body.get(k, 0) + body.get("expand_" + k, 0)
                                    for k in ("left", "right", "top", "bottom"))
        return w + left + right, h + top + bottom

    @property
    def body(self):
        return self.calls[-1][2]

    @property
    def url(self):
        return self.calls[-1][0]


def model(name):
    found = cm.find("cloud:fal:" + name)
    assert found is not None, name
    return found


def canvas(size=SIZE):
    picture = Image.new("RGBA", size, (180, 170, 150, 255))
    ImageDraw.Draw(picture).ellipse((200, 80, 420, 330), fill=(196, 24, 37, 255))
    picture.paste((0, 0, 0, 0), (0, 0, 40, 40))  # transparent: must be sent flattened on grey
    picture.info["exif"] = b"private"
    return picture


def selection(size=SIZE, box=(500, 100, 700, 300)):
    mask = Image.new("L", size, 0)
    mask.paste(255, box)
    return mask


def margins(size=SIZE, kept=(0, 0, 640, 416)):
    picture = canvas(size)
    mask = Image.new("L", size, 255)
    mask.paste(0, kept)
    return picture, mask


def refs(*sizes):
    return [Image.new("RGB", s, (i * 40, 90, 160)) for i, s in enumerate(sizes, 1)]


def run(name, task, client, *, picture=None, mask=None, references=(), size=SIZE, prompt=PROMPT):
    if task in cm.PICTURE_TASKS and picture is None:
        picture = canvas(size)
    if task in cm.MASKED and mask is None:
        mask = selection(size)
    return cm.render(model(name), KEY, task, prompt, size, picture, mask, client, references=references)


class Common(unittest.TestCase):
    def check_sent(self, client, path):
        url, headers, body = client.calls[-1]
        self.assertEqual(url, "https://fal.run/" + path)
        self.assertEqual(headers, {"Authorization": "Key " + KEY, "X-Fal-Store-IO": "0"})
        self.assertNotIn(KEY, json.dumps(body))
        self.assertIs(body["sync_mode"], True)
        self.assertEqual(client.images[-1][1], ("fal.media",))
        self.assertEqual(len(client.calls), 1)  # one paid call, never repeated

    def check_canvas(self, uri, size):
        picture = decoded(uri)
        self.assertEqual(picture.size, size)
        self.assertEqual(picture.mode, "RGB")
        self.assertEqual(picture.getpixel((1, 1)), (128, 128, 128))  # transparency flattened, hidden colour not sent
        self.assertNotIn("exif", picture.info)


class Flux31(Common):
    NAME = "blackforestlabs/flux-3.1/text-to-image"
    EDIT = "blackforestlabs/flux-3.1/edit-image"

    def test_generate_picks_the_nearest_ratio_and_tier_then_fills_the_canvas(self):
        client = Fal()
        self.assertEqual(run(self.NAME, "generate", client).size, SIZE)
        self.check_sent(client, self.NAME)
        self.assertEqual(client.body, {"prompt": PROMPT, "aspect_ratio": "2:1", "resolution": "1k",
                                       "output_format": "png", "enable_prompt_expansion": False, "sync_mode": True})
        self.assertEqual(client.notes, [])  # 832 x 416 is 2:1 exactly
        client = Fal()
        self.assertEqual(run(self.NAME, "generate", client, size=(1000, 600)).size, (1000, 600))
        self.assertEqual(client.body["aspect_ratio"], "16:9")
        self.assertIn("drew 16:9", client.notes[0])
        client = Fal()
        run(self.NAME, "generate", client, size=(2000, 1500))
        self.assertEqual((client.body["aspect_ratio"], client.body["resolution"]), ("4:3", "2k"))

    def test_generate_with_references_sends_them_on_the_edit_path_in_order(self):
        client = Fal()
        pictures = refs((100, 80), (4000, 3000), (600, 400))
        self.assertEqual(run(self.NAME, "generate", client, references=pictures).size, SIZE)
        self.check_sent(client, self.EDIT)
        sent = [decoded(u) for u in client.body["image_urls"]]
        self.assertEqual(len(sent), 3)
        self.assertEqual([p.getpixel((0, 0))[0] for p in sent], [40, 80, 120])  # the artist's order
        self.assertGreaterEqual(min(sent[0].size), 256)  # FLUX 3.1 takes no picture under 256 per side
        self.assertLessEqual(sent[1].width * sent[1].height, 1536 * 1024 + 4000)
        self.assertEqual(sent[2].size, (600, 400))
        self.assertEqual(client.body["aspect_ratio"], "2:1")
        self.assertNotIn("mask_url", client.body)

    def test_whole_picture_edit_sends_the_canvas_first_and_no_mask(self):
        client = Fal()
        result = run(self.NAME, "instruct", client, references=refs((512, 512)))
        self.assertEqual(result.size, SIZE)
        self.check_sent(client, self.EDIT)
        body = client.body
        self.assertEqual(body["aspect_ratio"], "auto")
        self.assertEqual(len(body["image_urls"]), 2)
        self.check_canvas(body["image_urls"][0], cm.FREE.frame(SIZE))
        self.assertEqual(decoded(body["image_urls"][1]).size, (512, 512))
        self.assertNotIn("mask_url", body)
        self.assertEqual(client.notes, [])

    def test_whole_picture_edit_in_another_shape_is_fitted_with_a_note(self):
        client = Fal(draw=lambda body: Image.new("RGB", (1024, 1024), "blue"))
        self.assertEqual(run(self.NAME, "instruct", client).size, SIZE)
        self.assertIn("returned another shape", client.notes[0])

    def test_refused_before_anything_is_sent(self):
        client = Fal()
        with self.assertRaisesRegex(ValueError, "takes 10 references"):
            run(self.NAME, "generate", client, references=refs(*[(300, 300)] * 11))
        with self.assertRaisesRegex(ValueError, "takes 9 references"):
            run(self.NAME, "instruct", client, references=refs(*[(300, 300)] * 10))
        for task in ("edit", "remove", "outpaint"):
            with self.assertRaises(ValueError):
                run(self.NAME, task, client)
        with self.assertRaisesRegex(ValueError, "elongated"):
            run(self.NAME, "generate", client, size=(1200, 300))
        self.assertEqual(client.calls, [])

    def test_fast_uses_its_own_paths(self):
        name = "blackforestlabs/flux-3.1/fast/text-to-image"
        client = Fal()
        run(name, "generate", client)
        self.check_sent(client, name)
        run(name, "instruct", client := Fal())
        self.check_sent(client, "blackforestlabs/flux-3.1/fast/edit-image")


class Klein(Common):
    NAME = "blackforestlabs/flux-3/klein/text-to-image"

    def test_generate_sends_the_canvas_shape_and_keeps_the_artists_words(self):
        client = Fal()
        self.assertEqual(run(self.NAME, "generate", client).size, SIZE)
        self.check_sent(client, self.NAME)
        work = cm.FREE.frame(SIZE)
        self.assertEqual(client.body, {"prompt": PROMPT, "image_size": {"width": work[0], "height": work[1]},
                                       "output_format": "png", "enable_prompt_expansion": False, "sync_mode": True})

    def test_whole_picture_edit_and_references(self):
        client = Fal()
        run(self.NAME, "instruct", client, references=refs((64, 48)))
        self.check_sent(client, "blackforestlabs/flux-3/klein/edit-image")
        work = cm.FREE.frame(SIZE)
        self.check_canvas(client.body["image_urls"][0], work)
        self.assertEqual(client.body["image_size"], {"width": work[0], "height": work[1]})
        self.assertEqual(decoded(client.body["image_urls"][1]).size, (85, 64))  # scaled up to 64 on its short side
        run(self.NAME, "generate", client := Fal(), references=refs((300, 200), (300, 200)))
        self.assertEqual(len(client.body["image_urls"]), 2)
        self.assertEqual(client.url, "https://fal.run/blackforestlabs/flux-3/klein/edit-image")

    def test_a_flagged_picture_is_not_fetched(self):
        client = Fal(reply={**REPLY, "has_nsfw_concepts": [True]})
        with self.assertRaisesRegex(ValueError, "^No usable cloud image"):
            run(self.NAME, "generate", client)
        self.assertEqual(client.images, [])


class NanoBanana(Common):
    NAME = "google/nano-banana-3"
    EDIT = "google/nano-banana-3/edit"

    def test_generate_uses_ratio_and_resolution_and_reads_the_cost(self):
        # Reply shape from the fal schema, 2026-12-20 (usage.cost: list price in US dollars).
        client = Fal(reply={**REPLY, "description": "", "usage": {"output_image_tokens": 1120, "cost": 0.0413}})
        self.assertEqual(run(self.NAME, "generate", client, size=(1000, 1000)).size, (1000, 1000))
        self.check_sent(client, self.NAME)
        self.assertEqual(client.body, {"prompt": PROMPT, "aspect_ratio": "1:1", "resolution": "1K",
                                       "output_format": "png", "sync_mode": True})
        self.assertEqual(client.cost, (0.0413, None))
        client = Fal(reply={**REPLY, "usage": {"cost": "a lot"}})
        run(self.NAME, "generate", client)
        self.assertIsNone(client.cost)
        self.assertEqual(client.body["aspect_ratio"], "16:9")  # 2:1 is not one of its ratios
        self.assertIn("drew 16:9", client.notes[0])

    def test_edit_inside_a_selection_pads_to_its_ratio_and_lines_up(self):
        def echo(body):  # a model that returns its base picture, larger, as an edit that kept everything
            base = decoded(body["image_urls"][0])
            return base.resize((base.width * 5 // 4, base.height * 5 // 4)).convert("RGBA")

        client = Fal(draw=echo)
        picture = canvas()
        result = run(self.NAME, "edit", client, picture=picture, references=refs((400, 300)))
        self.check_sent(client, self.EDIT)
        body = client.body
        work = cm.FREE.frame(SIZE)
        base, mask = decoded(body["image_urls"][0]), decoded(body["mask_url"])
        self.assertEqual(body["aspect_ratio"], "16:9")
        self.assertEqual(base.size, mask.size)
        self.assertAlmostEqual(base.width / base.height, 16 / 9, delta=0.01)
        self.assertEqual(base.width, work[0])  # wider than 16:9: padded above and below
        top = (base.height - work[1]) // 2
        self.assertEqual(base.getpixel((5, 1)), (128, 128, 128))  # grey padding
        self.assertEqual(mask.getpixel((5, 1)), 0)  # padding is kept, never edited
        sx, sy = work[0] / SIZE[0], work[1] / SIZE[1]
        self.assertEqual(mask.getpixel((round(600 * sx), top + round(200 * sy))), 255)  # white edits
        self.assertEqual(mask.getpixel((round(100 * sx), top + round(200 * sy))), 0)
        self.assertEqual(len(body["image_urls"]), 2)
        self.assertEqual(result.size, SIZE)
        # The padding is cropped away again: the result lies exactly over the canvas.
        self.assertEqual(result.convert("RGB").getpixel((300, 200)), (196, 24, 37))
        self.assertEqual(result.convert("RGB").getpixel((100, 300)), (180, 170, 150))

    def test_remove_and_whole_picture_edit(self):
        client = Fal()
        run(self.NAME, "remove", client, prompt="Remove the selected object completely.")
        self.check_sent(client, self.EDIT)
        self.assertEqual(client.body["prompt"], "Remove the selected object completely.")
        self.assertIn("mask_url", client.body)
        self.assertEqual(len(client.body["image_urls"]), 1)
        run(self.NAME, "instruct", client := Fal(), references=refs((300, 300)))
        self.assertEqual(client.body["aspect_ratio"], "auto")
        self.assertNotIn("mask_url", client.body)
        self.check_canvas(client.body["image_urls"][0], cm.FREE.frame(SIZE))
        with self.assertRaises(ValueError):
            run(self.NAME, "outpaint", Fal())


class GptImage(Common):
    NAME = "openai/gpt-image-2.6/sunburst/text-to-image"
    EDIT = "openai/gpt-image-2.6/sunburst/edit"

    def test_generate(self):
        client = Fal()
        self.assertEqual(run(self.NAME, "generate", client).size, SIZE)
        self.check_sent(client, self.NAME)
        work = cm.FREE.frame(SIZE)
        self.assertEqual(client.body, {"prompt": PROMPT, "image_size": {"width": work[0], "height": work[1]},
                                       "output_format": "png", "quality": "medium", "sync_mode": True})

    def test_edit_sends_canvas_references_and_a_white_mask(self):
        client = Fal()
        run(self.NAME, "edit", client, references=refs((300, 300), (200, 300)))
        self.check_sent(client, self.EDIT)
        work = cm.FREE.frame(SIZE)
        urls = client.body["image_urls"]
        self.assertEqual(len(urls), 3)
        self.check_canvas(urls[0], work)
        mask = decoded(client.body["mask_url"])
        self.assertEqual(mask.size, work)
        sx = work[0] / SIZE[0]
        self.assertEqual(mask.getpixel((round(600 * sx), round(200 * sx))), 255)
        self.assertEqual(mask.getpixel((round(100 * sx), round(200 * sx))), 0)
        self.assertEqual(client.body["image_size"], {"width": work[0], "height": work[1]})

    def test_remove_expand_instruct_and_flare(self):
        for task in ("remove", "outpaint"):
            client = Fal()
            picture, mask = margins() if task == "outpaint" else (None, None)
            run(self.NAME, task, client, picture=picture, mask=mask)
            self.check_sent(client, self.EDIT)
            self.assertEqual(len(client.body["image_urls"]), 1)
            self.assertIn("mask_url", client.body)
        run(self.NAME, "instruct", client := Fal())
        self.assertNotIn("mask_url", client.body)
        run("openai/gpt-image-2.6/flare/text-to-image", "generate", client := Fal(), references=refs((300, 300)))
        self.check_sent(client, "openai/gpt-image-2.6/flare/edit")
        with self.assertRaisesRegex(ValueError, "takes no reference"):
            run(self.NAME, "remove", Fal(), references=refs((300, 300)))


class SizedFamilies(Common):
    def test_seedream(self):
        name = "bytedance/seedream/v5.5/text-to-image"
        client = Fal()
        run(name, "generate", client)
        self.check_sent(client, name)
        self.assertIs(client.body["watermark"], False)
        w, h = client.body["image_size"]["width"], client.body["image_size"]["height"]
        self.assertGreaterEqual(w * h, 921600)  # Seedream's least
        run(name, "instruct", client := Fal(), references=refs((300, 300)))
        self.check_sent(client, "bytedance/seedream/v5.5/edit")
        self.assertEqual(len(client.body["image_urls"]), 2)
        for size in ((300, 900), (2000, 700), (64, 64)):
            rule = model(name).size
            self.assertGreaterEqual(math.prod(rule.frame(size)), 921600)

    def test_muse(self):
        name = "meta/muse-image-2"
        client = Fal()
        run(name, "generate", client)
        self.check_sent(client, name)
        self.assertEqual(client.body["output_format"], "png")  # its default is webp
        run(name, "instruct", client := Fal(), references=refs(*[(300, 300)] * 9))
        self.check_sent(client, "meta/muse-image-2/edit")
        self.assertEqual(len(client.body["image_urls"]), 10)

    def test_qwen_sends_flat_pictures_within_its_sides(self):
        name = "alibaba/qwen-image-3/text-to-image"
        client = Fal()
        run(name, "generate", client)
        self.check_sent(client, name)
        self.assertIs(client.body["enable_prompt_expansion"], False)
        transparent = Image.new("RGBA", (200, 150), (255, 0, 0, 0))
        run(name, "instruct", client := Fal(), references=[transparent, Image.new("RGB", (3000, 800))])
        self.check_sent(client, "alibaba/qwen-image-3/edit")
        _, flat, wide = [decoded(u) for u in client.body["image_urls"]]
        self.assertEqual(flat.mode, "RGB")
        self.assertEqual(flat.getpixel((0, 0)), (128, 128, 128))
        self.assertGreaterEqual(min(flat.size), 384)
        self.assertLessEqual(max(wide.size), 2048)
        with self.assertRaisesRegex(ValueError, "takes 2 references"):
            run(name, "instruct", Fal(), references=refs(*[(400, 400)] * 3))
        client = Fal()
        with self.assertRaisesRegex(ValueError, "too long and narrow"):
            run(name, "instruct", client, references=refs((3000, 500)))
        self.assertEqual(client.calls, [])


class Ideogram(Common):
    NAME = "ideogram/v4.6"
    EDIT = "ideogram/v4.6/edit"

    def test_generate(self):
        client = Fal()
        self.assertEqual(run(self.NAME, "generate", client).size, SIZE)
        self.check_sent(client, self.NAME)
        size = client.body["image_size"]
        self.assertEqual((size["width"] % 32, size["height"] % 32), (0, 0))
        self.assertEqual(client.body["quality"], "medium")
        self.assertIs(client.body["enable_prompt_expansion"], False)

    def test_edit_sends_a_black_mask_and_a_precise_edit(self):
        client = Fal()
        run(self.NAME, "edit", client, references=refs((300, 300)))
        self.check_sent(client, self.EDIT)
        body = client.body
        work = model(self.NAME).size.frame(SIZE)
        self.check_canvas(body["image_url"], work)
        mask = decoded(body["mask_url"])
        sx = work[0] / SIZE[0]
        self.assertEqual(mask.getpixel((round(600 * sx), round(200 * sx))), 0)  # black edits on Ideogram
        self.assertEqual(mask.getpixel((round(100 * sx), round(200 * sx))), 255)
        self.assertEqual((body["edit_precision"], body["context_window"]), ("high", "auto"))
        self.assertEqual(len(body["reference_image_urls"]), 1)
        self.assertNotIn("image_size", body)
        self.assertNotIn("image_urls", body)

    def test_whole_picture_edit_and_refusals(self):
        client = Fal()
        run(self.NAME, "instruct", client, references=refs(*[(300, 300)] * 4))
        self.assertEqual(client.body["edit_precision"], "regular")
        self.assertNotIn("mask_url", client.body)
        self.assertEqual(len(client.body["reference_image_urls"]), 4)
        client = Fal()
        with self.assertRaisesRegex(ValueError, "outside the selection"):
            run(self.NAME, "edit", client, mask=Image.new("L", SIZE, 255))
        with self.assertRaisesRegex(ValueError, "takes 3 references"):
            run(self.NAME, "edit", client, references=refs(*[(300, 300)] * 4))
        with self.assertRaisesRegex(ValueError, "no reference"):
            run(self.NAME, "generate", client, references=refs((300, 300)))
        self.assertEqual(client.calls, [])


class Removal(Common):
    def test_flux_erase_sends_no_words_and_a_white_mask(self):
        name = "fal-ai/flux-pro/v1/erase"
        client = Fal()
        self.assertEqual(run(name, "remove", client).size, SIZE)
        self.check_sent(client, name)
        work = cm.FREE.frame(SIZE)
        self.assertEqual(set(client.body), {"image_url", "mask_url", "output_format", "sync_mode"})
        self.check_canvas(client.body["image_url"], work)
        mask = decoded(client.body["mask_url"])
        sx = work[0] / SIZE[0]
        self.assertEqual((mask.getpixel((round(600 * sx), round(200 * sx))), mask.getpixel((5, 5))), (255, 0))

    def test_ideogram_object_removal_reads_its_single_picture(self):
        name = "fal-ai/ideogram/object-removal"
        client = Fal(reply=SINGLE)
        self.assertEqual(run(name, "remove", client).size, SIZE)
        self.check_sent(client, name)
        self.assertEqual(set(client.body), {"image_url", "mask_url", "sync_mode"})
        with self.assertRaisesRegex(ValueError, "^No usable cloud image"):
            run(name, "remove", Fal(reply={"image": {"url": ""}}))


class Expand(Common):
    def test_flux_outpaint_sends_the_kept_rectangle_and_its_margins(self):
        name = "fal-ai/flux-2-pro/outpaint"
        client = Fal()
        picture, mask = margins(kept=(100, 0, 640, 416))
        self.assertEqual(run(name, "outpaint", client, picture=picture, mask=mask).size, SIZE)
        self.check_sent(client, name)
        body = client.body
        work = cm.FREE.frame(SIZE)
        sx = work[0] / SIZE[0]
        source = decoded(body["image_url"])
        self.assertEqual(source.size, (round(640 * sx) - round(100 * sx), work[1]))
        self.assertEqual((body["expand_left"], body["expand_top"], body["expand_bottom"]),
                         (round(100 * sx), 0, 0))
        self.assertEqual(body["expand_left"] + source.width + body["expand_right"], work[0])
        self.assertEqual((body["mode"], body["auto_crop"], body["output_format"]), ("high", False, "png"))
        self.assertNotIn("prompt", body)

    def test_pixelcut_and_bria(self):
        picture, mask = margins()
        client = Fal(reply=SINGLE)
        run("pixelcut/expand", "outpaint", client, picture=picture, mask=mask)
        self.check_sent(client, "pixelcut/expand")
        self.assertEqual(set(client.body), {"image_url", "left", "top", "right", "bottom", "output_format",
                                            "sync_mode"})
        self.assertGreater(client.body["right"], 0)
        client = Fal(reply=SINGLE)
        run("bria/fibo-edit-1.5/expand", "outpaint", client, picture=picture, mask=mask, prompt="Continue it")
        self.check_sent(client, "bria/fibo-edit-1.5/expand")
        work = cm.FREE.frame(SIZE)
        self.assertEqual(client.body["canvas_size"], list(work))
        self.assertEqual(client.body["original_image_location"], [0, 0])
        self.assertEqual(client.body["prompt"], "Continue it")

    def test_a_selection_that_is_not_the_margins_is_refused_before_sending(self):
        client = Fal()
        for name in ("fal-ai/flux-2-pro/outpaint", "pixelcut/expand", "bria/fibo-edit-1.5/expand"):
            with self.assertRaisesRegex(ValueError, "rectangular picture"):
                run(name, "outpaint", client)  # a selection in the middle
            picture, mask = margins(kept=(0, 0, 30, 30))
            with self.assertRaisesRegex(ValueError, "expansion limits"):
                run(name, "outpaint", client, picture=picture, mask=mask)
        self.assertEqual(client.calls, [])


class Replies(Common):
    def test_errors_are_plain_and_never_retried(self):
        client = Fal()
        client.json = Mock(side_effect=CloudError("Provider returned HTTP 422."))
        with self.assertRaisesRegex(CloudError, r"^Provider returned HTTP 422\.$"):
            run("blackforestlabs/flux-3.1/text-to-image", "generate", client)
        client.json.assert_called_once()
        for reply in ({"detail": "private words"}, {"images": []}, {"images": [{"url": None}]}, ["x"]):
            client = Fal(reply=reply)
            with self.assertRaisesRegex(ValueError, "^No usable cloud image was returned"):
                run("meta/muse-image-2", "generate", client)
            self.assertEqual(client.images, [])

    def test_real_client_sends_the_key_only_in_its_header_and_reads_an_inline_picture(self):
        client = Client("fal", lambda: None)
        client.opener = Mock()
        picture = Image.new("RGB", (1024, 512), (82, 170, 36))
        reply = {"images": [{"url": cm.data_uri(picture), "width": 1024, "height": 512}], "unknown": 1}
        client.opener.open.return_value = io.BytesIO(json.dumps(reply).encode())
        result = run("blackforestlabs/flux-3.1/text-to-image", "generate", client)
        self.assertEqual(result.getpixel((20, 20))[:3], (82, 170, 36))
        request = client.opener.open.call_args.args[0]
        self.assertEqual(request.full_url, "https://fal.run/blackforestlabs/flux-3.1/text-to-image")
        self.assertEqual(request.get_header("Authorization"), "Key " + KEY)
        self.assertNotIn(KEY.encode(), request.data)
        self.assertEqual(json.loads(request.data)["aspect_ratio"], "2:1")

    def test_real_client_refuses_a_result_link_off_fal_media(self):
        client = Client("fal", lambda: None)
        client.opener = Mock()
        reply = {"images": [{"url": "https://fal.media.example.invalid/x.png"}]}
        client.opener.open.return_value = io.BytesIO(json.dumps(reply).encode())
        with self.assertRaises(CloudError):
            run("meta/muse-image-2", "generate", client)
        client.opener.open.assert_called_once()


def opener_answering(reply, picture_size):
    """A fake opener for the real Client: the recorded ``reply`` with every ``url`` a PNG of ``picture_size``."""
    def fill(value):
        if isinstance(value, dict):
            return {k: (cm.data_uri(Image.new("RGB", picture_size, (82, 170, 36))) if k == "url" else fill(v))
                    for k, v in value.items()}
        if isinstance(value, list):
            return [fill(v) for v in value]
        return value

    opener = Mock()
    opener.open.return_value = io.BytesIO(json.dumps(fill(reply)).encode())
    return opener


class Recorded(Common):
    """The live checks of 2026-12-20 (calls 6 to 13), through the real Client: each reply as fal
    sent it, the picture replaced by a plain one of the size it came back at, nothing else changed. Each request is
    the one the live check sent; every one was answered at once (sync_mode), with a data URI, never a link."""

    def live(self, name, task, size, reply, picture_size, **kw):
        client = Client("fal", lambda: None)
        client.opener = opener_answering(reply, picture_size)
        result = run(name, task, client, size=size, **kw)
        self.assertEqual(result.size, size)
        client.opener.open.assert_called_once()
        return client, json.loads(client.opener.open.call_args.args[0].data)

    # FLUX 3.1 Generate at 2:1, 1k (call 6): drawn at 1440 x 720.
    FLUX31 = {"images": [{"url": "", "content_type": "image/png", "file_name": None, "file_size": None,
                          "width": 1440, "height": 720}]}
    # Nano Banana 3 Edit with nine references (call 10): the padded 16:9 canvas came back at its own size, and the
    # reply said what it cost.
    BANANA = {"images": [{"url": "", "content_type": "image/png", "file_name": None, "file_size": None,
                          "width": 1456, "height": 819}], "description": "",
              "usage": {"input_tokens": 12331, "output_text_tokens": 1021, "output_image_tokens": 1680,
                        "cost": 0.090054087}}
    # FLUX Erase (call 12): 1456 x 720 sent, 1440 x 704 back (rescaled to multiples of 32, still lined up).
    ERASE = {"images": [{"url": "", "width": 1440, "height": 704, "content_type": "image/jpeg"}], "timings": {},
             "seed": 1123634378, "has_nsfw_concepts": [False], "prompt": ""}
    # FLUX 2 Pro Outpaint (call 13): the kept 1120 x 720 plus expand_right 336 came back 1456 x 720.
    OUTPAINT = {"images": [{"url": "", "content_type": "image/png", "file_name": None, "file_size": 95231,
                            "width": 1456, "height": 720}]}

    def test_flux_31_generate(self):
        client, body = self.live("blackforestlabs/flux-3.1/text-to-image", "generate", (832, 416), self.FLUX31,
                                 (1440, 720))
        self.assertEqual((body["aspect_ratio"], body["resolution"]), ("2:1", "1k"))
        self.assertIsNone(client.cost)  # FLUX 3.1 says no cost

    def test_flux_31_and_klein_whole_picture_edits_keep_the_canvas_shape(self):
        # Calls 7 and 9: 1456 x 720 sent with a 512 x 512 reference, 1456 x 720 back.
        reply = {**self.FLUX31, "images": [{**self.FLUX31["images"][0], "width": 1456}]}
        for name in ("blackforestlabs/flux-3.1/text-to-image", "blackforestlabs/flux-3/klein/text-to-image"):
            with self.subTest(name=name):
                client, body = self.live(name, "instruct", (1024, 506), reply, (1456, 720),
                                         references=refs((512, 512)))
                self.assertEqual([decoded(u).size for u in body["image_urls"]], [(1456, 720), (512, 512)])
                self.assertEqual(client.notes, [])

    def test_nano_banana_3_edit_with_nine_references(self):
        client, body = self.live("google/nano-banana-3", "edit", (832, 416), self.BANANA, (1456, 819),
                                 references=refs(*[(512, 512)] * 9), mask=selection((832, 416), (520, 60, 700, 200)))
        self.assertEqual(len(body["image_urls"]), 10)
        self.assertEqual(decoded(body["mask_url"]).size, (1456, 819))
        self.assertEqual(client.cost, (0.090054087, None))

    def test_flux_erase_and_outpaint(self):
        _client, body = self.live("fal-ai/flux-pro/v1/erase", "remove", (1024, 506), self.ERASE, (1440, 704),
                                  mask=selection((1024, 506), (590, 290, 730, 430)), prompt="")
        self.assertEqual(decoded(body["image_url"]).size, (1456, 720))
        picture, mask = margins((1024, 506), (0, 0, 788, 506))
        _client, body = self.live("fal-ai/flux-2-pro/outpaint", "outpaint", (1024, 506), self.OUTPAINT, (1456, 720),
                                  picture=picture, mask=mask)
        self.assertEqual((decoded(body["image_url"]).size, body["expand_right"]), ((1120, 720), 336))


class Catalog(unittest.TestCase):
    def test_best_of_is_short(self):
        on = {}
        for item in cloud_fal.catalog():
            for tool in item.default_on:
                on.setdefault(tool, []).append(item.model)
        self.assertEqual(on, {
            "generate": ["blackforestlabs/flux-3.1/text-to-image", "blackforestlabs/flux-3/klein/text-to-image"],
            "edit": ["blackforestlabs/flux-3/klein/text-to-image", "google/nano-banana-3"],
            "remove": ["fal-ai/flux-pro/v1/erase"],
            "outpaint": ["fal-ai/flux-2-pro/outpaint"],
        })

    def test_0_50_models_are_kept_and_described_as_before(self):
        rows = {m.model: m for m in cloud_fal.catalog()}
        for path, (name, tasks) in cloud_fal._MODELS.items():
            self.assertEqual((rows[path].name, rows[path].tasks, rows[path].default_on), (name, tasks, ()))
            self.assertEqual(rows[path].references, {})
        self.assertEqual(len(rows), len(cloud_fal._MODELS) + len(cloud_fal._ROUTES))
        self.assertEqual(set(cloud_fal._ROUTES) - set(rows), set())

    def test_every_new_model_says_its_price_and_what_is_unconfirmed(self):
        # Checked live, 2026-12-20 and 2026-12-22: no note left, but for what these four say.
        noted = {"google/nano-banana-3", "ideogram/v4.6", "meta/muse-image-2", "alibaba/qwen-image-3/text-to-image"}
        for item in cloud_fal.catalog():
            if item.model in cloud_fal._ROUTES:
                self.assertTrue(item.price, item.model)
                self.assertEqual(bool(item.unconfirmed), item.model in noted, item.model)
        self.assertIn("16:9", model("google/nano-banana-3").unconfirmed)

    def test_gpt_image_edits_ask_for_an_opaque_background(self):
        # "auto" answered an edit with transparent areas (live check, 2026-12-22). A new picture may still have them.
        picture, selection = Image.new("RGB", (1024, 506), "blue"), Image.new("L", (1024, 506), 0)
        selection.paste(255, (100, 100, 400, 300))
        for kind in ("sunburst", "flare"):
            path = f"openai/gpt-image-2.6/{kind}/text-to-image"
            for task, extra in (("edit", {"picture": picture, "mask": selection}), ("instruct", {"picture": picture}),
                                ("generate", {})):
                with self.subTest(kind=kind, task=task):
                    client = Fal()
                    cm.render(model(path), KEY, task, "a balloon", (1024, 506), extra.get("picture"),
                              extra.get("mask"), client)
                    self.assertEqual(client.body.get("background"),
                                     None if task == "generate" else "opaque")

    def test_automatic_sends_whole_picture_edits_to_flux_31(self):
        self.assertEqual(cloud_images.MODELS["fal", "instruct"], "FLUX 3.1 · best quality")
        self.assertIn("fal", cloud_route.INSTRUCT)
        self.assertEqual(cloud_jobs.automatic_providers(("fal",), "instruct", "Make it night"), ("fal",))
        client = Fal()
        result = cloud_images.render("fal", KEY, "instruct", "Make it night", SIZE, canvas(), None, client)
        self.assertEqual(result.size, SIZE)
        self.assertEqual(client.url, "https://fal.run/blackforestlabs/flux-3.1/edit-image")
        self.assertEqual(len(client.body["image_urls"]), 1)  # Automatic never sends references

    def test_automatic_keeps_its_0_50_choices(self):
        self.assertEqual(cloud_fal.AUTOMATIC["generate"], "fal-ai/flux-2-pro")
        self.assertEqual({cloud_fal.AUTOMATIC[t] for t in ("edit", "remove", "outpaint")}, {cloud_fal.FILL})


if __name__ == "__main__":
    unittest.main()
