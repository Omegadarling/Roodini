# SPDX-License-Identifier: Apache-2.0
"""A click for "make the red leather jacket green" takes the jacket, and not the woman who wears it (Edit's "Point at it")."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import test_v53_pick_queue as queue
from PIL import Image, ImageDraw
from roodini_photocraft import selection, wevisone
from roodini_photocraft.pick_queue import Pick
from roodini_photocraft.selection_cache import Cut
from roodini_photocraft.wevisone import WeVisOne

from roodini.backend import GenerationCancelled

SIZE = (300, 400)
ON_IT, BESIDE = (0.5, 0.6), (0.1, 0.1)


def box(*corners):
    mask = Image.new("L", SIZE)
    ImageDraw.Draw(mask).rectangle(corners, fill=255)
    return mask


HER, JACKET, WALL = box(80, 40, 220, 399), box(90, 160, 210, 300), box(0, 0, 299, 399)


class Clicks(queue.Case):
    def take(self, **more):
        self.click(named="the lid", **more)
        self.over()
        return self.picks.told.outcome

    def test_the_named_thing_is_taken_and_the_other_offered(self):
        lid = queue.v52.soft("rectangle", (268, 100, 330, 240))
        other = ("person", Cut(queue.CUP))
        self.model.named_at.return_value = lid, other
        found = self.take()
        self.assertEqual(self.selected(), lid.tobytes())
        self.assertEqual((found.named, found.other, found.part, self.model.asked), ("the lid", other, False, []))
        self.assertEqual(found.there.getbbox(), lid.getbbox())  # for "Something else" (point_at.named)
        self.assertEqual(self.model.named_at.call_args.args[2:4], ("the lid", [0.4, 0.4]))
        self.assertTrue(self.picks.add(Pick("parts", lit=other[1], tool="fill")))  # The whole person
        self.over()
        self.assertEqual(self.selected(), queue.CUP.tobytes())
        self.assertEqual(self.model.asked, [])  # nobody had to look for that again

    def test_what_lit_up_is_offered_too_and_does_not_count_as_a_part(self):
        lid, lit = queue.v52.soft("rectangle", (268, 100, 330, 240)), Cut(queue.CUP)
        self.model.named_at.return_value = lid, ("all", lit)
        with patch.object(selection, "lit_in", return_value=lit):
            found = self.take(lit=lit, depth=2)
        self.assertEqual((self.selected(), found.part, found.other), (lid.tobytes(), False, ("all", lit)))
        self.assertIs(self.model.named_at.call_args.args[4], lit)

    def test_no_such_thing_there_and_the_click_counts_as_ever(self):
        found = self.take()
        self.assertEqual((self.selected(), found.named, found.other), (queue.CUP.tobytes(), "", None))

    def test_a_click_that_adds_or_has_no_name_asks_nothing(self):
        self.click()
        self.over()
        self.click("add", named="the lid")
        self.over()
        self.model.named_at.assert_not_called()


class TheModel(unittest.TestCase):
    def ask(self, answers, words="the red leather jacket", point=ON_IT, lit=None, cancel=lambda: False):
        model, said = WeVisOne("."), []

        def segment(_picture, what):
            said.append(what)
            found = answers.get(what, [])
            if isinstance(found, Exception):
                raise found
            return found

        with (patch.object(model, "_client", return_value=Mock()), patch.object(wevisone, "encoder", return_value="m"),
              patch.object(model, "_questions", return_value=(None, segment))):
            found = model.named_at(SimpleNamespace(log=Mock()), Image.new("RGB", SIZE), words, point, lit, lambda *_: None, cancel)
        return found, said

    def test_the_jacket_and_the_whole_person(self):
        (found, other), said = self.ask({"the red leather jacket": [JACKET], "the person": [HER]})
        self.assertEqual(found.getbbox(), JACKET.getbbox())
        self.assertEqual((other[0], other[1].image().getbbox()), ("person", HER.getbbox()))
        self.assertEqual(said, ["the red leather jacket", "the person"])

    def test_a_larger_thing_that_was_lit(self):
        lit = Cut(HER)
        (_found, other), _said = self.ask({"the red leather jacket": [JACKET]}, lit=lit)
        self.assertEqual((other[0], other[1].image().tobytes()), ("all", lit.clean().tobytes()))  # as a click takes what is lit
        (_found, other), _said = self.ask({"the red leather jacket": [JACKET]}, lit=Cut(JACKET))
        self.assertIsNone(other)  # it is the same

    def test_a_click_beside_it_or_a_thing_that_is_not_there(self):
        for answers, point in (({"the red leather jacket": [JACKET]}, BESIDE), ({}, ON_IT), ({"the red leather jacket": [WALL]}, ON_IT)):
            (found, other), said = self.ask(answers, point=point)
            self.assertEqual((found, other, len(said)), (None, None, 1))

    def test_an_engine_that_fails_costs_nothing_and_esc_ends_it(self):
        self.assertEqual(self.ask({"the red leather jacket": RuntimeError("odd")})[0], (None, None))
        for error, cancel in ((GenerationCancelled("stopped"), lambda: False), (RuntimeError("odd"), lambda: True)):
            with self.assertRaises(type(error)):
                self.ask({"the red leather jacket": error}, cancel=cancel)


if __name__ == "__main__":
    unittest.main()
