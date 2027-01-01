# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57, the keys: Enter runs Remove after painting, Esc closes the card that is open wherever the keyboard is, Page Up and
Page Down move a long card, Ctrl+Alt+K leads onto the toolbar without a mouse, and a shortcut of PhotoCraft's pressed on
Roodini reaches the picture (canvas_keys, win_shortcut, canvas_card).

The bars are test_canvas_bar's withdrawn windows. Windows, the hand and PhotoCraft are stand-ins."""

import sys
import time
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_v53_bar as slim  # noqa: E402
import test_v53_contract as contract  # noqa: E402
from roodini_photocraft import canvas_bar, canvas_card, canvas_keys, canvas_say, menu, pen, scale, ui, win_shortcut  # noqa: E402
from roodini_photocraft import canvas_widgets as cw  # noqa: E402
from roodini_photocraft.removal_advice import AUTO  # noqa: E402
from roodini_photocraft.tether import Tether  # noqa: E402
from roodini_photocraft.win_shortcut import NEVER, TOOLS  # noqa: E402

PICTURE, PANELS, OPTIONS, TASK_BAR, HELP_MENU = (700, 400), (1800, 700), (500, 60), (900, 860), (530, 17)
CANVAS = {"canvas": [80, 100, 1500, 1000], "window": [1920, 1080], "holes": [[800, 840, 1000, 880]], "dialog": False}


class Rig(contract.Rig):
    """The Canvas bar with Remove open, PhotoCraft in front of a photo, and a hand whose last press is known."""

    def setUp(self):
        super().setUp()
        self.tether = self.fixture.tether
        self.tether.rect.return_value = self.tether.client_rect.return_value = (0, 0, 1920, 1080)
        self.tether.front.return_value = "photocraft"
        self.tether.down.return_value = False
        self.tether.has.return_value = True
        self.tether.toggle_pressed.return_value = False
        self.ticks = 0.0
        self.pressed = set()  # keys that were pressed since the last question
        self.tether.pressed.side_effect = self.press_of
        self.hand = SimpleNamespace(press=None, released=NEVER, menus=NEVER, on_bar=NEVER, escaped=NEVER, pen=NEVER)
        self.tether.hand.side_effect = lambda: self.hand
        self.service.lent = contract.lent()
        self.service.state.committing = False
        self.pc.update(tool="Move", quickMask=False, pickMode=None, chrome=dict(CANVAS), menuOpen=False, unfinished=False,
                       revision=7)
        self.at, self.under = PICTURE, None  # the pointer, and the window of Roodini's under it
        for name, answer in (("winfo_pointerxy", lambda: self.at), ("winfo_containing", lambda *_at: self.under)):
            stub = patch.object(self.bar.root, name, side_effect=answer)
            stub.start()
            self.addCleanup(stub.stop)
        self.ws.navigate("remove")
        self.sync()
        self.keys = self.ws.keys
        self.tether.want.reset_mock()

    def press_of(self, name):
        found = name in self.pressed
        self.pressed.discard(name)
        return found

    def tick(self):
        """A moment ago, and later than every one before it: Windows' own clock stands still for 16 ms at a time."""
        self.ticks += 0.001
        return time.monotonic() - 1 + self.ticks

    def click(self, where, whose="photocraft"):
        self.hand.press = self.tick(), whose, where

    def step(self, *pressed):
        self.pressed.update(pressed)
        self.keys.step()
        self.pressed.clear()

    def wanted(self):
        """The keys Roodini has now."""
        now = set()
        for call in self.tether.want.call_args_list:
            (now.add if call.args[1] else now.discard)(call.args[0])
        return now


class Esc(Rig):
    def test_closes_a_card_while_photocraft_has_the_keyboard(self):
        self.step()
        self.assertEqual(self.wanted(), set())  # with nothing to close it is PhotoCraft's
        self.ws.panel("settings")
        self.click(self.ws.side.point, "roodini")
        self.step()
        self.assertEqual(self.wanted(), {"escape"})
        self.step("escape")
        self.assertIsNone(self.ws.side)
        self.step()
        self.assertEqual(self.wanted(), set())
        self.service.client.call.assert_not_called()

    def test_one_thing_with_each_press(self):
        self.ws.panel("help")
        self.ws.notice("Select something first.")
        self.step("escape")
        self.assertIsNone(self.ws.side)
        self.assertIsNotNone(self.ws.toast)
        self.step("escape")
        self.assertIsNone(self.ws.toast)

    def test_a_transform_a_text_and_a_dialog_keep_theirs(self):
        self.ws.panel("settings")
        for name, change in (("transform", {"unfinished": True}), ("text", {"menuOpen": True}),
                             ("dialog", {"chrome": {**CANVAS, "dialog": True}})):
            with self.subTest(name):
                self.pc.update(change)
                self.assertEqual(self.keys._esc(self.pc), "")
                self.pc.update(unfinished=False, menuOpen=False, chrome=dict(CANVAS))
        self.assertEqual(self.keys._esc(self.pc), "ours")

    def test_not_while_something_is_drawn_or_roodini_has_the_keyboard(self):
        self.ws.panel("settings")
        self.tether.down.return_value = True
        self.assertEqual(self.keys._esc(self.pc), "")
        self.tether.down.return_value = False
        for front in ("roodini", "menu", "dialog", ""):
            self.tether.front.return_value = front
            self.assertEqual(self.keys._esc(self.pc), "")

    def test_a_field_of_photocrafts_may_have_the_cursor(self):
        """A layer is renamed, a number is typed: after a press on the panels nobody can tell."""
        self.ws.panel("settings")
        self.pc["selection"] = None  # else see the next one
        for press, pointer, whose in ((PANELS, PANELS, ""), (OPTIONS, OPTIONS, ""), (TASK_BAR, TASK_BAR, ""),
                                      (PANELS, PICTURE, "both"), (PICTURE, PANELS, "ours")):
            self.click(press)
            self.at = pointer
            with self.subTest(press=press, pointer=pointer):
                self.assertEqual(self.keys._esc(self.pc), whose)
        self.click(PANELS)
        self.at = PICTURE
        with patch.object(self.keys, "_tell_photocraft") as tell:
            self.step("escape")
        tell.assert_called_once_with("Escape")
        self.assertIsNone(self.ws.side)

    def test_a_selection_stays_when_a_card_is_closed(self):
        """With no cursor in a field PhotoCraft's Esc takes the selection away, so it does not get this one as well."""
        self.ws.panel("settings")
        self.pc["selection"] = [10, 10, 400, 300]
        self.click(PANELS)  # a layer, or one of the tools
        self.assertEqual(self.keys._esc(self.pc), "ours")
        with patch.object(self.keys, "_tell_photocraft") as tell:
            self.assertTrue(self.esc())
        tell.assert_not_called()
        self.assertIsNone(self.ws.side)
        self.assertFalse(self.esc())  # the next one is PhotoCraft's
        self.ws.panel("settings")
        self.at = PANELS
        self.assertEqual(self.keys._esc(self.pc), "")

    def test_in_a_further_menu_of_photocrafts_too(self):
        """File, then Export with its arrow: that row lies over the picture, and so did not count as a press on a menu."""
        self.ws.panel("settings")
        self.click(HELP_MENU)
        self.ws.menu_open(True)
        self.click(PICTURE)
        self.assertFalse(self.esc())
        self.assertIsNotNone(self.ws.side)
        self.ws._menu = None  # it is gone
        self.click(PICTURE)
        self.assertTrue(self.esc())

    def test_a_row_of_a_menu_is_noted_with_the_state_before_it(self):
        """With the lasso in the hand Blur was chosen, over the picture: that is no line that Esc would end there."""
        self.ws.panel("settings")
        self.pc["tool"] = "PolygonLasso"
        self.ws.menu_open(True)
        self.click(PICTURE)
        self.step()
        self.pc["revision"] += 1
        self.ws._menu = None
        self.step()
        self.assertEqual(self.keys._esc(self.pc), "ours")

    def esc(self):
        """One press of Esc: whether Roodini took it. PhotoCraft gets it otherwise, and the hand is seen to press it."""
        self.step()
        ours = "escape" in self.wanted()
        self.step(*(["escape"] if ours else []))
        self.hand.escaped = self.tick()
        self.step()
        return ours

    def test_an_open_menu_of_photocrafts_goes_first(self):
        """The pointer rests on one of its rows, over the picture. PhotoCraft tells of no menu of its menu bar."""
        for name, opens in (("with the mouse", lambda: self.click(HELP_MENU)),
                            ("with a key", lambda: setattr(self.hand, "menus", self.tick()))):
            with self.subTest(name):
                self.ws.panel("help")
                self.click(self.ws.side.point, "roodini")
                opens()
                self.assertFalse(self.esc())
                self.assertIsNotNone(self.ws.side)
                self.assertTrue(self.esc())
                self.assertIsNone(self.ws.side)
        self.ws.panel("help")
        self.click(HELP_MENU)
        self.click(PICTURE)  # that closed the menu
        self.assertTrue(self.esc())

    def test_a_line_drawn_click_by_click_goes_first(self):
        for tool in ("PolygonLasso", "Pen", "CurvaturePen"):
            with self.subTest(tool):
                self.ws.panel("settings")
                self.pc["tool"] = tool
                self.click(self.ws.side.point, "roodini")
                self.step()
                self.assertEqual(self.keys._esc(self.pc), "ours")  # no line was begun
                self.click(PICTURE)
                self.assertFalse(self.esc())
                self.assertTrue(self.esc())
                self.assertIsNone(self.ws.side)
        self.pc["tool"] = "PolygonLasso"
        self.ws.notice("Select something first.")  # a short notice is a card too
        self.click(PICTURE)
        self.assertFalse(self.esc())

    def test_a_lasso_that_is_closed_keeps_its_selection(self):
        """There Esc would take it away."""
        self.pc["tool"] = "PolygonLasso"
        self.ws.panel("settings")
        self.click(PICTURE)
        self.step()
        self.assertEqual(self.keys._esc(self.pc), "")
        self.pc["revision"] += 1  # a look shows what the click has selected
        self.assertTrue(self.esc())

    def test_with_a_pen_it_stays_photocrafts(self):
        """What a pen does over PhotoCraft nobody sees: a layer may be renamed."""
        self.ws.panel("settings")
        self.click(self.ws.side.point, "roodini")
        self.assertEqual(self.keys._esc(self.pc), "ours")
        self.hand.pen = time.monotonic() + 1
        self.assertEqual(self.keys._esc(self.pc), "")

    def test_photocraft_hears_it_through_its_port_off_the_tk_thread(self):
        heard = []
        self.service.client.call.side_effect = lambda *args, **kw: heard.append((args, kw))
        self.keys._tell_photocraft("Escape")
        until = time.monotonic() + 5
        while not heard and time.monotonic() < until:
            time.sleep(0.01)
        self.assertEqual(heard, [(("ui.key",), {"key": "Escape"})])

    def test_a_card_with_something_to_take_back_does_that_first(self):
        self.ws.panel("settings")
        card, card.own_escape = self.ws.side, Mock()
        self.step("escape")
        card.own_escape.assert_called_once_with(None)
        self.assertIs(self.ws.side, card)

    def test_pick_keeps_the_key_it_has_taken(self):
        """canvas_live asks for Esc as well: when a card has closed it stays with Pick, and the other way round."""
        live = self.ws.live = contract.live(_esc=True, escape=Mock(return_value=True))
        self.ws.panel("settings")
        self.step()
        self.assertEqual(self.wanted(), {"escape"})
        self.step("escape")
        live.escape.assert_not_called()  # the card first
        self.step()
        self.assertNotIn(("escape", False), [call.args for call in self.tether.want.call_args_list])
        self.step("escape")
        live.escape.assert_called_once_with()
        live._esc = False
        self.step()
        self.assertEqual(self.wanted(), set())

    def test_nothing_while_roodini_is_hidden(self):
        self.ws.panel("settings")
        self.step()
        self.bar.gui_hidden = True
        self.step()
        self.assertEqual(self.wanted(), set())
        self.bar.gui_hidden = False

    def test_windows_is_asked_only_when_it_changes(self):
        self.ws.panel("settings")
        for _ in range(5):
            self.step()
        self.tether.want.assert_called_once_with("escape", True)

    def test_on_a_toolbar_it_gives_the_keyboard_back(self):
        """A click has left it there, and there is nothing to end."""
        self.tether.front.return_value = "roodini"
        self.tether.give_back.reset_mock()
        self.ws._on_keys = True
        self.assertEqual(self.ws.escape(), "break")
        self.tether.give_back.assert_called_once_with()
        self.assertFalse(self.ws._on_keys)


class Enter(Rig):
    def setUp(self):
        super().setUp()
        self.service.lent.use = "add"
        self.pc.update(tool="SelectionBrush")
        self.click(PICTURE)
        self.bar.watcher.looks_since.return_value = [(0.0, {})]
        self.bar.remove_scene = AUTO
        self.bar.go.disabled = False

    def strip(self, **changes):
        """What the Remove bar shows."""
        found = self.ws.strips["remove"]
        found.state = SimpleNamespace(can_remove=True, remove_reason="", **changes)
        return patch.object(self.ws, "sync")

    def test_only_with_roodinis_brush_and_something_painted(self):
        self.step()
        self.assertEqual(self.wanted(), {"enter"})
        cases = (("their own brush", lambda: setattr(self.service.lent, "use", "")),
                 ("another tool", lambda: self.pc.update(tool="Move")),
                 ("a transform", lambda: self.pc.update(unfinished=True)),
                 ("a text", lambda: self.pc.update(menuOpen=True)),
                 ("a run", lambda: setattr(self.service.busy, "return_value", True)),
                 ("results", lambda: setattr(self.service, "layers", [1])),
                 ("roodini has the keyboard", lambda: setattr(self.tether.front, "return_value", "roodini")),
                 ("the pointer on the options", lambda: setattr(self, "at", OPTIONS)),
                 ("the size of the brush is typed", lambda: self.click(OPTIONS)),
                 ("Alt was tapped", lambda: setattr(self.hand, "menus", time.monotonic() + 1)),
                 ("a pen was used", lambda: setattr(self.hand, "pen", time.monotonic() + 1)),
                 ("no press yet", lambda: setattr(self.hand, "press", None)),
                 ("another tool of Roodini's", lambda: setattr(self.ws, "mode", "fill")))
        for name, change in cases:
            with self.subTest(name):
                before = dict(self.pc), self.service.lent.use, self.hand.press, self.hand.menus, self.hand.pen
                change()
                self.step()
                self.assertEqual(self.wanted(), set())
                self.pc.clear()
                self.pc.update(before[0])
                self.service.lent.use, self.hand.press, self.hand.menus, self.hand.pen = before[1:]
                self.service.busy.return_value, self.service.layers = False, []
                self.tether.front.return_value, self.at, self.ws.mode = "photocraft", PICTURE, "remove"
                self.step()
                self.assertEqual(self.wanted(), {"enter"})

    def test_not_in_a_menu_of_photocrafts(self):
        """It chooses a row there, also after a press on one that lies over the picture and opens a further menu."""
        self.pc["selection"] = [10, 10, 400, 300]
        self.step()
        self.assertEqual(self.wanted(), {"enter"})
        self.click(HELP_MENU)
        self.ws.menu_open(True)
        self.click(PICTURE)
        self.step()
        self.assertEqual(self.wanted(), set())
        self.ws._menu = None
        self.step()
        self.assertEqual(self.wanted(), {"enter"})

    def test_the_first_stroke_counts_before_photocraft_was_looked_at(self):
        looks = self.bar.watcher.looks_since
        looks.return_value = []
        self.pc.update(selection=None)
        self.hand.released = 50.0
        self.assertTrue(self.keys._enter_is_ours(self.pc))
        looks.assert_called_with(50.0 + canvas_keys.STROKE)
        self.click(self.ws.strips["remove"].point, "roodini")  # the brush was taken, and nothing painted yet
        self.assertFalse(self.keys._enter_is_ours(self.pc))

    def test_not_when_nothing_was_painted(self):
        """The press was in another photo, or beside the picture: a look has shown it."""
        self.pc.update(selection=None)
        self.step()
        self.assertEqual(self.wanted(), set())

    def test_it_stays_during_a_stroke(self):
        self.tether.down.return_value = True
        self.assertFalse(self.keys._enter_is_ours(self.pc))
        self.tether.down.return_value = False
        self.step()
        self.tether.down.return_value = True
        self.assertTrue(self.keys._enter_is_ours(self.pc))

    def test_it_begins_as_a_click_on_the_green_button(self):
        with self.strip(), patch.object(self.ws, "_remove_picked") as automatic, patch.object(self.ws, "invoke") as invoke:
            self.step()
            self.step("enter")
            automatic.assert_called_once_with()  # as soon as Automatic has looked at the newest selection
            self.bar.watcher.look_soon.assert_called_with()
            self.bar.remove_scene = "RORem"
            self.step("enter")
            invoke.assert_called_once_with("go", None, None)

    def test_it_waits_for_what_was_painted_last(self):
        self.bar.watcher.looks_since.return_value = []
        clock = Mock(return_value=100.0)
        self.hand.press = 99.0, "photocraft", PICTURE
        with self.strip(), patch.object(self.ws, "_remove_picked") as begins, patch.object(canvas_keys.time, "monotonic", clock):
            self.step()
            self.step("enter")
            clock.return_value = 100.5
            self.step()
            begins.assert_not_called()
            self.bar.watcher.looks_since.return_value = [(100.2, {})]
            self.step()
            begins.assert_called_once_with()
            self.step()
            begins.assert_called_once_with()  # once
            self.bar.watcher.looks_since.return_value = []
            self.step("enter")
            clock.return_value = 103.0  # PhotoCraft does not answer: with what is known
            self.step()
            self.assertEqual(begins.call_count, 2)

    def test_it_says_why_it_cannot(self):
        with self.strip(), patch.object(self.ws, "notice") as says, patch.object(self.ws, "_remove_picked") as begins:
            self.ws.strips["remove"].state = SimpleNamespace(can_remove=False, remove_reason="The engine is off.")
            self.step()
            self.step("enter")
            says.assert_called_once_with("The engine is off.")
            begins.assert_not_called()
            self.ws.strips["remove"].state = SimpleNamespace(can_remove=False, remove_reason=canvas_bar.CHECKING)
            self.step("enter")
            begins.assert_called_once_with()


class StopWhatEnterHasBegun(Rig):
    """The keyboard stays on PhotoCraft, and the pointer on the picture is never quite still: Esc stops the job all the
    same, until the artist goes on with something else."""

    def setUp(self):
        super().setUp()
        self.service.lent.use = "add"
        self.pc.update(tool="SelectionBrush")
        self.click(PICTURE)
        self.bar.watcher.looks_since.return_value = [(0.0, {})]
        self.bar.remove_scene = "RORem"
        self.ws.strips["remove"].state = SimpleNamespace(can_remove=True, remove_reason="")

    def begin(self):
        """Enter, and the job's card is there."""
        with patch.object(self.ws, "sync"), patch.object(self.ws, "invoke") as invoke:
            self.step()
            self.step("enter")
        invoke.assert_called_once_with("go", None, None)
        self.runs()

    def runs(self):
        self.service.state.snapshot.return_value = {**slim.IDLE, **slim.OTHER}
        self.service.busy.return_value = True
        self.ws.last_layout = None
        self.sync()
        self.assertEqual(self.ws.main.name, "progress")

    def ends(self):
        self.service.state.snapshot.return_value = dict(slim.IDLE)
        self.service.busy.return_value = False
        self.ws.last_layout = None
        self.sync()

    def test_esc_stops_it_wherever_the_pointer_is(self):
        self.begin()
        self.at = PICTURE[0] + 200, PICTURE[1] - 90
        self.step()
        self.assertEqual(self.wanted(), {"escape"})
        with patch.object(self.ws, "cancel_job") as cancel:
            self.step("escape")
            cancel.assert_called_once_with()
        self.ends()
        self.step()
        self.assertEqual(self.wanted(), {"enter"})

    def test_it_goes_before_a_card_that_is_open(self):
        self.begin()
        self.ws.notice("One moment.")
        with patch.object(self.ws, "cancel_job") as cancel:
            self.step("escape")
            cancel.assert_called_once_with()
        self.assertIsNotNone(self.ws.toast)
        self.ends()
        self.step("escape")
        self.assertIsNone(self.ws.toast)

    def test_not_once_the_artist_goes_on(self):
        self.begin()
        self.hand.press = time.monotonic() + 1, "photocraft", PICTURE
        self.step()
        self.assertEqual(self.wanted(), set())

    def test_a_result_that_is_made_is_never_thrown_away(self):
        self.begin()
        self.service.state.snapshot.return_value = {**slim.IDLE, **slim.OTHER, "candidatesDone": 1}
        self.step()
        self.assertEqual(self.wanted(), set())

    def test_nor_for_a_job_that_was_begun_another_way(self):
        self.runs()
        self.step()
        self.assertEqual(self.wanted(), set())

    def test_a_dialog_or_a_menu_of_photocrafts_goes_first(self):
        self.begin()
        self.pc["chrome"] = {**CANVAS, "dialog": True}
        self.assertEqual(self.keys._esc(self.pc), "")
        self.pc["chrome"] = dict(CANVAS)
        self.assertEqual(self.keys._esc(self.pc), "ours")
        self.hand.menus = time.monotonic() + 1
        self.assertEqual(self.keys._esc(self.pc), "")

    def test_also_while_automatic_still_looks_at_it(self):
        self.bar.remove_scene = AUTO
        with patch.object(self.ws, "_remove_picked", side_effect=lambda: setattr(self.bar, "_quick_remove", "a")):
            self.step()
            self.step("enter")
        self.step()
        self.assertEqual(self.wanted(), {"enter", "escape"})
        self.step("escape")
        self.assertEqual(self.bar._quick_remove, "")
        self.step()
        self.assertEqual(self.wanted(), {"enter"})

    def test_behind_picks_that_still_run(self):
        with patch.object(canvas_keys, "only_picks", return_value=True), patch.object(self.ws.picks, "cancel") as cancel, \
                patch.object(self.ws, "invoke"):
            self.step()
            self.step("enter")
            self.step("escape")
            cancel.assert_called_once_with()

    def test_where_windows_refuses_the_key_the_jobs_card_takes_the_keyboard(self):
        self.tether.has.return_value = False
        with patch.object(tk.Toplevel, "focus_force") as takes:
            self.begin()
            takes.assert_called_once_with()


class PageKeys(Rig):
    def test_only_over_a_card_with_more_on_it(self):
        self.ws.panel("settings")
        card = self.ws.side
        self.under = card.window
        self.step()
        self.assertEqual(self.wanted(), {"escape"})  # all of it shows
        card.vertical.place(x=0, y=0, width=10, height=50)
        with patch.object(card, "page") as page:
            self.step()
            self.assertEqual(self.wanted(), {"escape", "page_up", "page_down"})
            self.step("page_down")
            self.step("page_up")
            self.assertEqual([call.args for call in page.call_args_list], [(1,), (-1,)])
            self.under = None
            self.step()
            self.assertEqual(self.wanted(), {"escape"})


class TallCards(Rig):
    SIZE = 1000, 560

    def tall(self):
        self.tether.rect.return_value = self.tether.client_rect.return_value = (0, 0, *self.SIZE)
        self.pc["chrome"] = None
        self.ws.panel("help")
        self.bar.root.update_idletasks()
        return self.ws.side

    def test_the_title_and_the_cross_stay(self):
        card = self.tall()
        self.assertTrue(card.scrolls)
        self.assertIsNone(card.above)
        card._scrolled("0.2", "0.8")
        self.assertEqual(card.above.winfo_manager(), "place")
        words = [w["text"] for w in contract.widgets(card.above, tk.Label)]
        self.assertIn("Help and shortcuts", words)
        (cross,) = contract.widgets(card.above, tk.Button)
        self.assertEqual(str(cross["takefocus"]), "0")
        card._scrolled("0.0", "0.6")
        self.assertEqual(card.above.winfo_manager(), "")
        card._scrolled("0.3", "0.9")
        cross.invoke()
        self.assertIsNone(self.ws.side)

    def test_the_title_that_stays_has_the_same_buttons(self):
        self.tether.rect.return_value = self.tether.client_rect.return_value = (0, 0, *self.SIZE)
        self.pc["chrome"] = None
        self.bar.prefs["prompts"] = [f"a fox in the snow, number {n}" for n in range(30)]
        self.ws.navigate("generate")
        for panel, more in (("settings", ["?"]), ("history", ["Clear history"]), ("references", ["Model   ▾"])):
            with self.subTest(panel):
                self.ws.panel(panel)
                card = self.ws.side
                card.vertical.place(x=0, y=0, width=10, height=50)
                card._scrolled("0.2", "0.8")
                there, stays = ([b["text"] for b in contract.widgets(head, tk.Button)] for head in (card.heading, card.above))
                self.assertEqual(there, ["", *more])
                self.assertEqual(stays, there)
        with patch.object(self.bar, "open_guide") as opens:
            self.ws.panel("settings")
            self.ws.side.vertical.place(x=0, y=0, width=10, height=50)
            self.ws.side._scrolled("0.2", "0.8")
            list(contract.widgets(self.ws.side.above, tk.Button))[1].invoke()
            opens.assert_called_once_with()

    def test_a_card_that_shows_everything_has_one_title(self):
        self.ws.panel("settings")
        self.ws.side._scrolled("0.0", "1.0")
        self.assertIsNone(self.ws.side.above)

    def test_the_scroll_bar_has_the_colours_of_the_card(self):
        card = self.tall()
        for bar in (card.vertical, card.horizontal):
            self.assertIsInstance(bar, cw.ScrollBar)
            self.assertEqual(bar["bg"], cw.BG)
        self.assertEqual([w for w in contract.widgets(card.window, tk.Scrollbar)], [])

    def test_the_bar_moves_and_pages(self):
        view = Mock()
        bar = cw.ScrollBar(self.bar.root, orient="vertical", command=view, width=11)
        with patch.object(bar, "winfo_height", return_value=200), patch.object(bar, "winfo_width", return_value=11):
            bar.set("0.0", "0.5")
            self.assertEqual((bar.get(), bar._ends()), ((0.0, 0.5), (0, 100)))
            bar._press(SimpleNamespace(x=5, y=150))
            view.assert_called_once_with("scroll", 1, "pages")
            bar._press(SimpleNamespace(x=5, y=20))
            bar._drag(SimpleNamespace(x=5, y=70))
            view.assert_called_with("moveto", 0.25)
            bar._let_go(None)
            bar._drag(SimpleNamespace(x=5, y=90))
            self.assertEqual(view.call_count, 2)
            bar.set("0.5", "0.501")
            self.assertEqual(round(bar._ends()[1] - bar._ends()[0]), 28)  # a grip one can hit

    def test_the_keyboard_scrolls_along(self):
        card = self.tall()
        with patch.object(card, "viewport") as view, patch.object(type(card), "scrolls", True), \
                patch.object(card.body, "winfo_height", return_value=1000), \
                patch.object(card.body, "winfo_rooty", return_value=0):
            card.shows, view.canvasy.return_value = 400, 0
            for top, moves in ((100, None), (700, 0.336), (380, 0.016)):
                part = Mock(spec=tk.Button)
                part.winfo_rooty.return_value, part.winfo_height.return_value = top, 30
                view.yview_moveto.reset_mock()
                card.show_part(part)
                with self.subTest(top):
                    if moves is None:
                        view.yview_moveto.assert_not_called()
                    else:
                        self.assertAlmostEqual(view.yview_moveto.call_args.args[0], moves)

    def test_page_down_in_the_card_itself(self):
        card = self.tall()
        with patch.object(card, "page") as page:
            self.assertEqual(card._page_key(SimpleNamespace(widget=card.body), 1), "break")
            page.assert_called_once_with(1)
            box = tk.Text(card.body)
            self.assertIsNone(card._page_key(SimpleNamespace(widget=box), 1))  # it has pages of its own


class WithoutAMouse(Rig):
    def setUp(self):
        super().setUp()
        self.focused = []
        for kind in (tk.Toplevel, tk.Canvas, tk.Button, tk.Entry, cw.PromptText):
            for name in ("focus_force", "focus_set"):
                stub = patch.object(kind, name, autospec=True, side_effect=lambda widget: self.focused.append(widget))
                stub.start()
                self.addCleanup(stub.stop)
        self.hints = patch.object(ui, "point_out").start()
        self.addCleanup(patch.stopall)

    def strip(self):
        return next((strip for strip in self.ws.strips.values() if strip.at), None)

    def where(self):
        strip = self.strip()
        return (strip.name, strip.at) if strip is not None else None

    def go(self, *keys):
        for key in keys:
            name, _, shift = key.partition("+")
            self.keys.key(self.strip(), SimpleNamespace(keysym=name, state=1 if shift else 0))
        return self.where()

    def begin(self):
        self.step(TOOLS)
        return self.where()

    def test_onto_the_tool_in_use_with_a_frame_and_its_hint(self):
        self.assertEqual(self.begin(), ("operations", "remove"))
        self.assertTrue(self.ws._on_keys)
        self.assertIn(self.ws.strips["operations"].window, self.focused)
        self.assertEqual(self.hints.call_args.args[1].title, "Remove an object")
        images = self.ws.strips["operations"].cv.find_all()
        self.ws.strips["operations"].frame(None)
        self.assertEqual(len(self.ws.strips["operations"].cv.find_all()), len(images) - 1)  # the frame

    def test_the_arrows_and_tab_go_on(self):
        self.begin()
        self.assertEqual(self.go("Left"), ("operations", "expand"))
        self.assertEqual(self.go("Left", "Left", "Tab"), ("operations", "fill"))
        self.assertEqual(self.go("Tab+shift"), ("operations", "select"))
        self.assertEqual(self.go("End", "Right"), ("engine", "engine"))
        self.assertEqual(self.go("Right"), ("engine", "save"))
        self.assertEqual(self.go("Right", "Right", "Right"), ("remove", "method"))
        self.assertEqual(self.go("Right"), ("remove", "add"))
        self.assertEqual(self.go("End", "Right"), ("operations", "visibility"))  # and round again
        self.assertEqual(self.go("Left")[0], "remove")
        self.assertEqual(self.go("Up"), ("operations", "remove"))
        self.assertEqual(sum(bool(strip.at) for strip in self.ws.strips.values()), 1)

    def test_down_to_what_comes_next(self):
        self.begin()
        strip = self.ws.strips["remove"]
        for can, action in ((False, "add"), (True, "go")):
            strip.state = replace(strip.state, can_remove=can)
            self.keys.onto("operations", "remove")
            self.assertEqual(self.go("Down"), ("remove", action))

    def test_enter_and_space_press(self):
        self.begin()
        self.go("Left")
        with patch.object(self.ws, "invoke") as invoke:
            self.go("Return")
            self.go("Return")  # still held down: it repeats, and presses nothing more
            self.assertEqual([call.args[0] for call in invoke.call_args_list], ["expand"])
            ui.enter_is_up(self.bar.root)
            self.go("space")
            self.assertEqual(invoke.call_count, 2)
        at = invoke.call_args.args[2]
        self.assertEqual(self.ws.strips["operations"]._hit(at)[0], "expand")  # menus open where it is

    def test_a_tool_leads_into_its_card(self):
        self.begin()
        self.go("Left", "Left", "Return")  # Edit
        self.assertEqual((self.ws.mode, self.where()), ("fill", None))
        self.assertIs(self.keys.inside, self.ws.main)
        self.assertIs(self.focused[-1], self.ws.main.field)

    def arrow(self, card, widget, keysym):
        """An arrow key in a card; what has the keyboard then, or None when the key was left to ``widget``."""
        self.focused.clear()
        said = card._arrow_key(SimpleNamespace(widget=widget, keysym=keysym))
        self.assertEqual(said, "break" if self.focused else None)
        return self.focused[-1] if self.focused else None

    def test_the_arrows_go_on_in_a_card(self):
        self.ws.panel("settings")
        card = self.ws.side
        self.keys.into(card, back=("engine", "settings"))
        first = card.first()
        second = self.arrow(card, first, "Down")
        self.assertIs(first, card.interface_size)  # it is the first entry
        self.assertEqual(second["text"], "Save a picture…")
        self.assertIs(self.arrow(card, second, "Left"), first)
        self.assertIs(self.arrow(card, second, "Up"), first)
        self.assertIs(self.arrow(card, card.window, "Right"), first)  # on none of them yet
        last = self.arrow(card, card.window, "Up")
        self.assertIs(self.arrow(card, self.arrow(card, last, "Down"), "Up"), last)  # and round again
        for key in ("Up", "Down", "Left", "Right"):
            self.assertTrue(card.window.bind(f"<{key}>"))
        self.assertTrue(self.ws._on_keys)

    def test_what_has_a_use_for_the_arrows_keeps_them(self):
        self.ws.panel("settings")
        card = self.ws.side
        for kind in (tk.Entry, tk.Text, tk.Scale, tk.Listbox):
            self.assertIsNone(self.arrow(card, kind(card.body), "Down"), kind)
        number = tk.Button(card.body)
        number.bind("<Left>", lambda _event: None)
        number.pack()
        self.assertIsNone(self.arrow(card, number, "Left"))
        self.assertIsNotNone(self.arrow(card, number, "Up"))

    def test_up_from_the_tools_card_to_the_toolbar(self):
        self.begin()
        self.go("Left", "Left", "Return")  # Edit
        card = self.ws.main
        first = next(canvas_card._controls(card.body))
        self.arrow(card, first, "Up")
        self.assertEqual(self.where(), ("operations", "fill"))
        self.ws.main.name = "progress"  # the tools rest
        self.keys.into(card)
        self.assertFalse(self.keys.back_up())
        self.ws.main.name = "fill"

    def test_a_control_that_goes_hands_the_frame_on(self):
        """The × beside "Selected" goes with the selection. The frame stayed on it, on nothing, and Enter did nothing more."""
        for gone in ("deselect", "refine"):
            with self.subTest(gone):
                self.pc.update(selection=[10, 10, 400, 300], selectionKey="s1")
                self.sync()
                self.begin()
                self.keys.onto("remove", gone)
                self.assertEqual(self.where(), ("remove", gone))
                self.step()
                self.assertEqual(self.where(), ("remove", gone))
                self.pc.update(selection=None, selectionKey="")
                self.sync()
                self.step()
                self.assertEqual(self.where(), ("remove", "add"))
        with patch.object(self.ws, "invoke") as invoke:
            self.go("space")
        self.assertEqual(invoke.call_args.args[0], "add")

    def test_onto_the_line_over_the_remove_bar_and_back(self):
        """After Keep it offers Save a picture…, on a card of its own."""
        self.ws.tell("Kept.", actions=("save", "bring"))
        said = self.ws.said
        self.assertIsNotNone(said.point)
        for start, key in ((("remove", "End"), "Right"), (("operations", "Home"), "Left")):
            with self.subTest(key):
                self.begin()
                self.keys.onto(start[0])
                came_from = self.go(start[1])
                self.go(key)
                self.assertIs(self.keys.inside, said)
                save = said.line.buttons["save"]
                self.assertIs(self.focused[-1], save)  # not its ×, which stands first
                self.assertIs(self.arrow(said, save, "Right"), said.line.buttons["bring"])
                self.assertIs(self.arrow(said, save, "Left"), said.line.buttons["close"])
                self.arrow(said, said.line.buttons["close"], "Left")
                self.assertEqual(self.where(), came_from)
        self.go("Left")
        self.ws.dismiss()
        self.step()
        self.assertEqual(self.where()[0], "operations")

    def test_a_button_of_a_card_opens_one_that_the_keyboard_goes_into(self):
        """Save a picture… opened its card, and nobody without a mouse got to the name and to Save."""
        for tool, card in (("remove", "said"), ("fill", "main")):
            with self.subTest(tool):
                self.ws.navigate(tool)
                self.sync()
                self.ws.tell("Kept.", actions=("save", "bring"))
                came_from = self.begin()
                self.keys.into(getattr(self.ws, card), back=came_from)
                line = getattr(self.ws, card)
                save = next(b for b in contract.widgets(line.window, tk.Button) if b["text"] == "Save a picture…")
                for _again in range(2):
                    save.invoke()
                    self.assertEqual(self.ws.side_key, "save")
                    self.step()
                    self.assertIs(self.keys.inside, self.ws.side)
                    self.assertIs(self.focused[-1].winfo_toplevel(), self.ws.side.window)
                    self.assertTrue(self.ws._on_keys)
                    self.begin()  # up to the toolbar and down again: the button leads into the same card once more
                    self.keys.into(line, back=came_from)
                    self.step()
                    self.assertIs(self.keys.inside, line)
                save.invoke()
                self.step()
                self.ws.panel("help")  # another one in its place
                self.step()
                self.assertIs(self.keys.inside, self.ws.side)
                self.ws.side.close()
                self.step()
                self.assertIs(self.keys.inside, line)
                self.assertIs(self.focused[-1], line.first())
                self.assertTrue(self.keys.back_up())
                self.assertEqual(self.where(), came_from)
                self.keys.leave()

    def test_a_card_that_comes_while_somebody_types_or_holds_the_original_does_not_take_the_keyboard(self):
        self.ws.navigate("fill")
        self.sync()
        self.begin()
        self.keys.into(self.ws.main)
        with patch.object(self.bar.root, "focus_get", return_value=self.ws.main.field) as focus:
            self.ws.panel("settings")
            self.step()
            self.assertIs(self.keys.inside, self.ws.main)
            focus.side_effect = KeyError("popdown")
            self.step()
            self.assertIs(self.keys.inside, self.ws.main)
        self.ws._hold_original = True  # with the space bar: its release must reach the button
        self.step()
        self.assertIs(self.keys.inside, self.ws.main)
        self.ws._hold_original = False
        self.step()
        self.assertIs(self.keys.inside, self.ws.side)

    def test_from_compare_back_to_the_results_and_then_to_the_tool(self):
        self.begin()
        contract.canvas.CanvasTests._waiting_results(self.fixture)
        self.ws.last_layout = None
        self.sync()
        self.step()
        results = self.ws.main
        self.assertEqual((results.name, self.keys.inside), ("results", results))
        self.ws.panel("compare")
        self.step()
        self.assertIs(self.keys.inside, self.ws.side)
        self.ws.side.close()
        self.step()
        self.assertIs(self.keys.inside, results)
        self.service.layers = []
        self.service.state.snapshot.return_value = dict(slim.IDLE)
        self.ws.last_layout = None
        self.sync()
        self.step()
        self.assertEqual(self.where(), ("operations", "remove"))

    def test_into_settings_and_back_again(self):
        self.begin()
        self.go("End", "Right", "Right", "Right", "Return")
        self.assertEqual(self.ws.side_key, "settings")
        card = self.keys.inside
        self.assertIs(card, self.ws.side)
        self.ws.panel("help")  # a line in it was pressed
        self.keys.step()
        self.assertIs(self.keys.inside, self.ws.side)
        self.ws.side.close()
        self.keys.step()
        self.assertEqual(self.where(), ("engine", "settings"))

    def test_from_settings_into_the_setup(self):
        self.ws.panel("settings")
        self.keys.into(self.ws.side, back=("engine", "settings"))
        self.ws._drop("side")
        self.keys._walk_on()
        self.assertEqual(self.where(), ("engine", "settings"))
        guide = Mock(closed=False, point=(10, 10), scrolls=False)
        guide.first.return_value = None
        self.ws.guide = guide  # a moment later
        with patch.object(ui, "hide_tip") as hide:
            self.keys._walk_on()
        self.assertIs(self.keys.inside, guide)
        hide.assert_called_once_with(self.ws.strips["engine"].window)  # the hint of Settings goes with the frame
        self.keys.onto("engine", "settings")
        self.keys._awaits = time.monotonic() - 1  # one that comes by itself, later on
        self.keys._guide = None
        self.keys._walk_on()
        self.assertEqual(self.where(), ("engine", "settings"))
        self.ws.guide = None

    def test_after_a_keep_it_waits_for_the_bars(self):
        """For a moment nothing of Roodini was on the screen. The keyboard was PhotoCraft's then, and the picture's name went into its Opacity."""
        def kept():
            self.ws._on_keys, self.keys._since = True, float("inf")
            self.keys.inside = SimpleNamespace(name="results", closed=True, point=None)
            for strip in self.ws.strips.values():
                strip.hide()
            self.keys._walk_on()

        kept()
        self.assertTrue(self.keys.walking)
        with patch.object(canvas_keys.time, "monotonic", return_value=time.monotonic() + canvas_keys.PATIENCE + 1):
            self.keys._walk_on()
        self.assertFalse(self.keys.walking, "not for ever")
        kept()
        self.ws.told = canvas_say.told("Kept. It is not saved yet.", level="done", actions=("save", "others"), tool="remove")
        self.ws.last_layout = None
        self.sync()
        self.keys._walk_on()
        self.assertIs(self.keys.inside, self.ws.said)

    def test_the_card_begins_under_its_title(self):
        self.ws.panel("settings")
        self.assertIs(self.ws.side.first(), self.ws.side.interface_size)
        self.ws.panel("help")
        self.assertEqual(self.ws.side.first()["text"], "Open the guide")
        for button in contract.widgets(self.ws.side.body, tk.Button):
            if button.master is not self.ws.side.heading:
                button.configure(state="disabled")
        self.assertIs(self.ws.side.first().master, self.ws.side.heading)  # nothing else: its cross

    def test_while_results_wait_it_goes_to_keep(self):
        contract.canvas.CanvasTests._waiting_results(self.fixture)
        self.ws.last_layout = None
        self.begin()
        self.assertIs(self.keys.inside, self.ws.main)
        self.assertEqual(self.ws.main.name, "results")
        self.assertIs(self.ws.main.wants, self.ws.main.results.keep_button)

    def test_it_goes_along_with_the_job(self):
        """From the green button onto the job's card, on none of its controls: a second Enter must not press Cancel. Then
        onto Keep, and after Keep back to the tool that did it, not to the one whose card was open before."""
        self.begin()
        self.keys._back = ("operations", "select")
        self.keys.onto("remove", "go")
        self.service.state.snapshot.return_value = {**slim.IDLE, **slim.OTHER}
        self.service.busy.return_value = True
        self.ws.last_layout = None
        self.sync()
        self.focused.clear()
        self.keys.step()
        self.assertEqual((self.ws.main.name, self.where()), ("progress", None))
        self.assertIs(self.keys.inside, self.ws.main)
        self.assertEqual([w for w in self.focused if not isinstance(w, tk.Toplevel)], [])
        self.service.busy.return_value = False
        contract.canvas.CanvasTests._waiting_results(self.fixture)
        self.ws.last_layout = None
        self.sync()
        self.focused.clear()
        self.tether.front.return_value = ""  # they read their mail meanwhile
        self.keys.step()
        self.assertEqual(self.focused, [])
        self.tether.front.return_value = "photocraft"
        self.keys.step()
        self.assertEqual(self.ws.main.name, "results")
        self.assertIs(self.focused[-1], self.ws.main.results.keep_button)
        self.service.layers = []
        self.service.state.snapshot.return_value = dict(slim.IDLE)
        self.ws.last_layout = None
        self.sync()
        self.keys.step()
        self.assertEqual(self.where(), ("operations", "remove"))

    def test_after_more_it_goes_onto_keep_once_the_new_result_is_there(self):
        """Keep is off until then. The keyboard went onto a small picture that was made anew a moment later: Enter kept nothing
        any more, and Tab began at the top."""
        for hand in (False, True):  # also where the photo stays, because the mouse has come to the card
            with self.subTest(hand=hand):
                self.begin()
                contract.canvas.CanvasTests._waiting_results(self.fixture)
                state, one = self.service.state.snapshot.return_value, self.service.layers[0]
                self.sync()
                self.keys.step()
                self.assertIs(self.focused[-1], self.ws.main.results.keep_button)
                state.update({**slim.IDLE, **slim.OTHER, "variations": ["Edit"], "variationSet": 1, "shown": 0})
                self.service.busy.return_value = True
                self.sync()
                self.keys.step()
                self.service.busy.return_value = False
                self.service.layers = [one, *(SimpleNamespace(**vars(one)) for _ in range(2))]
                state.update(state="done", variations=["Edit"] * 3)
                self.sync()
                self.focused.clear()
                self.keys.step()
                results = self.ws.main.results
                self.assertIs(self.keys.inside, self.ws.main)
                self.assertEqual([w for w in self.focused if not isinstance(w, tk.Toplevel)], [], "nothing on it works yet")
                self.service.show_variation.side_effect = lambda i, state=state: state.update(shown=i)
                with patch.object(results.keep_button, "winfo_viewable", return_value=True), \
                        patch.object(results, "_hand_on_it", return_value=hand):
                    results._show_fresh()
                if not hand:
                    self.keys.step()
                    self.assertEqual([w for w in self.focused if not isinstance(w, tk.Toplevel)], [], "it is on its way")
                    done, told = self.bar.calls.get(timeout=5)
                    done(*told)
                self.tether.front.return_value = ""  # they read their mail meanwhile
                self.keys.step()
                self.assertEqual([w for w in self.focused if not isinstance(w, tk.Toplevel)], [])
                self.tether.front.return_value = "photocraft"
                self.keys.step()
                keep = results.keep_button
                self.assertIs(self.focused[-1], keep)
                self.assertEqual((keep["text"].strip(), str(keep["state"])), ("Keep only 1" if hand else "Keep only 2", "normal"))
                count = len(self.focused)
                self.keys.step()
                self.assertEqual(len(self.focused), count, "once: then it is where the person moves it")
                self.service.layers = []
                self.service.state.snapshot.return_value = dict(slim.IDLE)
                self.sync()
                self.keys.step()

    def test_esc_and_a_press_of_the_mouse_end_it(self):
        self.tether.front.return_value = "roodini"
        self.begin()
        self.tether.give_back.reset_mock()
        self.assertIsNone(self.go("Escape"))
        self.tether.give_back.assert_called_once_with()
        self.assertFalse(self.ws._on_keys)
        self.begin()
        self.tether.give_back.reset_mock()
        self.hand.press = time.monotonic() + 1, "photocraft", PICTURE
        self.keys.step()
        self.assertIsNone(self.where())
        self.assertFalse(self.ws._on_keys)
        self.tether.give_back.assert_not_called()  # the press has done that, or has given it to a card

    def test_the_brush_gives_the_keyboard_to_the_picture(self):
        self.begin()
        self.keys.onto("remove", "add")
        self.tether.front.return_value = "roodini"
        with patch.object(self.ws, "invoke") as invoke:
            self.go("Return")
        self.assertEqual(invoke.call_args.args[0], "add")
        self.assertIsNone(self.where())

    def test_on_linux_after_a_click_on_roodini(self):
        self.tether.available = False
        self.keys._listen("x11")
        name = next(line.split("[", 1)[1].split()[0] for line in self.bar.root.bind_all("<Control-Alt-Key-k>").splitlines()
                    if "[" in line)
        self.assertEqual(self.bar.root.tk.call(name, *["2"] * 19), "break")
        self.assertEqual(self.where(), ("operations", "remove"))
        self.keys._stop()
        self.assertEqual((self.where(), self.ws._on_keys), (None, False))
        self.tether.available = True

    def test_from_the_kangaroo_too(self):
        self.bar.hide()
        self.assertTrue(self.bar.gui_hidden)
        self.begin()
        self.assertFalse(self.bar.gui_hidden)
        self.assertEqual(self.where(), ("operations", "remove"))

    def test_after_a_click_the_keys_do_nothing_there(self):
        strip = self.ws.strips["operations"]
        with patch.object(self.ws, "invoke") as invoke:
            self.assertIsNone(self.keys.key(strip, SimpleNamespace(keysym="Return", state=0)))
        invoke.assert_not_called()


class ButtonsAndEnter(Rig):
    def test_every_button_and_switch(self):
        pressed = []
        frame = tk.Frame(self.bar.root)
        ticked = tk.BooleanVar(frame, False)
        button = cw.button(frame, "Add it", lambda: pressed.append("button"))
        switch = cw.check(frame, "Shadows", ticked)
        for key in ("<Return>", "<KP_Enter>"):
            for widget in (button, switch):
                self.assertTrue(self.bar.root.bind_class(widget.winfo_class(), key))
        self.assertEqual(ui._enter_presses(SimpleNamespace(widget=button)), "break")
        ui.enter_is_up(self.bar.root)
        ui._enter_presses(SimpleNamespace(widget=switch))
        self.assertEqual((pressed, ticked.get()), (["button"], True))
        ui._enter_presses(SimpleNamespace(widget=button))  # the same press goes on
        self.assertEqual(pressed, ["button"])
        self.bar.root._roodini_enter = time.monotonic() - 2  # its end was never heard: the window went away
        ui._enter_presses(SimpleNamespace(widget=button))
        self.assertEqual(pressed, ["button"] * 2)

    @unittest.skipUnless(sys.platform == "win32", "Tk draws the frame itself elsewhere")
    def test_windows_gets_a_frame_that_is_seen(self):
        frame = tk.Frame(self.bar.root)
        for tone, ink in (("", cw.FOCUS), ("go", cw.FOCUS)):
            button = cw.button(frame, "Find", lambda: None, tone=tone)
            before = set(frame.winfo_children())
            name = next(line.split("[", 1)[1].split()[0] for line in button.bind("<FocusIn>").splitlines() if "[" in line)
            button.tk.call(name, *["2"] * 19)
            sides = set(frame.winfo_children()) - before
            self.assertEqual((len(sides), {side["bg"] for side in sides}), (4, {ink}))
            name = next(line.split("[", 1)[1].split()[0] for line in button.bind("<FocusOut>").splitlines() if "[" in line)
            button.tk.call(name, *["2"] * 19)
            self.assertEqual(set(frame.winfo_children()), before)
        one, other = (cw.button(frame, words, lambda: None) for words in ("One", "Two"))
        for button in (one, other):
            name = next(line.split("[", 1)[1].split()[0] for line in button.bind("<FocusIn>").splitlines() if "[" in line)
            button.tk.call(name, *["2"] * 19)
        self.assertEqual(len(set(frame.winfo_children()) - before - {one, other}), 4)  # never two at a time


class ShortcutsOfPhotoCraft(Rig):
    CTRL, SHIFT, ALT = 4, 1, 0x20000

    def key(self, keysym, *, state=4, code=0x53, widget=None):
        self.tether.give_back.reset_mock()
        self.tether.replay.reset_mock()
        self.tether.give_back.return_value = True
        said = self.keys.pass_on(SimpleNamespace(keysym=keysym, state=state, keycode=code, widget=widget or self.bar.root))
        return said == "break" and self.tether.give_back.called and self.tether.replay.called

    def test_they_go_to_the_picture(self):
        self.assertTrue(self.key("s"))
        self.tether.replay.assert_called_once_with(0x53, shift=False)
        self.assertTrue(self.key("S", state=self.CTRL | self.SHIFT))
        self.tether.replay.assert_called_once_with(0x53, shift=True)
        for keysym in ("z", "0", "plus", "bracketleft"):
            self.assertTrue(self.key(keysym), keysym)
        for keysym, state in (("s", 0), ("o", self.CTRL | self.ALT), ("Control_L", self.CTRL), ("Left", self.CTRL)):
            self.assertFalse(self.key(keysym, state=state), keysym)

    def test_a_text_field_keeps_its_own(self):
        field = tk.Entry(self.bar.root)
        for keysym in "acvxzy":
            self.assertFalse(self.key(keysym, widget=field), keysym)
        for keysym in ("s", "o", "0", "minus"):
            self.assertTrue(self.key(keysym, widget=field), keysym)

    def test_the_keys_that_would_change_a_box_of_lines(self):
        self.step()
        self.assertTrue(self.bar.root.bind_all("<Control-KeyPress>"))
        for letter in "onp":
            self.assertNotIn("tk::TextInsert", self.bar.root.bind_class("Text", f"<Control-Key-{letter}>"))

    def test_nothing_is_typed_while_photocraft_does_not_answer(self):
        self.tether.give_back.return_value = False
        self.tether.replay.reset_mock()
        self.keys.pass_on(SimpleNamespace(keysym="s", state=4, keycode=0x53, widget=self.bar.root))
        self.tether.replay.assert_not_called()

    def test_what_windows_is_told(self):
        found = Tether.__new__(Tether)
        found.available, found.user32 = True, Mock()
        for down, shift, expected in (
                (set(), False, [(0x11, 0), (0x53, 0), (0x53, 2), (0x11, 2)]),
                ({0x11, 0x53}, False, [(0x53, 2), (0x53, 0), (0x53, 2)]),  # both still held
                ({0x11}, True, [(0x10, 0), (0x53, 0), (0x53, 2), (0x10, 2)])):
            found.user32.reset_mock()
            found.user32.GetAsyncKeyState.side_effect = lambda key, down=down: 0x8000 if key in down else 0
            found.replay(0x53, shift=shift)
            self.assertEqual([(call.args[0], call.args[2]) for call in found.user32.keybd_event.call_args_list], expected)


class TheWorker(unittest.TestCase):
    """win_shortcut: Ctrl+Alt+K beside Ctrl+Alt+O, and where the last press went."""

    def setUp(self):
        self.tether = Mock(hwnd=11)
        self.tether.focused_thread.return_value = 12
        self.tether.sample_toggle.return_value = self.tether.sample_tools.return_value = False
        self.api = Mock()
        self.api.layout.return_value, self.api.safe.return_value = 17, True
        self.api.register.return_value = self.api.register_tools.return_value = self.api.take.return_value = True
        self.api.messages.return_value = []
        self.keys = win_shortcut.WinToggle(self.tether, self.api)

    def step(self, *messages):
        self.api.messages.return_value = list(messages)
        self.keys._step()

    def test_taken_once_and_given_back_with_the_front(self):
        self.step()
        self.step(TOOLS)
        self.api.register_tools.assert_called_once_with()
        self.assertEqual((self.keys.pressed(TOOLS), self.keys.pressed(TOOLS)), (True, False))
        self.tether.focused_thread.return_value = 0
        self.step()
        self.step()
        self.api.release_tools.assert_called_once_with()

    def test_where_it_writes_a_letter_only_the_left_alt_counts(self):
        self.api.safe.side_effect = lambda _layout, key=0x4F: key == 0x4F
        self.tether.sample_tools.return_value = True
        self.step()
        self.api.register_tools.assert_not_called()
        self.assertTrue(self.keys.pressed(TOOLS))
        self.api.register.assert_called_once_with()

    def test_a_program_that_has_it_keeps_it(self):
        self.api.register_tools.return_value = False
        self.tether.sample_tools.return_value = True
        self.step()
        self.step()
        self.api.register_tools.assert_called_once_with()  # again after a while
        self.assertFalse(self.keys.pressed(TOOLS))

    def test_what_windows_is_asked_for(self):
        native = win_shortcut._Windows.__new__(win_shortcut._Windows)
        native.user = Mock()
        native.user.RegisterHotKey.return_value = 1
        self.assertTrue(native.register_tools())
        native.user.RegisterHotKey.assert_called_once_with(None, win_shortcut._TOOLS_ID, 0x4003, 0x4B)
        ids = [win_shortcut._ID, win_shortcut._TOOLS_ID, *(code for code, _key in win_shortcut.KEYS.values())]
        self.assertEqual(len(set(ids)), len(ids))
        sent = [(win_shortcut._TOOLS_ID, 0x4B << 16 | 3)]

        def peek(message, *_args):
            if not sent:
                return 0
            message._obj.wParam, message._obj.lParam = sent.pop(0)
            return 1

        native.user.PeekMessageW.side_effect = peek
        self.assertEqual(list(native.messages()), [TOOLS])

    def test_a_key_is_taken_once_it_is_up(self):
        """The Esc that has just ended a lasso in PhotoCraft is still down, and would close the card as well."""
        self.keys.want("escape", True)
        self.api.held.return_value = True
        self.step()
        self.api.take.assert_not_called()
        self.api.held.return_value = False
        self.step()
        self.api.take.assert_called_once_with("escape")

    def test_nobody_looks_elsewhere(self):
        found = Tether.__new__(Tether)
        self.assertIsNone(found.hand())
        found.shortcut = self.keys
        self.keys.worker = Mock()
        self.keys.hand = Mock()
        self.assertIs(found.hand(), self.keys.hand)


class Desk:
    """What hands._Windows tells, from sets of keys that are down and of keys that were tapped since the last question."""

    def __init__(self):
        self.down, self.tapped, self.at, self.shape = set(), set(), (5, 6), pen.SHOWN
        self.whose, self.in_front = "photocraft", True
        self.asks_for_a_file = False  # Windows' own window of PhotoCraft's has the keyboard

    def pointer(self):
        return *self.at, self.shape

    def under(self, x, y):
        return self.whose

    def front(self):
        return self.in_front

    def main(self):
        return self.in_front and not self.asks_for_a_file

    def swapped(self):
        return False

    def state(self, code):
        tapped = code in self.tapped
        self.tapped.discard(code)
        return code in self.down, tapped

    def others(self):
        return any([any(self.state(code)) for code in win_shortcut.hands.OTHERS])


class TheHand(unittest.TestCase):
    """win_shortcut.Hand: what was done last in PhotoCraft."""

    MOUSE, TAB, ESC, CTRL, ALT, F10 = 0x01, 0x09, 0x1B, 0x11, 0x12, 0x79

    def setUp(self):
        self.desk = Desk()
        self.hand = win_shortcut.Hand(self.desk)
        self.look()

    def look(self, *down, tapped=()):
        """One look with these keys and buttons down."""
        self.desk.down = set(down)
        self.desk.tapped.update(tapped)
        self.hand.look()

    def test_the_last_press(self):
        hand = win_shortcut.Hand(self.desk)
        self.desk.down = {self.MOUSE}
        hand.look()  # it was down before anybody looked
        self.assertIsNone(hand.press)
        self.look(self.MOUSE)
        press = self.hand.press
        self.assertEqual(press[1:], ("photocraft", (5, 6)))
        self.assertLessEqual(self.hand.released, press[0])
        self.look(self.MOUSE)
        self.assertIs(self.hand.press, press)
        self.look()
        self.assertGreaterEqual(self.hand.released, press[0])
        self.desk.whose = ""  # another program
        self.look(0x02)
        self.assertIs(self.hand.press, press)

    def test_a_tap_on_a_touchpad_is_a_press(self):
        """It is down for some milliseconds only: over between two looks."""
        self.look(tapped=[self.MOUSE])
        when, *press = self.hand.press
        self.assertEqual(press, ["photocraft", (5, 6)])
        self.assertEqual(self.hand.released, when)
        first = self.hand.press
        self.look()
        self.assertIs(self.hand.press, first)
        self.look(self.MOUSE)
        self.look(tapped=[self.MOUSE])  # let go, and Windows' note of that same press comes only now
        self.assertIsNot(self.hand.press, first)
        second = self.hand.press
        self.look()
        self.assertIs(self.hand.press, second)
        self.look(self.ALT)
        self.look(self.ALT, tapped=[self.MOUSE])
        self.look()
        self.assertEqual(self.hand.menus, NEVER)  # painted with Alt

    def menu(self, *looks):
        """Whether these looks in a row, each a tuple of keys that are down, have led onto PhotoCraft's menu bar."""
        self.look()
        self.hand.menus = NEVER
        for down in (*looks, ()):
            self.look(*down)
        return self.hand.menus > NEVER

    def test_what_leads_onto_the_menu_bar(self):
        alt, mouse, letter = self.ALT, self.MOUSE, ord("F")
        for name, looks, leads in (
                ("Alt tapped", [(alt,), (alt,)], True), ("F10", [(self.F10,)], True), ("Alt and a letter", [(alt,), (alt, letter)], True),
                ("painted with Alt", [(alt,), (alt, mouse), (alt, mouse), (alt,)], False),
                ("Alt pressed while painting", [(mouse,), (mouse, alt), (alt,)], False),
                ("Alt+Tab", [(alt,), (alt, self.TAB), (alt,)], False), ("Alt and Tab at once", [(alt, self.TAB), (alt,)], False),
                ("Ctrl+Alt+O", [(self.CTRL,), (self.CTRL, alt), (self.CTRL, alt, ord("O")), (alt,)], False),
                ("a letter", [(letter,)], False)):
            with self.subTest(name):
                self.assertIs(self.menu(*looks), leads)

    def test_a_tap_between_two_looks(self):
        self.look(tapped=[self.ALT])
        self.assertGreater(self.hand.menus, NEVER)
        self.look(tapped=[self.ESC])
        self.assertGreaterEqual(self.hand.escaped, self.hand.menus)
        self.hand.menus = NEVER
        self.look(self.ALT)
        self.look(self.ALT, tapped=[self.TAB])
        self.look()
        self.assertEqual(self.hand.menus, NEVER)
        self.desk.tapped.update((self.TAB, ord("Q")))  # from before Alt
        self.assertTrue(self.menu((self.ALT,)))
        self.hand.menus = NEVER
        for letter in "FL":  # Alt+L opens the menu Layer; held for long, so that it is no tap of Alt
            with self.subTest(letter):
                self.hand.menus = NEVER
                self.look(self.ALT)
                self.hand._since -= 1
                self.look(self.ALT, tapped=[ord(letter)])
                self.look()
                self.assertGreater(self.hand.menus, NEVER)

    def test_only_in_photocraft(self):
        self.desk.in_front = False
        self.assertFalse(self.menu((self.ALT,), (self.ALT,)))
        self.assertFalse(self.menu((self.F10,)))
        self.look(self.ESC)
        self.assertEqual(self.hand.escaped, NEVER)
        self.look(self.ALT)
        self.desk.in_front = True  # Alt+Tab has brought PhotoCraft to the front, and Alt is let go there
        self.look(self.ALT)
        self.look()
        self.assertEqual(self.hand.menus, NEVER)
        self.look(self.ALT)
        self.desk.in_front = False  # and away again
        self.look(self.ALT)
        self.desk.in_front = True
        self.look()
        self.assertEqual(self.hand.menus, NEVER)

    def test_a_pen(self):
        """Over PhotoCraft Windows shows no pointer for it, and the pointer stays where the mouse left it."""
        self.look()
        self.assertEqual(self.hand.pen, NEVER)
        self.desk.shape = pen.SUPPRESSED
        self.look()
        self.assertGreater(self.hand.pen, NEVER)

    @unittest.skipUnless(sys.platform == "win32", "asks Windows")
    def test_what_it_asks_of_windows(self):
        hand = win_shortcut.WinToggle(Mock(hwnd=0)).hand
        hand.look()
        self.assertIsNone(hand.press)


class Unfinished(unittest.TestCase):
    """What PhotoCraft 0.25 tells while a transform or a crop is not applied (looked at on 30 December 2026)."""

    ROW = {"id": "layer.new.layer", "label": "New Layer…", "enabled": True}

    def test_by_the_menu_of_the_layers_panel(self):
        for name, ui_, expected in (
                ("at rest", {"document": {}, "panelMenus": {"layers": [self.ROW]}}, False),
                ("a transform", {"document": {}, "panelMenus": {"layers": [{**self.ROW, "enabled": False}]}}, True),
                ("a crop", {"document": {}, "panelMenus": {"layers": [{"label": "Tab Group", "enabled": True}]}}, True),
                ("no picture", {"document": None, "panelMenus": {"layers": [{**self.ROW, "enabled": False}]}}, False),
                ("an older one", {"document": {}}, False), ("no rows", {"document": {}, "panelMenus": {"layers": []}}, False)):
            with self.subTest(name):
                self.assertIs(menu.unfinished_of(ui_), expected)

    def test_every_look_tells(self):
        self.assertIs(menu.DocInfo(connected=True).snapshot()["unfinished"], False)
        self.assertIs(menu.DocInfo(connected=True, unfinished=True).snapshot()["unfinished"], True)
        found = menu.Watcher(Mock(), Mock())._facts({"document": {}, "panelMenus": {"layers": [{**self.ROW, "enabled": False}]}})
        self.assertIs(found["unfinished"], True)
        self.assertIs(menu.Watcher(Mock(), Mock())._facts({"document": 3, "panelMenus": 4})["unfinished"], False)


class AnotherSize(Rig):
    def test_everything_is_made_anew_and_the_words_stay(self):
        self.addCleanup(scale.set_scale, scale.SCALE)
        self.ws.navigate("generate")
        self.ws.drafts["generate"].set("a fox in the snow")
        old = self.ws.strips["operations"].window, self.ws.main.window, self.bar.pill
        self.ws.panel("settings")
        self.bar.prefs[scale.INTERFACE_SIZE] = 150
        with patch.object(self.bar, "_save_prefs"):
            self.ws.resized()
        self.assertEqual([window.winfo_exists() for window in old], [0, 0, 0])
        self.assertTrue(self.ws.active)
        self.assertEqual((self.ws.main.name, self.ws.main.field.get()), ("generate", "a fox in the snow"))
        self.assertEqual(self.ws.side_key, "settings")
        self.assertEqual(self.bar.pill_canvas.winfo_reqwidth(), 63)
        self.bar.prefs.pop(scale.INTERFACE_SIZE)
        scaling = float(self.bar.root.tk.call("tk", "scaling"))
        self.ws.resized()
        if self.bar.root.tk.call("tk", "windowingsystem") != "aqua":  # there Tk's own number never changes (scale.setup)
            self.assertLess(float(self.bar.root.tk.call("tk", "scaling")), scaling)  # and back to what it was

    def test_a_card_that_goes_while_it_is_measured(self):
        """Tk runs idle tasks then. With one of them the settings card was gone, and all of Roodini folded up into its logo."""
        self.addCleanup(scale.set_scale, scale.SCALE)
        self.ws.navigate("generate")
        for change in (self.ws.resized, lambda: self.ws.panel("help"), lambda: self.ws.notice("Wait.")):
            self.ws.panel("settings")
            self.ws.notice("Something to say.")
            self.ws.last_layout = None
            self.bar.root.after_idle(self.ws._alone, change)
            with patch.object(self.bar, "_save_prefs"):
                self.ws.sync()
            self.assertTrue(self.ws.active)
            self.assertTrue(self.ws.side is not None and self.ws.side.window.winfo_exists())
            self.assertIsNotNone(self.ws.strips["operations"].point)


if __name__ == "__main__":
    unittest.main()
