# SPDX-License-Identifier: Apache-2.0
"""Round 2, #14: tell the truth about the computer. Stand-ins only: no ComfyUI, no ssh, no network.

Part 1: one link per computer (engine_link), fed by every request (comfy_api's watcher hooks) and every connection
attempt (comfy_connection); the toolbars, cards and jobs tell its state; the method stays while the computer does not answer.
Part 2: Cancel never waits on the computer and stops only its own prompt. Part 3: start-up never waits on it.
The remote computer is a neutral "studio" on addresses nothing listens on; probes are never made for real.
"""

import io
import json
import socket
import sys
import tempfile
import threading
import time
import unittest
from dataclasses import asdict
from http.client import RemoteDisconnected
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini")]
from roodini_photocraft import comfy_connection  # noqa: E402
from roodini_photocraft import service as service_module  # noqa: E402
from roodini_photocraft.references import ReferenceImages  # noqa: E402
from roodini_photocraft.service import TEXTURE_REMOVAL, JobState, Service  # noqa: E402

from roodini import comfy_api  # noqa: E402
from roodini.backend import BackendUnavailable, HealthStatus  # noqa: E402
from roodini.backends.comfy import ComfyBackend  # noqa: E402
from roodini.comfy_api import ComfyApiError, ComfyClient  # noqa: E402
from roodini.config import Paths, Settings  # noqa: E402
from roodini.remote_models import RemoteModels  # noqa: E402
from roodini.sources import Source, new_source  # noqa: E402

try:
    from roodini_photocraft import engine_link
except ImportError:  # the code before round 2: each test then fails on its own, for its own reason
    engine_link = None
CONNECTING, NOT_ANSWERING, READY = "connecting", "not answering", "ready"
Busy = getattr(service_module, "Busy", RuntimeError)

URL = "http://127.0.0.1:18501"  # nothing listens here; nothing is ever sent there either
TUNNEL = Source("studio", "Studio", "http://127.0.0.1:18502", "studio", 8188)
DIRECT = Source("studio", "Studio", "http://127.0.0.1:18503")


def remote_app(url=URL, label="Studio", alias=None):
    """A remote app as the service sees it: its computer is ``url``, called ``label``."""
    app = Mock()
    app.settings = SimpleNamespace(remote_fibo=True, url=url, fibo_source="studio", hidden_models=[], model_modes={})
    app.source = SimpleNamespace(ssh_alias=alias, label=label)
    app.source_label.return_value = label
    return app


def fail_attempt(link):
    """A check that got no answer at all: the computer is not answering. It starts after the last answer, also where
    time.monotonic() ticks every 15.6 ms (Windows before Python 3.13): a check begun in the same tick as an answer
    counts as answered."""
    deadline = time.monotonic() + 0.2
    while time.monotonic() <= link.answered and time.monotonic() < deadline:
        time.sleep(0.002)
    link.end_attempt(link.begin_attempt(), False)


def refuse(link, times=1):
    for _ in range(times):
        link.seen(False, "refused", time.monotonic())


class Clean(unittest.TestCase):
    def setUp(self):
        for module in (engine_link, comfy_connection):
            if hasattr(module, "_reset"):
                module._reset()
                self.addCleanup(module._reset)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)


class Recorder:
    def __init__(self, gives_up=False):
        self.calls, self.gives_up = [], gives_up

    def seen(self, ok, kind, started):
        self.calls.append((ok, kind))

    def given_up(self):
        return self.gives_up


def answer(data=b"{}"):
    response = Mock()
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    response.read.return_value = data
    return response


# Part 1 · comfy_api's watcher hooks ------------------------------------------------------------------------------


class WatcherHookTests(Clean):
    def test_requests_report_answers_and_failures_by_kind(self):
        client = ComfyClient("http://studio:8188")
        recorder = Recorder()
        comfy_api.watch(client.base_url, recorder)
        self.addCleanup(comfy_api.watch, client.base_url, None)
        answered = HTTPError("http://studio:8188/x", 500, "boom", {}, io.BytesIO(b'{"error": "boom"}'))
        for outcome, kind in ((URLError(ConnectionRefusedError(10061, "refused")), "refused"),
                              (RemoteDisconnected("Remote end closed connection without response"), "closed"),
                              (TimeoutError("timed out"), "timeout"),
                              (URLError(socket.gaierror(11001, "getaddrinfo failed")), "unreachable")):
            with self.subTest(kind=kind), patch.object(comfy_api, "urlopen", side_effect=outcome):
                with self.assertRaises(ComfyApiError):
                    client.system_stats()
                self.assertEqual(recorder.calls[-1], (False, kind))
                self.assertEqual(client.last_failure, kind)
        with patch.object(comfy_api, "urlopen", side_effect=answered), self.assertRaises(ComfyApiError):
            client.system_stats()
        self.assertEqual(recorder.calls[-1], (True, ""))  # the server answered, with an error of its own
        with patch.object(comfy_api, "urlopen", return_value=answer()):
            client.system_stats()
        self.assertEqual(recorder.calls[-1], (True, ""))

    def test_no_watcher_changes_nothing(self):
        client = ComfyClient("http://studio:8188")
        with patch.object(comfy_api, "urlopen", side_effect=URLError(ConnectionRefusedError(10061, "refused"))):
            with self.assertRaisesRegex(ComfyApiError, "GET /system_stats failed"):
                client.system_stats()
            self.assertIsNone(client._history_patiently("job", {}))  # a server not reached is "no entry yet"

    def test_a_failing_watcher_never_changes_a_request(self):
        client = ComfyClient("http://studio:8188")
        broken = Mock()
        broken.seen.side_effect = RuntimeError("watcher bug")
        broken.given_up.side_effect = RuntimeError("watcher bug")
        comfy_api.watch(client.base_url, broken)
        self.addCleanup(comfy_api.watch, client.base_url, None)
        with patch.object(comfy_api, "urlopen", return_value=answer(b'{"system": {}}')):
            self.assertEqual(client.system_stats(), {"system": {}})
        with patch.object(comfy_api, "urlopen", side_effect=URLError(ConnectionRefusedError(10061, "refused"))):
            self.assertIsNone(client._history_patiently("job", {}))

    def test_history_wait_ends_early_only_when_the_watcher_gives_up(self):
        client = ComfyClient("http://studio:8188")
        refused = URLError(ConnectionRefusedError(10061, "refused"))
        comfy_api.watch(client.base_url, Recorder(gives_up=False))
        self.addCleanup(comfy_api.watch, client.base_url, None)
        with patch.object(comfy_api, "urlopen", side_effect=refused):
            self.assertIsNone(client._history_patiently("job", {}))  # a time-out or a blip: keep waiting
        comfy_api.watch(client.base_url, Recorder(gives_up=True))
        with patch.object(comfy_api, "urlopen", side_effect=refused), self.assertRaises(ComfyApiError):
            client._history_patiently("job", {})  # ComfyUI clearly stopped: the job ends now, not after 90 s

    def test_history_poll_uses_five_second_limit(self):
        client = ComfyClient("http://studio:8188")
        with patch.object(client, "_json", return_value={}) as request:
            client._history_patiently("job", {})
        self.assertEqual(request.call_args.kwargs.get("timeout"), comfy_api.POLL_TIMEOUT_S)
        self.assertEqual(comfy_api.POLL_TIMEOUT_S, 5.0)

    def test_failure_kinds_come_from_the_exception_class(self):
        kinds = {
            "refused": ComfyApiError("x"), "closed": ConnectionResetError(10054, "reset"),
            "timeout": TimeoutError("timed out"), "other": ValueError("odd"),
        }
        kinds["refused"].__cause__ = URLError(ConnectionRefusedError(111, "refused"))
        for kind, error in kinds.items():
            with self.subTest(kind=kind):
                self.assertEqual(comfy_api.failure_kind(error), kind)


# Part 1 · the links ----------------------------------------------------------------------------------------------


class Clock:
    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now


class LinkTests(Clean):
    def setUp(self):
        super().setUp()
        self.clock = Clock()
        clock = patch.object(engine_link, "time", self.clock)
        clock.start()
        self.addCleanup(clock.stop)

    def link(self, tunnelled=False):
        return engine_link.link_for(URL, "Studio", tunnelled=tunnelled)

    def fail(self, link, kind, after=1.0):
        started = self.clock.now
        self.clock.now += after
        link.seen(False, kind, started)

    def test_new_link_connects_until_first_answer(self):
        link = self.link()
        self.assertEqual(link.state(), CONNECTING)
        link.seen(True, "", self.clock.now)
        self.assertEqual(link.state(), READY)
        self.fail(link, "timeout")
        self.assertEqual(link.state(), READY)  # one blip never flips the light

    def test_two_refusals_three_seconds_apart_mean_not_answering(self):
        link = self.link()
        link.seen(True, "", self.clock.now)
        self.fail(link, "refused", 0.1)
        self.fail(link, "refused", 1.0)
        self.assertEqual(link.state(), READY)
        self.fail(link, "refused", 2.5)
        self.assertEqual(link.state(), NOT_ANSWERING)
        self.assertTrue(link.dead())  # a clear stop ends a waiting job early
        self.assertEqual(link.sentence(), "ComfyUI is not running on Studio. Start it there, and Roodini connects "
                                          "by itself.")

    def test_timeouts_need_ten_seconds_and_never_end_a_job(self):
        link = self.link()
        link.seen(True, "", self.clock.now)
        self.fail(link, "timeout", 5)
        self.assertEqual(link.state(), READY)
        self.fail(link, "timeout", 5.5)
        self.assertEqual(link.state(), NOT_ANSWERING)
        self.assertFalse(link.dead())  # the job keeps waiting: a result may still come
        self.assertEqual(link.sentence(), "Studio does not answer. It may be busy, asleep or off the network. "
                                          "Roodini keeps trying.")
        self.assertGreaterEqual(link.quiet(), 10)

    def test_failure_started_before_an_answer_is_ignored(self):
        link = self.link()
        started = self.clock.now
        self.clock.now += 1
        link.seen(True, "", self.clock.now)
        self.clock.now += 20
        link.seen(False, "refused", started)  # a request older than the answer
        link.seen(False, "refused", started)
        self.assertEqual(link.state(), READY)
        self.assertFalse(link.failing())

    def test_attempt_in_progress_is_connecting_and_its_failure_is_final(self):
        link = self.link()
        link.seen(True, "", self.clock.now)
        self.clock.now += 1
        started = link.begin_attempt()
        self.assertEqual(link.state(), CONNECTING)
        self.clock.now += 1
        link.end_attempt(started, False)
        self.assertEqual(link.state(), NOT_ANSWERING)
        link.seen(True, "", self.clock.now + 1)  # it answered since
        self.assertEqual(link.state(), READY)
        started = link.begin_attempt()
        link.seen(True, "", started + 0.5)  # it answers but has no models: still answering
        link.end_attempt(started, False)
        self.assertEqual(link.state(), READY)

    def test_lost_tunnel_is_not_answering_but_not_dead(self):
        link = self.link(tunnelled=True)
        link.seen(True, "", self.clock.now)
        self.fail(link, "refused", 0.5)  # nothing listens on the tunnel's port: ssh is gone
        self.fail(link, "refused", 3.5)
        self.assertEqual(link.state(), NOT_ANSWERING)
        self.assertFalse(link.dead())
        self.assertEqual(link.cause(), "unreachable")
        self.assertIn("Roodini cannot reach Studio", link.sentence())
        closed = engine_link.link_for("http://127.0.0.1:18504", "Desk", tunnelled=True)
        closed.seen(True, "", self.clock.now)
        self.fail(closed, "closed", 0.5)  # the tunnel listens, ComfyUI behind it is off
        self.fail(closed, "closed", 3.5)
        self.assertTrue(closed.dead())
        self.assertEqual(closed.sentence(), "ComfyUI is not running on Desk. Start it there, and Roodini connects "
                                            "by itself.")

    def test_episode_counts_each_outage_once_with_a_minute_of_ready_between(self):
        link = self.link()
        link.seen(True, "", self.clock.now)
        self.assertEqual((link.state(), link.episode), (READY, 0))
        self.fail(link, "refused", 0.5)
        self.fail(link, "refused", 3.5)
        self.assertEqual((link.state(), link.episode), (NOT_ANSWERING, 1))
        link.seen(True, "", self.clock.now)
        self.assertEqual(link.state(), READY)
        self.clock.now += 20
        self.fail(link, "refused", 0.5)
        self.fail(link, "refused", 3.5)
        self.assertEqual((link.state(), link.episode), (NOT_ANSWERING, 1))  # back too briefly: the same outage
        link.seen(True, "", self.clock.now)
        self.assertEqual(link.state(), READY)
        self.clock.now += 61
        self.assertEqual(link.state(), READY)
        self.fail(link, "refused", 0.5)
        self.fail(link, "refused", 3.5)
        self.assertEqual((link.state(), link.episode), (NOT_ANSWERING, 2))

    def test_sentences_name_the_computer_and_cause(self):
        comfy_connection._OUTCOMES[URL] = {"started": self.clock.now, "ended": self.clock.now + 1, "ok": False, "cause": ""}
        link = self.link()
        for cause, words in (("port-taken", "Another program is using the connection Roodini needs for Studio."),
                             ("unreachable", "(a VPN can block it). Roodini keeps trying."),
                             ("slow", "Studio does not answer."),
                             ("comfyui-off", "Start it there, and Roodini connects by itself.")):
            with self.subTest(cause=cause):
                comfy_connection._OUTCOMES[URL]["cause"] = cause
                self.assertEqual(link.state(), NOT_ANSWERING)
                self.assertIn(words, link.sentence())
        tunnel = engine_link.link_for(TUNNEL.url, "Studio", tunnelled=True)
        comfy_connection._OUTCOMES[TUNNEL.url] = {"started": self.clock.now, "ended": self.clock.now, "ok": False,
                                        "cause": "comfyui-off"}
        # Its tunnel is gone: that is opened again by itself (bar.Refresher._reopen).
        self.assertEqual(tunnel.sentence(), "ComfyUI is not running on Studio. Start it there, and Roodini connects by "
                                            "itself.")

    def test_one_link_per_address_registers_its_watcher(self):
        link = engine_link.link_for(URL + "/", "Studio")
        self.assertIs(engine_link.link_for(URL), link)
        self.assertIs(comfy_api._WATCHERS[URL], link)
        self.assertIs(engine_link.for_app(remote_app()), link)
        self.assertEqual(engine_link.mark(URL), "")
        link.seen(True, "", self.clock.now)
        self.assertEqual(engine_link.mark(URL), " · on")
        self.assertEqual(engine_link.mark("http://127.0.0.1:18599"), "")  # never makes a link for a menu

    def test_tool_state_for_own_engine(self):
        service = SimpleNamespace(engine="", app_for=lambda mode: SimpleNamespace(settings=Settings(remote_fibo=False)))
        self.assertEqual(engine_link.tool_state(service, "edit", {"comfy_ok": False}).words, "not installed")
        service.engine = "starting"
        starting = engine_link.tool_state(service, "edit", {"comfy_ok": True})
        self.assertEqual((starting.words, starting.live), ("AI is starting", True))
        service.engine = "ComfyUI did not start"
        self.assertEqual(engine_link.tool_state(service, "edit", {}).words, "not answering")
        service.engine = "ready"
        ready = engine_link.tool_state(service, "remove", {})
        self.assertEqual((ready.state, ready.name, ready.live, ready.remote), (READY, "This computer", True, False))

    def test_tool_state_follows_the_facts_until_the_computer_is_heard(self):
        app = remote_app()
        service = SimpleNamespace(app_for=lambda mode: app, engine="")
        fresh = {"comfy_ok": True, "models": {"remove": []}, "rows": []}
        self.assertEqual(engine_link.tool_state(service, "remove", fresh).state, READY)
        cached = engine_link.tool_state(service, "remove", {**fresh, "cached": True})  # last run's list
        self.assertEqual((cached.state, cached.live), (CONNECTING, False))
        fail_attempt(engine_link.link_for(URL))
        down = engine_link.tool_state(service, "remove", fresh)
        self.assertEqual((down.state, down.words, down.live), (NOT_ANSWERING, "not answering", False))
        cloud = engine_link.tool_state(service, "remove", fresh, cloud="OpenAI")
        self.assertEqual((cloud.words, cloud.name, cloud.live), ("cloud service", "OpenAI", True))


# Part 1 · comfy_connection's attempts -------------------------------------------------------------------------------


class TunnelTests(Clean):
    """comfy_connection probes with server_discovery.probe (``comfy_version``) and, where nothing answered, tells why
    from one more request (``_failure``, comfy_api.failure_kind). Both are stood in for here."""

    def connect(self, source, failure="", popen=None, occupied=1, answers=False):
        with patch.object(comfy_connection, "get_source", return_value=source), \
                patch.object(comfy_connection, "comfy_version", return_value="0.44.0" if answers else None), \
                patch.object(comfy_connection, "_failure", return_value=failure), \
                patch.object(comfy_connection.socket, "socket") as sock, \
                patch.object(comfy_connection.subprocess, "Popen", return_value=popen) as launch, \
                patch.object(comfy_connection.atexit, "register"), patch.object(comfy_connection, "TUNNEL_WAIT", 0.3):
            sock.return_value.__enter__.return_value.connect_ex.return_value = occupied
            try:
                comfy_connection.ensure_connection(source.url, self.folder, source_id=source.id)
            except RuntimeError as err:
                return launch, err
            return launch, None

    def test_attempting_marks_the_address_while_waiting_for_the_lock(self):
        lock = comfy_connection._connection_locks[DIRECT.url] = threading.Lock()
        lock.acquire()
        try:
            worker = threading.Thread(target=self.connect, args=(DIRECT,), kwargs={"answers": True})
            worker.start()
            deadline = time.monotonic() + 2
            while not comfy_connection.attempting(DIRECT.url) and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertTrue(comfy_connection.attempting(DIRECT.url))  # queued behind another attempt: connecting
        finally:
            lock.release()
        worker.join(3)
        self.assertFalse(comfy_connection.attempting(DIRECT.url))
        self.assertTrue(comfy_connection.outcome(DIRECT.url)["ok"])

    def test_tunnel_kept_when_ssh_connects_but_comfyui_is_off(self):
        child = Mock()
        child.poll.return_value = None  # ssh connected and stays up
        _launch, err = self.connect(TUNNEL, "closed", child)
        self.assertIsNotNone(err)
        child.terminate.assert_not_called()
        self.assertTrue(comfy_connection.tunnel_alive(TUNNEL.url))
        self.assertEqual(comfy_connection.outcome(TUNNEL.url)["cause"], "comfyui-off")

    def test_unreachable_computer_leaves_no_tunnel(self):
        child = Mock()
        child.poll.return_value = 255  # ssh gave up
        _launch, err = self.connect(TUNNEL, "refused", child)
        self.assertIsNotNone(err)
        self.assertFalse(comfy_connection.tunnel_alive(TUNNEL.url))
        self.assertEqual(comfy_connection.outcome(TUNNEL.url)["cause"], "unreachable")

    def test_own_stale_tunnel_is_replaced_but_a_foreign_one_never(self):
        stale = Mock()
        stale.poll.return_value = None
        target = (TUNNEL.ssh_alias, TUNNEL.remote_port)
        comfy_connection._owned[18502] = (target, stale)  # our own tunnel, on the test source's local port
        fresh = Mock()
        fresh.poll.return_value = None
        # It took the connection, then never answered; the port is free once the stale tunnel is stopped.
        launch, err = self.connect(TUNNEL, "timeout", fresh, occupied=1)
        stale.terminate.assert_called_once()
        launch.assert_called_once()
        self.assertIs(comfy_connection._owned[18502][1], fresh)
        comfy_connection._reset()
        launch, err = self.connect(TUNNEL, "other", fresh, occupied=0)  # someone else's program holds the port
        launch.assert_not_called()
        self.assertEqual(comfy_connection.outcome(TUNNEL.url)["cause"], "port-taken")
        self.assertIn("already in use", str(err))

    def test_own_tunnel_to_a_comfyui_that_is_off_is_kept(self):
        ours = Mock()
        ours.poll.return_value = None
        comfy_connection._owned[18502] = ((TUNNEL.ssh_alias, TUNNEL.remote_port), ours)
        launch, err = self.connect(TUNNEL, "closed", Mock(), occupied=0)
        ours.terminate.assert_not_called()
        launch.assert_not_called()
        self.assertEqual(str(err), "ComfyUI is not running on Studio. Start it there, and Roodini connects by itself.")

    def test_direct_address_refusal_is_comfyui_off(self):
        launch, _err = self.connect(DIRECT, "refused")
        launch.assert_not_called()
        self.assertEqual(comfy_connection.outcome(DIRECT.url)["cause"], "comfyui-off")
        self.assertFalse(comfy_connection.outcome(DIRECT.url)["ok"])

    def test_failure_tells_the_kind_of_a_request_without_an_answer(self):
        client = Mock(last_failure="closed")
        client.is_alive.return_value = False
        with patch.object(comfy_connection, "ComfyClient", return_value=client):
            self.assertEqual(comfy_connection._failure(DIRECT.url), "closed")
        client.is_alive.return_value = True
        with patch.object(comfy_connection, "ComfyClient", return_value=client):
            self.assertEqual(comfy_connection._failure(DIRECT.url), "")

    def test_listeners_hear_each_attempt_end(self):
        heard = []
        comfy_connection.on_attempt_end(heard.append)
        self.connect(DIRECT, answers=True)
        self.assertEqual(heard, [DIRECT.url])


# Part 1 · the service -----------------------------------------------------------------------------------------------


def service_with(app):
    svc = Service.__new__(Service)
    svc.app = svc._job_app = app
    svc.app_for = lambda mode: app
    svc.state = JobState()
    svc._operation_lock = threading.Lock()
    svc._thread = None
    svc._switching = False
    svc._warm = None
    svc.layers, svc.image = [], None
    svc.engine = ""
    svc.references, svc.generate_references = ReferenceImages(), ReferenceImages()
    return svc


class ServiceTests(Clean):
    def test_engine_loss_message_and_flag(self):
        app = remote_app()
        svc = service_with(app)
        svc.bridge = Mock()
        svc.bridge.active_image.side_effect = BackendUnavailable("upload failed: POST /upload/image failed: refused")
        svc.state.state = "running"
        link = engine_link.for_app(app)
        refuse(link)
        fail_attempt(link)
        svc._job("fill", {"prompt": "blue"})
        st = svc.state.snapshot()
        self.assertEqual((st["state"], st["message"]), ("error", "Studio stopped answering. Nothing was changed."))
        self.assertTrue(st["engineLost"])

    def test_a_computer_that_answers_keeps_the_jobs_own_error(self):
        app = remote_app()
        svc = service_with(app)
        svc.bridge = Mock()
        svc.bridge.active_image.side_effect = BackendUnavailable("No supported editing models are available.")
        svc.state.state = "running"
        engine_link.for_app(app).seen(True, "", time.monotonic())
        svc._job("fill", {"prompt": "blue"})
        st = svc.state.snapshot()
        self.assertFalse(st["engineLost"])
        self.assertIn("No supported editing models", st["message"])

    def test_start_refuses_a_computer_that_is_not_answering_but_local_repair_still_runs(self):
        app = remote_app()
        svc = service_with(app)
        svc._job = Mock()
        link = engine_link.for_app(app)
        refuse(link)
        fail_attempt(link)
        with self.assertRaises(RuntimeError) as caught:
            svc.start("fill", {"remove": True, "removal": "flux3-remove", "variations": 1})
        self.assertEqual(str(caught.exception), "ComfyUI is not running on Studio. Start it there, and Roodini "
                                                "connects by itself.")
        self.assertIsNone(svc._thread)
        svc.start("fill", {"remove": True, "removal": TEXTURE_REMOVAL, "variations": 1})
        svc._thread.join(2)
        svc._job.assert_called_once()

    def test_select_source_waits_quietly_for_a_canvas_read(self):
        app = remote_app()
        app.select_source.side_effect = lambda key: DIRECT
        app.check_backend.return_value = HealthStatus(True, "ready")
        svc = service_with(app)
        reading = threading.Thread(target=lambda: (svc._operation_lock.acquire(), time.sleep(0.4),
                                                   svc._operation_lock.release()))
        reading.start()
        time.sleep(0.1)
        with self.assertRaisesRegex(Busy, "already running"):
            svc.select_source("studio")
        self.assertTrue(svc.select_source("studio", wait=3)["ok"])
        reading.join(2)

    def test_connecting_names_the_computer(self):
        app = remote_app()
        entered, finish = threading.Event(), threading.Event()

        def check():
            entered.set()
            finish.wait(3)
            return HealthStatus(False, "no answer")

        app.check_backend.side_effect = check
        svc = service_with(app)
        worker = threading.Thread(target=svc.check_backend, args=("edit",))
        worker.start()
        try:
            self.assertTrue(entered.wait(2))
            self.assertEqual(svc.connecting(), "Studio")
            self.assertEqual(engine_link.for_app(app).state(), CONNECTING)
        finally:
            finish.set()
            worker.join(3)
        self.assertEqual(svc.connecting(), "")
        self.assertEqual(engine_link.for_app(app).state(), NOT_ANSWERING)

    def test_automatic_remove_stops_when_its_computer_stops_answering(self):
        import test_auto_removal as auto

        svc = auto.service(self.folder, {auto.ROREM_ID: BackendUnavailable("upload failed"),
                                         auto.QWEN21_LIGHTNING_ID: auto.wall(), auto.LAMA_ID: auto.wall()})
        svc.app.settings.url = URL
        svc.app.source = SimpleNamespace(ssh_alias=None, label="Studio")
        svc.app.source_label.return_value = "Studio"
        link = engine_link.for_app(svc.app)
        fail_attempt(link)
        with patch.object(auto.removal_table, "SIZES", auto.TABLE):
            image = auto.PCImage(svc.bridge, "picture.png", 0)
            with self.assertRaises(BackendUnavailable):
                svc._remove(image, {"removal": auto.AUTO_REMOVAL}, 7, 1)
        self.assertEqual(svc.calls, [(auto.ROREM_ID, 1)])  # no further method, and no Local-only hand-back

    def test_automatic_edit_stops_when_its_computer_stops_answering(self):
        import test_auto_edit as auto

        svc = auto.service(self.folder, {auto.QWEN21_LIGHTNING_ID: BackendUnavailable("upload failed"),
                                         auto.TURBO_ID: "blue"})
        svc.app.settings.url = URL
        svc.app.source = SimpleNamespace(ssh_alias=None, label="Studio")
        svc.app.source_label.return_value = "Studio"
        fail_attempt(engine_link.for_app(svc.app))
        image = auto.PCImage(svc.bridge, "picture.png", 0)
        with self.assertRaises(BackendUnavailable):
            svc._edit_auto(image, svc.app, "Make the sofa mustard yellow.", "", None, 7, 1)
        self.assertEqual(svc.calls, [(auto.QWEN21_LIGHTNING_ID, 1)])


# Part 1 · the toolbars' facts ---------------------------------------------------------------------------------------


class StopLoop(Exception):
    pass


class RefresherTests(Clean):
    def refresher(self, app, inventories):
        from roodini_photocraft.bar import Refresher

        refresher = Refresher.__new__(Refresher)
        refresher.service = SimpleNamespace(app_for=lambda mode: app, app=app)
        refresher.mode, refresher.inventories, refresher.facts = "remove", inventories, {}
        refresher.cache, refresher.lock = None, threading.Lock()
        refresher.wake = Mock()
        refresher.wake.wait.side_effect = StopLoop
        refresher._tried, refresher._down = set(), {}
        return refresher

    def test_failed_look_keeps_the_last_good_models_and_never_saves_them(self):
        app = remote_app()
        good = {"comfy_ok": True, "models": {"remove": [("flux3", "FLUX 3 Image Klein")]}, "rows": [{"id": "flux3"}],
                "active": "", "source": "studio"}
        refresher = self.refresher(app, {("remove", "studio"): good})
        fail_attempt(engine_link.for_app(app))
        with patch.object(refresher, "_look_around", return_value=False), \
                patch.object(refresher, "_save_cache") as save, patch.object(refresher, "look") as look, \
                self.assertRaises(StopLoop):
            refresher._loop()
        look.assert_not_called()  # no long model scan on a computer that did not answer the quick look
        save.assert_not_called()
        kept = refresher.inventories["remove", "studio"]
        self.assertEqual((kept["models"], kept["stale"], kept["comfy_ok"]), (good["models"], True, False))
        self.assertIn("Studio", kept["error"])

    def test_probes_skip_tunnels_never_opened(self):
        from roodini_photocraft.bar import Refresher

        tunnel = engine_link.link_for(TUNNEL.url, "Studio", tunnelled=True)
        self.assertTrue(Refresher._may_probe(engine_link.link_for(URL, "Desk")))
        self.assertFalse(Refresher._may_probe(tunnel))
        comfy_connection._OUTCOMES[TUNNEL.url] = {"started": 0.0, "ended": 1.0, "ok": False, "cause": "comfyui-off"}
        self.assertTrue(Refresher._may_probe(tunnel))


# Part 2 · Cancel ------------------------------------------------------------------------------------------------------


class CancelTests(Clean):
    def running(self, app):
        svc = service_with(app)
        svc.state = JobState(state="running", kind="fill")
        svc._thread = Mock()
        svc._thread.is_alive.return_value = True
        return svc

    def test_cancel_returns_at_once_on_a_hanging_computer(self):
        release, called = threading.Event(), []

        class Hanging:
            def cancel(self, **options):
                called.append(options)
                release.wait(1.5)

        app = remote_app()
        app._active_backend = Hanging()
        svc = self.running(app)
        started = time.monotonic()
        svc.cancel()
        self.assertLess(time.monotonic() - started, 0.2)
        self.assertTrue(svc.state.cancel_requested)
        release.set()
        svc._stopping.join(2)
        self.assertEqual(called, [{"stop_running": True}])

    def test_cancel_never_touches_downloads(self):
        app = Mock()
        app.settings = Settings(remote_fibo=False)
        svc = self.running(app)
        with patch.object(ComfyClient, "interrupt", side_effect=AssertionError("a bare interrupt")):
            svc.cancel()
            svc._stopping.join(2)
        app.server.request_cancel.assert_not_called()
        app._active_backend.cancel.assert_called_once_with(stop_running=True)

    def test_cancel_during_engine_start_ends_the_wait(self):
        app = Mock()
        app.settings = Settings(remote_fibo=False)
        svc = service_with(app)
        svc.bridge = Mock()
        svc.state = JobState(state="running", kind="fill")
        svc._warm = threading.Thread(target=time.sleep, args=(3,), daemon=True)
        svc._warm.start()
        job = threading.Thread(target=svc._job, args=("fill", {"prompt": "blue"}), daemon=True)
        job.start()
        time.sleep(0.3)
        svc.cancel()
        job.join(1.5)
        self.assertFalse(job.is_alive())  # the wait ended; the engine itself goes on starting
        self.assertEqual(svc.state.state, "cancelled")
        self.assertTrue(svc._warm.is_alive())

    def test_prompt_interrupt_only_by_id_on_new_servers(self):
        for index, (version, supported) in enumerate((("0.44.0", True), ("0.18.1", True), ("v0.3.57-2-gabc", True),
                                                      ("0.3.56", False), ("", False), ("nightly", False))):
            with self.subTest(version=version):
                client = ComfyClient(f"http://studio-{index}:8188")
                comfy_api.note_version(client.base_url, version)
                self.assertEqual(comfy_api.prompt_interrupt_supported(client), supported)
        unknown = ComfyClient("http://studio-unknown:8188")
        self.assertFalse(comfy_api.prompt_interrupt_supported(unknown))
        with patch.object(unknown, "_json") as request:
            unknown.interrupt_prompt("our-job", timeout=3.0)
        request.assert_called_once_with("POST", "/interrupt", {"prompt_id": "our-job"}, timeout=3.0)

    def test_backend_stop_running_interrupts_only_its_prompt(self):
        client = Mock()
        client.base_url = "http://studio-known:8188"
        comfy_api.note_version(client.base_url, "0.44.0")
        backend = ComfyBackend(client=client)
        backend._prompt_id = "owned-job"
        backend.cancel(stop_running=True)
        client.cancel_prompt.assert_called_once_with("owned-job", timeout=comfy_api.CANCEL_TIMEOUT_S)
        client.interrupt_prompt.assert_called_once_with("owned-job", timeout=comfy_api.CANCEL_TIMEOUT_S)
        client.interrupt.assert_not_called()
        client.clear_queue.assert_not_called()
        older = Mock()
        older.base_url = "http://studio-older:8188"
        older._json.return_value = {"system": {"comfyui_version": "0.3.40"}}
        backend = ComfyBackend(client=older)
        backend._prompt_id = "owned-job"
        backend.cancel(stop_running=True)
        older.interrupt_prompt.assert_not_called()  # an older server would stop whatever runs

    def test_wait_cancel_stops_only_its_own_prompt_when_the_version_is_known(self):
        client = ComfyClient("http://studio-wait:8188")
        comfy_api.note_version(client.base_url, "0.44.0")
        with patch.object(comfy_api.WebSocket, "connect", side_effect=OSError), \
                patch.object(client, "_json") as request, self.assertRaisesRegex(ComfyApiError, "cancelled"):
            client.wait_for("our-job", 4, time.monotonic() + 10, cancel=lambda: True, shared_queue=True)
        self.assertEqual([c.args for c in request.call_args_list],
                         [("POST", "/queue", {"delete": ["our-job"]}),
                          ("POST", "/interrupt", {"prompt_id": "our-job"})])
        self.assertTrue(all(c.kwargs == {"timeout": comfy_api.CANCEL_TIMEOUT_S} for c in request.call_args_list))
        self.assertIn("our-job", comfy_api.cancelled_here(client.base_url))

    def test_queued_wait_names_cancelled_run_and_jobs_ahead(self):
        client = ComfyClient("http://studio-queue:8188")
        with patch.object(client, "_json"):
            client.cancel_prompt("old-run")
        with patch.object(client, "queue", return_value={"queue_running": [[5, "old-run", {}]],
                                                         "queue_pending": [[7, "ours", {}]]}):
            self.assertEqual(client._queued_text("ours"), "Waiting for your cancelled run to finish…")
        with patch.object(client, "queue", return_value={"queue_running": [[5, "theirs", {}]],
                                                         "queue_pending": [[8, "later", {}], [7, "ours", {}],
                                                                           [6, "earlier", {}]]}):
            self.assertEqual(client._queued_text("ours"), "2 jobs ahead of yours…")
        with patch.object(client, "queue", return_value={"queue_running": [[5, "theirs", {}]],
                                                         "queue_pending": [[7, "ours", {}]]}):
            self.assertEqual(client._queued_text("ours"), "1 job ahead of yours…")
        with patch.object(client, "queue", side_effect=ComfyApiError("GET /queue failed")):
            self.assertEqual(client._queued_text("ours"), "")

    def test_queue_line_only_with_a_watcher(self):
        completed = {"status": {"status_str": "success"}, "outputs": {}}
        for watched in (True, False):
            with self.subTest(watched=watched):
                client = ComfyClient(f"http://studio-line-{watched}:8188")
                if watched:
                    comfy_api.watch(client.base_url, Recorder())
                    self.addCleanup(comfy_api.watch, client.base_url, None)
                begun = time.monotonic()
                lines = []
                queue = {"queue_running": [[5, "theirs", {}]], "queue_pending": [[7, "ours", {}]]}
                with patch.object(comfy_api.WebSocket, "connect", side_effect=OSError), \
                        patch.object(client, "queue", return_value=queue) as read, \
                        patch.object(client, "_history_patiently",
                                     side_effect=lambda *_, begun=begun: completed if time.monotonic() - begun > 3.6
                                     else None):
                    client.wait_for("ours", 4, time.monotonic() + 30,
                                    progress=lambda f, text, lines=lines: lines.append(text), poll_interval=0.2)
                self.assertEqual("1 job ahead of yours…" in lines, watched)
                self.assertEqual(read.called, watched)  # GIMP, without a watcher, never reads /queue here


# Part 3 · start-up order --------------------------------------------------------------------------------------------


def entry(model_id="studio-model"):
    return SimpleNamespace(id=model_id, name="Studio model", capabilities=("fill",), runnable=True)


class StartupTests(Clean):
    def profile(self):
        server = new_source("Studio", "studio:8188", ())
        paths = Paths.for_profile(self.folder).ensure()
        paths.config.write_text(json.dumps({"remote_fibo": True, "fibo_source": server.id,
                                            "comfy_servers": [asdict(server)]}), encoding="utf-8")
        io_ = Mock()
        io_.profile_dir.return_value = self.folder
        return io_, server

    def test_app_start_never_contacts_a_remote_engine(self):
        from roodini.app import App

        io_, _server = self.profile()
        # The public RemoteModels asks whether the computer answers before it reads its models: here it does.
        with patch("roodini.remote_models.discover", return_value=[entry()]) as discover, \
                patch.object(ComfyClient, "is_alive", return_value=True), patch("roodini.app.get_logger"):
            app = App(io=io_, runner_cls=Mock())
            discover.assert_not_called()
            self.assertEqual(app.catalog, [])
            self.assertEqual(app.active_model_id(), "studio-model")  # the first reader looks
            discover.assert_called_once()

    def test_set_active_reads_the_models_first(self):
        from roodini.app import App

        io_, _server = self.profile()
        with patch("roodini.remote_models.discover", return_value=[entry()]), \
                patch.object(ComfyClient, "is_alive", return_value=True), patch("roodini.app.get_logger"):
            app = App(io=io_, runner_cls=Mock())
            self.assertEqual(app.set_active("studio-model").id, "studio-model")

    def test_non_forced_refresh_never_waits_behind_a_running_look(self):
        models = RemoteModels("http://studio:8188", client=Mock(), source_label="Studio")
        with patch("roodini.remote_models.discover", return_value=[entry("first")]):
            models.refresh()
        models.checked -= 20  # the cache ran out
        entered, gate = threading.Event(), threading.Event()

        def slow(*_args, **_kwargs):
            entered.set()
            gate.wait(2)
            return [entry("second")]

        with patch("roodini.remote_models.discover", side_effect=slow):
            look = threading.Thread(target=models.refresh, kwargs={"force": True})
            look.start()
            self.assertTrue(entered.wait(2))
            started = time.monotonic()
            self.assertEqual([e.id for e in models.refresh()], ["first"])
            self.assertLess(time.monotonic() - started, 0.2)
            gate.set()
            look.join(2)
        self.assertEqual([e.id for e in models.refresh()], ["second"])

    def test_routed_first_connection_runs_outside_the_source_lock(self):
        from roodini_photocraft.engine_routes import RoutedApp

        base = Mock()
        base.settings = Settings(remote_fibo=True)
        app = RoutedApp(base, TUNNEL, self.folder)
        entered, gate, free = threading.Event(), threading.Event(), []

        def connect(*_args, **_kwargs):
            entered.set()
            gate.wait(2)

        app.server.ensure_running = connect
        app.remote_models.refresh = Mock(return_value=[])
        worker = threading.Thread(target=app.refresh_remote_models)
        worker.start()
        def probe():
            got = app._source_lock.acquire(blocking=False)
            free.append(got)
            if got:
                app._source_lock.release()

        try:
            self.assertTrue(entered.wait(2))
            other = threading.Thread(target=probe)
            other.start()
            other.join(1)
            self.assertEqual(free, [True])  # nothing else waits 16 s behind the tunnel attempt
        finally:
            gate.set()
            worker.join(2)

    def main(self, running=None):
        from roodini_photocraft import __main__ as start

        _io, _server = self.profile()
        (self.folder / "control.token").write_text("token", encoding="utf-8")
        events, gate = [], threading.Event()

        def connect(url, profile, *, source_id=None):
            events.append(("connect", threading.current_thread().name))
            gate.wait(2)
            events.append(("connected", None))

        class Stop(Exception):
            pass

        class TTY(io.StringIO):
            def isatty(self):
                return True

        process = Mock()
        process.poll.return_value = None
        with patch.object(start, "default_profile", return_value=self.folder), \
                patch.object(start, "find_photocraft", return_value=["photocraft"]), \
                patch.object(start, "running_companion", return_value=running), \
                patch.object(start, "hand_over", return_value=0) as hand_over, \
                patch.object(start, "port_open", side_effect=[False] + [True] * 10), \
                patch.object(start, "plain_photocraft_running", return_value=False), \
                patch.object(start, "launch", side_effect=lambda *a, **k: events.append(("launch", None)) or process), \
                patch.object(start, "ControlClient"), patch.object(start, "PhotoCraftBridge", side_effect=Stop), \
                patch("roodini_photocraft.comfy_connection.ensure_connection", side_effect=connect), \
                patch("sys.stdout", new=TTY()):
            try:
                start.main([])
            except Stop:
                pass
            finally:
                gate.set()
        return events, hand_over

    def test_photocraft_launches_before_the_first_connection_finishes(self):
        events, _hand_over = self.main()
        deadline = time.monotonic() + 2
        while ("connected", None) not in events and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(events[0], ("launch", None))
        self.assertEqual(events[1], ("connect", "Roodini first connection"))

    def test_hand_over_still_happens_before_any_tunnel(self):
        events, hand_over = self.main(running={"pid": 1, "base": "http://127.0.0.1:1", "key": "k"})
        hand_over.assert_called_once()
        self.assertEqual(events, [])


# Toolbars and cards (withdrawn Tk) ----------------------------------------------------------------------------------


try:
    import tkinter as tk
except ImportError:  # pragma: no cover - the Tk tests below skip
    tk = None


@unittest.skipIf(tk is None, "Tk not installed")
class CanvasComputerTests(Clean):
    def setUp(self):
        super().setUp()
        import test_canvas_bar as canvas

        self.fixture = canvas.CanvasTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.bar, self.ws, self.service = self.fixture.bar, self.fixture.canvas, self.fixture.service
        self.service.app.settings.url = URL
        self.service.state.cancel_requested = False
        self.service.state.candidate_at = None
        self.service.state.stage, self.service.state.stage_word = (0, 1), "Result"
        self.service.state.local_removal = False
        self.service._cloud_active = False
        self.service._job_app = self.service.app
        self.facts = self.bar.refresher.get.return_value
        self.link = engine_link.for_app(self.service.app)
        self.notices = []
        notice = self.ws.notice
        self.ws.notice = lambda text: (self.notices.append(text), notice(text))[1]

    def down(self):
        refuse(self.link)
        fail_attempt(self.link)

    def up(self):
        self.link.seen(True, "", time.monotonic())

    def widgets(self, card, kind):
        return list(self.fixture._widgets(card.body, kind))

    def texts(self, card):
        return [w.cget("text") for w in self.widgets(card, tk.Label) + self.widgets(card, tk.Button)]

    def test_same_state_in_every_tool(self):
        self.down()
        for tool in ("generate", "select", "fill", "expand", "remove"):
            with self.subTest(tool=tool):
                self.ws.navigate(tool)
                self.ws.sync()
                state = self.ws.strips["engine"].state
                self.assertEqual((state.source, state.status), ("Studio", "not answering"))
        self.bar._model_picked("Local background repair")  # Local repair works without the computer
        self.ws.sync()
        state = self.ws.strips["engine"].state
        self.assertEqual(state.status, "not answering")
        self.assertEqual(state.engine_tip, "ComfyUI is not running on Studio. Start it there, and Roodini connects "
                                           "by itself. Click to reconnect or choose another computer.")

    def test_engine_strip_draws_name_and_words_inside_its_width(self):
        for when, words in ((self.down, "not answering"), (self.up, "ready")):
            when()
            self.ws.sync()
            strip = self.ws.strips["engine"]
            drawn = {strip.cv.itemcget(i, "text"): strip.cv.bbox(i) for i in strip.cv.find_all()
                     if strip.cv.type(i) == "text"}
            self.assertIn("Studio", drawn)
            self.assertIn(words, drawn)
            self.assertLessEqual(drawn[words][2], 153 - 23)  # whole, left of the chevron
        self.assertEqual(strip.width, 268)
        self.assertLessEqual(self.bar.fonts.tiny.measure("not answering"), 130 - 42)
        self.assertLessEqual(self.bar.fonts.tiny.measure("connecting…"), 130 - 42)

    def test_reconnect_card_opens_after_job_and_after_panel(self):
        st = self.service.state.snapshot.return_value
        st.update(state="running", fraction=0.3, elapsed=4, text="Removing", kind="fill", title="Object Removal")
        self.service.busy.return_value = True
        self.down()
        self.ws.sync()
        self.assertEqual(self.ws.main.name, "progress")
        self.assertIsNone(self.ws.side)
        st.update(state="error", engineLost=True, finished=time.time(),
                  message="Studio stopped answering. Nothing was changed.")
        self.service.busy.return_value = False
        self.ws.sync()
        self.assertEqual(self.ws.side_key, "reconnect")
        self.assertNotIn("Studio stopped answering. Nothing was changed.", self.notices)  # the card, not a toast
        self.assertIn("Remove stopped. Nothing was changed, and your selection is still there.",
                      self.texts(self.ws.side))
        self.assertIn("Studio is not answering", self.texts(self.ws.side))
        # It answers again for over a minute, then stops while a side card is open: the card waits for it to close.
        self.up()
        self.ws.sync()
        self.assertIsNone(self.ws.side)
        self.link._up_since -= 61
        self.ws.panel("settings")
        self.down()
        self.ws.sync()
        self.assertEqual(self.ws.side_key, "settings")
        self.ws.panel(None)
        self.ws.sync()
        self.assertEqual(self.ws.side_key, "reconnect")

    def test_closed_card_not_reopened_in_same_outage_and_select_visit_does_not_reopen(self):
        self.down()
        self.ws.sync()
        self.assertEqual(self.ws.side_key, "reconnect")
        self.ws.panel(None)
        self.ws.sync()
        self.assertIsNone(self.ws.side)
        self.ws.navigate("select")
        self.ws.navigate("remove")
        self.ws.sync()
        self.assertIsNone(self.ws.side)

    def test_card_stays_while_connecting_and_closes_when_ready_with_notice(self):
        self.down()
        self.ws.sync()
        self.assertEqual(self.ws.side_key, "reconnect")
        started = self.link.begin_attempt()
        self.ws.sync()
        self.assertEqual(self.ws.side_key, "reconnect")  # Try again runs: the card stays
        self.link.seen(True, "", time.monotonic())
        self.link.end_attempt(started, True)
        self.ws.sync()
        self.assertIsNone(self.ws.side)
        self.assertIn("Studio is answering again.", self.notices)

    def test_tool_switch_allowed_while_only_connecting(self):
        self.service.busy.return_value = True
        self.service.connecting.return_value = "Studio"
        self.assertTrue(self.ws.navigate("generate"))
        self.assertEqual(self.ws.mode, "generate")
        from roodini_photocraft import canvas_dropdown

        canvas_dropdown.show(self.ws, self.ws.strips["engine"].cv, "engine")
        self.assertEqual(self.notices[-1], "Connecting to Studio. One moment.")
        self.service.connecting.return_value = ""
        self.assertFalse(self.ws.navigate("fill"))  # a job: the tools wait, as always

    def test_progress_card_says_not_answering_with_stop_waiting(self):
        st = self.service.state.snapshot.return_value
        st.update(state="running", fraction=0.3, elapsed=4, text="Removing", kind="fill", title="Object Removal")
        self.service.busy.return_value = True
        self.down()
        self.ws.sync()
        card = self.ws.main
        self.assertEqual(card.name, "progress")
        self.assertIn("■   Stop waiting", self.texts(card))
        self.assertIn("Studio is not answering", self.texts(card))
        self.assertTrue(any(t.startswith("Waiting · 0:") and t.endswith("Your picture is unchanged.")
                            for t in self.texts(card)))
        self.up()
        card.refresh()
        self.assertIn("■   Cancel", self.texts(card))
        self.assertNotIn("Studio is not answering", self.texts(card))

    def test_removal_method_survives_an_empty_or_stale_list(self):
        flux = ("flux3-remove", "FLUX 3 Image Klein")
        self.facts["models"] = {"remove": [flux], "fill": []}
        self.ws.navigate("remove")
        self.bar._model_picked("FLUX 3 Image Klein")
        self.assertEqual(self.bar.model_choice.get(), "FLUX 3 Image Klein")
        self.down()
        self.facts.clear()
        self.facts.update(error="no answer", comfy_ok=False, remote=True, source="test")
        self.bar._fill_models()
        self.assertEqual(self.bar.model_choice.get(), "FLUX 3 Image Klein")  # not Local background repair
        self.assertTrue(self.bar.go.disabled)
        self.up()
        self.facts.clear()
        self.facts.update(comfy_ok=True, models={"remove": [flux], "fill": []}, rows=[], active="test", source="test")
        self.bar._fill_models()
        self.assertEqual(self.bar.model_choice.get(), "FLUX 3 Image Klein")
        self.assertFalse(self.bar.go.disabled)

    def test_automatic_waits_instead_of_running_local(self):
        self.ws.navigate("remove")
        self.bar._scene_picked("Automatic")
        self.down()
        self.bar._fill_models()
        self.assertEqual(self.bar._advice.get("status"), "offline")
        self.assertTrue(self.bar.go.disabled)
        from roodini_photocraft import canvas_bar

        display = canvas_bar.describe(self.bar, self.fixture.pc, self.ws.pixels, False)
        self.assertEqual(display.count, "Studio is not answering")
        self.assertIn("Patch without AI works without it", display.remove_reason)

    def test_edit_model_kept_while_connecting(self):
        self.facts["models"] = {"fill": [("qwen-edit", "Qwen Image 2.1")], "remove": []}
        self.facts["active_name"] = "Qwen Image 2.1"
        self.ws.navigate("fill")
        self.bar._model_picked("Qwen Image 2.1")
        self.assertEqual(self.bar.model_choice.get(), "Qwen Image 2.1")
        self.facts.clear()
        self.facts.update(cached=True, comfy_ok=True, models={}, rows=[], source="test")
        self.bar._fill_models()
        self.assertEqual(self.bar.model_choice.get(), "Qwen Image 2.1")

    def test_missing_method_on_live_computer_is_kept_and_explained(self):
        self.facts["models"] = {"remove": [("flux3-remove", "FLUX 3 Image Klein")], "fill": []}
        self.ws.navigate("remove")
        self.bar._model_picked("FLUX 3 Image Klein")
        self.facts["models"] = {"remove": [("lama", "LaMa")], "fill": []}  # another computer, live, without it
        self.bar._fill_models()
        self.assertEqual(self.bar.model_choice.get(), "FLUX 3 Image Klein")
        self.assertTrue(self.bar.go.disabled)
        from roodini_photocraft import canvas_bar

        display = canvas_bar.describe(self.bar, self.fixture.pc, self.ws.pixels, False)
        self.assertEqual(display.count, "Not on Studio · choose a method")
        self.assertEqual(display.remove_reason, "Studio has no FLUX 3 Image Klein. Pick another method, or switch "
                                                "back to a computer that has it.")

    def test_hidden_method_still_falls_back(self):
        self.facts["models"] = {"remove": [("flux3-remove", "FLUX 3 Image Klein")], "fill": []}
        self.ws.navigate("remove")
        self.bar._model_picked("FLUX 3 Image Klein")
        self.service.app.settings.hidden_models = ["flux3-remove"]
        self.bar._fill_models()
        self.assertNotEqual(self.bar.model_choice.get(), "FLUX 3 Image Klein")

    def test_edit_card_and_run_say_why_while_not_answering(self):
        self.down()
        self.ws.navigate("fill")
        self.ws.sync()
        sentence = "ComfyUI is not running on Studio. Start it there, and Roodini connects by itself."
        self.assertTrue(any(text.startswith("ComfyUI is not running on Studio") for text in self.texts(self.ws.main)))
        self.ws.submit()
        self.assertEqual(self.notices[-1], sentence)
        self.service.start.assert_not_called()


# Cards built alone (withdrawn Tk, a stand-in bar) -------------------------------------------------------------------


@unittest.skipIf(tk is None, "Tk not installed")
class EngineCardTests(Clean):
    def setUp(self):
        super().setUp()
        from roodini_photocraft import canvas_engine as ce
        from roodini_photocraft import ui

        self.ce, self.ui = ce, ui
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        self.root.withdraw()
        self.addCleanup(self.dispose)
        bar = self.bar = Mock()
        bar.fonts = ui.fonts(self.root)
        bar.call_soon.side_effect = lambda fn, *args: fn(*args)
        bar.tab.get.return_value = "fill"
        bar._model.return_value = "local"
        bar.refresher.get.return_value = {"rows": [], "models": {}, "comfy_ok": True}
        service = self.service = bar.service
        service.busy.return_value = False
        service.connecting.return_value = ""
        service.app = remote_app()
        service.app_for.return_value = service.app
        service.previous_source = None
        service.state.snapshot.return_value = {"state": "idle"}
        self.data = {"enabled": False, "routes": dict.fromkeys(ce.MODES, "shared"), "shared": "Studio",
                     "choices": [{"id": "shared", "name": "Shared · Studio", "modes": ce.MODES},
                                 {"id": "studio", "name": "Studio", "modes": ce.MODES},
                                 {"id": "laptop", "name": "Laptop", "modes": ce.MODES}]}
        service.routes.describe.return_value = self.data
        service.routes.sources = {"studio": SimpleNamespace(url=URL), "laptop": SimpleNamespace(url="http://laptop:8188")}
        self.ws = SimpleNamespace(mode="remove", width=1920, height=1080, notice=Mock(), panel=Mock(), bar=bar)
        self.card = SimpleNamespace(bar=bar, body=tk.Frame(self.root), ws=self.ws, close=Mock())
        self.card.body.pack()
        self.link = engine_link.for_app(service.app)

    def dispose(self):
        self.root.update_idletasks()
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(job)
        self.ui._cache.clear()
        self.ui.FONTS = None
        self.root.destroy()

    def widgets(self, parent=None):
        def walk(node):
            for child in node.winfo_children():
                yield child
                yield from walk(child)

        return list(walk(parent or self.card.body))

    def texts(self):
        return [w.cget("text") for w in self.widgets() if isinstance(w, (tk.Label, tk.Button))]

    def test_reconnect_text_matches_cause_and_job_line_only_after_a_job(self):
        refuse(self.link)
        fail_attempt(self.link)
        self.ce.reconnect(self.card)
        texts = self.texts()
        self.assertIn("Studio is not answering", texts)
        self.assertIn("ComfyUI is not running on Studio. Start it there, and Roodini connects by itself.", texts)
        self.assertFalse(any("stopped. Nothing was changed" in t for t in texts))
        for child in self.card.body.winfo_children():
            child.destroy()
        self.service.state.snapshot.return_value = {"state": "error", "engineLost": True, "finished": time.time()}
        self.ce.reconnect(self.card)
        self.assertIn("Remove stopped. Nothing was changed, and your selection is still there.", self.texts())

    def test_back_to_previous_computer(self):
        fail_attempt(self.link)
        self.service.previous_source = ("laptop", "Laptop")
        self.service.select_source.return_value = {"ok": True, "name": "Laptop", "detail": "ready"}
        with patch.object(self.ce.threading, "Thread") as thread:
            self.ce.reconnect(self.card)
            back = next(w for w in self.widgets() if isinstance(w, tk.Button) and w.cget("text") == "Back to Laptop")
            back.invoke()
            thread.call_args.kwargs["target"]()
        self.service.select_source.assert_called_once_with("laptop", wait=self.ce.CHECK_WAIT)
        self.card.close.assert_called_once()
        self.ws.notice.assert_called_once_with("Connected to Laptop.")

    def test_try_again_that_fails_says_still_not_answering(self):
        fail_attempt(self.link)
        self.service.check_backend.return_value = HealthStatus(False, "no answer at http://127.0.0.1:18501")
        with patch.object(self.ce.threading, "Thread") as thread:
            self.ce.reconnect(self.card)
            next(w for w in self.widgets() if isinstance(w, tk.Button) and w.cget("text") == "Try again").invoke()
            thread.call_args.kwargs["target"]()
        self.assertIn("Studio is still not answering.", self.texts())
        self.assertFalse(any("18501" in t for t in self.texts()))  # never the computer's own error with its address

    def test_busy_canvas_read_message(self):
        self.service.check_backend.side_effect = Busy("A computer change or connection check is already running.")
        menu = Mock()
        with patch.object(self.ce.tk, "StringVar", side_effect=lambda _, value: value), \
                patch.object(self.ce.threading, "Thread") as thread:
            self.ce.engine_menu(self.ws, menu, lambda action: action)
            commands = {c.kwargs["label"]: c.kwargs.get("command") for c in menu.add_command.call_args_list}
            commands["Check connection"]()
            thread.call_args.kwargs["target"]()
        self.ws.notice.assert_called_once_with(
            "Roodini is busy with the picture. Try again in a moment. Still using Studio.")

    def test_menu_marks_reconnect_item_and_failed_switch(self):
        self.link.seen(True, "", time.monotonic())
        laptop = engine_link.link_for("http://laptop:8188", "Laptop")
        fail_attempt(laptop)
        menu = Mock()
        with patch.object(self.ce.tk, "StringVar", side_effect=lambda _, value: value):
            self.ce.engine_menu(self.ws, menu, lambda action: action)
        labels = [c.kwargs["label"] for c in menu.add_radiobutton.call_args_list]
        self.assertEqual(labels, ["Studio · on", "Laptop · no answer"])
        self.assertNotIn("Reconnect…", [c.kwargs["label"] for c in menu.add_command.call_args_list])
        fail_attempt(self.link)
        menu = Mock()
        self.service.select_source.return_value = {"ok": False, "name": "Laptop", "detail": "no answer"}
        with patch.object(self.ce.tk, "StringVar", side_effect=lambda _, value: value), \
                patch.object(self.ce.threading, "Thread") as thread:
            self.ce.engine_menu(self.ws, menu, lambda action: action)
            commands = {c.kwargs["label"]: c.kwargs.get("command") for c in
                        menu.add_command.call_args_list + menu.add_radiobutton.call_args_list}
            self.assertIn("Reconnect…", commands)
            commands["Laptop · no answer"]()
            thread.call_args.kwargs["target"]()
        self.ws.notice.assert_called_with("Now set to Laptop, but it is not answering.")

    def test_engine_card_starts_with_the_sentence(self):
        refuse(self.link)
        fail_attempt(self.link)
        self.ce.engine(self.card)
        self.assertIn("ComfyUI is not running on Studio. Start it there, and Roodini connects by itself.",
                      self.texts())


@unittest.skipIf(tk is None, "Tk not installed")
class LayoutTests(unittest.TestCase):
    def test_wider_computer_bar_still_fits_at_1160_and_1920(self):
        from roodini_photocraft import canvas_layout
        from roodini_photocraft.canvas_bar import visible_sizes

        pc = {"document": {"name": "Lake.pcraft"}, "selection": [0, 0, 10, 10]}
        for width, height in ((1160, 675), (1920, 1080)):
            with self.subTest(width=width):
                bounds, sizes = (0, 0, width, height), visible_sizes(pc)
                self.assertEqual(sizes["engine"], (268, 48))
                self.assertTrue(canvas_layout.fits(bounds, sizes, canvas_layout.positions(bounds, sizes, {})))


class WordsTests(Clean):
    def test_status_tip_and_browser_state(self):
        from roodini_photocraft.tips import CONTROLS
        from roodini_photocraft.web import Api

        self.assertEqual(CONTROLS["status"], "The computer that runs this tool: ready, connecting or not answering. "
                                             "Click it for the other computers.")
        app = remote_app()
        app.comfy_ready.return_value = False
        fail_attempt(engine_link.for_app(app))
        svc = SimpleNamespace(app=app, app_for=lambda mode: app, state=JobState(), busy=lambda: False,
                              photocraft=lambda: {"connected": True}, setup_progress=lambda: None,
                              bridge=SimpleNamespace(profile=self.folder))
        state = Api(svc).state("remove")
        self.assertEqual({k: state["computer"][k] for k in ("state", "words", "name")},
                         {"state": "not answering", "words": "not answering", "name": "Studio"})


if __name__ == "__main__":
    unittest.main()
