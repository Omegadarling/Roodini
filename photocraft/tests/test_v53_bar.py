# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.53, the slim bar of the new Select (canvas_select_bar.py): what its line says and offers, how it is laid out, and
the runs that wait behind the picks.

The bars are test_canvas_bar's withdrawn windows over its stand-in editor; Pick, the picks and PhotoCraft's lent tool
are the contract's stand-ins. No engine, no PhotoCraft."""

import itertools
import re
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

import test_r1_grow as fields  # noqa: E402
import test_r4_engine as engine  # noqa: E402
import test_r4_start as start  # noqa: E402
import test_v53_contract as contract  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_actions,
    canvas_bar,
    canvas_layout,
    canvas_live,
    canvas_say,
    canvas_select_bar,
    canvas_start,
    canvas_strip,
    canvas_widgets,
    exact,
    quick_mask,
    scale,
    tips,
    ui,
)
from roodini_photocraft.howto import hint  # noqa: E402
from roodini_photocraft.pick_queue import Pick, Told  # noqa: E402
from roodini_photocraft.removal_advice import AUTO  # noqa: E402
from roodini_photocraft.selection import Outcome  # noqa: E402

from roodini.config import Settings  # noqa: E402

NOW = 1000.0  # seconds, as time.monotonic() counts them
SOME = [120, 380, 300, 180]  # a selection
IDLE = {"state": "idle", "kind": "", "serial": 0, "message": "", "text": "", "finished": 0, "notices": [],
        "variations": []}


def done(action="click", operation="replace", *, key="doc", ago=1.0, tool="select", words="", **found):
    """A pick that went in."""
    return Told("done", Pick(action, operation, words=words, tool=tool),
                Outcome(action, operation, key, words=words, **found), at=NOW - ago)


def ended(kind, action="click", *, text="", ago=1.0, tool="select", words=""):
    """A pick that did not."""
    return Told(kind, Pick(action, words=words, tool=tool), text=text, at=NOW - ago)


class SlimRig(contract.Rig):
    """The whole Canvas bar with Select open as the slim bar."""

    SIZE = 1920, 1080  # of PhotoCraft's window

    def setUp(self):
        super().setUp()
        usable = patch.object(canvas_live, "usable", return_value=True)
        self.usable = usable.start()
        self.addCleanup(usable.stop)
        self.live = self.ws.live = contract.live(begin=Mock())  # which opening Select calls (Workspace.navigate)
        self.lent = self.service.lent = contract.lent()
        self.service.bridge.selection_area = ("doc", "4.6%")
        self.pc.update(tool="EditToolbar", quickMask=False, pickMode=None)
        self.quiet = dict(self.pc)
        self.fixture.tether.rect.return_value = (0, 0, *self.SIZE)
        self.ws.navigate("select")
        self.sync()

    def tearDown(self):
        del self.live, self.lent
        super().tearDown()

    @property
    def card(self):
        return self.ws.main

    @property
    def entry(self):
        return self.card.numeric_fields[0]

    def arrange(self, pc=None, picks=None, live=None, lent=None, job=None, layers=()):
        """A state of everything, as if nothing had been before it."""
        canvas_select_bar.seen(self.ws).__init__()
        self.ws.told, self.ws._behind = None, None
        self.pc.clear()
        self.pc.update(self.quiet, **(pc or {}))
        vars(self.picks).update(running=None, waiting=(), told=None, parts=None, since=0.0, busy=False, next="")
        vars(self.picks).update(picks or {})
        self.picks.busy = self.picks.running is not None or bool(self.picks.waiting)
        vars(self.live).update({"on": True, "why": "", "mode": "replace", "looking": False, "dark": False,
                                "unlit": False, "picking": False, **(live or {})})
        self.lent.use = "pick" if self.live.on else ""
        vars(self.lent).update(lent or {})
        self.service.busy.return_value = bool(job) and job.get("state") == "running"
        self.service.state.snapshot.return_value = {**IDLE, **(job or {})}
        self.service.layers = list(layers)

    def say(self, now=NOW):
        canvas_select_bar.look(self.ws, self.pc, now)
        return tuple(canvas_select_bar.say(self.ws, self.pc, now))

    def packed(self, kind):
        """The widgets of this kind that show on the card."""
        def shows(widget):
            return widget is self.card.body or (bool(widget.winfo_manager()) and shows(widget.master))

        return [w for w in contract.widgets(self.card.body, kind) if shows(w)]

    def button(self, words):
        return next(b for b in self.packed(tk.Button) if b.cget("text").strip() == words)

    def buttons(self):
        return [b.cget("text").strip() for b in self.packed(tk.Button)]

    def line(self):
        """The label that carries the line."""
        return next(w for w in self.packed(tk.Label) if w.winfo_manager() == "pack" and w.pack_info()["expand"])

    def enter(self):
        """Enter in the field, as its binding hears it: keys reach only a window that is on the screen."""
        name = re.search(r"\[(\S+)", self.entry.bind("<Return>")).group(1)
        self.assertEqual(self.entry.tk.call(name, *["2"] * 19), "break")


# The line -------------------------------------------------------------------------------------------------------------

LONG = "the second window from the left"
CUP = "the red cup"
JOB = {"state": "running", "kind": "select", "serial": contract.Rig.PICK}
OTHER = {"state": "running", "kind": "fill", "serial": 8, "title": "Edit", "tool": "fill", "fraction": 0.1,
         "elapsed": 1, "model": "", "committing": False, "ready": False}
UNDO, PARTS, UNMASK = ("undo",), ("undo", "parts"), ("unmask",)
SOMETHING_ELSE = {"documentKey": "doc 2", "selection": None}


def running(action="click", since=NOW, waits=0, **pick):
    return {"running": Pick(action, **pick), "since": since, "waiting": (Pick("click"),) * waits}


# name: (the state, (the sentence, its tone, the buttons)), in the order of the plan's table. A state's ``pc``,
# ``picks``, ``live``, ``lent``, ``job`` and ``layers`` go to ``SlimRig.arrange``; ``at``: when it is looked at.
LINES = {
    "1 no picture": (dict(pc={"document": None, "documentKey": "", "selection": None}), (tips.NO_PICTURE, "", ())),
    "1 PhotoCraft does not answer": (dict(pc={"waiting": True}), (tips.NOT_ANSWERING, "", ())),
    "1 PhotoCraft is gone": (dict(pc={"connected": False}), (tips.NOT_CONNECTED, "", ())),
    "1 a job that is no pick": (dict(job=OTHER), (tips.WAIT_JOB, "", ())),
    "1 results wait": (dict(layers=[1]), (tips.KEEP_FIRST, "", ())),
    "3 Quick Mask": (dict(pc={"quickMask": True, "selection": None}),
                     ("Quick Mask is on. Press Q in PhotoCraft to go back.", "warn", UNMASK)),
    "3 Quick Mask comes before a refusal": (
        dict(pc={"quickMask": True}, picks=dict(told=ended("full", ago=0))),
        ("Quick Mask is on. Press Q in PhotoCraft to go back.", "warn", UNMASK)),
    "4 too many": (dict(picks=dict(running("click", waits=3), told=ended("full", ago=2.9))),
                   ("Three picks are waiting. Click again when one is done.", "warn", ())),
    "4 nothing to take away": (
        dict(pc={"selection": None}, picks=dict(told=ended(
            "refused", text="Nothing is selected yet, so there is nothing to take away."))),
        ("Nothing is selected yet, so there is nothing to take away.", "warn", ())),
    "4 only for three seconds": (dict(picks=dict(told=ended("refused", text="Never.", ago=3.0))),
                                 ("Shift adds, Alt takes away, both together keep the overlap.", "", ())),
    "5 a click": (dict(picks=running(), job=JOB), ("Finding it…", "", ())),
    "5 words": (dict(picks=running("describe", words=CUP), job=JOB), ("Looking for “the red cup”…", "", ())),
    "5 Make exact": (dict(picks=running("exact"), job=JOB), ("Looking for the object in your selection…", "", ())),
    "5 Add it": (dict(picks=running("parts"), job=JOB), ("Adding it…", "", ())),
    "5 one waits": (dict(picks=running(waits=1), job=JOB), ("Finding it… 1 more waits.", "", ())),
    "5 two wait": (dict(picks=running(waits=2), job=JOB), ("Finding it… 2 more wait.", "", ())),
    "5 not started yet": (dict(picks={"waiting": (Pick("click"), Pick("click"))}),
                          ("Finding it… 1 more waits.", "", ())),
    "5 after two seconds the job's own words": (
        dict(picks=running(since=NOW - 2, waits=1),
             job=dict(JOB, text="Starting the AI engine (the first time takes about a minute)…")),
        ("Starting the AI engine (the first time takes about a minute)… 1 more waits.", "", ())),
    "5 not before": (dict(picks=running(since=NOW - 1.9), job=dict(JOB, text="Starting the AI engine…")),
                     ("Finding it…", "", ())),
    "5 not when they say less": (
        dict(picks=running("describe", since=NOW - 7, words=CUP), job=dict(JOB, text="Finding the object…")),
        ("Looking for “the red cup”…", "", ())),
    "5 nor that one of its questions is over": (dict(picks=running(since=NOW - 3), job=dict(JOB, text="Done")),
                                                ("Finding it…", "", ())),
    "5 but that others are first": (
        dict(picks=running(since=NOW - 3, waits=1), job=dict(JOB, text="2 jobs ahead of yours…")),
        ("2 jobs ahead of yours… 1 more waits.", "", ())),
    "5 not another job's": (dict(picks=running(since=NOW - 7), job=dict(JOB, state="done", text="Something else.")),
                            ("Finding it…", "", ())),
    "5 a long one counts": (dict(picks=running(since=NOW - 9), job=JOB), ("Finding it… 9 s", "", ("cancel",))),
    "6 a tool of PhotoCraft": (dict(live={"on": False, "why": "Lasso tool"}),
                               ("PhotoCraft's Lasso tool is on. Press Pick to pick objects again.", "", ())),
    "7 painting": (dict(pc={"tool": "SelectionBrush"}, live={"on": False, "why": ""}, lent={"use": "add"}),
                   ("Paint on the picture to add, hold Alt to take away. [ and ] change the brush's size.", "", ())),
    "7 painting comes before the name of the brush": (
        dict(pc={"tool": "SelectionBrush"}, live={"on": False, "why": "Selection Brush tool"}, lent={"use": "add"}),
        ("Paint on the picture to add, hold Alt to take away. [ and ] change the brush's size.", "", ())),
    "7 no more once another tool was chosen": (
        dict(pc={"tool": "Lasso"}, live={"on": False, "why": "Lasso tool"}, lent={"use": "add"}),
        ("PhotoCraft's Lasso tool is on. Press Pick to pick objects again.", "", ())),
    "8 Pick is off": (dict(live={"on": False, "why": ""}),
                      ("The picture is PhotoCraft's again. Press Pick to go on.", "", ())),
    "8 a transform is under way": (
        dict(live={"on": False, "why": "", "picking": True}, lent={"transforming": "Move"}),
        ("Finish or cancel the transform or the crop in PhotoCraft. Then Pick goes on.", "", ())),
    "8 a menu of PhotoCraft's was used, and nothing tells whether it is closed": (
        dict(live={"on": False, "why": "", "picking": True}, lent={"transforming": ""}),
        ("Pick is paused: a menu or panel may still be open. Click the picture to go on.", "", ())),
    "8 it was never on": (dict(live={"on": False, "why": "never"}),
                          ("Press Pick, then click an object in the picture.", "", ())),
    "9 a new selection": (dict(picks=dict(told=done())), ("Selected: 4.6% of the picture.", "done", UNDO)),
    "9 added": (dict(picks=dict(told=done(operation="add"))),
                ("Added. Selected: 4.6% of the picture.", "done", UNDO)),
    "9 taken away": (dict(picks=dict(told=done(operation="subtract"))),
                     ("Taken away. Selected: 4.6% of the picture.", "done", UNDO)),
    "9 the overlap": (dict(picks=dict(told=done(operation="intersect"))),
                      ("Kept the overlap. Selected: 4.6% of the picture.", "done", UNDO)),
    "9 nothing left": (dict(pc={"selection": None}, picks=dict(told=done(operation="subtract", empty=True))),
                       ("Nothing is left selected.", "done", UNDO)),
    "9 a large one": (dict(picks=dict(told=done(large=True))),
                      ("Selected: 4.6% of the picture. For a part, move the slider right.", "done",
                       UNDO)),
    "9 with more attached": (dict(picks=dict(told=done(large=True), parts=SimpleNamespace(extra=1, whole=2))),
                             ("Selected: 4.6% of the picture. It has more attached to it.", "done", PARTS)),
    "9 made exact": (dict(picks=dict(told=done("exact"))), ("Selected: 4.6% of the picture.", "done", UNDO)),
    "9 made exact, and more": (dict(picks=dict(told=done("exact", reaches=True))),
                               ("Selected the whole object. It reaches outside your selection.", "done", UNDO)),
    "9 a click that missed": (dict(picks=dict(told=ended("nothing"))),
                              ("Nothing found there. Drag a box around it, or type what it is.", "warn", ())),
    "9 a box that missed": (
        dict(picks=dict(told=ended("nothing", "box"))),
        ("Not found. Type what it is, or lasso it and press Make exact.", "warn", ("rect",))),
    "9 words that missed": (dict(picks=dict(told=ended("nothing", "describe", words=CUP))),
                            ("“the red cup” was not found. Try other words, or click it.", "warn", ())),
    "9 Make exact that missed": (dict(picks=dict(told=ended("nothing", "exact"))), (exact.NOTHING_INSIDE, "warn", ())),
    "9 a failure": (dict(picks=dict(told=ended("failed", text="PhotoCraft could not read the selection."))),
                    ("PhotoCraft could not read the selection.", "warn", ())),
    "9 taken back": (dict(picks=dict(told=ended("undone"))), ("The last pick is taken back.", "", ())),
    "9 stopped": (dict(picks=dict(told=ended("stopped"))), ("Stopped.", "", ())),
    "9 before what is still to come": (dict(picks=dict(told=ended("nothing")), live={"dark": True, "looking": True}),
                                       ("Nothing found there. Drag a box around it, or type what it is.", "warn", ())),
    "10 no engine runs": (dict(live={"dark": True, "looking": True}),
                          ("Nothing lights up until the AI engine runs. The first click starts it.", "", ())),
    "11 the first look": (dict(live={"looking": True}), ("Looking at the picture. You can click already.", "", ())),
    "11 where nothing lights up": (dict(live={"unlit": True}), (
        "Nothing lights up here, but a click looks closer. That takes a few seconds.", "", ())),
    "12 something is selected": (dict(), ("Shift adds, Alt takes away, both together keep the overlap.", "", ())),
    "13 nothing is selected": (
        dict(pc={"selection": None}),
        ("Click an object, or drag a box around it. Esc gives the picture back to PhotoCraft.", "", ())),
}
# Refusals and failures that the queue of picks and the service word themselves.
THEIRS = (
    "Nothing is selected yet, so there is nothing to take away.",
    "Nothing is selected yet, so there is no overlap to keep.",
    "The picture was still moving. Click again.",
    "That was outside the picture. Click on the picture itself.",
    "Another picture is in front now, so nothing was selected.",
    "The picture changed while Roodini was looking, so nothing was selected. Pick again.",
)


class TheLine(SlimRig):
    def test_the_line_says(self):
        for name, (state, expected) in LINES.items():
            with self.subTest(name):
                self.arrange(**state)
                self.assertEqual(self.say(), expected)
                self.assertEqual(self.say(), expected)  # as long as nothing happens

    def test_the_words_of_the_plan_are_all_there(self):
        said = {sentence for _state, (sentence, _tone, _buttons) in LINES.values()}
        for sentence in (canvas_select_bar.READY, canvas_select_bar.KEYS, canvas_select_bar.LOOKING, canvas_select_bar.UNLIT,
                         canvas_select_bar.DARK, canvas_select_bar.OFF, canvas_select_bar.NEVER,
                         canvas_select_bar.PAINTING, canvas_select_bar.FULL, canvas_select_bar.EMPTY,
                         canvas_select_bar.REACHES, canvas_select_bar.UNDONE, canvas_select_bar.STOPPED,
                         canvas_select_bar.PAUSED):
            self.assertIn(sentence, said)

    def test_it_names_the_tool_they_have_now(self):
        """L ends Pick, then they press W: PhotoCraft has Object Selection, and the line still named the Lasso."""
        self.arrange(pc={"tool": "Lasso"}, live={"on": False, "why": "Lasso tool"})
        self.assertEqual(self.say()[0], canvas_select_bar.TOOL.format(tool="Lasso tool"))
        for tool, words in (("ObjectSelection", "Object Selection tool"), ("Brush", "Brush tool"),
                            ("EditToolbar", "Lasso tool"), (None, "Lasso tool")):  # Pick's own; nothing reported
            self.pc["tool"] = tool
            self.assertEqual(self.say()[0], canvas_select_bar.TOOL.format(tool=words))
        self.arrange(pc={"tool": "Brush"}, live={"on": False, "why": ""})
        self.assertEqual(self.say()[0], canvas_select_bar.OFF)

    def test_no_share_where_it_is_not_known(self):
        """Something small selected by hand and something small far from it: the rectangle round both is half the
        picture. Of the one that Roodini has read itself the share is known."""
        for told, words in ((done(operation="add"), "Added."), (done(operation="intersect"), "Kept the overlap."),
                            (done(operation="subtract"), "Taken away."), (done(), "Selected."),
                            (done("exact"), "Selected.")):
            with self.subTest(words):
                self.arrange(picks=dict(told=told))
                self.service.bridge.selection_area = ("another", "4.6%")
                self.assertEqual(self.say()[0], words)
        self.arrange(picks=dict(told=done(operation="add"), parts=SimpleNamespace(extra=1, whole=2)))
        self.assertEqual(self.say()[0], "Added. It has more attached to it.")

    def test_it_comes_and_goes_with_the_selection(self):
        """What a pick did is said until the selection changes in PhotoCraft or the next pick starts."""
        self.arrange(picks=dict(told=done("click")))
        self.assertEqual(self.say()[0], "Selected: 4.6% of the picture.")
        self.pc.update(documentKey="another", selection=[1, 2, 3, 4])
        self.assertEqual(self.say(NOW + 60), (canvas_select_bar.KEYS, "", ()))
        self.arrange(picks=dict(told=ended("nothing", ago=0.2)))
        self.say(NOW)
        self.assertEqual(self.say(NOW + 60)[1], "warn")
        self.pc.update(documentKey="another", selection=None)
        self.assertEqual(self.say(NOW + 61)[0], canvas_select_bar.READY)

    def test_never_the_old_selections_figures_right_after_a_pick(self):
        """The watcher sees the new selection up to 0.4 s after the pick is in."""
        self.arrange(picks=dict(told=None))
        self.say(NOW)
        self.picks.told = done("describe", words=CUP, key="doc 2", ago=0.0)
        self.assertEqual(self.say(NOW + 0.1), ("Looking for “the red cup”…", "", ()))
        self.pc.update(documentKey="doc 2")
        self.service.bridge.selection_area = ("doc 2", "9.1%")
        self.assertEqual(self.say(NOW + 0.4), ("Selected: 9.1% of the picture.", "done", UNDO))
        # Undone in PhotoCraft (Ctrl+Z): the old selection is there again, and the line says nothing of the pick.
        self.pc.update(documentKey="doc")
        self.service.bridge.selection_area = ("doc", "4.6%")
        self.assertEqual(self.say(NOW + 9), (canvas_select_bar.KEYS, "", ()))

    def test_a_miss_right_after_a_pick_outlives_the_watchers_look(self):
        self.arrange()
        self.say(NOW)
        self.picks.told = done(key="doc 2", ago=0.0)
        self.say(NOW)
        self.picks.told = ended("nothing", ago=-0.2)  # the next in line, asked before the watcher looked again
        self.assertEqual(self.say(NOW + 0.2)[1], "warn")
        self.pc.update(documentKey="doc 2")
        self.assertEqual(self.say(NOW + 0.5), ("Nothing found there. Drag a box around it, or type what it is.", "warn",
                                               UNDO))

    def test_after_a_refusal_the_last_pick_is_said_again(self):
        self.arrange(picks=dict(told=done("click", operation="add", ago=5)))
        self.say(NOW)
        self.picks.told = ended("refused", text="The picture was still moving. Click again.", ago=0)
        self.assertEqual(self.say(NOW + 1), ("The picture was still moving. Click again.", "warn", UNDO))
        self.assertEqual(self.say(NOW + 3.1), ("Added. Selected: 4.6% of the picture.", "done", UNDO))

    def test_the_newer_of_a_pick_and_pick_going_off(self):
        """A search by words works with Pick off, and its answer is said then. Esc afterwards says that Pick is off."""
        off = (canvas_select_bar.OFF, "", UNDO)
        self.arrange(picks=dict(told=done(ago=5)))
        self.say(NOW)
        vars(self.live).update(on=False, why="")
        self.assertEqual(self.say(NOW + 1), off)
        self.picks.told = done("describe", "add", words=CUP, ago=-2)
        self.assertEqual(self.say(NOW + 2.5), ("Added. Selected: 4.6% of the picture.", "done", UNDO))
        vars(self.live).update(why="Lasso tool")
        self.assertEqual(self.say(NOW + 3)[0], "PhotoCraft's Lasso tool is on. Press Pick to pick objects again.")
        vars(self.live).update(on=True, why="")
        self.assertEqual(self.say(NOW + 4)[0], "Added. Selected: 4.6% of the picture.")

    def test_a_miss_or_a_stop_from_before_pick_went_on_again_is_over(self):
        for kind in ("nothing", "failed", "stopped", "undone"):
            with self.subTest(kind):
                self.arrange(picks=dict(told=ended(kind, text="It did not work.")))
                self.assertNotEqual(self.say(NOW)[0], canvas_select_bar.KEYS)
                vars(self.live).update(on=False, why="")  # another tool of Roodini was opened, for example
                self.assertEqual(self.say(NOW + 5)[0], canvas_select_bar.OFF)
                vars(self.live).update(on=True)
                self.assertEqual(self.say(NOW + 60)[0], canvas_select_bar.KEYS)

    def test_undo_only_while_the_picture_is_as_the_pick_left_it(self):
        self.arrange(picks=dict(told=done()))
        self.assertEqual(self.say()[2], UNDO)
        for key, expected in (("doc", UNDO), ("doc after a brush stroke", ()), ("doc", UNDO)):
            self.pc.update(documentKey=key)
            with self.subTest(key):
                self.assertEqual(self.say()[2], expected)
        # In every row, but not while the next pick runs or PhotoCraft is in Quick Mask.
        for changes, expected in ((dict(live={"on": False, "why": ""}), UNDO), (dict(live={"dark": True}), UNDO),
                                  (dict(picks=dict(running(), told=done())), ()),
                                  (dict(pc={"quickMask": True}), UNMASK), (dict(job=OTHER), ())):
            with self.subTest(str(changes)):
                self.arrange(**{**changes, "picks": changes.get("picks") or dict(told=done())})
                self.assertEqual(self.say()[2], expected)
        self.arrange(picks=dict(told=done()))
        self.say()
        vars(self.picks).update(running(waits=3), busy=True, told=ended("full", ago=0))
        self.assertEqual(self.say(NOW + 1), (canvas_select_bar.FULL, "warn", ()))

    def test_undo_is_photocrafts_own_once(self):
        self.arrange(picks=dict(told=done()))
        with patch.object(canvas_select_bar.time, "monotonic", return_value=NOW), \
                patch.object(self.ws, "_editor") as editor:
            self.sync()
            self.button("Undo").invoke()
            self.sync()
            editor.assert_called_once_with("undo", "doc")
            self.assertNotIn("Undo", self.buttons())  # not a second time by a double click
            self.picks.undo_done.assert_not_called()
            self.pc.update(documentKey="doc before")
            self.picks.undo_done.side_effect = lambda: setattr(self.picks, "told", ended("undone", ago=0))
            self.sync()
            self.picks.undo_done.assert_called_once_with()
            self.sync()
        self.assertEqual(self.line().cget("text"), "The last pick is taken back.")
        self.assertNotIn("Undo", self.buttons())

    def test_an_undo_that_did_not_go_can_be_pressed_again(self):
        self.arrange(picks=dict(told=done()))
        self.say(NOW)
        canvas_select_bar.seen(self.ws).undoing = NOW
        self.assertEqual(self.say(NOW + 1)[2], ())
        self.assertEqual(self.say(NOW + 2)[2], UNDO)
        self.picks.undo_done.assert_not_called()

    def test_a_pick_that_is_in_right_behind_undo_is_what_is_said(self):
        """Both between two looks of the watcher: PhotoCraft took the Undo first, then the pick."""
        self.arrange(picks=dict(told=done()))
        self.say(NOW)
        canvas_select_bar.seen(self.ws).undoing = NOW
        self.picks.told = done(operation="add", key="doc 3", ago=-0.4)
        self.pc.update(documentKey="doc 3")
        self.service.bridge.selection_area = ("doc 3", "7.0%")
        self.assertEqual(self.say(NOW + 0.5), ("Added. Selected: 7.0% of the picture.", "done", UNDO))
        self.picks.undo_done.assert_not_called()

    def failed(self, **more):
        """A pick has failed, and the queue has left why on its tool's own line (canvas_say), with its buttons."""
        self.arrange(picks=dict(told=ended("failed", text="Studio is not answering.")), **more)
        self.ws.told = canvas_say.told("Studio is not answering.", level="fail", actions=("again", "computer"),
                                       tool="select")
        self.sync()

    def test_a_failure_with_buttons_is_said_once(self):
        """What the queue leaves to the tool's own line is not said above it too, nor once that is closed."""
        with patch.object(canvas_select_bar.time, "monotonic", return_value=NOW):
            self.failed()
            self.assertEqual(self.say(), (canvas_select_bar.KEYS, "", ()))
            self.assertEqual(self.words().count("Studio is not answering."), 1)
            self.button("Try again").invoke()
            self.picks.add.assert_called_once_with(self.picks.told.pick)
            self.ws.dismiss()
            self.sync()
            self.assertEqual(self.words().count("Studio is not answering."), 0)
            self.assertIn("Edges…", self.buttons())
            self.assertNotIn("Try again", self.buttons())

    def test_a_failure_goes_with_the_next_pick(self):
        with patch.object(canvas_select_bar.time, "monotonic", return_value=NOW):
            for after in (running(), dict(told=done(ago=0)), dict(told=ended("nothing", ago=0))):
                self.failed()
                self.assertIsNotNone(self.ws.told)
                vars(self.picks).update(after)
                self.picks.busy = self.picks.running is not None
                self.sync()
                with self.subTest(after):
                    self.assertIsNone(self.ws.told)
                    self.assertNotIn("Studio is not answering.", self.words())
            # A line that is no pick's stays, as Bring back's does.
            self.arrange(picks=dict(told=done()))
            self.ws.tell("Results discarded.", actions=("bring",))
            vars(self.picks).update(running(), busy=True)
            self.sync()
            self.assertIn("Results discarded.", self.words())

    def test_a_failure_with_the_next_in_line_running_already(self):
        self.failed(job=JOB)
        self.arrange(picks=running(), job=JOB)
        self.ws.told = canvas_say.told("Studio is not answering.", level="fail", actions=("again",), tool="select")
        self.picks.told = ended("failed", text="Studio is not answering.", ago=0)
        self.sync()
        self.assertIsNone(self.ws.told)
        self.assertEqual(self.say()[0], "Finding it…")

    def test_a_look_at_a_computer_or_a_grow_is_no_reason_to_wait(self):
        self.arrange(job={"state": "running", "kind": "check", "serial": 9})
        with patch.object(canvas_select_bar.engine_link, "connecting", return_value=True):
            self.assertEqual(self.say()[0], canvas_select_bar.KEYS)
        self.assertEqual(self.say()[0], tips.WAIT_JOB)
        with patch.object(self.ws, "growing", True):  # pressed on the Remove bar just before
            self.assertEqual(self.say()[0], canvas_select_bar.KEYS)

    def test_long_words_are_shortened(self):
        self.arrange(picks=running("describe", words="  the small\nblue " + "very " * 20 + "old boat "), job=JOB)
        said = self.say()[0]
        self.assertLess(len(said), 60)
        self.assertRegex(said, r"^Looking for “the small blue very .*…”…$")


# The bar --------------------------------------------------------------------------------------------------------------

# The slim bar shows on Windows only (canvas_live.possible), so its sentences have to fit in Windows' letters. How wide
# those draw quick_mask.WORDS at each interface size: where Linux has wider ones, smaller ones stand in for Windows'.
SEGOE = {1.0: 301, 1.25: 353, 1.5: 444, 1.75: 518}


class TheBar(SlimRig):
    def at(self, size, factor=1.0):
        """The bar built for a window of ``size`` at this interface size."""
        scale.set_scale(factor)
        self.bar.fonts = ui.FONTS = None
        self.bar.fonts = ui.fonts(self.bar.root)
        letters = self.bar.fonts.body
        while sys.platform == "linux" and letters.measure(quick_mask.WORDS) > SEGOE[factor]:
            letters.configure(size=int(letters.cget("size")) + 1)  # in pixels, which Tk counts below zero
        self.fixture.tether.rect.return_value = (0, 0, *(round(n * factor) for n in size))
        self.ws._drop("main")
        self.sync()
        return self.card

    def shown(self, said):
        """The bar with ``said`` on its line."""
        clock = patch.object(canvas_select_bar.time, "monotonic", return_value=NOW)  # that of the states
        with patch.object(canvas_select_bar, "say", return_value=canvas_select_bar.Say(*said)), clock:
            self.card.refresh()
        self.card.window.update_idletasks()

    def sentences(self):
        """Every sentence the line can say, its longest words filled in, with the buttons it can have. Undo stands there
        only while the selection is as a pick left it: Make exact is off then, and the picture has not changed."""
        self.service.bridge.selection_area = ("another", "")  # "up to", the longer words
        self.quiet["selection"] = [0, 0, 1800, 1500]
        for name, (state, _expected) in LINES.items():
            self.arrange(**state)
            text, tone, buttons = self.say()
            text = text.replace(CUP, LONG).replace("Lasso tool", "Horizontal Type Mask tool")
            text = text.replace(" 1 more waits.", " 2 more wait.")
            yield name, (text, tone, buttons)
            if (name[0] not in "1345" and not {"undo", "rect"}.intersection(buttons)
                    and text != exact.NOTHING_INSIDE):
                yield name + ", with Undo", (text, tone, (*UNDO, *buttons))
        for text in THEIRS:
            yield text, (text, "warn", () if "picture" in text and "nothing was selected" in text else UNDO)

    @staticmethod
    def inner(size):
        """How wide the rows of the bar are, in a window of ``size``."""
        wide = canvas_select_bar.WIDTH if size[0] > 800 else canvas_select_bar.SMALL
        return scale.px(wide) - 2 * scale.px(canvas_select_bar.EDGE) - 2

    def test_every_sentence_fits_two_rows(self):
        # On Linux the bar never shows, and its letters are wider: there the larger sizes say nothing.
        for size, factor in itertools.product(((1920, 1080), (780, 620)), (1.0, 1.25) if sys.platform == "linux" else (1.0, 1.25, 1.5, 1.75)):
            self.at(size, factor)
            for name, said in self.sentences():
                with self.subTest(name, size=size, factor=factor):
                    self.shown(said)
                    label = self.line()
                    text = label.cget("text")
                    self.assertEqual(" ".join(text.split()), said[0])  # whole
                    self.assertLessEqual(text.count("\n"), 1)
                    row = label.master
                    parts = [w for w in row.pack_slaves() if w is not label]
                    room = sum(w.winfo_reqwidth() + 2 * scale.px(1) for w in parts) + label.winfo_reqwidth()
                    self.assertLessEqual(room, self.inner(size))
                    self.assertLessEqual(label.winfo_reqheight(), int(row.cget("height")))

    def test_where_the_line_breaks(self):
        font = SimpleNamespace(measure=lambda text: 8 * len(text))
        for text, width, expected in (
                ("Stopped.", 40, "Stopped."),
                ("PhotoCraft's Lasso tool is on. Press Pick to pick objects again.", 60,
                 "PhotoCraft's Lasso tool is on.\nPress Pick to pick objects again."),  # after a sentence
                ("Finding it… 2 more wait.", 14, "Finding it…\n2 more wait."),
                ("One. Two. Three is the longest of them all.", 38, "One. Two.\nThree is the longest of them all."),
                ("Shift adds, Alt takes away, both together keep the overlap.", 50,
                 "Shift adds, Alt takes away,\nboth together keep the overlap."),  # or after a comma
                ("No. This sentence is far too long to stand in a line of its own.", 40,
                 "No. This sentence is far too long\nto stand in a line of its own."),  # else no word alone
                ("x" * 30, 20, "x" * 20 + "\n" + "x" * 10),
                ("One two three four five six seven eight nine ten", 20, "One two three four\nfive six seven ei...")):
            with self.subTest(text):
                self.assertEqual(canvas_select_bar.fit(text, font, 8 * width), expected)

    def test_the_bar_never_changes_its_height(self):
        # With Windows' buttons, also on a Mac, where this bar never shows: a Mac's would take the width of the small
        # bar's four modes for letters, not for pixels.
        buttons = patch.object(canvas_widgets, "sys", SimpleNamespace(platform="win32"))
        buttons.start()
        self.addCleanup(buttons.stop)
        for size, factor in itertools.product(((1920, 1080), (780, 620), (560, 620)), (1.0, 1.5)):
            card, measured = self.at(size, factor), {}
            for name, said in self.sentences():
                self.shown(said)
                measured.setdefault(card.measure(), name)
            with self.subTest(size=size, factor=factor):
                self.assertEqual(len(measured), 1, measured)
                (width, height), = measured
                if size[0] > 800:  # no taller than the room that is kept under the row for Remove: the row stays (0.57)
                    self.assertLessEqual(height, scale.px(canvas_layout.STAND))
                # Its edges are those of the row above it, or of the small Remove bar.
                self.assertEqual(width, scale.px(canvas_strip.SIZES["operations"][0] if size[0] > 800 else
                                                 canvas_strip.COMPACT_REMOVE[0]))

    def test_the_small_bars_buttons_fit(self):
        for factor in (1.0, 1.25, 1.5, 1.75):
            self.at((560, 620), factor)
            self.shown(("Added. Selected: 4.6% of the picture. It has more attached to it.", "done", PARTS))
            row = self.button("Make exact").master
            wide = sum(w.winfo_reqwidth() + 2 * scale.px(1) for w in row.pack_slaves() if isinstance(w, tk.Button))
            with self.subTest(factor=factor):
                # In the order in which Tab goes through them.
                self.assertEqual(self.buttons()[-5:], ["What now?", "Undo", "Add it", "Make exact", "Paint"])  # Edges… makes room
                self.assertLessEqual(wide, self.inner((560, 620)))
            self.shown(("Selected: 4.6% of the picture.", "done", UNDO))
            wide = sum(w.winfo_reqwidth() + 2 * scale.px(1) for w in row.pack_slaves() if isinstance(w, tk.Button))
            with self.subTest("What now?", factor=factor):
                self.assertEqual([b[:9] for b in self.buttons()[-5:]], ["What now?", "Undo", "Make exac", "Paint", "Edges…"])
                self.assertLessEqual(wide, self.inner((560, 620)))

    def test_every_control_has_its_hint(self):
        self.arrange(picks=dict(told=done(), parts=SimpleNamespace(extra=1, whole=2)))
        with patch.object(canvas_select_bar.time, "monotonic", return_value=NOW):
            self.sync()
        found = {b.cget("text").strip(): ui.tip_of(b) for b in self.packed(tk.Button)}
        found.pop("")
        self.assertEqual(found, {
            "Pick": hint("select.pick"), "Find": hint("select.find"), "Undo": hint("select.undo"),
            "What now?   ▾": hint("select.next"),
            "Add it": hint("select.parts"), "Make exact": hint("select.exact"), "Paint": hint("select.brush"),
            "Edges…": hint("select.edges")})
        self.arrange(pc={"quickMask": True})
        self.sync()
        self.assertEqual(ui.tip_of(self.button("Leave Quick Mask")), hint("do.unmask"))
        self.assertEqual([ui.tip_of(b) for b in self.packed(tk.Button) if not b.cget("text").strip()],
                         [hint("select." + mode) for mode in ("replace", "add", "subtract", "intersect")])
        self.assertEqual(ui.tip_of(self.entry), hint("select.words"))

    def test_pick_and_the_modes_are_lit(self):
        self.arrange(live={"on": True, "mode": "subtract"})
        self.sync()
        pick, *modes = self.packed(tk.Button)[:5]

        def lit():
            return [b.cget("bg") == canvas_widgets.ACTIVE for b in (pick, *modes)]

        self.assertEqual(lit(), [True, False, False, True, False])
        vars(self.live).update(on=False, mode="replace")
        self.sync()
        self.assertEqual(lit(), [False, True, False, False, False])
        for size in ((1920, 1080), (780, 620)):  # Paint while PhotoCraft's brush is on because of it
            self.at(size)
            for lent, expected in (({"use": "add"}, canvas_widgets.ACTIVE), ({}, canvas_widgets.FACE)):
                self.arrange(pc={"tool": "SelectionBrush"}, live={"on": False, "why": ""}, lent=lent)
                self.sync()
                self.assertEqual(self.button("Paint").cget("bg"), expected)
        self.at((1920, 1080))
        pick, *modes = self.packed(tk.Button)[:5]
        for button, mode in zip(modes, ("replace", "add", "subtract", "intersect"), strict=True):
            button.invoke()
            self.live.set_mode.assert_called_with(mode)
        pick.invoke()
        self.live.toggle.assert_called_once_with()

    def test_find_searches_in_the_mode_that_is_lit_with_pick_on_or_off(self):
        for on, mode, press in ((True, "add", lambda: self.button("Find").invoke()),
                                (False, "intersect", self.enter)):
            with self.subTest(mode):
                self.arrange(live={"on": on, "mode": mode})
                self.picks.add.reset_mock()
                self.bar.select_view_panel.query.set("  " + CUP + " ")
                self.sync()
                press()
                (pick,), _ = self.picks.add.call_args
                self.assertEqual((pick.action, pick.operation, pick.words, pick.target, pick.tool),
                                 ("describe", mode, CUP, None, "select"))

    def test_enter_held_down_searches_once(self):
        """The same words in the same mode, while the search for them is the last in line. All else is a new one."""
        self.arrange()
        self.picks.add.side_effect = lambda pick: vars(self.picks).update(
            waiting=(*self.picks.waiting, pick), busy=True) or True
        words = self.bar.select_view_panel.query
        words.set(CUP)
        self.sync()
        here = canvas_select_bar.picture_key(self.pc)
        for change, expected in ((None, 1), (lambda: vars(self.live).update(mode="add"), 2),
                                 (lambda: words.set("the dog"), 3),
                                 (lambda: setattr(self.picks.waiting[-1], "picture", here), 3),
                                 (lambda: setattr(self.picks.waiting[-1], "picture", ("another", 1, 2)), 4),
                                 (lambda: vars(self.picks).update(waiting=(), running=Pick("click")), 5)):
            if change is not None:
                change()
            for _ in range(5):
                ui.enter_is_up(self.entry._root())  # pressed anew each time; one that is held down counts once anyway
                self.enter()
            with self.subTest(expected=expected):
                self.assertEqual(self.picks.add.call_count, expected)

    def test_find_without_words_puts_the_cursor_into_the_field(self):
        self.arrange()
        self.sync()
        with patch.object(self.entry, "focus_set") as cursor:
            self.button("Find").invoke()
        cursor.assert_called_once_with()
        self.picks.add.assert_not_called()

    def test_words_are_marked_after_they_worked(self):
        words = self.bar.select_view_panel.query
        for ending, marked in ((done("describe", words=CUP), (0, len(CUP))),
                               (ended("nothing", "describe", words=CUP), None)):
            with self.subTest(ending.kind):
                self.arrange()
                words.set(CUP)
                self.sync()
                field = self.entry
                field.selection_clear()  # the pass before marked it
                with patch.object(canvas_select_bar.time, "monotonic", return_value=NOW), \
                        patch.object(field, "focus_get", return_value=field), \
                        patch.object(field, "winfo_containing", return_value=field) as under, \
                        patch.object(self.card.window, "focus_set") as gives_up:
                    self.picks.told = ending
                    self.sync()
                    self.sync()
                    self.assertEqual(fields.selected(field), marked)
                    gives_up.assert_not_called()  # Mei wrote the next words at once: they were shortcuts of PhotoCraft's
                    under.return_value = None  # the pointer goes to the picture
                    self.sync()
                    self.sync()
                self.assertEqual(gives_up.call_count, int(marked is not None))  # PhotoCraft's keys work again
                field.selection_clear()
                self.assertEqual(words.get(), CUP)  # they stay
                fields.click(field, focused=False)
                self.assertEqual(fields.selected(field), marked)
        self.arrange(picks=dict(told=done("describe", words=CUP)))
        words.set("the dog")  # not what was searched for: a click places the cursor
        self.sync()
        fields.click(self.entry, focused=False)
        self.assertIsNone(fields.selected(self.entry))

    def test_the_cursor_stays_out_of_the_field_by_itself(self):
        self.assertIsNone(self.card.field)
        with patch.object(tk.Entry, "focus_set") as cursor:
            self.ws.navigate("remove")
            self.ws.navigate("select")
            self.sync()
        cursor.assert_not_called()

    def test_a_resize_keeps_the_words(self):
        words = self.bar.select_view_panel.query
        words.set(CUP)
        field = self.entry
        field.icursor(4)
        field.selection_range(4, 7)
        self.fixture.tether.rect.return_value = (0, 0, 780, 700)
        self.sync()
        self.assertIsNot(self.entry, field)
        self.assertNotIn("Pick", self.buttons())
        self.assertEqual((self.entry.get(), self.entry.index("insert"), fields.selected(self.entry)), (CUP, 4, (4, 7)))

    def test_falls_back_only_after_a_second_and_a_half(self):
        self.bar.select_view_panel.query.set(CUP)
        clock = Mock(return_value=NOW)
        with patch.object(canvas_bar.time, "monotonic", clock):
            self.sync()
            slim = self.entry
            self.usable.return_value = False  # as during a zoom to fit
            for clock.return_value, same in ((NOW + 0.4, True), (NOW + 1.4, True), (NOW + 1.6, False)):
                self.sync()
                self.assertIs("Pick" in self.buttons(), same, clock.return_value)
                self.assertIs(bool(slim.winfo_exists()), same)
            self.assertIn("Refine mask", self.buttons())  # the card with the preview
            self.assertEqual(self.card.field.get(), CUP)
            self.usable.return_value = True
            self.sync()  # back at once
            self.assertIn("Pick", self.buttons())
            self.assertEqual(self.entry.get(), CUP)

    def test_what_stands_in_the_way_is_on_every_button(self):
        self.arrange(pc={"selection": None})
        self.sync()
        for words, why in (("Make exact", "Draw a rough selection around the object in PhotoCraft first, with the "
                                          "marquee or the lasso."), ("Edges…", tips.NO_SELECTION)):
            self.assertEqual((str(self.button(words)["state"]), self.button(words).why), ("disabled", why))
        for words in ("Pick", "Paint", "Find"):
            self.assertEqual(str(self.button(words)["state"]), "normal")
        self.arrange(pc={"quickMask": True, "selection": None})
        self.sync()
        for words in ("Make exact", "Edges…", "Paint", "Find"):
            self.assertEqual((str(self.button(words)["state"]), self.button(words).why), ("disabled", quick_mask.WORDS))
        self.assertEqual(str(self.button("Pick")["state"]), "normal")  # it goes off as always
        self.enter()
        self.assertEqual(self.toast(), [quick_mask.WORDS])
        self.picks.add.assert_not_called()

    def test_picks_and_a_waiting_run_switch_nothing_off(self):
        self.arrange(picks=running(waits=1), job=JOB)
        self.sync()
        for words in ("Pick", "Find", "Make exact", "Paint", "Edges…"):
            self.assertEqual(str(self.button(words)["state"]), "normal", words)

    def test_edges_opens_select_and_mask_behind_the_picks(self):
        self.arrange()
        self.sync()
        with patch.object(self.ws, "_editor") as editor:
            self.button("Edges…").invoke()
        editor.assert_called_once_with(canvas_actions.SELECT_AND_MASK, "doc")

    def test_add_it_is_a_pick_that_asks_no_model(self):
        self.arrange(picks=dict(told=done(), parts=SimpleNamespace(extra="the leash", whole="the dog and the leash")))
        with patch.object(canvas_select_bar.time, "monotonic", return_value=NOW):
            self.sync()
        self.button("Add it").invoke()
        (pick,), _ = self.picks.add.call_args
        self.assertEqual((pick.action, pick.operation, pick.lit), ("parts", "add", "the dog and the leash"))

    def test_the_model_button_is_the_cards(self):
        """What Select lacks on Roodini's own engine stands under the row, with the repaired card's button."""
        app = self.service.app
        app.settings = Settings(remote_fibo=False)
        app.catalog = start.ENTRIES + engine.SELECT_ENTRIES
        both = [engine.select_row(engine.INT8), engine.select_row(engine.BF16)]
        facts = {**self.bar.refresher.get.return_value, "engine_rows": start.rows(lama_big=True) + both, "rows": both,
                 "select_model": False}
        self.arrange()
        with patch.object(self.bar.refresher, "get", return_value=facts), \
                patch.object(canvas_start, "_own_engine", return_value=True):
            self.sync()
            self.assertEqual(self.line_text(), "")
            self.assertIn(canvas_start.SELECT_NEEDS, self.words())
            self.assertTrue(any(words.startswith("Get Select's model (") for words in self.buttons()), self.buttons())
            facts["select_model"] = True
            self.sync()
            self.assertEqual(self.line_text(), canvas_select_bar.KEYS)
            self.assertNotIn(canvas_start.SELECT_NEEDS, self.words())

    def line_text(self):
        """What stands on the line, also when that is nothing."""
        row = self.button("Edges…").master
        return " ".join(next(w for w in row.pack_slaves() if isinstance(w, tk.Label)).cget("text").split())


# A run pressed while picks run ----------------------------------------------------------------------------------------


class OnAMac(SlimRig):
    """Its buttons are Tk's themed ones (canvas_widgets._AquaButton), which lack some settings of the others: with one of
    those this bar did not open. A Mac does not show it yet (canvas_live.possible), but other tests open it there."""

    def setUp(self):
        made = canvas_widgets.button

        def button(*args, **options):
            with patch.object(canvas_widgets.sys, "platform", "darwin"):
                return made(*args, **options)

        there = patch.object(canvas_widgets, "button", button)
        there.start()
        self.addCleanup(there.stop)
        super().setUp()

    def pictures(self, button):
        """(its picture, the one while it is switched off)."""
        on, state, off = (str(part) for part in button.tk.splitlist(button.tk.call(button._w, "cget", "-image")))
        self.assertEqual(state, "disabled")
        return on, off

    def test_every_button_lights_up_and_goes_out(self):
        for size in ((1920, 1080), (780, 620)):
            with self.subTest(size=size):
                self.fixture.tether.rect.return_value = (0, 0, *size)
                self.ws._drop("main")
                self.arrange(live={"on": False, "why": "", "mode": "replace"})
                self.sync()
                self.assertEqual({type(b) for b in self.packed(tk.Button)}, {canvas_widgets._AquaButton})
                pick, _replace, _add, subtract, _both = self.packed(tk.Button)[:5]
                dark = [self.pictures(b) for b in (pick, subtract)]
                self.arrange(live={"on": True, "mode": "subtract"})
                self.sync()
                self.assertEqual([b.cget("bg") for b in (pick, subtract)], [canvas_widgets.ACTIVE] * 2)
                for (was, was_off), (now, now_off) in zip(dark, map(self.pictures, (pick, subtract)), strict=True):
                    self.assertNotEqual(was, now)
                    self.assertEqual(was_off, now_off)
                self.arrange(live={"on": False, "why": "", "mode": "replace"})
                self.sync()
                self.assertEqual([self.pictures(b) for b in (pick, subtract)], dark)
                self.assertEqual([b.cget("bg") for b in (pick, subtract)], [canvas_widgets.FACE] * 2)


class ARunWaits(SlimRig):
    def begin(self, tool, **more):
        """``tool`` is open and a pick runs; its run is pressed. The queue's side: ``PickQueue.then``."""
        self.arrange(picks=running(), job=JOB, live={"on": False, "why": ""}, **more)
        self.assertTrue(self.ws.open_tool(tool))
        self.sync()
        self.picks.then.side_effect = lambda name, _run: setattr(self.picks, "next", name)
        self.picks.then.reset_mock()

    def goes(self, told=None):
        """The picks are over: the queue starts the run that waits, or drops it when the last pick failed."""
        name, run = self.picks.then.call_args.args
        self.arrange(picks=dict(told=told or done(), next=name), live={"on": False, "why": ""})
        self.ws._behind = name, NOW - 5
        with patch.object(canvas_select_bar.time, "monotonic", return_value=NOW):
            self.sync()
            self.picks.next = ""
            if told is None:
                run()
            self.sync()

    def said(self):
        return (self.ws.told_here() or {}).get("text")

    def test_remove_waits_and_removes_once(self):
        for scene in ("", AUTO):
            with self.subTest(scene=scene):
                self.begin("remove")
                self.bar.remove_scene = scene
                self.bar.model_choice.set(next(iter(self.bar._model_ids)))
                self.sync()
                strip = self.ws.strips["remove"]
                self.assertTrue(strip.state.can_remove)
                self.assertEqual(strip.state.count, "Finding it…")
                with patch.object(self.bar, "generate") as generate:
                    self.ws.invoke("go", strip, contract.canvas.event(590, 30))
                    self.assertEqual(self.picks.then.call_args.args[0], "remove")
                    self.assertEqual(self.said(), "Removes it as soon as it is selected.")
                    self.assertIsNotNone(self.ws.said)  # above the bar
                    generate.assert_not_called()
                    self.pc.update(selectionKey="picked")
                    self.quiet["selectionKey"] = "picked"
                    self.goes()
                    if scene:  # Automatic looks at the new selection first (Bar._update)
                        generate.assert_not_called()
                        self.assertEqual(self.bar._quick_remove, "picked")
                    else:
                        generate.assert_called_once_with(canvas=True)
                self.assertIsNone(self.said())
                self.quiet["selectionKey"] = "sel"
                self.bar._quick_remove = ""

    def test_without_a_selection_yet_remove_can_be_pressed_too(self):
        self.begin("remove", pc={"selection": None, "selectionKey": None})
        self.assertTrue(self.ws.strips["remove"].state.can_remove)

    def test_edit_expand_and_generate_wait(self):
        for tool in ("fill", "expand", "generate"):
            with self.subTest(tool):
                self.begin(tool)
                self.ws.drafts[tool].set("a red boat on the lake")
                self.sync()
                with patch.object(self.service, "start") as started:
                    self.ws.submit()
                    self.assertEqual(self.picks.then.call_args.args[0], tool)
                    self.assertEqual(self.said(), "Starts as soon as the object is selected.")
                    self.assertIn("Starts as soon as the object is selected.", self.words())
                    started.assert_not_called()
                run = self.picks.then.call_args.args[1]
                self.arrange(live={"on": False, "why": ""})
                with patch("roodini_photocraft.canvas_submit.submit") as submit:
                    run()
                submit.assert_called_once_with(self.ws, None, skip_references=False, all_the_same=False, words="a red boat on the lake")
                self.assertIsNone(self.said())

    def test_the_run_takes_the_words_it_was_pressed_with(self):
        """An artist who writes on meanwhile writes the next prompt."""
        self.begin("generate")
        self.ws.drafts["generate"].set("a red boat on the lake")
        self.ws.submit()
        run = self.picks.then.call_args.args[1]
        self.arrange(live={"on": False, "why": ""})
        self.ws.drafts["generate"].set("a red boat on the lake, and th")
        self.bar.go.disabled = False
        with patch.object(self.service, "start") as started, \
                patch.object(self.bar, "creation_params", return_value={"width": 1024, "height": 1024}):
            run()
        (kind, params), _ = started.call_args
        self.assertEqual((kind, params["prompt"]), ("generate", "a red boat on the lake"))
        self.assertEqual(self.ws.drafts["generate"].get(), "a red boat on the lake, and th")

    def test_generate_without_a_prompt_says_so_at_once(self):
        self.begin("generate")
        self.ws.drafts["generate"].set("  ")
        self.ws.submit()
        self.picks.then.assert_not_called()
        self.assertEqual(self.toast(), ["Describe the picture you want to generate."])

    def test_an_artist_who_went_to_another_tool_changed_their_mind(self):
        self.begin("remove")
        with patch.object(self.bar, "generate") as generate:
            self.ws.invoke("go", None, None)
            self.assertTrue(self.ws.open_tool("fill"))
            self.assertIsNone(self.said())  # that line stays with its tool
            self.goes()
            generate.assert_not_called()

    def test_a_pick_that_failed_stops_it_and_the_line_says_so(self):
        for tool, ending in (("remove", ended("nothing")), ("fill", ended("failed", text="Studio is not answering."))):
            with self.subTest(tool=tool, kind=ending.kind):
                self.begin(tool)
                self.ws.drafts["fill"].set("a red boat")
                self.ws.invoke("go", None, None) if tool == "remove" else self.ws.submit()
                self.goes(ending)
                self.assertEqual(self.said(), "The object was not found, so the run did not start. Open Select and "
                                              "pick it again.")
                self.ws.dismiss()
                self.assertIsNone(self.said())

    def test_after_a_refusal_its_own_reason_stands_there_for_a_moment(self):
        """Nothing was looked for. And it would be untrue once the first picture is in front again."""
        elsewhere = "Another picture is in front now, so nothing was selected."
        for tool in ("remove", "fill"):
            self.begin(tool)
            self.ws.drafts["fill"].set("a red boat")
            self.ws.invoke("go", None, None) if tool == "remove" else self.ws.submit()
            self.ws.tell(canvas_select_bar.NOT_STARTED, tool=tool)  # as the queue does (PickQueue._ended)
            self.goes(ended("refused", text=elsewhere))
            for later, expected in ((0.1, elsewhere), (3.5, None)):
                with self.subTest(tool=tool, later=later), \
                        patch.object(canvas_select_bar.time, "monotonic", return_value=NOW - 1 + later):
                    self.assertEqual(self.said(), expected)
            with patch.object(canvas_select_bar.time, "monotonic", return_value=NOW):
                self.ws.dismiss()
                self.assertIsNone(self.said())

    def test_it_never_starts_in_another_picture(self):
        """The pick is in, and before the run could start the artist brought another picture to the front."""
        for tool, scene in (("remove", ""), ("remove", AUTO), ("fill", ""), ("generate", "")):
            self.bar.remove_scene = scene
            self.begin(tool)
            self.ws.drafts[tool].set("a red boat") if tool in self.ws.drafts else None
            self.ws.invoke("go", None, None) if tool == "remove" else self.ws.submit()
            run = self.picks.then.call_args.args[1]
            document = {**self.pc["document"], "name": "another.png", "path": "C:/another.png", "index": 1}
            self.arrange(live={"on": False, "why": ""}, pc={"document": document, "selectionKey": "theirs"})
            with self.subTest(tool, scene=scene), patch.object(self.bar, "generate") as generate, \
                    patch.object(self.service, "start") as started:
                self.bar._quick_remove = ""
                run()
                generate.assert_not_called()
                started.assert_not_called()
                self.assertEqual(self.bar._quick_remove, "")
                self.assertEqual(self.toast(), ["Another picture is in front now. Check it and click again."])
                self.assertIsNone(self.said())
        self.begin("remove")
        self.ws.invoke("go", None, None)
        run = self.picks.then.call_args.args[1]
        self.arrange(live={"on": False, "why": ""})
        self.pc.clear()
        self.pc.update(connected=False, error="closed")  # PhotoCraft does not answer just now: no other picture
        with patch.object(self.bar, "generate") as generate:
            run()
            generate.assert_not_called()
        self.assertEqual(self.toast(), [tips.NOT_CONNECTED])

    def test_that_line_goes_once_select_is_opened(self):
        """It asks for that. Back on the tool it would be about an old pick."""
        self.begin("remove")
        self.ws.invoke("go", None, None)
        self.goes(ended("nothing"))
        self.assertIsNotNone(self.said())
        for tool in ("fill", "remove"):  # another tool: it is there again afterwards
            self.assertTrue(self.ws.open_tool(tool))
        self.assertIsNotNone(self.said())
        self.assertTrue(self.ws.open_tool("select"))
        self.assertTrue(self.ws.open_tool("remove"))
        self.assertIsNone(self.said())

    def test_what_the_artist_stopped_needs_no_sentence(self):
        self.begin("remove")
        self.ws.invoke("go", None, None)
        self.goes(ended("stopped"))
        self.assertIsNone(self.said())

    def test_esc_stops_the_picks_and_the_run(self):
        self.begin("remove")
        self.ws.invoke("go", None, None)
        self.picks.cancel.return_value = True
        self.assertEqual(self.ws.escape(), "break")
        self.picks.cancel.assert_called_once_with()
        self.service.cancel.assert_not_called()

    def test_its_line_can_be_closed(self):
        self.begin("remove")
        self.ws.invoke("go", None, None)
        self.ws.dismiss()
        self.assertIsNone(self.said())
        self.picks.cancel.assert_not_called()  # only the line went: the run still waits
        self.assertEqual(self.ws._behind[0], "remove")


class EscOnTheBars(SlimRig):
    def test_first_a_box_or_the_picks_then_pick(self):
        self.live.escape.return_value = True
        self.ws.escape()
        self.live.escape.assert_called_once_with()
        self.picks.cancel.assert_not_called()  # LivePick asks for it itself
        self.live.escape.return_value = False
        self.ws.escape()
        self.picks.cancel.assert_called_once_with()

    def test_a_job_with_a_cancel_button_comes_first(self):
        self.arrange(job=OTHER)
        self.sync()
        self.assertEqual(self.ws.main.name, "progress")
        self.ws.escape()
        self.service.cancel.assert_called_once_with()
        self.live.escape.assert_not_called()


if __name__ == "__main__":
    unittest.main()
