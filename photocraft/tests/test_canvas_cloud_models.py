# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Withdrawn Canvas controls, real offline inventory and a mock job service."""

import tkinter as tk
import unittest
from unittest.mock import patch

from PIL import Image

if __package__:
    from . import key_ring  # noqa: F401  (no test asks for real keys)
    from . import test_canvas_bar as canvas
else:
    import key_ring  # noqa: F401
    import test_canvas_bar as canvas

from roodini_photocraft import canvas_bar, canvas_cloud, canvas_widgets, cloud_catalog, cloud_models, cloud_settings

MODEL = "cloud:openai:gpt-image-2.5-flare"


class CloudModelTests(unittest.TestCase):
    def setUp(self):
        self.fixture = canvas.CanvasTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.bar, self.ws, self.service = self.fixture.bar, self.fixture.canvas, self.fixture.service
        self.profile = self.service.app.paths.config.parent.parent
        keys = patch.object(cloud_settings, "_key", return_value=("fake", "environment"))
        self.keys = keys.start()
        self.addCleanup(keys.stop)
        self.cloud = self.service.cloud = cloud_settings.CloudSettings(self.profile)
        self.errors = []
        self.bar.root.report_callback_exception = lambda kind, value, tb: self.errors.append(value)

    def tearDown(self):
        self.assertEqual(self.errors, [])
        del self.bar, self.ws, self.service

    def enable(self, modes=None):
        self.cloud.configure({"enabled": True, "allow_images": True, "providers": {"openai": {"enabled": True}}})
        self.cloud.set_model(MODEL, modes or list(canvas_cloud.TOOLS))

    def widgets(self, kind=tk.Button, *, main=False):
        card = self.ws.main if main else self.ws.side
        return list(self.fixture._widgets(card.body, kind))

    def find(self, text, kind=tk.Button, *, main=False):
        choices = {w.cget("text").strip(): w for w in self.widgets(kind, main=main)}
        self.assertIn(text, choices)
        return choices[text]

    def choose(self, label, name):
        def invoke(_, menu, **_more):
            menu.invoke(name)
            menu.destroy()
        with patch.object(canvas_widgets, "popup", side_effect=invoke):
            self.find(label + "   ▾").invoke()
        self.ws.sync()

    def select(self):
        self.ws.panel("method")
        next(w for w in self.widgets() if "OpenAI" in w.cget("text")).invoke()
        self.assertEqual(self.bar._model(), MODEL)

    def test_catalog_search_add_modes_remove_and_access_setup_without_consent(self):
        self.ws.navigate("generate")
        self.ws.panel("models")
        self.find("Installed")
        self.find("Available")
        self.choose("ComfyUI", "OpenAI")
        self.find("Added (0)")
        self.assertTrue(any("Cloud services" in w.cget("text") for w in self.widgets(tk.Label)))
        self.widgets(tk.Entry)[0].insert(0, "2.5 flare")
        self.find("Add").invoke()
        self.assertEqual(self.cloud.choices("generate"), [])
        self.assertFalse(self.cloud.status()["enabled"])
        self.find("Added (1)").invoke()
        self.find("Edit", tk.Checkbutton).invoke()
        saved = cloud_settings.CloudSettings(self.profile).model_status()
        row = next(r for r in saved["models"] if r["id"] == MODEL)
        self.assertEqual(row["modes"], ["generate", "remove", "outpaint"])
        self.find("Remove").invoke()
        self.find("Added (0)")
        # Only the best-of models of every provider are left, in their best-of tools; OpenAI has none.
        shown = {r["id"]: r["modes"] for r in self.cloud.model_status()["models"] if r["added"]}
        self.assertEqual(shown, {m.id: list(m.default_on) for m in cloud_models.builtin() if m.default_on})
        self.assertFalse(any(r.startswith("cloud:openai:") for r in shown))
        self.find("Cloud services").invoke()
        self.assertEqual(self.ws.side_key, "cloud")
        self.service.configure_cloud.assert_not_called()
        self.service.start.assert_not_called()

    def test_openrouter_discovery_is_explicit_and_missing_choice_can_be_removed(self):
        model_id = "cloud:openrouter:studio/example"
        row = dict(id=model_id, provider="openrouter", name="Example", tasks=["generate"],
                   ratios=["1:1"], resolution=None, output_format=None, supports_n=False)
        self.ws.navigate("generate")
        self.ws.panel("models")
        with patch.object(cloud_catalog, "discover", return_value=[row]) as discover, \
                patch.object(canvas_cloud.threading, "Thread") as worker, \
                patch.object(self.bar, "call_soon", side_effect=lambda fn, *args: fn(*args)):
            self.choose("ComfyUI", "OpenRouter")
            self.find("Refresh").invoke()
            worker.return_value.start.assert_called_once()
            discover.assert_not_called()
            worker.call_args.kwargs["target"]()
            discover.assert_called_once_with("openrouter")
            self.widgets(tk.Entry)[0].insert(0, "studio/example")
            self.find("Add").invoke()
            discover.return_value = [dict(row, id=model_id + "2", name="Other")]
            self.find("Refresh").invoke()
            worker.call_args.kwargs["target"]()
            self.find("Added (1)").invoke()
            self.find("Remove").invoke()
            self.find("Added (0)")
        self.service.start.assert_not_called()

    def test_cloud_only_requires_an_explicit_choice_and_caches_credentials(self):
        self.enable(["generate"])
        self.ws.navigate("generate")
        self.assertTrue(self.bar.go.disabled)
        self.assertEqual(self.bar.model_choice.get(), "")
        self.bar.pick_variations(5)
        self.select()
        self.keys.reset_mock()
        self.bar._fill_models()
        self.bar._fill_models()
        self.keys.assert_not_called()
        self.assertFalse(self.bar.go.disabled)
        self.assertNotIn("cloud:", repr(self.bar.prefs))
        self.assertEqual(self.bar.variation_count("generate"), 1)
        self.assertEqual(self.bar.variations.get(), 5)
        self.assertTrue(any(w.cget("text") == "This uses OpenAI (paid). Only your words are sent."
                            for w in self.widgets(tk.Label, main=True)))
        self.ws.target = "image"
        self.ws.drafts["generate"].set("a river")
        self.ws.submit()
        kind, params = self.service.start.call_args.args
        self.assertEqual((kind, params["model"], params["variations"]), ("generate", MODEL, 1))
        self.assertGreater(params["width"], 0)
        self.service.app.install_model.assert_not_called()
        self.ws.navigate("fill")
        self.assertNotIn(MODEL, self.bar._model_ids.values())

    def test_remove_and_shared_expand_are_separate_from_edit(self):
        self.enable()
        self.bar.pick_variations(4)
        with patch.object(self.bar.settings_view, "generation_options", return_value={}) as local:
            self.ws.navigate("remove")
            self.select()
            display = canvas_bar.describe(self.bar, self.fixture.pc, self.ws.pixels, False)
            self.assertEqual(display.source, "OpenAI")
            self.assertEqual(display.count, "Uses OpenAI (paid) · sends the whole picture")
            self.assertIn("This uses OpenAI (paid) and sends the whole picture.", display.explanation)
            self.ws.submit()
            kind, params = self.service.start.call_args.args
            self.assertEqual((kind, params["removal"], params["remove"]), ("fill", MODEL, True))
            self.assertNotIn("adviceKey", params)
            self.assertEqual(params["variations"], 1)
            self.ws._method("Automatic")
            self.assertNotEqual(self.bar._model(), MODEL)
            self.ws.navigate("fill")
            self.select()
            self.ws.drafts["fill"].set("green foliage")
            self.ws.submit()
            self.assertEqual(self.service.start.call_args.args[1]["model"], MODEL)
            self.ws.navigate("expand")
            self.assertNotEqual(self.bar._model(), MODEL)
            self.select()
            self.ws.submit(margins=(0, 0, 120, 0))
            params = self.service.start.call_args.args[1]
            self.assertEqual(params["model"], MODEL)
            self.assertEqual(params["_canvas_request"].margins, (0, 0, 120, 0))
            self.assertEqual(params["variations"], 1)
            local.assert_not_called()
        self.ws.navigate("fill")
        self.assertEqual(self.bar._model(), MODEL)

    def test_unavailable_pick_does_not_turn_into_a_local_request(self):
        self.enable()
        self.ws.navigate("remove")
        self.select()
        self.cloud.configure({"allow_images": False})
        self.bar._fill_models()
        self.assertEqual(self.bar.model_choice.get(), canvas_cloud.UNAVAILABLE)
        self.assertNotIn(MODEL, self.bar._model_ids.values())
        self.assertTrue(self.bar.go.disabled)
        self.ws.submit()
        self.service.start.assert_not_called()
        self.ws._method("Automatic")
        self.assertFalse(self.bar.go.disabled)
        self.ws.navigate("generate")
        self.assertIn(MODEL, self.bar._model_ids.values())

    def test_managed_expand_and_per_tool_add_without_losing_local_choices(self):
        self.service.app.settings.remote_fibo = False
        self.cloud.configure({"enabled": True, "allow_images": True, "providers": {"openai": {"enabled": True}}})
        self.bar.refresher.get()["models"]["expand"] = [("local-expand", "Local painter")]
        self.ws.navigate("expand")
        self.assertEqual(self.bar.tab.get(), "expand")
        self.ws.panel("models")
        self.choose("ComfyUI", "OpenAI")
        self.choose("All tools", "Expand")
        self.widgets(tk.Entry)[0].insert(0, "2.5 flare")
        self.find("Add").invoke()
        self.assertEqual(self.cloud.choices("edit"), [])
        self.assertEqual(self.cloud.choices("generate"), [])
        self.find("Done").invoke()
        self.ws.sync()
        self.assertEqual(self.bar._model(), "local-expand")
        with patch.object(tk.Menu, "tk_popup", autospec=True) as popup:
            self.find("Local painter   ▾", main=True).invoke()
        menu = popup.call_args.args[0]
        menu.invoke(next(label for label, key in self.bar._model_ids.items() if key == MODEL))
        self.assertIsNone(self.ws.side)
        self.assertEqual(self.bar._model(), MODEL)
        self.ws.submit(margins=(0, 0, 120, 0))
        kind, params = self.service.start.call_args.args
        self.assertEqual((kind, params["model"]), ("fill", MODEL))
        self.assertEqual(params["_canvas_request"].margins, (0, 0, 120, 0))

    def test_expand_shows_the_whole_name_of_its_model(self):
        """The purpose stands first, so the button cut the name: two models read "A new or different object, fast (FIBO Tur…"."""
        from roodini.remote_models import QWEN21_LIGHTNING_ID, TURBO_HERETIC_ID, TURBO_ID

        self.enable()
        models = {TURBO_ID: "FIBO Turbo", TURBO_HERETIC_ID: "FIBO Turbo, fewer refusals", QWEN21_LIGHTNING_ID: "Qwen Lightning"}
        self.service.app.settings.remote_fibo = False
        self.bar.refresher.get()["models"]["expand"] = [(key, f"{name} (full)") for key, name in models.items()]
        self.ws.navigate("expand")
        shown = set()
        for name in models.values():
            self.bar.model_choice.set(f"{name} (full)")
            self.ws.sync()
            self.ws.main.refresh()
            texts = [b.cget("text") for b in self.widgets(tk.Button, main=True) if b.cget("text").endswith("▾")]
            found = [text for text in texts if name in text]
            self.assertEqual(len(found), 1, texts)
            shown.update(found)
        self.assertEqual(len(shown), 3)

    def test_switching_models_keeps_advanced_draft_and_refreshes_cloud_controls(self):
        self.enable()
        self.bar.refresher.get()["models"]["txt2img"] = [("test", "Painter")]
        self.ws.navigate("generate")
        self.ws.panel("advanced")
        inspector = self.ws.side
        seed, avoid = self.widgets(tk.Entry)
        seed.delete(0, "end")
        seed.insert(0, "123")
        avoid.insert(0, "fog")
        refs = self.find("Reference images   +").master
        picker = self.find("Painter   ▾")
        for model_id in (MODEL, "test"):
            label = next(n for n, key in self.bar._model_ids.items() if key == model_id)
            with patch.object(tk.Menu, "tk_popup", autospec=True) as popup:
                picker.invoke()
            popup.call_args.args[0].invoke(label)
            self.assertEqual(self.bar._model(), model_id)
            self.assertIs(self.ws.side, inspector)
            self.assertEqual((seed.get(), avoid.get()), ("123", "fog"))
            guidance = next(w.master for w in self.widgets(tk.Label) if "Cloud models need" in w["text"])
            self.assertEqual(bool(guidance.winfo_manager()), model_id == MODEL)
            self.assertTrue(refs.winfo_manager())  # GPT Image takes reference pictures (0.51), as the local model

    def test_cloud_guidance_and_reset_for_incompatible_local_controls(self):
        self.enable()
        self.ws.navigate("generate")
        self.ws.settings["generate"] = {"seed": 42, "negative": "noise"}
        self.select()
        self.assertEqual(str(self.find("Generate", main=True)["state"]), "disabled")
        self.assertTrue(any("Reset Advanced" in w.cget("text") for w in self.widgets(tk.Label, main=True)))
        self.ws.panel("advanced")
        self.find("Reset").invoke()
        self.find("Done").invoke()
        self.ws.sync()
        self.assertEqual(str(self.find("Generate", main=True)["state"]), "normal")
        self.assertEqual(str(self.find("Reference", main=True)["state"]), "normal")  # GPT Image takes references
        self.service.start.assert_not_called()

    def test_cloud_edit_sends_references_its_model_takes(self):
        self.enable()
        file = self.profile / "sample.png"
        Image.new("RGB", (12, 12), "red").save(file)
        self.service.references.add_files([file])
        self.ws.navigate("fill")
        self.select()
        self.assertFalse(self.bar.go.disabled)
        self.assertEqual(self.bar._reference_options({})[0], 15)  # GPT Image: 15 beside the picture
        self.ws.drafts["fill"].set("green foliage")
        self.ws.submit()
        params = self.service.start.call_args.args[1]
        self.assertEqual((params["model"], params["useReferences"]), (MODEL, True))
        self.assertEqual(len(self.service.references.rows()), 1)

    def test_cloud_edit_without_references_is_offered_run_without_them(self):
        # A cloud model that takes none is treated as a local one: Run says it goes without them, Enter refuses.
        self.enable()
        file = self.profile / "sample.png"
        Image.new("RGB", (12, 12), "red").save(file)
        self.service.references.add_files([file])
        facts = {"tasks": ["generate", "edit", "remove", "outpaint"], "name": "GPT Image", "provider": "openai",
                 "references": {}, "takes_references": False}
        with patch.object(self.cloud, "describe", return_value=facts):
            self.ws.navigate("fill")
            self.select()
            self.assertFalse(self.bar.go.disabled)
            self.ws.drafts["fill"].set("green foliage")
            self.ws.submit()
            self.service.start.assert_not_called()
            self.find("Run without references", main=True)
            self.ws.submit(skip_references=True)
        params = self.service.start.call_args.args[1]
        self.assertEqual(params["model"], MODEL)
        self.assertNotIn("useReferences", params)
        self.assertEqual(len(self.service.references.rows()), 1)

    def labels(self):
        return [w.cget("text") for w in self.widgets(tk.Label, main=True)]

    def test_edit_whole_picture_with_a_model_that_makes_one(self):
        # GPT Image changes a whole picture by an instruction (0.51): Edit offers it beside the selection.
        self.enable()
        self.ws.navigate("fill")
        self.select()
        self.assertIn("This changes only the selection", self.labels())
        self.find("Whole picture", main=True).invoke()
        self.ws.sync()
        self.assertIn("This changes the whole picture", self.labels())
        self.assertIn("Edit whole picture", self.labels())
        self.ws.drafts["fill"].set("Make it night")
        self.ws.submit()
        self.assertIs(self.service.start.call_args.args[1]["wholePicture"], True)
        self.find("Only the selection", main=True).invoke()
        self.ws.sync()
        self.service.start.reset_mock()
        self.ws.submit()
        self.assertNotIn("wholePicture", self.service.start.call_args.args[1])
        # No selection: the whole picture, said in the title, and Run is on.
        self.fixture.pc["selection"] = None
        self.ws.sync()
        self.assertIn("Edit whole picture", self.labels())
        self.assertEqual(str(self.find("Run edit", main=True)["state"]), "normal")
        self.service.start.reset_mock()
        self.ws.submit()
        params = self.service.start.call_args.args[1]
        self.assertEqual((params["model"], params["wholePicture"]), (MODEL, True))
