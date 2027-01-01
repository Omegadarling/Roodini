# SPDX-License-Identifier: Apache-2.0
"""Starting Roodini's own engine for work (ServerManager.start): another port when its usual one is taken, patience with a
first start, a reason when it does not come; and that every other engine is started as before. No real engine, no window."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from roodini import catalog, comfy_api, comfy_setup, downloads, engine_doctor, legacy, server, setup_state, supervisor
from roodini.app import App
from roodini.backend import BackendUnavailable, GenerationCancelled, ModelMissing
from roodini.config import ENGINE_FOLDER, Paths, Settings
from roodini.server import EngineDidNotStart, ServerManager, port_free
from roodini.shared_files import hold, read_json, write_json


def eleven_free_ports():
    """The first of eleven in a row that nobody listens on. Another run of these tests begins to look somewhere else."""
    begin = os.getpid() % 900
    for first in (20000 + (begin + n) % 900 * 11 for n in range(900)):
        if all(port_free(host, first + n) for n in range(11) for host in ("127.0.0.1", "0.0.0.0")):  # either may be taken alone
            return first
    raise unittest.SkipTest("no eleven free ports in a row")


PORT = eleven_free_ports()


def serve(argv):
    """Something that answers like a ComfyUI which was started with ``argv`` (None: like another program)."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            known = argv is not None and self.path == "/system_stats"
            body = json.dumps({"system": {"argv": argv}, "devices": []}).encode() if known else b"hello"
            self.send_response(200 if known else 404)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    answers = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    answers.daemon_threads = True
    threading.Thread(target=answers.serve_forever, args=(0.05,), daemon=True).start()
    return answers


class OwnEngineCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.place = self.root / "Roodini" / "ComfyUI"
        self.engine = self.make(self.place / ENGINE_FOLDER)
        comfy_setup.set_engine(self.place, folder=ENGINE_FOLDER, step="done")
        self.paths = Paths(self.root / "profile").ensure()
        self.settings = Settings(comfy_dir=str(self.engine), startup_timeout=30)
        self.manager = ServerManager(self.settings, self.paths)
        self.manager.watch_pid = os.getpid()
        self.manager.tasks_dir.mkdir()
        self.spawned, self.said = [], []
        self.patch(ServerManager, "_spawn_detached", lambda _m, cmd: self.spawned.append(cmd))
        self.patch(legacy, "managed_engine_dir", lambda *_a, **_k: self.root / "nowhere")
        self.patch(legacy, "managed_engine_dirs", lambda *_a, **_k: [])
        self.patch(comfy_api, "LOOPBACK_PROBE_TIMEOUT", 0.02)  # Windows takes its time to say that nobody listens
        self.ahead = 0.0  # only a sleep makes time pass here, so a busy computer changes nothing
        self.patch(server.time, "sleep", self.passes)
        self.patch(server.time, "monotonic", lambda: 5000.0 + self.ahead)

    def patch(self, target, name, value):
        patch = mock.patch.object(target, name, value)
        patch.start()
        self.addCleanup(patch.stop)

    @staticmethod
    def make(folder):
        for name in ("python_embeded/python.exe", "ComfyUI/main.py"):
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text("", encoding="utf-8")
        return folder

    def passes(self, seconds):
        """Time in these tests: a second of waiting is over at once, and what is planned for then happens."""
        self.ahead += seconds
        if self.each_second:
            self.each_second()

    each_second = None

    @property
    def main(self):
        return str(self.engine / "ComfyUI" / "main.py")

    def answers(self, argv):
        there = serve(argv)
        self.addCleanup(there.server_close)
        self.addCleanup(there.shutdown)
        return there.server_address[1]

    def usual(self, port):
        self.settings.url = f"http://127.0.0.1:{port}"

    def app(self):
        io = SimpleNamespace(profile_dir=lambda: self.root / "gimp", message=lambda _text: None)
        app = App(interactive=False, io=io, runner_cls=object)
        app.settings.comfy_dir = str(self.engine)
        self.addCleanup(self.close_log, app.log)
        return app

    @staticmethod
    def close_log(log):
        for handler in list(log.handlers):
            log.removeHandler(handler)
            handler.close()

    def state(self, port, **more):
        write_json(self.paths.state, {"supervisor_pid": os.getpid(), "server_pid": 1, "url": f"http://127.0.0.1:{port}",
                                      "status": "starting", **more})

    def port_of(self, cmd):
        return int(cmd[cmd.index("--port") + 1])


class WhoseEngine(OwnEngineCase):
    def setUp(self):
        super().setUp()
        self.patch(comfy_api, "LOOPBACK_PROBE_TIMEOUT", 0.5)  # here somebody does answer, on a busy computer not within 0.02 s

    def test_which_one_is_roodinis_own(self):
        self.assertEqual(self.manager.own_engine()["main"], Path(self.main))
        hers = self.make(self.root / "AI" / ENGINE_FOLDER)  # the same archive, unpacked by the person
        for changes in ({"comfy_dir": str(hers)}, {"comfy_dir": str(self.make(self.root / "ComfyUI"))}, {"comfy_dir": ""},
                        {"remote_fibo": True}, {"backend": "a1111"}):
            with self.subTest(changes):
                other = ServerManager(Settings(**{"comfy_dir": str(self.engine), **changes}), self.paths)
                self.assertIsNone(other.own_engine())
        with mock.patch.object(legacy, "managed_engine_dirs", lambda *_a, **_k: [hers.parent]):  # from before the state file
            self.settings.comfy_dir = str(hers)
            self.assertIsNotNone(self.manager.own_engine())

    def test_a_comfyui_of_somebody_else_on_the_usual_port_is_not_it(self):
        hers = str(self.root / "her ComfyUI" / "main.py")
        for argv, own in (([self.main, "--port", "8188"], True), ([hers], False), (["ComfyUI\\main.py"], False), ([], False),
                          (None, False)):
            with self.subTest(argv):
                self.usual(self.answers(argv))
                self.assertEqual(self.manager.is_healthy(), own)
        self.usual(self.answers([hers]))
        self.settings.autostart = False  # she starts ComfyUI herself, and says so
        self.assertTrue(self.manager.is_healthy())
        self.settings.autostart, self.settings.comfy_dir = True, str(self.make(self.root / "her ComfyUI"))
        self.assertTrue(self.manager.is_healthy())  # any ComfyUI is fine where Roodini's own is not in use

    def test_start_was_pressed(self):
        """The tick for starting it by itself is out. Somebody presses Start: it counts for the session, and the setting stays."""
        self.settings.autostart = False
        with mock.patch.object(self.manager, "start", return_value="http://127.0.0.1:8188") as start, \
                mock.patch.object(self.manager, "is_healthy", return_value=False):
            with self.assertRaisesRegex(BackendUnavailable, "is not running at"):
                self.manager.ensure_running()
            start.assert_not_called()
            self.manager.asked = True
            self.assertEqual(self.manager.ensure_running(), "http://127.0.0.1:8188")
        self.assertEqual((self.manager.may_start, self.settings.autostart), (True, False))
        self.usual(self.answers([str(self.root / "her ComfyUI" / "main.py")]))
        self.assertFalse(self.manager.is_healthy(), "and somebody else's on that port is not taken for it")

    def test_no_engine_of_roodinis_at_all_is_as_before(self):
        self.usual(self.answers([str(self.root / "her ComfyUI" / "main.py")]))  # she started hers by hand and set nothing
        self.settings.comfy_dir = str(self.root / "Roodini" / "nothing" / ENGINE_FOLDER)
        self.assertTrue(self.manager.is_healthy())
        self.assertEqual(self.manager.ensure_running(), self.settings.url)

    def test_the_same_engine_under_another_name_of_its_folder(self):
        other_way = str(self.root / "short" / "main.py")  # a junction, a drive made with subst
        self.usual(self.answers([other_way]))
        self.assertFalse(self.manager.is_healthy())
        self.state(8188, command=["python.exe", "-s", other_way])
        self.assertTrue(self.manager.is_healthy(self.settings.url))


    def test_the_same_engine_started_by_hand(self):
        # From its own folder, as the .bat file in it does: its command line names no folder, but Windows knows whose port it is.
        port = self.answers(["ComfyUI\\main.py", "--windows-standalone-build"])
        self.usual(port)
        for ports, own in (([port], True), ([port + 1], False), ([], False)):
            with mock.patch.object(server, "ports_of", return_value=ports) as asked:
                self.assertEqual(self.manager.is_healthy(), own)
            asked.assert_called_once_with(self.engine / "python_embeded" / "python.exe")
        with mock.patch.object(server, "ports_of", return_value=[port]):
            self.assertEqual(self.manager.ensure_running(), self.settings.url)
        self.assertEqual(self.spawned, [])


class AlreadyRunning(OwnEngineCase):
    """GIMP's Roodini shares the engine, and somebody may have started it by hand on a port of its own."""

    def test_it_is_used_wherever_it_answers(self):
        self.usual(self.answers([str(self.root / "her ComfyUI" / "main.py")]))
        port = self.answers([self.main])
        with mock.patch.object(server, "ports_of", return_value=[port]):
            url = self.manager.ensure_running()
            self.assertEqual((url, self.manager.url(), self.spawned), (f"http://127.0.0.1:{port}", url, []))
            self.assertTrue(self.manager.is_healthy())
            self.assertEqual(self.manager.ensure_running(), url)
            self.settings.comfy_dir = str(self.make(self.root / "her ComfyUI"))  # she chooses her own instead
            self.assertEqual(self.manager.url(), self.settings.url)

    def test_and_one_of_its_own_starts_when_that_one_is_gone(self):
        self.usual(PORT)
        there = serve([self.main])
        with mock.patch.object(server, "ports_of", return_value=[there.server_address[1]]):
            self.manager.start()
            there.shutdown()
            there.server_close()
            self.assertFalse(self.manager.is_healthy())

            def each_second():
                if self.spawned and not self.paths.state.exists():
                    self.state(self.answers([self.main]))

            self.each_second = each_second
            self.assertEqual(self.manager.ensure_running(), read_json(self.paths.state)["url"])
        self.assertEqual(self.port_of(self.spawned[0]), PORT)

    def test_a_program_of_it_that_is_no_comfyui_is_not_it(self):
        self.usual(PORT)
        with mock.patch.object(server, "ports_of", return_value=[self.answers(None)]):
            self.assertEqual(self.manager._runs_already(self.engine / "python_embeded" / "python.exe"), "")


class ThePort(OwnEngineCase):
    def comes(self, argv=None):
        """The engine answers a few seconds after it was started, on the port it was given."""

        def each_second():
            if self.spawned and not self.paths.state.exists():
                self.state(self.answers(argv or [self.main]))

        self.each_second = each_second

    def test_the_usual_one_when_it_is_free(self):
        self.usual(PORT)
        self.comes()
        url = self.manager.start()
        self.assertEqual(self.port_of(self.spawned[0]), PORT)
        self.assertEqual(url, read_json(self.paths.state)["url"])
        self.assertIn("last_used", read_json(self.paths.state))

    def test_the_next_free_one_when_somebody_has_it(self):
        port = self.answers([str(self.root / "her ComfyUI" / "main.py")])
        self.usual(port)
        self.comes()
        self.manager.start()
        self.assertEqual(len(self.spawned), 1)
        self.assertGreater(self.port_of(self.spawned[0]), port)
        self.assertLessEqual(self.port_of(self.spawned[0]), port + server.MORE_PORTS)

    def test_one_that_is_lost_in_the_last_moment(self):
        self.usual(PORT)

        def each_second():
            if len(self.spawned) == 1 and not self.paths.state.exists() and not (self.paths.base / supervisor.EXIT_FILE).exists():
                self.state(PORT)
                self.paths.server_log.write_text(
                    f"[ERROR] Port {PORT} is already in use on address 127.0.0.1. Please close the other application", "utf-8")
            elif len(self.spawned) == 1:
                write_json(self.paths.base / supervisor.EXIT_FILE, {"code": 1, "supervisor_pid": os.getpid()})
                self.paths.state.unlink(missing_ok=True)
            elif not self.paths.state.exists():
                self.state(self.answers([self.main]))

        self.each_second = each_second
        self.manager.start()
        self.assertEqual([self.port_of(cmd) for cmd in self.spawned], [PORT, PORT + 1])

    def test_none_is_free(self):
        self.usual(PORT)
        with mock.patch.object(server, "port_free", return_value=False), self.assertRaises(BackendUnavailable) as told:
            self.manager.start()
        self.assertIn(f"Port {PORT} is used by another program", str(told.exception))
        self.assertEqual(self.spawned, [])

    def test_a_port_is_asked_for_as_comfyui_does(self):
        with socket.socket() as taken:
            taken.bind(("127.0.0.1", 0))
            taken.listen(1)
            port = taken.getsockname()[1]
            self.assertFalse(port_free("127.0.0.1", port))
        self.assertTrue(port_free("127.0.0.1", port))
        with mock.patch.object(server.socket.socket, "bind", side_effect=PermissionError(13, "Windows keeps it")):
            self.assertFalse(port_free("127.0.0.1", port))
        self.assertFalse(port_free("127.0.0.1", 70000))


class ThePatience(OwnEngineCase):
    def test_a_first_start_may_take_its_time_while_its_log_grows(self):
        self.usual(PORT)
        seconds = [0]

        def each_second():
            seconds[0] += 1
            if seconds[0] == 2:
                self.state(PORT)
            if seconds[0] % 20 == 0:
                with open(self.paths.server_log, "a", encoding="utf-8") as f:
                    f.write("still reading files\n")
            if seconds[0] == 110:
                self.state(self.answers([self.main]))

        self.each_second = each_second
        self.manager.start(progress=lambda share, words: self.said.append((share, words)))
        self.assertGreaterEqual(seconds[0], 110)  # startup_timeout is 30 here
        self.assertEqual(self.said[0][1], "Starting the AI backend... 0 s")
        self.assertRegex(self.said[-1][1], r"^Starting the AI backend\. The first time takes some minutes\. 1\d\d s$")
        self.assertTrue(all(0 <= share <= 0.95 for share, _ in self.said))

    def fails(self, *, log="", code=None, seconds=200):
        """It never answers; its process is gone after ``seconds``, if a code says how."""
        self.usual(PORT)
        self.paths.server_log.write_text("from the start before\nCUDA out of memory\n", encoding="utf-8")
        passed, asked = [0], []

        def each_second():
            passed[0] += 1
            if passed[0] == 1:
                self.state(PORT)
                with open(self.paths.server_log, "a", encoding="utf-8") as f:
                    f.write(log)
            if code is not None and passed[0] == seconds:
                write_json(self.paths.base / supervisor.EXIT_FILE, {"code": code, "supervisor_pid": os.getpid()})
                self.paths.state.unlink()

        def reason(text, number, folder, *, card):
            asked.append((text, number, folder, card))
            return "runtime", "msvcp140.dll"

        self.each_second = each_second
        with mock.patch.object(engine_doctor, "reason", reason), self.assertRaises(EngineDidNotStart) as told:
            self.manager.start()
        return told.exception, asked, passed[0]

    def test_one_that_ends_is_told_at_once_with_the_doctors_reason(self):
        error, asked, passed = self.fails(log="DLL load failed\n", code=1, seconds=12)
        self.assertEqual((error.reason, error.detail), ("runtime", "msvcp140.dll"))
        self.assertEqual(asked, [("DLL load failed\n", 1, self.engine, True)])  # only what it wrote since this start
        self.assertLess(passed, 16)
        self.assertIn("did not start at", str(error))  # the other windows know it by these words
        self.assertIn("DLL load failed", str(error))

    def test_one_that_says_nothing_any_more_is_given_up_and_ended(self):
        error, asked, passed = self.fails(log="Starting server\n")
        self.assertEqual(error.reason, "runtime")
        self.assertIsNone(asked[0][1])
        self.assertLess(passed, 40)  # startup_timeout without a word
        self.assertTrue(read_json(self.paths.state)["stop"])  # so that the next try gets a new one

    def test_the_doctor_knows_that_it_runs_without_the_card(self):
        comfy_setup.set_engine(self.place, cpu=True, why="driver")
        _error, asked, _passed = self.fails(log="x\n", code=1, seconds=5)
        self.assertFalse(asked[0][3])

    def test_a_helper_program_that_never_came(self):
        self.usual(PORT)
        (self.paths.base / server.SUPERVISOR_STDERR_FILENAME).write_text("Traceback\nImportError: x\n", encoding="utf-8")
        with self.assertRaises(EngineDidNotStart) as told:
            self.manager.start()
        self.assertEqual(told.exception.reason, "unknown")
        self.assertIn("ImportError: x", told.exception.detail)

    def test_one_that_windows_does_not_let_start(self):
        self.usual(PORT)
        error = OSError(22, "An Application Control policy has blocked this file")
        error.winerror = 4551
        with mock.patch.object(ServerManager, "_spawn_detached", side_effect=error), \
                self.assertRaises(EngineDidNotStart) as told:
            self.manager.start()
        self.assertEqual(told.exception.reason, "sac")

    def test_nor_the_engine_itself(self):
        # Its own process says so at once: nobody waits for one that cannot come.
        self.usual(PORT)

        def each_second():
            write_json(self.paths.base / supervisor.EXIT_FILE,
                       {"code": None, "refused": "sac", "reason": "WinError 4551", "supervisor_pid": 77, "log_from": 0})

        self.each_second = each_second
        with self.assertRaises(EngineDidNotStart) as told:
            self.manager.start()
        self.assertEqual((told.exception.reason, told.exception.detail, len(self.spawned)), ("sac", "WinError 4551", 1))
        self.assertLess(self.ahead, 5)

    def test_the_doctor_reads_only_this_start_whoever_began_it(self):
        self.usual(PORT)
        old = "last week: CUDA out of memory\n" * 50
        self.paths.server_log.write_text(old + "DLL load failed\n", encoding="utf-8", newline="\n")
        self.state(PORT, log_from=len(old))  # another process of this profile has just started it

        def each_second():
            write_json(self.paths.base / supervisor.EXIT_FILE, {"code": 1, "supervisor_pid": os.getpid(), "log_from": len(old)})
            self.paths.state.unlink(missing_ok=True)

        self.each_second = each_second
        with mock.patch.object(engine_doctor, "reason", return_value=("runtime", "x.dll")) as doctor, \
                self.assertRaises(EngineDidNotStart):
            self.manager.start()
        self.assertEqual(doctor.call_args.args[0], "DLL load failed\n")

    def test_a_request_from_before_that_ended_it_is_no_trouble(self):
        self.usual(PORT)

        def each_second():
            if len(self.spawned) == 1 and not self.paths.state.exists():
                self.state(PORT)
            elif len(self.spawned) == 1:
                write_json(self.paths.base / supervisor.EXIT_FILE,
                           {"code": None, "reason": "stop requested", "supervisor_pid": os.getpid()})
                self.paths.state.unlink(missing_ok=True)
            elif not self.paths.state.exists():
                self.state(self.answers([self.main]))

        self.each_second = each_second
        self.manager.start()
        self.assertEqual([self.port_of(cmd) for cmd in self.spawned], [PORT, PORT])

    def test_one_that_is_starting_already_is_waited_for(self):
        port = self.answers([self.main])
        self.state(port)
        self.usual(PORT)
        self.assertEqual(self.manager.start(), f"http://127.0.0.1:{port}")
        self.assertEqual(self.spawned, [])

    def test_cancel_ends_the_wait_not_the_engine(self):
        self.usual(PORT)
        self.state(PORT)
        with self.assertRaises(GenerationCancelled):
            self.manager.start(cancel=lambda: self.ahead > 3)
        self.assertNotIn("stop", read_json(self.paths.state))

    def test_an_engine_that_is_still_being_put_in_place(self):
        comfy_setup.set_engine(self.place, step="unpacking")
        app = self.app()
        self.usual(self.answers([str(self.root / "her ComfyUI" / "main.py")]))  # hers is not used in its place
        app.settings.url = self.settings.url
        self.assertFalse(self.manager.is_healthy())
        self.assertFalse(app.comfy_ready())
        self.assertIsNone(app.server_model_files())
        for ask in (self.manager.start, app.require_backend_install):
            with self.assertRaises(BackendUnavailable) as told:
                ask()
            self.assertIn("is still being put in place", str(told.exception))
            self.assertNotIn("Install ComfyUI", str(told.exception))
        self.assertEqual(self.spawned, [])


class HerOwnComfyUI(OwnEngineCase):
    """Nothing of all this for a ComfyUI of the person's own."""

    def setUp(self):
        super().setUp()
        self.engine = self.make(self.root / "her ComfyUI")
        self.settings.comfy_dir = str(self.engine)

    def test_no_other_port(self):
        self.usual(self.answers(None))
        with self.assertRaises(BackendUnavailable) as told:
            self.manager.start()
        self.assertIn("is used by another program", str(told.exception))
        self.assertEqual(self.spawned, [])

    def test_her_add_ons_come_with_or_without_a_python_package(self):
        app = self.app()
        app.queue_node_install("lama-big")
        app.queue_node_install("lama-big", opencv=False)
        self.assertEqual([t["opencv"] for t in app.server.pending_tasks()], [True, False])

    def test_the_same_words_and_the_same_patience(self):
        self.usual(PORT)
        self.state(PORT)
        with mock.patch.object(engine_doctor, "reason", side_effect=AssertionError("not our engine")), \
                self.assertRaises(BackendUnavailable) as told:
            self.manager.start(progress=lambda _share, words: self.said.append(words))
        self.assertNotIsInstance(told.exception, EngineDidNotStart)
        self.assertEqual({w.split("...")[0] for w in self.said}, {"Starting the AI backend"})
        self.assertLess(self.ahead, 35)
        self.assertNotIn("stop", read_json(self.paths.state))


class TheTasks(OwnEngineCase):
    def test_five_tasks_at_once_start_one_worker(self):
        for n in range(5):
            self.manager.queue_task({"type": "download", "model_id": str(n)})
        self.assertEqual(len(self.spawned), 1)
        self.assertEqual(self.spawned[0][self.spawned[0].index("--mode") + 1], "tasks")
        self.ahead += 5  # that one never began
        self.manager.ensure_task_worker()
        self.assertEqual(len(self.spawned), 2)

    def test_tasks_of_one_moment_keep_their_order_and_none_is_lost(self):
        clock = iter([1000.0, 1000.0001, 1000.0002, 990.0])  # and somebody sets it back
        with mock.patch.object(server, "time", SimpleNamespace(time=lambda: next(clock, 990.0), monotonic=server.time.monotonic)):
            for n in range(5):
                self.manager.queue_task({"type": "download", "model_id": str(n)})
        self.assertEqual([t["model_id"] for t in self.manager.pending_tasks()], ["0", "1", "2", "3", "4"])

    def test_one_that_was_killed_at_once_is_replaced_at_once(self):
        self.manager.ensure_task_worker()
        self.manager.ensure_task_worker()
        self.assertEqual(len(self.spawned), 1)
        write_json(self.paths.base / setup_state.STATUS_FILE, {"runs": 1})  # it has begun, and nobody holds the lock
        self.manager.ensure_task_worker()
        self.assertEqual(len(self.spawned), 2)

    def test_nobody_is_started_while_one_works_or_the_files_are_replaced(self):
        lock = hold(self.paths.base / setup_state.WORKER_LOCK)
        self.assertTrue(self.manager.task_worker_alive())
        self.manager.ensure_task_worker()
        lock.close()
        self.assertFalse(self.manager.task_worker_alive())
        self.assertTrue(self.manager.send_worker_home(wait=1))
        self.manager.ensure_task_worker()
        self.assertEqual(self.spawned, [])
        self.manager.let_worker_back()
        self.manager.ensure_task_worker()
        self.assertEqual(len(self.spawned), 1)

    def test_what_an_earlier_session_left_goes_on_when_somebody_looks(self):
        app = self.app()
        app.server.tasks_dir.mkdir()
        write_json(app.server.tasks_dir / "1-hers.running.json", {"id": "1-hers", "type": "download", "model_id": "x"})
        self.assertIsNone(app.task_status().get("current"))
        self.assertEqual(len(self.spawned), 1)
        app.task_status()
        self.assertEqual(len(self.spawned), 1)
        with mock.patch.object(ServerManager, "resume_tasks", side_effect=OSError("x")):
            app.task_status()  # the status is shown either way

    def test_but_not_what_belongs_to_a_setup_nor_for_an_engine_elsewhere(self):
        write_json(self.manager.tasks_dir / "1-plan.json", {"id": "1", "type": "download", "model_id": "x", "plan": True})
        self.manager.resume_tasks()
        write_json(self.manager.tasks_dir / "2-hers.json", {"id": "2", "type": "download", "model_id": "x"})
        self.settings.remote_fibo = True
        self.manager.resume_tasks()
        self.assertEqual(self.spawned, [])

    def test_stop_also_takes_what_a_dead_worker_was_at(self):
        write_json(self.manager.tasks_dir / "1-hers.running.json", {"id": "1", "type": "download", "model_id": "x"})
        write_json(self.manager.tasks_dir / "2-hers.json", {"id": "2", "type": "download", "model_id": "y"})
        lock = hold(self.paths.base / setup_state.WORKER_LOCK)
        self.manager.request_cancel()
        self.assertEqual(sorted(p.name for p in self.manager.tasks_dir.iterdir()), ["1-hers.running.json", "cancel"])
        lock.close()
        self.manager.request_cancel()
        self.assertEqual([p.name for p in self.manager.tasks_dir.iterdir()], ["cancel"])

    def test_a_worker_is_a_program_of_its_own_without_a_window(self):
        with mock.patch.object(supervisor.subprocess, "Popen") as popen:
            self.manager._popen_detached([sys.executable, "x.py"], subprocess.DEVNULL)
        given = popen.call_args.kwargs
        if os.name == "nt":
            self.assertTrue(given["creationflags"] & subprocess.CREATE_NO_WINDOW)
            self.assertTrue(given["creationflags"] & subprocess.CREATE_BREAKAWAY_FROM_JOB)
        else:
            self.assertTrue(given["start_new_session"])
        self.assertNotIn("PYTHONPATH", given["env"])
        self.assertEqual(given["cwd"], os.path.expanduser("~"))  # not the program's folder: an update has to move it


class RoomForTheRest(OwnEngineCase):
    def test_what_is_loaded_already_is_not_needed_again(self):
        app = self.app()
        file = catalog.by_id(app.catalog, "lama-big").files[0]
        free = 512 * 1024 * 1024 + 5000  # the reserve and a little
        with mock.patch("roodini.app.shutil.disk_usage", return_value=SimpleNamespace(free=free)):
            with self.assertRaisesRegex(ModelMissing, "There is not enough room for LaMa: "):
                app.queue_download("lama-big")
            part = downloads.part_path(app.models_root / file.dest)
            part.parent.mkdir(parents=True, exist_ok=True)
            with mock.patch.object(setup_state, "size_of", lambda p: file.size - 1000 if p == part else 0):
                app.queue_download("lama-big")
        self.assertEqual(len(app.server.pending_tasks()), 1)


if __name__ == "__main__":
    unittest.main()
