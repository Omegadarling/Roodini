# SPDX-License-Identifier: Apache-2.0
"""An edit of the whole photo stays the photo: a result that is another picture is made anew once, or comes last."""

import random
import tempfile
import tkinter as tk
import tkinter.font as tkfont
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import test_added as adding
import test_auto_edit as auto
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageOps
from roodini_photocraft import added, canvas_say, changed_place, edit_plan, same_photo, service
from roodini_photocraft.bridge import PCImage
from roodini_photocraft.service import Service

from roodini.app import App
from roodini.backend import GenerationCancelled, WorkflowRejected
from roodini.geometry import Rect
from roodini.png import encode
from roodini.remote_models import H3_IMAGE_ID, QWEN21_FULL_ID, QWEN21_LIGHTNING_ID, TURBO_ID

SIZE = auto.SIZE
LINE = "Result 2 is a new picture, not your photo."


def scene(number, size=(480, 400)):
    """A picture full of things, another one for each number."""
    dice, (width, height) = random.Random(number), size
    picture = Image.new("RGB", size, (150, 170, 190))
    draw = ImageDraw.Draw(picture)
    for _ in range(26):
        x, y, across, down = (dice.randrange(width), dice.randrange(height), dice.randrange(25, 130), dice.randrange(25, 130))
        colour = tuple(dice.randrange(256) for _ in range(3))
        (draw.rectangle if dice.random() < 0.5 else draw.ellipse)((x, y, x + across, y + down), fill=colour)
    return picture


PHOTO = scene(1)


def edited(photo):
    """The photo with something added."""
    photo = photo.copy()
    ImageDraw.Draw(photo).ellipse((20, 20, 60, 60), fill=(250, 240, 20))
    return photo


class LikenessTests(unittest.TestCase):
    def test_the_photo_stays_the_photo(self):
        night = ImageEnhance.Brightness(PHOTO).enhance(0.25)
        sketch = ImageOps.invert(PHOTO.convert("L").filter(ImageFilter.FIND_EDGES)).convert("RGB")
        dog = PHOTO.copy()
        ImageDraw.Draw(dog).ellipse((60, 150, 260, 380), fill=(90, 60, 30))
        larger = ImageOps.fit(PHOTO.crop((12, 10, 468, 390)), PHOTO.size)
        for name, result, least in (
                ("itself", PHOTO, 0.99), ("by night", night, 0.95), ("other colours", ImageOps.invert(PHOTO), 0.95),
                ("black and white", ImageOps.grayscale(PHOTO), 0.9), ("moved", ImageChops.offset(PHOTO, 14, 7), 0.8),
                ("a little larger", larger, 0.8), ("something large added", dog, 0.6), ("a drawing", sketch, 0.5),
                ("drawn smaller", PHOTO.resize((240, 200)).resize(PHOTO.size), 0.95)):
            with self.subTest(name):
                self.assertGreater(same_photo.likeness(PHOTO, result), least)

    def test_another_picture_is_none(self):
        for name, result in (*((str(n), scene(n)) for n in range(2, 14)), ("a mirror", ImageOps.mirror(PHOTO)),
                             ("nothing", Image.new("RGB", PHOTO.size, "white"))):
            with self.subTest(name):
                self.assertLess(same_photo.likeness(PHOTO, result), same_photo.ANOTHER)

    def test_what_cannot_be_compared_is_not_called_another_picture(self):
        for photo in (Image.new("RGB", (300, 200), "navy"), Image.linear_gradient("L").convert("RGB"), PHOTO.resize((900, 60))):
            self.assertEqual(same_photo.likeness(photo, scene(2, photo.size)), 1.0)

    def test_one_place_with_nothing_but_noise_says_nothing(self):
        sky = Image.effect_noise((480, 400), 6).convert("RGB")
        self.assertEqual(same_photo.likeness(sky, Image.effect_noise((480, 400), 6).convert("RGB")), 1.0)


class TakeAwayTests(unittest.TestCase):
    """Something taken out of the whole photo: Qwen makes both edits."""

    AWAY = ("remove the man in the green shirt", "take away the trash can", "Take the waiter out of the picture.",
            "please get rid of the green trash can", "Can you delete the sheep?", "remove the man, but keep his bag",
            "Remove the people in the background", "remove the background people", "remove the logo from his shirt",
            "remove the place mat", "Remove the man on the left. Make sure the bench stays", "make the van disappear",
            "Make the man in the back disappear, please", "I don’t want the power lines",
            "I don't want any people in the picture", "i dont want to see that ugly bin there",
            "remove the people and leave the background", "take the bag out of her hand")
    ELSE = ("Make it night.", "Add a small dog.", "Don't remove the dog, make it night", "remove the car and add a tree",
            "Remove the background", "remove the color", "Replace the man with a dog", "clean up the table",
            "remove the red jacket and give her a coat", "make it look like a photo taken out of a plane",
            "take the background away", "remove the man, white background", "take him out for a walk on the beach",
            "take the dog out of the room into a forest", "remove the car and have a horse there",
            "remove the tree and draw a house there", "remove the wall and paint it blue", "remove the car. night",
            "remove the dog, a cat instead", "don't make the van disappear", "I don't want the sky so dark",
            "I don't want the man removed", "I don't want the car to be red")

    def models(self, prompt, share=1.0, installed=auto.EVERYTHING):
        return [(step.model, step.seed) for step in edit_plan.plan(prompt, share, installed)]

    def test_the_words(self):
        for prompt in self.AWAY:
            self.assertTrue(edit_plan.takes_away(prompt), prompt)
        for prompt in self.ELSE:
            self.assertFalse(edit_plan.takes_away(prompt), prompt)

    def test_qwen_twice_with_other_noise(self):
        for prompt in self.AWAY:
            self.assertEqual(self.models(prompt), [(QWEN21_LIGHTNING_ID, 0), (QWEN21_LIGHTNING_ID, edit_plan.OTHER_SEED)])
        self.assertEqual(self.models(self.AWAY[0], installed={QWEN21_FULL_ID, H3_IMAGE_ID}),
                         [(QWEN21_FULL_ID, 0), (QWEN21_FULL_ID, edit_plan.OTHER_SEED)])

    def test_every_other_wish_keeps_the_pair_the_artist_rated(self):
        for prompt in self.ELSE:
            self.assertEqual(self.models(prompt), [(QWEN21_LIGHTNING_ID, 0), (H3_IMAGE_ID, 0)], prompt)

    def test_an_engine_without_qwen_and_an_edit_of_a_selection_stay_as_they_were(self):
        self.assertEqual(self.models(self.AWAY[0], installed={H3_IMAGE_ID, TURBO_ID}), [(H3_IMAGE_ID, 0)])
        self.assertIn(TURBO_ID, [model for model, _seed in self.models(self.AWAY[0], share=0.1)])


class KeepsThePhotoTests(unittest.TestCase):
    """Which wishes are looked at: only those that surely leave the rest of the photo alone."""

    SAME = ("Add a small dog beside the man in the yellow coat", "Add a big hot air balloon in the sky", "add more people",
            "put a big christmas tree in the lobby", "add a dog on the beach", "Give the man a red hat", "add a beach umbrella",
            "add a big white umbrella over the couple", "make the cables disappear", "Remove the power lines")
    ANOTHER = ("put us on a beach", "put the couple on a beach", "put her in front of the Eiffel Tower",
               "put the car on a race track", "put the mug on a table in a cozy cafe", "make the dog play in the snow",
               "show it from above, like from a plane", "put the bird on a snowy branch at night", "Add a dog on a beach",
               "Add a beach behind them", "Add the Eiffel Tower", "add a tree and make it night", "put a dog in the snow",
               "add her to a picture of Paris", "add some mountains in the distance", "remove everything except the dog",
               "turn it into a winter night", "as a children's drawing", "make it nicer", "make the car red", "")

    def test_the_words(self):
        for prompt in self.SAME:
            self.assertTrue(added.keeps_the_photo(prompt), prompt)
        for prompt in self.ANOTHER:
            self.assertFalse(added.keeps_the_photo(prompt), prompt)


class JobTests(unittest.TestCase):
    """Automatic Edit of the whole photo, through the real bridge, with models that draw what each test tells them: the
    photo with something added (True), another picture (False), the photo untouched (None), or an error."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.start(Path(folder.name))

    def start(self, folder, installed=(QWEN21_LIGHTNING_ID, H3_IMAGE_ID)):
        self.svc = svc = auto.service(folder, {}, installed=installed)
        svc.bridge = self.bridge = adding.Bridge(folder, Image.new("L", SIZE, 255))
        self.bridge.before = PHOTO.resize(SIZE)
        svc.app.generative_fill = self.fill
        type(svc.app).choosing = App.choosing
        svc.app.job_options = {}
        self.folder, self.asked, self.stages = folder, [], []
        self.image = PCImage(self.bridge, "market.jpg", 0)

    def fill(self, image, prompt, negative, variations, strength, seed, model, remove=False, **_more):
        self.asked.append((edit_plan.SHORT[model], seed))
        self.stages.append(self.svc.state.stage)
        pictures = []
        for _ in range(variations):
            told = self.draws[model].pop(0)
            if callable(told):
                told = told()
            if isinstance(told, BaseException):
                raise told
            before = self.bridge.before
            picture = before if told is None else edited(before) if told else scene(40 + len(self.asked), SIZE)
            pictures.append(encode(*SIZE, picture.convert("RGBA").tobytes(), 4))
        return self.bridge.insert_results(image, pictures, Rect(0, 0, *SIZE), "Generative Fill", 0.0, None,
                                          mask_pixels=self.bridge.chosen.tobytes())

    def run_auto(self, qwen=(True,), h3=(True,), variations=1, seed=7, prompt="Add a small dog."):
        self.draws = {QWEN21_LIGHTNING_ID: list(qwen), H3_IMAGE_ID: list(h3)}
        layers = self.svc._edit_auto(self.image, self.svc.app, prompt, "", None, seed, variations)
        self.assertEqual(self.draws, {QWEN21_LIGHTNING_ID: [], H3_IMAGE_ID: []})
        self.assertIsNone(self.image.look)
        self.assertEqual([id(layer) for layer in self.image.layers], [id(layer) for layer in sorted(
            layers, key=lambda layer: [id(one) for one in self.image.layers].index(id(layer)))])   # no layer is left over
        self.assertEqual([layer.visible for layer in layers], [True] + [False] * (len(layers) - 1))
        return layers

    def shows(self, layers):
        """Each result's model, and whether it is the photo."""
        photo = edited(self.bridge.before).convert("RGBA").tobytes()
        return [(layer.label, layer.rgba == photo) for layer in layers]

    def notes(self):
        return [text for text, _level in self.svc.state.notes]

    def test_two_edits_of_the_photo_are_left_alone(self):
        self.assertEqual(self.shows(self.run_auto()), [("Qwen", True), ("H3", True)])
        self.assertEqual((self.notes(), self.asked), ([], [("Qwen", 7), ("H3", 7)]))

    def test_another_picture_is_made_anew_once_and_nothing_is_said(self):
        layers = self.run_auto(h3=(False, True))
        self.assertEqual(self.shows(layers), [("Qwen", True), ("H3", True)])
        self.assertEqual([layer.name for layer in layers], ["Generative Fill (1)", "Generative Fill (2)"])
        self.assertEqual(self.notes(), [])
        self.assertEqual([model for model, _seed in self.asked], ["Qwen", "H3", "H3"])
        self.assertNotIn(self.asked[2][1], (7, 8))       # with other noise
        self.assertEqual(self.stages[1:], [(1, 2)] * 2)  # still the second of two

    def test_something_taken_away_is_two_edits_by_qwen(self):
        self.draws = {QWEN21_LIGHTNING_ID: [True, True]}
        layers = self.svc._edit_auto(self.image, self.svc.app, "Remove the van.", "", None, 7, 1)
        self.assertEqual(self.shows(layers), [("Qwen", True)] * 2)
        self.assertEqual(self.asked, [("Qwen", 7), ("Qwen", 7 + edit_plan.OTHER_SEED)])

    def test_a_random_seed_stays_random(self):
        self.run_auto(h3=(False, True), seed=-1)
        self.assertEqual([seed for _model, seed in self.asked], [-1] * 3)

    def test_what_is_another_picture_again_comes_last_and_a_line_says_so(self):
        self.assertEqual(self.shows(self.run_auto(h3=(False, False))), [("Qwen", True), ("H3", False)])
        self.assertEqual(self.svc.state.notes, [(LINE, "which")])
        self.assertEqual(len(self.asked), 3)

    def test_the_first_one_gives_way_too(self):
        self.assertEqual(self.shows(self.run_auto(qwen=(False, False))), [("H3", True), ("Qwen", False)])
        self.assertEqual(self.notes(), [LINE])

    def test_the_artists_own_order_holds_among_the_edits_of_the_photo(self):
        with patch.object(Service, "_kept_first", lambda _self, kept, _kind: list(reversed(kept))):
            self.assertEqual(self.shows(self.run_auto()), [("H3", True), ("Qwen", True)])
            self.start(self.folder)
            self.assertEqual(self.shows(self.run_auto(h3=(False, False))), [("Qwen", True), ("H3", False)])

    def test_a_wish_for_another_place_keeps_what_was_made_for_it(self):
        """H3's couple on a beach was thrown away for one still on the lawn, and "show it from above" came last."""
        for prompt in ("put us on a beach", "show it from above, like from a plane", "make the dog play in the snow"):
            self.start(self.folder)
            layers = self.run_auto(h3=(False,), prompt=prompt)
            self.assertEqual((self.shows(layers), self.notes()), ([("Qwen", True), ("H3", False)], [changed_place.ANEW]), prompt)
            self.start(self.folder)
            with patch.object(Service, "_kept_first", lambda _self, kept, _kind: list(reversed(kept))):
                layers = self.run_auto(h3=(False,), prompt=prompt)
            self.assertEqual(self.shows(layers), [("H3", False), ("Qwen", True)], prompt)   # the artist's own order holds

    def test_a_second_try_that_did_nothing_does_not_take_the_place(self):
        layers = self.run_auto(h3=(False, None))
        self.assertEqual((self.shows(layers), self.notes()), ([("Qwen", True), ("H3", False)], [LINE]))
        self.assertNotEqual(layers[1].rgba, self.bridge.before.convert("RGBA").tobytes())

    def test_a_new_picture_among_two_edits_by_qwen_is_not_made_as_the_other_one(self):
        layers = self.run_auto(qwen=(False, True, True), h3=(), prompt="Remove the van.")
        self.assertEqual(self.shows(layers), [("Qwen", True)] * 2)
        self.assertEqual(len({seed for _model, seed in self.asked}), 3, self.asked)

    def test_all_new_pictures_are_not_made_twice(self):
        layers = self.run_auto(qwen=(False,), h3=(False,))
        self.assertEqual(self.shows(layers), [("Qwen", False), ("H3", False)])
        self.assertEqual(self.notes(), ["Results 1 and 2 are new pictures, not your photo."])

    def test_an_engine_with_one_of_the_models(self):
        self.start(self.folder, installed=(H3_IMAGE_ID,))
        self.assertEqual(self.shows(self.run_auto(qwen=(), h3=(False, True))), [("H3", True)])
        self.assertEqual(self.notes(), [])
        self.start(self.folder, installed=(H3_IMAGE_ID,))
        self.assertEqual(self.shows(self.run_auto(qwen=(), h3=(False, False))), [("H3", False)])
        self.assertEqual(self.notes(), ["Result 1 is a new picture, not your photo."])

    def test_several_results(self):
        layers = self.run_auto(qwen=(True, True), h3=(False, True, True), variations=4)
        self.assertEqual(self.shows(layers), [("Qwen", True)] * 2 + [("H3", True)] * 2)
        self.start(self.folder)
        layers = self.run_auto(qwen=(True, False, False), h3=(False, True, True), variations=4)
        self.assertEqual(self.shows(layers), [("Qwen", True), ("H3", True), ("H3", True), ("Qwen", False)])
        self.assertEqual(self.notes(), ["Result 4 is a new picture, not your photo."])

    def test_after_more_the_line_names_the_earlier_ones_too(self):
        first = self.run_auto(h3=(False, False))
        self.svc.layers, self.image = first, PCImage(self.bridge, "market.jpg", 0)
        self.svc.state.notes.clear()
        self.run_auto(h3=(False, False))
        self.assertEqual(self.notes(), ["Results 2 and 4 are new pictures, not your photo."])

    def test_cancel_and_use_this_one_while_it_is_made_anew(self):
        def press(flag):
            setattr(self.svc.state, flag, True)
            return GenerationCancelled("Cancelled.")

        with self.assertRaises(GenerationCancelled):
            self.run_auto(h3=(False, lambda: press("cancel_requested")))
        self.start(self.folder)
        self.assertEqual(self.shows(self.run_auto(h3=(False, lambda: press("use_finished")))), [("Qwen", True), ("H3", False)])
        self.assertIn(LINE, self.notes())

    def test_a_model_that_fails_the_second_time_leaves_the_first_picture(self):
        layers = self.run_auto(h3=(False, WorkflowRejected("no")))
        self.assertEqual((self.shows(layers), self.notes()), ([("Qwen", True), ("H3", False)], [LINE]))

    def test_the_first_result_is_shown_before_it_is_looked_at(self):
        order = []
        looked = same_photo.likeness

        def look(photo, result):
            order.append("looked")
            return looked(photo, result)

        with patch.object(service, "offer_preview", lambda *_args: order.append("shown")), \
                patch.object(same_photo, "likeness", look):
            self.run_auto()
        self.assertEqual(order, ["shown", "looked", "looked"])

    def test_with_one_model_the_first_result_is_shown_before_the_second_try(self):
        for draws, variations in (((False, True), 1), ((False, True, True), 2)):
            self.start(self.folder, installed=(H3_IMAGE_ID,))
            asked, shown = self.asked, []
            with patch.object(service, "offer_preview", lambda *args, asked=asked, shown=shown: shown.append(
                    (len(asked), self.shows([args[3]])[0][1]))):
                self.run_auto(qwen=(), h3=draws, variations=variations)
            self.assertEqual((shown, len(asked)), ([(1, variations == 2)], 2))   # the better one, where there are two

    def test_a_look_that_fails_costs_nothing(self):
        with patch.object(same_photo, "likeness", side_effect=ValueError("odd")):
            self.assertEqual(self.shows(self.run_auto(h3=(False,))), [("Qwen", True), ("H3", False)])
        # Nobody knows that the second is a new picture, but this is true of it, and only of it.
        self.assertEqual(self.notes(), [changed_place.ANEW_THERE.format("result 2")])

    def test_an_edit_of_a_selection_is_not_looked_at_this_way(self):
        self.bridge.chosen = auto.selection()
        with patch.object(same_photo, "likeness", side_effect=AssertionError):
            look = added.begin(self.svc, self.image, "Make it red.", 3)
            self.assertNotIsInstance(look, added.WholeLook)
            look.order([])
        self.assertIsNone(self.image.look)

    def by_hand(self, draws, template="h3_image_edit"):
        self.draws = {H3_IMAGE_ID: list(draws)}
        self.svc.app.installed_models = lambda _mode: [SimpleNamespace(id=H3_IMAGE_ID, name="H3", template=template)]
        self.svc.app.option = lambda name: {"auto_feather": False}.get(name)
        return self.svc._edit_by_hand(self.image, self.svc.app, {"prompt": "Add a small dog."}, 7, len(draws), H3_IMAGE_ID)

    def test_a_model_chosen_by_hand_is_only_put_in_order(self):
        layers = self.by_hand((False, True, True))
        self.assertEqual([same for _label, same in self.shows(layers)], [True, True, False])
        self.assertEqual([layer.visible for layer in layers], [True, False, False])
        self.assertEqual((self.notes(), len(self.asked)), (["Result 3 is a new picture, not your photo."], 1))
        self.start(self.folder)
        self.assertEqual([same for _label, same in self.shows(self.by_hand((False,)))], [False])
        self.assertEqual((self.notes(), len(self.asked)), (["Result 1 is a new picture, not your photo."], 1))

    def test_a_model_that_paints_every_photo_anew_has_said_so_before(self):
        self.by_hand((False,), template="sdxl_inpaint")
        self.assertEqual(self.notes(), [])

    def test_the_line_is_a_quiet_one_and_fits_the_card(self):
        self.run_auto(h3=(False, False))
        self.assertEqual(canvas_say.ordered(self.svc.state.notes), [(LINE, "which")])
        try:
            root = tk.Tk()
        except tk.TclError as err:
            self.skipTest(str(err))
        self.addCleanup(root.destroy)
        for size in (1.0, 1.25, 1.5, 2.0):
            font = tkfont.Font(root=root, family="Segoe UI", size=-round(13 * size))
            for text in (LINE, "Results 2 and 4 are new pictures, not your photo."):
                self.assertLess(font.measure(text), canvas_say.SMALL_BAR * size, (size, text))


if __name__ == "__main__":
    unittest.main()
