# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Generate history is bounded and in memory. No editor or generation calls."""

import dataclasses
import io
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT.parent / "gimp-roodini")]
try:
    from roodini_photocraft import canvas_recents, canvas_tools, ui
finally:
    del sys.path[:3]


def sample_png():
    image = io.BytesIO()
    Image.new("RGB", (80, 70), "green").save(image, format="PNG")
    return image.getvalue()


class RecentTests(unittest.TestCase):
    def test_worker_stores_five_tiles_only_for_this_service(self):
        service = SimpleNamespace()
        png = sample_png()
        worker = threading.Thread(target=canvas_recents.record, args=(service, [png] * 9, "train", (512, 512)))
        worker.start()
        worker.join(3)
        other = SimpleNamespace()
        canvas_recents.record(other, [b"invalid", None], "boat")
        self.assertFalse(hasattr(other, "_canvas_recents"))
        items = service._canvas_recents
        self.assertEqual(len(items), 5)
        self.assertEqual(items[0].size, (512, 512))
        self.assertEqual(items[0].tile, (55, 48))  # its own shape, 48 px high (round 2 #16)
        self.assertEqual(len(items[0].rgb), 3 * 55 * 48)
        self.assertEqual(items[0].rgb[:3], bytes((0, 128, 0)))
        canvas_recents.record(service, png, "ship")
        self.assertEqual([r.prompt for r in service._canvas_recents], ["ship", "train", "train", "train", "train"])

    def test_layer_and_decoded_image_are_read_only(self):
        service = SimpleNamespace()
        image = Image.new("RGBA", (12, 35), "red")
        layer = SimpleNamespace(origin=SimpleNamespace(width=12, height=35), rgba=image.tobytes())
        canvas_recents.record(service, [layer, image], "Cloud")
        first, second = service._canvas_recents
        self.assertEqual(first, second)
        self.assertEqual(first.size, (12, 35))
        self.assertEqual(image.tobytes(), layer.rgba)
        self.assertEqual(first.rgb[:3], b"\xff\0\0")

    def test_shift_click_uses_prompt_without_submitting_and_a_click_never_does(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        root.withdraw()
        try:
            service = SimpleNamespace(start=Mock())
            history = []

            def keep_unsent(text, replacement=""):
                history.insert(0, text)
                return True

            ws = SimpleNamespace(notice=Mock())
            card = SimpleNamespace(bar=SimpleNamespace(service=service, keep_unsent=keep_unsent), ws=ws)
            prompt = tk.StringVar(master=root, value="a draft not run yet")
            row = tk.Frame(root)
            refresh = canvas_recents.populate(card, row, prompt)
            holder = row.winfo_children()[0]
            self.assertEqual(holder.winfo_children(), [])
            canvas_recents.record(service, [sample_png()], "Beach 🌅")
            with patch.object(tk.Misc, "bind", autospec=True, side_effect=tk.Misc.bind) as bind:
                refresh()
            button = holder.winfo_children()[1]
            self.assertIn("Beach", button.tip_text)
            self.assertIn("Shift-click to use its words, shape and references again.", button.tip_text)
            self.assertEqual((button.symbol.width(), button.symbol.height()), (55, 48))  # the batch just made
            refresh()
            self.assertIs(button, holder.winfo_children()[1])
            # A plain click on a picture Roodini cannot show changes nothing and says how to use its prompt.
            service._canvas_recents = (dataclasses.replace(service._canvas_recents[0], whole=b""),)
            refresh()
            button = holder.winfo_children()[1]
            button.invoke()
            self.assertEqual(prompt.get(), "a draft not run yet")
            ws.notice.assert_called_once_with(canvas_recents.NOT_HERE)
            shift = next(c.args[2] for c in bind.call_args_list if c.args[:2] == (button, "<Shift-Button-1>"))
            self.assertEqual(shift(SimpleNamespace()), "break")
            self.assertEqual(prompt.get(), "Beach 🌅")
            self.assertEqual(history, ["a draft not run yet"])  # the replaced text went to History first
            ws.notice.assert_called_with(canvas_tools.KEPT_PROMPT)
            self.assertTrue(canvas_recents.record(service, [sample_png()] * 5, "new"))
            refresh()
            self.assertIn("5", holder.winfo_children()[0]["text"])
            self.assertEqual(len(holder.winfo_children()[1:]), 5)
            canvas_recents.record(service, [sample_png()], "newer")
            refresh()
            buttons = holder.winfo_children()[1:]
            self.assertEqual([b.symbol.height() for b in buttons], [48, 32, 32, 32, 32])  # older prompts stay small
            service.start.assert_not_called()
        finally:
            root.update_idletasks()
            ui.FONTS = None
            ui._cache.clear()
            root.destroy()
