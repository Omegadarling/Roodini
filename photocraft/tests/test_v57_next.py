# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57, the first step and what is marked: what the Remove bar says before anything is marked, after a dot and after a ring
that has filled itself (next_step, strokes), the brush that is in the hand by itself, the pink on what is selected (marked,
canvas_live), Both, the arrow keys while a job runs (result_keys), and PhotoCraft's own strip over the photo (gray_strip)."""

import math
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

try:
    import tkinter  # noqa: F401
except ImportError as exc:
    raise unittest.SkipTest("Tk not installed") from exc

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_peek as peeking  # noqa: E402
import test_v53_bar as slim  # noqa: E402
import test_v53_contract as contract  # noqa: E402
import test_v53_pick as picking  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_live,
    canvas_say,
    canvas_select_bar,
    canvas_strip,
    gray_strip,
    guide_card,
    marked,
    next_step,
    point_at,
    result_keys,
    strokes,
    win_shortcut,
)
from roodini_photocraft.canvas_select_bar import Pick  # noqa: E402
from roodini_photocraft.selection import key_for  # noqa: E402
from roodini_photocraft.selection_advice import _same_selection, note_area, selected_by  # noqa: E402
from roodini_photocraft.selection_cache import Cut  # noqa: E402
from roodini_photocraft.setup_words import OWN_FIRST  # noqa: E402
from roodini_photocraft.tips import NO_SELECTION, WAIT_JOB  # noqa: E402
from roodini_photocraft.win_shortcut import Way  # noqa: E402

WINDOW = (0, 0, 1920, 1080)
CANVAS = {"canvas": [80, 100, 1500, 1000], "window": [1920, 1080], "holes": [], "strip": True, "dialog": False}


def drawn(strip):
    """The words on a toolbar with their colors."""
    return {strip.cv.itemcget(i, "text"): strip.cv.itemcget(i, "fill") for i in strip.cv.find_all() if strip.cv.type(i) == "text"}


class RemoveRig(contract.Rig):
    """The Canvas bar with Remove open, a photo of one layer in front, PhotoCraft's Move tool in the hand, nothing marked."""

    def setUp(self):
        super().setUp()
        self.tether = self.fixture.tether
        self.tether.rect.return_value = self.tether.client_rect.return_value = WINDOW
        self.tether.available, self.tether.down.return_value = True, False
        self.tether.front.return_value, self.tether.pressed.return_value = "photocraft", False
        self.hand = SimpleNamespace(press=None, ways=(), released=win_shortcut.NEVER, menus=win_shortcut.NEVER,
                                    on_bar=win_shortcut.NEVER, escaped=win_shortcut.NEVER, pen=win_shortcut.NEVER)
        self.tether.hand.side_effect = lambda: self.hand
        self.lent = self.service.lent = contract.lent(theirs={})
        self.bar.remove_scene = canvas_strip_auto()
        self.wide, self.high = self.pc["document"]["width"], self.pc["document"]["height"]
        self.pc.update(tool="Move", quickMask=False, pickMode=None, chrome=dict(CANVAS), menuOpen=False, unfinished=False, flat=True,
                       selection=None, selectionKey="", selectedBy=(), history=("Open",), brush=200.0, revision=1,
                       view={"zoom": 1.0, "center": [self.wide / 2, self.high / 2], "canvas": [80, 100, 1500, 1000],
                             "window": [1920, 1080], "ppp": 1.0, "holes": []})
        self.commands = []
        patched = patch.object(self.ws, "_editor", lambda action, _key: self.commands.append(action))
        patched.start()
        self.addCleanup(patched.stop)
        self.ws.navigate("remove")
        self.sync()

    @property
    def strip(self):
        return self.ws.strips["remove"]

    def step(self):
        return next_step.step(self.ws, self.pc)

    def press(self, action):
        """A click on what does this on the Remove bar; "explain" for the one that is off."""
        self.sync()
        x, y, w, h, *_ = next(hit for hit in self.strip.hits if hit[4] == action)
        self.ws.invoke(action, self.strip, SimpleNamespace(x=x + w / 2, y=y + h / 2, x_root=0, y_root=0))

    def paint(self, bounds, steps=("Selection Brush",), key="doc 2"):
        self.pc.update(selection=list(bounds), selectionKey=key, documentKey=key, selectedBy=("Open", *steps),
                       history=("Open", *steps), revision=self.pc["revision"] + 1)


def canvas_strip_auto():
    from roodini_photocraft.removal_advice import AUTO

    return AUTO


class NothingIsMarked(RemoveRig):
    def test_the_row_says_what_to_do(self):
        """Two people had their photo open, pressed the gray button and clicked on the thing: nothing happened."""
        words = drawn(self.strip)
        self.assertEqual(words[next_step.PAINT], canvas_strip.TEXT)  # in the bright letters, not in the small gray ones
        self.assertIn(next_step.CLICK, words)
        self.assertIn("Remove it", words)
        self.assertNotIn("Remove", words)  # that is the tool, in the row above
        self.assertNotIn("Make a selection", words)
        self.assertIn("Remove", drawn(self.ws.strips["operations"]))

    def test_the_button_that_is_off_answers(self):
        go = next(hit for hit in self.strip.hits if hit[5] == NO_SELECTION)
        with patch.object(self.ws, "notice") as notice:
            self.ws.invoke("explain", self.strip, SimpleNamespace(x=go[0] + 5, y=go[1] + 5))
        notice.assert_not_called()
        self.assertTrue(self.strip.state.step_lit)
        self.assertEqual(drawn(self.strip)[next_step.PAINT], canvas_strip.DARK)
        self.ws.step_lit = time.monotonic() - 0.01
        self.sync()
        self.assertEqual(drawn(self.strip)[next_step.PAINT], canvas_strip.TEXT)

    def test_not_while_something_else_is_to_be_said(self):
        self.assertIs(self.step(), next_step.NOTHING)
        for name, change in {"no photo": {"documentKey": ""}, "gone": {"connected": False}, "silent": {"waiting": True},
                             "quick mask": {"quickMask": True}}.items():
            with self.subTest(name), patch.dict(self.pc, change):
                self.assertIsNone(self.step())
        self.service.busy.return_value = True
        self.assertIsNone(self.step())
        self.assertFalse(next_step.light_up(self.ws, NO_SELECTION))  # then the notice says why
        self.service.busy.return_value = False
        self.assertFalse(next_step.light_up(self.ws, WAIT_JOB))

    def test_in_the_lesson_its_card_says_the_rest(self):
        with patch.object(guide_card, "leads", return_value=True):
            self.sync()
            words = drawn(self.strip)
        self.assertIn(next_step.PAINT, words)
        self.assertNotIn(next_step.CLICK, words)

    def test_the_small_bar_has_a_row_for_it(self):
        self.bar.prefs["canvasCompact"] = True
        self.sync()
        self.assertEqual(self.strip.height, canvas_strip.COMPACT_PAID[1])
        words = drawn(self.strip)
        for text in (next_step.PAINT, next_step.CLICK, "Remove it"):
            self.assertIn(text, words)  # none of them is cut

    def test_the_sentence_takes_the_brush_too(self):
        self.press("add")
        self.assertEqual(self.commands, ["add"])
        spots = [hit[:4] for hit in self.strip.hits if hit[4] == "add"]
        self.assertEqual(len(spots), 2)
        self.assertEqual([action for action, _ in self.strip.stops].count("add"), 1)  # once is enough without a mouse

    def test_the_engine_is_off(self):
        """It stood small and orange at the side, and a man who had waited for a removal had not seen it."""
        off = SimpleNamespace(words="off")
        with (patch.object(next_step.canvas_start, "engine_off", return_value=off), patch.object(self.bar, "needs_computer", return_value=True),
              patch.object(next_step.canvas_start, "start_engine") as start):
            self.sync()
            self.assertIn(next_step.START, drawn(self.strip))
            self.press("start_ai")
        start.assert_called_once_with(self.ws)
        with (patch.object(next_step.canvas_start, "engine_off", return_value=off),
              patch.object(self.bar, "needs_computer", return_value=False)):
            self.assertIs(self.step(), next_step.NOTHING)  # a method that needs none


class TheBrushByItself(RemoveRig):
    def test_with_a_press_on_remove(self):
        self.ws.open_tool("remove")
        self.assertEqual(self.commands, ["add"])
        self.assertEqual(self.ws._brush_tool, "remove")  # it goes back when the tool is left

    def test_never_without_a_press(self):
        self.ws.navigate("remove")  # a photo that is opened, a job that ends, the menu of PhotoCraft's
        self.assertEqual(self.commands, [])

    def test_not_in_a_hand_that_knows_what_it_does(self):
        cases = {"a lasso": {"tool": "Lasso"}, "a pen": {"tool": "Pen"}, "something is marked": {"selection": [1, 2, 30, 40]},
                 "a transform": {"unfinished": True}, "a text": {"menuOpen": True}, "an older PhotoCraft": {"tool": None}}
        for name, change in cases.items():
            with self.subTest(name), patch.dict(self.pc, change):
                self.ws.open_tool("remove")
                self.assertEqual(self.commands, [])
        self.lent.theirs = {"tool": "Lasso"}  # Pick has PhotoCraft's tool for a moment longer
        with patch.dict(self.pc, tool=next_step.IDLE):
            self.ws.open_tool("remove")
        self.assertEqual(self.commands, [])

    def test_who_has_put_it_down_does_not_get_it_again(self):
        self.pc["tool"], self.lent.use = "SelectionBrush", "add"
        self.sync()
        self.press("add")
        self.lent.want.assert_called_with("")
        self.pc["tool"], self.lent.use = "Move", ""
        self.ws.open_tool("remove")
        self.assertEqual(self.commands, [])
        self.ws._brush_pressed = float("-inf")
        self.press("add")  # until they take it themselves
        self.ws.open_tool("remove")
        self.assertEqual(self.commands, ["add", "add"])

    def job(self, state, **more):
        self.service.state.snapshot.return_value = {**self.service.state.snapshot.return_value, "state": state, "kind": "fill",
                                                    "serial": 9, "variations": [], "tool": "remove", **more}
        self.service.busy.return_value = state == "running"

    def test_a_tool_they_have_chosen_meanwhile_stays(self):
        """The results wait, somebody takes the Clone Stamp to go on with, and presses Keep."""
        self.lent.given = "Move", time.monotonic() - 60
        for tool, wanted in (("CloneStamp", []), ("Zoom", []), ("Move", ["add"])):
            with self.subTest(tool):
                self.ws.held_brush, self.pc["tool"] = time.monotonic() + 1, tool
                next_step.brush_again(self.ws)
                self.assertEqual((self.commands, self.ws.held_brush), (wanted, 0.0))
        self.commands.clear()
        self.lent.given = "", time.monotonic()  # another one was there already as the job began
        self.ws.held_brush = time.monotonic() + 1
        next_step.brush_again(self.ws)
        self.assertEqual(self.commands, [])

    def test_it_is_back_after_a_keep(self):
        self.pc["tool"], self.lent.use, self.ws._brush_tool = "SelectionBrush", "add", "remove"
        with patch.object(self.ws, "_job_view", return_value="progress"):
            self.ws._follow_brush()
        self.lent.want.assert_called_once_with("")
        self.pc["tool"], self.lent.use, self.lent.given = "Move", "", ("Move", time.monotonic())
        next_step.brush_again(self.ws)
        self.assertEqual(self.commands, ["add"])
        next_step.brush_again(self.ws)
        self.assertEqual(self.commands, ["add"])

    def test_not_after_a_discard_when_the_marking_is_still_there(self):
        self.ws.held_brush = time.monotonic() + 0.02
        self.pc["selection"] = [1, 2, 30, 40]
        next_step.brush_again(self.ws)
        time.sleep(0.03)
        self.pc["selection"] = None  # they have gone on, and take it away later
        next_step.brush_again(self.ws)
        self.assertEqual(self.commands, [])

    def fit(self, brush, wide, high, fit=next_step.fit_brush):
        """The size it gets, None where it is left alone."""
        self.pc["document"].update(width=wide, height=high)
        self.pc["brush"], self.service.client.call = brush, Mock()
        with patch.object(next_step.threading, "Thread", picking.Now), patch.object(self.bar, "call_soon", lambda fn, *args: fn(*args)):
            fit(*(self.ws, self.pc)[:1 if fit is next_step.fits_on else 2])
        calls = self.service.client.call.call_args_list
        for call in calls:
            self.assertEqual(call.args, ("ui.set",))
        return calls[-1].kwargs["selectionBrush"]["size"] if calls else None

    def test_a_brush_that_fits_the_photo(self):
        """PhotoCraft's comes with 200 pixels: a seventh of a small photo."""
        self.assertIsNone(self.fit(57.0, 1536, 1024))  # somebody has chosen that
        self.assertEqual(self.fit(200.0, 1536, 1024), 69)
        self.assertIsNone(self.fit(69.0, 1536, 1024))
        self.assertIsNone(self.fit(200.0, 1536, 1024))  # set back to it by hand

    def test_and_the_next_one(self):
        """PhotoCraft keeps the size over a restart: after a small photo a stroke in a large one was a thread."""
        self.fit(200.0, 800, 600)
        self.assertEqual(self.bar.prefs[next_step.FITTED], 40)
        self.assertEqual(self.fit(40.0, 6000, 4000), 270)
        self.assertEqual(self.fit(270.0, 1536, 1024), 69)
        self.assertIsNone(self.fit(120.0, 6000, 4000))  # chosen by hand
        self.assertEqual(self.bar.prefs[next_step.FITTED], 69)

    def test_a_size_that_was_not_taken_is_not_noted(self):
        self.pc["brush"], self.service.client.call = 200.0, Mock(side_effect=next_step.ControlError("a dialog is open"))
        with patch.object(next_step.threading, "Thread", picking.Now), patch.object(self.bar, "call_soon", lambda fn, *args: fn(*args)):
            next_step.fit_brush(self.ws, self.pc)
        self.assertNotIn(next_step.FITTED, self.bar.prefs)

    def test_another_photo_with_the_brush_in_the_hand(self):
        """Nothing is pressed then: the brush is there already."""
        self.bar.prefs[next_step.FITTED], self.lent.use = 69, "add"
        self.assertEqual(self.fit(69.0, 6000, 4000, next_step.fits_on), 270)
        self.assertIsNone(self.fit(69.0, 6000, 4000, next_step.fits_on))  # asked once for each photo
        self.lent.use = ""
        self.assertIsNone(self.fit(69.0, 800, 600, next_step.fits_on))  # their own tool is in the hand
        self.lent.use = "add"
        with patch.object(guide_card, "leads", return_value=True):
            self.assertIsNone(self.fit(69.0, 800, 600, next_step.fits_on))  # the lesson has a size of its own


class TheFirstClick(RemoveRig):
    """Remove was open from the start, and they click on the thing with PhotoCraft's Move tool in the hand."""

    def setUp(self):
        super().setUp()
        self.looks = [(time.monotonic(), dict(self.pc))]
        self.bar.watcher.looks_since = lambda began: [look for look in self.looks if look[0] > began]
        next_step.touched(self.ws)

    def click(self, x=790, y=550, began=None, **does):
        """``does``: what PhotoCraft shows after it and not before."""
        began = time.monotonic() if began is None else began
        self.hand.ways = (*self.hand.ways, Way(began, began + 0.001, ((x, y),)))
        self.pc.update(does)
        self.looks.append((began + 1000, dict(self.pc)))
        next_step.touched(self.ws)
        self.looks.pop()
        return self.commands

    def test_the_bar_answers_and_the_brush_is_there(self):
        self.assertEqual(self.click(), ["add"])
        self.assertGreater(self.ws.step_lit, time.monotonic())
        next_step.touched(self.ws)
        self.assertEqual(self.commands, ["add"])  # once for each press

    def test_not_for_somebody_who_works_with_layers(self):
        for name, change in {"layers": {"flat": False}, "another tool": {"tool": "Brush"}, "something is marked": {"selection": [1, 2, 3, 4]},
                             "a transform": {"unfinished": True}}.items():
            with self.subTest(name), patch.dict(self.pc, change):
                next_step.touched(self.ws)
                self.assertEqual(self.click(), [])
        self.assertEqual(self.click(5, 5), [])  # beside the photo
        self.pc["view"]["holes"] = [[700, 500, 900, 600]]
        self.assertEqual(self.click(), [])  # on PhotoCraft's own strip
        self.pc["view"]["holes"] = []
        self.ws.brush_down = True
        self.assertEqual(self.click(), [])

    def test_not_when_the_press_has_done_something(self):
        for name, change in {"a layer that is not locked was moved": {"documentKey": "doc 9"}, "a list of the options bar": {"stamp": 9},
                             "Space held, and the photo pushed": {"view": {**self.pc["view"], "center": [1, 2]}}}.items():
            with self.subTest(name):
                self.assertEqual(self.click(**change), [])
        self.assertEqual(self.click(), ["add"])

    def test_an_entry_of_a_menu_that_hangs_over_the_photo(self):
        """View, Zoom In with the Move tool in the hand: the Move tool was gone."""
        with patch.object(self.ws, "_seen_through"), patch.object(self.ws, "sync"):
            self.ws.menu_open(True)
            self.assertEqual(self.click(), [])  # it is looked at while Roodini still waits for the menu to go
            began = time.monotonic()
            self.looks.append((began + 1000, dict(self.pc)))  # the first look after it, for which Roodini waits
            self.ws.menu_open(False)
            self.looks.pop()
        self.assertIsNone(self.ws._menu)
        self.assertEqual(self.click(began=began - 0.001), [])  # and after that
        self.ws.menu_ended = time.monotonic() - 1
        self.assertEqual(self.click(), ["add"])

    def test_a_button_of_a_dialog_in_front_of_the_photo(self):
        """Image Size, Cancel."""
        quiet = self.pc["chrome"]
        self.pc["chrome"] = {**quiet, "dialog": True}
        next_step.touched(self.ws)
        self.assertEqual(self.click(chrome=quiet), [])
        self.looks.append((time.monotonic(), {**self.pc, "chrome": {**quiet, "dialog": True}}))  # open so shortly that no sync has seen it
        self.assertEqual(self.click(), [])
        self.looks.pop()
        self.assertEqual(self.click(), ["add"])

    def test_photocraft_says_that_nothing_can_be_moved(self):
        """Rubbing over the thing with the Move tool brings its dialog about the Background layer."""
        quiet = {name: self.pc.get(name) for name in ("chrome", "stamp", "view")}
        asks = {"chrome": {**self.pc["chrome"], "dialog": True}, "stamp": 7, "view": None}  # as PhotoCraft tells it
        self.assertEqual(self.click(**asks), [])
        self.assertEqual(self.click(700, 500, **quiet), ["add"])  # Cancel, and the brush is there for the next try
        self.commands.clear()
        self.click(**asks)
        self.assertEqual(self.click(700, 500, **quiet, documentKey="doc 8"), [])  # "Convert to Layer": now it can be moved
        self.click(5, 5, **asks)  # a press on a panel has brought that one
        self.assertEqual(self.click(700, 500, **quiet), [])

    def test_the_middle_of_a_press_is_no_rest(self):
        """With Space held the last sync before the end of the push may have seen the photo where it is left."""
        view = {**self.pc["view"], "center": [1, 2]}
        self.pc["view"], self.tether.down.return_value = view, True
        next_step.touched(self.ws)
        self.tether.down.return_value = False
        self.assertEqual(self.click(), [])

    def test_the_move_tool_they_have_chosen_stays(self):
        self.pc["tool"], self.lent.use = "SelectionBrush", "add"
        next_step.touched(self.ws)
        self.pc["tool"], self.lent.use, self.lent.given = "Move", "", ("", time.monotonic())
        next_step.touched(self.ws)
        self.assertEqual((self.click(), self.click()), ([], []))
        self.pc["tool"] = "SelectionBrush"
        next_step.touched(self.ws)
        self.pc["tool"], self.lent.given = "Move", ("Move", time.monotonic())  # Roodini has put that one back
        next_step.touched(self.ws)
        self.assertEqual(self.click(), ["add"])


class ADot(RemoveRig):
    def test_what_counts_as_one(self):
        self.pc["brush"] = 69.0
        self.paint((262, 262, 77, 77))  # as PhotoCraft tells a dab of 69 pixels
        at = next_step.dot(self.pc)
        self.assertAlmostEqual(at[0] * self.wide, 300.5)
        for name, change in {"a stroke": {"selection": [262, 262, 200, 77]}, "a second one": {"selectedBy": ("Open", *["Selection Brush"] * 2)},
                             "the marquee": {"selectedBy": ("Open", "Rectangular Marquee")}, "nothing": {"selection": None},
                             "nobody knows the brush": {"brush": None}}.items():
            with self.subTest(name):
                self.assertIsNone(next_step.dot({**self.pc, **change}))

    def test_it_takes_the_whole_thing(self):
        self.pc["brush"] = 69.0
        self.paint((262, 262, 77, 77))
        self.sync()
        with patch.object(next_step.canvas_start, "select_lacks", return_value=""):
            self.assertIs(self.step(), next_step.A_DOT)
            self.press("whole_thing")
        (pick,), _ = self.picks.add.call_args
        self.assertEqual((pick.action, pick.operation, pick.tool, pick.depth), ("click", "replace", "remove", 0))
        self.assertAlmostEqual(pick.target[0] * self.wide, 300.5)
        with patch.object(next_step.canvas_start, "select_lacks", return_value="Select needs its own model."):
            self.assertIsNone(self.step())  # what cannot be done is not offered

    def test_the_bar_says_how_that_goes(self):
        pick = Pick("click", "replace", (0.5, 0.5), tool="remove")
        self.paint((262, 262, 77, 77), key="doc")
        memory = canvas_select_bar.seen(self.ws)

        def says(at=1000.0):
            line = canvas_select_bar._exact_here(self.ws, self.pc, memory, at)
            return line and line["text"]

        vars(self.picks).update(running=pick, waiting=(), since=1000.0, busy=True, worked=True)
        self.assertIsNone(says(1001.0))  # "Finding it" stands on the bar itself
        self.assertIn("12 s", says(1012.0))
        vars(self.picks).update(running=None, busy=False)
        self.picks.told = canvas_select_bar.seen(self.ws).told = slim.ended("nothing", tool="remove")
        memory.key = "doc"
        self.assertEqual(says(), canvas_select_bar.NOT_THERE)  # not "or type what it is": there is no box to type into
        self.picks.told = memory.told = slim.done(tool="remove", large=True)
        self.assertIsNone(says())  # nor that a slider can be moved

    def test_a_warning_and_a_reason_come_first(self):
        """With the part for people still on its way the bar asked about the dot, and nobody was told to wait."""
        self.pc["brush"] = 69.0
        self.paint((262, 262, 77, 77))
        better = patch.object(next_step.canvas_start, "better_soon", return_value=("Comes out better in 6 min", "wait"))
        everything = patch("roodini_photocraft.canvas_bar.all_selected", return_value=True)
        note = patch.object(self.bar, "_note", ("Check method", "red", ""))
        ring = strokes.Ring("doc 2", ())
        with patch.object(next_step.canvas_start, "select_lacks", return_value=""), patch.object(self.ws.strokes, "look"):
            for shape, step in ((None, next_step.A_DOT), (ring, next_step.A_RING)):
                self.ws.strokes.ring = shape
                self.assertIs(self.step(), step)
                for words, there in (("Comes out better in 6 min", better), ("Select less", everything), ("Check method", note)):
                    with self.subTest(words, step=step.text), there:
                        self.sync()
                        self.assertIn(words, drawn(self.strip))
                        self.assertNotIn(step.text, drawn(self.strip))

    def test_who_gets_the_picture_comes_first(self):
        self.pc["brush"] = 69.0
        self.paint((262, 262, 77, 77))
        with (patch.object(next_step.canvas_start, "select_lacks", return_value=""),
              patch("roodini_photocraft.canvas_bar.canvas_cloud.paid_line", return_value="May go to a paid service.")):
            self.sync()
        self.assertIsNone(self.strip.state.step)
        self.assertIsNotNone(self.step())


class OrClickOnIt(RemoveRig):
    def setUp(self):
        super().setUp()
        usable = patch.object(canvas_live, "usable", return_value=True)
        usable.start()
        self.addCleanup(usable.stop)
        self.ws.live = contract.live(begin=Mock(), on=True)
        self.soon = []
        patched = patch.object(self.bar, "call_soon", lambda fn, *args: self.soon.append((fn, args)))
        patched.start()
        self.addCleanup(patched.stop)

    def test_one_click_and_remove_goes_on(self):
        self.pc["tool"], self.lent.use = "SelectionBrush", "add"  # it has been in the hand by itself
        self.press("click_it")
        self.assertEqual(self.ws.mode, "select")
        memory = canvas_select_bar.seen(self.ws)
        canvas_select_bar.look(self.ws, self.pc, 1000.0)
        self.assertIsNotNone(memory.pointing)  # that brush goes back only now, and is none they have taken instead
        self.pc["tool"], self.lent.use = "EditToolbar", "pick"
        canvas_select_bar.look(self.ws, self.pc, 1000.1)
        self.assertEqual(canvas_select_bar.say(self.ws, self.pc, 1000.1).text, point_at.GO)
        self.picks.told = slim.done(key="doc 2")
        self.paint((10, 20, 300, 200), ("Load Selection",))
        canvas_select_bar.look(self.ws, self.pc, 1000.2)
        fn, args = self.soon.pop()
        fn(*args)
        self.assertEqual(self.ws.mode, "remove")
        self.assertEqual(self.commands[-1], "add")  # PhotoCraft shows in pink what is marked, and it can be painted on

    def test_the_brush_they_take_there_ends_it(self):
        self.press("click_it")
        memory = canvas_select_bar.seen(self.ws)
        self.pc["tool"], self.lent.use = "EditToolbar", "pick"
        canvas_select_bar.look(self.ws, self.pc, 1000.0)
        self.pc["tool"], self.lent.use, self.ws.live.on = "SelectionBrush", "add", False
        canvas_select_bar.look(self.ws, self.pc, 1000.1)
        self.assertIsNone(memory.pointing)

    def test_edit_keeps_its_own_words(self):
        self.ws._pointing_for = "remove"
        self.ws.navigate("fill")
        point_at.begin(self.ws)
        self.assertEqual(point_at.words(self.ws), point_at.WORDS)


# A ring ----------------------------------------------------------------------------------------------------------------


def circle(share=1.0, radius=300, center=(500, 400), many=60):
    return [(center[0] + radius * math.cos(2 * math.pi * share * i / many), center[1] + radius * math.sin(2 * math.pi * share * i / many))
            for i in range(many + 1)]


class Canvas:
    """PhotoCraft with its Selection Brush, as far as strokes go: one that ends near its beginning fills itself."""

    def __init__(self):
        self.states, self.revision, self.asked = [("Open", Image.new("L", (1000, 800)))], 1, []
        self.snapshots = {}

    @property
    def mask(self):
        return self.states[-1][1]

    def stroke(self, points, size):
        mask, points = self.mask.copy(), [tuple(point) for point in points]
        pen, half = ImageDraw.Draw(mask), size / 2
        pen.line(points, 255, round(size))
        for x, y in points:
            pen.ellipse((x - half, y - half, x + half, y + half), 255)
        filled = len(points) > 4 and math.dist(points[0], points[-1]) < 2 * size
        if filled:
            pen.polygon(points, 255)
        self.do("Selection Brush", mask)
        return {"filled": filled}

    def do(self, name, mask):
        self.states.append((name, mask))
        self.revision += 1

    def document(self):
        bounds = self.mask.getbbox()
        return {"name": "Plate.jpg", "width": 1000, "height": 800, "revision": self.revision, "activeLayer": 1,
                "history": [name for name, _ in self.states], "hasSelection": bounds is not None,
                "selectionBounds": [bounds[0], bounds[1], bounds[2] - bounds[0], bounds[3] - bounds[1]] if bounds else None}

    def share(self):
        return self.mask.histogram()[255] / 800_000

    def call(self, method, **_params):
        self.asked.append(method)
        return {"session": {"active": 0, "documents": [{"index": 0}]}, "document": self.document()}

    def run(self, command, **params):
        self.asked.append(command)
        if command == "select.brush":
            return self.stroke(params["points"], params["size"])
        if command == "history.undo":
            self.states.pop()
            self.revision += 1
            return True
        raise AssertionError(command)


class ARing(unittest.TestCase):
    def setUp(self):
        self.photocraft, self.pressed, self.ways = Canvas(), False, ()
        self.lent = SimpleNamespace(use="add")
        lock = Mock()
        self.bridge = SimpleNamespace(collapse=Mock(side_effect=self.collapse), put_back=Mock(), gone_to=lambda _image: None,
                                      history=lambda _image: self.photocraft.document()["history"],
                                      run_in=lambda _image, command, **params: self.photocraft.run(command, **params))
        self.service = SimpleNamespace(client=self.photocraft, bridge=self.bridge, _operation_lock=lock, lent=self.lent, app=Mock())
        tether = SimpleNamespace(hand=lambda: SimpleNamespace(ways=self.ways), down=lambda *_codes: self.pressed, client_rect=lambda: (0, 0, 1000, 800))
        watcher = SimpleNamespace(looks_since=lambda _at: [1], snapshot=self.seen, look_soon=Mock())
        self.ws = SimpleNamespace(bar=SimpleNamespace(service=self.service, tether=tether, watcher=watcher, tied=True,
                                                      call_soon=lambda fn, *args: fn(*args)), sync=Mock(), notice=Mock())
        self.strokes = strokes.Strokes(self.ws)
        for name, value in (("photocraft_on_screen", lambda _bar: (0, 0, 1000, 800)),):
            patched = patch.object(strokes, name, value)
            patched.start()
            self.addCleanup(patched.stop)
        patched = patch.object(strokes.threading, "Thread", picking.Now)
        patched.start()
        self.addCleanup(patched.stop)
        self.look()

    def collapse(self, _image, since, name):
        mask = self.photocraft.mask
        del self.photocraft.states[since:]
        self.photocraft.do(name, mask)

    def seen(self):
        doc = self.photocraft.document()
        return {"connected": True, "document": {"index": 0, "name": doc["name"], "width": 1000, "height": 800, "path": ""},
                "documentKey": key_for(0, doc), "selection": doc["selectionBounds"], "history": tuple(doc["history"]),
                "selectedBy": selected_by(doc["history"]) if doc["hasSelection"] else (), "revision": doc["revision"],
                "tool": "SelectionBrush", "brush": 40.0,
                "view": {"zoom": 1.0, "center": [500, 400], "canvas": [0, 0, 1000, 800], "window": [1000, 800], "ppp": 1.0}}

    def look(self, measured=True):
        pc = self.seen()
        if measured and pc["selection"]:
            note_area(self.bridge, pc, self.photocraft.share())
        self.strokes.look(pc)
        return self.strokes.ring

    def paint(self, points, size=40, measured=True):
        self.photocraft.stroke(points, size)
        self.ways = (*self.ways, Way(1.0, 2.0, tuple((round(x), round(y)) for x, y in points)))
        return self.look(measured)

    def test_it_is_noticed_and_only_the_ring_is_left(self):
        """She went once round the rim of her plate, and the salmon was marked too."""
        self.assertIsNotNone(self.paint(circle()))
        self.assertGreater(self.photocraft.share(), 0.3)
        self.strokes.keep_ring()
        self.assertEqual(self.photocraft.document()["history"], ["Open", "Selection Brush"])  # one Undo, as for the stroke
        ring = Image.new("L", (1000, 800))
        ImageDraw.Draw(ring).ellipse((180, 80, 820, 720), 255)
        ImageDraw.Draw(ring).ellipse((222, 122, 778, 678), 0)
        self.assertAlmostEqual(self.photocraft.share(), ring.histogram()[255] / 800_000, delta=0.02)
        self.assertEqual(self.photocraft.mask.getpixel((500, 400)), 0)
        self.assertIsNone(self.look())
        self.ws.notice.assert_not_called()

    def test_what_was_painted_before_and_after_it_stays(self):
        self.paint([(50, 50), (150, 60)])
        self.assertIsNone(self.paint(circle(), measured=False))  # a moment later the share is known
        self.assertIsNotNone(self.paint([(900, 700), (950, 720)]))
        self.strokes.keep_ring()
        self.assertEqual([self.photocraft.mask.getpixel(at) for at in ((100, 55), (920, 708), (800, 400), (500, 400))], [255, 255, 255, 0])

    def test_a_stroke_that_closes_nothing_is_none(self):
        self.assertIsNone(self.paint(circle(0.5)))
        scribble = [(100 + 300 * (i % 2), 100 + 12 * i) for i in range(20)]
        self.assertIsNone(self.paint(scribble))

    def test_nothing_is_said_of_what_nobody_can_know(self):
        with patch.object(self.lent, "use", "subtract"):
            self.assertIsNone(self.paint(circle()))
        self.photocraft.do("Lasso", Image.new("L", (1000, 800), 255))
        self.assertIsNone(self.look())  # another tool has marked that
        self.photocraft.do("Deselect", Image.new("L", (1000, 800)))
        self.look()
        self.photocraft.stroke(circle(), 40)
        self.assertIsNone(self.look())  # a stroke nobody has seen, with a pen, say
        self.ways = ()

    def test_it_goes_with_the_next_change(self):
        self.assertIsNotNone(self.paint(circle()))
        self.photocraft.run("history.undo")
        self.assertIsNone(self.look())

    def test_it_is_not_repainted_over_something_else(self):
        self.paint(circle())
        self.photocraft.do("Lasso", Image.new("L", (1000, 800), 255))  # in the moment before the press
        ring = self.strokes.ring
        with patch.object(self.ws.bar.watcher, "snapshot", self.seen):
            self.strokes.ring = ring
            self.strokes.keep_ring()
        self.ws.notice.assert_called_once()
        self.assertNotIn("history.undo", self.photocraft.asked)

    def test_an_older_photocraft_keeps_what_was_marked(self):
        self.paint(circle())
        run, kept = self.photocraft.run, self.photocraft.states[-1]

        def older(command, **params):
            if command == "select.brush":
                raise strokes.ControlError("unknown command `select.brush`")
            if command == "history.redo":
                self.photocraft.states.append(kept)
                return True
            return run(command, **params)

        self.photocraft.run = older
        self.strokes.keep_ring()
        self.assertEqual(self.photocraft.document()["history"], ["Open", "Selection Brush"])
        self.ws.notice.assert_called_once_with(strokes.NOT_DONE)

    def test_pieces_that_close_are_cut_again(self):
        """A stroke that goes round three times: each third of it is a ring of its own."""
        self.paint(circle(3.0, many=180))
        self.strokes.keep_ring()
        self.assertEqual(self.photocraft.mask.getpixel((500, 400)), 0)
        self.assertEqual(self.photocraft.document()["history"], ["Open", "Selection Brush"])


class TheRingOnTheBar(RemoveRig):
    def test_it_is_said_beside_the_share(self):
        self.paint((262, 262, 777, 777))
        self.ws.strokes.ring = strokes.Ring("doc 2", ())
        with patch.object(self.ws.strokes, "look"):
            self.sync()
            words = drawn(self.strip)
            self.assertIn(next_step.INSIDE, words)  # all of it
            self.assertFalse(next_step.INSIDE.endswith("?"))  # nobody has to answer: the inside is what most of them want
            with patch.object(self.ws.strokes, "keep_ring") as keep:
                self.press("only_ring")
        keep.assert_called_once_with()
        self.bar.prefs["canvasCompact"] = True
        with patch.object(self.ws.strokes, "look"):
            self.sync()
            words = drawn(self.strip)
        for text in (next_step.INSIDE, next_step.RING):
            self.assertIn(text, words)  # none of them is cut on the small bar
        self.assertTrue(any(word.startswith("Selected") for word in words), words)
        self.ws.strokes.ring = strokes.Ring("doc 1", ())
        self.assertIsNone(self.step())


class TheWayOfTheHand(unittest.TestCase):
    """win_shortcut.Hand notes where the pointer goes while the button is down over PhotoCraft."""

    def setUp(self):
        self.desk = SimpleNamespace(down=set(), at=(5, 6), whose="photocraft", swapped=lambda: False, front=lambda: True,
                                    others=lambda: False, under=lambda _x, _y: self.desk.whose)
        self.desk.pointer = lambda: (*self.desk.at, 1)
        self.desk.state = lambda code: (code in self.desk.down, False)
        self.hand = win_shortcut.Hand(self.desk)
        self.hand.look()

    def go(self, *points, button=0x01):
        self.desk.down = {button}
        for self.desk.at in points:
            self.hand.look()
        self.desk.down = set()
        self.hand.look()
        return [way.points for way in self.hand.ways]

    def test_each_press(self):
        self.assertEqual(self.go((10, 10), (11, 10), (30, 10), (60, 40)), [((10, 10), (30, 10), (60, 40))])
        self.assertEqual(self.go((70, 70)), [((10, 10), (30, 10), (60, 40)), ((70, 70),)])
        self.assertLessEqual(self.hand.ways[0].began, self.hand.ways[0].ended)

    def test_not_on_roodini_nor_with_the_other_button(self):
        self.desk.whose = "roodini"
        self.assertEqual(self.go((10, 10), (50, 50)), [])
        self.desk.whose = "photocraft"
        self.assertEqual(self.go((10, 10), (50, 50), button=0x02), [])
        self.desk.swapped = lambda: True
        self.assertEqual(len(self.go((10, 10), (50, 50), button=0x02)), 1)

    def test_not_too_many(self):
        for _ in range(win_shortcut.WAYS + 3):
            self.go((10, 10))
        self.assertEqual(len(self.hand.ways), win_shortcut.WAYS)


# What is selected -------------------------------------------------------------------------------------------------------


def patch_of(*box, size=(400, 300)):
    mask = Image.new("L", size)
    mask.paste(255, box)
    return mask


class Marked(unittest.TestCase):
    """marked: the masks of the picks, for the state of the picture each belongs to."""

    def setUp(self):
        self.bridge, self.doc = SimpleNamespace(), {"name": "a.jpg", "width": 400, "height": 300, "revision": 1, "activeLayer": 1,
                                                    "history": ["Open"], "hasSelection": False, "selectionBounds": None}

    def pick(self, mask, step="Load Selection"):
        before, box = self.doc, mask.getbbox()
        self.doc = {**before, "revision": before["revision"] + 1, "history": [*before["history"], step], "hasSelection": True,
                    "selectionBounds": [box[0], box[1], box[2] - box[0], box[3] - box[1]]}
        marked.note(self.bridge, 0, before, self.doc, mask)
        return self.doc

    def seen(self, doc=None):
        doc = doc or self.doc
        return {"document": {"index": 0, "name": doc["name"], "width": 400, "height": 300}, "documentKey": key_for(0, doc),
                "selection": doc["selectionBounds"], "selectedBy": selected_by(doc["history"])}

    def box(self, doc=None):
        found = marked.now(self.bridge, self.seen(doc))
        return found and found.box

    def test_known_after_an_undo_and_a_click_on_a_layer(self):
        first = self.pick(patch_of(10, 10, 60, 60))
        self.pick(patch_of(200, 100, 300, 200))
        self.assertEqual(self.box(), (200, 100, 300, 200))
        self.assertEqual(self.box({**self.doc, "activeLayer": 2, "revision": 9}), (200, 100, 300, 200))
        self.assertEqual(self.box({**first, "revision": 10}), (10, 10, 60, 60))  # Undo: the revision goes on

    def test_not_known_once_something_else_has_changed_it(self):
        self.pick(patch_of(10, 10, 60, 60))
        self.assertIsNone(self.box({**self.doc, "revision": 3, "history": [*self.doc["history"], "Selection Brush"]}))
        self.assertIsNone(self.box({**self.doc, "revision": 3, "selectionBounds": [0, 0, 5, 5]}))
        self.assertIsNone(marked.now(SimpleNamespace(), self.seen()))
        self.assertIsNone(marked.now(self.bridge, {**self.seen(), "selection": None}))

    def test_what_a_pick_has_let_go(self):
        self.pick(patch_of(10, 10, 60, 60))
        self.assertIsNone(marked.let_go(self.bridge, self.seen()))  # nothing was selected before
        self.pick(patch_of(200, 100, 300, 200))
        self.assertEqual(marked.let_go(self.bridge, self.seen()).box, (10, 10, 60, 60))
        self.pick(patch_of(210, 110, 230, 130))  # a part of that one: they went closer
        self.assertIsNone(marked.let_go(self.bridge, self.seen()))

    def test_only_so_many_are_kept(self):
        for n in range(marked.KEPT + 5):
            self.pick(patch_of(n, 0, n + 20, 20))
        self.assertEqual(len(self.bridge.marked), marked.KEPT)
        with patch.object(marked, "PAYLOAD", 900):
            self.pick(patch_of(0, 100, 20, 120))
        self.assertEqual(len(self.bridge.marked), 2)

    def test_each_pick_notes_its_mask(self):
        from roodini_photocraft.selection import Selection

        selection = SimpleNamespace(bridge=self.bridge, _shows=lambda *_: False, matte_key="", matte=None)
        after = {**self.doc, "revision": 2, "history": ["Open", "Load Selection"], "hasSelection": True, "selectionBounds": [10, 10, 50, 50]}
        self.bridge.client = SimpleNamespace(run=lambda *_a, **_k: after)
        Selection.remember_import(selection, 0, self.doc, patch_of(10, 10, 60, 60))
        self.assertEqual(self.box(after), (10, 10, 60, 60))


class Both(slim.SlimRig):
    """"Now it has the bicycle and forgot the bin. I expected both, like photos in WhatsApp." """

    def setUp(self):
        super().setUp()
        self.first, self.now = Cut(patch_of(10, 10, 60, 60)), Cut(patch_of(200, 100, 300, 200))
        doc = self.quiet["document"]
        same = _same_selection(doc.get("index"), doc, slim.SOME, ())
        self.service.bridge.marked = (marked.Known("doc", same, self.now, self.first),)

    def test_it_is_said_and_offered(self):
        self.arrange(picks=dict(told=slim.done()), pc={"selection": slim.SOME})
        text, tone, buttons = self.say()
        self.assertTrue(text.endswith(canvas_select_bar.ONE), text)
        self.assertEqual((tone, buttons), ("done", ("undo", "beside")))

    def test_the_button_adds_the_first_one(self):
        self.arrange(picks=dict(told=slim.done()), pc={"selection": slim.SOME})
        self.say()
        self.sync()
        with patch.object(canvas_select_bar.time, "monotonic", return_value=slim.NOW):
            self.button("Both").invoke()
        (pick,), _ = self.picks.add.call_args
        self.assertEqual((pick.action, pick.operation), ("parts", "add"))
        self.assertIs(pick.lit, self.first)

    def test_not_where_they_meant_it_so(self):
        cases = {"added": slim.done(operation="add"), "made exact": slim.done("exact"), "everything else": slim.done("rest"),
                 "the background": slim.done("describe", words="the background", around="the mug"), "changed since": slim.done(key="doc 1")}
        for name, told in cases.items():
            with self.subTest(name):
                self.arrange(picks=dict(told=told), pc={"selection": slim.SOME})
                self.assertNotIn("beside", self.say()[2])

    def test_one_question_at_a_time(self):
        """What hangs on the thing is not looked for while the bar asks whether both are meant."""
        from roodini_photocraft.pick_queue import PickQueue

        queue = PickQueue(self.ws)
        told = slim.done(ago=5.0)
        told.outcome.matte = object()
        queue.told, queue._last = told, told.outcome
        self.arrange(pc={"selection": slim.SOME})
        self.bar.select_view_panel.whole.set(True)
        with (patch("roodini_photocraft.pick_queue.time.monotonic", return_value=slim.NOW),
              patch("roodini_photocraft.pick_queue.threading.Thread") as thread):
            queue._look_for_parts(self.pc)
            thread.assert_not_called()
            self.service.bridge.marked = ()
            queue._look_for_parts(self.pc)
            thread.assert_called_once()


class ThePink(picking.Case):
    """What is selected lies in pink on the picture while Select is the tool, and the light under the pointer is fainter."""

    def setUp(self):
        super().setUp()
        self.service.bridge = SimpleNamespace()

    def select(self, cut):
        pc = self.watcher.now
        doc = pc["document"]
        self.service.bridge.marked = (marked.Known(pc["documentKey"], _same_selection(doc.get("index"), doc, [1, 2, 3, 4], ()), cut),)
        self.looks(2, selection=[1, 2, 3, 4], documentKey=pc["documentKey"])
        self.tick()
        self.tick()

    def alpha(self):
        return float(self.live.light.attributes("-alpha"))

    def test_it_lies_there_and_the_light_steps_back(self):
        self.begin()
        self.assertEqual(self.live.pink_cv.find_all(), ())
        self.assertAlmostEqual(self.alpha(), canvas_live.GLOW, delta=0.01)
        self.select(picking.CUP)
        self.assertEqual(len(self.live.pink_cv.find_all()), 1)
        self.assertAlmostEqual(self.alpha(), canvas_live.FAINT, delta=0.01)
        self.assertGreater(canvas_live.PINK_GLOW, 2 * canvas_live.FAINT)
        self.hand.point = picking.ON_BOWL
        self.tick()
        self.tick()
        self.assertEqual(self.lit(), [(picking.BOWL, canvas_live.COLOURS["replace"])])  # and lights up all the same
        self.assertEqual(self.tether.under[-1], (self.live.pink, self.live.light, self.live.marks))
        self.looks(2)  # nothing is selected any more
        self.tick()
        self.assertEqual(self.live.pink_cv.find_all(), ())
        self.assertAlmostEqual(self.alpha(), canvas_live.GLOW, delta=0.01)

    def test_it_follows_the_picture_and_asks_nothing(self):
        self.begin()
        self.select(picking.CUP)
        asked = self.service.things.call_count, self.service.glance.call_count
        before = self.live.pink_cv.coords(self.live.pink_cv.find_all()[0])
        key = self.watcher.now["documentKey"]
        self.looks(12, gap=0.1, selection=[1, 2, 3, 4], documentKey=key, view={"zoom": 1.5})
        self.tick()
        self.tick()
        self.assertNotEqual(self.live.pink_cv.coords(self.live.pink_cv.find_all()[0]), before)
        self.assertEqual((self.service.things.call_count, self.service.glance.call_count), asked)

    def test_it_goes_with_pick(self):
        self.begin()
        self.select(picking.CUP)
        self.live.hide()
        self.assertEqual(self.live.pink.state(), "withdrawn")
        self.live.destroy()
        self.assertIsNone(self.live.pink)

    def test_its_shape(self):
        view = {"zoom": 0.5, "center": [200, 150], "canvas": [0, 0, 400, 300], "window": [400, 300], "ppp": 1.0}
        where = view, (0, 0, 400, 300), (400, 300), (0, 0, 400, 300)
        tint, line, left, top = canvas_live.shade(Cut(patch_of(100, 100, 200, 200)), canvas_live.PINK, where)
        self.assertIsNone(line)  # PhotoCraft draws the outline itself
        self.assertEqual((left, top, tint.size), (150, 125, (50, 50)))
        self.assertEqual(tint.getpixel((25, 25)), (255, 79, 195))
        away = {**view, "center": [2000, 150]}
        self.assertIsNone(canvas_live.shade(Cut(patch_of(100, 100, 200, 200)), canvas_live.PINK, (away, *where[1:])))


# The arrow keys --------------------------------------------------------------------------------------------------------


class TheArrows(peeking.TheKeys):
    """All four, with PhotoCraft's Move tool in the hand, from the beginning of a job until its results are gone. What the
    class it comes from tests of Left and Right goes on with another tool."""

    def taken(self):
        self.look()
        return set(self.keys.taken)

    def test_up_and_down_do_not_push_the_photo(self):
        self.pc["tool"] = "Move"
        self.assertEqual(self.taken(), {"previous", "next", "up", "down"})
        self.tether.pressed.side_effect = lambda name: name in ("up", "down")
        with patch.object(self.ws.main.results, "step") as step:
            self.look()
        step.assert_not_called()  # they mean nothing here
        self.pc["tool"] = "Brush"
        self.assertEqual(self.taken(), {"previous", "next"})

    def test_nor_do_the_others_while_it_runs(self):
        state = self.service.state.snapshot.return_value
        state.update(state="running", kind="fill", variations=[], document=self.pc["document"]["name"], fraction=0.2, elapsed=1.0,
                     model="", text="", message="", title="Object removal")
        self.service.layers = []
        self.pc["tool"] = "Move"
        self.ws.sync()
        self.assertEqual(self.ws.main.name, "progress")
        self.assertEqual(self.taken(), {"previous", "next", "up", "down"})
        self.assertFalse(self.keys.on)
        self.at = 1300, 500  # over PhotoCraft's panels they are its own
        self.assertEqual(self.taken(), set())
        self.at = 500, 500
        state["document"] = "Castle.jpg"  # the job works on another picture than the one in front
        self.assertEqual(self.taken(), set())
        self.assertIsNone(self.keys._next)
        state["document"] = ""  # it has not read its picture yet
        self.assertEqual(self.taken(), {"previous", "next", "up", "down"})
        state["document"] = self.pc["document"]["name"]
        self.pc["tool"] = "RectMarquee"
        self.assertEqual(self.taken(), set())

    def test_a_new_picture_is_made_beside_their_work(self):
        """Generate names no picture then, and all four keys were dead in every photo until it was done."""
        state = self.service.state.snapshot.return_value
        state.update(state="running", variations=[], document="", fraction=0.2, elapsed=1.0, model="", text="", message="", title="Generate")
        self.service.layers = []
        self.pc["tool"] = "Move"
        for kind in ("generate", "txt2img"):
            with self.subTest(kind):
                state.update(kind=kind, document="")
                self.ws.sync()
                self.assertEqual(self.taken(), set())
                state["document"] = self.pc["document"]["name"]  # a layer in the open one
                self.assertEqual(self.taken(), {"previous", "next", "up", "down"})

    def test_each_has_a_number_of_its_own(self):
        self.assertEqual([win_shortcut.KEYS[name][1] for name in result_keys.PUSH], [0x25, 0x27, 0x26, 0x28])


for _name in dir(peeking.TheKeys):  # they run where they stand
    if _name.startswith("test_") and _name not in vars(TheArrows):
        setattr(TheArrows, _name, None)


# PhotoCraft's own strip --------------------------------------------------------------------------------------------------


class TheGrayStrip(RemoveRig):
    def setUp(self):
        super().setUp()
        self.lent.use, self.pc["tool"], self.pc["brush"], self.ws._brush_tool = "add", "SelectionBrush", 69.0, "remove"
        self.ws.room = SimpleNamespace(photo_on_screen=lambda _pc: (400, 200, 1000, 700), look=Mock(), made=None)

    def lies(self, *hole):
        self.pc["chrome"] = {**CANVAS, "holes": [list(hole)] if hole else []}
        self.sync()
        return (self.ws.told or {}).get("text")

    def test_it_is_said_once_with_a_button(self):
        self.assertIsNone(self.lies(600, 500, 860, 536))  # nothing is painted: it hangs there by itself
        self.paint((450, 250, 90, 90))
        self.assertIsNone(self.lies(600, 690, 860, 726))  # its upper edge alone
        self.assertIsNone(self.lies(350, 686, 617, 720))  # two fifths of it at the lower edge, as after a stroke low in the photo
        self.assertIsNone(self.lies(300, 500, 560, 536))  # beside a narrow one, more or less
        self.assertEqual(self.lies(600, 500, 860, 536), gray_strip.OVER)
        with patch.object(gray_strip, "hide") as hide:
            self.ws.said.line.buttons["strip"].invoke()
        hide.assert_called_once_with(self.ws)
        self.pc["selection"] = None
        self.assertIsNone(self.lies(600, 720, 860, 756))
        self.paint((450, 250, 90, 90))
        self.assertIsNone(self.lies(600, 500, 860, 536))  # once
        self.ws._strip_said = False  # another day
        self.assertEqual(self.lies(600, 500, 860, 536), gray_strip.OVER)
        self.ws.dismiss()
        self.assertTrue(self.bar.prefs[gray_strip.KNOWN])
        self.ws._strip_said = False
        self.assertIsNone(self.lies(600, 500, 860, 536))  # never again

    def test_what_somebody_else_says_stays(self):
        self.paint((450, 250, 90, 90))
        self.ws.told = canvas_say.told("Kept.", actions=("save",), tool="remove")
        self.assertEqual(self.lies(600, 500, 860, 536), "Kept.")
        self.ws.told = canvas_say.told(OWN_FIRST, tool="remove")  # what that says they have just done
        self.assertEqual(self.lies(600, 500, 860, 536), gray_strip.OVER)

    def test_not_in_the_sample_of_the_lesson(self):
        """It would have been said there for a moment, as the lesson was skipped, and never in their own photo."""
        self.paint((450, 250, 90, 90))
        with patch.object(gray_strip, "is_sample", return_value=True):
            self.assertIsNone(self.lies(600, 500, 860, 536))
        self.assertEqual(self.lies(600, 500, 860, 536), gray_strip.OVER)

    def test_only_after_a_stroke(self):
        self.paint((450, 250, 90, 90), ("Load Selection",))
        self.assertIsNone(self.lies(600, 500, 860, 536))

    def hide(self, enabled, error=None):
        self.service.client.call = Mock(side_effect=lambda method, **_p: {"taskBar": {"enabled": enabled}} if method == "ui.inspect" else error and _raise(error))
        with patch.object(gray_strip.threading, "Thread", picking.Now), patch.object(self.ws, "notice") as notice, patch.object(
                self.bar, "call_soon", lambda fn, *args: fn(*args)):
            gray_strip.hide(self.ws)
        return [call.args[0] for call in self.service.client.call.call_args_list], notice.call_args.args[0]

    def test_the_button_hides_it(self):
        self.assertEqual(self.hide(True), (["ui.inspect", "ui.menu.invoke"], gray_strip.HIDDEN))
        self.assertTrue(self.bar.prefs[gray_strip.KNOWN])
        self.assertEqual(self.hide(False), (["ui.inspect"], gray_strip.HIDDEN))  # that entry would bring it back
        self.assertEqual(self.hide(True, gray_strip.ControlError("a dialog is open"))[1], gray_strip.NOT_HIDDEN)

    def test_hidden_by_hand_counts_too(self):
        self.paint((450, 250, 90, 90))
        self.lies(600, 500, 860, 536)
        self.pc["chrome"] = {**CANVAS, "strip": False}
        self.sync()
        self.assertIsNone(self.ws.told)
        self.assertTrue(self.bar.prefs[gray_strip.KNOWN])


def _raise(error):
    raise error


if __name__ == "__main__":
    unittest.main()
