# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Exercise both inventories inside the actual Canvas panel with disposable preferences."""

import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import patch

if __package__:
    from . import key_ring  # noqa: F401  (no test asks for real keys)
    from . import test_canvas_bar as canvas
else:
    import key_ring  # noqa: F401
    import test_canvas_bar as canvas

from roodini_photocraft import canvas_widgets, cloud_catalog, cloud_models, cloud_settings


class ModelListTests(unittest.TestCase):
    def setUp(self):
        self.fixture = canvas.CanvasTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.bar = self.fixture.bar
        self.ws = self.fixture.canvas
        self.errors = []
        self.bar.root.report_callback_exception = lambda kind, value, tb: self.errors.append(value)
        self.bar.refresher.get()["rows"] = [
            {"name": f"Model {i:02}", "id": f"m{i}", "installed": True, "runnable": True, "capabilities": ["fill"]}
            for i in range(32)
        ]
        self.cloud = self.fixture.service.cloud = cloud_settings.CloudSettings(self.bar.settings_file.parent)
        self.ws.panel("models")
        self.card = self.ws.side

    def tearDown(self):
        self.assertFalse(self.errors)
        self.fixture.service.start.assert_not_called()
        del self.card, self.bar, self.ws, self.cloud

    def resize(self, width, height):
        self.ws.models_size = width, height
        self.ws.sync()
        # Withdrawn toplevels do not get a window-manager layout pass. Trigger
        # a request so Tk sizes the real child frames to the canvas item.
        self.card.body.configure(padx=1)
        self.bar.root.update_idletasks()
        self.card.body.configure(padx=0)
        self.bar.root.update_idletasks()
        self.assertEqual(self.card.size, (width, height))
        return self.card.model_list

    @staticmethod
    def visible(listing):
        view = listing.canvas
        top = view.canvasy(0)
        bottom = top + view.winfo_height()
        return [i for i, cell in enumerate(listing.cells)
                if cell.winfo_y() >= top and cell.winfo_y() + cell.winfo_height() <= bottom]

    def find(self, text, root=None):
        return next(b for b in self.fixture._widgets(root or self.card.body, tk.Button) if b.cget("text").strip() == text)

    def choose(self, before, after):
        def pick(_, menu, **_more):
            menu.invoke(after)
            menu.destroy()
        with patch.object(canvas_widgets, "popup", side_effect=pick):
            self.find(before + "   ▾").invoke()
        self.ws.sync()
        self.bar.root.update_idletasks()

    def test_height_adds_rows_and_width_adds_columns_without_recreating_widgets(self):
        listing = self.resize(520, 474)
        cells = listing.cells.copy()
        small = self.visible(listing)
        self.resize(520, 900)
        tall = self.visible(listing)
        self.resize(1000, 900)
        wide = self.visible(listing)
        self.assertGreater(len(tall), max(4, len(small)))
        self.assertGreaterEqual(len(wide), 2 * len(tall))
        self.assertEqual(listing.columns, 2)
        self.assertEqual(cells, listing.cells)
        self.assertFalse(self.card.vertical.winfo_manager())
        self.assertFalse(self.card.horizontal.winfo_manager())
        self.assertEqual(self.card.window.state(), "withdrawn")
        self.assertTrue(listing.canvas.yview()[1] < 1)
        self.assertEqual(self.card.wheel(SimpleNamespace(delta=-120)), "break")
        self.assertGreater(listing.canvas.yview()[0], 0)
        listing.more.invoke()
        self.bar.root.update_idletasks()
        first = min(self.visible(listing))
        self.resize(520, 750)
        self.assertIn(first, self.visible(listing))
        self.assertLess(listing.canvas.yview()[0], 1)
        listing.canvas.yview_moveto(1)
        self.assertIn(31, self.visible(listing))

    def test_cloud_filter_and_scroll_survive_resize_and_add(self):
        rows = [
            {"id": f"cloud:openrouter:studio/image-{i}", "provider": "openrouter", "name": f"Image {i:02}",
             "tasks": ["generate"], "supports_n": False, "ratios": ["1:1"], "resolution": None}
            for i in range(58)
        ]
        with patch.object(cloud_catalog, "discover", return_value=rows):
            self.cloud.refresh_models("openrouter")
        self.choose("ComfyUI", "OpenRouter")
        listing = self.resize(520, 900)
        self.assertEqual(len(listing.cells), 58)
        self.assertGreater(len(self.visible(listing)), 4)
        cells = listing.cells.copy()
        field = next(self.fixture._widgets(self.card.body, tk.Entry))
        field.insert(0, "Image ")
        self.assertEqual(listing.cells, cells)
        field.delete(0, "end")
        listing.canvas.yview_moveto(0.55)
        self.bar.root.update_idletasks()
        shown = self.visible(listing)
        self.resize(1080, 850)
        self.assertIn(min(shown), self.visible(listing))
        index = min(self.visible(listing))
        self.find("Add", listing.cells[index]).invoke()
        self.bar.root.update_idletasks()
        self.assertIs(listing.cells[0], cells[0])
        self.assertIsNot(listing.cells[index], cells[index])
        self.assertIn(index, self.visible(listing))
        # The artist's one added model, beside the other providers' best-of models (the refreshed OpenRouter list
        # replaced OpenRouter's own).
        added = {m["id"]: m["modes"] for m in self.cloud.model_status()["models"] if m["added"]}
        best = {m.id: list(m.default_on) for m in cloud_models.builtin() if m.default_on and m.provider != "openrouter"}
        self.assertEqual(added, {**best, rows[index]["id"]: ["generate"]})
        field.insert(0, "Image 37")
        self.resize(500, 600)
        self.assertEqual(field.get(), "Image 37")
        self.assertEqual(len(listing.cells), 1)
        self.assertEqual(listing.canvas.yview(), (0.0, 1.0))
        field.delete(0, "end")
        self.bar.root.update_idletasks()
        self.assertEqual(self.visible(listing)[0], 0)
        self.choose("OpenRouter", "Anthropic")
        self.assertIsNone(self.card.model_list)
        self.card.wheel(SimpleNamespace(delta=-120))
        self.choose("Anthropic", "ComfyUI")
        self.assertEqual(len(self.card.model_list.cells), 32)
        self.assertEqual(self.card.size, (500, 600))
