# SPDX-License-Identifier: Apache-2.0
"""The Computer bar says its computer's state in words on a second line; the dot is never the only sign. Select looks at
its computer too (round 2 #14 reverses 0.43.1's neutral Select dot on purpose)."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT.parent / "gimp-roodini")]
try:
    from roodini_photocraft import canvas_strip
finally:
    del sys.path[:3]


class EngineDotTests(unittest.TestCase):
    def paint(self, state, words):
        strip = Mock(hover=None)
        display = SimpleNamespace(status=words, source="Studio", engine_state=state, engine_tip="Studio tip.",
                                  setup_line="")
        with patch.object(canvas_strip.ui, "dot") as dot, patch.object(canvas_strip.ui, "rrect") as ring, \
                patch.object(canvas_strip.ui, "icon"), \
                patch.object(canvas_strip.ui, "ellipsize", side_effect=lambda text, *_: text):
            canvas_strip.Strip._paint_engine(strip, display)
        return strip, dot, ring

    def test_each_state_draws_its_word_and_colour(self):
        for state, words, colour in (("ready", "ready", canvas_strip.MINT),
                                     ("cloud", "cloud service", canvas_strip.MINT),
                                     ("not answering", "not answering", canvas_strip.WARN),
                                     ("not installed", "not installed", canvas_strip.WARN)):
            with self.subTest(state=state):
                strip, dot, _ring = self.paint(state, words)
                self.assertEqual(dot.call_args.args[0], colour)
                labels = {c.args[2]: c.args[3] for c in strip._label.call_args_list}
                self.assertEqual(labels, {"Studio": canvas_strip.TEXT, words: colour})
                self.assertEqual(strip._spot.call_args_list[0].args[2], "Studio tip.")  # the tooltip is the sentence

    def test_connecting_and_starting_draw_a_ring(self):
        for state, words in (("connecting", "connecting…"), ("starting", "starting…")):
            with self.subTest(state=state):
                strip, dot, ring = self.paint(state, words)
                dot.assert_not_called()
                self.assertEqual(ring.call_args_list[0].args[:4], (9, 9, 4.5, canvas_strip.BG))
                self.assertIn(words, [c.args[2] for c in strip._label.call_args_list])

    def test_the_strip_has_room_for_two_lines(self):
        self.assertEqual(canvas_strip.SIZES["engine"], (234, 48))
