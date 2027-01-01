# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57, what beginners write into Edit: a plain background (plain_background), what they do not want (not_wanted), an example that
suits the model, words that go once their result is kept, a box that is the place itself, and what is said before a removal that would
look rough. No engine, no PhotoCraft."""

import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_photocraft_itself as itself  # noqa: E402
import test_v53_bar as slim  # noqa: E402
import test_v53_pick_queue as queue  # noqa: E402
import test_v57_select as select  # noqa: E402
from PIL import Image  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_reach,
    canvas_results,
    canvas_select,
    canvas_select_bar,
    canvas_start,
    canvas_tools,
    cut_out,
    edit_plan,
    first_lesson,
    not_wanted,
    plain_background,
    point_at,
    selection,
    service,
    setup_words,
    whats_next,
)
from roodini_photocraft.bridge import PCImage  # noqa: E402
from roodini_photocraft.pick_queue import Pick  # noqa: E402
from roodini_photocraft.removal_advice import surroundings  # noqa: E402
from roodini_photocraft.selection_advice import SelectionSampler  # noqa: E402
from roodini_photocraft.service import Service  # noqa: E402

from roodini.app import App  # noqa: E402

DREAM, QWEN = ("dreamshaper-8-inpainting", "DreamShaper 8"), ("qwen-image-edit-2511-gguf-q4", "Qwen-Image-Edit-2511")
WHITE = ("#ffffff", "white")


class APlainBackground(unittest.TestCase):
    ON = {  # the color it names, and the thing
        ("white", ""): ("plain white background", "Plain white background please!", "white background", "make the background white", "background white",
                        "Make the background pure white, no grey", "pure bright white background like in an online shop, no grey",
                        "replace the background with plain white", "can you please make the background white?", "remove the background and make it white",
                        "the background must be completely white", "background should be white like paper", "use a plain background", "white background without shadows",
                        "make the background plain white and leave everything else as it is", "white background. Do not change the mug!", "white back ground",
                        "the product on a white background", "the background should be white not grey", "white bg", "make everything else white", "change the background from gray to white",
                        "replace the gray background with white", "white studio background", "seamless white background", "white background, no props, no reflections"),
        ("white", "the mug"): ("Make the background plain white. Keep the mug exactly as it is.", "plain white background, keep the mug exactly as it is",
                               "put the mug on a white background", "the mug on a pure white background", "cut out the mug and put it on a white background",
                               "I would like a white background behind the mug", "I need the mug on white for my shop", "mug on white", "just the mug on white", "make everything white except the mug",
                               "everything around the mug white", "I want the background to be completely white, the mug should stay", "white background, the mug must stay the same"),
        ("white", "the mug and the spoon"): ("white background, keep the mug and the spoon", "white background, the mug and the spoon should stay"),
        ("off-white", ""): ("off-white background", "off white backdrop"), ("light blue", "the mug"): ("everything around the mug light blue",),
        ("black", ""): ("turn the background black",), ("blue", ""): ("solid blue background", "change the white background to blue"), ("light gray", ""): ("put him on a plain light grey background",),
        ("blue", "the white mug"): ("put the white mug on a blue background",),
        ("", ""): ("remove the background", "take the background away", "remove the whole background from the photo", "no background", "transparent background",
                   "make the background transparent", "cut it out", "get rid of the background", "the mug with no background", "PNG with transparent background", "make it transparent"),
        ("", "the dog"): ("cut out the dog", "cut the dog out", "isolate the dog"),
    }
    EDITS = ("a white wall behind her", "a white tablecloth", "white background with flowers", "a cat on a white background", "make the background blurry", "white marble background",
             "black and white background", "add a white cat in the background", "make the coat white", "make it white", "pure white", "put him on a white horse", "put her in a white dress",
             "remove the people in the background", "remove the man behind her", "remove the car from the background", "make the background darker", "a dark background with stars",
             "change the background to a beach", "a green meadow", "make the background green grass", "remove the dark ring around the plate, white plate", "clean up the background",
             "white studio background with soft shadow", "make the balloon green", "cut the grass", "cut the tree out of the photo", "make the background a red brick wall",
             "put the mug on a white table", "keep the background, make the mug white", "keep the background white", "gradient background from white to blue",
             "Please put Biscuit in a green meadow instead of the fence and the gravel, but he must stay exactly the same dog", "make the background plain white and add a red balloon",
             "white background, no handle", "white background, no text on the mug", "white background, don't remove the handle", "don't make the background white", "I don't want a white background",
             "no white background", "put text on white", "remove the people in the background, no fence", "don't change the background", "the white background is too bright", "", "  ", "no", None)

    def test_who_wants_one(self):
        for (name, thing), said in self.ON.items():
            for words in said:
                with self.subTest(words):
                    found = plain_background.wish(words)
                    self.assertIsNotNone(found)
                    self.assertEqual((found.name, found.thing), (name, thing))
                    self.assertRegex(found.colour, r"^#[0-9a-f]{6}$" if name else r"^$")

    def test_a_picture_behind_somebody_is_edits(self):
        for words in self.EDITS:
            with self.subTest(words):
                self.assertIsNone(plain_background.wish(words))

    def test_a_color_alone_means_the_background_only_where_that_is_selected(self):
        for words in ("pure white", "only pure white, no grey", "make it white"):
            self.assertEqual(plain_background.wish(words, True)[:2], WHITE)
            self.assertIsNone(plain_background.wish(words))
        for words in ("a white wall", "make it dark", "no grey"):
            self.assertIsNone(plain_background.wish(words, True), words)

    def test_make_it_transparent_may_mean_the_window_that_is_selected(self):
        self.assertIsNone(plain_background.wish("make it transparent", False))
        self.assertEqual(plain_background.wish("make it transparent", True), plain_background.Wish())

    def test_what_is_no_thing_is_not_cut_out(self):
        """"White background and keep the shadow" cut out the shadow, and the mug was gone."""
        for words in ("white background and keep the shadow", "white background, keep the soft shadow please", "white background, keep the shadow under the mug", "white background, the shadow should stay"):
            with self.subTest(words):
                found = plain_background.wish(words)
                self.assertEqual(found, plain_background.Wish(*WHITE, "", True))
                self.assertEqual(plain_background.line(found, anew=False), "Roodini can cut out what stands in front exactly, on plain white. The shadow goes with the background.")
        for words in ("white background, keep the original colors", "white background, keep the size", "white background, keep the text on the mug", "white background, keep the handle too"):
            with self.subTest(words):
                self.assertEqual(plain_background.wish(words), plain_background.Wish(*WHITE))

    def test_the_line_is_right_for_one_and_for_many(self):
        for words, line in (("cut out the shoes", "Roodini can cut out the shoes exactly, with nothing behind."), ("put the chairs on white", "Roodini can cut out the chairs exactly, on plain white."),
                            ("isolate the two people", "Roodini can cut out the two people exactly, with nothing behind.")):
            self.assertEqual(plain_background.line(plain_background.wish(words), anew=False), line)

    def test_it_takes_no_time(self):
        """At every key that is pressed."""
        for words in ("it is " * 40, "please make the " * 15, "the mug the mug " * 15 + "on", "remove " + "the " * 50 + "back", "cut out the big red mug " * 9, "everything around the mug " * 9,
                      "no shadow or " * 18, "keep the mug and the " * 11):
            began = time.perf_counter()
            plain_background.wish(words)
            self.assertLess(time.perf_counter() - began, 0.2, words)


class WhatIsNotWanted(unittest.TestCase):
    WISHES = {
        "Please put Biscuit in a green meadow instead of the fence and the gravel, but he must stay exactly the same dog": ("Please put Biscuit in a green meadow", ("fence", "gravel")),
        "Please take away the ugly fence and the gravel and let Biscuit sit in a green meadow. Biscuit must stay exactly the same dog!":
            ("let Biscuit sit in a green meadow.", ("ugly fence", "gravel")),
        "a green meadow without a fence": ("a green meadow", ("fence",)), "a green meadow without a fence and a blue sky": ("a green meadow and a blue sky", ("fence",)),
        "a beach with no people or boats in the water": ("a beach in the water", ("people", "boats")), "no fence, gravel or people, just grass": ("just grass", ("fence", "gravel", "people")),
        "instead of the fence a green hedge": ("a green hedge", ("fence",)), "a white wall, not grey": ("a white wall", ("grey",)),
        "a forest without the hose, the bucket and the ladder": ("a forest", ("hose", "bucket", "ladder")), "a quiet street without anyone": ("a quiet street", ("people",)),
        "I don\u2019t want a fence. A green meadow": ("A green meadow", ("fence",)), "the sky should not be dark, a blue sky": ("a blue sky", ("dark",)),
        "replace the red jacket with a blue wool coat": ("a blue wool coat", ("red jacket",)), "a table without a cloth but with flowers": ("a table with flowers", ("cloth",)),
        "no fence": ("", ("fence",)), "nobody on the beach": ("", ("people",)),
        # only the unwanted thing: what stands behind it is wanted
        "instead of the napkin put flowers there": ("put flowers there", ("napkin",)), "instead of the fence there should be a hedge": ("there should be a hedge", ("fence",)),
        "rather than a wall I would like the sea": ("I would like the sea", ("wall",)), "instead of a tie put on a scarf": ("put on a scarf", ("tie",)),
        "a meadow without a fence behind him and mountains in the distance": ("a meadow and mountains in the distance", ("fence",)),
        "a street without cars at night": ("a street at night", ("cars",)), "a dog without a leash on a green lawn": ("a dog on a green lawn", ("leash",)),
        "a cup without a handle standing on a table": ("a cup standing on a table", ("handle",)), "a kitchen with no people in it at night": ("a kitchen at night", ("people",)),
        "no fence just grass": ("just grass", ("fence",)), "no clouds only blue sky": ("only blue sky", ("clouds",)), "no fence please just grass": ("just grass", ("fence",)),
        "no fence, a meadow with flowers or grass": ("a meadow with flowers or grass", ("fence",)), "get rid of the car and show an empty street": ("show an empty street", ("car",)),
        "no fence and gravel": ("", ("fence", "gravel")), "she should not wear glasses": ("", ("glasses",)), "a man not wearing a tie, in a blue suit": ("a man, in a blue suit", ("tie",)),
        "replace the sofa by the window with a green armchair": ("a green armchair", ("sofa",)),
        "portrait of a knight without helmet or shield in the rain, dramatic light, no watermark, 85mm":
            ("portrait of a knight in the rain, dramatic light, 85mm", ("helmet", "shield", "watermark")),
        # what is to stay as it is, is not forbidden
        "don't touch the wall and the floor, a red sofa": ("a red sofa", ()), "don't change her face, blue hat and red shoes": ("blue hat and red shoes", ()),
        "leave the wall as it is and paint the door green": ("paint the door green", ()), "keep the lamp but make it red": ("make it red", ()),
        "make the table light wood, leave the salmon and the plate like they are": ("make the table light wood", ()),
        "a wooden bench. Do not change the windows, wall, floor or bench.": ("a wooden bench.", ()),
        "make the red leather jacket emerald green, same jacket, same person, same face": ("make the red leather jacket emerald green", ()),
    }

    def test_it_comes_out_of_the_words(self):
        for wish, parts in self.WISHES.items():
            with self.subTest(wish):
                self.assertEqual(tuple(not_wanted.split(wish)), parts)

    def test_what_is_only_polite_is_not_painted(self):
        """Of "Hi, please remove the fence and replace it with a sandy beach" the word "Hi" was left, and somebody looked out from behind the dog."""
        for wish, parts in (("Hi, please remove the fence and replace it with a sandy beach", ("a sandy beach", ("fence",))), ("Hello! A sandy beach. Thank you very much!", ("A sandy beach.", ())),
                            ("no fence, a meadow, thanks", ("a meadow", ("fence",)))):
            with self.subTest(wish):
                self.assertEqual(tuple(not_wanted.split(wish)), parts)
        for wish in ("a hello kitty mug", "please", "a sign in front of the house, so much snow", "thank you card on a table"):
            with self.subTest(wish):
                self.assertEqual(tuple(not_wanted.split(wish)), (wish, ()))

    def test_every_other_wish_stays_as_it_is(self):
        for wish in ("a green meadow with wild flowers and blue sky", "a sign that says \"no parking\"", "a house no longer white", "no", "a photo of snow not only in winter", "",
                     "a kitchen with no", "  two  spaces ", "a clean table with nothing on it",
                     # it can be read in two ways
                     "a woman with no makeup and long hair", "a cake with no candles and strawberries", "a table without the cloth and the vase on it", "no clouds blue sky",
                     "instead of the fence green grass", "replace the car with a horse and the tree with a lamp", "I don't want the red car, I want a blue one", "make his hair not so long",
                     # "no" and "not" that take nothing away
                     "make the no parking sign blue", "a no entry sign on the pole", "do not disturb sign on the door", "a dog that is not on a leash", "a man who can not swim",
                     "take the dog out for a walk", "a forest without end", "no thanks",
                     # how something is to be, and not that it stays
                     "leave the window open", "leave the door open", "keep the lights on", "keep it dark", "keep a small lamp on the table", "keep it simple, a white vase",
                     "the same dress, but in blue", "same coat, red", "the same chair, in green leather", "keep the mug"):
            with self.subTest(wish):
                self.assertEqual(tuple(not_wanted.split(wish)), (wish, ()))

    def made(self, model="dreamshaper-8-inpainting"):
        svc = Service.__new__(Service)
        app = SimpleNamespace(catalog=itself.CATALOG, log=Mock(), active_model_id=lambda: model, SMALL_REMOVAL_PROMPT="an empty place", REMOVAL_PROMPT="more of the same")
        svc._noted = Mock()
        return svc, app

    def test_a_model_that_paints_what_it_reads_gets_it_as_what_must_not_be_there(self):
        svc, app = self.made()
        wish = {"prompt": "a green meadow instead of the fence and the gravel"}
        for model in (DREAM[0], "active", ""):
            svc._noted.reset_mock()
            self.assertEqual(svc._described(app, model, wish), ("a green meadow", "fence, gravel"))
            svc._noted.assert_called_once_with("Not wanted: fence, gravel.", "info")
            logged = str(app.log.info.call_args)
            self.assertFalse([word for word in ("meadow", "fence", "gravel") if word in logged], "what people type stays out of the log")
        self.assertEqual(svc._described(app, DREAM[0], {**wish, "negative": "text"}), ("a green meadow", "text, fence, gravel"), "with the person's own Avoid")

    def test_a_model_that_does_what_it_is_told_gets_the_sentence(self):
        svc, app = self.made()
        wish = {"prompt": "a green meadow instead of the fence", "negative": "text"}
        for model in (QWEN[0], "not in the catalog"):
            self.assertEqual(svc._described(app, model, wish), (wish["prompt"], "text"))
        svc._noted.assert_not_called()

    def test_where_no_words_are_left(self):
        """An Edit without words would take the selected thing out with another model, and "no moustache" on a face asked for a deserted place."""
        svc, app = self.made()
        self.assertEqual(svc._described(app, DREAM[0], {"prompt": "no fence", "around": "the dog"}), ("an empty place", "fence"))
        svc._noted.reset_mock()
        self.assertEqual(svc._described(app, DREAM[0], {"prompt": "leave the window open"}), ("leave the window open", ""))
        svc._noted.assert_not_called()
        for wish, name in (("no moustache", "moustache"), ("she should not wear glasses", "glasses")):
            self.assertEqual(svc._described(app, DREAM[0], {"prompt": wish}), (wish, name))
        self.assertEqual(svc._described(app, DREAM[0], {"prompt": "no fence"}, "expand"), ("", "fence"))
        self.assertEqual(svc._described(app, DREAM[0], {"prompt": "no fence"}, "generate"), ("no fence", ""))

    def test_what_is_there_already_is_not_painted_again(self):
        """With everything but the dog selected he got a second tail and a hump: the model went on with him past his outline."""
        svc, app = self.made()
        wish, cut = {"around": "the dog"}, self.around((40, 30, 120, 200))
        self.assertEqual(svc._new_place(app, DREAM[0], wish, "put Biscuit in a green meadow", "fence", cut), ("a green meadow", "fence, dog", {"place_alone": True}))
        self.assertEqual(svc._new_place(app, DREAM[0], {"around": "it"}, "a green meadow", "", cut), ("a green meadow", "", {"place_alone": True}))
        self.assertEqual(svc._new_place(app, DREAM[0], wish, "two dogs on a beach", "", cut)[1], "", "what is wished for is not forbidden")
        self.assertEqual(svc._new_place(app, DREAM[0], wish, "put Biscuit in a green meadow", "", self.around((40, 30, 120, 170))), ("a green meadow", "", {}), "he would hang in the air")
        for around in ("", None, 7):
            self.assertEqual(svc._new_place(app, DREAM[0], {"around": around}, "put Biscuit in a green meadow", "", cut), ("put Biscuit in a green meadow", "", {}))
        self.assertEqual(svc._new_place(app, QWEN[0], wish, "put Biscuit in a green meadow", "", cut), ("put Biscuit in a green meadow", "", {}), "it does what it is told")
        self.assertEqual(svc._new_place(app, "realvisxl-v5", wish, "put Biscuit in a green meadow", "", cut), ("a green meadow", "", {}), "it lays nothing out first")

    @staticmethod
    def around(*boxes, size=(300, 200)):
        """All of the picture but what lies in these boxes."""
        found = Image.new("L", size, 255)
        for box in boxes:
            found.paste(0, box)
        return found

    def test_only_where_the_frame_cuts_it_off(self):
        """A car hung over the road, and a bird behind a branch lost its legs."""
        cut = edit_plan.cut_by_the_frame
        self.assertTrue(cut(self.around((40, 30, 120, 200))))
        self.assertTrue(cut(self.around((40, 30, 120, 200), (200, 50, 202, 52))), "a few loose pixels")
        self.assertFalse(cut(self.around((40, 30, 120, 160))))
        self.assertFalse(cut(self.around((40, 30, 120, 90), (40, 100, 120, 200))), "in two pieces")
        self.assertFalse(cut(self.around()))
        self.assertTrue(cut(self.around((1000, 900, 2400, 4000), size=(6000, 4000))))

    def test_nothing_shines_through_a_family(self):
        """There is a seam in the outline where two people stand close: yellow and pink edges around two boys."""
        seen = self.around((40, 30, 160, 200))
        seen.paste(120, (98, 60, 101, 200))
        found = edit_plan.sealed(seen)
        self.assertEqual(found.crop((90, 80, 110, 180)).getextrema(), (0, 0))
        self.assertEqual(found.crop((0, 0, 38, 200)).getextrema(), (255, 255))

    def test_a_gap_stays_a_gap(self):
        """Between an arm and the body, or the legs of a dog: the old fence stayed there, up to 50 pixels wide in a large photo."""
        for size, gaps in (((300, 200), (3, 20)), ((4000, 3000), (10, 20, 30)), ((6000, 4000), (10, 30, 50))):
            wide, high = size
            for gap in gaps:
                with self.subTest(size=size, gap=gap):
                    seen = self.around((wide // 4, high // 8, wide // 2, high), size=size)
                    left = wide * 3 // 8
                    seen.paste(120, (left - 1, high // 3, left + gap + 1, high))  # its own soft edges
                    seen.paste(255, (left, high // 3, left + gap, high))
                    inside = edit_plan.sealed(seen).crop((left, high // 2, left + gap, high))
                    self.assertEqual(inside.getextrema(), (255, 255))

    def test_the_place_alone(self):
        for words, place in (("let Biscuit sit in a green meadow", "a green meadow"), ("put the big brown dog on a sandy beach at sunset", "a sandy beach at sunset"),
                             ("change the background to a beach", "a beach"), ("the background should be a snowy forest", "a snowy forest"),
                             ("show her in front of the Eiffel tower", "the Eiffel tower"), ("a green meadow", "a green meadow"), ("make it look like winter", "make it look like winter"),
                             ("have a dog in the grass", "have a dog in the grass"), ("background", "background"), ("", "")):
            with self.subTest(words):
                self.assertEqual(not_wanted.place(words, "the dog"), place)
        self.assertEqual(not_wanted.place("put the couple on a beach", "it"), "a beach", "nobody has named them")
        self.assertEqual(not_wanted.split("replace the background with a beach"), ("a beach", ()))

    def test_only_the_name_of_what_stays_goes(self):
        """"Put balloons in the sky" painted four skies and no balloon."""
        for words in ("put balloons in the sky", "put flowers in the grass", "put palm trees on a beach", "show mountains in the distance", "put snow on the mountains", "let it snow in the park",
                      "make it look like autumn in the park", "put the mountains in the distance", "make it a rainy day in Paris", "put flowers behind the dog in the grass", "Put flowers in the grass"):
            for stays in ("the dog", "it"):
                self.assertEqual(not_wanted.place(words, stays), words)
        for words, place in (("put my dog in the snow", "the snow"), ("put him and the cat on a beach", "a beach"), ("Put Biscuit on a beach", "a beach")):
            self.assertEqual(not_wanted.place(words, "the dog and the cat"), place)

    def test_the_names_of_things_end_there(self):
        self.assertEqual(not_wanted.things("the cat and the skateboard"), ("cat", "skateboard"))

    def test_a_color_is_not_forbidden_with_its_thing(self):
        """"Without a blue container": the summer sky came out gray."""
        self.assertEqual(not_wanted.negative(("blue container", "grey")), "container, grey")

    def test_the_edit_gets_them(self):
        svc, app = self.made()
        app.installed_models, app.option = lambda _mode: [], lambda _name: False
        app.generative_fill = Mock(return_value=[])
        app.settings = SimpleNamespace(remote_fibo=False)
        svc.bridge, svc._know_outline = Mock(), Mock()
        with patch.object(service, "_choices", side_effect=lambda *_a, **_k: service.contextlib.nullcontext()):
            svc._edit_by_hand(PCImage(Mock(), "a.png", 0), app, {"prompt": "a meadow, no fence"}, 7, 1, DREAM[0])
            self.assertEqual(app.generative_fill.call_args.args[1:3], ("a meadow", "fence"))
            svc.bridge._snapshot.return_value = Image.new("RGBA", (300, 200)), self.around((40, 30, 120, 200))
            svc._edit_by_hand(PCImage(Mock(), "a.png", 0), app, {"prompt": "put him in a meadow, no fence", "around": "the dog"}, 7, 1, DREAM[0])
            self.assertEqual(app.generative_fill.call_args.args[1:3], ("a meadow", "fence, dog"))
            self.assertIs(service._choices.call_args.kwargs["place_alone"], True)
            self.assertEqual(service._choices.call_args.kwargs["written"], "put him in a meadow, no fence")

    def test_the_layer_has_the_name_that_was_written(self):
        """"Generative Fill: the sky", for whoever wrote "put balloons in the sky"."""
        app = SimpleNamespace(job_options={})
        self.assertEqual(App._named(app, "Generative Fill", "the sky"), "Generative Fill: the sky")
        app.job_options = {"written": "put him under a blue sky"}
        self.assertEqual(App._named(app, "Generative Fill", "a blue sky"), "Generative Fill: put him under a blue sky")


class ThePicks(queue.Case):
    """The button in Edit, from the line of picks to PhotoCraft."""

    def setUp(self):
        with patch.object(queue, "PhotoCraft", select.PhotoCraft):
            super().setUp()
        self.ws.drafts = {"fill": SimpleNamespace(get=lambda: self.box, set=lambda text: setattr(self, "box", text))}
        self.box = "plain white background"
        self.ws.bar.keep_unsent = Mock()
        self.ws.mode = "fill"

    def rows(self):
        return [(row["name"], row.get("visible", True), row.get("color")) for row in self.picture.layers]

    def test_with_nothing_selected_the_thing_is_found_first(self):
        self.model.around = "the cup"
        self.addCleanup(delattr, self.model, "around")
        self.model.answers["the background"] = select.AROUND_CUP
        self.picks.add(Pick("describe", words="the background", tool="fill", after=Pick("blank", tool="fill", colour=("#2f6fd3", "blue"), joins=True, wish=self.box)))
        self.over()
        self.assertEqual((self.picks.told.kind, self.picks.told.pick.action), ("done", "blank"))
        self.assertEqual(self.rows(), [("Cut out", True, None), ("Blue background", True, "#2f6fd3"), ("Background", False, None)])
        self.assertEqual(self.picture.layers[0]["mask"].tobytes(), select.CUP.tobytes())
        self.assertEqual(self.picture.history, ["Open", "Blue background"], "the search and the cut-out are one step")
        self.assertNotEqual(self.picks.told.outcome.key, "", "Undo is offered")
        self.pc.run("history.undo")
        self.assertEqual((self.picture.history, self.rows()), (["Open"], [("Background", True, None)]), "and one Undo takes it back")
        self.assertEqual(self.box, "")  # done
        self.ws.bar.keep_unsent.assert_called_once_with("plain white background")

    def test_photocraft_calls_the_pick_load_selection(self):
        """0.25 on the test PC. The step before it is only taken in where it is the pick's own."""
        for name, joined in (("Load Selection", True), ("Object Selection", False)):
            with self.subTest(name):
                before, now = ["Open", name], ["Open", name, "New Layer", "Stamp Visible", "Reveal Selection", "Layer Visibility"]
                bridge = Mock()
                bridge.history.side_effect = [before, now, now]
                bridge._flat_layers.return_value = []
                with patch.object(cut_out, "_on_top", return_value=5):
                    done = cut_out.do(bridge, "cut", "replace", 0, {"name": "a.jpg", "mode": "RGB"}, joins=True)
                self.assertEqual((done.joined, bridge.collapse.call_args.args[1]), (joined, 1 if joined else 2))

    def test_where_nothing_stands_out_nothing_is_cut(self):
        self.model.answers["the background"] = queue.NothingFound("nothing")
        self.picks.add(Pick("describe", words="the background", tool="fill", after=Pick("blank", tool="fill", wish=self.box)))
        self.over()
        self.assertEqual((self.picks.told.kind, self.picks.told.pick.action, self.picks.busy), ("nothing", "describe", False))
        self.assertEqual((self.picture.history, self.box), (["Open"], "plain white background"))

    def test_words_that_were_written_since_stay(self):
        self.click()
        self.over()
        self.box = "a red mug"
        self.picks.add(Pick("white", tool="fill", wish="plain white background"))
        self.over()
        self.assertEqual((self.picks.told.kind, self.box), ("done", "a red mug"))
        self.assertEqual(self.rows()[1], ("White background", True, "#ffffff"))


@unittest.skipIf(tk is None, "Tk not installed")
class TheEditCard(itself.TheEditCard):
    """With the fixture of the wishes that are PhotoCraft's own."""

    LINE = "Roodini can cut out what stands in front exactly, on plain white."
    SELECTED = "Roodini can cut out what is selected exactly, on plain white."

    def around(self, thing):
        """What is selected, as the picks tell: the picture around ``thing``, a thing where that is "", None for nobody knows."""
        for name, found in (("around", thing), ("background", None if thing is None else bool(thing))):
            patched = patch.object(canvas_select_bar, name, return_value=found)
            patched.start()
            self.addCleanup(patched.stop)

    def press(self, words):
        with patch.object(self.ws.picks, "add") as added:
            self.button(words).invoke()
        added.assert_called_once()
        return added.call_args.args[0]

    def test_a_plain_background_has_a_button(self):
        """Somebody's main wish: seven pictures, none of them white."""
        self.write("plain white background, keep the mug exactly as it is")
        line = "Roodini can cut out the mug exactly, on plain white. Edit would paint a new place instead."
        self.assertEqual(self.said().count(line), 1, self.said())
        self.assertEqual(self.button("Put it on white")["bg"], itself.cw.MINT)
        with patch.object(self.ws, "notice") as notice:
            canvas_tools.run_from_prompt(self.ws)  # Enter never sends it by the way
            notice.assert_called_once_with(line)
        pick = self.press("Put it on white")
        self.assertEqual((pick.action, pick.words, pick.tool), ("describe", "everything except the mug", "fill"))
        self.assertEqual((pick.after.action, pick.after.colour, pick.after.tool, pick.after.wish),
                         ("blank", WHITE, "fill", "plain white background, keep the mug exactly as it is"))
        self.write("remove the background")
        self.assertEqual((self.press("Cut it out").words, self.press("Cut it out").after.action), ("the background", "bare"))

    def test_what_is_selected_decides(self):
        self.select((120, 380, 300, 180))
        for side, white, none in (("the mug", "blank", "bare"), ("", "white", "cut")):
            with self.subTest(side):
                self.around(side)
                self.write("white background")
                self.assertIn((self.LINE if side else self.SELECTED) + plain_background.ANEW, self.said())
                self.assertEqual(self.button(canvas_tools.POINT_AT)["fg"], canvas_tools.cw.DIM)  # only the quiet one beside what is selected
                pick = self.press("Put it on white")
                self.assertEqual((pick.action, pick.after, pick.colour), (white, None, WHITE))
                self.write("no background")
                self.assertEqual((self.press("Cut it out").action, self.press("Cut it out").colour), (none, ()))
        self.around("the mug")
        self.write("pure white, no grey")
        self.assertIn(self.LINE + plain_background.ANEW, self.said())
        self.around("")
        self.write("pure white, no gray")
        self.assertIsNone(self.button("Put it on white"), "a white coat, perhaps")

    def test_a_selection_nobody_knows_anything_of_is_looked_at_anew(self):
        self.select((120, 380, 300, 180))
        self.around(None)
        self.write("white background")
        self.assertEqual(self.press("Put it on white").action, "describe")

    def test_a_patch_drawn_by_hand_is_no_thing(self):
        """Somebody painted over the wall, and the wall was kept and the mug hidden, "exactly"."""
        for how in ("Selection Brush", "Rectangular Marquee", "Lasso", "Magic Wand"):
            for words, asked in (("make the background white", "the background"), ("cut out the dog", "everything except the dog")):
                with self.subTest(how, words=words):
                    self.select((120, 80, 300, 180))
                    self.pc.update(history=("Open", how), revision=3)
                    self.write(words)
                    self.assertFalse([x for x in self.said() if "selected exactly" in x])
                    pick = self.press("Put it on white" if "white" in words else "Cut it out")
                    self.assertEqual((pick.action, pick.words, pick.after.joins), ("describe", asked, True))

    def test_another_thing_is_selected_than_the_words_name(self):
        self.select((120, 380, 300, 180))
        self.around("the mug")
        self.write("cut out the dog")
        self.assertEqual(self.press("Cut it out").words, "everything except the dog")
        self.around("")
        with patch.object(canvas_select_bar, "searched", return_value="the brown mug"):
            self.write("cut out the dog ")
            self.assertEqual(self.press("Cut it out").action, "describe")
            self.write("cut out the mug")
            self.assertEqual(self.press("Cut it out").action, "cut")
        self.write("cut out the dog")
        self.assertEqual(self.press("Cut it out").action, "cut", "it was clicked: Point at it, after a search that found nothing")

    def test_the_button_the_sentence_names_is_there(self):
        """"Press Point at it": it was hidden just then."""
        for selected in (None, (120, 80, 300, 180)):
            with self.subTest(selected):
                self.pc["selection"], self.pc["selectionKey"] = None, ""
                if selected:
                    self.select(selected)
                    self.pc.update(history=("Open", "Lasso"), revision=3)
                    self.bar.go.disabled = False
                self.write("cut out the penguin")
                self.assertIn(canvas_tools.MEAN_ANOTHER, self.said())
                self.assertNotIn(canvas_tools.HAS_TO_FIT, self.said(), "nothing new goes there")
                with patch.object(point_at, "begin") as begun:
                    self.button(canvas_tools.POINT_AT).invoke()
                begun.assert_called_once_with(self.ws)

    def test_undo_stands_beside_the_line(self):
        """Ctrl+Z belongs to the empty box, where the cursor is: it brought the words back and not the photo."""
        done = selection.Outcome("blank", "replace", "after", around="the mug")
        told = SimpleNamespace(kind="done", pick=Pick("blank", tool="fill", colour=WHITE), outcome=done, text="", at=0.0)
        memory = canvas_select_bar.seen(self.ws)
        self.ws.picks.told = memory.told = told
        memory.done, memory.key = done, "after"
        self.pc["documentKey"] = "after"
        self.write("")
        self.assertTrue([x for x in self.said() if x.startswith("The background is white now")], self.said())
        with patch.object(self.ws, "_editor") as pressed:
            self.button("Undo").invoke()
        pressed.assert_called_once_with("undo", "after")
        memory.undoing = 0.0
        self.pc["documentKey"] = "something else since"
        self.write("")
        self.assertIsNone(self.button("Undo"), "it would take back something else")

    def test_with_a_model_that_can_it_is_only_offered(self):
        self.with_model(*QWEN)
        self.select((120, 380, 300, 180))
        self.around("the mug")
        self.write("white background")
        self.assertIn(self.LINE, self.said())
        self.assertEqual(str(self.button("Run edit")["state"]), "normal")

    def test_not_while_results_wait_or_a_pick_runs(self):
        self.write("white background")
        with patch.object(self.ws, "notice") as notice, patch.object(self.ws.picks, "add") as added:
            with patch.object(canvas_select_bar, "blocked", return_value="Keep or discard first."):
                self.button("Put it on white").invoke()
            with patch.object(type(self.ws.picks), "busy", True):
                self.button("Put it on white").invoke()
        self.assertEqual([call.args[0] for call in notice.call_args_list], ["Keep or discard first.", whats_next.WAIT])
        added.assert_not_called()

    def test_that_nothing_was_found_stands_beside_the_button_that_helps(self):
        memory = canvas_select_bar.seen(self.ws)
        for wish, says in (("white background", "It is not clear what stands in front. Press Point at it and click the thing. Then press Put it on white."),
                           ("cut out the penguin", "\u201cthe penguin\u201d was not found. Press Point at it and click the thing. Then press Cut it out.")):
            for chosen in (None, (120, 80, 300, 180)):  # also over a patch that is still selected
                with self.subTest(wish, chosen=chosen):
                    self.pc["selection"], self.pc["selectionKey"] = None, ""
                    if chosen:
                        self.select(chosen)
                    self.pc["documentKey"] = "then"
                    pick = Pick("describe", words="the background", tool="fill", after=Pick("blank", wish=wish), picture=canvas_select_bar.picture_key(self.pc))
                    self.ws.picks.told = memory.told = SimpleNamespace(kind="nothing", pick=pick, outcome=None, text="", at=0.0)
                    memory.key = "then"
                    self.write(wish)
                    self.assertIn(says, self.said())
                    self.assertIsNotNone(self.button(canvas_tools.POINT_AT))
                    self.assertIsNone(canvas_select_bar._exact_here(self.ws, self.pc, memory, 1.0), "and is not said twice")
                    self.write("cut out the cable")
                    self.assertNotIn(says, self.said())
                    self.assertIn(canvas_tools.MEAN_ANOTHER, self.said())
                    self.pc["documentKey"] = "now"
                    self.write(wish)
                    self.assertNotIn(says, self.said(), "something else is selected since")

    def test_the_run_is_told_who_stays(self):
        self.select()
        self.bar.go.disabled = False
        with patch.object(self.ws, "_mask_ready", return_value=True), patch.object(self.ws, "_apply_advanced", return_value=True):
            for side, sent in (("the dog", "the dog"), ("", None), (None, None)):
                self.ws.drafts["fill"].set("a green meadow")
                with self.subTest(side), patch.object(canvas_select_bar, "around", return_value=side):
                    self.service.start.reset_mock()
                    self.ws.submit()
                    self.assertEqual(self.service.start.call_args.args[1].get("around"), sent)

    # the example in the box -------------------------------------------------------------------------------------------------------

    def example(self):
        self.write("")
        return self.ws.main.field.placeholder.examples[0]

    def test_the_example_suits_the_model_at_every_moment(self):
        """Somebody saw "make the coat blue", with a model that has to be told "a blue wool coat"."""
        described, told = canvas_tools.DESCRIBE[0], canvas_tools.EXAMPLES["fill"][0]
        self.assertEqual(self.example(), described)
        facts = self.bar.refresher.get.return_value
        for name, models in (("the setup still runs", {}), ("it has just come, and is not in the list yet", {"fill": [DREAM]}),
                             ("only one that removes is here", {"fill": [("lama-big", "LaMa")]})):
            with self.subTest(name), patch.object(self.bar, "_model", return_value="active"):
                facts["models"] = models
                self.assertEqual(self.example(), described)
        with patch.object(self.bar, "_model", return_value="active"):
            facts["models"] = {"fill": [QWEN]}
            self.assertEqual(self.example(), told)
            facts["models"] = {}
            self.service.app.settings.remote_fibo = True  # another computer, whose models are not known yet
            self.assertEqual(self.example(), told)
        self.here()
        self.assertEqual(self.example(), described)
        self.with_model(*QWEN)
        self.assertEqual(self.example(), told)

    def test_also_in_the_box_for_the_next_words(self):
        with patch.object(canvas_reach, "describes", return_value=True):
            field = canvas_tools.prompt_field(self.ws.main.body, self.ws, "fill", width=40)
        self.assertEqual(field.placeholder.examples[0], canvas_tools.DESCRIBE[0])

    # the words of a result that was kept --------------------------------------------------------------------------------------------

    def kept(self, tool="fill", words="add two people", box=None, action="selected"):
        """A result of ``words`` is kept or discarded; what the box says then."""
        self.ws.drafts["fill"].set(words if box is None else box)
        self.ws.ran = "fill", words
        calls = []
        review = SimpleNamespace(card=SimpleNamespace(ws=self.ws, bar=SimpleNamespace(call_soon=lambda fn, *args: calls.append((fn, args)))), pending=False, problem="", closed=True, marks=False,
                                 goal=None, current=("set", 0), save=lambda: True, _ready=lambda: True, refresh=Mock(), refresh_line=Mock(),
                                 service=SimpleNamespace(keep=lambda _which: "", state=SimpleNamespace(snapshot=lambda: {"variationSet": "set", "shown": 0, "tool": tool})))
        review._words_done = lambda ws: canvas_results._Results._words_done(review, ws)
        with patch.object(canvas_results.canvas_save, "was_kept", return_value=False), patch.object(canvas_results.threading, "Thread",
                                                                                                    lambda target, **_more: SimpleNamespace(start=target)):
            canvas_results._Results.act(review, action)
        for fn, args in calls:
            fn(*args)
        return self.ws.drafts["fill"].get()

    def test_they_leave_the_box(self):
        """"Add two people" stood there over the place for a plant, with a bright Run edit."""
        for action in ("selected", "all"):
            with patch.object(self.bar, "keep_unsent") as kept:
                self.assertEqual(self.kept(action=action), "")
            kept.assert_called_once_with("add two people")  # the up arrow finds them
        self.assertEqual(self.example(), canvas_tools.DESCRIBE[0])

    def test_and_only_then(self):
        self.assertEqual(self.kept(action="none"), "add two people", "after a Discard a word is changed, and it is tried again")
        self.assertEqual(self.kept(box="a plant"), "a plant", "written while it ran")
        self.assertEqual(self.kept(tool="remove"), "add two people", "a removal was kept")


# What the fixture brings along is tested where it comes from.
for _name in [name for name in dir(itself.TheEditCard) if name.startswith("test_")]:
    setattr(TheEditCard, _name, None)


class ABoxIsABox(slim.SlimRig):
    """"There is nothing to find, I drew a box. It guesses." """

    BOX = (0.4, 0.3, 0.6, 0.8)

    def begin(self, words):
        self.ws.drafts["fill"].set(words)
        self.arrange(pc={"selection": None})
        self.ws.navigate("fill")
        self.live.on = True
        point_at.begin(self.ws)

    def test_what_is_added_needs_no_looking_for(self):
        self.begin("Add two people walking through the hall, 1.75 m tall")
        self.assertTrue(point_at.as_drawn(self.ws, "box", self.BOX))
        self.assertFalse(point_at.as_drawn(self.ws, "click", self.BOX[:2]))
        for words in ("make the coat blue", "a blue wool coat", "", "replace the car with a bus"):
            self.ws.drafts["fill"].set(words)
            self.assertFalse(point_at.as_drawn(self.ws, "box", self.BOX), words)
        for words in ("put the mug on black", "place the vase on white", "add a white background", "add sunglasses to the man", "put a hat on the man"):
            self.ws.drafts["fill"].set(words)
            self.assertFalse(point_at.as_drawn(self.ws, "box", self.BOX), words + ": the box is around it")
        for words in ("add a tall plant in the corner", "put a vase on the table", "Add a plant to the left"):
            self.ws.drafts["fill"].set(words)
            self.assertTrue(point_at.as_drawn(self.ws, "box", self.BOX), words)
        self.ws.drafts["fill"].set("Add a plant")
        canvas_select_bar.seen(self.ws).pointing = None  # Select by itself
        self.assertFalse(point_at.as_drawn(self.ws, "box", self.BOX))

    def test_the_older_card_too(self):
        self.begin("Add a plant")
        card = SimpleNamespace(ws=self.ws, bar=self.bar)
        with patch.object(canvas_select, "_request") as asked:
            canvas_select._submit(card, "box", "key", self.BOX)
        asked.assert_not_called()
        pick = self.picks.add.call_args.args[0]
        self.assertEqual((pick.action, pick.target), ("rect", self.BOX))

    def test_the_button_is_there_at_once(self):
        self.begin("a plant")
        state = slim.running("box", since=slim.NOW, target=self.BOX)
        self.arrange(picks=state, job=slim.JOB)
        memory = canvas_select_bar.seen(self.ws)
        memory.pointing = ("picture", None, None)
        with patch.object(canvas_select_bar.time, "monotonic", return_value=slim.NOW):
            self.assertIs(canvas_select_bar._box_looked_in(self.ws, slim.NOW), self.ws.picks.running)
            memory.pointing = None
            self.assertIsNone(canvas_select_bar._box_looked_in(self.ws, slim.NOW), "in Select itself it is mostly drawn around something")


class BeforeItLooksRough(unittest.TestCase):
    def features(self, **more):
        return {"samples": 20, "edge": 0.02, "jump": 0.03, "range": 0.12, **more}

    def test_what_lies_around(self):
        self.assertEqual(surroundings(self.features()), "plain")
        self.assertEqual(surroundings(self.features(range=0.467, jump=0.17)), "rough", "the cable on the table, before the wall")
        self.assertEqual(surroundings(self.features(range=0.30, jump=0.22)), "")
        self.assertEqual(surroundings(self.features(samples=3)), "")

    def rig(self, result, down=False):
        sampler = SelectionSampler(Mock())
        sampler.request = Mock(return_value=result)
        sampler.completed = "sel"
        bar = SimpleNamespace(service=SimpleNamespace(advice_sampler=sampler), watcher=SimpleNamespace(snapshot=lambda: {"selectionKey": "sel"}),
                              tether=SimpleNamespace(down=lambda *_keys: down, available=True))
        return SimpleNamespace(bar=bar), sampler

    def said(self, ws):
        setup = SimpleNamespace(until=lambda _part: "about 4 minutes")
        coming = canvas_start.Missing("It is on its way.")
        with (patch.object(canvas_start, "awaited", side_effect=lambda _ws, part: coming if part == "people" else None), patch.object(canvas_start, "setup_here", return_value=setup),
              patch.object(canvas_start.engine_link, "setting_up", return_value="getting")):
            return canvas_start.better_soon(ws, 0.08, set())

    def test_it_is_said_before_remove_is_pressed(self):
        """"Half the table is gone too. It should have said: this one will look bad now." """
        ws, _sampler = self.rig({"status": "ready", "features": self.features(range=0.5)})
        self.assertEqual(self.said(ws)[0], "Rough now, good in about 4 minutes")
        ws, _sampler = self.rig({"status": "ready", "features": self.features(range=0.3)})
        self.assertEqual(self.said(ws)[0], setup_words.BETTER_SOON[0].format(soon="about 4 minutes"))
        for result in ({"status": "ready", "features": self.features()}, {"status": "sampling"}):  # sky; not known yet
            self.assertIsNone(self.said(self.rig(result)[0]))
        self.assertEqual(self.said(self.rig({"status": "unavailable"})[0])[0], setup_words.BETTER_SOON[0].format(soon="about 4 minutes"))

    def test_when_the_part_has_come_it_says_so(self):
        """She waited for it, as the line said. Then the line was gone, and nothing told her that it was ready."""
        ws, _sampler = self.rig({"status": "ready", "features": self.features(range=0.5)})
        people = set(canvas_start.PARTS["people"])
        with patch.object(canvas_start, "better_soon", return_value=("Rough now", "")) as soon, patch.object(canvas_start.time, "monotonic") as clock:
            clock.return_value = 100.0
            self.assertEqual(canvas_start.soon_or_ready(ws, "sel", 0.08, set()), (("Rough now", ""), False))
            soon.return_value = None
            self.assertIsNone(canvas_start.soon_or_ready(ws, "sel", 0.08, set()), "it has not come: the setup was paused, say")
            self.assertEqual(canvas_start.soon_or_ready(ws, "sel", 0.08, people), (setup_words.READY_NOW, True))
            clock.return_value += canvas_start.READY_FOR - 1
            self.assertEqual(canvas_start.soon_or_ready(ws, "sel", 0.08, people), (setup_words.READY_NOW, True))
            clock.return_value += 2
            self.assertIsNone(canvas_start.soon_or_ready(ws, "sel", 0.08, people))
            self.assertIsNone(canvas_start.soon_or_ready(ws, "another marking", 0.08, people))

    def test_nothing_is_asked_while_the_hand_paints(self):
        ws, sampler = self.rig({"status": "sampling"}, down=True)
        sampler.completed = ""
        for _look in range(5):
            self.assertEqual(canvas_start._around(ws), "looking")
        sampler.request.assert_not_called()
        ws.bar.tether.down = lambda *_keys: False
        with patch.object(canvas_start.time, "monotonic", return_value=time.monotonic() + 5):
            canvas_start._around(ws)
        sampler.request.assert_called_once()


class TheBalloon(unittest.TestCase):
    """"A balloon in the sky has no shadow, what is it looking for?" """

    def looked_for(self, box, name="Beach walk"):
        there = first_lesson.sample()
        marked = Image.new("L", there.size)
        marked.paste(255, box)
        photo = Image.new("RGBA", there.size, (120, 160, 210, 255))
        svc = SimpleNamespace(bridge=SimpleNamespace(_snapshot=lambda _image: (photo, marked)))
        with patch.object(Service, "_on_the_sample", staticmethod(lambda image: image.name == "Beach walk")):
            return not service._casts_nothing(svc, PCImage(Mock(), name, 0))

    def test_only_the_balloon_needs_no_look(self):
        self.assertFalse(self.looked_for((344, 110, 434, 380)))
        self.assertTrue(self.looked_for((870, 470, 1390, 860)), "the woman has a shadow")
        self.assertTrue(self.looked_for((344, 110, 434, 380), "holiday.jpg"))
        self.assertTrue(self.looked_for((0, 0, 1400, 1000)), "nearly all of the picture is marked")


if __name__ == "__main__":
    unittest.main()
