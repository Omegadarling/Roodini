# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""How Roodini starts after an update and ends for one (__main__._start and main), with stand-ins for PhotoCraft, the toolbars and
the service. What the helper does with the files is test_updates.py's."""

import argparse
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "src" if (ROOT / "src").is_dir() else ROOT
CORE = APP if (APP / "roodini").is_dir() else ROOT.parent / "gimp-roodini"
sys.path[:0] = [str(APP), str(CORE)]

import roodini_photocraft.__main__ as start  # noqa: E402
from roodini_photocraft import __version__, bar, install, menu, service, starting, updates, web  # noqa: E402

from roodini.shared_files import read_json, write_json  # noqa: E402

NEW = "99.1.0"
REAL_SERVICE = service.Service


class Bar:
    """Shows toolbars as long as Roodini wants, and does ``then`` meanwhile."""

    then = staticmethod(lambda _service: None)

    editors = ()  # the PhotoCraft whose window it looks for, and the one whose keys it hears on a Mac

    def __init__(self, svc, *_args, editor_pid=None, **_more):
        self.service, self.call_soon, self.root = svc, Mock(), Mock()
        type(self).editors = (editor_pid,)

    def run(self, alive, editor_pid=None):
        type(self).editors += (editor_pid,)
        type(self).then(self.service)
        end = time.monotonic() + 30
        while alive():
            assert time.monotonic() < end, "it does not end"
            time.sleep(0.01)


class Case(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="roodini Łucja ", ignore_cleanup_errors=True))).resolve()
        self.profile = self.root / "profile"
        (self.profile / "exchange").mkdir(parents=True)
        (self.profile / "control.token").write_text("secret", encoding="utf-8")
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))
        self.enterContext(patch.dict(os.environ, ROODINI_NO_BROWSER="1", ROODINI_NO_UPDATES="1"))
        for name, value in {"default_profile": lambda: self.profile, "legacy_profile": lambda _p: None, "core_settings": Mock(),
                            "find_photocraft": lambda _p: ["photocraft"], "running_companion": lambda *_a: None, "_keep_output": Mock(),
                            "open_setup": self._window, "still_to_do": lambda _s: self.missing}.items():
            self.enterContext(patch.object(start, name, value))
        self.enterContext(patch.object(starting, "show"))
        self.ended = self.enterContext(patch.object(start, "_end_soon"))  # it would end this process
        (self.root / "home").mkdir()
        self.enterContext(patch.object(updates, "place", lambda: updates.Place(self.root / "home" / "app")))
        self.opened, self.missing = [], False

    def _window(self, *args):
        self.opened.append(args)
        return True

    def notes(self, **more):
        file = self.root / "home" / install.UPDATED
        write_json(file, {**read_json(file), **more})
        return read_json(file)

    def updated(self, **more):
        self.notes(last={"what": "update", "from": "0.1.0", "to": __version__, "ok": True, "why": "", **more})


class Failing(Case):
    """An update has put this version in its place, and now it does not come up."""

    def main(self, undone=True, *words):
        with patch.object(start, "_start", side_effect=ValueError("a broken file")), patch.object(updates.Updates, "undo", return_value=undone) as undo, \
                patch.object(start, "setup_script", return_value=Path("Roodini setup.pyw")):
            return start.main(["--no-bar", *words]), undo.call_args

    def test_the_one_before_comes_back(self):
        for words, clicked in (((), True), ((start.JOIN,), False)):  # the update has opened it: whoever closes PhotoCraft now waits for nothing
            self.updated()
            self.ended.reset_mock()
            page = self.profile / start.COMPANION_FILE
            page.write_text("{}", encoding="utf-8")
            code, asked = self.main(True, *words)
            self.assertEqual((code, asked.args, asked.kwargs, self.opened), (1, ("a broken file",), {"clicked": clicked}, []))
            self.assertFalse(page.exists())  # the one before would hand over to this one, which only ends
            for _ in range(100):  # nothing that still runs in here may keep the other one waiting
                if self.ended.called:
                    break
                time.sleep(0.02)
            (seconds, holds), _more = self.ended.call_args
            self.assertLess(seconds, 5)
            self.assertIsInstance(holds, updates.Updates)  # its lock goes with this process, and not before
        self.updated()
        (self.profile / start.COMPANION_FILE).mkdir()  # nobody can delete that file at this moment
        self.assertEqual(self.main()[0], 1)

    def test_at_any_other_start_the_setup_says_what_is_wrong(self):
        for last in ({}, {"ran": True}, {"ok": False}, {"to": "0.0.1"}):
            with self.subTest(last):
                self.opened.clear()
                self.notes(last={}) if not last else self.updated(**last)
                code, asked = self.main()
                self.assertEqual((code, asked, self.opened), (2, None, [("--trouble",)]))
        self.updated()
        self.opened.clear()
        self.assertEqual(self.main(undone=False)[0], 2)  # nothing is kept to go back to
        self.assertEqual(self.opened, [("--trouble",)])
        self.ended.assert_not_called()


    def test_whatever_goes_wrong_before_that(self):
        """A person's settings are what a new version fails on most easily."""
        for name, wrong in (("core_settings", ValueError("a key nobody knows")), ("core_settings", OSError(28, "No space left on device")),
                            ("find_photocraft", KeyError("path")), ("wait_for_turn", RuntimeError("no turn"))):
            for last, undone in (({}, True), ({"ran": True}, False)):
                self.updated(**last)
                with self.subTest(name, undone=undone), patch.object(start, name, side_effect=wrong), patch.object(start, "tell") as tell, \
                        patch.object(updates.Updates, "undo", return_value=True) as undo:
                    if undone or isinstance(wrong, OSError):
                        self.assertEqual(start.main(["--no-bar"]), 1)
                    else:
                        with self.assertRaises(type(wrong)):
                            start.main(["--no-bar"])
                    self.assertEqual([call.args for call in undo.call_args_list], [(str(wrong),)] if undone else [])
                    self.assertEqual(tell.called, not undone and isinstance(wrong, OSError))

    def test_somebody_else_has_undone_it_already(self):
        """The update's helper, or another start: this one ends, and says nothing of its own."""
        def fails(*_a, **_k):
            self.updated(ok=False, at=time.time())  # while this one still starts
            raise ValueError("a broken file")

        for words, anew in (([], 1), ([start.JOIN], 0)):  # whoever has clicked gets the one before
            self.updated()
            with patch.object(start, "_start", side_effect=fails), patch.object(updates.Updates, "undo") as undo, \
                    patch.object(start.subprocess, "Popen") as popen:
                self.assertEqual(start.main(["--no-bar", *words]), 1)
            undo.assert_not_called()
            self.assertEqual((popen.call_count, self.opened), (anew, []))

    def test_undone_while_a_start_waited_for_its_turn(self):
        """Its own files are as they were, where several versions are kept. It ran the version on that had just gone."""
        lock = Mock()

        def wait(_profile):
            self.updated(ok=False, at=time.time())
            return lock, None

        with patch.object(start, "wait_for_turn", wait), patch.object(start, "_start") as began, patch.object(start.subprocess, "Popen") as popen:
            self.assertEqual(start.main(["--no-bar"]), 0)
            began.assert_not_called()
            popen.assert_called_once()
            lock.close.assert_called()
        self.updated(ok=False, at=start.BEGAN - 1)  # that was before, and somebody has installed it again by hand
        with patch.object(start, "_start", return_value=0) as began:
            self.assertEqual(start.main(["--no-bar"]), 0)
        began.assert_called_once()

    def test_a_start_without_its_turn_is_not_counted(self):
        """The one that has it is still there, behind a dialog of PhotoCraft's. After two impatient clicks a good version went."""
        self.updated(tries=2)
        with patch.object(start, "wait_for_turn", return_value=(None, None)), patch.object(start, "_start", return_value=0) as began, \
                patch.object(updates.Updates, "undo") as undo, patch.object(updates.Updates, "ends"):
            self.assertEqual(start.main(["--no-bar"]), 0)
        undo.assert_not_called()
        began.assert_called_once()
        self.assertEqual(self.notes()["last"]["tries"], 2)

    def test_starts_that_end_without_a_word(self):
        """It crashes, or hangs until somebody ends it: nothing of that can be caught."""
        class Gone(BaseException):
            pass

        with patch.object(start, "_start", return_value=0):
            self.assertEqual(start.main(["--no-bar"]), 0)
        self.assertFalse((self.root / "home" / install.UPDATED).exists())  # no update has ever touched this installation
        with patch.object(updates.Updates, "undo", return_value=True) as undo:
            for last, starts in (({}, 2), ({"tries": "x"}, 2), ({"ran": True}, 5)):
                self.updated(**last)
                with self.subTest(last), patch.object(start, "_start", side_effect=Gone):
                    for _ in range(starts):
                        with self.assertRaises(Gone):
                            start.main(["--no-bar"])
                    undo.assert_not_called()
            self.updated(tries=2)
            with patch.object(start, "_start") as _start:
                self.assertEqual(start.main(["--no-bar"]), 1)
            _start.assert_not_called()
            self.assertIn("twice", undo.call_args.args[0])
            undo.reset_mock()
            self.updated()
            with patch.object(start, "_start", return_value=1):  # "PhotoCraft is already open", and they press Cancel
                for _ in range(5):
                    self.assertEqual(start.main(["--no-bar"]), 1)
            undo.assert_not_called()
            lock = start.wait_for_turn(self.profile, 0.2)[0]
            self.assertIsNotNone(lock)  # no start has kept the turn
            lock.close()

    def test_a_second_start_that_goes_wrong(self):
        """The new version is up. That its icon does not work for once is no reason to take it away."""
        self.updated()
        with patch.object(start, "running_companion", lambda *_a: {"pid": 1}), patch.object(start, "hand_over", side_effect=OSError("it hangs")), \
                patch.object(updates.Updates, "undo") as undo, self.assertRaisesRegex(OSError, "it hangs"):
            start.main(["--no-bar"])
        undo.assert_not_called()


class FromStartToEnd(Case):
    def setUp(self):
        super().setUp()
        self.client = SimpleNamespace(port=48911, alive=lambda: self.photocraft, on_wait=None)
        self.photocraft, self.service, self.loads = True, None, False
        for target, name, value in ((start, "port_open", lambda _port: True), (start, "attach", lambda *_a: (self.client, self.profile / "exchange", "")),
                                    (start, "_start_editor_watch", Mock()), (service, "Service", self._service), (menu, "Watcher", Mock()),
                                    (web, "Api", Mock()), (web, "serve", lambda *_a: (Mock(), "http://127.0.0.1:9/?key=k")), (bar, "Bar", Bar)):
            self.enterContext(patch.object(target, name, value))
        self.handed = self.enterContext(patch.object(updates.Updates, "hand_over", return_value=True))
        self.addCleanup(setattr, Bar, "then", staticmethod(lambda _service: None))

    def _service(self, *_args):
        self.service = Mock(updates=None)
        self.service.app.server.task_worker_alive.return_value = self.loads
        return self.service

    def run_it(self, then=lambda _service: None, **more):
        Bar.then = staticmethod(then)
        args = argparse.Namespace(**{"port": 48911, "web_port": 0, "files": [], "from_setup": False, "no_bar": False, "page": False, "photocraft": None, **more})
        with patch.object(start, "setup_script", return_value=Path("Roodini setup.pyw")):
            return start._start(args, self.profile, self.profile / "exchange", ["photocraft"])

    def test_it_leaves_while_photocraft_stays_open(self):
        self.missing = True  # parts of the setup are missing: the new version's own toolbars go on with them, not the small window
        self.assertEqual(self.run_it(lambda svc: setattr(svc.updates, "leaving", "update")), 0)
        self.handed.assert_called_once_with(bars=True)
        self.assertEqual(self.opened, [])
        self.service.leave_view.assert_called_once_with()  # the artist's own tool and selection outline are back
        self.service.warm_up.assert_called_once_with(anew=False)
        self.assertFalse((self.profile / start.COMPANION_FILE).exists())

    def test_the_note_of_a_roodini_that_was_opened_meanwhile_stays(self):
        """This one was still saving a large picture after PhotoCraft had been closed, and the person has opened Roodini again."""
        page = self.profile / start.COMPANION_FILE

        def then(_service):
            self.photocraft = False
            write_json(page, {"pid": os.getpid() + 1})

        self.assertEqual(self.run_it(then), 0)
        self.assertEqual(read_json(page), {"pid": os.getpid() + 1})

    def test_what_was_not_saved_is_said_when_the_toolbars_are_gone(self):
        with patch.object(Bar, "not_saved", "Lake.jpg was not saved. The drive is full.", create=True), patch.object(start, "tell") as tell:
            self.assertEqual(self.run_it(lambda _service: setattr(self, "photocraft", False)), 0)
        tell.assert_called_once_with(start.brand.NAME, "Lake.jpg was not saved. The drive is full.")

    def test_the_toolbars_stay_with_the_photocraft_it_has_joined(self):
        """There may be two windows of that name."""
        process = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
        self.addCleanup(process.wait, 60)
        self.addCleanup(process.kill)
        self.client.alive = Mock(side_effect=AssertionError("it is asked for that"))  # and it is seen to end without a word to it
        with patch.object(start, "_photocraft_at", return_value=process.pid):
            self.assertEqual(self.run_it(lambda _service: process.kill()), 0)
        self.assertEqual(Bar.editors, (process.pid, process.pid))
        with patch.object(start, "_photocraft_at", return_value=0):  # nobody can tell: by its name, as before
            self.client.alive = lambda: self.photocraft
            self.run_it(lambda _service: setattr(self, "photocraft", False))
        self.assertEqual(Bar.editors, (None, None))

    def test_photocraft_is_closed(self):
        def close(_service):
            self.photocraft = False

        self.run_it(close)
        self.handed.assert_called_once_with(bars=True)  # it knows whether there is something to do (Updates.at_the_end)
        self.handed.reset_mock()
        self.photocraft, self.missing = True, True
        self.run_it(close)
        self.assertEqual(self.opened, [("--still",)])
        self.handed.assert_not_called()  # the small window runs from the files that would be replaced

    def test_a_first_run_that_is_over_soon(self):
        """PhotoCraft was closed again after a moment, in good order. Nothing of that is counted (test_starts_that_end_without_a_word)."""
        def close(_service):
            self.photocraft = False

        self.updated(tries=1)
        Bar.then = staticmethod(close)
        with patch.object(updates.Updates, "ends") as ends:
            self.assertEqual(start.main(["--port", "48911"]), 0)
        ends.assert_not_called()  # the helper may be at work already, and writes into the same file
        self.handed.assert_called_once_with(bars=True)
        self.assertIs(self.notes()["last"]["ran"], True)

    def test_a_model_that_still_loads(self):
        """It comes to its end without PhotoCraft, as ever. An update by itself waits for another day; one that was asked for does not."""
        def close(_service):
            self.photocraft = False

        self.loads = True
        self.run_it(close)
        self.handed.assert_not_called()
        self.photocraft = True
        self.run_it(lambda svc: setattr(svc.updates, "leaving", "update"))
        self.handed.assert_called_once_with(bars=True)

    def test_the_first_run_begins_the_engine_anew(self):
        self.updated()
        self.run_it(lambda svc: setattr(svc.updates, "leaving", "back"))
        self.service.warm_up.assert_called_once_with(anew=True)

    def test_an_engine_that_begins_anew(self):
        for anew in (True, False):
            svc = Mock(tester=None)
            svc.starts_engine.return_value = True
            REAL_SERVICE.warm_up(svc, anew=anew)
            svc.start_engine.assert_called_once_with(svc.app_for.return_value, anew=anew)

    def test_toolbars_that_were_there_before_the_update(self):
        with patch.object(bar, "Bar", side_effect=RuntimeError("no toolbars")), patch.object(web, "Api", lambda svc: Mock(service=svc)):
            for bars, ran, falls_back in ((True, False, False), (False, False, True), (True, True, True)):
                with self.subTest(bars=bars, ran=ran):
                    self.updated(**({"ran": True} if ran else {}))
                    self.notes(bars=bars)
                    if falls_back:
                        threading.Timer(0.3, setattr, (self, "photocraft", False)).start()
                        self.assertEqual(self.run_it(), 0)
                        self.photocraft = True
                    else:
                        with self.assertRaisesRegex(RuntimeError, "no toolbars"):
                            self.run_it()


if __name__ == "__main__":
    unittest.main()
