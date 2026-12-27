# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Starting PhotoCraft (__main__): on a free port, once more when it closes right away, with patience for a graphics driver
that needs PhotoCraft's safe way, and a word about what is wrong (start.json) for the setup's window. That window opens at
the end when parts of the setup are missing, and instead of a message where it is there.

PhotoCraft is a small stand-in: a program that listens, answers and fails as the real one does."""

import argparse
import contextlib
import gc
import io
import json
import os
import shutil
import socket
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
from roodini_photocraft import install, own_engine, starting  # noqa: E402

from roodini.setup_state import Wish  # noqa: E402
from roodini.shared_files import drop, hold  # noqa: E402

# The stand-in for PhotoCraft, started like the real one, detached. That gives a console program a window of its own on
# the screen of whoever sits there, so it runs without a console.
PYTHON = sys.executable
if sys.platform == "win32" and Path(sys.executable).with_name("pythonw.exe").is_file():
    PYTHON = str(Path(sys.executable).with_name("pythonw.exe"))
PHOTOCRAFT = '''
import json, os, socket, subprocess, sys, time

args = sys.argv[1:]
port, token = int(args[args.index("--control") + 1]), args[args.index("--control-token-file") + 1]
here = os.path.dirname(os.path.abspath(__file__))
todo = os.path.join(here, "todo.json")
with open(os.path.join(here, "started.jsonl"), "a") as f:
    f.write(json.dumps([os.getpid(), port, "--safe-gpu" in args]) + "\\n")
with open(todo) as f:
    plan = json.load(f)
how = plan.pop(0) if plan else "works"
with open(todo, "w") as f:
    json.dump(plan, f)

def say(text):
    print(text, flush=True)

if how.startswith("quits"):
    say("no window: " + how)
    sys.exit(int(how.split()[1]))
if how == "bind":
    say("control server failed to bind 127.0.0.1:%d" % port)
    sys.exit(2)
if how == "token":
    say("cannot configure control authentication")
    sys.exit(2)
if how == "slow":
    time.sleep(1.5)
if how == "silent":  # it never says that its window is up
    say = lambda text: None
server = socket.socket()
server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
server.bind(("127.0.0.1", port))
server.listen()
with open(token, "w") as f:
    f.write("secret")
if how == "driver":  # the port is open before the graphics start, and those fail
    time.sleep(0.6)
    server.close()
    subprocess.Popen([sys.executable, *sys.argv, "--safe-gpu"], stdout=sys.stdout, stderr=subprocess.STDOUT)
    sys.exit(0)
say("control server listening on 127.0.0.1:%d" % port)
server.settimeout(20)
while True:
    link, _ = server.accept()
    with link, link.makefile("rwb") as file:
        for line in file:
            asked = json.loads(line)
            ok = asked["method"] != "auth" or asked["params"]["token"] == "secret"
            file.write((json.dumps({"id": asked["id"], "ok": ok, "error": "wrong token", "result": {}}) + "\\n").encode())
            file.flush()
            if asked["method"] == "quit":
                os._exit(0)
'''


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.mkdtemp(prefix="roodini Łódź ")
        # Windows holds a program's files a moment longer; one that began too late for _end ends by itself after 20 s.
        self.addCleanup(own_engine.remove_tree, Path(temp), 30.0)
        self.folder = Path(temp).resolve()
        self.profile = self.folder / "profile"
        self.exchange = self.profile / "exchange"
        self.exchange.mkdir(parents=True)
        self.token = self.profile / "control.token"
        self.program = self.folder / "photocraft.py"
        self.program.write_text(PHOTOCRAFT, encoding="utf-8")
        self.addCleanup(self._end)
        self.told, self.opened, self.launched = [], [], []
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.enter = stack.enter_context
        self.enter(patch.object(start, "tell", lambda _title, text, ask=False: self.told.append(text) or False))
        self.enter(patch.object(start, "open_setup", lambda *args: self.opened.append(args) or self.window))
        self.enter(patch.object(start, "RESTARTS_ITSELF", 3.0))
        self.enter(patch.object(starting, "wait", lambda _seconds: time.sleep(0.02)))
        self.enter(patch("sys.stdout", new=io.StringIO()))
        self.window = True  # the setup's window is there
        self.port = self.unused()

    def _end(self):
        for pid, _port, _safe in self.started():
            with contextlib.suppress(OSError):
                os.kill(pid, 9)
        gc.collect()  # the log is open in this process as well

    @staticmethod
    def unused():
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def started(self):
        file = self.folder / "started.jsonl"
        return [json.loads(line) for line in file.read_text().splitlines()] if file.exists() else []

    def says(self):
        return json.loads((self.profile / start.START_FILE).read_text(encoding="utf-8"))

    def begin(self, *plan, from_setup=False, taken=False):
        """What start_photocraft returns with a PhotoCraft that does ``plan``, one word for each start."""
        (self.folder / "todo.json").write_text(json.dumps(plan))
        args = argparse.Namespace(port=self.port, files=[], from_setup=from_setup)
        return start.start_photocraft(args, self.profile, [PYTHON, str(self.program)], self.token, self.folder,
                                      self.exchange, lambda: self.launched.append(True), taken)


class Starts(Case):
    def test_it_listens(self):
        editor = self.begin()
        self.assertEqual((editor.port, len(self.started()), self.launched), (self.port, 1, [True]))
        self.assertFalse(editor.ended())
        self.assertEqual((self.says()["state"], self.says()["port"]), ("starting", self.port))
        client, _exchange, whose = start.attach(self.port, self.token, self.exchange, None)
        self.assertEqual(whose, "")
        with contextlib.suppress(start.ControlError):
            client.call("quit")
        editor.process.wait(60)
        self.assertTrue(editor.ended())  # closed by the person: no wait for a second one
        self.assertEqual(self.opened, [])

    def test_one_that_does_not_say_when_its_window_is_up(self):
        """Closed by the person after a while, it is over at once: only right after its start it may come back by itself."""
        editor = self.begin("silent")
        with contextlib.suppress(start.ControlError):
            start.attach(self.port, self.token, self.exchange, None)[0].call("quit")
        editor.process.wait(60)
        self.assertFalse(editor.ended())
        with patch.object(start, "AT_ITS_START", 0.0):
            self.assertTrue(editor.ended())

    def test_a_port_that_somebody_else_has(self):
        other = socket.create_server(("127.0.0.1", self.port))
        self.addCleanup(other.close)
        editor = self.begin(taken=True)
        self.assertNotEqual(editor.port, self.port)
        self.assertEqual(self.started()[0][1], editor.port)
        self.assertEqual(self.says()["port"], editor.port)
        self.assertEqual(start._last_port(self.profile), editor.port)  # so that the next start finds it there

    def test_a_free_port(self):
        with socket.socket() as other:
            if sys.platform == "win32":
                other.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            other.bind(("127.0.0.1", self.port))  # kept by Windows, for example: nobody answers there
            self.assertFalse(start.can_listen(self.port))
            self.assertNotEqual(start.free_port(self.port), self.port)
        # One that listens on every address: Windows lets 127.0.0.1 be taken beside it, and only a call finds it. This one
        # listens on 127.0.0.1 alone, or the firewall would ask the person at the screen.
        with socket.create_server(("127.0.0.1", self.port)), patch.object(start, "can_listen", return_value=True):
            self.assertNotEqual(start.free_port(self.port), self.port)

    def test_a_whole_block_of_ports_that_windows_keeps_for_itself(self):
        """As it does for virtual machines. The one that the system picks lies elsewhere."""
        asked = []
        with patch.object(start, "can_listen", lambda port: asked.append(port)):
            port = start.free_port(7878)
            self.assertEqual(asked, list(range(7878, 7918)))
            self.assertNotIn(port, asked)
            self.assertLess(start.free_port(65_530), 65_536)
            self.assertEqual(max(asked), 65_535)  # there are no more
        self.assertTrue(start.can_listen(port))

    def test_a_port_lost_at_the_last_moment(self):
        editor = self.begin("bind")
        self.assertNotEqual(editor.port, self.port)
        self.assertEqual([port for _pid, port, _safe in self.started()], [self.port, editor.port])

    def test_a_damaged_token_is_made_new(self):
        self.token.write_bytes(b"\0\0")
        self.begin("token")
        self.assertEqual((self.token.read_text(), len(self.started())), ("secret", 2))

    def test_it_closes_right_away_once(self):
        self.assertIsInstance(self.begin("quits 3"), start.Editor)
        self.assertEqual((len(self.started()), self.launched, self.told, self.opened), (2, [True], [], []))

    def test_it_closes_right_away_twice(self):
        (self.profile / "photocraft.log").write_text("of yesterday\n", encoding="utf-8")
        self.assertEqual(self.begin("quits 3", "quits 4"), 2)
        said = self.says()
        self.assertEqual((said["state"], said["code"]), ("quits", 4))
        log = (self.profile / "photocraft.log").read_bytes()[said["log"]:].decode()
        self.assertEqual(log.split("\n")[0].strip(), "no window: quits 3")  # both tries, and nothing of yesterday
        self.assertIn("quits 4", log)
        self.assertEqual((self.opened, self.told), ([("--trouble",)], []))

    def test_that_window_says_it_itself_when_it_started_this(self):
        self.assertEqual(self.begin("quits 3", "quits 3", from_setup=True), 2)
        self.assertEqual((self.opened, self.told, self.says()["state"]), ([], [], "quits"))

    def test_without_that_window_a_message_does(self):
        self.window = False
        self.assertEqual(self.begin("quits 3", "quits 3"), 2)
        self.assertEqual(len(self.told), 1)
        self.assertIn("PhotoCraft closed right away (code 3).", self.told[0])

    def test_a_weak_graphics_driver(self):
        """PhotoCraft ends with 0 and starts itself again with --safe-gpu, on the same port."""
        editor = self.begin("driver")
        deadline = time.monotonic() + 60
        while editor.process is not None and time.monotonic() < deadline:
            self.assertFalse(editor.ended())
            time.sleep(0.02)
        self.assertIsNone(editor.process)
        self.assertEqual([safe for _pid, _port, safe in self.started()], [False, True])
        self.assertFalse(editor.ended())
        client = start.attach(self.port, self.token, self.exchange, None)[0]
        self.assertTrue(client.alive())

    def test_one_that_ends_with_0_and_does_not_come_back(self):
        with patch.object(start, "RESTARTS_ITSELF", 0.3):
            self.assertEqual(self.begin("quits 0", "quits 0"), 2)
        self.assertEqual(self.says()["code"], 0)

    def test_it_takes_very_long(self):
        with patch.object(start, "SLOW", 0.3):
            editor = self.begin("slow")
        self.assertIsInstance(editor, start.Editor)  # it goes on waiting
        self.assertEqual((self.opened, self.told), ([("--trouble",)], []))
        self.window = False
        self.port = self.unused()
        with patch.object(start, "SLOW", 0.3):
            self.assertEqual(self.begin("slow"), 2)
        self.assertEqual(self.told, ["PhotoCraft did not start its control channel within a minute."])
        self.assertEqual(self.says()["state"], "slow")
        self.assertGreater(self.says()["photocraft"], 0)  # so that the setup's window can end it

    def legacy(self):
        """The profile of OpenFill 0.48, with the token of its own PhotoCraft."""
        folder = self.folder / "OpenFill"
        folder.mkdir(exist_ok=True)
        (folder / "control.token").write_text("theirs", encoding="utf-8")
        return folder

    def test_another_program_at_the_port_is_not_taken_for_it(self):
        self.token.write_text("secret", encoding="utf-8")
        for answer in (b"", b"220 a mail server\r\n", b'{"id": "auth", "ok": false}\n', b"[]\n"):
            with self.subTest(answer):
                server = socket.create_server(("127.0.0.1", 0))
                self.addCleanup(server.close)

                def serve(server=server, answer=answer):
                    with contextlib.suppress(OSError):
                        while True:
                            link, _ = server.accept()
                            link.sendall(answer)
                            link.close()

                threading.Thread(target=serve, daemon=True).start()
                self.assertIsNone(start.attach(server.getsockname()[1], self.token, self.exchange, None))
                self.assertIsNone(start.attach(server.getsockname()[1], self.token, self.exchange, self.legacy()))


class TheWindow(Case):
    """start.json, and when the setup's window opens."""

    def namespace(self, **more):
        return argparse.Namespace(**{"port": self.port, "files": [], "from_setup": False, "no_bar": False, **more})

    def test_without_photocraft(self):
        with patch.object(start, "connect_in_background", create=True):
            for from_setup, opened in ((False, [("--trouble",)]), (True, [])):
                self.opened.clear()
                code = start._start(self.namespace(from_setup=from_setup), self.profile, self.exchange, None)
                self.assertEqual((code, self.says()["state"], self.opened, self.told), (2, "none", opened, []))
            self.window = False
            self.assertEqual(start._start(self.namespace(), self.profile, self.exchange, None), 2)
        self.assertIn("PhotoCraft was not found.", self.told[0])

    def test_photocraft_is_open_without_roodini(self):
        """The setup's window asks for it to be closed; without that window a message does, as before."""
        with patch.object(start, "plain_photocraft_running", return_value=True):
            code = start._start(self.namespace(from_setup=True), self.profile, self.exchange, ["photocraft"])
            self.assertEqual((code, self.says()["state"], self.told), (2, "open", []))
            self.assertEqual(start._start(self.namespace(), self.profile, self.exchange, ["photocraft"]), 1)
        self.assertIn("PhotoCraft is already open without Roodini.", self.told[0])

    def test_a_fault_of_roodini_itself(self):
        with patch.object(start, "default_profile", return_value=self.profile), \
                patch.object(start, "find_photocraft", return_value=["photocraft"]), \
                patch.object(start, "running_companion", return_value=None), patch.object(start, "_keep_output"), \
                patch.object(start, "_start", side_effect=ValueError("a broken file")), patch.object(start, "core_settings"), \
                patch("sys.stderr", new=io.StringIO()) as errors:
            with patch.object(start, "setup_script", return_value=Path("Roodini setup.pyw")):
                self.assertEqual(start.main(["--no-bar"]), 2)
            self.assertEqual((self.says()["state"], self.opened), ("failed", [("--trouble",)]))
            self.assertIn("a broken file", errors.getvalue())
            with patch.object(start, "setup_script", return_value=None), self.assertRaises(ValueError):
                start.main(["--no-bar"])  # as before: a terminal, or another build's own way to show it

    def test_a_second_double_click_waits_for_the_first(self):
        first = hold(self.profile / start.STARTING_LOCK, 0)
        here = [None, None, {"pid": 1}]
        with patch.object(start, "running_companion", lambda _profile: here.pop(0) if len(here) > 1 else here[0]):
            self.assertEqual(start.wait_for_turn(self.profile), (None, {"pid": 1}))
        with patch.object(start, "running_companion", return_value=None):
            threading.Timer(0.3, first.close).start()  # the first one gave up
            lock, running = start.wait_for_turn(self.profile)
            self.assertIsNotNone(lock)
            self.assertIsNone(running)
            self.assertEqual(start.wait_for_turn(self.profile, patience=0.1), (None, None))  # never for ever
            lock.close()

    def test_the_first_one_is_up_when_the_second_gets_its_turn(self):
        """It lets go of the turn a moment after it is up. The second one had the turn then, and there were two Roodinis."""
        with patch.object(start, "running_companion", return_value={"pid": 1}):
            self.assertEqual(start.wait_for_turn(self.profile), (None, {"pid": 1}))
        lock = hold(self.profile / start.STARTING_LOCK, 0)
        self.assertIsNotNone(lock)  # it has given the turn back
        lock.close()

    def test_a_start_in_the_middle_of_an_update_waits_for_it(self):
        """The update needs the turn as well, and puts another version here. A start that came first would keep the old one."""
        from roodini_photocraft import places

        update, came = hold(self.profile / places.UPDATE_LOCK, 0), []
        thread = threading.Thread(target=lambda: came.append(start.wait_for_turn(self.profile)))
        with patch.object(start, "running_companion", return_value=None):
            thread.start()
            turn = hold(self.profile / start.STARTING_LOCK, 20)  # the update gets it
            self.assertIsNotNone(turn)
            thread.join(0.5)
            self.assertEqual(came, [])
            update.close()
            turn.close()
            thread.join(30)
            self.assertEqual([running for _lock, running in came], [None])
            self.assertIsNotNone(came[0][0])
            came[0][0].close()
            for name in (places.UPDATE_LOCK, places.HELPER_LOCK):  # the old Roodini has the one, the update's helper the other
                update, began = hold(self.profile / name, 0), time.monotonic()
                lock, _running = start.wait_for_turn(self.profile, patience=0.6)  # not for ever
                self.assertGreater(time.monotonic() - began, 0.5, name)
                self.assertIsNotNone(lock)
                lock.close()
                update.close()

    def test_the_icon_s_folder_is_left(self):
        """Whatever Roodini starts would work in there too, and Windows moves no folder that somebody works in."""
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        app, other = self.folder / "app", self.folder / "pictures"
        for folder in (app / "roodini_photocraft", other):
            folder.mkdir(parents=True)
        for program, cwd, leaves in ((app, app, True), (app, app / "roodini_photocraft", True), (app, other, False), (other, other, False)):
            with self.subTest(program=program.name, cwd=cwd.name), patch.object(start, "HERE", program / "roodini_photocraft"):
                os.chdir(cwd)
                args = argparse.Namespace(files=["a.png"])
                start.leave_the_program(args)
                self.assertEqual(os.path.samefile(os.getcwd(), Path.home() if leaves else cwd), True)
                self.assertEqual(args.files, [str(Path(args.here) / "a.png")] if leaves else ["a.png"])
                self.assertTrue(os.path.samefile(args.here, cwd))
        os.chdir(here)

    def test_a_folder_that_is_gone(self):
        """Roodini is started in a terminal whose folder somebody has deleted."""
        args = argparse.Namespace(files=[])
        with patch.object(start.os, "getcwd", side_effect=FileNotFoundError(2, "No such file or directory")), \
                patch.object(start.os, "chdir") as moved:
            start.leave_the_program(args)
        self.assertIsNone(args.here)
        moved.assert_not_called()

    def test_an_update_came_while_the_question_stood(self):
        with patch.object(start, "tell", return_value=True), patch.object(start, "plain_photocraft_running", side_effect=[True, False]), \
                patch.object(start, "running_companion", return_value=None), patch.object(start, "replaced", return_value=True), \
                patch.object(start.subprocess, "Popen") as popen, patch.object(start, "start_photocraft") as launched:
            args = self.namespace(turn=self.turn(), here=str(self.folder))
            self.assertEqual(start._start(args, self.profile, self.exchange, ["photocraft"]), 0)
        launched.assert_not_called()
        self.assertEqual(popen.call_args.kwargs["cwd"], str(self.folder))
        lock = self.turn()
        self.assertIsNotNone(lock)
        lock.close()

    def test_a_roodini_that_is_closing_is_not_handed_anything(self):
        """PhotoCraft was closed a moment ago and Roodini is started again. The old one still answers for up to a second: it took
        the pictures, and the person got a PhotoCraft without Roodini, or nothing."""
        from roodini_photocraft import web

        going = []
        server, url = web.serve(SimpleNamespace(key="k" * 20, state=Mock(), closing=lambda: bool(going)))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base, key = url.split("/?key=")
        there = self.profile / start.COMPANION_FILE
        there.write_text(json.dumps({"pid": 1, "base": base, "key": key, "header": start.brand.KEY_HEADER}), encoding="utf-8")
        self.assertEqual(start.running_companion(self.profile, 5)["pid"], 1)
        going.append(True)
        began = time.monotonic()
        self.assertIsNone(start.running_companion(self.profile))  # who only looks does not wait
        self.assertLess(time.monotonic() - began, 3)
        began = time.monotonic()
        gone = threading.Timer(0.6, drop, [there])
        gone.start()
        self.addCleanup(gone.join)
        self.assertIsNone(start.running_companion(self.profile, 60))
        self.assertTrue(0.3 < time.monotonic() - began < 30)

    def test_when_photocraft_counts_as_closed(self):
        log = self.profile / "photocraft.log"
        log.write_text("", encoding="utf-8")
        process = Mock(returncode=None)
        process.poll.side_effect = lambda: process.returncode
        editor = start.Editor(process, self.port, log, 0)
        self.assertFalse(start.closing(editor, self.port))
        process.returncode = 0  # it may be starting itself again: its window was not there yet
        self.assertFalse(start.closing(editor, self.port))
        log.write_text(start.WINDOW_IS_UP + " 127.0.0.1", encoding="utf-8")
        self.assertTrue(start.closing(editor, self.port))
        process.returncode = 5  # it crashed
        log.write_text("", encoding="utf-8")
        self.assertTrue(start.closing(editor, self.port))
        for editor.process in (None, process):
            with patch.object(start, "port_open", return_value=True) as looked:
                self.assertEqual(start.closing(editor if editor.process is None else None, 5), False)
            looked.assert_called_once_with(5)
        with patch.object(start, "port_open", return_value=False):
            self.assertTrue(start.closing(None, 5))  # one that Roodini joined

    def test_a_home_folder_without_locks(self):
        """On a drive of another computer, say. Nobody waits two minutes for somebody who is not there."""
        began = time.monotonic()
        with patch("roodini.shared_files.hold", lambda _path, _wait=0.5: None), \
                patch.object(start, "running_companion", return_value=None):
            self.assertEqual(start.wait_for_turn(self.profile), (None, None))
        self.assertLess(time.monotonic() - began, 30)
        self.assertEqual([path.name for path in self.profile.glob("*.lock")], [])

    def test_where_that_window_is(self):
        """In an installed or unzipped Roodini for Windows. Not in a checkout, nor in a build that has none."""
        home = self.folder / "app"
        (home / "roodini_photocraft").mkdir(parents=True)
        with patch.object(start, "HERE", home / "roodini_photocraft"), patch.object(start.sys, "platform", "win32"):
            self.assertIsNone(start.setup_script())
            (home / "Roodini setup.pyw").write_text("")
            self.assertIsNone(start.setup_script())
            (home / "roodini").mkdir()
            self.assertEqual(start.setup_script(), home / "Roodini setup.pyw")
            with patch.object(start.sys, "platform", "linux"):
                self.assertIsNone(start.setup_script())

    def test_how_it_is_opened(self):
        self.enter(patch.object(start, "open_setup", REAL_OPEN))
        with patch.object(start.subprocess, "Popen") as process:
            with patch.object(start, "setup_script", return_value=None):
                self.assertFalse(start.open_setup("--still"))
            process.assert_not_called()
            with patch.object(start, "setup_script", return_value=Path("C:/x/Roodini setup.pyw")):
                self.assertTrue(start.open_setup("--still"))
            command, more = process.call_args[0][0], process.call_args[1]
            self.assertEqual(command[1:], [str(Path("C:/x/Roodini setup.pyw")), "--still"])
            self.assertEqual(more["cwd"], str(Path.home()))  # never the program's folder, which an update replaces
            process.side_effect = OSError("refused")
            with patch.object(start, "setup_script", return_value=Path("x.pyw")):
                self.assertFalse(start.open_setup())

    def test_the_small_window_opens_only_for_something_that_is_missing(self):
        class Setup:
            left = False

            def __init__(self, missing):
                self._missing = missing

            def missing(self):
                return self._missing

            def leave(self):
                self.left = True

        for missing in (True, False):
            setup = Setup(missing)
            self.assertEqual(start.still_to_do(SimpleNamespace(setup=setup)), missing)
            self.assertTrue(setup.left)  # the small window shows it from now on

        base = self.profile / "roodini"
        base.mkdir()
        app = SimpleNamespace(paths=SimpleNamespace(base=base), catalog=[], settings=SimpleNamespace(comfy_dir=""))
        service = SimpleNamespace(app=app)
        self.assertFalse(start.still_to_do(service))  # nobody ever asked for anything
        wish = Wish()
        wish.made, wish.engine_dir = time.time(), str(self.folder / "engine")
        for paused, finished, still in ((False, 0, True), (True, 0, False), (False, time.time(), False)):
            wish.paused, wish.finished = paused, finished
            wish.save(base)
            self.assertEqual(start.still_to_do(service), still, (paused, finished))

    def test_this_computer_is_asked_without_a_proxy(self):
        """A company's proxy would answer in its place."""
        handlers = [handler for handler in start._local.handlers if type(handler).__name__ == "ProxyHandler"]
        self.assertEqual([handler.proxies for handler in handlers], [{}] if handlers else [])
        with patch.dict(os.environ, http_proxy="http://127.0.0.1:9", HTTP_PROXY="http://127.0.0.1:9"):
            self.assertIsNone(start.running_companion(self.profile))
            from roodini_photocraft import web

            server, url = web.serve(SimpleNamespace(key="k" * 20, state=Mock()))
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            base, key = url.split("/?key=")
            with contextlib.suppress(start.urllib.error.HTTPError):
                start._local.open(start._req({"base": base, "key": key}, "/api/nothing"), timeout=5).close()

    def turn(self):
        return hold(self.profile / start.STARTING_LOCK, 0)

    def test_a_message_does_not_keep_the_next_start_waiting(self):
        """It stands until somebody answers it. Whoever opened Roodini once more meanwhile saw nothing happen for two minutes."""
        free, self.window = {}, False

        def tell(_title, text, ask=False):
            lock = self.turn()
            free[text.partition(".")[0].partition(" (")[0]] = lock is not None
            if lock is not None:
                lock.close()
            return False

        photocraft = [PYTHON, str(self.program)]
        with patch.object(start, "tell", tell):
            for command, plain, plan in ((None, False, []), (photocraft, True, []), (photocraft, False, ["quits 3", "quits 3"]), (photocraft, False, ["slow"])):
                (self.folder / "todo.json").write_text(json.dumps(plan))
                args = self.namespace(turn=self.turn(), port=self.unused())
                self.assertIsNotNone(args.turn)
                with patch.object(start, "plain_photocraft_running", return_value=plain), patch.object(start, "SLOW", 0.3 if plan == ["slow"] else 60.0):
                    start._start(args, self.profile, self.exchange, command)
                args.turn.close()
        self.assertEqual(free, dict.fromkeys(free, True))
        self.assertEqual(len(free), 4, free)

    def test_the_question_is_answered_while_another_start_is_on_its_way(self):
        """PhotoCraft was closed and Roodini opened once more while the question stood. OK on it opens no second PhotoCraft."""
        other = []

        def ask(*_a, **_k):
            other.append(self.turn())
            return True

        there = {"pid": 1}
        with patch.object(start, "tell", ask), patch.object(start, "plain_photocraft_running", side_effect=[True, False]), \
                patch.object(start, "running_companion", side_effect=[None, there]), patch.object(start, "hand_over", return_value=0) as handed, \
                patch.object(start, "start_photocraft", return_value=2) as launched:
            args = self.namespace(turn=self.turn(), files=["a.png"])
            self.assertEqual(start._start(args, self.profile, self.exchange, ["photocraft"]), 0)
        self.assertIsNotNone(other[0], "the one that waits for an answer has given the turn away")
        other[0].close()
        handed.assert_called_once_with(there, ["a.png"], ["photocraft"])
        launched.assert_not_called()

    def test_nobody_else_came_and_ok_goes_on(self):
        """It has the turn again before PhotoCraft is started."""
        held = []
        with patch.object(start, "tell", return_value=True), patch.object(start, "plain_photocraft_running", side_effect=[True, True, False]), \
                patch.object(start, "running_companion", return_value=None), \
                patch.object(start, "start_photocraft", side_effect=lambda *_a: held.append(self.turn()) or 2):
            args = self.namespace(turn=self.turn())
            self.assertEqual(start._start(args, self.profile, self.exchange, ["photocraft"]), 2)
        self.assertEqual(held, [None])
        args.turn.close()


REAL_OPEN = start.open_setup


class Boot(unittest.TestCase):
    """The icon's own few lines. There is no terminal behind them, so a module that cannot be loaded must not end in silence."""

    def run_it(self, *args, main="def main(args):\n    print('started', args)\n    return 7\n", setup=True):
        with tempfile.TemporaryDirectory(prefix="roodini ł ") as temp:
            app = Path(temp)
            (app / "roodini_photocraft").mkdir()
            (app / "roodini_photocraft" / "__init__.py").write_text("")
            (app / "roodini_photocraft" / "__main__.py").write_text(main)
            (app / install.BOOT).write_text(install.BOOT_TEXT, encoding="utf-8")
            if setup:
                (app / install.SETUP_BOOT).write_text("import sys\nprint('window', sys.argv[1:], __name__)\nraise SystemExit(5)\n")
            done = subprocess.run([sys.executable, "-I", str(app / install.BOOT), *args], capture_output=True, text=True, timeout=120)
            return done.returncode, done.stdout.strip(), done.stderr

    def test_it_starts_roodini(self):
        self.assertEqual(self.run_it("a.png")[:2], (7, "started ['a.png']"))

    def test_what_cannot_be_loaded_is_told_by_the_window(self):
        broken = "import a_file_that_a_scanner_took\n"
        for main in (broken, "def main(", "\0" * 500):  # taken away, cut off, or lost in a power cut
            self.assertEqual(self.run_it(main=main)[:2], (5, "window ['--trouble'] __main__"))
        code, out, errors = self.run_it("--from-setup", main=broken)  # that window sees it itself
        self.assertEqual((code, out), (1, ""))
        self.assertIn("a_file_that_a_scanner_took", errors)
        self.assertEqual(self.run_it(main=broken, setup=False)[0], 1)


class SetupScript(unittest.TestCase):
    """The few lines that open the setup's window. No terminal is behind them either: whatever goes wrong is said."""

    def run_it(self, window, system="win32"):
        """(exit code, what was said, what went wrong). ``self.marked``: Roodini's own Python still has its mark afterwards."""
        with tempfile.TemporaryDirectory(prefix="roodini ł ") as temp:
            app = Path(temp)
            mark = app / "[runtime]" / "roodini-runtime-3.13.17-13.0.0.txt"
            mark.parent.mkdir()
            mark.write_text("")
            (app / "roodini_photocraft").mkdir()
            (app / "roodini_photocraft" / "__init__.py").write_text("")
            if window is not None:
                (app / "roodini_photocraft" / "first_window.py").write_text(window)
            shutil.copy2(APP / install.SETUP_BOOT, app)
            code = ("import ctypes, runpy, sys, types\n"
                    "said = lambda _window, text, title, flags: print('message:', ascii(text))\n"
                    "ctypes.windll = types.SimpleNamespace(user32=types.SimpleNamespace(MessageBoxW=said))\n"
                    "sys.platform, sys.base_prefix, sys.argv = sys.argv[1], sys.argv[2], sys.argv[3:]\n"
                    "runpy.run_path(sys.argv[0], run_name='__main__')")
            done = subprocess.run([sys.executable, "-I", "-c", code, system, str(mark.parent), str(app / install.SETUP_BOOT), "--still"],
                                  capture_output=True, text=True, timeout=120)
            self.marked = mark.exists()
            return done.returncode, done.stdout, done.stderr

    def test_it_opens_the_window(self):
        code, out, errors = self.run_it("def start(args):\n    print('opened', args)\n    return 7\n")
        self.assertEqual((code, out.strip(), self.marked), (7, "opened ['--still']", True), errors)

    def test_on_a_mac_it_names_the_way_there(self):
        """python.org's Python opens it with a double-click there too, and the installer in it knows only Windows."""
        for system in ("darwin", "linux"):
            with self.subTest(system):
                code, out, errors = self.run_it("print('opened')\n", system)
                self.assertEqual((code, self.marked), (1, True), errors)
                self.assertIn("run: sh install.sh", out)
                self.assertNotIn("opened", out)

    def test_what_goes_wrong_is_said(self):
        damaged = "message: 'A part of Roodini is damaged. Please download Roodini again and open the new file."
        for window in (None, "def start(", "\0" * 500, "import a_file_that_a_scanner_took\n"):
            with self.subTest(window):
                code, out, errors = self.run_it(window)
                self.assertEqual((code, out.count(damaged)), (1, 1), out + errors)
                self.assertFalse(self.marked)  # the damage may be in there: the new download makes it anew
        code, out, _errors = self.run_it("def start(args):\n    raise ValueError('something else')\n")
        self.assertEqual((code, out.count("message: \"Roodini's window did not open. Please open it again.")), (1, 1), out)


if __name__ == "__main__":
    unittest.main()
