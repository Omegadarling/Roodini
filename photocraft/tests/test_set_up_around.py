# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Everything around the setup's card: the Computer bar with its menu, the row in Settings, what the tools' cards say of a part that
is still missing, Manage models, the page in the browser, and the note under a large removal.

The toolbars are the real ones, withdrawn, on a stand-in service. The page, the models and the note run on the real App, setup and
service of ``test_try_out.Evening``, in a throw-away folder; the page's own code is in test_set_up_page.py."""

import json
import re
import sys
import time
import tkinter as tk
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_r4_engine as engine  # noqa: E402
import test_r4_start as start  # noqa: E402
import test_setup_run as world  # noqa: E402
import test_try_out as evening  # noqa: E402
from PIL import Image  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_bar,
    canvas_dropdown,
    canvas_engine,
    canvas_results,
    canvas_say,
    canvas_start,
    canvas_tools,
    engine_link,
    guide_card,
    outcome,
    service,
    ui,
    web,
)
from roodini_photocraft import setup_words as w  # noqa: E402
from roodini_photocraft.howto import hint  # noqa: E402

from roodini.backend import BackendError, BackendUnavailable  # noqa: E402
from roodini.config import Settings  # noqa: E402
from roodini.hardware import Hardware  # noqa: E402
from roodini.setup_plan import GB  # noqa: E402
from roodini.setup_state import ENGINE, Wish  # noqa: E402

SMALL, PEOPLE, SELECT, CHANGE = world.ALL
LAMA, PAINTS = [(SMALL, "LaMa")], [(CHANGE, "DreamShaper 8")]
SOON = "about 12 minutes"
LINES = {"getting": "setting up · 41%", "paused": "paused · 41%", "stuck": "waiting · 41%", "needs": "needs you"}
NOT_THERE = engine_link.OWN_SENTENCES[engine_link.NOT_INSTALLED]


def setup_at(line="", **wish):
    """The setup as the cards ask it: ``line`` is what it says in the Computer bar, ``wish`` what was asked for (nothing: nobody has
    ever pressed "Set it up")."""
    setup = start.newcomer()
    setup.bar_line.return_value = line
    setup.size.side_effect = {"small": "0.2 GB", "people": "6.5 GB", "select": "4.6 GB", "change": "2.0 GB"}.get
    setup.until.side_effect = lambda _part: SOON
    if wish:
        setup.wish = Wish(**{"made": 1.0, "way": "here", "engine_dir": "x", "models": list(world.ALL), "got": {ENGINE: 2.0, SMALL: 3.0}, **wish})
    return setup


def service_with(setup, engine_says=""):
    app = SimpleNamespace(settings=Settings(remote_fibo=False))
    return SimpleNamespace(engine=engine_says, app=app, app_for=lambda _mode: app, setup=setup)


class TheComputerBar(unittest.TestCase):
    FACTS = ({"comfy_ok": False}, {"comfy_ok": True, "rows": start.rows(), "models": {}},
             {"comfy_ok": True, "rows": start.rows(lama_big=True), "models": {"remove": LAMA}}, {})

    def test_while_it_is_set_up_the_bar_says_how_far_it_is(self):
        """Calmly, and in amber only when it needs her. What a tool can do right now stays as it is."""
        for facts in self.FACTS:
            for mode in ("edit", "remove", "generate"):
                plain = engine_link.tool_state(service_with(start.newcomer()), mode, facts)
                for key, line in LINES.items():
                    with self.subTest(facts=facts, mode=mode, key=key):
                        now = engine_link.tool_state(service_with(setup_at(line)), mode, facts)
                        tone = engine_link.NOT_ANSWERING if key == "needs" else engine_link.STARTING
                        self.assertEqual(now, replace(plain, words=line, sentence=engine_link.SETTING_UP[key], tone=tone, setup=key))
                        self.assertEqual((now.state, now.live), (plain.state, plain.live))

    def test_an_engine_that_roodini_may_not_start_is_said_too(self):
        """Else a tool whose part is here would wait for the setup, which has nothing to do with it."""
        facts = {"comfy_ok": True, "rows": start.rows(lama_big=True), "models": {"remove": LAMA}, "running": False}
        now = engine_link.tool_state(service_with(setup_at(LINES["getting"])), "remove", facts)
        self.assertEqual((now.words, now.live), (LINES["getting"], False))
        self.assertEqual(now.sentence, f"{engine_link.SETTING_UP['getting']} {engine_link.OWN_SENTENCES[engine_link.NOT_RUNNING]}")

    def test_every_line_the_setup_says_is_known(self):
        for key, words in w.BAR.items():
            line = words.format(percent="7%")
            self.assertEqual(engine_link.setting_up(setup_at(line)), key if key != "ready" else "")
        self.assertEqual(set(engine_link.SETTING_UP), set(canvas_start.CLICK_SETUP))

    def test_nothing_new_for_an_artist_who_does_not_set_anything_up(self):
        for facts in self.FACTS:
            old = engine_link.tool_state(service_with(None), "edit", facts)
            self.assertEqual(engine_link.tool_state(service_with(setup_at()), "edit", facts), old)
            self.assertEqual((old.tone, old.setup), ("", ""))

    def test_another_computer_and_selects_own_engine_keep_their_words(self):
        here = service_with(setup_at(LINES["needs"]))
        for app in (SimpleNamespace(settings=Settings(remote_fibo=False), selection_helper=True),
                    SimpleNamespace(settings=Settings(remote_fibo=True, fibo_source="studio"), source_label=lambda: "Studio")):
            here.app_for = lambda _mode, app=app: app
            with self.subTest(app=app):
                now = engine_link.tool_state(here, "select", {"comfy_ok": True})
                self.assertEqual((now.tone, now.setup), ("", ""))
                self.assertNotEqual(now.words, LINES["needs"])

    def test_a_job_while_the_engine_is_put_in_place(self):
        """The core names the folder. She knows of none, and what she wants to know is when."""
        app = SimpleNamespace(settings=Settings(remote_fibo=False))
        err = BackendUnavailable("The AI engine in 'C:\\Users\\Rosa\\ComfyUI_windows_portable' is still being put in place.")
        told = outcome.explain(err, tool="remove", app=app)
        self.assertEqual((told.text, told.actions), (outcome.ENGINE_COMES, ()))

    def test_its_sentences_are_as_plain_as_the_setups(self):
        texts = [*engine_link.SETTING_UP.values(), canvas_start.LOADS_IT, *canvas_start.CLICK_SETUP.values(), hint("setup.open"), hint("setup.go_on"), hint("setup.first"), outcome.ENGINE_COMES]
        for text in texts:
            for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
                self.assertLessEqual(len(sentence.split()), 24, sentence)
            self.assertNotRegex(text, r"ComfyUI|CUDA|GPU|VRAM|model|node|queue|cache")
        # The setup's own card has the first of these buttons too, and says the same of it.
        self.assertEqual((hint("setup.first"), hint("setup.first").title), (w.HINT["first"], w.LATER[1]))
        self.assertEqual((hint("setup.go_on").title, hint("setup.open").title), (w.S["paused"].main[1], w.HOME))


class Toolbars(unittest.TestCase):
    """The real toolbars on this computer's own engine, on which nothing is there yet."""

    def setUp(self):
        start.WorkspaceTests.setUp(self)
        self.bar.root.report_callback_exception = lambda _type, error, _tb: self.errors.append(error)
        self.errors = []
        self.opened = []
        for patcher in (patch.object(guide_card, "open_card", lambda ws, page="": self.opened.append(ws)), patch.object(self.ws, "notice")):
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        self.assertEqual(self.errors, [])
        start.WorkspaceTests.tearDown(self)

    def there(self, *models, **facts):
        """What the toolbars find: the engine with these models of the setup."""
        kinds = {SMALL: ("remove",), PEOPLE: ("remove",), CHANGE: ("fill", "expand", "txt2img")}
        offered = {}
        for model in models:
            for kind in kinds.get(model, ()):
                offered.setdefault(kind, []).append((model, model))
        self.facts.clear()
        rows = start.rows(lama_big=SMALL in models, dreamshaper_8_inpainting=CHANGE in models)
        self.facts.update({"comfy_ok": True, "rows": rows, "models": offered, "current": {}, "active": "", "source": "", **facts})

    def shown(self, body=None):
        """(the words, the buttons by their words) that are packed on a card."""
        body = body or self.ws.main.body

        def packed(widget):
            return widget is body or (bool(widget.winfo_manager()) and packed(widget.master))

        found = [x for x in self.fixture._widgets(body, (tk.Label, tk.Button)) if packed(x)]
        return ([" ".join(x.cget("text").split()) for x in found if isinstance(x, tk.Label)],
                {" ".join(x.cget("text").split()): x for x in found if isinstance(x, tk.Button)})

    def open(self, tool):
        self.ws.navigate(tool)
        self.bar._fill_models()
        return self.look()

    def look(self):
        """The next look of the toolbars."""
        self.bar._fill_models()
        self.ws.sync()
        self.ws.main.refresh()
        return self.shown()


class TheMenuAndTheSettings(Toolbars):
    def menu(self):
        menu = tk.Menu(self.bar.root, tearoff=False)
        self.addCleanup(menu.destroy)
        canvas_engine.engine_menu(self.ws, menu, lambda fn: fn)
        return menu, [menu.entrycget(i, "label") for i in range(menu.index("end") + 1) if menu.type(i) != "separator"]

    def settings(self):
        self.ws.panel("settings")
        buttons = [" ".join(b.cget("text").split()) for b in self.fixture._widgets(self.ws.side.body, tk.Button)]
        side = self.ws.side
        return side, buttons

    def test_settings_have_one_new_row_and_it_comes_first(self):
        self.there(SMALL, CHANGE)
        side, before = self.settings()
        side.close()
        self.service.setup = setup_at()
        side, after = self.settings()
        self.assertEqual([t for t in after if t != w.MENU], before)
        self.assertEqual(after.index(w.MENU) + 1, after.index("Computer ›"))
        button = next(b for b in self.fixture._widgets(side.body, tk.Button) if b.cget("text") == w.MENU)
        self.assertEqual(ui.tip_of(button), hint("setup.open"))
        button.invoke()
        self.assertEqual(self.opened, [self.ws])
        self.assertIsNone(self.ws.side, "the setup's card waits while another one is open")

    def everything(self):
        """What can be read in Settings, in the Computer bar's menu and on the cards."""
        side, buttons = self.settings()
        side.close()
        return buttons, self.menu()[1], {tool: self.words_of(tool) for tool in ("fill", "generate", "expand")}

    def test_an_artist_whose_tools_work_on_another_computer_sees_nothing_new(self):
        self.facts.clear()
        self.facts.update(comfy_ok=True, rows=[], models={}, source="", remote=True)
        with self.subTest("the whole profile works there"):
            self.service.app.settings.remote_fibo = True
            self.service.setup = None
            before = self.everything()
            self.service.setup = setup_at()
            self.service.setup.offered = False
            self.assertEqual(self.everything(), before)
        with self.subTest("another computer was chosen for every tool"):
            self.service.app.settings.remote_fibo = False
            there = SimpleNamespace(settings=Settings(remote_fibo=True, fibo_source="studio"), source_label=lambda: "Studio")
            self.service.app_for.side_effect = lambda _mode: there
            self.service.setup = None
            before = self.everything()
            self.service.setup = setup_at()
            self.assertEqual(self.everything(), before)
            self.service.setup = setup_at(way="computer", models=[])  # chosen in the setup, which can be changed there again
            self.assertIn(w.MENU, self.settings()[1])
        self.assertEqual(self.opened, [])

    def words_of(self, tool):
        labels, buttons = self.open(tool)
        return labels, sorted(buttons), str(buttons.get("Run edit", buttons.get("Generate", next(iter(buttons.values()))))["state"])

    def test_an_artist_with_an_engine_and_models_sees_nothing_else(self):
        """Not in the Computer bar, not in its menu, and not on a card."""
        for models in ((SMALL, CHANGE), (SMALL, PEOPLE, CHANGE)):
            with self.subTest(models=models):
                self.there(*models)
                seen = []
                for setup in (None, setup_at()):
                    self.service.setup = setup
                    self.ws.navigate("remove")
                    self.ws.sync()
                    seen.append((self.menu()[1], self.ws.strips["engine"].state,
                                 {tool: self.words_of(tool) for tool in ("fill", "generate", "expand")}))
                self.assertEqual(*seen)

    def test_lama_alone_cannot_do_an_edit(self):
        """0.57: it ignores what is written and only removes, so Edit does not list it, says what is missing, and has the
        way to the setup."""
        self.there(SMALL)
        for setup in (None, setup_at()):
            with self.subTest(setup=setup is not None):
                self.service.setup = setup
                labels, buttons, state = self.words_of("fill")
                self.assertEqual(state, "disabled")
                self.assertTrue(any("No model for this tool is installed yet" in " ".join(line.split()) for line in labels), labels)
                self.assertEqual(w.MENU in buttons, setup is not None)

    def test_the_menu_begins_with_the_way_to_the_setup(self):
        ways = {"no engine": dict(facts={"comfy_ok": False}, setup=setup_at()), "no model": dict(facts={}, setup=setup_at()),
                "it is under way": dict(facts={"models": {"remove": LAMA}}, setup=setup_at(LINES["getting"], lesson={})),
                "it is over": dict(facts={"models": {"remove": LAMA, "fill": PAINTS}}, setup=setup_at(finished=5.0))}
        for name, way in ways.items():
            with self.subTest(name):
                self.there(**way["facts"])
                self.service.setup, self.opened[:] = way["setup"], []
                menu, labels = self.menu()
                self.assertEqual(labels[0], w.MENU)
                self.assertEqual(labels.count(w.MENU), 1)
                menu.invoke(0)
                self.assertEqual(self.opened, [self.ws])

    def test_help_says_how_to_get_rid_of_all_of_it(self):
        """It stood in the guide alone, which he opened to find out."""
        self.ws.panel("help")
        labels = " ".join(self.shown(self.ws.side.body)[0])
        self.assertIn("Uninstall Roodini for PhotoCraft", labels)
        self.assertRegex(labels, r"your photos and your settings stay\. The settings are in \S")

    def test_the_computer_bar_and_its_tooltip(self):
        self.there(SMALL)
        colours = {}
        for key, line in LINES.items():
            self.service.setup = setup_at(line, lesson={})
            self.ws.sync()
            state = self.ws.strips["engine"].state
            self.assertEqual((state.source, state.status), ("This computer", line))
            self.assertTrue(state.engine_tip.endswith(canvas_start.CLICK_SETUP[key]), state.engine_tip)
            self.assertIn(engine_link.SETTING_UP[key], state.engine_tip)
            colours[key] = state.engine_state
        self.assertEqual(colours, {"getting": engine_link.STARTING, "paused": engine_link.STARTING, "stuck": engine_link.STARTING,
                                   "needs": engine_link.NOT_ANSWERING})

    def test_the_engines_own_settings_stay_where_they_are(self):
        self.ws.panel("local_engine")
        self.assertEqual(self.ws.side_key, "local_engine")
        self.assertEqual(canvas_say.PANELS["setup"], "local_engine")

    def test_whoever_types_or_presses_something_here_is_at_work(self):
        """No test of a tool begins then (try_out)."""
        self.there(SMALL, CHANGE)
        self.ws.navigate("fill")
        self.assertIn("_hands_on", self.bar.root.bind_all("<KeyPress>"))  # a test has no window with the keyboard
        pressed = str(self.ws.main.window)  # its path, as ".!toplevel12"
        for name, setups, counts in (("no card of the setup", "", True), ("another window than the setup's", pressed[:-1], True),
                                     ("Try again on the setup's card, which is to come at once", pressed, False)):
            with self.subTest(name), patch.object(self.ws, "guide", SimpleNamespace(window=setups) if setups else None):
                self.service.hands_on = 0.0
                self.ws.main.body.event_generate("<ButtonPress-1>")
                self.assertEqual(time.monotonic() - self.service.hands_on < 5.0, counts)

    def test_the_service_can_open_the_card_from_any_thread(self):
        """An engine that does not start for a job of the person's own (Service._job)."""
        with patch.object(self.bar, "call_soon") as soon:
            self.service.show_setup()
        fn, *args = soon.call_args.args
        fn(*args)
        self.assertEqual(self.opened, [self.ws])


class SomethingLargeTooEarly(Toolbars):
    """Two people took out a whole person while only the part for small things was there, got fog, and read afterwards that it "comes out
    much better from now on"."""

    def said(self, share, setup, **more):
        self.service.setup = setup
        self.bar.go.disabled = False
        pc = self.bar.watcher.snapshot.return_value
        with patch.object(canvas_bar, "selection_share", return_value=share):
            state = canvas_bar.describe(self.bar, {**pc, **more}, 4, False, "remove")
        return state.count, state.explanation, state.paid, state.can_remove

    def test_it_is_said_before_remove_is_pressed(self):
        self.there(SMALL)
        self.ws.navigate("remove")
        count, tip, amber, can = self.said(0.08, setup_at(LINES["getting"], lesson={}))
        self.assertEqual((count, amber, can), (f"Comes out better in {SOON}", True, True), "she may go on all the same")
        self.assertIn(f"will be here in {SOON}", tip)
        self.assertIn("press Remove it now", tip)
        count, tip, amber, can = self.said(0.08, setup_at(LINES["paused"], lesson={}))
        self.assertEqual((count, amber, can), (w.BETTER_LATER, True, True))
        self.assertIn(engine_link.SETTING_UP["paused"], tip)

    def test_and_only_then(self):
        self.there(SMALL)
        self.ws.navigate("remove")
        for name, share, setup in (("something small", 0.002, setup_at(LINES["getting"], lesson={})),
                                   ("nobody has asked for that part", 0.08, setup_at()),
                                   ("it is here", 0.08, setup_at(LINES["getting"], got={ENGINE: 2.0, SMALL: 3.0, PEOPLE: 4.0})), ("no setup", 0.08, None)):
            with self.subTest(name):
                count, _tip, amber, _can = self.said(share, setup)
                self.assertNotIn("better", count)
                self.assertFalse(amber)

    def test_before_any_part_is_here_a_small_thing_need_not_wait_for_the_large_one(self):
        """"This is large" stood in the hint of a bird in the sky, as long as nothing at all was there."""
        self.there()
        self.ws.navigate("remove")
        nothing = {"got": {}, "lesson": {}}
        with patch.object(canvas_bar, "_waits", return_value=None):
            self.assertEqual(self.said(0.08, setup_at(LINES["getting"], **nothing))[0], f"Comes out better in {SOON}")
            self.assertNotIn("better", self.said(0.002, setup_at(LINES["getting"], **nothing))[0])


class WhatAToolIsMissing(Toolbars):
    """"This needs one more part" on the cards of Edit, Generate and Expand, above the row with their button."""

    RUN = {"fill": "Run edit", "generate": "Generate", "expand": "Expand"}
    WORDS = w.LATER[0].format(size="2.0 GB", soon=SOON)

    def runs(self, tool, buttons):
        return str(buttons[self.RUN[tool]]["state"]) != "disabled"

    def test_the_part_is_on_its_way(self):
        for tool in self.RUN:
            with self.subTest(tool):
                self.there(SMALL)  # Edit lists LaMa: with it alone "a red door" would paint nothing
                self.service.setup = setup = setup_at(LINES["getting"], lesson={})
                labels, buttons = self.open(tool)
                self.assertEqual(labels.count(self.WORDS), 1, labels)
                shown = list(start.standing(self.ws.main.body))
                self.assertLess(shown.index(self.WORDS), shown.index(self.RUN[tool]), "above the grey button")
                self.assertFalse(self.runs(tool, buttons))
                self.assertEqual(ui.tip_of(buttons[w.LATER[1]]), hint("setup.first"))
                buttons[w.LATER[1]].invoke()
                setup.act.assert_called_once_with("first", "change")
                setup.wish.first = CHANGE  # what the press has done
                labels, buttons = self.look()
                self.assertIn(self.WORDS, labels)
                self.assertNotIn(w.LATER[1], buttons)
                setup.wish.got[CHANGE] = time.time()  # it is here, only not in the toolbars' lists yet: LaMa would do the edit
                labels, buttons = self.look()
                self.assertIn("This needs one more part, 2.0 GB. It will be here in a moment.", labels)
                self.assertFalse(self.runs(tool, buttons))
                self.there(SMALL, CHANGE)  # its next look, and the tool works: nothing was started again
                labels, buttons = self.look()
                self.assertFalse([t for t in labels if "part" in t], labels)
                self.assertNotIn(canvas_start.NO_MODEL_HERE, labels)

    def test_enter_says_why_and_starts_nothing(self):
        for tool in ("fill", "generate"):
            self.there(SMALL)
            self.service.setup = setup_at(LINES["getting"], lesson={})
            self.open(tool)
            self.ws.notice.reset_mock()
            canvas_tools.run_from_prompt(self.ws)
            self.ws.notice.assert_called_once_with(self.WORDS)
        self.service.start.assert_not_called()

    def test_no_button_where_a_press_would_change_nothing(self):
        cases = {"it is loaded right now": dict(facts={"current": {"model_id": CHANGE}}, wish={}),
                 "it is next already": dict(facts={}, wish={"first": CHANGE}),
                 "it is the only one": dict(facts={}, wish={"got": {ENGINE: 1.0, SMALL: 1.0, PEOPLE: 1.0, SELECT: 1.0}}),
                 "the others were left out": dict(facts={}, wish={"left_out": [PEOPLE, SELECT]})}
        for name, case in cases.items():
            with self.subTest(name):
                self.there(SMALL, **case["facts"])
                self.service.setup = setup_at(LINES["getting"], **{"lesson": {}, **case["wish"]})
                labels, buttons = self.open("fill")
                self.assertIn(self.WORDS, labels)
                self.assertNotIn(w.LATER[1], buttons)
                self.assertFalse(self.runs("fill", buttons))

    def test_paused_waiting_and_in_trouble(self):
        for key, button in (("paused", "Go on"), ("stuck", w.MENU), ("needs", w.MENU)):
            for tool in self.RUN:
                with self.subTest(key=key, tool=tool):
                    self.there(SMALL)
                    self.opened.clear()
                    self.service.setup = setup = setup_at(LINES[key], lesson={})
                    labels, buttons = self.open(tool)
                    self.assertIn(f"This needs one more part, 2.0 GB. {engine_link.SETTING_UP[key]}", labels)
                    self.assertNotIn(w.LATER[1], buttons)
                    buttons[button].invoke()
                    self.assertEqual((setup.act.call_args_list == [(("go_on",),)], self.opened == [self.ws]), (key == "paused", key != "paused"))

    def test_without_a_wish_it_leads_to_the_card(self):
        for facts, words in (({"comfy_ok": False}, NOT_THERE), ({}, "No model is installed yet."),
                             ({"rows": start.rows(lama_big=True), "models": {"remove": LAMA}}, "No model for this tool is installed yet.")):
            for tool in ("generate", "expand"):
                with self.subTest(facts=facts, tool=tool):
                    self.there(**facts)
                    self.opened.clear()
                    self.service.setup = setup_at()
                    labels, buttons = self.open(tool)
                    self.assertEqual(labels.count(words), 1, labels)
                    self.assertFalse([t for t in labels if "Manage models" in t], "one line, and one way")
                    self.assertFalse(self.runs(tool, buttons))
                    buttons[w.MENU].invoke()
                    self.assertEqual(self.opened, [self.ws])

    def colour(self, words):
        return next(str(x.cget("fg")) for x in self.fixture._widgets(self.ws.main.body, tk.Label) if x.cget("text") == words)

    def test_it_is_amber_only_for_what_waits_for_her(self):
        """As the light beside the computer's name: a part that comes by itself is no trouble."""
        for line, tail, amber in (("getting", w.LATER[0].partition(". ")[2].format(soon=SOON), False), ("paused", engine_link.SETTING_UP["paused"], False),
                                  ("stuck", engine_link.SETTING_UP["stuck"], False), ("needs", engine_link.SETTING_UP["needs"], True)):
            self.there(SMALL)
            self.service.setup = setup_at(LINES[line], lesson={})
            for tool in self.RUN:
                with self.subTest(line, tool=tool):
                    self.open(tool)
                    self.assertEqual(self.colour(f"This needs one more part, 2.0 GB. {tail}"), canvas_tools.cw.WARN if amber else canvas_tools.cw.DIM)
        self.there(comfy_ok=False)
        self.service.setup = setup_at()
        self.open("generate")
        self.assertEqual(self.colour(NOT_THERE), canvas_tools.cw.WARN)

    def test_the_button_stays_while_the_time_changes(self):
        """The time is told anew every few seconds. A button made anew under the pointer would lose the press that has just begun."""
        for tool in (*self.RUN, "select"):
            with self.subTest(tool):
                self.there(SMALL, select_model=False, rows=[engine.select_row(engine.INT8)], engine_rows=start.rows(lama_big=True))
                self.service.setup = setup = setup_at(LINES["getting"], lesson={})
                part = {"select": ("select", "4.6 GB")}.get(tool, ("change", "2.0 GB"))
                before = self.open(tool)[1][w.LATER[1]]
                setup.until.side_effect = lambda _part: "about 4 minutes"
                labels, buttons = self.look()
                self.assertIn(w.LATER[0].format(size=part[1], soon="about 4 minutes"), labels)
                self.assertIs(buttons[w.LATER[1]], before)
                before.invoke()
                setup.act.assert_called_once_with("first", part[0])

    def test_where_paid_models_can_be_chosen_nothing_is_missing(self):
        """An artist without a model for Generate here, or without any engine, but with a service: "Choose a model" is what helps. Whoever
        waits for a part hears of it all the same, until such a model is picked."""
        self.service.cloud = SimpleNamespace(revision=1, choices=lambda _tool: [("cloud:fal:something", "Something · fal")], automatic=lambda _images: ())
        for tool, engine_here in (("generate", True), ("generate", False), ("expand", True), ("expand", False), ("fill", False)):
            with self.subTest(tool, engine_here=engine_here):
                self.there(*([SMALL] if engine_here else []), comfy_ok=engine_here)
                self.service.setup = None
                before = self.open(tool)
                self.service.setup = setup_at()
                after = self.look()
                self.assertEqual((before[0], sorted(before[1])), (after[0], sorted(after[1])))
                self.service.setup = setup_at(LINES["getting"], lesson={})
                self.assertIn(self.WORDS, self.look()[0])

    def test_a_removal_model_changes_nothing_of_what_edit_lacks(self):
        """0.57: hidden from Edit or not, it never was a model for it."""
        self.service.setup = setup_at()
        self.there(SMALL)
        shown = self.open("fill")
        self.service.app.settings.model_modes = {SMALL: ["remove"]}
        hidden = self.look()
        self.assertEqual((shown[0], sorted(shown[1])), (hidden[0], sorted(hidden[1])))
        self.assertIn(w.MENU, shown[1])
        self.service.app.settings.model_modes = {}

    def test_not_known_yet_is_not_missing(self):
        """Before the first look, and with what the last run knew."""
        self.service.setup = setup_at()
        for facts in ({}, {"comfy_ok": True, "cached": True, "rows": start.rows(), "models": {}}):
            self.facts.clear()
            self.facts.update(facts)
            _labels, buttons = self.open("generate")
            self.assertNotIn(w.MENU, buttons)

    def test_a_part_that_came_long_ago_and_is_gone_is_not_on_its_way(self):
        """Deleted by hand: Edit says what it always said, and not that it comes."""
        self.there(SMALL)
        self.service.setup = setup_at(got={ENGINE: 1.0, SMALL: 1.0, PEOPLE: 1.0, SELECT: 1.0, CHANGE: time.time() - 60})
        labels, _buttons = self.open("expand")
        self.assertIn("No model for this tool is installed yet.", labels)

    def test_a_paid_model_works_meanwhile(self):
        self.there(SMALL)
        self.service.setup = setup_at(LINES["getting"], lesson={})
        self.open("fill")
        self.assertIsNotNone(canvas_start.lacks(self.ws))
        with patch.object(self.bar, "_model", return_value="cloud:fal:something"):
            self.assertIsNone(canvas_start.lacks(self.ws))

    def test_a_tool_on_another_computer_has_nothing_to_wait_for(self):
        self.there(SMALL)
        self.service.setup = setup_at(LINES["needs"], lesson={})
        self.service.app_for.side_effect = lambda _mode: SimpleNamespace(settings=Settings(remote_fibo=True))
        self.assertIsNone(canvas_start.lacks(self.ws))

    def test_the_model_menu_leads_there_too(self):
        self.there()
        self.service.setup = setup_at()
        self.open("generate")
        menu = tk.Menu(self.bar.root, tearoff=False)
        self.addCleanup(menu.destroy)
        canvas_dropdown._models(self.ws, menu, lambda fn: fn)
        labels = [menu.entrycget(i, "label") for i in range(menu.index("end") + 1) if menu.type(i) != "separator"]
        self.assertEqual(labels, ["No models available", w.MENU, "Manage models…"])
        menu.invoke(labels.index(w.MENU) + 1)
        self.assertEqual(self.opened, [self.ws])

    def test_the_line_fits_on_the_smallest_cards(self):
        for rect in ((0, 0, 1920, 1080), (0, 0, 1000, 700)):
            self.fixture.tether.rect.return_value = rect
            for tool in self.RUN:
                self.there(SMALL)
                self.service.setup = None
                self.open(tool)
                self.bar.root.update_idletasks()
                room = self.ws.main.body.winfo_reqwidth()
                self.service.setup = setup_at(LINES["getting"], lesson={})
                self.look()
                self.bar.root.update_idletasks()
                self.assertLessEqual(self.ws.main.body.winfo_reqwidth(), room, (rect, tool))

    def test_the_line_follows_a_window_that_gets_narrower(self):
        """The card is not built anew for that: the words would run out under its edge."""
        self.there(SMALL)
        self.service.setup = setup_at(LINES["getting"], lesson={})
        self.open("fill")
        label = next(x for x in self.fixture._widgets(self.ws.main.body, tk.Label) if x.cget("text") == self.WORDS)
        room = {}
        for width in (900, 560, 900):
            self.ws.width = canvas_start.px(width)
            self.ws.main.refresh()
            room.setdefault(width, []).append(int(str(label.cget("wraplength"))))
        self.assertLessEqual(max(room[560]), canvas_start.px(560 - 74))
        self.assertEqual(len(set(room[900])), 1)
        self.assertGreater(min(room[900]), max(room[560]))


class SelectsPart(Toolbars):
    """The same for Select, on the line it had before."""

    def rows(self, **more):
        both = [engine.select_row(engine.INT8), engine.select_row(engine.BF16)]
        self.there(SMALL, rows=both, engine_rows=start.rows(lama_big=True) + both, **{"select_model": False, **more})

    def test_its_part_is_on_its_way(self):
        words = w.LATER[0].format(size="4.6 GB", soon=SOON)
        for known in (False, None):  # also where the toolbars cannot tell
            self.rows(select_model=known)
            self.service.setup = setup = setup_at(LINES["getting"], lesson={})
            self.ws.navigate("select")
            self.ws.sync()
            self.ws.main.refresh()
            labels, buttons = self.shown()
            self.assertIn(words, labels)
            self.assertNotIn(canvas_start.SELECT_NEEDS, labels)
            buttons[w.LATER[1]].invoke()
            setup.act.assert_called_once_with("first", "select")
        self.rows(select_model=True)
        self.ws.main.refresh()
        self.assertNotIn(words, self.shown()[0])

    def test_why_pick_stays_out(self):
        """The words a press on Pick gets, and nothing to say wherever Select can work."""
        there = {"comfy_ok": True, "rows": start.rows(lama_big=True), "models": {"remove": LAMA}}
        self.ws.setup = None
        for setup, facts, words in ((setup_at("x", got={ENGINE: 2.0}), {**there, "select_model": False}, w.LATER[0].format(size="4.6 GB", soon=SOON)),
                                    (setup_at(), {**there, "select_model": False}, canvas_start.SELECT_NEEDS),
                                    (setup_at(), {"comfy_ok": False, "models": {}}, NOT_THERE),
                                    (setup_at(), {**there, "select_model": True}, ""), (setup_at(), {**there, "select_model": None}, ""),
                                    (setup_at(), {}, "")):
            with self.subTest(words), patch.object(canvas_start, "setup_here", return_value=setup), \
                    patch.object(self.bar.refresher, "get", return_value=facts), patch.object(self.bar.tab, "get", return_value="select"):
                self.assertEqual(canvas_start.select_lacks(self.ws), words)
                with patch.object(canvas_start, "_own_engine", return_value=False):
                    self.assertEqual(canvas_start.select_lacks(self.ws), "")

    def test_somebody_without_a_wish_gets_the_model_with_one_press(self):
        """As before the setup, only that the setup loads it now: a lost line and a restart cost nothing."""
        self.rows()
        self.service.setup = setup = setup_at()
        self.ws.navigate("select")
        self.ws.sync()
        self.ws.main.refresh()
        _labels, buttons = self.shown()
        buttons["Get Select's model (2.7 GB)"].invoke()
        setup.act.assert_called_once_with("get", engine.INT8)
        self.service.app.queue_download.assert_not_called()


class ManageModels(evening.Evening):
    """Download, Stop and Remove of the parts that belong to the setup."""

    def test_each_of_them_tells_the_setup(self):
        self.wanted(SMALL)
        self.setup.wish.models = [SMALL, PEOPLE]
        with patch.object(self.app, "queue_download") as alone:
            self.assertEqual(self.svc.download(PEOPLE), [PEOPLE])
            self.key(self.setup)
            self.key(self.setup)  # the second look that finds it missing queues it
            alone.assert_not_called()
            self.assertEqual(self.queued(), [PEOPLE])
            self.svc.stop_download(PEOPLE)
            self.key(self.setup)
            self.assertEqual((self.queued(), self.setup.wish.left_out), ([], [PEOPLE]))
            self.svc.download(PEOPLE)
            self.key(self.setup)
            self.assertEqual(self.setup.wish.left_out, [])
            self.svc.download("mat-places512")
            alone.assert_called_once_with("mat-places512")
        with patch.object(self.app, "remove_model") as gone:
            self.svc.uninstall(SMALL)
        gone.assert_called_once_with(SMALL, None)
        self.key(self.setup)
        self.assertEqual(self.setup.wish.left_out, [SMALL], "it would come back by itself")

    def test_a_removal_that_was_stopped(self):
        """A part that was whole belongs to the setup again. Half a download does not begin again by itself."""
        self.wanted(SMALL)
        self.setup.wish.models, self.setup.wish.got[SMALL] = [SMALL, PEOPLE], 5.0
        for model, left_out in ((SMALL, []), (PEOPLE, [PEOPLE])):
            with self.subTest(model), patch.object(self.app, "remove_model"):
                self.svc.uninstall(model)
                self.key(self.setup)
                self.assertIn(model, self.setup.wish.left_out)
                task = self.base / "tasks" / "7-remove.json"
                task.parent.mkdir(exist_ok=True)
                task.write_text(json.dumps({"type": "remove", "model_id": model}), encoding="utf-8")
                self.assertEqual(self.svc.stop_download(model), [model])
                self.key(self.setup)
                self.assertEqual((self.setup.wish.left_out, task.exists()), (left_out, False))

    def test_an_artist_who_came_before_the_setup_has_no_wish_afterwards_either(self):
        self.everything(SMALL)
        self.app.settings.comfy_dir = str(self.comfy)
        self.setup.start(0)
        self.key(self.setup)
        with patch.object(self.app, "queue_download") as alone, patch.object(self.app, "remove_model"):
            self.svc.download(PEOPLE)
            self.svc.stop_download(PEOPLE)
            self.svc.uninstall(SMALL)
        alone.assert_called_once_with(PEOPLE)
        self.key(self.setup)
        self.assertEqual((self.setup.wish, self.stored()), (None, None))


class ThePage(evening.Evening):
    """What the page in the browser is told, and its one button. Without toolbars it is the only window the setup has."""

    def setUp(self):
        super().setUp()
        self.app.settings.comfy_dir = ""
        self.setup.ask_folder = Mock(side_effect=AssertionError("Windows' folder window has no place here"))
        self.setup.start(0)
        self.api = web.Api(self.svc)

    def said(self):
        """What the page gets at its next look, as it arrives there."""
        self.key(self.setup)
        self.svc.setup_progress()  # the look that opens it
        self.key(self.setup)
        with patch.object(self.svc, "photocraft", return_value={"connected": True}):
            state = json.loads(json.dumps(self.api.state("edit")))
        self.assertEqual(state["setup"], json.loads(json.dumps(self.svc.setup_progress())))
        return state["setup"]

    def press(self, action, part=""):
        self.assertEqual(self.api.post("/api/comfy/setup", {"action": action, "part": part}), {"ok": True})
        return self.said()

    def test_one_button_and_then_how_far_it_is(self):
        said = self.said()
        self.assertEqual((said["title"], said["button"], said["asks"], said["percent"]), ("Set up Roodini", ["start", "Set it up"], True, None))
        words = " ".join(text for text, _tone in said["lines"])
        self.assertIn(w.KIND["all"], words)
        self.assertIn("to download, about", words)
        self.assertEqual((self.queued(), self.stored()), ([], None), "not a byte before the press")
        said = self.press("start")
        self.assertEqual((said["title"], said["button"], said["asks"], said["percent"], said["amber"]), (w.HOME, ["pause", "Pause"], False, 0, False))
        said = self.press("pause")
        self.assertEqual((said["button"], self.stored().paused), (["go_on", "Go on"], True))
        self.assertFalse(self.stored().paused if self.press("go_on") is None else self.setup.wish.paused)
        self.everything(*self.setup.wish.models)
        self.assertIsNone(self.said())

    def test_a_trouble_has_its_title_its_text_and_what_helps(self):
        self.said()
        self.press("start")
        self.fails(ENGINE, "damaged", "a part cannot be opened")
        said = self.said()
        screen = w.S["damaged"]
        self.assertEqual((said["title"], said["button"], said["amber"]), (screen.title, list(screen.main), True))
        self.assertEqual([text for text, _tone in said["lines"]], [screen.lines[0]])
        self.press("redo", said["part"])
        self.assertEqual(self.queued()[0], ENGINE)
        self.assertIsNone(re.search(r"\{\w+\}", json.dumps(self.said())))

    def test_only_what_the_page_shows_can_be_pressed(self):
        self.said()
        for action in ("off_yes", "remove", "folder", "use", "computer", "paid", "close", "nonsense", "_do_start"):
            with self.subTest(action), self.assertRaises(ValueError):
                self.api.post("/api/comfy/setup", {"action": action})
        self.assertEqual((self.said()["title"], self.stored()), ("Set up Roodini", None))
        for name in service.ON_THE_PAGE:
            self.assertIn(name, web_actions())

    def test_beside_the_toolbars_the_card_keeps_it(self):
        """The person has closed the question there: the page does not open it behind her back, and leads to it."""
        self.svc.show_setup = Mock()
        self.key(self.setup)
        self.setup.act("close")
        self.assertEqual(self.key(self.setup), "")
        said = self.said()
        self.assertEqual((said["title"], said["lines"], said["button"]), (w.HOME, [[NOT_THERE, ""]], ["open", w.MENU]))
        self.assertFalse(self.setup.opened)
        self.api.post("/api/comfy/setup", {"action": "open"})
        self.svc.show_setup.assert_called_once_with()

    def test_beside_the_toolbars_a_setup_under_way_is_only_named(self):
        self.svc.show_setup = Mock()
        self.key(self.setup)
        self.setup.act("start")
        self.setup.scene.sample = False
        self.key(self.setup)
        said = self.said()
        self.assertEqual((said["title"], said["lines"], said["percent"]), (w.HOME, [[engine_link.SETTING_UP["getting"], ""]], 0))
        self.assertFalse(self.setup.opened)

    def test_an_artist_who_is_set_up_sees_nothing_new(self):
        self.everything(SMALL)
        self.app.settings.comfy_dir = str(self.comfy)
        self.assertIsNone(self.said())
        self.assertFalse(self.setup.opened)
        self.assertEqual(self.svc.comfy_preflight(), {})

    def test_nothing_of_it_on_another_computer(self):
        self.app.settings.remote_fibo = True
        self.assertIsNone(self.svc.setup_progress())
        for action in ("start", "open"):
            with self.assertRaises(BackendError):
                self.svc.setup_comfy(action)
        self.assertEqual(self.key(self.setup), "")

    def test_an_engine_that_is_stopped_there_stays_stopped(self):
        """As with the button in Settings: else the next test of a tool would start it again (test_try_out.py)."""
        with patch.object(self.svc, "stop_engine", return_value="Stopped"):
            self.assertEqual(self.api.post("/api/backend/stop", {}), {"message": "Stopped"})

    def test_the_question_can_be_read_without_pressing_anything(self):
        self.assertEqual(self.said(), json.loads(json.dumps(self.svc.comfy_preflight())))
        self.press("start")
        self.assertEqual(self.svc.comfy_preflight(), {})

    def test_the_light_beside_the_computers_name(self):
        self.said()
        self.press("start")
        with patch.object(self.svc, "photocraft", return_value={"connected": True}):
            told = self.api.state("edit")["computer"]
        self.assertEqual((told["state"], told["tone"], told["words"]), (engine_link.NOT_INSTALLED, engine_link.STARTING, "setting up · 0%"))


def web_actions():
    from roodini_photocraft.setup_run import ACTIONS

    return ACTIONS


class OneMorePart(evening.Evening):
    """"For something this large, one more part does better": for an artist who came before the setup, once."""

    def setUp(self):
        super().setUp()
        self.everything(SMALL)
        self.app.settings.comfy_dir = str(self.comfy)
        self.setup.start(0)
        self.key(self.setup)
        self.svc.hardware = Hardware(world.CARD, 8 * GB, 16 * GB, 100 * GB, "Windows 11", "nvml", 8.9, "nvidia")

    def ended(self, *, share=0.05, made_by=("LaMa",), app=None):
        """A removal has ended: how much of the picture was selected, and what made its results."""
        mask = Image.frombytes("L", (100, 100), bytes(255 if i < share * 10_000 else 0 for i in range(10_000)))
        image = SimpleNamespace(_snapshot=(None, None, mask))
        self.svc._better_part(image, app or self.app, [SimpleNamespace(label=label) for label in made_by])

    def note(self, removal=None, **more):
        """What it says, on a computer of which ``more`` is different."""
        self.svc.state.notes.clear()
        self.svc.state.notices.clear()
        with patch.multiple(self.svc, **{"hardware": self.svc.hardware, **more}):
            self.ended(**(removal or {}))
        self.setup.settle()
        return [(n["text"], n["level"]) for n in self.svc.state.snapshot()["notes"]]

    def test_it_comes_once(self):
        self.assertEqual(self.note(), [(w.BETTER[0].format(size=self.setup.size("people")), "done")])
        self.assertEqual(self.note(), [])
        self.assertIn("better", self.stored().once)
        self.assertEqual((self.key(self.setup), self.setup.bar_line(), self.setup.due()), ("", "", False), "and nothing else begins")

    def test_it_stands_before_what_was_removed_too(self):
        self.svc._noted("Its shadow or reflection was removed too.", "done")
        self.ended()
        texts = [text for text, _level in canvas_say.ordered(self.svc.state.snapshot()["notes"])]
        self.assertEqual(texts, [w.BETTER[0].format(size=self.setup.size("people")), "Its shadow or reflection was removed too."])

    def test_when_it_has_nothing_to_offer(self):
        card = self.svc.hardware
        cases = {
            "a small thing": dict(removal={"share": 0.009}),
            "a patch without AI": dict(removal={"made_by": ("Local",)}),
            "nothing came of it": dict(removal={"made_by": ()}),
            "another model did it": dict(removal={"made_by": ("LaMa", "Qwen")}),
            "nobody has asked the card yet": dict(hardware=None),
            "its memory could not be read": dict(hardware=replace(card, vram_bytes=None)),
            "a card with 6 GB": dict(hardware=replace(card, vram_bytes=6 * GB)),
            "no card": dict(hardware=replace(card, gpu_vendor="none", gpu_name=None, vram_bytes=None)),
            "8 GB of memory in the computer": dict(hardware=replace(card, ram_bytes=8 * GB)),
            "a full drive": dict(hardware=replace(card, disk_free_bytes=9 * GB)),
            "no setup": dict(setup=None),
        }
        for name, more in cases.items():
            with self.subTest(name):
                self.assertEqual(self.note(**more), [])
        with patch.object(self.app.settings, "extra_server_args", "--cpu"):
            self.assertEqual(self.note(), [])
        self.assertEqual(self.note(removal={"app": SimpleNamespace(settings=Settings(remote_fibo=True))}), [], "it ran on another computer")
        self.model(PEOPLE)  # it is there, only hidden from the list or passed over this time
        self.app.settings.hidden_models = [PEOPLE]
        self.assertEqual(self.note(), [])
        self.assertIsNone(self.stored(), "and it can still come")

    def test_whoever_has_used_the_setup_sees_it_there(self):
        self.setup.wish = Wish(made=1.0, models=[SMALL])
        self.assertEqual(self.note(), [])

    def test_it_never_spoils_a_finished_removal(self):
        for name in ("once", "size"):
            with patch.object(self.setup, name, side_effect=OSError("the drive is full")):
                self.assertEqual(self.note(), [])
        broken = Mock(spec=Hardware, gpu_vendor="nvidia", gpu_name="", vram_gb="odd", ram_gb=None, disk_free_bytes=None)
        self.assertEqual(self.note(hardware=broken), [])

    def test_a_warning_is_read_first(self):
        self.svc._noted("The shadow stayed.", "warn")
        self.ended()
        self.setup.settle()
        self.assertEqual(len(self.svc.state.notes), 1)
        self.assertEqual(len(self.note()), 1, "the next time")


class TheButtonUnderIt(Toolbars):
    TEXT = w.BETTER[0].format(size="6.5 GB")

    def test_get_it(self):
        self.service.setup = setup = setup_at()
        closed = Mock()
        line = canvas_say.Line(tk.Frame(self.bar.root), self.ws, panels=False, on_close=closed)
        line.show(canvas_say.told(self.TEXT, level="done", actions=canvas_say.answers(self.TEXT)))
        button = line.buttons["better"]
        self.assertEqual(button.cget("text").strip(), w.BETTER[1])
        self.assertEqual(ui.tip_of(button).title, "Get one more part")
        button.invoke()
        setup.act.assert_called_once_with("get", "people")
        self.ws.notice.assert_called_once_with(canvas_start.LOADS_IT, tone="ok")
        closed.assert_called_once_with()

    def test_no_other_note_has_it(self):
        for text in ("", "Made without AI.", outcome.ENGINE_STOPS, "For something else."):
            self.assertEqual(canvas_say.answers(text), ())

    def test_the_results_card_shows_it(self):
        review = canvas_results._Results.__new__(canvas_results._Results)
        shown = []
        review.closed, review.problem, review.notes, review.notes_closed = False, "", [("Two results.", "info"), (self.TEXT, "done")], False
        review.card, review.line = SimpleNamespace(ws=self.ws), SimpleNamespace(show=shown.append)
        with patch.object(canvas_say, "here", return_value=None):
            review.refresh_line()
        self.assertEqual((shown[0]["text"], shown[0]["actions"], [text for text, _level in shown[0]["more"]]), (self.TEXT, ("better",), ["Two results."]))


if __name__ == "__main__":
    unittest.main()
