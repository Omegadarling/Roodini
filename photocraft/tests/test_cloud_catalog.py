# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Exercise manual model discovery and exact routing without contacting any provider."""

import base64
import dataclasses
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
try:
    from roodini_photocraft import cloud_catalog as catalog
    from roodini_photocraft import cloud_http, cloud_images
    from roodini_photocraft import cloud_models as cm
    from roodini_photocraft import cloud_openrouter as router
finally:
    del sys.path[:2]


def entry(model="studio/still-2.1", **params):
    return {
        "id": model,
        "name": "Studio Still",
        "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["image"]},
        "supported_parameters": params,
    }


def refresh(*items):
    with patch.object(cloud_http, "Client") as client:
        client.return_value.json.return_value = {"data": list(items)}
        rows = catalog.discover("openrouter")
        client.return_value.json.assert_called_once_with("https://openrouter.ai/api/v1/images/models")
    return rows


def enum(*values):
    return {"type": "enum", "values": list(values)}


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.rows = {row["id"]: row for row in catalog.builtin()}
        self.client = Mock()
        self.client.image.return_value = Image.new("RGB", (1024, 512))
        self.size = (800, 400)

    def render(self, row, task="generate"):
        image = mask = None
        if task != "generate":
            image = Image.new("RGB", self.size, "white")
            mask = Image.new("L", self.size, 255)
        return catalog.render(row, "dummy", task, "morning", self.size, image, mask, self.client)

    def test_offline_catalog_is_fresh_and_rebuilds_canonical_choices(self):
        with patch.object(cloud_http, "Client") as client:
            self.assertEqual(len(self.rows), len(catalog.builtin()))
            for provider in ("openai", "fal", "magnific"):
                self.assertEqual(
                    catalog.discover(provider), [r for r in self.rows.values() if r["provider"] == provider]
                )
            self.assertEqual(catalog.discover("anthropic"), [])
            with self.assertRaises(ValueError):
                catalog.discover("https://example.com")
            for row in self.rows.values():
                saved = json.loads(json.dumps(row))
                saved.update(name="Overridden", tasks=["select"], key="private", url="https://example.com")
                self.assertEqual(catalog.validate(saved), row)
                catalog.validate(row)["tasks"].clear()
                self.assertTrue(catalog.validate(row)["tasks"])
            client.assert_not_called()

    def test_refresh_filters_unsupported_schemas_and_keeps_builtins(self):
        minimum_one = {"type": "range", "min": 1, "max": 5}
        no_prompt = {"input_modalities": ["image"], "output_modalities": ["image"]}
        text_only = {"input_modalities": ["text"], "output_modalities": ["text"]}
        good = dict(entry(), name="<a>bad</a>", url="https://example.com")
        rows = refresh(
            good,
            good,
            None,
            {"id": "bad"},
            entry("studio/../../link"),
            entry("studio/bad?key"),
            entry("studio/not\nprintable"),
            dict(entry("studio/text"), architecture=text_only),
            dict(entry("studio/pix"), architecture=no_prompt),
            entry("studio/svg", output_format=enum("svg")),
            entry("studio/refs", input_references=minimum_one),
            entry("studio/pairs", n={"type": "range", "min": 2, "max": 4}),
            entry("studio/unknown", aspect_ratio=enum("bad")),
            entry("studio/unsupported", resolution=enum("8K")),
        )
        self.assertEqual(len(rows), 1 + sum(r["provider"] == "openrouter" for r in self.rows.values()))
        (dynamic,) = [row for row in rows if row["id"] not in self.rows]
        self.assertEqual(dynamic["name"], good["id"])
        self.assertNotIn("url", dynamic)
        self.assertEqual(catalog.validate(dict(dynamic, private_key="ignore")), dynamic)

    def test_catalog_failure_does_not_echo_provider_details(self):
        with patch.object(cloud_http, "Client") as client:
            client.return_value.json.side_effect = [cloud_http.CloudError("private"), {"data": []}, {"data": [None]}]
            for _ in range(3):
                with self.assertRaisesRegex(ValueError, "refresh") as exc:
                    catalog.discover("openrouter")
                self.assertNotIn("private", str(exc.exception))

    def test_saved_router_capabilities_are_validated_before_use(self):
        row = next(row for row in refresh(entry()) if row["id"] not in self.rows)
        for changes in (
            {"provider": "openai"},
            {"tasks": ["edit"]},
            {"ratios": ["0:0"]},
            {"resolution": "4K"},
            {"output_format": "svg"},
            {"supports_n": "true"},
            {"id": "cloud:openrouter:studio/a\nname"},
            {"provider": "fal", "id": "cloud:fal:fal-ai/other"},
            {"provider": "openai", "id": "cloud:openai:other"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.render(dict(row, **changes))
        self.assertFalse(self.client.mock_calls)

    def test_dynamic_router_model_round_trips_and_only_uses_declared_options(self):
        item = entry(
            aspect_ratio=enum("auto", "1:1", "2.35:1"),
            resolution=enum("2K", "1K"),
            output_format=enum("png"),
            n={"type": "range", "min": 1, "max": 4},
        )
        rows = json.loads(json.dumps(refresh(item, entry("studio/minimal:free"))))
        self.client.json.return_value = {"data": [{"b64_json": "YQ=="}]}
        for model in (item["id"], "studio/minimal:free"):
            row = next(row for row in rows if row["id"] == "cloud:openrouter:" + model)
            self.assertEqual(self.render(row).size, self.size)
            expected = {"prompt": "morning", "model": model, "response_format": "b64_json"}
            if model == item["id"]:
                expected.update(n=1, aspect_ratio="2.35:1", resolution="1K", output_format="png")
            self.client.json.assert_called_with(
                "https://openrouter.ai/api/v1/images", headers={"Authorization": "Bearer dummy"}, data=expected
            )
        self.assertEqual(self.client.json.call_count, 2)

    def test_openai_uses_exact_model_for_masked_edit_and_generation(self):
        row = self.rows["cloud:openai:gpt-image-2.6-flare"]
        self.client.multipart.return_value = self.client.json.return_value = {"data": [{"b64_json": "YQ=="}]}
        self.assertEqual(self.render(row, "edit").size, self.size)
        self.assertEqual(self.client.multipart.call_args.kwargs["fields"]["model"], "gpt-image-2.6-flare")
        self.assertEqual(self.render(row).size, self.size)
        self.assertEqual(self.client.json.call_args.kwargs["data"]["model"], "gpt-image-2.6-flare")

    def test_fal_selects_allowlisted_generation_and_masked_endpoints(self):
        self.client.json.return_value = {"images": [{"url": "data:image/png;base64,YQ=="}]}
        for slug, task in (("z-image/turbo", "generate"), ("qwen-image-edit/inpaint", "remove")):
            self.assertEqual(self.render(self.rows["cloud:fal:fal-ai/" + slug], task).size, self.size)
            args, kwargs = self.client.json.call_args
            self.assertEqual(args, ("https://fal.run/fal-ai/" + slug,))
            for name in ("image_url", "mask_url"):
                self.assertEqual(name in kwargs["data"], task == "remove")

    def test_magnific_selects_mystic_variant(self):
        self.client.json.return_value = {
            "data": {"status": "COMPLETED", "task_id": "id", "generated": ["https://ai-statics.magnific.com/x.png"]}
        }
        self.assertEqual(self.render(self.rows["cloud:magnific:mystic/zen"]).size, self.size)
        args, kwargs = self.client.json.call_args
        self.assertEqual(args, ("https://api.magnific.com/v1/ai/mystic",))
        self.assertEqual(kwargs["data"]["model"], "zen")

    def test_incompatible_requests_never_submit(self):
        with self.assertRaises(ValueError):
            self.render(self.rows["cloud:fal:fal-ai/qwen-image-edit/inpaint"])
        with self.assertRaises(ValueError):
            self.render(self.rows["cloud:magnific:mystic/zen"], "outpaint")
        router = next(row for row in self.rows.values() if row["provider"] == "openrouter")
        with self.assertRaises(ValueError):
            catalog.render(
                router, "dummy", "generate", "test", self.size, self.client.image.return_value, None, self.client
            )
        with self.assertRaises(ValueError):
            cloud_images.render(
                "fal", "dummy", "generate", "test", self.size, None, None, self.client, model="../other"
            )
        self.assertFalse(self.client.mock_calls)


# Reply shape from OpenRouter's image generation docs, 2026-12-20 (openrouter.ai/docs/features/multimodal/
# image-generation): data[].b64_json with media_type, usage.cost in US dollars. "created" is a field Roodini ignores.
def reply(cost=0.0225):
    return {"created": 1766200000, "data": [{"b64_json": "YQ==", "media_type": "image/png"}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 0, "total_tokens": 12, "cost": cost}}


def decoded(url):
    head, _, data = url.partition(",")
    assert head == "data:image/png;base64", head
    with Image.open(io.BytesIO(base64.b64decode(data, validate=True))) as picture:
        picture.load()
        return picture.copy()


class Router:
    """A fake cloud_http.Client: answers like OpenRouter, drawing at the ratio and tier asked for."""

    TIER = {"1K": 1024 * 1024, "2K": 2048 * 2048}

    def __init__(self, answer=None):
        self.json = Mock(return_value=answer or reply())
        self.image = Mock(side_effect=self._draw)
        self.notes, self.cost = [], None

    def _draw(self, value):
        body = self.json.call_args.kwargs["data"]
        x, y = map(float, body.get("aspect_ratio", "1:1").split(":"))
        area = self.TIER.get(body.get("resolution"), 1024 * 1024)
        w = round((area * x / y) ** 0.5)
        return Image.new("RGBA", (w, round(w * y / x)), "green")

    @property
    def body(self):
        return self.json.call_args.kwargs["data"]


MODELS = {
    # id: (tasks, most pictures for Generate, ratios count, resolution at 1 MP, output_format, sends n, default_on)
    # Best-of: Nano Banana 3 and FLUX 3 Klein, for Generate and whole-picture edits (both checked live, 2026-12-22).
    "google/gemini-nano-banana-3": (("generate", "instruct"), 14, 14, "1K", None, True, ("generate", "edit")),
    "google/gemini-nano-banana-2.1": (("generate", "instruct"), 14, 14, "1K", None, True, ()),
    "google/gemini-3.1-flash-image": (("generate", "instruct"), 14, 14, "1K", None, True, ()),
    "google/gemini-3.1-flash-lite-image": (("generate", "instruct"), 14, 14, "1K", None, True, ()),
    "black-forest-labs/flux-3-1-image": (("generate", "edit", "instruct"), 10, 15, "1K", "png", True, ()),
    "black-forest-labs/flux-3-image-klein": (("generate", "instruct"), 10, 15, "1K", "png", True,
                                             ("generate", "edit")),
    "bytedance-seed/seedream-5-5": (("generate", "instruct"), 10, 17, "1K", "png", True, ()),
    "meta/muse-image-2": (("generate", "instruct"), 10, 25, "1K", "png", True, ()),
    "minimax/minimax-h3-image": (("generate", "instruct"), 16, 23, "1K", "png", True, ()),
    "minimax/minimax-h3-image-highspeed": (("generate", "instruct"), 16, 23, "1K", "png", True, ()),
    "qwen/qwen-image-2.1-pro": (("generate", "instruct"), 10, 15, "1K", None, True, ()),
    "microsoft/mai-image-2.7": (("generate", "instruct"), 5, 7, None, None, True, ()),
    "microsoft/mai-image-2.7-flash": (("generate", "instruct"), 5, 7, None, None, True, ()),
    "openai/gpt-image-2.6-sunburst": (("generate", "instruct"), 16, 14, None, "png", True, ()),
    "openai/gpt-image-2.6-flare": (("generate", "instruct"), 16, 14, None, "png", True, ()),
    "krea/k3-edit": (("instruct",), 0, 7, "1K", None, False, ()),
}
FLUX31 = "cloud:openrouter:black-forest-labs/flux-3-1-image"
# Checked live, 2026-12-22: these carry no note.
LIVE = {"google/gemini-nano-banana-3", "black-forest-labs/flux-3-1-image", "black-forest-labs/flux-3-image-klein",
        "meta/muse-image-2", "krea/k3-edit", "openai/gpt-image-2.6-flare"}
KEY = "offline-router-key"


def run(model, task, size, *, picture=None, mask=None, references=(), client=None):
    client = client or Router()
    result = cm.render(model, KEY, task, "Make it a winter morning", size, picture, mask, client,
                       references=references)
    return client, result


class OpenRouterModels(unittest.TestCase):
    """The 0.51 OpenRouter models: descriptions, the exact Images request for each model and task, replies, errors."""

    def setUp(self):
        self.models = {m.model: m for m in router.catalog()}
        self.canvas = Image.new("RGBA", (900, 600), (200, 40, 40, 255))
        self.canvas.paste((0, 0, 255, 255), (0, 0, 100, 600))  # a blue band on the left, to find in what is sent
        self.refs = (Image.new("RGB", (3000, 2000), "yellow"), Image.new("RGBA", (40, 40), (0, 255, 0, 128)))

    def test_catalog_offers_the_newest_models_with_their_limits(self):
        self.assertEqual(set(self.models), set(MODELS))
        self.assertEqual(list(self.models)[:4], list(router.STARTERS))  # 0.50's starters first, unchanged ids
        for model_id, (tasks, most, ratios, _, output, n, on) in MODELS.items():
            model = self.models[model_id]
            with self.subTest(model=model_id):
                self.assertEqual(model.tasks, tasks)
                self.assertEqual(model.max_references("generate"), most)
                self.assertEqual(model.max_references("instruct"), (most or 8) - 1)
                self.assertEqual(model.max_references("edit"), most - 1 if "edit" in tasks else 0)
                self.assertEqual(len(model.size.ratios), ratios)
                self.assertNotIn("auto", model.size.ratios)
                self.assertEqual((model.options.get("output_format"), model.options["supports_n"]), (output, n))
                self.assertEqual(model.default_on, on)
                self.assertTrue(model.price)
                self.assertEqual(not model.unconfirmed, model_id in LIVE)
                self.assertEqual(model.mask, "white")
                self.assertEqual(catalog.validate(json.loads(json.dumps(model.row()))), model.row())
        # The best-of list: at most two OpenRouter models per menu tool.
        for tool in cm.TOOLS:
            self.assertLessEqual(sum(tool in m.default_on for m in self.models.values()), 2)
        self.assertEqual(self.models["black-forest-labs/flux-3-1-image"].options["quality"], "high")
        self.assertEqual(router.AUTOMATIC, {})

    def test_the_masked_edit_can_be_hidden_again(self):
        model = cm.find(FLUX31)
        self.assertEqual((model.tasks, model.max_references("edit")), (("generate", "edit", "instruct"), 9))
        with patch.object(router, "OFFER_MASKED", False):
            self.assertNotIn("edit", cm.find(FLUX31).tasks)

    def test_gpt_image_edits_ask_for_an_opaque_background(self):
        for model_id in ("openai/gpt-image-2.6-sunburst", "openai/gpt-image-2.6-flare", "meta/muse-image-2"):
            with self.subTest(model=model_id):
                client, _ = run(self.models[model_id], "instruct", self.canvas.size, picture=self.canvas)
                self.assertEqual(client.body.get("background"), "opaque" if "gpt" in model_id else None)
                client, _ = run(self.models[model_id], "generate", (900, 600))
                self.assertNotIn("background", client.body)

    def test_generate_sends_words_ratio_and_tier_and_fits_the_canvas(self):
        for model_id, (tasks, _, _, resolution, output, n, _) in MODELS.items():
            if "generate" not in tasks:
                continue
            with self.subTest(model=model_id):
                client, result = run(self.models[model_id], "generate", (1600, 900))
                self.assertEqual(result.size, (1600, 900))
                (url,), kwargs = client.json.call_args
                self.assertEqual(url, "https://openrouter.ai/api/v1/images")
                self.assertEqual(kwargs["headers"], {"Authorization": "Bearer " + KEY})
                expected = {"model": model_id, "prompt": "Make it a winter morning", "response_format": "b64_json",
                            "aspect_ratio": "16:9"}
                if resolution:
                    expected["resolution"] = resolution
                if output:
                    expected["output_format"] = output
                if n:
                    expected["n"] = 1
                if model_id.endswith("flux-3-1-image"):
                    expected["quality"] = "high"
                self.assertEqual(client.body, expected)
                self.assertNotIn(KEY, json.dumps(client.body))
                self.assertEqual(client.cost, (0.0225, None))

    def test_a_large_canvas_is_drawn_at_2k_and_a_starter_stays_at_1k(self):
        client, result = run(self.models["black-forest-labs/flux-3-image-klein"], "generate", (2400, 1600))
        self.assertEqual((client.body["resolution"], client.body["aspect_ratio"], result.size), ("2K", "3:2",
                                                                                              (2400, 1600)))
        client, _ = run(self.models["google/gemini-nano-banana-3"], "generate", (2400, 1600))
        self.assertEqual(client.body["resolution"], "1K")  # what 0.50 sent

    def test_generate_with_references_sends_them_in_order_and_bounded(self):
        for model_id in ("black-forest-labs/flux-3-1-image", "google/gemini-nano-banana-3", "microsoft/mai-image-2.7"):
            with self.subTest(model=model_id):
                client, result = run(self.models[model_id], "generate", (1024, 1024), references=self.refs)
                self.assertEqual(result.size, (1024, 1024))
                sent = [decoded(item["image_url"]["url"]) for item in client.body["input_references"]]
                self.assertEqual([item["type"] for item in client.body["input_references"]], ["image_url"] * 2)
                self.assertEqual([p.getpixel((0, 0))[:3] for p in sent], [(255, 255, 0), (0, 255, 0)])
                self.assertEqual(sent[1].mode, "RGBA")  # transparency kept
                self.assertLessEqual(sent[0].width * sent[0].height, 1024 * 1024)
                self.assertAlmostEqual(sent[0].width / sent[0].height, 1.5, places=2)
                smallest = 256 if model_id.startswith("black-forest-labs/") else 40
                self.assertEqual(min(sent[1].size), smallest)  # FLUX 3 refuses pictures under 256 px

    def test_many_references_share_the_request_budget(self):
        refs = tuple(Image.new("RGB", (4000, 4000), "white") for _ in range(16))
        client, _ = run(self.models["minimax/minimax-h3-image"], "generate", (1024, 1024), references=refs)
        sizes = [decoded(i["image_url"]["url"]).size for i in client.body["input_references"]]
        self.assertEqual(len(sizes), 16)
        self.assertTrue(all(w * h <= 10 * 1024 * 1024 // 16 for w, h in sizes))

    def test_instruct_sends_the_padded_canvas_first_and_crops_the_result_back(self):
        for model_id, (_, _, _, resolution, _, _, _) in MODELS.items():
            with self.subTest(model=model_id):
                model = self.models[model_id]
                refs = self.refs[:1]
                client, result = run(model, "instruct", self.canvas.size, picture=self.canvas, references=refs)
                self.assertEqual(result.size, self.canvas.size)
                body = client.body
                self.assertEqual((body["prompt"], body.get("resolution")), ("Make it a winter morning", resolution))
                self.assertNotIn("provider", body)
                canvas, reference = (decoded(i["image_url"]["url"]) for i in body["input_references"])
                self.assertEqual(reference.getpixel((0, 0)), (255, 255, 0))
                ratio = model.size.ratio(self.canvas.size)
                self.assertEqual(body["aspect_ratio"], ratio)
                x, y = map(float, ratio.split(":"))
                self.assertAlmostEqual(canvas.width / canvas.height, x / y, delta=0.01)
                self.assertEqual(canvas.mode, "RGB")
                if ratio != "3:2":
                    # Grey margins to the model's ratio, said in a note; the canvas (blue band first) in the middle.
                    self.assertEqual(len(client.notes), 1)
                    self.assertIn(ratio, client.notes[0])
                    self.assertEqual(canvas.getpixel((canvas.width // 2, 2)), (128, 128, 128))
                else:
                    self.assertEqual(client.notes, [])
                    self.assertEqual(canvas.getpixel((5, canvas.height // 2)), (0, 0, 255))

    def test_instruct_with_a_ratio_the_model_lacks_lines_up(self):
        # MAI-Image-2.7 has no 2:1: a 1000 x 500 canvas goes as 16:9 with grey above and below, cut off again.
        picture = Image.new("RGBA", (1000, 500), (200, 40, 40, 255))
        picture.paste((0, 0, 255, 255), (0, 0, 100, 500))
        client, result = run(self.models["microsoft/mai-image-2.7"], "instruct", (1000, 500), picture=picture)
        self.assertEqual((client.body["aspect_ratio"], result.size), ("16:9", (1000, 500)))
        canvas = decoded(client.body["input_references"][0]["image_url"]["url"])
        self.assertEqual(canvas.size, (1000, 562))
        self.assertEqual((canvas.getpixel((500, 5)), canvas.getpixel((50, 281)), canvas.getpixel((500, 281))),
                         ((128, 128, 128), (0, 0, 255), (200, 40, 40)))
        self.assertNotIn("resolution", client.body)
        self.assertEqual(len(client.notes), 1)
        self.assertIn("16:9", client.notes[0])

    def test_large_instruct_canvas_goes_at_2k_and_tiny_flux_canvas_is_raised_to_256(self):
        big = Image.new("RGBA", (3000, 2000), "white")
        client, result = run(self.models["black-forest-labs/flux-3-1-image"], "instruct", big.size, picture=big)
        canvas = decoded(client.body["input_references"][0]["image_url"]["url"])
        self.assertEqual((client.body["resolution"], result.size), ("2K", big.size))
        self.assertLessEqual(canvas.width * canvas.height, 2048 * 2048)
        tiny = Image.new("RGBA", (120, 80), "white")
        client, result = run(self.models["black-forest-labs/flux-3-1-image"], "instruct", tiny.size, picture=tiny)
        canvas = decoded(client.body["input_references"][0]["image_url"]["url"])
        self.assertEqual((min(canvas.size), result.size), (256, (120, 80)))

    def test_masked_edit_sends_the_selection_through_black_forest_labs_options(self):
        mask = Image.new("L", (900, 600))
        mask.paste(255, (300, 200, 600, 400))
        with self.subTest("sent"):
            model = cm.find(FLUX31)
            for polarity, inside, outside in (("white", 255, 0), ("black", 0, 255)):
                with self.subTest(polarity=polarity):
                    client, result = run(dataclasses.replace(model, mask=polarity), "edit", (900, 600),
                                         picture=self.canvas, mask=mask, references=self.refs[:1])
                    self.assertEqual(result.size, (900, 600))
                    sent = client.body["provider"]["options"]["black-forest-labs"]["mask"]
                    picture = decoded(sent)
                    self.assertEqual(picture.mode, "L")
                    canvas = decoded(client.body["input_references"][0]["image_url"]["url"])
                    self.assertEqual(picture.size, canvas.size)
                    self.assertEqual(len(client.body["input_references"]), 2)
                    self.assertEqual((picture.getpixel((450, 300)), picture.getpixel((10, 10))), (inside, outside))
                    self.assertEqual(sorted(set(picture.getdata())), [0, 255])

    def test_refused_requests_send_nothing(self):
        client = Router()
        cases = (
            (self.models["krea/k3-edit"], "generate", None, ()),
            (self.models["microsoft/mai-image-2.7"], "generate", None, (self.refs[0],) * 6),
            (self.models["microsoft/mai-image-2.7"], "instruct", self.canvas, (self.refs[0],) * 5),
            (self.models["black-forest-labs/flux-3-image-klein"], "edit", self.canvas, ()),
            (self.models["google/gemini-nano-banana-3"], "remove", self.canvas, ()),
        )
        for model, task, picture, refs in cases:
            with self.subTest(model=model.model, task=task), self.assertRaises(ValueError):
                mask = Image.new("L", self.canvas.size, 255) if task in ("edit", "remove") else None
                run(model, task, self.canvas.size, picture=picture, mask=mask, references=refs, client=client)
        self.assertEqual(client.json.mock_calls, [])

    def test_provider_errors_are_said_in_plain_words(self):
        model = self.models["meta/muse-image-2"]
        for status, words in ((401, "refused the key"), (402, "more credits"), (429, "busy"), (502, "did not finish")):
            client = Router()
            client.json.side_effect = cloud_http.CloudError(f"Provider returned HTTP {status}.")
            with self.subTest(status=status), self.assertRaisesRegex(cloud_http.CloudError, words) as caught:
                run(model, "generate", (1024, 1024), client=client)
            self.assertNotIn(KEY, str(caught.exception))
            self.assertEqual(client.json.call_count, 1)  # never retried
        client = Router()
        client.json.side_effect = cloud_http.CloudError("Cloud request timed out.")
        with self.assertRaisesRegex(cloud_http.CloudError, "timed out"):
            run(model, "generate", (1024, 1024), client=client)

    def test_the_live_401_reply_is_said_as_the_key(self):
        # Live check of 2026-12-20 (calls 14 and 15): OpenRouter answered both whole-picture edits
        # (FLUX 3 Klein, Nano Banana 3) with HTTP 401 and this body before reading the request; nothing was charged.
        import urllib.error

        client = cloud_http.Client("openrouter", lambda: None)
        client.opener = Mock()
        body = json.dumps({"error": {"message": "User not found.", "code": 401}}).encode()
        client.opener.open.side_effect = urllib.error.HTTPError("https://openrouter.ai/api/v1/images", 401,
                                                                "Unauthorized", {}, io.BytesIO(body))
        canvas = Image.new("RGB", (512, 512), "grey")
        with self.assertRaises(cloud_http.CloudError) as caught:
            run(self.models["black-forest-labs/flux-3-image-klein"], "instruct", (512, 512), picture=canvas,
                client=client)
        self.assertEqual(str(caught.exception), "OpenRouter refused the key. Check it in Cloud services.")
        self.assertNotIn("User not found", str(caught.exception))
        client.opener.open.assert_called_once()  # never retried

    def test_unusable_replies_are_refused(self):
        for answer in ({"error": {"message": "secret " + KEY}}, {"data": []}, {"data": [{"url": "https://x.invalid/a"}]},
                       {"data": [{"b64_json": "YQ=="}, {"b64_json": "YQ=="}]}):
            client = Router(answer)
            with self.subTest(answer=str(answer)[:30]), self.assertRaises(ValueError) as caught:
                run(self.models["qwen/qwen-image-2.1-pro"], "generate", (1024, 1024), client=client)
            self.assertNotIn(KEY, str(caught.exception))
            client.image.assert_not_called()
        client = Router(dict(reply(), usage={"cost": "free"}))
        run(self.models["qwen/qwen-image-2.1-pro"], "generate", (1024, 1024), client=client)
        self.assertIsNone(client.cost)

    def test_a_saved_discovered_row_of_a_curated_model_becomes_the_curated_model(self):
        rows = refresh(entry("black-forest-labs/flux-3-1-image", aspect_ratio=enum("1:1")))
        row = next(r for r in rows if r["id"] == FLUX31)
        self.assertEqual(row["tasks"], ["generate", "edit", "instruct"])
        saved = {"id": FLUX31, "provider": "openrouter", "name": "FLUX", "tasks": ["generate"], "ratios": ["1:1"],
                 "supports_n": True}
        self.assertEqual(catalog.validate(saved), cm.find(FLUX31).row())


if __name__ == "__main__":
    unittest.main()
