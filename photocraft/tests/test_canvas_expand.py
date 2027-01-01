# SPDX-License-Identifier: Apache-2.0
"""Geometry and withdrawn Expand controls. No editor or engine."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk unavailable") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT.parent / "gimp-roodini")]
from roodini_photocraft import canvas_expand as expand  # noqa: E402
from roodini_photocraft import ui  # noqa: E402


class FrameTests(unittest.TestCase):
    def test_margin_parser(self):
        self.assertEqual(expand._parse(("0", "0", "384", "8")), (0, 0, 384, 8))
        for each in ("", "1.0", "-50", "1e3", "99999", " 2", "4097"):
            self.assertIsNone(expand._parse(("0", "0", each, "0")))

    def test_drag_adds_space_and_never_crops(self):
        view = SimpleNamespace(scale=0.25)
        self.assertEqual(expand._drag(view, expand.ZERO, "right", 96, 0), (0, 0, 384, 0))
        self.assertEqual(expand._drag(view, expand.ZERO, "top-left", -8, -10), (32, 40, 0, 0))
        self.assertEqual(expand._drag(view, expand.ZERO, "top-left", 40, 40), expand.ZERO)
        self.assertEqual(expand.thumb_size((3200, 1600)), (640, 320))


class ShapeTests(unittest.TestCase):
    """0.57: nobody has to work out 16:9 on a calculator."""

    PHOTO = 1536, 1024

    def test_what_a_shape_is_called(self):
        for size, name in (((1536, 1024), "3:2"), ((1821, 1024), "16:9"), ((1820, 1024), "16:9"), ((1920, 1080), "16:9"),
                           ((1824, 1024), "about 16:9"), ((1536, 1536), "1:1"), ((1000, 2000), ""), ((3024, 4032), "3:4"),
                           ((2731, 1536), "16:9"), ((1530, 1024), "about 3:2")):
            with self.subTest(size=size):
                self.assertEqual(expand.shape_of(*size), name)

    def test_the_margins_of_each_shape(self):
        for shape, margins in (("16:9", (142, 0, 143, 0)), ("1:1", (0, 256, 0, 256)), ("4:3", (0, 64, 0, 64)),
                               ("9:16", (0, 853, 0, 854)), ("original", (192, 128, 192, 128)),
                               ("3:2", (0, 0, 0, 0))):  # it is 3:2 already
            with self.subTest(shape=shape):
                self.assertEqual(expand.shape_margins(self.PHOTO, shape), margins)

    def test_the_room_goes_where_it_shall(self):
        for side, margins in (("left", (285, 0, 0, 0)), ("right", (0, 0, 285, 0)), ("top", (142, 0, 143, 0))):
            self.assertEqual(expand.shape_margins(self.PHOTO, "16:9", side), margins)
        self.assertEqual(expand.shape_margins(self.PHOTO, "1:1", "top"), (0, 512, 0, 0))
        self.assertEqual(expand.shape_margins(self.PHOTO, "1:1", "left"), (0, 256, 0, 256))

    def test_it_only_ever_adds_and_no_side_is_too_small_or_too_large(self):
        for size in ((1536, 1024), (1024, 1536), (1535, 1024), (1500, 1000), (999, 1003), (64, 64), (6000, 4000)):
            for shape, _words in expand.SHAPES:
                for side, _words, _anchor in expand.SIDES:
                    margins = expand.shape_margins(size, shape, side)
                    if margins is None:
                        continue
                    with self.subTest(size=size, shape=shape, side=side):
                        self.assertTrue(all(n == 0 or expand.SMALLEST <= n <= expand.geometry.MAX_MARGIN for n in margins))
                        self.assertIs(any(margins), shape == "original" or shape not in expand.shape_of(*size))
                        if shape != "original":
                            width, height = size[0] + margins[0] + margins[2], size[1] + margins[1] + margins[3]
                            self.assertIn(shape, expand.shape_of(width, height))
        self.assertIsNone(expand.shape_margins((9000, 1000), "9:16"))


class CardTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        self.root.withdraw()
        self.addCleanup(self.dispose)
        self.pc = {"connected": True, "documentKey": "d", "document": {"width": 1536, "height": 1024}}
        service = Mock()
        service.busy.return_value = False
        service.layers = []
        service.app_for.return_value.settings.remote_fibo = True
        self.bar = SimpleNamespace(service=service, watcher=SimpleNamespace(snapshot=lambda: self.pc.copy()),
                                   call_soon=lambda fn, *args: fn(*args), fonts=ui.fonts(self.root))
        self.ws = SimpleNamespace(width=1200, draft={}, submit=Mock(), panel=Mock(), navigate=Mock(), notice=Mock(),
                                  drafts={"expand": tk.StringVar(self.root, "sky")})
        self.card = SimpleNamespace(ws=self.ws, bar=self.bar, body=tk.Frame(self.root))
        self.card.body.pack()
        load = patch.object(expand, "_thumbnail")
        self.load = load.start()
        self.addCleanup(load.stop)

    def dispose(self):
        self.root.update_idletasks()
        ui._cache.clear()
        ui.FONTS = None
        self.root.destroy()

    def shapes(self, panel):
        """The rows of the menu, by what they say."""
        with patch.object(expand.cw, "popup"):
            panel.shape.invoke()
        menu = panel.shape.menu
        self.addCleanup(menu.destroy)
        return {menu.entrycget(n, "label"): (lambda n=n: menu.invoke(n)) for n in range(menu.index("end") + 1)
                if menu.type(n) != "separator"}

    def test_a_shape_fills_in_the_four_numbers(self):
        self.bar.prefs, self.bar._save_prefs = {}, Mock()
        panel = expand._Expand(self.card)
        self.assertEqual(panel.size_label["text"], "1536 × 1024 px · 3:2")
        rows = self.shapes(panel)
        self.assertEqual([words.split()[0] for words in rows][:7], ["16:9", "3:2", "4:3", "1:1", "4:5", "9:16", "As"])
        rows["16:9   wide, for screens and slides"]()
        self.assertEqual(panel.margins(), (142, 0, 143, 0))
        self.assertEqual(panel.size_label["text"], "1536 × 1024   →   1821 × 1024 px · 16:9")
        rows["New room on the right"]()  # what is there goes over too, and the next shape with it
        self.assertEqual(panel.margins(), (0, 0, 285, 0))
        self.assertEqual(self.bar.prefs[expand.SIDE], "right")
        self.bar._save_prefs.assert_called_once_with()
        panel.take_shape("4:3")
        self.assertEqual(panel.margins(), (0, 64, 0, 64))
        self.ws.notice.assert_not_called()
        panel.take_shape("3:2")  # the photo's own: no room on three sides because "on the right" was chosen last
        self.assertEqual((panel.margins(), panel.size_label["text"]), (expand.ZERO, "1536 × 1024 px · 3:2"))
        self.ws.notice.assert_called_once_with(expand.HAS_IT)
        panel.move_room("top")  # nothing to move: only remembered
        self.assertEqual((panel.margins(), panel.side()), (expand.ZERO, "top"))
        self.ws.submit.assert_not_called()

    def test_a_side_that_would_grow_too_much(self):
        self.bar.prefs, self.bar._save_prefs = {expand.SIDE: "nonsense"}, Mock()
        self.pc["document"] = {"width": 9000, "height": 1000}
        panel = expand._Expand(self.card)
        self.assertEqual(panel.side(), "both")
        panel.take_shape("9:16")
        self.assertEqual(panel.margins(), expand.ZERO)
        self.ws.notice.assert_called_once_with(expand.TOO_LONG.format(most=4096))

    def test_controls_and_dispatch(self):
        panel = expand._Expand(self.card)
        self.load.call_args.args[2](Image.new("RGB", (320, 213), "blue"))
        self.root.update_idletasks()
        self.assertLessEqual(self.card.body.winfo_reqwidth(), 738)
        self.assertLessEqual(self.card.body.winfo_reqheight(), 292)
        self.assertIsNotNone(panel.photo)
        panel.values[2].set("384")
        self.assertIn("1920 × 1024 px", panel.size_label["text"])
        panel.step(0, 8)
        self.ws.submit.assert_not_called()
        panel.submit()
        self.ws.submit.assert_called_once_with(margins=(8, 0, 384, 0))
        panel.close()

    def test_steppers_and_action_fit_at_layout_boundary(self):
        def steppers(widget):
            for child in widget.winfo_children():
                if isinstance(child, tk.Button) and child["text"] in ("+", "−"):
                    yield child
                yield from steppers(child)

        for width in (420, 799, 800, 900):
            with self.subTest(width=width):
                self.ws.width = width
                panel = expand._Expand(self.card)
                self.root.update_idletasks()
                # Leave room for the card border and both workspace margins.
                self.assertLessEqual(self.card.body.winfo_reqwidth(), width - 14)
                buttons = list(steppers(self.card.body))
                self.assertEqual(len(buttons), 8)
                for button in buttons:
                    self.assertGreaterEqual(button.winfo_reqwidth(), 24)
                    self.assertGreaterEqual(button.winfo_reqheight(), 24)
                    self.assertEqual(str(button["takefocus"]), "1")
                buttons[-1].invoke()
                self.assertEqual(panel.margins(), (0, 0, 0, 8))
                buttons[-2].invoke()
                self.assertEqual(panel.margins(), expand.ZERO)
                self.ws.submit.assert_not_called()
                panel.close()
                for child in self.card.body.winfo_children():
                    child.destroy()

    def test_validation_and_document_switch(self):
        panel = expand._Expand(self.card)
        for invalid in ("0", "7", "oops", "-2"):
            panel.values[0].set(invalid)
            panel.submit()
        self.assertEqual(self.ws.notice.call_count, 4)
        panel.values[0].set("120")
        old = self.load.call_args.args[2]
        self.pc["documentKey"] = "e"
        panel.submit()
        self.ws.submit.assert_not_called()
        panel.refresh()
        old(Image.new("RGB", (320, 213), "red"))
        self.assertIsNone(panel.thumbnail)
        self.assertEqual(panel.margins(), expand.ZERO)
        panel.close()

    def test_compact_drag_and_destroy(self):
        self.ws.width = 600
        refresh = expand.build(self.card)
        panel = refresh.__self__
        self.root.update_idletasks()
        self.assertLessEqual(self.card.body.winfo_reqwidth(), 390)
        self.assertLessEqual(self.card.body.winfo_reqheight(), 292)
        x, y = expand.geometry.handle_points(panel.view)["right"]
        panel.press(SimpleNamespace(x=x, y=y))
        panel.release(SimpleNamespace(x=x + 16, y=y))
        self.assertGreater(panel.margins()[2], 0)
        self.ws.submit.assert_not_called()
        self.card.cleanup()
        self.load.call_args.args[2](Image.new("RGB", (320, 213), "blue"))
        self.assertIsNone(panel.thumbnail)
