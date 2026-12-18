# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 3, wave 2, follow: what the round 3 live checks left open.

1. Memory after a large Automatic edit: a finished batch, and the set kept for Bring back, go by reference counting
   when the next run lets go of them (checked with Python's garbage collector off), also after a model or method of
   an Automatic run failed; a large run asks the Tk thread, never the watcher's or the job's, for one collection.
2. Undo of + More's step alone, then Redo: the card takes those results back, and Keep and Discard leave nothing
   behind. The same after Undo and Redo of the whole batch.
3. Stale notices: the toast that the results were undone goes when Redo brings the card back; Generate's line that a
   changed new picture stays open goes once that picture is closed.

The real Service and PhotoCraftBridge run against round 1's in-memory PhotoCraft (test_r1_results.Editor, with round
2's Undo and Redo), and the Automatic loops with the stand-in engines of test_auto_edit and test_auto_removal."""

import gc
import logging
import sys
import tempfile
import unittest
import weakref
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-openfill"), str(ROOT / "photocraft" / "tests")]

import test_auto_edit as auto_edit  # noqa: E402
import test_auto_removal as auto_removal  # noqa: E402
import test_r1_results as results  # noqa: E402
import test_r2_change as change  # noqa: E402
import test_r2_survive as survive  # noqa: E402
from openfill_photocraft import canvas_bar  # noqa: E402
from openfill_photocraft import service as service_module  # noqa: E402
from openfill_photocraft.bridge import PCImage  # noqa: E402
from openfill_photocraft.service import AUTO_EDIT, MADE_STAYS, RESULTS_UNDONE  # noqa: E402
from PIL import Image  # noqa: E402

from openfill.remote_models import QWEN21_LIGHTNING_ID, ROREM_ID, TURBO_ID  # noqa: E402

EDIT = results.EDIT
AUTO = {"prompt": "Make the sofa mustard yellow.", "model": AUTO_EDIT, "variations": 1, "seed": 7}
QUIET = logging.getLogger("test_r3_follow")  # a real logger keeps no arguments, as a Mock's log would
QUIET.addHandler(logging.NullHandler())
QUIET.propagate = False


@contextmanager
def no_gc():
    """Python's cyclic garbage collector off: what is freed now is freed by reference counting alone."""
    gc.collect()
    was = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if was:
            gc.enable()


def failing(svc, model):
    """``svc``'s engine stand-in raises a fresh error for ``model`` each time (an error kept by a test would hold its
    traceback, and the frames in it, from outside)."""
    real = svc.app.generative_fill

    def generative_fill(image, prompt, negative, variations, strength, seed, how, *args, **kwargs):
        if how == model:
            raise RuntimeError(f"{model} failed")
        return real(image, prompt, negative, variations, strength, seed, how, *args, **kwargs)

    svc.app.generative_fill = generative_fill


def automatic(svc):
    """The rig's app as Automatic Edit uses it: two edit models on a remote computer, the picture read from memory."""
    svc.app.settings = SimpleNamespace(remote_fibo=True, fibo_source="studio", hidden_models=[], auto_feather=False,
                                       auto_feather_percent=0.0)
    svc.app.installed_models = lambda mode: [SimpleNamespace(id=i, name=i) for i in (QWEN21_LIGHTNING_ID, TURBO_ID)]
    svc.app.log = QUIET
    chosen = Image.new("L", results.SIZE, 0)
    chosen.paste(255, (4, 4, 12, 12))
    svc.bridge._snapshot = lambda image: (Image.new("RGBA", results.SIZE, (9, 9, 9, 255)), chosen)


def refs(svc):
    held = {"image": weakref.ref(svc.image)}
    held.update({f"result {i + 1}": weakref.ref(layer) for i, layer in enumerate(svc.layers)})
    return held


def aside_refs(svc):
    return {f"set aside {i + 1}": weakref.ref(layer) for i, layer in enumerate(svc._aside["layers"])}


def alive(held):
    return sorted(name for name, ref in held.items() if ref() is not None)


class MemoryTests(survive.Rig):
    """Item 1: nothing of a batch waits for Python's garbage collector."""

    def test_a_batch_and_its_set_go_when_the_next_run_starts_and_the_set_stays_until_then(self):
        svc, _pc = self.service()
        svc.app.log = QUIET
        with no_gc():
            self.job(svc, "fill", EDIT)
            first = refs(svc)
            pixels = [layer.rgba for layer in svc.layers]
            svc.keep("none")
            kept = aside_refs(svc)
            self.assertEqual(alive(kept), sorted(kept))  # the one set kept for Bring back is still kept
            self.assertEqual([layer.rgba for layer in svc._aside["layers"]], pixels)
            self.job(svc, "fill", EDIT)
            del pixels
            self.assertEqual(alive(first) + alive(kept), [])

    def test_after_a_model_of_automatic_failed_the_batch_still_goes_by_reference_counting(self):
        svc, _pc = self.service()
        automatic(svc)
        failing(svc, TURBO_ID)  # Automatic's second model fails; the first model's edit is the result
        with no_gc():
            self.job(svc, "fill", AUTO)
            self.assertEqual(len(svc.layers), 1)
            first = refs(svc)
            svc.keep("none")
            first.update(aside_refs(svc))
            self.job(svc, "fill", EDIT)
            self.assertEqual(alive(first), [])


class FailedCandidateTests(unittest.TestCase):
    """Item 1: a failed model or method is kept for its reason, but not past the Automatic run: its traceback holds
    the run's frames, the picture and the results among them."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.profile = Path(folder.name)

    def edit_service(self, fail):
        svc = auto_edit.service(self.profile, {QWEN21_LIGHTNING_ID: "red", TURBO_ID: "blue"})
        svc.app.log = QUIET
        for model in fail:
            failing(svc, model)
        return svc

    def test_edit_after_a_failed_model(self):
        svc = self.edit_service([TURBO_ID])
        with no_gc():
            image = PCImage(svc.bridge, "picture.png", 0)
            layers = svc._edit_auto(image, svc.app, "Make the sofa mustard yellow.", "", None, 7, 1)
            self.assertEqual([layer.label for layer in layers], ["Qwen"])
            held = {"image": weakref.ref(image), "edit": weakref.ref(layers[0])}
            del image, layers
            self.assertEqual(alive(held), [])

    def test_edit_when_every_model_failed_raises_the_first_reason_and_keeps_nothing(self):
        svc = self.edit_service([QWEN21_LIGHTNING_ID, TURBO_ID])
        with no_gc():
            image = PCImage(svc.bridge, "picture.png", 0)
            held = {"image": weakref.ref(image)}
            try:
                svc._edit_auto(image, svc.app, "Make the sofa mustard yellow.", "", None, 7, 1)
            except RuntimeError as err:
                said = str(err)
            del image
            self.assertEqual(said, f"{QWEN21_LIGHTNING_ID} failed")
            self.assertEqual(alive(held), [])

    def test_remove_after_a_failed_method(self):
        wall = auto_removal.wall
        svc = auto_removal.service(self.profile, {ROREM_ID: wall(), QWEN21_LIGHTNING_ID: wall(),
                                                  auto_removal.LAMA_ID: wall()})
        svc.app.log = QUIET
        failing(svc, ROREM_ID)
        with no_gc(), patch.object(auto_removal.removal_table, "SIZES", auto_removal.TABLE):
            image = PCImage(svc.bridge, "picture.png", 0)
            layers = svc._remove_auto(image, svc.app, 7, 1)
            self.assertTrue(layers)
            self.assertNotIn("RORem", [layer.label for layer in layers])
            held = {"image": weakref.ref(image), "repair": weakref.ref(layers[0])}
            del image, layers
            self.assertEqual(alive(held), [])


class CollectTests(survive.Rig):
    """Item 1: a large run asks for one garbage collection, on the Tk thread, at a quiet moment."""

    def large(self):
        svc, pc = self.service()
        posted = []
        svc.ui_call = posted.append  # Bar.call_soon: the Tk thread runs what is posted
        with patch.object(service_module, "COLLECT_AFTER", 1):
            self.job(svc, "fill", EDIT)
        return svc, pc, posted

    def test_a_large_run_posts_one_collection_to_the_tk_thread(self):
        svc, pc, posted = self.large()
        with patch.object(service_module.gc, "collect") as collect:
            self.look(svc, pc)  # the watcher's thread only posts it
            collect.assert_not_called()
            self.assertEqual(posted, [svc._collect_now])
            posted[0]()  # the Tk thread
            collect.assert_called_once_with()
            self.look(svc, pc)
            self.assertEqual(len(posted), 1)  # once

    def test_not_while_a_job_or_a_keep_runs(self):
        svc, pc, posted = self.large()
        with svc._operation_lock:  # Keep, Discard or a thumbnail switch
            self.look(svc, pc)
        self.assertEqual(posted, [])
        self.look(svc, pc)
        with patch.object(service_module.gc, "collect") as collect, patch.object(svc, "busy", return_value=True):
            posted[0]()  # a job started before the Tk thread got to it: the next quiet look asks again
            collect.assert_not_called()
        self.look(svc, pc)
        self.assertEqual(len(posted), 2)

    def test_a_small_run_or_no_tk_thread_asks_for_nothing(self):
        svc, pc = self.service()
        posted = []
        svc.ui_call = posted.append
        self.job(svc, "fill", EDIT)  # a few bytes
        self.look(svc, pc)
        self.assertEqual(posted, [])
        svc, pc = self.service()
        with patch.object(service_module, "COLLECT_AFTER", 1), patch.object(service_module.gc, "collect") as collect:
            self.job(svc, "fill", EDIT)
            self.look(svc, pc)  # no OpenFill windows: never collected off their thread
            collect.assert_not_called()
        self.assertTrue(svc._collect_due)


class PartRedoTests(survive.Rig):
    """Item 2: Undo of + More's step alone, then Redo, and Undo and Redo of the whole batch."""

    def batch_with_more(self):
        svc, pc = self.service()
        base = list(pc.artist["history"])
        self.job(svc, "fill", EDIT)
        self.job(svc, "fill", EDIT)  # + More
        self.assertEqual(len(svc.layers), 4)
        return svc, pc, base, list(svc.layers), list(svc.state.variations)

    def undo_more(self, svc, pc, layers):
        pc.undo()  # + More's step alone
        self.look(svc, pc)
        self.assertEqual(svc.layers, layers[:2])  # the first ones stay on the card, as before

    def assert_back(self, svc, pc, layers, labels):
        self.assertEqual((svc.layers, svc.state.variations), (layers, labels))
        self.look(svc, pc, 1)
        self.assertEqual(svc.state.snapshot()["moreBlocked"], "")
        self.assertTrue(svc._unchanged_since_job())  # Keep and Discard take the batch's steps back again

    def test_redo_of_more_brings_its_results_back_to_the_card_and_keep_leaves_no_orphans(self):
        svc, pc, base, layers, labels = self.batch_with_more()
        self.undo_more(svc, pc, layers)
        pc.redo()
        self.look(svc, pc, 1)
        self.assertEqual(len(svc.layers), 2)  # one look is not enough
        self.look(svc, pc, 1)
        self.assert_back(svc, pc, layers, labels)
        kept = svc.layers[svc.state.shown]
        svc.keep("selected")
        self.assertEqual(pc.root_names(), ["Generative Fill", "Logos", "Background"])
        self.assertEqual(pc.artist["layers"][0]["id"], kept.id)
        self.assertFalse({layer.id for layer in layers if layer is not kept} & survive.ids_in(pc.artist))
        self.assertEqual(pc.artist["history"], [*base, "Duplicate Layer"])  # one step

    def test_redo_of_more_then_discard_takes_everything(self):
        svc, pc, _base, layers, labels = self.batch_with_more()
        self.undo_more(svc, pc, layers)
        pc.redo()
        self.look(svc, pc)
        self.assert_back(svc, pc, layers, labels)
        svc.keep("none")
        self.assertEqual(pc.root_names(), ["Logos", "Background"])
        self.assertFalse({layer.id for layer in layers} & survive.ids_in(pc.artist))

    def test_undo_and_redo_of_the_whole_batch_brings_all_results_back(self):
        for answer in ("selected", "none"):
            with self.subTest(answer=answer):
                svc, pc, _base, layers, labels = self.batch_with_more()
                self.undo_more(svc, pc, layers)
                pc.undo()  # the first step too: the card ends
                self.look(svc, pc)
                self.assertEqual(svc.layers, [])
                self.assertEqual(svc.state.snapshot()["reviewNote"]["text"], RESULTS_UNDONE)
                pc.redo()
                self.look(svc, pc)
                self.assertEqual(svc.layers, layers[:2])
                pc.redo()
                self.look(svc, pc)
                self.assertEqual((svc.layers, svc.state.variations), (layers, labels))
                self.look(svc, pc, 1)
                self.assertEqual(svc.state.snapshot()["moreBlocked"], "")
                kept = svc.layers[svc.state.shown]
                svc.keep(answer)
                names = ["Generative Fill", "Logos", "Background"] if answer == "selected" else ["Logos", "Background"]
                self.assertEqual(pc.root_names(), names)
                left = survive.ids_in(pc.artist) & {layer.id for layer in layers}
                self.assertEqual(left, {kept.id} if answer == "selected" else set())

    def test_a_result_deleted_by_hand_is_not_brought_back(self):
        svc, pc, _base, layers, _labels = self.batch_with_more()
        pc.run("layer.delete", layer=layers[3].id)
        self.look(svc, pc)
        self.assertEqual(svc.layers, layers[:3])
        self.assertEqual(svc._undone_parts, [])
        self.look(svc, pc, 3)
        self.assertEqual(svc.layers, layers[:3])

    def test_keep_or_discard_forgets_them(self):
        svc, pc, _base, layers, _labels = self.batch_with_more()
        self.undo_more(svc, pc, layers)
        self.assertEqual(len(svc._undone_parts), 1)
        svc.keep("none")
        self.assertEqual(svc._undone_parts, [])


class UndoneNoticeTests(survive.Rig):
    """Item 3: the notice that the results were undone goes when Redo brings the card back."""

    def test_redo_takes_the_notice_back(self):
        svc, pc = self.service()
        self.job(svc, "fill", EDIT)
        pc.undo()
        self.look(svc, pc)
        self.assertEqual(svc.state.snapshot()["reviewNote"], {"seq": 1, "text": RESULTS_UNDONE})
        pc.redo()
        self.look(svc, pc)
        self.assertTrue(svc.layers)
        self.assertEqual(svc.state.snapshot()["reviewNote"], {"seq": 2, "text": ""})

    def workspace(self):
        ws = SimpleNamespace(toast=None, _review_note_seq=None)

        def notice(text):
            ws.toast = SimpleNamespace(text=text)

        def drop(attr):
            setattr(ws, attr, None)

        ws.notice, ws._drop = notice, drop
        return ws

    def test_the_toolbars_drop_the_toast_when_the_card_comes_back(self):
        ws = self.workspace()
        surface = canvas_bar.Workspace._review_ended
        surface(ws, {"reviewNote": {"seq": 0, "text": ""}})
        surface(ws, {"reviewNote": {"seq": 1, "text": RESULTS_UNDONE}})
        self.assertEqual(ws.toast.text, RESULTS_UNDONE)
        surface(ws, {"reviewNote": {"seq": 1, "text": RESULTS_UNDONE}})
        self.assertEqual(ws.toast.text, RESULTS_UNDONE)  # said once, still showing
        surface(ws, {"reviewNote": {"seq": 2, "text": ""}})
        self.assertIsNone(ws.toast)

    def test_another_toast_is_left_alone(self):
        ws = self.workspace()
        surface = canvas_bar.Workspace._review_ended
        surface(ws, {"reviewNote": {"seq": 0, "text": ""}})
        surface(ws, {"reviewNote": {"seq": 1, "text": RESULTS_UNDONE}})
        ws.notice("Wait for the current job to finish.")
        surface(ws, {"reviewNote": {"seq": 2, "text": ""}})
        self.assertEqual(ws.toast.text, "Wait for the current job to finish.")


class MadeStaysTests(unittest.TestCase):
    """Item 3: Generate's line that a changed new picture stays open goes once that picture is closed."""

    @staticmethod
    def view(*names):
        return {"session": {"active": 0, "documents": [{"index": i, "name": name} for i, name in enumerate(names)]}}

    def discarded(self):
        svc = change.new_picture(change.service())
        svc.bridge.document(svc.image).step("Brush Tool")  # the artist painted in it
        self.assertEqual(svc.keep("none"), MADE_STAYS)
        self.assertTrue(svc.state.snapshot()["madeStays"])
        return svc

    def test_it_holds_while_the_picture_is_open(self):
        svc = self.discarded()
        for _ in range(3):
            svc.follow_results(self.view("photo.png", "Generate.png"))
        self.assertTrue(svc.state.snapshot()["madeStays"])

    def test_it_goes_once_the_picture_is_closed(self):
        svc = self.discarded()
        svc.follow_results(self.view("photo.png"))
        self.assertTrue(svc.state.snapshot()["madeStays"])  # one look is not enough
        svc.follow_results(self.view("photo.png"))
        self.assertFalse(svc.state.snapshot()["madeStays"])

    def test_a_tab_that_moved_is_still_the_picture(self):
        svc = self.discarded()
        for _ in range(3):
            svc.follow_results(self.view("Generate.png"))  # the tab before it was closed
        self.assertTrue(svc.state.snapshot()["madeStays"])

    def test_a_run_clears_it(self):
        svc = self.discarded()
        change.new_picture(svc)
        self.assertFalse(svc.state.snapshot()["madeStays"])

    def test_the_line_goes_from_the_tool_card(self):
        line = {"text": MADE_STAYS, "tool": "generate"}
        ws = SimpleNamespace(told=line, last_layout="x")
        canvas_bar.Workspace._made_line(ws, {"madeStays": True})
        self.assertIs(ws.told, line)
        canvas_bar.Workspace._made_line(ws, {"madeStays": False})
        self.assertIsNone(ws.told)
        other = {"text": "2 pictures made.", "tool": "generate"}
        ws.told = other
        canvas_bar.Workspace._made_line(ws, {"madeStays": False})
        self.assertIs(ws.told, other)


if __name__ == "__main__":
    unittest.main()
