# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Settings > Updates (canvas_update.py), the way to it from Settings and Help, the card that opens by itself, going back to the
version before, and the same on the page in the browser. Withdrawn windows and test_canvas_bar's stand-in editor; what updates.py
does is test_updates.py's."""

import contextlib
import gc
import io
import json
import sys
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "src" if (ROOT / "src").is_dir() else ROOT
CORE = APP if (APP / "roodini").is_dir() else ROOT.parent / "gimp-roodini"
sys.path[:0] = [str(APP), str(CORE), str(ROOT / "tests")]

import test_canvas_bar as canvas  # noqa: E402
from roodini_photocraft import __version__, canvas_help, canvas_layout, canvas_update, make_room, ui, updates, web  # noqa: E402

NEW = "99.1.0"
FOUND = {"version": NEW, "file": f"roodini-photocraft-{NEW}.zip", "url": f"{updates.RELEASES}/releases/download/photocraft-v{NEW}/roodini-photocraft-{NEW}.zip", "sha256": "0" * 64}


def lay(fresh):
    """A version that ``updates.Updates`` takes for loaded and whole."""
    fresh.mkdir(parents=True, exist_ok=True)
    (fresh / "it").write_bytes(b"x")
    (fresh / updates.CONTENTS).write_text(json.dumps({"it": updates._sha256(b"x")}), encoding="utf-8")
    (fresh / updates.READY).write_text(FOUND["sha256"], encoding="utf-8")


def let_go(mine):
    """As the system does it when a Roodini that leaves for an update has ended."""
    if mine._held is not None:
        mine._held.close()


def widgets(parent, kind=None):
    for child in parent.winfo_children():
        if kind is None or isinstance(child, kind):
            yield child
        yield from widgets(child, kind)


class Rig(unittest.TestCase):
    def setUp(self):
        fixture = self.fixture = canvas.CanvasTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.bar, self.ws, self.service = fixture.bar, fixture.canvas, fixture.service
        self.service.state.cancel_requested = False
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="roodini update card ")))
        self.mine = self.service.updates = updates.Updates(self.root, updates.Place(self.root / "app"))
        self.addCleanup(let_go, self.mine)

    def tearDown(self):
        del self.bar, self.ws, self.service, self.fixture, self.mine

    def has(self, **notes):
        self.mine._note(newest=FOUND, news=["It updates itself.", "Second."], **notes)

    def loaded(self):
        """The newer version lies here, tried and ready."""
        fresh = self.mine._fresh(self.mine.newest)
        lay(fresh)
        self.mine.phase, self.mine._looked = "ready", time.monotonic()  # and GitHub has just named it

    def open(self, name="update"):
        self.ws.panel(name)
        self.assertEqual(self.ws.side_key, name)
        return self.ws.side

    def words(self):
        return [str(w.cget("text")) for w in widgets(self.ws.side.body) if isinstance(w, (tk.Label, tk.Button))]

    def button(self, words):
        return next(b for b in widgets(self.ws.side.body, tk.Button) if str(b.cget("text")).strip() == words)

    def refresh(self):
        self.ws.side.refresh()
        return self.words()

    def ends(self):
        """The toolbars' loop finds that it is over."""
        self.addCleanup(gc.enable)
        root = self.bar.root
        with patch.object(root, "after", side_effect=lambda _ms, do, *args: do(*args)), patch.object(root, "mainloop"), \
                patch.object(root, "destroy") as gone, patch.object(self.bar.tether, "start_shortcut"), \
                patch.object(self.bar.tether, "close_shortcut"), patch.object(sys, "platform", "win32"):
            self.bar.run(lambda: False)
        gone.assert_called_once_with()


class TheCard(Rig):
    def test_nothing_newer(self):
        self.assertIn("update", canvas_layout.PANELS)
        self.open()
        self.assertIn(canvas_update.HAVE.format(version=__version__), self.words())
        with patch.object(self.mine, "look") as look:
            self.button(canvas_update.LOOK).invoke()
        look.assert_called_once_with()
        self.mine.phase = "looking"
        words = self.refresh()
        self.assertIn(canvas_update.LOOKING, words)
        self.assertNotIn(canvas_update.LOOK, words)
        self.mine.phase, self.mine.current = "", True
        self.assertIn(canvas_update.CURRENT.format(version=__version__), self.refresh())
        self.mine.why = updates.NOT_ASKED
        self.assertIn(updates.NOT_ASKED, self.refresh())

    def test_a_newer_one_and_the_one_click(self):
        self.has()
        self.open()
        words = self.words()
        self.assertIn(canvas_update.HERE.format(newest=NEW, version=__version__), words)
        self.assertIn("•  It updates itself.", words)
        self.assertIn(canvas_update.STAYS_OPEN, words)
        loaded = []
        with patch.object(self.mine, "get", side_effect=lambda then: loaded.append(then) or True):
            self.button(canvas_update.GO).invoke()
        self.mine.phase, self.mine.done, self.mine.size = "loading", 1_000_000, 4_000_000
        words = self.refresh()
        self.assertIn(canvas_update.LOADING.format(newest=NEW), words)
        self.assertIn("1.0 of 4.0 MB", words)
        self.assertNotIn(canvas_update.GO, words)
        with patch.object(self.mine, "stop") as stop:
            self.button(canvas_update.STOP).invoke()
        stop.assert_called_once_with()
        self.mine.waits = "No connection"
        self.assertIn("No connection. It goes on by itself.", self.refresh())
        self.mine.phase, self.mine.waits = "trying", ""
        self.assertIn(canvas_update.TRYING, self.refresh())
        # It is ready: Roodini closes by itself, and takes along what stood in the prompt boxes.
        self.loaded()
        self.ws.drafts["fill"].set("a red hat")
        with patch.object(self.bar, "call_soon", side_effect=lambda f, *args: f(*args)):
            loaded[0]()
        self.assertEqual(self.mine.leaving, "update")
        self.ends()
        self.ws.drafts["fill"].set("")
        canvas_update.bring_drafts_back(self.ws)
        self.assertEqual(self.ws.drafts["fill"].get(), "a red hat")
        self.assertNotIn(canvas_update.DRAFTS, json.loads(self.bar.settings_file.read_text(encoding="utf-8")))
        self.bar.prefs[canvas_update.DRAFTS] = {"at": time.time() - 9999, "texts": {"fill": "of another day"}}
        self.ws.drafts["fill"].set("")
        canvas_update.bring_drafts_back(self.ws)
        self.assertEqual(self.ws.drafts["fill"].get(), "")

    def test_how_the_photos_lie_goes_along(self):
        """Without it the new one took a view that Roodini had set for the person's own, and the photo stayed small when it was hidden."""
        room, photo, made = self.ws.room, ("C:/Holiday/Łódź.jpg", "Łódź.jpg"), (4, "Photo 4")
        room.kept = {photo: make_room._Set(0.39, (2040.0, 1701.5), 0.5, ((1, 2), "a sign")), made: make_room._Set(1.2, (10.0, 20.0), 0.5, (), True)}
        room.bar = 19.0
        self.mine.leaving = "update"
        canvas_update.on_leave(self.ws)
        self.bar.prefs, room.kept, room.bar = json.loads(self.bar.settings_file.read_text(encoding="utf-8")), {}, 15.0
        told = json.loads(json.dumps(self.bar.prefs[canvas_update.VIEWS]))
        canvas_update.bring_views_back(self.ws)
        self.assertEqual({key: kept[:3] for key, kept in room.kept.items()}, {photo: (0.39, (2040.0, 1701.5), 0.5), made: (1.2, (10.0, 20.0), 0.5)})
        self.assertEqual(([kept.theirs for kept in room.kept.values()], room.bar), ([False, True], 19.0))
        self.assertNotIn(canvas_update.VIEWS, json.loads(self.bar.settings_file.read_text(encoding="utf-8")))
        for wrong in ({**told, "at": time.time() - 9999}, {**told, "views": [[1, 2]]}, {"at": time.time()}, {**told, "views": 7}, "x"):
            with self.subTest(wrong), contextlib.redirect_stdout(io.StringIO()):
                self.bar.prefs[canvas_update.VIEWS], room.kept = wrong, {}
                canvas_update.bring_views_back(self.ws)
                self.assertEqual(room.kept, {})

    def test_what_stands_in_the_boxes_goes_along(self):
        """Whoever asked for it: the card, the page in the browser, or "Go back"."""
        self.ws.drafts["fill"].set("a red hat")
        for leaving in ("", "update", "back"):
            with self.subTest(leaving):
                self.mine.leaving = leaving
                self.ends()
                kept = json.loads(self.bar.settings_file.read_text(encoding="utf-8")).get(canvas_update.DRAFTS)
                self.assertEqual(kept and kept["texts"], {"fill": "a red hat"} if leaving else None)
        with patch.object(canvas_update, "on_leave", side_effect=ValueError("no boxes")):
            self.ends()  # it closes in any case

    def test_a_job_and_results_come_first(self):
        self.has()
        self.loaded()
        self.open()
        for change, why in (({"busy": Mock(return_value=True)}, updates.JOB_FIRST), ({"layers": [1]}, updates.RESULTS_FIRST)):
            with self.subTest(why), patch.multiple(self.service, **change), patch.object(self.ws, "notice") as notice:
                self.button(canvas_update.GO).invoke()
                notice.assert_called_once_with(why)
            self.assertEqual(self.mine.leaving, "")
        with patch.object(self.ws, "pending", True), patch.object(self.ws, "notice") as notice:  # a pick is on its way
            self.button(canvas_update.GO).invoke()
        notice.assert_called_once_with(updates.JOB_FIRST)
        self.assertEqual(self.mine.leaving, "")
        self.button(canvas_update.GO).invoke()
        self.assertEqual(self.mine.leaving, "update")

    def test_what_was_loaded_is_gone(self):
        self.has()
        self.open()
        self.mine.phase, self.mine._looked = "ready", time.monotonic()
        with patch.object(self.mine, "get") as get:
            self.button(canvas_update.GO).invoke()
        get.assert_called_once()
        self.assertEqual((self.mine.leaving, self.mine.phase), ("", ""))

    def test_what_was_loaded_yesterday(self):
        """It may have been withdrawn since: GitHub is asked once more, and then it goes on by itself."""
        self.has()
        self.loaded()
        self.open()
        for looked in (None, time.monotonic() - updates.SURE - 1):
            self.mine._looked = looked
            with patch.object(self.mine, "get") as get:
                self.button(canvas_update.GO).invoke()
            get.assert_called_once()
            self.assertEqual(self.mine.leaving, "")
        with patch.object(self.bar, "call_soon", side_effect=lambda do, *args: do(*args)):
            get.call_args.kwargs["then"]()
        self.assertEqual(self.mine.leaving, "update")

    def test_later_and_the_two_choices(self):
        self.has()
        card = self.open()
        self.button(canvas_update.LATER).invoke()
        self.assertIsNone(self.ws.side)
        self.assertEqual((self.mine.tells, self.mine.newest.version), ("", NEW))
        card = self.open()
        daily, by_itself = card.choices
        self.assertEqual((daily.get(), by_itself.get()), (True, False))
        boxes = {str(b.cget("text")): b for b in widgets(card.body, tk.Checkbutton)}
        with patch.object(self.mine, "get") as get:
            boxes[canvas_update.BY_ITSELF].invoke()
        get.assert_called_once_with()
        self.assertTrue(self.mine.by_itself)
        self.mine.phase = "ready"
        self.assertIn(canvas_update.AT_THE_END, self.refresh())
        self.mine._note(left=NEW)  # they went back from it: then it is not put in place without a click
        self.assertIn(canvas_update.STAYS_OPEN, self.refresh())
        self.mine._note(left=None)
        boxes[canvas_update.ASK_DAILY].invoke()  # who does not look finds nothing to install
        self.assertEqual((self.mine.looks, by_itself.get()), (False, False))
        with patch.object(self.mine, "get"):
            boxes[canvas_update.BY_ITSELF].invoke()
        self.assertEqual((self.mine.looks, daily.get()), (True, True))
        self.mine.choose(look=False, auto=False)  # on the page in the browser
        self.refresh()
        self.assertEqual((daily.get(), by_itself.get()), (False, False))

    def test_an_update_that_did_not_work(self):
        self.has(last={"what": "update", "from": __version__, "to": NEW, "ok": False, "why": "The drive was full."})
        self.open()
        self.assertIn(canvas_update.FAILED.format(to=NEW, version=__version__, why="The drive was full."), self.words())
        self.button(canvas_update.GO)
        self.mine._note(last={"what": "back", "from": __version__, "to": "0.1.0", "ok": False, "why": "It is gone."})
        self.assertIn(canvas_update.BACK_FAILED.format(version=__version__, why="It is gone."), self.refresh())
        self.mine._note(last={"what": "update", "from": "0.1.0", "to": __version__, "ok": True, "why": ""})
        self.assertFalse([w for w in self.refresh() if "did not work" in w])

    def test_a_copy_that_nobody_installed(self):
        self.assertIsNone(canvas_update.updates_of(SimpleNamespace(service=Mock())))
        self.mine.where = None
        self.open()
        self.assertIn(canvas_update.NOT_INSTALLED, self.words())
        self.assertFalse(list(widgets(self.ws.side.body, tk.Checkbutton)))
        self.assertFalse(canvas_update.tell(self.ws))


class TheWayToIt(Rig):
    def rows(self):
        return [b for b in widgets(self.ws.side.body, tk.Button) if "›" in str(b.cget("text"))]

    def test_from_settings_and_help(self):
        for panel in ("settings", "help"):
            with self.subTest(panel):
                self.mine._note(newest=None)
                self.open(panel)
                (row,) = [b for b in self.rows() if str(b.cget("text")).startswith(canvas_update.ROW)]
                self.assertNotEqual(str(row.cget("fg")), canvas_update.cw.MINT)
                self.ws.panel(None)
                self.has()
                self.open(panel)
                (row,) = [b for b in self.rows() if str(b.cget("text")).startswith(f"Update to {NEW}")]
                self.assertEqual(str(row.cget("fg")), canvas_update.cw.MINT)
                row.invoke()
                self.assertEqual(self.ws.side_key, "update")
                self.ws.panel(None)

    def test_it_opens_by_itself_once_for_each_version(self):
        with patch.object(self.bar.root, "after") as after:
            self.assertFalse(canvas_update.tell(self.ws))
            self.has()
            self.open("settings")
            self.assertFalse(canvas_update.tell(self.ws))  # something else is open
            self.ws.panel(None)
            self.bar.gui_hidden = True
            self.assertFalse(canvas_update.tell(self.ws))
            self.bar.gui_hidden = False
            field = tk.Entry(self.bar.root)
            with patch.object(self.bar.root, "focus_get", return_value=field):
                self.assertFalse(canvas_update.tell(self.ws))  # somebody is typing
            self.assertEqual(self.mine.tells, NEW)
            self.assertTrue(canvas_update.tell(self.ws))
            self.ws.panel(None)
            self.assertFalse(canvas_update.tell(self.ws))
            self.mine._note(last={"what": "update", "from": __version__, "to": NEW, "ok": False, "why": "No."})
            self.assertTrue(canvas_update.tell(self.ws))  # nobody else would say that it did not work
            self.ws.panel(None)
            self.assertFalse(canvas_update.tell(self.ws))
        self.assertEqual({call.args[0] for call in after.call_args_list if call.args[0] == canvas_update.AGAIN_MS}, {canvas_update.AGAIN_MS})

    def test_it_is_planned_once_when_the_bars_open(self):
        self.assertTrue(self.ws.updates_planned)
        self.ws.updates_planned = False
        with patch.object(self.bar.root, "after") as after:
            canvas_update.on_open(self.ws)
            canvas_update.on_open(self.ws)
        after.assert_called_once()
        self.assertEqual(after.call_args.args[0], canvas_update.FIRST_MS)


class GoingBack(Rig):
    def test_none_yet(self):
        """Nothing is kept: a Roodini that can update itself says when there will be a way back."""
        with patch.object(self.mine, "previous", return_value=""):
            for where, said in ((self.mine.where, canvas_help.NO_BACK_YET), (None, canvas_help.NO_BACK)):
                with self.subTest(said), patch.object(self.mine, "where", where):
                    self.open("help")
                    self.assertIn(said, self.words())
                    self.ws.panel(None)

    def test_to_the_version_before_the_update(self):
        back = canvas_help.GO_BACK.format(version="0.54.9")
        with patch.object(self.mine, "previous", return_value="0.54.9"):
            self.open("help")
            self.button(back).invoke()
            self.assertIn(canvas_help.CONFIRM_NOW.format(previous="0.54.9"), self.words())
            with patch.object(self.mine, "go_back") as go, patch.object(self.service, "busy", return_value=True), \
                    patch.object(self.ws, "notice") as notice:
                self.button(canvas_help.CONFIRM_GO).invoke()
            go.assert_not_called()
            notice.assert_called_once_with(updates.JOB_FIRST)
            with patch.object(self.mine, "go_back") as go:
                self.button(canvas_help.CONFIRM_GO).invoke()
            go.assert_called_once_with()
            with patch.object(self.mine, "go_back", side_effect=OSError("the drive is full")), patch.object(self.ws, "notice") as notice:
                self.button(canvas_help.CONFIRM_GO).invoke()
            notice.assert_called_once_with("the drive is full")
            self.button(back)  # as before


class ThePage(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="roodini update page ")))
        self.mine = updates.Updates(root, updates.Place(root / "app"))
        self.addCleanup(let_go, self.mine)
        self.service = SimpleNamespace(updates=self.mine, layers=[], busy=lambda: False,
                                       state=SimpleNamespace(snapshot=lambda: {"state": "idle", "held": ""}))
        self.api = web.Api(self.service)

    def test_what_it_is_told_and_what_it_asks_for(self):
        self.assertEqual(self.api.update()["newest"], "")
        with patch.object(self.mine, "look") as look, patch.object(self.mine, "stop") as stop:
            self.api.update({"do": "look"})
            self.api.update({"do": "stop"})
        self.assertEqual((look.call_count, stop.call_count), (1, 1))
        self.assertEqual(self.api.update({"look": False})["look"], False)
        self.assertEqual(self.api.update({"auto": "yes"})["auto"], False)  # only on or off
        self.mine._note(newest=FOUND, look=True)
        then = []
        with patch.object(self.mine, "get", side_effect=lambda then: thens.append(then)) as get:
            thens = then
            self.api.update({"do": "get"})
        get.assert_called_once()
        lay(self.mine._fresh(self.mine.newest))
        self.mine.phase = "ready"
        with patch.object(self.mine, "get") as get:
            self.api.update({"do": "get"})  # GitHub was not asked today: that comes first
        get.assert_called_once()
        self.mine._looked = time.monotonic()
        self.service.layers = [1]
        with self.assertRaisesRegex(RuntimeError, "Keep or discard"):
            self.api.update({"do": "get"})
        then[0]()  # loaded meanwhile, and there are results: it stays open
        self.assertEqual(self.mine.leaving, "")
        self.service.layers = []
        then[0]()
        self.assertEqual(self.mine.leaving, "update")

    def test_the_way_back(self):
        with patch.object(self.mine, "go_back") as back:
            self.service.busy = lambda: True
            with self.assertRaisesRegex(RuntimeError, "Wait until the current job"):
                self.api.update({"do": "back"})
            back.assert_not_called()
            self.service.busy = lambda: False
            self.api.update({"do": "back"})
        back.assert_called_once_with()

    def test_a_service_of_a_test_has_none(self):
        self.assertIsNone(web.Api(SimpleNamespace()).update())


class Hints(unittest.TestCase):
    def test_each_leads_to_the_guide(self):
        from roodini_photocraft.howto import hint

        for name in ("settings.update", "update.go", "update.later", "update.look", "update.daily", "update.by_itself", "help.back"):
            self.assertEqual(hint(name).topic, "updates", name)
        self.assertTrue(callable(ui.tip))


if __name__ == "__main__":
    unittest.main()
