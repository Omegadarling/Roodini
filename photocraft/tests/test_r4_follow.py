# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 4, follow-up: the open items of round 4's live check.

The Computer bar never says "ready" for Roodini's own engine with no model for the tool, or with ComfyUI stopped
where nothing starts it; the Expand card says when there is no model; a card as tall as the window stays off the tools'
row; the setup card has one bright button and no Stop without an engine; Manage models' empty Installed tab says so;
Select's two model sizes say how they differ; results are named in round 4's words while their labels stay the logs'
keys; the count's tooltip says what the number is. Stand-in services and withdrawn windows, no network."""

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

from roodini_photocraft import bar as bar_module  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_bar,
    canvas_engine,
    canvas_layout,
    canvas_results,
    canvas_say,
    canvas_start,
    canvas_strip,
    canvas_tools,
    engine_link,
    names,
    scale,
    ui,
)
from roodini_photocraft import service as service_module  # noqa: E402
from roodini_photocraft.edit_plan import AUTO_EDIT  # noqa: E402
from roodini_photocraft.howto import hint  # noqa: E402
from roodini_photocraft.removal_advice import TEXTURE_REMOVAL  # noqa: E402
from roodini_photocraft.service import TEXTURE_LABEL, JobState  # noqa: E402
from test_r4_start import newcomer, own_bar, rows  # noqa: E402

from roodini.config import Settings  # noqa: E402

try:
    import tkinter as tk
except ImportError:  # pragma: no cover - the Tk tests skip
    tk = None

LAMA = [("lama-big", "LaMa")]
FILL = [("dreamshaper-8-inpainting", "DreamShaper 8")]


def own_service(engine=""):
    app = SimpleNamespace(settings=Settings(remote_fibo=False))
    return SimpleNamespace(engine=engine, app_for=lambda _mode: app)


# 1. Between installed and ready ---------------------------------------------------------------------------------------


class OwnEngineStates(unittest.TestCase):
    """engine_link.tool_state for Roodini's own engine (live, round 4: "This computer · ready" with no model, and with
    ComfyUI not running while Start the AI engine with PhotoCraft was off; Select then failed with "not running")."""

    def state(self, mode, facts, engine=""):
        return engine_link.tool_state(own_service(engine), mode, facts)

    def test_no_model_at_all_is_not_ready_and_says_what_to_do(self):
        now = self.state("edit", {"comfy_ok": True, "rows": [], "models": {}})
        self.assertEqual((now.state, now.words, now.live), (engine_link.NO_MODELS, "no model yet", True))
        self.assertEqual(now.sentence, "The AI engine on this computer has no model yet. Get one in Settings > "
                                       "Manage models.")
        self.assertEqual(self.state("generate", {"comfy_ok": True, "models": {"fill": []}}).state,
                         engine_link.NO_MODELS)

    def test_a_model_for_another_tool_only(self):
        facts = {"comfy_ok": True, "models": {"remove": LAMA}}
        self.assertEqual(self.state("remove", facts).state, engine_link.READY)
        for tool in ("edit", "generate"):  # Edit's list has the models that paint only
            lacks = self.state(tool, facts)
            self.assertEqual((lacks.state, lacks.sentence), (engine_link.NO_MODELS, engine_link.OWN_NO_TOOL_MODEL))
        self.assertEqual(self.state("generate", {"comfy_ok": True, "models": {"txt2img": FILL}}).state,
                         engine_link.READY)

    def test_stopped_where_nothing_starts_it(self):
        facts = {"comfy_ok": True, "models": {"fill": FILL}, "running": False}
        now = self.state("edit", facts)
        self.assertEqual((now.state, now.words, now.live), (engine_link.NOT_RUNNING, "not running", False))
        self.assertEqual(now.sentence, "The AI engine on this computer is not running. Start ComfyUI, or let Roodini "
                                       "start it in Computer settings.")
        self.assertEqual(self.state("edit", facts, engine="ready").state, engine_link.NOT_RUNNING)  # stopped since
        self.assertEqual(self.state("edit", dict(facts, running=True)).state, engine_link.READY)
        # Select on this computer (Refresher.select_look keeps "running"): the bar says it before Select fails.
        select = {"comfy_ok": True, "models": {}, "rows": [], "running": False}
        self.assertEqual(self.state("select", select).state, engine_link.NOT_RUNNING)
        self.assertEqual(self.state("select", dict(select, running=True)).state, engine_link.READY)

    def test_the_engine_roodini_has_put_here_can_be_started(self):
        """Somebody had taken out the tick, and was told to start ComfyUI. The one of Roodini's is simply off, and a press starts it."""
        facts = {"comfy_ok": True, "models": {"fill": FILL}, "running": False, "startable": True}
        now = self.state("edit", facts)
        self.assertEqual((now.state, now.words, now.sentence, now.live, now.startable),
                         (engine_link.NOT_RUNNING, "AI is off", "The AI engine on this computer is off.", False, True))
        self.assertFalse(self.state("edit", dict(facts, startable=False)).startable, "one of their own is theirs to start")
        self.assertEqual(self.state("edit", facts, engine="starting").state, engine_link.STARTING)

    def test_ready_is_said_when_it_is_ready(self):
        """After an hour without work it was stopped. The bar said "ready", and the next run stood at 0% for half a minute."""
        facts = {"comfy_ok": True, "models": {"fill": FILL}, "resting": True}
        now = self.state("edit", facts, engine="ready")
        self.assertEqual((now.state, now.words, now.live), (engine_link.READY, "AI is resting", True))
        self.assertEqual(self.state("edit", dict(facts, resting=False), engine="ready").words, "ready")
        self.assertEqual(self.state("edit", facts, engine="starting").words, "AI is starting")

    def test_a_look_from_before_the_start_says_nothing_about_now(self):
        service = own_service("ready")
        service.engine_since = 100.0
        for told in ({"running": False, "startable": True}, {"resting": True}):
            facts = {"comfy_ok": True, "models": {"fill": FILL}, **told}
            words = [engine_link.tool_state(service, "edit", {**facts, "asked": at}).words for at in (99.0, 101.0)]
            self.assertEqual(words[0], "ready")
            self.assertNotEqual(words[1], "ready")

    def test_what_was_known_before_stays(self):
        self.assertEqual(self.state("edit", {"comfy_ok": True, "rows": []}).state, engine_link.READY)  # not read
        self.assertEqual(self.state("edit", {}).state, engine_link.STARTING)
        self.assertEqual(self.state("edit", {"comfy_ok": False, "models": {}}).state, engine_link.NOT_INSTALLED)
        self.assertEqual(self.state("edit", {"comfy_ok": True, "models": {}}, engine="starting").state,
                         engine_link.STARTING)
        self.assertEqual(self.state("edit", None).state, engine_link.READY)
        for state in (engine_link.NO_MODELS, engine_link.NOT_RUNNING):
            self.assertLessEqual(len(engine_link.WORDS[state]), len("not answering"))  # the bar's second line


class RefresherRunning(unittest.TestCase):
    """bar.Refresher.look asks whether the engine runs only where nothing starts it for a job."""

    def refresher(self, autostart):
        r = bar_module.Refresher.__new__(bar_module.Refresher)
        r.hw, r._hw_tried, r._preflight = None, True, None
        r._hardware, r._vendor = "RTX · 8 GB VRAM", "nvidia"
        app = Mock()
        app.settings = Settings(remote_fibo=False, autostart=autostart)
        app.model_rows.return_value = []
        app.task_status.return_value = {}
        app.server.pending_tasks.return_value = []
        app.active_model_id.return_value = ""
        r.service = SimpleNamespace(app=app, app_for=lambda _mode: app)
        return r, app

    def look(self, r, app):
        with patch("roodini.config.comfy_layout", return_value={"python": "p"}):
            return r.look(app)

    def test_off_it_looks(self):
        r, app = self.refresher(False)
        app.server.is_healthy.return_value = False
        self.assertIs(self.look(r, app)["running"], False)
        app.server.is_healthy.return_value = True
        self.assertIs(self.look(r, app)["running"], True)
        app.server.is_healthy.side_effect = OSError("refused")
        self.assertIs(self.look(r, app)["running"], False)

    def test_off_it_says_whose_engine_it_is(self):
        r, app = self.refresher(False)
        app.server.is_healthy.return_value = False
        for own, startable in (({"python": "p"}, True), (None, False)):
            app.server.own_engine.return_value = own
            self.assertIs(self.look(r, app)["startable"], startable)

    def test_on_a_job_starts_it_so_nothing_is_asked(self):
        r, app = self.refresher(True)
        self.assertNotIn("running", self.look(r, app))
        app.server.is_healthy.assert_not_called()

    def test_on_it_says_whether_it_runs(self):
        """From the notes of whoever looks after it; only where there are none is its port knocked at."""
        r, app = self.refresher(True)
        with patch("roodini.comfy_api.ComfyClient") as client:
            for state, opened, rests in (({"pid": 1}, False, False), ({}, True, False), ({}, False, True)):
                app.server.read_state.return_value = state
                client.return_value._loopback_port_open.return_value = opened
                self.assertIs(self.look(r, app)["resting"], rests, (state, opened))
            app.server.read_state.side_effect = OSError("no")
            self.assertIs(self.look(r, app)["resting"], False)

    def test_started_by_hand_it_counts_as_on(self):
        """Start was pressed: Roodini starts it again in this session when a tool needs it, and the setting stays as it is."""
        r, app = self.refresher(False)
        app.server.asked = True
        found = self.look(r, app)
        self.assertNotIn("running", found)
        self.assertIn("resting", found)

    def test_select_keeps_it(self):
        app = SimpleNamespace(settings=Settings(remote_fibo=False))
        r = bar_module.Refresher.__new__(bar_module.Refresher)
        r.service = SimpleNamespace(app=app, app_for=lambda _mode: app)
        r.look = Mock(return_value={"comfy_ok": True, "rows": [], "running": False})
        self.assertIs(r.select_look(app)["running"], False)


class RemoveWaits(unittest.TestCase):
    def test_remove_says_the_engine_is_not_running_not_that_this_computer_does_not_answer(self):
        bar = Mock()
        bar.needs_computer.return_value = True
        now = engine_link.tool_state(own_service(), "remove",
                                     {"comfy_ok": True, "models": {"remove": LAMA}, "running": False})
        line, tip = canvas_bar._waits(bar, now, "LaMa")
        self.assertEqual(line, "AI engine not running · patch without AI only")
        self.assertTrue(tip.startswith(now.sentence), tip)
        self.assertIn("Patch without AI works without it", tip)
        now = engine_link.tool_state(own_service(), "remove", {"comfy_ok": True, "models": {"remove": LAMA}, "running": False, "startable": True})
        self.assertEqual(canvas_bar._waits(bar, now, "LaMa")[0], "AI engine off · patch without AI only")


@unittest.skipIf(tk is None, "Tk not installed")
class ComputerBarWays(unittest.TestCase):
    """The Computer bar on the real toolbars: its words, its tooltip and its menu's first entry lead somewhere."""

    def setUp(self):
        import test_canvas_bar as canvas

        fixture = self.fixture = canvas.CanvasTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.bar, self.ws, self.service = fixture.bar, fixture.canvas, fixture.service
        self.service.app.settings.remote_fibo = False
        self.service.engine = ""
        self.facts = self.bar.refresher.get.return_value
        self.facts.clear()

    def tearDown(self):
        del self.bar, self.ws, self.service, self.fixture

    def first_entry(self, panel_name):
        self.ws.sync()
        menu = tk.Menu(self.bar.root, tearoff=False)
        self.addCleanup(menu.destroy)
        canvas_engine.engine_menu(self.ws, menu, lambda fn: fn)
        label = menu.entrycget(0, "label")
        with patch.object(self.ws, "panel") as panel:
            menu.invoke(0)
        panel.assert_called_once_with(panel_name)
        return label

    def test_no_model_leads_to_manage_models(self):
        self.facts.update(comfy_ok=True, rows=rows(), models={})
        self.assertEqual(self.first_entry("models"), canvas_start.GET_MODEL)
        state = self.ws.strips["engine"].state
        self.assertEqual((state.source, state.status), ("This computer", "no model yet"))
        self.assertTrue(state.engine_tip.endswith(canvas_start.CLICK_MODEL), state.engine_tip)

    def test_not_running_leads_to_its_settings(self):
        self.facts.update(comfy_ok=True, rows=rows(lama_big=True), models={"remove": LAMA, "fill": FILL},
                          running=False)
        self.assertEqual(self.first_entry("local_engine"), canvas_start.ENGINE_SETTINGS)
        state = self.ws.strips["engine"].state
        self.assertEqual(state.status, "not running")
        self.assertTrue(state.engine_tip.endswith(canvas_start.CLICK_SETTINGS), state.engine_tip)

    def off(self):
        self.facts.update(comfy_ok=True, rows=rows(lama_big=True), models={"remove": LAMA, "fill": FILL, "expand": FILL, "txt2img": FILL}, running=False, startable=True)
        self.ws.sync()

    def started(self):
        """Start was pressed: once, and only for now."""
        self.service.start_engine.assert_called_once_with(asked=True)
        self.service.start_engine.reset_mock()
        self.service.engine = "starting"
        self.ws.sync()
        self.assertEqual(self.ws.strips["engine"].state.status, "AI is starting")

    def test_the_list_begins_with_start_while_it_is_off(self):
        self.off()
        state = self.ws.strips["engine"].state
        self.assertEqual((state.status, state.engine_tip.endswith(canvas_start.CLICK_START)), ("AI is off", True))
        menu = tk.Menu(self.bar.root, tearoff=False)
        self.addCleanup(menu.destroy)
        canvas_engine.engine_menu(self.ws, menu, lambda fn: fn)
        self.assertEqual(menu.entrycget(0, "label"), "Start the AI engine")
        menu.invoke(0)
        self.started()

    def test_the_message_has_the_button_it_speaks_of(self):
        """The grey Remove was pressed. A minute and six clicks went by until the engine ran."""
        self.off()
        why = canvas_bar._waits(self.bar, self.bar.computer(), "LaMa")[1]
        strip = Mock()
        strip._hit.return_value = ("explain", why)
        with patch.object(self.ws, "notice") as notice:
            self.ws.invoke("explain", strip, Mock())
            notice.assert_not_called()
        told = self.ws.told_here()
        self.assertEqual((told["text"], told["actions"]), ("The AI engine on this computer is off.", ("start",)))
        line = canvas_say.Line(tk.Frame(self.bar.root), self.ws)
        line.show(told)
        self.assertEqual(line.buttons["start"].cget("text"), "Start it")
        line.buttons["start"].invoke()
        self.started()
        self.assertIsNone(self.ws.told_here())

    def test_the_message_goes_when_the_engine_runs(self):
        self.off()
        self.assertTrue(canvas_start.say_off(self.ws))
        self.facts["running"] = True
        self.assertIsNone(self.ws.told_here())
        self.assertFalse(canvas_start.say_off(self.ws), "nothing to say")

    def test_one_of_their_own_is_not_started(self):
        self.off()
        self.facts["startable"] = False
        self.assertFalse(canvas_start.say_off(self.ws))

    def test_the_cards_have_it_too(self):
        self.off()
        for mode in ("fill", "generate", "expand", "select"):
            with self.subTest(mode):
                self.service.engine = ""
                self.ws.navigate(mode)
                self.ws.sync()
                self.ws.main.refresh()
                found = [b for b in self.fixture._widgets(self.ws.main.body, tk.Button) if b.cget("text") == "Start it"]
                self.assertEqual(len(found), 1)
                found[0].invoke()
                self.started()

    def test_ready_only_when_it_runs_and_has_a_model(self):
        self.facts.update(comfy_ok=True, rows=rows(lama_big=True), models={"remove": LAMA, "fill": FILL}, running=True)
        self.ws.sync()
        self.assertEqual(self.ws.strips["engine"].state.status, "ready")


# 2. The Expand card without a model -----------------------------------------------------------------------------------


@unittest.skipIf(tk is None, "Tk not installed")
class ExpandWithoutModel(ComputerBarWays):
    """Live, round 4: Edit and Generate said "No model is installed yet…"; the Expand card said nothing."""

    def labels(self):
        body = self.ws.main.body
        return [" ".join(w.cget("text").split()) for w in self.fixture._widgets(body, tk.Label)]

    def go(self):
        buttons = self.fixture._widgets(self.ws.main.body, tk.Button)
        return next(b for b in buttons if b.cget("text").strip() == "Expand")

    def open_expand(self):
        self.ws.navigate("expand")
        self.bar._fill_models()  # the Expand list from the facts (not the hidden panel's views)
        self.ws.sync()
        self.ws.main.refresh()

    def test_it_says_so_like_edit_and_generate(self):
        self.facts.update(comfy_ok=True, rows=rows(), models={})
        self.open_expand()
        self.assertIn(canvas_start.NO_MODEL, self.labels())
        self.assertEqual(str(self.go().cget("state")), "disabled")
        self.assertEqual(self.go().why, canvas_start.NO_MODEL)

    def test_a_model_for_the_other_tools_only(self):
        self.facts.update(comfy_ok=True, rows=rows(lama_big=True), models={"remove": LAMA})
        self.open_expand()
        self.assertIn(canvas_start.NO_MODEL_HERE, self.labels())

    def test_with_a_model_for_expand_nothing_more(self):
        self.facts.update(comfy_ok=True, rows=rows(dreamshaper_8_inpainting=True),
                          models={"expand": FILL, "fill": FILL})
        self.open_expand()
        labels = self.labels()
        self.assertNotIn(canvas_start.NO_MODEL, labels)
        self.assertNotIn(canvas_start.NO_MODEL_HERE, labels)

    # The Computer bar's tests run once, in ComputerBarWays.
    test_no_model_leads_to_manage_models = test_not_running_leads_to_its_settings = None
    test_ready_only_when_it_runs_and_has_a_model = test_the_list_begins_with_start_while_it_is_off = None
    test_the_message_has_the_button_it_speaks_of = test_the_message_goes_when_the_engine_runs = None
    test_one_of_their_own_is_not_started = test_the_cards_have_it_too = None


# 3. A card as tall as the window stays off the tools' row -------------------------------------------------------------


class TallCards(unittest.TestCase):
    """Live, round 4: at Interface size 150% in a 1440 x 900 window the setup card (602 x 876) and Manage models
    (780 x 876) covered the Computer bar and its Settings button."""

    BOUNDS = (0, 0, 1440, 900)

    def bars(self, factor):
        quiet = patch.object(scale, "_listeners", [])  # no fonts of an earlier test's Tk follow the factor
        quiet.start()
        self.addCleanup(quiet.stop)
        old = scale.set_scale(factor)
        self.addCleanup(scale.set_scale, old)
        sizes = {"operations": scale.px(canvas_strip.COMPACT_TOOLS), "engine": scale.px(canvas_strip.SIZES["engine"]),
                 "fill": scale.px((460, 150))}
        points = canvas_layout.positions(self.BOUNDS, sizes, insets=scale.px((20, 32, 20, 64)))
        self.assertTrue(canvas_layout.fits(self.BOUNDS, sizes, points))
        return sizes, points

    def row(self, sizes, points):
        return [canvas_layout._box(points[n], sizes[n]) for n in canvas_layout.ROW]

    def test_at_150_the_card_is_made_shorter_and_leaves_the_row_and_its_settings_button_free(self):
        sizes, points = self.bars(1.5)
        for size in ((602, 876), (780, 876)):
            with self.subTest(size=size):
                card = Card(size, self.BOUNDS[3] - scale.px(16))
                ws = SimpleNamespace(pins={})
                point = canvas_bar.Workspace._float(ws, card, self.BOUNDS, sizes, points, None)
                box = canvas_layout._box(point, card.size)
                self.assertTrue(canvas_layout._clear(box, self.row(sizes, points), 0), (box, points))
                self.assertLess(card.size[1], size[1])  # it scrolls instead
                self.assertEqual(card.size[0], size[0])
                self.assertGreaterEqual(card.size[1], scale.px(canvas_layout.ROOM_LEAST))
                # The next layout tries its full height again first, and comes to the same place.
                self.assertEqual(canvas_bar.Workspace._float(ws, card, self.BOUNDS, sizes, points, None), point)

    def test_a_card_that_would_show_half_of_itself_lies_on_the_computer_s_box(self):
        """0.57, large letters: above the row one saw a single row of Manage models. The tools stay free, and that box is there again
        once the card is closed. Not on the card of the open tool either: Help lay on Select's own buttons."""
        sizes, points = self.bars(1.5)
        card = Card((602, 876), self.BOUNDS[3] - scale.px(16))
        ws = SimpleNamespace(pins={}, side=card, side_top=None)
        under = canvas_layout._box(points["fill"], sizes["fill"])
        point = canvas_bar.Workspace._float(ws, card, self.BOUNDS, sizes, points, None)
        self.assertLess(card.size[1], 876)
        self.assertTrue(canvas_layout._clear(canvas_layout._box(point, card.size), [*self.row(sizes, points), under], 0))
        sizes["fill"] = scale.px((300, 150))  # a narrow one leaves room beside it
        card = ws.side = Card((602, 876), self.BOUNDS[3] - scale.px(16))
        point = canvas_bar.Workspace._float(ws, card, self.BOUNDS, sizes, points, None)
        self.assertEqual((card.size, card.room), ((602, 876), None))
        wide = ws.side = Card((780, 876), self.BOUNDS[3] - scale.px(16))  # it would lie on the tools, so it is made shorter
        canvas_bar.Workspace._float(ws, wide, self.BOUNDS, sizes, points, None)
        self.assertLess(wide.size[1], 876)
        tools, _computer = self.row(sizes, points)
        self.assertTrue(canvas_layout._clear(canvas_layout._box(point, card.size), [tools], canvas_layout.px(canvas_layout.GAP)))

    def test_at_100_nothing_moves(self):
        sizes, points = self.bars(1.0)
        for size in ((410, 590), (340, 400)):
            with self.subTest(size=size):
                card = Card(size, self.BOUNDS[3] - 16)
                before = canvas_layout._slot(self.BOUNDS, size, (1440 - size[0] - 28, max(10, (900 - size[1]) // 2)),
                                             [canvas_layout._box(p, sizes[n]) for n, p in points.items()], 10)
                self.assertIsNotNone(before)
                point = canvas_bar.Workspace._float(SimpleNamespace(pins={}), card, self.BOUNDS, sizes, points, None)
                self.assertEqual((point, card.size, card.room), (before, size, None))

    def test_a_pinned_card_keeps_its_height(self):
        sizes, points = self.bars(1.5)
        card = Card((602, 876), 884)
        ws = SimpleNamespace(pins={"panel:local_engine": [1.0, 0.0]})
        canvas_bar.Workspace._float(ws, card, self.BOUNDS, sizes, points, None)
        self.assertEqual((card.size, card.room), ((602, 876), None))
        # Manage models at a size the artist dragged it to (Workspace.models_size) keeps it too.
        models = Card((780, 876), 884)
        with patch.object(canvas_bar, "ModelsCard", Card):
            canvas_bar.Workspace._float(SimpleNamespace(pins={}, models_size=(780, 876)), models, self.BOUNDS, sizes,
                                        points, None)
        self.assertEqual((models.size, models.room), ((780, 876), None))

    def test_room_is_none_where_the_card_covers_no_part_of_the_row(self):
        sizes, points = self.bars(1.5)
        self.assertIsNone(canvas_layout.room(self.BOUNDS, (300, 200), (0, 0), sizes, points))


class Card:
    """A side card as canvas_card.Card measures it: as tall as its contents, at most the room it is given."""

    name = "panel:local_engine"

    def __init__(self, wanted, window):
        self.wanted, self.window, self.room = wanted, window, None
        self.size = wanted

    def measure(self):
        self.size = self.wanted[0], min(self.wanted[1], self.window, self.room or self.window)
        return self.size


# 4. The setup card's buttons, Manage models' empty Installed tab, Select's two sizes ----------------------------------


@unittest.skipIf(tk is None, "Tk not installed")
class SetupCardButtons(unittest.TestCase):
    def setUp(self):
        self.aware = patch.object(scale, "screen_aware", return_value=False)
        self.aware.start()
        self.addCleanup(self.aware.stop)
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        self.root.withdraw()
        self.addCleanup(self.dispose)
        self.errors = []
        self.root.report_callback_exception = lambda _type, value, tb: self.errors.append(value)
        self.facts = {"comfy_ok": False}
        self.bar = own_bar(self.facts)
        self.bar.fonts = ui.fonts(self.root)
        self.bar.service.setup = newcomer()
        self.bar.service.app.settings.comfy_dir = ""
        self.bar.service.routes.describe.return_value = {"enabled": False, "routes": {}, "shared": "Local",
                                                         "choices": []}
        ws = SimpleNamespace(bar=self.bar, mode="fill", width=1280, height=720, panel=Mock(), notice=Mock())
        self.card = SimpleNamespace(bar=self.bar, body=tk.Frame(self.root, bg=canvas_engine.cw.BG), ws=ws, close=Mock())
        self.card.body.pack()

    def dispose(self):
        self.root.update_idletasks()
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(job)
        ui._cache.clear()
        ui.FONTS = None
        self.root.destroy()
        self.assertEqual(self.errors, [])

    def buttons(self):
        from test_r4_start import children

        return {w.cget("text").strip(): w for w in children(self.card.body) if isinstance(w, tk.Button)}

    def bright(self):
        return sorted(text for text, w in self.buttons().items() if w.cget("bg") == canvas_engine.cw.MINT)

    def test_one_bright_button_per_state_and_no_stop_without_an_engine(self):
        refresh = canvas_engine.local_engine(self.card)
        self.assertNotIn(canvas_engine.STOP_ENGINE, self.buttons())
        self.assertEqual(self.bright(), [canvas_start.MENU])
        self.facts.clear()
        self.facts.update(comfy_ok=True, rows=rows())  # the engine came, no model yet: the setup still leads
        refresh()
        self.assertIn(canvas_engine.STOP_ENGINE, self.buttons())
        self.assertEqual(self.bright(), [canvas_start.MENU])
        self.facts["rows"] = rows(lama_big=True, dreamshaper_8_inpainting=True)  # set up: Save is the main one
        refresh()
        self.assertEqual(self.bright(), ["Save settings"])
        self.assertIn(canvas_engine.STOP_ENGINE, self.buttons())

    def test_the_empty_installed_tab_says_nothing_is_installed(self):
        from test_r4_start import children

        self.facts.clear()
        self.facts.update(comfy_ok=True, rows=rows())
        refresh = canvas_engine._local_models(self.card, self.card.body)
        refresh()
        texts = [w.cget("text") for w in children(self.card.body) if isinstance(w, tk.Label)]
        self.assertIn("No model is installed yet.", texts)  # said once, beside the way to the setup
        self.assertNotIn("No models installed yet.", texts)
        self.assertNotIn("No models available for this filter.", texts)
        self.bar.service.setup = None  # a stand-in without a setup has no such line
        refresh()
        texts = [w.cget("text") for w in children(self.card.body) if isinstance(w, tk.Label)]
        self.assertIn("No models installed yet.", texts)

    def test_the_installed_tab_for_one_tool(self):
        from test_r4_start import children

        self.facts.clear()
        self.facts.update(comfy_ok=True, rows=rows(lama_big=True))
        canvas_engine._local_models(self.card, self.card.body)
        picker = next(w for w in children(self.card.body) if isinstance(w, tk.Button)
                      and w.cget("text").startswith("All tools"))
        menus = []
        with patch.object(canvas_engine.cw, "popup", side_effect=lambda _b, menu, **_: menus.append(menu)):
            picker.invoke()
        generate = next(i for i in range(menus[0].index("end") + 1) if menus[0].entrycget(i, "label") == "Generate")
        menus[0].invoke(generate)
        texts = [w.cget("text") for w in children(self.card.body) if isinstance(w, tk.Label)]
        self.assertIn("No models for Generate are installed yet.", texts)


class SelectSizes(unittest.TestCase):
    def test_the_two_sizes_say_how_they_differ(self):
        small, exact = names.CATALOG["wevisone-vl-2b-int8"], names.CATALOG["wevisone-vl-2b-bf16"]
        self.assertNotEqual(small, exact)
        self.assertIn("smaller, for cards under 8 GB", small)
        self.assertIn("more exact, for 8 GB cards or more", exact)
        # The setup card offers one of them with the same words as Manage models.
        for model_id in ("wevisone-vl-2b-int8", "wevisone-vl-2b-bf16"):
            self.assertEqual(canvas_start.plain_name({"id": model_id}), names.CATALOG[model_id])


# 5. Results in round 4's words ----------------------------------------------------------------------------------------


class ResultNames(unittest.TestCase):
    def test_the_old_labels_are_shown_in_the_new_words_and_others_stay(self):
        self.assertEqual(names.result("Local"), "Patch without AI")
        self.assertEqual(names.result("Local color"), "Color without AI")
        self.assertEqual(names.result("Local text"), "Lettering without AI")
        self.assertEqual(names.result(TEXTURE_LABEL), "Patch without AI")
        for label in ("RORem", "Qwen", "FIBO Replace", "", None):
            self.assertEqual(names.result(label), label or "")

    def test_the_done_line_names_them_and_the_labels_stay_the_keys(self):
        from roodini_photocraft import recolor, removal_plan

        self.assertEqual(service_module._joined(["Qwen", "FIBO Preserve", "FIBO Replace", recolor.LABEL]),
                         "Four results: Qwen, FIBO Preserve, FIBO Replace and Color without AI. Keep the best one.")
        self.assertEqual(removal_plan.SHORT[TEXTURE_REMOVAL], "Local")  # what the choice logs and ratings record
        self.assertEqual(recolor.LABEL, "Local color")
        self.assertEqual(TEXTURE_LABEL, "Local background repair")  # the saved Remove pick
        self.assertEqual(service_module.PATCHED, "Background patched.")
        self.assertNotIn("Local", service_module.LETTERING_NOTE)

    def test_the_remove_bars_method_tooltip(self):
        bar = Mock()
        bar._model_ids = {TEXTURE_LABEL: TEXTURE_REMOVAL, "RORem (SDXL removal) · Studio": "rorem"}
        bar.tab.get.return_value = "remove"
        bar.computer.return_value = SimpleNamespace(name="Studio")
        bar.service.routes.describe.side_effect = RuntimeError("no routes")
        self.assertEqual(canvas_bar._method_tip(bar, TEXTURE_LABEL), "Patch without AI · plain backgrounds, fast")
        self.assertEqual(canvas_bar._method_tip(bar, "RORem (SDXL removal) · Studio"),
                         "RORem (SDXL removal) · Studio")  # a full name stays the tooltip


@unittest.skipIf(tk is None, "Tk not installed")
class ResultsCard(unittest.TestCase):
    """The results card of an Automatic removal with a patch without AI: its name on the card, "Local" in the rating."""

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        self.root.withdraw()
        self.addCleanup(self.dispose)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        service = self.service = Mock()
        service.busy.return_value = False
        service._choice_kind = "fill"
        service.state = JobState(state="done", kind="fill", model=TEXTURE_LABEL, variation_set=4, shown=1)
        service.layers = []
        for i, label in enumerate(("RORem", "Local")):
            service.layers.append(SimpleNamespace(id=i + 1, origin=SimpleNamespace(width=24, height=24),
                                                  rgba=bytes(24 * 24 * 4), label=label))
            service.state.variations.append(f"Object Removal ({i + 1})")
        self.bar = SimpleNamespace(service=service, profile=Path(temp.name), fonts=ui.fonts(self.root),
                                   gui_hidden=False, go=SimpleNamespace(disabled=True),
                                   tab=SimpleNamespace(get=lambda: "remove"), remove_scene="Automatic",
                                   _model_ids={TEXTURE_LABEL: TEXTURE_REMOVAL, "RORem": "rorem"},
                                   _model=lambda: "default",
                                   call_soon=lambda fn, *args: fn(*args))
        self.ws = SimpleNamespace(bar=self.bar, width=1440, height=900, mode="remove", active=True, pending=False,
                                  panel=Mock(), sync=Mock(), notice=Mock(), submit=Mock(), add_repair=Mock())
        self.card = SimpleNamespace(body=tk.Frame(self.root, bg="#152127"), ws=self.ws, bar=self.bar, close=Mock())
        self.card.body.pack()

    def dispose(self):
        self.root.update_idletasks()
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(job)
        ui._cache.clear()
        ui.FONTS = None
        self.root.destroy()

    def test_the_title_and_thumbnails_say_patch_without_ai_and_the_rating_keeps_local(self):
        review = canvas_results.results(self.card).__self__
        self.addCleanup(review.cleanup)
        self.assertEqual(review.title.cget("text"), "Patch without AI")
        self.assertEqual(review.method, "Local")  # what Rate results files it as
        tips = [ui.tip_of(w) for w in review.strip.winfo_children() if isinstance(w, tk.Canvas)]
        self.assertIn("Patch without AI", [tip.partition("\n")[0] for tip in tips])
        self.assertNotIn("Local", "".join(tips))


# 6. The count's tooltip -----------------------------------------------------------------------------------------------


@unittest.skipIf(tk is None, "Tk not installed")
class CountTooltip(unittest.TestCase):
    def test_it_says_what_the_number_is(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        root.withdraw()
        self.addCleanup(root.destroy)
        self.addCleanup(setattr, ui, "FONTS", None)
        self.addCleanup(ui._cache.clear)
        bar = Mock()
        bar.tab.get.return_value = "fill"
        bar._model.return_value = AUTO_EDIT
        bar.single_result_edit.return_value = False
        bar.variation_count.return_value = 1
        row = tk.Frame(root)
        canvas_tools._variation_buttons(row, bar, False)
        buttons = [w for w in row.winfo_children() if isinstance(w, tk.Button)]
        tips = [ui.tip_of(b) for b in buttons]
        self.assertEqual(tips[0], "You get 1 result. With Automatic the model that suits your words best comes first.")
        self.assertTrue(tips[2].startswith("You get 3 results."), tips[2])
        self.assertFalse(any("Request" in tip for tip in tips))
        bar._model.return_value = "dreamshaper"  # a model picked by hand: as before
        self.assertEqual(ui.tip_of(buttons[2]), hint("card.count"))



# Live check of the follow-up (2026-12-18) ------------------------------------------------------------------------


class SelectFactsStaySelects(unittest.TestCase):
    """bar.Refresher: Select's facts (its own model rows only) never stand in for another tool's, and before Select's
    first look the bar keeps what the other tools found about the engine running."""

    def refresher(self, remote=False):
        import threading

        r = bar_module.Refresher.__new__(bar_module.Refresher)
        r.lock, r.facts, r.inventories, r.cache, r._saved = threading.Lock(), {}, {}, None, ""
        app = SimpleNamespace(settings=Settings(remote_fibo=remote), source_label=lambda: "Studio")
        r.service = SimpleNamespace(app=app, app_for=lambda _mode: app)
        return r

    def test_after_select_another_tool_is_not_shown_selects_rows(self):
        r = self.refresher()
        edit = {"comfy_ok": True, "models": {"remove": LAMA}, "rows": rows(lama_big=True), "running": False}
        r._store("edit", "", edit)
        r._store("select", "", {"comfy_ok": True, "models": {}, "rows": [], "hardware": "WeVisOne-VL"})
        r.mode = "remove"  # Remove was never looked at: the last tool's facts stand in, never Select's
        self.assertEqual(r.get()["models"], {"remove": LAMA})
        bar = own_bar(r.get(), tab="remove")
        self.assertEqual(canvas_start.needs_setup(bar), "")  # so the setup card does not open by itself
        r.mode = "select"
        self.assertEqual(r.get()["rows"], [])  # Select's own facts for Select

    def test_select_before_its_first_look_keeps_whether_the_engine_runs(self):
        r = self.refresher()
        r._store("edit", "", {"comfy_ok": True, "models": {"remove": LAMA}, "rows": [], "running": False})
        r.mode = "select"
        facts = r.get()
        self.assertIs(facts["running"], False)
        self.assertEqual(engine_link.tool_state(own_service(), "select", facts).state, engine_link.NOT_RUNNING)
        remote = self.refresher(remote=True)
        remote.facts = {"source": remote.service.app.settings.fibo_source, "running": False}
        remote.mode = "select"
        self.assertNotIn("running", remote.get())


class AutomaticRemoveWaitsForAStoppedEngine(unittest.TestCase):
    """Bar.needs_computer: Automatic Remove on Roodini's own engine waits only where the engine is stopped and nothing
    starts it (it would pick the removal model there and fail); elsewhere it may still pick a patch without AI."""

    def needs(self, state, remote=False):
        computer = engine_link.Computer(state, engine_link.WORDS[state], "", "This computer", remote=remote)
        fake = SimpleNamespace(tab=SimpleNamespace(get=lambda: "remove"), _model=lambda: "",
                               remove_scene=bar_module.AUTO, computer=lambda: computer)
        return bar_module.Bar.needs_computer(fake)

    def test_it(self):
        self.assertTrue(self.needs(engine_link.NOT_RUNNING))
        for state in (engine_link.READY, engine_link.NOT_INSTALLED, engine_link.NO_MODELS):
            self.assertFalse(self.needs(state), state)
        self.assertTrue(self.needs(engine_link.NOT_ANSWERING, remote=True))


class ShadowNotLookedFor(unittest.TestCase):
    def test_this_computer_says_its_engine_is_not_running(self):
        from roodini_photocraft import cast

        self.assertTrue(cast.missed("off", "this computer").startswith(
            "The AI engine on this computer is not running, so no shadow was looked for. "))
        self.assertTrue(cast.missed("off", "Studio").startswith("Studio is not answering"))


class SelectModelOnly(unittest.TestCase):
    def test_an_engine_with_only_selects_model_has_none_for_the_tool(self):
        select = {"id": "wevisone-vl-2b-int8", "installed": True, "capabilities": ["select"], "runnable": False}
        now = engine_link.tool_state(own_service(), "edit", {"comfy_ok": True, "models": {}, "rows": [select]})
        self.assertEqual((now.state, now.sentence), (engine_link.NO_MODELS, engine_link.OWN_NO_TOOL_MODEL))
        none = engine_link.tool_state(own_service(), "edit", {"comfy_ok": True, "models": {},
                                                              "rows": [dict(select, installed=False)]})
        self.assertEqual(none.sentence, engine_link.OWN_SENTENCES[engine_link.NO_MODELS])


class SelectNamesReadWhole(SetupCardButtons):
    def test_both_fit_a_manage_models_row(self):
        # 369 px: a row's title at Manage models' own size, 100% (live: the old names were cut there). On Linux and on a
        # Mac the same row leaves it a little more (measured there too).
        room = {"linux": 375, "darwin": 383}.get(sys.platform, 369)
        for model_id in ("wevisone-vl-2b-int8", "wevisone-vl-2b-bf16"):
            name = names.CATALOG[model_id]
            self.assertEqual(ui.ellipsize(name, self.bar.fonts.bold, room), name)


if __name__ == "__main__":
    unittest.main()
