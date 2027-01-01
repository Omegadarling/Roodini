# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Review of round 1, identity. Two open pictures can share a name and a canvas size (IMG_0001.JPG from two
folders or cameras). Refine mask strokes, Expand margins and quick Undo, Redo or Grow clicks belong to the picture they
were made for, told apart by its file (a picture never saved: by its tab). Refine mask keeps kept strokes on show
when PhotoCraft has no selection, instead of switching to the pick tool that hides them and then refuses the pick.
No live editor, engine or network: the in-memory PhotoCraft of test_quiet_reads and withdrawn Tk windows."""

import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk unavailable") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_quiet_reads as quiet  # noqa: E402  (its in-memory PhotoCraft)
import test_r1_hand as hand  # noqa: E402  (the Canvas bar with a stand-in service)
from roodini_photocraft import canvas_actions, selection_advice, ui  # noqa: E402
from roodini_photocraft import canvas_expand as expand  # noqa: E402
from roodini_photocraft import canvas_select as select  # noqa: E402
from roodini_photocraft.bridge import PhotoCraftBridge  # noqa: E402
from roodini_photocraft.menu import DocInfo, Watcher  # noqa: E402
from roodini_photocraft.selection import Selection, key_for  # noqa: E402
from roodini_photocraft.selection_advice import picture_key  # noqa: E402
from test_r1_drafts import ExpandCase, TkCase, _Service, sync_run  # noqa: E402

NAME = "IMG_0001.JPG"
CAMERA_A, CAMERA_B = "D:/Camera A/IMG_0001.JPG", "D:/Camera B/IMG_0001.JPG"
# The Refine card's hint, and now its notice, while strokes wait for a selection (canvas_select._Refiner._changed).
WAITING = "There is no selection in PhotoCraft now. Make one, then press Refresh. Your mask changes stay."
READS = {"app.save", "image.duplicate", "select.saveSelection", "channel.duplicate"}


def photo(path, revision=3, **more):
    """One tab's document as ui.inspect reports it."""
    return {"name": NAME, "path": path, "width": 4000, "height": 3000, "revision": revision, "history": ["Open"],
            "hasSelection": False, "activeLayer": 1, "mode": "Rgb", **more}


class Tabs:
    """PhotoCraft's tabs as ui.inspect reports them: the session's rows and the document in front."""

    def __init__(self, *docs):
        self.docs, self.active = list(docs), 0

    def call(self, _method="ui.inspect", **_):
        rows = [{"index": i, "name": d["name"], "path": d.get("path"), "revision": d["revision"],
                 "width": d["width"], "height": d["height"]} for i, d in enumerate(self.docs)]
        return {"session": {"active": self.active, "documents": rows}, "document": dict(self.docs[self.active])}

    def run(self, command, **_):
        raise AssertionError(f"unexpected command {command}")


class WatcherTests(unittest.TestCase):
    def test_the_snapshot_names_the_tab_and_its_file(self):
        client = Tabs(photo(CAMERA_A), photo(CAMERA_B))
        watcher = Watcher(client, lambda _action: None)
        watcher.poll()
        first = watcher.snapshot()
        self.assertEqual((first["document"]["index"], first["document"]["path"]), (0, CAMERA_A))
        client.active = 1
        watcher.poll()
        second = watcher.snapshot()
        self.assertEqual((second["document"]["index"], second["document"]["path"]), (1, CAMERA_B))
        self.assertNotEqual(picture_key(first), picture_key(second))

    def test_another_file_of_the_same_name_that_moves_into_the_tab_is_seen(self):
        # Camera A's picture is in front and closes; camera B's, same name and revision, moves into tab 0 and shows.
        client = Tabs(photo(CAMERA_A), photo(CAMERA_B, width=6000, height=4000))
        watcher = Watcher(client, lambda _action: None)
        watcher.poll()
        del client.docs[0]
        watcher.poll()
        doc = watcher.snapshot()["document"]
        self.assertEqual((doc["index"], doc["path"], doc["width"], doc["height"]), (0, CAMERA_B, 6000, 4000))

    def test_a_picture_never_saved_has_no_file(self):
        client = Tabs(photo(None))
        watcher = Watcher(client, lambda _action: None)
        watcher.poll()
        self.assertEqual(watcher.snapshot()["document"]["path"], "")
        self.assertEqual(selection_advice.tab_file(client.call()), "")
        view = client.call()
        view["document"]["path"] = CAMERA_A  # a file only in the document's own reply still counts
        self.assertEqual(selection_advice.tab_file(view), CAMERA_A)


class PictureKeyTests(unittest.TestCase):
    @staticmethod
    def snapshot(index, path):
        return DocInfo(connected=True, name=NAME, index=index, width=4000, height=3000, mode="Rgb", revision=3,
                       active_layer=1, path=path).snapshot()

    def test_two_open_files_of_one_name_are_two_pictures(self):
        self.assertNotEqual(picture_key(self.snapshot(0, CAMERA_A)), picture_key(self.snapshot(1, CAMERA_B)))
        # The same file is one picture wherever its tab is: another tab that closes moves it.
        self.assertEqual(picture_key(self.snapshot(0, CAMERA_A)), picture_key(self.snapshot(2, CAMERA_A)))
        self.assertEqual(picture_key(self.snapshot(0, CAMERA_A)), (CAMERA_A, NAME, 4000, 3000))

    def test_pictures_never_saved_are_told_apart_by_their_tab(self):
        self.assertNotEqual(picture_key(self.snapshot(0, "")), picture_key(self.snapshot(1, "")))
        self.assertEqual(picture_key(self.snapshot(1, "")), (1, NAME, 4000, 3000))


def preview_text(panel):
    """The words on the Refine card's preview (``_Refiner.message``)."""
    canvas = panel.preview
    return " ".join(canvas.itemcget(item, "text") for item in canvas.find_all() if canvas.type(item) == "text")


class RefineCase(TkCase):
    """The Refine mask card (canvas_select.refine) on the in-memory PhotoCraft as test_r1_drafts.RefineMaskTests sets
    it up, with the real document watcher (menu.Watcher) between them, so the card sees each tab's file."""

    ARTIST_FILE = "C:/art/photo.png"  # the in-memory PhotoCraft's own; None: a picture never saved

    def setUp(self):
        super().setUp()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        (folder / "profile").mkdir()
        self.pc = quiet.FakePhotoCraft(folder / "exchange", layers=2, selection=quiet.chosen())
        self.pc.artist.path = self.ARTIST_FILE
        bridge = PhotoCraftBridge(self.pc, folder / "exchange", folder / "profile")
        self.service = _Service(Selection(bridge))
        self.service.start = Mock()
        self.watcher = Watcher(self.pc, lambda _action: None)

        def snapshot():
            self.watcher.poll()  # a watcher that has just looked
            return self.watcher.snapshot()

        view = SimpleNamespace(operation="replace", query=tk.StringVar(self.root, ""),
                               whole=SimpleNamespace(get=lambda: True), depth=tk.IntVar(self.root, 0))
        bar = SimpleNamespace(service=self.service, watcher=SimpleNamespace(snapshot=snapshot),
                              fonts=ui.fonts(self.root), call_soon=lambda fn, *args: fn(*args),
                              select_view_panel=view)
        self.ws = SimpleNamespace(notice=Mock(), panel=Mock(), sync=Mock(), width=1600, _pick_tool="mask",
                                  _selecting=None)
        self.card = SimpleNamespace(ws=self.ws, bar=bar, body=tk.Frame(self.root), close=Mock())
        self.card.body.pack()
        run = patch.object(select, "_run", side_effect=sync_run)
        run.start()
        self.addCleanup(run.stop)
        self.refresh = select.refine(self.card)
        self.panel = self.ws._refiner
        self.assertIsNotNone(self.panel.base)
        self.addCleanup(self.card.cleanup)

    def paint(self, *xs):
        for x in xs:
            point = SimpleNamespace(x=x, y=60)
            self.panel.press(point)
            self.panel.release(point)

    def other_tab(self, path):
        """Another tab with a picture of the same name and canvas size, and a selection of its own."""
        other = quiet.Doc(self.pc.artist.name, [{"id": 7, "name": "Layer 1", "visible": True,
                                                 "color": (200, 200, 30, 255)}],
                          selection=quiet.chosen((30, 20, 50, 40)))
        other.path = path
        self.pc.docs.append(other)
        return other

    def reads_since(self, mark):
        return [entry[0] for entry in self.pc.log[mark:] if entry[0] in READS]


class SameNameRefineTests(RefineCase):
    def test_strokes_for_one_photo_png_never_go_onto_another_open_photo_png(self):
        self.paint(100, 130, 160)
        other = self.other_tab("D:/elsewhere/photo.png")
        self.pc.active = 1  # the artist goes to the other photo.png in PhotoCraft
        self.refresh()
        self.assertFalse(self.panel.dirty, "the strokes for C:/art/photo.png were kept for D:/elsewhere/photo.png")
        self.assertIsNone(self.panel.source)
        self.assertEqual(preview_text(self.panel), select.OTHER_PICTURE)
        self.assertEqual(self.panel.apply["text"], "Refresh")
        self.assertTrue(self.panel.can_leave())  # nothing of the first picture holds the other tools back
        self.panel.submit()  # Refresh: the other picture and its own selection, without the strokes
        self.assertEqual(self.panel.key, key_for(1, self.pc.view(other)))
        self.assertEqual(self.panel.base.tobytes(), other.selection.tobytes())
        self.assertEqual(self.panel.strokes, [])
        self.assertEqual((self.panel.apply["text"], str(self.panel.apply["state"])), ("Apply mask", "disabled"))

    def test_a_layer_click_on_the_same_file_still_keeps_the_strokes(self):
        self.paint(100, 130)
        mark = len(self.pc.log)
        self.pc.artist.active_layer = 1
        self.refresh()
        self.assertEqual(self.reads_since(mark), [])
        self.assertEqual(len(self.panel.strokes), 2)
        self.assertFalse(self.panel.outdated)
        self.assertEqual(self.panel.key, self.watcher.snapshot()["documentKey"])
        self.assertEqual((self.panel.apply["text"], str(self.panel.apply["state"])), ("Apply mask", "normal"))


class NeverSavedRefineTests(RefineCase):
    ARTIST_FILE = None

    def test_pictures_never_saved_of_one_name_keep_their_strokes_apart(self):
        self.paint(100)
        self.other_tab(None)
        self.pc.active = 1
        self.refresh()
        self.assertFalse(self.panel.dirty, "the strokes for tab 0 were kept for tab 1")
        self.assertEqual(preview_text(self.panel), select.OTHER_PICTURE)


class NoSelectionRefineTests(RefineCase):
    def deselect(self):
        self.pc.artist.selection = None
        self.pc.step("Deselect")
        self.refresh()

    def test_refine_mask_or_overlay_without_a_selection_keeps_the_strokes_on_show(self):
        self.paint(100, 130)
        self.deselect()
        self.assertTrue(self.panel.outdated)
        self.assertEqual(self.panel.hint["text"], WAITING)
        for tool in ("mask", "overlay"):  # the Select toolbar's Refine mask and Overlay buttons
            with self.subTest(tool=tool):
                self.ws.notice.reset_mock()
                mark = len(self.pc.log)
                select._open(self.card, tool)
                self.assertEqual(self.panel.tool, "paint", "the pick tool hides the strokes and refuses picks")
                self.assertEqual(len(self.panel.strokes), 2)
                self.assertIsNotNone(self.panel.alpha)  # the mask and the strokes are still drawn
                self.assertTrue(self.panel.adjust.winfo_manager())
                self.assertEqual(self.panel.hint["text"], WAITING)
                self.ws.notice.assert_called_once_with(WAITING)
                self.assertEqual(self.reads_since(mark), [])
        # With a selection again, Refresh puts the strokes on it and Apply mask can use them.
        self.pc.artist.selection = quiet.chosen()
        self.pc.step("Rectangular Marquee")
        self.refresh()
        self.panel.submit()  # Refresh
        self.assertFalse(self.panel.outdated)
        self.assertEqual(len(self.panel.strokes), 2)
        self.assertEqual((self.panel.apply["text"], str(self.panel.apply["state"])), ("Apply mask", "normal"))

    def test_no_picture_in_front_says_so_and_keeps_the_strokes(self):
        self.paint(100)
        self.card.bar.watcher.snapshot = lambda: {"connected": True, "document": None, "waiting": False}
        self.refresh()
        select._open(self.card, "mask")
        self.ws.notice.assert_called_once_with("Open this picture in PhotoCraft to go on. Your mask changes stay.")
        self.assertEqual((self.panel.tool, len(self.panel.strokes)), ("paint", 1))

    def test_without_strokes_refine_mask_still_offers_a_pick(self):
        self.deselect()
        select._open(self.card, "mask")
        self.assertEqual(self.panel.tool, "click")
        self.ws.notice.assert_called_with("Make a selection first. Click an object in the preview to select it.")


class SameNameExpandTests(ExpandCase):
    @staticmethod
    def tab(index, path, revision=1):
        return DocInfo(connected=True, name="Photo.png", index=index, width=2000, height=1500, mode="Rgb",
                       revision=revision, active_layer=1, path=path).snapshot()

    def test_each_open_photo_png_keeps_its_own_margins_and_preview(self):
        for first, second in (("C:/Trip/Photo.png", "D:/Work/Photo.png"), ("", "")):  # saved, then never saved
            with self.subTest(files=(first, second)):
                self.ws._expand_drafts = {}
                self.pc = self.tab(0, first)
                panel = self.panel()
                self.load.call_args.args[2](Image.new("RGB", (320, 240), "blue"))  # tab 0's preview
                self.assertIsNotNone(panel.thumbnail)
                self.type(panel, ["640", "0", "640", "200"])
                self.pc = self.tab(1, second)  # the other Photo.png in front: same name and canvas size
                panel.refresh()
                self.assertEqual(panel.margins(), expand.ZERO, "tab 0's margins are shown and used for tab 1")
                self.assertIsNone(panel.thumbnail, "tab 0's picture is shown as tab 1's preview")
                self.type(panel, ["0", "64", "0", "64"])
                self.pc = self.tab(0, first, revision=2)  # back to the first, after a stroke there
                panel.refresh()
                self.assertEqual(self.fields(panel), ["640", "0", "640", "200"])
                self.pc = self.tab(1, second)
                panel.refresh()
                self.assertEqual(self.fields(panel), ["0", "64", "0", "64"])
                panel.submit()
                self.ws.submit.assert_called_with(margins=(0, 64, 0, 64))

    def test_the_same_file_keeps_its_margins_and_preview_after_a_stroke(self):
        self.pc = self.tab(0, "C:/Trip/Photo.png")
        panel = self.panel()
        self.load.call_args.args[2](Image.new("RGB", (320, 240), "blue"))
        shown = panel.thumbnail
        self.type(panel, ["640", "0", "640", "200"])
        self.pc = self.tab(0, "C:/Trip/Photo.png", revision=2)
        panel.refresh()
        self.assertEqual(self.fields(panel), ["640", "0", "640", "200"])
        self.assertIs(panel.thumbnail, shown)  # kept, and marked out of date
        self.assertTrue(panel._stale())


class QueuedClickTabTests(hand.Fixture):
    """Quick Undo and Grow clicks queued on the Canvas toolbars (canvas_bar.Workspace._editor) against two open
    IMG_0001.JPG files from two cameras."""

    def setUp(self):
        super().setUp()
        self.tabs = Tabs(photo(CAMERA_A, revision=7), photo(CAMERA_B, revision=2, width=6000, height=4000))
        self.done = []
        self.service._operation_lock = threading.Lock()
        self.service.client.call.side_effect = self.tabs.call
        self.service.client.run.side_effect = lambda command, **_: self.done.append((command, self.tabs.active))
        self.ws.measure = None  # half a second after a change it counts what is selected, with commands of its own
        self.show(0)

    def show(self, index):
        """The tab in front, as PhotoCraft and the document watcher report it."""
        self.tabs.active = index
        doc = self.tabs.docs[index]
        self.pc["document"] = {"name": doc["name"], "width": doc["width"], "height": doc["height"], "mode": "Rgb",
                               "index": index, "path": doc["path"]}
        self.pc["documentKey"] = key_for(index, doc)
        self.ws.sync()

    def click_undo_twice(self):
        # Undo is PhotoCraft's own now (round 3 #20); Roodini's queued quick commands still keep to their tab.
        for _ in range(2):
            self.ws.invoke("undo", None, None)
        end = time.monotonic() + 5
        while not self.done and time.monotonic() < end:  # the first Undo has run where it was clicked
            time.sleep(0.01)
        self.assertEqual(self.done, [("history.undo", 0)])

    def finish(self):
        self.calls(lambda: not self.ws._running and not self.ws._queue)

    def test_a_queued_undo_never_reaches_another_open_picture_of_the_same_name(self):
        self.click_undo_twice()
        self.show(1)  # Ctrl+Tab to the other IMG_0001.JPG before the second click's turn
        self.finish()
        self.assertEqual(self.done, [("history.undo", 0)], "an Undo clicked for camera A's picture ran on B's")
        self.assertEqual(self.toast(), canvas_actions.MOVED)

    def test_a_queued_undo_stops_when_another_file_of_that_name_takes_its_tab(self):
        self.click_undo_twice()
        del self.tabs.docs[0]  # the artist closes camera A's picture: camera B's moves into tab 0
        self.show(0)
        self.finish()
        self.assertEqual(self.done, [("history.undo", 0)], "an Undo clicked for camera A's picture ran on B's")
        self.assertEqual(self.toast(), canvas_actions.MOVED)

    def test_quick_undo_clicks_still_go_on_in_their_own_tab(self):
        self.click_undo_twice()
        self.tabs.docs[0]["revision"] += 1  # the first Undo moved the picture on; the watcher has not looked yet
        self.finish()
        self.assertEqual(self.done, [("history.undo", 0), ("history.undo", 0)])
        self.assertIsNone(self.toast())

    def test_a_queued_grow_never_grows_another_open_picture_of_the_same_name(self):
        ws, service = self.ws, self.service
        for doc in self.tabs.docs:
            doc.update(hasSelection=True, selectionBounds=[114, 374, 312, 192])
        self.show(0)
        first = key_for(0, self.tabs.docs[0])
        service.start.side_effect = lambda *_: setattr(service.busy, "return_value", True)  # its job runs
        ws._amount(4)
        ws.invoke("grow", None, None)
        service.start.assert_called_once_with("select", {"action": "grow", "key": first, "pixels": 4})
        ws.invoke("grow", None, None)  # a second Grow waits its turn
        self.assertEqual([item[0] for item in ws._queue], ["grow"])
        self.show(1)  # camera B's picture comes to the front before that turn
        service.busy.return_value = False
        service.state.snapshot.return_value["state"] = "done"
        ws.sync()
        self.assertEqual(service.start.call_count, 2)
        # Its own picture's key, which the Grow job refuses with another picture in front; never B's.
        self.assertEqual(service.start.call_args.args[1]["key"], first)


class SameTabTests(unittest.TestCase):
    def setUp(self):
        self.tabs = Tabs(photo(CAMERA_A, revision=7, hasSelection=True, selectionBounds=[1, 2, 30, 40]),
                         photo(CAMERA_B, revision=2, hasSelection=True, selectionBounds=[1, 2, 30, 40]))
        self.client = Mock()
        self.client.call.side_effect = self.tabs.call
        self.service = SimpleNamespace(client=self.client, _operation_lock=threading.Lock(),
                                       busy=Mock(return_value=False), layers=[])
        self.key = key_for(0, self.tabs.docs[0])

    def test_a_queued_click_needs_its_own_tab_as_well_as_the_name(self):
        self.tabs.docs[0]["revision"] += 1  # Roodini's own Undo before it moved the picture on
        canvas_actions.run_editor(self.service, "undo", self.key, name=NAME, tab=(0, CAMERA_A))
        self.client.run.assert_called_once_with("history.undo")
        self.tabs.active = 1
        with self.assertRaisesRegex(ValueError, canvas_actions.MOVED):
            canvas_actions.run_editor(self.service, "redo", self.key, name=NAME, tab=(0, CAMERA_A))
        self.tabs.active = 0
        self.tabs.docs[0]["path"] = CAMERA_B  # another file in the same tab
        with self.assertRaisesRegex(ValueError, canvas_actions.MOVED):
            canvas_actions.run_editor(self.service, "redo", self.key, name=NAME, tab=(0, CAMERA_A))
        self.client.run.assert_called_once()
        # A click that knows no tab is checked by its name, as before.
        canvas_actions.run_editor(self.service, "redo", self.key, name=NAME)
        self.assertEqual(self.client.run.call_count, 2)

    def test_a_picture_never_saved_is_known_by_its_tab(self):
        for doc in self.tabs.docs:
            doc["path"] = None
        self.tabs.active = 1
        canvas_actions.run_editor(self.service, "undo", "old key", name=NAME, tab=(1, ""))
        with self.assertRaisesRegex(ValueError, canvas_actions.MOVED):
            canvas_actions.run_editor(self.service, "undo", "old key", name=NAME, tab=(0, ""))
        self.client.run.assert_called_once_with("history.undo")

    def test_front_names_the_selection_of_the_tab_clicked_in_only(self):
        self.assertEqual(canvas_actions.front(self.service, NAME, (0, CAMERA_A)), self.key)
        self.assertEqual(canvas_actions.front(self.service, NAME), self.key)
        self.tabs.active = 1
        self.assertEqual(canvas_actions.front(self.service, NAME, (0, CAMERA_A)), "")
        self.assertEqual(canvas_actions.front(self.service, NAME, (1, CAMERA_B)), key_for(1, self.tabs.docs[1]))


if __name__ == "__main__":
    unittest.main()
