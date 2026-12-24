# SPDX-License-Identifier: Apache-2.0
"""Found while working with 0.54.0 on real engines (2026-12-24). The real Service and PhotoCraftBridge run against
round 1's in-memory PhotoCraft, which here also has History Options and, like PhotoCraft, keeps the chosen layer in the
History state the picture is in: choosing one is no step, and an Undo brings back the choice of the state before."""

import itertools
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT.parent / "gimp-roodini")]

import test_auto_edit as auto  # noqa: E402
import test_r1_results as results  # noqa: E402
import test_r2_survive as survive  # noqa: E402
from PIL import Image, ImageChops, ImageDraw  # noqa: E402
from roodini_photocraft import edit_check, edit_plan, outpaint, removal_plan, removal_variations  # noqa: E402
from roodini_photocraft import service as service_module  # noqa: E402
from roodini_photocraft.bridge import PCImage, PCLayer  # noqa: E402
from roodini_photocraft.service import JobState, WebRunner  # noqa: E402

from roodini.geometry import Rect  # noqa: E402
from roodini.remote_models import LAMA_ID, QWEN21_LIGHTNING_ID, TURBO_ID  # noqa: E402

EDIT, REMOVAL, pixel, folder = results.EDIT, results.REMOVAL, results.pixel, results.folder
OPTION = "makeLayerVisibilityChangesUndoable"


class PhotoCraft(results.Editor):
    """The round 1 editor with History Options and the chosen layer in the History state."""

    undoable = True

    def _amend(self, doc):
        """No step: the History state the picture is in changes."""
        if doc["states"]:
            _layers, _active, width, height, views = doc["states"][-1]
            doc["states"][-1] = (results.copy.deepcopy(doc["layers"]), doc["active"], width, height, views)

    def run(self, command, **p):
        doc = self.docs[self.active]
        if command == "history.options":
            self.log.append((command, p))
            self.undoable = p.get(OPTION, self.undoable)
            return {OPTION: self.undoable}
        if command == "layer.setProps" and not self.undoable and set(p) == {"layer", "visible"}:
            self.log.append((command, p))
            self.row(p["layer"], doc)["visible"] = p["visible"]
            self._amend(doc)
            doc["revision"] += 1
            return {}
        reply = super().run(command, **p)
        if command == "layer.select":
            self._amend(doc)
        return reply


class Rig(survive.Rig):
    def setUp(self):
        super().setUp()
        patcher = patch.object(results, "Editor", PhotoCraft)
        patcher.start()
        self.addCleanup(patcher.stop)

    def names(self, pc, chosen=False):
        rows = [row for row, _, _ in pc.rows(pc.artist["layers"])]
        return next(row["name"] for row in rows if row["id"] == pc.artist["active"]) if chosen else [r["name"] for r in rows]

    def layered(self):
        """A photo with a retouch layer the artist works on, under a title."""
        svc, pc = self.service([pixel(3, "Title"), pixel(2, "Retouch"), pixel(1, "Background")], active=2)
        return svc, pc


class UndoStepsTests(Rig):
    """Looking through the results costs none of the artist's own Undo steps, however often."""

    def full(self, cap=12):
        svc, pc = self.service()
        pc.cap = cap
        while len(pc.artist["history"]) < cap:
            pc._step(pc.artist, "Brush Tool")
        return svc, pc

    def test_every_tools_card(self):
        for kind, params in (("fill", dict(REMOVAL)), ("fill", dict(EDIT, variations=3)),
                             ("generate", dict(results.GENERATE, variations=3)),
                             ("expand", {"prompt": "", "model": "active", "left": 8, "variations": 3, "seed": 7})):
            with self.subTest(kind=kind, remove="remove" in params):
                svc, pc = self.full()
                self.job(svc, kind, params)
                before = list(pc.artist["history"])
                self.assertGreater(before.count("Brush Tool"), 8)
                for index in (1, 2, 0, 1, 2, 0, 2):
                    svc.show_variation(index)
                    self.assertEqual([pc.row(layer.id)["visible"] for layer in svc.layers], [i == index for i in range(3)])
                self.assertEqual((pc.artist["history"], pc.undoable), (before, True))
                pc.undo()   # one Undo takes the results out, and does not first show none of them
                self.assertEqual(self.names(pc), ["Logos", "Logo", "Background"])

    def test_the_result_on_screen_is_kept_as_one_step(self):
        svc, pc = self.full()
        self.job(svc, "fill", REMOVAL)
        own = pc.artist["history"].count("Brush Tool")
        for index in (1, 2, 1):
            svc.show_variation(index)
        chosen = svc.layers[1]
        self.assertEqual(svc.keep("selected"), "")
        self.assertEqual((pc.artist["history"].count("Brush Tool"), pc.artist["history"][-1]), (own, "Duplicate Layer"))
        self.assert_on_top(pc, chosen.id, "Object Removal")

    def test_an_artist_who_does_not_count_eyes_keeps_that_choice(self):
        svc, pc = self.full()
        pc.undoable = False
        self.job(svc, "fill", REMOVAL)
        before = list(pc.artist["history"])
        svc.show_variation(1)
        self.assertEqual((pc.artist["history"], pc.undoable), (before, False))
        self.assertTrue(svc._unchanged_since_job())


class OtherPictureTests(Rig):
    """The artist went on working in another picture: it is the one in front when Roodini is done in the first. Results
    that are finished while they are there wait for them (test_r2_keepwork.ElsewhereTests)."""

    def switched(self, kind="fill", params=REMOVAL):
        """The results are in the first picture, and the artist has gone to the other one: the card works from there."""
        svc, pc = self.service()
        other = self.picture(pc, "Lake.pcraft")
        self.job(svc, kind, params)
        pc.active = 1
        return svc, pc, other

    def test_who_leaves_in_the_last_moment_is_not_called_back(self):
        for kind, params in (("fill", REMOVAL), ("fill", EDIT), ("generate", results.GENERATE)):
            with self.subTest(kind=kind):
                svc, pc = self.service()
                other = self.picture(pc, "Lake.pcraft")
                svc._wait_while_drawing = lambda _n, pc=pc: setattr(pc, "active", 1)
                self.job(svc, kind, params)
                self.assertIs(pc.docs[pc.active], other)
                self.assertEqual(len(svc.layers), params["variations"])
                self.assertEqual(self.names(pc)[1:3], [f"{svc.layers[0].name}", f"{svc.layers[1].name}"])

    def test_after_keep_and_discard_on_the_card(self):
        for which in ("selected", "all", "none"):
            with self.subTest(which=which):
                svc, pc, other = self.switched()
                svc.keep(which)
                self.assertIs(pc.docs[pc.active], other)
                self.assertEqual(svc.layers, [])

    def test_the_jobs_own_picture_stays_when_it_was_in_front(self):
        svc, pc = self.service()
        self.picture(pc, "Lake.pcraft")
        self.job(svc, "fill", REMOVAL)
        svc.keep("selected")
        self.assertEqual(pc.active, 0)

    def test_no_third_picture_shows_when_the_copies_it_read_are_closed(self):
        # PhotoCraft puts the last tab in front when the one in front is closed: with three pictures open another one
        # flashed at the start of every job (10 to 20 ms, live 2026-12-24).
        _svc, pc = self.service()
        self.picture(pc, "Lake.pcraft")
        bridge, image, fronts, run = _svc.bridge, _svc.bridge.active_image(), [], pc.run

        def duplicate(command, **params):
            if command == "image.duplicate":
                pc._new_doc(params["name"], results.SIZE, [pixel(next(pc.ids), "Layer 0")])
                return {}
            reply = run(command, **params)
            fronts.append(pc.docs[pc.active]["name"])
            return reply

        with patch.object(pc, "run", side_effect=duplicate), \
                patch.object(pc, "_inspect", side_effect=lambda doc: dict(PhotoCraft._inspect(pc, doc), hasSelection=True)), \
                patch.object(bridge, "_save_selection", return_value="mask.png"), \
                patch.object(bridge, "_read", return_value=Image.new("L", results.SIZE, 255)):
            self.assertTrue(bridge.capture_selection(image))
        self.assertNotIn("Lake.pcraft", fronts)
        self.assertEqual([doc["name"] for doc in pc.docs], ["photo.pcraft", "Lake.pcraft"])

    def test_a_picture_closed_meanwhile_is_left(self):
        svc, pc, other = self.switched()
        front = svc.bridge.behind(svc.image)
        self.assertEqual(front["name"], "Lake.pcraft")
        pc.active = 0
        pc.close(other)
        svc.bridge.put_back(front)
        self.assertEqual(pc.active, 0)


class ChosenLayerTests(Rig):
    """After an Undo the artist's own layer is the chosen one, so that the next stroke goes where they work."""

    def test_while_the_results_wait(self):
        svc, pc = self.layered()
        self.job(svc, "fill", REMOVAL)
        self.look(svc, pc)
        pc.undo()
        self.assertEqual(self.names(pc, True), "Title")   # PhotoCraft's Undo: the layer the results went above
        self.look(svc, pc)
        self.assertEqual((svc.layers, self.names(pc, True)), ([], "Retouch"))
        self.assertTrue(pc.artist["redo"])   # choosing a layer takes no Redo away
        pc.redo()
        self.look(svc, pc)
        self.assertEqual(len(svc.layers), 3)

    def test_after_keep(self):
        for which in ("selected", "all"):
            with self.subTest(which=which):
                svc, pc = self.layered()
                self.job(svc, "fill", REMOVAL)
                svc.keep(which)
                self.look(svc, pc)
                self.assertEqual(self.names(pc, True), "Retouch")
                pc.undo()
                self.assertEqual(self.names(pc, True), "Title")
                self.look(svc, pc, 1)
                self.assertEqual((self.names(pc, True), self.names(pc)), ("Retouch", ["Title", "Retouch", "Background"]))
                pc.run("layer.select", layer=3)   # from then on the choice is the artist's again
                self.look(svc, pc, 3)
                self.assertEqual(self.names(pc, True), "Title")

    def test_a_kept_result_deleted_by_hand_changes_no_choice(self):
        svc, pc = self.layered()
        self.job(svc, "fill", REMOVAL)
        kept = svc.layers[0]
        svc.keep("selected")
        pc.run("layer.select", layer=3)
        pc.run("layer.delete", layer=kept.id)
        self.look(svc, pc, 3)
        self.assertEqual(self.names(pc, True), "Title")


class KeptExpandTests(Rig):
    PARAMS = {"prompt": "", "model": "active", "left": 8, "variations": 2, "seed": 7}

    def test_one_layer_without_a_folder_or_a_number(self):
        for cap in (None, 9):   # also where the History is full
            with self.subTest(cap=cap):
                svc, pc = self.service()
                pc.cap = cap
                for _ in range(20 if cap else 1):
                    pc._step(pc.artist, "Brush Tool")
                self.job(svc, "expand", self.PARAMS)
                self.assertEqual(self.names(pc)[:3], ["Generative Expand", "Generative Expand (1)", "Generative Expand (2)"])
                svc.show_variation(1)
                kept = svc.layers[1]
                svc.keep("selected")
                self.assertEqual(self.names(pc), ["Generative Expand", "Logos", "Logo", "Background"])
                self.assertEqual(pc.artist["layers"][0]["id"], kept.id)
                self.assertEqual(pc.artist["history"][-2:], ["Brush Tool", "Roodini result"])   # one step
                self.assertEqual(pc.artist["width"], results.SIZE[0] + 8)
                pc.undo()   # and one Undo: the old canvas
                self.assertEqual((pc.artist["width"], self.names(pc)), (results.SIZE[0], ["Logos", "Logo", "Background"]))


class ByHandTests(unittest.TestCase):
    """An Edit with a model picked by hand."""

    def test_fibo_replaces_when_another_object_is_asked_for(self):
        blob = Image.new("L", auto.SIZE)
        ImageDraw.Draw(blob).ellipse((80, 60, 160, 140), fill=255)
        replace_ = {"fibo_edit_mode": "replace"}
        for prompt in ("a red kettle", "A glass jar of cookies", "two candles on a plate", "an orange", "some tulips",
                       "a green t-shirt", "replace the toaster with a red kettle", "Turn the toaster into a potted cactus.",
                       "change the toaster to a kettle"):
            for model in edit_plan.FAMILIES["fibo"]:
                self.assertEqual(edit_plan.by_hand(model, prompt, 0.05, blob), replace_, prompt)
        for prompt in ("make the t-shirt green", "paint the bowl dark red", "a darker tone", "a marble texture", "red",
                       "add glasses to his face", 'a sign with the word "OPEN"', "change the word FALL to BALL",
                       "replace the lettering with OPEN", "make it brighter", ""):
            self.assertEqual(edit_plan.by_hand(TURBO_ID, prompt, 0.05, blob), {}, prompt)
        self.assertEqual(edit_plan.by_hand(TURBO_ID, "Add a potted cactus here.", 0.05, auto.selection()), replace_)
        self.assertEqual(edit_plan.by_hand(TURBO_ID, "the suitcase from image 2", 0.05, blob, (b"png",)), replace_)
        self.assertEqual(edit_plan.by_hand(TURBO_ID, "the colour of image 2", 0.05, blob, (b"png",)), {})
        self.assertEqual(edit_plan.by_hand(TURBO_ID, "a red kettle", 1.0, None), {})   # the whole picture
        self.assertEqual(edit_plan.by_hand(QWEN21_LIGHTNING_ID, "a red kettle", 0.05, blob), {})

    def edit(self, model, prompt, made, picture=None, installed=(TURBO_ID, QWEN21_LIGHTNING_ID)):
        """One edit by hand; ``made``: the picture the model gives back. The settings it ran with, and the notes."""
        svc = auto.service(None, {})
        picture = picture or shirt()
        image, seen = PCImage(svc.bridge, "picture.png", 0), []

        class App:
            settings, log = svc.app.settings, Mock()
            installed_models = staticmethod(lambda _mode: [SimpleNamespace(id=i, name="FIBO 2.0 NVFP4") for i in installed])

            def choosing(self, **options):
                seen.append(options)
                return service_module.contextlib.nullcontext()

            def generative_fill(self, target, *_args, **_options):
                target._snapshot = (1, picture.convert("RGBA"), auto.selection((40, 30, 200, 170)))
                return [PCLayer(None, "Generative Fill", Rect(0, 0, *auto.SIZE), made.convert("RGBA").tobytes(), None, True,
                                "pixels", 0, 0.0, bytes([255]) * (auto.SIZE[0] * auto.SIZE[1]))]

        svc._edit_by_hand(image, App(), {"prompt": prompt}, 7, 1, model)
        return seen, svc.state.notes

    def test_the_service_runs_it_so(self):
        green = Image.new("RGB", auto.SIZE, "green")
        self.assertEqual(self.edit(TURBO_ID, "a red kettle", green), ([{"fibo_edit_mode": "replace"}], []))
        self.assertEqual(self.edit(TURBO_ID, "make the t-shirt green", green), ([{}], []))
        self.assertEqual(self.edit(QWEN21_LIGHTNING_ID, "a red kettle", green), ([{}], []))

    def test_an_edit_that_changed_nothing_says_so(self):
        note = ("FIBO Turbo changed almost nothing here. Try Automatic or another model.", "warn")
        self.assertEqual(self.edit(TURBO_ID, "make the t-shirt green", redrawn(shirt()))[1], [note])
        self.assertEqual(self.edit(TURBO_ID, "make the t-shirt green", Image.new("RGB", auto.SIZE, "green"))[1], [])
        # A computer without Automatic for Edit is not told to try it.
        alone = self.edit(TURBO_ID, "make the t-shirt green", redrawn(shirt()), installed=(TURBO_ID,))[1]
        self.assertEqual(alone[0][0], "FIBO Turbo changed almost nothing here. Try other words or another model.")

    def test_the_soft_edge_lies_outside_the_object(self):
        # A red rim round the green shirt, with every model picked by hand (live, 2026-12-24): Auto-feather fades an edit
        # in over the outer tenth of the selection, which was the object's own edge. A box is the place the artist gave for
        # something: grown, the edit only covered more of the picture round it.
        thing = Image.new("L", auto.SIZE)
        ImageDraw.Draw(thing).ellipse((60, 40, 180, 150), fill=255)
        box = auto.selection((60, 40, 180, 150))
        for chosen, template, feather, grows in ((thing, "fibo2_edit", True, True), (thing, "fibo2_edit", False, False),
                                                 (thing, "sd15", True, False), (box, "fibo2_edit", True, False)):
            svc = auto.service(None, {})
            svc.bridge.chosen = chosen
            image, saved = PCImage(svc.bridge, "picture.png", 0), {"auto_feather": feather, "auto_feather_percent": 10.0}
            app = SimpleNamespace(settings=svc.app.settings, log=Mock(), option=saved.get, generative_fill=Mock(return_value=[]),
                                  installed_models=lambda _mode, template=template: [SimpleNamespace(
                                      id=QWEN21_LIGHTNING_ID, name="Qwen", template=template)])
            svc._edit_by_hand(image, app, {"prompt": "make it green"}, 7, 1, QWEN21_LIGHTNING_ID)
            with self.subTest(template=template, feather=feather, box=chosen is box):
                self.assertEqual(image.widened is not None, grows)
                if grows:
                    self.assertIsNone(ImageChops.subtract(chosen, image.widened).getbbox())
                    self.assertGreater(image.widened.histogram()[255], chosen.histogram()[255])

    def test_what_counts_as_unchanged(self):
        chosen, picture = auto.selection((40, 30, 200, 170)), shirt()

        def layer(made):
            return PCLayer(None, "", Rect(0, 0, *made.size), made.convert("RGBA").tobytes(), mask_kind="pixels",
                           mask=bytes([255]) * (made.width * made.height))

        self.assertTrue(edit_check.unchanged(picture, chosen, [layer(redrawn(picture)), layer(picture)]))
        small = redrawn(picture)
        ImageDraw.Draw(small).rectangle((100, 60, 112, 68), fill="green")   # a badge: half a percent of the shirt
        self.assertFalse(edit_check.unchanged(picture, chosen, [layer(small)]))
        self.assertFalse(edit_check.unchanged(picture, chosen, [layer(picture), layer(small)]))
        warmer = picture.point(lambda value: min(255, value + 9))   # a slight tint everywhere
        self.assertFalse(edit_check.unchanged(picture, chosen, [layer(warmer)]))
        self.assertFalse(edit_check.unchanged(picture, chosen, []))
        self.assertFalse(edit_check.unchanged(picture, Image.new("L", auto.SIZE), [layer(picture)]))
        size = (3000, 2000)   # a large picture is compared at a smaller size
        large = picture.resize(size)
        whole = Image.new("L", size, 255)
        self.assertTrue(edit_check.unchanged(large, whole, [layer(large)]))
        ImageDraw.Draw(changed := large.copy()).rectangle((1000, 900, 1200, 1100), fill="green")
        self.assertFalse(edit_check.unchanged(large, whole, [layer(changed)]))


def shirt():
    """A red shirt with folds and a dark print."""
    picture = Image.linear_gradient("L").resize(auto.SIZE).point(lambda value: 120 + value // 4)
    picture = Image.merge("RGB", (picture, Image.new("L", auto.SIZE, 20), Image.new("L", auto.SIZE, 30)))
    ImageDraw.Draw(picture).rectangle((90, 80, 150, 100), fill=(60, 10, 20))
    return picture


def redrawn(picture):
    """The same picture as a model gives it back: other grain, a few levels either way."""
    grain = Image.effect_noise(picture.size, 9)
    return Image.merge("RGB", [ImageChops.add(band, grain, 1, -128) for band in picture.split()])


class LettersTests(unittest.TestCase):
    def test_a_word_found_in_the_ink_gets_the_whole_line_without_saying_word(self):
        # change "BAKERY" to "FLOWERS": three results of cut-up letters, as the models saw only the old ones' shapes.
        line = auto.selection((64, 80, 180, 120))
        for found, fits in ((True, True), (False, False)):   # not found in the ink: it may be an object's name
            svc = auto.service(None, {QWEN21_LIGHTNING_ID: "red", TURBO_ID: "blue"})
            image = PCImage(svc.bridge, "picture.png", 0)
            local = PCLayer(None, "Generative Fill", Rect(100, 80, 41, 41), Image.new("RGBA", (41, 41)).tobytes(),
                            visible=False, mask_kind="pixels", mask=bytes(41 * 41), label="Local text") if found else None
            with patch("roodini_photocraft.word_line.space_for_letters",
                       side_effect=lambda _picture, _chosen, prompt: line if " word " in prompt else None), \
                    patch("roodini_photocraft.local_text.make_layer", return_value=local):
                svc._edit_auto(image, svc.app, 'change "CAMP" to "PARK"', "", None, 7, 1)
            self.assertEqual(image.widened.getpixel((72, 95)) > 128, fits)
            self.assertEqual("between the selected letters" in " ".join(svc.state.notices), fits)


class WordsTests(unittest.TestCase):
    """The progress card says what is so."""

    def runner(self, stage=(0, 1)):
        state = JobState(state="running", stage=stage)
        with patch("roodini_photocraft.outcome.computer_name", return_value="Studio"):
            return WebRunner(SimpleNamespace(job_state=state), "Object Removal", "MiniMax H3 Image"), state

    def test_a_model_that_loads_after_the_guide_was_drawn_is_not_finishing(self):
        runner, state = self.runner()
        seen = []

        def job(*lines):
            def run(progress, _preview, _cancel):
                for line in lines:
                    progress(0.5, line)
                    seen.append(state.text)
            return run

        runner.run(job("Running node 3", "Generating: step 1/4"))   # the guide
        runner.run(job("Running node 3", "Generating: step 1/8", "Running node 9"))
        self.assertEqual(seen, ["Loading the model…", "Drawing the result…",
                                "Loading the model…", "Drawing the result…", "Finishing…"])

    def test_nothing_is_added_before_it_is_in_the_picture(self):
        runner, state = self.runner((0, 3))
        state.text = "Result 1 of 3: receiving the result…"
        runner.done("Added layer: Object Removal")
        self.assertEqual((state.text, state.told), ("Result 1 of 3: receiving the result…", "Added layer: Object Removal"))

    def test_the_edit_made_without_ai_is_counted_too(self):
        svc = auto.service(None, {QWEN21_LIGHTNING_ID: "red", TURBO_ID: "blue"})
        image, stages, fill = PCImage(svc.bridge, "picture.png", 0), [], svc.app.generative_fill
        svc.app.generative_fill = lambda *a, **k: stages.append(svc.state.stage) or fill(*a, **k)
        with patch("roodini_photocraft.recolor.make_layer", return_value=Mock(label="Local color")):
            layers = svc._edit_auto(image, svc.app, "Make the shirt green.", "", None, 7, 1)
        self.assertEqual((len(layers), stages), (4, [(1, 4), (2, 4), (3, 4)]))


class MoreOfTheSameTests(unittest.TestCase):
    """+ More with a method that has no chance in it (LaMa): the next view, not the same picture again."""

    def test_the_views_go_on(self):
        picture = Image.new("RGB", (8, 6))
        picture.putpixel((0, 0), (255, 0, 0))
        request = SimpleNamespace(count=1)
        seen = []

        def view_of(_request, view):
            seen.append(view)
            return view

        def run(count, first):
            seen.clear()
            with patch.object(removal_variations, "_request_view", side_effect=view_of), \
                    patch.object(removal_variations, "transform_png", side_effect=lambda data, view: (data, view)), \
                    patch.object(removal_variations, "replace", side_effect=lambda made, images: images):
                removal_variations.render_views(request, count, lambda view, *_: SimpleNamespace(images=[b"x"]),
                                                Mock(), Mock(), lambda: False, first)
            return [removal_variations.VIEWS.index(view) for view in seen]

        self.assertEqual((run(1, 0), run(3, 0), run(1, 1), run(2, 2), run(1, 5)), ([0], [0, 1, 2], [1], [2, 3], [0]))

    def test_the_job_says_how_many_it_has(self):
        svc = service_module.Service.__new__(service_module.Service)
        svc.layers = [SimpleNamespace(label=label) for label in ("LaMa", "RORem", "LaMa")]
        seen, image = [], SimpleNamespace(pending_group="")

        class App:
            def choosing(self, **options):
                seen.append(options)
                return service_module.contextlib.nullcontext()

            def generative_fill(self, *_args, **_options):
                return [SimpleNamespace(name="", label="")]

        svc._remove_with(image, App(), LAMA_ID, 7, 1)
        svc.layers = []
        svc._remove_with(image, App(), LAMA_ID, 7, 1)
        self.assertEqual(seen, [{"views_seen": 2}, removal_plan.SETTINGS, {}, removal_plan.SETTINGS])


class SeamTests(unittest.TestCase):
    def test_a_part_is_redrawn_over_a_draft_without_a_step(self):
        # The wall of a wide Expand: the first part came out 6 levels darker than the draft, and its end lies in the
        # second part's own area. What the second is redrawn from had that step in it, and the result a line there.
        size, crop = (120, 600), (0, 150, 120, 450)
        draft = Image.new("RGBA", size, (200, 198, 196, 255))
        first, second = Image.new("L", size), Image.new("L", size)
        first.paste(255, (0, 0, 120, 300))
        second.paste(255, (0, 300, 120, 600))
        second.paste(90, (0, 260, 120, 300))   # fades in over the end of the first
        canvas = draft.copy()
        canvas.paste((194, 192, 190, 255), (0, 0, 120, 300))
        under = outpaint.ground(canvas, draft, second, [(first, None)], crop)
        for band, own in enumerate((200, 198, 196)):
            tones = [under.getpixel((60, y))[band] for y in range(260, 600)]
            self.assertAlmostEqual(tones[40], own - 6, delta=1)                              # at the join: the first part's
            self.assertLessEqual(max(abs(a - b) for a, b in itertools.pairwise(tones)), 1)   # no step...
            self.assertEqual(tones[-1], own)                                                 # ...and its own further on
        self.assertEqual(under.crop((0, 0, 120, 260)).tobytes(), canvas.crop((0, 0, 120, 260)).tobytes())
        # An object the first part drew 100 levels darker does not darken the wall below it like that.
        canvas.paste((100, 98, 96, 255), (0, 0, 120, 300))
        darkened = outpaint.ground(canvas, draft, second, [(first, None)], crop).crop((0, 300, 120, 600))
        self.assertGreaterEqual(darkened.getextrema()[0][0], 200 - outpaint.TONE - 1)
        # Nothing finished yet, or nothing of it in this crop: the draft as it is.
        self.assertEqual(outpaint.ground(draft, draft, first, [], crop).tobytes(), draft.tobytes())
        apart = Image.new("L", size)
        apart.paste(255, (0, 0, 120, 40))
        self.assertEqual(outpaint.ground(canvas, draft, second, [(apart, None)], crop).getpixel((5, 400)), (200, 198, 196, 255))


if __name__ == "__main__":
    unittest.main()
