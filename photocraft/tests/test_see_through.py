# SPDX-License-Identifier: Apache-2.0
"""A result for which the model only cut something out of the photo and left the rest see-through is the photo once more. It
comes last, a line says so, and where to get a cut-out."""

import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import test_auto_edit as auto
import test_r2_cleanup as cleanup
import test_same_photo as same
from PIL import Image, ImageDraw
from roodini_photocraft import added, changed_place, edit_check
from roodini_photocraft.bridge import PCImage, PCLayer, PhotoCraftBridge
from roodini_photocraft.service import Service

from roodini import workflow
from roodini.app import App
from roodini.backend import QWEN21_EDIT_TEMPLATE, GenerationResult, ModelSpec
from roodini.comfy_api import ComfyApiError
from roodini.config import Settings
from roodini.geometry import Rect
from roodini.remote_models import H3_IMAGE_ID, QWEN21_LIGHTNING_ID

SIZE = auto.SIZE
FULL, CUT = 0.0, 0.7
WHERE = "For a cut-out, use Select › What now?"
ONE = f"Result 2 looks like your photo: the AI only cut something out of it. {WHERE}"
ALONE = f"Your photo looks the same: the AI only cut something out of it. {WHERE} For anything else, press + More."


def layer(made, see_through=CUT, mask=None):
    return PCLayer(None, "", Rect(0, 0, *made.size), made.convert("RGBA").tobytes(), mask_kind="pixels",
                   mask=(mask or Image.new("L", made.size, 255)).tobytes(), see_through=see_through)


def small(level, box=None):
    """The engine's small picture of a result: how much the photo shows there, everywhere or in ``box`` of it only."""
    picture = Image.new("RGB", (64, 64), (level,) * 3 if box is None else 0)
    if box is not None:
        ImageDraw.Draw(picture).rectangle(box, fill=(level,) * 3)
    data = io.BytesIO()
    picture.save(data, "PNG")
    return data.getvalue()


def cut_out(photo):
    """The photo with the edges of a thing in it drawn anew, as they are where a cut-out lies on the photo."""
    made = photo.convert("RGB")
    ImageDraw.Draw(made).ellipse((60, 40, 180, 150), outline="white", width=3)
    return made


class OnlyCutOutTests(unittest.TestCase):
    PHOTO, WHOLE = same.PHOTO, Image.new("L", same.PHOTO.size, 255)

    def test_edges_drawn_anew_are_no_edit(self):
        """In the garden party, "as a children's drawing", they were enough to pass for one."""
        made = cut_out(self.PHOTO)
        self.assertFalse(edit_check.unchanged(self.PHOTO, self.WHOLE, [layer(made)]))
        self.assertTrue(edit_check.only_cut_out(self.PHOTO, self.WHOLE, layer(made)))

    def test_a_thing_that_was_added_or_changed_is(self):
        made = cut_out(self.PHOTO)
        ImageDraw.Draw(made).ellipse((300, 300, 340, 340), fill=(250, 240, 20))
        self.assertFalse(edit_check.only_cut_out(self.PHOTO, self.WHOLE, layer(made)))

    def test_a_full_picture_is_never_called_so(self):
        for share in (FULL, 0.05):
            self.assertFalse(edit_check.only_cut_out(self.PHOTO, self.WHOLE, layer(self.PHOTO, share)))


class TellTests(unittest.TestCase):
    """The way of the engine's small pictures to the results."""

    GRAPH = {**cleanup.GRAPH, workflow.SEE_THROUGH_NODE: {"class_type": "PreviewImage", "inputs": {"images": ["1", 0]}}}

    def run_graph(self, graph, *downloads):
        backend, client = cleanup.BackendTests.backend(self, *downloads)
        self.assertEqual(backend._run(graph, 4, 2, 1_000_000, None), [b"one", b"two"])
        return backend._see_through, [call.args[1] for call in client.output_images.call_args_list]

    def test_they_are_fetched_where_the_graph_makes_them(self):
        made = [b"one", b"two"]
        self.assertEqual(self.run_graph(self.GRAPH, made, [b"a", b"b"]), ([b"a", b"b"], ["save", "see_through"]))
        self.assertEqual(self.run_graph(cleanup.GRAPH, made), ([], ["save"]))

    def test_without_them_the_results_are_there_all_the_same(self):
        made = [b"one", b"two"]
        self.assertEqual(self.run_graph(self.GRAPH, made, ComfyApiError("GET /view -> HTTP 404", 404))[0], [])
        self.assertEqual(self.run_graph(self.GRAPH, made, [b"a"])[0], [])   # whose is it?

    def test_a_layer_knows_the_share_of_what_it_shows(self):
        half = Image.new("L", SIZE)
        half.paste(255, (0, 0, SIZE[0] // 2, SIZE[1]))
        for picture, mask, share in ((small(255), None, 1.0), (small(0), None, 0.0), (small(255, (0, 0, 31, 63)), None, 0.5),
                                     (small(255, (0, 0, 31, 63)), half, 1.0), (small(255, (32, 0, 63, 63)), half, 0.0)):
            made = layer(Image.new("RGB", SIZE), 0.0, mask)
            PhotoCraftBridge.see_through([made], [picture])
            self.assertAlmostEqual(made.see_through, share, 1)

    def test_the_app_tells_an_editor_that_asks(self):
        needed = ["image_rect", "selection_rect", "export_region", "export_selection_mask", "insert_results"]
        for more in (["see_through"], []):   # GIMP has nothing to tell it with
            layers = [SimpleNamespace(get_name=lambda: "Generative Fill")] * 2
            app = App.__new__(App)
            app.settings = Settings(auto_feather=False, seam_correction=False, grain_match=False, rank_variations=False)
            app.io, app.log, app.server, app.paths, app.interactive = Mock(spec=needed + more), Mock(), Mock(), Mock(), False
            app.io.image_rect.return_value = app.io.selection_rect.return_value = Rect(0, 0, 80, 64)
            app.io.export_region.return_value = b"photo", bytes(80 * 64 * 4)
            app.io.export_selection_mask.return_value = b"mask", bytes([255]) * (80 * 64)
            app.io.insert_results.return_value = layers
            model = ModelSpec(arch="qwen_image", template=QWEN21_EDIT_TEMPLATE, unet="unet", clip1="clip", vae="vae")
            app.resolve_model = Mock(return_value=(SimpleNamespace(name="Qwen", id="qwen", capabilities=("fill", "edit")), model))
            app._check_image, app._after_generation, app._debug_dump, app.runner_cls = Mock(), Mock(), Mock(), Mock()
            app.runner_cls.return_value.run.side_effect = lambda job: job(Mock(), Mock(), lambda: False)
            app.backend = Mock()
            app.backend.return_value.inpaint.return_value = GenerationResult([b"1", b"2"], 7, {"see_through": [b"a", b"b"]})
            self.assertIs(app.generative_fill(object(), "make it red", "", 2, 1, 7, "qwen"), layers)
            if more:
                app.io.see_through.assert_called_once_with(layers, [b"a", b"b"])


class JobTests(unittest.TestCase):
    """Edit through the real bridge. ``shares``: how much of each result the model left see-through."""

    shows, notes = same.JobTests.shows, same.JobTests.notes

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.start()

    def start(self, installed=(QWEN21_LIGHTNING_ID, H3_IMAGE_ID)):
        same.JobTests.start(self, self.folder, installed)
        self.svc.app.generative_fill = self.fill

    def fill(self, image, prompt, *args, **more):
        """A model that cuts something out where its next share says so, and else edits the photo."""
        layers = same.JobTests.fill(self, image, prompt, *args, **more)
        for made in layers:
            made.see_through = self.shares.pop(0)
            if made.see_through:
                made.rgba = cut_out(self.bridge.before).convert("RGBA").tobytes()
        return layers

    def run_auto(self, shares, prompt, variations=1):
        self.shares, each = list(shares), max(1, variations)
        self.draws = {QWEN21_LIGHTNING_ID: [True] * 2 * each, H3_IMAGE_ID: [True] * 2 * each}
        layers = self.svc._edit_auto(self.image, self.svc.app, prompt, "", None, 7, variations)
        self.assertEqual(self.shares, [])
        self.assertIsNone(self.image.look)
        self.assertEqual([made.visible for made in layers], [True] + [False] * (len(layers) - 1))
        return layers

    def cut(self, layers):
        return [bool(made.see_through) for made in layers]

    def told(self):
        """The notes, but for the one that the results beside it have for themselves."""
        return [note for note in self.notes() if not note.endswith(changed_place.ANEW.partition(". ")[2])]

    def test_it_comes_last_and_a_line_says_so(self):
        """"Get rid of the green trash can" had the photo with its trash can as Result 1, and not a word about it."""
        for prompt in ("get rid of the green trash can", "as a children's drawing", "make the background transparent"):
            with self.subTest(prompt):
                self.start()
                layers = self.run_auto((CUT, FULL), prompt)
                self.assertEqual((self.cut(layers), self.told()), ([False, True], [ONE]))
                self.assertEqual([made.name for made in layers], ["Generative Fill (1)", "Generative Fill (2)"])

    def test_also_in_a_selection(self):
        self.bridge.chosen = auto.selection((20, 20, SIZE[0] - 20, SIZE[1] - 20))
        self.by_hand((CUT,), "make it red")
        self.assertEqual(self.notes(), [ALONE])

    def test_what_the_artist_keeps_most_does_not_bring_it_to_the_front(self):
        with patch.object(Service, "_kept_first", lambda _self, kept, _kind: list(reversed(kept))):
            self.assertEqual(self.cut(self.run_auto((CUT, FULL), "as a children's drawing")), [False, True])

    def test_when_all_are_so_the_order_stays_and_the_line_says_what_else_to_do(self):
        layers = self.run_auto((CUT, CUT), "cut out the man")
        self.assertEqual(([made.label for made in layers], self.notes()), (["Qwen", "H3"], [ALONE]))

    def by_hand(self, shares, prompt):
        self.shares, self.draws = list(shares), {QWEN21_LIGHTNING_ID: [True] * len(shares)}
        qwen = SimpleNamespace(id=QWEN21_LIGHTNING_ID, name="Qwen", template=QWEN21_EDIT_TEMPLATE)
        self.svc.app.installed_models = lambda _mode: [qwen]
        self.svc.app.option = lambda name: {"auto_feather": False}.get(name)
        return self.svc._edit_by_hand(self.image, self.svc.app, {"prompt": prompt}, 7, len(shares), qwen.id)

    def test_with_the_model_chosen_by_hand_it_is_said_once(self):
        for shares, order, said in (((CUT,), [True], ALONE), ((CUT, FULL, FULL), [False, False, True], ONE.replace("2", "3"))):
            self.start()
            layers = self.by_hand(shares, "as a children's drawing")
            self.assertEqual((self.cut(layers), self.notes()), (order, [said]))

    def test_after_a_failure_nothing_holds_the_picture(self):
        """The look and the image hold each other: the pictures of a failed job stayed until a garbage collection."""
        self.svc.app.generative_fill = Mock(side_effect=same.WorkflowRejected("no"))
        with self.assertRaises(same.WorkflowRejected):
            self.run_auto((), "make it red")
        self.assertIsNone(self.image.look)
        with self.assertRaises(same.WorkflowRejected):
            self.by_hand((FULL,), "make it red")
        self.bridge._remember_target = Mock()
        self.bridge.discard(self.image)   # after every job (Service._job)
        self.assertIsNone(self.image.look)

    def test_after_more_the_line_speaks_of_all_on_the_card(self):
        first = self.run_auto((CUT, CUT), "cut out the man")
        self.svc.layers, self.image = first, PCImage(self.bridge, "market.jpg", 0)
        self.svc.state.notes.clear()
        self.run_auto((FULL, FULL), "cut out the man")
        self.assertEqual(self.told(), [f"Results 1 and 2 look like your photo: the AI only cut something out of it. {WHERE}"])

    def test_beside_a_new_picture_each_is_named(self):
        layers = [layer(same.PHOTO) for _ in range(3)]
        for made, found in zip(layers, ((False, False), (True, False), (False, True)), strict=True):
            made.found = added.OfWhole(*found)
        self.assertEqual(added._not_edited(layers)[0], f"Result 2 is a new picture, not your photo. {ONE.replace('2', '3')}")

    def test_it_does_not_take_the_place_of_a_new_picture(self):
        """An edit that has become another picture is made once more: that one has to be an edit."""
        self.start(installed=(QWEN21_LIGHTNING_ID,))
        self.shares, self.draws = [FULL, CUT], {QWEN21_LIGHTNING_ID: [False, True]}
        layers = self.svc._edit_auto(self.image, self.svc.app, "Add a small dog.", "", None, 7, 1)
        self.assertEqual((self.cut(layers), self.notes()), ([False], ["Result 1 is a new picture, not your photo."]))

    def test_a_look_that_fails_costs_nothing(self):
        with patch.object(edit_check, "only_cut_out", side_effect=ValueError("odd")):
            layers = self.run_auto((CUT, FULL), "as a children's drawing")
        self.assertEqual((self.cut(layers), self.notes()), ([True, False], []))

    def test_full_pictures_are_not_even_looked_at(self):
        with patch.object(edit_check, "unchanged", side_effect=AssertionError):
            self.assertEqual((self.cut(self.run_auto((FULL, FULL), "as a children's drawing")), self.notes()), ([False] * 2, []))


if __name__ == "__main__":
    unittest.main()
