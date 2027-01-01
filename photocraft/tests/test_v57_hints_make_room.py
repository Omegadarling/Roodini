# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57: a hint leaves the photo free when there is something to see in it. It goes when what was marked or a result appears, and one
that comes by key keeps off what is marked where there is room elsewhere (ui.Tips, canvas_bar.Workspace)."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_v52_show as show  # noqa: E402
import test_v57_keys as keys  # noqa: E402
from roodini_photocraft import ui  # noqa: E402

LEFT, TOP = show.SCREEN[:2]
LONG = show.WhereAHintGoes.LONG


class TheHint(show.HintRig):
    def setUp(self):
        super().setUp()
        self.bar = self.card(500, 1000, 600, 116)
        self.control = self.button(self.bar, 20, 72, 80, 30, text=LONG)

    def by_key(self, marked):
        """The hint of the control the keyboard has come to, with ``marked`` in the photo."""
        self.root._roodini_tip_marked = lambda: marked
        box = self.box(self.control)
        ui.point_out(self.control, LONG, ((box[0] + box[2]) // 2, (box[1] + box[3]) // 2))
        self.shown()
        hint = self.hint()
        ui.hide_tip(self.bar)
        return hint

    def test_by_key_it_keeps_off_what_is_marked(self):
        usual = self.by_key(None)
        bar = self.box(self.bar)
        self.assertEqual(usual[3], bar[1] - ui.TIP_GAP)
        marked = LEFT + 450, TOP + 700, LEFT + 560, TOP + 990
        self.assertTrue(show.overlap(usual, marked))
        hint = self.by_key(marked)
        self.assertFalse(show.overlap(hint, marked), hint)
        self.assertFalse(show.overlap(hint, bar), hint)
        self.assertEqual(self.by_key((LEFT + 1500, TOP + 100, LEFT + 1600, TOP + 200)), usual, "nothing in its way")

    def test_where_there_is_no_room_it_is_where_it_always_was(self):
        usual = self.by_key(None)
        self.assertEqual(self.by_key(show.SCREEN), usual)

    def test_a_pointer_has_asked_for_it_there(self):
        self.root._roodini_tip_marked = lambda: (*show.SCREEN[:2], LEFT + 1100, TOP + 995)
        self.move(self.control)
        self.shown()
        self.assertEqual(self.hint()[3], self.box(self.bar)[1] - ui.TIP_GAP)

    def test_it_goes_when_something_new_shows(self):
        """A large card about lemons lay on the flower that had just been marked."""
        self.move(self.control)
        self.shown()
        ui.news(self.root)
        self.assertIsNone(self.tips.window)
        self.move(self.control, 9, 9)
        self.none_comes()
        self.away()
        self.move(self.control)
        self.shown()  # asked for anew

    def test_nor_does_one_come_that_was_about_to(self):
        self.move(self.control)
        ui.news(self.root)
        self.none_comes()


class TheWorkspace(keys.Rig):
    def setUp(self):
        super().setUp()
        self.sync()
        self.goes = patch.object(ui, "news").start()
        self.addCleanup(patch.stopall)

    def new(self):
        self.goes.reset_mock()
        self.sync()
        return self.goes.called

    def test_what_is_new_in_the_photo(self):
        self.assertFalse(self.new())
        self.pc.update(selection=[10, 10, 90, 40], selectionKey="s2")
        self.assertTrue(self.new())
        self.assertFalse(self.new())
        self.ws.picks.parts = SimpleNamespace(extra=SimpleNamespace(box=(5, 5, 20, 20)), whole=None, name="")
        self.assertTrue(self.new(), "an offer")
        self.assertFalse(self.new())
        self.ws.picks.parts = None
        self.service.state.snapshot.return_value = {**self.service.state.snapshot.return_value, "shown": 1}
        self.assertTrue(self.new(), "another result")

    def test_where_the_marked_thing_lies(self):
        self.pc.update(selection=[100, 50, 200, 100], view={"zoom": 0.5, "center": [1000, 750], "ppp": 1.0, "canvas": [0, 0, 1920, 1080], "window": [1920, 1080]})
        self.assertEqual(self.ws.marked_on_screen(), (510, 190, 610, 240))
        self.ws.picks.parts = SimpleNamespace(extra=SimpleNamespace(box=(300, 150, 500, 190)), whole=None, name="")
        self.assertEqual(self.ws.marked_on_screen(), (510, 190, 710, 260), "with what is offered")
        self.ws.picks.parts = None
        self.pc["selection"] = None
        self.assertIsNone(self.ws.marked_on_screen())


if __name__ == "__main__":
    unittest.main()
