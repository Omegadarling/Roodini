# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.56: the slider that says how much a click takes, from the whole thing to its smallest part: which one that is
(``wevisone.steps``, ``at_depth``), how the model is asked for the parts, and that a click takes what lights up.

The model's answers are made up. The live part is test_v53_pick's Pick with its hand and clock, the bars are
test_canvas_bar's withdrawn windows. No engine, no PhotoCraft, no network."""

import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests"), str(ROOT.parent / "gimp-roodini"), str(ROOT)]

from PIL import Image, ImageDraw  # noqa: E402
from roodini_photocraft import wevisone  # noqa: E402
from roodini_photocraft.selection import TAKES, saved_depth  # noqa: E402
from roodini_photocraft.selection_cache import Answers, Cut  # noqa: E402
from roodini_photocraft.wevisone import (  # noqa: E402
    DEEPEST,
    DEFAULT_QUERY,
    PART_LISTS,
    NothingFound,
    WeVisOne,
    at_depth,
    is_part,
    steps,
    without_specks,
)

from roodini.backend import GenerationCancelled  # noqa: E402

SIZE = (600, 400)


def box(*where, ink=255, size=SIZE):
    mask = Image.new("L", size)
    for one in where:
        ImageDraw.Draw(mask).rectangle(one, fill=ink)
    return mask


# A character: the whole of it, its head, an eye in that, and a thin stick beside the head.
MAN, HEAD, EYE, STICK = (100, 50, 300, 380), (120, 60, 280, 200), (150, 100, 180, 130), (200, 210, 206, 370)
ON_EYE, ON_HEAD, ON_STICK, ON_COAT, ON_WALL = [(x / 600, y / 400) for x, y in (
    (165, 115), (250, 180), (203, 300), (120, 350), (500, 200))]


class TheRule(unittest.TestCase):
    def setUp(self):
        self.whole = [Cut(box(MAN)), Cut(box((400, 300, 500, 390)))]
        self.head, self.eye, self.stick = (Cut(box(one)) for one in (HEAD, EYE, STICK))
        self.parts = [self.eye, self.stick, self.head]

    def test_from_the_whole_thing_to_the_smallest_part(self):
        for at, expected in ((ON_EYE, [self.whole[0], self.head, self.eye]), (ON_HEAD, [self.whole[0], self.head]),
                             (ON_STICK, [self.whole[0], self.stick]), (ON_COAT, [self.whole[0]]), (ON_WALL, [None])):
            with self.subTest(at):
                self.assertEqual(steps(self.whole, self.parts, at), expected)

    def test_the_slider_takes_one_of_them(self):
        found = steps(self.whole, self.parts, ON_EYE)
        self.assertEqual([at_depth(found, n) for n in range(DEEPEST + 1)],
                         [self.whole[0], self.head, self.eye, self.eye])
        self.assertEqual([at_depth([self.whole[0]], n) for n in range(4)], [self.whole[0]] * 4)
        self.assertEqual([at_depth([None], n) for n in range(4)], [None] * 4)
        five = list("abcde")
        self.assertEqual([at_depth(five, n) for n in range(4)], ["a", "b", "c", "e"])  # the last place: the smallest

    def test_one_part_that_two_lists_draw_is_one_step(self):
        again = Cut(box((121, 62, 279, 199)))
        self.assertEqual(len(steps(self.whole, [*self.parts, again], ON_HEAD)), 2)
        almost_all = Cut(box((100, 50, 300, 360)))
        self.assertEqual(steps(self.whole, [almost_all], ON_COAT), [self.whole[0]])  # the whole thing once more

    def test_a_part_of_something_the_list_of_things_has_not(self):
        self.assertEqual(steps([], self.parts, ON_EYE), [None, self.head, self.eye])
        self.assertEqual(at_depth(steps([], self.parts, ON_EYE), 1), self.head)
        self.assertIsNone(at_depth(steps([], self.parts, ON_EYE), 0))

    def test_beside_a_thin_part_counts_and_beside_a_thick_one_not(self):
        wire = Cut(box((200, 210, 202, 370)))
        self.assertEqual(steps(self.whole, [wire], (203.5 / 600, 300 / 400)), [self.whole[0], wire])
        self.assertEqual(steps(self.whole, [self.head], (120 / 600, 201.5 / 400)), [self.whole[0]])

    def test_the_last_step_is_one_piece(self):
        """With the slider on "the smallest part" both hoses, both metal rings and the straps lit up."""
        left, right, strap = (110, 100, 160, 200), (220, 100, 280, 200), (170, 60, 176, 120)
        hoses = Cut(box(left, right, strap))
        at_right, at_strap = (250 / 600, 150 / 400), (173 / 600, 90 / 400)
        found = steps(self.whole, [hoses], at_right)
        self.assertEqual((found[:2], found[2].box), ([self.whole[0], hoses], (220, 100, 281, 201)))
        self.assertIs(steps(self.whole, [hoses], at_right)[2], found[2])  # the same one: what is lit does not flicker
        self.assertEqual(steps(self.whole, [hoses], at_strap)[2].box, (170, 60, 177, 121))
        self.assertEqual(steps(self.whole, [hoses], at_right, every=False), [self.whole[0], hoses])  # a list may have a better one yet
        self.assertEqual(steps(self.whole, [self.head], ON_HEAD), [self.whole[0], self.head])  # one piece already

    def test_crumbs_far_from_the_click_stay_out(self):
        """Shift and a click on the right hose added a piece of the collar on the left, and crumbs on the right."""
        hose, collar, crumb, beside = (300, 100, 480, 300), (60, 200, 80, 230), (520, 330, 526, 340), (486, 200, 492, 210)
        found = Cut(box(hose, collar, crumb, beside))
        whole = [Cut(box((20, 20, 580, 380)))]
        got = steps(whole, [found], (390 / 600, 200 / 400), every=False)[1]
        self.assertEqual(got.image().getbbox(), (300, 100, 493, 301))  # what lies close beside it stays
        self.assertIs(got, steps(whole, [found], (391 / 600, 200 / 400), every=False)[1])  # the same one: what is lit does not flicker
        self.assertEqual(found.image().getbbox(), (60, 100, 527, 341))

    def test_a_thing_that_something_cuts_in_two_stays_whole(self):
        behind_a_post = Cut(box((100, 100, 300, 300), (360, 150, 420, 250), (430, 200, 440, 210)))
        whole = [Cut(box((20, 20, 580, 380)))]
        self.assertIs(steps(whole, [behind_a_post], (200 / 600, 200 / 400), every=False)[1], behind_a_post)  # and what lies beside the other half
        cat, tip, dot = (100, 50, 300, 350), (400, 300, 420, 318), (450, 20, 456, 26)
        found = Cut(box(cat, tip, dot))
        for name, got in (("what lights up", steps([found], [], (200 / 600, 200 / 400))[0].image()),
                          ("what a click selects", wevisone.choose_matte([found.image()], (200 / 600, 200 / 400)))):
            with self.subTest(name):
                self.assertEqual(got.getbbox(), (100, 50, 421, 351))  # the tip of its tail beyond the skateboard, and not the dot

    def test_no_step_lights_up_more_than_the_one_before(self):
        """Only the strong half of a part was counted, and all of it lit up."""
        haze = box((110, 60, 290, 370), ink=90)
        haze.paste(255, (150, 100, 180, 130))
        found = steps(self.whole, [Cut(haze), self.head], ON_EYE)
        lit = [sum(cut.histogram()[max(8, round(cut.getextrema()[1] * 0.25)):]) for cut in found]
        self.assertEqual((found[-1], lit), (self.head, sorted(lit, reverse=True)))

    def test_what_is_no_part(self):
        self.assertTrue(is_part(box(STICK)))
        self.assertTrue(is_part(box((0, 300, 200, 399))))  # a coat that runs out of the picture at two edges
        haze = Image.new("L", SIZE)
        haze.paste(90, (50, 50, 300, 300))
        haze.paste(210, (60, 60, 110, 110))
        shreds = box(*[(x, y, x + 9, y + 9) for x in range(20, 560, 40) for y in range(20, 380, 40)])
        for name, one in (("a wall", box((0, 0, 599, 300))), ("nothing", box()), ("a dot", box((9, 9, 10, 9))),
                          ("haze", haze), ("shreds", shreds)):
            with self.subTest(name):
                self.assertFalse(is_part(one))

    def test_specks_beside_a_part_go(self):
        """A hair of what lies behind a stick: one pixel or two, and their soft edge."""
        speck = (300, 220, 301, 220)
        clean = box(STICK, (400, 210, 406, 240))  # the second piece is a part of it: a fifth as large
        clean.paste(100, (207, 210, 208, 371))  # a soft edge
        drawn = clean.copy()
        drawn.paste(90, (299, 219, 303, 222))
        drawn.paste(255, (speck[0], speck[1], speck[2] + 1, speck[3] + 1))
        self.assertEqual(without_specks(drawn).tobytes(), clean.tobytes())
        self.assertIs(without_specks(clean), clean)
        close = clean.copy()
        close.paste(255, (214, 300, 215, 301))
        edge = without_specks(close).crop((200, 210, 208, 371))
        self.assertEqual(edge.tobytes(), clean.crop((200, 210, 208, 371)).tobytes())  # the stick's own edge is all there

    def test_a_saved_place_is_one_of_the_slider(self):
        self.assertEqual([saved_depth(n) for n in (0, 1, 3, 4, -1, True, 1.0, "2", None)], [0, 1, 3, 0, 0, 0, 0, 0, 0])
        self.assertEqual(len(TAKES), DEEPEST + 1)


class Kept(unittest.TestCase):
    def test_that_there_is_nothing_is_an_answer_too(self):
        answers = Answers(10_000, 4)
        answers.put("asked", "", [])
        self.assertIsNone(answers.cuts("asked"))  # as before: an empty answer to a click is asked again
        answers.keep("asked", [])
        self.assertEqual(answers.cuts("asked"), [])
        cut = Cut(box((0, 0, 20, 20)))
        answers.keep("more", [cut])
        self.assertIs(answers.cuts("more")[0], cut)
        answers.keep("too much", [Cut(box((0, 0, 200, 200)))])
        self.assertIsNone(answers.cuts("too much"))


class Asked(unittest.TestCase):
    """The model's side: what is asked, and how often."""

    def setUp(self):
        for stack in (patch.object(wevisone, "encoder", lambda _client: "enc"),
                      patch.object(wevisone, "questions", self.questions)):
            stack.start()
            self.addCleanup(stack.stop)
        self.model = WeVisOne(Path(tempfile.gettempdir()))
        self.client = SimpleNamespace(base_url="http://here")
        self.model._client = lambda *_a, **_k: self.client
        self.model._ask = self.ask
        self.asked, self.here = [], []
        self.lists = {DEFAULT_QUERY: [box(MAN)], PART_LISTS[0]: [box(HEAD), box(EYE), box((0, 0, 599, 399))],
                      PART_LISTS[1]: [], PART_LISTS[2]: [box(STICK)]}
        self.source, self.app = Image.new("RGB", SIZE), Mock()

    def ask(self, _client, key, _source, _data, _progress, cancel, answers, length=1024):
        self.asked.append(key[-1])
        if cancel():
            raise GenerationCancelled("stopped")
        found = self.lists[key[-1]]
        if isinstance(found, Exception):
            raise found
        if answers is not None:
            answers.put(key, "", found)
        self.length = length
        return found

    def questions(self, _client, _name, _cancel, _seconds, **_more):
        def segment(_picture, words):
            self.asked.append(words)
            if isinstance(self.here, Exception):
                raise self.here
            return self.here

        return Mock(return_value=""), segment

    def click(self, at, depth, **more):
        self.asked.clear()
        found = self.model.mask(self.app, self.source, DEFAULT_QUERY, at, Mock(), lambda: False, depth=depth, **more)
        return found.getbbox()

    @staticmethod
    def bounds(one):
        return one[0], one[1], one[2] + 1, one[3] + 1

    def test_at_the_left_nothing_is_asked_that_was_not_before(self):
        self.assertEqual(self.click(ON_EYE, 0), self.bounds(MAN))
        self.assertEqual((self.asked, self.model.part), ([DEFAULT_QUERY], False))

    def test_a_click_asks_for_no_more_lists_than_it_takes(self):
        self.assertEqual(self.click(ON_EYE, 1), self.bounds(HEAD))
        self.assertEqual(self.asked, [DEFAULT_QUERY, PART_LISTS[0]])
        self.assertEqual(self.length, wevisone.PART_LENGTH)
        self.assertEqual(self.click(ON_EYE, 2), self.bounds(EYE))
        self.assertEqual(self.asked, [])  # all known
        self.assertEqual(self.click(ON_STICK, 1), self.bounds(STICK))
        self.assertEqual(self.asked, list(PART_LISTS[1:]))
        self.assertEqual(self.click(ON_EYE, 3), self.bounds(EYE))
        self.assertEqual((self.asked, self.model.part), ([], True))  # also the list that had nothing

    def test_where_no_list_has_a_part_the_place_itself_is_asked_about(self):
        self.here = [box((110, 340, 130, 360)), box((0, 0, 599, 399))]
        self.assertEqual(self.click(ON_COAT, 1), self.bounds((110, 340, 130, 360)))
        self.assertEqual(self.asked[-1], "the part at <point><200><875></point>")
        self.assertTrue(self.model.part)

    def test_without_any_part_it_is_the_whole_thing_and_says_so(self):
        self.assertEqual(self.click(ON_COAT, 2), self.bounds(MAN))
        self.assertFalse(self.model.part)
        self.assertEqual(self.click(ON_EYE, 0), self.bounds(MAN))
        self.assertFalse(self.model.part)

    def test_a_question_that_fails_costs_no_pick(self):
        for name in ("a list", "the place"):
            with self.subTest(name):
                self.lists[PART_LISTS[1]] = ConnectionError("gone") if name == "a list" else []
                self.here = ConnectionError("gone")
                self.assertEqual(self.click(ON_COAT, 1), self.bounds(MAN))
                self.assertEqual((self.model.part, self.model.unasked), (False, True))  # not "there is none"
        self.lists[PART_LISTS[1]], self.here = [], []
        self.assertEqual(self.click(ON_COAT, 1), self.bounds(MAN))
        self.assertEqual((self.model.part, self.model.unasked), (False, False))

    def test_esc_ends_it(self):
        self.model.mask(self.app, self.source, DEFAULT_QUERY, ON_EYE, Mock(), lambda: False)
        with self.assertRaises(GenerationCancelled):
            self.model.mask(self.app, self.source, DEFAULT_QUERY, ON_EYE, Mock(), lambda: True, depth=1)

    def test_nothing_anywhere_is_told_as_before(self):
        self.lists = {words: [] for words in self.lists}
        self.model._under_click = Mock(return_value=None)
        with self.assertRaises(NothingFound):
            self.click(ON_WALL, 1)

    def test_a_part_of_something_that_was_not_listed(self):
        self.lists[DEFAULT_QUERY] = []
        self.assertEqual(self.click(ON_EYE, 1), self.bounds(HEAD))
        self.assertTrue(self.model.part)

    def test_the_light_gets_one_list_after_the_other(self):
        found = [self.model.deeper(self.app, self.source, lambda: False) for _ in range(4)]
        self.assertEqual([(len(cuts), every) for cuts, every in found], [(2, False), (2, False), (3, True), (3, True)])
        self.assertEqual(self.asked, list(PART_LISTS))  # the backdrop among the first was left out
        self.assertIsNone(self.model.part_at(self.app, self.source, ON_COAT, lambda: False))
        self.here = [box((110, 340, 130, 360))]
        self.assertEqual(self.model.part_at(self.app, self.source, ON_COAT, lambda: False).box, (110, 340, 131, 361))

    def test_two_that_want_the_same_list_ask_once(self):
        go, began = threading.Event(), threading.Event()
        real = self.ask

        def slow(*args, **more):
            began.set()
            go.wait(5)
            return real(*args, **more)

        self.model._ask = slow
        threads = [threading.Thread(target=self.model.deeper, args=(self.app, self.source, lambda: False)) for _ in (1, 2)]
        for one in threads:
            one.start()
        self.assertTrue(began.wait(5))
        go.set()
        for one in threads:
            one.join(5)
        self.assertEqual(self.asked, [PART_LISTS[0]])


class ABox(Asked):
    """A box round a part: the things have none that fits it."""

    def setUp(self):
        super().setUp()
        self.model._people = Mock(return_value=[])
        self.model._in_box = Mock(return_value=None)

    def draw(self, one, pad=6):
        self.asked.clear()
        left, top, right, bottom = one
        where = (left - pad) / 600, (top - pad) / 400, (right + pad) / 600, (bottom + pad) / 400
        return self.model.mask(self.app, self.source, DEFAULT_QUERY, None, Mock(), lambda: False, box=where).getbbox()

    def test_it_takes_the_part_it_is_round(self):
        self.assertEqual(self.draw(EYE), self.bounds(EYE))
        self.assertEqual((self.asked, self.model.part), ([PART_LISTS[0]], True))
        self.assertEqual(self.draw(HEAD), self.bounds(HEAD))
        self.assertEqual(self.asked, [])  # it was known
        self.assertEqual(self.draw(STICK), self.bounds(STICK))
        self.assertEqual(self.asked, list(PART_LISTS[1:]))

    def test_a_box_round_a_person_is_no_box_round_the_coat(self):
        """The things have the bag alone, and the coat is known from the slider: the person fits the box better."""
        coat = (100, 150, 300, 380)
        self.lists[PART_LISTS[0]] = [box(coat)]
        self.draw(coat)
        self.assertTrue(self.model.part)
        self.model._in_box = Mock(return_value=box((260, 300, 300, 360)))
        self.model._people = Mock(return_value=[box(MAN)])
        self.assertEqual(self.draw(MAN), self.bounds(MAN))
        self.assertEqual((self.model.part, self.asked), (False, []))
        self.model._people = Mock(return_value=[])
        self.assertEqual(self.draw(MAN), self.bounds(coat))  # nobody there: what is known fits it best
        self.assertTrue(self.model.part)

    def test_a_robe_and_the_person_in_it(self):
        """A robe from the neck to the ground fills four fifths of a box round the person, and the person as much of one
        round the robe."""
        robe = (100, 95, 300, 380)
        self.lists[PART_LISTS[2]] = [box(robe)]
        self.model._in_box = Mock(return_value=box((260, 300, 300, 360)))  # the bag
        self.model._people = Mock(return_value=[box(MAN)])
        self.assertEqual(self.draw(robe), self.bounds(MAN))
        self.assertEqual((self.model.part, self.asked), (False, []))  # as before there were parts, and nothing more asked
        self.model._people = Mock(return_value=[])
        self.assertEqual(self.draw(robe), self.bounds(robe))
        self.model._people = Mock(return_value=[box(MAN)])
        self.assertEqual(self.draw(MAN), self.bounds(MAN))
        self.assertEqual((self.model.part, self.asked), (False, []))
        self.assertEqual(self.draw(robe), self.bounds(robe))  # the head sticks out of that box
        self.assertTrue(self.model.part)

    def test_what_fits_the_box_better_is_taken(self):
        self.model._in_box = Mock(return_value=box(EYE))  # something small in there is no answer to that box
        self.assertEqual(self.draw(HEAD), self.bounds(HEAD))
        self.model._in_box = Mock(return_value=box(HEAD))
        self.assertEqual(self.draw(HEAD), self.bounds(HEAD))
        self.assertFalse(self.model.part)  # a thing of its own

    def test_a_box_drawn_loosely_round_a_thing_is_no_box_round_a_part(self):
        """Nothing more is asked for it, and a part that is known, and fits it better, does not take its place."""
        around_it = (90, 30, 310, 230)
        self.lists[PART_LISTS[0]] = [box(around_it)]
        self.model._in_box = Mock(return_value=box(HEAD))
        self.assertEqual(self.draw(HEAD, pad=50), self.bounds(HEAD))
        self.assertEqual((self.asked, self.model.part), ([], False))
        self.model._in_box = Mock(return_value=None)
        self.assertEqual(self.draw(around_it), self.bounds(around_it))  # now it is known
        self.model._in_box = Mock(return_value=box(HEAD))
        self.assertEqual(self.draw(HEAD, pad=50), self.bounds(HEAD))
        self.assertFalse(self.model.part)

    def test_a_part_far_from_a_side_of_the_box_is_not_meant(self):
        with self.assertRaises(NothingFound):
            self.draw(MAN)  # the head alone is no answer to a box round all of it

    def test_a_box_round_nothing_says_so(self):
        with self.assertRaises(NothingFound):
            self.draw((400, 100, 500, 200))
        self.assertEqual(self.asked, list(PART_LISTS))

    def test_a_question_that_fails_leaves_what_the_things_had(self):
        self.lists[PART_LISTS[0]] = ConnectionError("gone")
        self.model._in_box = Mock(return_value=box(EYE))
        self.assertEqual(self.draw(HEAD), self.bounds(EYE))
        self.model._in_box = Mock(return_value=None)
        with self.assertRaises(NothingFound):
            self.draw(HEAD)

    # what a click does is tested above
    for _name in [name for name in dir(Asked) if name.startswith("test_")]:
        locals()[_name] = None
    del _name


class MadeExact(unittest.TestCase):
    """A rough outline round a part: test_v53_exact's picture, with parts."""

    def find(self, rough, parts, **more):
        import test_v53_exact as rig

        self.rig = rig
        person = rig.THINGS["person"]
        self.arm = rig.shape("rounded_rectangle", 380, 200, 402, 400)
        self.head = rig.shape("ellipse", 400, 60, 480, 140)
        named = {"arm": self.arm, "head": self.head}
        lists = [[named[one] if isinstance(one, str) else one for one in some] if isinstance(some, list) else some
                 for some in parts]
        return rig.find([person], rough, parts=lists, **more)

    def outline(self, *at):
        import test_v53_exact as rig

        return rig.shape("ellipse", *at)

    def parts_asked(self, asked):
        return [what for what, _box in asked].count("parts")

    def test_the_part_is_what_is_meant(self):
        matte, reaches, asked, _said = self.find(self.outline(360, 180, 425, 420), [["head"], ["arm"], []])
        self.assertGreater(self.rig.alike(matte, self.arm), 0.95)
        self.assertEqual((reaches, self.parts_asked(asked)), (False, 2))  # no more than that took
        matte, _reaches, asked, _said = self.find(self.outline(360, 180, 425, 420), [["head"], ["arm"], []], known=3)
        self.assertGreater(self.rig.alike(matte, self.arm), 0.95)
        self.assertEqual(self.parts_asked(asked), 0)  # they were known

    def test_a_thin_part_in_a_loose_outline(self):
        """A stick on the wall beside a character: it fills a tenth of what was drawn round it. The knob on it is not what
        was meant."""
        import test_v53_exact as rig

        stick = rig.shape("rounded_rectangle", 560, 280, 572, 480)
        whole = rig.both(rig.THINGS["person"], stick, rig.shape("line", 500, 290, 566, 290, width=8))
        knob = rig.shape("ellipse", 556, 270, 576, 290)
        for name, rough in (("round", self.outline(515, 262, 620, 500)),
                            ("wide", rig.shape("rectangle", 500, 262, 635, 500))):
            with self.subTest(name):
                matte, _reaches, asked, _said = rig.find([whole], rough, parts=[[knob], [stick], []])
                self.assertGreater(rig.alike(matte, stick), 0.95)
                self.assertEqual(self.parts_asked(asked), 2)

    def test_brushed_over_a_part_but_not_to_its_edges(self):
        import test_v53_exact as rig

        matte, _reaches, _asked, _said = self.find(rig.shape("line", 391, 235, 391, 365, width=18), [["head", "arm"]])
        self.assertGreater(self.rig.alike(matte, self.arm), 0.95)

    def test_an_outline_does_not_shrink_to_something_small_in_it(self):
        """Round the upper part of a person, over a shadow with a shoe in it, a dab with a badge in it: as before there
        were parts, nothing in there is meant, and the outline stays."""
        import test_v53_exact as rig

        shoe, badge = rig.shape("rounded_rectangle", 375, 530, 435, 560), rig.shape("ellipse", 470, 200, 490, 220)
        eyes, shirt = rig.shape("ellipse", 420, 90, 432, 98), rig.shape("rounded_rectangle", 370, 150, 510, 330)
        parts = [["head", "arm", eyes], [shirt], [badge, shoe]]
        for name, rough in (("the upper part", rig.shape("rectangle", 350, 40, 530, 250)),
                            ("less wide", rig.shape("rectangle", 375, 40, 505, 250)),
                            ("a shadow", rig.shape("ellipse", 365, 505, 640, 598)),
                            ("the chest and an arm", rig.shape("rectangle", 350, 185, 500, 415)),
                            ("a dab", rig.shape("ellipse", 440, 180, 505, 240))):
            for known in (0, 3):
                with self.subTest(name, known=known), self.assertRaises(NothingFound):
                    self.find(rough, parts, known=known)

    def test_nor_does_it_grow_or_take_what_lies_across_it(self):
        """A narrow outline down a coat is not drawn round the coat, nor one that lies half beside it, and a tall one with a
        shoe across its foot not round the shoe."""
        import test_v53_exact as rig

        coat, shoe = rig.shape("rectangle", 560, 200, 760, 400), rig.shape("rounded_rectangle", 590, 520, 650, 545)
        whole = rig.both(rig.THINGS["person"], coat, shoe, rig.shape("rectangle", 500, 390, 860, 400))
        for name, rough, part in (("coat", self.outline(620, 190, 670, 410), coat),
                                  ("half beside it", rig.shape("rectangle", 610, 250, 820, 450), coat),
                                  ("shoe", rig.shape("rectangle", 580, 260, 660, 560), shoe)):
            with self.subTest(name), self.assertRaises(NothingFound):
                rig.find([whole], rough, parts=[[part]])

    def test_what_a_closer_look_finds_comes_first(self):
        """The things lack a person on a bench and the cushions on a sofa. The second question has them, also where the
        parts of the picture are known already."""
        import test_v53_exact as rig

        person, cushions = rig.THINGS["person"], [rig.shape("rounded_rectangle", x, 250, x + 100, 350) for x in (300, 430)]
        bench = rig.ImageChops.subtract(rig.shape("rectangle", 200, 300, 700, 590), person)
        shirt, trousers = (rig.shape("rounded_rectangle", *at) for at in ((370, 150, 510, 330), (375, 345, 505, 540)))
        sofa = rig.ImageChops.subtract(rig.shape("rounded_rectangle", 60, 200, 860, 560), rig.both(*cushions))
        back = rig.ImageChops.subtract(rig.shape("rectangle", 200, 210, 630, 330), rig.both(*cushions))
        head, robe = rig.shape("ellipse", 400, 60, 480, 140), rig.shape("rounded_rectangle", 370, 145, 510, 560)
        for name, thing, lasso, meant, parts in (
                ("person in a robe", bench, rig.wide(person, 14), [person], [[], [], [robe]]),
                ("person", bench, rig.wide(person, 14), [person], [[head], [], [shirt, trousers]]),
                ("cushions", sofa, self.outline(270, 215, 560, 385), cushions, [[], [back], []])):
            for known in (0, 3):
                with self.subTest(name, known=known):
                    matte, *_more = rig.find([thing], lasso, again=[[thing, *meant]], parts=parts, known=known)
                    self.assertGreater(rig.alike(matte, rig.both(*meant)), 0.95)

    def test_an_empty_piece_of_wall_means_nothing_still(self):
        """A door on a wall is a part of nothing that is listed there, so nobody asks for parts."""
        with self.assertRaises(NothingFound):
            self.find(self.outline(600, 60, 760, 200), [["head"], ["arm"], []])
        import test_v53_exact as rig

        model = rig.Lister([rig.THINGS["person"]], parts=[[self.arm]])
        with self.assertRaises(NothingFound):
            rig.exact.find(model, Mock(), model.picture(), self.outline(600, 60, 760, 200), Mock(), lambda: False)
        self.assertNotIn("parts", [what for what, _box in model.asked])

    def test_when_the_question_fails_the_outline_stays(self):
        with self.assertRaises(NothingFound):
            self.find(self.outline(360, 180, 425, 420), [ConnectionError("gone")])


class TheBoxItself(Asked):
    """0.57.0: a box round the vent of a gas mask, and one round a piece of its hose. Neither the things nor the parts of the
    picture lie in them: "Nothing found in that box", three times in one picture."""

    VENT, EDGES = (300, 200, 400, 300), (True, True, True, True)  # where the box is in what the model is shown, 700 x 500

    def setUp(self):
        super().setUp()
        self.model._people = Mock(return_value=[])
        self.model._in_box = Mock(return_value=None)
        self.label, self.named, self.said, self.frames = "a round vent", [], [], []
        self.answers = lambda *_args: (self.tell, self.find)

    def tell(self, frame, question):
        self.said.append(question)
        self.frames.append(frame.size)
        return self.label

    def find(self, frame, words):
        self.said.append(words)
        return [one.resize(frame.size) for one in self.named]

    def draw(self, *where):
        self.lists, self.model._questions = dict.fromkeys(PART_LISTS, ()), self.answers
        return self.model.mask(self.app, self.source, DEFAULT_QUERY, None, Mock(), lambda: False,
                               box=[n / side for n, side in zip(where, SIZE * 2, strict=True)])

    def small(self, *where, ink=255):
        return box(*where, ink=ink, size=(700, 500))

    def test_what_is_in_it_is_named_and_looked_for_there(self):
        """The box is 50 pixels wide, and 20 more on each side are shown, enlarged."""
        self.named = [box((30, 30, 59, 59), size=(90, 90))]
        found = self.draw(300, 200, 350, 250)
        self.assertEqual(self.frames, [(wevisone.ENLARGED, wevisone.ENLARGED)])
        self.assertEqual(self.said, [wevisone.IN_BOX_QUESTION.format(221, 221, 777, 777), "the round vent"])
        for one, other in zip(found.getbbox(), (310, 210, 340, 240), strict=True):
            self.assertAlmostEqual(one, other, delta=2)
        self.assertTrue(self.model.part)  # nothing is looked for that hangs on it

    def test_it_comes_after_everything_else(self):
        self.model._in_box = Mock(return_value=box((310, 210, 340, 240)))
        self.draw(300, 200, 350, 250)
        self.assertEqual(self.said, [])

    def test_where_nothing_has_a_name_there_nothing_is_found(self):
        for label, named in (("", []), ("a wall", [box((0, 0, 89, 89), size=(90, 90))]), ("a dot", [])):
            with self.subTest(label):
                self.label, self.named = label, named
                self.assertRaises(NothingFound, self.draw, 300, 200, 350, 250)

    def test_a_question_that_fails_is_no_failure(self):
        self.answers = Mock(side_effect=OSError("gone"))
        self.assertRaises(NothingFound, self.draw, 300, 200, 350, 250)

    def test_stopped_is_stopped(self):
        self.answers = Mock(side_effect=GenerationCancelled("Esc"))
        self.assertRaises(GenerationCancelled, self.draw, 300, 200, 350, 250)

    def take(self, *masks):
        return wevisone.in_box(list(masks), self.VENT, self.EDGES)

    def test_a_piece_of_what_runs_through_the_box(self):
        hose = self.small((0, 220, 699, 270))
        self.assertEqual(self.take(hose).getbbox(), (300, 220, 400, 271))
        tower = self.small((310, 100, 390, 499))  # out of the box below and above
        self.assertEqual(self.take(tower).getbbox(), (310, 200, 391, 300))
        ring = self.small((310, 220, 480, 280))  # mostly in it, and far out at one side
        self.assertEqual(self.take(ring).getbbox(), (310, 220, 400, 281))

    def test_several_of_one_name_are_meant_together(self):
        """Thirteen sausages on a grill, and one of them was taken."""
        sausages = [self.small((305 + 24 * n, 230, 320 + 24 * n, 280)) for n in range(4)]
        self.assertEqual(self.take(*sausages).getbbox(), (305, 230, 393, 281))
        vent = self.small((305, 205, 395, 295))
        self.assertEqual(self.take(vent, self.small((340, 240, 350, 250))).getbbox(), (305, 205, 396, 296))

    def test_no_wall_and_no_button_on_the_pocket(self):
        self.assertIsNone(self.take(self.small((0, 0, 699, 499))))
        self.assertIsNone(self.take(self.small((340, 240, 360, 260))))
        self.assertIsNone(self.take(self.small((600, 400, 699, 499))))
        self.assertIsNone(self.take())


class ACloserLook(Asked):
    """0.57.0: a click on the round grille of a gas mask, with the slider on the smallest part, took half the mask, the beard and the
    collar, with ragged edges. The model was unsure of most of it."""

    GRILLE, BLOT, MASK = (150, 100, 180, 130), (110, 60, 290, 250), (105, 55, 295, 300)

    def setUp(self):
        super().setUp()
        blot = box(self.BLOT, ink=120)
        blot.paste(255, (165, 150, 285, 248))  # it is sure of a third of it
        self.lists[PART_LISTS[0]], self.lists[PART_LISTS[2]] = [box(self.MASK), blot], []
        self.blot, self.views, self.labels, self.found = Cut(blot), [], ["the black rubber mask", "the round grille"], {}
        self.model._questions = lambda *_args: (self.tell, self.find)

    def tell(self, frame, question):
        self.views.append(frame.size)
        self.assertIn("<point>", question)
        return self.labels[len(self.views) - 1]

    def find(self, frame, words):
        self.asked.append(words)
        return [one.resize(frame.size) for one in self.found.get(words, ())]

    def see(self, words, *where, share):
        """What is found by these words in the view of this share, given where it lies in the picture."""
        x1, y1, x2, y2 = wevisone.close_up(SIZE, ON_EYE, share)
        self.found[f"the {words.removeprefix('the ')}"] = [box(*where).crop((x1, y1, x2, y2))]

    def test_the_blot_is_no_step_and_the_closer_view_finds_what_is_there(self):
        self.labels = ["black rubber mask", "round grille"]
        self.see("black rubber mask", self.MASK, share=wevisone.CLOSER[0])  # no smaller than the step before
        self.see("round grille", self.GRILLE, share=wevisone.CLOSER[1])
        found = self.click(ON_EYE, 3)
        for one, other in zip(found, self.bounds(self.GRILLE), strict=True):
            self.assertAlmostEqual(one, other, delta=2)
        self.assertTrue(self.model.part)
        self.assertEqual(self.views, [(wevisone.ENLARGED, wevisone.ENLARGED)] * 2)

    def test_a_tighter_mask_is_not_the_end(self):
        """On the screen the first view gave the same mask once more, just tight enough to count, and the click took that."""
        self.labels, tight = ["rubber mask", "round grille"], (125, 75, 275, 185)
        self.see("rubber mask", tight, share=wevisone.CLOSER[0])
        self.see("round grille", self.GRILLE, share=wevisone.CLOSER[1])
        self.assertLess(self.click(ON_EYE, 3)[2], 200)
        self.labels[1:], self.views[:] = [""], []
        found = self.click(ON_EYE, 3)
        for one, other in zip(found, self.bounds(tight), strict=True):
            self.assertAlmostEqual(one, other, delta=2)

    def test_else_the_last_step_that_is_sure_stands(self):
        self.labels = ["", "beard"]
        self.see("beard", (0, 0, 599, 399), share=wevisone.CLOSER[1])  # it runs out of the view on all sides
        self.assertEqual(self.click(ON_EYE, 3), self.bounds(self.MASK))
        self.assertTrue(self.model.part)

    def test_nobody_looks_closer_without_need(self):
        self.labels = []
        self.assertEqual(self.click(ON_EYE, 1), self.bounds(self.MASK))
        self.lists[PART_LISTS[0]] = [box(HEAD), box(EYE)]
        self.model._parts = None
        self.assertEqual(self.click(ON_EYE, 3), self.bounds(EYE))
        self.assertEqual(self.views, [])

    def test_where_there_is_no_part_at_all_too(self):
        """Nothing smaller is known on the coat: a closer view has its button."""
        self.labels, button = ["brass button", ""], (114, 344, 126, 356)
        x1, y1, x2, y2 = wevisone.close_up(SIZE, ON_COAT, wevisone.CLOSER[0])
        self.found["the brass button"] = [box(button).crop((x1, y1, x2, y2))]
        self.lists[PART_LISTS[0]] = []
        found = self.click(ON_COAT, 1)
        for one, other in zip(found, self.bounds(button), strict=True):
            self.assertAlmostEqual(one, other, delta=2)

    def test_a_large_part_is_looked_at_closer_too(self):
        """The smaller model has no blot there: its smallest part was the whole mask, with a clean edge."""
        self.lists[PART_LISTS[0]], self.labels = [box(self.MASK)], ["", "round grille"]
        self.see("round grille", self.GRILLE, share=wevisone.CLOSER[1])
        self.assertLess(self.click(ON_EYE, 3)[2], 200)
        self.views.clear()
        self.assertEqual(self.click(ON_EYE, 2), self.bounds(self.MASK))  # only for the last step
        self.assertEqual(self.views, [])

    def test_a_question_that_fails_costs_no_pick(self):
        self.model._questions = lambda *_args: (Mock(side_effect=ConnectionError("gone")), self.find)
        self.assertEqual(self.click(ON_EYE, 3), self.bounds(self.MASK))

    def test_the_light_looks_closer_once_all_lists_are_known(self):
        self.labels = ["round grille"] * 4
        self.see("round grille", self.GRILLE, share=wevisone.CLOSER[0])
        self.assertIsNone(self.model.part_at(self.app, self.source, ON_EYE, lambda: False))
        self.assertEqual(self.views, [])
        found = steps([Cut(box(MAN))], [Cut(box(self.MASK)), self.blot], ON_EYE)
        self.assertTrue(wevisone.doubtful(found, [Cut(box(self.MASK)), self.blot], ON_EYE))
        part = self.model.part_at(self.app, self.source, ON_EYE, lambda: False, found)
        self.assertLess(wevisone._size(part), 1200)
        self.assertFalse(wevisone.doubtful([*found, part], [Cut(box(self.MASK)), self.blot, part], ON_EYE))


for _name in [name for name in dir(Asked) if name.startswith("test_")]:
    if _name not in vars(ACloserLook):
        setattr(ACloserLook, _name, None)

class AQuestionThatHangs(unittest.TestCase):
    """Somebody had waited 84 seconds for a bicycle. He pressed Cancel, and the same click took two."""

    def setUp(self):
        self.now, self.takes, self.others, self.prompts, self.then = 1000.0, [3.0, 999.0, 2.0], [], [], []
        clock = SimpleNamespace(monotonic=lambda: self.now, sleep=Mock())
        stack = patch.object(wevisone, "time", clock)
        stack.start()
        self.addCleanup(stack.stop)
        self.model, self.said = WeVisOne(Path(tempfile.gettempdir())), []
        self.client = SimpleNamespace(
            base_url="http://here", upload_image=lambda *_a, **_k: "a.png", queue_prompt=lambda _graph: self.prompts.append(len(self.prompts)) or self.prompts[-1],
            wait_for=self.wait_for, queue=lambda **_k: {"queue_running": [[0, self.prompts[-1]]], "queue_pending": [[1, one] for one in self.others]})

    def wait_for(self, prompt, _steps, _deadline, *, cancel, progress, **_more):
        over, begun = self.now + self.takes.pop(0), self.now
        while self.now < over:
            self.now += 1
            for after, what in self.then:
                if self.now == begun + after:
                    what(progress)
            if cancel():
                raise wevisone.ComfyApiError("cancelled by the user")
        return {"outputs": {}}

    def ask(self, cancel=lambda: False):
        began = self.now
        self.model._ask(self.client, ("http://here", "enc", "px", "instances", "all"), Image.new("RGB", (8, 8)), None,
                        lambda _fraction, text: self.said.append(text), cancel, None)
        return self.now - began

    def test_it_is_asked_once_more(self):
        self.assertEqual(self.ask(), 3)
        self.assertLess(self.ask(), 75)
        self.assertEqual((len(self.prompts), self.said), (3, [wevisone.ONCE_MORE]))

    def test_only_once(self):
        self.takes = [3.0, 999.0, 300.0]
        self.ask()
        self.assertGreater(self.ask(), 300)
        self.assertEqual(len(self.prompts), 3)

    def test_not_the_first_one_for_which_the_model_is_loaded(self):
        self.takes = [250.0]
        self.assertEqual(self.ask(), 250)

    def test_not_while_the_engine_has_other_work(self):
        self.others, self.takes = ["somebody else's"], [3.0, 250.0]
        self.ask()
        self.assertEqual(self.ask(), 250)

    def test_what_it_waits_behind_others_does_not_count(self):
        """After two minutes behind somebody else's picture its turn had come, and five seconds later it was broken off."""
        self.ask()
        self.others, self.takes = ["somebody else's"], [170.0]
        self.then = [(120, lambda _progress: self.others.clear())]
        self.assertEqual(self.ask(), 170)
        self.assertNotIn(wevisone.ONCE_MORE, self.said)

    def test_nor_what_the_model_takes_to_be_loaded_again(self):
        """A removal had taken its place in the computer's memory."""
        self.ask()
        self.takes = [105.0]
        self.then = [(1, lambda progress: progress(0.0, "Running node 2...")), (100, lambda progress: progress(0.0, "Running node 3..."))]
        self.assertEqual(self.ask(), 105)
        self.then, self.takes = [], [999.0, 2.0]  # and the five seconds after that are what it takes
        self.assertLess(self.ask(), 75)

    def test_cancel_is_cancel(self):
        self.ask()
        began = self.now
        with self.assertRaises(wevisone.ComfyApiError):
            self.ask(lambda: self.now > began + 10)
        self.assertEqual(len(self.prompts), 2)

if __name__ == "__main__":
    unittest.main()
