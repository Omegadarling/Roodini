# SPDX-License-Identifier: Apache-2.0
"""0.57, a removal after the fourth round: what stands beside the marking stays to the pixel, the shade under a lying thing goes, the word for
blurry goes by the look, and what + More and the next removal begin with."""

import sys
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(Path(__file__).resolve().parent)]

import test_auto_removal as auto  # noqa: E402
import test_v57_reach as marks  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    beside,
    blur,
    canvas_dropdown,
    canvas_save,
    left_out,
    names,
    newcomer,
    reach,
    removal_plan,
    removal_table,
    shade,
    sharpness,
    strokes,
)
from roodini_photocraft.bridge import PCImage, PhotoCraftBridge  # noqa: E402
from roodini_photocraft.pictures import Picture  # noqa: E402
from roodini_photocraft.removal_advice import TEXTURE_REMOVAL  # noqa: E402
from roodini_photocraft.service import Service, _looks_soft  # noqa: E402

from roodini.remote_models import (  # noqa: E402
    FLUX3_KLEIN_ID,
    IDEOGRAM46_BF16_ID,
    IDEOGRAM46_INT8_ID,
    LAMA_ID,
    QWEN21_LIGHTNING_ID,
    ROREM_ID,
)

PHOTO, box = marks.PHOTO, marks.box
YARD = {"name": "yard.jpg", "width": PHOTO[0], "height": PHOTO[1]}


class WhatStays(unittest.TestCase):
    """The red edge of his car's tail light was washed out in every result, also after he had taken the car out with the minus."""

    CAR, BOTH = box((300, 400, 699, 800)), box((690, 300, 1100, 700))  # Select had drawn the container 10 px into the car

    def setUp(self):
        self.photo = Image.new("RGBA", PHOTO, "gray")

    def image(self, marked, stays):
        return PCImage(Mock(), "yard.jpg", 0, _snapshot=(1, self.photo, marked), exact=marked, stays=stays)

    def test_not_one_pixel_of_the_car(self):
        shown = PhotoCraftBridge.removal_border(self.image(self.BOTH, self.CAR), self.BOTH)
        self.assertEqual(ImageChops.darker(shown, self.CAR).getextrema()[1], 0)
        self.assertEqual(shown.getpixel((700, 500)), 255, "right beside it the container goes")
        self.assertGreater(marks.past(shown, 900, 700), 2, "elsewhere it has its border")
        own = PhotoCraftBridge.prepare_removal_mask(PhotoCraftBridge, PHOTO, self.BOTH.tobytes(), self.image(self.BOTH, self.CAR), own=(24, 24))
        self.assertEqual(ImageChops.darker(Image.frombytes("L", PHOTO, own), self.CAR).getextrema()[1], 0, "with a border of one's own too")

    def test_a_crop_of_it_is_the_same(self):
        image, crop = self.image(self.BOTH, self.CAR), (500, 200, 1300, 900)
        part = PhotoCraftBridge.removal_border(image, self.BOTH.crop(crop), crop[:2])
        self.assertEqual(ImageChops.darker(part, self.CAR.crop(crop)).getextrema()[1], 0)

    def test_what_is_marked_goes_all_the_same(self):
        """Only along the edge of something thick two outlines may run over each other: deeper in, and in a leash, the marking counts."""
        deep = box((600, 400, 1100, 800))
        kept = left_out.sparing(deep, box((300, 400, 700, 800)), deep)
        self.assertEqual((kept.getpixel((605, 600)), kept.getpixel((680, 600))), (0, 255))
        faint = Image.composite(Image.new("L", PHOTO, 150), deep, box((560, 420, 640, 500)))  # a light of the car, half marked along with it
        self.assertEqual(left_out.sparing(faint, box((300, 400, 700, 800)), faint).getpixel((630, 460)), 0)
        leash = marks.strokes((12, [(300, 300), (900, 330)]))
        self.assertIsNone(ImageChops.difference(left_out.sparing(leash, box((300, 200, 500, 500)), leash), leash).getbbox())
        self.assertIs(left_out.sparing(leash, None, leash), leash)

    def test_the_line_where_two_things_meet_goes_with_the_marked_one(self):
        """A blue line stood along the car. Behind the rim of a glass vase, stems as green as the marked leaf stay."""
        photo = Image.new("RGB", PHOTO, (150, 150, 150))
        draw = ImageDraw.Draw(photo)
        draw.rectangle((699, 300, 1100, 799), fill=(20, 60, 170))  # its color reaches one pixel into the car's outline
        draw.rectangle((698, 300, 698, 500), fill=(20, 60, 170))
        draw.rectangle((697, 600, 698, 700), fill=(150, 150, 150))
        draw.rectangle((699, 600, 699, 700), fill=(150, 150, 150))  # here the car's own edge is clean
        draw.rectangle((698, 600, 698, 700), fill=(20, 60, 170))  # and something blue lies behind it
        container = box((700, 300, 1100, 799))
        kept = left_out.without_its_rim(photo, self.CAR, container)
        self.assertEqual([kept.getpixel((x, 450)) > 127 for x in (696, 697, 698, 699)], [True, True, False, False])
        self.assertEqual([kept.getpixel((x, 650)) for x in (697, 698, 699)], [255, 255, 255])
        flat = Image.new("RGB", PHOTO, (150, 150, 150))
        self.assertIsNone(ImageChops.difference(left_out.without_its_rim(flat, self.CAR, container), self.CAR).getbbox())

    def test_the_minus_is_remembered_with_the_selection_it_left(self):
        known, first = left_out.LeftOut(), box((500, 300, 1100, 700))
        left = ImageChops.subtract(first, self.CAR)
        known.note(YARD, "new", None, first, first)
        self.assertIsNone(known.of("yard.jpg", first))
        known.note(YARD, "subtract", first, left, self.CAR)
        self.assertEqual(known.of("yard.jpg", left).getpixel((350, 600)), 255, "all of the car, not only what had been marked of it")
        self.assertIsNone(known.of("yard.jpg", first), "an Undo brings the selection before it back")
        self.assertIsNone(known.of("street.jpg", left))
        self.assertIsNotNone(known.of("yard.jpg", ImageChops.lighter(left, box((1100, 300, 1120, 320)))), "a dab of paint is no other selection")
        again = ImageChops.lighter(left, self.CAR)
        known.note(YARD, "add", left, again, self.CAR)
        self.assertIsNone(known.of("yard.jpg", again), "wanted after all")
        known.note(YARD, "new", None, box((100, 100, 200, 200)), None)
        self.assertIsNone(known.of("yard.jpg", box((100, 100, 200, 200))))

    def test_what_the_eraser_took_off_an_outline(self):
        known, container = left_out.LeftOut(), box((500, 300, 1100, 700))
        rubbed = ImageChops.subtract(container, box((500, 300, 530, 700)))
        away = known.of("yard.jpg", rubbed, container)
        self.assertEqual((away.getpixel((515, 500)), away.getpixel((800, 500))), (255, 0))
        self.assertIsNone(known.of("yard.jpg", ImageChops.subtract(container, box((500, 300, 501, 700))), container), "the edge of a brush")

    def test_a_pick_with_the_minus_tells_it(self):
        """Through ``Selection.run``'s own words for a pick: what it found, what there was, what is left."""
        import inspect

        from roodini_photocraft.selection import Selection

        said = inspect.getsource(Selection.run)
        self.assertLess(said.index("was = selected or kept(doc)"), said.index("self.remember_import("), "before the new mask takes its place")
        self.assertIn("self._note_left_out(doc, operation, was, known_mask, found)", said)


class TheEraser(unittest.TestCase):
    """Painted with the brush and rubbed out again (Windows, where the way of the pointer is known)."""

    def rig(self):
        ws = SimpleNamespace(bar=SimpleNamespace(service=SimpleNamespace(bridge=SimpleNamespace(), lent=SimpleNamespace(use="subtract")),
                                                 tether=SimpleNamespace(hand=lambda: self.hand, down=lambda *_: False),
                                                 watcher=SimpleNamespace(looks_since=lambda _at: True)))
        self.hand = SimpleNamespace(ways=())
        made = strokes.Strokes(ws)
        made._stroke = lambda way, _pc, _still, use="": way if use == "subtract" else None
        return made, ws.bar.service.bridge

    def pc(self, *history, selection=(1, 1, 5, 5)):
        return {"document": {"index": 0, "name": "yard.jpg", "width": PHOTO[0], "height": PHOTO[1]}, "history": list(history), "selection": selection,
                "documentKey": "k", "view": {"zoom": 1, "center": (0, 0), "canvas": (0, 0, 9, 9)}}

    def test_its_strokes_stay_as_they_are_until_another_selection_begins(self):
        rig, bridge = self.rig()
        way = SimpleNamespace(ended=1.0, points=((400.0, 300.0), (400.0, 600.0)), size=40.0)
        with patch.object(strokes, "area_label", return_value="4%"):
            rig.look(self.pc("Open", "Selection Brush"))
            self.hand.ways = (way,)
            rig.look(self.pc("Open", "Selection Brush", "Selection Brush"))
            name, kept = bridge.rubbed
            self.assertEqual((name[0], kept), ("yard.jpg", (way,)))
            mask = left_out.rubbed(kept, PHOTO)
            self.assertEqual((mask.size, mask.getpixel((400, 450)), mask.getpixel((460, 450))), (PHOTO, 255, 0))
            rig.look(self.pc("Open", "Selection Brush", "Selection Brush", strokes.LOADED))
            self.assertEqual(bridge.rubbed[1], ())
            self.hand.ways = (way, SimpleNamespace(ended=2.0, points=way.points, size=40.0))
            rig.look(self.pc("Open"))
            self.assertEqual(len(bridge.rubbed[1]), 1)
            rig.look(self.pc("Open", "Deselect", selection=None))
        self.assertEqual(bridge.rubbed[1], ())
        self.assertIsNone(left_out.rubbed((), PHOTO))


class WhoStandsInFront(unittest.TestCase):
    """``Beside.stays``: the car before the container, and not the sofa behind the table."""

    def look(self, marked, *things, size=(600, 400)):
        photo = Image.effect_noise(size, 90).convert("RGB")

        def segment(view, _words):
            self.asked += 1
            at = self.seen.box
            return [thing.crop(at).resize(view.size) for thing in things]

        self.asked = 0
        self.seen = beside.Beside(photo, marked, segment)
        return self.seen.stays()

    def shape(self, *boxes, size=(600, 400), out=()):
        mask = Image.new("L", size)
        for one in boxes:
            ImageDraw.Draw(mask).rectangle(one, fill=255)
        for one in out:
            ImageDraw.Draw(mask).rectangle(one, fill=0)
        return mask

    def test_the_one_with_a_piece_missing_is_behind(self):
        man = self.shape((280, 60, 330, 380))
        boat = self.shape((150, 180, 480, 300), out=[(280, 60, 330, 380)])
        self.assertEqual(self.look(boat, man).getpixel((300, 250)), 255, "he stays")
        self.assertIsNone(self.look(man, boat), "the boat behind him has his rim on it")
        self.assertEqual(self.asked, 1)

    def test_what_it_stands_on_and_what_is_far_away_are_not_meant(self):
        cup = self.shape((250, 100, 350, 200))
        self.assertIsNone(self.look(cup, self.shape((0, 201, 599, 260))), "the table under it has its shade")
        self.assertIsNone(self.look(cup, self.shape((400, 100, 500, 200))))
        self.assertIsNone(self.look(cup, cup))
        self.assertEqual(self.look(cup, self.shape((351, 80, 470, 200))).getpixel((400, 150)), 255, "a larger one right beside it")
        bottle = self.shape((290, 60, 310, 230))
        notched = ImageChops.subtract(cup, bottle)
        self.assertEqual(self.look(notched, bottle).getpixel((300, 150)), 255, "a small thing before it")

    def test_crumbs_of_its_outline_in_the_marked_thing_are_not_it(self):
        """A piece of the chair's arm stayed in the air: the outline of the bowl before it had a crumb there."""
        chair = self.shape((200, 50, 320, 250))
        bowl = self.shape((321, 150, 460, 300), (312, 100, 320, 130), (315, 200, 320, 220))  # the last one is its own edge
        stays = self.look(chair, bowl)
        self.assertEqual([stays.getpixel(spot) for spot in ((316, 115), (317, 210), (400, 200), (322, 151))], [0, 255, 255, 255])

    def service(self, marked, outline, segment, **more):
        svc = Service.__new__(Service)
        svc.app, svc.state = Mock(), auto.JobState(state="running")
        svc._cast_words = svc._cast_missed = ""
        photo = Image.effect_noise(PHOTO, 90).convert("RGBA")
        image = PCImage(Mock(), "yard.jpg", 0, _snapshot=(1, photo, marked))
        svc.bridge = SimpleNamespace(_snapshot=lambda _image: (photo, image.widened or marked))
        svc.app_for, svc._may_start = lambda _tool: svc.app, lambda *_a: False
        self.questions = Mock(return_value=(None, segment))
        svc.selection = SimpleNamespace(outlined=lambda *_a: outline, left_out=left_out.LeftOut(), model=SimpleNamespace(questions=self.questions))
        for name, value in more.items():
            setattr(svc, name, value)
        return svc, image

    def test_the_removal_knows_it_and_the_shadow_stops_there(self):
        container, car = box((700, 300, 1100, 700), (640, 500, 700, 520)), box((300, 400, 699, 800))

        def segment(view, _words):
            left, top, right, bottom = beside.Beside(Image.new("RGB", PHOTO), container, None).box
            return [car.crop((left, top, right, bottom)).resize(view.size)]

        svc, image = self.service(container, container, segment)
        image.widened = ImageChops.lighter(container, box((600, 650, 1100, 760)))  # a shadow that was found reaches over the car
        svc._leave_beside(image, svc.app, removal_plan.AUTO_REMOVAL)
        self.assertEqual((image.widened.getpixel((650, 700)), image.widened.getpixel((900, 740))), (0, 255))
        self.assertEqual(self.questions.call_args.args[2], left_out.WAIT)
        self.assertIs(image.things[0], container, "the look at the results need not ask about the photo again")
        again = newcomer.Newcomers(Image.new("RGB", PHOTO), container, container, Mock(side_effect=AssertionError), image.things[1])
        self.assertTrue(again._others())

    def test_nobody_is_asked_of_paint_of_a_plain_place_or_while_the_computer_is_busy(self):
        marked = box((700, 300, 1100, 700))
        for name, outline, missed, photo in (("paint", None, "", None), ("busy", marked, "busy", None), ("plain", marked, "", Image.new("RGBA", PHOTO, "gray"))):
            with self.subTest(name):
                svc, image = self.service(marked, outline, Mock(), _cast_missed=missed)
                if photo is not None:
                    svc.bridge = SimpleNamespace(_snapshot=lambda _image, photo=photo: (photo, marked))
                svc._leave_beside(image, svc.app, removal_plan.AUTO_REMOVAL)
                self.questions.assert_not_called()
                self.assertIsNone(image.stays)

    def test_what_was_rubbed_out_of_paint_stays_too(self):
        svc, image = self.service(box((700, 300, 1100, 700)), None, Mock())
        svc.bridge.rubbed = ("yard.jpg", *PHOTO), (strokes.Stroke(((680.0, 320.0), (680.0, 680.0)), 40.0),)
        svc._leave_beside(image, svc.app, removal_plan.AUTO_REMOVAL)
        self.assertEqual(image.stays.getpixel((680, 500)), 255)
        svc.bridge.rubbed = ("street.jpg", *PHOTO), svc.bridge.rubbed[1]
        image.stays = None
        svc._leave_beside(image, svc.app, removal_plan.AUTO_REMOVAL)
        self.assertIsNone(image.stays)

    def test_the_minus_holds_when_nobody_answers(self):
        marked, car = box((700, 300, 1100, 700)), box((300, 400, 699, 800))
        svc, image = self.service(marked, marked, Mock())
        svc.selection.model.questions.side_effect = RuntimeError("timed out")
        svc.selection.left_out.note({"name": "yard.jpg", "width": PHOTO[0], "height": PHOTO[1]}, "subtract", None, marked, car)
        image.widened = ImageChops.lighter(marked, box((600, 650, 1100, 760)))
        svc._leave_beside(image, svc.app, removal_plan.AUTO_REMOVAL)
        self.assertEqual((image.stays.getpixel((500, 600)), image.widened.getpixel((650, 700)), image.widened.getpixel((900, 740))), (255, 0, 255))

    def test_it_never_costs_a_removal(self):
        svc, image = self.service(box((700, 300, 1100, 700)), box((700, 300, 1100, 700)), Mock(side_effect=RuntimeError("no")))
        svc._leave_beside(image, svc.app, removal_plan.AUTO_REMOVAL)
        self.assertIsNone(image.stays)


class TheShadeOfAThingThatLies(unittest.TestCase):
    """A green stump stayed beside the vase: the dark shade under the stem of a fallen tulip, green from the leaves above it."""

    STEM = (300, 400, 900, 440)

    def scene(self, shade_colour):
        picture = marks.carpet()
        dark = Image.new("L", PHOTO)
        ImageDraw.Draw(dark).rectangle((300, 420, 900, 462), fill=235)
        picture = Image.composite(Image.new("RGB", PHOTO, shade_colour), picture, dark.filter(ImageFilter.GaussianBlur(9)))
        ImageDraw.Draw(picture).rectangle(self.STEM, fill=(70, 130, 50))
        ImageDraw.Draw(picture).ellipse((860, 380, 1100, 700), fill=(200, 40, 30))
        return picture, ImageChops.lighter(box(self.STEM), self.flower())

    @staticmethod
    def flower():
        mask = Image.new("L", PHOTO)
        ImageDraw.Draw(mask).ellipse((860, 380, 1100, 700), fill=255)
        return mask

    def test_green_shade_under_something_green(self):
        picture, tulip = self.scene((22, 46, 8))
        found = shade.find(picture, tulip, lies=True)
        self.assertGreater(found.getpixel((600, 452)), 200)
        self.assertLess(found.getpixel((600, 520)), 20)
        foot = shade.find(picture, tulip)
        self.assertTrue(foot is None or foot.getpixel((600, 452)) < 20, "only at the foot, where nobody knows who stands before it")

    def test_no_crumb_of_it_stays_where_the_outline_turns(self):
        """A gray spot lay on the table between the stem and the flower: two pieces of the shade were found, and not what lay between them."""
        ground, dark = Image.new("RGB", (480, 320), (200, 200, 200)), box((100, 150, 400, 200), size=(480, 320))
        ground.paste((110, 110, 110), mask=dark)
        solid = box((100, 100, 400, 150), size=dark.size)
        pieces = box((100, 150, 220, 200), (260, 150, 400, 200), size=dark.size)
        found = shade._with_bays(ground, pieces, solid, 32)
        self.assertEqual((found.getpixel((240, 180)), found.getpixel((240, 230))), (255, 0))
        ground.paste((205, 205, 205), (221, 150, 260, 201))  # something light lies there
        self.assertEqual(shade._with_bays(ground, pieces, solid, 32).getpixel((240, 180)), 0)

    def test_another_colour_is_another_thing(self):
        picture, tulip = self.scene((20, 20, 90))
        found = shade.find(picture, tulip, lies=True)
        self.assertTrue(found is None or found.getpixel((600, 452)) < 20)

    def test_the_soft_edge_of_the_thing_itself_is_no_shade(self):
        picture = marks.carpet()
        ImageDraw.Draw(picture).rectangle((400, 400, 700, 700), fill=(190, 20, 30))
        self.assertIsNone(shade.find(picture.filter(ImageFilter.GaussianBlur(2)), box((400, 400, 700, 700)), lies=True))


class HowItLooks(unittest.TestCase):
    """"A bit blurry" stood on every picture of a cat that looked sharp, and not on a smear."""

    HOLE = box((600, 350, 900, 650))

    @classmethod
    def setUpClass(cls):
        cls.fine = Image.effect_noise(PHOTO, 60).filter(ImageFilter.GaussianBlur(0.7)).convert("RGB")
        cls.soft = Image.effect_noise((PHOTO[0] // 8, PHOTO[1] // 8), 90).resize(PHOTO, Image.Resampling.BICUBIC).convert("RGB")

    def drawn(self, photo, share):
        small = photo.resize(tuple(round(side * share) for side in PHOTO), Image.Resampling.BICUBIC)
        return Image.composite(small.resize(PHOTO, Image.Resampling.BICUBIC), photo, self.HOLE)

    def word(self, photo, after, share=None):
        return blur.word(photo, after, self.HOLE, share)

    def test_it_goes_by_what_lies_around_it(self):
        self.assertEqual(self.word(self.fine, self.drawn(self.fine, 0.35), 0.35), sharpness.VERY_SOFT)
        self.assertEqual(self.word(self.soft, self.drawn(self.soft, 0.35), 0.35), "", "the photo is as soft itself")
        self.assertEqual(self.word(self.fine, self.fine, 1.0), "")
        flat = Image.new("RGB", PHOTO, (120, 140, 150))
        self.assertEqual(self.word(flat, flat, 0.3), "", "a wall")
        self.assertEqual(blur.word(self.fine, self.drawn(self.fine, 0.35), Image.new("L", PHOTO, 255), 0.35), sharpness.VERY_SOFT, "all of the photo")

    def test_a_smear_is_one_whoever_drew_it(self):
        smear = Image.composite(self.fine.filter(ImageFilter.GaussianBlur(9)), self.fine, self.HOLE)
        for share in (None, 1.0):
            self.assertEqual(self.word(self.fine, smear, share), sharpness.VERY_SOFT)
        water = Image.composite(Image.new("RGB", PHOTO, (30, 60, 90)), self.fine, self.HOLE)
        self.assertEqual(self.word(self.fine, water), "", "another thing may be as smooth as it likes")

    def test_a_result_as_the_job_has_it(self):
        smear = self.fine.filter(ImageFilter.GaussianBlur(9)).convert("RGBA")
        layer = auto.staged(smear.resize(auto.SIZE), Image.new("L", auto.SIZE, 255))
        layer.origin, layer.rgba, layer.mask, layer.mask_kind = auto.Rect(0, 0, *PHOTO), smear.tobytes(), None, "selection"
        self.assertEqual(blur.of(self.fine.convert("RGBA"), layer, self.HOLE), sharpness.VERY_SOFT)
        layer.mask_kind, layer.mask = "pixels", self.HOLE.tobytes()
        self.assertEqual(blur.of(self.fine.convert("RGBA"), layer), sharpness.VERY_SOFT)
        svc = Service.__new__(Service)
        svc.app, svc.bridge = Mock(), Mock()
        image = PCImage(svc.bridge, "cat.jpg", 0, _snapshot=(1, self.fine.convert("RGBA"), self.HOLE))
        svc._see_how_sharp(image, [layer, "no layer"])
        self.assertEqual(layer.looks, sharpness.VERY_SOFT)
        layer.looks = image._snapshot = None
        svc._see_how_sharp(image, [layer])
        self.assertIsNone(layer.looks)
        self.assertEqual(svc.bridge.mock_calls, [], "the picture may be closed by now, or another one be in front")

    def test_a_large_photo_takes_no_time(self):
        size = (6000, 4000)
        photo = self.fine.resize(size)
        hole = box((400, 400, 5600, 3600), size=size)
        began = time.process_time()
        self.assertEqual(blur.word(photo, photo.filter(ImageFilter.GaussianBlur(12)), hole, 0.3, reach.unit(size)), sharpness.VERY_SOFT)
        self.assertLess(time.process_time() - began, 12)
        self.assertLessEqual(len(blur._windows(hole)), blur.WINDOWS)

    def test_the_words_on_the_card(self):
        self.assertEqual(sharpness.caption("FIBO", 0.81, ""), "FIBO")
        self.assertEqual(sharpness.caption("LaMa", 1.0, sharpness.VERY_SOFT), "LaMa · blurry")
        self.assertEqual(sharpness.caption("FIBO", 0.81), "FIBO · a bit blurry", "nobody has looked")
        self.assertEqual(sharpness.figure(0.81), "81%", "it stays in the hint")


class TheCard(unittest.TestCase):
    def test_the_small_picture_says_how_it_looks_and_its_hint_what_it_was_drawn_at(self):
        import test_canvas_results as results
        from roodini_photocraft import canvas_results, ui

        fixture = results.ReviewTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        for layer, drawn, looks in zip(fixture.service.layers, (0.81, 1.0, 0.81), ("", sharpness.VERY_SOFT, None), strict=True):
            layer.drawn, layer.looks = drawn, looks
        review = canvas_results.results(fixture.card).__self__
        self.assertEqual(review.title.cget("text"), "Method 1")
        thumbs = [w for w in review.strip.winfo_children() if isinstance(w, tk.Canvas)]
        said = [[thumb.itemcget(i, "text") for i in thumb.find_withtag("drawn") if thumb.type(i) == "text"] for thumb in thumbs]
        self.assertEqual(said, [[], ["blurry"], ["a bit blurry"]])
        self.assertIn("drawn at 81%", ui.tip_of(thumbs[0]))


class TheMenu(unittest.TestCase):
    """+ More was a list of names nobody knew."""

    OFFERS = [("Qwen", QWEN21_LIGHTNING_ID, False), ("LaMa", LAMA_ID, False), ("Patch", TEXTURE_REMOVAL, False),
              ("FLUX 3 Klein", FLUX3_KLEIN_ID, True), ("RORem", ROREM_ID, True)]

    def service(self, *labels, shown=0, **more):
        layers = [SimpleNamespace(label=label) for label in labels]
        return SimpleNamespace(layers=layers, state=SimpleNamespace(snapshot=lambda: {"shown": shown}), _removal_share=0.08, **more)

    def said(self, service, offers=None):
        return [(words, offer[1]) for words, offer in canvas_dropdown.tries(service, offers or self.OFFERS)]

    def test_the_same_way_again_and_one_that_was_not_tried(self):
        self.assertEqual(self.said(self.service("FLUX 3", "RORem")),
                         [(canvas_dropdown.ANOTHER, FLUX3_KLEIN_ID), (canvas_dropdown.ANOTHER_WAY, QWEN21_LIGHTNING_ID)])

    def test_rorem_makes_the_same_picture_again(self):
        self.assertEqual(self.said(self.service("FLUX 3", "RORem", shown=1)), [(canvas_dropdown.ANOTHER, QWEN21_LIGHTNING_ID)])

    def test_no_other_way_where_none_suits(self):
        offers = [offer for offer in self.OFFERS if offer[1] != QWEN21_LIGHTNING_ID]
        self.assertEqual(self.said(self.service("FLUX 3", "RORem"), offers), [(canvas_dropdown.ANOTHER, FLUX3_KLEIN_ID)], "LaMa is for small things")
        failed = self.service("FLUX 3", "RORem", _gave_nothing=frozenset({"Qwen"}))
        self.assertEqual(self.said(failed), [(canvas_dropdown.ANOTHER, FLUX3_KLEIN_ID)])
        # Both sizes of Ideogram draw the same picture.
        pair = [("Ideogram 4.6", IDEOGRAM46_INT8_ID, True), ("Ideogram 4.6 large", IDEOGRAM46_BF16_ID, True)]
        self.assertEqual(self.said(self.service("Ideogram"), pair), [(canvas_dropdown.ANOTHER, IDEOGRAM46_INT8_ID)])

    def test_it_says_again_only_at_the_very_one(self):
        from roodini_photocraft import canvas_widgets

        pair = {"Ideogram 4.6": IDEOGRAM46_INT8_ID, "Ideogram 4.6 large": IDEOGRAM46_BF16_ID}
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        service = self.service("Ideogram", _removal_thin=False, _plain_around=None, busy=lambda: False)
        service.layers[0].method = IDEOGRAM46_BF16_ID
        bar = SimpleNamespace(service=service, _model_ids=pair, gui_hidden=False, fonts=SimpleNamespace(body=None, small=None))
        ws = SimpleNamespace(bar=bar, active=True, mode="remove", pending=False, add_repair=Mock(), notice=Mock())
        menus = []
        with patch.object(canvas_widgets, "popup", side_effect=lambda _button, menu, **_: menus.append(menu)), \
                patch.object(names, "computers", return_value={}):
            canvas_dropdown.more_methods(ws, tk.Button(root))
        said = [menus[0].entrycget(i, "label") for i in range(menus[0].index("end") + 1) if menus[0].type(i) == "command"]
        self.assertEqual([("large" in words, "again" in words) for words in said if "Ideogram" in words], [(False, False), (True, True)])
        menus[0].invoke(0)
        ws.add_repair.assert_called_once_with(IDEOGRAM46_BF16_ID)

    def test_a_line_goes_on_as_it_did(self):
        svc = self.service("LaMa", "FLUX 3", shown=1, _takes_line=lambda *_a: True)
        svc.layers[0].line = True
        self.assertEqual([words for words, _method in self.said(svc)], [canvas_dropdown.ANOTHER])

    def test_no_name_promises_the_photos_own_size(self):
        for table in (names.REMOVE, names.GENERATE, names.REMOVES_IN_EDIT):
            self.assertFalse([name for name in table.values() if "full size" in name])


class TheWayThatWasKept(unittest.TestCase):
    """He had kept the feathers Ideogram drew. Going over one soft spot he got LaMa and RORem, both softer."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.profile = Path(folder.name)
        pinned = patch.object(removal_table, "SIZES", auto.TABLE)
        pinned.start()
        self.addCleanup(pinned.stop)

    def run_auto(self, way):
        results = {ROREM_ID: auto.wall(), QWEN21_LIGHTNING_ID: auto.wall(), LAMA_ID: auto.wall()}
        svc = auto.service(self.profile, results)
        svc.pictures = SimpleNamespace(find=lambda _image: Picture("bird.jpg", keeps=[SimpleNamespace(way=way, undone=False)]))
        layers = svc._remove(PCImage(svc.bridge, "bird.jpg", 0), {"removal": removal_plan.AUTO_REMOVAL}, 7, 1)
        return [layer.label for layer in layers], [layer.method for layer in layers], len(svc.calls)

    def test_the_next_removal_begins_with_it(self):
        self.assertEqual(self.run_auto(""), (["RORem", "Qwen"], [ROREM_ID, QWEN21_LIGHTNING_ID], 2))
        self.assertEqual(self.run_auto(QWEN21_LIGHTNING_ID), (["Qwen", "RORem"], [QWEN21_LIGHTNING_ID, ROREM_ID], 2))
        self.assertEqual(self.run_auto("gone")[0], ["RORem", "Qwen"], "it is not here any more")

    def test_one_for_small_things_is_not_taken_for_a_large_one(self):
        svc = Service.__new__(Service)
        svc.pictures = SimpleNamespace(find=lambda _image: Picture("bird.jpg", keeps=[SimpleNamespace(way=LAMA_ID, undone=False)]))
        image = PCImage(Mock(), "bird.jpg", 0)
        with patch.object(removal_table, "SIZES", ((0.01, (("lama", 1),)), (1.01, (("rorem", 2),)))):
            self.assertEqual([svc._kept_way(image, share, {LAMA_ID, ROREM_ID}) for share in (0.005, 0.3)], [LAMA_ID, ""])

    def test_it_takes_the_place_of_its_family(self):
        plan = [(FLUX3_KLEIN_ID, 1), (IDEOGRAM46_INT8_ID, 1), (ROREM_ID, 2)]
        self.assertEqual(removal_plan.beginning(IDEOGRAM46_BF16_ID, plan), [(IDEOGRAM46_BF16_ID, 1), (FLUX3_KLEIN_ID, 1), (ROREM_ID, 2)])


class SoftSpots(unittest.TestCase):
    """He was warned of blur and not told what helps."""

    def test_which_results_have_some(self):
        sharpens = IDEOGRAM46_INT8_ID
        for drawn, looks, method, soft in ((0.41, "", sharpens, True), (1.0, sharpness.VERY_SOFT, IDEOGRAM46_BF16_ID, True), (0.9, "", sharpens, False),
                                           (None, None, sharpens, False), (0.41, "", "", False), (0.41, "", FLUX3_KLEIN_ID, False)):
            self.assertIs(_looks_soft(SimpleNamespace(drawn=drawn, looks=looks, method=method)), soft)

    def test_the_line_after_a_keep_says_once_what_helps(self):
        who, said = Picture("bird.jpg", "C:/bird.jpg"), []
        ws = SimpleNamespace(bar=SimpleNamespace(service=SimpleNamespace(state=SimpleNamespace(snapshot=lambda: {}))))
        keep = SimpleNamespace(soft=True, saved="", untouched=True)
        with patch.multiple(canvas_save, _last_keep=lambda _ws: keep, _of_keep=lambda _keep: who, _put=lambda _ws, told: said.append(told["text"]),
                            is_sample=lambda _doc: False), patch.object(canvas_save.guide_card, "tour_is_due", return_value=False):
            canvas_save.kept(ws)
            canvas_save.kept(ws)
        self.assertIn(canvas_save.SOFT_SPOTS, said[0])
        self.assertIn(canvas_save.UNCHANGED, said[0])
        self.assertNotIn(canvas_save.SOFT_SPOTS, said[1])

    def test_the_hint_before_it_says_so_too_where_it_is_true(self):
        app = Mock(catalog=[SimpleNamespace(id=method, arch="flux", template="") for method in (FLUX3_KLEIN_ID, IDEOGRAM46_INT8_ID)])
        app.settings.remote_fibo, app.profile_for = True, lambda _spec: "sdxl"
        pc = {"document": {"width": 6000, "height": 4000}, "selection": [900, 900, 4000, 2500]}
        with patch.object(sharpness, "_sharpest", return_value=0.41):
            tips = [sharpness.removal_line(app, pc, methods, "3")[1] for methods in ((FLUX3_KLEIN_ID, IDEOGRAM46_INT8_ID), (FLUX3_KLEIN_ID,))]
        self.assertEqual([("41%" in tip, "Ideogram" in tip) for tip in tips], [(True, True), (True, False)])


if __name__ == "__main__":
    unittest.main()
