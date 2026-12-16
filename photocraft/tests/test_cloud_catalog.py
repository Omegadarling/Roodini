# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Exercise manual model discovery and exact routing without contacting any provider."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
try:
    from openfill_photocraft import cloud_catalog as catalog
    from openfill_photocraft import cloud_http, cloud_images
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


if __name__ == "__main__":
    unittest.main()
