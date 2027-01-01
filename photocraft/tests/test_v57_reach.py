# SPDX-License-Identifier: Apache-2.0
"""0.57: only what is marked changes. How far a removal and an edit reach beyond the marking, the shade a thing stands on,
which result is shown first, and what is said about the rest. Every case here cost somebody a moustache, a door handle or
a table leg in the test with twenty first-time users."""

import itertools
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(Path(__file__).resolve().parent)]

import test_auto_removal as auto  # noqa: E402
import test_canvas_bar as canvas  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    bar,
    canvas_say,
    cast,
    names,
    reach,
    removal_plan,
    setup_run,
    setup_view,
    setup_words,
    shade,
)
from roodini_photocraft.bridge import PCImage, PhotoCraftBridge  # noqa: E402
from roodini_photocraft.removal_advice import TEXTURE_REMOVAL  # noqa: E402
from roodini_photocraft.removal_check import RemovalChecks  # noqa: E402
from roodini_photocraft.selection import Selection  # noqa: E402
from roodini_photocraft.service import (  # noqa: E402
    FOOT_WORDS,
    NOT_RIGHT,
    NOT_RIGHT_SHADOW,
    PART_APART,
    RIM_WORDS,
    Service,
    WebRunner,
    _note_level,
)

from roodini import geometry, workflow  # noqa: E402
from roodini.app import App  # noqa: E402
from roodini.backend import GenerationResult, ModelSpec  # noqa: E402
from roodini.config import Settings  # noqa: E402
from roodini.geometry import Rect  # noqa: E402
from roodini.remote_models import H3_IMAGE_ID, LAMA_ID, ROREM_ID  # noqa: E402

PHOTO = (1536, 1024)


def strokes(*lines, size=PHOTO):
    """What a brush leaves: (its width, its points), …"""
    mask = Image.new("L", size)
    draw = ImageDraw.Draw(mask)
    for width, points in lines:
        draw.line(points, fill=255, width=width, joint="curve")
        for x, y in points:
            draw.ellipse((x - width // 2, y - width // 2, x + width // 2, y + width // 2), fill=255)
    return mask


def box(*boxes, size=PHOTO):
    mask = Image.new("L", size)
    for one in boxes:
        ImageDraw.Draw(mask).rectangle(one, fill=255)
    return mask


def share(mask):
    return sum(v * n for v, n in enumerate(mask.histogram())) / 255 / (mask.width * mask.height)


def past(mask, x, y, dx=0, dy=1, level=128):
    """How many pixels from (x, y), the last marked one, on the mask is at ``level`` or more."""
    return next(i for i in range(1, 400) if mask.getpixel((x + dx * i, y + dy * i)) < level) - 1


class TheBorder(unittest.TestCase):
    def test_a_scratch_over_a_face_changes_a_few_pixels_beside_it(self):
        """Three hair-thin lines across the whole photo. In 0.56 they got 48 px on every side: a sixth of the photo, and
        great-grandfather's moustache."""
        lines = strokes((18, [(980, 0), (950, 280), (925, 470)]), (18, [(0, 610), (1535, 562)]), (18, [(598, 205), (758, 520)]))
        shown = reach.removal_mask(lines)
        self.assertLess(share(shown), 1.7 * share(lines))
        self.assertEqual(ImageChops.subtract(shown, reach.dilate(lines, 8)).getextrema()[1], 0)
        self.assertIsNone(ImageChops.subtract(lines, shown).getbbox())  # and all of the lines goes

    def test_a_balloon_gets_its_border_and_the_string_under_it_a_narrow_one(self):
        balloon = strokes((120, [(400, 200), (400, 201)]), (14, [(400, 200), (400, 700)]))
        shown = reach.removal_mask(balloon)
        self.assertGreaterEqual(past(shown, 460, 200, 1, 0), 7)
        self.assertLessEqual(past(shown, 407, 600, 1, 0), 4)

    def test_the_larger_the_painted_thing_the_wider_up_to_a_limit(self):
        widths = [past(reach.removal_mask(box((200, 300, 1300, 300 + d))), 700, 300 + d) for d in (20, 60, 120, 300, 600)]
        self.assertEqual(widths, sorted(widths))
        self.assertLess(widths[0], 5)
        self.assertGreaterEqual(widths[-1], 15)
        self.assertLess(widths[-1], 24)  # 0.56: 48 on the person's own computer

    def test_an_exact_outline_keeps_what_touches_it(self):
        """Two heads stood in front of the van that was picked. From both sides, 48 px were all of them."""
        van = box((300, 300, 700, 700))
        painted, exact = reach.removal_mask(van), reach.removal_mask(van, van)
        self.assertLessEqual(past(exact, 500, 700), 7)
        self.assertGreater(past(painted, 500, 700), 2 * past(exact, 500, 700))
        self.assertEqual(ImageChops.subtract(exact, reach.dilate(van, 14)).getextrema()[1], 0)

    def test_whoever_stands_in_front_keeps_her_nose(self):
        """A face 45 px high before the van: a border of 4 px was enough for another profile."""
        van = box((300, 300, 1000, 700))
        ImageDraw.Draw(van).ellipse((600, 420, 660, 490), fill=0)
        ImageDraw.Draw(van).rectangle((590, 480, 700, 700), fill=0)
        shown = reach.removal_mask(van, van)
        self.assertLessEqual(past(shown, 599, 455, 1, 0), 2)  # beside the head
        self.assertLessEqual(past(shown, 630, 419), 2)  # above it
        self.assertGreaterEqual(past(shown, 900, 700), 3)  # the ground beside her is background
        large = van.resize((6144, 4096), Image.Resampling.NEAREST)
        shown = reach.removal_mask(large, large, reach.unit(large.size))
        self.assertLessEqual(past(shown, 2399, 1820, 1, 0), 9)

    def test_background_seen_through_a_thing_is_nobody_in_front(self):
        frame = strokes((14, [(400, 300), (700, 300), (560, 520), (400, 300)]), (60, [(400, 600), (401, 600)]))
        handle = box((300, 300, 560, 700), (560, 360, 660, 390), (560, 600, 660, 630), (630, 360, 660, 630))
        edge = box((60, 300, 460, 700))  # beside the picture's edge
        for thing in (frame, handle, edge, box((300, 300, 700, 700))):
            self.assertIsNone(reach.bays(thing, 1.0))

    def test_paint_added_to_an_exact_outline_gets_the_border_of_paint(self):
        van, more = box((300, 300, 700, 700)), box((300, 300, 700, 700), (701, 400, 900, 600))
        shown = reach.removal_mask(more, van)
        self.assertLessEqual(past(shown, 500, 700), 7)
        self.assertGreaterEqual(past(shown, 900, 500, 1, 0), 10)

    def test_the_border_grows_with_the_photo(self):
        """A stroke at the same place of the screen is four times as many pixels in a photo of 24 megapixels."""
        small, large = box((400, 400, 700, 700)), box((1600, 1600, 2800, 2800), size=(6144, 4096))
        a = past(reach.removal_mask(small, None, reach.unit(small.size)), 550, 700)
        b = past(reach.removal_mask(large, None, reach.unit(large.size)), 2200, 2800)
        self.assertAlmostEqual(b / a, 4, delta=0.6)

    def test_gaps_between_strokes_go_along_and_what_was_left_out_stays(self):
        near = box((300, 300, 700, 360), (300, 376, 700, 440))  # 15 px between two strokes of a large brush
        far = box((300, 300, 700, 360), (300, 440, 700, 500))
        self.assertEqual(reach.removal_mask(near).getpixel((500, 368)), 255)
        self.assertEqual(reach.removal_mask(far).getpixel((500, 400)), 0)
        thin = box((300, 300, 700, 316), (300, 332, 700, 348))  # two scratches are two scratches
        self.assertLess(reach.removal_mask(thin).getpixel((500, 324)), 40)

    def test_a_feather_keeps_its_fall(self):
        soft = box((300, 300, 700, 700)).filter(ImageFilter.GaussianBlur(20))
        shown = reach.removal_mask(soft)
        ramp = [shown.getpixel((x, 500)) for x in range(220, 330)]
        self.assertEqual(ramp, sorted(ramp))
        self.assertGreater(len({v for v in ramp if 8 < v < 247}), 40)

    def test_what_is_a_line_and_what_is_a_thing(self):
        self.assertTrue(reach.thin(strokes((18, [(0, 500), (1500, 520)])), PHOTO))
        self.assertTrue(reach.thin(strokes((30, [(900, 450), (1500, 400)])), PHOTO))
        self.assertFalse(reach.thin(strokes((60, [(900, 450), (1000, 450)])), PHOTO))
        self.assertTrue(reach.thin(box((0, 1000, 5999, 1070), size=(6000, 4000)), (6000, 4000)))
        self.assertFalse(reach.thin(box((40, 40, 70, 70), size=(300, 200)), (300, 200)), "a tenth of a small picture")


class WhatTheBrushMissed(unittest.TestCase):
    """A strip of blue at the edge of the paint, and the model painted a whole blue container on from it."""

    THING = box((500, 300, 900, 700))

    def test_a_sliver_at_the_edge_goes_along(self):
        paint = box((515, 290, 890, 705))
        whole = reach.completed(paint, self.THING, 1.0)
        self.assertEqual(whole.getpixel((505, 500)), 255)
        self.assertEqual(whole.getpixel((490, 500)), 0)
        self.assertIsNone(ImageChops.subtract(paint, whole).getbbox())

    def test_all_that_hangs_together_with_the_paint_goes_along(self):
        """One quick stroke over a man, and his hand with the watch stayed in the air above the quay."""
        man = box((500, 200, 700, 900), (440, 300, 500, 560))  # his arm hangs beside him, 60 px wide
        whole = reach.completed(box((495, 190, 705, 910)), man, 1.0)
        self.assertEqual(whole.getpixel((445, 550)), 255)
        self.assertEqual(whole.getpixel((420, 550)), 0)
        self.assertEqual(reach.left(whole, man), 0.0)

    def test_a_piece_on_its_own_stays_and_the_card_says_so(self):
        """Behind a post: nobody knows whether it was left out on purpose."""
        man = box((500, 200, 700, 900), (800, 300, 860, 560))
        paint = box((495, 190, 705, 910))
        svc, image = self.job()
        whole = svc._complete(image, paint, man)
        self.assertEqual(whole.getpixel((830, 400)), 0)
        self.assertTrue(svc._some_left)
        svc._complete(image, box((495, 190, 870, 910)), man)
        self.assertFalse(svc._some_left)

    def test_the_hole_is_a_little_larger_where_something_was_missed_and_the_shade_is_not_looked_for_from_there(self):
        """A strip of the calendar's blurred edge stayed on the wall. And with the same few pixels in the outline the shade
        between a toy truck and the table leg was not found any more."""
        svc, image = self.job()
        whole = svc._complete(image, box((515, 290, 890, 705)), self.THING)
        self.assertEqual((whole.getpixel((498, 500)), image.marked.getpixel((498, 500))), (255, 0))
        self.assertEqual(whole.getpixel((490, 500)), 0)
        self.assertEqual(whole.getpixel((895, 720)), 0, "nothing beside the paint itself")

    def look_up(self, holds):
        """The selection model's answers for a painted waiter, and what it was asked."""
        waiter, asked = box((600, 300, 700, 800)), []

        def segment(view, words):
            asked.append(words)
            if "holding" in words:
                return [mask.crop((475, 175, 825, 925)).resize(view.size) for mask in holds]
            return [] if "of the" in words else [waiter.copy()]

        return asked, waiter, lambda paint, **more: cast.find(Image.new("RGB", PHOTO, "white"), paint, lambda *_a: "a waiter", segment, **more)

    def test_what_a_painted_person_holds_goes_along(self):
        """The waiter's tray floated above the lawn."""
        tray, paint = box((680, 420, 760, 440)), box((590, 290, 712, 810))
        asked, waiter, find = self.look_up([tray, box((380, 700, 1100, 760)), box((780, 200, 800, 240))])
        found = find(paint, painted=True)
        self.assertGreater(found.held.getpixel((740, 430)), 128)
        self.assertEqual(found.held.getpixel((790, 220)), 0, "what the paint does not touch")
        self.assertEqual(found.held.getpixel((900, 730)), 0, "a table he stands at is no tray")
        _asked, _waiter, beside = self.look_up([box((706, 420, 760, 480))])
        self.assertIsNone(beside(paint, painted=True).held, "the baby on her arm, and the paint keeps off it")
        svc, image = self.job()
        whole = svc._complete(image, paint, found.own, found.held)
        self.assertEqual(whole.getpixel((750, 430)), 255)
        self.assertEqual(whole.getpixel((740, 412)), 255, "and the food on it, which the model leaves out")
        self.assertEqual(whole.getpixel((740, 350)), 0)
        asked.clear()
        self.assertIsNone(find(waiter).held)
        self.assertFalse([words for words in asked if "holding" in words], "a pick is not asked about")

    def test_only_somebody_holds_something(self):
        """Cables "hold" the plug and the wall socket, said the model, and the socket of a customer's wall went with them."""
        cables, asked = box((600, 300, 700, 800)), []

        def segment(view, words):
            asked.append(words)
            return [box((680, 420, 760, 440)).crop((475, 175, 825, 925)).resize(view.size)] if "holding" in words else [cables.copy()]

        for name, holds in (("tangle of black power cords", False), ("a chair with a dog on it", False), ("the container", False),
                            ("a man in a suit", True), ("Woman", True), ("brown dog", True), ("a group of people", True)):
            asked.clear()
            found = cast.find(Image.new("RGB", PHOTO, "white"), box((590, 290, 712, 810)), lambda *_a, name=name: name, segment, painted=True)
            self.assertIsNotNone(found.own, name)
            self.assertIs(found.held is not None, holds, name)
            self.assertIs(any("holding" in words for words in asked), holds, name)

    def test_a_question_that_fails_costs_only_its_own_answer(self):
        def segment(_view, words):
            if "holding" in words:
                raise RuntimeError("out of time")
            return [] if "of the" in words else [self.THING.copy()]

        found = cast.find(Image.new("RGB", PHOTO, "white"), box((510, 300, 900, 700)), lambda *_a: "a woman", segment, painted=True)
        self.assertIsNotNone(found.own)
        self.assertIsNone(found.held)

    def removal(self, paint, ticked, picked=None, fails=None):
        """A removal of ``paint`` over THING with the tick for shadows on or off: (service, image, what was asked)."""
        svc, image = self.job(picked)
        photo, asked = Image.new("RGBA", PHOTO, "white"), []
        image._snapshot = (1, photo, paint)
        svc.state = auto.JobState(state="running")
        svc.bridge = SimpleNamespace(_snapshot=lambda _image: (photo, image.widened or paint))

        def segment(_view, words):
            asked.append(words)
            return [] if " of the " in words or "holding" in words else [self.THING.copy()]

        def questions(*_a, **_k):
            if fails:
                raise fails
            return lambda *_b: "a container", segment

        svc.selection.model = SimpleNamespace(questions=questions)
        svc.app_for = lambda _mode: svc.app
        svc._may_start, svc._check_document = (lambda *_a: False), Mock()
        svc._remove_with = Mock(return_value=["layer"])
        svc._remove(image, {"removal": "rorem", "cast": ticked}, 7, 1)
        return svc, image, asked

    def test_what_was_missed_goes_along_with_the_tick_for_shadows_off_too(self):
        """A blue sliver of the calendar stayed on the wall, and the guide says that Roodini takes such bits along."""
        paint = box((515, 290, 890, 705))
        svc, image, asked = self.removal(paint, ticked=False)
        self.assertEqual(image.widened.getpixel((505, 500)), 255)
        self.assertFalse([words for words in asked if "shadow" in words or "reflection" in words], "that is what the tick is for")
        self.assertEqual(svc.state.notices, [])
        for marking, picked in ((strokes((18, [(300, 300), (900, 330)])), None), (paint, self.THING)):
            self.assertEqual(self.removal(marking, ticked=False, picked=picked)[2], [], "a line and a pick lack nothing")

    def test_nobody_hears_of_shadows_that_were_not_wanted(self):
        from roodini_photocraft.wevisone import EngineNotRunning

        svc, image, _asked = self.removal(box((515, 290, 890, 705)), ticked=False, fails=EngineNotRunning("off"))
        self.assertIsNone(image.widened)
        self.assertEqual(svc.state.notices, [])

    def test_a_rest_that_stays_is_said_once_and_first(self):
        apart = ImageChops.lighter(self.THING, box((1000, 300, 1060, 500)))
        with patch.object(self, "THING", apart):
            svc, _image, _asked = self.removal(box((500, 300, 900, 700)), ticked=True)
        self.assertEqual(svc.state.notices.count(PART_APART), 1)
        self.assertEqual(canvas_say.ordered(svc.state.notes)[0], (PART_APART, "warn"))

    def test_nothing_is_added_where_something_else_was_meant(self):
        self.assertIsNone(reach.completed(box((500, 300, 640, 700)), self.THING, 1.0), "a third of it: a part of the thing")
        self.assertIsNone(reach.completed(box((100, 100, 1400, 900)), self.THING, 1.0), "a large patch with the thing in it")
        self.assertIsNone(reach.completed(self.THING, self.THING, 1.0), "all of it is there")

    def test_the_look_up_hands_over_the_thing_the_name_led_back_to(self):
        paint = box((510, 300, 900, 700))
        found = cast.find(Image.new("RGB", PHOTO, "white"), paint, lambda *_a: "a container",
                          lambda _picture, words: [] if "of the" in words else [self.THING.copy()])
        self.assertGreater(found.own.getpixel((503, 500)), 128)

    def job(self, picked=None):
        svc = Service.__new__(Service)
        svc.app, svc.selection = Mock(), SimpleNamespace(outlined=lambda _name, _selection: picked)
        image = PCImage(Mock(), "yard.jpg", 0)
        return svc, image

    def test_a_painted_thing_is_completed_and_then_has_an_exact_edge(self):
        svc, image = self.job()
        paint = box((515, 300, 900, 700))
        whole = svc._complete(image, paint, self.THING)
        self.assertIs(image.widened, whole)
        self.assertEqual(whole.getpixel((505, 500)), 255)
        self.assertIsNotNone(image.exact)

    def test_a_pick_is_left_as_it_is(self):
        svc, image = self.job(picked=self.THING)
        paint = box((515, 300, 900, 700))
        self.assertIs(svc._complete(image, paint, self.THING), paint)
        self.assertIsNone(image.widened)

    def test_a_look_up_that_goes_wrong_costs_nothing(self):
        svc, image = self.job()
        with patch.object(reach, "completed", side_effect=RuntimeError("no")):
            paint = box((515, 300, 900, 700))
            self.assertIs(svc._complete(image, paint, self.THING), paint)


class TheOutlineOfAPick(unittest.TestCase):
    """Whether a selection is one of Select's own is known from the selection, not from what was clicked since."""

    def setUp(self):
        self.selection = Selection.__new__(Selection)
        self.doc = {"name": "yard.jpg", "width": PHOTO[0], "height": PHOTO[1]}
        self.van = box((300, 300, 700, 700))

    def test_it_counts_while_it_is_selected_and_no_longer(self):
        self.selection._remember_outline(self.doc, "new", self.van)
        with_paint = ImageChops.lighter(self.van, box((700, 300, 900, 400)))
        self.assertIsNotNone(self.selection.outlined("yard.jpg", self.van))
        self.assertIsNotNone(self.selection.outlined("yard.jpg", with_paint))
        self.assertIsNone(self.selection.outlined("another.jpg", self.van))
        self.assertIsNone(self.selection.outlined("yard.jpg", box((300, 300, 700, 420))), "paint where the van had been")

    def test_picks_add_up_and_paint_does_not_become_exact(self):
        second = box((900, 300, 1000, 400))
        self.selection._remember_outline(self.doc, "new", self.van)
        self.selection._remember_outline(self.doc, "add", ImageChops.lighter(self.van, second))
        self.assertIsNotNone(self.selection.outlined("yard.jpg", ImageChops.lighter(self.van, second)))
        self.selection.outline = None  # painted by hand, and then something was taken away from it with a pick
        self.selection._remember_outline(self.doc, "subtract", self.van)
        self.assertIsNone(self.selection.outline)

    def test_the_outlines_before_it_are_kept(self):
        """Undo, or a pick in another photo and back again."""
        lamp = box((100, 100, 200, 200))
        self.selection._remember_outline(self.doc, "new", self.van)
        self.selection._remember_outline({**self.doc, "name": "street.jpg"}, "new", lamp)
        self.assertIsNotNone(self.selection.outlined("yard.jpg", self.van))
        # Painted over much later, a small thing that was once picked does not make the whole patch exact.
        self.assertIsNone(self.selection.outlined("yard.jpg", box((100, 100, 950, 950))))
        self.selection.outline = None
        svc = Service.__new__(Service)
        svc.app, svc.selection = Mock(), self.selection
        svc.bridge = SimpleNamespace(_snapshot=lambda image: (None, self.van))
        image = PCImage(Mock(), "yard.jpg", 0)
        svc._know_outline(image)
        self.assertIsNotNone(image.exact)
        for number in range(30):  # they do not pile up
            self.selection._remember_outline({**self.doc, "name": f"{number}.jpg"}, "new", lamp)
        self.assertLess(len(self.selection.outlines), 10)

    def test_a_large_photo_is_remembered_small(self):
        doc = {"name": "bird.jpg", "width": 6000, "height": 4000}
        self.selection._remember_outline(doc, "new", box((1000, 1000, 3000, 3000), size=(6000, 4000)))
        self.assertLessEqual(max(self.selection.outline[2].size), reach.SCALE)

    def test_the_job_is_told_and_its_border_is_narrow(self):
        svc = Service.__new__(Service)
        svc.app, svc.selection = Mock(), self.selection
        photo = Image.new("RGBA", PHOTO, "gray")
        svc.bridge = SimpleNamespace(_snapshot=lambda image: (photo, self.van))
        image = PCImage(Mock(), "yard.jpg", 0, _snapshot=(1, photo, self.van))
        painted = PhotoCraftBridge.removal_border(image, self.van)
        self.selection._remember_outline(self.doc, "new", self.van)
        svc._know_outline(image)
        self.assertLess(share(PhotoCraftBridge.removal_border(image, self.van)), share(painted))
        crop = (200, 200, 800, 800)
        part = PhotoCraftBridge.removal_border(image, self.van.crop(crop), crop[:2])
        self.assertLess(ImageChops.difference(part, PhotoCraftBridge.removal_border(image, self.van).crop(crop)).getextrema()[1], 24)


class Fills(unittest.TestCase):
    """What the shared engine is asked for on the person's own computer, and through what the result is shown."""

    def run_fill(self, template, prompt="", remove=True, io=None, selection=None):
        app = App.__new__(App)
        app.settings = Settings(remote_fibo=False, rank_variations=False, seam_correction=False, grain_match=False)
        selection = selection or strokes((18, [(300, 300), (900, 330)]))
        photo = Image.new("RGBA", PHOTO, "gray")
        image = PCImage(Mock(), "photo.jpg", 0, _snapshot=(1, photo, selection))
        around = selection.getbbox()
        io = io or Mock(spec=PhotoCraftBridge)
        io.image_rect.return_value = Rect(0, 0, *PHOTO)
        io.selection_rect.return_value = Rect(around[0], around[1], around[2] - around[0], around[3] - around[1])

        def region(kind):
            def cut(_image, rect):
                part = kind.crop((rect.x, rect.y, rect.right, rect.bottom)).tobytes()
                return b"png", part
            return cut

        io.export_region.side_effect, io.export_selection_mask.side_effect = region(photo), region(selection)
        if isinstance(io.prepare_removal_mask if hasattr(io, "prepare_removal_mask") else None, Mock):
            io.removal_border = PhotoCraftBridge.removal_border
            io.prepare_removal_mask.side_effect = lambda *a, **k: PhotoCraftBridge.prepare_removal_mask(io, *a, **k)
            io.prepare_edit_mask.side_effect = lambda *a, **k: PhotoCraftBridge.prepare_edit_mask(io, *a, **k)
        io.insert_results.return_value = []
        app.io, app.log, app.server = io, Mock(), Mock()
        app._check_image, app._after_generation, app._debug_dump = Mock(), Mock(), Mock()
        app.paths, app.interactive, app.runner_cls = SimpleNamespace(temp=None), False, Mock()
        app.runner_cls.return_value.run.side_effect = lambda job: job(Mock(), Mock(), lambda: False)
        entry = SimpleNamespace(id="m", name="M", capabilities=("remove", "fill"))
        app.resolve_model = Mock(return_value=(entry, ModelSpec(arch="sd15", checkpoint="x", template=template, inpaint_model="x")))
        backend = Mock()
        backend.inpaint.return_value = GenerationResult([b"png"], 7)
        app.backend = Mock(return_value=backend)
        app.generative_fill(image, prompt, "", 1, 1.0, 7, "m", remove=remove, as_picked=True)
        context = io.insert_results.call_args.args[2]
        return SimpleNamespace(request=backend.inpaint.call_args.args[0], context=context, log=app.log,
                               options=io.insert_results.call_args.kwargs, feather=io.insert_results.call_args.args[4],
                               marked=selection.crop((context.x, context.y, context.right, context.bottom)))

    def test_the_model_repaints_what_is_shown_and_nothing_is_grown_after(self):
        for template in ("sdxl_eraser", "inpaint_model", "sd15_inpaint"):
            with self.subTest(template=template):
                run = self.run_fill(template)
                self.assertEqual((run.request.grow, run.request.feather, run.request.full_grow, run.request.full_blur), (0, 0, 0, 0))
                self.assertEqual((run.options["grow"], run.feather), (0, 0.0))
                shown = Image.frombytes("L", run.context.size, run.options["mask_pixels"])
                self.assertLess(share(shown), 2 * share(run.marked))
                self.assertIn("by the shape", str(run.log.info.call_args_list))  # the log said grow=48 where that did not count

    def test_a_model_without_soft_masks_makes_all_that_shows(self):
        import io

        for template, hard in (("inpaint_model", True), ("sdxl_eraser", False)):
            run = self.run_fill(template)
            with Image.open(io.BytesIO(run.request.mask_png)) as sent:
                levels = {v for v, n in enumerate(sent.convert("L").histogram()) if n}
            self.assertEqual(levels <= {0, 255}, hard, template)

    def test_the_small_painter_is_asked_for_an_empty_place(self):
        """Asked for a "seamless continuation" it put a stone on the table and a person on the quay."""
        small, other = self.run_fill("sd15_inpaint").request, self.run_fill("sdxl_fooocus").request
        self.assertIn("nothing there", small.prompt)
        self.assertIn("animal", small.negative)
        self.assertIn("continuation", other.prompt)  # nobody has tried the others with it
        self.assertNotIn("animal", other.negative)
        self.assertIn("flowers", self.run_fill("sd15_inpaint", "flowers", remove=False).request.prompt)

    def test_gimp_keeps_its_own_border(self):
        spec = ["image_rect", "selection_rect", "export_region", "export_selection_mask", "insert_results"]
        run = self.run_fill("inpaint_model", io=Mock(spec=spec))
        self.assertGreater(run.request.grow, 0)
        self.assertGreater(run.options["grow"], 0)

    def test_everything_but_the_dog_never_grows_into_the_dog(self):
        """The dog got a pink fifth leg, and his paws melted into the meadow."""
        dog = box((600, 300, 900, 1023))
        around = ImageChops.invert(dog)
        run = self.run_fill("sd15_inpaint", "a green meadow", remove=False, selection=around)
        shown = Image.frombytes("L", run.context.size, run.options["mask_pixels"])
        self.assertEqual(ImageChops.darker(shown, dog.crop((run.context.x, run.context.y, run.context.right, run.context.bottom))).getextrema()[1], 0)
        self.assertEqual((run.request.grow, run.feather), (0, 0.0))

    def edit_around(self, selection, photo=None, **settings):
        """The mask an edit of ``selection`` in ``photo`` shows its result through."""
        photo = photo or Image.effect_noise(PHOTO, 40).convert("RGBA")
        image = PCImage(Mock(), "photo.jpg", 0, _snapshot=(1, photo.convert("RGBA"), selection))
        pixels = PhotoCraftBridge.prepare_edit_mask(SimpleNamespace(
            prepare_removal_mask=lambda *a: PhotoCraftBridge.prepare_removal_mask(PhotoCraftBridge, *a)), PHOTO, selection.tobytes(), image, **settings)
        return Image.frombytes("L", PHOTO, pixels)

    def test_a_sky_under_a_rectangle_fades_out_and_leaves_no_cut(self):
        """"Deep blue evening sky": a straight line went through windows, walls and sky."""
        shown = self.edit_around(box((0, 0, 1535, 226)))
        column = [shown.getpixel((700, y)) for y in range(150, 240)]
        self.assertEqual(column, sorted(column, reverse=True))
        self.assertGreater(sum(8 < v < 247 for v in column), 20)
        self.assertLess(shown.getpixel((700, 226)), 30)
        self.assertEqual(shown.getpixel((700, 240)), 0, "nothing below it")
        self.assertEqual((shown.getpixel((700, 0)), shown.getpixel((0, 100))), (255, 255), "the picture's edge is no edge of the sky")
        strip = self.edit_around(box((0, 0, 1535, 24)))
        self.assertGreater(strip.getpixel((700, 4)), 200, "a narrow strip is not faded away")

    def test_around_a_dog_nothing_fades(self):
        """With two pixels of fade the old sky stood as a pale halo around a cat's ears."""
        dog = box((600, 300, 900, 900))
        photo = Image.new("RGB", PHOTO, (120, 150, 90))
        photo.paste((90, 60, 40), mask=dog)
        around = ImageChops.invert(dog)
        self.assertTrue(reach.follows(photo, around))
        for own in ({}, {"own": (24, 24)}):
            self.assertIsNone(ImageChops.difference(self.edit_around(around, photo, **own), around).getbbox())
        self.assertFalse(reach.follows(photo, box((0, 0, 1535, 226))))

    def test_a_border_set_in_the_settings_counts(self):
        """Repaint margin and edge softness stood on the card, and nothing read them any more."""
        for remove, prompt in ((True, ""), (False, "a red box")):
            thing, seen = box((400, 300, 800, 700)), []
            for own in ({}, {"grow_percent": 5.0}, {"feather_percent": 1.0}):
                with patch.object(Settings, "__init__", self.settings_with(own)):
                    run = self.run_fill("sdxl_eraser" if remove else "sd15_inpaint", prompt, remove=remove, selection=thing)
                shown = Image.frombytes("L", run.context.size, run.options["mask_pixels"])
                seen.append(past(shown, 600 - run.context.x, 700 - run.context.y))
                self.assertIn("set in the settings" if own else "by the shape", str(run.log.info.call_args_list))
            self.assertNotEqual(seen[0], seen[1])
            self.assertEqual(seen[1], 20)  # 5 % of 400 px, as before 0.57

    @staticmethod
    def settings_with(own):
        real = Settings.__init__

        def init(self, **given):
            real(self, **({**given, **own} if given else given))  # Settings() alone is what the editor compares with

        return init

    def test_a_border_set_by_hand_never_grows_into_what_was_left_out(self):
        dog = box((600, 300, 900, 1023))
        shown = self.edit_around(ImageChops.invert(dog), own=(24, 24))
        self.assertEqual(ImageChops.darker(shown, dog).getextrema()[1], 0)

    def test_an_edited_thing_loses_its_old_outline_and_the_castle_under_the_dragon_stays(self):
        sky = box((548, 12, 1280, 250))
        run = self.run_fill("sd15_inpaint", "a green dragon", remove=False, selection=sky)
        shown = Image.frombytes("L", run.context.size, run.options["mask_pixels"])
        below = past(shown, 900 - run.context.x, 250 - run.context.y)
        self.assertGreaterEqual(below, 10)
        self.assertLess(below, 22)

    def test_the_graph_takes_a_ready_mask_as_it_is(self):
        graph = workflow.Graph()
        graph.add("load_mask", "LoadImage", image="m.png")
        request = SimpleNamespace(full_grow=0, full_blur=0, mode="fill", model=SimpleNamespace(effective_template="sdxl_eraser"))
        workflow._full_mask(graph, request)
        self.assertNotIn("fmask_grow", graph.nodes)
        self.assertEqual(graph.nodes["fmask"]["inputs"]["mask"], graph.out("fmask_raw"))


def carpet(size=PHOTO):
    return Image.new("RGB", size, (205, 200, 190))


def with_shade(picture, spot, strength=0.85, soft=14):
    """``picture`` with a soft dark patch in ``spot``."""
    dark = Image.new("L", picture.size)
    ImageDraw.Draw(dark).ellipse(spot, fill=round(255 * strength))
    return Image.composite(Image.new("RGB", picture.size, (10, 9, 8)), picture, dark.filter(ImageFilter.GaussianBlur(soft)))


class TheShade(unittest.TestCase):
    """The patch a toy truck stood on stayed, and the model painted a cushion that would throw it."""

    TRUCK = (400, 400, 700, 700)

    def scene(self):
        picture = with_shade(carpet(), (390, 650, 710, 750))
        ImageDraw.Draw(picture).rectangle(self.TRUCK, fill=(190, 20, 30))
        return picture

    def test_the_dark_patch_under_a_thing_goes_along(self):
        found = shade.find(self.scene(), box(self.TRUCK))
        self.assertGreater(found.getpixel((550, 720)), 200)
        self.assertLess(found.getpixel((550, 830)), 8, "the carpet beyond stays")
        self.assertLess(found.getpixel((550, 380)), 8, "nothing above it")

    def test_no_black_dot_stays_between_the_thing_and_its_shade(self):
        """Between the truck's wheel and the table leg no line straight out from the outline went through the darkest spot."""
        thing = box(self.TRUCK)
        thing.paste(0, (540, 676, 560, 701))  # a gap between two wheels
        picture = with_shade(carpet(), (390, 650, 710, 750))
        picture.paste((190, 20, 30), mask=thing)
        whole = ImageChops.lighter(thing, shade.find(picture, thing))
        self.assertGreater(min(whole.crop((542, 680, 558, 715)).getextrema()), 200)
        self.assertLess(whole.getpixel((550, 830)), 8)

    def test_a_scratch_in_the_table_leaves_no_gap_in_the_shade(self):
        """Under the mug a light scratch hid the shade, and a dark spot stayed between two clean places."""
        picture = self.scene()
        ImageDraw.Draw(picture).rectangle((535, 718, 567, 740), fill=(250, 240, 220))
        found = shade.find(picture, box(self.TRUCK))
        self.assertGreater(found.getpixel((550, 712)), 128)

    def test_a_table_leg_beside_it_is_no_shade(self):
        picture = self.scene()
        ImageDraw.Draw(picture).rectangle((701, 200, 780, 900), fill=(120, 70, 30))
        found = shade.find(picture, box(self.TRUCK))
        self.assertLess(max(found.crop((716, 200, 780, 640)).getextrema()), 20)

    def test_people_in_front_of_a_van_are_no_shade(self):
        """Hair is a darker brown of the face under it. But nothing stands on somebody's head."""
        van, picture = box((300, 300, 1000, 800)), carpet()
        ImageDraw.Draw(picture).rectangle((300, 300, 1000, 800), fill=(30, 60, 160))
        head = (600, 420, 700, 560)
        ImageDraw.Draw(picture).ellipse(head, fill=(200, 160, 130))
        ImageDraw.Draw(picture).pieslice(head, 180, 360, fill=(60, 48, 39))
        ImageDraw.Draw(picture).rectangle((560, 560, 740, 1023), fill=(30, 30, 45))
        van.paste(0, (560, 560, 741, 801))
        ImageDraw.Draw(van).ellipse(head, fill=0)
        found = shade.find(picture.filter(ImageFilter.GaussianBlur(1)), van)
        if found is not None:
            self.assertLess(max(found.crop((560, 420, 740, 800)).getextrema()), 20)

    def test_a_dark_thing_with_an_edge_is_no_shade(self):
        picture = carpet()
        ImageDraw.Draw(picture).rectangle(self.TRUCK, fill=(190, 20, 30))
        ImageDraw.Draw(picture).rectangle((400, 701, 700, 760), fill=(30, 29, 27))  # a black box under it
        self.assertIsNone(shade.find(picture, box(self.TRUCK)))

    def test_nothing_on_plain_ground_and_nothing_without_a_marking(self):
        picture = carpet()
        ImageDraw.Draw(picture).rectangle(self.TRUCK, fill=(190, 20, 30))
        self.assertIsNone(shade.find(picture, box(self.TRUCK)))
        self.assertIsNone(shade.find(picture, Image.new("L", PHOTO)))

    def test_a_selection_in_many_small_pieces_takes_no_longer(self):
        """Leaves or gravel picked by their color: the look took half a minute, and Cancel had to wait for it."""
        specks = Image.new("L", (600, 400))
        specks.paste(255, (0, 0, 100, 100))
        specks.putdata([255 if y > 101 and x % 3 == y % 3 == 0 else value
                        for (y, x), value in zip(itertools.product(range(400), range(600)), specks.tobytes(), strict=True)])
        began = time.process_time()
        found = shade._outline(specks)
        self.assertLess(time.process_time() - began, 5)
        self.assertEqual((len(found), len(set(found))), (396 + 200 * 100, 396 + 200 * 100))
        self.assertEqual((found[:2], found[395:398], found[-1]), ([(0, 0), (1, 0)], [(0, 1), (0, 102), (3, 102)], (597, 399)))

    def test_a_scratch_casts_no_shade(self):
        """The first try on the test computer: a fold across two children's heads took their hair along."""
        hair = with_shade(carpet(), (300, 640, 800, 720))
        fold = strokes((20, [(330, 660), (770, 664)]), (20, [(980, 100), (960, 460)]))
        self.assertGreater(shade.find(hair, fold).getpixel((550, 700)), 100, "it looks like shade")
        image = self.job(True, fold, hair)
        self.assertTrue(image.widened is None or image.widened.getpixel((550, 700)) < 20)

    def job(self, ticked, marked=None, picture=None):
        svc = Service.__new__(Service)
        svc.app, svc.state = Mock(), auto.JobState(state="running")
        svc.selection = SimpleNamespace(outlined=lambda *_a: None)
        svc._cast_words = svc._cast_missed = ""
        photo, marked = (picture or self.scene()).convert("RGBA"), marked or box(self.TRUCK)
        image = PCImage(Mock(), "room.jpg", 0, _snapshot=(1, photo, marked))
        svc.bridge = SimpleNamespace(_snapshot=lambda _image: (photo, image.widened or marked))
        svc._take_cast_along, svc._check_document = Mock(), Mock()
        svc._remove_with = Mock(return_value=["layer"])
        svc._remove(image, {"removal": "rorem", "cast": ticked}, 7, 1)
        return image

    def test_the_tick_for_shadows_decides(self):
        self.assertGreater(self.job(True).widened.getpixel((550, 720)), 200)
        self.assertIsNone(self.job(False).widened)


class TheResults(unittest.TestCase):
    def layer(self, label, drawn=None):
        return SimpleNamespace(label=label, drawn=drawn)

    def test_a_smear_is_never_first(self):
        """A bird's belly at 17 % of the photo's resolution stood first, with two others at 41 %."""
        a, b, c = self.layer("RORem", 0.17), self.layer("FLUX 3", 0.41), self.layer("Ideogram", 0.41)
        self.assertEqual(removal_plan.clear_first([a, b, c]), [b, a, c])
        self.assertEqual(removal_plan.clear_first([b, a, c]), [b, a, c])
        d, e = self.layer("RORem", 0.73), self.layer("FLUX 3", 1.0)
        self.assertEqual(removal_plan.clear_first([d, e]), [d, e], "a little softer is no reason")

    def test_a_patch_without_ai_is_not_compared(self):
        patch_, soft = self.layer("Local"), self.layer("RORem", 0.3)
        self.assertEqual(removal_plan.clear_first([patch_, soft]), [patch_, soft])
        self.assertEqual(removal_plan.clear_first([soft, patch_]), [soft, patch_])
        self.assertEqual(removal_plan.clear_first([]), [])

    def test_a_scratch_is_not_judged_by_the_lines_under_it(self):
        """The face under a scratch is supposed to be there still. RORem's better repair was thrown away for that."""
        photo = Image.effect_noise(PHOTO, 60).convert("RGB")
        for marking, judged in ((strokes((18, [(300, 300), (900, 330)])), False), (box((300, 300, 700, 700)), True)):
            checks = RemovalChecks(photo, marking)
            layer = SimpleNamespace(origin=Rect(0, 0, *PHOTO), rgba=photo.convert("RGBA").tobytes(), mask_kind="pixels",
                                    mask=marking.tobytes())
            self.assertIs(checks.object_remains(layer), judged)

    def automatic(self, results, installed):
        svc = auto.service(Path("unused"), results, installed)
        svc._kept_first = lambda kept, _kind: kept
        svc.selection = SimpleNamespace(outlined=lambda *_a: None)
        image = PCImage(svc.bridge, "photo.jpg", 0)
        with patch.object(removal_plan.removal_table, "SIZES", auto.TABLE):
            layers = svc._remove_auto(image, svc.app, 7, 1)
        return svc, layers

    def test_a_rejected_result_is_not_spoken_of(self):
        """"RORem left the object in place. No other method suits a selection this size", under a repair by another."""
        picture, _selection = auto.scene()
        svc, layers = self.automatic({ROREM_ID: picture, LAMA_ID: auto.wall()}, (ROREM_ID, LAMA_ID))
        self.assertEqual([layer.label for layer in layers], ["LaMa"])
        self.assertEqual(svc.state.notices, [NOT_RIGHT])
        self.assertEqual(svc.state.notes[0][1], "done")

    def test_what_to_do_stands_before_what_went_along(self):
        """It was behind "1 more", under "Its edge and shadow were removed too"."""
        svc = Service.__new__(Service)
        svc.state, svc.app = auto.JobState(state="running"), Mock()
        svc._noted(NOT_RIGHT, _note_level(NOT_RIGHT))
        svc._noted(cast.notice("shadow"), "done")
        svc._noted(cast.NOT_FOUND, "info")
        self.assertEqual(canvas_say.ordered(svc.state.notes)[0][0], NOT_RIGHT)

    def test_what_to_do_about_a_shadow_stands_in_the_same_line(self):
        """The mug: one result with a dark smudge, and what helps was the second of two lines, behind "1 more"."""
        svc = Service.__new__(Service)
        svc.app, svc.state = Mock(), auto.JobState(state="running")
        svc.selection = SimpleNamespace(outlined=lambda *_a: None)
        svc._take_cast_along, svc._check_document = Mock(), Mock()
        svc._take_rim_along = lambda _image, **_k: setattr(svc, "_cast_words", RIM_WORDS)
        svc.bridge = SimpleNamespace(_snapshot=lambda _image: (None, None))
        svc._remove_with = lambda *_a, **_k: svc._noted(NOT_RIGHT, _note_level(NOT_RIGHT)) or ["layer"]
        svc._remove(PCImage(Mock(), "table.jpg", 0), {"removal": "rorem"}, 7, 1)
        self.assertEqual(svc.state.notes, [(NOT_RIGHT_SHADOW, "done")])
        self.assertEqual(svc.state.notices, [NOT_RIGHT_SHADOW])
        self.assertIn("paint over the shadow", NOT_RIGHT_SHADOW)

    def test_an_edge_is_not_called_a_shadow(self):
        """A dark smudge lay where the mug had stood, and the card said that its shadow was removed."""
        said = cast.notice(RIM_WORDS)
        self.assertNotIn("shadow were", said)
        self.assertNotIn("shadow", said, "nor is anybody sent to look for one: it stood under a patch of a napkin")
        self.assertNotIn("dge", said, "whose edge?")
        self.assertIn("shadow", FOOT_WORDS)

    def test_with_the_starter_models_the_second_result_is_made_another_way(self):
        """Two tries of RORem mistook the scene twice. The painter invents things now and then, so it comes second."""
        rorem, painter, lama = "rorem-sdxl", removal_plan.PAINTER, "lama-big"
        starters = {rorem, painter, lama}
        for share_ in (0.02, 0.3):
            self.assertEqual(removal_plan.steps(share_, starters), [(rorem, 1), (painter, 1)])
            self.assertEqual(removal_plan.steps(share_, starters, 4), [(rorem, 1), (painter, 1), (rorem, 1)], "more were asked for")
            self.assertEqual(removal_plan.steps(share_, starters, thin=True), [(rorem, 1), (lama, 1)])
            self.assertEqual(removal_plan.steps(share_, {rorem, lama}), [(rorem, 2)], "nobody to ask")
            self.assertEqual(removal_plan.planned(share_, starters), 2)
        self.assertEqual(removal_plan.steps(0.002, starters)[:2], [(rorem, 1), (lama, 1)])  # as it was
        strong = {ROREM_ID, LAMA_ID, "remote-flux3-klein-nvfp4", painter}
        self.assertNotIn(painter, [m for m, _n in removal_plan.steps(0.1, strong)])

    def repair(self, photo, spot, colour):
        """A repair of ``spot`` that shows the plain ground, or a thing of ``colour`` in the middle of it."""
        made = photo.copy()
        made.paste((150, 110, 70), spot)
        if colour:
            ImageDraw.Draw(made).ellipse((spot[0] + 60, spot[1] + 100, spot[2] - 60, spot[3] - 10), fill=colour)
        return SimpleNamespace(origin=Rect(0, 0, *PHOTO), rgba=made.convert("RGBA").tobytes(), mask_kind="", mask=None,
                               label="", drawn=1.0)

    def test_a_thing_the_painter_invented_is_recognized(self):
        """A stone lay on the table where the mug had stood."""
        table, spot = Image.new("RGB", PHOTO, (150, 110, 70)), (500, 300, 900, 700)
        ImageDraw.Draw(table).rectangle(spot, fill=(40, 60, 160))
        checks, clean = RemovalChecks(table, box(spot)), self.repair(table, spot, None)
        self.assertTrue(checks.invented(self.repair(table, spot, (225, 215, 200)), clean))
        self.assertFalse(checks.invented(self.repair(table, spot, (165, 122, 82)), clean), "a little lighter there")
        busy = Image.effect_noise(PHOTO, 120).convert("RGB")
        other = RemovalChecks(busy, box(spot))
        self.assertFalse(other.invented(self.repair(busy, spot, (225, 215, 200)), clean), "nobody can tell in a crowd")
        smear = self.repair(table, spot, (70, 50, 35))
        self.assertFalse(checks.invented(clean, smear), "RORem left a dark smear, and the painter's clean table was hidden")
        self.assertTrue(checks.invented(smear, clean))
        line = strokes((18, [(300, 300), (900, 330)]))
        self.assertFalse(RemovalChecks(table, line).invented(self.repair(table, spot, (225, 215, 200)), clean))

    def test_an_invented_thing_is_not_shown(self):
        wall, (_photo, selection) = auto.wall(), auto.scene()
        stone = wall.copy()
        x0, y0, x1, y1 = selection.getbbox()
        ImageDraw.Draw(stone).ellipse((x0 + 4, y0 + 4, x1 - 4, y1 - 4), fill=(250, 40, 40))
        rorem, painter = "rorem-sdxl", removal_plan.PAINTER
        for made, shown, said in ((stone, 1, [NOT_RIGHT]), (wall, 2, [])):
            svc = auto.service(Path("unused"), {rorem: wall, painter: made}, (ROREM_ID,))
            svc._kept_first = lambda kept, _kind: kept
            svc.selection = SimpleNamespace(outlined=lambda *_a: None)
            svc.app.installed_models = lambda _mode: [SimpleNamespace(id=i, name=i) for i in (rorem, painter)]
            layers = svc._remove_auto(PCImage(svc.bridge, "photo.jpg", 0), svc.app, 7, 1)
            self.assertEqual((len(layers), svc.state.notices), (shown, said))

    def test_a_thin_marking_never_goes_to_the_painter(self):
        calls = []
        svc = auto.service(Path("unused"), {})
        svc.app.installed_models = lambda _mode: [SimpleNamespace(id=i, name=i) for i in ("rorem-sdxl", removal_plan.PAINTER, "lama-big")]
        size = auto.SIZE
        for marking, second in ((box((0, 100, 239, 104), size=size), "lama-big"), (box((60, 60, 160, 140), size=size), removal_plan.PAINTER)):
            calls.clear()
            svc.bridge.selection = marking
            svc._remove_with = lambda _image, _app, method, _seed, _n, **_o: calls.append(method) or []
            with self.assertRaises(RuntimeError):
                svc._remove_auto(PCImage(svc.bridge, "photo.jpg", 0), svc.app, 7, 1)
            self.assertEqual([m for m in calls if m != TEXTURE_REMOVAL], ["rorem-sdxl", second])

    def test_the_menus_own_method_is_called_by_its_name(self):
        """"1 of 1  active" stood on the card."""
        svc = Service.__new__(Service)
        svc.app = app = Mock()
        app.settings = SimpleNamespace(remote_fibo=False)
        app.removal_model_available.return_value = SimpleNamespace(id="lama-big")
        layer = SimpleNamespace(name="", label="")
        app.generative_fill.return_value = [layer]
        svc._remove_with(SimpleNamespace(pending_group=""), app, "default", 7, 1)
        self.assertEqual(layer.label, "LaMa")
        app.removal_model_available.return_value = None
        app.active_model_id.return_value = "dream"
        app.installed_models.return_value = [SimpleNamespace(id="dream", name="DreamShaper 8")]
        svc._remove_with(SimpleNamespace(pending_group=""), app, "default", 7, 1)
        self.assertEqual(layer.label, "DreamShaper 8")

    def test_no_method_is_named_while_it_is_only_looked_whether_a_patch_would_do(self):
        svc = Service.__new__(Service)
        svc.state = state = auto.JobState(state="running")
        seen = []
        svc.bridge = SimpleNamespace(remove_with_texture=lambda *_a, **_k: seen.append(state.model) or [])
        app = Mock(job_state=state)
        with patch.object(WebRunner, "run", lambda self, job: job(None, None, None)), patch.object(WebRunner, "done"):
            svc._remove_with(Mock(), app, TEXTURE_REMOVAL, 7, 1, smooth_only=True)
            svc._remove_with(Mock(), app, TEXTURE_REMOVAL, 7, 1)
        self.assertEqual(seen[0], "")
        self.assertEqual(names.result(seen[1]), "Patch without AI")

    def test_h3_says_what_it_does_and_comes_last(self):
        self.assertEqual(names.model("MiniMax H3 Image", H3_IMAGE_ID, "remove"),
                         "Copies from the surroundings, for grass, walls, sky (MiniMax H3)")
        facts = {"models": {"remove": [(H3_IMAGE_ID, "H3"), (ROREM_ID, "RORem"), (LAMA_ID, "LaMa")]}}
        self.assertEqual(list(bar.removal_choices(facts, existing_server=True).values()), [TEXTURE_REMOVAL, ROREM_ID, LAMA_ID, H3_IMAGE_ID])


class TheTickForShadows(unittest.TestCase):
    """It could do nothing while the part that finds them was on its way, and nobody was told."""

    def texts(self, rig, why):
        rig.service.shadow_waits.return_value = why
        rig.canvas.sync()
        strip = rig.canvas.strips["remove"]
        return [strip.cv.itemcget(i, "text") for i in strip.cv.find_all() if strip.cv.type(i) == "text"]

    def test_it_says_so_beforehand_and_no_longer_than_needed(self):
        rig = canvas.CanvasTests("test_default_paint")
        self.addCleanup(rig.doCleanups)
        rig.setUp()
        rig.bar._update()
        rig.canvas.invoke("remove", None, None)
        self.assertIn(setup_words.NO_SHADOW_YET[0], self.texts(rig, setup_words.WHY_NO_SHADOW["coming"].format(soon="about 5 minutes")))
        self.assertIn("Include shadows and reflections", self.texts(rig, ""))

    def test_only_while_this_setup_is_getting_the_part(self):
        setup = setup_run.Setup.__new__(setup_run.Setup)
        setup.wish = SimpleNamespace(made=1.0, finished=0.0, way="here", paused=False)
        item = SimpleNamespace(part="select", state="waiting", why="network")
        setup._seen = setup_view.Look(items=[item])
        self.assertEqual(setup.on_its_way("select"), "coming")
        item.state = "done"
        self.assertFalse(setup.on_its_way("select"))
        item.state, setup.wish.finished = "waiting", 2.0
        self.assertFalse(setup.on_its_way("select"))
        setup._seen = None
        self.assertFalse(setup.on_its_way("select"))

    def test_the_service_asks_only_where_select_runs_here(self):
        svc = Service.__new__(Service)
        svc.app = Mock()
        svc.setup = Mock(spec=setup_run.Setup)
        svc.setup.on_its_way.return_value, svc.setup.until.return_value = "coming", "about 5 minutes"
        svc.app_for = lambda _mode: svc.app
        self.assertIn("about 5 minutes", svc.shadow_waits())
        for how, says in (("paused", "press Go on"), ("needs", "needs you")):
            svc.setup.on_its_way.return_value = how
            self.assertIn(says, svc.shadow_waits())
            self.assertNotIn("on its way", svc.shadow_waits())
        svc.app_for = lambda _mode: Mock()
        self.assertEqual(svc.shadow_waits(), "")
        svc.setup = None
        self.assertEqual(svc.shadow_waits(), "")


    def test_a_paused_or_failed_setup_is_not_on_its_way(self):
        """"It will be here in about 9 minutes" could stand there for good."""
        item, engine = setup_view.Item, setup_view.ENGINE
        for paused, items, how in (
            (True, [item("select", "held")], "paused"),
            (False, [item("select", "failed"), item("people", "running")], "needs"),
            (False, [item(engine, "failed"), item("select", "queued")], "needs"),
            (False, [item("small", "waiting", why="disk"), item("select", "queued")], "needs"),
            (False, [item("people", "failed"), item("select", "running")], "coming"),
        ):
            with self.subTest(paused=paused, items=[(i.part, i.state) for i in items]):
                setup = setup_run.Setup.__new__(setup_run.Setup)
                setup.wish = SimpleNamespace(made=1.0, finished=0.0, way="here", paused=paused)
                setup._seen = setup_view.Look(items=items)
                self.assertEqual(setup.on_its_way("select"), how)


class LargePhotos(unittest.TestCase):
    """LaMa worked at a line in a photo of 24 megapixels for seven minutes: its passes did not fit the graphics card, and
    Windows lends ordinary memory instead of refusing."""

    def test_a_pass_never_takes_more_than_the_card_has(self):
        self.assertEqual(workflow.lama_limit(0), 0.0)
        for gigabytes in (8, 12, 24):
            card = gigabytes * 1024**3
            self.assertLess(workflow.lama_limit(card) * 1e6 * 915, 0.75 * card)
        self.assertGreater(workflow.lama_limit(8 * 1024**3), 5)

    def test_the_engine_is_asked_for_its_card_and_the_node_is_told(self):
        from test_roo_core import FakeInfo, removal_request

        from roodini.backends.comfy import ComfyBackend

        for device, limit in (({"type": "cuda", "vram_total": 12 * 1024**3}, 9.9), ({"type": "cpu", "vram_total": 64 * 1024**3}, 0.0), (None, 0.0)):
            client = FakeInfo("INPAINT_ExpandMask", "RoodiniLamaNative")
            if device:
                client.system_stats = lambda device=device: {"devices": [device]}
            caps = ComfyBackend(client=client).capabilities()
            graph = workflow.build_removal(removal_request(), "a.png [temp]", "m.png [temp]", 1, caps)
            self.assertAlmostEqual(graph["remove"]["inputs"]["max_megapixels"], limit, places=1)

    def test_the_card_says_how_soft_it_got(self):
        size = (6000, 4000)
        hole = box((300, 10, 420, 2500), (4900, 10, 5100, 1300), size=size).tobytes()
        self.assertEqual(App._lama_scale(*size, hole, 0.0), 1.0)
        self.assertEqual(App._lama_scale(*size, hole, 30.0), 1.0)
        self.assertLess(App._lama_scale(*size, hole, 9.9), 0.7)
        self.assertEqual(App._lama_scale(400, 300, bytes(120000), 9.9), 1.0)


class TheWords(unittest.TestCase):
    def test_nobody_is_told_that_it_need_not_be_neat(self):
        guide = (ROOT / "photocraft/README.md").read_text(encoding="utf-8")
        for text in (guide, setup_words.S["sky.paint"].lines[0], setup_words.S["person.paint"].lines[0]):
            self.assertNotIn("need not be neat", text)
        self.assertIn("keep off what should stay", setup_words.S["person.paint"].lines[0])
        self.assertIn("keep off what should stay", guide)
        self.assertEqual(geometry.layer_mask_grow(geometry.mask_params(Rect(0, 0, 400, 400), 1.0), True), 48)  # GIMP's, as it was


if __name__ == "__main__":
    unittest.main()
