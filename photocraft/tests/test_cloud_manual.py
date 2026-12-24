# SPDX-License-Identifier: Apache-2.0
"""Real menu and service dispatch with an isolated profile and an offline renderer."""

import os
import sys
import tempfile
import threading
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "tests"), str(ROOT.parent / "gimp-roodini")]
try:
    import key_ring  # noqa: F401  (no test asks for real keys)
    from roodini_photocraft import canvas_submit, cloud_advice, cloud_catalog, cloud_images, generate
    from roodini_photocraft.bridge import PCImage
    from roodini_photocraft.cloud_settings import PROVIDERS, CloudSettings
    from roodini_photocraft.references import ReferenceImages
    from roodini_photocraft.service import JobState, Service

    from roodini.geometry import Rect
finally:
    del sys.path[:4]


class ManualCloudTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        profile = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.dict(os.environ, {env: "test-only" for _, env in PROVIDERS.values()}))
        svc = self.svc = Service.__new__(Service)
        svc._thread = None
        svc._warm = Mock()
        svc._operation_lock = threading.Lock()
        svc.cloud = CloudSettings(profile)
        svc.configure_cloud({"enabled": True, "allow_images": True, "providers": {
            "openai": {"enabled": True}, "anthropic": {"enabled": True},
        }})
        self.model = next(r for r in cloud_catalog.builtin() if r["provider"] == "openai")
        self.key = self.model["id"]
        svc.cloud.set_model(self.key, self.model["tasks"])
        svc.state = JobState()
        svc.layers = []
        svc.references, svc.generate_references = ReferenceImages(), ReferenceImages()
        svc.app = Mock()
        svc.app.paths.temp = profile
        svc.app.settings = SimpleNamespace(remote_fibo=True, fibo_source="studio", hidden_models=[])
        self.bridge = svc.bridge = Mock()
        self.image = PCImage(self.bridge, "test", 0)
        self.source = Image.new("RGBA", (320, 256), "#b4b49c")
        ImageDraw.Draw(self.source).ellipse((84, 52, 236, 204), fill="#c41825")
        self.mask = Image.new("L", self.source.size)
        self.mask.paste(255, (80, 48, 240, 208))
        self.bridge.active_image.return_value = self.image
        self.bridge.history.return_value = ["Open"]
        self.bridge._revision.return_value = 42
        self.bridge._snapshot.side_effect = lambda _: (self.source, self.mask)
        self.bridge.finish.side_effect = self.finish
        self.render = stack.enter_context(patch.object(cloud_catalog, "render", side_effect=self.picture))
        svc._remove_auto = Mock()
        svc._edit_auto = Mock()
        svc._remove_with = Mock()
        svc._outpaint = Mock()
        self.others = [stack.enter_context(patch.object(module, name)) for module, name in (
            (cloud_advice, "advise"), (cloud_advice, "generate"), (cloud_images, "render"),
        )]

    @staticmethod
    def picture(*args):
        result = Image.new("RGB", args[4], "#4182c8")
        ImageDraw.Draw(result).line((0, 0, *result.size), fill="#dccf86", width=13)
        return result

    def finish(self, image):
        self.assertIs(image, self.image)
        self.assertTrue(self.svc.state.committing)
        self.bridge.history.return_value = ["Open", "OpenFill"]
        self.bridge._revision.return_value = 43

    def job(self, kind="fill", expected="done", **params):
        svc = self.svc
        svc.start(kind, {"model": self.key, "prompt": "Change the object to blue", **params})
        svc._thread.join(5)
        self.assertFalse(svc.busy())
        self.assertEqual(svc.state.state, expected, (svc.state.message, svc.app.log.warning.call_args))
        self.assertFalse(svc._cloud_active)
        for other in (*self.others, svc._warm.join, svc.app.installed_models, svc.app.generative_fill,
                      svc.app.text_to_image, svc._remove_auto, svc._edit_auto, svc._remove_with, svc._outpaint):
            other.assert_not_called()
        if expected != "done":
            self.bridge.finish.assert_not_called()
            self.bridge.resize_canvas.assert_not_called()
            self.bridge.insert_results.assert_not_called()
            self.bridge.new_image_from_pngs.assert_not_called()

    def dispatched(self, task):
        self.render.assert_called_once()
        row, key, operation, _, size, source, mask, _ = self.render.call_args.args
        self.assertEqual((row, key, operation), (self.model, "test-only", task))
        return size, source, mask

    def test_generate_without_document_does_not_send_images(self):
        self.bridge.active_image.return_value = None
        self.svc.configure_cloud({"allow_images": False})
        self.job(generate.KIND, width=448, height=320)
        self.assertEqual(self.dispatched("generate"), ((448, 320), None, None))
        self.bridge._snapshot.assert_not_called()
        self.bridge.new_image_from_pngs.assert_called_once()

    def test_generate_new_canvas_with_router_metadata_ignores_active_image(self):
        from roodini_photocraft.canvas_work import CanvasRequest

        self.svc.app.settings.remote_fibo = False
        self.svc.configure_cloud({"allow_images": False, "providers": {"openrouter": {"enabled": True}}})
        self.model = next(r for r in cloud_catalog.builtin() if r["provider"] == "openrouter")
        self.key = self.model["id"]
        self.svc.cloud.set_model(self.key, ["generate"])
        self.job(generate.KIND, ratio="4:1", megapixels=1.4, _canvas_request=CanvasRequest(new_image=True))
        size, source, mask = self.dispatched("generate")
        self.assertGreater(size[0], 3 * size[1])
        self.assertEqual((source, mask), (None, None))
        self.bridge.active_image.assert_not_called()
        self.bridge.new_image_from_pngs.assert_called_once()

    def test_generate_layer_sends_only_prompt_and_bounds(self):
        self.bridge.selection_rect.return_value = box = Rect(30, 60, 120, 80)
        self.bridge.capture_selection.return_value = True
        self.svc.configure_cloud({"allow_images": False})
        self.job(generate.KIND)
        self.assertEqual(self.dispatched("generate"), ((120, 80), None, None))
        self.bridge._snapshot.assert_not_called()
        self.bridge.insert_results.assert_called_once()
        self.assertEqual(self.bridge.insert_results.call_args.args[2], box)
        self.assertTrue(self.bridge.insert_results.call_args.kwargs["use_selection_mask"])

    def test_manual_recolor_keeps_holes_and_feather(self):
        self.mask.paste(96, (80, 48, 90, 208))
        self.mask.paste(0, (101, 72, 119, 81))
        self.job()
        self.assertEqual(self.dispatched("edit"), (self.source.size, self.source, self.mask))
        (layer,) = self.svc.layers
        self.assertIn(self.model["name"], layer.label)
        self.assertEqual(layer.mask, self.mask.crop(self.mask.getbbox()).tobytes())
        self.bridge.finish.assert_called_once()

    def test_small_removal_via_method_field_only(self):
        self.mask = Image.new("L", self.source.size)
        self.mask.paste(255, (100, 90, 110, 100))
        self.job(model="active", remove=True, removal=self.key, cast=False, prompt="")
        self.assertEqual(self.dispatched("remove"), (self.source.size, self.source, self.mask))
        self.bridge.finish.assert_called_once()

    def test_explicit_margins_expand_only_after_success(self):
        self.job("expand", right=64, prompt="")
        size, source, mask = self.dispatched("outpaint")
        self.assertEqual(size, (384, 256))
        self.assertEqual(source.size, size)
        self.assertEqual(mask.getbbox(), (320, 0, 384, 256))
        self.bridge.resize_canvas.assert_called_once_with(self.image, *size, 0, 0)
        self.assertEqual(self.svc._choice_kind, "expand")

    def test_empty_band_edit_rechecks_outpaint_permission(self):
        self.svc.cloud.set_model(self.key, ["edit"])
        self.mask = Image.new("L", self.source.size)
        self.mask.paste(255, (256, 0, 320, 256))
        self.source.paste((255, 255, 255, 255), (256, 0, 320, 256))
        self.job(expected="error", prompt="outpaint")
        self.render.assert_not_called()

    def test_empty_band_can_use_an_outpaint_only_model(self):
        self.svc.cloud.set_model(self.key, ["outpaint"])
        self.mask = Image.new("L", self.source.size)
        self.mask.paste(255, (256, 0, 320, 256))
        self.source.paste((255, 255, 255, 255), (256, 0, 320, 256))
        self.job(prompt="outpaint")
        self.dispatched("outpaint")
        self.bridge.finish.assert_called_once()
        self.bridge.resize_canvas.assert_not_called()

    def test_canvas_expand_keeps_choice_and_skips_local_settings(self):
        ws = Mock(active=True, pending=False, mode="expand", document_key="doc", selection_key="sel")
        bar = ws.bar
        bar.service.layers = []
        bar.service.busy.return_value = bar.go.disabled = False
        bar.tab.get.return_value = ws._tab.return_value = "fill"
        bar.watcher.snapshot.return_value = {"connected": True, "document": True, "documentKey": "doc", "selectionKey": "sel"}
        bar._model.return_value = self.key
        bar.variation_count.return_value = 1
        bar.refresher.get.return_value = {}
        ws.drafts, ws.settings = {"expand": Mock()}, {"expand": {}}
        ws.drafts["expand"].get.return_value = ""
        canvas_submit.submit(ws, (64, 0, 0, 0))
        kind, params = bar.service.start.call_args.args
        self.assertEqual((kind, params["model"], params["_canvas_request"].margins), ("fill", self.key, (64, 0, 0, 0)))
        bar.settings_view.generation_options.assert_not_called()
        bar.settings_view.generation_submitted.assert_not_called()

    def test_incompatible_settings_and_ambiguous_modes_do_not_start(self):
        for values in ({"useReferences": True}, {"variations": 2}, {"seed": 0}, {"negative": "bad"},
                       {"strength": 0.4}, {"generation_settings": {"steps": 5}}, {"removal": self.key},
                       {"remove": True, "removal": "other"}, {"remove": True, "adviceKey": "stale"},
                       {"remove": "false"}, {"prompt": None}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                self.svc.start("fill", {"model": self.key, "prompt": "blue", **values})
        for kind in ("select", "txt2img"):
            with self.assertRaises(ValueError):
                self.svc.start(kind, {"model": self.key, "prompt": "blue"})
        self.assertIsNone(self.svc._thread)
        self.render.assert_not_called()

    def test_unavailable_and_unadded_models_never_use_fallback(self):
        request = {"model": self.key, "remove": True}
        for patch_data in ({"allow_images": False}, {"allow_images": True, "enabled": False},
                           {"enabled": True, "providers": {"openai": {"enabled": False}}}):
            self.svc.configure_cloud(patch_data)
            with self.assertRaises(ValueError):
                self.svc.start("fill", request)
        self.svc.configure_cloud({"providers": {"openai": {"enabled": True}}})
        self.svc.cloud.set_model(self.key, ["generate"])
        with self.assertRaises(ValueError):
            self.svc.start("fill", request)
        with self.assertRaises(ValueError):
            self.svc.start(generate.KIND, {"model": "cloud:unknown:fake", "prompt": "blue"})
        self.assertIsNone(self.svc._thread)
        self.render.assert_not_called()

    def test_error_redacts_reply_and_does_not_retry_or_resize(self):
        self.render.side_effect = RuntimeError("unsafe-signed-url")
        self.job("expand", expected="error", right=64)
        self.dispatched("outpaint")
        self.assertNotIn("unsafe-signed-url", str(self.svc.app.log.warning.call_args))
        self.assertNotIn("unsafe-signed-url", self.svc.state.message)

    def test_cancel_does_not_interrupt_shared_engine(self):
        def cancel(*args):
            self.svc.cancel()
            return self.picture(*args)

        self.render.side_effect = cancel
        self.job(expected="cancelled")
        self.dispatched("edit")
        self.svc.app._active_backend.cancel.assert_not_called()

    def test_stale_document_never_drops_the_paid_result(self):
        # Round 2 keep work: a paid result whose picture changed is held and the artist asked; Add puts it in.
        def drift(*args):
            self.bridge._revision.return_value = 43
            return self.picture(*args)

        self.render.side_effect = drift
        self.svc._what_changed = Mock(return_value="changed")
        self.svc._ask = Mock(return_value="add")
        self.job()
        self.dispatched("edit")
        self.assertEqual(self.svc._ask.call_args.args[0], "changed")

    def test_cloud_disabled_mid_request_discards_result(self):
        def disable(*args):
            self.svc.configure_cloud({"enabled": False})
            return self.picture(*args)

        self.render.side_effect = disable
        self.job(expected="error")
        self.dispatched("edit")
        self.assertFalse(self.svc.cloud.status()["enabled"])


if __name__ == "__main__":
    unittest.main()
