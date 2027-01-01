# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""How long the rest of a job in parts takes (time_left), and that its card says so."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini")]

from roodini_photocraft import canvas_results, time_left, ui  # noqa: E402
from roodini_photocraft.service import JobState, WebRunner  # noqa: E402


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class PartsTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.parts = time_left.Parts(14, self.clock)

    def goes(self, seconds):
        self.clock.now += seconds

    def test_nobody_knows_before_the_first_part_is_done(self):
        self.goes(200)
        self.assertIsNone(self.parts.left())
        self.parts.drawing()
        self.goes(5)
        self.assertIsNone(self.parts.left())

    def test_the_wait_for_the_model_is_not_counted(self):
        """With it, the first word would have been nine minutes in place of two."""
        self.goes(30)
        self.parts.drawing()
        self.goes(10)
        self.parts.done()
        self.assertEqual(self.parts.left(), 130)
        self.parts.drawing()  # of the second part: that is no beginning any more
        self.goes(4)
        self.assertEqual(self.parts.left(), 126)

    def test_it_is_corrected_as_it_goes(self):
        self.goes(10)
        self.parts.done()
        for _ in range(4):
            self.goes(20)
            self.parts.done()
        self.assertEqual(self.parts.left(), 9 * 20)
        self.goes(500)  # one that takes long: never less than what comes after it
        self.assertEqual(self.parts.left(), 8 * 20)

    def test_somebody_else_s_job_in_between_holds_up_one_part_and_not_all_of_them(self):
        """Three minutes behind another job, and the nine parts to come were reckoned with 46 seconds each."""
        for part in range(1, 15):
            self.goes(190 if part == 5 else 10)
            self.parts.done()
            if part < 14:
                self.assertEqual(self.parts.left(), 10 * (14 - part), part)

    def test_a_computer_that_has_become_slower_is_believed_after_three_parts(self):
        for seconds in (*[10] * 6, 30, 30, 30):
            self.goes(seconds)
            self.parts.done()
        self.assertEqual(self.parts.left(), 5 * 30)

    def test_the_last_one(self):
        for _ in range(14):
            self.goes(10)
            self.parts.done()
        self.assertIsNone(self.parts.left())
        self.assertIsNone(time_left.Parts(1, self.clock).left())

    def test_minutes_in_words(self):
        for seconds, words in ((None, ""), (10, "less than a minute left"), (50, "about a minute left"), (89, "about a minute left"),
                               (100, "about 2 minutes left"), (640, "about 11 minutes left")):
            self.assertEqual(time_left.words(seconds), words)


class CardTests(unittest.TestCase):
    def test_the_card_says_it_first(self):
        import tkinter as tk

        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        self.addCleanup(setattr, ui, "FONTS", None)
        self.addCleanup(ui._cache.clear)
        clock, state = Clock(), JobState(state="running", kind="fill", model="FIBO", stage=(0, 14), stage_word="Part", started=1.0)
        state.parts = time_left.Parts(14, clock)
        service = SimpleNamespace(state=state, layers=[], cancel=Mock(), use_finished=Mock(), app=None)
        bar = SimpleNamespace(service=service, profile=ROOT, fonts=ui.fonts(root), tab=Mock())
        card = SimpleNamespace(body=tk.Frame(root), bar=bar, ws=SimpleNamespace(width=680, mode="fill"))
        runner = WebRunner(SimpleNamespace(job_state=state, settings=SimpleNamespace(remote_fibo=True)), "Generative Expand", "FIBO")
        refresh = canvas_results.progress(card)
        model = card.body.winfo_children()[1]
        clock.now += 60  # the model comes
        runner._progress(0.3, "Generating... step 1/4")
        refresh()
        self.assertNotIn("left", model["text"])
        clock.now += 15
        state.parts.done()
        refresh()
        self.assertTrue(model["text"].startswith("About 3 minutes left  |  FIBO"), model["text"])
        state.cancel_requested = True
        refresh()
        self.assertNotIn("left", model["text"])


if __name__ == "__main__":
    unittest.main()
