# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Keys, mouse and focus where the parts of 0.57 meet (j5): a key that is still down when a card changes, whose keyboard it is
after a card has gone, and what a held button leaves behind. Each of these tests failed on the code it was written for.

The bars are test_canvas_bar's withdrawn windows, as in test_v57_keys; Windows, the hand and PhotoCraft are stand-ins. Here Tk's
own word for who has the keyboard is one too: what was given it last, and nobody of Roodini's once that has gone."""

import re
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

import test_look_back as back  # noqa: E402
import test_v53_bar as slim  # noqa: E402
import test_v53_contract as contract  # noqa: E402
import test_v57_keys as base  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_bar,
    canvas_save,
    canvas_say,
    canvas_tools,
    guide_card,
    setup_draw,
    setup_words,
    ui,
)
from roodini_photocraft import canvas_widgets as cw  # noqa: E402
from roodini_photocraft.pick_queue import Pick  # noqa: E402
from roodini_photocraft.setup_view import View  # noqa: E402
from roodini_photocraft.win_shortcut import TOOLS  # noqa: E402

ESC = 0x1B  # Windows' code
HELD = {**slim.OTHER, "ready": True, "held": "changed", "heldCount": 1, "heldName": "Lake.pcraft",
        "heldChoices": ["add", "discard"], "text": "Your picture changed while this ran. Add the result anyway?"}


def heard(script, tcl):
    """Run what is bound: a withdrawn window hears no made-up key."""
    for name in re.findall(r"\[(\S+)", script):
        tcl.call(name, *["2"] * 19)


class Walk(base.Rig):
    """Somebody works without a mouse (Ctrl+Alt+K). ``focused``: what was given the keyboard, in this order."""

    def setUp(self):
        super().setUp()
        self.focused = []
        for kind in (tk.Toplevel, tk.Canvas, tk.Button, tk.Entry, cw.PromptText):
            for name in ("focus_force", "focus_set"):
                self.stub(patch.object(kind, name, autospec=True, side_effect=lambda widget: self.focused.append(widget)))
        self.stub(patch.object(tk.Misc, "focus_get", autospec=True, side_effect=lambda _widget: self.keyboard()))
        self.stub(patch.object(ui, "point_out"))
        self.opens = self.stub(patch.object(tk.Menu, "tk_popup", autospec=True))  # a real one waits until somebody has chosen
        self.tether.front.side_effect = lambda: "photocraft" if self.keyboard() is None else "roodini"
        self.tether.give_back.side_effect = self.lost

    def stub(self, patched):
        self.addCleanup(patched.stop)
        return patched.start()

    def keyboard(self):
        """The part of Roodini's that has the keyboard, as Tk tells it; None: PhotoCraft has it. Windows gives it that where
        the window that had it goes."""
        last = self.focused[-1] if self.focused else None
        return last if last is not None and last.winfo_exists() else None

    def lost(self):
        self.focused.clear()
        return True

    def strip(self):
        return next((strip for strip in self.ws.strips.values() if strip.at), None)

    def where(self):
        strip = self.strip()
        return (strip.name, strip.at) if strip is not None else None

    def go(self, *keys):
        for key in keys:
            self.keys.key(self.strip(), SimpleNamespace(keysym=key, state=0))
        return self.where()

    def begin(self):
        self.step(TOOLS)
        return self.where()

    def steps(self):
        """Some turns of Roodini's queue."""
        for _ in range(3):
            self.step()

    def up(self):
        """Enter is let go."""
        ui.enter_is_up(self.bar.root)

    def enter(self):
        """Enter, pressed anew, on the button that has the keyboard."""
        self.up()
        if isinstance(self.keyboard(), tk.Button):
            ui._enter_presses(SimpleNamespace(widget=self.keyboard()))

    def esc(self, card):
        card.escape(SimpleNamespace(widget=self.keyboard()))

    def state(self, **found):
        self.service.state.snapshot.return_value = {**slim.IDLE, "previewSeq": 0, **found}
        self.service.busy.return_value = found.get("state") == "running"
        self.sync()

    def runs(self):
        """A job runs, and the keyboard has gone along with it onto its card."""
        self.state(**slim.OTHER)
        self.steps()
        self.assertEqual((self.ws.main.name, self.keys.inside is self.ws.main), ("progress", True))

    def results(self, count=1, busy=False):
        """The job's results wait. ``busy``: its thread still tidies up."""
        self.service.state.snapshot.return_value = {**slim.IDLE, **slim.OTHER, "previewSeq": 0}
        contract.canvas.CanvasTests._waiting_results(self.fixture)
        one = self.service.layers[0]
        self.service.layers = [SimpleNamespace(**vars(one)) for _ in range(count)]
        self.service.state.snapshot.return_value.update(variations=["Edit"] * count)
        self.service.busy.return_value = busy
        self.sync()
        self.assertEqual(self.ws.main.name, "results")
        return self.ws.main.results


class FinishedResultsThatAsk(Walk):
    """Service._ask: "Your picture changed while this ran. Add the result anyway?", with Discard and Add result."""

    def ask(self):
        self.state(**HELD)
        self.assertEqual(self.ws.main.name, "held")

    def kept(self):
        self.assertIs(self.keys.inside, self.ws.main)
        self.enter()
        self.assertNotIn("discard", [call.args[0] for call in self.service.decide.call_args_list])

    def test_enter_does_not_throw_them_away(self):
        """The keyboard has gone along with the job."""
        self.begin()
        self.runs()
        self.ask()
        self.steps()
        self.kept()

    def test_nor_does_it_after_ctrl_alt_k(self):
        self.ask()
        self.begin()
        self.kept()


class OntoKeep(Walk):
    def test_also_where_the_jobs_thread_ends_a_moment_after_its_results_are_there(self):
        """Service._job says "done", and then deletes its files and closes its tabs: until then ``busy`` is true, and every button
        of the results' card is off."""
        self.begin()
        self.runs()
        results = self.results(busy=True)
        self.steps()
        self.service.busy.return_value = False
        self.sync()
        self.steps()
        self.assertEqual(str(results.keep_button["state"]), "normal")
        self.assertIs(self.keyboard(), results.keep_button)

    def test_a_small_picture_that_was_chosen_keeps_the_frame(self):
        """All of them are made anew for it."""
        results = self.results(count=3)
        self.begin()
        [part for part in results.strip.winfo_children() if part.winfo_class() == "Canvas"][1].focus_set()
        state = self.service.state.snapshot.return_value
        self.service.show_variation.side_effect = lambda i: state.update(shown=i)
        results.act(1)  # Enter on it
        done, told = self.bar.calls.get(timeout=5)
        done(*told)
        self.steps()
        self.assertEqual(state["shown"], 1)
        self.assertIsNotNone(self.keyboard(), "the frame has gone, and Enter does nothing any more")


class StillDown(Walk):
    """A key that is held down for more than half a second repeats itself, whatever has come under the keyboard since."""

    def test_enter_on_a_tool_does_not_run_what_is_left_in_its_box(self):
        self.ws.drafts["fill"].set("make the coat blue")  # from the last edit
        self.begin()
        self.go("Left", "Left", "Return")
        self.assertEqual(self.ws.mode, "fill")
        self.steps()
        field = self.ws.main.field
        self.assertIs(self.keyboard(), field)
        with patch.object(self.ws, "submit") as runs, patch.object(canvas_tools.canvas_start, "lacks", return_value=None), \
                patch.object(canvas_tools.canvas_start, "own_work", return_value=None):
            heard(field.bind("<Return>"), field.tk)
            repeated = runs.call_count
            self.up()
            heard(field.bind("<Return>"), field.tk)
            self.assertEqual(runs.call_count - repeated, 1, "a press of its own runs it")
        self.assertEqual(repeated, 0)

    def test_nor_does_it_answer_the_setups_question(self):
        """Settings, Set up Roodini: its card comes a moment later, and the keyboard goes there."""
        act = Mock()
        question = View("plan", "Set up the AI", ["It takes 14 GB."], [], None, ("start", "Set it up"), (), ())
        made = setup_draw.draw(tk.Frame(self.bar.root), question, act, width=setup_draw.CARD)
        self.assertTrue(ui.enter_counts(self.bar.root))  # on the button in Settings
        made._came -= 1  # the card has been there for a second
        heard(made.cv.bind("<Return>"), made.cv.tk)
        repeated = act.call_count
        self.up()
        heard(made.cv.bind("<Return>"), made.cv.tk)
        self.assertEqual(act.call_count - repeated, 1)
        self.assertEqual(repeated, 0)

    def test_the_space_bar_on_the_tool_does_not_start_the_removal(self):
        self.pc.update(selection=[10, 10, 400, 300], selectionKey="s1")
        self.sync()
        self.assertTrue(self.ws.strips["remove"].state.can_remove)
        self.begin()
        self.go("space")  # on the tool Remove: that leads to its green button
        self.assertEqual(self.where(), ("remove", "go"))
        with patch.object(self.ws, "invoke") as invoke:
            self.go("space")
        invoke.assert_not_called()

    def test_esc_does_not_stop_the_job_behind_the_card_it_has_closed(self):
        self.begin()
        self.runs()
        self.ws.panel("compare")  # Preview
        self.steps()
        side = self.ws.side
        self.assertIs(self.keys.inside, side)
        self.tether.down.side_effect = lambda *keys: ESC in keys
        with patch.object(self.ws, "cancel_job") as stops:
            self.esc(side)
            self.assertIsNone(self.ws.side)
            self.steps()
            if self.keyboard() is not None:
                self.esc(self.keyboard().winfo_toplevel().roodini_card)
        stops.assert_not_called()


class SaveFromTheLine(Walk):
    """After Keep the frame is on Save a picture…; Enter opens the card with the cursor in the name, and Enter saves (the guide)."""

    def setUp(self):
        super().setUp()
        self.ws.tell("Kept.", actions=("save", "bring"))
        came_from = self.begin()
        self.keys.into(self.ws.said, back=came_from)
        self.enter()
        self.steps()
        self.card = self.ws.side
        self.assertEqual(self.ws.side_key, "save")
        self.assertIs(self.keyboard(), self.card.save.field)

    def test_the_keyboard_goes_on_once_it_is_saved(self):
        self.ws.panel(None)  # as _Save._is_saved does it
        self.steps()
        self.assertTrue(self.keyboard() is not None or not self.keys.walking,
                        "PhotoCraft has the keyboard, and Roodini takes it for its own")

    def test_esc_leaves_the_name_and_the_next_one_closes(self):
        for _ in range(2):
            self.esc(self.card)
            self.steps()
        self.assertIsNone(self.ws.side)


class PanelsOfTheBars(Walk):
    def test_one_from_a_menu_gets_the_keyboard(self):
        self.pc.update(selection=[10, 10, 400, 300], selectionKey="s1")
        self.sync()
        self.begin()
        self.keys.onto("remove", "pixels")
        self.go("Return")
        self.opens.call_args.args[0].invoke("Custom…")  # Windows brings the choice after tk_popup has returned
        self.assertEqual(self.ws.side_key, "pixels")
        self.steps()
        self.assertIs(self.keys.inside, self.ws.side)

    def test_the_button_of_one_that_is_open_leads_into_it(self):
        self.begin()
        self.keys.onto("engine", "settings")
        self.go("Return")
        self.assertIs(self.keys.inside, self.ws.side)
        self.begin()  # up to the toolbar once more
        self.keys.onto("engine", "settings")
        self.up()
        self.go("Return")
        self.steps()
        self.assertIs(self.keys.inside, self.ws.side)

    def ask_for_the_setup(self, press):
        """``press`` opens the setup's card as the program does it (guide_card.open_card); only Setup itself is a stand-in."""
        keeper = Mock(ws=self.ws)
        keeper.setup.offered, keeper.setup.opened = True, False
        keeper.lesson.opening, keeper.lesson.leaving, keeper.lesson.run = False, False, None
        keeper.setup.bar_line.return_value, keeper.ring.return_value = "", ("", False)
        keeper.open.side_effect = lambda page: guide_card.Keeper.open(keeper, page)
        with patch.object(guide_card, "_keeper", return_value=keeper):
            press()
        keeper.failed.assert_not_called()
        keeper.setup.open.assert_called_once()

    @staticmethod
    def the_setups_card():
        guide = Mock(closed=False, point=(10, 10), scrolls=False)
        guide.first.return_value = None
        return guide

    def test_the_setups_card_that_has_been_there_all_the_time(self):
        """It waits out of sight while Settings is open, whose button Set up Roodini leads to it."""
        self.ws.panel("settings")
        self.ws.guide = guide = self.the_setups_card()
        self.keys.into(self.ws.side, back=("engine", "settings"))
        self.ask_for_the_setup(lambda: guide_card.open_card(self.ws))
        self.assertIsNone(self.ws.side)
        for _ in range(3):
            self.keys._walk_on()
        self.ws.guide = None
        self.assertIs(self.keys.inside, guide)

    def words_of_the_setup(self):
        """The computer's box says that the setup needs the person."""
        self.begin()
        bar = self.ws.strips["engine"]
        bar.draw(replace(bar.state, setup_line=setup_words.BAR["needs"]), force=True)
        self.assertLessEqual({"setup", "engine"}, {action for action, _bounds in bar.stops})

    def test_the_setups_card_from_the_words_beside_the_computer(self):
        self.words_of_the_setup()
        self.keys.onto("engine", "setup")
        self.assertEqual(self.where(), ("engine", "setup"))
        self.ask_for_the_setup(lambda: self.go("Return"))
        self.steps()
        self.ws.guide = guide = self.the_setups_card()  # it comes with the setup's next look
        for _ in range(3):
            self.keys._walk_on()
        self.ws.guide = None
        self.assertIs(self.keys.inside, guide)

    def test_enter_on_the_computer_opens_its_list_also_then(self):
        self.words_of_the_setup()
        self.keys.onto("engine", "engine")
        self.assertEqual(self.where(), ("engine", "engine"))
        with patch.object(self.ws, "invoke") as invoke:
            self.go("Return")
        self.assertEqual(invoke.call_args.args[0], "engine")


class TheKeyboardWasGone(Walk):
    """Ctrl+Alt+O, or a dialog of PhotoCraft's: the bars go, Windows gives PhotoCraft the keyboard, and they come back."""

    def away(self, how):
        if how == "hidden":
            self.bar.toggle_gui()
            self.lost()
            self.steps()
            self.bar.toggle_gui()
            self.assertFalse(self.bar.gui_hidden)
        else:
            self.pc["chrome"] = {**base.CANVAS, "dialog": True}
            self.sync()
            self.lost()
            self.steps()
            self.pc["chrome"] = dict(base.CANVAS)
            self.sync()
        self.steps()

    def test_no_frame_without_the_keyboard(self):
        for how in ("hidden", "a dialog"):
            with self.subTest(how):
                self.assertEqual(self.begin(), ("operations", "remove"))
                self.away(how)
                self.assertTrue(self.where() is None or self.keyboard() is not None,
                                f"a frame around {self.where()}, and PhotoCraft gets the keys")

    def test_the_arrows_do_not_push_the_photo_while_results_wait(self):
        self.pc["tool"] = "Move"
        self.begin()
        self.results()
        self.steps()
        self.assertIs(self.keys.inside, self.ws.main)
        self.away("hidden")
        self.ws.result_keys._look()
        self.assertTrue(self.keyboard() is not None or {"previous", "next", "up", "down"} <= self.wanted(),
                        "PhotoCraft's Move tool gets them")


class WhileSomebodyIsAtIt(Walk):
    """What comes by itself does not take the keyboard away from somebody who writes or holds a button with it."""

    def test_the_setups_card_and_the_words(self):
        self.ws.navigate("fill")
        self.sync()
        self.begin()
        self.keys.into(self.ws.main)
        self.assertIs(self.keyboard(), self.ws.main.field)
        guide = Mock(closed=False, point=(10, 10), scrolls=False)  # the drive is full, say (setup_view.HARD)
        guide.first.return_value = None
        self.ws.guide = guide
        self.keys._walk_on()
        self.ws.guide = None
        self.assertIs(self.keys.inside, self.ws.main)

    def test_the_results_and_the_next_prompt(self):
        """The box on the job's card: at the next space a result nobody has seen would be kept."""
        self.ws.navigate("fill")
        self.sync()
        self.begin()
        self.runs()
        field = self.ws.main.field
        self.assertEqual(field.winfo_class(), "Text")
        field.focus_set()
        self.steps()
        self.ws.writing.show()  # they wait for whoever writes, until the button is pressed or the letters stop
        self.sync()
        results = self.results()
        self.steps()
        self.assertIsNot(self.keyboard(), results.keep_button)

    def test_a_card_and_hold_for_original_on_the_line(self):
        self.ws.tell("Kept.", actions=("save", "bring"))
        came_from = self.begin()
        self.keys.into(self.ws.said, back=came_from)
        self.ws.holding = Mock()  # the space bar is down on it (canvas_hold.Hold)
        self.addCleanup(setattr, self.ws, "holding", None)
        self.ws.panel("settings")  # the connection is lost, say
        self.steps()
        self.assertIs(self.keys.inside, self.ws.said)


class ToRemoveIt(Walk):
    def test_enter_and_enter_again_while_automatic_still_looks(self):
        """The guide: "Right to Remove, Enter, and Enter again on Remove it". Where no AI is there yet Automatic reads the colors
        around a new selection first, and Remove it is off for that moment."""
        self.ws.navigate("select")
        self.pc.update(selection=[10, 10, 400, 300], selectionKey="s1")
        self.bar.remove_scene = base.AUTO
        self.bar._advice, self.bar.go.disabled = {"status": "sampling"}, True
        with patch.object(self.bar, "_fill_models"):
            self.sync()
            self.begin()
            self.keys.onto("operations", "remove")
            self.go("Return")
            self.assertEqual((self.ws.mode, self.ws.strips["remove"].state.remove_reason), ("remove", canvas_bar.CHECKING))
            self.steps()
            self.bar._advice, self.bar.go.disabled = {"status": "ready"}, False
            self.sync()
            self.steps()
            self.assertTrue(self.ws.strips["remove"].state.can_remove)
        self.up()
        with patch.object(self.ws, "invoke") as invoke:
            self.go("Return")
        self.assertEqual(invoke.call_args.args[0], "go")


class EnterAfterPainting(base.Rig):
    def test_it_starts_nothing_in_another_photo(self):
        """It waits for a look at what was painted last, up to two seconds."""
        self.service.lent.use = "add"
        self.pc.update(tool="SelectionBrush")
        self.click(base.PICTURE)
        self.bar.watcher.looks_since.return_value = [(0.0, {})]
        self.bar.remove_scene = "RORem"
        self.ws.strips["remove"].state = SimpleNamespace(can_remove=True, remove_reason="")
        with patch.object(self.ws, "sync"), patch.object(self.ws, "invoke") as invoke, patch.object(self.ws, "notice"):
            self.step()
            self.bar.watcher.looks_since.return_value = []
            self.step("enter")
            self.pc.update(document={"name": "Other.png", "width": 800, "height": 600, "index": 1}, documentKey="other",
                           selectionKey="other")
            self.bar.watcher.looks_since.return_value = [(time.monotonic(), {})]
            self.step()
        invoke.assert_not_called()


class ElsewhereThanOnWindows(Walk):
    def test_results_do_not_call_somebody_away_from_another_program(self):
        """On Linux: nobody tells there which program is in front, but Tk tells that no window of Roodini's has the keyboard."""
        self.keys._listen("x11")
        self.begin()
        self.tether.available, self.tether.front.side_effect = False, lambda: ""
        self.addCleanup(setattr, self.tether, "available", True)
        with patch.object(tk.Misc, "focus_displayof", autospec=True, side_effect=lambda _widget: self.keyboard()):
            self.runs()
            self.lost()  # they read their mail meanwhile
            self.results()
            self.steps()
        self.assertIsNone(self.keyboard())

    def test_an_enter_that_is_held_counts_once(self):
        """On Linux and macOS a release comes before every repeated press (canvas_hold)."""
        root = self.bar.root
        self.assertTrue(ui.enter_counts(root))
        counts = []
        for _ in range(3):
            heard(root.bind_all("<KeyRelease-Return>"), root.tk)
            counts.append(ui.enter_counts(root))
        self.assertEqual(counts, [False] * 3)


class HoldOnTheResultsCard(Walk):
    def test_it_ends_where_the_mouse_was_let_go_unheard(self):
        """Another program has come to the front meanwhile. The same button on the line after Keep looks for that ten times a second
        (canvas_hold.Hold); here the photo stayed the old one, and Keep did nothing."""
        results = self.results()
        self.tether.front.side_effect = lambda: "roodini"
        self.tether.down.return_value = True
        results.hold(SimpleNamespace(num=1))
        self.assertTrue(self.ws._hold_original)
        self.tether.down.return_value, self.tether.front.side_effect = False, lambda: ""
        over = tk.BooleanVar(self.bar.root)
        self.bar.root.after(600, over.set, True)
        self.bar.root.wait_variable(over)
        self.assertFalse(self.ws._hold_original)


class PhotoCraft(back.PhotoCraft):
    """Whose revision an eye moves also where it is no step of the History (selection._eyes; seen live by d1)."""

    def run(self, command, **params):
        doc, before = self.front(), self.front().revision
        found = super().run(command, **params)
        if command == "layer.setProps" and "visible" in params and doc.revision == before:
            doc.revision += 1
        return found


class HoldOnTheLineOfACutOut(back.Rig):
    def setUp(self):
        with patch.object(back, "PhotoCraft", PhotoCraft):
            super().setUp()
        self.svc._note_keep(self.svc.bridge.active_image(), [])
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(contract.canvas.CanvasTests.dispose, self.root)
        self.ws.width, self.ws.slim, self.ws.live, self.ws.panel = 1500, lambda: True, None, Mock()
        self.ws.holding, self.ws.notice, self.ws.bar.prefs = None, Mock(), {}
        self.ws.bar.tether = Mock(available=True)
        self.ws.bar.tether.front.return_value = "roodini"
        self.ws.bar.tether.down.side_effect = lambda *keys: 0x01 in keys
        sample = patch.object(canvas_save.guide_card, "tour_is_due", return_value=False)
        sample.start()
        self.addCleanup(sample.stop)
        self.click()
        self.over()
        self.picks.add(Pick("cut"))
        self.over()
        self.ws.mode = "fill"
        self.line = canvas_say.Line(tk.Frame(self.root), self.ws)
        self.look_at_it()

    def look_at_it(self):
        """The watcher's next look, a quarter of a second later, and the bars with it."""
        self.follow()
        self.line.show(canvas_save.now(self.ws, self.ws.told))

    def test_the_button_stays_while_it_is_held_and_undo_afterwards(self):
        self.assertEqual(set(self.line.buttons), {"close", "save", "hold", "undo"})
        button = self.line.buttons["hold"]
        heard(button.bind("<Button-1>"), button.tk)
        self.assertIsNotNone(self.ws.holding)
        self.wait()
        self.assertTrue(self.eyes()["Background"])
        self.look_at_it()
        self.assertIsNotNone(self.ws.holding, "it is held still")
        heard(button.bind("<ButtonRelease-1>"), button.tk)
        self.wait()
        self.look_at_it()
        self.assertIn("undo", self.line.buttons, "the picture is as it was")


if __name__ == "__main__":
    unittest.main()
