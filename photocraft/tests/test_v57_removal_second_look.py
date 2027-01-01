# SPDX-License-Identifier: Apache-2.0
"""0.57, a removal, looked at by somebody who had not built it: paint that comes back over what was rubbed out, how many results come when a way
was kept, the painter that invents things, and a Keep that was undone."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageChops, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(Path(__file__).resolve().parent)]

import test_auto_removal as auto  # noqa: E402
import test_look_back as looking  # noqa: E402
import test_newcomer as yards  # noqa: E402
import test_v57_beside_and_blurry as beside  # noqa: E402
from roodini_photocraft import blur, left_out, reach, removal_plan, removal_table, sharpness, strokes  # noqa: E402
from roodini_photocraft.bridge import PCImage, PhotoCraftBridge  # noqa: E402
from roodini_photocraft.pictures import Picture  # noqa: E402

from roodini.remote_models import FLUX3_KLEIN_ID, IDEOGRAM46_INT8_ID, LAMA_ID, QWEN21_LIGHTNING_ID, ROREM_ID  # noqa: E402

PHOTO, box = beside.PHOTO, beside.box
ROREM, LAMA, PAINTER = "rorem-sdxl", "lama-big", removal_plan.PAINTER


def kept(way, undone=False):
    return SimpleNamespace(way=way, undone=undone)


class PaintedAgain(unittest.TestCase):
    """What was rubbed out or taken out with the minus, and then marked after all: a strip of the thing stayed along the edge."""

    MARKED = box((500, 300, 1100, 700))

    def hole(self, service, image):
        service._leave_beside(image, service.app, removal_plan.AUTO_REMOVAL)
        return PhotoCraftBridge.removal_border(image, self.MARKED)

    def test_paint_over_the_erasers_way_counts(self):
        svc, image = beside.WhoStandsInFront.service(self, self.MARKED, None, Mock())
        svc.bridge.rubbed = ("yard.jpg", *PHOTO), (strokes.Stroke(((480.0, 320.0), (480.0, 680.0)), 100.0),)  # or the stroke was undone
        hole = self.hole(svc, image)
        self.assertEqual([hole.getpixel((x, 500)) for x in (500, 505, 520)], [255, 255, 255])
        self.assertEqual(hole.getpixel((496, 500)), 0, "beside it the eraser's word holds")

    def test_no_seam_stays_where_both_paints_fade_out(self):
        """On the test PC: a thin dark arc of the container stood on the car behind it, along the eraser's way."""
        svc, image = beside.WhoStandsInFront.service(self, self.MARKED, None, Mock())
        seam = ImageChops.lighter(ImageChops.subtract(self.MARKED, box((800, 300, 802, 700))), box((800, 300, 802, 700)).point(lambda v: v * 3 // 4))
        seam = ImageChops.subtract(seam, box((900, 300, 901, 700)))  # and one that was left open there, not seen from afar
        seam = ImageChops.subtract(seam, box((1060, 300, 1100, 700)))  # what is rubbed out here is meant
        image._snapshot = 1, image._snapshot[1], seam
        svc.bridge._snapshot = lambda _image: (image._snapshot[1], seam)
        way = strokes.Stroke(((950.0, 280.0), (950.0, 720.0)), 340.0)
        svc.bridge.rubbed = ("yard.jpg", *PHOTO), (way,)
        svc._leave_beside(image, svc.app, removal_plan.AUTO_REMOVAL)
        hole = PhotoCraftBridge.removal_border(image, seam)
        self.assertEqual([hole.getpixel((x, 500)) for x in (799, 801, 803, 900, 901, 1059, 1064)], [255, 255, 255, 255, 255, 255, 0])

    def test_so_does_paint_over_what_the_minus_took(self):
        svc, image = beside.WhoStandsInFront.service(self, self.MARKED, None, Mock())
        was, away = ImageChops.subtract(self.MARKED, box((500, 300, 530, 700))), box((400, 300, 530, 700))
        svc.selection.left_out.note({"name": "yard.jpg", "width": PHOTO[0], "height": PHOTO[1]}, "subtract", None, was, away)
        hole = self.hole(svc, image)
        self.assertEqual([hole.getpixel((x, 500)) for x in (500, 505, 520)], [255, 255, 255])
        self.assertEqual(hole.getpixel((496, 500)), 0)

    def test_a_large_piece_rubbed_out_of_a_pick_stays_where_nobody_knows_the_pointers_way(self):
        """On macOS and Linux. Two branches were picked together, and the perch rubbed out again: more than a tenth, so it was no outline."""
        both, perch = box((300, 300, 1100, 380), (300, 600, 1100, 680)), (700, 640)
        left, logo = ImageChops.subtract(both, box((300, 590, 1100, 690))), box((500, 320, 560, 360))
        for marked, steps, stays in ((left, ("Load Selection", "Selection Brush", "Selection Brush"), True), (logo, ("Load Selection", "Lasso"), False),
                                     (left, ("Load Selection", "Deselect", "Selection Brush"), False), (left, ("Selection Brush",), False),
                                     (ImageChops.lighter(left, box((100, 100, 290, 900))), ("Load Selection", "Selection Brush"), False)):
            with self.subTest(steps=steps):
                svc, image = beside.WhoStandsInFront.service(self, marked, None, Mock())
                svc.selection.outline, svc.selection.outlines = ("yard.jpg", PHOTO, both), (("yard.jpg", PHOTO, Image.new("L", PHOTO, 255)),)
                image.read = ["Open", *steps], ()
                svc._leave_beside(image, svc.app, removal_plan.AUTO_REMOVAL)
                self.assertEqual(image.stays is not None and image.stays.getpixel(perch) == 255, stays)
                self.assertTrue(image.stays is None or (not image.stays.getpixel((700, 340)) and not image.stays.getpixel((700, 200))))

    def test_the_engine_says_that_it_starts(self):
        """Without the tick for shadows nobody had started it before, and "Looking at what you marked" stood there for a minute."""
        svc, image = beside.WhoStandsInFront.service(self, self.MARKED, self.MARKED, Mock(return_value=[]), _may_start=lambda *_a: True)
        svc._leave_beside(image, svc.app, removal_plan.AUTO_REMOVAL)
        self.questions.call_args.kwargs["progress"](0.1, "Starting ComfyUI...")
        self.assertIn("tarting", svc.state.text)


class HowManyCome(unittest.TestCase):
    """The bar says before the run how many results come. A way that was kept changes the first of them, and not the number."""

    def test_as_many_as_without_it(self):
        everything = (ROREM, LAMA, PAINTER), (ROREM, LAMA), (ROREM,), (ROREM_ID, FLUX3_KLEIN_ID, QWEN21_LIGHTNING_ID), \
            (ROREM_ID, FLUX3_KLEIN_ID, IDEOGRAM46_INT8_ID, QWEN21_LIGHTNING_ID, LAMA_ID)
        for available in everything:
            for share in (0.005, 0.03, 0.2):
                for variations in (1, 2, 3, 4):
                    plan = removal_plan.steps(share, set(available), variations)
                    for way in available:
                        with self.subTest(available=available, share=share, variations=variations, way=way):
                            steps = removal_plan.beginning(way, plan)
                            self.assertGreaterEqual(sum(count for _way, count in steps), sum(count for _way, count in plan))
                            self.assertIn((way, 1), steps[:2])

    def run_auto(self, way, installed, variations=1, table=removal_table.SIZES):
        with tempfile.TemporaryDirectory() as folder, patch.object(removal_table, "SIZES", table):
            svc = auto.service(Path(folder), dict.fromkeys(installed, auto.wall()), installed)
            svc.pictures = SimpleNamespace(find=lambda _image: Picture("bird.jpg", keeps=[kept(way)]))
            return [layer.label for layer in svc._remove(PCImage(svc.bridge, "bird.jpg", 0), {"removal": removal_plan.AUTO_REMOVAL}, 7, variations)]

    def test_two_of_the_one_method_that_is_here(self):
        self.assertEqual(self.run_auto(ROREM_ID, (ROREM_ID, LAMA_ID)), ["RORem", "RORem"])

    def test_no_more_than_were_announced(self):
        table = ((1.01, (("qwen", 1),)),)
        self.assertEqual(self.run_auto("", (ROREM_ID, QWEN21_LIGHTNING_ID), table=table), ["Qwen"])
        self.assertEqual(self.run_auto(ROREM_ID, (ROREM_ID, QWEN21_LIGHTNING_ID), table=table), ["RORem"])

    def test_the_note_about_the_order_goes_where_it_is_no_longer_true(self):
        for way, said in (("", 1), (QWEN21_LIGHTNING_ID, 0)):
            with self.subTest(way), tempfile.TemporaryDirectory() as folder, patch.object(removal_table, "SIZES", auto.TABLE):
                table = {ROREM_ID: auto.wall(), QWEN21_LIGHTNING_ID: auto.wall(), LAMA_ID: auto.wall()}
                svc = auto.service(Path(folder), table)
                row = {"t": 1, "kept": "LaMa", "offered": ["RORem", "LaMa"], "automatic": True, "share": 0.035, "kind": "remove:1"}
                (Path(folder) / "removal-choices.jsonl").write_text((json.dumps(row) + "\n") * 3, encoding="utf-8")
                svc.pictures = SimpleNamespace(find=lambda _image, way=way: Picture("bird.jpg", keeps=[kept(way)]))
                layers = svc._remove(PCImage(svc.bridge, "bird.jpg", 0), {"removal": removal_plan.AUTO_REMOVAL}, 7, 3)
                self.assertEqual(layers[0].label, "Qwen" if way else "LaMa")
                self.assertEqual(sum("shown first" in note for note in svc.state.notices), said, svc.state.notices)


class ThePainterWasKept(unittest.TestCase):
    """DreamShaper puts things of its own into plain places. That is seen beside RORem's result only, so RORem is asked first all the same."""

    def test_it_is_still_held_against_the_erasers(self):
        for share in (0.005, 0.03):
            plan = removal_plan.beginning(PAINTER, removal_plan.steps(share, {ROREM, LAMA, PAINTER}))
            self.assertEqual([way for way, _count in plan][:2], [ROREM, PAINTER])

    def test_what_it_made_is_shown_first(self):
        rig = yards.TheResults()
        with patch("roodini_photocraft.service.Service._kept_way", return_value=PAINTER):
            self.assertEqual(rig.labels(rig.run_auto(yards.result())), ["DreamShaper", "RORem"])
            self.assertEqual([way for way, *_more in rig.seen], [ROREM, PAINTER])
            self.assertEqual(rig.labels(rig.run_auto(yards.result(yards.NEW_CAR))), ["RORem"], "and a car it has parked there is not")


class AKeepThatWasUndone(looking.Rig):
    """He kept it, saw that it was bad and took it back: the next removal began with the very way he had thrown out."""

    def test_its_way_does_not_count(self):
        self.layer("Object Removal")
        self.svc._note_keep(self.svc.bridge.active_image(), [SimpleNamespace(id=self.picture.layers[0]["id"], method=QWEN21_LIGHTNING_ID)])
        image, here = self.svc.bridge.active_image(), {QWEN21_LIGHTNING_ID, ROREM_ID}
        self.assertEqual(self.svc._kept_way(image, 0.03, here), QWEN21_LIGHTNING_ID)
        self.svc.last_keep.undone = True
        self.assertEqual(self.svc._kept_way(image, 0.03, here), "")

    def test_the_one_before_it_counts_again(self):
        who = Picture("bird.jpg", keeps=[kept(ROREM_ID), kept(""), kept(QWEN21_LIGHTNING_ID)])
        self.assertEqual(who.way, QWEN21_LIGHTNING_ID)
        who.keeps[-1].undone = True
        self.assertEqual(who.way, ROREM_ID)
        self.assertEqual(Picture().way, "")


class AVeryLargePhoto(unittest.TestCase):
    def test_a_panorama_that_was_edited_as_a_whole(self):
        """Looked at was a window higher than the photo: the black above and below it was taken for the photo."""
        size = (12000, 600)
        photo = Image.effect_noise(size, 60).filter(ImageFilter.GaussianBlur(0.7)).convert("RGB")
        soft = photo.resize((3000, 150), Image.Resampling.BICUBIC).resize(size, Image.Resampling.BICUBIC)
        self.assertEqual(blur.word(photo, soft, Image.new("L", size, 255), 0.25, reach.unit(size)), sharpness.VERY_SOFT)

    def test_only_the_place_in_question_is_looked_at(self):
        """In a photo of 24 megapixels each look at all of it took two seconds, and a removal needs several."""
        size, looked = (6000, 4000), []
        marked, car = box((2000, 1200, 4200, 2800), size=size), box((1000, 1800, 2010, 2800), size=size)
        border, dilate = reach.removal_mask(marked, None, reach.unit(size)), reach.dilate
        with patch.object(reach, "dilate", side_effect=lambda mask, radius: looked.append(mask.width * mask.height) or dilate(mask, radius)):
            hole = left_out.sparing(border, car, marked, reach.unit(size))
        self.assertLess(max(looked), size[0] * size[1] / 4)
        self.assertEqual([hole.getpixel(spot) for spot in ((1995, 2400), (2005, 2400), (2100, 2400), (2005, 1300))], [0, 0, 255, 255])
        self.assertIsNone(ImageChops.difference(hole.crop((2300, 0, *size)), border.crop((2300, 0, *size))).getbbox())


if __name__ == "__main__":
    unittest.main()
