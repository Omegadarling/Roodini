# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What a wish in Edit leads to, where the rules for its words meet: what the small painter is told (not_wanted), when the thing is
cut out instead (plain_background, canvas_start.on_plain), what a click means by the words (named_thing, point_at), what PhotoCraft
does itself, and an edit of the whole photo. Every test is a wish somebody writes, and what came of it. No engine, no PhotoCraft."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import tkinter as tk  # noqa: F401
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_photocraft_itself as itself  # noqa: E402
import test_same_photo as same  # noqa: E402
import test_v52_results as results  # noqa: E402
import test_v53_bar as slim  # noqa: E402
import test_v53_contract as contract  # noqa: E402
import test_v53_pick_queue as queue  # noqa: E402
import test_v57_select as select  # noqa: E402
from PIL import Image, ImageEnhance, ImageStat  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    added,
    canvas_select,
    canvas_select_bar,
    canvas_start,
    canvas_tools,
    changed_place,
    named_thing,
    photocraft_itself,
    plain_background,
    point_at,
    sides,
    wevisone,
)
from roodini_photocraft.pick_queue import Pick  # noqa: E402
from roodini_photocraft.service import Service  # noqa: E402

from roodini.geometry import Rect  # noqa: E402
from roodini.png import encode  # noqa: E402
from roodini.remote_models import H3_IMAGE_ID, QWEN21_LIGHTNING_ID  # noqa: E402

DREAM = "dreamshaper-8-inpainting"  # the starter model
QWEN = next(entry.template for entry in itself.CATALOG if entry.id == "qwen-image-edit-2511-gguf-q4")  # the one Roodini downloads that follows an instruction


def told(wish, around=None):
    """(what the starter model is to paint, what it must not paint, whether it sees nothing of the photo while it lays the place
    out), as a job asks for ``wish``. ``around``: all but that is selected, and the frame cuts it off below."""
    svc = Service.__new__(Service)
    svc._noted = Mock()
    app = SimpleNamespace(catalog=itself.CATALOG, log=Mock(), active_model_id=lambda: DREAM, SMALL_REMOVAL_PROMPT="an empty place", REMOVAL_PROMPT="more of the same")
    selected = Image.new("L", (300, 200), 255)
    selected.paste(0, (40, 30, 120, 200))
    p = {"prompt": wish, **({"around": around} if around else {})}
    words, negative, more = svc._new_place(app, DREAM, p, *svc._described(app, DREAM, p), selected if around else None)
    return words, negative, bool(more.get("place_alone"))


class WhatTheSmallPainterIsTold(unittest.TestCase):
    """It paints every word it reads, and nothing of what it must not paint: a word on the wrong side is the opposite of the wish."""

    def test_what_shall_come_instead_is_not_forbidden(self):
        """"Remove the gravel and replace it with grass": there was to be no "gravel grass"."""
        for wish, wanted in (("remove the gravel and replace it with grass", "grass"), ("remove the car and replace it with flowers", "flowers"),
                             ("take out the carpet and replace it with wood", "wood"), ("remove the old fence and replace it with trees", "trees")):
            with self.subTest(wish):
                words, negative, _alone = told(wish)
                self.assertNotIn(wanted, negative)
                self.assertIn(wanted, words)
        self.assertNotIn("green a plant", told("make the sofa green and replace the lamp with a plant")[0])

    def test_how_something_is_not_to_be_is_not_what_is_asked_for(self):
        """"I don't want the sky so dark": it was told "dark", and to paint no sky. ``edit_plan`` knows this trap (_UNWANTED)."""
        for wish, thing, never in (("I don't want the sky so dark", "sky", "dark"), ("I don't want the sky so dark, make it blue", "sky", "dark"),
                                   ("please don't make the sky too dark", "sky", "dark"), ("I don't want the car to be red, make it blue", "car", "be red"),
                                   ("I don't want her hair so long", "hair", "long"), ("I don't want the wall so dark, paint it white", "wall", "dark")):
            with self.subTest(wish):
                words, negative, _alone = told(wish)
                self.assertNotIn(thing, negative.split(", "), "the thing is to stay")
                self.assertTrue(words == wish or never not in words, words)

    def test_the_thing_stays_in_the_words(self):
        """"I don't like the sofa, make it green": something green was asked for, and no sofa."""
        for wish, thing in (("I don't like the sofa, make it green", "sofa"), ("I don't like my hair, make it blonde", "hair"), ("the walls should not be white but green", "walls"),
                            ("my hair should not be gray but brown", "hair"), ("a red instead of a blue car", "car"),
                            ("keep everything as it is except the sofa, make it green", "sofa")):
            with self.subTest(wish):
                words, negative, _alone = told(wish)
                self.assertNotIn(thing, negative.split(", "))
                self.assertIn(thing, words)

    def test_a_color_that_is_not_wanted_does_not_forbid_the_thing(self):
        """"Remove the red eyes", and the eyes are selected: there were to be no eyes. "No gray sky": no sky."""
        for wish, thing in (("remove the red eyes", "eyes"), ("no red eyes", "eyes"), ("no gray sky", "sky"), ("I don't want a gray sky", "sky"), ("no yellow teeth", "teeth"),
                            ("no gray hair", "hair")):
            with self.subTest(wish):
                self.assertNotIn(thing, told(wish)[1].split(", "))

    def test_a_second_thing_to_do_is_not_forbidden(self):
        """"Remove the stains and clean the wall": there were to be no stains and nothing clean. "...and plant a tree there": no
        plant."""
        for wish, verb in (("remove the stains and clean the wall", "clean"), ("remove the wrinkles and smooth the skin", "smooth"), ("remove the glasses and open her eyes", "open"),
                           ("remove the clouds and brighten the sky", "brighten"), ("remove the car and plant a tree there", "plant"), ("instead of the fence plant a hedge", "plant")):
            with self.subTest(wish):
                words, negative, _alone = told(wish)
                self.assertNotRegex(negative, rf"\b{verb}\b")
                self.assertIn(verb, words)

    def test_a_list_of_things_to_remove_is_one(self):
        """"Remove the car, bin and sign": a bin and a sign were asked for."""
        for wish, others in (("remove the car, bin and sign", ("bin", "sign")), ("remove people, cars and bikes", ("cars", "bikes")), ("remove the car, the bin, the bench", ("bin", "bench")),
                             ("delete the chair, table and lamp", ("table", "lamp")), ("a street without people, cars and bikes", ("cars", "bikes"))):
            with self.subTest(wish):
                words = told(wish)[0]
                self.assertTrue(words == wish or not [thing for thing in others if thing in words], words)

    def test_what_is_left_of_a_removal_is_no_picture(self):
        """"Hi, please remove the car": the whole order was "Hi". Of "remove the man with the red hat" a red hat was left, and of
        "remove the car, it is ugly" that it is ugly."""
        for wish in ("Hi, please remove the car", "Hi, can you please remove the man standing behind my daughter? Thank you!", "remove the car, pls", "Remove the car. Thank you very much!",
                     "remove the man with the red hat", "remove the boy in the blue shirt and red cap", "remove the car, it is ugly", "remove the man, I don't know him"):
            with self.subTest(wish):
                self.assertEqual(told(wish)[0], wish, "as of every removal of which nothing else is left")
                self.assertIn(told(wish, "the dog")[0], ("an empty place", wish))

    def test_a_trash_can_is_one_thing(self):
        """"A garden without a trash can" was "a garden can"."""
        for wish, words, thing in (("a garden without a trash can", "a garden", "trash can"), ("a bench instead of the trash can", "a bench", "trash can"),
                                   ("remove the trash can and put a plant there", "put a plant there", "trash can"), ("a room without the TV set", "a room", "TV set")):
            with self.subTest(wish):
                self.assertIn(told(wish)[:2], ((words, thing), (wish, "")))

    def test_a_new_place_does_not_bring_them_twice(self):
        """All but the children is selected, and "put my kids on a sandy beach": the painter sees nothing of the photo while it lays
        the beach out, reads "my kids", and paints some, beside theirs. It is known for "Biscuit", "him" and "my wife", and not for
        "my kids", "my parents" or "grandma", nor for "the dog in a green meadow", which is how the box asks for it ("What should be
        there instead?")."""
        for stays, who, wish in (("the children", "kids", "put my kids on a sandy beach"), ("the people", "parents", "put my parents on a sandy beach"), ("the woman", "grandma", "put grandma on a sandy beach"),
                                 ("the couple", "bride", "put the bride and groom on a sandy beach"), ("the woman", "dress", "put the woman in the red dress on a sandy beach"),
                                 ("the dog", "dog", "the dog in a green meadow"), ("the dog", "Biscuit", "Biscuit in a green meadow"), ("the woman", "woman", "the woman on a sandy beach"),
                                 ("the mug", "mug", "my mug on a wooden table")):
            with self.subTest(wish):
                words, _negative, sees_nothing = told(wish, stays)
                self.assertFalse(sees_nothing and who in words.split(), "either the words are the place alone, or it sees who is there")

class ThePlainBackground(unittest.TestCase):
    """The words for which Edit offers a cut-out, and with the starter model waits for a press instead of running."""

    def test_a_second_wish_is_not_taken_away(self):
        """"Make the dress red on a white background": "Roodini can cut out the dress red exactly", and nothing made it red."""
        for wish in ("make the dress red on a white background", "make the mug blue with a white background", "make my hair longer on a white background",
                     "make her smile with a white background", "paint the car red on a black background"):
            with self.subTest(wish):
                found = plain_background.wish(wish)
                self.assertIsNone(found, found and plain_background.line(found, anew=True))

    def test_the_line_names_the_thing(self):
        """"Roodini can cut out the dog please exactly, with nothing behind." And Select looked for "the dog please"."""
        for wish, thing in (("cut out the dog please", "the dog"), ("can you cut out the dog please?", "the dog"), ("cut out the dog for me", "the dog"), ("cut out the dog now", "the dog"),
                            ("remove the background and keep the dog please", "the dog"), ("make everything white except the mug please", "the mug"),
                            ("the mug isolated on a white background", "the mug")):
            with self.subTest(wish):
                self.assertEqual(plain_background.wish(wish).thing, thing)


class TheWallBehindTheMug(queue.Case):
    """Select what should change, says the guide, and for "make the background white" that is the wall."""

    def setUp(self):
        with patch.object(queue, "PhotoCraft", select.PhotoCraft):
            super().setUp()
        self.box = ""
        self.ws.drafts = {"fill": SimpleNamespace(get=lambda: self.box, set=lambda text: setattr(self, "box", text))}
        self.ws.bar.keep_unsent = Mock()
        self.ws.mode = "fill"
        self.model.answers.update({"the wall": select.AROUND_CUP, "the background": select.AROUND_CUP})
        self.model.around = ""

    def snapshot(self):
        """With the steps of the History, as the watcher tells them."""
        found = super().snapshot()
        return found if not found.get("document") else {**found, "history": tuple(self.picture.history)}

    def test_the_mug_is_what_stays(self):
        """The wall was cut out "exactly" and laid on white, and the mug was gone. A wall that was painted over by hand is looked at
        anew; one that Select has found by its name counted as the thing that stands in front."""
        for wish in ("make the background white", "remove the background"):
            with self.subTest(wish):
                self.box, self.model.around = wish, ""
                self.picks.add(Pick("describe", words="the wall"))
                self.over()
                self.assertEqual(self.selected(), select.AROUND_CUP.tobytes())
                canvas_select_bar.seen(self.ws).done = self.picks.told.outcome  # as the bar notes it at its next look
                self.model.around = "the cup"  # what the finder says of "the background"
                canvas_start.on_plain(self.ws, self.box, self.snapshot(), anew=True).press()
                self.over()
                seen = self.picture.layers[0]["mask"]
                self.assertEqual((seen.getpixel((210, 170)), seen.getpixel((5, 5))), (255, 0), "the cup shows, and the wall does not")
                while len(self.picture.history) > 1:
                    self.pc.run("history.undo")


class TheCard(unittest.TestCase):
    """The real Edit card with the starter model, and what it says of the words in the box."""

    def setUp(self):
        self.rig = itself.TheEditCard()
        self.addCleanup(self.rig.doCleanups)
        self.rig.setUp()

    def test_enter_runs_a_wish_for_the_dress(self):
        """It said that Roodini can cut out the dress red, and Enter did nothing else."""
        self.rig.select((120, 380, 300, 180))
        self.rig.bar.go.disabled = False
        self.rig.write("make the dress red on a white background")
        with patch.object(self.rig.ws, "submit") as submitted, patch.object(self.rig.ws, "notice") as notice:
            canvas_tools.run_from_prompt(self.rig.ws)
        self.assertFalse(notice.call_args_list)
        submitted.assert_called_once()

    def test_a_slider_for_less_color_does_not_make_it_stronger(self):
        """"Make it less colorful": "Vibrance. That makes the colors stronger that are there"."""
        for wish in ("make it less colorful", "the photo is too colorful", "reduce the saturation"):
            with self.subTest(wish):
                self.rig.write(wish)
                said = " ".join(self.rig.said())
                self.assertIn(photocraft_itself.COLOUR.where, said)
                self.assertNotIn("makes the colors stronger", said)

    def test_somebody_is_not_the_photo(self):
        """"Make me smaller": "PhotoCraft does this itself: Image, Image Size", and Enter did nothing."""
        for wish in ("make me smaller", "make us a bit smaller", "can you make me a little smaller please"):
            with self.subTest(wish):
                self.rig.write(wish)
                self.assertNotIn("Image Size", " ".join(self.rig.said()))


class TheWholePhoto(unittest.TestCase):
    """The guide: "when you add something, take something away or give one thing another color, Roodini shows only the place that has
    changed", and after any other wish the line under the results says that the whole photo was painted anew."""

    def setUp(self):
        self.rig = same.JobTests()
        self.addCleanup(self.rig.doCleanups)
        self.rig.setUp()

    @staticmethod
    def shown(layer):
        """The share of the photo that ``layer`` covers."""
        return ImageStat.Stat(Image.frombytes("L", layer.origin.size, layer.mask)).mean[0] / 255

    def by_hand(self, prompt, template=QWEN):
        rig = self.rig
        rig.draws = {H3_IMAGE_ID: [True]}
        rig.svc.app.installed_models = lambda _mode: [SimpleNamespace(id=H3_IMAGE_ID, name="It", template=template)]
        rig.svc.app.option = lambda name: {"auto_feather": False}.get(name)
        return self.shown(*rig.svc._edit_by_hand(rig.image, rig.svc.app, {"prompt": prompt}, 7, 1, H3_IMAGE_ID))

    def test_with_the_qwen_that_roodini_downloads_too(self):
        """Qwen Image Edit on this computer: a dog was added, and every face in the photo was another, with no word about it."""
        self.assertLess(self.by_hand("Add a small dog.", "h3_image_edit"), 0.2)  # with the models of a strong computer it is so
        self.assertLess(self.by_hand("Add a small dog."), 0.2)

    def test_and_there_it_says_that_all_was_painted_anew(self):
        self.by_hand("make it night")
        self.assertIn(changed_place.ANEW, self.rig.notes())

    def test_a_painting_on_the_wall_is_no_other_picture(self):
        """The line is left out where the whole photo is to become a drawing. "Straighten the painting on the wall" is no such wish: all
        faces were painted anew, and no line said so."""
        for wish in ("straighten the painting on the wall", "make the poster on the wall bigger", "make the logo on my shirt bigger"):
            with self.subTest(wish):
                self.rig.svc.state.notes.clear()
                self.assertEqual(self.by_hand(wish, "h3_image_edit"), 1.0, "all of the photo is the model's")
                self.assertIn(changed_place.ANEW, self.rig.notes())
    def test_it_is_not_said_of_a_result_that_shows_only_the_place(self):
        """The first of two showed a dog in her own photo, and under it stood that the whole photo was painted anew."""
        rig = self.rig
        before = rig.bridge.before
        pictures = {QWEN21_LIGHTNING_ID: same.edited(before), H3_IMAGE_ID: ImageEnhance.Brightness(same.edited(before)).enhance(0.6)}

        def fill(image, _prompt, _negative, variations, _strength, _seed, model, remove=False, **_more):
            data = encode(*same.SIZE, pictures[model].convert("RGBA").tobytes(), 4)
            return rig.bridge.insert_results(image, [data] * variations, Rect(0, 0, *same.SIZE), "Generative Fill", 0.0, None, mask_pixels=rig.bridge.chosen.tobytes())

        rig.svc.app.generative_fill = fill
        first, second = rig.svc._edit_auto(rig.image, rig.svc.app, "Add a small dog.", "", None, 7, 1)
        self.assertLess(self.shown(first), 0.2)
        self.assertEqual(self.shown(second), 1.0)
        self.assertFalse([note for note in rig.notes() if note.startswith("The whole photo was painted anew")], "which of them?")


class MoreOfTheMeadow(unittest.TestCase):
    """The guide: "+ More makes more with the same settings and the same selection, also when you have selected something else since"."""

    BACK = [0, 0, 1000, 800]  # all but the dog, as "the background" finds it

    @staticmethod
    def sent(card, step, selection):
        """What the Edit card sends to the service after ``step`` in PhotoCraft."""
        pc = card.pc
        pc.update(history=(*pc["history"], step), documentKey=f"doc {step}", selection=selection, selectionKey=f"sel {step}" if selection else "")
        card.ws.document_key, card.ws.selection_key = pc["documentKey"], pc["selectionKey"]
        with patch.object(card.ws, "_mask_ready", return_value=True), patch.object(card.ws, "_apply_advanced", return_value=True):
            card.ws.submit()
        return card.service.start.call_args.args[1]

    def test_the_new_ones_are_told_the_same(self):
        """"Put Biscuit in a green meadow", and all but him is selected: the painter was told "a green meadow". Then the dashed line was
        taken away, to see the results, and for + More it was told to put Biscuit in a green meadow."""
        card = itself.TheEditCard()
        self.addCleanup(card.doCleanups)
        card.setUp()
        card.bar.go.disabled = False
        bridge, card.pc["history"] = card.service.bridge, ("Open",)
        card.pc["document"].update(width=1000, height=800, index=0)
        bridge.sides, bridge.selection_area = (), ("doc Load Transparency", "67.0%")
        sides.remember(bridge, 0, {**card.pc["document"], "key": "doc Load Transparency", "history": ["Open", "Load Transparency"], "hasSelection": True, "selectionBounds": self.BACK}, "the dog")
        card.write("put Biscuit in a green meadow")
        first = self.sent(card, "Load Transparency", self.BACK)
        self.assertEqual(first["around"], "the dog")
        card.service.layers, card.service._choice_kind, card.service.made_on.return_value = [object()], "fill", (self.BACK,)
        more = self.sent(card, "Deselect", None)
        # And what a real service makes of it.
        rig = results.MoreStaysOnTests()
        self.addCleanup(rig.doCleanups)
        rig.setUp()
        svc, pc = rig.service()
        svc.app.catalog, svc.app.active_model_id = itself.CATALOG, lambda: DREAM
        asked, fill = [], svc.app.generative_fill
        svc.app.generative_fill = lambda image, prompt, *args, **options: (asked.append(prompt), fill(image, prompt, *args, **options))[1]
        pc.pick(results.FIRST)
        for params in (first, more):
            rig.job(svc, "fill", {**results.EDIT, **{name: params[name] for name in ("prompt", "around") if name in params}, "model": DREAM})
            pc.deselect()
        self.assertEqual(len(svc.layers), 4)
        self.assertEqual(asked, ["a green meadow"] * 2)


class OneOfTheWindows(queue.Case):
    def test_the_line_says_what_is_selected(self):
        """"Make the windows blue", and one of them is clicked: "The windows are selected.", and one was. A search by these words
        selects all of them."""
        name, model = named_thing.name("make the windows blue"), wevisone.WeVisOne(".")
        self.assertEqual(name, "the windows")
        for one in (patch.object(model, "_client", return_value=Mock()), patch.object(wevisone, "encoder", return_value="m"),
                    patch.object(model, "_questions", return_value=(None, lambda _picture, words: {name: [queue.CUP, queue.SPOON]}.get(words, [])))):
            one.start()
            self.addCleanup(one.stop)
        self.model.named_at = model.named_at  # the real one
        self.click(named=name)
        self.over()
        found = self.picks.told.outcome
        line = point_at.selected(found) if found.named else point_at.CLICKED
        first, second = (self.picture.selection.getpixel(at) > 250 for at in ((210, 170), (350, 180)))
        self.assertTrue(first)
        self.assertEqual(second, line == "The windows are selected.", line)

class WhatTheLinesSay(unittest.TestCase):
    def clicked(self, wish):
        """What stands in Edit after Point at it and a click on the thing that the words name."""
        name = named_thing.name(wish)
        return point_at.selected(SimpleNamespace(named=name)) if name else point_at.CLICKED

    def test_what_was_clicked_is_said_in_a_sentence(self):
        """"Her younger is selected." "The people is selected." """
        for wish, *right in (("make her younger", "She is selected."), ("make her thinner", "She is selected."), ("make her bald", "She is selected."), ("make her hair blonde", "Her hair is selected."), ("make the sky cloudy", "The sky is selected."),
                             ("make the car invisible", "The car is selected."), ("remove the people", "The people are selected."), ("blur the people behind me", "The people are selected."),
                             ("make her teeth white", "Her teeth are selected.")):
            with self.subTest(wish):
                self.assertIn(self.clicked(wish), (point_at.CLICKED, *right))

    def test_lots_of_flowers_are_flowers(self):
        """"The lots of flowers are missing in result 2." And the Select model was asked for "all the lots of flowers"."""
        found = added.wish("add lots of flowers", 0.1)
        if found is not None:  # or no look, as for "a lot of flowers"
            self.assertEqual((found.question, added.line(found, [2], [], False)), ("all the flowers", "The flowers are missing in result 2."))


class ABoxAroundSomebody(slim.SlimRig):
    BOX = (0.4, 0.3, 0.6, 0.8)

    def test_a_box_around_somebody_is_no_empty_place(self):
        """"Put him in a suit", and a box around him: the box itself was selected, with all that stands beside him. ``added`` and
        ``edit_plan.only_adds`` know that such words speak of somebody who is there."""
        self.ws.drafts["fill"].set("")
        self.arrange(pc={"selection": None})
        self.ws.navigate("fill")
        self.live.on = True
        point_at.begin(self.ws)
        for words in ("put him in a suit", "put her in a red dress", "put the dog on a sofa", "put the mug on a wooden table"):
            with self.subTest(words):
                self.ws.drafts["fill"].set(words)
                self.assertFalse(point_at.as_drawn(self.ws, "box", self.BOX))


class OnAMac(contract.Rig):
    """On macOS and Linux Select is a card, and the thing is clicked in its small preview."""

    def test_a_click_there_means_what_the_words_name(self):
        """The guide says it of every computer: for "make the red leather jacket green" a click on it takes just that, and not the
        person who wears it. In the small preview the click took her, and no line said what was taken."""
        self.ws.navigate("fill")
        self.ws.drafts["fill"].set("make the red leather jacket green")
        with patch.object(self.ws, "panel") as panel:
            point_at.begin(self.ws)
        panel.assert_called_with("refine")  # the card with the small preview
        with patch.object(canvas_select, "_run") as run:
            canvas_select._submit(self.ws.main, "click", self.pc["documentKey"], (0.5, 0.6))
            run.call_args.args[-1](None, "")
        kind, params = self.service.start.call_args.args
        self.assertEqual((kind, params["action"]), ("select", "click"))
        self.assertEqual(params.get("named"), "the red leather jacket")


if __name__ == "__main__":
    unittest.main()
