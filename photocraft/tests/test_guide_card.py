# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The setup's card inside PhotoCraft (guide_card.py): its place, its time, and what a press on it does.

The real toolbars, the real card, the real lesson and the real Setup in a throw-away folder. Made up are PhotoCraft, the worker, and a
clock that runs only when a test lets it. No window is shown, nothing is loaded, started or installed."""

import re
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

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_canvas_bar as canvas  # noqa: E402
import test_setup_view as t  # noqa: E402
import test_setup_words  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_card,
    canvas_layout,
    canvas_say,
    canvas_strip,
    first_lesson,
    guide_card,
    right_tab,
    setup_draw,
)
from roodini_photocraft import setup_words as w  # noqa: E402
from roodini_photocraft.bridge import PhotoCraftBridge  # noqa: E402
from roodini_photocraft.canvas_bar import CHECKING  # noqa: E402
from roodini_photocraft.howto import Hint  # noqa: E402
from test_first_lesson import GOOD, PERSON, THERE, Clock, Editor, Lent, around, job  # noqa: E402
from test_setup_run import ALL, SMALL, Windows  # noqa: E402

from roodini.setup_state import ENGINE  # noqa: E402

OK = {"ok": True, "seconds": 3.0, "why": ""}
AT_WORK = {"kind": "fill", "title": "Remove", "model": "", "fraction": 0.3, "elapsed": 4, "text": "Painting", "previewSeq": 1, "variationSet": 1, "shown": 0}  # what the cards read


class InPhotoCraft(Windows):
    """Somebody in front of PhotoCraft."""

    def setUp(self):
        super().setUp()
        self.fixture = canvas.CanvasTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.bar, self.ws, self.service, self.tether = self.fixture.bar, self.fixture.canvas, self.fixture.service, self.fixture.tether
        self.tether.front.return_value = "photocraft"
        self.clock, self.editor, self.job = Clock(), Editor(), {"serial": 0, "state": "idle", "variations": []}
        for module in (first_lesson, guide_card):
            self.patch(patch.object(module, "time", self.clock))
        self.patch(patch.object(first_lesson.canvas_actions, "run_editor", lambda service, action, *_a, **_k: service.lent.take(action)))
        editor, service = self.editor, self.service
        self.bar.watcher.snapshot.side_effect = editor.snapshot
        service.client, service.lent, service._operation_lock = editor, Lent(editor), threading.Lock()
        service.bridge = SimpleNamespace(session=lambda: {"active": editor.active, "documents": editor.rows()}, documents=editor.rows, profile=self.profile,
                                         open_sample=Mock(side_effect=lambda _p, name, fresh=False: editor.tab(f"{name}{' 2' * fresh}.png", size=THERE.size)),
                                         open_photo=Mock(side_effect=lambda path, _lock: editor.tab(path.name)),
                                         _at_once=lambda decide: right_tab.at_once(editor, decide),
                                         close_tab=lambda row: PhotoCraftBridge.close_tab(service.bridge, row))
        service.state.snapshot.side_effect = lambda: {**AT_WORK, **self.job}
        service.busy.side_effect = lambda: self.job["state"] == "running"
        service.setup = self.setup = self.make()
        service.results_wait_for_people.return_value = False

    def tearDown(self):
        del self.bar, self.ws, self.service, self.tether, self.fixture
        super().tearDown()

    def come(self):
        """The companion has started: Setup looks, and the toolbars are there."""
        self.assertTrue(self.setup.start(0))
        self.settle()
        seen, changed = self.setup.on_change, self.setup.view

        def heard():
            view = changed()
            if view is not None and "{" in t.said(view):
                self.bad_views.append(t.said(view))
            seen()

        self.setup.on_change = heard

    @property
    def keeper(self):
        return guide_card._keeper(self.ws)

    def settle(self, seconds=0.0):
        """Everything that was pressed or asked for has its answer, and so much time has passed. Looks as often as the layout does."""
        end, limit = self.clock.now + seconds, time.monotonic() + 30
        while True:
            self.assertLess(time.monotonic(), limit, "it never comes to rest")
            while not self.bar.calls.empty():
                fn, args = self.bar.calls.get_nowait()
                fn(*args)
            self.ws.sync()
            if self.at_rest():
                if self.clock.now >= end:
                    self.ws.sync()  # what became true since the last look may be asked about only now
                    if self.at_rest():
                        return
                    continue
                self.clock.now += 0.25
            time.sleep(0.001)

    def at_rest(self):
        k, setup = self.keeper, self.setup
        return k._answered == k._asks and not k.lesson.busy and not setup._jobs.unfinished_tasks and not setup._asking and self.bar.calls.empty()

    def pump(self, seconds):
        """Tk's side alone for so long, by the real clock: whatever another thread is at goes on meanwhile. The made-up one runs with it."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            while not self.bar.calls.empty():
                fn, args = self.bar.calls.get_nowait()
                fn(*args)
            self.ws.sync()
            self.clock.now += 0.25
            time.sleep(0.01)

    def shown(self):
        """The key of the screen on the card, "" while there is none or it is out of sight."""
        card = self.ws.guide
        return self.keeper.view.key if card is not None and card.point is not None else ""

    def tap(self, action, part=None):
        """A press on the card, as the mouse makes it."""
        drawn = self.keeper.drawn
        spot = next((s for s in drawn.spots if s.action == action and part in (None, s.part)), None)
        self.assertIsNotNone(spot, (action, [s.action for s in drawn.spots]))
        drawn._came = float("-inf")  # it has been there for a while
        drawn._use(spot)
        self.settle()

    def words(self, card):
        return [x["text"] for x in self.fixture._widgets(card.body, tk.Label)] if card is not None else []

    def begin(self):
        """"Set it up" was pressed, and the sample is there."""
        self.come()
        self.tap("start")
        self.assertEqual(self.shown(), "sky.paint")

    def paint(self, selection):
        self.editor.front["selection"] = list(selection)
        self.settle(0.6)

    def run_job(self, serial=1, ended="kept", **more):
        """A removal, its results, and how they end."""
        out = []
        for state in (job(serial, "running", variations=[], **more), job(serial, variations=["a"], **more), job(serial, ended=ended, variations=[], **more)):
            self.job = state
            self.service.layers = ["a"] if state["variations"] else []
            if state["variations"]:
                with patch.object(self.ws, "_retire_main", lambda: self.ws._drop("main")), patch("roodini_photocraft.canvas_results.results", return_value=lambda: None):
                    self.settle()
            else:
                self.settle()
            out.append(self.shown())
        return out

    def the_balloon(self):
        self.paint(GOOD)
        self.run_job()

    def first_part(self):
        """The engine and the smallest part have come, and were tried."""
        self.engine()
        self.model(SMALL)
        self.setup.tried(SMALL, OK)
        self.settle()


class TheSlot(InPhotoCraft):
    def test_the_question_the_balloon_the_person_and_a_photo_of_her_own(self):
        self.come()
        self.assertEqual(self.shown(), "plan")
        self.tap("start")
        self.assertEqual((self.shown(), self.editor.front["name"], self.editor.tool), ("sky.paint", "Beach walk.png", "SelectionBrush"))
        self.paint(GOOD)
        self.assertEqual(self.shown(), "sky.press")
        self.assertEqual(self.run_job(), ["sky.working", "sky.keep", "waiting"])
        self.assertIsNone(self.editor.front["selection"])
        self.engine()
        self.model(SMALL)
        self.setup.tried(SMALL, OK)
        self.settle(guide_card.STILL + 1)
        self.assertEqual(self.shown(), "person.paint")
        self.paint(around(PERSON["box"]))
        self.assertEqual(self.run_job(2), ["person.working", "person.keep", "own"])
        with patch("tkinter.filedialog.askopenfilename", return_value="C:/Photos/IMG_1.JPG"):
            self.tap("own")
        self.assertEqual((self.shown(), [x["name"] for x in self.editor.tabs]), ("", ["IMG_1.JPG"]))
        self.assertEqual(self.run_job(3), ["", "", ""])  # the line beside the bar says how to go on (canvas_save)
        self.assertEqual(self.setup.wish.lesson, {"sky": "done", "person": "done", "own": "done"})
        self.assertEqual((guide_card.tour_is_due(self.ws), guide_card.tour_is_due(self.ws)), (True, False))
        self.assertEqual((self.run_job(4), self.setup.wish.lesson["own"]), (["", "", ""], "done"))
        self.assertFalse(guide_card.tour_is_due(self.ws), "said once")

    def test_the_other_tools_are_offered_after_a_photo_of_her_own_alone(self):
        """She has gone on in the sample, and opens a photo then: that says nothing about what she did there."""
        self.begin()
        self.the_balloon()
        self.paint([1000, 700, 60, 60])
        self.run_job(2)
        self.editor.tab("IMG_1.JPG", "Pictures/IMG_1.JPG")
        self.settle(1.0)
        self.assertEqual((self.shown(), self.setup.wish.lesson.get("own")), ("", None))
        self.assertFalse(guide_card.tour_is_due(self.ws))
        self.paint([10, 10, 50, 50])
        self.assertEqual(self.run_job(3), ["", "", ""])
        self.assertTrue(guide_card.tour_is_due(self.ws))

    def test_who_was_at_the_card_done_when_the_update_came_does_not_see_it_again(self):
        """Up to 0.56 a result that was kept in a photo of one's own brought a card, "Done", until it was closed."""
        self.begin()
        self.the_balloon()
        self.setup.lesson("person", "done")
        self.setup.lesson("own", "kept")
        self.settle(1.0)
        self.assertEqual(self.shown(), "")

    def test_nobody_is_asked_twice(self):
        self.come()
        self.tap("close")
        self.assertEqual(self.shown(), "")
        self.settle(5.0)
        self.assertEqual((self.shown(), self.setup.wish.hidden), ("", True))
        guide_card.open_card(self.ws)
        self.settle()
        self.assertEqual(self.shown(), "plan")

    def test_nothing_for_who_has_everything(self):
        self.engine()
        self.model(SMALL)
        self.app.expect_engine(self.place)
        self.come()
        self.assertEqual(self.shown(), "")
        guide_card.open_card(self.ws)
        self.settle()
        self.assertEqual(self.shown(), "adopt")

    def test_ready_is_said_when_the_engine_is(self):
        """"Roodini is ready" and "The AI engine: ready" beside "AI is off" in the Computer bar."""
        self.begin()
        self.engine()
        for model in ALL:
            self.model(model)
            self.setup.tried(model, OK)
        for task in ("sky", "person", "own"):
            self.setup.lesson(task, "done")
        self.settle()
        server = self.app.server
        self.app.settings.autostart = False
        healthy = self.patch(patch.object(server, "is_healthy", return_value=False)) or server.is_healthy
        self.patch(patch.object(server, "own_engine", return_value={"python": "p", "main": "m"}))
        guide_card.open_card(self.ws)
        self.settle(3.0)
        self.assertEqual((self.shown(), self.keeper.view.rows[0][2], self.keeper.view.title), ("ready_off", "off", "Roodini is set up"))

        def start(asked):
            self.service.engine, server.asked = "starting", asked  # Service.start_engine

        self.service.start_engine = Mock(side_effect=start)
        self.tap("start_engine")
        self.service.start_engine.assert_called_once_with(asked=True)
        self.assertEqual((self.shown(), self.keeper.view.rows[0][2]), ("ready_soon", "starting"))
        healthy.return_value, self.service.engine = True, "ready"
        self.settle(3.0)
        self.assertEqual((self.shown(), self.keeper.view.rows[0][2]), ("ready", "ready"))

    def test_a_stand_in_without_a_setup(self):
        """The private build, and most tests: no card, no ring, no line."""
        ws = SimpleNamespace(bar=SimpleNamespace(service=Mock()))
        guide_card.follow(ws, {})
        guide_card.offer(ws, calm=True)
        guide_card.open_card(ws)
        self.assertEqual((guide_card.ring(ws), guide_card.bar_line(ws), guide_card.has_to_come(ws), guide_card.setup_of(None)), (("", False), "", False, None))

    def test_it_stays_while_the_tools_change_and_waits_behind_another_card(self):
        self.begin()
        card, place = self.ws.guide, self.ws.guide.point
        self.ws.navigate("generate")
        self.settle()
        self.assertEqual((self.shown(), self.ws.guide is card, card.point), ("sky.wrong_tool", True, place))
        self.ws.panel("settings")
        self.settle()
        self.assertEqual((self.shown(), self.ws.guide is card), ("", True), "out of sight, with everything on it")
        self.ws.panel(None)
        self.tap("remove_tool")
        self.assertEqual((self.ws.mode, self.shown(), self.ws.guide is card, card.point), ("remove", "sky.paint", True, place))

    def test_at_the_top_left_beside_everything(self):
        self.begin()
        self.editor.view = None
        left, top = self.ws.guide.point
        bars = [canvas_layout._box(s.point, (s.width, s.height)) for s in self.ws.strips.values() if s.point]
        self.assertTrue(canvas_layout._clear(canvas_layout._box((left, top), self.ws.guide.size), bars, 0))
        self.assertLess((left, top), (200, 200))

    def test_not_over_new_and_open_on_photocrafts_start_page(self):
        self.come()
        self.assertGreater(self.ws.guide.point[0], 900)

    def test_a_window_without_room_covers_the_panels_and_not_the_lesson(self):
        self.begin()
        with patch.object(canvas_layout, "corner", return_value=None):
            self.ws.last_layout = None
            self.settle()
            self.assertEqual(self.shown(), "sky.paint")
            self.lesson_over()
            self.assertEqual(self.shown(), "waiting", "the one after a lesson has the button that opens a photo of hers")
            self.keeper.lesson.over.clear()  # another evening
            self.ws.last_layout = None
            self.settle()
            self.assertEqual(self.shown(), "", "a calm card waits for room")
            guide_card.open_card(self.ws)
            self.settle()
            self.assertEqual(self.shown(), "run", "one she has asked for does not")

    def test_it_grows_back(self):
        """In a low window at a large Interface size the card is made shorter, to scroll. With more room it is whole again."""
        self.begin()
        card, whole = self.ws.guide, self.ws.guide.size
        with (patch.object(canvas_layout, "corner", return_value=None), patch.object(canvas_layout, "room", return_value=120),
              patch.object(canvas_layout, "over_computer", return_value=None)):  # nor any over the computer's box
            self.ws.last_layout = None
            for _look in range(4):
                self.ws.sync()
                self.assertEqual((card.size[1], card.vertical.winfo_manager()), (120, "place"), "the rest of it can be reached")
        self.ws.last_layout = None
        self.settle()
        self.assertEqual((card.size, card.vertical.winfo_manager()), (whole, ""))

    def lesson_over(self):
        self.keeper.lesson.skip()
        self.settle()

    def test_never_over_photocrafts_question(self):
        self.begin()
        card = self.ws.guide
        self.editor.dialog = True
        self.settle()
        self.assertEqual((self.shown(), self.setup.scene.dialog, self.setup.view(), self.ws.guide is card), ("", True, None, True))
        self.editor.dialog = False
        self.settle()
        self.assertEqual((self.shown(), self.ws.guide is card), ("sky.paint", True))

    def test_never_over_a_run_of_hers(self):
        self.begin()
        self.paint([1000, 700, 60, 60])
        self.assertEqual(self.shown(), "sky.beside")
        self.assertEqual(self.run_job(), ["", "", "sky.beside"])
        self.assertEqual(self.run_job(2, tool="fill"), ["", "", "sky.beside"])

    def test_a_pick_is_no_run(self):
        self.begin()
        self.job = job(1, "running", kind="select", tool="select", variations=[])
        with patch.object(self.ws.picks, "mine", return_value=True):
            self.settle(1.0)
            self.assertEqual((self.shown(), self.setup.scene.busy), ("sky.paint", False))

    def test_a_photocraft_that_does_not_answer_for_a_moment(self):
        self.begin()
        gone = {"connected": False, "error": "busy"}
        self.bar.watcher.snapshot.side_effect = lambda: gone
        guide_card.follow(self.ws, gone)
        self.assertTrue(self.setup.scene.connected)
        self.clock.now += guide_card.SILENT + 1
        guide_card.follow(self.ws, gone)
        self.assertFalse(self.setup.scene.connected)

    def test_drawn_once(self):
        """What changes is changed in place: the card, its canvas and everything on it stay the same things."""
        self.begin()
        card, cv = self.ws.guide, self.keeper.drawn.cv
        before = cv.find_all()
        lock = self.at_work(ENGINE, done=900_000_000, total=2_071_479_423)
        self.setup.look()
        self.settle()
        self.assertRegex(self.setup.bar_line(), "setting up")
        self.assertEqual((self.ws.guide is card, cv.find_all()), (True, before))
        with patch.object(setup_draw, "draw", side_effect=AssertionError("built anew")):
            for selection in ([1000, 700, 60, 60], GOOD, None):
                self.editor.front["selection"] = selection
                self.settle(0.6)
        self.assertEqual((self.shown(), self.ws.guide is card), ("sky.paint", True))
        lock.close()

    def test_nothing_flashes_up_in_between(self):
        """From one task to the next, and into her own picture: only what belongs to the moment is ever on the card."""
        self.editor.tab("Portrait.psd", "Pictures/Portrait.psd")
        self.come()
        seen, offer = [], guide_card.Keeper.offer

        def watch(keeper, calm):
            offer(keeper, calm)
            key = keeper.view.key if keeper.view is not None else ""
            if not seen or seen[-1] != key:
                seen.append(key)

        with patch.object(guide_card.Keeper, "offer", watch):
            self.tap("start")
            self.tap("skip")
            self.settle(3.0)
        self.assertEqual((seen, self.editor.front["name"]), (["plan", "sky.paint", ""], "Portrait.psd"))
        with patch.object(guide_card.Keeper, "offer", watch):
            seen.clear()
            self.keeper.lesson.demo()
            self.settle()
            self.the_balloon()
            self.settle(3.0)
        self.assertEqual(seen, ["", "sky.paint", "sky.press", "sky.working", "sky.keep", "waiting"])

    def test_nothing_is_shown_while_her_picture_comes_back(self):
        """After Skip, with a PhotoCraft that takes its time. The AI is here too, and its lesson does not begin on the way."""
        self.editor.tab("Portrait.psd", "Pictures/Portrait.psd")
        self.begin()
        self.first_part()
        seen, offer, arrives, run = set(), guide_card.Keeper.offer, threading.Event(), self.editor.run

        def watch(keeper, calm):
            offer(keeper, calm)
            seen.add(keeper.view.key if keeper.view is not None else "")

        def slow(command, **p):
            if command == "document.activate":
                arrives.wait(10)
            return run(command, **p)

        with patch.object(guide_card.Keeper, "offer", watch), patch.object(self.editor, "run", slow):
            self.keeper.lesson.skip()
            self.pump(0.5)
            self.assertEqual((seen, self.keeper.lesson.run, self.editor.front["name"]), ({""}, None, "Beach walk.png"))
            arrives.set()
            self.settle(guide_card.STILL + 1)
        self.assertEqual((seen, self.keeper.lesson.run, self.editor.front["name"]), ({""}, None, "Portrait.psd"))

    def test_setup_notes_a_task_a_moment_late(self):
        """Its thread is at something else (a slow drive, asking the computer) when the sample shows. Until it knows that the balloon is
        going it says what stood there before: that is not shown."""
        self.editor.tab("Portrait.psd", "Pictures/Portrait.psd")
        self.come()
        self.tap("start")
        self.tap("skip")
        self.settle(1.0)
        seen, offer, slow = [], guide_card.Keeper.offer, threading.Event()

        def watch(keeper, calm):
            offer(keeper, calm)
            seen.append(keeper.view.key if keeper.view is not None else "")

        self.setup._do(lambda first: None, lambda: slow.wait(10))
        with patch.object(guide_card.Keeper, "offer", watch):
            self.keeper.lesson.demo()
            self.pump(0.5)
            self.assertEqual((set(seen), self.setup.scene.step, self.setup.view().key), ({""}, "sky.paint", "waiting"))
            slow.set()
            self.settle()
        self.assertEqual((self.shown(), set(seen)), ("sky.paint", {"", "sky.paint"}))

    def test_the_keyboard_stays_photocrafts(self):
        self.come()
        with patch.object(tk.Misc, "focus_set") as calm, patch.object(tk.Misc, "focus_force") as force:
            self.tap("start")
            self.the_balloon()
        self.assertEqual((calm.call_count, force.call_count), (0, 0))

    def test_an_error_takes_the_card_and_not_the_bars(self):
        self.come()
        with patch.object(guide_card.Keeper, "_shown", side_effect=ValueError("?")), patch.object(self.service.app.log, "warning") as said:
            self.ws.sync()
            self.ws.sync()
            self.assertEqual((self.ws.active, self.ws.guide), (True, None))
            self.assertEqual(said.call_count, 1, "written down once")
        self.settle()
        self.assertEqual(self.shown(), "plan")

    def test_another_window_shows_the_setup(self):
        self.begin()
        self.setup.host.leave()
        with patch.object(self.setup, "_keep_host", return_value=False):
            self.setup.on_asked()
            self.settle()
            self.assertEqual((self.shown(), self.setup.opened), ("", False))
            guide_card.open_card(self.ws)
            self.settle()
            self.assertEqual(self.shown(), "elsewhere")


class WhatIsPressed(InPhotoCraft):
    def test_the_computer_bar_leads_to_it(self):
        """Its second line, while something is on its way. The name and the arrow stay the way to another computer."""
        self.begin()
        self.service.app.settings.remote_fibo = False
        with patch.object(guide_card, "bar_line", return_value="setting up · 3%"), patch.object(self.bar, "computer") as computer:
            computer.return_value = SimpleNamespace(key="own", name="This computer", words="not installed", state="not installed", sentence="", live=False, remote=False, episode=0)
            self.ws.sync()
        strip = self.ws.strips["engine"]
        hits = {h[4]: h[:4] for h in strip.hits}
        self.assertEqual((strip.state.setup_line, strip._hit(SimpleNamespace(x=40, y=32))[0], strip._hit(SimpleNamespace(x=40, y=14))[0], strip._hit(SimpleNamespace(x=145, y=32))[0]),
                         ("setting up · 3%", "setup", "engine", "engine"))
        self.assertIn("setup", hits)
        self.ws.invoke("setup", strip, SimpleNamespace(x=40, y=32))
        self.settle()
        self.assertEqual((self.shown(), self.keeper.ring()), ("run", ("", False)))
        self.tap("close")
        self.assertEqual((self.shown(), self.keeper.ring()), ("sky.paint", ("add", False)), "the first removal goes on where it was")

    def test_all_of_it_leads_there_when_it_needs_her(self):
        self.begin()
        self.service.app.settings.remote_fibo = False
        with patch.object(guide_card, "bar_line", return_value=w.BAR["needs"]), patch.object(self.bar, "computer") as computer:
            computer.return_value = SimpleNamespace(key="own", name="This computer", words="", state="ready", sentence="", live=True, remote=False, episode=0)
            self.ws.sync()
        strip = self.ws.strips["engine"]
        self.assertEqual([strip._hit(SimpleNamespace(x=40, y=y))[0] for y in (10, 32)] + [strip._hit(SimpleNamespace(x=145, y=20))[0]], ["setup", "setup", "engine"])

    def test_only_this_computer_has_that_line(self):
        self.begin()
        with patch.object(guide_card, "bar_line", return_value="setting up · 3%"):
            self.ws.sync()  # the fixture's tools work on another computer
        self.assertEqual(self.ws.strips["engine"].state.setup_line, "")

    def test_not_while_a_job_runs(self):
        self.begin()
        self.job = job(1, "running", tool="fill", variations=[])
        self.settle()
        guide_card.open_card(self.ws)
        self.settle()
        self.assertIn("Wait for the current operation", self.words(self.ws.toast)[0])
        self.assertFalse(self.setup.opened)

    def test_a_pause_in_the_middle_of_the_lesson(self):
        """The card says what she has done there, and leads on with the balloon when it is closed."""
        self.begin()
        guide_card.open_card(self.ws)
        self.settle()
        self.tap("pause")
        self.settle(1.0)
        self.assertEqual(self.shown(), "paused")
        self.tap("close")
        self.assertEqual(self.shown(), "sky.paint")

    def test_from_settings(self):
        """The card it was pressed on makes room."""
        self.come()
        self.tap("close")
        self.ws.panel("settings")
        guide_card.open_card(self.ws)
        self.settle()
        self.assertEqual((self.ws.side, self.shown()), (None, "plan"))

    def test_a_profile_on_another_computer(self):
        self.come()
        with patch.object(self.app.settings, "remote_fibo", True), patch.object(self.ws, "panel") as panel:
            guide_card.open_card(self.ws)
        panel.assert_called_once_with("engine")

    def test_later(self):
        self.begin()
        self.the_balloon()
        self.first_part()
        self.settle(guide_card.STILL + 1)
        self.keeper.lesson.skip()
        self.settle()
        self.assertEqual(self.shown(), "own")
        self.tap("later")
        self.settle(3.0)
        self.assertEqual((self.shown(), self.setup.wish.lesson["own"]), ("", "skipped"))

    def test_the_cross_and_escape(self):
        """In a lesson the cross ends it, as Skip does; on a page Esc goes back."""
        self.come()
        self.tap("ways")
        guide_card.close(self.ws.guide)
        self.settle()
        self.assertEqual(self.shown(), "plan")
        self.tap("start")
        self.tap("close")
        self.assertEqual((self.shown(), self.setup.wish.lesson), ("waiting", {"sky": "skipped", "person": "skipped"}))
        self.assertEqual(self.keeper.view.main, ("own", "Open a photo of mine"))

    def test_skip_and_the_cross_end_the_lessons(self):
        """Three people pressed Skip to be rid of the lesson, and were given the next one. A photo of their own comes instead, at once."""
        for press in ("skip", "close"):
            with self.subTest(press):
                if self.setup.wish is None:
                    self.engine()
                    self.model(SMALL)
                    self.come()
                    guide_card.open_card(self.ws)
                    self.settle()
                self.keeper.lesson.over.clear()
                self.setup.act("now")
                self.setup.tried(SMALL, OK)
                self.settle()
                self.setup.wish.lesson.clear()
                self.setup.wish.hidden, self.setup.opened = False, False
                self.setup.look()
                self.settle()
                self.assertEqual(self.shown(), "sky.paint")
                self.tap(press)
                self.assertEqual((self.shown(), self.setup.wish.lesson), ("own", {"sky": "skipped", "person": "skipped"}))
                self.settle(guide_card.STILL + 2)
                self.assertEqual((self.shown(), self.keeper.lesson.run), ("own", None), "no second lesson follows")

    def test_whoever_has_kept_a_result_of_her_own_gets_no_lesson_any_more(self):
        """She opened a photo while the AI was on its way, and took somebody out of it. The lesson with the person came on the next evening."""
        self.begin()
        self.the_balloon()
        self.editor.tab("IMG_1.JPG", "Pictures/IMG_1.JPG")
        self.first_part()
        self.assertEqual(self.run_job(2), ["", "", ""])
        self.assertEqual(self.setup.wish.lesson, {"sky": "done", "person": "skipped", "own": "done"})
        self.assertTrue(guide_card.tour_is_due(self.ws))
        self.editor.run("file.close", document=self.editor.active)
        self.settle(guide_card.STILL + 2)
        self.assertEqual((self.shown(), self.keeper.lesson.run), ("", None))

    def test_a_result_of_her_own_in_the_middle_of_the_balloon(self):
        self.begin()
        self.editor.tab("IMG_1.JPG", "Pictures/IMG_1.JPG")
        self.settle(1.0)
        self.assertEqual(self.shown(), "sky.other_picture")
        self.run_job()
        self.settle(1.0)
        self.assertEqual((self.setup.wish.lesson, self.keeper.lesson.run, self.editor.front["name"]),
                         ({"sky": "skipped", "person": "skipped", "own": "done"}, None, "IMG_1.JPG"))

    def test_skip_without_a_lesson(self):
        """The words are there, and the lesson could not begin yet."""
        self.begin()
        self.keeper.lesson.run = None
        self.keeper.answer("skip", "")
        self.settle()
        self.assertEqual(self.setup.wish.lesson["sky"], "skipped")

    def test_another_computer_and_a_paid_service(self):
        for action, panel in (("computer", "engine"), ("paid", "cloud")):
            with self.subTest(action), patch.object(self.ws, "panel") as opened:
                self.assertTrue(self.keeper.answer(action, ""))
                opened.assert_called_once_with(panel)
        self.assertFalse(self.keeper.answer("nothing", ""))

    def test_the_folder_window_hangs_on_the_card(self):
        self.come()
        self.tap("place")

        def ask(**k):
            card = self.ws.guide
            with patch.object(self.setup, "view", return_value=None):
                self.pump(0.2)  # Windows' folder window lets Tk go on: the card must not be destroyed under it
            self.assertIs(self.ws.guide, card)
            self.assertEqual((k["parent"], k["mustexist"]), (card.window, True))
            return ""

        with patch("tkinter.filedialog.askdirectory", side_effect=ask) as asked:
            self.tap("folder")
        asked.assert_called_once()
        self.assertFalse(self.keeper.asking)

    def test_a_press_that_fails_says_so(self):
        self.begin()
        with patch.object(self.keeper.lesson, "show_me", side_effect=RuntimeError("?")):
            self.tap("show")
        self.assertEqual(self.words(self.ws.toast)[0], guide_card.DID_NOT_WORK)

    def test_the_other_tools(self):
        """Four pages with a picture each, and the bright button of the last one closes the card."""
        self.begin()
        self.setup.lesson("sky", "done")
        self.setup.lesson("own", "done")
        self.keeper.lesson.run = None
        self.keeper.lesson.over |= {"sky", "person"}
        self.editor.tab("IMG_1.JPG", "Pictures/IMG_1.JPG")
        self.settle()
        self.assertEqual(self.shown(), "")
        guide_card.tour(self.ws)  # Show me the other tools, on the line beside the bar
        self.settle()
        seen = []
        for _ in w.TOOLS:
            view, picture = self.keeper.view, self.keeper.picture
            seen.append((view.title, view.main[1], picture.shows, picture.image.width()))
            self.tap(view.main[0])
            if self.shown():  # the second click of a double click: it would leave a page out, or close the card before the last one was read
                drawn = self.keeper.drawn
                at = next(SimpleNamespace(x=s.x + 9, y=s.y + 9) for s in drawn.spots if s.kind == "main")
                drawn._came = time.monotonic()
                drawn._press(at)
                self.assertIsNone(drawn._down)
        wide = setup_draw.CARD
        self.assertEqual(seen, [("Select", "Next", "select", wide), ("Edit", "Next", "edit", wide), ("Expand", "Next", "expand", wide), ("Generate", "Close", "generate", wide)])
        self.settle(1.0)
        self.assertEqual((self.shown(), self.setup.wish.lesson["own"]), ("", "done"))

    def test_its_hints_lead_into_the_guide(self):
        self.begin()
        drawn = self.keeper.drawn
        tips = {s.action: drawn._tip(SimpleNamespace(x=s.x + 2, y=s.y + 2)) for s in drawn.spots}
        self.assertIsInstance(tips["show"], Hint)
        self.assertEqual((tips["show"], tips["show"].title, tips["show"].topic, tips["close"]), (w.HINT["show"], "Show me", "first-removal", ""))
        before = setup_draw.draw(self.ws.guide.body, self.keeper.view, lambda *_a: None, width=setup_draw.WINDOW)
        spot = next(s for s in before.spots if s.action == "show")
        self.assertNotIsInstance(before._tip(SimpleNamespace(x=spot.x + 2, y=spot.y + 2)), Hint, "in the window before PhotoCraft there is no F1")
        guide = (ROOT / "photocraft" / "README.md").read_text(encoding="utf-8")
        for topic in ("first-removal", "install"):
            self.assertIn(f'<a id="help-{topic}"></a>', guide)

    def test_remove_pressed_a_moment_too_soon(self):
        """Automatic still looks at what was painted, and the button is not green yet. In the lesson that press counts; to an artist it
        says why, as ever."""
        self.begin()
        self.paint(GOOD)
        self.bar.go.disabled, self.bar._advice, self.bar.remove_scene = True, {"status": "sampling"}, "Automatic"
        self.settle()
        strip = self.ws.strips["remove"]
        on_it = SimpleNamespace(x=560, y=30)
        self.assertEqual(strip._hit(on_it), ("explain", CHECKING))
        self.ws.invoke("explain", strip, on_it)
        self.assertEqual((self.bar._quick_remove, self.words(self.ws.toast)[0]), (self.editor.snapshot()["selectionKey"], CHECKING))
        self.bar._quick_remove = ""
        self.keeper.lesson.skip()
        self.settle()
        self.ws.invoke("explain", self.ws.strips["remove"], on_it)
        self.assertEqual(self.bar._quick_remove, "")


    def test_the_second_click_of_a_double_click(self):
        """Many people click twice on everything. The card goes at once for the eye, and still takes the second click: the picture lies under it,
        and the brush is on."""
        for on_it in (True, False):
            with self.subTest(on_it):
                self.come() if self.setup.wish is None else guide_card.open_card(self.ws)
                self.settle()
                card, window = self.ws.guide, self.ws.guide.window
                self.assertIsNotNone(card)
                with patch.object(self.ws, "under_pointer", return_value=on_it):
                    self.tap("close")
                    self.assertIsNone(self.ws.guide)
                    self.assertEqual(bool(window.winfo_exists()), on_it)
                if on_it:
                    self.assertEqual((float(window.attributes("-alpha")) < 0.05, card.settling(), self.keeper.drawn.cv.bindtags()[0]), (True, True, canvas_card.SETTLING))
                    self.ws._lingering = [(0.0, c) for _until, c in self.ws._lingering]
                    self.ws.sync()
                    self.assertFalse(window.winfo_exists())

    def test_whoever_skips_reads_nothing_about_an_easy_sky(self):
        self.begin()
        self.tap("skip")
        self.assertEqual((self.shown(), self.keeper.view.title), ("waiting", guide_card.MEANWHILE[0]))
        self.assertNotIn("The sky was easy", t.said(self.keeper.view))
        self.assertNotIn("{", t.said(self.keeper.view))
        self.assertEqual(self.keeper.view.main, w.S["waiting"].main)
        self.setup.lesson("sky", "done")
        self.settle()
        self.assertEqual(self.keeper.view.title, w.S["waiting"].title)


class TheWords(unittest.TestCase):
    def test_the_sentences_of_this_part_are_plain(self):
        """By the rules for those of setup_words.py."""
        for text in (*guide_card.MEANWHILE, str(canvas_strip.SETUP_TIP), first_lesson.OPENS, first_lesson.NOT_OPENED, first_lesson.UNFINISHED):
            with self.subTest(text):
                self.assertEqual(test_setup_words.NEVER.findall(text), [])
                self.assertLessEqual(max(len(sentence.split()) for sentence in re.split(r"(?<=[.])\s", text)), 24)
                self.assertFalse(set("!—–;") & set(text))


class TheRing(InPhotoCraft):
    def test_around_the_button_that_comes_next(self):
        self.begin()
        strip = self.ws.strips["remove"]
        self.assertEqual((strip.state.ring, strip.state.shines), ("add", False))
        lit = len(strip.images)
        self.paint(GOOD)
        self.assertEqual(self.ws.strips["remove"].state.ring, "go")
        self.keeper.lesson.skip()
        self.settle()
        self.assertEqual(self.ws.strips["remove"].state.ring, "")
        self.assertLess(len(self.ws.strips["remove"].images), lit, "two pictures fewer")

    def test_it_shines_while_show_me_is_about_to_press(self):
        self.begin()
        drawn, shape = [], canvas_strip._rrect
        with patch.object(canvas_strip, "_rrect", lambda w, h, radius, color, *more: (drawn.append(color), shape(w, h, radius, color, *more))[1]):
            self.keeper.lesson.show_me("paint")
            self.ws.sync()
            self.assertIn(canvas_strip.SHINES, drawn)
            self.settle(first_lesson.SHINE + 1)
            drawn.clear()
            self.ws.strips["remove"].draw(self.ws.strips["remove"].state)
            self.ws.last_layout = None
            self.ws.sync()
            self.assertNotIn(canvas_strip.SHINES, drawn)

    def test_it_never_covers_a_neighbour(self):
        """Three pixels in mint and two of air, on the full bar and on the small one."""
        from roodini_photocraft.canvas_strip import RING, RING_GAP, SIZES

        self.begin()
        far = RING + RING_GAP
        for compact in (False, True):
            self.bar.prefs["canvasCompact"] = compact
            self.ws.last_layout = None
            self.ws.sync()
            strip = self.ws.strips["remove"]
            spots = [h[:4] for h in strip.hits]
            for action in ("add", "go"):
                tip = {"add": "Paint", "go": "Remove"}[action]
                x, y, wide, high = next(b for b, a in ((h[:4], h) for h in strip.hits) if a[4] == action or (action == "go" and b[2] in (130, 105) and b[3] in (40, 37)))
                for other in spots:
                    if other != (x, y, wide, high):
                        gap = max(other[0] - (x + wide), x - (other[0] + other[2]), other[1] - (y + high), y - (other[1] + other[3]))
                        self.assertGreaterEqual(gap, far, (compact, tip, other))
                self.assertTrue(x - far >= 0 and x + wide + far <= strip.dw and y - far >= 0 and y + high + far <= strip.dh, (compact, tip, SIZES))

    def test_around_keep_on_the_results(self):
        self.begin()
        self.paint(GOOD)
        from roodini_photocraft import canvas_widgets as cw

        for points in (True, False):
            self.job = job(1 + points, variations=["a"], variationSet=5 + points, shown=0, kind="fill")
            self.service.layers = [SimpleNamespace(label="Local", origin=SimpleNamespace(width=24, height=24), rgba=bytes(24 * 24 * 4))]
            with self.subTest(points), patch.object(guide_card, "ring", return_value=("keep", False) if points else ("", False)):
                self.ws._drop("main")
                self.ws.sync()
                results = self.ws.main.results
                self.assertEqual(results.ring is not None, points)
                if points:
                    self.assertEqual(results.ring["bg"], cw.MINT)
                    with patch.object(guide_card, "ring", return_value=("keep", True)):
                        results.refresh()
                        self.assertNotIn(results.ring["bg"], (cw.MINT, cw.BG))
                    with patch.object(guide_card, "ring", return_value=("", False)):
                        results.refresh()
                        self.assertEqual(results.ring["bg"], cw.BG, "skipped while it waits: no ring, and nothing moves")
        self.service.layers = []


# The first part has come, and the one for people is still to come: nobody knows yet how fast.
FIRST = "Small things: ready. People and large things: in a while."


class BesideTheBar(InPhotoCraft):
    def ready(self):
        """The first part has come, and the card is closed."""
        self.begin()
        self.editor.tab("IMG_1.JPG", "Pictures/IMG_1.JPG")
        self.keeper.lesson.skip()
        self.settle()
        self.assertEqual(self.shown(), "")

    def test_what_has_become_ready(self):
        self.ready()
        self.first_part()
        self.assertEqual(self.words(self.ws.toast), [FIRST])
        self.settle(2.0)
        self.assertEqual(self.words(self.ws.toast), [FIRST], "said once")

    def test_it_waits_until_it_can_be_read(self):
        """Not beside a run, nor behind another program."""
        self.ready()
        self.job = job(1, "running", tool="fill", variations=[])
        self.first_part()
        self.assertIsNone(self.ws.toast)
        self.job = job(1, tool="fill", ended="discarded", variations=[])
        self.tether.front.return_value = ""
        self.settle(1.0)
        self.assertIsNone(self.ws.toast)
        self.tether.front.return_value = "photocraft"
        self.settle()
        self.assertEqual(self.words(self.ws.toast), [FIRST])

    def test_it_waits_for_what_else_is_to_be_read(self):
        """Settings, a question of PhotoCraft's, the card itself, a step of the lesson."""
        self.ready()
        lesson, run = self.keeper.lesson, first_lesson.Run(first_lesson.sample().tasks[0])
        for what, begins, ends in (("another card", lambda: self.ws.panel("settings"), lambda: self.ws.panel(None)),
                                   ("PhotoCraft asks", lambda: setattr(self.setup.scene, "dialog", True), lambda: setattr(self.setup.scene, "dialog", False)),
                                   ("a step", lambda: setattr(lesson, "run", run), lambda: setattr(lesson, "run", None)),
                                   ("the sample is on its way", lambda: setattr(lesson, "opening", True), lambda: setattr(lesson, "opening", False)),
                                   ("the card", lambda: setattr(self.keeper, "view", self.setup.view() or w.S["own"]), lambda: setattr(self.keeper, "view", None))):
            with self.subTest(what):
                begins()
                self.keeper.words = [w.ONCE["small"]]
                self.keeper._tell()
                self.assertIsNone(self.ws.toast)
                ends()
                self.keeper._tell()
                self.assertEqual(self.words(self.ws.toast), [FIRST])
                self.ws._drop("toast")

    def test_whoever_was_away_reads_it_once(self):
        """An hour behind another program, and all of it has come: one notice says so, not five in a row."""
        self.ready()
        self.tether.front.return_value = ""
        self.first_part()
        self.assertEqual(self.keeper.words, [w.ONCE["small"]])
        for model in ALL[1:]:
            self.model(model)
            self.setup.tried(model, OK)
            self.settle()
        self.assertEqual(self.keeper.words, [w.ONCE["all"]])
        self.tether.front.return_value = "photocraft"
        self.settle()
        self.assertEqual(self.words(self.ws.toast), [w.ONCE["all"]])
        self.ws._drop("toast")
        self.settle(2.0)
        self.assertIsNone(self.ws.toast)

    def test_two_parts_one_after_the_other(self):
        self.ready()
        self.tether.front.return_value = ""
        self.first_part()
        self.model(ALL[1])
        self.setup.tried(ALL[1], OK)
        self.settle()
        self.tether.front.return_value = "photocraft"
        for key in ("small", "people"):
            self.settle()
            self.assertEqual(self.words(self.ws.toast), [w.ONCE[key]])
            self.ws._drop("toast")

    def test_the_ai_comes_while_a_patch_waits(self):
        """"+ More" tries the same spot: that is said beside the results, and only while there are any."""
        self.ready()
        self.job = job(1, variations=["a"], variationLabels=["Local"])
        self.service.layers = ["a"]
        with patch("roodini_photocraft.canvas_results.results", return_value=lambda: None):
            self.settle()
            self.assertTrue(self.setup.scene.patched)
            self.first_part()
            self.assertEqual(self.words(self.ws.toast), [w.ONCE["more"]])
            # Somebody discarded them, read on, and looked for a + More that was not there.
            self.service.layers, self.job = [], job(1, ended="discarded", variations=[])
            self.settle()
            self.assertIsNone(self.ws.toast)
        self.keeper.words = [w.ONCE["more"]]
        self.settle()
        self.assertEqual(self.words(self.ws.toast), [FIRST])

    def test_the_first_part_comes_while_a_patch_of_something_large_waits(self):
        """It said "Press + More" beside an amber line that promised something better in three minutes. The part for large things is meant."""
        self.ready()
        self.job = job(1, variations=["a"], variationLabels=["Local"])
        self.service.layers, self.service.results_wait_for_people.return_value = ["a"], True
        with patch("roodini_photocraft.canvas_results.results", return_value=lambda: None):
            self.settle()
            self.first_part()
            self.settle()
            self.assertEqual(self.words(self.ws.toast), [FIRST])

    def test_a_trouble_that_was_closed(self):
        self.ready()
        self.driver = (566, 14)
        self.fails(ENGINE, "driver")
        self.setup.look()
        self.settle()
        self.assertEqual(self.shown(), "driver")
        with patch.object(self.ws, "notice") as said:
            self.tap("later")
            self.settle()
        said.assert_called_once_with(w.ONCE["needs"], tone="warn")

    def test_the_card_of_another_computer_comes_after_the_first_removal(self):
        """Chosen in the window before PhotoCraft: its address is still to be asked for."""
        self.come()
        self.setup.wish = None
        self.setup._go_another_way("computer")
        self.setup.wish.once.remove("address")
        self.setup.look()
        with patch.object(self.ws, "panel") as opened:
            self.settle()
            opened.assert_not_called()
            self.assertEqual(self.shown(), "sky.paint")
            self.the_balloon()
            opened.assert_called_once_with("engine")

    def test_a_notice_makes_way_for_the_line_below_it(self):
        """The line above the bar comes where a notice stands. When Windows raises a window it tells Tk the place it has, and Tk forgets
        where it was just sent: raised after it was moved, the notice stayed and lay over the line."""
        self.come()
        self.tap("close")
        self.editor.tab("IMG_1.JPG", "Pictures/IMG_1.JPG")
        self.ws.notice("PhotoCraft could not open letter.jpg. Please choose another photo.")
        self.settle()
        toast, before, done = self.ws.toast, self.ws.toast.point, []
        self.ws.told = canvas_say.told(w.OWN_FIRST, tool="remove", serial=0)
        with patch.object(toast.window, "lift", side_effect=lambda: done.append("raised")), \
                patch.object(toast, "place", side_effect=lambda point: (done.append("moved"), canvas_card.Card.place(toast, point))):
            self.settle()
        self.assertEqual(done, ["raised", "moved"])
        self.assertNotEqual(toast.point, before)


class WhenItGoesOn(InPhotoCraft):
    """The person begins by itself, but never into something else."""

    def waiting(self):
        self.begin()
        self.the_balloon()
        self.assertEqual(self.shown(), "waiting")
        self.first_part()

    def test_when_the_hand_rests(self):
        self.waiting()
        self.settle(guide_card.STILL - 1)
        self.assertEqual(self.shown(), "waiting")
        self.settle(2.0)
        self.assertEqual(self.shown(), "person.paint")

    def test_at_once_when_she_has_only_waited_for_it(self):
        self.begin()
        self.the_balloon()
        self.settle(60.0)
        self.assertEqual(self.shown(), "waiting")
        self.first_part()
        self.settle()
        self.assertEqual(self.shown(), "person.paint")

    def test_not_while_she_works_or_writes(self):
        self.waiting()
        for n in range(8):
            self.editor.front["selection"] = [n, 700, 50, 50]
            self.settle(1.0)
        self.assertEqual(self.shown(), "waiting")
        self.ws.navigate("generate")
        self.ws.drafts["generate"].set("a lighthouse at dusk")
        self.settle(guide_card.STILL + 2)
        self.assertEqual((self.shown(), self.ws.mode), ("waiting", "generate"))
        self.ws.drafts["generate"].set("")
        self.settle(guide_card.STILL + 2)
        self.assertEqual((self.shown(), self.ws.mode), ("person.paint", "remove"))

    def test_not_under_her_hand(self):
        """The mouse button is down for a long stroke, or a menu of PhotoCraft's is open."""
        self.waiting()
        look = self.editor.snapshot
        for what, begins, ends in (("a stroke", lambda: setattr(self.tether.down, "return_value", True), lambda: setattr(self.tether.down, "return_value", False)),
                                   ("a menu", lambda: setattr(self.bar.watcher.snapshot, "side_effect", lambda: {**look(), "menuOpen": True}),
                                    lambda: setattr(self.bar.watcher.snapshot, "side_effect", look))):
            with self.subTest(what):
                begins()
                self.settle(guide_card.STILL + 2)
                self.assertEqual(self.shown(), "waiting")
                ends()
                self.settle(1.0)
                self.assertEqual(self.shown(), "waiting", "and a moment longer")
        self.settle(guide_card.STILL)
        self.assertEqual(self.shown(), "person.paint")

    def test_a_transform_is_asked_about_now_and_then(self):
        """Set it up, in the middle of one: the sample comes when it is over. PhotoCraft is not asked at every look until then."""
        self.editor.tab("Portrait.psd", "Pictures/Portrait.psd")
        self.editor.transforms = True
        self.come()
        with patch.object(self.keeper.lesson, "_set_out", wraps=self.keeper.lesson._set_out) as tried:
            self.tap("start")
            self.settle(10.0)
            self.assertIn(tried.call_count, (3, 4))
        self.assertEqual((self.words(self.ws.toast), self.shown()), ([first_lesson.UNFINISHED], ""))
        self.editor.transforms = False
        self.settle(first_lesson.LATER + 1)
        self.assertEqual(self.shown(), "sky.paint")

    def test_not_over_a_photo_of_her_own(self):
        self.begin()
        self.the_balloon()
        self.editor.tab("IMG_1.JPG", "Pictures/IMG_1.JPG")
        self.first_part()
        self.settle(guide_card.STILL + 2)
        self.assertEqual((self.shown(), self.editor.front["name"]), ("", "IMG_1.JPG"))

    def test_not_while_she_chooses_one(self):
        """The first part arrives while Windows' file window is open, or while a large photo is still on its way from a stick: the
        lesson with the person would open the sample in front of what she has just chosen."""
        self.begin()
        self.the_balloon()
        self.settle(1.0)
        on_its_way = threading.Event()

        def open_photo(path, _lock):
            on_its_way.wait(10)
            self.editor.tab(path.name, f"Pictures/{path.name}")

        def ask(**_k):
            card = self.ws.guide
            self.first_part()
            self.settle(guide_card.STILL + 2)
            with patch.object(self.setup, "view", return_value=None):
                self.pump(0.2)
            self.assertEqual((self.keeper.lesson.run, self.ws.guide), (None, card), "the window hangs on it")
            return "D:/IMG_1.JPG"

        self.service.bridge.open_photo.side_effect = open_photo
        with patch("tkinter.filedialog.askopenfilename", side_effect=ask):
            self.keeper.lesson.own_photo()
        self.pump(0.5)
        self.assertEqual((self.shown(), self.keeper.lesson.run), ("waiting", None))
        on_its_way.set()
        self.settle(guide_card.STILL + 2)
        self.assertEqual((self.shown(), [x["name"] for x in self.editor.tabs]), ("", ["IMG_1.JPG"]))

    def test_a_job_that_begins_in_the_same_moment(self):
        """Her press on Edit comes while the lesson with the person is about to begin: it waits, and comes after the results."""
        self.waiting()
        self.editor.front["history"].append("Brush Tool")  # she has painted into the sample herself, so another one would be opened
        opened, begin = self.service.bridge.open_sample.call_count, self.keeper.lesson.open

        def at_once(task):
            with self.service._operation_lock:
                begin(task)
                self.job = job(2, "running", tool="fill", variations=[])

        with patch.object(self.keeper.lesson, "open", at_once):
            self.settle(guide_card.STILL + 1)
        self.assertEqual((self.service.bridge.open_sample.call_count, self.keeper.lesson.run, self.shown()), (opened, None, ""))
        self.job = job(2, tool="fill", ended="discarded", variations=[])
        self.settle(guide_card.STILL + 1)
        self.assertEqual((self.service.bridge.open_sample.call_count, self.shown()), (opened + 1, "person.paint"))

    def test_an_artist_goes_back_to_work(self):
        """Show me a removal, and then a picture of their own again. When the test of the small part is over, the lesson does not come after them."""
        self.engine()
        self.model(SMALL)
        self.app.expect_engine(self.place)
        self.editor.tab("Portrait.psd", "Pictures/Portrait.psd")
        self.come()
        guide_card.open_card(self.ws)
        self.settle()
        self.tap("demo")
        self.the_balloon()
        self.assertTrue(self.keeper.lesson.whole)
        self.editor.run("document.activate", document=0)
        self.setup.tried(SMALL, OK)
        self.settle(guide_card.STILL + 2)
        self.assertEqual((self.editor.front["name"], self.shown(), self.keeper.lesson.run), ("Portrait.psd", "", None))
        self.editor.run("document.activate", document=1)
        self.settle(guide_card.STILL + 2)
        self.assertEqual((self.shown(), self.keeper.lesson.run), ("", None), "it was over when they went")

    def test_a_removal_shown_to_an_artist(self):
        """Who has skipped everything, or came before the setup: the person follows the balloon there too."""
        self.engine()
        self.model(SMALL)
        self.app.expect_engine(self.place)
        self.come()
        guide_card.open_card(self.ws)
        self.settle()
        self.tap("demo")
        self.assertEqual((self.shown(), self.setup.wish.hidden, self.setup.opened), ("sky.paint", True, False))
        self.the_balloon()
        self.assertEqual(self.shown(), "")
        self.setup.tried(SMALL, OK)
        self.settle(guide_card.STILL + 1)
        self.assertEqual(self.shown(), "person.paint")
        self.paint(around(PERSON["box"]))
        self.run_job(2)
        self.settle(3.0)
        self.assertEqual((self.shown(), self.keeper.lesson.whole), ("", False))

    def test_the_next_evening(self):
        """PhotoCraft was closed in the middle of the balloon."""
        self.begin()
        self.setup.leave()
        self.settle_nothing()
        self.setup = self.service.setup = self.make()
        self.editor.tabs[:], self.editor.active, self.editor.dialog = [], None, True
        opened = self.service.bridge.open_sample.call_count
        self.bar.watcher.snapshot.side_effect = lambda: {"connected": False, "waiting": True}
        self.come()
        for why in ("PhotoCraft does not answer yet", "PhotoCraft asks something first"):
            self.settle(3.0)
            self.assertEqual((self.shown(), self.service.bridge.open_sample.call_count), ("", opened), why)
            self.bar.watcher.snapshot.side_effect = self.editor.snapshot
        self.editor.dialog = False
        self.settle(1.0)
        self.assertEqual((self.shown(), self.editor.front["name"]), ("sky.paint", "Beach walk.png"))

    def settle_nothing(self):
        self.ws._drop("guide")

    def test_the_sample_cannot_be_opened(self):
        self.service.bridge.open_sample.side_effect = OSError("no")
        self.come()
        self.tap("start")
        self.settle(1.0)
        self.assertEqual((self.shown(), self.setup.scene.sample), ("waiting", False))


if __name__ == "__main__":
    unittest.main()
