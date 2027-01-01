# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The first removal led by the hand (first_lesson.py): scripted people and random looks through its rules, the view for every
window, and the lesson at work on a small made-up PhotoCraft. No window, no engine, and a clock that only runs when somebody waits."""

import json
import os
import random
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests"), str(ROOT / "tests")]

import check_sample  # noqa: E402
from PIL import Image  # noqa: E402
from roodini_photocraft import bridge as bridge_module  # noqa: E402
from roodini_photocraft import canvas_layout, canvas_strip, first_lesson, right_tab, scale, setup_view, setup_words  # noqa: E402
from roodini_photocraft.bridge import PhotoCraftBridge  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.first_lesson import Lesson, Run, best_view, covered, step, view_for  # noqa: E402
from roodini_photocraft.removal_advice import AUTO  # noqa: E402
from roodini_photocraft.scale import px  # noqa: E402

RANDOM_LOOKS = int(os.environ.get("ROODINI_RANDOM_LOOKS") or 20_000)  # 200,000 before a release
THERE = first_lesson.sample()
SKY, PERSON = THERE.tasks
SAMPLE = {"index": 0, "name": "Beach walk.png", "path": "", "width": 1536, "height": 1024}
OTHER = {"index": 1, "name": "IMG_2031.JPG", "path": "Pictures/IMG_2031.JPG", "width": 4032, "height": 3024}
SAID = ("", "working", "keep", "closed", "other_picture", "failed", "paint", "again", "too_much", "more", "beside", "wrong_tool", "press")


def around(box, by=20):
    return [box[0] - by, box[1] - by, box[2] + 2 * by, box[3] + 2 * by]


GOOD, HEART = around(SKY["box"]), around(SKY["heart"])
STRING = [SKY["box"][0], SKY["box"][1] + 80, SKY["box"][2], SKY["box"][3] - 80]
WIDE, OFF = [100, 40, 700, 420], [100, 700, 90, 60]


def look(front=SAMPLE, selection=None, tabs=None, **more):
    return {"connected": True, "document": front, "selection": selection, "tabs": tuple(tabs if tabs is not None else [front] if front else []), **more}


def job(serial=1, state="done", tool="remove", **more):
    return {"serial": serial, "state": state, "tool": tool, **more}


class Rules(unittest.TestCase):
    """``step``: what one card says to people who do as it says, and to those who do not."""

    def play(self, *looks, task=SKY):
        """The steps that people see, one after the other, and whether the lesson has ended."""
        run, said = Run(task), []
        for pc, state, *mode in looks:
            now = step(pc, {"serial": 0, "state": "idle", **state}, run, *mode)
            self.assertIn(now, SAID)
            if not said or said[-1] != now:
                said.append(now)
        return said, run.kept

    def test_somebody_who_does_as_it_says(self):
        self.assertEqual(self.play(
            (look(), {}), (look(selection=HEART), {}), (look(selection=GOOD), {}), (look(selection=GOOD), job(state="running")),
            (look(selection=GOOD), job(variations=["a"])), (look(selection=GOOD), job(ended="kept"))),
            (["paint", "more", "press", "working", "keep", ""], True))

    def test_somebody_who_paints_beside_it_and_then_too_much(self):
        self.assertEqual(self.play((look(selection=OFF), {}), (look(selection=WIDE), {}), (look(), {}), (look(selection=GOOD), {}))[0],
                         ["beside", "too_much", "paint", "press"])

    def test_the_string_alone_is_not_almost_the_balloon(self):
        """"Almost. Paint over the string too." would send her round in a circle."""
        self.assertGreater(covered(STRING, SKY["box"])[0], 0.5)
        self.assertEqual(self.play((look(selection=STRING), {}))[0], ["beside"])
        shadow = [1020, 790, 360, 60]
        self.assertEqual(self.play((look(selection=shadow), {}), task=PERSON)[0], ["beside"])
        self.assertEqual(self.play((look(selection=around(PERSON["heart"])), {}), task=PERSON)[0], ["more"])

    def test_somebody_who_clicks_edit_instead(self):
        """Before what is painted: the brush is there with Remove alone, so nobody could follow "Paint over it" there."""
        self.assertEqual(self.play((look(), {}, "fill"), (look(selection=GOOD), {}, "select"), (look(selection=GOOD), {}, "remove"))[0], ["wrong_tool", "press"])

    def test_somebody_who_throws_the_result_away(self):
        thrown = job(ended="discarded")
        self.assertEqual(self.play((look(selection=GOOD), job(state="running")), (look(selection=GOOD), job(variations=["a"])), (look(selection=GOOD), thrown),
                                   (look(), thrown), (look(selection=GOOD), thrown), (look(selection=GOOD), job(2, "running"))),
                         (["working", "keep", "press", "again", "press", "working"], False))

    def test_somebody_who_undoes_it_in_photocraft(self):
        """While it waits the result comes back with Redo. After Keep the lesson is over, whatever is undone."""
        undone = job(ended="undone")
        self.assertEqual(self.play((look(selection=GOOD), job(state="running")), (look(selection=GOOD), job(variations=["a"])), (look(selection=GOOD), undone),
                                   (look(selection=GOOD), job(variations=["a"], ended="undone")), (look(selection=GOOD), job(ended="kept"))),
                         (["working", "keep", "press", "keep", ""], True))

    def test_somebody_who_closes_the_sample(self):
        self.assertEqual(self.play((look(), {}), (look(None), {}), (look(OTHER), {}), (look(), {}))[0], ["paint", "closed", "paint"])

    def test_somebody_who_opens_a_photo_meanwhile(self):
        self.assertEqual(self.play((look(), {}), (look(OTHER, tabs=[SAMPLE, OTHER]), {}), (look(selection=GOOD), {}))[0], ["paint", "other_picture", "press"])

    def test_somebody_who_removes_something_else_first(self):
        """It is hers: the card is away until it is over, and what she keeps does not end the lesson."""
        person = around(PERSON["heart"])
        self.assertEqual(self.play((look(selection=person), {}), (look(selection=person), job(state="running")), (look(selection=person), job(variations=["a"])),
                                   (look(selection=person), job(ended="kept")), (look(selection=GOOD), job(ended="kept")), (look(selection=GOOD), job(2, "running")),
                                   (look(selection=GOOD), job(2, ended="kept"))),
                         (["beside", "", "beside", "press", "working", ""], True))
        for tool in ("fill", "generate", "expand"):
            self.assertEqual(self.play((look(selection=GOOD), job(state="running", tool=tool)), (look(selection=GOOD), job(variations=["a"], tool=tool)),
                                       (look(selection=GOOD), job(tool=tool, ended="kept"))), (["", "press"], False))

    def test_somebody_who_presses_remove_too_early(self):
        """The green button works at every step. Only the balloon is painted: it goes, and the string still hangs there."""
        half = [HEART[0], HEART[1], HEART[2], 90]
        said, over = self.play((look(selection=half), {}), (look(selection=half), job(state="running")), (look(selection=half), job(variations=["a"])),
                               (look(selection=half), job(ended="kept")), (look(selection=GOOD), job(ended="kept")))
        self.assertEqual((said, over), (["more", "", "more", "press"], False))
        # Nearly everything is painted: then it is the lesson's.
        most = [GOOD[0], GOOD[1], GOOD[2], 160]
        self.assertEqual(self.play((look(selection=most), {}), (look(selection=most), job(state="running")), (look(selection=most), job(variations=["a"])),
                                   (look(selection=most), job(ended="kept"))), (["more", "working", "keep", ""], True))

    def test_a_shadow_that_was_taken_along_counts(self):
        """What the job has changed says it, not only what was painted."""
        person, spot = around(PERSON["heart"]), (862, 460, 1400, 870)
        self.assertEqual(self.play((look(selection=person), {}), (look(selection=person), job(state="running")), (look(selection=person), job(variations=["a"], spot=spot)),
                                   (look(selection=person), job(ended="kept_all")), task=PERSON), (["more", "", "keep", ""], True))

    def test_never_over_photocrafts_question_nor_without_an_answer(self):
        for more in ({"chrome": {"dialog": True}}, {"connected": False}, {"waiting": True}):
            self.assertEqual(self.play((look(selection=GOOD, **more), {}))[0], [""])
        self.assertEqual(self.play((look(selection=GOOD), {}), (look(selection=GOOD), job(state="running", held="changed")))[0], ["press", ""])

    def test_a_grow_or_a_pick_is_no_removal(self):
        self.assertEqual(self.play((look(selection=GOOD), {}), (look(selection=GOOD), job(state="running", kind="select")), (look(selection=GOOD), job(kind="select")))[0], ["press"])

    def test_a_job_that_fails(self):
        self.assertEqual(self.play((look(selection=GOOD), {}), (look(selection=GOOD), job(state="error")), (look(), job(state="error")))[0], ["press", "failed", "paint"])

    def test_what_an_earlier_job_left_is_not_about_this_task(self):
        """The balloon was kept with job 1. The person's task begins after it."""
        run = Run(PERSON, serial=1)
        self.assertEqual(step(look(selection=None), job(1, ended="kept"), run), "paint")
        self.assertFalse(run.kept)

    def test_a_picture_the_person_saved_is_theirs(self):
        hers = {**SAMPLE, "path": "Pictures/Beach walk.png"}
        self.assertTrue(first_lesson.is_sample({**SAMPLE, "name": "Beach walk 2.png"}))
        for tab in (hers, OTHER, None, {**SAMPLE, "name": "Beach walks.png"}, {**SAMPLE, "width": 900}):
            self.assertFalse(first_lesson.is_sample(tab), tab)
        self.assertEqual(self.play((look(hers), {}))[0], ["closed"])

    def test_random_looks(self):
        """Whatever comes together there is an answer, and never a wrong one."""
        rnd, seen, wrong = random.Random(5), set(), set()
        for _ in range(RANDOM_LOOKS):
            task = rnd.choice(THERE.tasks)
            run = Run(task, serial=rnd.choice([0, 0, 1]))
            for _ in range(rnd.randint(1, 4)):
                front = rnd.choice([None, SAMPLE, SAMPLE, SAMPLE, OTHER])
                pc = look(front, rnd.choice([None, None, GOOD, HEART, STRING, WIDE, OFF, around(PERSON["heart"]), around(PERSON["box"]), [rnd.randint(0, 1500) for _ in range(4)]]),
                          tabs=[t for t in (SAMPLE, OTHER) if t is front or rnd.random() < .5], connected=rnd.random() > .03, waiting=rnd.random() < .02,
                          chrome=rnd.choice([None, {}, {"dialog": rnd.random() < .2}]))
                state = job(rnd.choice([0, 1, 2]), rnd.choice(["idle", "running", "done", "error", "cancelled"]), rnd.choice(["remove", "remove", "fill", "select", ""]),
                            kind=rnd.choice(["fill", "select", ""]), variations=rnd.choice([[], [], ["a"]]), held=rnd.choice(["", "", "", "changed"]),
                            ended=rnd.choice(["", "", "kept", "kept_all", "discarded", "undone", "gone", "closed"]),
                            spot=rnd.choice([None, (344, 112, 434, 376), (100, 700, 190, 760)]))
                now = step(pc, state, run, rnd.choice(["remove", "remove", "remove", "fill", "select"]))
                seen.add(now)
                if now not in SAID:
                    wrong.add(("no such step", now))
                if now and (not pc["connected"] or pc["waiting"] or (pc["chrome"] or {}).get("dialog")):
                    wrong.add(("over PhotoCraft's own question", now))
                if now and f"{task['key']}.{now}" not in setup_words.S:
                    wrong.add(("without words", now))
                runs = state["state"] == "running" and state["kind"] != "select"  # + More runs while results wait
                if state["variations"] and not runs and now not in ("", "keep", "closed", "other_picture"):
                    wrong.add(("over results", now))
                if run.kept and now:
                    wrong.add(("goes on after the end", now))
                if now in first_lesson.PAINTING and runs:
                    wrong.add(("asks to paint while something runs", now))
        self.assertEqual(wrong, set())
        self.assertEqual(set(SAID) - seen, set(), "a step nothing leads to")

    def test_every_step_has_its_words_and_something_to_press(self):
        for task in THERE.tasks:
            for key in SAID[1:]:
                view = setup_view.screen(f"{task['key']}.{key}", {})
                self.assertTrue(view.lines and view.title, key)
                self.assertTrue(key == "working" or view.main or view.more, key)

    def test_led_says_whose_removal_it_is(self):
        lesson = {"sky": "going"}
        self.assertTrue(first_lesson.led(lesson, GOOD))
        for state, selection in (({"sky": "done"}, GOOD), (lesson, around(PERSON["box"])), (lesson, None), ({}, GOOD)):
            self.assertFalse(first_lesson.led(state, selection))


class TheView(unittest.TestCase):
    """``best_view``: once PhotoCraft shows it, the thing lies free, and what a brush paints around it. Roodini's own layout puts the bars
    and the card where they come to lie then."""

    WINDOWS = {"small laptop": (1366, 728), "laptop": (1536, 824), "tablet": (1440, 900), "full HD": (1920, 1040), "large": (2560, 1400), "small": (1100, 700)}
    OWN = (303, 36)  # PhotoCraft's own task bar

    def setUp(self):
        self.addCleanup(setattr, scale, "SCALE", scale.SCALE)
        scale.SCALE = 1.0

    def place(self, window, factor=1.0, interface=1.0):
        """A window of this size on a screen at ``factor``, with Roodini's own size on top of it."""
        scale.SCALE = factor * interface
        self.bounds, self.canvas = [tuple(round(n * factor) for n in box) for box in ((0, 0, *window), (42, 94, window[0] - 332, window[1] - 24))]
        self.insets, self.own = canvas_layout.insets_for(self.bounds, self.canvas), tuple(round(n * factor) for n in self.OWN)
        compact = self.bounds[2] < px(canvas_strip.NARROW) or self.bounds[3] < px(canvas_strip.LOW)
        self.sizes = {"operations": px((305, 54) if compact else (666, 54)), "engine": px((234, 48)), "remove": px((401, 102) if compact else (666, 116))}
        at = canvas_layout.positions(self.bounds, self.sizes, {}, insets=self.insets)
        card = canvas_layout.corner(self.bounds, px(first_lesson.CARD), "panel:guide", {}, self.sizes, at, self.canvas, [])
        self.card = canvas_layout._box(card, px(first_lesson.CARD)) if card else ()

    def view(self, task):
        return best_view(self.bounds, self.canvas, self.sizes, {}, self.own, task, THERE.size, self.card)

    def on_screen(self, view, box):
        return first_lesson._on_canvas(view, self.canvas, (box[0], box[1], box[0] + box[2], box[1] + box[3]))

    def strip(self, view):
        """PhotoCraft's own bar, below the picture or at the canvas's lower edge."""
        left, _top, right, foot = self.on_screen(view, (0, 0, *THERE.size))
        top = min(foot + px(first_lesson.TASK_BAR), self.canvas[3] - self.own[1] - 2)
        return tuple(round(n) for n in ((left + right - self.own[0]) / 2, top, (left + right + self.own[0]) / 2, top + self.own[1]))

    def settled(self, view, task, results=False):
        """Everything of Roodini's: the bars, or the card of the results in their place."""
        sizes = {"results": px(first_lesson.RESULTS)} if results else self.sizes
        spot = tuple(round(n) for n in self.on_screen(view, around(task["box"], task["brush"] / 2 + 38)))  # the soft edge of a removal
        points = canvas_layout.positions(self.bounds, sizes, {}, insets=self.insets, spot=spot if results else None,
                                         row=canvas_layout.row_size(self.sizes))
        return [canvas_layout._box(points[n], sizes[n]) for n in points]

    def check(self, task):
        view = self.view(task)
        self.assertIsNotNone(view)
        left, top, right, bottom = thing = self.on_screen(view, around(task["box"], task["brush"] / 2))
        self.assertTrue(self.canvas[0] <= left and self.canvas[1] <= top and right <= self.canvas[2] and bottom <= self.canvas[3], thing)
        for lies in (*self.settled(view, task), *([self.card] if self.card else [])):
            self.assertFalse(left < lies[2] and lies[0] < right and top < lies[3] and lies[1] < bottom, lies)
        self.assertGreaterEqual(view["zoom"] * max(task["box"][2:]), px(first_lesson.LEAST) - 1)
        return view, thing

    def test_the_thing_lies_free(self):
        for factor in (1.0, 1.25, 1.5, 2.0):
            for name, window in self.WINDOWS.items():
                for task in THERE.tasks:
                    with self.subTest(name, screen=factor, task=task["key"]):
                        self.place(window, factor)
                        view, thing = self.check(task)
                        if name != "small":
                            results = self.settled(view, task, results=True)
                            self.assertGreater(min(box[1] for box in results), thing[3], "the results come below it, and nothing jumps to the other edge")

    def test_with_roodini_made_larger(self):
        """Settings, Interface size: the window stays, and the bars take more of it."""
        for size, names in ((1.25, self.WINDOWS), (1.5, ("laptop", "tablet", "full HD", "large")), (2.0, ("full HD", "large"))):
            for name in names:
                for task in THERE.tasks:
                    with self.subTest(name, interface=size, task=task["key"]):
                        self.place(self.WINDOWS[name], interface=size)
                        self.check(task)

    def test_photocrafts_own_bar_finds_room_above_ours(self):
        """A small laptop. The largest picture that has the person free would have that bar under Roodini's: it is made a little smaller,
        and nothing lies over anything."""
        self.place(self.WINDOWS["small laptop"])
        points = canvas_layout.positions(self.bounds, self.sizes, {}, insets=self.insets)
        bars = [canvas_layout._box(points[n], self.sizes[n]) for n in points]
        view = view_for(self.canvas, bars, PERSON["box"], THERE.size, self.card, PERSON["brush"] / 2)
        self.assertFalse(canvas_layout._clear(self.strip(view), bars, 0))
        ours = self.check(PERSON)[0]
        self.assertTrue(canvas_layout._clear(self.strip(ours), bars, 0))
        self.assertLess(ours["zoom"], view["zoom"])

    def test_without_that_bar(self):
        """An artist has switched it off: the picture stays as large as it can."""
        self.place(self.WINDOWS["small laptop"])
        own, self.own = self.own, (0, 0)
        without = self.view(PERSON)
        self.own = own
        self.assertGreater(without["zoom"], self.view(PERSON)["zoom"])

    def test_the_card_stays_where_it_is_when_the_results_come(self):
        """The changed spot is a little larger than what was painted, and the card keeps its distance from it."""
        self.place(self.WINDOWS["full HD"])
        left, *_rest = self.on_screen(self.view(SKY), around(SKY["box"], SKY["brush"] / 2))
        self.assertGreaterEqual(left - self.card[2], px(canvas_layout.SPOT_PAD) + px(canvas_layout.GAP))

    def test_the_whole_picture_where_it_has_room(self):
        canvas = (0, 0, 1900, 1000)
        view = view_for(canvas, [], (700, 400, 100, 200), THERE.size, ())
        self.assertEqual(view, {"zoom": round(1000 / 1024, 4), "center": [768.0, 512.0]})

    def test_a_tiny_window_has_no_view(self):
        self.assertIsNone(view_for((0, 0, 80, 60), [], SKY["box"], THERE.size, ()))
        self.assertIsNone(view_for((0, 0, 900, 700), [(0, 0, 900, 700)], SKY["box"], THERE.size, ()))
        self.place((620, 420))
        self.assertIsNone(self.view(PERSON))


class Clock:
    """Time that only passes while somebody waits. It takes the place of the module ``time``."""

    strftime, localtime = staticmethod(time.strftime), staticmethod(time.localtime)

    def __init__(self):
        self.now, self.began = 1000.0, time.time()

    def monotonic(self):
        return self.now

    def time(self):
        return self.began + self.now

    def sleep(self, seconds):
        self.now += seconds
        time.sleep(0.0005)  # the other thread's turn


class Editor:
    """PhotoCraft, as far as the lesson speaks to it. Its commands fail as the real ones do."""

    def __init__(self):
        self.tabs, self.active, self.tool, self.brush = [], None, "Move", 200.0
        self.view, self.dialog, self.refuses, self.log = None, False, set(), []
        self.transforms, self.says = False, {}  # a transform, of which its menus tell; what else it tells of itself

    def tab(self, name, path="", size=(4000, 3000), history=("Open",), selection=None):
        self.tabs.append({"name": name, "path": path, "width": size[0], "height": size[1], "history": list(history), "selection": selection})
        self.active = len(self.tabs) - 1
        return self.tabs[-1]

    @property
    def front(self):
        return self.tabs[self.active] if self.active is not None else None

    def rows(self):
        return [{"index": i, **{k: t[k] for k in ("name", "path", "width", "height")}} for i, t in enumerate(self.tabs)]

    def snapshot(self):
        front = self.front
        return {"connected": True, "document": {**self.rows()[self.active], "mode": "rgb"} if front else None, "tabs": tuple(self.rows()), "tool": self.tool,
                "selection": front and front["selection"], "documentKey": f"doc{self.active}" if front else "", "chrome": {"dialog": self.dialog},
                "selectionKey": str(front["selection"]) if front and front["selection"] else ""}

    def run(self, command, **p):
        self.log.append((command, p))
        if self.dialog or command in self.refuses:
            raise ControlError("command is unavailable while a modal dialog is open")
        if command == "document.activate":
            self.active = p["document"]
        elif command == "document.inspect":
            tab = self.tabs[p.get("document", self.active)]
            return {"history": list(tab["history"]), "hasSelection": bool(tab["selection"])}
        elif command == "file.close":
            del self.tabs[p["document"]]
            self.active = None if not self.tabs else min(self.active - (p["document"] < self.active), len(self.tabs) - 1)
        elif command == "select.deselect":
            if not self.front["selection"]:
                raise ControlError("no selection")
            self.front["selection"] = None
            self.front["history"].append("Deselect")
        elif command == "select.brush":
            half, (xs, ys) = p["size"] / 2, zip(*p["points"], strict=True)
            now, old = [min(xs) - half, min(ys) - half, max(xs) + half, max(ys) + half], self.front["selection"]
            if old:
                now = [min(now[0], old[0]), min(now[1], old[1]), max(now[2], old[0] + old[2]), max(now[3], old[1] + old[3])]
            self.front["selection"] = [round(now[0]), round(now[1]), round(now[2] - now[0]), round(now[3] - now[1])]
            self.front["history"].append("Selection Brush")
        return {}

    def call(self, method, **p):
        self.log.append((method, p))
        if method == "ui.inspect":
            front = self.front and {**self.front, "hasSelection": bool(self.front["selection"])}
            return {"document": front, "session": {"active": self.active, "documents": self.rows()}, "selectionBrush": {"size": self.brush},
                    "tool": self.tool, **self.says}
        if method == "ui.menu.list":
            at_rest = self.front is not None and not self.transforms
            return [{"id": "file", "items": [{"id": "file.export.shareJpg", "enabled": at_rest}, {"id": "edit.freeTransformCopy", "enabled": False}]}]
        if self.dialog:
            raise ControlError("command is unavailable while a modal dialog is open")
        if "selectionBrush" in p:
            self.brush = p["selectionBrush"].get("size", self.brush)
        if "zoom" in p:
            self.view = p
        return {}


class Lent:
    def __init__(self, editor):
        self.editor, self.use, self.own = editor, "", "Move"

    @property
    def theirs(self):
        return {"tool": self.own} if self.use else {}

    def take(self, use):
        if self.editor.dialog:
            raise ControlError("command is unavailable while a modal dialog is open")
        self.own, self.use, self.editor.tool = self.editor.tool if not self.use else self.own, use, "SelectionBrush"

    def want(self, use):
        if not use and self.use:
            if self.editor.tool == "SelectionBrush":
                self.editor.tool = self.own
            self.use = ""


class AtWork(unittest.TestCase):
    """``Lesson`` itself, with its thread, on the made-up PhotoCraft."""

    def setUp(self):
        self.clock, self.editor, self.calls, self.later = Clock(), Editor(), [], []
        for what in (patch.object(first_lesson, "time", self.clock), patch.object(first_lesson.canvas_actions, "run_editor", self.run_editor)):
            what.start()
            self.addCleanup(what.stop)
        editor, self.down = self.editor, False
        self.job = {"serial": 0, "state": "idle"}
        opened = Mock(side_effect=self.open_sample)
        self.bridge = SimpleNamespace(session=lambda: {"active": editor.active, "documents": editor.rows()}, documents=editor.rows, open_sample=opened, open_photo=Mock(side_effect=self.open_photo),
                                      _at_once=lambda decide: right_tab.at_once(editor, decide), close_tab=lambda row: PhotoCraftBridge.close_tab(self.bridge, row))
        self.service = SimpleNamespace(client=editor, bridge=self.bridge, lent=Lent(editor), _operation_lock=threading.Lock(), layers=[], busy=lambda: self.job["state"] == "running",
                                       state=SimpleNamespace(snapshot=lambda: dict(self.job)), app=SimpleNamespace(log=Mock()))
        self.bar = SimpleNamespace(service=self.service, watcher=SimpleNamespace(snapshot=editor.snapshot, look_soon=lambda: None, looks_since=lambda _began: [editor.snapshot()]), tether=SimpleNamespace(down=lambda *_k: self.down),
                                   call_soon=lambda fn, *a: self.calls.append((fn, a)), root=SimpleNamespace(after=lambda ms, fn: self.later.append((self.clock.now + ms / 1000, fn))),
                                   go=SimpleNamespace(disabled=False), remove_scene=AUTO, model_choice=SimpleNamespace(get=lambda: "RORem"), tab=SimpleNamespace(get=lambda: self.ws.mode), prefs={}, _save_prefs=Mock())
        self.ws = SimpleNamespace(bar=self.bar, mode="remove", width=1920, height=1080, pending=False, main=None, guide=None, told=None, last_layout=None, sync=lambda: None, toast=None,
                                  notice=Mock(side_effect=lambda text, **_k: setattr(self.ws, "toast", text)), _drop=lambda slot: setattr(self.ws, slot, None),
                                  navigate=self.navigate, open_tool=self.navigate, _method=Mock(side_effect=lambda m: setattr(self.bar, "remove_scene", m)), _remove_picked=Mock(),
                                  not_now=lambda: "Wait for the current operation to finish." if self.job["state"] == "running" else "")
        self.setup = SimpleNamespace(wish=SimpleNamespace(made=1.0, lesson={}), opened=False, act=Mock(), open=Mock(), lesson=self.note)
        self.lesson = Lesson(self.ws, self.setup)
        framed = patch.object(self.lesson, "_view", side_effect=lambda task: ((self.ws.width, self.ws.height, scale.SCALE), {"zoom": 1.0, "center": [1, 2]}))
        self.framed = framed.start()
        self.addCleanup(framed.stop)

    def note(self, task, state):
        self.setup.wish.lesson[task] = state

    def navigate(self, mode):
        self.ws.mode = mode
        return True

    def run_editor(self, service, action, _key, **_more):
        service.lent.take(action)

    def open_sample(self, _picture, name, *, fresh=False):
        self.editor.tab(f"{name} 2.png" if fresh else f"{name}.png", size=THERE.size)

    def open_photo(self, path, lock):
        with lock:
            self.editor.tab(path.name)

    def settle(self, seconds=0.0):
        """Everything that was begun is over, and so many seconds have passed for the ones who wait."""
        end, limit = self.clock.now + seconds, time.monotonic() + 10
        while True:
            self.assertLess(time.monotonic(), limit, "it never ends")
            while self.calls:
                fn, args = self.calls.pop(0)
                fn(*args)
            due = [x for x in self.later if x[0] <= self.clock.now]
            self.later = [x for x in self.later if x[0] > self.clock.now]
            for _at, fn in due:
                fn()
            if not self.lesson.busy and not self.calls and not due:
                if self.clock.now >= end:
                    return
                self.clock.now += 0.05
            time.sleep(0.001)

    def look(self, seconds=0.0):
        """The card's words, once ``seconds`` have passed; looked at as often as the layout does."""
        end, said = self.clock.now + seconds, ""
        while True:
            said = self.lesson.look(self.editor.snapshot(), dict(self.job))
            self.settle()
            if self.clock.now >= end:
                return said
            self.clock.now += 0.25

    def begin(self, task="sky"):
        self.lesson.open(task)
        self.settle()
        return self.look()

    def paint(self, selection):
        self.editor.front["selection"] = list(selection)
        self.editor.front["history"].append("Selection Brush")

    def remove(self, serial=1, ended="kept", bounds=GOOD):
        """The green button, its result, and what the person does with it."""
        self.job = job(serial, "running")
        self.service.lent.want("")  # Workspace._follow_brush
        working = self.look()
        self.job = job(serial, variations=["a"])
        self.editor.front["history"].append("Duplicate Layer")
        waiting = self.look()
        self.job = job(serial, ended=ended)
        if ended == "discarded":
            self.editor.front["history"].pop()
        return working, waiting, self.look()

    # ---- the way it is meant

    def test_the_balloon_from_the_first_word_to_the_last(self):
        self.assertEqual(self.begin(), "sky.paint")
        self.assertEqual((self.editor.front["name"], self.editor.tool, self.editor.brush), ("Beach walk.png", "SelectionBrush", SKY["brush"]))
        self.assertEqual((self.editor.view, self.setup.wish.lesson), ({"zoom": 1.0, "center": [1, 2]}, {"sky": "going"}))
        self.assertEqual(self.lesson.points(), ("add", False))
        self.paint(GOOD)
        self.assertEqual(self.look(), "sky.paint", "a hand that is still painting is not interrupted")
        self.assertEqual(self.look(0.5), "sky.press")
        self.assertEqual(self.lesson.points(), ("go", False))
        self.assertEqual(self.remove(), ("sky.working", "sky.keep", ""))
        self.settle()
        self.assertEqual((self.setup.wish.lesson, self.editor.front["selection"], self.lesson.points()), ({"sky": "done"}, None, ("", False)))
        self.bridge.open_photo.assert_not_called()

    def test_the_person_goes_on_in_the_same_picture(self):
        self.begin()
        self.paint(GOOD)
        self.look(0.5)
        self.remove()
        self.settle()
        self.assertEqual(self.begin("person"), "person.paint")
        self.assertEqual(([t["name"] for t in self.editor.tabs], self.editor.brush), (["Beach walk.png"], PERSON["brush"]))
        self.paint(around(PERSON["box"]))
        self.assertEqual(self.look(0.5), "person.press")

    def test_what_is_still_selected_from_the_balloon_is_let_go(self):
        self.begin()
        self.paint(GOOD)
        self.look(0.5)
        self.remove()
        self.settle()
        self.paint(GOOD)  # she has undone the Keep: the balloon is selected again
        self.assertEqual(self.begin("person"), "person.paint")
        self.paint(around(PERSON["box"]))  # painted already while she waited for the AI: that is hers, and right
        self.lesson.run = None
        self.assertEqual(self.begin("person"), "person.press")

    def test_the_words_wait_until_the_hand_has_let_go(self):
        self.begin()
        self.down = True
        self.paint(HEART)
        self.assertEqual(self.look(3.0), "sky.paint")
        self.down = False
        self.assertEqual(self.look(0.0), "sky.more")

    def test_press_the_green_button_is_said_when_it_is_green(self):
        self.begin()
        self.bar.go.disabled = True
        self.paint(GOOD)
        self.assertEqual(self.look(1.0), "sky.paint")
        self.bar.go.disabled = False
        self.assertEqual(self.look(), "sky.press")
        self.lesson.restart()
        self.settle()
        self.assertEqual(self.look(0.5), "sky.paint")
        self.bar.go.disabled = True
        self.paint(GOOD)
        self.assertEqual(self.look(2.0), "sky.press", "one that stays grey says itself why")

    # ---- Show me

    def test_show_me_does_every_step(self):
        self.begin()
        self.lesson.show_me("paint")
        self.assertEqual(self.lesson.points(), ("add", True))
        self.assertFalse([c for c in self.editor.log if c[0] == "select.brush"], "first the button shines")
        self.settle(first_lesson.SHINE)
        self.assertEqual(self.look(0.5), "sky.press")
        self.assertGreaterEqual(covered(self.editor.front["selection"], SKY["box"])[0], 1.0)
        self.lesson.show_me("press")
        self.assertEqual(self.lesson.points(), ("go", True))
        self.ws._remove_picked.assert_not_called()
        self.settle(first_lesson.SHINE)
        self.ws._remove_picked.assert_called_once_with()
        self.job = job(variations=["a"])
        self.assertEqual(self.look(), "sky.keep")
        self.ws.main = SimpleNamespace(results=SimpleNamespace(act=Mock()))
        self.lesson.show_me("keep")
        self.settle(first_lesson.SHINE)
        self.ws.main.results.act.assert_called_once_with("selected")

    def test_show_me_works_with_a_method_that_is_not_here(self):
        """She has looked into the menu and chosen another one: Remove stays grey with it."""
        self.begin()
        self.paint(GOOD)
        self.look(0.5)
        self.bar.remove_scene = "RORem"
        self.lesson.show_me("press")
        self.settle(first_lesson.SHINE)
        self.assertEqual(self.bar.remove_scene, AUTO)
        self.ws._remove_picked.assert_called_once_with()

    def test_show_me_does_nothing_twice(self):
        """She presses the button herself while it shines, or presses Show me again."""
        self.begin()
        self.paint(GOOD)
        self.look(0.5)
        self.lesson.show_me("press")
        self.lesson.show_me("press")
        self.job = job(state="running")
        self.look()
        self.settle(first_lesson.SHINE + 0.2)
        self.ws._remove_picked.assert_not_called()
        self.job = job()
        self.look(0.5)
        self.lesson.show_me("press")
        self.settle(0.3)
        self.lesson.show_me("press")
        self.settle(3.0)
        self.ws._remove_picked.assert_called_once_with()

    def test_show_me_goes_on_from_what_she_has_painted(self):
        """She begins to paint while the brush shines. It is still the same step, so the rest is painted for her."""
        self.begin()
        self.lesson.show_me("paint")
        self.paint(HEART)
        self.assertEqual((self.look(0.6), self.lesson._now), ("sky.paint", "more"))
        self.settle(first_lesson.SHINE)
        self.assertEqual(self.look(0.5), "sky.press")

    def test_show_me_after_a_stroke_beside_it(self):
        self.begin()
        self.paint([900, 300, 60, 60])
        self.assertEqual(self.look(0.5), "sky.beside")
        self.lesson.show_me("beside")
        self.settle(first_lesson.SHINE)
        self.assertEqual(self.look(0.5), "sky.press")
        self.assertLess(self.editor.front["selection"][0] + self.editor.front["selection"][2], 600, "the balloon alone")

    def test_show_me_brings_a_thing_back_that_was_lost(self):
        """She has scrolled away from it. Painted out of sight, "Good" would be said to nobody."""
        self.begin()
        for seen, framed in ((True, 1), (None, 1), (False, 2)):
            with self.subTest(seen), patch.object(self.lesson, "_in_sight", return_value=seen):
                self.lesson.show_me("paint")
                self.settle(first_lesson.SHINE)
                self.assertEqual((self.look(0.5), self.framed.call_count), ("sky.press", framed))
                self.lesson.restart()
                self.settle()
                self.look(0.5)

    def test_an_older_photocraft_has_no_brush_to_command(self):
        self.editor.refuses = {"select.brush"}
        self.bridge._open, self.bridge._close = Mock(return_value=(7, 1)), Mock()

        def load(command, **p):
            if command == "select.loadSelection":
                self.paint(GOOD)
            return Editor.run(self.editor, command, **p)

        self.begin()
        with patch.object(self.editor, "run", load):
            self.lesson.show_me("paint")
            self.settle(first_lesson.SHINE)
        self.assertEqual(self.look(0.5), "sky.press")
        guide, kind = self.bridge._open.call_args.args
        self.assertEqual((guide.size, kind, guide.getchannel("A").getpixel((389, 160)), guide.getchannel("A").getpixel((900, 600))), (THERE.size, "mask", 255, 0))
        self.bridge._close.assert_called_once_with(7)

    def test_an_older_photocraft_whose_menus_say_nothing(self):
        """Then nobody knows of a transform, and the lesson begins as it always did."""
        self.editor.tab("Portrait.psd", "Pictures/Portrait.psd")
        for menus in ([], ControlError("unknown method: ui.menu.list")):
            with self.subTest(menus), patch.object(self.editor, "call", lambda method, menus=menus, **p: self.menus(menus) if method == "ui.menu.list" else Editor.call(self.editor, method, **p)):
                self.assertEqual(self.begin(), "sky.paint")
                self.lesson.skip()
                self.settle()

    @staticmethod
    def menus(answer):
        if isinstance(answer, Exception):
            raise answer
        return answer

    # ---- whatever she does instead

    def test_skip_brings_her_own_picture_back(self):
        """An artist with a picture open. Nobody has touched the sample, so it goes too."""
        self.editor.tab("Portrait.psd", "Pictures/Portrait.psd")
        self.editor.tool, self.bar.remove_scene = "Lasso", "RORem"
        self.begin()
        self.assertEqual((self.editor.front["name"], self.bar.remove_scene, self.editor.brush), ("Beach walk.png", AUTO, SKY["brush"]))
        self.lesson.skip()
        self.assertTrue(self.lesson.leaving, "no card flashes up on the way")
        self.settle()
        self.assertFalse(self.lesson.leaving)
        self.assertEqual(([t["name"] for t in self.editor.tabs], self.editor.tool, self.editor.brush, self.bar.remove_scene, self.setup.wish.lesson),
                         (["Portrait.psd"], "Lasso", 200.0, "RORem", {"sky": "skipped", "person": "skipped"}))

    def test_skip_leaves_the_brush_where_there_is_a_photo_to_paint_in(self):
        """Somebody who has learned to paint, and presses Skip in or before a photo of her own: with Move, PhotoCraft's first tool, the next
        stroke would drag it. The brush suits that photo then."""
        for how in ("open before the lesson", "opened in the middle of it"):
            with self.subTest(how):
                self.editor.tabs[:], self.editor.active, self.editor.tool, self.editor.brush = [], None, "Move", 200.0
                self.service.lent.use, self.setup.wish.lesson = "", {}
                if how == "open before the lesson":
                    self.editor.tab("Biscuit.jpg", "Pictures/Biscuit.jpg")
                self.begin()
                if how != "open before the lesson":
                    self.editor.tab("Biscuit.jpg", "Pictures/Biscuit.jpg")
                    self.assertEqual(self.look(), "sky.other_picture")
                self.lesson.skip()
                self.settle()
                self.look(1.0)
                self.assertEqual(([t["name"] for t in self.editor.tabs], self.editor.tool, self.editor.brush), (["Biscuit.jpg"], "SelectionBrush", 180))
                self.assertEqual(self.bar.prefs, {"canvasBrushSize": 180})  # no size of her own: another photo gets another one
                self.job = job(self.job["serial"] + 1, "running")
                self.service.lent.want("")  # as before every run
                self.look()
                self.job = {**self.job, "state": "done", "ended": "discarded"}
                self.look(1.0)
                self.assertEqual(self.editor.tool, "SelectionBrush", "also after a run")

    def test_skip_does_not_lead_away_from_her_photo(self):
        """Two photos were opened, one before the lesson and one in the middle of it: she stays in the second."""
        self.editor.tab("Portrait.psd", "Pictures/Portrait.psd")
        self.begin()
        self.editor.tab("Biscuit.jpg", "Pictures/Biscuit.jpg")
        self.lesson.skip()
        self.settle()
        self.assertEqual(([t["name"] for t in self.editor.tabs], self.editor.front["name"], self.lesson.leaving), (["Portrait.psd", "Biscuit.jpg"], "Biscuit.jpg", False))

    def test_a_photo_that_is_dragged_in_after_skip(self):
        """She does not press the card's button. It is her first photo all the same: the same words, and the brush."""
        for tool, mode, painted in (("Move", "remove", True), ("Lasso", "remove", False), ("Move", "fill", False)):
            with self.subTest(tool=tool, mode=mode):
                self.editor.tabs[:], self.editor.active, self.editor.tool, self.editor.brush = [], None, "Move", 200.0
                self.service.lent.use, self.setup.wish.lesson, self.ws.told, self.ws.mode = "", {}, None, "remove"
                self.begin()
                self.lesson.skip()
                self.settle()
                self.look(1.0)
                self.editor.tool, self.ws.mode = tool, mode
                self.editor.tab("Biscuit.jpg", "Pictures/Biscuit.jpg")
                self.look(1.0)
                self.assertEqual((self.editor.tool, self.editor.brush, bool(self.ws.told)), ("SelectionBrush", 180, True) if painted else (tool, 200.0, False))
                self.ws.told = None
                self.editor.tab("Another.jpg", "Pictures/Another.jpg")
                self.look(1.0)
                self.assertIsNone(self.ws.told, "once")

    def test_a_photo_that_is_dragged_in_on_the_next_evening(self):
        """She skipped the lesson, closed PhotoCraft and came back: the card asks for a photo of hers again, and the one she dragged in got
        PhotoCraft's Move tool."""
        for lesson, painted in (({"sky": "skipped", "person": "skipped"}, True), ({"sky": "done", "person": "done"}, True), ({"sky": "done"}, True),
                                ({}, False), ({"sky": "going"}, False), ({"sky": "skipped", "own": "skipped"}, False), ({"sky": "done", "own": "done"}, False)):
            with self.subTest(lesson):
                self.editor.tabs[:], self.editor.active, self.editor.tool, self.editor.brush = [], None, "Move", 200.0
                self.service.lent.use, self.setup.wish.lesson, self.ws.told = "", dict(lesson), None
                self.lesson = Lesson(self.ws, self.setup)
                self.look(1.0)
                self.editor.tab("Biscuit.jpg", "Pictures/Biscuit.jpg")
                self.look(1.0)
                self.assertEqual((self.editor.tool, self.editor.brush, bool(self.ws.told)), ("SelectionBrush", 180, True) if painted else ("Move", 200.0, False))
                self.ws.told = None
                self.editor.tab("Another.jpg", "Pictures/Another.jpg")
                self.look(1.0)
                self.assertIsNone(self.ws.told, "once")

    def test_skip_without_a_photo_or_with_another_tool_open_takes_the_brush_back(self):
        self.begin()
        self.lesson.skip()
        self.settle()
        self.assertEqual(self.editor.tool, "Move", "there is nothing of hers to paint in")
        self.setup.wish.lesson = {}
        self.editor.tab("Biscuit.jpg", "Pictures/Biscuit.jpg")
        self.begin()
        self.ws.mode = "fill"
        self.lesson.skip()
        self.settle()
        self.assertEqual(self.editor.tool, "Move")

    def test_so_does_skip_at_the_second_task(self):
        """The sample was in front when that began. Where she came from is still open."""
        self.editor.tab("Portrait.psd", "Pictures/Portrait.psd")
        self.begin()
        self.paint(GOOD)
        self.look(0.5)
        self.remove()
        self.settle()
        self.assertEqual(self.begin("person"), "person.paint")
        self.lesson.skip()
        self.settle()
        self.assertEqual([t["name"] for t in self.editor.tabs], ["Portrait.psd"])

    def waits(self, serial=1):
        """A removal of the balloon whose result waits."""
        self.paint(GOOD)
        self.look(0.5)
        self.job = job(serial, "running")
        self.look()
        self.editor.front["history"].append("Duplicate Layer")
        self.job, self.service.layers = job(serial, variations=["a"]), ["a"]
        return self.look()

    def is_over(self, ended, serial=1):
        if ended == "discarded":
            next(t for t in self.editor.tabs if first_lesson.is_sample(t))["history"].append("Delete Layer")
        self.job, self.service.layers = job(serial, ended=ended), []
        self.look()
        self.settle()

    def test_skip_while_the_result_waits(self):
        """Or while Roodini is still at it. The result is hers to keep or to throw away, there where it is. Then she is back where she came
        from: with the sample's results over her own picture no tool would work there."""
        for ended in ("discarded", "kept"):
            for early in (True, False):
                with self.subTest(ended, early=early):
                    self.editor.tabs[:], self.editor.active, self.job, self.service.layers = [], None, job(0, "idle"), []
                    self.editor.tab("Portrait.psd", "Pictures/Portrait.psd")
                    self.editor.tab("Another.psd", "Pictures/Another.psd")
                    self.editor.active = 0
                    self.begin()
                    if early:
                        self.paint(GOOD)
                        self.job = job(1, "running")
                        self.look(0.5)
                        self.lesson.skip()
                        self.look(1.0)
                        self.assertEqual(self.editor.front["name"], "Beach walk.png", "it is still at work there")
                        self.editor.front["history"].append("Duplicate Layer")
                        self.job, self.service.layers = job(1, variations=["a"]), ["a"]
                    else:
                        self.assertEqual(self.waits(), "sky.keep")
                        self.lesson.skip()
                    self.look()
                    self.settle(2.0)
                    self.assertEqual((self.editor.front["name"], self.lesson.leaving, self.setup.wish.lesson["sky"]), ("Beach walk.png", False, "skipped"))
                    leaving, tidy = [], self.lesson._tidy
                    with patch.object(self.lesson, "_tidy", lambda *a, leaving=leaving, tidy=tidy: (leaving.append(self.lesson.leaving), tidy(*a))):
                        self.is_over(ended)
                    self.assertEqual((leaving, self.lesson.leaving), ([True], False), "no card on the way")
                    self.assertEqual(([t["name"] for t in self.editor.tabs], self.editor.front["name"]), (["Portrait.psd", "Another.psd"], "Portrait.psd"))
                    self.ws.told = {"text": "You can bring it back until you run again.", "document": "Beach walk.png"}
                    self.look()
                    self.assertIsNone(self.ws.told, "that picture is closed")
                    self.ws.told = {"text": "You can bring it back until you run again.", "document": "Beach walk.png"}
                    self.begin()
                    self.look()
                    self.assertIsNotNone(self.ws.told, "and open again")
                    self.lesson.skip()
                    self.settle()

    def test_skip_while_it_waits_and_on_to_her_own_picture(self):
        """She has gone there by herself: nothing is brought to the front any more, and the sample goes once it is free."""
        self.editor.tab("Portrait.psd", "Pictures/Portrait.psd")
        self.editor.tab("Another.psd", "Pictures/Another.psd")
        self.begin()
        self.waits()
        self.lesson.skip()
        self.editor.run("document.activate", document=0)
        self.is_over("discarded")
        self.assertEqual(([t["name"] for t in self.editor.tabs], self.editor.front["name"]), (["Portrait.psd", "Another.psd"], "Portrait.psd"))

    def test_the_balloon_is_gone_after_a_skip_and_a_keep(self):
        """Show me a removal takes a fresh sample then, and the same one again after a Discard."""
        for ended, name in (("discarded", "Beach walk.png"), ("kept", "Beach walk 2.png")):
            with self.subTest(ended):
                self.begin()
                serial = self.job["serial"] + 1
                self.waits(serial)
                self.lesson.skip()
                self.is_over(ended, serial)
                self.lesson.demo()
                self.settle()
                self.assertEqual((self.look(), [t["name"] for t in self.editor.tabs]), ("sky.paint", [name]))
                self.lesson.skip()
                self.settle()

    def test_what_she_does_in_the_sample_herself_keeps_it(self):
        """A stroke of PhotoCraft's own brush before the Keep, or a removal of something else: hers, so the sample is not closed."""
        for hers in (["Brush Tool"], ["Duplicate Layer"], []):
            with self.subTest(hers):
                self.editor.tabs[:], self.editor.active, self.job = [], None, job(0, "idle")
                self.lesson = Lesson(self.ws, self.setup)
                self.lesson._view = lambda _task: ((1920, 1080, scale.SCALE), None)
                self.begin()
                self.editor.front["history"] += hers
                self.waits()
                self.is_over("kept")
                self.choose("photo.jpg")
                self.assertEqual([t["name"] for t in self.editor.tabs], ["Beach walk.png"] * bool(hers) + ["photo.jpg"])

    def test_the_card_does_not_speak_of_a_sample_that_is_going(self):
        """Roodini's looks at PhotoCraft are up to a second old. With one that still shows the sample, the next card would flash up."""
        self.editor.tab("Portrait.psd", "Pictures/Portrait.psd")
        self.begin()
        looks, shown = [], []

        def late():
            looks.append((self.clock.now, self.editor.snapshot()))
            return next(pc for at, pc in looks if at >= self.clock.now - 1.0)

        self.bar.watcher.snapshot = late
        self.ws.sync = lambda: shown.append((self.lesson.leaving, late()["document"]["name"]))
        late()
        self.lesson.skip()
        self.settle(2.0)
        self.assertEqual(shown[-1], (False, "Portrait.psd"))
        self.assertNotIn((False, "Beach walk.png"), shown)

    def test_a_sample_she_has_worked_on_stays_open(self):
        self.editor.tab("Portrait.psd", "Pictures/Portrait.psd")
        self.begin()
        self.editor.front["history"] += ["Selection Brush", "Brush Tool"]
        self.lesson.skip()
        self.settle()
        self.assertEqual(([t["name"] for t in self.editor.tabs], self.editor.front["name"]), (["Portrait.psd", "Beach walk.png"], "Portrait.psd"))

    def test_a_sample_that_is_still_open_is_found_again(self):
        """Behind a picture of hers, with nothing done in it yet: it comes to the front, and no second one is opened."""
        self.begin()
        self.lesson.skip()
        self.settle()
        self.editor.tab("Portrait.psd", "Pictures/Portrait.psd")
        self.lesson.demo()
        self.settle()
        self.assertEqual((self.look(), self.editor.front["name"], [t["name"] for t in self.editor.tabs]), ("sky.paint", "Beach walk.png", ["Beach walk.png", "Portrait.psd"]))
        self.assertEqual(self.bridge.open_sample.call_count, 1)

    def test_what_counts_as_the_lessons_own(self):
        """The History of the sample once a removal is over. Whatever does not fit is hers."""
        ours, first = "Duplicate Layer", ["Open"]
        for left, did, counts in ((first, [*first, ours], True), (first, [*first, ours, "Delete Layer"], True), (first, [*first, ours, "Delete Layers"], True),
                                  ([*first, ours, "Delete Layer"], [*first, ours, "Delete Layer", ours], True), (first, [*first, "Brush Tool", ours], False),
                                  (first, [*first, ours, "Brush Tool"], False), (first, [*first, ours, ours], False), (first, [*first, "Delete Layer"], False),
                                  ([*first, ours], [*first, "Brush Tool", ours], False), (first, first, True)):
            with self.subTest(left=left, did=did):
                self.editor.tabs[:] = []
                self.editor.tab("Beach walk.png", size=THERE.size, history=[did[0], "Selection Brush", *did[1:], "Deselect"])
                self.lesson._left = list(left)
                self.lesson._count_it_in()
                self.assertEqual((self.lesson._left == did, self.lesson._is_as_left(0)), (counts, counts))

    def test_her_tool_in_photocraft_is_hers(self):
        """She takes the Lasso herself: the brush is not pressed into her hand again, and the balloon can be selected with it."""
        self.begin()
        self.editor.tool = "Lasso"
        self.assertEqual(self.look(5.0), "sky.paint")
        self.assertEqual(self.editor.tool, "Lasso")
        self.paint(GOOD)
        self.assertEqual(self.look(0.5), "sky.press")

    def test_the_brush_is_there_again_when_a_result_was_thrown_away(self):
        self.begin()
        self.paint(GOOD)
        self.look(0.5)
        self.assertEqual(self.remove(ended="discarded"), ("sky.working", "sky.keep", "sky.press"))
        self.editor.front["selection"] = None
        self.assertEqual(self.look(1.0), "sky.again")
        self.assertEqual(self.editor.tool, "SelectionBrush")

    def test_and_when_she_comes_back_from_another_tool(self):
        self.begin()
        self.ws.mode = "fill"
        self.service.lent.want("")
        self.assertEqual((self.look(), self.editor.tool, self.lesson.points()[0]), ("sky.wrong_tool", "Move", ""))
        self.lesson.back_to_remove()
        self.assertEqual((self.look(0.5), self.editor.tool), ("sky.paint", "SelectionBrush"))

    def test_after_a_task_the_brush_stays_until_she_takes_another_tool(self):
        """PhotoCraft's own first tool is Move: with that one a beginner who has just learned to paint drags the picture about."""
        self.begin()
        self.paint(GOOD)
        self.look(0.5)
        self.remove()
        self.look(1.0)
        self.assertEqual(self.editor.tool, "SelectionBrush")
        self.job = job(2, "running")
        self.service.lent.want("")
        self.look(1.0)
        self.assertEqual(self.editor.tool, "Move", "nothing pink lies over a run or its results")
        self.job = job(2, ended="kept")
        self.look(1.0)
        self.assertEqual(self.editor.tool, "SelectionBrush")
        self.editor.tool = "Hand"
        self.look(first_lesson.TAKEN + 0.5)
        self.service.lent.want("")
        self.look(2.0)
        self.assertEqual(self.editor.tool, "Hand", "her own choice")

    def test_nor_where_the_next_photo_is_clicked(self):
        """He had clicked the last thing away and opened three photos: the brush came into the clicking and ended it."""
        from roodini_photocraft import next_step

        self.lesson._hand = True
        self.editor.tab("car.jpg")
        with patch.object(next_step, "clicks_next", return_value=True):
            self.look(1.0)
            self.assertEqual(self.service.lent.use, "")
        self.look(1.0)
        self.assertEqual(self.service.lent.use, "add")

    def test_after_a_task_the_brush_waits_for_its_moment(self):
        self.begin()
        self.paint(GOOD)
        self.look(0.5)
        self.remove()
        self.look(1.0)
        self.editor.front["selection"] = None
        for what, begins, ends in (("a question of PhotoCraft's", lambda: setattr(self.editor, "dialog", True), lambda: setattr(self.editor, "dialog", False)),
                                   ("a stroke", lambda: setattr(self, "down", True), lambda: setattr(self, "down", False)),
                                   ("another tool of Roodini's", lambda: setattr(self.ws, "mode", "fill"), lambda: setattr(self.ws, "mode", "remove")),
                                   ("a press that is under way", lambda: setattr(self.ws, "pending", True), lambda: setattr(self.ws, "pending", False)),
                                   ("results", lambda: setattr(self, "job", job(2, variations=["a"])), lambda: setattr(self, "job", job(2, ended="discarded")))):
            with self.subTest(what):
                self.service.lent.want("")
                begins()
                with patch.object(self.service.lent, "take", side_effect=AssertionError("not now")) as take:
                    self.look(3.0)
                take.assert_not_called()
                ends()
                self.look(1.0)
                self.assertEqual(self.editor.tool, "SelectionBrush")

    def test_nothing_is_asked_of_photocraft_while_her_hand_is_down(self):
        self.begin()
        self.service.lent.want("")  # as after a run
        self.ws.width, self.down = 1100, True
        self.look(3.0)
        self.assertEqual((self.editor.tool, self.framed.call_count), ("Move", 1))
        self.down = False
        self.look(1.0)
        self.assertEqual((self.editor.tool, self.framed.call_count), ("SelectionBrush", 2))

    def test_an_artist_who_only_watched_gets_the_tool_back(self):
        self.setup.wish.lesson["own"] = "skipped"
        self.editor.tool = "Lasso"
        self.begin()
        self.paint(GOOD)
        self.look(0.5)
        self.remove()
        self.look(3.0)
        self.assertEqual((self.editor.tool, self.editor.brush), ("Lasso", 200.0))

    def test_the_sample_is_opened_again(self):
        self.begin()
        self.editor.run("file.close", document=0)
        self.assertEqual((self.look(), self.lesson.points()), ("sky.closed", ("", False)))
        self.lesson.bring_sample()
        self.assertTrue(self.lesson.opening)
        self.settle()
        self.assertEqual((self.look(), [t["name"] for t in self.editor.tabs]), ("sky.paint", ["Beach walk.png"]))

    def test_the_sample_comes_to_the_front(self):
        self.begin()
        self.editor.tab("IMG_2031.JPG", "Pictures/IMG_2031.JPG")
        self.assertEqual(self.look(), "sky.other_picture")
        self.lesson.activate()
        self.settle()
        self.assertEqual(self.look(), "sky.paint")
        self.assertEqual(self.bridge.open_sample.call_count, 1, "never opened twice")

    def test_back_from_another_picture_the_balloon_is_brought_into_sight_again(self):
        """PhotoCraft puts a view right when a tab comes or goes: the balloon lay under the card that says to paint over it."""
        self.begin()
        self.editor.tab("IMG_2031.JPG", "Pictures/IMG_2031.JPG")
        self.look(1.0)
        self.assertEqual(self.framed.call_count, 1, "nothing is moved in her own picture")
        self.lesson.activate()
        self.settle()
        self.look(1.0)
        self.assertEqual(self.framed.call_count, 2)
        self.look(3.0)
        self.assertEqual(self.framed.call_count, 2, "once")

    def test_a_smaller_window(self):
        """The thing may lie under a card then. It is brought into sight again, but never while she paints."""
        self.begin()
        self.assertEqual(self.framed.call_count, 1)
        self.look(3.0)
        self.assertEqual(self.framed.call_count, 1, "set once, never while she looks at it")
        self.ws.width, self.ws.height = 1100, 700
        self.look(1.5)
        self.assertEqual(self.framed.call_count, 2)
        self.paint(HEART)
        self.look(1.0)
        self.ws.width = 1000
        self.look(2.0)
        self.assertEqual(self.framed.call_count, 2)

    # ---- what can be in the way

    def test_a_question_of_photocrafts_at_the_start(self):
        """Its dialog refuses the brush and the view, not the picture. Both come when it is answered."""
        self.lesson.open("sky")
        while self.bridge.open_sample.call_count == 0:
            time.sleep(0.001)
        self.editor.dialog = True
        self.settle()
        self.assertEqual((self.look(), self.editor.tool), ("", "Move"))
        self.editor.dialog = False
        self.assertEqual(self.look(1.0), "sky.paint")
        self.assertEqual((self.editor.tool, self.editor.view), ("SelectionBrush", {"zoom": 1.0, "center": [1, 2]}))

    def test_a_job_of_hers_that_begins_in_the_same_second(self):
        """Nothing is opened over it, and nothing of its selection goes. The task comes as soon as it may."""
        self.editor.tab("Portrait.psd", "Pictures/Portrait.psd", selection=[10, 10, 50, 50])
        for busy in ({"state": "running"}, {"variations": ["a"]}):
            with self.subTest(busy):
                self.job, self.service.layers = job(1, **busy), ["a"] if "variations" in busy else []
                self.assertEqual(self.begin(), "")
                self.assertEqual((self.lesson.run, self.lesson.opening, self.lesson.usable, "sky" in self.lesson.over, self.setup.wish.lesson),
                                 (None, False, True, False, {"sky": ""}))
                self.assertGreater(self.lesson.not_before, self.clock.now)
                self.setup.open.assert_not_called()  # nobody has asked for the card
                self.assertEqual((self.editor.front["name"], self.editor.front["selection"]), ("Portrait.psd", [10, 10, 50, 50]))
                self.bridge.open_sample.assert_not_called()
        self.job, self.service.layers = job(1), []
        self.assertEqual(self.begin(), "sky.paint")

    def test_a_removal_is_not_shown_over_a_job(self):
        """Pressed on a card that is just going, or a moment before the job: she reads why nothing opens."""
        self.job = job(1, "running")
        self.lesson.demo()
        self.assertEqual((self.ws.notice.call_count, self.lesson.run, self.setup.act.call_count), (1, None, 0))
        self.job = job(1)
        with self.service._operation_lock:
            self.lesson.demo()
            self.job = job(2, "running")
        self.settle()
        self.assertEqual((self.ws.notice.call_count, self.lesson.run, self.lesson.whole), (2, None, False))

    def test_a_transform_that_is_not_applied_yet(self):
        """With another picture in front PhotoCraft drops it (tried). She is told once, and the sample comes as soon as it is over."""
        self.editor.tab("Portrait.psd", "Pictures/Portrait.psd")
        self.editor.transforms = True
        for _ in range(2):
            self.assertEqual(self.begin(), "")
            self.assertEqual((self.lesson.run, self.lesson.usable, self.editor.front["name"]), (None, True, "Portrait.psd"))
        self.ws.notice.assert_called_once_with(first_lesson.UNFINISHED)
        self.editor.transforms = False
        self.assertEqual(self.begin(), "sky.paint")
        self.editor.active, self.editor.transforms = 0, True
        self.lesson.activate()
        self.settle()
        self.assertEqual((self.ws.notice.call_count, self.editor.front["name"]), (2, "Portrait.psd"), "every press gets its answer")

    def test_what_else_is_not_applied_yet(self):
        self.editor.tab("Portrait.psd", "Pictures/Portrait.psd")
        for says, begins in (({"perspectiveCrop": {"corners": 4}}, False), ({"camTransform": {"layer": 3}}, False), ({"distort": {"puppet": {"pins": 3}}}, False),
                             ({"distort": {"puppet": None, "perspective": None}}, True), ({"textEdit": {"text": "Hallo"}, "brushPicker": True}, True)):
            with self.subTest(says):
                self.editor.says = says
                self.assertEqual(self.begin(), "sky.paint" if begins else "")
                self.editor.says = {}
                if begins:
                    self.lesson.skip()
                    self.settle()

    def test_a_removal_that_cannot_be_shown_now(self):
        """An artist transforms something. They read what to end first, their card is there for the next press, and nothing comes over their
        work by itself afterwards."""
        self.editor.tab("Portrait.psd", "Pictures/Portrait.psd")
        for before, left in (({"sky": "done", "person": "skipped"}, {"sky": "done", "person": "skipped"}), (None, {"sky": "skipped", "person": "skipped"}),
                             ({"sky": "done"}, {"sky": "done", "person": ""})):
            with self.subTest(before):
                self.setup.wish = SimpleNamespace(made=1.0 if before is not None else 0.0, lesson=dict(before or {}))
                self.setup.open.reset_mock()
                self.ws.notice.reset_mock()
                self.editor.transforms = True
                self.lesson.demo()
                self.settle()
                self.assertEqual(self.ws.notice.call_count, 1, "every press gets its answer")
                self.assertEqual((self.ws.toast, self.lesson.whole, self.lesson.run, self.editor.front["name"]), (first_lesson.UNFINISHED, False, None, "Portrait.psd"))
                self.assertEqual((self.setup.wish.lesson, self.setup.open.call_count), (left, 1))
                self.assertEqual({t for t in ("sky", "person") if t in self.lesson.over}, {t for t, state in left.items() if state})
        self.editor.transforms = False
        self.lesson.demo()
        self.settle()
        self.assertEqual((self.look(), self.setup.open.call_count), ("sky.paint", 1))

    def test_a_job_that_has_begun_keeps_its_selection(self):
        self.begin()
        self.paint(GOOD)
        self.job = job(1, "running")
        self.lesson.restart()
        self.settle()
        self.assertEqual(self.editor.front["selection"], GOOD)

    def test_a_slow_photocraft(self):
        """Its first start, on an old laptop whose drive unpacks 60,000 files meanwhile: the sample shows eight seconds later."""
        shown, there = self.editor.snapshot, []

        def late():
            pc = shown()
            if pc["document"]:
                there.append(self.clock.now)
            return pc if there and self.clock.now - there[0] > 8 else {**pc, "document": None, "tabs": (), "selection": None, "documentKey": ""}

        self.bar.watcher.snapshot = late
        self.lesson.open("sky")
        self.settle()
        self.assertEqual((self.lesson.usable, self.look()), (True, "sky.paint"))

    def test_what_goes_wrong_on_tks_side_is_told_as_it_is(self):
        """And Tk's own loop goes on."""
        said = []
        self.lesson._do(lambda: self.lesson._on_ui(lambda: 1 / 0), lambda _answer, err: said.append(err))
        self.settle()
        self.assertIsInstance(said[0], ZeroDivisionError)

    def test_a_sample_that_cannot_be_opened(self):
        """Then there is no lesson, and the setup goes on without one. The next start tries again."""
        self.bridge.open_sample.side_effect = ControlError("app.open: no")
        self.assertEqual(self.begin(), "")
        self.assertEqual((self.lesson.usable, self.lesson.run, self.lesson.opening, self.setup.wish.lesson, "sky" in self.lesson.over), (False, None, False, {"sky": ""}, True))
        self.lesson.demo()
        self.assertIsNone(self.lesson.run)

    def test_a_photocraft_that_does_not_show_it(self):
        self.bridge.open_sample.side_effect = lambda *_a, **_k: None
        self.assertEqual(self.begin(), "")
        self.assertFalse(self.lesson.usable)

    def test_without_the_picture_there_is_no_lesson(self):
        with patch.object(first_lesson, "sample", return_value=None):
            lesson = Lesson(self.ws, self.setup)
            lesson.open("sky")
        self.assertEqual((lesson.usable, lesson.run), (False, None))

    # ---- on an evening that goes on later

    def test_an_unfinished_balloon_is_taken_up(self):
        self.lesson.take_up("sky")
        self.settle()
        self.assertEqual(self.look(), "sky.paint")

    def test_but_not_into_her_work(self):
        self.editor.tab("Portrait.psd", "Pictures/Portrait.psd")
        self.lesson.take_up("sky")
        self.settle()
        self.assertEqual((self.look(), [t["name"] for t in self.editor.tabs]), ("sky.closed", ["Portrait.psd"]))

    # ---- once more, from the start

    def test_show_me_a_removal(self):
        """In a fresh picture: the balloon has gone from the one that is open. An artist who came before the setup gets a wish for it."""
        self.begin()
        self.paint(GOOD)
        self.look(0.5)
        self.remove()
        self.settle()
        self.setup.wish.made = 0
        self.lesson.demo()
        self.setup.act.assert_called_once_with("now")
        self.assertTrue(self.lesson.whole)
        self.settle()
        self.assertEqual((self.look(), [t["name"] for t in self.editor.tabs]), ("sky.paint", ["Beach walk 2.png"]))
        self.lesson.skip()
        self.assertFalse(self.lesson.whole, "whoever skips does not want the person either")
        self.settle()
        self.lesson.demo()
        self.settle()
        self.assertEqual((self.look(), [t["name"] for t in self.editor.tabs]), ("sky.paint", ["Beach walk 2.png"]), "nothing was done in that one")
        self.paint(GOOD)
        self.look(0.5)
        self.remove(2)
        self.paint(around(PERSON["box"]))  # painted already, before the card asked for it
        self.settle()
        self.assertTrue(self.lesson.whole)
        self.assertEqual(self.begin("person"), "person.press")

    # ---- a photo of her own

    def choose(self, answer):
        asked = Mock(return_value=answer)
        with patch("tkinter.filedialog.askopenfilename", asked):
            self.lesson.own_photo()
        self.settle()
        return asked

    def test_a_photo_of_her_own(self):
        self.begin()
        self.paint(GOOD)
        self.look(0.5)
        self.remove()
        self.settle()
        with tempfile.TemporaryDirectory() as folder, patch.object(first_lesson.shell_links, "known_folder", return_value=Path(folder)):
            asked = self.choose("D:/Photos/IMG_2031.JPG")
            self.assertEqual(asked.call_args.kwargs["initialdir"], folder)
        self.bridge.open_photo.assert_called_once_with(Path("D:/Photos/IMG_2031.JPG"), self.service._operation_lock)
        self.assertEqual(([t["name"] for t in self.editor.tabs], self.editor.tool, self.editor.brush), (["IMG_2031.JPG"], "SelectionBrush", 180), "the sample is closed again")
        self.assertEqual((self.ws.told["text"], self.ws.told["document"]), (setup_words.OWN_FIRST, ""))
        self.look(3.0)
        self.assertEqual(self.editor.brush, 180, "only this once, and from then on it is hers")

    def test_a_photo_that_does_not_open(self):
        """It says which one. The next one opens, and that line goes: it was about the one before."""
        self.bridge.open_photo.side_effect = ControlError("app.open: unrecognized image format")
        self.choose("D:/Photos/letter.jpg")
        self.assertEqual(self.ws.toast, "PhotoCraft could not open letter.jpg. Please choose another photo.")
        self.bridge.open_photo.side_effect = self.open_photo
        self.choose("D:/Photos/IMG_1.JPG")
        self.assertEqual((self.editor.front["name"], self.ws.toast, self.ws.told["text"]), ("IMG_1.JPG", None, setup_words.OWN_FIRST))
        self.ws.notice("The AI is here.")
        self.choose("D:/Photos/IMG_2.JPG")
        self.assertEqual(self.ws.toast, "The AI is here.", "somebody else's")

    def test_a_photo_that_takes_its_time(self):
        """A large one on a slow stick, or one that first comes out of the cloud. A second press opens no second window, and the card says
        nothing: so a line does."""
        comes = threading.Event()

        def open_photo(path, _lock):
            comes.wait(10)
            self.editor.tab(path.name)

        self.bridge.open_photo.side_effect = open_photo
        with patch("tkinter.filedialog.askopenfilename", return_value="D:/Photos/IMG_1.JPG") as asked:
            self.lesson.own_photo()
            self.lesson.own_photo()
        self.assertEqual((asked.call_count, self.ws.toast), (1, None))
        (at, slow), = self.later
        self.assertEqual(round(at - self.clock.now, 1), first_lesson.SLOW)
        slow()
        self.assertEqual(self.ws.toast, "Opening IMG_1.JPG. A large photo takes a moment.")
        comes.set()
        self.settle()
        self.assertEqual((self.ws.toast, self.editor.front["name"]), (None, "IMG_1.JPG"))
        slow()
        self.assertIsNone(self.ws.toast, "it is there")

    def test_a_photo_does_not_cost_a_transform(self):
        self.editor.tab("Portrait.psd", "Pictures/Portrait.psd")
        self.editor.transforms = True
        self.choose("D:/Photos/IMG_1.JPG")
        self.assertEqual((self.editor.front["name"], self.ws.toast, self.lesson.choosing), ("Portrait.psd", first_lesson.UNFINISHED, False))
        self.bridge.open_photo.assert_not_called()

    def test_until_it_is_open_nothing_else_begins(self):
        for chosen, err in (("IMG_1.JPG", None), ("IMG_2.JPG", ControlError("no")), ("", None)):
            with self.subTest(chosen, err=err), patch("tkinter.filedialog.askopenfilename", return_value=chosen):
                self.bridge.open_photo.side_effect = err or (lambda path, _lock: self.editor.tab(path.name))
                self.lesson.own_photo()
                self.assertEqual(self.lesson.choosing, bool(chosen))
                self.settle()
                self.assertFalse(self.lesson.choosing)

    def test_cameras_write_their_names_in_capitals(self):
        """Windows does not mind. Elsewhere the file window would show an empty folder."""
        for system, capitals in (("win32", False), ("linux", True), ("darwin", True)):
            with self.subTest(system), patch.object(first_lesson.sys, "platform", system):
                kinds = self.choose("").call_args.kwargs["filetypes"][0][1].split()
                self.assertEqual(("*.jpg" in kinds, "*.JPG" in kinds, "*.HEIC" in kinds), (True, capitals, capitals))

    def test_the_brush_suits_every_photo(self):
        for size, brush in (((600, 400), 40), ((4032, 3024), 181), ((30000, 9000), 400)):
            self.bridge.open_photo.side_effect = lambda path, _lock, size=size: self.editor.tab(path.name, size=size)
            self.choose("photo.jpg")
            self.assertEqual(self.editor.brush, brush)

    def test_a_second_thing_does_not_take_the_first_one_along(self):
        """PhotoCraft's brush adds to what is selected. After a Keep in her photo nothing is, and the brush is back in her hand."""
        self.choose("photo.jpg")
        self.look()
        for serial, ended, left in ((1, "discarded", [10, 10, 50, 50]), (2, "kept", None), (3, "kept_all", None)):
            self.paint([10, 10, 50, 50])
            self.remove(serial, ended=ended)
            self.look(1.0)
            self.assertEqual((self.editor.front["selection"], self.editor.tool), (left, "SelectionBrush"), ended)
        self.assertEqual(self.editor.brush, 180)

    def test_what_she_has_painted_since_is_hers(self):
        self.choose("photo.jpg")
        self.look()
        self.paint([10, 10, 50, 50])
        self.job = job(1, variations=["a"])
        self.look()
        self.job, self.ws.pending = job(1, ended="kept"), True
        self.look()
        self.paint([300, 300, 40, 40])
        self.ws.pending = False
        self.look(1.0)
        self.assertEqual(self.editor.front["selection"], [300, 300, 40, 40])

    def test_nothing_in_it_is_touched(self):
        """Not even a selection that came with the file."""
        self.bridge.open_photo.side_effect = lambda path, _lock: self.editor.tab(path.name, selection=[1, 2, 30, 40])
        self.choose("photo.pcraft")
        self.assertEqual((self.editor.front["selection"], self.editor.front["history"]), ([1, 2, 30, 40], ["Open"]))

    def test_no_photo_chosen(self):
        self.choose("")
        self.bridge.open_photo.assert_not_called()
        self.assertFalse(self.lesson.choosing)

    def test_a_file_photocraft_cannot_read(self):
        self.bridge.open_photo.side_effect = ControlError("app.open: codec: unrecognized image format")
        self.choose("C:/Desktop/letter.jpg")
        self.ws.notice.assert_called_once_with("PhotoCraft could not open letter.jpg. Please choose another photo.")
        self.assertIsNone(self.ws.told)

    def test_the_sample_is_not_closed_while_its_result_waits(self):
        for busy in ("running", "waiting"):
            with self.subTest(busy):
                self.editor.tabs[:], self.editor.active = [], None
                self.begin()
                self.job, self.service.layers = job(1, "running" if busy == "running" else "done"), ["a"] if busy == "waiting" else []
                self.choose("photo.jpg")
                self.assertIn("Beach walk.png", [t["name"] for t in self.editor.tabs])
                self.job, self.service.layers = job(0, "idle"), []


class InSight(unittest.TestCase):
    """``Lesson._in_sight``: whether the thing lies free on the screen, for a window at (100, 50) on a screen at 100 and 150 %. There
    Roodini counts the screen's own pixels, or larger ones where it does not know the scale."""

    def said(self, zoom, center, *, ppp=1.0, larger=1.0, guide=None, view=True):
        window, canvas = (1440, 900), (42, 94, 1108, 876)
        client = 100, 50, 100 + round(window[0] * larger), 50 + round(window[1] * larger)
        shown = {"zoom": zoom * ppp, "center": center, "ppp": ppp, "canvas": canvas, "window": window} if view else None
        pc = {"view": shown, "chrome": {"canvas": canvas, "window": window}}
        ws = SimpleNamespace(guide=guide, said=None, strips={"remove": SimpleNamespace(point=(client[0] + 150, client[1] + round(700 * larger)), width=666, height=116)},
                             _canvas_area=lambda _pc: (canvas_layout.area_on_screen(pc["chrome"], client), []))
        ws.bar = SimpleNamespace(watcher=SimpleNamespace(snapshot=lambda: pc), service=None)
        with patch.object(first_lesson, "photocraft_on_screen", return_value=client):
            return Lesson(ws, None)._in_sight(SKY)

    def test_it(self):
        for ppp, larger in ((1.0, 1.0), (1.5, 1.5), (1.5, 1.0)):
            card = SimpleNamespace(point=(100 + round(300 * larger), 50 + round(200 * larger)), size=(322, 234))
            for what, seen, zoom, center, more in (
                    ("as it was opened", True, 0.694, (768, 512), {}), ("scrolled away", False, 0.694, (1500, 900), {}), ("its top is cut off", False, 0.694, (768, 720), {}),
                    ("beyond the left edge", False, 0.694, (1200, 512), {}), ("beyond the right edge", False, 0.694, (-360, 300), {}), ("beyond the lower edge", False, 0.694, (-200, -330), {}),
                    ("larger than the canvas", False, 6.0, (389, 240), {}), ("under a bar", False, 0.694, (600, -160), {}), ("under the card", False, 0.694, (768, 512), {"guide": card}),
                    ("nothing is known", None, 0.694, (768, 512), {"view": False})):
                with self.subTest(what, ppp=ppp, larger=larger):
                    self.assertIs(self.said(zoom, center, ppp=ppp, larger=larger, **more), seen)


class TheTabs(unittest.TestCase):
    """bridge.open_sample and open_photo: which picture is opened, found again or copied, and that nothing of hers is touched."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve() / "home"
        self.exchange = self.home / "exchange"
        self.tabs, self.active, self.opened = [], None, []
        client = SimpleNamespace(call=self.call, run=self.command)
        self.bridge = bridge_module.PhotoCraftBridge(client, self.exchange, self.home, read_root=self.home)

    def call(self, method, **p):
        if method == "app.open":
            path = Path(p["path"]) if Path(p["path"]).is_absolute() else self.home / p["path"]
            self.opened.append((p["path"], path.read_bytes()[:4] if path.is_file() else None))
            if not path.is_file():
                raise ControlError("app.open: I/O: not found")
            own = self.exchange in path.parents
            with Image.open(path) as im:
                size = im.size
            self.tabs.append({"index": len(self.tabs), "name": path.name, "path": None if own else str(path), "width": size[0], "height": size[1], "revision": 0})
            self.active = len(self.tabs) - 1
            return {"name": path.name, "path": p["path"], "warnings": []}
        return {"session": {"active": self.active, "documents": self.tabs}, "document": None}

    def command(self, command, **p):
        if command == "document.activate":
            self.active = p["document"]
        return {"active": self.active, "documents": self.tabs} if command.startswith("session") else {}

    def test_the_sample_once(self):
        self.assertEqual(self.bridge.open_sample(THERE.picture, THERE.name), 0)
        name, begins = self.opened[0]
        self.assertEqual((Path(name).name, begins, self.tabs[0]["path"]), ("Beach walk.png", b"\x89PNG", None))
        self.assertEqual(list(self.exchange.glob("*.png")), [], "nothing is left behind")
        self.tabs.append({"index": 1, "name": "IMG_1.JPG", "path": "x", "width": 9, "height": 9})
        self.active = 1
        self.assertEqual((self.bridge.open_sample(THERE.picture, THERE.name), self.active, len(self.opened)), (0, 0, 1))

    def test_another_one_beside_it(self):
        self.bridge.open_sample(THERE.picture, THERE.name)
        self.assertEqual(self.bridge.open_sample(THERE.picture, THERE.name, fresh=True), 1)
        self.assertEqual([t["name"] for t in self.tabs], ["Beach walk.png", "Beach walk 2.png"])
        self.assertTrue(all(first_lesson.is_sample(t) for t in self.tabs))

    def test_a_picture_of_hers_with_that_name_is_left_alone(self):
        self.tabs.append({"index": 0, "name": "Beach walk.png", "path": "Pictures/Beach walk.png", "width": 1536, "height": 1024})
        self.active = 0
        self.assertEqual(self.bridge.open_sample(THERE.picture, THERE.name), 1)
        self.assertEqual(self.tabs[1]["name"], "Beach walk 2.png")

    def test_a_photo_below_the_home_folder_is_opened_where_it_lies(self):
        photo = self.home / "Pictures" / "Zoë łódź.jpg"
        photo.parent.mkdir()
        Image.new("RGB", (30, 20)).save(photo)
        self.bridge.open_photo(photo)
        self.assertEqual((self.tabs[0]["name"], Path(self.opened[0][0]).name, self.tabs[0]["path"] is not None), (photo.name, photo.name, True))

    def test_one_from_elsewhere_comes_as_a_copy(self):
        """Another drive, a stick, a phone: PhotoCraft may not read there. Her file is read and never written."""
        with tempfile.TemporaryDirectory() as folder:
            photo = Path(folder).resolve() / "DSC_0001.jpg"
            Image.new("RGB", (30, 20), "red").save(photo)
            before = photo.read_bytes()
            self.bridge.open_photo(photo)
            self.assertEqual((photo.read_bytes(), self.tabs[0]["name"], self.tabs[0]["path"]), (before, "DSC_0001.jpg", None))
        self.assertEqual([p for p in self.exchange.iterdir() if p.is_dir()], [], "the copy goes at once")

    def test_a_slow_stick_holds_nobody_up(self):
        """The canvas is Roodini's own only while PhotoCraft opens the picture, not while it is copied."""
        lock, copying = threading.Lock(), []
        copy = bridge_module.shutil.copyfile
        with tempfile.TemporaryDirectory() as folder, \
                patch.object(bridge_module.shutil, "copyfile", lambda *a: (copying.append(lock.locked()), copy(*a))), \
                patch.object(self.bridge.client, "call", lambda method, **p: (copying.append(lock.locked()), self.call(method, **p))[1]):
            photo = Path(folder).resolve() / "DSC_0001.jpg"
            Image.new("RGB", (30, 20), "red").save(photo)
            self.bridge.open_photo(photo, lock)
        # Opened, and then one look at which tab it is: a new file of it belongs beside the photo (photo_file).
        self.assertEqual((copying, lock.locked()), ([False, True, True], False))

    def test_a_copy_that_a_scanner_holds(self):
        """It is waited for. What is still there after a crash goes with the next photo."""
        held, remove = [3], bridge_module.shutil.rmtree

        def busy(path, **more):
            held[0] -= 1
            if held[0] < 0:
                remove(path, **more)

        old = self.exchange / f"{bridge_module.PHOTO_ROOM}old"
        old.mkdir()
        (old / "DSC_0000.jpg").write_bytes(b"x")
        os.utime(old, (1, 1))
        with tempfile.TemporaryDirectory() as folder, patch.object(bridge_module.shutil, "rmtree", busy), patch.object(bridge_module, "time", Clock()) as clock:
            clock.began = time.time() - clock.now
            photo = Path(folder).resolve() / "DSC_0001.jpg"
            Image.new("RGB", (30, 20), "red").save(photo)
            self.bridge.open_photo(photo)
            self.assertEqual([p.name for p in self.exchange.iterdir() if p.is_dir()], [old.name], "the first try fell on the old one")
            self.bridge.open_photo(photo)
        self.assertEqual([p for p in self.exchange.iterdir() if p.is_dir()], [])

    def test_a_photo_that_is_gone_says_so(self):
        with self.assertRaises(OSError):
            self.bridge.open_photo(Path(self.home.anchor) / "nowhere" / "photo.jpg")


class TheData(unittest.TestCase):
    def test_the_tasks_say_what_the_lesson_needs(self):
        for task in THERE.tasks:
            box, heart = task["box"], task["heart"]
            self.assertEqual(covered(box, heart)[0], 1.0, "the thing lies in its own box")
            xs, ys = zip(*(point for stroke in task["strokes"] for point in stroke), strict=True)
            reach = task["brush"] / 2
            painted = [min(xs) - reach, min(ys) - reach, max(xs) - min(xs) + 2 * reach, max(ys) - min(ys) + 2 * reach]
            self.assertGreaterEqual(covered(painted, box)[0], 1.0, task["key"])
            self.assertLessEqual(covered(painted, box)[1], first_lesson.MUCH)
            self.assertEqual(step(look(selection=painted), {}, Run(task)), "press")

    def test_the_code_knows_neither_balloon_nor_person(self):
        """Another picture brings its own tasks. Only the two keys have words."""
        code = Path(first_lesson.__file__).read_text(encoding="utf-8")
        told = json.loads(next(first_lesson.SAMPLES.glob("*.json")).read_text(encoding="utf-8"))
        self.assertNotIn(told["name"], code)
        self.assertNotIn(told["file"], code)

    def test_a_shaky_hand_gets_a_good_first_result(self):
        """The balloon goes without AI, and the person with the smallest part alone. (The whole of it: tests/check_sample.py.)"""
        with Image.open(THERE.picture) as opened:
            picture = opened.convert("RGB")
        for task, available, method in ((SKY, (), "photocraft-texture"), (PERSON, ("lama-big",), "lama-big")):
            exact = check_sample.painted(THERE.size, task["strokes"], task["brush"])
            for selection in (exact, *check_sample.hands(task, THERE.size, 3)):
                self.assertEqual((check_sample.said(task, selection), check_sample.automatic(picture, selection, *available)), ("press", method))

    def test_a_stroke_comes_into_being(self):
        strokes = first_lesson._growing([[0, 0], [100, 0], [100, 100]], 4)
        self.assertEqual(strokes, [[[0, 0], [50, 0]], [[0, 0], [100, 0]], [[0, 0], [100, 0], [100, 50]], [[0, 0], [100, 0], [100, 100]]])


if __name__ == "__main__":
    unittest.main()
