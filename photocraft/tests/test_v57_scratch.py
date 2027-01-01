# SPDX-License-Identifier: Apache-2.0
"""0.57: a thin line under a wide brush. Somebody painted along the scratch across her great-grandfather's face with the
brush PhotoCraft gave her, 69 pixels wide over a scratch of three, and he got other eyes and another moustache."""

import dataclasses
import math
import random
import sys
import tempfile
import unittest
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(Path(__file__).resolve().parent)]

import test_auto_removal as auto  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_dropdown,
    canvas_results,
    canvas_submit,
    keep_order,
    reach,
    removal_plan,
    scratch,
)
from roodini_photocraft.bridge import PCImage, PCLayer  # noqa: E402
from roodini_photocraft.removal_check import RemovalChecks  # noqa: E402
from roodini_photocraft.service import LINE_ONLY, LINE_OR_ALL, SOME_LEFT, Service  # noqa: E402

from roodini.geometry import Rect  # noqa: E402
from roodini.remote_models import FLUX3_KLEIN_ID, IDEOGRAM46_INT8_ID, LAMA_ID, QWEN21_LIGHTNING_ID, ROREM_ID  # noqa: E402

PHOTO = (1536, 1024)
PAPER = (238, 232, 214)
WAY = [(980, 60), (965, 200), (945, 330), (925, 480), (905, 640)]


def scene(size=PHOTO, seed=3):
    """Something like a photo: large soft shapes with edges of their own, and grain."""
    rnd = random.Random(seed)
    scale = max(size) / PHOTO[0]
    picture = Image.new("RGB", size, (110, 105, 98))
    draw = ImageDraw.Draw(picture)
    for _ in range(46):
        x, y, r = rnd.uniform(0, size[0]), rnd.uniform(0, size[1]), rnd.uniform(30, 130) * scale
        level = rnd.randint(45, 185)
        draw.ellipse((x - r, y - r * 0.7, x + r, y + r * 0.7), fill=(level, level - 4, level - 10))
    picture = picture.filter(ImageFilter.GaussianBlur(1.5 * scale))
    rnd.seed(seed)
    grain = Image.effect_noise(size, 9).convert("RGB")
    return ImageChops.add(picture, grain, 1, -128)


def line(picture, way, width, colour, soft=0.4):
    """``way`` drawn into a copy of ``picture``, and what was drawn."""
    mask = Image.new("L", picture.size)
    ImageDraw.Draw(mask).line(way, fill=255, width=width, joint="curve")
    mask = mask.filter(ImageFilter.GaussianBlur(soft))
    made = picture.copy()
    made.paste(colour, mask=mask)
    return made, mask.point(lambda v: 255 if v >= 100 else 0)


def brush(way, width, size=PHOTO, off=0.1):
    """A stroke of a hasty hand along ``way``: a little beside it, now on this side and now on that."""
    points, total = [], sum(math.dist(a, b) for a, b in pairwise(way))
    gone = 0.0
    for a, b in pairwise(way):
        length = math.dist(a, b)
        for i in range(max(1, int(length / 6))):
            t = i * 6 / length
            aside = width * off * math.sin(9 * (gone + t * length) / total)
            points.append((a[0] + (b[0] - a[0]) * t - (b[1] - a[1]) / length * aside, a[1] + (b[1] - a[1]) * t + (b[0] - a[0]) / length * aside))
        gone += length
    points.append(way[-1])
    mask = Image.new("L", size)
    draw = ImageDraw.Draw(mask)
    draw.line(points, fill=255, width=width, joint="curve")
    for x, y in points[::6] + points[-1:]:
        draw.ellipse((x - width / 2, y - width / 2, x + width / 2, y + width / 2), fill=255)
    return mask


def scribble(box, width, size=PHOTO, across=True):
    """Something in ``box`` painted over completely, by going back and forth."""
    left, top, right, bottom = box
    points, at, back = [], top if across else left, False
    while at < (bottom if across else right) + width / 2:
        ends = [(left, at), (right, at)] if across else [(at, top), (at, bottom)]
        points += ends[::-1] if back else ends
        at, back = at + 0.85 * width, not back
    return brush(points, width, size, 0.0)


def hung(picture, way, each, side=20, gap=58):
    """``each(draw, x, y)`` along ``way``, ``side`` px beside it, every ``gap`` px."""
    made, gone = picture.copy(), gap / 2
    draw = ImageDraw.Draw(made)
    for a, b in pairwise(way):
        length = math.dist(a, b)
        while gone < length:
            t = gone / length
            each(draw, a[0] + (b[0] - a[0]) * t - side * (b[1] - a[1]) / length, a[1] + (b[1] - a[1]) * t + side * (b[0] - a[0]) / length)
            gone += gap
        gone -= length
    return made


def count(mask):
    return mask.point(lambda v: 255 if v >= 128 else 0).histogram()[255]


def covered(drawn, mask):
    """How much of what was drawn the mask takes, with the pixel or two its border adds."""
    return count(ImageChops.darker(drawn, reach.dilate(mask, 2))) / count(drawn)


class FindTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.photo = scene()

    def test_a_scratch_under_a_wide_brush_is_what_goes(self):
        for width, colour in ((3, PAPER), (2, (15, 14, 12)), (5, PAPER)):
            picture, drawn = line(self.photo, WAY, width, colour)
            for wide in (30, 69, 110):
                with self.subTest(width=width, brush=wide):
                    paint = brush(WAY, wide)
                    found = scratch.find(picture, paint)
                    self.assertTrue(found and (found.sure or (width > 4 and found.first)))
                    self.assertEqual(found.mask.size, PHOTO)
                    self.assertGreater(covered(drawn, found.mask), 0.93)
                    self.assertLess(count(found.mask), 3.2 * count(drawn), "and hardly more")
                    self.assertLessEqual(abs(found.width - width), 2)

    def test_where_there_is_no_line_everything_stays_as_it_is(self):
        self.assertIsNone(scratch.find(self.photo, brush(WAY, 69)))
        self.assertIsNone(scratch.find(Image.new("RGB", PHOTO, (120, 120, 120)), brush(WAY, 69)))
        grass = Image.effect_noise(PHOTO, 70).convert("RGB")
        self.assertIsNone(scratch.find(grass, brush(WAY, 69)))
        self.assertIsNone(scratch.find(self.photo, None))
        self.assertIsNone(scratch.find(self.photo, Image.new("L", PHOTO)))

    def test_a_pole_with_light_along_it_goes_as_a_whole(self):
        """The light is a line, bright and unbroken; but the pole has edges that run along with it."""
        for wide, light in ((34, 6), (24, 4), (44, 9)):
            pole, _drawn = line(self.photo, WAY, wide, (62, 64, 70), 1)
            pole, _drawn = line(pole, WAY, light, (176, 180, 190), 1.2)
            with self.subTest(pole=wide):
                found = scratch.find(pole, brush(WAY, 69, off=0.03))
                self.assertTrue(found is None or not (found.sure or found.first))

    def test_a_wide_scratch_is_as_white_as_paper(self):
        """Eight pixels wide a line may be a pole as well, and then all of the stroke comes first. White as paper it is a
        scratch: the bride kept her face in that result."""
        for colour in (PAPER, (150, 152, 158)):
            picture, drawn = line(self.photo, WAY, 9, colour)
            found = scratch.find(picture, brush(WAY, 110))
            with self.subTest(colour=colour):
                self.assertTrue(found)
                self.assertGreater(covered(drawn, found.mask), 0.93)
                self.assertTrue(found.first or colour != PAPER)

    def test_what_was_filled_by_going_back_and_forth_is_no_stroke_along_a_line(self):
        """A traffic cone was painted over completely, and the seam beside it was "the line": it stood there afterwards."""
        picture, _drawn = line(self.photo, WAY, 3, PAPER)
        for wide, across in ((40, True), (40, False), (60, True), (60, False)):
            with self.subTest(brush=wide, across=across):
                found = scratch.find(picture, scribble((890, 80, 990, 620), wide, across=across))
                self.assertTrue(found is None or not (found.sure or found.first))
        # The cone itself: with a few passes from top to bottom the patch has a smooth outline, but it is far too wide.
        self.assertAlmostEqual(scratch._widest(Image.new("L", (200, 330), 255)), 200, delta=4)
        self.assertAlmostEqual(scratch._widest(brush(WAY, 100, off=0.0)), 100, delta=8)
        self.assertIsNone(scratch.find(picture, scribble((830, 100, 1040, 480), 90, across=False)))
        # Somebody who goes along the scratch twice, a little aside, still follows it.
        for aside in (8, 14):
            twice = ImageChops.lighter(brush([(x - aside, y) for x, y in WAY], 60), brush([(x + aside, y) for x, y in WAY[1:]], 60))
            self.assertTrue(scratch.find(picture, twice).sure)

    def test_what_hangs_on_the_line_goes_too(self):
        """A string of lights: the wire went and the bulbs floated in the sky. A row of buttons: the edge of the coat."""
        sky = Image.new("RGB", PHOTO, (120, 160, 205))

        def bulb(draw, x, y):
            draw.ellipse((x - 11, y - 11, x + 11, y + 11), fill=(250, 230, 170))

        for ground, named in ((sky, "sky"), (self.photo, "lively")):
            wire, _drawn = line(ground, WAY, 3, (25, 25, 25))
            self.assertTrue(scratch.find(wire, brush(WAY, 80)).sure, named)
            for hands in (0.03, 0.1):
                with self.subTest(ground=named, hands=hands):
                    found = scratch.find(hung(wire, WAY, bulb), brush(WAY, 80, off=hands))
                    self.assertTrue(found is None or not (found.sure or found.first))
        coat, _drawn = line(Image.new("RGB", PHOTO, (225, 170, 30)), WAY, 4, (120, 85, 10))
        found = scratch.find(hung(coat, WAY, lambda draw, x, y: draw.ellipse((x - 10, y - 10, x + 10, y + 10), fill=(20, 35, 45)), 25, 180), brush(WAY, 90))
        self.assertFalse(found.sure or found.first)

    def test_words_with_a_line_under_them_and_the_joint_of_a_lamp(self):
        way = [(400, 500), (800, 505), (1200, 500)]
        wall = Image.new("RGB", PHOTO, (205, 212, 205))
        words, _drawn = line(wall, way, 5, (60, 30, 30))
        ImageDraw.Draw(words).text((420, 418), "Summer party 2024 at the lake", font=ImageFont.load_default(56), fill=(60, 30, 30))
        found = scratch.find(words, brush([(x, y - 22) for x, y in way], 120, off=0.03))
        self.assertTrue(found is None or not (found.sure or found.first))
        arm, _drawn = line(wall, way, 11, (45, 48, 52))
        self.assertTrue(scratch.find(arm, brush(way, 60)).sure, "a thin pole, with all of it in the line")
        ImageDraw.Draw(arm).ellipse((760, 480, 800, 530), fill=(35, 36, 40))
        found = scratch.find(arm, brush(way, 60))
        self.assertFalse(found.sure or found.first)

    def test_a_branch_is_no_thin_line(self):
        """He had painted over a branch as thick as an arm. One of three results took out the light along it, and the branch stood."""
        for width, light in ((48, 16), (40, 12), (13, 0)):
            branch, _drawn = line(self.photo, WAY, width, (110, 88, 92), 1)
            if light:
                branch, _drawn = line(branch, [(x, y - width // 5) for x, y in WAY], light, (205, 190, 196), 1)
            for wide in (69, 100):
                with self.subTest(width=width, brush=wide):
                    found = scratch.find(branch, brush(WAY, wide, off=0.03))
                    self.assertTrue(found is None or found.sure)
        cable, _drawn = line(self.photo, WAY, 9, (20, 20, 22))
        self.assertIsNotNone(scratch.find(cable, brush(WAY, 90)), "a cable still is one")

    def test_a_faint_line_with_an_edge_beside_it_is_not_shown_first(self):
        """A pen on a desk: the first result only took its shine off, and the pen lay there still."""
        pen, _drawn = line(self.photo, WAY, 22, (60, 66, 84), 1)
        shine, _drawn = line(pen, [(x + 5, y) for x, y in WAY], 4, (104, 112, 132), 1)
        found = scratch.find(shine, brush(WAY, 90))
        self.assertTrue(found is None or not (found.sure or found.first))
        measured = scratch._Found([1], 1.24, 0.14, 30, 0.0, 1.5, 0.9, 4, long=500)
        self.assertEqual(scratch._verdict(measured), 1)
        for change, verdict in (({"edge": 0.05}, 1), ({"edge": 0.05, "line": 1.3}, 2), ({"edge": 0.05, "line": 1.5}, 3),
                                ({"paper": True}, 2), ({"edge": 0.05, "line": 1.5, "row": True}, 1),
                                ({"edge": 0.05, "line": 1.5, "patch": True}, 1), ({"edge": 0.05, "line": 1.3, "patch": True}, 0)):
            with self.subTest(change):
                self.assertEqual(scratch._verdict(dataclasses.replace(measured, **change)), verdict)

    def test_two_wires_that_run_close_together(self):
        beside = [(x + 7, y) for x, y in WAY]
        picture, one = line(self.photo, WAY, 2, (30, 34, 40))
        picture, two = line(picture, beside, 2, (44, 48, 54))
        found = scratch.find(picture, brush(WAY, 60))
        self.assertEqual(found.count, 2)
        for drawn in (one, two):  # before something as dark as they are nobody sees them
            self.assertGreater(covered(drawn, found.mask), 0.75)

    def test_a_picked_outline_or_a_patch_is_no_stroke(self):
        picture, _drawn = line(self.photo, WAY, 3, PAPER)
        patch_ = Image.new("L", PHOTO)
        ImageDraw.Draw(patch_).rectangle((800, 100, 1100, 420), fill=255)
        self.assertIsNone(scratch.find(picture, patch_))
        dab = Image.new("L", PHOTO)
        ImageDraw.Draw(dab).ellipse((920, 300, 989, 369), fill=255)
        self.assertIsNone(scratch.find(picture, dab))

    def test_a_scratch_with_gaps_and_one_that_ends_before_the_paint_does(self):
        gaps = self.photo.copy()
        drawn = Image.new("L", PHOTO)
        for a, b in (((980, 60), (968, 170)), ((960, 230), (946, 325)), ((941, 360), (926, 470))):
            gaps, part = line(gaps, [a, b], 3, PAPER)
            drawn = ImageChops.lighter(drawn, part)
        found = scratch.find(gaps, brush(WAY[:4], 69))
        self.assertTrue(found)
        self.assertGreater(covered(drawn, found.mask), 0.93)
        half, drawn = line(self.photo, WAY[:4], 3, PAPER)
        found = scratch.find(half, brush(WAY, 60))
        self.assertTrue(found)
        self.assertGreater(covered(drawn, found.mask), 0.93)
        self.assertLess(found.mask.getbbox()[3], 520, "nothing is made up beyond its end")

    def test_light_in_one_part_and_dark_in_another(self):
        picture, one = line(self.photo, WAY[:3], 3, PAPER)
        picture, two = line(picture, WAY[2:], 3, (12, 11, 10))
        found = scratch.find(picture, brush(WAY, 60))
        self.assertTrue(found)
        self.assertGreater(covered(one, found.mask), 0.9)
        self.assertGreater(covered(two, found.mask), 0.9)

    def test_two_scratches_under_one_stroke(self):
        beside = [(x + 18, y) for x, y in WAY]
        picture, one = line(self.photo, WAY, 3, PAPER)
        picture, two = line(picture, beside, 3, PAPER)
        found = scratch.find(picture, brush([(x + 9, y) for x, y in WAY], 69))
        self.assertEqual(found.count, 2)
        self.assertGreater(covered(one, found.mask), 0.93)
        self.assertGreater(covered(two, found.mask), 0.93)
        self.assertIn("2 thin lines", found.words())

    def test_several_goes_a_crossing_and_what_else_was_painted(self):
        across = [(700, 560), (900, 545), (1200, 530)]
        picture, one = line(self.photo, WAY, 3, PAPER)
        picture, two = line(picture, across, 3, PAPER)
        goes = ImageChops.lighter(brush(WAY[:3], 60), brush(WAY[2:], 72))
        self.assertGreater(covered(one, scratch.find(picture, goes).mask), 0.93)
        found = scratch.find(picture, ImageChops.lighter(brush(WAY, 60), brush(across, 60)))
        self.assertGreater(covered(one, found.mask), 0.9)
        self.assertGreater(covered(two, found.mask), 0.9)
        self.assertLess(count(found.mask), 4.5 * count(ImageChops.lighter(one, two)))
        stain = Image.new("L", PHOTO)
        ImageDraw.Draw(stain).ellipse((300, 700, 380, 780), fill=255)
        found = scratch.find(picture, ImageChops.lighter(brush(WAY, 60), stain))
        self.assertGreater(covered(stain, found.mask), 0.98, "the stain that was dabbed over besides goes too")
        self.assertGreater(covered(one, found.mask), 0.93)

    def test_to_the_edge_of_the_picture(self):
        way = [(980, 0), (960, 200), (940, 400), (930, 1023)]
        picture, drawn = line(self.photo, way, 3, PAPER)
        found = scratch.find(picture, brush(way, 69))
        self.assertGreater(covered(drawn, found.mask), 0.95)
        self.assertEqual(found.mask.getbbox()[1], 0)
        self.assertGreaterEqual(found.mask.getbbox()[3], 1022)

    def test_a_scan_of_6000_pixels(self):
        size = (6000, 4000)
        big = scene().resize(size, Image.Resampling.BICUBIC)
        way = [(x * 3.9, y * 3.9) for x, y in WAY]
        picture, drawn = line(big, way, 11, PAPER, 1.2)
        found = scratch.find(picture, brush(way, 270, size))
        self.assertTrue(found and found.sure)
        self.assertGreater(count(ImageChops.darker(drawn, reach.dilate(found.mask, 7))) / count(drawn), 0.93)
        self.assertLess(count(found.mask), 4 * count(drawn))

    def test_whether_it_has_gone(self):
        """A repair that changed little but took the line is a good one; one that changed much and left it is none."""
        picture, drawn = line(self.photo, WAY, 3, PAPER)
        found = scratch.find(picture, brush(WAY, 69))
        box = scratch.around(found, PHOTO)
        crops = [one.crop(box) for one in (found.mask, picture)]
        self.assertTrue(scratch.left(*crops, picture.crop(box)))
        self.assertFalse(scratch.left(*crops, self.photo.crop(box)))
        darker = picture.point(lambda v: v * 3 // 4)
        darker.paste(picture, mask=reach.dilate(drawn, 3))
        self.assertTrue(scratch.left(*crops, darker.crop(box)))
        checks = RemovalChecks(picture, found.mask, line=found)

        def layer(made):
            return PCLayer(None, "", Rect(0, 0, *PHOTO), made.convert("RGBA").tobytes(), mask_kind="pixels", mask=Image.new("L", PHOTO, 255).tobytes())

        self.assertTrue(checks.object_remains(layer(picture)))
        self.assertFalse(checks.object_remains(layer(self.photo)))

    def test_a_perfect_repair_is_never_thrown_away(self):
        """In fur, in leaves and along an edge the photo itself lies towards the line's colour now and then. A repair that
        brought back the very photo was said to have left the line in place."""
        fur = ImageChops.add(self.photo, Image.effect_noise((384, 256), 150).resize(PHOTO, Image.Resampling.BICUBIC).convert("RGB"), 1, -128)
        edge = self.photo.copy()  # the scratch runs right beside the bright side of a door
        ImageDraw.Draw(edge).polygon([*[(x - 3, y) for x, y in WAY], (1536, 640), (1536, 60)], fill=(190, 184, 170))
        for named, ground in (("fur", fur), ("edge", edge)):
            picture, drawn = line(ground, WAY, 3, (216, 210, 196))
            box = scratch.around(scratch.Line(drawn, True, True), PHOTO)
            crops = [one.crop(box) for one in (drawn, picture)]
            for sure in (True, False):
                with self.subTest(ground=named, sure=sure):
                    self.assertFalse(scratch.left(*crops, ground.crop(box), 1.0, sure))
                    self.assertTrue(scratch.left(*crops, picture.crop(box), 1.0, sure))
        half = Image.blend(fur, line(fur, WAY, 3, PAPER)[0], 0.6)
        crops = [drawn.crop(box), line(fur, WAY, 3, PAPER)[0].crop(box), half.crop(box)]
        self.assertTrue(scratch.left(*crops))
        self.assertFalse(scratch.left(*crops, 1.0, False), "beside other results it is shown all the same")


class RemovalTests(unittest.TestCase):
    """What a removal makes of it (Service._remove)."""

    @classmethod
    def setUpClass(cls):
        cls.photo = scene()
        cls.picture, cls.drawn = line(cls.photo, WAY, 3, PAPER)
        cls.paint = brush(WAY, 69)

    def job(self, how, found, *, more=False, picked=False, layers=(), automatic=False, added=None, after=None, **asked):
        svc = auto.service(Path("unused"), {}, (ROREM_ID, LAMA_ID, QWEN21_LIGHTNING_ID))
        svc.setup = None
        svc.bridge = SimpleNamespace(_snapshot=lambda image: (self.picture.convert("RGBA"), image.widened or self.paint))
        svc.selection = SimpleNamespace(outlined=lambda *_a: self.paint if picked else None, outline=None)
        svc._take_cast_along, svc._take_rim_along, svc._check_document = Mock(), Mock(), Mock()
        svc._kept_first = lambda kept, _kind: kept
        svc._choice_info = {"automatic": automatic, **({"by_hand": added} if added else {})}
        svc.layers = list(layers)
        svc.log, taken = [], []
        svc.app.log.info = lambda text, *values: svc.log.append(text % values if values else text)

        def repair(image, _app, method, _seed, variations, **more_):
            if more_.get("smooth_only"):
                return []
            chosen = image.widened or self.paint
            taken.append((method, "line" if image.widened is not None else "all"))
            made = [PCLayer(None, "", Rect(0, 0, *PHOTO), (after or self.photo).convert("RGBA").tobytes(), mask_kind="pixels",
                            mask=reach.removal_mask(chosen).tobytes(), label=removal_plan.short_label(method, "")) for _ in range(variations)]
            image.layers.extend(made)
            return made

        svc._remove_with = repair
        image = PCImage(Mock(), "photo.jpg", 0)
        looked = found if callable(found) else lambda *_a: found
        with patch.object(scratch, "find", side_effect=looked), patch.object(removal_plan.removal_table, "SIZES", auto.TABLE):
            made = svc._remove(image, {"removal": how, **asked}, 7, 1, more=more)
        return svc, image, made, taken

    def found(self, sure, first=True, light=False):
        return scratch.Line(self.drawn, sure, first, 1, 3.0, light=light)

    def test_the_line_alone_is_taken_out(self):
        svc, image, made, taken = self.job(removal_plan.AUTO_REMOVAL, self.found(True))
        self.assertEqual([what for _method, what in taken], ["line", "line"])
        self.assertIs(image.widened, self.drawn)
        self.assertTrue(all(layer.line for layer in made))
        self.assertIn("scratch: a thin line in the stroke, about 3 px wide", svc.log)
        self.assertEqual(svc.state.notices, [LINE_ONLY], "nothing about a shadow: the note is about the line")
        self.assertEqual(svc.state.notes, [(LINE_ONLY, "which")])
        svc._take_rim_along.assert_not_called()  # what lies beside the line is what was to stay
        svc._take_cast_along.assert_called_once()  # a cable has a shadow, and the tick is there for it

    def test_a_scratch_casts_no_shadow(self):
        """A light line of a few pixels is the paper that shows through. Asking the engine for its shadow took seconds, and
        on a busy one the card said that it was too busy to look for a shadow."""
        svc, *_rest = self.job(removal_plan.AUTO_REMOVAL, self.found(True, light=True))
        svc._take_cast_along.assert_not_called()
        self.assertEqual(svc.state.notices, [LINE_ONLY])
        self.assertTrue(scratch.find(self.picture, self.paint).light)
        cable, _drawn = line(self.photo, WAY, 3, (12, 11, 10))
        self.assertFalse(scratch.find(cable, self.paint).light)

    def test_the_line_is_not_made_up_to_the_thing_it_lies_on(self):
        """The look-up names what is under the paint. A face is not what the brush missed of a scratch, nor is it "left"."""
        svc = auto.service(Path("unused"), {})
        svc.selection, svc._some_left = SimpleNamespace(outlined=lambda *_a: None), False
        image = PCImage(Mock(), "photo.jpg", 0, widened=self.drawn, line=self.found(True))
        face = Image.new("L", PHOTO)
        ImageDraw.Draw(face).ellipse((850, 40, 1060, 500), fill=255)
        self.assertIs(svc._complete(image, self.drawn, face), self.drawn)
        self.assertFalse(svc._some_left)
        self.assertIsNone(image.exact)

    def test_lama_makes_the_first_one(self):
        """RORem left a dark seam where the scratch had run past his mouth. LaMa carried the skin on."""
        _svc, _image, made, taken = self.job(removal_plan.AUTO_REMOVAL, self.found(True))
        self.assertEqual([method for method, _what in taken], [LAMA_ID, ROREM_ID])
        self.assertEqual([layer.label for layer in made], ["LaMa", "RORem"])

    def test_nobody_is_told_of_a_better_part_for_a_line(self):
        svc = auto.service(Path("unused"), {}, (LAMA_ID,))
        svc._could_do_better, svc.setup, svc._noted = Mock(return_value=True), Mock(), Mock()
        svc.setup.once.return_value = True
        image = PCImage(Mock(), "photo.jpg", 0, _snapshot=(1, self.picture, self.paint))
        for lined in (True, False):
            svc._better_part(image, svc.app, [SimpleNamespace(label="LaMa", line=lined)])
            self.assertEqual(svc.setup.once.called, not lined)

    def test_the_order_for_a_line_is_not_that_for_things(self):
        everything = {ROREM_ID, LAMA_ID, QWEN21_LIGHTNING_ID, FLUX3_KLEIN_ID, IDEOGRAM46_INT8_ID}
        found = [method for method, _count in removal_plan.line_steps(0.002, everything)]
        self.assertEqual(found, [LAMA_ID, IDEOGRAM46_INT8_ID, ROREM_ID, QWEN21_LIGHTNING_ID])  # FLUX 3 left a grey band
        self.assertEqual(removal_plan.line_steps(0.002, {ROREM_ID}), removal_plan.steps(0.002, {ROREM_ID}, thin=True), "nobody else to ask")
        self.assertEqual(removal_plan.line_steps(0.002, set()), [])
        # Five stars for RORem on people say nothing about a scratch, and keeping LaMa here says nothing about people.
        old = [{"operation": "remove", "method": "RORem", "rating": 5}] * 5
        self.assertEqual(keep_order.arrange(["LaMa", "RORem"], [], old, keep_order.LINE).order, [0, 1])
        self.assertEqual(keep_order.arrange(["LaMa", "RORem"], [], old, keep_order.removal_kind(0.002)).order, [1, 0])

    def test_a_method_picked_by_hand_takes_the_line_too(self):
        _svc, _image, made, taken = self.job(ROREM_ID, self.found(True))
        self.assertEqual(taken, [(ROREM_ID, "line")])
        self.assertTrue(made[0].line)

    def test_what_is_not_sure_is_shown_both_ways(self):
        for first, number in ((True, 1), (False, 2)):
            with self.subTest(line_first=first):
                svc, image, made, taken = self.job(removal_plan.AUTO_REMOVAL, self.found(False, first))
                self.assertEqual(sorted(what for _method, what in taken), ["all", "line"])
                self.assertEqual([layer.line for layer in made], [first, not first])
                self.assertIsNone(image.widened, "everything else goes by what was painted")
                self.assertIn(LINE_OR_ALL(number, 2), svc.state.notices)
                self.assertTrue(made[0].visible and not made[1].visible)
                self.assertEqual([layer.name for layer in made], ["Object Removal (1)", "Object Removal (2)"])
                svc._take_rim_along.assert_called_once()

    def test_a_line_that_stayed_is_not_shown(self):
        svc, _image, made, _taken = self.job(removal_plan.AUTO_REMOVAL, self.found(False), after=self.picture)
        self.assertFalse(any(layer.line for layer in made))
        self.assertTrue(any("left the line in place" in text for text in svc.log))
        svc, _image, made, _taken = self.job(removal_plan.AUTO_REMOVAL, self.found(True), after=self.picture)
        self.assertTrue(made, "the best there is, and it says so")
        self.assertIn(SOME_LEFT, svc.state.notices)

    def test_none_leaves_everything_as_it_was(self):
        svc, image, made, taken = self.job(removal_plan.AUTO_REMOVAL, None)
        self.assertEqual({what for _method, what in taken}, {"all"})
        self.assertFalse(any(layer.line for layer in made))
        self.assertIsNone(image.widened)
        self.assertEqual(svc.state.notices, [])

    def test_a_method_picked_by_hand_is_not_asked_twice_for_an_unsure_line(self):
        self.assertEqual(self.job(ROREM_ID, self.found(False))[3], [(ROREM_ID, "all")])

    def test_no_error_ever_costs_the_removal(self):
        def broken(*_a):
            raise ZeroDivisionError("nothing there")

        svc, _image, made, taken = self.job(ROREM_ID, broken)
        self.assertEqual(taken, [(ROREM_ID, "all")])
        self.assertTrue(made)
        self.assertIn("scratch: not looked for (nothing there)", svc.log)

    def test_what_select_has_outlined_is_never_looked_into(self):
        def never(*_a):
            raise AssertionError("a pick is what was meant")

        svc, _image, _made, taken = self.job(ROREM_ID, never, picked=True)
        self.assertEqual(taken, [(ROREM_ID, "all")])
        self.assertFalse(any("not looked for" in text for text in svc.log))

    def test_the_first_lesson_is_left_as_it_is(self):
        class Taught(Service):
            beginner = True
            _on_the_sample = staticmethod(lambda _image: True)

        svc = Taught.__new__(Taught)
        svc.bridge = SimpleNamespace(_snapshot=lambda _image: (self.picture, self.paint))
        svc.selection, svc.app = SimpleNamespace(outlined=lambda *_a: None), Mock()
        with patch.object(scratch, "find") as looked:
            self.assertFalse(svc._take_line(PCImage(Mock(), "sample.jpg", 0), ROREM_ID, False))
        looked.assert_not_called()

    def test_whoever_is_new_reads_what_the_result_is_too(self):
        """While parts are on their way the notes about methods are left out. That only the line went, or which result is
        which, is no such note: they understand least why the cone is still there."""
        with patch.object(Service, "beginner", True), patch.object(Service, "_first_notes"), patch.object(Service, "_on_the_sample", return_value=False):
            self.assertIn(LINE_ONLY, self.job(removal_plan.AUTO_REMOVAL, self.found(True))[0].state.notices)
            self.assertIn(LINE_OR_ALL(1, 2), self.job(removal_plan.AUTO_REMOVAL, self.found(False))[0].state.notices)

    def test_what_was_kept_of_the_line_says_nothing_about_things(self):
        thing, lined = (SimpleNamespace(line=flag, label="LaMa") for flag in (False, True))
        both = keep_order.removal_kind(0.03)
        self.assertEqual(keep_order.kind_of(lined, both), keep_order.LINE)
        self.assertEqual(keep_order.kind_of(thing, both), both)
        self.assertEqual(keep_order.kind_of(thing, keep_order.LINE, 0.03), both, "after + More, All I painted over")
        self.assertEqual(keep_order.kind_of(lined, "expand"), "expand")
        with tempfile.TemporaryDirectory() as folder:
            svc = auto.service(Path(folder), {})
            svc.layers, svc._choice_kind, svc._choice_info = [lined, thing], "fill", {"automatic": True, "share": 0.03, "kind": both}
            for shown in (0, 1):
                svc.state.shown = shown
                svc._log_choice("selected")
            rows = keep_order._rows(Path(folder) / "removal-choices.jsonl")
            self.assertEqual([row["kind"] for row in rows], [keep_order.LINE, both])
            self.assertEqual(keep_order.arrange(["RORem", "LaMa"], [rows[0]] * 3, [], both).order, [0, 1])
            card = SimpleNamespace(ws=SimpleNamespace(mode="remove"), bar=SimpleNamespace(profile=Path(folder), service=svc))
            review = canvas_results._review(card, {"variationSet": "batch"})
            review.set(1, "LaMa", 5, "")
            review.set(2, "RORem", 2, "")
            review.save()
            found = {item["method"]: item["kind"] for item in keep_order._ratings(Path(folder) / canvas_results.REVIEWS)}
            self.assertEqual(found, {"LaMa": keep_order.LINE, "RORem": both})

    def test_more_goes_on_with_the_line_or_with_all_of_it(self):
        lines = [SimpleNamespace(line=True, label="LaMa"), SimpleNamespace(line=True, label="RORem")]
        more = {"more": True, "layers": lines}
        self.assertEqual(self.job(ROREM_ID, self.found(True), automatic=True, **more)[3], [(ROREM_ID, "line")])
        self.assertEqual(self.job(ROREM_ID, self.found(True), automatic=True, allPainted=True, **more)[3], [(ROREM_ID, "all")])
        # One method picked by hand, + More without a menu: the line first, and from then on all that was painted.
        whole = SimpleNamespace(line=False, label="RORem")
        self.assertEqual(self.job(ROREM_ID, self.found(True), **more)[3], [(ROREM_ID, "all")])
        self.assertEqual(self.job(ROREM_ID, self.found(True), more=True, layers=[lines[0], whole], added=[1])[3], [(ROREM_ID, "all")])
        # Automatic: what + More added last, else what the first result took.
        for layers, added, taken in (([*lines, whole], [2], "all"), ([*lines, whole, lines[0]], [2, 3], "line"),
                                     ([lines[0], whole], None, "line"), ([whole, lines[0]], None, "all")):
            with self.subTest(layers=[layer.line for layer in layers], added=added):
                again = {"more": True, "layers": layers, "added": added, "automatic": True}
                self.assertEqual(self.job(ROREM_ID, self.found(False), **again)[3], [(ROREM_ID, taken)])
                for asked, what in ((True, "all"), (False, "line")):  # and both can be had at any time
                    self.assertEqual(self.job(ROREM_ID, self.found(False, False), allPainted=asked, **again)[3], [(ROREM_ID, what)])

    def test_the_words_say_which_is_which(self):
        self.assertEqual(LINE_OR_ALL(1, 2), "Result 1 takes out only the thin line. The other takes all you painted over.")
        self.assertEqual(LINE_OR_ALL(2, 3), "Result 2 takes out only the thin line. The others take all you painted over.")


class MoreTests(unittest.TestCase):
    """+ More has the way back to everything that was painted."""

    def test_both_ways_stay_open(self):
        """After one try at all of it the entry was gone, and each method took the line again: a dead end where the program
        had guessed wrong."""
        ids = {"RORem": ROREM_ID, "LaMa": LAMA_ID, "FLUX 3": FLUX3_KLEIN_ID, "Banana": "cloud:banana", "other": None}
        lines = [SimpleNamespace(line=True, label="LaMa"), SimpleNamespace(line=True, label="RORem")]
        whole = [SimpleNamespace(line=False, label="FLUX 3"), SimpleNamespace(line=False, label="RORem")]
        all_, alone = canvas_dropdown.ALL_PAINTED, canvas_dropdown.LINE_ALONE
        self.assertEqual(canvas_dropdown.painted_ways(ids, lines), [(all_, FLUX3_KLEIN_ID, True), (alone, ROREM_ID, False)])
        self.assertEqual(canvas_dropdown.painted_ways(ids, [*lines, whole[0]])[0], (all_, ROREM_ID, True), "another one that rated well")
        for layers in ([*lines, *whole], [*whole, *lines], [*lines, *whole, *whole]):
            self.assertEqual([words for words, _method, _whole in canvas_dropdown.painted_ways(ids, layers)], [all_, alone])
        self.assertEqual(canvas_dropdown.painted_ways(ids, whole), [], "no line was found")
        self.assertEqual(canvas_dropdown.painted_ways(ids, []), [])
        self.assertEqual(canvas_dropdown.painted_ways({"Banana": "cloud:banana"}, lines), [])

    def test_it_asks_for_all_that_was_painted(self):
        for asked, sent in (({"all_painted": True}, True), ({"all_painted": False}, False), ({}, None)):
            service = Mock(layers=[1], _choice_kind="fill")
            service.busy.return_value = False
            service.made_on.return_value = None
            service.app_for.return_value.settings.remote_fibo = True
            bar = SimpleNamespace(service=service, _model_ids={"RORem": ROREM_ID}, remove_cast=Mock(), refresher=SimpleNamespace(get=dict),
                                  watcher=SimpleNamespace(snapshot=lambda: {"connected": True, "documentKey": "a", "selection": [1, 1, 2, 2]}),
                                  _say=Mock())
            ws = SimpleNamespace(bar=bar, active=True, pending=False, mode="remove", document_key="a", notice=Mock(), sync=Mock())
            canvas_submit.add_repair(ws, ROREM_ID, **asked)
            self.assertEqual(service.start.call_args.args[1].get("allPainted"), sent)


if __name__ == "__main__":
    unittest.main()
