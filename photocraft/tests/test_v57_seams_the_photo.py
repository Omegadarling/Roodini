# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""A fresh look at the seams of 0.57, j2: the layers of the person's photo. Every test here showed a fault when it was written.

Keep, Undo, a cut-out, a look at the original, Save a picture… and PhotoCraft's own Save, one after the other and in two pictures.
The real Service, bridge, lines and files on the project's stand-ins for PhotoCraft; no engine, no network."""

import contextlib
import copy
import gc
import queue
import struct
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "tests"), str(ROOT.parent / "gimp-roodini")]

import test_after_keep as after  # noqa: E402
import test_canvas_save as saving  # noqa: E402
import test_look_back as looking  # noqa: E402
import test_r1_bridgeio as bridgeio  # noqa: E402
import test_r1_results as results  # noqa: E402
import test_update_start as ending  # noqa: E402
import test_v53_pick_queue as picking  # noqa: E402
from roodini_photocraft import canvas_hold, canvas_save, canvas_say, canvas_select_bar, layer_steps, save_picture  # noqa: E402
from roodini_photocraft.after_keep import Kept  # noqa: E402
from roodini_photocraft.look_back import LookBack  # noqa: E402
from roodini_photocraft.made_with import MADE, Step  # noqa: E402
from roodini_photocraft.peek import Peek  # noqa: E402
from roodini_photocraft.pick_queue import Pick  # noqa: E402
from roodini_photocraft.selection import Outcome  # noqa: E402
from roodini_photocraft.service import Service  # noqa: E402

GREEN, RED = (20, 200, 20), (220, 20, 20)  # the photo as it was, and with what Roodini has changed
TAKEN = "2025:06:01 12:00:00"
DATE = 0x0132
DISCARDED = "Results discarded. You can bring them back until you run again."


def psd(picture):
    """What PhotoCraft's Save makes of a photo with layers, as far as Pillow reads it: the picture as it is seen."""
    wide, high = picture.size
    head = b"8BPS" + struct.pack(">H6xHIIHH", 1, 3, high, wide, 8, 3) + struct.pack(">IIIH", 0, 0, 0, 0)
    return head + b"".join(band.tobytes() for band in picture.convert("RGB").split())


class Editor(after.Editor):
    """Also with looks at the original, as tried with PhotoCraft 0.25 (test_look_back.PhotoCraft): several eyes at once, which are no
    step of the History while its option is off and move the revision all the same, and a Redo that has the eyes as they were at
    the Undo."""

    option = True

    def _call(self, method, **p):
        found = super()._call(method, **p)
        if method == "ui.inspect":
            found["dialogs"] = []
            if found["document"] is not None:
                found["document"]["canRedo"] = bool(self.docs[self.active].get("redo"))
        return found

    def run(self, command, **p):
        if command == "history.options":
            self.option = p.get(layer_steps.OPTION, self.option)
            return {layer_steps.OPTION: self.option}
        if command != "layer.setProps" or "visible" not in p or (self.option and "layers" not in p):
            return super().run(command, **p)
        doc = self.docs[self.active]
        for layer in p.get("layers") or [p["layer"]]:
            self.row(layer, doc).update({key: p[key] for key in ("name", "visible") if key in p})
        if self.option:
            self._step(doc, "Layer Visibility")
        doc["revision"] += not self.option
        return {}

    def undo(self, doc=None):
        doc = doc or self.artist
        now = copy.deepcopy((doc["layers"], doc["active"], doc["width"], doc["height"], doc["open"]))
        super().undo(doc)
        doc["redo"][-1] = doc["redo"][-1][0], now

    def redo(self, doc=None):
        (doc or self.artist)["marks"].append(None)
        super().redo(doc)


class Photo(after.Rig):
    """The real Service on a photo that lies in a folder, with the lines about it (canvas_save) and a stand-in for the bars."""

    def setUp(self):
        super().setUp()
        patched = patch.object(results, "Editor", Editor)
        patched.start()
        self.addCleanup(patched.stop)
        tour = patch.object(canvas_save.guide_card, "tour_is_due", return_value=False)
        tour.start()
        self.addCleanup(tour.stop)
        self.photo = self.profile / "Lake.jpg"
        exif = Image.Exif()
        exif[DATE] = TAKEN
        Image.new("RGB", results.SIZE, GREEN).save(self.photo, exif=exif, quality=95)

    def service(self, *args, **options):
        svc, pc = super().service(*args, **options)
        svc.peek, svc.look_back = Peek(svc), LookBack(svc)
        svc.last_keep = svc.last_save = svc.uncover = svc.lent = svc.tester = None
        pc.artist.update(name="Lake.jpg", path=str(self.photo))
        pc.pixels = Image.new("RGBA", results.SIZE, (*RED, 255))

        def snapshot():
            view = pc.call("ui.inspect")
            doc, index = view["document"], view["session"]["active"]
            if not doc:
                return {"connected": True, "document": None}
            return {"connected": True, "documentKey": f"{index} {doc['name']} {doc['revision']}", "history": tuple(doc["history"]),
                    "document": {"name": doc["name"], "path": doc["path"] or "", "index": index, "width": doc["width"], "height": doc["height"]}}

        bar = SimpleNamespace(service=svc, watcher=SimpleNamespace(snapshot=snapshot), prefs={})
        self.ws = SimpleNamespace(bar=bar, told=None, last_layout=None, mode="remove", slim=lambda: False, sync=Mock(), panel=Mock(),
                                  notice=Mock(), side=None, save_draft=None, saved_as=None)
        return svc, pc

    def look(self, svc, pc, times=2):
        """What the watcher does every 0.4 s."""
        for _ in range(times):
            svc._follow_look(pc.call("ui.inspect"))
            self.rest(svc)

    def rest(self, svc):
        end = time.monotonic() + 5
        while (svc.peek._working or svc.look_back._working) and time.monotonic() < end:
            time.sleep(0.005)

    def hold(self, svc, on):
        svc.peek.want(on, Mock())
        self.rest(svc)

    def keep(self, svc, pc, which="selected"):
        """Keep on the results' card, and the line after it. It has been read for a while."""
        svc.keep(which)
        if which == "none":
            self.ws.told = canvas_say.told(DISCARDED, actions=("bring",), tool="remove", document="Lake.jpg")
        else:
            canvas_save.kept(self.ws, taken=svc.aside_count())
        self.look(svc, pc)
        self.later()

    def kept(self, params=after.ONE):
        svc, pc = self.made(params=params)
        self.keep(svc, pc)
        return svc, pc

    def later(self):
        for told in canvas_save._lines(self.ws):
            told["said_at"] -= canvas_save.SETTLES

    def opened(self, pc, name="Castle.jpg", path=None, layers=None):
        """Another photo comes to the front."""
        doc = pc._new_doc(name, results.SIZE, layers or [results.pixel(next(pc.ids), "Background")], path=path)
        doc["active"] = doc["layers"][-1]["id"]
        pc._step(doc, "Open")
        return doc

    def cut_out(self, svc, pc, doc):
        """Select has cut the thing out: one step, and the rest is hidden."""
        cut, hidden = next(pc.ids), [row["id"] for row in doc["layers"] if row["visible"]]
        for row in doc["layers"]:
            row["visible"] = False
        doc["layers"].insert(0, results.pixel(cut, "Cut out"))
        pc._step(doc, "Cut out")
        svc.bridge.__dict__.setdefault("cut_outs", {}).setdefault(doc["name"], {})[cut] = tuple(hidden)
        svc._note_cut(cut)
        self.assertTrue(canvas_save.cut(self.ws, "Cut out, on a layer of its own.", ""))
        self.look(svc, pc)
        self.later()

    def save(self, svc, pc, replace=False):
        """Save a picture…, as its card does it (canvas_save._Save). ``replace``: under the photo's own name, and Replace it."""
        ready = svc.read_picture()
        folder = self.profile if ready.photo is None else ready.photo.parent
        name = Path(ready.name).stem if replace else save_picture.proposed(ready.name, folder)
        path = save_picture.save(ready, folder, name, "jpg", replace=replace)
        card = SimpleNamespace(ws=self.ws, service=svc, picture=ready.name, ready=ready, card=None, saved=False)
        card._at_the_end = lambda keep, path: canvas_save._Save._at_the_end(card, keep, path)
        canvas_save._Save._is_saved(card, path)
        self.look(svc, pc)
        self.later()

    def ctrl_s(self, pc):
        """PhotoCraft's own Save of a JPG that has layers: Save As, a PSD beside it, and the tab is that file's from then on."""
        path = self.profile / "Lake.psd"
        path.write_bytes(psd(pc.pixels))
        pc.save_as("Lake.psd", str(path))
        pc.artist["saved"] = pc.artist["revision"]

    def flattened(self, svc, pc):
        """Flatten Image and Ctrl+S: now PhotoCraft writes into the JPG itself."""
        pc.artist["layers"] = [results.pixel(next(pc.ids), "Background")]
        pc.artist["active"] = pc.artist["layers"][0]["id"]
        pc._step(pc.artist, "Flatten Image")
        pc.pixels.convert("RGB").save(self.photo, quality=94)
        pc.artist["saved"] = pc.artist["revision"]
        self.look(svc, pc)

    def line(self):
        """The line beside the bar, as Workspace.told_here finds it."""
        told = self.ws.told
        if told is not None and told["tool"] == canvas_say.EVERY:
            told = canvas_save.now(self.ws, told)
        elif told is not None and told["tool"] != self.ws.mode:
            told = None
        return (told["text"], told["actions"]) if told else None

    def offers(self):
        return self.line()[1] if self.line() else ()

    def left_half(self, ready):
        """The color of Before on Before and after; None where it is not offered."""
        if ready.before is None:
            return None
        with Image.open(save_picture.save(ready, self.profile, "both", "png", both=True, worded=False, replace=True)) as im:
            return im.convert("RGB").getpixel((3, 3))


# 1 a Save that was pressed ------------------------------------------------------------------------------------------------


class Pressed(saving.Rig):
    """Save a picture… on the whole Canvas bar."""

    def settled(self):
        """What the threads have to say, until they are quiet."""
        while True:
            try:
                fn, args = self.calls.get(timeout=1)
            except queue.Empty:
                return
            fn(*args)

    def test_photocraft_is_closed_while_the_file_is_written(self):
        """A see-through PNG of 24 megapixels took 4.5 seconds on a fast computer. "You have your new file either way", says the guide:
        then there is none, and not a word about it."""
        end = ending.FromStartToEnd("test_photocraft_is_closed")
        end._service = lambda *_args: self.service
        end.setUp()
        self.addCleanup(end.doCleanups)
        self.addCleanup(gc.enable)
        self.service.leave_view.side_effect = lambda: Service.leave_view(self.service)
        real, begun, root = save_picture.save, threading.Event(), self.bar.root

        def slow(*args, **more):
            begun.set()
            time.sleep(1.5)
            return real(*args, **more)

        def writing():
            return [one for one in threading.enumerate() if one.name == "Roodini save a picture"]

        card = self.card()
        with patch.object(save_picture, "save", slow), patch.object(ending.bar, "Bar", lambda *_args, **_more: self.bar), \
                patch.object(root, "after", side_effect=lambda ms, do, *args: (time.sleep(ms / 10000), do(*args))), \
                patch.object(root, "mainloop"), patch.object(root, "destroy"), patch.object(sys, "platform", "win32"):
            card.go.invoke()
            self.assertTrue(begun.wait(5))
            end.photocraft = False
            self.assertEqual(end.run_it(), 0)  # Roodini from its start to its end, and Python ends after it
            there, lost = "Lake edited.jpg" in self.files(), [one for one in writing() if one.daemon]
            for one in writing():
                one.join(10)
        self.assertTrue(there or not lost, "nobody waits for the thread that writes, and Python's end takes it along")

    def test_with_two_pictures_of_one_name_the_one_in_front_is_saved(self):
        """IMG_0001.JPG from two folders. The card stayed with the first one and said "Saved" beside the second."""
        self.service.picture_again.side_effect = lambda ready: ready
        self.pc["document"].update(path=str(self.photo), index=0)
        card = self.card()
        other = self.folder / "other"
        other.mkdir()
        Image.new("RGB", (16, 8), "blue").save(other / "Lake.jpg")
        self.ready = save_picture.Ready("Lake.jpg", Image.new("RGB", (16, 8), "blue"), photo=other / "Lake.jpg")
        self.pc["document"].update(path=str(other / "Lake.jpg"), index=1, width=16, height=8)
        self.ws.sync()
        self.settled()
        card.go.invoke()
        self.settled()
        self.assertEqual((self.files(), sorted(file.name for file in other.iterdir())),
                         (["Lake.jpg", "other"], ["Lake edited.jpg", "Lake.jpg"]))

    def test_another_tab_is_clicked_while_a_pick_still_runs(self):
        """The card waits for the pick before it reads the picture. By then the castle was in front, and was saved as the lake."""
        castle = self.folder / "Castle.jpg"
        Image.new("RGB", (16, 8), "blue").save(castle)
        pictures = {"Lake.jpg": self.ready, "Castle.jpg": save_picture.Ready("Castle.jpg", Image.new("RGB", (16, 8), "blue"), photo=castle)}
        self.service.read_picture.side_effect = lambda ready=None: pictures[getattr(ready, "name", self.pc["document"]["name"])]  # Service.read_picture
        self.service.picture_again.side_effect = lambda ready: ready
        runs = threading.Event()
        runs.set()
        self.service.busy.side_effect = runs.is_set
        self.ws.navigate("select")
        with patch.object(canvas_save, "only_picks", return_value=True), patch.object(self.ws, "notice") as told:
            card = self.card(wait=False)
            card.name.set("Our summer")
            card.go.invoke()
            self.pc["document"]["name"] = "Castle.jpg"
            self.ws.sync()
            runs.clear()
            self.settled()
        saved = self.folder / "Our summer.jpg"
        if not saved.exists():
            told.assert_called()
            return
        with Image.open(saved) as im:
            self.assertEqual(im.size, (32, 24), "Save was pressed for the lake")

    def test_show_in_folder_shows_the_file_its_line_speaks_of(self):
        self.card().go.invoke()
        self.answer()
        self.later()
        castles = self.folder / "Castles"
        castles.mkdir()
        Image.new("RGB", (16, 8)).save(castles / "Castle.jpg")
        self.ready = save_picture.Ready("Castle.jpg", Image.new("RGB", (16, 8)), photo=castles / "Castle.jpg")
        self.pc["document"]["name"] = "Castle.jpg"
        self.ws.sync()
        self.card().go.invoke()
        self.answer()
        self.later()
        self.pc["document"]["name"] = "Lake.jpg"
        self.ws.sync()
        self.assertIn("Saved: Lake edited.jpg.", self.line()[0])
        with patch.object(save_picture, "show") as shown:
            self.ws.said.line.buttons["folder"].invoke()
        shown.assert_called_once_with(self.folder / "Lake edited.jpg")

    # Undo on the line of a cut-out

    def test_a_double_click_on_undo_takes_back_the_cut_out_alone(self):
        """People press things twice. The removal that was kept before it was gone as well."""
        history = ["Open", "Object Removal", "White background"]  # Edit's plain background: what was found and cut out is one step

        def call(_method, **_more):
            return {"session": {"active": 0, "documents": [{"index": 0, "name": "Lake.jpg", "path": ""}]},
                    "document": {"name": "Lake.jpg", "revision": len(history), "width": 32, "height": 24, "hasSelection": False, "history": list(history)}}

        self.service.client = SimpleNamespace(call=call, run=lambda _command, **_more: history.pop())
        self.service._operation_lock = threading.Lock()
        self.pc["document"].update(index=0, path="")
        self.service.last_keep = Kept("Lake.jpg", before=Kept("Lake.jpg"))
        canvas_select_bar.seen(self.ws).done = Outcome("white", "replace", "doc")  # the pick that has gone in, for Select's own Undo
        self.assertTrue(canvas_save.cut(self.ws, "The background is white now.", "doc"))
        undo = self.ws.said.line.buttons["undo"]
        for _ in range(2):  # the watcher looks at PhotoCraft again within 0.4 s, a second click comes sooner
            with contextlib.suppress(tk.TclError):
                undo.invoke()
        self.settled()
        self.assertEqual(history, ["Open", "Object Removal"])

    def test_hold_on_the_line_of_a_cut_out_lasts_until_it_is_let_go(self):
        """The photo was seen for less than half a second. The look itself moves the picture's revision, Undo then leaves the line, the line
        is built anew, and the button that is held goes with it."""
        look = self.service.look_back = LookBack(self.service)
        look.there, look.want, made, real = "Lake.jpg", Mock(), [], canvas_hold.Hold
        with patch.object(canvas_hold, "Hold", side_effect=lambda ws, button: made.append(real(ws, button)) or made[-1]):
            for line in ("a Keep", "a cut-out"):
                self.pc["documentKey"] = "doc"
                self.service.last_keep = Kept("Lake.jpg", before=Kept("Lake.jpg"))
                if line == "a Keep":
                    canvas_save.kept(self.ws, taken=2)
                else:
                    self.assertTrue(canvas_save.cut(self.ws, "The background is white now.", "doc"))
                look.want.reset_mock()
                made[-1].press(SimpleNamespace(num=1))
                look.wanted = True
                self.pc["documentKey"] = "the eyes have moved it"  # the watcher's next look
                self.ws.sync()
                self.assertEqual(([call.args[0] for call in look.want.call_args_list], self.ws.holding is not None), ([True], True), line)
                made[-1].release()
                look.wanted = False

    # Bring back, "until you run a tool again"

    def test_bring_back_is_there_after_a_discard_and_a_save(self):
        self.service.aside_count.return_value, self.service.aside_words.return_value = 2, DISCARDED
        self.ws.tell(DISCARDED, actions=("bring",))
        self.assertEqual(self.line(), (DISCARDED, ("bring",)))
        self.card().go.invoke()
        self.answer()
        self.assertTrue(set(self.line()[1]) & set(canvas_say.BRINGS), self.line())

    def test_bring_back_is_there_after_a_save_and_a_stroke(self):
        """Without the save all of it stayed. With it the first stroke took the whole line, and Hold for original as well."""
        self.service.aside_count.return_value = 2
        canvas_save.kept(self.ws, taken=2)
        self.card().go.invoke()
        self.answer()
        self.assertIn("others", self.line()[1])
        self.service.last_save.changed = True
        self.assertIsNotNone(self.line())
        self.assertIn("others", self.line()[1])


# 2 the lines of several pictures ------------------------------------------------------------------------------------------


class TheirLines(Photo):
    def test_saved_goes_once_that_picture_has_changed_whichever_was_saved_last(self):
        """Two photos were saved, one after the other, and then something was done in the first one again: "Saved: Lake edited.jpg.
        Whatever PhotoCraft asks when you close it, Lake.jpg stays as it is." Whoever closes it then loses the stroke."""
        svc, pc = self.kept()
        castle = self.opened(pc, path=str(self.profile / "Castle.jpg"))
        self.ws.told = None  # the next run
        self.job(svc, "fill", after.ONE)
        self.keep(svc, pc)
        pc.active = 0
        self.save(svc, pc)
        self.assertIn("Saved: Lake edited.jpg.", self.line()[0])
        pc.active = pc.docs.index(castle)
        self.save(svc, pc)
        self.assertIn("Saved: Castle edited.jpg.", self.line()[0])
        pc.active = 0
        self.look(svc, pc)
        self.assertIn("Saved: Lake edited.jpg.", self.line()[0], "nothing has changed yet")
        pc._step(pc.artist, "Brush")
        self.look(svc, pc)
        self.assertNotIn("Saved: Lake edited.jpg.", (self.line() or [""])[0])

    def test_kept_goes_with_its_undo_whichever_was_kept_last(self):
        svc, pc = self.kept()
        castle = self.opened(pc)
        self.cut_out(svc, pc, castle)  # no run, so the line about the lake waits under this one
        pc.active = 0
        self.look(svc, pc)
        self.assertIn("Kept.", self.line()[0])
        pc.undo()
        self.look(svc, pc)
        self.assertEqual(pc.root_names(), ["Logos", "Background"])
        self.assertNotIn("Kept.", (self.line() or [""])[0])

    def test_another_open_picture_of_that_name_has_no_line(self):
        svc, pc = self.kept(results.REMOVAL)
        self.opened(pc, "Lake.jpg", str(self.profile / "other" / "Lake.jpg"))
        self.look(svc, pc)
        self.assertIsNone(self.line())

    def test_a_photo_that_was_closed_and_opened_again(self):
        """PhotoCraft names no file for a photo that Roodini has opened or that was dropped onto it. Closed without saving, to begin anew,
        and opened again, it had "Kept. … The new version is not saved yet." over it."""
        svc, pc = self.service()
        pc.artist["path"] = None
        self.job(svc, "fill", after.ONE)
        self.keep(svc, pc)
        self.assertIn("Kept.", self.line()[0])
        pc.close(pc.artist)
        pc.active = None
        self.look(svc, pc)
        self.assertIsNone(self.line())
        self.opened(pc, "Lake.jpg")
        self.look(svc, pc)
        self.assertIsNone(self.line())

    def test_bring_back_is_there_after_a_cut_out_that_was_undone(self):
        svc, pc = self.made(params=results.REMOVAL)
        self.keep(svc, pc, "none")
        self.assertEqual((self.line(), svc.aside_count()), ((DISCARDED, ("bring",)), 3))
        self.cut_out(svc, pc, pc.artist)
        pc.undo()
        self.look(svc, pc)
        self.assertEqual(svc.aside_count(), 3)
        self.assertTrue(set(self.offers()) & set(canvas_say.BRINGS), self.line())


# 3 PhotoCraft's own Save -------------------------------------------------------------------------------------------------


class AfterCtrlS(Photo):
    """The guide: "Save makes a PSD, a file of PhotoCraft's own with all the layers, to go on another day."."""

    def test_before_is_the_photo_as_it_was(self):
        """Both halves were the new version, with Before written on one of them."""
        svc, pc = self.kept()
        self.assertGreater(self.left_half(svc.read_picture())[1], 150)
        self.ctrl_s(pc)
        self.look(svc, pc)
        was = self.left_half(svc.read_picture())
        self.assertTrue(was is None or was[1] > 150, was)

    def test_the_question_before_the_photo_itself_is_replaced(self):
        """"There is a file called Lake.jpg already." and [Replace it], without a word that it is the photo and cannot be undone."""
        svc, pc = self.kept()
        with self.assertRaises(save_picture.Exists) as asked:
            save_picture.save(svc.read_picture(), self.profile, "Lake", "jpg")
        self.assertTrue(asked.exception.photo)
        self.ctrl_s(pc)
        self.look(svc, pc)
        with self.assertRaises(save_picture.Exists) as asked:
            save_picture.save(svc.read_picture(), self.profile, "Lake", "jpg")
        self.assertTrue(asked.exception.photo, "it is the person's photo still")

    def test_the_date_and_the_mark_of_the_photo_go_along(self):
        self.photo.unlink()
        made = save_picture.Ready("Lake.jpg", Image.new("RGB", results.SIZE, GREEN), steps=(Step(MADE, "FLUX 3"),), made=True)
        save_picture.save(made, self.profile, "Lake", "jpg", say=True)
        with Image.open(self.photo) as im:
            exif, xmp = im.getexif(), im.info["xmp"]
            exif[DATE] = TAKEN
            im.save(self.photo, exif=exif, xmp=xmp)
        svc, pc = self.kept()

        def written(name):
            path = save_picture.save(svc.read_picture(), self.profile, name, "jpg")
            with Image.open(path) as im:
                return im.getexif().get(DATE), save_picture.marked(path)[0]

        self.assertEqual(written("one"), (TAKEN, save_picture.MADE_BY_AI))
        self.ctrl_s(pc)
        self.look(svc, pc)
        self.assertEqual(written("two"), (TAKEN, save_picture.MADE_BY_AI))

    def test_the_line_stays_with_its_picture(self):
        """Bring back the others, Hold for original and Save a picture… went with the tab's old name."""
        svc, pc = self.kept(results.REMOVAL)
        self.assertEqual(self.offers(), ("save", "others", "hold"))
        self.ctrl_s(pc)
        self.look(svc, pc)
        self.assertEqual(svc.aside_count(), 2)
        self.assertTrue({"others", "hold"} <= set(self.offers()), self.line())


class TheFileIsNotTheOriginalAnyMore(Photo):
    """Roodini knows it only until the next Keep."""

    def compared(self, svc):
        """The color of what Compare calls Original while the results of one more removal wait; None where it offers none."""
        stage = results.App._stage

        def staged(app, image, *args):
            image.source = Image.new("RGBA", results.SIZE, (*RED, 255)), (0, 0)
            return stage(app, image, *args)

        with patch.object(results.App, "_stage", staged):
            self.job(svc, "fill", after.ONE)
        first = svc.review.beginning()
        return first and first.picture(None, (0, 0, *results.SIZE), results.SIZE).getpixel((3, 3))

    def test_after_replace_it_and_one_more_keep(self):
        """"Kept. Your photo file is as it was." It was not: Replace it had put the first version there."""
        svc, pc = self.kept()
        self.save(svc, pc, replace=True)
        self.assertIsNone(self.left_half(svc.read_picture()))
        self.job(svc, "fill", after.ONE)
        self.keep(svc, pc)
        was = self.left_half(svc.read_picture())
        self.assertEqual((canvas_save.UNCHANGED in self.line()[0], was, self.compared(svc)), (False, None, None))

    def test_after_flatten_ctrl_s_and_one_more_keep(self):
        svc, pc = self.kept()
        self.flattened(svc, pc)
        self.assertEqual((svc.last_keep.saved, self.left_half(svc.read_picture())), ("Lake.jpg", None))
        self.job(svc, "fill", after.ONE)
        self.keep(svc, pc)
        self.assertEqual((canvas_save.UNCHANGED in self.line()[0], self.left_half(svc.read_picture())), (False, None))

    def test_after_a_keep_in_another_picture(self):
        svc, pc = self.kept()
        self.save(svc, pc, replace=True)
        self.opened(pc)
        self.job(svc, "fill", after.ONE)
        self.keep(svc, pc)
        pc.active = 0
        self.look(svc, pc)
        self.assertIsNone(self.left_half(svc.read_picture()))

    def test_before_and_after_was_chosen_before_the_file_was_written(self):
        """The card was open with it, and then came Flatten Image and Ctrl+S. Save made a file of twice the new version."""
        svc, pc = self.kept()
        ready = svc.read_picture()
        self.assertGreater(self.left_half(ready)[1], 150)
        self.flattened(svc, pc)
        again = svc.picture_again(ready)  # what the card does when Save is pressed
        with contextlib.suppress(save_picture.NotSaved):
            path = save_picture.save(again, self.profile, "both", "png", both=True, worded=False, replace=True)
            with Image.open(path) as im:
                self.assertGreater(im.convert("RGB").getpixel((3, 3))[1], 150)


class TheGuide(unittest.TestCase):
    def test_what_happens_to_a_photo_of_one_layer_when_it_is_closed(self):
        """"Choose Layer › Flatten Image first", says the guide, and a little above: "A JPG stays as it is, whatever you answer". Then PhotoCraft's
        Save writes into the photo itself (live, 0.25: "Saved tulips.jpg: lossy compression")."""
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("Flatten Image** first", text)
        told = next(part for part in text.split("\n\n") if part.startswith("**When you close the picture"))
        if "whatever you answer" in told:
            self.assertRegex(told, r"(?i)flatten|one layer|single layer|merge")


# 4 the note about AI ------------------------------------------------------------------------------------------------------


class TheNoteAboutAI(Photo):
    def note(self, svc):
        return save_picture.note(svc.read_picture())

    def test_not_on_a_photo_that_is_as_it_was(self):
        """The marks of a file that a web site then shows: "Edited with AI", on a photo that nothing was done to."""
        svc, pc = self.kept()
        self.assertIn("RORem", self.note(svc)[1])
        found = {}
        pc.undo()
        self.look(svc, pc)
        found["undone"] = self.note(svc)
        self.opened(pc, "Lake.jpg", str(self.profile / "other" / "Lake.jpg"))
        self.look(svc, pc)
        found["another picture of that name"] = self.note(svc)
        for doc in list(pc.docs):
            pc.close(doc)
        self.opened(pc, "Lake.jpg", str(self.photo))
        self.look(svc, pc)
        found["closed and opened again"] = self.note(svc)
        self.assertEqual(found, dict.fromkeys(found, ("", "")))

    def test_but_on_one_that_ai_has_changed_under_whatever_name(self):
        """"Roodini knows of no AI in this picture, so it says nothing." It had known until the tab was called Lake.psd."""
        svc, pc = self.kept()
        self.ctrl_s(pc)
        self.look(svc, pc)
        pc.artist["layers"] = [results.pixel(next(pc.ids), "Background")]
        pc._step(pc.artist, "Flatten Image")
        self.look(svc, pc)
        self.assertEqual(self.note(svc)[0], save_picture.EDITED_WITH_AI)

    def test_and_on_a_cut_out_of_a_generated_picture(self):
        """The fox of another day, cut out a moment ago: Roodini itself has hidden the layer that says so."""
        svc, pc = self.service([results.pixel(3, "Generate: a fox · FLUX 3")])
        self.assertEqual(self.note(svc)[0], save_picture.MADE_BY_AI)
        self.cut_out(svc, pc, pc.artist)
        self.assertNotEqual(self.note(svc), ("", ""))


# 5 looks at the original ----------------------------------------------------------------------------------------------------


class WhileResultsWait(Photo):
    def test_undone_while_the_original_is_held_and_redone(self):
        """The card is back and says "1 of 3", and the photo shows none of them. A click on the first small picture does nothing."""
        svc, pc = self.made(params=results.REMOVAL)
        first = svc.layers[0].id
        self.look(svc, pc)
        self.hold(svc, True)
        self.assertFalse(pc.row(first)["visible"])
        pc.undo()
        self.look(svc, pc, 3)
        self.hold(svc, False)
        self.assertEqual((svc.layers, svc.state.ended), ([], "undone"))
        pc.redo()
        self.look(svc, pc, 4)
        self.assertEqual((len(svc.layers), svc.state.shown), (3, 0))
        self.assertTrue(pc.row(first)["visible"], "the card says that this one is shown")

    def test_keep_from_another_picture_after_a_look(self):
        """Let go when the castle was in front already. Keep, Discard and the small pictures said "the results are busy" there."""
        svc, pc = self.made(params=results.REMOVAL)
        self.look(svc, pc)
        self.hold(svc, True)
        self.opened(pc)
        self.hold(svc, False)
        self.look(svc, pc)
        self.assertEqual(svc.state.review_where, "Lake.jpg")
        svc.keep("selected")
        pc.active = 0
        self.look(svc, pc)
        self.assertEqual([pc.row(layer)["visible"] for layer in svc.last_keep.results], [True])

    def test_an_undo_long_after_the_keep(self):
        """A full History that has lost the Keep: one stroke taken back, and "The result you kept was undone." stood there."""
        svc, pc = self.service()
        for _ in range(9):
            pc._step(pc.artist, "Brush")
        self.job(svc, "fill", after.ONE)
        self.keep(svc, pc)
        pc.cap = len(pc.artist["history"])  # it is just full
        for _ in range(pc.cap + 2):
            pc._step(pc.artist, "Pencil")
        self.look(svc, pc)
        self.assertIn("Kept.", self.line()[0])
        pc.undo()  # the last stroke
        self.look(svc, pc)
        self.assertIn("Object Removal · RORem", pc.root_names())
        self.assertIn("Kept.", (self.line() or [""])[0])


class AfterKeep(looking.Rig):
    """Hold for original after Keep, and a cut-out, on the stand-in of test_look_back."""

    def setUp(self):
        super().setUp()
        real = self.pc.run

        def run(command, **params):
            found = real(command, **params)
            if command == "layer.setProps" and "visible" in params and not self.pc.eyes_count:
                self.pc.front().revision += 1  # as in PhotoCraft, where it is no step but a change (notes of the first review)
            return found

        self.pc.run = run
        self.ws.width, self.ws.slim, self.ws.live, self.ws.panel, self.ws.mode = 1500, lambda: False, None, Mock(), "fill"
        self.ws.bar.prefs = {}
        tour = patch.object(canvas_save.guide_card, "tour_is_due", return_value=False)
        tour.start()
        self.addCleanup(tour.stop)

    def offers(self):
        told = canvas_save.now(self.ws, self.ws.told)
        return told["actions"] if told else ()

    def test_save_as_before_the_layers_are_back(self):
        """Ctrl+S right after a look: the dialog was in the way, and then the tab had another name. All of Roodini's changes stayed
        switched off, in the picture and in the file."""
        self.layer("Object Removal · LaMa")
        self.follow()
        before = self.eyes()
        self.hold(True)
        self.pc.modal = True
        self.hold(False)
        self.picture.name, self.picture.path = "photo.psd", "C:/art/photo.psd"
        self.pc.modal = False
        for _ in range(3):
            self.follow()
        self.assertEqual(self.eyes(), before)

    def test_esc_during_a_cut_out_leaves_the_photo_as_it_was(self):
        """The guide: "Cancel or Esc stops it, and the picture is as it was." Where the person has PhotoCraft leave eyes out of its History,
        the way back through the History does not switch them on, and all of the photo is hidden."""
        self.pc.option = self.pc.eyes_count = False
        self.click()
        self.over()
        before, history = self.eyes(), list(self.picture.history)
        reached, go, real = threading.Event(), threading.Event(), self.pc.run

        def run(command, **params):
            if command == "layer.fillBehind":
                reached.set()
                go.wait(picking.LONG)
            return real(command, **params)

        with patch.object(self.pc, "run", run):
            self.picks.add(Pick("white"))
            self.until(reached.is_set)
            self.assertTrue(self.picks.cancel())
            go.set()
            self.picks._worker.join(picking.LONG)
        self.turn()
        self.assertEqual(self.picks.told.kind, "stopped")
        self.assertEqual((self.eyes(), self.picture.history), (before, history))

    def test_undo_is_there_after_a_look(self):
        self.click()
        self.over()
        self.picks.add(Pick("cut"))
        self.over()
        self.follow()
        self.assertIn("undo", self.offers())
        self.hold(True)
        self.hold(False)
        self.follow()
        self.assertIn("undo", self.offers(), "a look is no change of the picture")

    def test_the_hold_button_does_not_blink(self):
        """Select reads a photo with layers through a copy that is in front for a moment: the button went and the others moved."""
        self.layer("Object Removal · LaMa")
        self.svc._note_keep(self.svc.bridge.active_image(), [SimpleNamespace(id=self.picture.layers[0]["id"])])
        canvas_save.kept(self.ws)
        self.follow()
        self.assertIn("hold", self.offers())
        seen = self.snapshot()
        self.pc.add(bridgeio.Doc("Roodini export", Image.new("RGBA", picking.CANVAS)))
        self.ws.bar.watcher.snapshot = lambda: seen  # menu.Watcher goes on telling of the artist's own picture
        self.follow()
        self.assertIn("hold", self.offers())


if __name__ == "__main__":
    unittest.main()
