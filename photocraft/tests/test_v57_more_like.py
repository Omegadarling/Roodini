# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57: + More after Generate, and relatives of one result ("More like 2"); the pictures of the reference list and how to name them;
the size in print. No engine, no network, no PhotoCraft: the stand-ins of test_r2_change and the Canvas tests."""

import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_first_edit_revision as rig  # noqa: E402
import test_r2_change as change  # noqa: E402
from PIL import Image  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_dropdown,
    canvas_recents,
    canvas_say,
    canvas_submit,
    changed_place,
    generate,
    howto,
    keep_order,
    relatives,
)
from roodini_photocraft import service as service_module  # noqa: E402
from roodini_photocraft.bridge import PCLayer, PhotoCraftBridge  # noqa: E402
from roodini_photocraft.canvas_work import CanvasRequest  # noqa: E402
from roodini_photocraft.references import SMALL, decode_reference  # noqa: E402

from roodini import workflow  # noqa: E402
from roodini.backend import (  # noqa: E402
    FLUX3_KLEIN_EDIT_TEMPLATE,
    QWEN21_EDIT_TEMPLATE,
    GenerationCancelled,
    ModelSpec,
    Sampling,
    Txt2ImgRequest,
)
from roodini.geometry import Rect  # noqa: E402
from roodini.remote_models import FLUX3_KLEIN_ID, QWEN21_LIGHTNING_ID  # noqa: E402

try:
    import tkinter as tk
except ImportError:  # pragma: no cover
    tk = None

FOX = "a fox as a postman, watercolor"


def row(model, template, references=0, **more):
    return dict(dict(id=model, name=model, template=template, generateReferenceLimit=references, capabilities=["txt2img"],
                     installed=True, runnable=True, visible=True, visibleModes=None), **more)


KLEIN = row(FLUX3_KLEIN_ID, FLUX3_KLEIN_EDIT_TEMPLATE, 4)
QWEN = row(QWEN21_LIGHTNING_ID, QWEN21_EDIT_TEMPLATE, 15)
DREAM = row("dreamshaper-8-inpainting", "sd15_inpaint")
SDXL = row("sdxl-base", "sdxl_fooocus")


class TheModel(unittest.TestCase):
    """Which model makes relatives, and what it is told."""

    def test_the_one_that_does_it_best_of_those_that_are_there(self):
        self.assertEqual(relatives.model_for([QWEN, KLEIN]), FLUX3_KLEIN_ID)
        self.assertEqual(relatives.model_for([QWEN, KLEIN], QWEN21_LIGHTNING_ID), FLUX3_KLEIN_ID)
        self.assertEqual(relatives.model_for([DREAM, QWEN]), QWEN21_LIGHTNING_ID)
        self.assertEqual(relatives.model_for([SDXL, DREAM], "sdxl-base"), "dreamshaper-8-inpainting")

    def test_none_where_nobody_has_tried_it_or_the_model_cannot(self):
        self.assertEqual(relatives.model_for([SDXL]), "")
        self.assertEqual(relatives.model_for([]), "")
        self.assertEqual(relatives.model_for(None), "")
        self.assertEqual(relatives.model_for([row(FLUX3_KLEIN_ID, FLUX3_KLEIN_EDIT_TEMPLATE, 0)]), "", "an older ComfyUI without the node")
        self.assertEqual(relatives.model_for([dict(KLEIN, installed=False)]), "")
        self.assertEqual(relatives.model_for([dict(KLEIN, visibleModes=["edit"])]), "", "hidden in Generate")

    def test_it_is_told_where_the_picture_is_seen_from_in_the_names_it_knows(self):
        self.assertIn("as in image 1", relatives.words(FLUX3_KLEIN_EDIT_TEMPLATE, 0))
        self.assertIn("as in <image1>", relatives.words(QWEN21_EDIT_TEMPLATE, 0))
        for template in (FLUX3_KLEIN_EDIT_TEMPLATE, QWEN21_EDIT_TEMPLATE):
            views = relatives.VIEWS[template]
            self.assertEqual(len({relatives.words(template, n) for n in range(len(views))}), len(views))
            self.assertEqual(relatives.words(template, 0), relatives.words(template, len(views)))

    def test_a_result_as_a_picture_for_the_model(self):
        half = Image.new("RGBA", (3000, 1500), (255, 0, 0, 255))
        half.paste((0, 0, 0, 0), (0, 0, 1500, 1500))
        layer = PCLayer(1, "Generate", Rect(0, 0, 3000, 1500), half.tobytes())
        with Image.open(io.BytesIO(relatives.picture_of(layer))) as made:
            self.assertEqual((made.mode, made.size), ("RGB", (2048, 1024)))
            self.assertEqual((made.getpixel((10, 10)), made.getpixel((2000, 10))), ((255, 255, 255), (255, 0, 0)))


class BeginsFromThePicture(unittest.TestCase):
    """The starter models take no references: they begin from the picture itself."""

    def graph(self, **more):
        spec = ModelSpec(arch="sd15", checkpoint="dream.safetensors", template="sd15_inpaint")
        request = Txt2ImgRequest(512, 768, FOX, "", spec, Sampling(steps=20, cfg=7.0, denoise=0.7, batch=2))
        return workflow.build_txt2img(request, 7, **more)

    def test_the_noise_is_only_a_part(self):
        graph = self.graph(begin_ref="roodini/fox.png")
        self.assertEqual(graph["sampler"]["inputs"]["denoise"], 0.7)
        self.assertEqual(graph["begin"]["inputs"]["image"], "roodini/fox.png")
        self.assertEqual((graph["begin_sized"]["inputs"]["width"], graph["begin_sized"]["inputs"]["height"]), (512, 768))
        self.assertEqual((graph["latent"]["class_type"], graph["latent"]["inputs"]["amount"]), ("RepeatLatentBatch", 2))

    def test_without_one_it_is_as_it_was(self):
        graph = self.graph()
        self.assertEqual((graph["latent"]["class_type"], graph["sampler"]["inputs"]["denoise"]), ("EmptyLatentImage", 1.0))
        self.assertNotIn("begin", graph)

    def test_no_other_model_takes_one(self):
        spec = ModelSpec(arch="flux3_klein", unet="u", clip1="c", vae="v", template=FLUX3_KLEIN_EDIT_TEMPLATE)
        with self.assertRaises(ValueError):
            workflow.build_txt2img(Txt2ImgRequest(1024, 1024, FOX, "", spec), 7, begin_ref="fox.png")


class Jobs(unittest.TestCase):
    """+ More through the service, from the card's press to the layers."""

    def setUp(self):
        self.svc = change.service()
        self.svc.app.catalog = [SimpleNamespace(id=FLUX3_KLEIN_ID, name="FLUX 3 Image Klein NVFP4", template=FLUX3_KLEIN_EDIT_TEMPLATE),
                                SimpleNamespace(id="dream", name="DreamShaper 8", template="sd15_inpaint")]
        self.asked = []
        self.fails = None  # (the number of the call, what it raises)
        patcher = patch.object(canvas_recents, "record", return_value=True)
        self.recent = patcher.start()
        self.addCleanup(patcher.stop)
        self.svc.start = self.start
        self.svc.app.text_to_image = self.draw

    def start(self, kind, params):
        """What Service._start does for the notes, and then the job."""
        state = self.svc.state
        self.svc._before_more, self.svc._apart_lines = (list(state.notes), getattr(self.svc, "_added_said", None), getattr(self.svc, "_apart", []), False), False
        state.notes, state.notices = [], []
        self.svc._job(kind, dict(params))

    def draw(self, image, prompt, negative, width, height, variations, seed, model, target, **more):
        self.asked.append(SimpleNamespace(image=image, prompt=prompt, count=variations, seed=seed, model=model, target=target, more=more))
        if self.fails is not None and len(self.asked) == self.fails[0]:
            raise self.fails[1]
        if image is None:
            colors = ["red", "blue", "green", "yellow"][:variations]
            self.svc.bridge.new_image_from_pngs([change.png(color) for color in colors], f"Generate {prompt[:5]}", None)
        else:
            self.svc.app.staged(image, variations, f"Generate: {prompt}")

    def generate(self, count=2, **more):
        self.svc._job("generate", {"prompt": FOX, "model": FLUX3_KLEIN_ID, "variations": count, "seed": -1,
                                   "width": 1024, "height": 1024, "_canvas_request": CanvasRequest(new_image=True), **more})
        self.assertEqual(self.svc.state.state, "done", self.svc.state.message)
        self.asked.clear()
        return self.svc.bridge.document(self.svc.image)

    def test_as_many_again_from_the_same_words(self):
        doc = self.generate(2)
        first = list(self.svc.layers)
        self.assertTrue(self.svc.more_offered())
        batch = self.svc.state.variation_set
        self.svc.more_pictures()
        self.assertEqual(self.svc.state.state, "done", self.svc.state.message)
        asked, = self.asked
        self.assertEqual((asked.prompt, asked.count, asked.model, asked.target), (FOX, 2, FLUX3_KLEIN_ID, "generate"))
        self.assertTrue(asked.image.whole, "over all of the new picture, whatever is selected")
        self.assertEqual(self.svc.layers[:2], first)
        self.assertEqual(len(self.svc.layers), 4)
        self.assertEqual([layer.visible for layer in self.svc.layers[2:]], [False, False], "the card shows the new ones itself")
        self.assertEqual(len(doc.layers), 4)
        self.assertEqual(self.svc.state.variation_set, batch, "the same card goes on")
        self.assertEqual((self.svc.state.notes, self.svc.state.notices), ([], []), "they are to be seen: no sentence counts them")

    def test_the_references_of_the_first_run_go_along(self):
        kept = tuple(SimpleNamespace(png=data) for data in (b"cat", b"castle"))
        self.generate(1, _reference_images=(b"cat", b"castle"), _reference_items=kept)
        start = self.svc.start = Mock()
        self.svc.more_pictures()
        params = start.call_args.args[1]
        self.assertEqual((params["useReferences"], params["_like_before"]), (True, kept))

    def test_relatives_are_made_one_by_one_each_seen_another_way(self):
        self.generate(3)
        self.svc.state.shown = 1
        self.svc.more_pictures(1, model=FLUX3_KLEIN_ID)
        self.assertEqual(self.svc.state.state, "done", self.svc.state.message)
        self.assertEqual([one.count for one in self.asked], [1, 1, 1])
        self.assertEqual([one.prompt for one in self.asked], [relatives.words(FLUX3_KLEIN_EDIT_TEMPLATE, n) for n in range(3)])
        for one in self.asked:
            picture, = one.more["reference_images"]
            with Image.open(io.BytesIO(picture)) as seen:
                self.assertEqual(seen.getpixel((5, 5)), (0, 0, 255), "the second result, not the first")
        self.assertEqual(len(self.svc.layers), 6)
        new = self.svc.layers[3:]
        self.assertTrue(all(layer.relative for layer in new))
        self.assertEqual([layer.name for layer in new], [f"Generate {FOX[:5]} · FLUX 3 Image Klein ({n})" for n in (4, 5, 6)])
        self.assertEqual(self.recent.call_args.args[2], FOX, "Recent keeps the person's words")
        # The next ones go on with the views that were not had yet.
        self.asked.clear()
        self.svc.more_pictures(1, model=FLUX3_KLEIN_ID)
        self.assertEqual(self.asked[0].prompt, relatives.words(FLUX3_KLEIN_EDIT_TEMPLATE, 3))

    def test_a_starter_model_begins_from_it_with_the_same_words(self):
        self.generate(2)
        self.svc.more_pictures(0, model="dream")
        self.assertEqual([one.prompt for one in self.asked], [FOX, FOX])
        self.assertEqual({one.more["begin"][1] for one in self.asked}, {relatives.BEGIN["sd15_inpaint"]})

    def test_what_is_made_already_is_shown_when_a_later_one_fails(self):
        self.generate(3)
        self.fails = 2, RuntimeError("out of memory")
        self.svc.more_pictures(0, model=FLUX3_KLEIN_ID)
        self.assertEqual((self.svc.state.state, len(self.svc.layers)), ("done", 4))
        self.assertTrue(any(text.startswith("1 of 3 pictures made.") for text, _level in self.svc.state.notes), self.svc.state.notes)

    def test_the_first_one_failing_leaves_the_results_as_they_were(self):
        self.generate(2)
        for error in (RuntimeError("out of memory"), GenerationCancelled("stopped")):
            with self.subTest(error):
                self.asked.clear()
                self.fails = 1, error
                self.svc.more_pictures(0, model=FLUX3_KLEIN_ID)
                self.assertNotEqual(self.svc.state.state, "done")
                self.assertEqual(len(self.svc.layers), 2)

    def test_discard_still_closes_the_new_picture(self):
        doc = self.generate(2)
        self.svc.more_pictures()
        self.assertEqual(self.svc.keep("none"), service_module.MADE_CLOSED)
        self.assertEqual(self.svc.bridge.closed, [doc.name])

    def test_what_somebody_has_done_in_it_keeps_it_open(self):
        doc = self.generate(2)
        self.svc.more_pictures()
        doc.step("Brush Tool")
        self.assertEqual(self.svc.keep("none"), service_module.MADE_STAYS)
        self.assertEqual(self.svc.bridge.closed, [])

    def test_after_a_change_in_the_picture_it_adds_nothing(self):
        doc = self.generate(2)
        doc.step("Brush Tool")
        self.assertEqual(self.svc._more_blocked(self.svc.image, doc.history, doc.revision), service_module.PICTURE_CHANGED)
        self.svc.more_pictures()
        self.assertEqual((self.svc.state.state, len(self.svc.layers)), ("error", 2))

    def test_a_layer_made_in_a_selection_gets_the_same_one(self):
        """Something else may be selected by then."""
        self.svc._job("generate", {"prompt": FOX, "model": FLUX3_KLEIN_ID, "variations": 1, "seed": 5})
        chosen = rig.selection()
        self.svc.layers[0].selection = chosen.tobytes()
        self.asked.clear()
        with patch.object(self.svc, "_canvas_now", return_value=rig.SIZE):
            self.svc.more_pictures()
        asked, = self.asked
        self.assertFalse(asked.image.whole)
        self.assertEqual((asked.image.given, asked.image.chosen.tobytes()), (True, chosen.tobytes()))
        self.assertEqual(asked.seed, 6, "a fixed seed goes on, or the same picture came again")
        bridge = PhotoCraftBridge.__new__(PhotoCraftBridge)
        bridge.commit = Mock()
        self.assertTrue(bridge.capture_selection(asked.image))
        self.assertEqual(asked.image.selection, chosen.tobytes())

    def test_automatic_stays_on_this_computer(self):
        self.generate(1)
        self.svc._batch["asked"]["model"] = generate.AUTO
        self.svc._shown = lambda *_a: [SimpleNamespace(id=FLUX3_KLEIN_ID)]
        with patch("roodini_photocraft.cloud_jobs.generation") as cloud:
            self.svc.more_pictures()
        cloud.assert_not_called()
        self.assertEqual(self.asked[0].model, FLUX3_KLEIN_ID)

    def test_a_paid_model_makes_them_again_and_is_known_as_paid(self):
        """What the cloud's run gives back as its model is Automatic, and + More went by that: to another model, and no word of paid."""
        model = "cloud:openai:gpt-image-2.6"

        def cloud(svc, app, image, p, seed, variations):
            if image is None:
                svc.bridge.new_image_from_pngs([change.png("red")], "Generate", None)
            else:
                svc.app.staged(image, 1, "Generate")
            return True, generate.AUTO

        with patch("roodini_photocraft.cloud_jobs.generation", side_effect=cloud):
            self.generate(1, model=model)
            self.assertEqual(self.svc._batch["asked"]["model"], model)
            self.svc.more_pictures()
        self.assertEqual((self.svc.state.state, len(self.svc.layers), self.asked), ("done", 2, []), self.svc.state.message)

    def test_a_picture_that_had_to_be_opened_anew_takes_more(self):
        """Theirs was closed while the pictures were made, and they came in one of their own."""
        layer = {"prompt": FOX, "model": FLUX3_KLEIN_ID, "variations": 2, "seed": -1}
        del self.svc.bridge.documents[1:]  # the stand-in numbers a new tab by how many there are
        self.svc._job("generate", dict(layer))  # a layer on a photo
        self.assertEqual(self.svc._choice_kind, generate.KIND)
        before = self.draw

        def closed(image, *args, **more):
            before(image, *args, **more)
            self.svc.bridge.close_picture(image)

        self.svc.app.text_to_image = closed
        self.svc.more_pictures()
        self.assertEqual((self.svc.state.state, len(self.svc.layers)), ("done", 2), self.svc.state.message)
        self.svc.app.text_to_image = before
        doc = self.svc.bridge.document(self.svc.image)
        self.assertEqual(self.svc._more_blocked(self.svc.image, doc.history, doc.revision), "")
        self.svc.more_pictures()
        self.assertEqual((self.svc.state.state, len(self.svc.layers)), ("done", 4), self.svc.state.message)

    def test_one_that_was_undone_meanwhile_is_not_on_the_card(self):
        """Each picture of a new one is a step of its own. Ctrl+Z while more were made took the second, and the card named a layer that
        was not there, over an empty picture."""
        doc = self.generate(2)
        doc.history.append("Duplicate Layer")
        self.svc._history_left = list(doc.history)
        first, draw = self.svc.layers[0], self.draw

        def undone(image, *args, **more):
            draw(image, *args, **more)
            if len(doc.layers) == 2:
                del doc.layers[1]
                doc.history.pop()
                doc.revision += 1

        self.svc.app.text_to_image = undone
        self.svc.more_pictures(1, model=FLUX3_KLEIN_ID)
        self.assertEqual(self.svc.state.state, "done", self.svc.state.message)
        self.assertEqual([layer.id for layer in self.svc.layers], [row["id"] for row in doc.layers])
        self.assertEqual((len(self.svc.layers), self.svc.layers[0], self.svc.state.shown), (3, first, 0))

    def test_what_was_painted_anew_is_still_said_beside_a_relative(self):
        """"The whole photo was painted anew. Look at faces and small things" was gone from the card once a relative was on it."""
        svc = self.svc
        svc.bridge.selection = Image.new("L", rig.SIZE, 255)
        for anew, said in ((True, [changed_place.ANEW]), (False, [])):
            with self.subTest(anew=anew):
                svc._job("fill", dict(rig.EDIT, variations=2))
                for layer in svc.layers:
                    layer.anew = anew
                svc._say_anew()
                self.assertEqual([text for text, _level in svc.state.notes], said)
                svc.more_pictures(0, model=FLUX3_KLEIN_ID, variations=1, prompt="a winter evening")
                self.assertEqual((len(svc.layers), [text for text, _level in svc.state.notes]), (3, said))
                svc.keep("none")

    def test_a_relative_of_an_edit_keeps_the_colors_of_the_photo(self):
        """The model saw the numbers of an Adobe RGB photo, and its answer went in as sRGB: a paler one than the result it takes after."""
        svc = self.svc
        svc.bridge.selection = Image.new("L", rig.SIZE, 255)
        svc._job("fill", dict(rig.EDIT, variations=1))
        svc.image.rgb_profile = b"Adobe RGB"
        svc.more_pictures(0, model=FLUX3_KLEIN_ID, variations=1, prompt="a red umbrella")
        self.assertEqual(svc.state.state, "done", svc.state.message)
        self.assertEqual(svc.image.rgb_profile, b"Adobe RGB")

    def test_a_relative_says_nothing_about_which_model_does_an_edit_best(self):
        """Kept, it counted for FLUX 3, and the next Automatic run showed FLUX 3 first: the one liked was Qwen's."""
        relative = PCLayer(1, "Edit", Rect(0, 0, 4, 4), b"", relative=True)
        kind = keep_order.edit_kind("make it winter", 1.0)
        self.assertNotEqual(keep_order.kind_of(relative, kind), kind)
        self.assertEqual(keep_order.kind_of(PCLayer(1, "Edit", Rect(0, 0, 4, 4), b""), kind), kind)
        rows = [{"automatic": True, "kind": keep_order.kind_of(relative, kind), "kept": "FLUX 3 Klein", "offered": ["Qwen", "FLUX 3 Klein"]}] * 5
        self.assertEqual(keep_order.arrange(["Qwen", "FLUX 3 Klein"], rows, [], kind).order, [0, 1])

    def test_brought_back_they_are_still_relatives(self):
        self.generate(1)
        self.svc.more_pictures(0, model=FLUX3_KLEIN_ID)
        self.svc.keep("none")
        self.svc.bring_back()
        self.assertEqual([layer.relative for layer in self.svc.layers], [False, True], "the next one is another view")

    def test_relatives_of_an_edit_only_where_all_of_the_photo_was_edited(self):
        svc = self.svc
        svc._job("fill", dict(rig.EDIT, variations=1))
        self.assertEqual(svc.state.state, "done", svc.state.message)
        self.assertFalse(svc.whole_results(), "another view of a part of a photo is another photo")
        svc.keep("none")
        svc.bridge.selection = Image.new("L", rig.SIZE, 255)
        svc._job("fill", dict(rig.EDIT, variations=1))
        svc._batch.update(selection=svc.bridge.selection)
        svc._batch.pop("all", None)
        self.assertTrue(svc.whole_results())
        svc.more_pictures(0, model=FLUX3_KLEIN_ID, variations=2, prompt="a red umbrella")
        self.assertEqual(svc.state.state, "done", svc.state.message)
        self.assertEqual([one.target for one in self.asked], ["generate", "generate"])
        self.assertTrue(self.asked[0].image.whole)
        self.assertEqual((len(svc.layers), svc._choice_kind), (3, "fill"))
        self.assertTrue(svc.layers[1].name.startswith("Generative Fill"), "one of Roodini's layers on the photo, by its name")

    def test_a_removal_has_none(self):
        self.svc._job("fill", dict(rig.REMOVAL))
        self.svc._batch.update(selection=Image.new("L", rig.SIZE, 255))
        self.assertFalse(self.svc.whole_results())

    def test_the_job_gets_the_references_as_they_were(self):
        from test_generate_service import service

        svc = service()
        svc.generate_references = Mock(**{"snapshot.return_value": (b"another",), "items.return_value": ()})
        svc._job = Mock()
        kept = (SimpleNamespace(png=b"cat"), SimpleNamespace(png=b"castle"))
        svc.start("generate", {"prompt": FOX, "variations": 1, "useReferences": True, "_like_before": kept})
        svc._thread.join(5)
        params = svc._job.call_args.args[1]
        self.assertEqual((params["_reference_images"], params["_reference_items"]), ((b"cat", b"castle"), kept))


class BringBack(unittest.TestCase):
    """Her foxes were discarded, and with another photo open nothing offered them back."""

    def test_a_closed_new_picture_comes_back_from_anywhere(self):
        svc = SimpleNamespace(_aside={"how": "closed", "layers": [1, 2]}, aside_count=lambda picture=None: 0 if picture else 2)
        svc.aside_anywhere = lambda: service_module.Service.aside_anywhere(svc)
        ws = SimpleNamespace(bar=SimpleNamespace(service=svc, watcher=Mock(**{"snapshot.return_value": {
            "document": {"name": "photo.jpg"}, "tabs": ({"name": "photo.jpg"},)}})))
        told = canvas_say.told("You can bring them back.", actions=("bring",), document="Generate a fox.png")
        self.assertFalse(canvas_say.waits_for_its_picture(ws, told))
        svc._aside["how"] = "discarded"
        self.assertTrue(canvas_say.waits_for_its_picture(ws, told), "those belong to the picture they lay in")


@unittest.skipIf(tk is None, "Tk not installed")
class OnTheCard(change.ResultsCardTests):
    """The entries on the results' card. (The tests of the card itself run here as well: with + More it is the same card.)"""

    def setUp(self):
        super().setUp()
        svc = self.svc

        class Service(SimpleNamespace):
            def more_offered(self):
                return self.offered

            def whole_results(self):
                return self.whole

        kept = vars(svc)
        svc = self.svc = self.card.bar.service = Service(**kept)
        svc.offered, svc.whole, svc._batch, svc.more_pictures = True, True, {"asked": {"variations": 4, "model": FLUX3_KLEIN_ID}}, Mock()
        self.rows = [KLEIN]
        self.card.bar.refresher = SimpleNamespace(get=lambda: {"rows": self.rows})
        self.card.bar.watcher = Mock(**{"snapshot.return_value": {"connected": True, "documentKey": "key"}})
        self.card.bar.variation_count = lambda mode: 3
        self.card.bar._say = Mock()
        self.card.bar.root = self.root
        vars(self.ws).update(bar=self.card.bar, active=True, pending=False, batch_prompt="a red umbrella")
        self.card.bar.tab.get.return_value = "fill"

    def buttons(self):
        return {b.cget("text").strip(): b for b in change.widgets(self.card.body, tk.Button)}

    def menu(self, review):
        with patch.object(canvas_dropdown.cw, "popup"):
            review.act("more")
        menu = review.more.menu
        return menu, [menu.entrycget(i, "label") for i in range(menu.index("end") + 1)]

    def test_generated_pictures_get_keep_discard_and_change_this_one(self):
        self.build()
        self.assertLessEqual({"Discard", "+ More ▾", "Keep all", "Change this one", "Keep only 1"}, set(self.buttons()))
        self.assertTrue({"Hold for original", "Compare"}.isdisjoint(self.buttons()))

    def test_both_entries_of_more(self):
        self.svc.state.shown = 1
        review = self.build()
        menu, labels = self.menu(review)
        self.assertEqual(labels, ["4 more from the same words", "4 more like number 2"])
        menu.invoke(0)
        self.svc.more_pictures.assert_called_once_with(None, model=FLUX3_KLEIN_ID, document="key")
        menu.invoke(1)
        self.assertEqual(self.svc.more_pictures.call_args.args, (1,))

    def test_no_relatives_where_no_model_makes_good_ones(self):
        self.rows = [SDXL]
        _menu, labels = self.menu(self.build())
        self.assertEqual(labels, ["4 more from the same words"])

    def test_a_paid_model_says_so_and_makes_one(self):
        """"4 more" came to one, and no word said that it costs again."""
        self.svc._batch["asked"]["model"] = "cloud:openai:gpt-image-2.6"
        review = self.build()
        _menu, labels = self.menu(review)
        self.assertEqual(labels, ["1 more from the same words (paid)", "4 more like this one" if len(self.svc.layers) == 1 else "4 more like number 1"])
        self.assertIn("(paid) again", str(review._more_tip()))
        self.svc._batch["asked"]["model"] = FLUX3_KLEIN_ID
        self.assertNotIn("paid", str(review._more_tip()))

    def test_a_menu_that_answers_late_does_nothing(self):
        menu, _labels = self.menu(self.build())
        self.svc.state.variation_set += 1
        menu.invoke(0)
        self.svc.more_pictures.assert_not_called()

    def test_try_again_makes_what_has_failed(self):
        review = self.build()
        menu, _labels = self.menu(review)
        menu.invoke(1)
        review.act("again")
        self.assertEqual([call.args for call in self.svc.more_pictures.call_args_list], [(0,), (0,)])

    def test_after_an_edit_more_is_one_press_as_before_and_the_other_has_a_button(self):
        self.svc._choice_kind = self.ws.mode = "fill"
        self.ws.submit = Mock()
        self.svc.state.shown = 1
        review = self.build()
        self.assertLessEqual({"+ More", "More like 2"}, set(self.buttons()))
        review.act("more")
        self.ws.submit.assert_called_once()
        self.svc.more_pictures.assert_not_called()
        review.act("like")
        self.svc.more_pictures.assert_called_once_with(1, model=FLUX3_KLEIN_ID, document="key", variations=3, prompt="a red umbrella")

    def test_not_after_an_edit_of_a_part(self):
        self.svc._choice_kind = self.ws.mode = "fill"
        self.svc.whole = False
        self.build()
        self.assertFalse([text for text in self.buttons() if text.startswith("More like")])

    def test_a_refusal_is_said(self):
        self.svc.more_pictures.side_effect = RuntimeError("Wait for the job.")
        menu, _labels = self.menu(self.build())
        menu.invoke(0)
        self.ws.notice.assert_called_once()


class References(unittest.TestCase):
    """Two file names, and "Describe how to use each image in order": she guessed."""

    def view(self, mode="generate", syntax="", count=2):
        from roodini_photocraft.panels import ReferenceView

        kept = [decode_reference(name, change.png(color, (400, 200))) for name, color in (("cat.jpg", "orange"), ("castle.jpg", "gray"))][:count]
        view = ReferenceView.__new__(ReferenceView)
        view.mode, view.syntax = mode, syntax
        held = SimpleNamespace(items=lambda: kept)
        view.bar = SimpleNamespace(service=SimpleNamespace(references=held, generate_references=held, reference_rows=lambda *_a: [one.row() for one in kept]))
        return view, kept

    def test_each_has_a_small_picture_that_stays_here(self):
        view, kept = self.view()
        with Image.open(io.BytesIO(view.small(kept[0].id))) as seen:
            self.assertEqual(seen.size, (SMALL, SMALL // 2))
            self.assertEqual(seen.getpixel((20, 20)), (255, 165, 0))
        self.assertEqual(view.small("gone"), b"")
        self.assertNotIn("small", kept[0].row(), "the browser page gets its rows as text")

    def test_one_with_holes_in_it_lies_on_white(self):
        data = io.BytesIO()
        Image.new("RGBA", (50, 50), (0, 0, 0, 0)).save(data, "PNG")
        with Image.open(io.BytesIO(decode_reference("x.png", data.getvalue()).small)) as seen:
            self.assertEqual(seen.getpixel((5, 5)), (255, 255, 255))

    def test_the_sentence_names_them_as_the_model_knows_them(self):
        view, _kept = self.view()
        self.assertEqual((view.token(0), view.sentence()), ("Image 1", "the cat from image 1 in front of the castle from image 2"))
        view, _kept = self.view(syntax="<Picture N>")
        self.assertEqual(view.sentence(), "the cat from <Picture 1> in front of the castle from <Picture 2>")
        view, _kept = self.view(count=1)
        self.assertEqual(view.sentence(), "the cat from image 1 on a beach")
        view, _kept = self.view("fill", "<imageN>")
        self.assertEqual(view.sentence(), "the hat from <image2> on her head", "the photo itself is the first one")
        view, _kept = self.view("fill")
        self.assertEqual(view.token(0), "Reference 1")


if tk is not None:
    from test_r2_soft import FLUX3, CardRig

    class TheGrayExample(CardRig):
        def examples(self):
            field = self.ws.main.field
            return field.placeholder.examples

        def test_it_says_how_to_name_the_pictures_while_there_are_some(self):
            self.open("generate", "", FLUX3.id)
            from roodini_photocraft import canvas_tools

            self.assertEqual(self.examples(), canvas_tools.EXAMPLES["generate"])
            refs = self.bar.references
            with patch.object(refs, "current_rows", return_value=[{"id": "a", "name": "cat.jpg"}, {"id": "b", "name": "castle.jpg"}]), \
                    patch.object(self.bar, "_reference_options", return_value=(4, "")):
                refs.mode = "generate"
                self.sync()
                self.assertEqual(self.examples()[0], "For example: the cat from image 1 in front of the castle from image 2")
            self.sync()
            self.assertEqual(self.examples(), canvas_tools.EXAMPLES["generate"])


class TheSize(unittest.TestCase):
    def test_the_hint_says_what_each_is_good_for_in_print(self):
        text = str(howto.hint("card.size"))
        for words in ("1 MP is enough for a postcard", "2 MP for half a page", "4 MP for a full page"):
            self.assertIn(words, text)
        for megapixels, inches in ((1, 6 * 4), (2, 8.5 * 5.5), (4, 8.5 * 11)):  # 200 dots for every inch look sharp on paper
            self.assertGreaterEqual((megapixels * 1_000_000 / inches) ** 0.5, 200)


class HowMany(unittest.TestCase):
    def test_as_many_as_were_asked_for(self):
        ws = SimpleNamespace(bar=SimpleNamespace(service=SimpleNamespace(_batch={"asked": {"variations": 4}})))
        self.assertEqual(canvas_submit.how_many(ws), 4)
        self.assertEqual(canvas_submit.how_many(SimpleNamespace(bar=SimpleNamespace(service=SimpleNamespace()))), 1)


del change.ResultsCardTests  # they run where they stand, and above


if __name__ == "__main__":
    unittest.main()
