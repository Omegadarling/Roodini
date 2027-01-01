# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57: a soft shadow under what was cut out onto a plain color, without AI (soft_shadow, cut_out.standing). Somebody asked Edit for
"a soft shadow under the mug" on white and got a beige room with two. No engine, no PhotoCraft."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_v57_select as select  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_save,
    canvas_select_bar,
    canvas_start,
    cut_out,
    look_back,
    outcome,
    plain_background,
    soft_shadow,
)

SIZE = (400, 400)


def drawn(*shapes, size=SIZE):
    """An outline of ``shapes``: (the pen's method, its box or points)."""
    made = Image.new("L", size, 0)
    pen = ImageDraw.Draw(made)
    for name, where in shapes:
        getattr(pen, name)(where, fill=255)
    return made


MUG = drawn(("rectangle", (140, 120, 240, 290)), ("ellipse", (140, 280, 240, 302)), ("ellipse", (225, 160, 300, 240)))
CHAIR = drawn(("rectangle", (120, 60, 280, 200)), ("rectangle", (120, 200, 132, 320)), ("rectangle", (268, 200, 280, 320)),
              ("rectangle", (160, 200, 170, 280)), ("rectangle", (232, 200, 242, 280)))
PLANT = drawn(("polygon", ((170, 240), (230, 240), (222, 330), (178, 330))), ("ellipse", (100, 60, 300, 230)),
              ("polygon", ((110, 180), (60, 290), (50, 290), (90, 160))), ("polygon", ((290, 180), (340, 290), (350, 290), (310, 160))))
LAMP = drawn(("rectangle", (199, 0, 201, 150)), ("polygon", ((190, 150), (210, 150), (280, 250), (120, 250))))
ORNAMENT = drawn(("rectangle", (199, 60, 201, 120)), ("ellipse", (140, 120, 260, 240)))
CUT_OFF = drawn(("rectangle", (140, 120, 240, 399)))


def dark(made, x, y):
    """How dark the shadow is at a point of the picture, 0 to 255."""
    picture, (left, top) = made
    inside = left <= x < left + picture.width and top <= y < top + picture.height
    return picture.getpixel((x - left, y - top))[3] if inside else 0


class WhereItStands(unittest.TestCase):
    def test_under_a_mug_and_not_under_its_handle(self):
        made = soft_shadow.draw(MUG)
        self.assertGreater(dark(made, 190, 304), 70)
        self.assertGreater(dark(made, 190, 304), dark(made, 190, 312))
        self.assertGreater(dark(made, 190, 312), dark(made, 190, 325))
        self.assertLess(dark(made, 275, 245), 12, "what hangs in the air has none")
        self.assertEqual(dark(made, 20, 300), 0)
        self.assertLess(made[0].height, 120, "close to where it stands")
        self.assertEqual(made[0].getpixel((3, 3))[:3], soft_shadow.INK)

    def test_it_reaches_a_little_past_both_sides_alike(self):
        made = soft_shadow.draw(MUG)
        self.assertGreater(dark(made, 134, 297), 8)
        self.assertAlmostEqual(dark(made, 134, 297), dark(made, 246, 297), delta=6)

    def test_between_the_legs_of_a_chair_up_to_the_back_ones(self):
        stands = soft_shadow.feet(CHAIR)
        self.assertTrue(stands.legs)
        self.assertEqual(sorted(foot[0][1] for foot in stands.touches), [280, 280, 320, 320])
        made = soft_shadow.draw(CHAIR)
        self.assertGreater(dark(made, 200, 305), 40)
        self.assertGreater(dark(made, 126, 322), dark(made, 200, 322), "darkest where a leg touches")
        self.assertEqual(dark(made, 200, 210), 0, "not up at the seat")

    def test_under_the_pot_and_not_under_the_leaves(self):
        made = soft_shadow.draw(PLANT)
        self.assertGreater(dark(made, 200, 330), 70)
        self.assertEqual((dark(made, 55, 293), dark(made, 345, 293)), (0, 0))

    def test_none_under_what_hangs_or_is_cut_off(self):
        for name, outline in (("a lamp on its cord", LAMP), ("an ornament on a thread", ORNAMENT), ("cut off by the photo's edge", CUT_OFF),
                              ("nothing", Image.new("L", SIZE, 0)), ("a speck", drawn(("rectangle", (50, 50, 54, 54))))):
            with self.subTest(name):
                self.assertIsNone(soft_shadow.draw(outline))

    def test_a_thin_top_alone_does_not_hang(self):
        """An antenna stands at the side of the radio, and what hangs has its middle right under the cord."""
        radio = drawn(("rectangle", (100, 200, 300, 300)), ("rectangle", (282, 120, 285, 200)))
        self.assertIsNotNone(soft_shadow.draw(radio))

    def test_a_large_photo_gets_the_same_one_as_a_small_one(self):
        large = soft_shadow.draw(MUG.resize((2400, 2400), Image.Resampling.BICUBIC))
        self.assertAlmostEqual(dark(large, 190 * 6, 306 * 6), dark(soft_shadow.draw(MUG), 190, 306), delta=25)

    def test_every_shape_gives_an_answer(self):
        """A fork, a ring, two things beside each other, a line: no outline may stop it."""
        shapes = (drawn(("ellipse", (100, 100, 300, 300))), drawn(("rectangle", (20, 350, 380, 352))), drawn(("rectangle", (10, 10, 12, 380))),
                  drawn(("rectangle", (40, 100, 90, 300)), ("rectangle", (250, 150, 380, 310))), Image.new("L", SIZE, 255),
                  drawn(("polygon", ((200, 20), (390, 380), (10, 380)))), drawn(("polygon", ((20, 20), (380, 20), (200, 380)))),
                  drawn(("rectangle", (0, 0, 9, 9)), size=(10, 10)), Image.effect_noise((200, 160), 120).convert("L"))
        for at, outline in enumerate(shapes):
            with self.subTest(at):
                made = soft_shadow.draw(outline)
                self.assertTrue(made is None or made[0].mode == "RGBA")

    def test_only_where_it_would_be_seen(self):
        self.assertTrue(all(soft_shadow.shows_on(plain_background.COLOURS[name]) for name in ("white", "beige", "gray", "yellow", "pink")))
        self.assertFalse(any(soft_shadow.shows_on(plain_background.COLOURS[name]) for name in ("black", "navy")))


class TheWords(unittest.TestCase):
    ASKS = ("a soft shadow under the mug", "Soft shadow", "please add a soft, natural shadow below the blue mug", "give it a small shadow so it does not float",
            "I want a light gray shadow under it, keep the white background", "the vase with a soft shadow", "drop shadow, please", "can you put a shadow underneath?",
            "add a contact shadow under the shoes and leave the rest as it is", "a shadow on the ground")
    OTHERS = ("no shadow", "remove the shadow", "a mug on a table with a soft shadow", "make the shadow softer", "the cat hides in the shadow", "a shadow on the wall",
              "a beach at noon, hard shadows", "the mug in red with a soft shadow", "a green shadow under the mug", "without the shadow", "a spoon and a shadow",
              "put it on white without a shadow", "blue eye shadow", "add a shadow under her eyes", "a soft shadow to the left cheek", "draw a shadow behind the letters", "", "mug")

    def test_asked_for(self):
        for words in self.ASKS:
            with self.subTest(words):
                self.assertTrue(soft_shadow.asked(words))

    def test_something_else_or_more(self):
        for words in self.OTHERS:
            with self.subTest(words):
                self.assertFalse(soft_shadow.asked(words))


def rows(*names, hidden=()):
    return [{"id": n + 10, "name": name, "visible": name not in hidden, "kind": "Pixel"} for n, name in enumerate(names)]


class OnWhatItLies(unittest.TestCase):
    def test_between_the_color_and_the_thing(self):
        self.assertEqual(cut_out.standing(rows("Cut out", "White background", "Background", hidden=("Background",))), (10, 11))
        self.assertEqual(cut_out.standing(rows("Text", "Cut out", "Light blue background")), (11, 12))

    def test_not_twice_nor_without_a_plain_color_nor_on_a_dark_one(self):
        for names in (("Cut out", "Soft shadow", "White background"), ("Cut out", "Background"), ("White background",), ("Cut out", "Black background"), ("Background",), ()):
            with self.subTest(names):
                self.assertIsNone(cut_out.standing(rows(*names)))
        self.assertIsNone(cut_out.standing(rows("Cut out", "White background", hidden=("Cut out",))))
        self.assertIsNone(cut_out.standing(None))

    def test_a_look_at_the_original_hides_it_too(self):
        tree = rows("Cut out", "Soft shadow", "White background", "Background", hidden=("Background",))
        self.assertEqual(look_back.plan(tree, {10: (13,)}), ((10, 11, 12), (13,)))


class InPhotoCraft(select.PlainPicks):
    """From the press to the layer, in the stand-in of test_v57_select."""

    def setUp(self):
        super().setUp()
        self.seen = Image.new("RGBA", select.CANVAS, "white")
        outline = Image.new("L", select.CANVAS, 0)
        wide, high = select.CANVAS
        outline.paste(255, (wide // 4, high // 5, wide // 2, high * 7 // 10))
        self.seen.putalpha(outline)
        self.read = []

        def snapshot(image):
            self.read.append((image.excluded_layers, image.given))
            return self.seen, None

        real, view = self.pc.run, self.pc.view

        def named(doc):  # as PhotoCraft tells its layers; the stand-in leaves the names out
            return {**view(doc), "layers": [dict(row) for row in doc.layers]}

        def run(command, **params):
            if command == "layer.moveTo":
                layers = self.picture.layers
                row = next(r for r in layers if r["id"] == params["layer"])
                layers.remove(row)
                layers.insert(next(i for i, r in enumerate(layers) if r["id"] == params["target"]), row)
                self.pc.made(self.picture, "Layer Order")
                return {}
            return real(command, **params)

        def commit(image):
            layer, = image.pending
            at = next(i for i, r in enumerate(self.picture.layers) if r["id"] == image.place.target)
            layer.id, image.pending = next(select.bridgeio.IDS), []
            self.picture.layers.insert(at, {"id": layer.id, "name": layer.name, "depth": 0, "visible": True, "kind": "Pixel"})
            self.pc.made(self.picture, "Duplicate Layer")
            self.made = layer

        for target, name, new in ((self.svc.bridge, "_snapshot", snapshot), (self.pc, "run", run), (self.pc, "view", named), (self.svc.bridge, "commit", commit)):
            patcher = patch.object(target, name, new)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_one_step_between_the_color_and_the_thing(self):
        self.do("white")
        history = list(self.picture.history)
        told = self.do("shadow")
        self.assertEqual((told.kind, told.outcome.action), ("done", "shadow"), told.text)
        self.assertEqual([name for name, _shows in self.rows()], ["Cut out", "Soft shadow", "White background", "Background"])
        self.assertEqual(self.picture.history, [*history, "Soft shadow"])
        self.assertEqual(told.outcome.key, self.snapshot()["documentKey"], "so the line has Undo")
        self.assertEqual(self.model.asked, [], "without AI")
        white = next(row["id"] for row in self.picture.layers if row["name"] == "White background")
        self.assertEqual(self.read[-1], ((white,), True), "drawn from the thing alone")
        self.assertGreater(self.made.origin.y + self.made.origin.height, select.CANVAS[1] * 7 // 10)
        self.pc.run("history.undo")
        self.assertEqual([name for name, _shows in self.rows()], ["Cut out", "White background", "Background"])

    def test_nothing_need_be_selected_for_it(self):
        self.do("white")
        self.assertIsNone(self.picture.selection)
        self.assertEqual(self.do("shadow").kind, "done")

    def test_who_is_cut_off_by_the_lower_edge_is_not_offered_one(self):
        """A woman down to her hips: the button was there, and said that it does nothing."""
        wide, high = select.CANVAS
        for action in ("white", "blank"):
            for bottom, offers in ((high, ()), (high - 2, ("soft",))):
                chosen = Image.new("L", select.CANVAS, 0)
                chosen.paste(255, (wide // 4, high // 4, wide // 2, bottom))
                self.picture.selection = chosen if action == "white" else chosen.point(lambda v: 255 - v)
                self.pc.step("Lasso")
                with self.subTest(action=action, bottom=bottom), patch.object(canvas_save, "cut", return_value=True) as line:
                    self.assertEqual(self.do(action).kind, "done")
                    self.assertEqual(line.call_args.args[3], offers)

    def test_pressed_twice_it_is_one_shadow_and_no_reproach(self):
        """Many people double-click everything."""
        self.do("white")
        self.ws.mode, self.ws.sync, history = "select", Mock(), list(self.picture.history)
        canvas_select_bar.soft_shadow(self.ws)
        canvas_select_bar.soft_shadow(self.ws)
        self.over()
        self.assertEqual((self.picks.told.kind, self.picture.history), ("done", [*history, "Soft shadow"]), self.picks.told.text)

    def test_where_it_cannot_be_it_says_so_and_leaves_all_as_it_was(self):
        before = list(self.picture.history)
        told = self.do("shadow")  # a photo, and nothing cut out of it
        self.assertEqual((told.kind, told.text, self.picture.history), ("refused", cut_out.NOT_THERE, before))
        self.do("white")
        before = list(self.picture.history)
        self.seen.putalpha(LAMP.resize(select.CANVAS))
        told = self.do("shadow")
        self.assertEqual((told.kind, told.text, self.picture.history), ("refused", cut_out.NO_FEET, before), "for a moment: Save a picture and Undo stood under it")

    def test_it_is_a_step_with_a_line_of_its_own(self):
        for action, colour, offers in (("white", (), ("soft",)), ("white", ("#000000", "black"), ()), ("cut", (), ()), ("shadow", (), ())):
            with self.subTest(action=action, colour=colour), patch.object(canvas_save, "cut", return_value=True) as line:
                if action == "shadow":
                    self.do("white")
                line.reset_mock()
                self.do(action, colour=colour)
                self.assertEqual(line.call_args.args[3], offers)
                while len(self.picture.history) > 2:
                    self.pc.run("history.undo")


for name in [name for name in dir(select.PlainPicks) if name.startswith("test_")]:
    setattr(InPhotoCraft, name, None)  # they run where they stand


class TheButtons(unittest.TestCase):
    def test_on_the_line(self):
        ws = SimpleNamespace(picks=Mock(), mode="fill", sync=Mock())
        canvas_select_bar.soft_shadow(ws, "a soft shadow")
        pick = ws.picks.add.call_args.args[0]
        self.assertEqual((pick.action, pick.tool, pick.wish), ("shadow", "fill", "a soft shadow"))
        self.assertEqual(outcome.ACTIONS["soft"], "Soft shadow")
        self.assertIn("shadow", canvas_select_bar.MADE)
        self.assertIn("shadow", canvas_select_bar.MAKING)

    def test_the_words_offer_it_only_where_the_thing_stands_on_a_color(self):
        service = SimpleNamespace(stands_on="mug.jpg")
        ws = SimpleNamespace(bar=SimpleNamespace(service=service))
        doc = {"name": "mug.jpg"}
        for anew in (True, False):
            found = canvas_start.on_its_ground(ws, "a soft shadow under the mug", doc, anew=anew)
            self.assertEqual((found.button, found.calm, found.tone), ("Soft shadow", not anew, "go"))
            self.assertEqual(found.words.endswith(plain_background.ANEW), anew)
        self.assertIsNone(canvas_start.on_its_ground(ws, "a red mug", doc, anew=True))
        self.assertIsNone(canvas_start.on_its_ground(ws, "a soft shadow under the mug", {"name": "other.jpg"}, anew=True))
        service.stands_on = ""
        self.assertIsNone(canvas_start.on_its_ground(ws, "a soft shadow under the mug", doc, anew=True))


if __name__ == "__main__":
    unittest.main()
