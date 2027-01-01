# SPDX-License-Identifier: Apache-2.0
"""0.57: what is saved, and what is said about it. Whoever reads "you can press Don't Save" and does so must lose nothing; a name
Roodini proposes can be saved; and a file that somebody passes on shows nothing but the picture."""

import io
import os
import struct
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

try:
    import tkinter  # noqa: F401
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "tests"), str(ROOT.parent / "gimp-roodini")]

import test_after_keep as after  # noqa: E402
import test_canvas_save as saving  # noqa: E402
import test_r1_results as results  # noqa: E402
import test_save_picture as files  # noqa: E402
import test_v57_seams_the_photo as seams  # noqa: E402
from PIL import ExifTags, Image  # noqa: E402
from roodini_photocraft import after_keep, canvas_save, layer_steps, save_picture  # noqa: E402
from roodini_photocraft.canvas_save import ASKS, NOT_YET  # noqa: E402
from roodini_photocraft.pictures import Picture  # noqa: E402

CAMERA, PLACE, MAKER = save_picture.CAMERA, save_picture.PLACE, save_picture.MAKER
SAVED = "Saved: Lake edited.jpg."


class Numbered(seams.Editor):
    """Gives each state of the History a number of its own, as PhotoCraft 0.25 does (tried there): none comes twice, a Redo leads to the
    one that was there, and a full History loses its oldest."""

    def _step(self, doc, label):
        doc["last"] = doc.get("last", -1) + 1
        super()._step(doc, label)
        doc["numbers"], doc["undone"] = [*doc.get("numbers", ()), doc["last"]][-len(doc["history"]):], []

    def undo(self, doc=None):
        doc = doc or self.artist
        doc["undone"].append(doc["numbers"].pop())
        super().undo(doc)

    def redo(self, doc=None):
        doc = doc or self.artist
        super().redo(doc)
        doc["numbers"].append(doc["undone"].pop())

    single = False  # History Options, Allow Non-Linear History

    def behind(self, mark):
        """A selection after an Undo, where that option is on: what was undone stays, and the new state comes behind it."""
        doc, gone = self.artist, len(self.artist["history"]) - 1
        undone = doc["history"][gone], doc["states"][gone], doc["marks"][gone], doc["numbers"][gone]
        self.undo()
        self.select(mark)
        for key, value in zip(("history", "states", "marks", "numbers"), undone, strict=True):
            doc[key].insert(gone, value)

    def run(self, command, **p):
        doc = self.docs[self.active]
        made = super().run(command, **p)
        if command == "history.options":
            made = {**made, layer_steps.SINGLE: self.single}
        if command == "history.deleteState":
            doc["numbers"] = doc["numbers"][:len(doc["history"])]
        return made

    def _inspect(self, doc):
        rows = [(label, number, n == len(doc["history"]) - 1) for n, (label, number) in enumerate(zip(doc["history"], doc["numbers"], strict=True))]
        rows += [(label, number, False) for (label, _state), number in zip(reversed(doc.get("redo", [])), reversed(doc["undone"]), strict=True)]
        doc.setdefault("number", next(self.ids))
        return {**super()._inspect(doc), "historySelection": {"documentId": str(doc["number"]), "rows": [
            {"label": label, "stateId": str(n), "current": current} for label, n, current in rows]}}


class Photo(seams.Photo):
    host = Numbered

    def setUp(self):
        super().setUp()
        patched = patch.object(results, "Editor", self.host)
        patched.start()
        self.addCleanup(patched.stop)

    def said(self):
        return self.line()[0] if self.line() else ""

    def saved(self, **how):
        svc, pc = self.kept(**how)
        self.save(svc, pc)
        self.assertEqual(self.said(), f"{SAVED} {ASKS}")
        return svc, pc

    def held(self, svc, pc, on):
        svc.look_back.want(on)
        self.rest(svc)
        self.look(svc, pc)


class WhetherAllOfItIsSaved(Photo):
    """"Saved: …, you can press Don't Save" on the line, and the card under PhotoCraft's question (leaving.saved goes by ``sure``)."""

    def test_an_undo_and_a_redo(self):
        svc, pc = self.saved()
        pc.undo()
        self.look(svc, pc)
        self.assertNotIn("Saved", self.said())
        pc.redo()
        self.look(svc, pc)
        self.assertEqual(self.said(), f"{SAVED} {ASKS}", "it is the picture in the file again")

    def test_a_stroke_undone_and_another_one_painted(self):
        """Both are called the same. Nothing but PhotoCraft's number of the state tells them apart."""
        svc, pc = self.kept()
        pc._step(pc.artist, "Brush Tool")
        self.look(svc, pc)
        self.save(svc, pc)
        self.assertIn(ASKS, self.said())
        pc.undo()
        pc._step(pc.artist, "Brush Tool")  # between two looks
        self.look(svc, pc)
        self.assertNotIn(ASKS, self.said())
        self.assertEqual((svc.last_save.changed, svc.last_save.sure), (True, False))

    def test_one_more_dab_in_a_full_history(self):
        svc, pc = self.kept()
        pc.cap = 6
        for _ in range(8):
            pc._step(pc.artist, "Clone Stamp")
        self.look(svc, pc)
        self.save(svc, pc)
        self.assertIn(ASKS, self.said())
        pc._step(pc.artist, "Clone Stamp")
        self.look(svc, pc)
        self.assertEqual((svc.last_save.changed, svc.last_save.sure), (True, False))

    def test_done_while_the_file_was_written(self):
        """A large picture takes seconds. In a full History the first look found the same names as before."""
        svc, pc = self.kept()
        pc.cap = 4
        for _ in range(5):
            pc._step(pc.artist, "Clone Stamp")
        self.look(svc, pc)
        real = save_picture.save

        def slow(*args, **more):
            pc._step(pc.artist, "Clone Stamp")
            return real(*args, **more)

        with patch.object(save_picture, "save", slow):
            self.save(svc, pc)
        self.assertNotIn(ASKS, self.said())
        self.assertFalse(svc.last_save.sure)

    def test_a_look_at_the_original_and_a_click_on_a_layer_change_nothing(self):
        svc, pc = self.saved()
        before = self.line()
        self.assertIn("hold", before[1])
        revision = pc.artist["revision"]
        self.held(svc, pc, True)
        self.assertIsNotNone(svc.look_back.hidden)
        self.assertEqual(self.line(), before, "the button must not move from under the finger")
        self.held(svc, pc, False)
        pc.run("layer.select", layer=pc.artist["layers"][-1]["id"])
        self.look(svc, pc)
        self.assertGreater(pc.artist["revision"], revision)
        self.assertEqual((self.line(), svc.last_save.sure), (before, True))

    def test_what_is_selected_changes_nothing(self):
        svc, pc = self.saved()
        pc.select(after.OTHER)
        self.look(svc, pc)
        pc.undo()
        pc.select(None, "Deselect")
        self.look(svc, pc)
        self.assertEqual(self.said(), SAVED, "a state has gone between the two: it is not promised, and nothing wrong is said")
        pc.undo()
        self.look(svc, pc)
        self.assertEqual(self.said(), f"{SAVED} {ASKS}")

    def test_an_eye_that_is_no_step(self):
        """PhotoCraft's History Options can leave the eyes out. Then the picture looks otherwise, and its History does not."""
        svc, pc = self.saved()
        pc.option = False
        top = pc.artist["layers"][0]["id"]
        pc.run("layer.setProps", layer=top, visible=False)
        self.look(svc, pc)
        self.assertEqual(self.said(), SAVED)
        pc.run("layer.setProps", layer=top, visible=True)
        self.look(svc, pc)
        self.assertEqual(self.said(), f"{SAVED} {ASKS}")

    def test_results_that_wait_and_are_discarded(self):
        svc, pc = self.saved()
        file = svc.last_save
        for _ in range(2):
            pc.select(after.OTHER)
            self.job(svc, "fill", results.EDIT)
            self.look(svc, pc)
            self.assertEqual((file.changed, file.sure), (True, False))
            svc.keep("none")
            self.look(svc, pc)
            self.assertEqual((file.changed, file.sure), (False, True))
        pc.undo()
        self.look(svc, pc)
        self.assertTrue(file.changed, "the results are there again")

    def test_another_tab_comes_to_the_front_during_a_discard(self):
        """Its state is another picture's, and must not count as one that is in the file."""
        svc, pc = self.saved()
        pc.select(after.OTHER)
        self.job(svc, "fill", results.EDIT)
        castle = self.opened(pc)
        for _ in range(30):
            pc._step(castle, "Brush Tool")
        pc.active, real = 0, svc.bridge.tidy

        def tidy(*args, **more):
            made = real(*args, **more)
            pc.active = pc.docs.index(castle)
            return made

        with patch.object(type(svc.bridge), "tidy", lambda _self, *args, **more: tidy(*args, **more)):
            svc.keep("none")
        self.assertNotIn(castle["numbers"][-1], svc.last_save.states)
        pc.active = 0
        self.look(svc, pc)
        self.assertEqual((svc.last_save.changed, svc.last_save.sure), (False, True))

    def test_discarded_after_another_stroke_of_the_same_name(self):
        """The names said that the picture was the one in the file when the run began."""
        svc, pc = self.kept()
        pc._step(pc.artist, "Brush Tool")
        self.look(svc, pc)
        self.save(svc, pc)
        pc.undo()
        pc._step(pc.artist, "Brush Tool")
        self.job(svc, "fill", results.EDIT)
        svc.keep("none")
        self.look(svc, pc)
        self.assertEqual((svc.last_save.changed, svc.last_save.sure), (True, False))

    def test_while_a_job_runs(self):
        svc, pc = self.saved()
        pc._step(pc.artist, "Brush Tool")
        with patch.object(svc, "busy", return_value=True):
            self.look(svc, pc)
        self.assertEqual((svc.last_save.changed, svc.last_save.sure), (True, False))

    def test_a_stroke_just_before_another_tab(self):
        svc, pc = self.saved()
        pc._step(pc.artist, "Brush Tool")
        self.opened(pc)
        self.look(svc, pc)
        self.assertFalse(svc.last_save.sure)
        pc.active = 0
        self.look(svc, pc)
        self.assertTrue(svc.last_save.changed)

    def test_saved_twice(self):
        svc, pc = self.saved()
        pc._step(pc.artist, "Brush Tool")
        self.look(svc, pc)
        self.save(svc, pc)
        self.assertEqual(self.said(), f"Saved: Lake edited 2.jpg. {ASKS}")
        pc.undo()  # back to what is in the first file, which nobody tells any more
        self.look(svc, pc)
        self.assertNotIn("Saved", self.said())

    def test_closed_and_opened_again(self):
        svc, pc = self.saved()
        pc.close(pc.artist)
        pc.active = None
        self.look(svc, pc)
        self.assertEqual(self.line(), (SAVED, ("folder", "next")))
        self.opened(pc, "Lake.jpg", str(self.photo))
        self.look(svc, pc)
        self.assertEqual(self.said(), "")
        self.assertIsNone(svc.pictures.of({"index": 0, "name": "Lake.jpg", "path": str(self.photo)}).save)


class SecondPairOfEyes(Photo):
    """What the first tests above did not ask."""

    def also(self, svc, pc, name, both=False):
        """Save a picture… under ``name``, and Replace it where there is one."""
        ready = svc.read_picture()
        path = save_picture.save(ready, self.profile, name, "jpg", replace=True, both=both)
        card = SimpleNamespace(ws=self.ws, service=svc, picture=ready.name, ready=ready, card=None, saved=False)
        card._at_the_end = lambda keep, path: canvas_save._Save._at_the_end(card, keep, path)
        canvas_save._Save._is_saved(card, path, both)
        self.look(svc, pc)
        self.later()

    def saved(self, **how):
        (self.profile / "Lake edited.jpg").unlink(missing_ok=True)  # of the part before
        self.ws = None
        return super().saved(**how)

    def castle(self, svc, pc):
        made = self.opened(pc, "Castle.jpg", str(self.profile / "Castle.jpg"))
        self.look(svc, pc)
        return made

    def test_painted_in_an_older_state_of_a_history_that_is_no_line(self):
        """History Options, Allow Non-Linear History: a step after an Undo comes behind those that were undone, with the next number
        (tried with 0.25). It was taken for the one before it, and "Don't Save" was advised of a picture that is in no file."""
        for known in (True, False):  # the option is on
            with self.subTest(known):
                (self.profile / "Lake edited.jpg").unlink(missing_ok=True)
                svc, pc = self.kept()
                pc._step(pc.artist, "Brush Tool")
                pc.single = known
                self.look(svc, pc)
                self.save(svc, pc)
                self.assertIn(ASKS, self.said())
                pc.behind(after.OTHER) if known else (pc.undo(), pc.select(after.OTHER))
                self.look(svc, pc)
                self.assertFalse(svc.last_save.sure, "the stroke is not in the picture any more")
                self.assertNotIn(ASKS, self.said())

    def test_a_stroke_beside_a_discard(self):
        """Just before the results go, or just after: it came into the picture between two questions to PhotoCraft."""
        for when in ("before", "after"):
            with self.subTest(when):
                svc, pc = self.saved()
                self.job(svc, "fill", results.EDIT)
                self.look(svc, pc)
                real = type(svc.bridge).tidy

                def tidy(bridge, *args, real=real, when=when, pc=pc, **more):
                    if when == "before":
                        pc._step(pc.artist, "Brush Tool")
                    made = real(bridge, *args, **more)
                    if when == "after":
                        pc._step(pc.artist, "Brush Tool")
                    return made

                with patch.object(type(svc.bridge), "tidy", tidy):
                    svc.keep("none")
                self.look(svc, pc)
                self.assertEqual((svc.last_save.changed, svc.last_save.sure), (True, False))

    def test_a_discard_while_the_watcher_looks(self):
        svc, pc = self.saved()
        file, real = svc.last_save, after_keep._alike

        def meanwhile(*args, **more):
            found = real(*args, **more)
            file.states.add(-7)  # on the other thread (discarded)
            return found

        with patch.object(after_keep, "_alike", meanwhile):
            file.look(pc.call("ui.inspect"), file.picture)
        self.assertIn(-7, file.states)

    def test_before_and_after_goes_on_when_another_photo_was_saved(self):
        svc, pc = self.saved()
        self.also(svc, pc, "Lake before and after", both=True)
        self.assertEqual(self.said(), f"Saved: Lake before and after.jpg. {ASKS}")
        self.castle(svc, pc)
        self.also(svc, pc, "Castle edited")
        pc.active = 0
        pc._step(pc.artist, "Brush Tool")
        self.look(svc, pc)
        text, actions = self.line()
        self.assertIn(NOT_YET, text)
        self.assertIn("save", actions)
        self.assertNotIn("next", actions)

    def test_another_picture_was_written_over_the_file(self):
        """The name was typed, and Replace it pressed: of the first picture there is no file any more."""
        for what in ("before and after", "another photo"):
            with self.subTest(what):
                svc, pc = self.saved()
                file = svc.last_save
                if what == "another photo":
                    self.castle(svc, pc)
                self.also(svc, pc, "Lake edited", both=what == "before and after")
                pc.active = 0
                self.look(svc, pc)
                self.assertFalse(file.sure)
                self.assertNotIn(ASKS, self.said())

    def test_painted_while_it_was_written_and_then_another_tab(self):
        """The file is there when another photo is in front already, and no look has seen the first one since."""
        for painted in (True, False):
            with self.subTest(painted):
                (self.profile / "Lake edited.jpg").unlink(missing_ok=True)
                svc, pc = self.kept()
                real = save_picture.save

                def slow(*args, real=real, painted=painted, pc=pc, **more):
                    if painted:
                        pc._step(pc.artist, "Brush Tool")
                    self.opened(pc)
                    return real(*args, **more)

                with patch.object(save_picture, "save", slow):
                    self.save(svc, pc)
                self.assertEqual(svc.last_save.sure, not painted)

    def test_an_expand_that_is_discarded(self):
        """Its steps are taken back, and no new one comes."""
        svc, pc = self.saved()
        pc.select(after.OTHER)
        self.job(svc, "expand", {"left": 8, "variations": 1})
        self.look(svc, pc)
        self.assertTrue(svc.last_save.changed)
        svc.keep("none")
        self.look(svc, pc)
        self.assertEqual((svc.last_save.changed, svc.last_save.sure), (False, True))

    def test_the_same_picture_written_over_it(self):
        svc, pc = self.saved()
        self.also(svc, pc, "Lake edited")
        self.assertEqual((self.said(), svc.last_save.sure), (f"{SAVED} {ASKS}", True))


class WithoutNumbers(Photo):
    """PhotoCraft before 0.25 tells no numbers. What is not certain is not promised, and "not saved yet" is not said either."""

    host = seams.Editor

    def test_what_moves_the_revision_without_a_step(self):
        svc, pc = self.saved()
        pc.select(after.OTHER)
        self.look(svc, pc)
        self.assertEqual(self.said(), f"{SAVED} {ASKS}", "one step, one revision")
        self.held(svc, pc, True)
        self.assertEqual(self.said(), f"{SAVED} {ASKS}")
        self.held(svc, pc, False)
        self.assertEqual(self.said(), SAVED)

    def test_undone_and_done_again(self):
        svc, pc = self.saved()
        pc.undo()
        self.look(svc, pc)
        pc.redo()
        self.look(svc, pc)
        self.assertEqual(self.said(), SAVED)

    def test_discarded(self):
        svc, pc = self.saved()
        self.job(svc, "fill", results.EDIT)
        svc.keep("none")
        self.look(svc, pc)
        self.assertEqual((svc.last_save.changed, svc.last_save.sure, self.said()), (False, False, SAVED))


class OnlyBeforeAndAfter(saving.Rig):
    """The line said "you can press Don't Save" after a side-by-side picture, and the new version was in no file at all."""

    def setUp(self):
        super().setUp()
        self.ready = replace(self.ready, before=(32, 24), whose=Picture("Lake.jpg"))

    def press(self, both=False):
        card = self.card()
        card.whats[both].invoke()
        card.go.invoke()
        self.answer()
        return self.line()

    def test_the_new_version_is_not_saved_and_the_way_there_stays(self):
        canvas_save.kept(self.ws, taken=1)
        self.assertEqual(self.press(both=True), (f"Saved: Lake before and after.jpg. {NOT_YET}", ("save", "folder", "other")))
        self.ws.sync()
        with patch.object(self.ws, "panel") as panel:
            self.ws.said.line.buttons["save"].invoke()
        panel.assert_called_once_with("save")
        self.assertEqual(self.press(), (f"Saved: Lake edited.jpg. {ASKS}", ("folder", "next", "other")))

    def test_in_a_picture_that_can_hold_layers(self):
        tiff = self.folder / "Lake.tif"
        Image.new("RGB", (32, 24)).save(tiff)
        self.ready = replace(self.ready, name="Lake.tif", photo=tiff, whose=Picture("Lake.tif"))
        self.pc["document"]["name"] = "Lake.tif"
        self.assertEqual(self.press(both=True)[0], f"Saved: Lake before and after.jpg. {NOT_YET}")

    def test_where_the_picture_itself_was_saved_before(self):
        canvas_save.kept(self.ws)
        self.press()
        whole = self.service.last_save
        self.assertEqual(self.press(both=True), (f"Saved: Lake before and after.jpg. {ASKS}", ("folder", "next")))
        whole.sure = False
        self.assertEqual(self.line()[0], "Saved: Lake before and after.jpg.")
        whole.changed = True
        self.assertIn(NOT_YET, self.line()[0])
        self.assertIn("save", self.line()[1], "the line of the Keep is there again")

    def test_photocraft_has_saved_it_since(self):
        canvas_save.kept(self.ws)
        self.press(both=True)
        canvas_save._lines(self.ws)[0]["who"].keeps.append(self.keep)
        self.keep.saved = "Lake.psd"
        self.assertEqual(self.line()[0], "Saved: Lake before and after.jpg. PhotoCraft has saved it in Lake.psd.")


# the name ------------------------------------------------------------------------------------------------------------


class LongNames(files.Folder):
    """From 112 letters on the second save ended in a circle: the proposed name was cut to one that was taken."""

    NAMES = {"plain": "x", "umlaut": "ü", "two letters for one umlaut": "u\u0308", "emoji": "🏖", "family": "👨\u200d👩\u200d👧"}

    def saves(self, folder, letters, name):
        """Saves one photo of that name three times, each time as proposed; the names."""
        photo, made = f"{(letters * 200)[:name]}.jpg", []
        for both in (False, False, True, True, False):
            text = save_picture.proposed(photo, folder, both=both)
            self.assertEqual(save_picture.typed(text, "jpg"), (text, "jpg"))
            path = save_picture.save(files.ready(files.picture(size=(4, 4)), before=(4, 4), photo=self.small), folder, text, "jpg", both=both)
            self.assertEqual(path.stem, text, "as it was proposed")
            made.append(path.stem)
        return made

    def setUp(self):
        super().setUp()
        self.small = self.photo("small.png")

    def test_what_is_proposed_can_be_saved_again_and_again(self):
        for what, letters in self.NAMES.items():
            for name in (100, 110, 111, 112, 113, 114, 117, 118, 119, 120, 121, 150, 200):
                with self.subTest(what, name=name), tempfile.TemporaryDirectory() as folder:
                    made = self.saves(Path(folder), letters, name)
                    self.assertEqual([" ".join(one.split(" ")[1:]) for one in made],
                                     ["edited", "edited 2", "before and after", "before and after 2", "edited 3"])
                    self.assertFalse(any(one.split(" ")[0].endswith("\u200d") for one in made))

    def test_deep_down_in_a_long_path(self):
        """Windows allows 259 letters for all of it. Other programs cannot open what is longer."""
        for room in (60, 30, 20, 14, 11):
            with self.subTest(room):
                folder = self.folder / f"deep {room}"
                most = 259 - room - 1
                while len(str(folder)) < most - 1:
                    folder = folder / ("d" * min(40, most - len(str(folder)) - 1))
                os.makedirs(folder)
                made = self.saves(folder, "Lake at noon ", 200)
                self.assertEqual(len(set(made)), 5)
                if sys.platform == "win32":
                    self.assertLessEqual(max(len(str(path)) for path in folder.iterdir()), 259)

    def test_use_another_name_leads_on(self):
        photo = self.folder / f"{'x' * 120}.jpg"
        Image.new("RGB", (4, 4)).save(photo)
        name = "x" * 200  # typed
        for _ in range(3):
            with self.assertRaises(save_picture.Exists):
                save_picture.save(files.ready(photo=photo), self.folder, save_picture.typed(name, "jpg")[0], "jpg")
            name = save_picture.proposed(save_picture.typed(name, "jpg")[0], self.folder)
            save_picture.save(files.ready(photo=photo), self.folder, name, "jpg")
        self.assertEqual(len(list(self.folder.glob("x*"))), 4)

    def test_an_umlaut_written_in_another_way_is_the_same_name(self):
        (self.folder / "Zoe\u0308 edited.jpg").write_bytes(b"theirs")
        self.assertEqual(save_picture.proposed("Zo\u00eb.jpg", self.folder), "Zo\u00eb edited 2")

    def test_a_picture_of_generate_and_a_name_windows_keeps_for_itself(self):
        made = []
        for _ in range(3):
            made.append(save_picture.proposed(f"Generate {'a fox ' * 30}.png", self.folder, made=True))
            save_picture.save(files.ready(), self.folder, made[-1], "png")
        self.assertEqual((len(set(made)), [one[-2:] for one in made[1:]]), (3, [" 2", " 3"]))
        for _ in range(3):
            name = save_picture.proposed("con.old.jpg", self.folder)
            self.assertEqual(save_picture.typed(name, "jpg")[0], name)
            save_picture.save(files.ready(), self.folder, name, "jpg")


# what goes along into the file ------------------------------------------------------------------------------------------


def small():
    out = io.BytesIO()
    Image.new("RGB", (16, 16), "green").save(out, "JPEG")
    return out.getvalue()


class WhatGoesAlong(files.Folder):
    HIDDEN = b"hidden layer" * 9000

    def tiff(self, **more):
        """As Photoshop writes one with layers: entries of the file's own build, the layers, and how it looked before."""
        from PIL.TiffImagePlugin import ImageFileDirectory_v2

        entries = ImageFileDirectory_v2()
        for tag, kind, value in ((0x010F, 2, "Maker"), (0x0110, 2, "Camera X"), (0x0132, 2, "2025:06:01 12:00:00"), (0x013B, 2, "Hannah"),
                                 (34377, 7, b"8BIM" + small()), (37724, 7, self.HIDDEN), (700, 1, b"<x:xmpmeta>old</x:xmpmeta>"), (33723, 7, b"old words")):
            entries.tagtype[tag], entries[tag] = kind, value
        for tag, value in more.get("entries", {}).items():
            entries[tag] = value
        entries[CAMERA] = {0x9003: "2025:06:01 12:00:00", 0xA002: 48, 0xA003: 64, MAKER: b"notes" + small()}
        entries[PLACE] = {1: "N", 2: (43.0, 17.0, 2.0)}
        path = self.folder / "Harbour 2025.tif"
        Image.new("RGB", (48, 64), "green").save(path, tiffinfo=entries)
        return path

    def check(self, photo, kinds=("jpg", "png")):
        for kind in kinds:
            with self.subTest(photo.suffix, kind=kind):
                path = save_picture.save(files.ready(photo=photo), self.folder, "x", kind, replace=True)
                raw = path.read_bytes()
                with Image.open(path) as im:
                    im.load()
                    exif = im.getexif()
                    camera, place, last = exif.get_ifd(CAMERA), exif.get_ifd(PLACE), exif.get_ifd(ExifTags.IFD.IFD1)
                self.assertEqual((exif.get(0x0110), exif.get(0x0112, 1), camera.get(0x9003), camera.get(0xA002), place.get(1)),
                                 ("Camera X", 1, "2025:06:01 12:00:00", 64, "N"))
                self.assertEqual([round(float(x)) for x in place[2]], [43, 17, 2])
                self.assertFalse(last)
                self.assertNotIn(MAKER, camera)
                self.assertLessEqual(set(exif), {*save_picture.TAKEN, CAMERA, PLACE})
                self.assertEqual(raw.count(save_picture.A_JPG), int(kind == "jpg"), "no other picture in it")
                self.assertNotIn(b"hidden layer", raw)
                self.assertLess(len(raw), 20000)

    def test_of_a_tiff_with_layers(self):
        self.check(self.tiff())

    def test_of_the_other_kinds(self):
        exif = Image.Exif()
        exif[0x0110], exif[0x0112] = "Camera X", 6
        exif[CAMERA] = {0x9003: "2025:06:01 12:00:00", 0xA002: 48, 0xA003: 64, MAKER: b"notes" + small(), 0xEA1C: small()}
        exif[PLACE] = {1: "N", 2: (43.0, 17.0, 2.0)}
        with_small = bytearray(exif.tobytes())  # a second part with the small picture, as a camera writes it
        ahead = 6  # Exif, and two zeros
        big = ">" if with_small[ahead:ahead + 2] == b"MM" else "<"
        first = struct.unpack_from(f"{big}I", with_small, ahead + 4)[0]
        many = struct.unpack_from(f"{big}H", with_small, ahead + first)[0]
        struct.pack_into(f"{big}I", with_small, ahead + first + 2 + 12 * many, len(with_small) - ahead)
        place = len(with_small) - ahead + 2 + 24 + 4
        with_small += struct.pack(f"{big}HHHIIHHIII", 2, 0x0201, 4, 1, place, 0x0202, 4, 1, len(small()), 0) + small()
        for name in ("a.jpg", "a.png", "a.webp"):
            path = self.folder / name
            Image.new("RGB", (48, 64), "green").save(path, exif=bytes(with_small))
            with Image.open(path) as im:
                self.assertTrue(im.getexif().get_ifd(ExifTags.IFD.IFD1), "the photo has a small picture")
            self.check(path)
        heic = self.folder / "IMG_7702.HEIC"  # Pillow does not know that kind
        heic.write_bytes(b"\0\0\0\x18ftypheic" + b"\0" * 90 + b"\0\0\0\6" + bytes(with_small) + os.urandom(5000))
        self.check(heic)

    def test_what_is_too_long_goes_alone(self):
        data = save_picture.camera_data(self.photo(), (64, 48))
        data[0x010E] = "every step of a program " * 4000
        with patch.object(save_picture, "camera_data", return_value=data):
            path = save_picture.save(files.ready(), self.folder, "x", "jpg")
        with Image.open(path) as im:
            exif = im.getexif()
            self.assertEqual((exif.get(0x010E), exif[0x0110], exif.get_ifd(CAMERA)[0x9003]), (None, "Camera X", "2025:06:01 12:00:00"))

    def test_an_entry_that_cannot_be_written_goes_alone(self):
        data = save_picture.camera_data(self.photo(), (64, 48))
        data[0x0132] = object()
        with patch.object(save_picture, "camera_data", return_value=data):
            path = save_picture.save(files.ready(), self.folder, "x", "jpg")
        with Image.open(path) as im:
            self.assertEqual((im.getexif()[0x0110], im.getexif().get_ifd(PLACE)[1]), ("Camera X", "N"))

    def test_a_tiff_that_lies_on_its_side(self):
        photo = self.folder / "side.tif"
        was = Image.new("RGB", (48, 64), "green")
        was.paste("red", (0, 0, 48, 20))  # on the right once it is turned
        was.save(photo, tiffinfo={0x0112: 6})
        self.assertEqual(save_picture.size_before(photo), (64, 48))
        seen = save_picture.as_it_was(photo)
        self.assertEqual((seen.size, seen.getpixel((60, 20))[0] > 200, seen.getpixel((5, 20))[1] > 100), ((64, 48), True, True))

    def test_a_raw_photo_has_no_before(self):
        """All that Pillow sees of one is the small picture in it."""
        photo = self.tiff().rename(self.folder / "DSC_1.NEF")
        self.assertIsNone(save_picture.size_before(photo))
        self.check(photo)


if __name__ == "__main__":
    unittest.main()
