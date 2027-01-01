# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57: what the second pair of eyes found in the press that waits (later), the one frame (canvas_keys) and the hints that make room
(canvas_bar). Each of these failed on the code it was written for."""

import sys
import time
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

import test_v53_bar as slim  # noqa: E402
import test_v57_keys as keys  # noqa: E402
import test_v57_later as waiting  # noqa: E402
from roodini_photocraft import canvas_actions, later, ui  # noqa: E402


class WhatComesAfterTheButton(keys.Rig):
    """A button is pressed while the picture is being read, and the hand goes on in the photo."""

    def gone_on(self, action):
        """What the command of ``action`` is asked while it waits, for a press ``where`` in PhotoCraft."""
        with patch.object(canvas_actions, "run_editor") as run:
            self.ws._editor(action, self.pc["documentKey"])
            until = time.monotonic() + 5
            while not run.called and time.monotonic() < until:
                time.sleep(0.01)
        asked = run.call_args.kwargs["gone_on"]

        def ask(where):
            self.hand.press = time.monotonic() + 1, "photocraft", where
            return bool(asked and asked())

        return ask

    def test_the_brush_still_comes_for_whoever_begins_to_paint(self):
        """They pressed the brush and painted at once: that is what it was pressed for. It never came, and the photo was moved."""
        self.assertFalse(self.gone_on("add")(keys.PICTURE))

    def test_but_not_for_whoever_takes_another_tool(self):
        self.assertTrue(self.gone_on("add")(keys.PANELS))

    def test_undo_is_over_once_they_paint(self):
        self.assertTrue(self.gone_on("undo")(keys.PICTURE))


class EscFromPhotoCraft(waiting.Rig):
    """After a click on Roodini the keyboard is PhotoCraft's again: Esc comes from there, through Windows."""

    def setUp(self):
        super().setUp()
        self.ws._remove_picked()
        self.turn()
        self.assertTrue(self.later.waits)

    def test_it_drops_the_press(self):
        self.step()
        self.assertIn("escape", self.wanted())
        self.step("escape")
        self.assertFalse(self.later.waits)
        self.read()
        self.assertEqual(self.begun, [])

    def test_also_while_the_line_says_that_it_begins_by_itself(self):
        """Esc closed the line, and the removal began all the same."""
        with patch.object(later, "SOON", -1):
            self.turn()
        self.step("escape")
        self.read()
        self.assertEqual((self.begun, self.said()), ([], []))

    def test_the_line_goes_with_the_press(self):
        """"Then it begins by itself" stood there for somebody who had gone on, and nothing began."""
        for name, ends in (("a press in PhotoCraft", lambda: setattr(self.hand, "press", (time.monotonic() + 1, "photocraft", keys.PICTURE))),
                           ("Esc on a bar", self.ws.escape)):
            with self.subTest(name):
                if not self.later.waits:
                    self.hand.press = None
                    self.ws._remove_picked()
                    self.turn()
                with patch.object(later, "SOON", -1):
                    self.turn()
                self.assertEqual(self.said(), [later.WAITS])
                ends()
                self.turn()
                self.assertEqual((self.later.waits, self.said()), (False, []))


class EscAfterItHasBegun(waiting.Rig):
    def test_it_stops_the_job(self):
        """A removal that had waited for some seconds went on: PhotoCraft had the keyboard by then."""
        self.ws._remove_picked()
        self.turn()
        self.assertTrue(self.later.waits)
        self.read()
        self.assertEqual(len(self.begun), 1)
        self.service.state.snapshot.return_value = {**slim.IDLE, "previewSeq": 0, **slim.OTHER}
        self.service.busy.return_value = True
        self.sync()
        self.step()
        self.assertIn("escape", self.wanted())
        with patch.object(self.ws, "cancel_job") as stops:
            self.step("escape")
        stops.assert_called_once_with()


class TheHintStays(keys.Rig):
    def test_when_only_the_name_of_an_offer_has_come(self):
        """The name comes a moment after the offer, and nothing new shows in the photo: whoever read the hint of Add it lost it."""
        extra = SimpleNamespace(box=(5, 5, 20, 20))
        self.ws.picks.parts = SimpleNamespace(extra=extra, whole=None, name="")
        self.sync()
        with patch.object(ui, "news") as goes:
            self.ws.picks.parts = SimpleNamespace(extra=extra, whole=None, name="the stem")
            self.sync()
        goes.assert_not_called()


class AnotherComputer(unittest.TestCase):
    def test_the_words_are_true_while_a_computer_is_checked(self):
        """The lock is held for that, too, and then nobody looks at a picture and PhotoCraft is not busy."""
        for words in (later.WAITS, later.TOO_LONG):
            self.assertNotRegex(words, "picture|PhotoCraft")


if __name__ == "__main__":
    unittest.main()
