# SPDX-License-Identifier: Apache-2.0
"""0.57: which open picture is which (pictures), a Keep that is never seen undone, and PhotoCraft's list of recent files.

The real Service and bridge on the in-memory PhotoCraft of test_after_keep. Here it can also take one state out of the middle of its
History, and tells a number for every picture, both as tried with PhotoCraft 0.25 (2026-12-31)."""

import sys
import unittest
from pathlib import Path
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
from PIL import Image  # noqa: E402
from roodini_photocraft import canvas_actions, canvas_save, layer_steps, recent_files, save_picture  # noqa: E402
from roodini_photocraft.after_keep import Kept  # noqa: E402
from roodini_photocraft.bridge import PictureGone  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.pictures import Picture, Pictures  # noqa: E402
from roodini_photocraft.recent_files import RecentFiles, tidied  # noqa: E402


def view(name="Lake.jpg", layers=(1,), history=("Open",), *, path="", number=None, index=0):
    tab = {"index": index, "name": name, "path": path or None}
    doc = {"name": name, "history": list(history), "layers": [{"id": i, "name": f"Layer {i}", "kind": "Pixel", "visible": True} for i in layers],
           **({"historySelection": {"documentId": number}} if number else {})}
    return {"session": {"active": index, "documents": [tab]}, "document": doc}


class WhichIsWhich(unittest.TestCase):
    def setUp(self):
        self.known = Pictures(lambda tab, _doc: Path(tab["path"]) if tab.get("path") else None)

    def test_another_name_and_the_same_picture(self):
        for number in (None, "7"):
            with self.subTest(number):
                self.setUp()
                lake = self.known.look(view(path="C:/a/Lake.jpg", number=number))
                self.assertIs(self.known.look(view("Lake.psd", path="C:/a/Lake.psd", number=number)), lake)
                self.assertEqual((lake.name, lake.path, lake.photo), ("Lake.psd", "C:/a/Lake.psd", Path("C:/a/Lake.jpg")))
                self.assertIs(self.known.of({"index": 0, "name": "Lake.psd", "path": "C:\\a\\lake.psd"}), lake)

    def test_the_same_name_and_another_picture(self):
        lake = self.known.look(view())
        self.assertIsNot(self.known.look(view(layers=(2,), history=("Open",))), lake, "closed and opened again")
        self.assertFalse(lake.same(self.known.of({"index": 0, "name": "Lake.jpg"})))

    def test_all_layers_have_become_one_with_a_new_number(self):
        lake = self.known.look(view(layers=(1, 2), history=("Open", "Brush")))
        self.assertIs(self.known.look(view(layers=(9,), history=("Open", "Brush", "Flatten Image"))), lake)
        self.assertIs(self.known.look(view(layers=(1, 2), history=("Open", "Brush"))), lake, "and undone")
        other = self.known.look(view("Lake.jpg", (12,), ("Open", "Brush", "Flatten Image", "Brush"), number="8"))
        self.assertIs(other, lake, "one that tells its number only now")
        self.assertIsNot(self.known.look(view("Lake.jpg", (13,), ("Open", "Brush", "Flatten Image", "Brush", "Brush"), number="9")), lake)

    def test_a_tab_of_roodinis_own_is_no_picture(self):
        self.assertIsNone(self.known.look(view("Roodini export")))
        self.assertIsNone(self.known.look({"session": {"active": None, "documents": []}, "document": None}))
        self.assertEqual(self.known.all, [])

    def test_one_that_was_never_looked_at_goes_by_its_name_and_file(self):
        a, b = Picture("Lake.jpg", "C:/a/Lake.jpg"), Picture("Lake.jpg", "C:/b/Lake.jpg")
        self.assertEqual((a.same(b), a.same(Picture("Lake.jpg")), a.same(Picture("lake.png")), a.same(None)), (False, True, False, False))

    def test_a_file_with_layers_of_roodinis_shows_no_original(self):
        """Yesterday's work, opened to go on: both halves of Before and after had the change."""
        with_ours = view("Lake.psd", path="C:/a/Lake.psd")
        with_ours["document"]["layers"][0]["name"] = "Object Removal \u00b7 LaMa"
        self.assertFalse(self.known.look(with_ours).as_it_was())
        self.assertTrue(self.known.look(view("Mine.psd", (5,), path="C:/a/Mine.psd")).as_it_was())


class Editor(after.Editor):
    """With "Allow Non-Linear History". ``seen``: the layers that show after every command in the artist's picture."""

    def __init__(self, *args, **options):
        self.single, self.refuse, self.seen, self.deselects, self.prefs = False, "", [], 0, {}
        super().__init__(*args, **options)

    def run(self, command, **p):
        if command == self.refuse:
            raise ControlError("engine.execute: a modal dialog is open")
        doc = self.docs[self.active]
        if command == "prefs.get":
            if p["path"] not in self.prefs:
                raise ControlError("prefs.get: unknown preference")
            return self.prefs[p["path"]]
        if command == "prefs.set":
            self.prefs.update(p["values"])
            return None
        if command == "history.options":
            self.single = p.get(layer_steps.SINGLE, self.single)
            return {layer_steps.SINGLE: self.single, layer_steps.OPTION: False}
        if command == "history.deleteState" and self.single:
            state = p["state"]
            assert 0 < state < len(doc["history"]) - 1, "the oldest and the newest stay"
            for what in ("history", "states", "marks"):
                del doc[what][state]
            doc["revision"] += 1
            return {}
        if command == "layer.setProps" and "layers" in p:
            for layer in p["layers"]:
                self.row(layer, doc)["visible"] = p["visible"]
            doc["revision"] += 1
            return {}
        found = super().run(command, **p)
        if doc is self.artist:
            self.seen.append({row["id"] for row, _depth, _parent in self.rows(doc["layers"]) if row["visible"]})
        return found


class Rig(after.Rig):
    def setUp(self):
        super().setUp()
        patched = patch.object(results, "Editor", Editor)
        patched.start()
        self.addCleanup(patched.stop)


class AKeepIsNeverSeenUndone(Rig):
    """"For one moment the red balloon came back, with a dotted line around it. I thought I had undone it." """

    def test_whatever_is_kept(self):
        for what, kind, params in (("a removal", "fill", after.ONE), ("one of three", "fill", results.REMOVAL), ("an edit", "fill", results.EDIT),
                                   ("a picture into the marking", "generate", results.GENERATE)):
            with self.subTest(what):
                svc, pc = self.made(kind, params)
                before, tabs, pc.seen = list(pc.artist["history"]), len(pc.commands("app.open")), []
                shown = svc.layers[0].id
                svc.keep("selected")
                self.assertTrue(all(shown in seen for seen in pc.seen), pc.seen)
                self.assertEqual((len(pc.commands("app.open")), pc.single), (tabs, False), "nothing is built, and the option is as it was")
                self.assertEqual((len(pc.artist["history"]), pc.artist["mark"], len(pc.artist["layers"])), (len(before), None, 3))
                self.assertEqual((svc.last_keep.results, pc.row(shown)["visible"]), (frozenset({shown}), True))
                pc.undo()
                self.assertEqual((pc.artist["mark"], pc.root_names()), (after.MARK, ["Logos", "Background"]), "one Undo takes all of it back")

    def test_the_larger_canvas_of_an_expand_stays(self):
        """At its left edge, at 100%, he was in the middle after Keep: the canvas had been the old one for a moment."""
        svc, pc = self.made("expand", {"left": 8, "variations": 2}, None)
        sizes, run = set(), pc.run

        def watched(command, **p):
            found = run(command, **p)
            sizes.add(pc.artist["width"])
            return found

        with patch.object(pc, "run", watched):
            svc.keep("selected")
        self.assertEqual(sizes, {results.SIZE[0] + 8})

    def test_in_a_full_history(self):
        svc, pc = self.service()
        for _ in range(9):
            pc._step(pc.artist, "Pencil")
        pc.cap = len(pc.artist["history"])
        self.job(svc, "fill", results.REMOVAL)
        svc.keep("selected")
        self.assertEqual((pc.root_names()[0], len(svc.layers)), ("Object Removal \u00b7 RORem", 0))
        self.assertLessEqual(len(pc.artist["history"]), pc.cap)
        pc.undo()
        self.assertEqual((pc.root_names(), pc.artist["history"][-1]), (["Logos", "Background"], "Pencil"))

    def test_a_dialog_in_the_middle_of_it(self):
        """The option is the artist's: it is put back as soon as PhotoCraft lets Roodini, and before steps are taken back together."""
        svc, pc = self.made(params=results.REMOVAL)
        run = pc.run

        def refuses(command, **p):
            if command == "history.deleteState":
                pc.refuse = "history.options"
                raise ControlError("engine.execute: a modal dialog is open")
            return run(command, **p)

        with patch.object(pc, "run", refuses):
            svc.keep("selected")
        self.assertEqual((pc.root_names()[0], pc.single), ("Object Removal \u00b7 RORem", True))
        pc.refuse = ""
        svc._follow_look(pc.call("ui.inspect"))
        self.assertFalse(pc.single)
        pc.single = pc.single_owed = True
        svc.bridge.rewind(svc.bridge.active_image(), 1)
        self.assertEqual((pc.artist["history"], pc.single), (["Open"], False))

    def test_the_artists_own_setting_stays(self):
        svc, pc = self.made(params=results.REMOVAL)
        pc.single = True
        svc.keep("selected")
        self.assertTrue(pc.single)


class WhatIsSelected(Rig):
    """"command select.deselect is not available right now: no selection", in orange at the foot of PhotoCraft's window."""

    def test_nothing_is_asked_where_nothing_is_selected(self):
        svc, pc = self.service()
        self.assertFalse(svc.bridge.deselect(svc.bridge.active_image()))
        svc.bridge.unmark(svc.bridge.active_image(), True)
        key = "clicked"
        with patch.object(canvas_actions, "active", return_value=(0, {"hasSelection": False})):
            canvas_actions.run_editor(svc, "deselect", key)
        self.assertEqual(pc.commands("select.deselect"), [])
        pc.select(after.MARK)
        self.assertTrue(svc.bridge.deselect(svc.bridge.active_image()))
        self.assertIsNone(pc.artist["mark"])


class WhatIsKnownOfAPicture(Rig):
    def test_a_flattened_photo_long_after_the_keep(self):
        """Its Keep has left a full History. The note about AI is still due; and not once all of it is undone."""
        svc, pc = self.made()
        svc.keep("selected")

        def look():
            svc._follow_look(pc.call("ui.inspect"))
            return svc.last_keep.undone

        self.assertFalse(look())
        before = {key: pc.artist[key] for key in ("states", "history", "marks")}
        before = {key: list(value) for key, value in before.items()}
        pc.artist["layers"] = [results.pixel(77, "Background")]
        pc._step(pc.artist, "Flatten Image")
        self.assertFalse(look())
        pc.cap = 5
        for _ in range(9):
            pc._step(pc.artist, "Pencil")
            self.assertFalse(look())
        self.assertTrue(svc.read_picture().touched)
        pc.artist.update({key: value[:-1] for key, value in before.items()}, layers=results.artist_layers())
        self.assertTrue(look())
        self.assertFalse(svc.read_picture().touched)

    def test_what_was_kept_before_an_undone_step_counts_again(self):
        first, second = Kept("Lake.jpg"), Kept("Lake.jpg", undone=True)
        self.assertIs(Picture("Lake.jpg", keeps=[first, second]).keep, first)
        first.undone = True
        self.assertIs(Picture("Lake.jpg", keeps=[first, second]).keep, second)
        self.assertIsNone(Picture("Lake.jpg").keep)

    def test_a_patch_is_no_ai_also_after_flatten_image(self):
        svc, pc = self.service()
        self.job(svc, "fill", after.ONE)
        svc.layers[0].name = "Object Removal \u00b7 Patch without AI"
        svc.keep("selected")
        pc.artist["layers"] = [results.pixel(77, "Background")]
        pc._step(pc.artist, "Flatten Image")
        svc._follow_look(pc.call("ui.inspect"))
        self.assertFalse(svc.read_picture().touched)

    def test_the_picture_a_card_was_opened_for_is_read_from_another_one(self):
        svc, pc = self.service()
        lake = svc.pictures.look(pc.call("ui.inspect"))
        pc._step(pc._new_doc("Castle.jpg", results.SIZE, [results.pixel(next(pc.ids), "Background")]), "Open")
        self.assertEqual((svc.read_picture(lake).whose, pc.docs[pc.active]["name"]), (lake, "Castle.jpg"))
        pc.close(pc.artist)
        with self.assertRaises(PictureGone):
            svc.read_picture(lake)

    def test_save_as_while_the_card_is_open(self):
        """The picture was taken for closed: "Anything you changed after you opened Save a picture may be missing in it"."""
        svc, pc = self.made()
        svc.keep("selected")
        ready = svc.read_picture()
        pc.save_as("photo.psd", "C:/art/photo.psd")
        self.assertFalse(svc.picture_again(ready).unsure)

    def test_bring_back_belongs_to_its_picture(self):
        svc, _pc = self.made(params=results.REMOVAL)
        svc.keep("selected")
        lake = svc.last_keep.picture
        self.assertEqual((svc.aside_count(), svc.aside_count(lake), svc.aside_count(Picture("Castle.jpg")), svc.aside_all()), (2, 2, 0, False))


class TheCard(saving.Rig):
    def test_the_format_is_remembered_as_the_ticks_are(self):
        card = self.card()
        card.kinds["png"].invoke()
        self.assertEqual(self.bar.prefs[canvas_save.KIND], "png")
        self.ws.panel(None)
        self.assertEqual(self.card().kind, "png")
        self.ws.side.save.kinds["jpg"].invoke()
        self.ws.panel(None)
        self.assertEqual(self.card().kind, "jpg")
        self.ws.panel(None)
        self.ready = save_picture.Ready("Lake.jpg", Image.new("RGBA", (32, 24)), photo=self.photo, see_through=True)
        self.assertEqual(self.card().kind, "png", "nothing see-through is lost without being asked for")
        self.assertEqual(self.bar.prefs[canvas_save.KIND], "jpg", "and that was no choice of the person's")

    def test_it_says_how_the_layers_are_kept(self):
        self.card()

        def words(widget):
            own = [str(widget.cget("text"))] if "text" in widget.keys() else []  # noqa: SIM118 - Tk's own list of options
            return own + [text for child in widget.winfo_children() for text in words(child)]

        self.assertIn(canvas_save.LAYERS, words(self.ws.side.body))

    def test_a_picture_that_was_closed_is_called_so(self):
        self.service.read_picture.side_effect = PictureGone("the document is no longer open")
        self.assertEqual(self.card().problem["text"], canvas_save.CLOSED)

    def test_once_photocraft_has_saved_it_nothing_is_asked(self):
        lake = Picture("Lake.jpg", str(self.photo), layers={1})
        keep = Kept("Lake.jpg", picture=lake)
        lake.keeps, self.service.last_keep = [keep], keep
        self.ready = save_picture.Ready("Lake.jpg", Image.new("RGB", (32, 24)), photo=self.photo, steps=self.ready.steps, whose=lake)
        self.card().go.invoke()
        self.answer()
        self.assertIn(canvas_save.ASKS, self.line()[0])
        keep.saved = "Lake.psd"
        self.assertEqual(self.line()[0], f"Saved: Lake edited.jpg. {canvas_save.AT_THE_END}")

    def test_the_saved_file_goes_to_the_start_page(self):
        self.card().go.invoke()
        self.answer()
        self.service.recent.saved.assert_called_once_with(self.folder / "Lake edited.jpg")


class TheStartPage(Rig):
    """"Three grey empty things called Roodini mask, Roodini layer and Roodini layer 2, and no Harbour 2025 edited." """

    def setUp(self):
        super().setUp()
        self.own = self.profile / "exchange"
        self.lake = str(self.profile / "Lake.jpg")
        self.gray = [f"{self.own}/Roodini mask.png", str(self.own / "photo-1" / "Owl.jpg")]

    def test_roodinis_own_go_and_the_new_file_comes_first(self):
        files, opened = tidied([*self.gray, self.lake], {self.gray[0]: 5, self.lake: 4}, self.own)
        self.assertEqual((files, opened), ([self.lake], {self.lake: 4}))
        new = self.profile / "Lake edited.jpg"
        files, opened = tidied([self.gray[0], self.lake, str(new).replace("\\", "/")], {self.lake: 4}, self.own, new)
        self.assertEqual((files, sorted(opened)), ([str(new), self.lake], sorted([str(new), self.lake])))
        self.assertEqual(tidied([self.lake], {}, self.own, new, 1)[0], [str(new)])

    def service_with(self, **prefs):
        svc, pc = self.service()
        svc.recent = RecentFiles(pc, svc.bridge)
        pc.prefs = {recent_files.FILES: [*self.gray, self.lake], recent_files.OPENED: {self.lake: 4}, recent_files.MANY: 20, **prefs}
        return svc, pc

    def look(self, svc, pc, **more):
        svc._follow_look({**pc.call("ui.inspect"), **more})
        return pc.prefs.get(recent_files.FILES)

    def test_after_a_run_and_after_a_save(self):
        svc, pc = self.service_with()
        self.assertEqual(self.look(svc, pc), [self.lake], "what an earlier run has left")
        asked = len(pc.commands("prefs.get"))
        self.look(svc, pc)
        self.assertEqual(len(pc.commands("prefs.get")), asked, "it is not asked at every look")
        self.job(svc, "fill", after.ONE)
        pc.prefs[recent_files.FILES] = [*self.gray, self.lake]
        self.assertEqual(self.look(svc, pc), [self.lake])
        new = self.profile / "Lake edited.jpg"
        svc.recent.saved(new)
        self.assertEqual(self.look(svc, pc, dialogs=[{"id": 1}]), [self.lake], "not while a dialog is open")
        self.assertEqual(self.look(svc, pc), [str(new), self.lake])

    def test_a_photocraft_that_does_not_know_the_list(self):
        svc, pc = self.service_with()
        pc.prefs = {}
        svc.recent.saved(self.profile / "Lake edited.jpg")
        self.assertIsNone(self.look(svc, pc))
        self.assertEqual(pc.prefs, {})
        svc, pc = self.service_with(**{recent_files.FILES: "none"})
        self.assertEqual(self.look(svc, pc), "none")


class ACutOutOfAnotherDay(unittest.TestCase):
    def test_what_lies_under_cut_outs(self):
        from roodini_photocraft.cut_out import beneath

        def row(layer, visible, *children):
            return {"id": layer, "name": str(layer), "visible": visible, **({"children": list(children)} if children else {})}

        tree = [row(6, True), row(5, False), row(4, False, row(3, True)), row(2, False), row(1, False)]
        shown = beneath(tree, {6: (5, 4), 5: (1,)})
        self.assertEqual([r["visible"] for r in shown], [True, True, True, False, True])
        self.assertIs(beneath(tree, {}), tree)


if __name__ == "__main__":
    unittest.main()
