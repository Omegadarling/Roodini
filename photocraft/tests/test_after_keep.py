# SPDX-License-Identifier: Apache-2.0
"""0.57, after Keep: the marking the run used is gone, one Undo takes both back, and the picture can be read for a file of
its own.

After a Keep the old selection used to stay, and the next edit went into it: a meadow into the strip where the leash had been, a
volcano onto the cat's face. The real Service and bridge run on the in-memory PhotoCraft of test_r1_results, which here also has
a selection, kept in its History as PhotoCraft does."""

import copy
import itertools
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "tests"), str(ROOT.parent / "gimp-roodini")]

import test_r1_results as results  # noqa: E402
from roodini_photocraft import added, canvas_dropdown, service  # noqa: E402
from roodini_photocraft import bridge as bridge_module  # noqa: E402
from roodini_photocraft.after_keep import Kept  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.made_with import REMOVED, Step  # noqa: E402
from roodini_photocraft.selection import SELECT_AND_MASK  # noqa: E402

from roodini.remote_models import FLUX3_KLEIN_ID, QWEN21_LIGHTNING_ID, ROREM_ID  # noqa: E402

MARK, OTHER = [4, 4, 8, 8], [10, 6, 5, 5]
ONE = {**results.REMOVAL, "variations": 1}


class Editor(results.Editor):
    """With a selection for each picture: a rectangle, or None. Changing it is a step of the History."""

    def __init__(self, *args, **options):
        self.depth, self.mode, self.pixels = 8, "RGB", None
        super().__init__(*args, **options)

    def _step(self, doc, label):
        before = len(doc["states"])
        super()._step(doc, label)
        doc["marks"] = [*doc.get("marks", [])[:before], doc.get("mark")][-len(doc["states"]):]  # a full History drops its oldest

    def _restore(self, doc, state):
        super()._restore(doc, state)
        if state in doc["states"]:
            doc["mark"] = doc["marks"][doc["states"].index(state)]

    def call(self, method, **p):
        found = self._call(method, **p)
        if method == "ui.inspect":
            for tab, doc in zip(found["session"]["documents"], self.docs, strict=True):
                tab["dirty"] = doc["revision"] != doc.get("saved", 1)
        return found

    def _inspect(self, doc):
        mark = doc.get("mark")
        return {**super()._inspect(doc), "hasSelection": mark is not None, "selectionBounds": mark, "mode": self.mode,
                "depth": self.depth, "resolution": 300.0}

    def select(self, mark, name="Rectangular Marquee"):
        self.artist["mark"] = mark
        self._step(self.artist, name)

    def undo(self, doc=None):
        doc = doc or self.artist
        super().undo(doc)
        doc["mark"] = doc["marks"][len(doc["states"]) - 1]

    def _call(self, method, **p):
        if method == "app.save":
            self.log.append((method, p))
            picture = self.pixels or Image.new("RGBA", results.SIZE, (200, 40, 40, 255))
            picture.save(self.exchange / p["path"])
            return {}
        return super().call(method, **p)

    def run(self, command, **p):
        doc = self.docs[self.active]
        if command in ("select.deselect", "select.all"):
            self.log.append((command, p))
            if command == "select.deselect" and doc.get("mark") is None:
                raise ControlError("engine.execute: command `select.deselect` is not available right now")
            doc["mark"] = None if command == "select.deselect" else [0, 0, *results.SIZE]
            self._step(doc, "Deselect" if command == "select.deselect" else "Select All")
            return {}
        if command == "image.duplicate":
            self.log.append((command, p))
            new = self._new_doc(p["name"], results.SIZE, [copy.deepcopy(results.pixel(next(self.ids), "Merged"))])
            self._step(new, "Duplicate")
            return {}
        if command == "history.newSnapshot":
            made = super().run(command, **p)
            doc.setdefault("snap marks", {})[made["snapshot"]] = doc.get("mark")
            return made
        if command == "history.selectSnapshot":
            self.log.append((command, p))
            name, state = doc["snaps"][p["snapshot"]]
            results.Editor._restore(self, doc, state)
            doc["mark"] = doc["snap marks"][p["snapshot"]]
            self._step(doc, name)
            return {}
        if command == "history.deleteState":
            made = super().run(command, **p)
            doc["marks"] = doc["marks"][: len(doc["states"])]
            doc["mark"] = doc["marks"][-1]
            return made
        return super().run(command, **p)


class Rig(results.Rig):
    def setUp(self):
        super().setUp()
        patched = patch.object(results, "Editor", Editor)
        patched.start()
        self.addCleanup(patched.stop)

    def made(self, kind="fill", params=ONE, mark=MARK):
        """The results of a job wait that was run with ``mark`` selected."""
        svc, pc = self.service()
        if mark is not None:
            pc.select(mark)
        self.job(svc, kind, params)
        if kind == "fill" and mark is not None:  # the test's App reads nothing: what a real one's read leaves
            chosen = Image.new("L", results.SIZE)
            chosen.paste(255, (mark[0], mark[1], mark[0] + mark[2], mark[1] + mark[3]))
            svc._batch.update(selection=chosen, whole=False)
        return svc, pc


class TheMarkingGoes(Rig):
    def test_with_every_keep_and_one_undo_takes_both_back(self):
        for what, kind, params, keep in (
            ("a removal", "fill", ONE, "selected"), ("one of three", "fill", results.REMOVAL, "selected"),
            ("all of three", "fill", results.REMOVAL, "all"), ("an edit", "fill", results.EDIT, "selected"),
            ("a picture into the marking", "generate", results.GENERATE, "selected"),
        ):
            with self.subTest(what):
                svc, pc = self.made(kind, params)
                before = list(pc.artist["history"])
                self.assertEqual((before[-1], pc.artist["mark"]), ("Duplicate Layer", MARK))
                svc.keep(keep)
                self.assertIsNone(pc.artist["mark"])
                self.assertEqual(len(pc.artist["history"]), len(before), pc.artist["history"])
                self.assertNotIn("Deselect", pc.artist["history"])
                self.assertEqual(len(pc.artist["layers"]), 3)
                pc.undo()
                self.assertEqual((pc.artist["mark"], pc.root_names()), (MARK, ["Logos", "Background"]))

    def test_not_with_discard(self):
        svc, pc = self.made()
        svc.keep("none")
        self.assertEqual((pc.artist["mark"], pc.commands("select.deselect")), (MARK, []))

    def test_a_new_one_of_the_artists_stays(self):
        for mark in (OTHER, MARK):  # also one that happens to lie at the very same place
            with self.subTest(mark):
                svc, pc = self.made()
                pc.select(mark)
                svc.keep("selected")
                self.assertEqual((pc.artist["mark"], pc.commands("select.deselect")), (mark, []))

    def test_and_one_that_was_made_while_the_run_worked(self):
        """The next thing is selected meanwhile: Keep took that for the marking of the run, and it was gone."""
        stage = results.App._stage
        for what, kind, params, mark in (("a removal", "fill", ONE, MARK), ("one of three", "fill", results.REMOVAL, MARK),
                                         ("a picture into the marking", "generate", results.GENERATE, MARK),
                                         ("a picture without one", "generate", results.GENERATE, None)):
            with self.subTest(what), patch.object(results.App, "_stage", autospec=True) as staged:
                staged.side_effect = lambda app, *args: (app.bridge.client.select(OTHER, "Lasso"), stage(app, *args))[1]
                svc, pc = self.made(kind, params, mark)
                svc.keep("selected")
                self.assertEqual((pc.artist["mark"], pc.commands("select.deselect")), (OTHER, []))

    def test_but_not_one_that_the_run_read(self):
        """A run begins, waits for the engine, and only then reads what is selected."""
        stage = results.App._stage

        def read(app, image, *args):
            app.bridge.client.select(MARK, "Lasso")
            image.read = list(app.bridge.client.artist["history"]), 0
            return stage(app, image, *args)

        with patch.object(results.App, "_stage", read):
            svc, pc = self.made(mark=None)
        svc.keep("selected")
        self.assertIsNone(pc.artist["mark"])

    def test_and_one_from_before_more_results_or_before_bring_back(self):
        svc, pc = self.made()
        pc.select(OTHER)
        self.job(svc, "fill", ONE)
        self.assertEqual(len(svc.layers), 2)
        svc.keep("selected")
        self.assertEqual(pc.artist["mark"], OTHER)
        svc, pc = self.made()
        svc.keep("none")
        pc.select(OTHER)
        svc.bring_back()
        svc.keep("selected")
        self.assertEqual(pc.artist["mark"], OTHER)

    def test_and_one_made_before_results_that_were_never_in_the_picture_came_back(self):
        """Discard on the card that asks where the results should go, then Bring back."""
        for mark, left in ((OTHER, OTHER), (None, None)):
            with self.subTest(mark):
                svc, pc = self.service()
                pc.select(MARK)
                image = svc.bridge.active_image()
                image.read = list(pc.artist["history"]), 0
                layers = svc.app._stage(image, 1, "Object Removal")
                if mark is not None:
                    pc.select(mark)
                svc._set_aside_held(image, layers, ONE)
                image.pending = []
                svc.bring_back()
                svc.keep("selected")
                self.assertEqual(pc.artist["mark"], left)

    def run_that_reads(self, before, during, kind="fill", params=ONE):
        """The results of a job that read what is selected, as a real one does. ``before`` and ``during``: what the artist does
        until then, and while it works."""
        svc, pc = self.service()
        before(pc)
        stage = results.App._stage

        def staged(app, image, *args):
            def mask(*_):
                rel = app.bridge._file("mask")
                Image.new("L", results.SIZE, 255).save(pc.exchange / rel)
                return rel

            with patch.object(app.bridge, "_save_selection", mask):
                self.assertTrue(app.bridge.capture_selection(image))
            during(pc)
            return stage(app, image, *args)

        with patch.object(results.App, "_stage", staged):
            self.job(svc, kind, params)
        return svc, pc

    def test_nor_one_that_has_the_same_name_in_the_history(self):
        """Undone and drawn elsewhere with the same tool, or one more stroke of the brush in a History full of them."""
        def one(pc):
            pc.select(MARK, "Selection Brush")

        def many(pc):
            pc.cap = 5
            for _ in range(8):
                one(pc)

        def other(pc):
            pc.select(OTHER, "Selection Brush")

        for what, before, during in (("undone first", one, lambda pc: (pc.undo(), other(pc))), ("a full History", many, other)):
            for kind, params in (("fill", ONE), ("generate", results.GENERATE)):
                with self.subTest(what, kind=kind), patch.object(results.Service, "_ask", return_value="add"):
                    svc, pc = self.run_that_reads(before, during, kind, params)
                    self.assertIsNotNone(bridge_module.history_steps(svc._batch["began"], pc.artist["history"]))
                    svc.keep("selected")
                    self.assertEqual((pc.artist["mark"], pc.commands("select.deselect")), (OTHER, []))
            with self.subTest(what, then="the same one"):
                svc, pc = self.run_that_reads(before, lambda pc: None)
                svc.keep("selected")
                self.assertIsNone(pc.artist["mark"])

    def test_it_goes_although_an_earlier_step_was_undone_or_the_picture_was_cropped(self):
        def stroke(pc):
            pc.select(MARK)
            pc._step(pc.artist, "Brush")

        def crop(pc):
            pc.artist.update(width=results.SIZE[0] - 2, mark=[2, 4, 8, 8])
            pc._step(pc.artist, "Crop")

        for kind, params in (("fill", ONE), ("generate", results.GENERATE)):
            with self.subTest(kind), patch.object(results.Service, "_ask", return_value="add"):
                svc, pc = self.run_that_reads(stroke, lambda pc: pc.undo(), kind, params)
                svc.keep("selected")
                self.assertIsNone(pc.artist["mark"])
                svc, pc = self.run_that_reads(stroke, lambda pc: None, kind, params)
                crop(pc)
                svc.keep("selected")
                self.assertIsNone(pc.artist["mark"])

    def test_after_a_change_of_the_picture_it_is_the_same_still(self):
        """A stroke of the artist's since: Keep works by layer then, and takes no step of theirs along."""
        svc, pc = self.made(params=results.REMOVAL)
        pc._step(pc.artist, "Brush")
        svc.keep("selected")
        self.assertIsNone(pc.artist["mark"])
        self.assertEqual(pc.artist["history"][-2:], ["Brush", "Keep result"])
        svc, pc = self.made()  # one result: there is nothing to tidy, so the Deselect is a step of its own
        pc._step(pc.artist, "Brush")
        svc.keep("selected")
        self.assertEqual((pc.artist["mark"], pc.artist["history"][-2:]), (None, ["Brush", "Deselect"]))

    def test_what_the_run_did_not_use_stays(self):
        svc, pc = self.made("generate", {**results.GENERATE, "wholePicture": True})
        svc.keep("selected")
        self.assertEqual(pc.artist["mark"], MARK)
        svc, pc = self.made()
        svc._batch["whole"] = True  # a paid service that changed the whole picture by an instruction
        svc.keep("selected")
        self.assertEqual(pc.artist["mark"], MARK)
        svc, pc = self.made("expand", {"left": 8, "variations": 1})
        svc.keep("selected")
        self.assertEqual(pc.commands("select.deselect"), [])

    def test_the_outline_of_selections_is_back_before_it(self):
        """Live on PhotoCraft 0.25: without a selection it refuses to show the outline again, which stayed off for good."""
        svc, pc = self.made(params=results.REMOVAL)
        seen = []
        svc.uncover = Mock(restore=lambda: seen.append(pc.artist["mark"]))
        svc.keep("selected")
        self.assertEqual((seen[0], pc.artist["mark"]), (MARK, None))

    def test_a_photocraft_that_refuses_costs_no_keep(self):
        svc, pc = self.made()
        with patch.object(svc.bridge, "unmark", side_effect=ControlError("a dialog is open")):
            self.assertEqual(svc.keep("selected"), "")
        self.assertEqual((svc.layers, pc.root_names()[0]), ([], "Object Removal · RORem"))

    def test_what_was_taken_out_still_comes_back(self):
        svc, pc = self.made(params=results.REMOVAL)
        svc.keep("selected")
        self.assertEqual(svc.aside_count(), 2)
        svc.bring_back()
        self.assertEqual((len(svc.layers), pc.artist["mark"]), (2, None))

    def test_a_look_at_the_original_knows_which_one_was_kept(self):
        """Brought back, the others lie over it: Hold has to switch it off as well (peek)."""
        svc, pc = self.made(params=results.REMOVAL)
        kept = []
        for _ in range(2):
            svc.keep("selected")
            kept += svc.last_keep.results
            svc.bring_back()
            self.assertEqual(sorted(svc._batch_of()["beneath"]), sorted(kept))
            self.assertLessEqual({*kept}, {row["id"] for row, _, _ in pc.rows(pc.artist["layers"])})
        svc.keep("none")  # and after a Discard still
        svc.bring_back()
        self.assertEqual(sorted(svc._batch_of()["beneath"]), sorted(kept))


class WhatBecomesOfAKeep(Rig):
    """The line after a Keep must not go on saying what is no longer so (after_keep.Kept)."""

    def setUp(self):
        super().setUp()
        self.file = self.profile / "Lake.jpg"
        self.file.write_bytes(b"a photo")

    def kept(self, kind="fill", params=results.REMOVAL, which="selected"):
        svc, pc = self.service()
        pc.artist["path"] = str(self.file)
        pc.select(MARK)
        self.job(svc, kind, params)
        svc.keep(which)
        self.look(svc, pc)
        return svc, pc

    def look(self, svc, pc):
        svc._follow_look(pc.call("ui.inspect"))
        return svc.last_keep.undone, svc.last_keep.saved

    def save(self, pc, path=None):
        """Ctrl+S."""
        path = Path(path or self.file)
        path.write_bytes(b"the new version")
        pc.artist.update(path=str(path), name=path.name if path != self.file else pc.artist["name"], saved=pc.artist["revision"])

    def test_undo_and_redo(self):
        for which in ("selected", "all"):
            with self.subTest(which):
                svc, pc = self.kept(which=which)
                self.assertEqual(self.look(svc, pc), (False, ""))
                before = {key: copy.deepcopy(pc.artist[key]) for key in ("history", "states", "layers", "marks", "mark")}
                pc.undo()
                self.assertEqual(self.look(svc, pc), (True, ""))
                pc.artist.update(before)  # Redo
                self.assertEqual(self.look(svc, pc), (False, ""))
                pc._step(pc.artist, "Brush")
                self.assertEqual(self.look(svc, pc), (False, ""))
                pc.undo()
                pc.undo()
                pc._step(pc.artist, "Brush")  # something else instead of the Keep
                self.assertEqual(self.look(svc, pc), (True, ""))

    def test_one_with_the_photo_and_saved_into_it(self):
        """Flatten Image and Ctrl+S wrote the picture into Lake.jpg, and the line still said "not changed"."""
        svc, pc = self.kept()
        pc.artist["layers"] = [results.pixel(77, "Background")]
        pc._step(pc.artist, "Flatten Image")
        self.assertEqual(self.look(svc, pc), (False, ""), "it is in the picture still")
        self.save(pc)
        self.assertEqual(self.look(svc, pc), (False, "Lake.jpg"))
        pc._step(pc.artist, "Brush")
        self.assertEqual(self.look(svc, pc), (False, "Lake.jpg"))

    def test_saved_from_another_picture_or_without_a_change_of_the_file(self):
        svc, pc = self.kept()
        pc.artist["saved"] = pc.artist["revision"]  # not changed, says PhotoCraft, and the file is as it was
        self.assertEqual(self.look(svc, pc), (False, ""))
        self.save(pc)
        pc._step(pc._new_doc("other.jpg", results.SIZE, [results.pixel(78, "Background")]), "Open")
        self.assertEqual(self.look(svc, pc), (False, "Lake.jpg"))

    def test_revert(self):
        svc, pc = self.kept()
        pc.artist["layers"] = [results.pixel(77, "Background")]
        pc._step(pc.artist, "Revert")
        pc.artist["saved"] = pc.artist["revision"]
        self.assertEqual(self.look(svc, pc), (True, ""))

    def test_another_picture_of_that_name_says_nothing_about_it(self):
        svc, pc = self.kept()
        pc._step(pc._new_doc(pc.artist["name"], results.SIZE, [results.pixel(79, "Background")], path="C:/other/photo.pcraft"), "Open")
        self.assertEqual(self.look(svc, pc), (False, ""))

    def test_a_full_history_loses_the_keep_and_the_keep_stands(self):
        svc, pc = self.kept()
        pc.cap = 5
        for _ in range(9):
            pc._step(pc.artist, "Brush")
        self.assertEqual(self.look(svc, pc), (False, ""))

    def test_a_file_that_was_written_while_the_results_waited(self):
        svc, pc = self.service()
        pc.artist["path"] = str(self.file)
        self.job(svc, "fill", results.REMOVAL)
        self.save(pc)
        svc.keep("selected")
        self.assertFalse(svc.last_keep.untouched)
        self.assertTrue(self.kept()[0].last_keep.untouched)

    def test_a_new_picture_of_generates_is_a_keep_too(self):
        """It was not noted: the line named the picture kept before, and was not to be seen."""
        svc, _pc = self.made("generate", {**results.GENERATE, "variations": 1}, None)
        svc.last_keep = Kept("photo.jpg")  # the one before, in another picture
        made = svc._made_picture = svc.image  # as if Generate had opened it
        svc.keep("selected")
        self.assertEqual((svc.last_keep.name, svc.pictures.find(made).keep), (made.name, svc.last_keep))

    def test_a_picture_that_cannot_be_read_then_costs_no_keep(self):
        svc, pc = self.service()
        self.job(svc, "fill", ONE)
        with patch.object(svc, "_rows_of", side_effect=ControlError("a dialog is open")):
            svc.keep("selected")
        self.assertEqual((svc.layers, self.look(svc, pc)), ([], (False, "")))


class ChangeThisOne(Rig):
    """It selects the whole picture for its Edit, and used to leave it selected: Generate then filled "only the selection"."""

    def changed(self):
        svc, pc = self.made("generate", results.GENERATE, None)
        svc.change_this_one()
        self.assertEqual(pc.artist["mark"], [0, 0, *results.SIZE])
        return svc, pc

    def test_it_goes_when_the_artist_leaves_edit_without_one(self):
        svc, pc = self.changed()
        svc.leave_marking()
        self.assertIsNone(pc.artist["mark"])
        svc.leave_marking()
        self.assertEqual(len(pc.commands("select.deselect")), 1)

    def test_it_goes_as_well_after_an_edit_that_was_discarded(self):
        """The run and its Discard leave steps in the History, so the whole picture stayed selected, with the green Remove lit."""
        svc, pc = self.changed()
        for _ in range(2):
            self.job(svc, "fill", results.EDIT)
            svc.keep("none")
        self.assertEqual(pc.artist["mark"], [0, 0, *results.SIZE])
        self.assertGreater(len(pc.artist["history"]), len(svc._job_base))
        svc.leave_marking()
        self.assertIsNone(pc.artist["mark"])

    def test_but_not_where_something_of_the_artists_came_between(self):
        for what in ("a selection before the edit", "one while its results wait", "one after them"):
            with self.subTest(what):
                svc, pc = self.changed()
                if what == "a selection before the edit":
                    pc.select(OTHER)
                self.job(svc, "fill", results.EDIT)
                if what == "one while its results wait":
                    pc.select(OTHER)
                svc.keep("none")
                if what == "one after them":
                    pc.select(OTHER)
                svc.leave_marking()
                self.assertEqual(pc.artist["mark"], OTHER)

    def test_asked_at_a_bad_moment_it_goes_the_next_time(self):
        svc, pc = self.changed()
        with svc._operation_lock:
            svc.leave_marking()
        self.assertIsNotNone(pc.artist["mark"])
        svc.leave_marking()
        self.assertIsNone(pc.artist["mark"])

    def test_not_once_the_artist_has_made_one_of_their_own(self):
        svc, pc = self.changed()
        pc.select(OTHER)
        svc.leave_marking()
        self.assertEqual(pc.artist["mark"], OTHER)

    def test_nor_while_something_runs_or_waits(self):
        svc, pc = self.changed()
        with svc._operation_lock:
            svc.leave_marking()
        svc, pc = self.changed()
        self.job(svc, "fill", results.EDIT)
        svc.leave_marking()
        self.assertEqual(pc.artist["mark"], [0, 0, *results.SIZE])


class AFileOfItsOwn(Rig):
    """Service.read_picture and picture_again, which the card Save a picture uses."""

    def test_the_picture_as_it_is_seen(self):
        svc, pc = self.made(params=results.REMOVAL)
        svc.keep("selected")
        pc.pixels = Image.new("RGBA", results.SIZE, (1, 2, 3, 255))
        read = len(pc.commands("image.duplicate"))  # by the removal, for the shape of what was marked
        left = set((self.profile / "exchange").iterdir())
        ready = svc.read_picture()
        self.assertEqual((ready.name, ready.image.getpixel((0, 0)), ready.photo, ready.steps, ready.made, ready.touched, ready.dpi,
                          ready.see_through),
                         ("photo.pcraft", (1, 2, 3, 255), Path("C:/art/photo.pcraft"), (Step(REMOVED, "RORem"),), False, True, 300.0,
                          False))
        self.assertEqual((len(pc.docs), pc.active, set((self.profile / "exchange").iterdir())), (1, 0, left))
        self.assertEqual(pc.commands("image.duplicate")[read:], [{"name": "Roodini export", "mergedOnly": True}])

    def test_what_stands_in_the_way_is_said(self):
        svc, pc = self.made()
        with self.assertRaisesRegex(RuntimeError, "Keep or discard"):
            svc.read_picture()
        svc.keep("selected")
        read = len(pc.commands("image.duplicate"))
        for depth, mode, word in ((16, "RGB", "16 bits"), (8, "CMYK", "CMYK")):
            pc.depth, pc.mode = depth, mode
            with self.assertRaisesRegex(RuntimeError, word):
                svc.read_picture()
        self.assertEqual(len(pc.commands("image.duplicate")), read, "and nothing was read")
        pc.depth, pc.mode = 8, "RGB"
        with patch.object(svc, "_dialog_open", return_value=True), self.assertRaisesRegex(RuntimeError, "dialog"):
            svc.read_picture()
        self.assertFalse(svc._operation_lock.locked())

    def test_a_picture_that_generate_made(self):
        pictures = [results.pixel(3, "Generate: a fox · FLUX 3")]
        for layers, wanted in ((pictures, True), ([results.pixel(5, "Object Removal · RORem"), *pictures], True),
                               ([results.pixel(5, "Layer 1"), *pictures], False), (results.artist_layers(), False),
                               ([*pictures, results.pixel(4, "Background")], False)):
            with self.subTest([row["name"] for row in layers]):
                svc, _pc = self.service(copy.deepcopy(layers))
                self.assertIs(svc.read_picture().made, wanted)

    def test_it_is_read_again_only_when_it_changed(self):
        svc, pc = self.made()
        svc.keep("selected")
        ready = svc.read_picture()
        self.assertIs(svc.picture_again(ready), ready)
        pc.select(OTHER)  # that changes nothing of the picture
        self.assertIs(svc.picture_again(ready), ready)
        pc._step(pc.artist, "Brush")
        pc.pixels = Image.new("RGBA", results.SIZE, (9, 9, 9, 255))
        self.assertEqual(svc.picture_again(ready).image.getpixel((0, 0)), (9, 9, 9, 255))

    def test_names_in_the_history_do_not_hide_a_change(self):
        """The file had the stroke that was undone and painted again, and none of those painted since in a full History."""
        def nothing(_pc):
            pass

        def brush(pc, times=1):
            for _ in range(times):
                pc._step(pc.artist, "Brush")

        def fill(pc):
            pc.cap = 5
            brush(pc, 9)

        for what, first, then in (("undone and painted again", nothing, lambda pc: (pc.undo(), brush(pc))),
                                  ("one more in a full History", fill, brush),
                                  ("Select and Mask made a layer", nothing, lambda pc: pc.select(None, SELECT_AND_MASK))):
            with self.subTest(what):
                svc, pc = self.made()
                svc.keep("selected")
                brush(pc)
                first(pc)
                ready = svc.read_picture()
                self.assertIs(svc.picture_again(ready), ready)
                then(pc)
                pc.pixels = Image.new("RGBA", results.SIZE, (9, 9, 9, 255))
                self.assertEqual(svc.picture_again(ready).image.getpixel((0, 0)), (9, 9, 9, 255))

    def test_what_was_painted_since_is_never_left_out_without_a_word(self):
        """A pick of Select ran, and "Saved" was said of a file without the last stroke."""
        svc, pc = self.made()
        svc.keep("selected")
        ready = svc.read_picture()
        pick, dialog = patch.object(svc, "busy", return_value=True), patch.object(svc, "_dialog_open", return_value=True)
        for what in (pick, dialog):
            with what:
                self.assertIs(svc.picture_again(ready), ready, "nothing has changed, so nothing has to wait")
        pc._step(pc.artist, "Brush")
        pc.pixels = Image.new("RGBA", results.SIZE, (9, 9, 9, 255))
        for what, words in ((pick, service.BRING_WAIT), (dialog, service.DIALOG_FIRST)):
            with what, self.assertRaises(RuntimeError) as told:
                svc.picture_again(ready)
            self.assertEqual(str(told.exception), words)
        self.assertEqual(svc.picture_again(ready).image.getpixel((0, 0)), (9, 9, 9, 255))

    def test_a_photocraft_that_is_gone_costs_no_picture(self):
        """What was read is saved, and it is known that it may not be the newest."""
        svc, pc = self.made()
        svc.keep("selected")
        ready = svc.read_picture()
        self.assertFalse(ready.unsure)

        def as_read():
            again = svc.picture_again(ready)
            self.assertEqual((again.image, again.unsure), (ready.image, True))
            return again

        svc.watcher = SimpleNamespace(snapshot=lambda: {"connected": False})
        again = as_read()
        svc.watcher = None
        self.assertFalse(svc.picture_again(again).unsure, "it answers again, and nothing has changed")
        pc._step(pc.artist, "Brush")
        for snapshot in ({"connected": False}, {"connected": True, "waiting": True}):
            svc.watcher = SimpleNamespace(snapshot=lambda now=snapshot: now)
            as_read()
        svc.watcher = None
        with patch.object(svc.client, "run", side_effect=ControlError("lost the connection")):
            as_read()
        pc._step(pc._new_doc("other.jpg", results.SIZE, [results.pixel(77, "Background")]), "Open")
        pc.close(pc.docs[0])
        as_read()

    def test_another_picture_in_front_is_in_front_again(self):
        svc, pc = self.made()
        svc.keep("selected")
        ready = svc.read_picture()
        pc._step(pc.artist, "Brush")
        other = pc._new_doc("other.jpg", results.SIZE, [results.pixel(77, "Background")], path="C:/art/other.jpg")
        pc._step(other, "Open")
        again = svc.picture_again(ready)
        self.assertEqual((again.name, pc.docs[pc.active]["name"], len(pc.docs)), ("photo.pcraft", "other.jpg", 2))


class WhatIsKnownOfTheResults(Rig):
    """What was found out about the results holds for the card as it is now."""

    def looked(self, svc, *missing):
        """``added.Look`` has found the plant to be missing in these of the results on the card."""
        for number, layer in enumerate(svc.layers, 1):
            layer.found = added.Found("plant", number in missing, False, False)
        added.Look(svc, svc.image, added.Wish("plant", False, "plant"))._say([])

    def said(self, svc):
        now = svc.state.snapshot()
        self.assertEqual([note["text"] for note in now["notes"]], list(now["notices"]))
        return list(now["notices"])

    def test_the_line_names_the_results_that_were_brought_back(self):
        """It said "missing in results 2 and 3" beside a card with the results 1 and 2."""
        for missing, before, after in (((2, 3), "results 2 and 3", ["The plant is missing in results 1 and 2."]),
                                       ((3,), "result 3", ["The plant is missing in result 2."]),
                                       ((1,), "result 1", []), ((1, 2, 3), "", [])):
            with self.subTest(missing=missing):
                svc, _pc = self.made(params=results.REMOVAL)
                svc._noted("Not right?", "info")
                self.looked(svc, *missing)
                self.assertEqual(self.said(svc)[1:], [f"The plant is missing in {before}."] if before else [])
                svc.keep("selected")
                svc.bring_back()
                self.assertEqual(self.said(svc), ["Not right?", *after])

    def test_and_those_that_an_undo_or_the_artist_left(self):
        svc, pc = self.made(params=results.REMOVAL)
        self.looked(svc, 3)
        self.job(svc, "fill", results.REMOVAL)
        svc.state.notes.clear()  # as + More does (Service._start)
        svc.state.notices.clear()
        self.looked(svc, 3, 5)
        more = {key: copy.deepcopy(pc.artist[key]) for key in ("history", "states", "layers", "marks", "mark")}
        pc.undo()
        svc._follow_now()
        self.assertEqual((len(svc.layers), self.said(svc)), (3, ["The plant is missing in result 3."]))
        pc.artist.update(more)  # Redo
        for _ in range(2):
            svc._look_for_part_redo(pc.call("ui.inspect"))
        self.assertEqual((len(svc.layers), self.said(svc)), (6, ["The plant is missing in results 3 and 5."]))
        pc.run("layer.delete", layer=svc.layers[0].id)
        svc._follow_now()
        self.assertEqual(self.said(svc), ["The plant is missing in results 2 and 4."])

    def test_so_does_the_line_about_a_new_picture(self):
        svc, _pc = self.made(params=results.REMOVAL)
        for number, layer in enumerate(svc.layers, 1):
            layer.found = added.OfWhole(number == 3)
        added.WholeLook(svc, svc.image)._say([])
        self.assertEqual(self.said(svc), ["Result 3 is a new picture, not your photo."])
        svc.keep("selected")
        svc.bring_back()
        self.assertEqual(self.said(svc), ["Result 2 is a new picture, not your photo."])

    def test_a_line_of_an_earlier_run_is_not_said_again(self):
        svc, _pc = self.made(params=results.REMOVAL)
        self.looked(svc, 3)
        svc.layers = []  # the next run begins: none has it, which may be the word
        added.Look(svc, svc.image, added.Wish("plant", False, "plant"))._say([])
        self.assertIsNone(svc._added_said)

    def test_another_try_goes_on_from_the_size_of_the_selection(self):
        """A second "Another try" for a tiny one took a method for large ones: + More had forgotten the share."""
        svc, _pc = self.made()
        svc._removal_share = 0.004  # as Automatic found it for the first ones
        offers = [("FLUX 3 Klein", FLUX3_KLEIN_ID, False), ("Qwen", QWEN21_LIGHTNING_ID, False), ("RORem", ROREM_ID, True)]
        for _ in range(2):
            self.assertEqual(canvas_dropdown.next_method(svc, offers)[1], QWEN21_LIGHTNING_ID)
            self.job(svc, "fill", ONE)
        svc.keep("none")
        self.job(svc, "fill", ONE)
        self.assertIsNone(svc._removal_share)


class WhereThePhotoLies(unittest.TestCase):
    """PhotoCraft names no file for a picture that Roodini opened for the person (Open a photo of mine)."""

    def test_roodini_remembers_it(self):
        bridge = bridge_module.PhotoCraftBridge.__new__(bridge_module.PhotoCraftBridge)
        ids = itertools.count(1)
        tabs, layers = [], {}

        def opened(name):
            tabs.append({"index": len(tabs), "name": name, "path": None})
            layers[len(tabs) - 1] = [{"id": next(ids), "name": "Background"}]

        bridge._photos, bridge.client = [], Mock()
        bridge.client.run.side_effect = lambda _command, document: {"layers": layers[document]}
        bridge.session = lambda: {"active": len(tabs) - 1, "documents": tabs}
        opened("robin.jpg")
        bridge._remember_photo(Path("D:/stick/robin.jpg"))
        opened("robin.jpg")  # another one of that name, which came by another way
        found = [bridge.photo_file(tabs[i], {"layers": [{"id": 99}, *layers[i]]}) for i in (0, 1)]
        self.assertEqual(found, [Path("D:/stick/robin.jpg"), None])
        self.assertEqual(bridge.photo_file({"path": "C:\\Pictures\\robin.psd"}, {"layers": layers[0]}), Path("C:/Pictures/robin.psd"))
        bridge._remember_photo(Path("D:/stick/owl.jpg"))  # the tab in front is another picture: nothing is noted
        self.assertEqual(len(bridge._photos), 1)


if __name__ == "__main__":
    unittest.main()
