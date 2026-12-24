# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.54: every card scrolls, whatever the system calls it. The cards listen to <MouseWheel>. Two fingers on a trackpad are
<TouchpadScroll> for Tk 9, which Roodini brings along on a Mac, and a wheel is button 4 or 5 for Tk 8 on Linux."""

import sys
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

if __package__:
    from . import test_canvas_bar as canvas
else:
    import test_canvas_bar as canvas

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from roodini_photocraft import bar as module  # noqa: E402


class EveryCardScrolls(unittest.TestCase):
    def setUp(self):
        self.fixture = canvas.CanvasTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.bar, self.ws, self.root = self.fixture.bar, self.fixture.canvas, self.fixture.bar.root
        size = patch.object(module, "px", lambda n: n)
        size.start()
        self.addCleanup(size.stop)

    def tearDown(self):
        del self.bar, self.ws, self.root, self.fixture

    def ways(self):
        """What this system may say when somebody scrolls down."""
        yield "<MouseWheel>", {"delta": -120}
        if tk.TkVersion >= 9:
            yield "<TouchpadScroll>", {"delta": -90 & 0xFFFF}
        elif self.root.tk.call("tk", "windowingsystem") == "x11":
            yield "<ButtonPress-5>", {}

    def assert_scrolls(self, view, name):
        view.winfo_id()
        self.root.update()
        view.configure(scrollregion=(0, 0, 400, 6000), yscrollincrement=1)
        for event, more in self.ways():
            with self.subTest(name, event=event):
                view.yview_moveto(0)
                view.event_generate(event, **more)
                self.root.update()
                self.assertGreater(view.yview()[0], 0)

    def test_by_the_wheel_and_by_two_fingers(self):
        self.ws.panel("models")
        self.assert_scrolls(self.ws.side.model_list.canvas, "models")
        for name in ("help", "settings", "cloud"):
            self.ws.panel(name)
            card = self.ws.side
            card.window.winfo_id()
            card.vertical.place(x=0, y=0, width=10, height=50)  # there is more than the window shows
            self.assert_scrolls(card.viewport, name)

    def around(self):
        """(a window, what is in it, the turns of a wheel that it hears of)."""
        window = tk.Toplevel(self.root)
        window.withdraw()
        parts = tk.Canvas(window), tk.Text(window)
        for part in parts:
            part.pack()
            part.winfo_id()
        self.root.update_idletasks()
        heard = []
        window.bind("<MouseWheel>", lambda event: heard.append((event.widget, event.delta)))
        return window, *parts, heard

    def sweep(self, widget, *steps, across=0):
        for step in steps:
            self.bar._wheel(SimpleNamespace(widget=widget, type="39", num="??", delta=across << 16 | step & 0xFFFF))

    def test_forty_pixels_are_a_turn(self):
        _window, view, _text, heard = self.around()
        self.sweep(view, -15, -15)
        self.assertEqual(heard, [])
        self.sweep(view, -15)
        self.assertEqual(heard, [(view, -120)])
        self.sweep(view, 30)  # back: what was left of the way down does not count
        self.assertEqual(len(heard), 1)
        self.sweep(view, 10)
        self.assertEqual(heard[1:], [(view, 120)])
        self.sweep(view, 0, 0, across=300)  # to the side
        self.assertEqual(len(heard), 2)
        self.sweep(view, -30000)
        self.assertEqual(heard[2:], [(view, -120)] * 8)

    def test_a_text_that_has_moved_itself_is_not_moved_twice(self):
        window, _view, text, heard = self.around()
        self.sweep(text, -45)
        self.assertEqual(heard, [(window if tk.TkVersion >= 9 else text, -120)])

    def test_the_buttons_of_a_wheel(self):
        """Elsewhere than on Linux, buttons 4 and 5 are those at the side of a mouse."""
        _window, view, _text, heard = self.around()
        for system, expected in (("x11", [(view, 120), (view, -120)]), ("win32", []), ("aqua", [])):
            heard.clear()
            with (self.subTest(system), patch.object(self.bar, "root", wraps=self.root) as root):
                root.tk = SimpleNamespace(call=lambda *_args, system=system: system)
                for num in (4, 5):
                    self.bar._wheel(SimpleNamespace(widget=view, type="4", num=num, delta=0))
            self.assertEqual(heard, expected)


if __name__ == "__main__":
    unittest.main()
