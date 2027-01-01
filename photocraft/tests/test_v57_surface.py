# SPDX-License-Identifier: Apache-2.0
"""A new surface goes right up to what stands on it (surface.py); an edit of the whole photo shows only the place it has
changed (changed_place.py); and the thing that an Edit's words name (named_thing.py)."""

import random
import tempfile
import unittest
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import test_added as adding
import test_auto_edit as auto
import test_same_photo as same
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat
from roodini_photocraft import added, canvas_say, changed_place, named_thing, outcome, surface
from roodini_photocraft.bridge import PCImage, PCLayer

from roodini.app import App
from roodini.geometry import Rect
from roodini.png import encode
from roodini.remote_models import H3_IMAGE_ID, QWEN21_LIGHTNING_ID

SIZE = (900, 600)
DARK, LIGHT, PLATE, STEEL = (60, 30, 20), (225, 190, 135), (238, 232, 222), (140, 145, 150)


def table(color, size=SIZE):
    """A plate and a fork on a table of ``color``, with the soft edges a camera draws."""
    picture = Image.new("RGB", (size[0] * 2, size[1] * 2), color)
    draw = ImageDraw.Draw(picture)
    draw.ellipse((700, 200, 1600, 1100), fill=PLATE)
    for tooth in range(4):
        draw.rectangle((200 + tooth * 44, 200, 218 + tooth * 44, 460), fill=STEEL)
    draw.rectangle((200, 440, 350, 1000), fill=STEEL)
    return picture.resize(size, Image.Resampling.LANCZOS)


def picked(size=SIZE):
    """The table as Select outlines it: the teeth are one block to it, and it ends two pixels before the photo does."""
    chosen = Image.new("L", size, 255)
    draw = ImageDraw.Draw(chosen)
    draw.ellipse((350, 100, 800, 550), fill=0)
    draw.rectangle((100, 100, 175, 500), fill=0)
    return chosen.filter(ImageFilter.GaussianBlur(1))


def fitted(photo, made, chosen, times=1):
    """What is seen of ``made`` after ``surface``, and the job's image."""
    image = SimpleNamespace(widened=None)
    behind = surface.Behind(SimpleNamespace(app=SimpleNamespace(log=SimpleNamespace(info=lambda *a: None))), image, photo, chosen)
    for _ in range(times):
        layer = PCLayer(id=None, name="", origin=Rect(0, 0, *photo.size), rgba=made.convert("RGBA").tobytes(), mask_kind="selection")
        behind.fit([layer])
    mask = Image.frombytes("L", photo.size, layer.mask)
    return Image.composite(made, photo, mask), layer, image


class UpToTheThing(unittest.TestCase):
    """She made the dark table light, and a dark ring lay around her plate and dark wood between the teeth of the fork."""

    def test_no_ring_no_old_wood_between_the_teeth_and_the_plate_is_her_own(self):
        photo, made = table(DARK), table(LIGHT)
        made.paste((250, 200, 200), (500, 300, 520, 320))  # the model has also changed something on the plate
        seen, layer, _image = fitted(photo, made, picked())
        self.assertEqual((layer.mask_kind, layer.feather, layer.grow), ("pixels", 0.0, 0))
        wanted = table(LIGHT)
        apart = ImageChops.difference(seen, wanted).convert("L")
        self.assertLess(apart.getextrema()[1], 40)  # nowhere anything of the dark table, at the edges of the photo neither
        self.assertEqual(seen.crop((420, 170, 730, 480)).tobytes(), photo.crop((420, 170, 730, 480)).tobytes())
        self.assertEqual(Image.frombytes("RGBA", SIZE, layer.rgba).getpixel((510, 310)), (*photo.getpixel((510, 310)), 255))

    def test_as_it_was_before(self):
        """What the fade over a tenth of the area had left, so that the test above says something."""
        from roodini.auto_feather import feather_selection

        photo, made, chosen = table(DARK), table(LIGHT), picked()
        old = Image.frombytes("L", SIZE, feather_selection(chosen.tobytes(), *SIZE, 10.0, canvas_edges=(True,) * 4))
        apart = ImageChops.difference(Image.composite(made, photo, old), table(LIGHT)).convert("L")
        self.assertGreater(apart.getextrema()[1], 100)

    def test_what_is_broad_was_left_out_on_purpose(self):
        """The path was picked, not the grass beside it, though the model has put snow on both."""
        photo, made = Image.new("RGB", SIZE, (90, 85, 80)), Image.new("RGB", SIZE, (235, 238, 245))
        for picture, grass in ((photo, (95, 100, 70)), (made, (232, 236, 240))):
            ImageDraw.Draw(picture).rectangle((0, 0, 900, 300), fill=grass)
        chosen = Image.new("L", SIZE)
        ImageDraw.Draw(chosen).rectangle((0, 301, 900, 600), fill=255)
        seen, _layer, _image = fitted(photo, made, chosen)
        self.assertEqual(seen.crop((0, 0, 900, 290)).tobytes(), photo.crop((0, 0, 900, 290)).tobytes())

    def test_a_glass_that_the_table_shines_through_stays(self):
        photo, made, chosen = table(DARK), table(LIGHT), picked()
        for picture, beer in ((photo, (50, 25, 5)), (made, (215, 140, 10))):
            ImageDraw.Draw(picture).rectangle((40, 380, 90, 520), fill=beer)
        ImageDraw.Draw(chosen).rectangle((40, 380, 90, 520), fill=0)
        seen, _layer, _image = fitted(photo, made, chosen)
        self.assertEqual(seen.getpixel((65, 450)), (50, 25, 5))

    def test_a_wide_haze_stays_one(self):
        """Far back in a lawn Select's model was not sure, and hard patches of snow lay on the grass."""
        photo, made = Image.new("RGB", SIZE, (70, 120, 50)), Image.new("RGB", SIZE, (240, 242, 248))
        chosen = Image.new("L", SIZE)
        ImageDraw.Draw(chosen).rectangle((0, 300, 900, 600), fill=255)
        for y in range(200, 300):
            ImageDraw.Draw(chosen).line((0, y, 900, y), fill=round((y - 200) * 2.55))
        _seen, layer, _image = fitted(photo, made, chosen)
        mask = Image.frombytes("L", SIZE, layer.mask)
        levels = [mask.getpixel((450, y)) for y in range(210, 300, 10)]
        self.assertLess(max(b - a for a, b in pairwise(levels)), 60)
        self.assertEqual((mask.getpixel((450, 150)), mask.getpixel((450, 400))), (0, 255))

    def test_the_next_model_paints_where_the_first_one_found_gaps(self):
        _seen, _layer, image = fitted(table(DARK), table(LIGHT), picked())
        between = (115, 160)
        self.assertGreater(image.widened.getpixel(between), 200)
        self.assertEqual(picked().getpixel(between), 0)
        self.assertEqual(image.widened.getpixel((575, 325)), 0)  # not on the plate

    def garden(self, ground, hose):
        """A hose lies in a coil on the grass, and runs out of the picture. The ground has the grain of grass or leaves."""
        picture = Image.effect_noise(SIZE, 24).convert("L")
        picture = Image.merge("RGB", [picture.point(lambda v, c=c: max(0, min(255, c + v - 128))) for c in ground])
        draw = ImageDraw.Draw(picture)
        if hose is not None:
            draw.ellipse((300, 150, 600, 400), outline=hose, width=9)
            draw.line((590, 300, 900, 420), fill=hose, width=9)
        return picture

    def test_a_hose_that_the_model_has_covered_with_leaves_stays_whole(self):
        """The left part of the coil was torn off, with ragged holes in the grass inside it."""
        grass, leaves, hose = (40, 62, 28), (190, 105, 45), (62, 70, 76)
        photo, made, inside = self.garden(grass, hose), self.garden(leaves, None), self.garden(grass, None)
        dice, draw = random.Random(3), ImageDraw.Draw(inside)
        for _ in range(60):  # some leaves lie in the coil too
            x, y = dice.randrange(300, 600), dice.randrange(150, 400)
            draw.ellipse((x - 9, y - 9, x + 9, y + 9), fill=leaves)
        coil = Image.new("L", SIZE)
        ImageDraw.Draw(coil).ellipse((304, 154, 596, 396), fill=255)
        made.paste(inside, mask=coil)
        chosen = Image.new("L", SIZE, 255)
        draw = ImageDraw.Draw(chosen)
        draw.ellipse((299, 149, 601, 401), fill=0)
        draw.line((590, 300, 900, 420), fill=0, width=11)
        seen, layer, _image = fitted(photo, made, chosen.filter(ImageFilter.GaussianBlur(1)))
        line = Image.new("L", SIZE)  # the middle of the hose
        ImageDraw.Draw(line).ellipse((303, 153, 597, 397), outline=255, width=3)
        self.assertLess(ImageStat.Stat(ImageChops.difference(seen, photo).convert("L"), line).mean[0], 12)
        self.assertEqual(ImageStat.Stat(Image.frombytes("L", SIZE, layer.mask).crop((380, 220, 520, 330))).extrema[0][1], 0)

    def test_a_hose_that_the_model_has_painted_over_is_still_there(self):
        """FIBO had put grass over it, and with the new edge from both sides nothing of it was left."""
        grass, hose, run = (40, 62, 28), (150, 60, 50), (0, 100, 900, 400)
        photo, made, chosen, line = self.garden(grass, None), self.garden((52, 80, 36), None), Image.new("L", SIZE, 255), Image.new("L", SIZE)
        chosen.paste(0, (400, 0, 560, 600))  # somebody stands there, over the hose
        photo.paste((40, 40, 90), (400, 0, 560, 600))
        made.paste((40, 40, 90), (400, 0, 560, 600))
        ImageDraw.Draw(photo).line(run, fill=hose, width=7)
        ImageDraw.Draw(chosen).line(run, fill=0, width=7)
        ImageDraw.Draw(line).line(run, fill=255, width=2)
        line.paste(0, (390, 0, 570, 600))
        seen, _layer, _image = fitted(photo, made, chosen.filter(ImageFilter.GaussianBlur(1)))
        self.assertLess(ImageStat.Stat(ImageChops.difference(seen, photo).convert("L"), line).mean[0], 4)
        self.assertLess(ImageStat.Stat(ImageChops.difference(seen, made).convert("L").crop((20, 300, 380, 590))).mean[0], 1)

    def test_a_wing_that_has_become_a_little_like_the_snow_is_no_gap(self):
        """A pale patch lay in the wing of a robin: its feathers, one by one, looked like the branch that was selected too."""
        photo, made = Image.new("RGB", SIZE, (120, 105, 92)), Image.new("RGB", SIZE, (176, 178, 184))
        for picture, wing, shaft in ((photo, (122, 104, 88), (60, 44, 30)), (made, (172, 172, 176), (60, 44, 30))):
            draw = ImageDraw.Draw(picture)
            draw.rectangle((0, 200, 900, 600), fill=wing)
            for x in range(-400, 900, 12):
                draw.line((x, 600, x + 400, 200), fill=shaft, width=3)
        made.paste((95, 85, 75), (0, 330, 900, 600))
        chosen = Image.new("L", SIZE)
        chosen.paste(255, (0, 0, 900, 200))
        _seen, layer, _image = fitted(photo, made, chosen)
        self.assertEqual(ImageStat.Stat(Image.frombytes("L", SIZE, layer.mask).crop((0, 215, 900, 600))).extrema[0][1], 0)

    def test_what_one_model_has_painted_over_is_not_taken_from_the_next(self):
        """The teeth of a fork are found anew in each picture."""
        photo, made = table(DARK), table(LIGHT)
        other = made.copy()  # it has left the dark wood between the teeth
        other.paste(photo.crop((100, 100, 176, 501)), (100, 100))
        image = SimpleNamespace(widened=None)
        behind = surface.Behind(SimpleNamespace(app=SimpleNamespace(log=SimpleNamespace(info=lambda *a: None))), image, photo, picked())
        layers = [PCLayer(id=None, name="", origin=Rect(0, 0, *SIZE), rgba=picture.convert("RGBA").tobytes(), mask_kind="selection")
                  for picture in (made, other)]
        behind.fit(layers)
        between = [Image.frombytes("L", SIZE, layer.mask).getpixel((115, 160)) for layer in layers]
        self.assertEqual(between, [255, 0])

    def test_a_large_photo_too(self):
        size = (2400, 1600)
        photo, made = (table(color).resize(size, Image.Resampling.BICUBIC) for color in (DARK, LIGHT))
        seen, layer, _image = fitted(photo, made, picked().resize(size, Image.Resampling.BILINEAR))
        self.assertEqual(len(layer.mask), size[0] * size[1])
        self.assertLess(ImageStat.Stat(ImageChops.difference(seen, made).convert("L").crop((880, 240, 2140, 1500))).extrema[0][1], 40)


class WhichSelections(unittest.TestCase):
    def concerns(self, chosen, exact=True):
        return surface.concerns(table(DARK), chosen, chosen if exact else None)

    def test_only_what_lies_behind_something_and_ends_at_its_edge(self):
        self.assertTrue(self.concerns(picked()))
        self.assertTrue(self.concerns(picked(), exact=False))  # an artist's own careful selection
        almost = Image.new("L", SIZE)  # the outline of a floor often ends a little before the photo does
        almost.paste(picked().crop((3, 200, 897, 598)), (3, 200))
        self.assertTrue(self.concerns(almost))
        box, thing = Image.new("L", SIZE), ImageChops.invert(picked())
        box.paste(255, (0, 0, 900, 350))
        self.assertFalse(self.concerns(box, exact=False))  # drawn across the plate: it fades on the inside as ever
        self.assertFalse(self.concerns(thing))
        self.assertFalse(self.concerns(picked().filter(ImageFilter.GaussianBlur(25))))  # the artist's own feather stays


class Jobs(unittest.TestCase):
    """Through Automatic and through a model picked by hand."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.svc = svc = auto.service(Path(folder.name), {}, installed=(QWEN21_LIGHTNING_ID, H3_IMAGE_ID))
        svc.bridge = self.bridge = adding.Bridge(Path(folder.name), picked())
        self.bridge.before = table(DARK)
        self.asked, self.made = [], table(LIGHT)
        svc.app.generative_fill = self.fill
        type(svc.app).choosing = App.choosing
        svc.app.job_options = {}
        self.image = PCImage(self.bridge, "salmon.jpg", 0)

    def fill(self, image, prompt, negative, variations, strength, seed, model, remove=False, **_more):
        used = self.bridge._snapshot(image)[1] if image.widened is None else image.widened
        self.asked.append((model, dict(self.svc.app.job_options), used.copy()))
        picture = encode(*SIZE, self.made.convert("RGBA").tobytes(), 4)
        return self.bridge.insert_results(image, [picture] * variations, Rect(0, 0, *SIZE), "Generative Fill", 0.0, None,
                                          mask_pixels=used.tobytes())

    def seen(self, layer):
        return Image.composite(self.made, self.bridge.before, Image.frombytes("L", SIZE, layer.mask))

    def test_automatic(self):
        layers = self.svc._edit_auto(self.image, self.svc.app, "make the table light wood", "", None, 7, 1)
        self.assertGreaterEqual(len(layers), 2)
        for layer in layers:
            self.assertLess(ImageChops.difference(self.seen(layer), self.made).convert("L").getextrema()[1], 40)
        for _model, options, used in self.asked:
            self.assertIs(options["auto_feather"], False)
            self.assertIs(options["whole_picture"], True)  # between the teeth it is far from the selection
            self.assertGreater(ImageStat.Stat(used).mean[0], ImageStat.Stat(picked()).mean[0])
        self.assertGreater(self.asked[1][2].getpixel((115, 160)), 200)  # the second model is let in between the teeth

    def by_hand(self):
        model = SimpleNamespace(id=QWEN21_LIGHTNING_ID, name="Qwen", template="qwen21_edit", capabilities=("fill",))
        saved = {"auto_feather": True, "auto_feather_percent": 10.0}
        with (patch.object(self.svc.app, "installed_models", return_value=[model]),
              patch.object(self.svc.app, "option", lambda name: {**saved, **self.svc.app.job_options}.get(name))):
            return self.svc._edit_by_hand(self.image, self.svc.app, {"prompt": "make the table light wood"}, 7, 1, model.id)

    def test_a_model_picked_by_hand(self):
        layer, = self.by_hand()
        self.assertLess(ImageChops.difference(self.seen(layer), self.made).convert("L").getextrema()[1], 40)

    def test_with_something_to_add_as_well(self):
        """Both the look for the added thing and the new edge ask for the model's whole picture."""
        model = SimpleNamespace(id=QWEN21_LIGHTNING_ID, name="Qwen", template="qwen21_edit", capabilities=("fill",))
        saved = {"auto_feather": True, "auto_feather_percent": 10.0}
        with (patch.object(self.svc.app, "installed_models", return_value=[model]),
              patch.object(self.svc.app, "option", lambda name: {**saved, **self.svc.app.job_options}.get(name)),
              patch.object(added.NoLook, "options", {"whole_picture": True})):
            self.assertEqual(len(self.svc._edit_by_hand(self.image, self.svc.app, {"prompt": "add a cloth"}, 7, 2, model.id)), 2)

    def test_whoever_has_set_the_feather_keeps_it(self):
        for name, settings in {"another amount": {"auto_feather_percent": 25.0}, "off": {"auto_feather": False}}.items():
            with self.subTest(name), self.svc.app.choosing(**settings), patch.object(surface, "begin") as begin:
                self.image = PCImage(self.bridge, "salmon.jpg", 0)
                self.by_hand()
                begin.assert_not_called()


class ThePlace(unittest.TestCase):
    """She asked for a ring around her plate to go, and got another salmon."""

    def anew(self, picture):
        """As a model paints a photo again: a trace bluer, softer and a pixel to the side."""
        red, green, blue = ImageChops.offset(picture.filter(ImageFilter.GaussianBlur(0.8)), 1, 0).split()
        return Image.merge("RGB", (red.point(lambda v: max(0, v - 4)), green, blue.point(lambda v: min(255, v + 5))))

    def test_only_what_has_changed_is_shown(self):
        photo = same.scene(3, (1200, 800))
        wished = photo.copy()
        ImageDraw.Draw(wished).ellipse((500, 300, 640, 420), fill=(250, 240, 20))
        result = self.anew(wished)
        mask = changed_place.place(photo, result)
        self.assertGreater(ImageStat.Stat(mask.crop((505, 330, 635, 390))).extrema[0][0], 250)
        self.assertLess(ImageStat.Stat(mask).mean[0] / 255, 0.06)
        shown = Image.composite(changed_place.fitted(photo, result, mask), photo, mask)
        self.assertEqual(shown.crop((0, 0, 1200, 250)).tobytes(), photo.crop((0, 0, 1200, 250)).tobytes())

    def test_a_ring_that_goes(self):
        photo = table(LIGHT)
        ringed = photo.copy()
        ImageDraw.Draw(ringed).ellipse((346, 96, 804, 554), outline=(50, 30, 25), width=5)
        mask = changed_place.place(ringed, self.anew(photo))
        self.assertGreater(ImageStat.Stat(mask, ringed.convert("L").point(lambda v: 255 if v < 60 else 0)).mean[0], 250)
        self.assertEqual(mask.getpixel((575, 325)), 0)  # what lies on the plate stays hers

    def test_nothing_and_everything_have_no_place(self):
        photo = same.scene(3, (1200, 800)).filter(ImageFilter.GaussianBlur(1.2))  # with the edges a camera draws
        nothing = changed_place.place(photo, self.anew(photo))
        self.assertTrue(nothing is None or ImageStat.Stat(nothing).mean[0] < 1)
        self.assertIsNone(changed_place.place(photo, same.scene(5, (1200, 800))))

    def test_a_wire_that_would_go_only_in_parts(self):
        photo = Image.new("RGB", (1200, 800), (120, 170, 220))
        wire = photo.copy()
        for x in range(1200):  # fainter and fainter
            wire.putpixel((x, 200 + x // 6), tuple(level - 70 + x // 18 for level in (120, 170, 220)))
        self.assertIsNone(changed_place.place(wire, photo))

    def test_a_room_that_has_become_brighter_all_over(self):
        """A cloud with an edge lay on the wall: only where it was clearly brighter the result was shown."""
        photo = Image.new("L", (1200, 800), 170)
        light = Image.linear_gradient("L").rotate(90).resize(photo.size).point(lambda v: round(6 + 46 * (v / 255) ** 4))
        photo, result = (Image.merge("RGB", [wall] * 3) for wall in (photo, ImageChops.add(photo, light)))
        self.assertIsNone(changed_place.place(photo, result))

    def test_the_narrow_roof_of_a_car_too(self):
        """It lies between the sky and a dark window: any brightness between these two counted as no change, and the roof
        stayed silver on a red car."""
        def car(roof, paint):
            picture = Image.new("RGB", (1024, 700), (206, 210, 214))
            draw = ImageDraw.Draw(picture)
            draw.rectangle((200, 300, 800, 420), fill=(48, 56, 58))
            draw.rectangle((200, 296, 800, 299), fill=roof)
            draw.rectangle((200, 420, 800, 560), fill=paint)
            return picture.filter(ImageFilter.GaussianBlur(0.8))

        mask = changed_place.place(car((172, 176, 180), (150, 152, 156)), car((190, 120, 118), (176, 62, 58)))
        for x in range(210, 790, 40):
            self.assertGreater(mask.getpixel((x, 298)), 240, x)
        self.assertEqual(mask.getpixel((500, 100)), 0)

    def test_a_trace_of_color_along_an_edge_is_no_change(self):
        photo = Image.new("RGB", (1024, 700), (150, 150, 150))
        ImageDraw.Draw(photo).rectangle((300, 0, 340, 700), fill=(120, 120, 120))
        result = photo.copy()
        ImageDraw.Draw(result).rectangle((300, 0, 301, 700), fill=(140, 116, 116))
        self.assertIsNone(changed_place.place(photo, result))

    def test_which_wishes(self):
        for prompt in ("remove the dark ring around the plate, white plate", "Add a small dog", "make the red car blue",
                       "change the color of the mug to green", "replace the tulips with white roses", "make her hair red",
                       "make the fence dark green", "make the living room walls blue"):
            self.assertTrue(changed_place.concerns(prompt), prompt)
        for prompt in ("make it night", "remove the power lines", "take the scratches away", "make the room look modern",
                       "make the old man smile", "as a watercolor", "replace the background with a beach", "make it nicer", "",
                       "make the room bright", "make my living room dark", "make the kitchen light", "make the house bright",
                       "make the evening dark", "make the room white", "remove the hairs on the lens", "remove the darkness"):
            self.assertFalse(changed_place.concerns(prompt), prompt)


class WholePhotoJobs(same.JobTests):
    """The line under the results, and the photo's own pixels. The tests of same_photo hold here as well."""

    def seen(self, layer):
        mask = Image.frombytes("L", layer.origin.size, layer.mask)
        return Image.composite(Image.frombytes("RGBA", layer.origin.size, layer.rgba).convert("RGB"), self.bridge.before, mask)

    def test_a_wish_about_one_thing_leaves_the_rest_alone(self):
        for layer in self.run_auto():
            self.assertLess(ImageStat.Stat(Image.frombytes("L", layer.origin.size, layer.mask)).mean[0], 40)
            self.assertEqual(self.seen(layer).crop((0, 200, 480, 400)).tobytes(),
                             self.bridge.before.crop((0, 200, 480, 400)).tobytes())
        self.assertNotIn(changed_place.ANEW, self.notes())

    def test_any_other_says_that_all_was_painted_anew(self):
        for prompt, said in (("make it night", True), ("turn it into a cartoon", False)):
            with self.subTest(prompt):
                self.svc.state.notes.clear()
                self.image = PCImage(self.bridge, "market.jpg", 0)
                self.run_auto(prompt=prompt)
                self.assertEqual(changed_place.ANEW in self.notes(), said)

    def test_another_picture_is_never_mixed_with_the_photo(self):
        self.asked = []
        self.draws = {QWEN21_LIGHTNING_ID: [False]}
        layer, = self.fill(self.image, "", "", 1, None, 7, QWEN21_LIGHTNING_ID)
        before = layer.mask, layer.rgba
        with patch.object(changed_place, "place") as place:
            changed_place.finish(self.svc, self.image, "make the car red", [layer])
        place.assert_not_called()
        self.assertEqual((layer.mask, layer.rgba, self.notes()), (*before, [changed_place.ANEW]))

    def test_an_edit_of_a_selection_says_nothing(self):
        self.bridge.chosen.paste(0, (0, 0, 400, 300))
        layer, = self.fill_one()
        before = layer.mask
        changed_place.finish(self.svc, self.image, "make it night", [layer])
        self.assertEqual((layer.mask, self.notes()), (before, []))

    def fill_one(self):
        self.draws = {QWEN21_LIGHTNING_ID: [True]}
        return self.fill(self.image, "make it night", "", 1, None, 7, QWEN21_LIGHTNING_ID)

    def test_its_button_points_at_the_thing(self):
        self.assertEqual(canvas_say.answers(changed_place.ANEW), ("point",))
        self.assertEqual(outcome.ACTIONS["point"], "Point at it")


for _name in [name for name in dir(same.JobTests) if name.startswith("test_") and name not in WholePhotoJobs.__dict__]:
    setattr(WholePhotoJobs, _name, None)  # they run in their own module


class TheNamedThing(unittest.TestCase):
    def test_what_the_words_name(self):
        for prompt, name in {
                "make the red leather jacket emerald green": "the red leather jacket",
                "make the table light wood": "the table", "Paint the shop front light yellow, please": "the shop front",
                "change the color of the mug to green": "the mug", "make her jacket blue": "her jacket",
                "make the left sleeve of the shirt white": "the left sleeve of the shirt",
                "replace the tulips with white roses": "the tulips", "make the grass greener": "the grass",
                "make the old man smile": "the old man", "make the ground fresh white snow": "the ground",
                "remove the man in the green shirt": "the man", "I like the sky. Make the wall dark blue": "the wall",
        }.items():
            self.assertEqual(named_thing.name(prompt), name, prompt)
        for prompt in ("make it night", "make the photo brighter", "add a dog", "a green jacket", "make the sofa red and add a cat, make "
                       "the wall blue", 'write "SALE" on the sign', "make the lighting warmer", "", "the " * 200):
            self.assertIsNone(named_thing.name(prompt), prompt)

    def test_a_new_color_or_material_and_nothing_else(self):
        for prompt in ("make the red leather jacket emerald green", "make the table light wood", "make the car red"):
            self.assertTrue(named_thing.recolored(prompt), prompt)
        for prompt in ("make the room look modern", "make the old man smile", "make the ground fresh white snow", "make the car",
                       "make the wall dark", "make her face pale", "make the kitchen light gray"):
            self.assertFalse(named_thing.recolored(prompt), prompt)


if __name__ == "__main__":
    unittest.main()
