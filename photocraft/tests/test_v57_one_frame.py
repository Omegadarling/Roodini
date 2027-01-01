# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57, without a mouse: there is always one white frame, and never two; it goes to what lies nearest when the control that has it goes
away; the arrows go where they point; what was just offered is reached first after the words; F1 opens the guide for the control with
the frame, also when its hint has gone. The bars are test_canvas_bar's withdrawn windows, as in test_v57_keys."""

import sys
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
import test_v57_seams_keys as seams  # noqa: E402
from roodini_photocraft import canvas_widgets as cw  # noqa: E402
from roodini_photocraft import nearest, sharpness  # noqa: E402
from roodini_photocraft.howto import HINTS, hint  # noqa: E402

# Select's bar with larger letters, in the pixels of a screen of 1920 x 1080.
BAR = {"pick": (1044, 360, 1104, 390), "find": (1472, 360, 1512, 390), "words": (1212, 360, 1468, 390), "slider": (1098, 396, 1216, 418),
       "what now": (1425, 394, 1512, 420), "undo": (1242, 427, 1286, 454), "exact": (1290, 427, 1374, 454), "paint": (1378, 427, 1438, 454),
       "edges": (1441, 427, 1512, 454)}


class WhereTheArrowsPoint(unittest.TestCase):
    def to(self, here, key):
        others = [name for name in BAR if name != here]
        found = nearest.towards(BAR[here], [BAR[name] for name in others], key)
        return None if found is None else others[found]

    def test_up_goes_up(self):
        """From Make exact it went sideways, to Edges at the right end."""
        self.assertEqual([self.to(name, "Up") for name in ("exact", "paint", "edges", "undo")], ["what now", "what now", "what now", "slider"])
        self.assertEqual(self.to("what now", "Up"), "find")
        self.assertIsNone(self.to("pick", "Up"))

    def test_down_and_sideways(self):
        self.assertEqual([self.to(name, "Down") for name in ("words", "find", "pick", "what now")], ["what now", "what now", "slider", "edges"])
        self.assertEqual([self.to("undo", "Right"), self.to("edges", "Left"), self.to("words", "Left")], ["exact", "paint", "pick"])
        self.assertIsNone(self.to("edges", "Right"))
        self.assertIsNone(self.to("edges", "Down"))

    def test_the_nearest(self):
        names = [name for name in BAR if name != "exact"]
        self.assertEqual(names[nearest.nearest(BAR["exact"], [BAR[name] for name in names])], "undo")
        self.assertIsNone(nearest.nearest(BAR["exact"], []))


class OnSelect(seams.Walk):
    def setUp(self):
        super().setUp()
        self.stub(patch.object(self.ws, "slim", return_value=True))
        self.ws.navigate("select")
        self.sync()
        self.begin()
        self.go("Return")
        self.card = self.ws.main
        self.more = self.card.places.buttons
        self.what_now = next(b for b in contract.widgets(self.card.body, tk.Button) if b.cget("text").startswith("What now?"))
        self.stub(patch.object(self.card, "refresh"))

    def found(self, *names):
        """Something was found; ``names``: the buttons beside the line."""
        for name, button in self.more.items():
            button.pack_forget()
            if name in names:
                button.pack()
        self.card.places.shown = names
        self.what_now.pack() if names else self.what_now.pack_forget()

    def tab(self, widget, back=False):
        self.assertEqual(self.card._tab(SimpleNamespace(widget=widget, keysym="Tab", state=1 if back else 0)), "break")
        return self.keyboard()

    def test_what_was_offered_comes_right_after_the_words(self):
        """Add it was five presses of Tab away."""
        self.found("undo", "parts")
        entry = self.card.wants
        self.assertIs(self.keyboard(), entry)
        self.assertIs(self.tab(entry), self.more["parts"])
        self.assertIs(self.tab(self.more["parts"]), self.what_now)
        self.assertEqual(self.tab(self.what_now).cget("text"), "Find")
        self.assertIs(self.tab(self.more["parts"], back=True), entry)
        self.found()
        self.assertEqual(self.tab(entry).cget("text"), "Find")
        order = self.card.controls()
        self.assertEqual(len(order), len(set(order)))

    def test_but_never_cancel(self):
        """Somebody pressed Tab and Enter for Add it while it was still being looked for, and the search was over after 16 seconds."""
        self.found("cancel")
        self.what_now.pack_forget()
        self.assertEqual(self.tab(self.card.wants).cget("text"), "Find")
        self.assertIsNone(self.card.instead())

    def test_when_add_it_has_gone_the_frame_is_on_what_now(self):
        """Tk left the keyboard on the button that was out of sight: no frame, and the next Tab went on from nowhere."""
        self.found("undo", "parts")
        self.more["parts"].focus_set()
        self.steps()
        self.assertIs(self.keyboard(), self.more["parts"])
        self.found("undo")
        self.steps()
        self.assertIs(self.keyboard(), self.what_now)

    def test_else_onto_the_nearest(self):
        places = {self.more["cancel"]: BAR["undo"], self.card.wants: BAR["words"]}
        for button in contract.widgets(self.card.body, tk.Button):
            places.setdefault(button, {"Make exact": BAR["exact"], "Find": BAR["find"]}.get(button.cget("text").strip()))
        self.stub(patch.object(nearest, "box_of", side_effect=places.get))
        cw.enable(next(b for b in places if b.winfo_class() in ("Button", "TButton") and b.cget("text").strip() == "Make exact"), True)  # a Mac's are of the second kind
        self.found("cancel")
        self.what_now.pack_forget()
        self.more["cancel"].focus_set()
        self.steps()
        self.found()
        self.steps()
        self.assertEqual(self.keyboard().cget("text").strip(), "Make exact")

    def test_up_and_down_lead_out_of_the_words_and_off_the_slider(self):
        slider = next(w for w in contract.widgets(self.card.body, tk.Canvas) if isinstance(w, cw.Steps))
        self.assertFalse(slider.bind("<Up>") or slider.bind("<Down>"))
        entry = self.card.wants
        self.assertEqual(self.card._arrow_key(SimpleNamespace(widget=entry, keysym="Down")), "break")
        self.assertIsNot(self.keyboard(), entry)
        self.keys._stop()
        self.assertIsNone(self.card._arrow_key(SimpleNamespace(widget=entry, keysym="Down")), "nobody walks: it stays where it was clicked")


class TheWordsKeepTheCursor(slim.SlimRig):
    def test_while_somebody_works_without_a_mouse(self):
        """The pointer lies anywhere then. The field gave up the cursor for PhotoCraft's keys, and there was no frame any more."""
        for walks in (False, True):
            with self.subTest(walks=walks):
                self.arrange()
                self.bar.select_view_panel.query.set(slim.CUP)
                self.sync()
                field = self.entry
                self.ws._on_keys, self.ws.keys.inside = walks, self.card if walks else None
                with patch.object(slim.canvas_select_bar.time, "monotonic", return_value=slim.NOW), patch.object(field, "focus_get", return_value=field), \
                        patch.object(field, "winfo_containing", return_value=None), patch.object(self.card.window, "focus_set") as gives_up:
                    self.picks.told = slim.done("describe", words=slim.CUP)
                    self.sync()
                self.assertEqual(gives_up.called, not walks)


class OneFrame(seams.Walk):
    def test_what_windows_brings_forward_does_not_take_it(self):
        """After saving there were two: on the disk, and on Bring back the others."""
        self.ws.tell("Saved.", actions=("folder", "bring"))
        self.begin()
        self.keys.onto("engine", "save")
        self.ws.said.line.buttons["bring"].focus_set()
        self.steps()
        self.assertIs(self.keyboard(), self.ws.strips["engine"].cv)
        self.assertEqual(self.where(), ("engine", "save"))

    def test_the_frame_on_a_bar_takes_the_other_ones_away(self):
        hide = self.bar.root._roodini_frame = Mock()
        self.begin()
        hide.assert_called_with()

    def test_around_the_card_of_a_job(self):
        """There nothing is chosen, so that a second Enter does not stop it: no button had a frame, and nobody saw where the keys go."""
        self.begin()
        self.runs()
        self.keys.step()
        sides = [w for w in self.ws.main.window.winfo_children() if w.winfo_class() == "Frame" and w.cget("bg") == cw.FOCUS]
        self.assertEqual(len(sides), 4)
        self.keys.step()
        self.assertTrue(all(side.winfo_exists() for side in sides))
        self.keys._stop()
        self.assertFalse(any(side.winfo_exists() for side in sides))

    def test_from_a_tools_card_that_has_led_to_another_tool(self):
        """What now?, Remove it: the frame went back to Select while Remove was open."""
        self.begin()
        self.go("Left", "Left", "Return")  # Edit
        self.assertEqual(self.ws.mode, "fill")
        self.steps()
        self.ws.navigate("remove")
        self.steps()
        self.assertEqual(self.where(), ("operations", "remove"))

    def test_from_what_now_to_edit_the_cursor_is_in_its_box(self):
        """What now?, Change it…: Edit had put the cursor into its text box, and the frame took it away to the button above."""
        self.begin()
        self.go("Left", "Left", "Left", "Return")  # Select
        self.steps()
        self.assertEqual((self.ws.mode, self.keys.inside is self.ws.main), ("select", True))
        self.ws.open_tool("fill")
        self.lost()  # as the card of Select goes, Windows gives the keyboard to PhotoCraft first
        self.steps()
        self.assertIs(self.keyboard(), self.ws.main.field)
        self.assertIs(self.keys.inside, self.ws.main)
        self.assertIsNone(self.where())

    def test_over_the_tools_there_is_nothing(self):
        """Up went from the disk to Remove."""
        self.begin()
        self.keys.onto("engine", "save")
        self.assertEqual(self.go("Up"), ("engine", "save"))
        self.keys.onto("remove", "add")
        self.assertEqual(self.go("Up"), ("operations", "remove"))

    def test_an_arrow_that_points_at_nothing_stays(self):
        self.ws.panel("settings")
        card = self.ws.side
        rows = card.controls()
        boxes = {part: (10, 10 + 30 * i, 100, 30 + 30 * i) for i, part in enumerate(rows)}
        self.stub(patch.object(nearest, "box_of", side_effect=boxes.get))

        def arrow(here, key):
            self.focused.clear()
            self.assertEqual(card._arrow_key(SimpleNamespace(widget=here, keysym=key)), "break")
            return self.keyboard()

        self.assertIs(arrow(rows[1], "Down"), rows[2])
        self.assertIs(arrow(rows[-1], "Down"), rows[0], "a list goes round")
        self.assertIs(arrow(rows[1], "Right"), rows[2])
        boxes[rows[-1]] = (110, *boxes[rows[-2]][1:2], 200, boxes[rows[-2]][3])  # two beside each other at the end
        self.assertIs(arrow(rows[-2], "Right"), rows[-1])
        self.assertIs(arrow(rows[-1], "Up"), rows[-3])
        self.ws.main, main = card, self.ws.main  # under the toolbar it does not go round
        self.assertIsNone(arrow(rows[-1], "Down"))
        self.ws.main = main


class TheGuide(seams.Walk):
    def setUp(self):
        super().setUp()
        self.opened = self.stub(patch.object(self.bar, "open_guide"))

    def test_f1_for_the_control_with_the_frame_when_its_hint_has_gone(self):
        self.assertIsNone(self.bar._help_here(None))
        self.begin()
        self.assertEqual(self.bar._help_here(None), "break")
        self.opened.assert_called_once_with("remove")
        self.keys.onto("engine", "save")
        self.bar._help_here(None)
        self.opened.assert_called_with("save")

    def test_and_in_a_card(self):
        self.ws.tell("Kept.", actions=("save", "bring"))
        self.keys.into(self.ws.said, back=self.begin())
        self.assertIs(self.keyboard(), self.ws.said.line.buttons["save"])
        self.assertEqual(self.bar._help_here(None), "break")
        self.opened.assert_called_once_with(HINTS["do.save"][3])

    def test_how_blurry_it_gets_is_told_in_its_own_chapter(self):
        """F1 on "about 3 results, drawn at 41%" opened the chapter about the buttons of the results."""
        about = ("about 3 results, drawn at 41%", sharpness.REMOVAL_TIP.format("41%"))
        self.pc.update(selection=[10, 10, 400, 300], selectionKey="s1")
        for line, topic in ((about, "soft"), (("", ""), "results")):
            with patch.object(sharpness, "removal_line", return_value=line):
                self.sync()
                self.assertEqual(self.ws.strips["remove"].state.explanation.topic, topic)
        self.assertEqual(hint("results.show").section("soft").topic, "soft")
        self.assertEqual(hint("results.show").section("").topic, "results")


if __name__ == "__main__":
    unittest.main()
