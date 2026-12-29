# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.53, Make exact (exact.py): the object, or objects, a rough selection means, by its shape; and the small wand on the
Remove bar that asks for it.

The cases are drawn. The model is a stand-in that lists what is drawn in the part of the picture it is shown, cut off
where that part ends, as the real one does. No engine, no PhotoCraft; the bar is test_canvas_bar's withdrawn window over
its stand-in editor."""

import inspect
import itertools
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_v53_bar as slim  # noqa: E402
from PIL import Image, ImageChops, ImageDraw, ImageFilter  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_bar,
    canvas_live,
    canvas_say,
    canvas_select,
    canvas_select_bar,
    exact,
    quick_mask,
    tips,
)
from roodini_photocraft.howto import hint  # noqa: E402
from roodini_photocraft.local_removal import grow_support  # noqa: E402
from roodini_photocraft.selection_cache import Cut  # noqa: E402
from roodini_photocraft.wevisone import EngineBusy, EngineNotRunning, NothingFound, model_frame  # noqa: E402

from roodini.backend import GenerationCancelled  # noqa: E402

W, H = 900, 600


# What is drawn --------------------------------------------------------------------------------------------------------


def shape(kind, *at, width=0, soft=1.5, large=1):
    """A drawn thing as the model gives one: solid, with a soft edge. ``large``: that many times larger."""
    mask = Image.new("L", (W * large, H * large))
    draw, at = ImageDraw.Draw(mask), [n * large for n in at]
    if kind == "line":
        draw.line(at, fill=255, width=width * large, joint="curve")
    else:
        getattr(draw, kind)(at, fill=255)
    return mask.filter(ImageFilter.GaussianBlur(soft)).point(lambda v: 0 if v < 6 else 255 if v >= 250 else v)


def both(*parts):
    found = parts[0]
    for part in parts[1:]:
        found = ImageChops.lighter(found, part)
    return found


def wide(mask, by):
    """A lasso drawn ``by`` pixels outside it."""
    return grow_support(mask.point(lambda v: 255 if v >= 128 else 0), by)


def things(large=1):
    """What can lie in the picture."""
    def draw(kind, *at, width=0):
        return shape(kind, *at, width=width, large=large)

    person = both(draw("ellipse", 400, 60, 480, 140), draw("rounded_rectangle", 370, 140, 510, 560))
    return {"left cup": draw("ellipse", 200, 250, 300, 380), "right cup": draw("ellipse", 360, 250, 460, 380),
            "person": person, "dog": draw("ellipse", 420, 330, 760, 560),
            "leash": draw("line", 120, 90, 260, 200, 380, 260, 500, 340, width=8),
            "table": draw("rectangle", 60, 370, 860, 590), "mug": draw("ellipse", 300, 200, 480, 420),
            "print": draw("ellipse", 360, 280, 410, 330), "bird": draw("ellipse", 120, 120, 170, 160),
            "crumb": draw("ellipse", 520, 300, 530, 308)}


THINGS = things()
PERSON, BIRD = THINGS["person"], THINGS["bird"]
LEASH = (120, 90, 260, 200, 380, 260, 500, 340)
CRUMB = shape("ellipse", 700, 100, 716, 112)
BADGE = shape("ellipse", 230, 295, 270, 335)  # printed on the left cup
UPPER = ImageChops.darker(PERSON, shape("rectangle", 300, 40, 600, 270))
STROKES = both(*(shape("line", 330, y, 450, y, width=26) for y in (250, 282, 314)))
# name: (what the model lists, what was drawn, what is taken, whether it reaches out, whether something stays as drawn)
CASES = {
    "two cups in one lasso": (("left cup", "right cup", "table"), shape("ellipse", 170, 200, 490, 430),
                              ("left cup", "right cup"), False, False),
    "one cup, loosely": (("left cup", "right cup", "table"), shape("ellipse", 160, 215, 340, 420),
                         ("left cup",), False, False),
    "upper 60% of a person": (("person", "table"), shape("rectangle", 350, 40, 530, 360), ("person",), True, False),
    "upper 40% of a person": (("person",), shape("rectangle", 350, 40, 530, 250), (), False, False),
    "round a leash, only the dog listed": (("dog",), shape("line", *LEASH, width=50), (), False, False),
    "round a leash, both listed": (("dog", "leash"), shape("line", *LEASH, width=50), ("leash",), False, False),
    "a mug with a print": (("mug", "print"), shape("ellipse", 270, 170, 510, 450), ("mug",), False, False),
    "brushed over the mug, not to its edge": (("mug", "print"), shape("ellipse", 325, 235, 455, 385),
                                              ("mug", "print"), True, False),
    "a stroke across the mug": (("mug", "print"), shape("line", 320, 260, 460, 360, width=60), ("mug", "print"), True,
                                False),
    "brushed over a person's chest": (("person", "table"), shape("ellipse", 385, 170, 495, 330), ("person",), True,
                                      False),
    "one dab on a person": (("person",), shape("ellipse", 420, 200, 460, 240), (), False, False),
    "a tight lasso round the upper body": (("person",), UPPER, ("person",), True, False),
    "a cup brushed, its neighbour touched": (("left cup", "right cup"), shape("ellipse", 215, 260, 380, 370),
                                             ("left cup",), True, False),
    "an empty piece of wall": (("dog", "left cup"), shape("rectangle", 520, 60, 640, 160), (), False, False),
    "a person and a bird, picked": (("person", "bird"), both(PERSON, BIRD), ("person", "bird"), False, False),
    "one lasso round each": (("person", "bird"), both(wide(PERSON, 12), wide(BIRD, 12)), ("person", "bird"), False,
                             False),
    "the bird's lasso, no bird listed": (("person",), both(wide(PERSON, 12), wide(BIRD, 12)), ("person",), False, True),
    "a crumb far away, not listed": (("person",), both(wide(PERSON, 12), CRUMB), ("person",), False, True),
    "a crumb inside the person's lasso": (("person", "crumb"), wide(PERSON, 25), ("person",), False, False),
    "brushed in strokes with small gaps": (("mug",), STROKES, ("mug",), True, False),
}
# What the model listed for selections drawn roughly on nine photos: how much of each thing lay inside, and how much of
# the selection it covered. Then which of them are meant. "Again": as asked the second or third time.
PHOTOS = {
    "a walker in an oval": (((1.0, 0.26),), (0,)),
    "the upper 60% of him": (((0.64, 0.37),), (0,)),
    "four people, first their four backpacks and some shoes": (
        ((1.0, 0.04), (1.0, 0.04), (1.0, 0.03), (1.0, 0.03), (1.0, 0.003), (1.0, 0.001), (0.21, 0.001)),
        (0, 1, 2, 3, 4)),
    "four people, again": (((0.98, 0.115), (1.0, 0.115), (1.0, 0.096), (1.0, 0.092)), (0, 1, 2, 3)),
    "one of them, first her backpack and a shoe": (((1.0, 0.13), (1.0, 0.02), (0.0, 0.0), (0.0, 0.0)), (0, 1)),
    "one of them, again: she and her backpack": (((0.0, 0.0), (0.99, 0.332), (1.0, 0.135), (0.0, 0.0)), (1, 2)),
    "two cushions, first the sofa and a plant": (((0.13, 0.3), (0.0, 0.0)), ()),
    "two cushions, again": (((0.32, 0.298), (0.98, 0.384), (0.99, 0.241), (0.0, 0.0)), (1, 2)),
    "another cushion, again": (((0.14, 0.303), (0.98, 0.622), (0.0, 0.0)), (1,)),
    "two pictures on a wall": (((0.96, 0.375), (0.96, 0.336), (0.0, 0.0)), (0, 1)),
    "60% of a framed picture, again": (((0.62, 0.851), (0.0, 0.0)), (0,)),
    "a thin lamp in front of a sofa": (((0.18, 0.09), (1.0, 0.125)), (1,)),
    "a table with a vase on it": (((0.15, 0.13), (0.98, 0.234), (1.0, 0.035)), (1, 2)),
    "a knife block, a toaster and a bowl": (((0.22, 0.113), (1.0, 0.14), (0.98, 0.114), (1.0, 0.094)), (1, 2, 3)),
    "a sofa, the lamp beside it half inside": (((1.0, 0.481), (0.17, 0.011), (0.72, 0.013)), (0,)),
    "lemons, the bowl under them half brushed": (((0.49, 0.384), (0.9, 0.589), (0.0, 0.0)), (1,)),
    "a door nobody lists": (((0.27, 0.009), (0.09, 0.002), (0.0, 0.0)), ()),
    "water, and all of the lake": (((0.18, 0.945),), ()),
    "a walker and a balloon far away in one box, first the sand": (((0.33, 0.38), (1.0, 0.048), (1.0, 0.0044)), (1, 2)),
    "the balloon alone in a loose oval, and its string": (((1.0, 0.049), (0.58, 0.01)), (0,)),
}


class Lister:
    """A stand-in for WeVisOne: it lists ``mattes`` as the part of the picture it is shown has them. Asked again, it
    lists those of ``again``, one after the other, or raises them; the last one from then on."""

    def __init__(self, mattes, busy=None, again=None, parts=()):
        self.mattes, self.busy, self.asked, self.lists = mattes, busy, [], list(parts)
        self.known = 0  # so many lists of parts have been asked for
        self.again = [mattes] if again is None else list(again)

    def picture(self):
        (width, height), small = self.mattes[0].size if self.mattes else (W, H), Image.linear_gradient("L")
        across = small.rotate(90).resize((width, height))
        down = small.resize((width, height))
        source = Image.merge("RGB", (across, down, Image.new("L", (width, height), 9)))
        self.at = {}
        source.crop = lambda box, crop=source.crop: self._note(crop(box), box)
        return source

    def _note(self, part, box):
        self.at[id(part)] = part, tuple(box)
        self.last = tuple(box)
        return part

    def _cuts(self, box):
        return [Cut(mask) for mask in self._masks(self.mattes, box)]

    def _masks(self, mattes, box):
        found = (model_frame(matte.crop(box)) for matte in mattes)
        return [mask for mask in found if mask.getextrema()[1] >= 8]

    def questions(self, _app, _cancel, _seconds):
        def segment(_frame, words):
            self.asked.append((words, self.last))
            answer = self.again.pop(0) if len(self.again) > 1 else self.again[0]
            if isinstance(answer, BaseException):
                raise answer
            return self._masks(answer, self.last)

        return None, segment

    def listed(self, _app, frame, _progress, _cancel):
        box = self.at[id(frame)][1] if id(frame) in self.at else (0, 0, *frame.size)
        self.asked.append(("listed", box))
        return self._cuts(box)

    def parts(self, _app, source, _progress, _cancel, more):
        if more and self.known < len(self.lists):
            self.asked.append(("parts", (0, 0, *source.size)))
            self.known += 1
            if isinstance(self.lists[self.known - 1], BaseException):
                raise self.lists[self.known - 1]
        known = [mask for one in self.lists[:self.known] if not isinstance(one, BaseException) for mask in one]
        return [Cut(mask) for mask in self._masks(known, (0, 0, *source.size))], self.known == len(self.lists)

    def objects(self, _app, source, _cancel):
        self.asked.append(("objects", (0, 0, *source.size)))
        if self.busy:
            raise self.busy
        return self._cuts((0, 0, *source.size))


def find(mattes, rough, busy=None, cancel=lambda: False, again=None, parts=(), known=0):
    model = Lister(list(mattes), busy, again, parts)
    model.known, said = known, []
    app = SimpleNamespace(log=Mock())
    matte, reaches = exact.find(model, app, model.picture(), rough, lambda _part, text: said.append(text), cancel)
    return matte, reaches, model.asked, said


def exact_as_loaded(matte):
    """An object as a pick loads it, from a close-up in the picture's own pixels."""
    return Cut(matte).clean()


def area(mask):
    return sum(mask.histogram()[128:])


def alike(one, other):
    """How much two masks have in common, of all that either selects."""
    solid = [mask.point(lambda v: 255 if v >= 128 else 0) for mask in (one, other)]
    return area(ImageChops.darker(*solid)) / area(ImageChops.lighter(*solid))


class TheRule(unittest.TestCase):
    def test_the_drawn_cases(self):
        self.assertEqual(len(CASES), 20)
        for name, (listed, rough, expected, reaches, stays) in CASES.items():
            with self.subTest(name):
                mattes = [THINGS[thing] for thing in listed]
                if not expected:
                    with self.assertRaises(NothingFound) as caught:
                        find(mattes, rough)
                    self.assertEqual(str(caught.exception), exact.NOTHING_INSIDE)
                    continue
                matte, over, _asked, _said = find(mattes, rough)
                want = both(*(THINGS[thing] for thing in expected))
                if stays:  # the piece with nothing clear in it, as it was drawn
                    rest = ImageChops.darker(rough, ImageChops.invert(wide(want, 40)))
                    self.assertTrue(rest.getbbox())
                    self.assertGreater(alike(ImageChops.darker(matte, wide(rest, 6)), rest), 0.97)
                    want = both(want, rest)
                self.assertGreater(alike(matte, want), 0.97)
                self.assertIs(over, reaches)

    def test_on_photos(self):
        for name, (rows, expected) in PHOTOS.items():
            with self.subTest(name):
                self.assertEqual(sorted(exact.meant(rows)), list(expected))

    def test_all_of_a_flock(self):
        """Eight birds in one lasso, large and small ones, and a crumb among them. Not one of them is much of it."""
        birds = [shape("ellipse", x, y, x + size, y + size * 3 // 4)
                 for size, x, y in ((50, 200, 160), (24, 330, 160), (40, 460, 160), (28, 590, 170),
                                    (46, 200, 330), (30, 330, 330), (24, 460, 330), (50, 560, 330))]
        crumb, lasso = shape("ellipse", 420, 280, 428, 287), shape("ellipse", 130, 70, 710, 460)
        matte, reaches, _asked, _said = find([*birds, crumb], lasso)
        self.assertGreater(alike(matte, both(*birds)), 0.97)
        self.assertFalse(reaches)
        # Far away each of them is a speck. Together they are not.
        birds = [shape("rectangle", x, y, x + 13, y + 9, soft=0.5) for x in range(250, 640, 60)
                 for y in (170, 280, 350)]
        self.assertLess(max(map(area, birds)), exact.CRUMB * area(lasso))
        self.assertGreater(alike(find(birds, lasso)[0], both(*birds)), 0.95)

    def test_something_very_small_in_a_loose_outline(self):
        """A stick on the sand, found at the third look on a photo: 0.4% of what was drawn round it."""
        stick, lasso = shape("rectangle", 440, 270, 484, 276, soft=0.5), shape("ellipse", 320, 180, 620, 380)
        self.assertLess(area(stick), 0.01 * area(lasso))
        self.assertGreater(alike(find([], lasso, again=[[], [stick]])[0], stick), 0.95)

    def test_a_leaf_on_the_water_is_not_what_is_meant(self):
        with self.assertRaises(NothingFound):
            find([shape("ellipse", 420, 280, 450, 290)], shape("ellipse", 130, 70, 710, 460))

    def test_a_large_picture_comes_out_the_same(self):
        large = things(4)
        for name in ("two cups in one lasso", "upper 60% of a person", "a tight lasso round the upper body",
                     "the bird's lasso, no bird listed", "a mug with a print"):
            listed, rough, expected, reaches, stays = CASES[name]
            with self.subTest(name):
                matte, over, _asked, _said = find([large[thing] for thing in listed],
                                                  rough.resize((W * 4, H * 4), Image.Resampling.BICUBIC))
                self.assertEqual(matte.size, (W * 4, H * 4))
                want = both(*(large[thing] for thing in expected))
                if not stays:
                    self.assertGreater(alike(matte, want), 0.97)
                self.assertGreater(area(ImageChops.darker(matte, want)), 0.98 * area(want))
                self.assertIs(over, reaches)

    def test_the_object_is_never_cut(self):
        """Neither at the edge that was drawn nor where the close-up ends."""
        for name in ("upper 60% of a person", "a tight lasso round the upper body", "a stroke across the mug"):
            listed, rough, expected, _reaches, _stays = CASES[name]
            with self.subTest(name):
                matte = find([THINGS[thing] for thing in listed], rough)[0]
                self.assertEqual(matte.point(lambda v: 255 if v >= 128 else 0).getbbox(),
                                 both(*(THINGS[thing] for thing in expected)).point(
                                     lambda v: 255 if v >= 128 else 0).getbbox())

    def test_nothing_of_a_rough_outline_is_left_over(self):
        """Whatever corner of it lies alone in the coarse grid the pieces are told apart on."""
        large = things(3)["left cup"]
        for right, bottom in ((1001, 1201), (1009, 1210), (1015, 1177), (1023, 1239)):
            rough = Image.new("L", (W * 3, H * 3))
            ImageDraw.Draw(rough).rectangle((560, 700, right, bottom), fill=255)
            with self.subTest(right=right, bottom=bottom):
                matte, _reaches, _asked, _said = find([large], rough)
                self.assertEqual(matte.tobytes(), exact_as_loaded(large).tobytes())

    def test_nothing_clear_changes_nothing(self):
        for rough in (Image.new("L", (W, H)), CASES["an empty piece of wall"][1]):
            with self.assertRaises(NothingFound) as caught:
                find([THINGS["dog"]], rough)
            self.assertEqual(str(caught.exception), exact.NOTHING_INSIDE)

    def test_a_piece_that_stays_keeps_its_soft_edge(self):
        soft = wide(BIRD, 12).filter(ImageFilter.GaussianBlur(6))
        matte = find([PERSON], both(wide(PERSON, 12), soft))[0]
        left, top, right, bottom = soft.point(lambda v: 255 if v >= 40 else 0).getbbox()
        here = left - 2, top - 2, right + 2, bottom + 2
        self.assertLess(max(ImageChops.difference(matte.crop(here), soft.crop(here)).getextrema()), 6)

    def test_faint_glass_counts_as_an_object(self):
        glass = THINGS["mug"].point(lambda v: v * 90 // 255)
        matte, reaches, _asked, _said = find([glass, THINGS["table"]], wide(THINGS["mug"], 15))
        self.assertEqual((matte.getextrema()[1], reaches), (90, False))
        self.assertGreater(alike(matte.point(lambda v: 255 if v >= 45 else 0), THINGS["mug"]), 0.97)


class WhatIsAsked(unittest.TestCase):
    """How often the model is asked, and about which part of the picture."""

    def test_a_close_up_in_the_pictures_own_pixels(self):
        _matte, _reaches, asked, said = find([THINGS["left cup"], THINGS["right cup"]],
                                             wide(THINGS["left cup"], 5))
        ((how, box),) = asked  # one question
        self.assertEqual(how, "listed")
        self.assertLess((box[2] - box[0]) * (box[3] - box[1]), 0.75 * W * H)
        self.assertTrue(all(text == exact.LOOKING for text in said))

    def test_an_object_the_close_up_cuts_off_is_judged_on_the_whole_picture(self):
        listed, rough, _expected, _reaches, _stays = CASES["upper 60% of a person"]
        _matte, reaches, asked, _said = find([THINGS[thing] for thing in listed], rough)
        self.assertEqual([how for how, _box in asked], ["listed", "objects"])
        self.assertTrue(reaches)
        # Of a third of a person the close-up shows half, so it seems to lie inside: the whole picture knows better.
        with self.assertRaises(NothingFound):
            find([PERSON], shape("rectangle", 350, 40, 530, 200))

    def test_a_small_thing_beside_one_that_is_cut_off_still_counts(self):
        sky = shape("rectangle", 0, 0, 899, 330)  # it covers the lasso, but only a little of it lies inside
        matte, reaches, _asked, _said = find([sky, BIRD], wide(BIRD, 30))
        self.assertGreater(alike(matte, BIRD), 0.97)
        self.assertFalse(reaches)

    def test_a_selection_over_most_of_the_picture_asks_for_the_whole_one(self):
        large = shape("rounded_rectangle", 60, 40, 840, 560)
        asked = find([large], wide(large, 9))[2]
        self.assertEqual(asked, [("objects", (0, 0, W, H))])

    def test_no_engine_yet_or_a_busy_one(self):
        """The whole picture's list starts no engine and waits for none: the question a pick asks does."""
        large = shape("rounded_rectangle", 60, 40, 840, 560)
        for busy in (EngineNotRunning("off"), EngineBusy("busy")):
            matte, _reaches, asked, _said = find([large], wide(large, 9), busy)
            self.assertEqual([how for how, _box in asked], ["objects", "listed"])
            self.assertGreater(alike(matte, large), 0.97)

    def test_asked_again_where_little_is_found(self):
        """First only what is printed on a cup is listed: the other words bring the cup. Of two cups on a table nothing
        is listed but the table, twice: the closer look brings them."""
        cups, table = [THINGS["left cup"], THINGS["right cup"]], THINGS["table"]
        for first, rough, again, asked in (
                ([BADGE], wide(cups[0], 20), [[cups[0], BADGE]], ["listed", exact.THINGS]),
                ([table], CASES["two cups in one lasso"][1], [[table], [table, *cups]],
                 ["listed", "objects", exact.THINGS, exact.THINGS])):
            matte, reaches, questions, said = find(first, rough, again=again)
            self.assertGreater(alike(matte, both(*(thing for thing in again[-1] if thing is not table))), 0.97)
            self.assertFalse(reaches)
            self.assertEqual([how for how, _box in questions], asked)
            boxes = [box for _how, box in questions if _how != "objects"]
            self.assertEqual(boxes[1], boxes[0])  # as much around it as before
            for box in boxes[2:]:  # then closer
                self.assertTrue(all(a < b for a, b in zip(boxes[0][:2], box[:2], strict=True)))
            self.assertTrue(all(text == exact.LOOKING for text in said))

    def test_not_asked_again_where_enough_is_found(self):
        cup = THINGS["left cup"]
        self.assertEqual([how for how, _box in find([cup], wide(cup, 20), again=[AssertionError()])[2]], ["listed"])

    def test_two_looks_that_agree_are_enough(self):
        """A thin lamp covers little of what was drawn round it, and is right all the same."""
        lamp = shape("line", 300, 200, 300, 400, width=10)
        rough = shape("rectangle", 220, 180, 380, 420)
        for again in ([lamp], [shape("ellipse", 290, 390, 310, 410)], []):  # the same, less, nothing
            matte, _reaches, asked, _said = find([lamp], rough, again=[again])
            self.assertGreater(alike(matte, lamp), 0.97)
            self.assertEqual([how for how, _box in asked], ["listed", exact.THINGS])

    def test_what_runs_out_of_another_look_does_not_count(self):
        wall = shape("rectangle", 0, 0, 899, 599)
        with self.assertRaises(NothingFound):
            find([], CASES["an empty piece of wall"][1], again=[[wall]])

    def test_a_question_that_fails_changes_nothing(self):
        for error in (EngineBusy("busy"), OSError("gone"), ValueError("no answer")):
            matte, _reaches, asked, _said = find([BADGE], wide(THINGS["left cup"], 20), again=[error])
            self.assertGreater(alike(matte, BADGE), 0.97)
            self.assertEqual([how for how, _box in asked].count(exact.THINGS), 1)  # and is not asked once more
            with self.assertRaises(NothingFound):
                find([], wide(PERSON, 20), again=[error])

    def test_a_piece_the_first_list_misses_gets_its_own_look(self):
        """A bird far from the person. And of many pieces only a few are asked about again."""
        matte, _reaches, questions, _said = find([PERSON], both(wide(PERSON, 12), wide(BIRD, 12)),
                                                 again=[[PERSON, BIRD]])
        self.assertGreater(alike(matte, both(PERSON, BIRD)), 0.97)
        self.assertEqual([how for how, _box in questions].count(exact.THINGS), 1)
        dots = both(*(shape("rectangle", x, y, x + 40, y + 40) for x in (100, 300, 500, 700) for y in (100, 400)))
        model = Lister([])
        with self.assertRaises(NothingFound):
            exact.find(model, SimpleNamespace(log=Mock()), model.picture(), dots, lambda *_: None, lambda: False)
        self.assertEqual([how for how, _box in model.asked].count(exact.THINGS), exact.LOOKS)

    def test_esc_ends_the_second_question_too(self):
        stop = GenerationCancelled("Selection cancelled.")
        with self.assertRaises(GenerationCancelled):
            find([], wide(PERSON, 20), again=[stop])
        pressed = iter((False, True))  # after the question, which then ends as if the server were gone
        with self.assertRaises(GenerationCancelled):
            find([], wide(PERSON, 20), again=[OSError("gone")], cancel=lambda: next(pressed))

    def test_esc_ends_it(self):
        with self.assertRaises(GenerationCancelled):
            find([PERSON], wide(PERSON, 12), cancel=lambda: True)

    def test_neither_words_nor_attached_parts_steer_it(self):
        self.assertEqual(list(inspect.signature(exact.find).parameters),
                         ["model", "app", "source", "rough", "progress", "cancel"])


# On the bars ----------------------------------------------------------------------------------------------------------

NOW = slim.NOW
FULL, COMPACT = (1920, 1080), (1100, 700)
WANDS = {False: (325, 13, 39, 40), True: (245, 55, 36, 37)}  # where its button is: on the full bar, on the compact one


class OnTheRemoveBar(slim.SlimRig):
    def setUp(self):
        super().setUp()
        self.assertTrue(self.ws.open_tool("remove"))
        clock = patch.object(canvas_select_bar.time, "monotonic", return_value=NOW)
        self.clock = clock.start()
        self.addCleanup(clock.stop)

    @property
    def strip(self):
        return self.ws.strips["remove"]

    def window(self, size):
        self.fixture.tether.rect.return_value = (0, 0, *size)
        self.sync()

    def wand(self):
        """The middle of the button, as a click."""
        x, y, w, h = WANDS[self.ws.compact]
        return slim.contract.canvas.event(x + w // 2, y + h // 2)

    def press(self):
        self.strip._down(self.wand())
        self.strip._up(self.wand())

    def said(self):
        told = self.ws.told_here()
        return told and (told["text"], told["level"])

    def test_it_has_it_full_and_compact(self):
        for size in (FULL, COMPACT):
            with self.subTest(size=size):
                self.clock.return_value += 9
                self.arrange()
                self.window(size)
                self.picks.add.reset_mock()
                self.assertIn((*WANDS[size == COMPACT], "exact", hint("remove.exact")), self.strip.hits)
                self.press()
                (pick,), _ = self.picks.add.call_args
                self.assertEqual((pick.action, pick.operation, pick.tool, pick.words, pick.target),
                                 ("exact", "replace", "remove", "", None))
        self.service.start.assert_not_called()  # in line with the other picks

    def test_nothing_on_the_bar_overlaps(self):
        layers = {"document": dict(self.quiet["document"], layers=2, activeLayer=1)}
        for size, pc, lit in itertools.product((FULL, COMPACT), ({}, {"selection": None}, layers), (False, True)):
            with self.subTest(size=size, pc=pc, lit=lit):
                self.arrange(pc=pc, picks=slim.running("exact", tool="remove") if lit else None,
                             job=slim.JOB if lit else None)
                self.window(size)
                strip = self.strip
                boxes = [(x, y, x + w, y + h, action) for x, y, w, h, action, _tip in strip.hits]
                for box in boxes:
                    self.assertTrue(box[0] >= 0 and box[1] >= 0 and box[2] <= strip.dw and box[3] <= strip.dh, box)
                for one, other in itertools.combinations(boxes, 2):
                    beside = one[2] <= other[0] or other[2] <= one[0] or one[3] <= other[1] or other[3] <= one[1]
                    self.assertTrue(beside, (one, other))
                for item in strip.cv.find_all():
                    if strip.cv.type(item) == "text":
                        x, _y, right, bottom = strip.cv.bbox(item)
                        self.assertTrue(x >= 0 and right <= strip.width and bottom <= strip.height,
                                        strip.cv.itemcget(item, "text"))

    def test_the_bar_is_as_wide_as_the_tools_above_it(self):
        self.arrange()
        self.window(FULL)
        row = self.ws.strips["operations"]
        self.assertEqual((self.strip.width, self.strip.point[0]), (row.width, row.point[0]))

    def test_off_and_why(self):
        for name, state, why in (
                ("nothing is selected", dict(pc={"selection": None}), canvas_select.NO_ROUGH),
                ("Quick Mask", dict(pc={"selection": None, "quickMask": True}), quick_mask.WORDS),
                ("a job", dict(job=slim.OTHER), tips.WAIT_JOB),
                ("no picture", dict(pc={"document": None, "documentKey": "", "selection": None}), tips.NO_PICTURE)):
            for size in (FULL, COMPACT):
                with self.subTest(name, size=size):
                    self.arrange(**state)
                    self.window(size)
                    self.assertEqual(canvas_select_bar.why_not_exact(self.ws, self.pc), why)
                    if name in ("a job", "no picture"):  # the bar is not there
                        continue
                    self.assertEqual(self.strip._hit(self.wand()), ("explain", why))
                    self.assertEqual(self.strip._tip(self.wand()), slim.ui.tip_off(hint("remove.exact"), why))
                    self.press()
                    self.assertEqual(self.toast(), [why])
        self.picks.add.assert_not_called()

    def test_off_after_a_pick(self):
        """There is nothing to make exact while the selection is as a pick left it (``PickQueue.exact_now``)."""
        self.picks.exact_now.return_value = True
        self.arrange()
        self.window(FULL)
        self.assertEqual(self.strip._hit(self.wand()), ("explain", "This is the exact object already."))
        self.assertTrue(self.ws.open_tool("select"))
        self.sync()
        self.assertEqual(self.button("Make exact").why, "This is the exact object already.")

    def test_it_stays_on_while_grow_works(self):
        """As the other buttons do: what is pressed meanwhile waits its turn."""
        self.arrange()
        self.window(FULL)
        self.ws.growing, self.ws._running = True, "grow"
        self.addCleanup(vars(self.ws).update, growing=False, _running=None)
        self.service.busy.return_value = True
        self.service.state.snapshot.return_value = {**slim.OTHER, "kind": "select", "serial": 9}
        self.sync()
        state = self.strip.state
        self.assertEqual((state.can_grow, state.editable, state.can_exact, state.exact_reason), (True, True, True, ""))

    def test_a_double_click_counts_once(self):
        self.arrange()
        self.window(FULL)
        with patch.object(canvas_bar.time, "monotonic") as clock:
            for clock.return_value, expected in ((NOW, 1), (NOW + 0.2, 1), (NOW + 0.6, 1), (NOW + 1.2, 2)):
                self.ws.invoke("exact", None, None)
                with self.subTest(at=clock.return_value - NOW):
                    self.assertEqual(self.picks.add.call_count, expected)

    def test_try_again_after_a_failure_is_the_wand_once_more(self):
        """And after a removal's own failure it is the removal (canvas_say.dock)."""
        text = "Studio is not answering."
        self.arrange(picks=dict(told=slim.ended("failed", "exact", text=text, tool="remove")))
        self.ws.told = canvas_say.told(text, level="fail", actions=("again", "computer"), tool="remove")
        self.sync()
        self.assertEqual((self.said()[0], self.ws.told_here()["actions"]), (text, ("again", "computer")))
        buttons = {b.cget("text"): b for b in slim.contract.widgets(self.ws.said.body, slim.tk.Button)}
        self.assertIn("Choose another computer", buttons)
        with patch.object(self.ws, "invoke") as invoke:
            buttons["Try again"].invoke()
        invoke.assert_not_called()  # no removal
        self.assertEqual(self.picks.add.call_args.args[0].action, "exact")
        self.ws.dismiss()
        self.assertIsNone(self.said())  # closed once is closed
        self.ws.tell(text, level="fail", actions=("again", "computer"))  # a removal's own failure
        self.sync()
        with patch.object(self.ws, "invoke") as invoke:
            next(b for b in slim.contract.widgets(self.ws.said.body, slim.tk.Button) if b.cget("text") == "Try again").invoke()
        invoke.assert_called_once_with("go", None, None)

    def test_it_is_lit_while_it_looks(self):
        for size in (FULL, COMPACT):
            self.arrange(picks=slim.running("exact", tool="remove"), job=slim.JOB)
            self.window(size)
            with self.subTest(size=size):
                self.assertTrue(self.strip.state.exacting)
                self.assertEqual(self.strip.state.count, "Finding it…")
                self.assertIsNone(self.said())  # the bar says it itself
                self.arrange(picks=slim.running("exact", tool="select"), job=slim.JOB)
                self.sync()
                self.assertFalse(self.strip.state.exacting)

    def test_what_became_of_it_stands_on_the_bars_line(self):
        reaches = "Selected the whole object. It reaches outside your selection."
        for name, picks, expected in (
                ("found", dict(told=slim.done("exact", tool="remove")), None),  # "Selected: …" says it
                ("more of it", dict(told=slim.done("exact", tool="remove", reaches=True)), (reaches, "info")),
                ("nothing", dict(told=slim.ended("nothing", "exact", tool="remove")), (exact.NOTHING_INSIDE, "warn")),
                ("refused", dict(told=slim.ended("refused", "exact", text="The picture changed.", tool="remove")),
                 ("The picture changed.", "warn")),
                ("too many", dict(told=slim.ended("full", "exact", tool="remove")),
                 ("Three picks are waiting. Click again when one is done.", "warn")),
                ("stopped", dict(told=slim.ended("stopped", "exact", tool="remove")), ("Stopped.", "info")),
                ("asked for in Select", dict(told=slim.ended("nothing", "exact")), None),
                ("not a Make exact", dict(told=slim.ended("nothing", "click", tool="remove")), None)):
            with self.subTest(name):
                self.arrange(picks=picks)
                self.clock.return_value = NOW
                self.sync()
                self.assertEqual(self.said(), expected)
                self.assertEqual(self.ws.said is not None, expected is not None)
        self.arrange(picks=dict(told=slim.ended("stopped", "exact", tool="remove")))
        self.sync()
        self.clock.return_value = NOW + 9
        self.sync()
        self.assertIsNone(self.said())  # that need not stay

    def test_only_what_the_job_itself_says_comes_while_it_runs(self):
        starting = "Starting the AI engine (the first time takes about a minute)…"
        self.arrange(picks=slim.running("exact", since=NOW - 3, tool="remove"), job=dict(slim.JOB, text=starting))
        self.sync()
        self.assertEqual(self.said(), (starting, "info"))
        self.arrange(picks=slim.running("exact", since=NOW - 3, tool="remove"), job=dict(slim.JOB, text=exact.LOOKING))
        self.sync()
        self.assertIsNone(self.said())

    def test_the_line_goes_when_it_is_closed_or_the_selection_changes(self):
        missed = dict(told=slim.ended("nothing", "exact", tool="remove"))
        self.arrange(picks=missed)
        self.sync()
        self.ws.dismiss()
        self.assertIsNone(self.said())
        self.picks.told = slim.ended("nothing", "exact", tool="remove")  # the next one
        self.sync()
        self.assertEqual(self.said(), (exact.NOTHING_INSIDE, "warn"))
        self.clock.return_value = NOW + 9
        self.pc.update(documentKey="another")
        self.sync()
        self.assertIsNone(self.said())

    def test_the_jobs_own_line_is_there_again_after_it(self):
        self.arrange()
        self.ws.tell("Results discarded.", actions=("bring",))
        self.picks.told = slim.ended("nothing", "exact", tool="remove")
        self.sync()
        self.assertEqual(self.said()[0], exact.NOTHING_INSIDE)
        self.ws.dismiss()
        self.assertEqual(self.said()[0], "Results discarded.")
        self.ws.dismiss()
        self.assertIsNone(self.said())


class OnSelect(slim.SlimRig):
    def test_neither_words_nor_parts_steer_it(self):
        self.bar.select_view_panel.query.set("the red cup")
        self.arrange(live={"on": True, "mode": "add"})  # nor does the mode: it replaces the rough selection
        self.sync()
        self.button("Make exact").invoke()
        (pick,), _ = self.picks.add.call_args
        self.assertEqual((pick.action, pick.operation, pick.words, pick.tool), ("exact", "replace", "", "select"))

    def test_its_button_is_lit_while_it_looks(self):
        for tool, expected in (("select", True), ("remove", False)):
            self.arrange(picks=slim.running("exact", tool=tool), job=slim.JOB)
            self.sync()
            with self.subTest(tool):
                self.assertIs(self.button("Make exact").cget("bg") == slim.canvas_widgets.ACTIVE, expected)

    def test_the_card_with_the_preview_has_it_too(self):
        """macOS, Linux and turned views: the same search, and its words on the card's own line."""
        with patch.object(canvas_live, "usable", return_value=False), \
                patch.object(canvas_select_bar.time, "monotonic", return_value=NOW):
            self.ws._slim_until = float("-inf")
            self.arrange()
            self.sync()
            inside = self.button(canvas_select.INSIDE)
            self.assertEqual(slim.ui.tip_of(inside), hint("select.exact"))
            inside.invoke()
            (pick,), _ = self.picks.add.call_args
            self.assertEqual((pick.action, pick.operation, pick.tool), ("exact", "replace", "select"))
            self.arrange(picks=slim.running("exact"), job=slim.JOB)
            self.sync()
            self.assertIn("Looking for the object in your selection…", self.words())
            self.button("Cancel").invoke()  # as on the card a job has
            self.picks.cancel.assert_called_once_with()
            for told, text in ((slim.ended("nothing", "exact"), exact.NOTHING_INSIDE),
                               (slim.done("exact", reaches=True), canvas_select_bar.REACHES)):
                self.arrange(picks=dict(told=told))
                self.sync()
                self.assertIn(text, self.words())
            self.arrange(picks=dict(told=slim.done("exact")))
            self.sync()
            self.assertFalse([text for text in self.words() if "elected" in text], self.words())
            self.assertNotIn("Cancel", self.buttons())
            # Try again looks in the selection once more. After a search by words it searches for them, as always.
            for told, expected in ((slim.ended("failed", "exact", text="Studio is not answering."), 1), (None, 0)):
                self.arrange(picks=dict(told=told))
                self.picks.add.reset_mock()
                self.ws.told = canvas_say.told("Studio is not answering.", level="fail", actions=("again",),
                                               tool="select")
                self.sync()
                with patch.object(canvas_select, "_open") as preview:
                    self.button("Try again").invoke()
                self.assertEqual((self.picks.add.call_count, preview.call_count), (expected, 1 - expected))


if __name__ == "__main__":
    unittest.main()
