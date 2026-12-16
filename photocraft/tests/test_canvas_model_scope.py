# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Bulk model visibility in the actual Canvas panel and across profile reloads."""

import json
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

if __package__:
    from . import test_canvas_bar as canvas
else:
    import test_canvas_bar as canvas

from openfill_photocraft.web import Api

from openfill.config import Settings, model_visible

ALL = "/api/models/visibility-all"
ONE = "/api/models/visibility"
MODELS = {"create": ["generate"], "brush": ["edit", "remove"], "multi": ["generate", "edit", "remove"]}


class BulkScopeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "settings.json"
        self.path.write_text(json.dumps({
            "hidden_models": ["brush", "other"],
            "active_model": "multi",
            "model_modes": {"multi": ["edit"], "elsewhere": ["remove"]},
        }), encoding="utf8")
        self.app = SimpleNamespace(settings=Settings.load(self.path), paths=SimpleNamespace(config=self.path))
        self.api = Api(SimpleNamespace(app=self.app))

    def switch(self, per_mode):
        return self.api.post(ALL, {"perMode": per_mode, "models": MODELS})

    def test_first_click_uses_one_write_preserves_filters_and_keeps_other_models_untouched(self):
        settings = self.app.settings
        self.assertEqual(settings.saved_model_modes, {})
        with patch.object(settings, "save", wraps=settings.save) as save:
            self.assertEqual(self.switch(True), {"perMode": True, "count": 3})
            self.switch(True)
            save.assert_called_once_with(self.path)
        read = Settings.load(self.path)
        self.assertEqual(read.model_modes, {
            "create": ["generate"], "brush": [], "multi": ["edit"], "elsewhere": ["remove"],
        })
        self.assertEqual(read.active_model, "multi")
        self.assertEqual(read.hidden_models, ["brush", "other"])
        self.assertFalse(model_visible(read, "brush", "edit"))
        self.assertTrue(model_visible(read, "multi", "expand"))
        self.assertFalse(model_visible(read, "multi", "generate"))
        self.assertFalse(model_visible(read, "multi", "remove"))

    def test_global_then_restore_after_restart_and_later_manual_edits_win(self):
        self.switch(True)
        self.api.post(ONE, {"id": "create", "modes": []})
        self.switch(False)
        self.app.settings = settings = Settings.load(self.path)
        self.assertEqual(settings.model_modes, {"elsewhere": ["remove"]})
        self.assertEqual(settings.saved_model_modes, {"multi": ["edit"], "brush": [], "create": []})
        self.assertFalse(model_visible(settings, "create", "generate"))
        self.assertTrue(model_visible(settings, "multi", "generate"))
        self.api.post(ONE, {"id": "brush", "visible": True})
        self.assertNotIn("brush", settings.saved_model_modes)
        self.switch(True)
        self.assertEqual(settings.model_modes["brush"], ["edit", "remove"])
        self.assertEqual(settings.model_modes["multi"], ["edit"])
        self.assertEqual(settings.model_modes["create"], [])
        self.assertEqual(Settings.load(self.path).saved_model_modes, {})

    def test_write_errors_reverse_the_whole_change(self):
        self.switch(True)
        before = self.path.read_bytes()
        settings = self.app.settings
        with patch.object(Settings, "save", side_effect=OSError("offline")), self.assertRaises(OSError):
            self.switch(False)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(settings, Settings.load(self.path))

    def test_invalid_requests_never_commit_a_partial_change(self):
        invalid = [
            {"perMode": 1, "models": MODELS},
            {"perMode": True, "models": []},
            {"perMode": True, "models": {}},
            {"perMode": True, "models": {"create": []}},
            {"perMode": True, "models": {**MODELS, "bad": ["select"]}},
            {"perMode": True, "models": {**MODELS, "cloud:openai:example": ["generate"]}},
            {"perMode": False, "models": MODELS, "visible": False},
        ]
        with patch.object(Settings, "save") as save:
            for body in invalid:
                with self.subTest(body=body), self.assertRaises(ValueError):
                    self.api.post(ALL, body)
            save.assert_not_called()
        self.assertEqual(self.app.settings, Settings.load(self.path))


class CanvasScopeTests(unittest.TestCase):
    def setUp(self):
        fixture = self.fixture = canvas.CanvasTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.bar, self.ws = fixture.bar, fixture.canvas
        self.errors = []
        self.bar.root.report_callback_exception = lambda kind, value, tb: self.errors.append(value)
        self.settings = fixture.service.app.settings
        self.settings.hidden_models = ["brush"]
        self.settings.model_modes = {"multi": ["edit"]}
        rows = [
            {"name": name.title(), "id": name, "installed": True, "runnable": True, "partial": False,
             "active": False, "remote": True, "capabilities": ["fill"], "supportedModes": modes, "size": "1 GB"}
            for name, modes in MODELS.items()
        ]
        rows.extend([dict(rows[0], id="asset", name="Asset", runnable=False),
                     dict(rows[0], id="download", name="Download", installed=False)])
        self.bar.refresher.get()["rows"] = rows
        self.ws.panel("models")
        self.panel = self.ws.side
        self.toggle = next(b for b in self.widgets(tk.Checkbutton) if b.cget("text") == "Per mode for all")

    def tearDown(self):
        self.assertFalse(self.errors)
        self.fixture.service.start.assert_not_called()
        del self.bar, self.ws, self.toggle, self.panel, self.settings

    def widgets(self, kind):
        return list(self.fixture._widgets(self.panel.body, kind))

    def state(self):
        return self.toggle.getvar(self.toggle.cget("variable"))

    def test_bulk_switch_ignores_search_and_rebuilds_rows_in_place(self):
        self.assertEqual(self.state(), "mixed")
        field = self.widgets(tk.Entry)[0]
        field.insert(0, "Create")
        self.ws.sync()
        self.assertEqual(len(self.panel.model_list.cells), 1)
        with patch.object(self.bar.api, "post", wraps=self.bar.api.post) as post:
            self.toggle.invoke()
            post.assert_called_once_with(ALL, {"perMode": True, "models": MODELS})
        self.assertEqual(self.state(), "all")
        self.assertEqual(self.settings.model_modes, {"multi": ["edit"], "brush": [], "create": ["generate"]})
        self.assertEqual(field.get(), "Create")
        self.assertIn("Generate", [b.cget("text") for b in self.widgets(tk.Checkbutton)])
        self.toggle.invoke()
        self.assertEqual(self.state(), "none")
        self.assertEqual(self.settings.model_modes, {})
        self.assertIn("Show in dropdown", [b.cget("text") for b in self.widgets(tk.Checkbutton)])
        self.toggle.invoke()
        self.assertEqual(self.settings.model_modes["multi"], ["edit"])
        field.delete(0, "end")
        self.ws.sync()
        self.assertEqual(len(self.panel.model_list.cells), 4)
        self.assertEqual(self.state(), "all")

    def test_failure_restores_mixed_state_and_available_tab_hides_switch(self):
        with patch.object(Settings, "save", side_effect=OSError("read only")):
            self.toggle.invoke()
        self.assertEqual(self.state(), "mixed")
        self.assertIn("Could not save model visibility.", [b.cget("text") for b in self.widgets(tk.Label)])
        self.assertEqual(self.settings.model_modes, {"multi": ["edit"]})
        next(b for b in self.widgets(tk.Button) if b.cget("text") == "Available").invoke()
        self.assertFalse(self.toggle.winfo_manager())
        next(b for b in self.widgets(tk.Button) if b.cget("text") == "Installed").invoke()
        self.assertTrue(self.toggle.winfo_manager())
