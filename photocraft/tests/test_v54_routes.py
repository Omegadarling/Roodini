# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Computers that come and go, found in the last tests of 0.54.0: a tunnel that is gone is opened again, also
while a job waits; what a job had finished is kept; Try again asks the computer; one that is away holds up no other.

Stand-ins only: no ComfyUI, no ssh, no network. "Faraway" is a computer behind an SSH tunnel, "Studio" one that is
reached directly; nothing listens on either address."""

import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT.parent / "gimp-roodini")]

import test_auto_edit as auto_edit  # noqa: E402
import test_auto_removal as auto  # noqa: E402
import test_r2_computer as r2  # noqa: E402
from roodini_photocraft import __main__ as start  # noqa: E402
from roodini_photocraft import canvas_results, canvas_say, comfy_connection, engine_link, engine_routes  # noqa: E402
from roodini_photocraft import canvas_widgets as cw  # noqa: E402
from roodini_photocraft.bar import Refresher  # noqa: E402

from roodini import sources  # noqa: E402
from roodini.backend import BackendUnavailable  # noqa: E402
from roodini.config import Paths, Settings  # noqa: E402
from roodini.server import ServerManager  # noqa: E402
from roodini.sources import Source, server_address  # noqa: E402

READY, CONNECTING, NOT_ANSWERING = engine_link.READY, engine_link.CONNECTING, engine_link.NOT_ANSWERING
FAR = Source("faraway", "Faraway", "http://127.0.0.1:18511", "faraway", 8188)
STUDIO = Source("studio", "Studio", "http://127.0.0.1:18512")


def soon(test, seconds=2.0):
    """Whether ``test()`` comes true within a moment."""
    until = time.monotonic() + seconds
    while not test() and time.monotonic() < until:
        time.sleep(0.005)
    return bool(test())


# The tunnel ----------------------------------------------------------------------------------------------------------


class TunnelTests(r2.Clean):
    def test_a_computer_that_is_away_holds_up_no_other_one(self):
        """One that was there took 9 s to answer at the start, while Roodini still tried one that was not."""
        entered, go_on = threading.Event(), threading.Event()
        self.addCleanup(go_on.set)

        def connect(url, *_args, **_kwargs):
            if url == FAR.url:
                entered.set()
                go_on.wait(5)

        with patch.object(comfy_connection, "_ensure_connection", side_effect=connect):
            away = threading.Thread(target=comfy_connection.ensure_connection, args=(FAR.url, self.folder), daemon=True)
            away.start()
            self.addCleanup(lambda: (go_on.set(), away.join(5)))  # or it would end an attempt of the next test
            self.assertTrue(entered.wait(2))
            other = threading.Thread(target=comfy_connection.ensure_connection, args=(STUDIO.url, self.folder), daemon=True)
            other.start()
            other.join(1.0)
            self.assertFalse(other.is_alive())
            self.assertTrue(comfy_connection.outcome(STUDIO.url)["ok"])
            self.assertTrue(comfy_connection.attempting(FAR.url))

    def test_an_attempt_beside_the_looks_counts_from_the_first_moment(self):
        go_on, heard = threading.Event(), []
        self.addCleanup(go_on.set)
        comfy_connection.on_attempt_end(lambda url: heard.append((url, comfy_connection.attempting(url))))
        comfy_connection.beside(FAR.url, lambda: (go_on.wait(5), 1 / 0))
        self.assertTrue(comfy_connection.attempting(FAR.url))
        go_on.set()
        self.assertTrue(soon(lambda: heard))
        self.assertEqual(heard, [(FAR.url, False)])  # over, also where it raised, and only then the toolbars look

    def found(self, *, alive=(False,), failure="refused", occupied=1, popen=None):
        """What ``ensure_connection`` finds: whether ComfyUI answers (``comfy_version``), and else why not."""
        answers = iter([*alive, *[alive[-1]] * 9])
        with patch.object(comfy_connection, "get_source", return_value=FAR), \
                patch.object(comfy_connection, "comfy_version", side_effect=lambda *_a, **_k: "0.49.3" if next(answers) else None), \
                patch.object(comfy_connection, "_failure", return_value=failure), \
                patch.object(comfy_connection.socket, "socket") as sock, \
                patch.object(comfy_connection.subprocess, "Popen", side_effect=popen) as launch, \
                patch.object(comfy_connection.atexit, "register"):
            sock.return_value.__enter__.return_value.connect_ex.return_value = occupied
            try:
                return launch, comfy_connection.ensure_connection(FAR.url, self.folder, source_id=FAR.id)
            except RuntimeError as err:
                return launch, err

    def ssh(self, *, alive=(False,), says=b"", before=b""):
        """The same where ssh gives up at once and writes ``says`` to its log."""
        (self.folder / "faraway-ssh.log").write_bytes(before)

        def popen(_command, *, stderr, **_kwargs):
            stderr.write(says)
            stderr.flush()
            child = Mock()
            child.poll.return_value = 255
            return child

        return self.found(alive=alive, popen=popen)[1]

    def test_of_two_roodinis_that_lost_one_tunnel_the_slower_one_uses_the_others(self):
        self.assertIsNone(self.ssh(alive=(True,)))  # its own ssh found the port taken, and the computer answers there
        self.assertTrue(comfy_connection.outcome(FAR.url)["ok"])

    def test_a_second_roodini_works_through_the_tunnel_of_the_first(self):
        """Every saved computer has a port of its own, so what answers there is this computer."""
        launch, told = self.found(alive=(True,), occupied=0)
        self.assertIsNone(told)
        launch.assert_not_called()
        self.assertTrue(comfy_connection.outcome(FAR.url)["ok"])

    def test_the_tunnel_of_a_second_roodini_is_not_called_another_program(self):
        """With two PhotoCrafts open and ComfyUI off there the second said "Another program is using …. Close it"."""
        link = engine_link.link_for(FAR.url, "Faraway", tunnelled=True)
        for failure, words in (("closed", "ComfyUI is not running on Faraway. Start it there"),
                               ("timeout", "Faraway does not answer. It may be busy"),
                               ("other", "Another program is using the connection Roodini needs for Faraway.")):
            with self.subTest(failure=failure):
                launch, told = self.found(failure=failure, occupied=0)
                self.assertIsInstance(told, RuntimeError)
                launch.assert_not_called()
                self.assertTrue(link.sentence(NOT_ANSWERING).startswith(words), link.sentence(NOT_ANSWERING))

    def test_a_computer_that_does_not_let_this_one_in_is_not_called_out_of_reach(self):
        """It "cannot be reached, a VPN can block it", while it only did not know this computer."""
        link = engine_link.link_for(FAR.url, "Faraway", tunnelled=True)
        for said in (b"Host key verification failed.\r\n", b"me@faraway: Permission denied (publickey).\r\n"):
            with self.subTest(said=said):
                self.assertIsInstance(self.ssh(says=said), RuntimeError)
                self.assertEqual(comfy_connection.outcome(FAR.url)["cause"], "no-login")
                r2.refuse(link)  # the look after it finds nothing listening, which says no more
                self.assertEqual(link.sentence(NOT_ANSWERING), "Faraway is there, but this computer may not log in to it "
                                                               "(SSH). Choose another computer.")
        self.ssh(before=b"Host key verification failed.\r\n", says=b"connect to host faraway port 22: timed out\r\n")
        self.assertEqual(comfy_connection.outcome(FAR.url)["cause"], "unreachable")  # what an earlier try said is not asked


class LinkTests(r2.Clean):
    def setUp(self):
        super().setUp()
        self.link = engine_link.link_for(FAR.url, "Faraway", tunnelled=True)

    def failed(self, kind):
        self.link.seen(False, kind, time.monotonic())

    def test_a_tunnel_is_gone_only_where_nothing_listens(self):
        self.assertFalse(self.link.tunnel_gone())
        for kind in ("timeout", "closed", "other"):  # busy, or ComfyUI is off there: a new ssh would find the port taken
            self.failed(kind)
            self.assertFalse(self.link.tunnel_gone(), kind)
        self.failed("refused")
        self.assertTrue(self.link.tunnel_gone())
        comfy_connection._owned[18511] = (("faraway", 8188), Mock(poll=Mock(return_value=None)))
        self.assertFalse(self.link.tunnel_gone())  # ssh runs: it is only slow
        direct = engine_link.link_for(STUDIO.url, "Studio")
        direct.seen(False, "refused", time.monotonic())
        self.assertFalse(direct.tunnel_gone())

    def test_a_job_that_waits_goes_on_saying_so_while_roodini_connects_again(self):
        service = SimpleNamespace(state=SimpleNamespace(local_removal=False), _cloud_active=False,
                                  _job_app=r2.remote_app(FAR.url, "Faraway", "faraway"))
        self.link.seen(True, "", time.monotonic())
        r2.fail_attempt(self.link)
        self.assertIs(canvas_results._quiet_computer(service), self.link)
        started = self.link.begin_attempt()
        self.assertEqual(self.link.state(), CONNECTING)
        self.assertIs(canvas_results._quiet_computer(service), self.link)
        self.link.seen(True, "", time.monotonic())
        self.link.end_attempt(started, True)
        self.assertIsNone(canvas_results._quiet_computer(service))

    def test_no_sentence_names_a_button_that_may_not_be_there(self):
        for cause, sentence in engine_link.SENTENCES.items():
            self.assertNotIn("Try again", sentence, cause)

    def test_one_look_without_an_answer_is_not_told_as_an_answer(self):
        app = r2.remote_app(FAR.url, "Faraway", "faraway")
        service = SimpleNamespace(app_for=lambda mode: app, engine="")
        self.link.seen(True, "", time.monotonic())
        facts = {"error": "no answer", "stale": True, "comfy_ok": False, "remote": True}
        told = engine_link.tool_state(service, "remove", facts)
        self.assertIn("could not read its models", told.sentence)
        self.assertEqual((told.words, told.tone), ("connecting…", engine_link.CONNECTING), '"ready" beside it: "Which one is true?"')
        self.failed("timeout")
        told = engine_link.tool_state(service, "remove", facts)
        self.assertEqual((told.state, told.live), (READY, False))  # one failed request flips no light
        self.assertEqual(told.sentence, "Faraway did not answer just now. Roodini asks again in a moment.")


# The toolbars' looks --------------------------------------------------------------------------------------------------


class ReopenTests(r2.Clean):
    def setUp(self):
        super().setUp()
        self.clock = r2.Clock()
        for module in (engine_link, comfy_connection, sys.modules["roodini_photocraft.bar"]):
            clock = patch.object(module, "time", self.clock)
            clock.start()
            self.addCleanup(clock.stop)
        self.app = self.computer(FAR)
        self.apps = dict.fromkeys(("generate", "select", "edit", "remove"), self.app)
        self.link = engine_link.for_app(self.app)
        self.answers = {FAR.url: False}
        probe = patch.object(engine_link.EngineLink, "probe", self.probe())
        probe.start()
        self.addCleanup(probe.stop)
        self.opened = []
        beside = patch.object(comfy_connection, "beside", side_effect=lambda url, _attempt: self.opened.append((url, self.clock.now)))
        beside.start()
        self.addCleanup(beside.stop)
        self.refresher = r = Refresher.__new__(Refresher)
        r.service = SimpleNamespace(app_for=lambda mode: self.apps[mode], app=self.app)
        r._tried, r._down, r._lost = set(), {}, {}

    def computer(self, source):
        app = r2.remote_app(source.url, source.label, source.ssh_alias)
        app.settings.fibo_source = source.id
        return app

    def probe(self):
        case = self

        def probe(link, timeout=3.0):
            kind = case.answers.get(link.url)
            link.seen(kind is True, "" if kind is True else kind or "refused", case.clock.now)
            return kind is True

        return probe

    def was_there(self, link=None):
        """It was connected at the start, and answered."""
        link = link or self.link
        comfy_connection._OUTCOMES[link.url] = {"started": self.clock.now - 60, "ended": self.clock.now - 58, "ok": True, "cause": ""}
        link.seen(True, "", self.clock.now - 10)

    def look(self, seconds=0.0):
        self.clock.now += seconds
        return self.refresher._look_around(self.app)

    def test_a_tunnel_that_is_gone_is_opened_again_at_once_and_then_with_longer_and_longer_pauses(self):
        """Closing the PhotoCraft that had opened it left the other one's removal waiting for nothing."""
        self.was_there()
        self.assertFalse(self.look())
        self.assertEqual([when for _url, when in self.opened], [1000.0])
        for _ in range(60):  # a look every four seconds
            comfy_connection._OUTCOMES[FAR.url] = {"started": self.clock.now, "ended": self.clock.now, "ok": False, "cause": "unreachable"}
            self.look(4.0)
        self.assertEqual([when - 1000.0 for _url, when in self.opened], [0.0, 16.0, 48.0, 108.0, 168.0, 228.0])
        self.answers[FAR.url] = True
        self.assertTrue(self.look(4.0))
        self.answers[FAR.url] = "refused"
        self.look(4.0)
        self.assertEqual(self.opened[-1][1], self.clock.now)  # a new loss: at once again

    def test_only_a_tunnel_that_is_gone(self):
        self.was_there()
        for kind in ("timeout", "closed"):  # a busy computer, or one whose ComfyUI is off: something listens there
            self.answers[FAR.url] = kind
            self.look(4.0)
        self.assertEqual(self.opened, [])
        self.answers[FAR.url] = "refused"
        with patch.object(comfy_connection, "attempting", return_value=True):
            self.assertIsNone(self.look(4.0))  # a check opens it already
        self.assertEqual(self.opened, [])

    def test_a_computer_that_did_not_come_at_the_start_is_not_tried_twice_in_a_row(self):
        comfy_connection._OUTCOMES[FAR.url] = {"started": 990.0, "ended": 998.0, "ok": False, "cause": "unreachable"}
        self.look()
        self.assertEqual(self.opened, [])
        self.look(12.0)
        self.assertEqual(self.opened, [])
        self.look(4.0)
        self.assertEqual(len(self.opened), 1)  # and it comes back by itself, 15 s after the first try ended

    def test_a_computer_that_does_not_let_this_one_in_is_not_asked_for_ever(self):
        comfy_connection._OUTCOMES[FAR.url] = {"started": 1.0, "ended": 2.0, "ok": False, "cause": "no-login"}
        for _ in range(9):
            self.look(30.0)
        self.assertEqual(self.opened, [])

    def test_another_tools_computer_too_once_it_was_there(self):
        near, away = self.computer(STUDIO), engine_link.for_app(self.app)
        self.apps.update(edit=near)
        self.answers[STUDIO.url] = True
        comfy_connection._OUTCOMES[FAR.url] = {"started": 1.0, "ended": 2.0, "ok": False, "cause": "unreachable"}
        for _ in range(9):
            self.clock.now += 30.0
            self.assertTrue(self.refresher._look_around(near))
        self.assertEqual(self.opened, [])  # Edit is open: the computer of another tool that never came can wait
        self.was_there(away)
        self.refresher._look_around(near)
        self.assertEqual([url for url, _when in self.opened], [FAR.url])

    def test_the_first_connection_never_holds_up_the_looks(self):
        with patch.object(comfy_connection, "attempting", side_effect=lambda url: bool(self.opened)):
            self.assertIsNone(self.look())
            self.assertEqual([url for url, _when in self.opened], [FAR.url])
            self.assertIsNone(self.look(4.0))
        self.assertEqual(len(self.opened), 1)
        self.answers[FAR.url] = True
        self.assertTrue(self.look(4.0))
        self.app.refresh_remote_models.assert_called_once_with(force=True)  # whoever asked meanwhile got no models


# A job, a pick and a check --------------------------------------------------------------------------------------------


class SharedServerTests(r2.Clean):
    def server(self, source_id="faraway"):
        settings = Settings(remote_fibo=True, fibo_source=source_id, autostart=False)
        found = {FAR.id: FAR, STUDIO.id: STUDIO}
        known = patch("roodini.sources.get_source", side_effect=lambda key, saved=(): found[key])
        known.start()
        self.addCleanup(known.stop)
        return ServerManager(settings, Paths(self.folder / "roodini"), None)

    def test_the_computer_of_every_tool_is_reached_as_one_tools_own_is(self):
        server, said = self.server(), []
        with patch.object(ServerManager, "is_healthy", return_value=False), patch.object(comfy_connection, "ensure_connection") as connect:
            self.assertEqual(server.ensure_running(lambda _share, text: said.append(text)), FAR.url)
            connect.assert_called_once_with(FAR.url, self.folder, source_id="faraway")
            self.assertEqual(said, ["Connecting to Faraway…"])
            connect.side_effect = RuntimeError("Cannot connect to Faraway. Check that it is on.")
            with self.assertRaisesRegex(BackendUnavailable, "Cannot connect to Faraway"):
                server.ensure_running()

    def test_a_computer_without_a_tunnel_is_only_asked(self):
        server = self.server("studio")
        with patch.object(ServerManager, "is_healthy", return_value=False), patch.object(comfy_connection, "ensure_connection") as connect, \
                self.assertRaisesRegex(BackendUnavailable, "Studio is not answering"):
            server.ensure_running()
        connect.assert_not_called()

    def test_check_in_select_opens_the_tunnel(self):
        """Try again and Check connection bring it back while Select is open, too."""
        from roodini_photocraft import wevisone

        app = r2.remote_app(FAR.url, "Faraway", "faraway")
        app.selection_helper, app.settings.backend, app.server = False, "comfyui", self.server()
        service = r2.service_with(app)
        service.selection = SimpleNamespace(model=wevisone.WeVisOne(self.folder))
        with patch.object(ServerManager, "is_healthy", return_value=False), patch.object(comfy_connection, "ensure_connection") as connect, \
                patch.object(wevisone, "encoder", return_value="model.safetensors"):
            self.assertTrue(service.check_backend("select").ok)
        connect.assert_called_once()

    def test_a_tools_own_computer_that_is_away_ends_the_job_like_the_shared_one(self):
        base = Mock()
        base.settings = Settings(remote_fibo=True)
        app = engine_routes.RoutedApp(base, FAR, self.folder)
        r2.fail_attempt(engine_link.for_app(app))
        with patch.object(engine_routes, "ensure_connection", side_effect=RuntimeError("Cannot connect to Faraway.")), \
                self.assertRaises(BackendUnavailable) as raised:
            app.server.ensure_running()
        self.assertTrue(r2.Service._engine_lost(app, raised.exception))


class KeptTests(r2.Clean):
    """What was finished when the computer went away, and a list of models that could not be read."""

    def setUp(self):
        super().setUp()
        table = patch.object(auto.removal_table, "SIZES", auto.TABLE)
        table.start()
        self.addCleanup(table.stop)

    def away(self, svc):
        """The computer of ``svc`` stops answering."""
        svc.app.settings.url = r2.URL
        svc.app.source = SimpleNamespace(ssh_alias=None, label="Studio")
        svc.app.source_label.return_value = "Studio"
        r2.fail_attempt(engine_link.for_app(svc.app))

    def test_a_finished_removal_stays_when_the_computer_goes_away_during_the_next(self):
        svc = auto.service(self.folder, {auto.ROREM_ID: auto.wall(), auto.QWEN21_LIGHTNING_ID: BackendUnavailable("gone"),
                                         auto.LAMA_ID: auto.wall()})
        self.away(svc)
        image = auto.PCImage(svc.bridge, "picture.png", 0)
        layers = svc._remove(image, {"removal": auto.AUTO_REMOVAL}, 7, 1)
        self.assertEqual([layer.label for layer in layers], ["RORem"])
        self.assertEqual([method for method, _n in svc.calls], [auto.ROREM_ID, auto.QWEN21_LIGHTNING_ID])  # and no third
        self.assertIn("Studio stopped answering after 1 of 2 results.", svc.state.notices)
        self.assertEqual(r2.service_module._note_level("Studio stopped answering after 1 of 2 results."), "warn")
        self.assertEqual(image.pending, layers)

    def test_a_finished_edit_stays_too(self):
        svc = auto_edit.service(self.folder, {auto_edit.QWEN21_LIGHTNING_ID: "red", auto_edit.TURBO_ID: BackendUnavailable("gone")})
        self.away(svc)
        image = auto_edit.PCImage(svc.bridge, "picture.png", 0)
        layers = svc._edit_auto(image, svc.app, "Make the sofa mustard yellow.", "", None, 7, 1)
        self.assertEqual([layer.label for layer in layers], ["Qwen"])
        self.assertIn("Studio stopped answering after 1 of 3 results.", svc.state.notices)

    def lost_list(self, svc, comes_back):
        """Its models could not be read; ``comes_back``: what it has once it is asked again, None while it is away."""
        svc.app.remote_models = SimpleNamespace(error="Cannot use editing models on Studio: refused")
        svc.app.server.ensure_running.side_effect = BackendUnavailable("Studio is not answering") if comes_back is None else None
        full, svc.app.installed_models = svc.app.installed_models, lambda capability: []

        def again(force=False):
            if force and comes_back:
                svc.app.installed_models = full

        svc.app.refresh_remote_models.side_effect = again

    def test_a_computer_that_went_away_is_not_one_without_models(self):
        """The removal ended with the patch without AI, and "none of the methods … is installed here"."""
        for comes_back in (None, True):
            with self.subTest(comes_back=comes_back):
                svc = auto.service(self.folder, dict.fromkeys((auto.ROREM_ID, auto.QWEN21_LIGHTNING_ID, auto.LAMA_ID), auto.wall()))
                svc.bridge.remove_with_texture = Mock(side_effect=AssertionError("the patch without AI"))
                self.lost_list(svc, comes_back)
                image = auto.PCImage(svc.bridge, "picture.png", 0)
                if comes_back is None:
                    with self.assertRaises(BackendUnavailable):
                        svc._remove(image, {"removal": auto.AUTO_REMOVAL}, 7, 1)
                    self.assertEqual(svc.state.notices, [])
                else:
                    self.assertEqual(len(svc._remove(image, {"removal": auto.AUTO_REMOVAL}, 7, 1)), 2)

    def test_nor_for_an_edit(self):
        svc = auto_edit.service(self.folder, {})
        self.lost_list(svc, None)
        image = auto_edit.PCImage(svc.bridge, "picture.png", 0)
        with self.assertRaises(BackendUnavailable):  # was: "None of Automatic's edit models is installed on this computer."
            svc._edit_auto(image, svc.app, "Make the sofa mustard yellow.", "", None, 7, 1)


# What is said, and Try again -------------------------------------------------------------------------------------------


class SaidTests(r2.Clean):
    def test_a_refused_run_offers_the_ways_on(self):
        app = r2.remote_app()
        service = r2.service_with(app)
        r2.fail_attempt(engine_link.for_app(app))
        with self.assertRaises(RuntimeError) as refused:
            service.start("fill", {"remove": True, "removal": "flux3-remove", "variations": 1})
        self.assertEqual(refused.exception.actions, ("computer", "again"))

    def test_only_a_look_at_a_computer_is_no_job(self):
        service = SimpleNamespace(busy=lambda: True, layers=[], connecting=lambda: "Faraway")
        self.assertEqual(cw.blocked(service), "Connecting to Faraway. One moment.")
        service.connecting = lambda: ""
        self.assertEqual(cw.blocked(service), cw.WAIT_JOB)


@unittest.skipIf(r2.tk is None, "Tk not installed")
class CanvasTests(r2.CanvasComputerTests):
    """On the toolbars themselves (withdrawn Tk)."""

    def line(self, again):
        line = canvas_say.Line(self.ws.main.body if self.ws.main else self.bar.root, self.ws, local={"again": again})
        line.show(canvas_say.told("Studio stopped answering. Nothing was changed.", level="fail", actions=("computer", "again")))
        return line

    def test_try_again_asks_the_computer_first(self):
        """It answered "press Try again", and tried nothing."""
        again = Mock()
        self.down()
        line = self.line(again)
        with patch("roodini_photocraft.canvas_engine._check_computer") as check:
            line.act("again")
            again.assert_not_called()  # it would only be refused
            self.assertEqual(self.ws.side_key, "reconnect")
            check.assert_called_once()
            line.act("again")
            self.assertEqual(self.ws.side_key, "reconnect")
        self.up()
        self.ws.sync()
        line.act("again")
        again.assert_called_once()

    def test_the_computer_card_keeps_its_upper_edge(self):
        """Its rows jumped 30 px down and up again after every choice, so the next click met another tool."""
        self.ws.panel("engine")
        card = self.ws.side
        before = card.point
        more = r2.tk.Frame(card.body, height=90, width=10)
        more.pack()
        self.ws.sync()
        self.assertGreater(card.size[1], 90)
        self.assertEqual(card.point, before)
        more.destroy()
        r2.tk.Frame(card.body, height=30, width=10).pack()
        self.ws.sync()
        self.assertEqual(card.point, before)
        self.ws.reset("panel:engine")  # back to its usual place, half way down
        self.ws.sync()
        self.assertNotEqual(card.point[1], before[1])

    def test_the_form_for_a_new_computer_lists_the_ones_added_before(self):
        from roodini_photocraft import canvas_engine

        self.service.app.paths.config.parent.mkdir(parents=True, exist_ok=True)
        self.service.remove_server.side_effect = lambda key: self.service.routes.remove_server(key).label
        self.service.routes.add_server("Attic", "attic:8188")
        self.ws.panel("engine")
        self.ws.side.open_server_form()
        texts = self.texts(self.ws.side)
        self.assertTrue({canvas_engine.ADDED_BEFORE, "Attic", "Remove"} <= set(texts))
        next(w for w in self.widgets(self.ws.side, r2.tk.Button) if w.cget("text") == "Remove").invoke()
        self.assertIn("Removed Attic.", self.texts(self.ws.side))
        self.assertNotIn("Remove", self.texts(self.ws.side))
        self.assertEqual(self.service.app.settings.comfy_servers, [])

    def test_a_pick_says_when_its_computer_has_gone(self):
        from roodini_photocraft import canvas_select_bar as bar
        from roodini_photocraft.pick_queue import Pick

        pick = Pick("describe", words="the floor lamp")
        self.ws.picks = SimpleNamespace(running=pick, waiting=(), since=0.0, mine=lambda state: True)
        self.service.state.snapshot.return_value = {"state": "running", "kind": "select", "text": "Loading the model…"}
        self.assertEqual(bar._running(self.ws, pick, 7.0), "Loading the model…")
        self.assertEqual(bar._running(self.ws, pick, 10.0), "Loading the model… 10 s")
        self.down()
        self.link.state()
        self.assertEqual(bar._running(self.ws, pick, 10.0), "Studio is not answering. Esc stops waiting.")


# The inherited tests ran in their own module.
for _name in [name for name in dir(r2.CanvasComputerTests) if name.startswith("test_") and name not in CanvasTests.__dict__]:
    setattr(CanvasTests, _name, None)


# Addresses, and the settings ----------------------------------------------------------------------------------------------


class AddressTests(unittest.TestCase):
    def test_a_slip_in_the_address_is_no_computer(self):
        """"http//attic" was saved as a computer called "http:8188"."""
        for slip in ("http//attic", "https//attic:8188", "http//"):
            with self.subTest(slip=slip), self.assertRaises(ValueError):
                server_address(slip)
        self.assertEqual(server_address("attic"), "http://attic:8188")
        self.assertEqual(server_address("attic:8188/comfy/"), "http://attic:8188/comfy")

    def test_a_computer_that_has_a_name_keeps_it_when_its_address_is_typed(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(sources, "SOURCES", (*sources.SOURCES, STUDIO, FAR)):
            app = Mock()
            app.settings = Settings(remote_fibo=True)
            routes = engine_routes.EngineRoutes(app, Path(folder))
            shared = dict.fromkeys(engine_routes.MODES, engine_routes.SHARED)
            described = routes.save(True, {**shared, "edit": STUDIO.url + "/"})
            self.assertEqual(described["routes"]["edit"], "studio")
            with self.assertRaises(ValueError):
                routes.save(True, {**shared, "edit": "server-gone"})  # a name Roodini does not know is no address

    def test_a_computer_that_was_added_can_be_taken_off_the_list(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = Paths.for_profile(Path(folder)).ensure()
            app = Mock(paths=paths)
            app.settings = Settings(remote_fibo=True)
            routes = engine_routes.EngineRoutes(app, Path(folder))
            key = routes.add_server("Attic", "attic:8188").id
            shared = dict.fromkeys(engine_routes.MODES, engine_routes.SHARED)
            routes.save(True, {**shared, "edit": key})
            with self.assertRaisesRegex(ValueError, "Attic is in use. Choose another computer first."):
                routes.remove_server(key)
            app.settings.fibo_source = key
            routes.save(False, {**shared, "edit": key})
            with self.assertRaisesRegex(ValueError, "in use"):
                routes.remove_server(key)
            app.settings.fibo_source = "local"
            self.assertEqual(routes.remove_server(key).label, "Attic")
            self.assertNotIn(key, routes.sources)
            self.assertEqual(Settings.load(paths.config).comfy_servers, [])
            self.assertEqual(engine_routes.EngineRoutes(app, Path(folder)).routes, shared)  # they still read
            with self.assertRaises(ValueError):
                routes.remove_server("local")

    def test_another_computer_is_typed_as_a_new_one_is(self):
        from roodini_photocraft import canvas_engine

        card, status = Mock(), Mock()
        card.bar.service.routes.describe.return_value = {"routes": dict.fromkeys(engine_routes.MODES, "shared")}
        for typed, saved in (("attic:8188", "http://attic:8188"), ("http//attic", None)):
            with self.subTest(typed=typed), patch.object(canvas_engine.simpledialog, "askstring", return_value=typed):
                card.bar.service.configure_engines.reset_mock()
                self.assertEqual(canvas_engine._assign(card, status, True, "edit", "other"), saved is not None)
                if saved:
                    self.assertEqual(card.bar.service.configure_engines.call_args.args[1]["edit"], saved)
                else:
                    card.bar.service.configure_engines.assert_not_called()
                    self.assertEqual(status.configure.call_args.kwargs["text"], canvas_engine.NO_ADDRESS)


class SettingsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.config = Path(folder.name) / "roodini/config.json"
        Settings(remote_fibo=True, fibo_source="local", steps=17).save(self.config)

    def damage(self):
        self.config.write_bytes(self.config.read_bytes()[:200])

    def test_the_settings_of_the_last_start_take_the_place_of_a_damaged_file(self):
        """The setup opened, the person's own computers were gone, and nobody said why."""
        self.assertEqual(start.settings_to_start_with(self.config)[1], "")
        self.damage()
        settings, told = start.settings_to_start_with(self.config)
        self.assertEqual((settings.remote_fibo, settings.fibo_source, settings.steps), (True, "local", 17))
        self.assertEqual(told, start.SETTINGS_BACK)
        again = Settings.load(self.config)  # as the program loads them a moment later
        self.assertEqual((again.fibo_source, again.load_problem), ("local", None))
        self.assertTrue(list(self.config.parent.glob("config.json.corrupt-*")))  # and the damaged one is kept

    def test_without_such_a_copy_it_goes_on_as_a_new_one_and_says_so(self):
        self.damage()
        settings, told = start.settings_to_start_with(self.config)
        self.assertEqual((settings.remote_fibo, told), (False, start.SETTINGS_NEW))
        self.assertTrue(list(self.config.parent.glob("config.json.corrupt-*")))

    def test_the_copy_never_holds_a_token(self):
        """A settings file from before the key store can still have one."""
        kept = json.loads(self.config.read_text(encoding="utf-8"))
        self.config.write_text(json.dumps({**kept, "hf_token": "hf_not_a_real_one"}), encoding="utf-8")
        self.assertEqual(start.settings_to_start_with(self.config)[1], "")
        copy = self.config.with_name("config.json.last-start")
        self.assertNotIn("hf_not_a_real_one", copy.read_text(encoding="utf-8"))
        self.damage()
        self.assertEqual(start.settings_to_start_with(self.config)[0].steps, 17)

    def test_a_copy_that_cannot_be_written_stops_nothing(self):
        copy = self.config.with_name("config.json.last-start")
        copy.mkdir()
        settings, told = start.settings_to_start_with(self.config)
        self.assertEqual((settings.steps, told), (17, ""))

    def test_a_first_start_is_none_of_this(self):
        self.config.unlink()
        settings, told = start.settings_to_start_with(self.config)
        self.assertEqual((settings.remote_fibo, told), (False, ""))
        self.assertFalse(self.config.exists())


if __name__ == "__main__":
    unittest.main()
