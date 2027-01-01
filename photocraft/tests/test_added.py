# SPDX-License-Identifier: Apache-2.0
"""Something is added: Roodini looks whether it is in each result, and the results without it come last."""

import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(Path(__file__).parent)]

import test_auto_edit as auto  # noqa: E402
from PIL import Image, ImageChops, ImageDraw  # noqa: E402
from roodini_photocraft import added, canvas_say, wevisone  # noqa: E402
from roodini_photocraft.bridge import PCImage, PhotoCraftBridge  # noqa: E402
from roodini_photocraft.service import Service  # noqa: E402
from roodini_photocraft.wevisone import EngineBusy, WeVisOne  # noqa: E402

from roodini import workflow  # noqa: E402
from roodini.app import App  # noqa: E402
from roodini.backend import (  # noqa: E402
    H3_IMAGE_EDIT_TEMPLATE,
    QWEN21_EDIT_TEMPLATE,
    GenerationCancelled,
    GenerationResult,
    ModelSpec,
    WorkflowRejected,
)
from roodini.config import Settings  # noqa: E402
from roodini.geometry import Rect  # noqa: E402
from roodini.png import encode  # noqa: E402
from roodini.remote_models import QWEN21_LIGHTNING_ID, TURBO_ID  # noqa: E402

PLANT, WALL, FLOOR = (20, 160, 40), (200, 190, 180), (120, 110, 100)
SIZE = auto.SIZE
MARKED = (100, 80, 141, 121)          # what auto.selection() marks
GOOD = (105, 85, 135, 118)            # a plant in the marked area,
STUMP = (136, 60, 200, 121)           # one beside it, of which a piece reaches into it,
NOTHING = "the photo as it was"
AWAY = (10, 10, 50, 60)               # one somewhere else,
LITTLE = (110, 90, 122, 102)          # and a small one in the marked area
CUT_OFF = (110, 70, 170, 115)         # half of this one lies in it
OLD, NEW = (102, 82, 118, 118), (122, 84, 139, 118)   # one that was there, and another one beside it


def photo():
    picture = Image.new("RGB", SIZE, WALL)
    ImageDraw.Draw(picture).rectangle((0, 120, *SIZE), fill=FLOOR)
    return picture


def drawn(box, colour=PLANT):
    """What a model makes of the whole picture: the photo a little darker everywhere, and the thing in ``box`` (or one in
    each of several)."""
    picture = photo().point(lambda value: value - 3)
    for left, top, right, bottom in (box if box and isinstance(box[0], tuple) else [box] if box else []):
        ImageDraw.Draw(picture).rectangle((left, top, right - 1, bottom - 1), fill=colour)
    return picture


def outlines(picture, _words=""):
    """What the Select model answers: the outline of everything that is as green as the plant."""
    away = ImageChops.difference(picture, Image.new("RGB", picture.size, PLANT)).convert("L")
    green = away.point([255] * 12 + [0] * 244)
    return [green] if green.getbbox() else []


class WishTests(unittest.TestCase):
    def test_the_thing_in_the_words_of_the_wish(self):
        for prompt, question, short in (
            ("Add a large green indoor plant, 1.8 m tall, in a plain dark grey pot.", "every large green indoor plant", "plant"),
            ("Add three people walking through the hall in the distance.", "all the people", "people"),
            ("Give the dog a red scarf", "every red scarf", "red scarf"),
            ("Put cool sunglasses on the cat", "all the cool sunglasses", "cool sunglasses"),
            ("Place a glass of white wine on the table", "every glass of white wine", "glass of white wine"),
            ("Add a man holding a red umbrella here.", "every man holding a red umbrella", "man"),
            ("Add a red and white striped beach umbrella standing in the sand here.",
             "every red and white striped beach umbrella", "umbrella"),
            ("Add a sleeping grey cat on the sofa.", "every sleeping grey cat", "cat"),
            ("Add a small standing lamp", "every small standing lamp", "lamp"),
            ("Add a woman dressed in red", "every woman", "woman"),
            ("Add two dogs playing on the grass", "all the dogs", "dogs"),
            ("Add 3 birds", "all the birds", "birds"),
        ):
            with self.subTest(prompt):
                found = added.wish(prompt, 0.05)
                self.assertEqual((found.question, found.short), (question, short))

    def test_no_look_for_what_adds_nothing_or_has_no_outline(self):
        for prompt in ("Make the sofa mustard yellow.", "Replace the bicycle with a scooter.", "Add thick fog over the meadow.",
                       "Add snow", "Add warm sunlight from the left", "Add the word OPEN", 'Add a sign saying "Open"',
                       "Add a floral pattern", "Add a plate and a fork", "Add rain", "Add stars", "", "a red kettle"):
            self.assertIsNone(added.wish(prompt, 0.05), prompt)
        self.assertIsNone(added.wish("Add a cat", 1.0))   # the whole picture: no marked place

    def test_a_comma_between_words_that_describe_the_thing_does_not_end_it(self):
        for prompt, question, short in (
            ("Add a small, brown dog sitting on the grass", "every small brown dog", "dog"),
            ("Add a green, leafy plant", "every green leafy plant", "plant"),
            ("Add an old, rusty bicycle", "every old rusty bicycle", "bicycle"),
            ("Add a narrow, dark bookshelf against the wall", "every narrow dark bookshelf", "bookshelf"),
            ("Add a red, white, and blue flag", "every red white and blue flag", "flag"),
            ("Add a man in a long, black coat", "every man in a long black coat", "man"),
            # But it does after the thing, where what follows says so:
            ("Add a plant, 2 m tall", "every plant", "plant"),
            ("Add a boy with a football, about eight years old", "every boy with a football", "boy"),
            ("Add a chair, please", "every chair", "chair"),
            ("Add a plant, keep the desk as it is", "every plant", "plant"),
        ):
            with self.subTest(prompt):
                found = added.wish(prompt, 0.05)
                self.assertEqual((found.question, found.short), (question, short))

    def test_no_look_where_it_is_not_sure_which_word_names_the_thing(self):
        for prompt in ("Add a floral, blue rug", "Add a cat, black and white", "Add a dog, a cat and a mouse", "Add a tree or a bush",
                       "Add a small", "Add a cat black", "Add another one", "Add something nice", "Add a bigger one"):
            self.assertIsNone(added.wish(prompt, 0.05), prompt)

    def test_no_look_for_a_mood_or_what_cannot_be_counted(self):
        for prompt in ("Add warmth", "Add depth", "Add some drama to the sky", "Add saturation", "Add more contrast", "Add sharpness",
                       "Add more detail", "Add a vintage look", "Add a warm glow", "Add volume to her hair", "Add rust",
                       "Add steam rising from the mug", "Add a touch of green", "Add a dramatic mood", "Add red lipstick",
                       "Add serenity", "Add a smile"):
            self.assertIsNone(added.wish(prompt, 0.05), prompt)

    def test_no_look_for_somebody_who_is_there_already(self):
        for prompt in ("Put him in a suit", "Put her in a blue coat", "Put the man into a dark suit", "Place the vase on the left"):
            self.assertIsNone(added.wish(prompt, 0.05), prompt)
        self.assertEqual(added.wish("Put a hat on the man", 0.05).question, "every hat")

    def test_one_more_of_what_is_there(self):
        for prompt, question, short in (
            ("Add another car like this one", "every car", "new car"),
            ("Add a second robin next to the first", "every robin", "new robin"),
            ("Add more tomatoes", "all the tomatoes", "new tomatoes"),
            ("Add a boat like the blue one", "every boat", "new boat"),
        ):
            with self.subTest(prompt):
                found = added.wish(prompt, 0.05)
                self.assertEqual((found.question, found.short, found.again), (question, short, True))
        self.assertFalse(added.wish("Add a boat on the other side", 0.05).again)

    def test_the_line_names_the_results(self):
        plant, people = added.wish("Add a big plant here", 0.05), added.wish("Add three people", 0.05)
        self.assertEqual(added.line(plant, [3], [], False), "The big plant is missing in result 3.")
        self.assertEqual(added.line(people, [4, 5, 6], [], True), "The people are missing or mostly cut off in results 4, 5 and 6.")
        self.assertEqual(added.line(people, [3], [1, 2], False),
                         "The people are missing in result 3, and perhaps in results 1 and 2.")


class ShowsTests(unittest.TestCase):
    def seen(self, box, before=None, found=None):
        result = drawn(box)
        return added.shows(before or photo(), result, auto.selection(), outlines(result) if found is None else found)

    def test_a_thing_in_the_marked_area_that_was_not_there(self):
        self.assertTrue(self.seen(GOOD))
        self.assertFalse(self.seen(None))
        self.assertFalse(self.seen(AWAY))

    def test_a_stump_is_no_plant_and_one_that_is_cut_off_is(self):
        self.assertFalse(self.seen(STUMP))                   # a tenth of it lies in the marked area
        self.assertTrue(self.seen(CUT_OFF))                  # half of it does

    def test_what_was_in_the_photo_already_is_nothing_new(self):
        self.assertFalse(self.seen(GOOD, before=drawn(GOOD)))

    def test_a_thing_of_the_photo_that_was_drawn_again_is_nothing_new(self):
        old, before = drawn(GOOD, (60, 110, 80)), []

        def in_the_photo(box=GOOD):
            before.append(outlines(drawn(box))[0])
            return before[-1:]

        def seen(photo, before, **more):
            return added.shows(photo, drawn(GOOD), auto.selection(), outlines(drawn(GOOD)), before, **more)

        self.assertTrue(seen(old, in_the_photo))                 # all of it has another colour: that is a plant,
        self.assertFalse(seen(old, in_the_photo, again=True))    # but not another one,
        self.assertTrue(seen(old, lambda: in_the_photo(STUMP), again=True))   # unless the one of the photo stood elsewhere
        partly = drawn(GOOD)
        ImageDraw.Draw(partly).rectangle((GOOD[0], GOOD[1], GOOD[2], GOOD[1] + 14), fill=WALL)   # half of it is as it was
        self.assertFalse(seen(partly, in_the_photo))
        asked = len(before)
        self.assertTrue(seen(photo(), in_the_photo))             # a plant where there was none: no need to ask
        self.assertEqual(len(before), asked)

    def test_a_dot_is_nothing_and_an_outline_of_another_size_is_fitted(self):
        dot = Image.new("L", SIZE)
        ImageDraw.Draw(dot).rectangle((110, 90, 113, 93), fill=255)
        self.assertFalse(self.seen(GOOD, found=[dot]))
        small = outlines(drawn(GOOD))[0].resize((SIZE[0] // 2, SIZE[1] // 2))
        self.assertTrue(self.seen(GOOD, found=[small]))

    def test_only_what_the_change_leaves_open_is_doubtful(self):
        faint = tuple(value - 30 for value in WALL)
        for box, colour, open_ in ((GOOD, PLANT, False), (LITTLE, PLANT, False), (LITTLE, faint, True), (STUMP, PLANT, True),
                                   (None, PLANT, True), (CUT_OFF, PLANT, True), ((102, 82, 170, 119), PLANT, True)):
            for scale in (1, 5):   # a photo as large as the copy the changes are read on, and a larger one
                size = (SIZE[0] * scale, SIZE[1] * scale)
                pictures = [picture.resize(size, Image.Resampling.NEAREST)
                            for picture in (photo(), drawn(box, colour), auto.selection())]
                self.assertIs(added.doubt(*pictures) is not None, open_, (box, colour, scale))


class GraphTests(unittest.TestCase):
    """The engine is asked for the model's whole picture only where a job says so: GIMP never does."""

    def request(self, **more):
        spec = ModelSpec(arch="fibo2", template="fibo2_edit", unet="fibo2_dev_nvfp4.safetensors", clip1="encoder", vae="vae")
        return workflow.PlannedInpaintRequest(image_png=b"", mask_png=b"", width=512, height=512, work_width=1024,
                                              work_height=1024, prompt="Add a plant", negative="",
                                              **{"model": spec, **more})

    def graph(self, **more):
        return workflow.build_fill(self.request(**more), "i.png", "m.png", 1, workflow.Capabilities())

    def test_the_same_graph_without_the_photo_laid_back(self):
        others = [ModelSpec(arch="h3_image", template=H3_IMAGE_EDIT_TEMPLATE, unet="unet", clip1="clip", vae="vae")]
        for more in ({}, *({"model": spec} for spec in others)):
            today, whole = self.graph(**more), self.graph(**more, whole_picture=True)
            self.assertEqual(today["save"]["inputs"]["images"], ["selection_composite", 0])
            self.assertEqual(whole["save"]["inputs"]["images"], today["selection_composite"]["inputs"]["source"])
            self.assertEqual({name: node for name, node in today.items() if name not in ("save", "selection_composite")},
                             {name: node for name, node in whole.items() if name != "save"})

    def test_qwens_photo_shows_through_its_whole_picture_too(self):
        """That graph lays the photo over the picture at its very end, where the picture is see-through."""
        spec = ModelSpec(arch="qwen_image", template=QWEN21_EDIT_TEMPLATE, unet="unet", clip1="clip", vae="vae")
        today, whole = self.graph(model=spec), self.graph(model=spec, whole_picture=True)
        everywhere = whole.pop("selection_all")
        self.assertEqual((everywhere["class_type"], everywhere["inputs"]),
                         ("SolidMask", {"value": 1.0, "width": 512, "height": 512}))
        today["selection_composite"]["inputs"]["mask"] = ["selection_all", 0]
        self.assertEqual(today, whole)

    def test_a_graph_that_ends_in_another_way_stays_as_it_is(self):
        graph = {"decode": {}, "save": {"inputs": {"images": ["decode", 0]}}}
        self.assertIs(workflow.whole_picture(graph), graph)

    def test_the_app_asks_for_it_only_where_the_job_chose_it(self):
        app = App.__new__(App)
        app.settings = Settings(remote_fibo=True, auto_feather=False, fibo_boundary_match=False)
        app.io, app.log, app.server, app.paths, app.interactive = Mock(), Mock(), Mock(), Mock(), False
        app.io.image_rect.return_value, app.io.selection_rect.return_value = Rect(0, 0, 80, 64), Rect(22, 20, 16, 18)
        app.io.export_region.return_value = b"photo", bytes(80 * 64 * 4)
        app.io.export_selection_mask.return_value = b"mask", bytes([0, 255]) * (80 * 32)
        app.io.insert_results.return_value = []
        entry = SimpleNamespace(name="FIBO", id="dev", capabilities=("fill", "edit"))
        app.resolve_model = Mock(return_value=(entry, self.request().model))
        app._check_image, app._after_generation, app._debug_dump, app.runner_cls = Mock(), Mock(), Mock(), Mock()
        app.runner_cls.return_value.run.side_effect = lambda job: job(Mock(), Mock(), lambda: False)
        app.backend = Mock()
        app.backend.return_value.inpaint.return_value = GenerationResult([], 25)
        for chosen in (False, True):
            with app.choosing(**(added.Look.options if chosen else added.NOTHING.options)):
                app.generative_fill(object(), "Add a plant", "", 1, 1, 25, "dev")
            self.assertIs(app.backend.return_value.inpaint.call_args.args[0].whole_picture, chosen)


class Bridge(PhotoCraftBridge):
    """The real bridge's way from the engine's pictures to layers, without a PhotoCraft."""

    def __init__(self, profile, chosen):
        self.profile, self.chosen, self.before = profile, chosen, photo()
        self.on_transfer = None

    def _snapshot(self, image):
        return self.before.convert("RGBA"), image.widened or self.chosen

    def commit(self, image):
        pass


class Model:
    """The Select model: ``hold`` makes it answer only when it is told to stop (a number: from that question on), ``wrong``
    is an error it answers with, ``slow`` the seconds until it can be asked."""

    def __init__(self):
        self.asked, self.hold, self.wrong, self.busy, self.slow = [], False, None, False, 0.0

    def questions(self, app, cancel=lambda: False, seconds=60.0, *, idle=False):
        if idle and self.busy:
            raise EngineBusy("The engine works on something else.")
        time.sleep(self.slow)
        until = time.monotonic() + seconds

        def segment(picture, words):
            self.asked.append((words, picture.copy()))
            if self.wrong is not None:
                raise self.wrong
            while self.hold and len(self.asked) >= self.hold:
                if cancel():
                    raise GenerationCancelled("Selection cancelled.")
                if time.monotonic() > until:
                    raise TimeoutError("timed out")
                time.sleep(0.005)
            return outlines(picture)
        return None, segment


class JobTests(unittest.TestCase):
    """Automatic Edit with a model that draws what each test tells it, through the real bridge. It makes FIBO's two
    results first and Qwen's last, and shows Qwen's as the second."""

    ORDER = ("FIBO Replace", "Qwen", "FIBO Replace 2")
    LINE, CUT = "The plant is missing in result 3.", "The plant is missing or mostly cut off in result 3."

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.svc = svc = auto.service(Path(folder.name), {}, installed=(QWEN21_LIGHTNING_ID, TURBO_ID))
        svc.bridge = self.bridge = Bridge(Path(folder.name), auto.selection())
        self.model = Model()
        svc.selection = SimpleNamespace(model=self.model)
        svc.app_for = lambda _mode: svc.app
        svc.app.generative_fill = self.fill
        type(svc.app).choosing = App.choosing   # each Mock has a class of its own
        svc.app.job_options = {}
        self.boxes = {}     # what each run of a model draws: (model, seed) or model -> boxes
        self.options = []   # whether each run was asked for the model's whole picture
        self.image = PCImage(self.bridge, "hall.jpg", 0)

    def fill(self, image, prompt, negative, variations, strength, seed, model, remove=False, **_more):
        whole = bool(self.svc.app.job_options.get("whole_picture"))
        self.options.append(whole)
        _photo, chosen = self.bridge._snapshot(image)
        boxes = self.boxes[(model, seed) if (model, seed) in self.boxes else model]
        if isinstance(boxes, BaseException):
            raise boxes
        pictures = []
        for box in boxes[:variations]:
            picture = self.bridge.before if box == NOTHING else drawn(box)
            if not whole:   # the engine lays the photo back itself
                picture = Image.composite(picture, self.bridge.before, chosen.point([0] + [255] * 255))
            pictures.append(encode(*SIZE, picture.convert("RGBA").tobytes(), 4))
        image.pending = []
        return self.bridge.insert_results(image, pictures, Rect(0, 0, *SIZE), "Generative Fill", 0.0, None,
                                          mask_pixels=chosen.tobytes())

    def run_auto(self, prompt="Add a plant here.", first=GOOD, qwen=GOOD, second=GOOD, variations=1):
        def boxes(one):
            return one if isinstance(one, BaseException) else (one,) * variations

        self.boxes = {TURBO_ID: boxes(first), QWEN21_LIGHTNING_ID: boxes(qwen),
                      (TURBO_ID, 7 + auto.edit_plan.OTHER_SEED): boxes(second)}
        return self.svc._edit_auto(self.image, self.svc.app, prompt, "", None, 7, variations)

    def labels(self, layers):
        return tuple(layer.label for layer in layers)

    def test_a_result_without_the_plant_comes_last_and_a_line_says_so(self):
        layers = self.run_auto(qwen=STUMP)
        self.assertEqual(self.labels(layers), ("FIBO Replace", "FIBO Replace 2", "Qwen"))
        self.assertEqual([layer.name for layer in layers],
                         ["Generative Fill (1)", "Generative Fill (2)", "Generative Fill (3)"])
        self.assertEqual([layer.visible for layer in layers], [True, False, False])
        self.assertIs(self.image.pending, layers)
        self.assertEqual(self.svc.state.notes, [(self.CUT, "which")])
        self.assertEqual([words for words, _picture in self.model.asked], ["every plant"])   # only what was open
        self.assertEqual(self.svc.state.text, added.LOOKING)

    def test_an_unchanged_picture_needs_no_question(self):
        self.assertEqual(self.labels(self.run_auto(qwen=NOTHING)), ("FIBO Replace", "FIBO Replace 2", "Qwen"))
        self.assertEqual((self.svc.state.notes, self.model.asked), ([(self.LINE, "which")], []))

    def test_the_line_does_not_say_that_a_result_nobody_asked_about_has_it(self):
        # Its place does not depend on the answer: it stands before the one without the plant, and behind the one with it.
        self.assertEqual(self.labels(self.run_auto(qwen=STUMP, second=NOTHING)), self.ORDER)
        self.assertEqual((self.svc.state.notes, self.model.asked),
                         ([("The plant is missing in result 3, and perhaps in result 2.", "which")], []))

    def test_the_first_result_gives_way_when_it_lacks_the_plant(self):
        self.assertEqual(self.labels(self.run_auto(first=STUMP, qwen=NOTHING)), ("FIBO Replace 2", "FIBO Replace", "Qwen"))
        self.assertIn("missing or mostly cut off in results 2 and 3.", self.svc.state.notes[0][0])

    def test_results_that_all_have_it_stay_as_they_are_without_a_word_or_a_question(self):
        self.assertEqual(self.labels(self.run_auto()), self.ORDER)
        self.assertEqual((self.svc.state.notes, self.model.asked), ([], []))
        self.assertNotEqual(self.svc.state.text, added.LOOKING)

    def test_a_thing_that_is_cut_off_is_asked_about_and_keeps_its_place(self):
        self.assertEqual(self.labels(self.run_auto(qwen=CUT_OFF)), self.ORDER)
        self.assertEqual((self.svc.state.notes, len(self.model.asked)), ([], 1))

    def test_a_small_thing_that_is_plain_to_see_needs_no_question(self):
        self.assertEqual(self.labels(self.run_auto(qwen=LITTLE)), self.ORDER)
        self.assertEqual((self.svc.state.notes, self.model.asked), ([], []))

    def test_another_plant_is_not_the_one_that_was_there(self):
        # The first model draws only the old plant again, the second one a new one beside it, the third changes nothing.
        ImageDraw.Draw(self.bridge.before).rectangle((OLD[0], OLD[1], OLD[2] - 1, OLD[3] - 1), fill=(20, 160, 100))
        layers = self.run_auto("Add another plant here.", first=OLD, qwen=(OLD, NEW), second=NOTHING)
        self.assertEqual(self.labels(layers), ("Qwen", "FIBO Replace", "FIBO Replace 2"))
        self.assertEqual(self.svc.state.notes, [("The new plant is missing or mostly cut off in results 2 and 3.", "which")])
        pictures = [picture.tobytes() for _words, picture in self.model.asked]
        self.assertEqual((len(pictures), pictures.count(self.bridge.before.tobytes())), (3, 1))   # the photo once

    def test_the_last_result_is_not_asked_about(self):
        self.assertEqual(self.labels(self.run_auto(second=STUMP)), self.ORDER)
        self.assertEqual((self.svc.state.notes, self.model.asked), ([], []))

    def test_but_none_passes_another_one_without_being_asked_about(self):
        layers = self.run_auto(first=STUMP, second=(136, 62, 200, 121))
        self.assertEqual(self.labels(layers), ("Qwen", "FIBO Replace", "FIBO Replace 2"))
        self.assertIn("missing or mostly cut off in results 2 and 3.", self.svc.state.notes[0][0])
        self.assertEqual(len(self.model.asked), 2)

    def test_nobody_waits_for_an_order_among_doubtful_results_behind_a_good_one(self):
        self.assertEqual(self.labels(self.run_auto(qwen=STUMP, second=CUT_OFF)), self.ORDER)
        self.assertEqual((self.svc.state.notes, self.model.asked), ([], []))
        self.assertEqual(self.labels(self.run_auto(first=CUT_OFF, qwen=STUMP, second=CUT_OFF)), self.ORDER)
        self.assertEqual(len(self.model.asked), 1)   # but the first one is the one that is shown and kept

    def test_when_none_has_it_nothing_is_said_or_moved(self):
        # Then it may be the word that the Select model does not know.
        for lacks in ((NOTHING, NOTHING, NOTHING), (STUMP, STUMP, STUMP), (NOTHING, STUMP, NOTHING), (STUMP, NOTHING, STUMP)):
            self.setUp()
            self.assertEqual(self.labels(self.run_auto(first=lacks[0], qwen=lacks[1], second=lacks[2])), self.ORDER, lacks)
            self.assertEqual(self.svc.state.notes, [], lacks)

    def test_the_layers_are_the_same_as_without_the_look(self):
        looked = self.run_auto(first=CUT_OFF, qwen=STUMP, second=GOOD)
        whole = self.model.asked[1][1]
        self.assertEqual(whole.getpixel((180, 100)), PLANT)   # the model saw what lies outside the marked area, too
        self.assertEqual(self.options, [True] * 3)
        self.assertIsNone(self.image.look)
        self.svc.selection, self.options, self.image = None, [], PCImage(self.bridge, "hall.jpg", 0)
        plain = self.run_auto(first=CUT_OFF, qwen=STUMP, second=GOOD)
        self.assertEqual(self.options, [False] * 3)
        plain = {layer.label: (layer.rgba, layer.mask, layer.origin) for layer in plain}
        self.assertEqual({layer.label: (layer.rgba, layer.mask, layer.origin) for layer in looked}, plain)

    def test_a_wish_that_adds_nothing_is_not_looked_at(self):
        self.assertEqual(self.labels(self.run_auto("Make the sofa mustard yellow.", qwen=STUMP))[0], "Qwen")
        self.assertEqual((self.model.asked, self.options), ([], [False] * 3))

    def test_without_the_select_model_a_doubtful_result_keeps_its_place(self):
        self.model.wrong = ValueError("not installed")
        self.assertEqual(self.labels(self.run_auto(qwen=STUMP, second=LITTLE)), self.ORDER)
        self.assertEqual((self.svc.state.notes, len(self.model.asked)), ([], 1))   # and it is not asked again

    def test_nobody_waits_behind_other_peoples_work(self):
        self.model.busy = True
        for _job in range(3):
            self.assertEqual(self.labels(self.run_auto(qwen=STUMP)), self.ORDER)
        self.assertEqual((self.svc.state.notes, self.model.asked, self.svc._late_looks[0]), ([], [], 0))
        client = Mock(queue=Mock(return_value={"queue_running": [["theirs"]], "queue_pending": []}))
        helper = WeVisOne(self.bridge.profile)
        with (patch.object(helper, "_courtesy_client", return_value=(client, 5.0)),
              patch.object(wevisone, "encoder", return_value="select"), patch.object(helper, "_questions", return_value="asked")):
            with self.assertRaises(EngineBusy):
                helper.questions(None, idle=True)
            self.assertEqual(helper.questions(None), "asked")   # for a removal's shadow it is asked all the same
            client.queue.return_value = {"queue_running": [], "queue_pending": []}
            self.assertEqual(helper.questions(None, idle=True), "asked")

    def test_an_answer_that_takes_too_long_is_given_up_and_the_engine_left_alone_for_a_while(self):
        self.model.hold = True
        with patch.object(added, "SECONDS", 0.05):
            for asked in (1, 2, 2):   # the third job asks nothing
                self.assertEqual(self.labels(self.run_auto(qwen=STUMP)), self.ORDER)
                self.assertEqual((self.svc.state.notes, len(self.model.asked)), ([], asked))
        self.model.hold = False
        late, when = self.svc._late_looks
        self.svc._late_looks = (late, when - added.SLOW_REST - 1)
        self.assertEqual(self.labels(self.run_auto(qwen=STUMP))[-1], "Qwen")
        self.assertEqual(self.svc._late_looks[0], 0)

    def test_the_time_for_the_questions_begins_with_the_last_result(self):
        self.model.slow = 0.2   # the engine is long in saying that it can be asked: that time counts
        with patch.object(added, "SECONDS", 0.1):
            self.assertEqual(self.labels(self.run_auto(qwen=STUMP)), self.ORDER)
        self.assertEqual((self.svc.state.notes, self.model.asked, self.svc._late_looks[0]), ([], [], 1))

    def test_an_engine_that_answered_is_not_left_alone(self):
        self.model.hold = 2   # it answers the first question of a job, and is too late with the second
        with patch.object(added, "SECONDS", 0.3):
            layers = self.run_auto(first=STUMP, qwen=CUT_OFF)
        self.assertEqual(self.labels(layers), ("Qwen", "FIBO Replace 2", "FIBO Replace"))
        self.assertEqual(self.svc.state.notes, [(self.CUT, "which")])   # there is much to see in the one without an answer
        self.assertEqual((len(self.model.asked), self.svc._late_looks[0]), (2, 0))

    def test_cancel_and_use_this_one_end_the_question_at_once(self):
        for flag in ("cancel_requested", "use_finished"):
            with self.subTest(flag):
                self.setUp()
                self.model.hold = True
                timer = threading.Timer(0.1, setattr, (self.svc.state, flag, True))
                timer.start()
                began = time.monotonic()
                self.assertEqual(self.labels(self.run_auto(qwen=STUMP)), self.ORDER)
                self.assertLess(time.monotonic() - began, 3.0)
                timer.join()

    def test_a_model_that_fails_and_the_looks_of_the_others(self):
        self.assertEqual(self.labels(self.run_auto(qwen=WorkflowRejected("no"), second=NOTHING)),
                         ("FIBO Replace", "FIBO Replace 2", "FIBO Replace 2"))   # one more of FIBO's in Qwen's place
        self.assertIn((self.LINE, "which"), self.svc.state.notes)

    def test_the_artists_own_order_holds_among_the_results_that_have_it(self):
        with patch.object(Service, "_kept_first", lambda _self, kept, _kind: list(reversed(kept))):
            self.assertEqual(self.labels(self.run_auto(qwen=NOTHING)), ("FIBO Replace 2", "FIBO Replace", "Qwen"))

    def test_more_results_are_numbered_after_the_earlier_ones(self):
        self.svc.layers = [object()] * 3
        self.run_auto(qwen=NOTHING)
        self.assertIn("missing in result 6.", self.svc.state.notes[0][0])

    def test_after_more_the_line_goes_on_naming_the_earlier_ones(self):
        first = self.run_auto(qwen=NOTHING)
        for prompt, second, line in (("Add a plant here.", NOTHING, "The plant is missing in results 3 and 6."),
                                     ("Add a plant here.", GOOD, "The plant is missing in result 3."),
                                     ("Add a big plant here.", NOTHING, "The big plant is missing in result 6.")):
            self.svc.layers, self.image = first, PCImage(self.bridge, "hall.jpg", 0)
            self.svc.state.notes.clear()
            self.run_auto(prompt, qwen=second)
            self.assertEqual(self.svc.state.notes, [(line, "which")])

    def test_a_large_photo_is_read_smaller_and_in_its_place(self):
        visible = photo().resize((SIZE[0] * 10, SIZE[1] * 10), Image.Resampling.NEAREST)
        part = drawn(GOOD).resize(visible.size, Image.Resampling.NEAREST).crop((333, 217, 1777, 1611))
        onto = photo().resize((1536, 1280), Image.Resampling.BOX)
        added._lay(part, onto, Rect(333, 217, part.width, part.height), 1536 / visible.width, 1280 / visible.height)
        left, top, right, bottom = outlines(onto)[0].getbbox()
        for found, there in zip((left, top, right, bottom), GOOD, strict=True):
            self.assertAlmostEqual(found, there * 6.4, delta=1.5)

    def by_hand(self, boxes, prompt="Add a plant here.", template="fibo2_edit"):
        self.boxes = {TURBO_ID: boxes}
        self.svc.app.installed_models = lambda _mode: [SimpleNamespace(id=TURBO_ID, name="FIBO", template=template)]
        self.svc.app.option = lambda name: {"auto_feather": False}.get(name)
        return self.svc._edit_by_hand(self.image, self.svc.app, {"prompt": prompt}, 7, len(boxes), TURBO_ID)

    def test_a_model_chosen_by_hand_with_several_results(self):
        layers = self.by_hand((NOTHING, GOOD, (106, 86, 134, 116)))
        self.assertEqual([layer.name for layer in layers],
                         ["Generative Fill (1)", "Generative Fill (2)", "Generative Fill (3)"])
        self.assertEqual([layer.visible for layer in layers], [True, False, False])
        self.assertEqual([id(layer) for layer in self.image.pending], [id(layer) for layer in layers])
        self.assertEqual([bool(outlines(Image.frombytes("RGBA", SIZE, layer.rgba).convert("RGB"))) for layer in layers],
                         [True, True, False])
        self.assertEqual(self.svc.state.notes, [(self.LINE, "which")])

    def test_one_result_or_a_model_of_another_kind_needs_no_look(self):
        self.by_hand((GOOD,))
        self.by_hand((NOTHING, GOOD), template="sdxl_inpaint")
        self.assertEqual((self.model.asked, self.options), ([], [False] * 2))

    def test_the_line_is_a_quiet_one_on_the_results_card(self):
        self.run_auto(qwen=NOTHING)
        self.assertEqual(canvas_say.ordered(self.svc.state.notes)[0][1], "which")


if __name__ == "__main__":
    unittest.main()
