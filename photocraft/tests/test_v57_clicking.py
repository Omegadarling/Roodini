# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57, clicking for another tool (point_at, canvas_click): the tool that has asked stays lit, with a card that has only what this
needs; the way that marked the last thing is ready in the next photo (next_step); and one outline after a click (canvas_live)."""

import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import tkinter as tk
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_v53_bar as slim  # noqa: E402
import test_v53_contract as contract  # noqa: E402
import test_v53_pick as picking  # noqa: E402
import test_v57_next as following  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_click,
    canvas_live,
    canvas_select_bar,
    canvas_start,
    canvas_strip,
    guide_card,
    next_step,
    point_at,
    whats_next,
)
from roodini_photocraft.selection_advice import picture_key  # noqa: E402
from roodini_photocraft.selection_cache import Cut  # noqa: E402


def only_these(case, *rigs):
    """The tests of the rigs it stands on run where they stand."""
    for rig in rigs:
        for name in dir(rig):
            if name.startswith("test_") and name not in vars(case):
                setattr(case, name, None)
    return case


class Clicking(following.OrClickOnIt):
    def lit(self):
        """The tool that is lit in the row."""
        words = following.drawn(self.ws.strips["operations"])
        return [tool for tool in ("Generate", "Select", "Edit", "Expand", "Remove") if words[tool] == canvas_strip.MINT]

    def buttons(self):
        """What can be pressed on the card, from the top."""
        def shows(widget):
            return widget is self.ws.main.body or (bool(widget.winfo_manager()) and shows(widget.master))

        return {b.cget("text").strip(): b for b in contract.widgets(self.ws.main.body, tk.Button) if shows(b) and b.cget("text").strip()}

    def text(self):
        return canvas_select_bar.say(self.ws, self.pc, time.monotonic()).text

    def look(self):
        """One look of the bar, and what it has asked for after it."""
        canvas_select_bar.look(self.ws, self.pc, time.monotonic())
        self.run_soon()

    def run_soon(self):
        while self.soon:
            fn, args = self.soon.pop(0)
            fn(*args)

    def begin(self):
        self.press("click_it")
        self.pc["tool"], self.lent.use = "EditToolbar", "pick"
        self.look()
        self.sync()

    def picked(self, operation="replace", key="doc 2"):
        self.picks.told = slim.done(key=key, operation=operation)
        self.paint((10, 20, 300, 200) if key == "doc 2" else (10, 20, 600, 200), ("Load Selection",), key=key)
        self.look()


class TheToolStays(Clicking):
    """After "or click on it" he was suddenly in Select, with nine buttons, and Remove it had moved into a menu."""

    def test_remove_stays_lit_with_only_what_this_needs(self):
        self.begin()
        self.assertEqual((self.ws.mode, self.ws.serving, self.lit()), ("select", "remove", ["Remove"]))
        self.assertEqual(set(self.buttons()), {"Find", "Remove it", canvas_click.PAINT})
        self.assertEqual(self.text(), point_at.GO)
        self.assertEqual(self.bar.prefs["canvasTool"], "remove")  # after a restart too

    def test_remove_it_is_there_as_soon_as_something_is_marked(self):
        self.begin()
        self.assertEqual(str(self.buttons()["Remove it"]["state"]), "disabled")
        self.paint((10, 20, 300, 200))
        canvas_select_bar.seen(self.ws).pointing = picture_key(self.pc), self.pc["selection"], None
        self.sync()
        with patch.object(whats_next.canvas_cloud, "manual", return_value=False), patch.object(self.ws, "_remove_picked") as remove:
            self.buttons()["Remove it"].invoke()
        remove.assert_called_once_with(free=True)
        self.assertEqual((self.ws.mode, self.ws.serving, self.ws.clicked), ("remove", "", picture_key(self.pc)))

    def test_it_waits_for_what_is_still_looked_for(self):
        self.begin()
        self.picks.running, self.picks.busy = canvas_select_bar.Pick("click"), True
        self.sync()
        with patch.object(self.ws, "_remove_picked") as remove:
            self.buttons()["Remove it"].invoke()
            self.assertEqual((self.ws.mode, self.picks.then.call_args.args[0]), ("remove", "remove"))
            remove.assert_not_called()
            self.picks.then.call_args.args[1]()  # they are in
        remove.assert_called_once_with(free=True)

    def test_what_is_paid_for_starts_from_the_remove_bar(self):
        """That one says first who gets the picture, and this card does not: also while a click is still looked for."""
        self.begin()
        self.picks.running, self.picks.busy = canvas_select_bar.Pick("click"), True
        self.sync()
        with (patch.object(self.bar, "_model", return_value="cloud:openai:gpt-image-2.5-flare"), patch.object(self.ws, "invoke") as invoke,
              patch.object(self.ws, "_after_picks") as after):
            self.buttons()["Remove it"].invoke()
        self.assertEqual((self.ws.mode, invoke.call_count, after.call_count), ("remove", 0, 0))

    def test_paint_instead(self):
        self.begin()
        self.buttons()[canvas_click.PAINT].invoke()
        self.assertEqual((self.ws.mode, self.commands), ("remove", ["add"]))
        self.ws.navigate("select")  # also where something is marked already
        self.commands.clear()
        self.ws.navigate("remove")
        self.paint((10, 20, 300, 200))
        point_at.begin(self.ws, "remove", more=True)
        self.sync()
        self.buttons()[canvas_click.PAINT].invoke()
        self.assertEqual((self.ws.mode, self.commands), ("remove", ["add"]))

    def test_one_more_click(self):
        self.begin()
        self.picked()
        self.assertEqual((self.ws.mode, self.ws.serving, self.ws.clicked), ("remove", "", picture_key(self.pc)))
        self.press("one_more")
        self.sync()
        self.assertEqual((self.lit(), self.text()), (["Remove"], point_at.MORE))
        self.assertEqual(str(self.buttons()["Remove it"]["state"]), "normal")

    def test_shift_marks_one_after_the_other(self):
        self.begin()
        self.picked("add")
        self.sync()
        self.assertEqual((self.ws.mode, self.lit(), self.text()), ("select", ["Remove"], point_at.MORE))
        self.assertEqual(self.bar.select_view_panel.operation, "add")  # a plain click does not take away what is there
        self.picked("subtract", "doc 3")
        self.assertEqual(self.ws.serving, "remove")
        for key in ("doc 4", "doc 5"):  # as many as they like: the third one left a dot of paint instead
            self.picked("add", key)
            self.assertEqual(self.ws.serving, "remove")
        self.pc.update(selection=None, selectionKey="", documentKey="doc 6")  # all undone
        self.look()
        self.assertEqual((self.ws.serving, self.text()), ("remove", point_at.GO))
        self.buttons()[canvas_click.PAINT].invoke()
        self.assertEqual((self.ws.mode, self.bar.select_view_panel.operation), ("remove", "replace"))

    def test_the_first_with_shift_is_not_taken_for_the_last(self):
        """On the screen the card was gone after one Shift-click: the service's own word of the same pick passed for another one."""
        self.begin()
        self.service.selection = SimpleNamespace(outcome=slim.done(key="doc 2", operation="add").outcome)
        self.picked("add")
        self.look()
        self.look()
        self.assertEqual(self.ws.serving, "remove")

    def test_shift_after_click_one_more(self):
        self.paint((10, 20, 300, 200))
        point_at.begin(self.ws, "remove", more=True)
        told = slim.done(key="doc 2", operation="add")
        self.picked("add")
        self.assertEqual(self.ws.mode, "remove")  # one more was wanted
        point_at.begin(self.ws, "remove", more=True)
        self.pc["tool"], self.lent.use = "EditToolbar", "pick"
        self.look()
        self.picks.told = told._replace(pick=canvas_select_bar.Pick("click", "add", held=True))
        self.look()
        self.assertEqual(self.ws.serving, "remove")

    def test_what_was_clicked_with_shift_can_be_undone(self):
        """A wrong one stood there, and only PhotoCraft's Ctrl+Z helped."""
        self.begin()
        self.assertNotIn("Undo", self.buttons())
        self.picked("add")
        self.sync()
        self.assertIn("Undo", self.buttons())

    def test_the_next_words_take_the_place_of_the_last_ones(self):
        """"the fallen tulip" stood there in the next photo, and what she wrote came behind it."""
        memory, query = canvas_select_bar.seen(self.ws), self.bar.select_view_panel.query
        query.set("the fallen tulip")
        self.begin()
        entry = self.ws.main.wants
        memory.found = "the fallen tulip"
        self.assertTrue(entry.select_when())
        query.set("the fallen tulip and")  # somebody is adding to them
        self.assertFalse(entry.select_when())
        query.set("the fallen tulip")
        with patch.object(tk.Misc, "focus_get", return_value=entry):
            self.picks.told = slim.done("describe", "add", key="doc 2", words="the fallen tulip")
            self.paint((10, 20, 300, 200), ("Load Selection",))
            self.look()
            self.sync()
        self.assertEqual((entry.index("sel.first"), entry.index("sel.last")), (0, len("the fallen tulip")))

    def test_esc_while_something_else_is_under_way(self):
        """No tool can be opened then. The card stayed with nothing that could be clicked, under a notice nobody had asked for."""
        self.begin()
        self.ws.pending, self.ws.live.on, self.ws.live.why = True, False, ""
        with patch.object(self.ws, "notice") as notice:
            self.look()
            self.look()
        notice.assert_not_called()
        self.ws.pending = False
        self.look()
        self.assertEqual((self.ws.mode, self.ws.serving), ("remove", ""))

    def test_esc_leads_back(self):
        self.begin()
        self.commands.clear()
        self.ws.live.on, self.ws.live.why = False, ""
        self.look()
        self.assertEqual((self.ws.mode, self.ws.serving, self.commands), ("remove", "", ["add"]))

    def test_so_does_a_tool_of_photocrafts_which_stays_in_the_hand(self):
        self.begin()
        self.commands.clear()
        self.pc["tool"], self.lent.use = "Hand", ""
        self.ws.live.on, self.ws.live.why = False, "Hand tool"
        self.look()
        self.assertEqual((self.ws.mode, self.commands), ("remove", []))

    def test_select_itself_is_the_whole_select(self):
        self.begin()
        self.ws.invoke("select", None, None)
        self.sync()
        self.assertEqual((self.ws.serving, self.lit(), canvas_select_bar.seen(self.ws).pointing), ("", ["Select"], None))
        for words in ("Pick", "Make exact", "Edges…"):
            self.assertIn(words, self.buttons())

    def test_all_of_it_wherever_selects_slider_stands(self):
        """She had left it on the smallest part, and this card has none."""
        self.bar.select_view_panel.depth = SimpleNamespace(get=lambda: 3, set=Mock())
        live = canvas_live.LivePick.__new__(canvas_live.LivePick)
        live.ws, live.bar = self.ws, self.bar
        self.assertEqual(live.depth, 3)
        self.ws.serving = "remove"
        self.assertEqual(live.depth, 0)
        self.ws.serving = "fill"
        self.assertEqual(live.depth, 3)

    def test_mark_them(self):
        self.paint((10, 20, 300, 200))
        with patch.object(self.picks, "add") as add:
            point_at.add_more(self.ws, None, None)
            self.sync()
            add.assert_not_called()  # nobody knows where they are: each is clicked
            self.assertEqual((self.lit(), self.text()), (["Remove"], point_at.MORE))
            point_at.add_more(self.ws, Cut(Image.new("L", (40, 30), 255)), None)
        self.assertEqual((add.call_args.args[0].action, add.call_args.args[0].operation), ("parts", "add"))

    def test_the_words_of_this_card_name_no_button_that_is_not_there(self):
        self.begin()
        self.picks.told = slim.ended("nothing", "box")._replace(at=time.monotonic() + 1)
        self.sync()
        self.sync()
        labels = [w.cget("text").replace("\n", " ") for w in contract.widgets(self.ws.main.body, tk.Label)]
        self.assertIn(canvas_click.NO_BOX["remove"], labels)
        self.assertFalse(any("Make exact" in text for text in labels))

    def test_on_the_small_bar(self):
        self.bar.prefs["canvasCompact"] = True
        self.fixture.tether.rect.return_value = self.fixture.tether.client_rect.return_value = (0, 0, 780, 700)
        self.begin()
        self.assertEqual(set(self.buttons()), {"Find", "Remove it", canvas_click.PAINT})

    def test_edit_stays_lit_too(self):
        """It threw her into Select, and her sentence was out of sight."""
        self.ws.navigate("fill")
        self.ws.drafts["fill"].set("make the bin red")
        point_at.begin(self.ws)
        self.sync()
        self.assertEqual((self.ws.serving, self.lit()), ("fill", ["Edit"]))
        self.assertEqual(set(self.buttons()), {"Find", canvas_click.BACK, canvas_click.PAINT})
        self.buttons()[canvas_click.BACK].invoke()
        self.assertEqual((self.ws.mode, self.ws.serving, self.ws.drafts["fill"].get()), ("fill", "", "make the bin red"))

    def test_where_the_older_card_is_it_stays_as_it_was(self):
        with patch.object(self.ws, "slim", return_value=False), patch.object(self.ws, "panel"):
            point_at.begin(self.ws, "remove")
        self.assertEqual((self.ws.mode, self.ws.serving), ("select", ""))

    def test_add_ends_with_it_there_too(self):
        """Click one more, and then another tool instead: the next thing picked in Select came to what was marked, without a word."""
        self.paint((10, 20, 300, 200))
        with patch.object(self.ws, "slim", return_value=False), patch.object(canvas_live, "usable", return_value=False):
            point_at.add_more(self.ws, None, None)
            self.assertEqual((self.ws.side_key, self.bar.select_view_panel.operation), ("refine", "add"))
            self.ws.invoke("remove", None, None)
        self.assertEqual((self.ws.mode, self.bar.select_view_panel.operation), ("remove", "replace"))


class APartIsMissing(Clicking):
    """Select's line says what is missing, with the button that gets it. The card had gone before anybody could read it: "or click on it"
    and Point at it did nothing at all."""

    def setUp(self):
        super().setUp()
        self.lacks, live = "Select needs its model on this computer.", self.ws.live
        live.on, live.picking, live.why = False, False, ""  # it has been on before, in this session
        lacks = patch.object(canvas_start, "select_lacks", side_effect=lambda _ws: self.lacks)
        lacks.start()
        self.addCleanup(lacks.stop)
        live.begin.side_effect = lambda: vars(live).update(on=not self.lacks, picking=not self.lacks)

    def looks(self):
        for _ in range(3):
            self.look()
            self.sync()
            self.run_soon()
        return self.ws.mode, self.ws.serving, self.ws.live.on

    def test_the_card_stays_and_goes_on_by_itself(self):
        for tool, begin in (("remove", lambda: point_at.begin(self.ws, "remove")), ("fill", lambda: point_at.begin(self.ws)),
                            ("fill", lambda: point_at.background(self.ws))):
            with self.subTest(tool):
                self.lacks, self.ws.live.on, self.ws.live.picking = "It is on its way.", False, False
                self.ws.navigate(tool)
                begin()
                self.assertEqual(self.looks(), ("select", tool, False))
                self.lacks = ""  # it is here, and this card has no Pick to press
                self.assertEqual(self.looks(), ("select", tool, True))
                self.ws.live.on = self.ws.live.picking = False  # Esc
                self.assertEqual(self.looks()[:2], (tool, ""))


class TheNextPhoto(Clicking):
    """He had clicked the container, and for the next car the brush was in his hand again. He does ten of them an evening."""

    def setUp(self):
        super().setUp()
        lacks = patch.object(canvas_start, "select_lacks", return_value="")
        self.lacks = lacks.start()
        self.addCleanup(lacks.stop)

    def clicked_and_gone(self):
        self.ws.clicked = picture_key(self.pc)
        self.paint((10, 20, 300, 200), ("Load Selection",))
        next_step.began(self.ws)
        next_step.click_again(self.ws)
        self.run_soon()
        self.assertEqual(self.ws.mode, "remove")

    def open(self, name="next.jpg", **more):
        self.pc.update(selection=None, selectionKey="", selectedBy=(), history=("Open",), documentKey=name, tool="SelectionBrush", **more)
        self.pc["document"] = {**self.pc["document"], "name": name}
        self.lent.use = "add"  # it has been in the hand since the photo before
        next_step.click_again(self.ws)
        self.run_soon()

    def test_clicking_is_ready_there(self):
        self.clicked_and_gone()
        self.open()
        self.assertEqual((self.ws.mode, self.ws.serving), ("select", "remove"))

    def test_once_for_each_photo(self):
        self.clicked_and_gone()
        self.open()
        self.buttons()[canvas_click.PAINT].invoke()
        next_step.click_again(self.ws)
        self.run_soon()
        self.assertEqual(self.ws.mode, "remove")
        self.ws.open_tool("remove")
        next_step.click_again(self.ws)
        self.run_soon()
        self.assertEqual(self.ws.mode, "remove")
        self.open("third.jpg")
        self.assertEqual(self.ws.serving, "remove")

    def test_also_where_several_are_opened_one_after_the_other(self):
        """Ten cars an evening, opened together: the last one is in front, and the brush was in his hand there."""
        self.clicked_and_gone()
        self.open("a.jpg")
        self.pc["tool"], self.lent.use = "EditToolbar", "pick"
        self.look()
        self.pc.update(documentKey="b.jpg", document={**self.pc["document"], "name": "b.jpg"})
        for _ in range(3):
            self.sync()
            self.run_soon()
        self.assertEqual((self.ws.serving, canvas_select_bar.seen(self.ws).pointing[0]), ("remove", picture_key(self.pc)))

    def test_a_photo_that_is_closed_brings_no_notice(self):
        self.clicked_and_gone()
        self.open()
        self.pc["tool"], self.lent.use = "EditToolbar", "pick"
        self.look()
        self.ws.live.on, self.ws.live.why = False, ""
        self.pc.update(document=None, documentKey="", tool="Move", view=None)
        with patch.object(self.ws, "notice") as notice:
            self.look()
        self.assertEqual(self.ws.mode, "remove")
        notice.assert_not_called()

    def test_a_card_that_is_open_stays(self):
        """The name of a picture to be saved, while another photo is looked at."""
        self.clicked_and_gone()
        self.ws.panel("settings")
        self.open()
        self.assertEqual((self.ws.mode, self.ws.side_key), ("remove", "settings"))
        self.ws.panel(None)
        next_step.click_again(self.ws)
        self.run_soon()
        self.assertEqual(self.ws.serving, "remove")

    def test_who_has_painted_since_has_the_brush(self):
        self.clicked_and_gone()
        self.ws.clicked = None
        self.paint((10, 20, 300, 200))
        next_step.began(self.ws)
        self.open()
        self.assertEqual(self.ws.mode, "remove")

    def test_also_where_remove_is_opened_there_from_another_tool(self):
        """The brush that Remove gives would have come a moment later, and ended the clicking."""
        self.clicked_and_gone()
        self.ws.navigate("fill")
        self.pc.update(selection=None, selectionKey="", selectedBy=(), history=("Open",), documentKey="next.jpg", tool="Move")
        self.pc["document"] = {**self.pc["document"], "name": "next.jpg"}
        self.commands.clear()
        self.ws.open_tool("remove")
        self.run_soon()
        self.assertEqual((self.ws.serving, self.commands), ("remove", []))
        self.ws.open_tool("remove")  # pressed again: they want the brush
        self.assertEqual((self.ws.mode, self.commands), ("remove", ["add"]))

    def test_not_in_the_way_of_anything(self):
        self.clicked_and_gone()
        self.lacks.return_value = "Select needs one more part."
        self.open("a.jpg")
        self.assertEqual(self.ws.mode, "remove")
        self.lacks.return_value = ""
        with patch.object(guide_card, "leads", return_value=True):
            self.open("b.jpg")
        self.assertEqual(self.ws.mode, "remove")
        self.open("c.jpg", unfinished=True)
        self.assertEqual(self.ws.mode, "remove")
        self.pc["unfinished"] = False
        next_step.click_again(self.ws)  # once that is over
        self.run_soon()
        self.assertEqual(self.ws.serving, "remove")

    def test_a_removal_that_select_has_begun_is_none_of_these(self):
        self.paint((10, 20, 300, 200), ("Load Selection",))
        next_step.began(self.ws)
        self.assertFalse(self.ws.by_click)


def hose(loose=0):
    """The same hose, as another list has it: a few pixels looser."""
    mask = Image.new("L", picking.SIZE)
    left, top, right, bottom = picking.CUP.box
    ImageDraw.Draw(mask).rectangle((left - loose, top - loose, right + loose, bottom + loose), fill=255)
    return Cut(mask)


class OneOutline(following.ThePink):
    """Two outlines lay on each other, a teal one and the pink one, and ended at different places: "Which one is my selection?" """

    def setUp(self):
        super().setUp()
        self.begin()
        self.hand.point = picking.ON_CUP

    def test_another_list_finds_the_same_thing_anew(self):
        self.select(hose())
        self.light[1][:] = [hose(3)]
        self.tick()
        self.tick()
        self.assertEqual(self.lit(), [])
        self.hand.alt = True  # what Alt would take away shows all the same
        self.tick()
        self.tick()
        self.assertEqual(len(self.lit()), 1)

    def test_right_after_a_click_nothing_else_lights_up_until_the_mouse_moves(self):
        both = Image.new("L", picking.SIZE, 255)  # the mouse stands still, and a list comes that has much more there
        self.click(picking.ON_CUP)
        self.looks(1)
        self.done()
        self.tick()
        self.live._done.cut = picking.BOWL  # what was lit then is no longer what is found there
        self.light[1][:] = [Cut(both)]
        for _ in range(3):
            self.tick()
        self.assertEqual(self.lit(), [])
        self.hand.point = self.hand.point[0] + 40, self.hand.point[1]
        self.tick()
        self.tick()
        self.assertEqual(len(self.lit()), 1)

    def test_one_of_two_that_are_selected_is_selected_already(self):
        """Both hoses, one after the other with Shift: the one under the mouse got a green line around its pink."""
        both = hose().image()
        both.paste(255, tuple(picking.BOWL.box))
        self.select(Cut(both))
        self.assertTrue(self.live._has(hose(2), "replace"))
        handle = Image.new("L", picking.SIZE)
        left, top, _right, bottom = picking.CUP.box
        handle.paste(255, (left, top, left + 30, bottom))
        self.assertFalse(self.live._has(Cut(handle), "replace"), "a part of it is another thing to take")

    def test_over_what_is_selected_no_closer_look_is_promised(self):
        """Nothing lights up there, for it is selected. "Nothing lights up here, but a click looks closer" is not true of it."""
        self.select(hose())
        self.hand.moved = float("-inf")
        for _ in range(3):
            self.tick()
        self.assertEqual((self.lit(), self.live.unlit), ([], False))

    def test_what_is_selected_already_adds_nothing(self):
        self.select(hose(30))
        self.assertTrue(self.live._has(hose(), "add"))
        self.assertFalse(self.live._has(hose(), "replace"), "there it would take less")


only_these(TheToolStays, following.OrClickOnIt)
only_these(APartIsMissing, following.OrClickOnIt)
only_these(TheNextPhoto, following.OrClickOnIt)
only_these(Clicking, following.OrClickOnIt)
only_these(OneOutline, following.ThePink)

if __name__ == "__main__":
    unittest.main()
