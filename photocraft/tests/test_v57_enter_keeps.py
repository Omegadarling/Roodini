# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57: Enter keeps the result that is shown, wherever Left and Right show another one, and never by accident (result_keys);
Ctrl+Alt+K leads onto Cancel while Select looks for something; the frame on a green button is as bright as on the bars; Esc closes
a job's Preview and leaves the job; the frame is on what was made anew. The bars are test_canvas_bar's withdrawn windows, as in
test_v57_keys."""

import sys
import time
import unittest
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
import test_v57_keys as base  # noqa: E402
import test_v57_seams_keys as seams  # noqa: E402
from roodini_photocraft import canvas_help, result_keys, ui  # noqa: E402
from roodini_photocraft import canvas_widgets as cw  # noqa: E402
from roodini_photocraft.howto import hint  # noqa: E402
from roodini_photocraft.pick_queue import Pick  # noqa: E402


class EnterKeeps(base.Rig):
    """Somebody with the mouse: PhotoCraft has the keyboard, and the pointer is on the picture."""

    def setUp(self):
        super().setUp()
        self.click(base.PICTURE)
        self.wait(self.ws.result_keys)
        contract.canvas.CanvasTests._waiting_results(self.fixture)
        one = self.service.layers[0]
        self.service.layers = [SimpleNamespace(**vars(one)) for _ in range(3)]
        self.state = self.service.state.snapshot.return_value
        self.state.update(variations=["Edit"] * 3)
        self.sync()
        self.results = self.ws.main.results
        self.act = patch.object(self.results, "act").start()
        self.addCleanup(patch.stopall)

    def wait(self, keys):
        """The program looks by itself; here the test does."""
        self.keeps = keys
        stop = patch.object(self.bar.root, "after", side_effect=lambda ms, *_: f"after {ms}")
        stop.start()
        self.addCleanup(stop.stop)

    def look(self):
        self.keeps._next = None
        self.keeps._look()

    def seen(self):
        """The results have been there for a while."""
        self.look()
        self.keeps._since -= 5
        self.step()

    def enter(self):
        self.step("enter")
        return [call.args for call in self.act.call_args_list]

    def test_the_one_that_is_shown(self):
        self.seen()
        self.assertIn("enter", self.wanted())
        self.assertEqual(self.enter(), [("selected",)])

    def test_not_in_the_first_moment(self):
        """The key is taken, so that nothing in PhotoCraft answers it, but nobody can have seen the results yet."""
        self.look()
        self.step()
        self.assertIn("enter", self.wanted())
        self.assertEqual(self.enter(), [])
        self.look()
        self.assertEqual(self.enter(), [], "nor does it wait")

    def test_nor_right_after_mores_new_result_has_come_by_itself(self):
        self.seen()
        self.results.fresh = 1
        self.look()
        self.results.fresh = None
        self.look()
        self.assertEqual(self.enter(), [])

    def test_not_that_of_somebody_who_was_writing_the_next_prompt(self):
        """Their words go on: a space and Enter. A press of the mouse or an arrow key shows that they look at the results."""
        for goes_on in (lambda: self.click(base.PICTURE), self.arrow):
            with self.subTest(goes_on):
                self.act.reset_mock()
                self.keeps._shows, self.keys.wrote = None, time.monotonic()
                self.seen()
                self.assertEqual(self.enter(), [])
                self.keeps._since -= 5
                goes_on()
                self.assertEqual(self.enter(), [("selected",)])

    def arrow(self):
        self.tether.pressed.side_effect = lambda name: name == "next"
        with patch.object(self.results, "step"):
            self.look()
        self.tether.pressed.side_effect = self.press_of

    def test_only_where_left_and_right_work_too(self):
        cases = (("the pointer on PhotoCraft's panels", lambda: setattr(self, "at", base.PANELS)),
                 ("a number is typed in the options bar", lambda: self.click(base.OPTIONS)),
                 ("a dialog", lambda: self.pc["chrome"].update(dialog=True)),
                 ("a transform", lambda: self.pc.update(unfinished=True)),
                 ("another program", lambda: setattr(self.tether.front, "return_value", "")))
        self.keeps_back(cases)

    def test_nor_where_it_may_end_something_or_press_something(self):
        def on_a_button():
            self.tether.front.return_value = "roodini"
            self.focus.return_value = self.results.discard

        self.focus = patch.object(self.bar.root, "focus_get", return_value=None).start()
        self.keeps_back((("a line of the Pen", lambda: self.pc.update(tool="Pen")),
                         ("a text", lambda: self.pc.update(tool="Type")),
                         ("a pen was used", lambda: setattr(self.hand, "pen", time.monotonic() + 1)),
                         ("another picture is in front", lambda: self.state.update(reviewWhere="Lake.pcraft")),
                         ("Discard has the keyboard, by Tab", on_a_button)))

    def keeps_back(self, cases):
        self.seen()
        for name, change in cases:
            with self.subTest(name):
                self.assertTrue(self.keeps.keeps())
                before = dict(self.pc, chrome=dict(self.pc["chrome"])), self.hand.press, self.hand.pen
                change()
                self.look()
                self.under = self.ws.main.body if name == "another picture is in front" else None  # there the arrows go on
                self.step()
                self.assertNotIn("enter", self.wanted())
                self.pc.clear()
                self.pc.update(before[0])
                self.hand.press, self.hand.pen = before[1:]
                self.at, self.under, self.tether.front.return_value = base.PICTURE, None, "photocraft"
                self.state.pop("reviewWhere", None)
                if hasattr(self, "focus"):
                    self.focus.return_value = None
                self.look()
                self.step()

    def test_it_waits_for_the_result_an_arrow_has_asked_for(self):
        self.seen()
        self.results.pending = True
        self.assertEqual(self.enter(), [])
        self.results.pending = False
        self.look()
        self.act.assert_called_once_with("selected")
        self.look()
        self.act.assert_called_once_with("selected")

    def test_the_key_goes_back_with_the_results(self):
        self.seen()
        self.service.layers = []
        self.service.state.snapshot.return_value = dict(slim.IDLE)
        self.sync()
        self.step()
        self.assertNotIn("enter", self.wanted())

    def test_it_is_said(self):
        keys = dict(canvas_help.SHORTCUTS)
        self.assertEqual("Enter does the same" in hint("results.keep"), sys.platform == "win32")
        self.assertEqual("Keep" in keys["Enter"], sys.platform == "win32")
        self.assertGreater(result_keys.SEEN, 0.5)


class CancelOfSelect(seams.Walk):
    """The guide: "While a job runs it goes to Cancel". Somebody waited five minutes for a calendar to be found, and it went to the
    tool Select."""

    def setUp(self):
        super().setUp()
        self.shown = False
        slim_bar = patch.object(self.ws, "slim", return_value=True)
        slim_bar.start()
        self.addCleanup(slim_bar.stop)
        self.ws.navigate("select")
        self.sync()
        self.stop = self.ws.main.stop
        self.ws.picks.running = Pick("describe", words="the calendar")
        self.addCleanup(setattr, self.ws.picks, "running", None)

    def cancel(self, there):
        self.stop.pack() if there else self.stop.pack_forget()

    def test_it_goes_there(self):
        self.cancel(True)
        self.begin()
        self.assertIs(self.keyboard(), self.stop)
        self.keys.step()
        self.assertIs(self.keyboard(), self.stop)

    def test_it_waits_for_the_button_and_goes_back_up_when_it_is_over(self):
        self.cancel(False)
        self.assertEqual(self.begin(), ("operations", "select"))
        self.keys.step()
        self.assertEqual(self.where(), ("operations", "select"))
        self.cancel(True)
        self.keys.step()
        self.assertIs(self.keyboard(), self.stop)
        self.keys.step()
        self.ws.picks.running = None
        self.cancel(False)
        self.keys.step()
        self.assertEqual(self.where(), ("operations", "select"))

    def test_whoever_has_gone_on_stays_there(self):
        self.cancel(False)
        self.begin()
        self.go("Right")
        self.cancel(True)
        self.keys.step()
        self.assertEqual(self.where(), ("operations", "fill"))
        self.begin()
        self.ws.main.wants.focus_set()  # with the arrows to the words
        self.keys.step()
        self.ws.picks.running = None
        self.cancel(False)
        self.keys.step()
        self.assertIs(self.keyboard(), self.ws.main.wants)


class EscOnTheJobsCard(base.Rig):
    def test_it_closes_the_preview_first(self):
        """After a click the job's card has the keyboard, and the Preview lies beside it."""
        self.service.state.snapshot.return_value = {**slim.IDLE, **slim.OTHER, "previewSeq": 0}
        self.service.busy.return_value = True
        self.ws.last_layout = None
        self.sync()
        self.ws.panel("compare")
        self.assertIsNotNone(self.ws.side.point)
        with patch.object(self.ws, "cancel_job") as stops:
            self.ws.main.escape(SimpleNamespace(widget=self.ws.main.window))
            self.assertIsNone(self.ws.side)
            stops.assert_not_called()
            self.ws.main.escape(SimpleNamespace(widget=self.ws.main.window))
            stops.assert_called_once_with()


class ReadAMenu(seams.Walk):
    def test_a_panel_from_a_menu_that_was_open_for_long(self):
        """Seen on the screen: two seconds were over before "Custom…" was chosen, and the keyboard stayed on the bar."""
        clock = [time.monotonic()]
        self.opens.side_effect = lambda *_: clock.__setitem__(0, clock[0] + 60)
        with patch("roodini_photocraft.canvas_keys.time.monotonic", side_effect=lambda: clock[0]):
            self.begin()
            self.keys.onto("remove", "pixels")
            self.go("Return")
            self.opens.call_args.args[0].invoke("Custom…")
            self.steps()
        self.assertEqual(self.ws.side_key, "pixels")
        self.assertIs(self.keys.inside, self.ws.side)


class TheJobsCard(seams.Walk):
    def test_the_arrow_keys_go_from_left_to_right(self):
        """Seen on the screen: from "Stop and use this one" Left led onto Cancel, and Enter threw two finished results away."""
        self.state(**slim.OTHER, candidatesDone=1)
        vars(self.service.state).update(stage=(1, 3), cancel_requested=False, use_finished=False)
        self.ws.main.refresh()
        words = [button["text"].strip() for button in self.ws.main.controls() if isinstance(button, tk.Button)]
        self.assertEqual([next(i for i, word in enumerate(words) if part in word) for part in ("Stop and use", "Cancel")],
                         [len(words) - 2, len(words) - 1])


class OntoKeep(seams.Walk):
    def test_also_between_the_end_of_the_job_and_the_cards_next_look(self):
        """Seen on the screen: the job had just ended, Keep was still off, and the frame came onto the first small picture."""
        self.begin()
        self.runs()
        results = self.results(count=2, busy=True)
        self.service.busy.return_value = False
        self.steps()
        self.sync()
        self.steps()
        self.assertIs(self.keyboard(), results.keep_button)


class MadeAnew(seams.Walk):
    def test_a_button_that_is_made_anew_under_the_keyboard(self):
        """Tk gives the keyboard to the window then, and no frame shows."""
        self.ws.tell("Kept.", actions=("save", "bring"))
        said = self.ws.said
        self.keys.into(said, back=self.begin())
        self.assertIs(self.keyboard(), said.line.buttons["save"])
        self.keys.step()
        self.ws.tell("Saved.", actions=("folder",))
        said.window.focus_set()
        self.keys.step()
        self.assertIs(self.keyboard(), self.ws.said.line.buttons["folder"])


@unittest.skipUnless(sys.platform == "win32", "Tk draws the frame itself elsewhere")
class TheFrame(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(contract.canvas.CanvasTests.dispose, self.root)
        self.root.withdraw()

    def sides(self, tone, rows):
        parent = outer = tk.Frame(self.root)
        outer.pack()
        for _ in range(rows):
            parent = tk.Frame(parent)
            parent.pack()
        button = cw.button(parent, "Keep only 1", lambda: None, tone=tone)
        before = set(outer.winfo_children())
        seams.heard(button.bind("<FocusIn>"), button.tk)
        self.root.update_idletasks()
        return button, [side for side in outer.winfo_children() if side not in before]

    def test_on_a_green_button_it_lies_around_it_in_white(self):
        """A dark line inside the green was seen with a magnifier only. The rows of the card do not cut it off."""
        for rows in (0, 3):
            with self.subTest(rows=rows):
                button, sides = self.sides("go", rows)
                self.assertEqual({side["bg"] for side in sides}, {cw.FOCUS})
                self.assertEqual(len(sides), 4)
                for side in sides:  # each begins outside of the button, with some of the card's dark between them
                    where = side.place_info()
                    self.assertIs(where["in"], button)
                    self.assertLess(min(int(where["x"]) * (1 if where["anchor"] != "ne" else -1), 0), -int(side["width"] or 0) - 2)


class HeldDown(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(contract.canvas.CanvasTests.dispose, self.root)
        self.root.withdraw()

    def test_the_space_bar_presses_a_button_once(self):
        """Held on Grow it grew the selection on and on."""
        press = Mock()
        button = cw.button(tk.Frame(self.root), "Grow", press)
        for _ in range(3):
            seams.heard(self.root.bind_class("Button", "<space>"), self.root.tk)  # what Tk calls with the button
            ui._space_presses(SimpleNamespace(widget=button))
        press.assert_called_once_with()
        ui.key_is_up(self.root, "space")
        ui._space_presses(SimpleNamespace(widget=button))
        self.assertEqual(press.call_count, 2)

    def test_each_key_for_itself(self):
        self.assertEqual([ui.key_counts(self.root, key) for key in ("enter", "space", "escape", "enter")], [True, True, True, False])


if __name__ == "__main__":
    unittest.main()
