# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.53: what hangs on a picked object comes afterwards. The pick goes in at once; after a second of rest Select's
model is asked what is attached to it, and [Add it] loads what it found without asking again.

On test_v53_pick_queue's rig: a whole Service on a stand-in for PhotoCraft. No network."""

import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_v52_select as v52  # noqa: E402
import test_v53_pick_queue as queue  # noqa: E402
from PIL import ImageChops  # noqa: E402
from roodini_photocraft import pick_queue  # noqa: E402
from roodini_photocraft.pick_queue import Pick  # noqa: E402

CUP = v52.CUP
SPOON = v52.soft("rectangle", (268, 150, 380, 170))  # it leans on the cup
BOTH = ImageChops.lighter(CUP, SPOON)


class Attached(queue.Case):
    def setUp(self):
        super().setUp()
        for name, value in (("REST", 0.05), ("NEWS", 0.2)):
            stack = patch.object(pick_queue, name, value)
            stack.start()
            self.addCleanup(stack.stop)
        self.looks, self.whole = [], BOTH

        def whole(_app, _source, matte, words, cancel):
            self.looks.append((matte.tobytes() == CUP.tobytes(), words, cancel))
            if isinstance(self.whole, Exception):
                raise self.whole
            return matte if self.whole is None else self.whole

        self.model.whole = whole

    def rest(self, seconds=0.4):
        """Tk's turns for a while, as Workspace.sync makes them."""
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            self.picks.pump()
            self.turn()
            time.sleep(0.01)

    def picked(self, *args, **more):
        self.click(*args, **more)
        self.over()

    def test_the_pick_is_in_before_parts_are_looked_for(self):
        self.picked()
        self.assertEqual((self.picks.told.kind, self.selected()), ("done", CUP.tobytes()))
        self.picks.pump()
        self.assertEqual(self.looks, [])  # the hand has not rested yet
        self.rest()
        self.assertEqual([look[:2] for look in self.looks], [(True, "")])
        self.assertEqual(self.selected(), CUP.tobytes())  # nothing is added by itself
        extra, whole, name = self.picks.parts
        self.assertEqual(name, "")
        self.assertEqual(whole.image().tobytes(), BOTH.point(lambda v: 0 if v < 6 else v).tobytes())
        self.assertEqual(extra.getpixel((340, 160)), 255)
        self.assertEqual(extra.getpixel((210, 170)), 0)
        self.assertIsNone(self.picks._last.matte)  # as large as the picture, and not needed any more
        self.rest(0.2)
        self.assertEqual(len(self.looks), 1)  # asked once

    def test_it_is_named(self):
        """0.57: "It has more attached to it. Add it" added somebody's shoe to a garden hose."""
        for said, words, name in (("the spoon", "", "the spoon"), ("the spoon", "the cup", "the spoon"),
                                  ("the cup", "the red Cup", ""), ("", "", "")):  # the rest of the thing itself
            with self.subTest(said=said, words=words):
                self.model.name_of.reset_mock()
                self.model.name_of.return_value = said
                self.picks.add(Pick("describe", words=words) if words else Pick("click", "replace", (0.4, 0.4)))
                self.over()
                self.rest()
                self.assertEqual(self.picks.parts.name, name)
                asked = self.model.name_of.call_args.args[2].convert("L")
                self.assertEqual((asked.getpixel((340, 160)), asked.getpixel((210, 170))), (255, 0))  # of what is added

    def test_the_offer_does_not_wait_for_the_name(self):
        held = threading.Event()
        self.addCleanup(held.set)
        self.model.name_of = Mock(side_effect=lambda *_: held.wait(queue.LONG) and "the spoon")
        self.picked()
        self.rest()
        self.assertEqual(self.picks.parts.name, "")
        held.set()
        self.until(lambda: self.picks.parts.name)
        self.assertEqual(self.picks.parts.name, "the spoon")
        self.model.name_of.side_effect = OSError("busy")
        self.picked()
        self.rest()
        self.assertEqual(self.picks.parts.name, "")

    def test_only_after_a_click_a_box_or_words_in_new_and_add(self):
        self.picture.selection = v52.soft("rectangle", (20, 20, 100, 100))
        for pick, asked in ((Pick("click", "add", (0.4, 0.4)), 1), (Pick("box", "replace", (0.2, 0.2, 0.7, 0.8)), 1),
                            (Pick("describe", words="the cup"), 1), (Pick("click", "subtract", (0.4, 0.4)), 0),
                            (Pick("click", "intersect", (0.4, 0.4)), 0), (Pick("exact"), 0)):
            with self.subTest(pick.action, mode=pick.operation), patch("roodini_photocraft.exact.find",
                                                                       return_value=(CUP, False)):
                self.picture.selection = v52.soft("rectangle", (140, 90, 300, 300))
                self.pc.step("Lasso")
                self.looks.clear()
                self.picks.add(pick)
                self.over()
                self.rest(0.2)
                self.assertEqual(len(self.looks), asked)

    def test_not_where_the_artist_switched_it_off(self):
        self.ws.bar.select_view_panel.whole = Mock(get=lambda: False)
        self.picked()
        self.rest()
        self.assertEqual((self.looks, self.picks.parts), ([], None))

    def test_nothing_is_asked_while_picks_run(self):
        self.picked()
        self.model.go = threading.Event()
        self.click("add")
        self.rest(0.3)
        self.assertEqual(self.looks, [])
        self.model.go.set()
        self.over()
        self.rest()
        self.assertEqual(len(self.looks), 1)

    def test_a_new_pick_ends_the_look(self):
        held = threading.Event()
        self.addCleanup(held.set)

        def slow(_app, _source, matte, _words, cancel):
            self.looks.append(cancel)
            held.wait(queue.LONG)
            return BOTH

        self.model.whole = slow
        self.picked()
        self.rest(0.2)
        (cancel,) = self.looks
        self.assertFalse(cancel())
        self.model.go = threading.Event()
        self.click("add")
        self.assertTrue(cancel())  # the engine is free for the click
        held.set()
        self.rest(0.1)
        self.assertIsNone(self.picks.parts)
        self.model.go.set()

    def test_offered_only_while_the_selection_is_the_picks(self):
        ends = {
            "a new selection": lambda: (setattr(self.picture, "selection", SPOON.copy()), self.pc.step("Lasso")),
            "Undo on the bar": lambda: self.picks.undo_done(),
            "another tool": lambda: setattr(self.ws, "mode", "remove"),
            "Esc": lambda: self.picks.cancel(),
            "a hidden Roodini": lambda: self.picks.drop_waiting(),
            "a new pick": lambda: self.click(),
        }
        for name, end in ends.items():
            with self.subTest(name):
                self.ws.mode = "select"
                self.picked()
                self.rest()
                self.assertIsNotNone(self.picks.parts)
                end()
                self.rest(0.3) if name != "a new pick" else None
                self.assertIsNone(self.picks.parts)
                self.over()

    def test_adding_asks_no_model(self):
        self.picked()
        self.rest()
        asked = len(self.model.asked)
        self.assertTrue(self.picks.add(Pick("parts", "add", lit=self.picks.parts.whole)))
        self.over()
        told = self.picks.told
        self.assertEqual((told.kind, told.outcome.action, told.outcome.operation), ("done", "parts", "add"))
        self.assertEqual((len(self.model.asked), self.picks.parts), (asked, None))
        self.assertEqual(self.picture.selection.getpixel((340, 160)), 255)
        self.assertEqual(self.picture.history, ["Open", "Load Transparency", "Load Transparency"])
        self.rest(0.2)
        self.assertEqual(len(self.looks), 1)  # nor what hangs on that

    def test_a_failed_look_says_nothing(self):
        for whole in (None, RuntimeError("busy")):
            with self.subTest(whole):
                self.whole = whole
                self.picked()
                told = self.picks.told
                self.rest()
                self.assertIsNone(self.picks.parts)
                self.assertIs(self.picks.told, told)
                self.assertIsNone(self.ws.told)

    def test_a_haze_is_no_part(self):
        self.whole = ImageChops.lighter(CUP, SPOON.point(lambda v: v // 4))
        self.picked()
        self.rest()
        self.assertIsNone(self.picks.parts)


if __name__ == "__main__":
    unittest.main()
