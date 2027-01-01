# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.57, the first day on one's own computer, while parts of the AI are still on their way: what needs Select's part waits for it
and goes on by itself (part_wait), Remove it asks before it does something large roughly, no click is offered that finds nothing,
and times that have run out say something else. And opening and closing: a dot from the second half of a double click
(first_moment), and the card under PhotoCraft's question at closing (leaving). No engine, no PhotoCraft."""

import sys
import tempfile
import threading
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

import test_r3_bar as chrome_rig  # noqa: E402
import test_setup_run as world  # noqa: E402
import test_v53_contract as contract  # noqa: E402
from PIL import Image  # noqa: E402
from roodini_photocraft import (  # noqa: E402
    canvas_results,
    canvas_select_bar,
    canvas_start,
    canvas_update,
    first_moment,
    guide_card,
    leaving,
    menu,
    next_step,
    part_wait,
    point_at,
    setup_run,
    updates,
    win_shortcut,
)
from roodini_photocraft import setup_words as w  # noqa: E402
from roodini_photocraft.after_keep import Kept, Saved  # noqa: E402
from roodini_photocraft.after_keep import Moment as Stood  # noqa: E402
from roodini_photocraft.lent_tool import LentTool  # noqa: E402
from roodini_photocraft.pick_queue import Pick, PickQueue  # noqa: E402
from roodini_photocraft.pictures import Picture, Pictures  # noqa: E402
from roodini_photocraft.removal_advice import AUTO  # noqa: E402
from roodini_photocraft.selection_cache import Cut  # noqa: E402
from roodini_photocraft.win_shortcut import Way  # noqa: E402

from roodini.setup_state import Wish  # noqa: E402

COMING = "This needs one more part, 2.7 GB. It will be here in about 3 minutes."
WINDOW = (0, 0, 1536, 824)


class AnUpdate(unittest.TestCase):
    def test_it_does_not_take_what_waits_with_it(self):
        ws = SimpleNamespace(bar=SimpleNamespace(service=None), pending=None, _part_waits=[])
        with patch.object(updates, "not_now", return_value=""):
            self.assertEqual(canvas_update.not_now(ws), "")
            ws._part_waits = [object()]
            self.assertEqual(canvas_update.not_now(ws), updates.WAITS_FIRST)


class Rig(contract.Rig):
    """The Canvas bar with a photo in front, on a computer whose setup still gets the parts in ``self.comes``."""

    def setUp(self):
        super().setUp()
        self.comes = {"select", "people"}
        self.soon = "about 4 minutes"
        self.setup_acts = Mock()
        setup = SimpleNamespace(until=lambda _part: self.soon, act=self.setup_acts, wish=None)
        missing = canvas_start.Missing(COMING, w.LATER[1], lambda: self.setup_acts("first"), calm=True)
        for target, name, value in ((part_wait, "lacking", lambda _ws, part: missing if part in self.comes else None),
                                    (part_wait, "_comes", lambda _ws: True), (canvas_start, "setup_here", lambda _ws: setup)):
            patched = patch.object(target, name, side_effect=value)
            patched.start()
            self.addCleanup(patched.stop)
        self.tether = self.fixture.tether
        self.tether.rect.return_value = self.tether.client_rect.return_value = WINDOW
        self.tether.down.return_value, self.tether.front.return_value, self.tether.pressed.return_value = False, "photocraft", False
        self.hand = SimpleNamespace(press=None, ways=(), released=win_shortcut.NEVER, menus=win_shortcut.NEVER,
                                    on_bar=win_shortcut.NEVER, escaped=win_shortcut.NEVER, pen=win_shortcut.NEVER)
        self.tether.hand.side_effect = lambda: self.hand
        self.service.lent = contract.lent(theirs={})
        self.service._operation_lock = threading.Lock()
        self.service.pictures = None
        self.bar.remove_scene = AUTO
        self.bar.call_soon = lambda job, *args: job(*args)
        self.pc["document"].update(index=0, path="C:/Pictures/Lake.jpg", name="Lake.jpg")
        self.pc.update(selection=None, selectionKey="", selectedBy=(), history=("Open",), tool="Move", tabs=(dict(self.pc["document"]),))
        self.looks = []
        self.bar.watcher.looks_since.side_effect = lambda since: [look for look in self.looks if look[0] > since]
        self.edits = []
        patched = patch.object(self.ws, "_editor", lambda action, _key: self.edits.append(action))
        patched.start()
        self.addCleanup(patched.stop)

    def line(self):
        found = self.ws.told_here()
        return (found["text"], found["actions"]) if found else None

    def later(self, seconds=part_wait.CALM + 0.1):
        """So much time passes, with looks at PhotoCraft in it."""
        for name in ("_part_busy", "_part_pressed"):
            if hasattr(self.ws, name):
                setattr(self.ws, name, getattr(self.ws, name) - seconds)
        part_wait.pump(self.ws)

    def mark(self, bounds=(100, 100, 700, 500), key="marked", steps=("Selection Brush",)):
        self.pc.update(selection=list(bounds) if bounds else None, selectionKey=key if bounds else "", documentKey=key,
                       selectedBy=steps if bounds else (), history=("Open", *steps))


class WaitsForSelect(Rig):
    """priya4 [31-40]: "Select needs its model on this computer. Get it in Settings > Manage models", and there was nothing to get."""

    def setUp(self):
        super().setUp()
        self.queue = self.ws.picks = PickQueue(self.ws)
        self.made = []
        self.service.pick.side_effect = lambda params: self.made.append(params) or self.fail_quietly()
        self.ws.navigate("fill")

    @staticmethod
    def fail_quietly():
        raise ValueError("the test ends here")

    def started(self):
        end = time.monotonic() + 3
        while self.queue._worker is not None and self.queue._worker.is_alive() and time.monotonic() < end:
            time.sleep(0.01)
        return [(one["action"], one["query"]) for one in self.made]

    def test_a_pick_says_when_and_goes_on_by_itself(self):
        self.assertTrue(self.queue.add(Pick("describe", words="the mug", tool="fill")))
        self.assertFalse(self.queue.busy, "every other tool goes on working meanwhile")
        self.assertEqual(self.started(), [])
        self.assertEqual(self.line(), (f"{COMING} {part_wait.THEN}", (w.LATER[1], part_wait.STOP)))
        self.later()
        self.assertEqual(self.started(), [])
        self.comes.clear()
        self.later()
        self.assertEqual(self.started(), [("describe", "the mug")])
        self.assertEqual(part_wait._all(self.ws), [])

    def test_the_buttons_on_that_line(self):
        self.queue.add(Pick("exact", tool="fill"))
        part_wait.act(self.ws, w.LATER[1])
        self.setup_acts.assert_called_once_with("first")
        self.assertIsNotNone(self.line())
        part_wait.act(self.ws, part_wait.STOP)
        self.assertIsNotNone(self.line(), "the second half of a double click")
        self.later()
        part_wait.act(self.ws, part_wait.STOP)
        self.assertIsNone(self.line())
        self.comes.clear()
        self.later()
        self.assertEqual(self.started(), [])

    def test_its_cross_ends_the_waiting_too(self):
        self.queue.add(Pick("describe", words="the mug", tool="fill"))
        self.ws.dismiss()
        self.assertEqual(part_wait._all(self.ws), [])

    def test_what_asks_no_model_does_not_wait(self):
        self.mark()
        self.assertFalse(part_wait.hold_pick(self.ws, Pick("white", tool="fill")))
        self.assertFalse(part_wait.hold_pick(self.ws, Pick("parts", lit=Cut(Image.new("L", (20, 20), 255)))))

    def test_the_newest_wish_counts(self):
        for words in ("the cup", "the mug"):
            self.queue.add(Pick("describe", words=words, tool="fill"))
        self.comes.clear()
        self.later()
        self.assertEqual(self.started(), [("describe", "the mug")])

    def test_nothing_begins_in_the_middle_of_something(self):
        self.queue.add(Pick("describe", words="the mug", tool="fill"))
        self.comes.clear()
        for name, begin, end in (
                ("a job", lambda: self.service.busy.configure_mock(return_value=True), lambda: self.service.busy.configure_mock(return_value=False)),
                ("results", lambda: setattr(self.service, "layers", [1]), lambda: setattr(self.service, "layers", [])),
                ("a mouse button", lambda: self.tether.down.configure_mock(return_value=True), lambda: self.tether.down.configure_mock(return_value=False)),
                ("a transform", lambda: self.pc.update(unfinished=True), lambda: self.pc.update(unfinished=False)),
                ("a dialog", lambda: self.pc.update(chrome={"dialog": True}), lambda: self.pc.update(chrome={})),
                ("a card", lambda: setattr(self.ws, "side", Mock(pinned=False)), lambda: setattr(self.ws, "side", None)),
                ("letters", lambda: self.ws.drafts["fill"].set("white"), lambda: setattr(self.ws, "_part_words", ((), float("-inf"))))):
            with self.subTest(name):
                part_wait._writes(self.ws)
                begin()
                self.later()
                self.assertEqual(self.started(), [])
                end()
        part_wait._writes(self.ws)
        self.ws._part_words = self.ws._part_words[0], float("-inf")
        part_wait.pump(self.ws)
        self.assertEqual(self.started(), [], "PhotoCraft shows a moment later what that has left")
        self.later()
        self.assertEqual(self.started(), [("describe", "the mug")])

    def test_something_else_is_selected(self):
        """What she has painted meanwhile for Remove is not thrown away without a question."""
        self.queue.add(Pick("describe", words="the mug", tool="fill"))
        self.mark()
        self.comes.clear()
        self.later()
        self.assertEqual(self.started(), [])
        self.assertEqual(self.line(), (part_wait.HERE, (part_wait.GO_ON, part_wait.STOP)))
        part_wait.act(self.ws, part_wait.GO_ON)
        self.assertEqual(self.started(), [("describe", "the mug")])

    def test_another_photo_is_in_front(self):
        self.queue.add(Pick("describe", words="the mug", tool="fill"))
        mine = dict(self.pc["document"])
        other = {**mine, "index": 1, "name": "Cat.jpg", "path": "C:/Pictures/Cat.jpg"}
        self.pc.update(document=other, tabs=(mine, other))
        self.comes.clear()
        with patch.object(self.ws, "notice") as notice:
            self.later()
            self.later()
        notice.assert_called_once_with(part_wait.ELSEWHERE.format(name="Lake.jpg"), tone="ok")
        self.assertEqual(self.started(), [])
        self.pc["document"] = mine
        self.later()
        self.assertEqual(self.started(), [("describe", "the mug")])

    def test_a_closed_photo_ends_it(self):
        self.queue.add(Pick("describe", words="the mug", tool="fill"))
        other = {**self.pc["document"], "index": 0, "name": "Cat.jpg", "path": "C:/Pictures/Cat.jpg"}
        self.pc.update(document=other, tabs=(other,))
        part_wait.pump(self.ws)
        self.assertEqual(len(part_wait._all(self.ws)), 1, "Save As gives it another name, and that is known a moment later")
        part_wait._all(self.ws)[0].missing -= part_wait.GONE + 1
        part_wait.pump(self.ws)
        self.assertEqual(part_wait._all(self.ws), [])

    def test_the_background(self):
        point_at.background(self.ws)
        self.assertEqual(self.ws.mode, "fill", "her sentence stays in sight")
        self.assertIn(part_wait.THEN, self.line()[0])
        self.ws.navigate("expand")
        self.comes.clear()
        self.later()
        self.assertEqual(self.ws.mode, "select")
        self.assertEqual(self.started(), [("describe", point_at.AROUND)])
        self.assertIsNotNone(canvas_select_bar.seen(self.ws).pointing, "Edit goes on after it")

    def test_point_at_it_needs_her_hand(self):
        point_at.begin(self.ws)
        self.assertEqual(self.ws.mode, "fill")
        self.comes.clear()
        self.later()
        self.assertEqual(self.ws.mode, "select")
        self.comes.add("select")
        self.ws.navigate("fill")
        point_at.begin(self.ws)
        self.ws.navigate("generate")  # she has gone on to something else: Select would come out of nowhere
        self.later()
        self.comes.clear()
        self.later()
        self.assertEqual(self.ws.mode, "generate")

    def test_select_itself_says_it_on_its_own_line(self):
        self.ws.navigate("select")
        self.queue.add(Pick("describe", words="the mug"))
        self.assertIsNone(part_wait.line(self.ws))
        coming = canvas_start.Missing(COMING, calm=True)
        self.assertEqual(part_wait.along(self.ws, coming).words, f"{COMING} {part_wait.THEN}")
        part_wait._all(self.ws).clear()
        self.assertIs(part_wait.along(self.ws, coming), coming)

    def test_the_old_warning_goes(self):
        """priya4 [39]: it still stood there although the part had come."""
        self.comes.clear()
        self.ws.tell(part_wait.engine_link.OWN_NO_SELECT_MODEL, level="warn", actions=("models",))
        with patch.object(part_wait, "_has_select", return_value=False):
            part_wait.pump(self.ws)
        self.assertIsNotNone(self.line())
        with patch.object(part_wait, "_has_select", return_value=True):
            part_wait.pump(self.ws)
        self.assertIsNone(self.line())

    def test_pick_goes_on_in_a_select_that_was_opened_too_early(self):
        self.ws.navigate("select")
        self.ws.live = contract.live(on=False, why="never", begin=Mock())
        with patch.object(canvas_start, "select_lacks", return_value=COMING):
            part_wait.pump(self.ws)
            part_wait.pump(self.ws)
        self.ws.live.begin.assert_not_called()
        with patch.object(canvas_start, "select_lacks", return_value=""):
            part_wait.pump(self.ws)
            part_wait.pump(self.ws)
        self.ws.live.begin.assert_called_once_with()


class Large(Rig):
    """Something large is marked in Remove, and only the part for small things is here."""

    def setUp(self):
        super().setUp()
        self.better = patch.object(canvas_start, "better_soon", return_value=w.BETTER_SOON)
        self.better_soon = self.better.start()
        self.addCleanup(self.better.stop)
        self.generate = patch.object(self.bar, "generate").start()
        self.addCleanup(patch.stopall)
        self.ws.navigate("remove")
        self.mark()
        self.sync()

    def press(self):
        self.ws.invoke("go", None, None)

    def wait(self):
        self.press()
        self.service.selection.matte = Image.new("L", (2000, 1500), 0)
        self.service.selection.matte.paste(255, (100, 100, 800, 600))
        part_wait.act(self.ws, part_wait.WAIT)
        end = time.monotonic() + 3
        while any(one.reads for one in part_wait._all(self.ws)) and time.monotonic() < end:
            time.sleep(0.01)
        self.removed = patch.object(self.ws, "_remove_picked").start()


class ALargeRemoval(Large):
    """priya4 [24-28]: half the table went with the cable, and the good way was four minutes off."""

    def test_the_press_asks(self):
        self.press()
        self.press()  # many people press twice
        self.generate.assert_not_called()
        self.assertEqual(self.line(), (part_wait.ASK.format(soon="about 4 minutes"), (part_wait.WAIT, part_wait.ROUGHLY)))
        self.sync()
        buttons = {b.cget("text"): b for b in contract.widgets(self.ws.said.body, tk.Button)}
        self.assertEqual(str(buttons[part_wait.WAIT]["bg"]), str(canvas_select_bar.cw.MINT))

    def test_now_is_now(self):
        self.press()
        part_wait.act(self.ws, part_wait.ROUGHLY)
        self.generate.assert_called_once_with(canvas=True)
        self.press()  # thrown away, and once more: the question was answered
        self.assertEqual(self.generate.call_count, 2)
        self.mark((900, 900, 600, 400), key="another", steps=("Selection Brush", "Selection Brush"))
        self.sync()
        self.press()
        self.assertEqual(self.generate.call_count, 2, "another place is another question")

    def test_enter_and_a_press_that_came_too_soon_ask_as_well(self):
        self.ws._remove_picked()
        self.bar.go.disabled = False
        self.bar._update()
        self.generate.assert_not_called()
        self.assertEqual(self.line()[1], (part_wait.WAIT, part_wait.ROUGHLY))

    def test_what_does_not_wait(self):
        for name, change in (("small, or a plain place", lambda: self.better_soon.configure_mock(return_value=None)),
                             ("the first removal", lambda: patch.object(guide_card, "leads", return_value=True).start()),
                             ("a method of their own", lambda: setattr(self.bar, "remove_scene", "Manual method"))):
            with self.subTest(name):
                change()
                self.press()
                self.assertIsNone(getattr(self.ws, "_part_question", None))
        self.assertEqual(self.generate.call_count, 3)

    def test_the_question_goes_with_what_it_was_about(self):
        self.press()
        self.comes.discard("people")
        self.assertIsNone(self.line())
        self.comes.add("people")
        self.mark((900, 900, 600, 400), key="another", steps=("Selection Brush", "Selection Brush"))
        self.assertIsNone(self.line())

    def test_it_waits_and_then_removes(self):
        self.wait()
        self.assertEqual(self.line(), (part_wait.REMOVES.format(soon="about 4 minutes"), (w.LATER[1], part_wait.STOP)))
        part_wait.act(self.ws, part_wait.STOP)
        self.assertEqual(len(part_wait._all(self.ws)), 1, "it lies where Wait was: the second half of a double click")
        self.later()
        self.removed.assert_not_called()
        self.comes.clear()
        self.later()
        self.removed.assert_called_once_with(free=True)

    def test_also_when_she_does_something_else_meanwhile(self):
        self.wait()
        self.mark(None)  # the sticker was taken out and kept, and the marking has gone with it
        self.ws._ran = 12
        self.ws.navigate("generate")
        self.comes.clear()
        self.later()
        self.assertEqual(self.ws.mode, "remove")
        (pick,), _ = self.picks.add.call_args
        self.assertEqual((pick.action, pick.operation, pick.tool, pick.lit.box), ("parts", "replace", "remove", (100, 100, 800, 600)))
        (tool, run), _ = self.picks.then.call_args
        self.removed.assert_not_called()
        run()
        self.assertEqual(tool, "remove")
        self.removed.assert_called_once_with(free=True)

    def test_a_picture_of_another_size(self):
        """After a crop or an Expand the marking would come to lie on something else."""
        self.wait()
        self.mark(None)
        self.pc["document"]["width"] = 2400
        self.later()
        self.assertEqual(part_wait._all(self.ws), [])
        self.picks.add.assert_not_called()
        self.removed.assert_not_called()

    def test_a_little_more_was_painted(self):
        self.wait()
        self.mark((100, 100, 800, 500), key="more", steps=("Selection Brush", "Selection Brush"))
        self.comes.clear()
        self.later()
        self.picks.add.assert_not_called()
        self.removed.assert_called_once_with(free=True)

    def test_something_else_is_marked_now(self):
        self.wait()
        self.mark((900, 900, 600, 400), key="another", steps=("Deselect", "Selection Brush"))
        self.comes.clear()
        self.later()
        self.removed.assert_not_called()
        self.picks.add.assert_not_called()
        self.assertEqual(self.line(), (part_wait.BEFORE, (part_wait.GO_ON, part_wait.STOP)))

    def test_what_was_kept_since_is_the_news(self):
        self.wait()
        self.ws.about = {"tool": "every tool", "said_at": time.monotonic() + 1}
        self.assertIsNone(part_wait.line(self.ws))

    def test_the_share_is_the_measured_one(self):
        """A sticker of 0.9% was called large, because its bounds hold more."""
        self.mark((100, 100, 200, 200))
        self.assertEqual(part_wait.share(self.bar, self.pc, 0.013), 0.013)
        self.service.bridge.selection_area = (self.pc["documentKey"], "0.9%")
        self.assertAlmostEqual(part_wait.share(self.bar, self.pc, 0.013), 0.009)
        self.mark(None)
        self.assertIsNone(part_wait.share(self.bar, self.pc, None))


class NoClickThatFindsNothing(Rig):
    def test_it_is_offered_once_it_works(self):
        """priya4 [21]: it led to a card full of buttons that needed a part for five minutes."""
        self.ws.navigate("remove")
        with patch.object(canvas_start, "select_lacks", return_value=COMING):
            self.assertEqual(next_step.step(self.ws, self.pc).button, "")
        with patch.object(canvas_start, "select_lacks", return_value=""):
            self.assertEqual(next_step.step(self.ws, self.pc).button, next_step.CLICK)

    def test_the_other_tools_know_it_too(self):
        """What the toolbars know of Remove's computer says nothing of Select's model."""
        part = canvas_start.Missing(COMING)
        with (patch.object(canvas_start, "_own_engine", return_value=True), patch.object(canvas_start, "needs_setup", return_value=""),
              patch.object(self.bar.refresher, "get", return_value={"comfy_ok": True}), patch.object(canvas_start, "engine_off", return_value=None)):
            with patch.object(canvas_start, "awaited", return_value=part):
                self.assertEqual(canvas_start.select_lacks(self.ws), COMING)
            with patch.object(canvas_start, "awaited", return_value=None):
                self.assertEqual(canvas_start.select_lacks(self.ws), "")


class Moment(Rig):
    """A photo comes to the front, look by look."""

    def setUp(self):
        super().setUp()
        self.ws.navigate("remove")
        self.mine, self.tabs = self.pc["document"], self.pc["tabs"]
        self.pc.update(brush=69.0, view={"zoom": 1.0, "center": [1000, 750], "canvas": [0, 0, 1536, 824], "window": [1536, 824], "ppp": 1.0, "holes": []})

    def look(self, at, **change):
        self.pc.update(change)
        self.looks.append((at, dict(self.pc)))
        first_moment.look(self.ws)

    def dot(self, steps=("Open", "Selection Brush")):
        return dict(selection=[715, 465, 77, 77], selectedBy=("Open", "Selection Brush"), history=steps, documentKey="dot", selectionKey="dot")

    def start_page(self):
        self.look(100.0, document=None, tabs=(), documentKey="", selection=None, selectionKey="", selectedBy=(), history=())


class TheFirstMoment(Moment):
    """ruth4 [46-51]: she opened it with a double click, and had a dotted ring by her husband's head."""

    def test_the_second_click_paints_nothing(self):
        self.start_page()
        self.hand.ways = (Way(100.3, 100.35, ((700, 300),)), Way(100.45, 100.5, ((521, 165),)))
        self.look(100.6, document=self.mine, tabs=self.tabs, **self.dot())
        self.assertEqual(self.edits, ["undo"])
        self.look(101.0)
        self.assertEqual(self.edits, ["undo"], "once")

    def test_it_shows_with_a_later_look(self):
        self.start_page()
        self.look(100.4, document=self.mine, tabs=self.tabs, documentKey="doc", history=("Open",))
        self.hand.ways = (Way(100.5, 100.6, ((521, 165),)),)
        self.look(100.8, **self.dot())
        self.assertEqual(self.edits, ["undo"])

    def test_a_dot_that_was_meant(self):
        self.start_page()
        self.look(100.4, document=self.mine, tabs=self.tabs, documentKey="doc", history=("Open",))
        self.hand.ways = (Way(101.6, 101.7, ((521, 165),)),)
        self.look(101.8, **self.dot())
        self.assertEqual(self.edits, [])

    def test_a_stroke_is_no_dot(self):
        self.start_page()
        self.hand.ways = (Way(100.45, 100.9, ((521, 165), (700, 165))),)
        self.look(100.95, document=self.mine, tabs=self.tabs, **{**self.dot(), "selection": [715, 465, 300, 77]})
        self.assertEqual(self.edits, [])

    def test_not_while_the_button_is_down(self):
        self.start_page()
        self.hand.ways = (Way(100.45, 100.5, ((521, 165),)),)
        self.tether.down.return_value = True
        self.look(100.6, document=self.mine, tabs=self.tabs, **self.dot())
        self.assertEqual(self.edits, [])
        self.tether.down.return_value = False
        self.look(100.9)
        self.assertEqual(self.edits, ["undo"])

    def test_a_dot_after_a_change_of_the_tab_stays(self):
        """A row of photos, one spot in each: the click came half a second after the other tab, and its dot went again without a word.
        Nobody double-clicks through a tab onto the photo."""
        cat = {**self.mine, "index": 1, "name": "Cat.jpg", "path": "C:/Pictures/Cat.jpg"}
        self.look(100.0, document=cat, tabs=(self.mine, cat), documentKey="cat", history=("Open",))
        self.hand.ways = (Way(100.3, 100.4, ((120, 10),)),)
        long = ("Open", "Duplicate Layer", "Selection Brush")
        self.look(100.5, document=self.mine, **self.dot(long))
        self.assertEqual(self.edits, [])
        self.hand.ways = (*self.hand.ways, Way(100.6, 100.65, ((521, 165),)))
        self.look(100.8, history=(*long, "Selection Brush"))
        self.look(101.0, document=cat, **self.dot())  # never seen since Roodini was started, but it was open all along
        self.assertEqual(self.edits, [])

    def test_a_photo_opened_beside_another_one(self):
        """Dragged from a folder, say: no start page and no dialog was there."""
        cat = {**self.mine, "index": 1, "name": "Cat.jpg", "path": "C:/Pictures/Cat.jpg"}
        self.look(100.0, documentKey="doc", history=("Open",))
        self.hand.ways = (Way(100.45, 100.5, ((521, 165),)),)
        self.look(100.6, document=cat, tabs=(self.mine, cat), **self.dot())
        self.assertEqual(self.edits, ["undo"])

    def test_the_start_page_over_an_open_photo(self):
        """A click there brings back the one that is open, and the second click painted into it."""
        there, covered = {"canvas": [0, 0, 1536, 824], "dialog": False}, {"canvas": None, "dialog": False}
        self.look(100.0, chrome=there, documentKey="doc", history=("Open", "Crop"))
        self.look(103.0, chrome=covered)
        self.hand.ways = (Way(103.5, 103.55, ((521, 165),)),)
        self.look(103.7, chrome=there, **self.dot(("Open", "Crop", "Selection Brush")))
        self.assertEqual(self.edits, ["undo"])
        self.look(106.0, chrome=covered)
        self.hand.ways = (*self.hand.ways, Way(106.5, 106.55, ((521, 165),)))  # Cancel in a dialog, say
        self.look(106.7, chrome=there)
        self.assertEqual(self.edits, ["undo"], "that one was there before")

    def test_a_dot_beside_what_was_marked_before(self):
        there, covered = {"canvas": [0, 0, 1536, 824], "dialog": False}, {"canvas": None, "dialog": False}
        marked, more = ("Open", "Selection Brush"), ("Open", "Selection Brush", "Selection Brush")
        for name, way, taken in (("a click", ((521, 165), (523, 166)), ["undo"]), ("a stroke", ((521, 165), (620, 170)), [])):
            with self.subTest(name):
                self.edits.clear()
                self.start_page()
                self.look(101.0, document=self.mine, tabs=self.tabs, chrome=there, documentKey="doc", selection=[100, 100, 900, 300], selectedBy=marked, history=marked)
                self.look(103.0, chrome=covered)
                self.hand.ways = (Way(103.5, 103.6, way),)
                self.look(103.8, chrome=there, documentKey="more", selection=[100, 100, 900, 442], selectedBy=more, history=more)
                self.assertEqual(self.edits, taken)

    def test_opened_again_it_is_another_one(self):
        self.look(100.0, documentKey="doc", **{k: v for k, v in self.dot().items() if k != "documentKey"})
        self.start_page()
        self.hand.ways = (Way(100.4, 100.45, ((521, 165),)),)
        self.look(100.6, document=self.mine, tabs=self.tabs, **self.dot())
        self.assertEqual(self.edits, ["undo"])

    def test_where_nobody_knows_of_the_hand(self):
        self.hand.ways = None
        self.start_page()
        self.look(100.5, document=self.mine, tabs=self.tabs, **self.dot())
        self.assertEqual(self.edits, ["undo"])
        self.edits.clear()
        self.start_page()
        self.look(101.5, document=self.mine, tabs=self.tabs, **self.dot(("Open", "Crop", "Selection Brush")))
        self.assertEqual(self.edits, [])

    def test_the_brush_goes_back_on_the_start_page(self):
        """PhotoCraft begins with the brush that Roodini had lent when it was closed."""
        from roodini_photocraft.service import Service

        svc = Service.__new__(Service)
        svc.lent, svc._follow_look, svc._collect_when_quiet = Mock(spec=LentTool), Mock(), Mock()
        empty = {"session": {"documents": [], "active": None}, "tool": "SelectionBrush"}
        svc.follow_results(empty)
        svc.lent.watch.assert_called_once_with(empty)
        svc.follow_results({"session": {"documents": [{"index": 0}], "active": 0}})
        svc.lent.watch.assert_called_once_with(empty)  # with one open Watcher.on_ui tells it


class Closing(Rig):
    """ruth4 [40-43]: "Do you want to save the changes you made to Harbour 2025.jpg?", and Save is the large blue button."""

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.photo, self.new = Path(folder.name) / "Lake.jpg", Path(folder.name) / "Lake edited.jpg"
        for file in (self.photo, self.new):
            file.write_bytes(b"picture")
        self.service.pictures = known = Pictures(lambda _tab, _doc: self.photo)
        tab = {**self.pc["document"], "path": str(self.photo)}
        self.pc.update(document=tab, tabs=(tab,))
        self.who = known.see(tab, {"layers": [{"id": 1}], "history": ["Open"]})
        self.who.works()
        self.who.save = Saved("Lake.jpg", ("Open",), picture=self.who, path=self.new, sure=True)
        self.asks = {"document": "Lake.jpg", "command": "file.exit", "remaining": 1}
        self.bar.tied = True

    def ask(self, **change):
        self.pc["chrome"] = {"dialog": True, "window": [1536, 824], "asks": {**self.asks, **change}}
        self.ws.sync()
        return (getattr(self.ws, "_leaving", None) or (None, None))[1]

    def words(self, card):
        return [x.cget("text") for x in contract.widgets(card.body, tk.Label)]

    def test_photocraft_tells_what_it_asks(self):
        question = {"id": "discard", "fields": {"choice": "save", "command": "file.close", "document": "Lake.jpg", "remaining": 1}}
        found = menu.chrome_of(chrome_rig.chrome(dialogs=[question]))
        self.assertEqual((found["dialog"], found["asks"]), (True, {"document": "Lake.jpg", "command": "file.close", "remaining": 1}))
        self.assertNotIn("asks", menu.chrome_of(chrome_rig.chrome(dialogs=[{"fields": {}, "id": 4}])))

    def test_it_says_that_all_is_saved(self):
        card = self.ask()
        self.assertEqual(self.words(card), [leaving.SAVED.format(name="Lake edited.jpg"), f"{leaving.PRESS} {leaving.PHOTO}"])
        middle = (WINDOW[1] + WINDOW[3]) / 2
        self.assertGreaterEqual(card.point[1], middle + 100, "the question is as high as that, with a long name in it")
        self.assertLessEqual(card.point[1] + card.size[1], WINDOW[3])
        self.pc["chrome"] = {"dialog": False, "window": [1536, 824]}
        self.ws.sync()
        self.assertTrue(card.closed)

    def test_where_that_is_not_known_nothing_is_said(self):
        for name, change in (("changed since", lambda: setattr(self.who.save, "changed", True)), ("no file of its own", lambda: setattr(self.who.save, "path", None)),
                             ("perhaps changed", lambda: setattr(self.who.save, "sure", False)),
                             ("gone", self.new.unlink), ("never saved", lambda: setattr(self.who, "save", None))):
            with self.subTest(name):
                was = self.who.save, self.who.save.path
                change()
                self.assertIsNone(self.ask(remaining=name))
                self.who.save = was[0]
                self.who.save.changed, self.who.save.sure, self.who.save.path = False, True, was[1]
                self.new.write_bytes(b"picture")
        self.assertIsNone(self.ask(document="Another.jpg"))
        self.who.keeps.append(Kept("Lake.jpg", saved="Lake.psd", picture=self.who))
        self.assertIsNone(self.ask(remaining=7), "PhotoCraft has the layers in a file, and Save belongs to that")

    def test_the_names_of_the_steps_alone_do_not_tell(self):
        """He saved, undid the removal and made another one of the same three steps. "Already saved. Press Don't Save." would have
        cost him that. A PhotoCraft before 0.25 tells nothing but these names (test_v57_what_is_saved has the numbers of 0.25)."""
        one = ["Open", "Selection Brush", "Duplicate Layer"]

        def looks(*seen, history=one):
            first = {"history": history, "revision": seen[0][0]}
            saved = Saved("Lake.jpg", tuple(history), moment=Stood.of(first))
            for revision, now in seen:
                saved.look({"document": {"name": "Lake.jpg", "history": now, "revision": revision}}, None)
            return saved.changed, saved.sure

        self.assertEqual(looks((11, one)), (False, True))
        self.assertEqual(looks((11, one), (12, [*one, "Deselect"])), (False, True))
        self.assertEqual(looks((11, one), (12, [*one, "Brush Tool"])), (True, False))
        self.assertEqual(looks((11, one), (12, one[:2]), (13, one[:1]), (15, one)), (False, False), "undone, and made again, or brought back")
        self.assertEqual(looks((11, one), (15, one)), (False, False), "the same between two looks: nothing is promised")
        full = ["Clone Stamp"] * 50
        self.assertEqual(looks((60, full), (61, full), history=full), (False, False), "one more dab in a full History")
        self.assertEqual(looks((None, one)), (False, False))

    def test_it_goes_once_that_is_not_certain_any_more(self):
        """PhotoCraft was asked a moment before the question came, and something was done in between."""
        card = self.ask()
        self.who.save.sure = False
        self.ws.sync()
        self.assertTrue(card.closed)

    def test_two_photos_of_one_name(self):
        other = {**self.pc["document"], "index": 1, "path": "D:/Lake.jpg"}
        self.pc["tabs"] = (*self.pc["tabs"], other)
        self.assertIsNone(self.ask())

    def test_it_never_lies_on_the_question(self):
        card = self.ask()
        self.tether.down.return_value = True  # it may be taken hold of by its title now
        self.ws.sync()
        self.assertIsNone(card.point)
        self.tether.down.return_value = False
        self.hand.ways = (Way(1.0, 1.1, ((700, 455),)),)  # only a click, beside a button
        self.ws.sync()
        self.assertIsNotNone(card.point)
        self.hand.ways = (*self.hand.ways, Way(2.0, 3.0, ((700, 360), (700, 500))))
        self.ws.sync()
        self.assertTrue(card.closed)
        self.ws.sync()
        self.assertTrue(self.ws.active)

    def test_no_room_and_no_window(self):
        for window in ((0, 0, 900, 120), None):
            with self.subTest(window):
                self.pc["chrome"] = {}
                self.ws.sync()
                self.tether.client_rect.return_value = self.tether.rect.return_value = window
                card = self.ask(remaining=str(window))
                self.assertTrue(card is None or card.closed)

    def test_only_what_shows_the_picture_counts(self):
        """Save a picture… knows whether that is so: not for Before and after, nor in a picture with layers of its own."""
        from roodini_photocraft import canvas_save

        for both, rest, path in ((False, canvas_save.ASKS, self.new), (True, canvas_save.ASKS, None), (False, canvas_save.AT_THE_END, None)):
            card = SimpleNamespace(ws=self.ws, who=self.who, card=object(), service=self.service, _at_the_end=lambda _keep, _path, rest=rest: rest,
                                   ready=SimpleNamespace(whose=self.who, photo=self.photo, history=("Open",), see_through=False, made=False, unsure=False, cut=False, moment=None))
            self.who.save = None
            canvas_save._Save._is_saved(card, self.new, both)
            self.assertEqual(self.who.save.path, path)


class TheWords(unittest.TestCase):
    def test_the_helper_tab_in_the_lesson(self):
        self.assertIn(canvas_results.HELPER_TAB, " ".join(w.S["sky.working"].lines))

    def test_nobody_is_reproached(self):
        """ruth4 [27]: "I have painted the shadow. Is it me who is not ready?" """
        for words in w.NO_SHADOW_YET:
            self.assertNotIn("ready", words)
        self.assertNotIn("tried", w.ONCE["all"])

    def test_a_minute_that_is_over(self):
        setup = setup_run.Setup.__new__(setup_run.Setup)
        setup._minute = {}
        setup._seen = SimpleNamespace(items=[SimpleNamespace(part="people")], sizes={}, rate=1.0)
        with patch.object(setup_run.setup_view, "until", return_value=50.0) as left, patch.object(setup_run.time, "monotonic", return_value=100.0) as clock:
            self.assertEqual(setup.until("people"), "about a minute")
            clock.return_value = 160.0
            self.assertEqual(setup.until("people"), "about a minute")
            clock.return_value = 180.0
            self.assertEqual(setup.until("people"), "a little while")
            self.assertEqual(setup.until("select"), "about a minute", "each part has its own")
            left.return_value = 240.0
            self.assertEqual(setup.until("people"), "about 4 minutes")
            left.return_value = 50.0
            self.assertEqual(setup.until("people"), "about a minute")
            self.assertEqual(w.ROUGH_SOON[0].format(soon="a little while"), "Rough now, good in a little while")

    def test_the_first_time_with_a_model(self):
        """"This can take about a minute", and it took four."""
        app = SimpleNamespace(settings=SimpleNamespace(remote_fibo=False))
        svc = SimpleNamespace(app=app, _job_app=app, worked_here={"LaMa"})
        for model, first in (("RORem", True), ("LaMa", False), ("", False)):
            self.assertEqual(canvas_results._loads_first(svc, {"model": model}), first)
        svc._job_app = object()  # a shared computer has its models loaded
        self.assertFalse(canvas_results._loads_first(svc, {"model": "RORem"}))


class TheRealSetup(unittest.TestCase):
    def test_lacking_follows_the_wish_and_the_lists(self):
        import test_set_up_around as around

        rig = around.SelectsPart()
        self.addCleanup(rig.doCleanups)
        rig.setUp()
        rig.rows()
        rig.service.setup = around.setup_at(around.LINES["getting"], lesson={})
        self.assertIn("4.6 GB", part_wait.lacking(rig.ws, "select").words)
        self.assertIsNotNone(part_wait.lacking(rig.ws, "people"))
        rig.rows(select_model=True)
        self.assertIsNone(part_wait.lacking(rig.ws, "select"))
        rig.there(around.SMALL, around.PEOPLE, models={"remove": [(around.SMALL, "LaMa"), (around.PEOPLE, "RORem")]})
        self.assertIsNone(part_wait.lacking(rig.ws, "people"))
        rig.service.setup = around.setup_at()
        rig.rows()
        self.assertIsNone(part_wait.lacking(rig.ws, "select"), "nobody has asked for it")


# What the second pair of eyes found --------------------------------------------------------------------------------------


class WhatWaitsSecondLook(Large):
    """A removal that starts by itself minutes after the press may only ever take what was marked for it, and only once."""

    def test_another_thing_picked_in_select_is_not_a_little_more_of_it(self):
        """Each pick that takes the place of the one before it is one more step "Load Selection" in the same row of steps."""
        self.wait()
        self.mark((900, 900, 600, 400), key="sticker", steps=("Selection Brush", "Load Selection"))
        self.comes.clear()
        self.later()
        self.removed.assert_not_called()
        self.assertEqual(self.line(), (part_wait.BEFORE, (part_wait.GO_ON, part_wait.STOP)))

    def test_what_they_have_removed_themselves_is_not_removed_again(self):
        """She did not want to wait after all, and took a method by hand."""
        self.wait()
        self.service.layers = [1]
        self.later()
        self.service.layers = []
        self.mark(None)  # kept
        self.comes.clear()
        self.later()
        self.picks.add.assert_not_called()
        self.removed.assert_not_called()
        self.assertEqual(part_wait._all(self.ws), [])

    def test_thrown_away_it_still_waits(self):
        self.wait()
        self.service.layers = [1]
        self.later()
        self.service.layers = []  # the marking is still there after a Discard
        self.later()
        self.comes.clear()
        self.later()
        self.removed.assert_called_once_with(free=True)

    def test_the_results_of_something_else_change_nothing(self):
        self.wait()
        self.mark((900, 900, 600, 400), key="sticker", steps=("Deselect", "Selection Brush"))
        self.service.layers = [1]
        self.later()
        self.service.layers = []
        self.mark(None)
        self.comes.clear()
        self.later()
        self.picks.add.assert_called_once()

    def test_two_large_things(self):
        """"Roodini removes it in about 4 minutes" stood there for both of them."""
        self.wait()
        self.mark((900, 900, 600, 400), key="napkin", steps=("Deselect", "Selection Brush"))
        self.later()
        self.press()
        self.assertEqual(self.line()[1], (part_wait.WAIT, part_wait.ROUGHLY))
        with patch.object(part_wait, "_read"):
            part_wait.act(self.ws, part_wait.WAIT)
        cable, napkin = part_wait._all(self.ws)
        napkin.reads = False
        self.comes.clear()
        self.later()
        self.removed.assert_called_once_with(free=True)
        self.assertEqual(part_wait._all(self.ws), [cable])
        self.service.layers = [1]
        self.later()
        self.service.layers = []
        self.mark(None)
        self.later()
        self.assertEqual(self.picks.add.call_args.args[0].lit, cable.cut)

    def test_a_little_more_of_it_waits_once(self):
        self.wait()
        self.mark((100, 100, 800, 500), key="more", steps=("Selection Brush", "Selection Brush"))
        self.later()
        self.press()
        with patch.object(part_wait, "_read"):
            part_wait.act(self.ws, part_wait.WAIT)
        self.assertEqual(len(part_wait._all(self.ws)), 1)

    def test_something_else_done_now_leaves_what_waits(self):
        """Do it now, roughly was said of the sticker, and the cable was forgotten without a word."""
        self.wait()
        self.mark((900, 900, 600, 400), key="sticker", steps=("Deselect", "Selection Brush"))
        self.later()
        self.press()
        part_wait.act(self.ws, part_wait.ROUGHLY)
        self.generate.assert_called_once_with(canvas=True)
        self.assertEqual(len(part_wait._all(self.ws)), 1)

    def test_the_very_thing_done_now_waits_no_more(self):
        self.wait()
        self.later()
        self.press()
        part_wait.act(self.ws, part_wait.ROUGHLY)
        self.assertEqual(part_wait._all(self.ws), [])

    def test_it_goes_with_the_part_it_waited_for(self):
        """Patch without AI was chosen for something else meanwhile, and the cable would have been done with that."""
        for marking in ("same", "back"):
            with self.subTest(marking):
                self.comes.add("people")
                self.mark()
                self.bar.remove_scene = AUTO
                one = part_wait.Waiting("people", "remove", part_wait._front(self.ws), part_wait._marking(self.pc), Mock(),
                                        cut=Cut(Image.new("L", (2000, 1500), 255)))
                self.bar.remove_scene = ""
                with patch.object(self.ws, "_remove_picked") as removed, patch.object(self.ws, "_after_picks"):
                    part_wait._remove(self.ws, one, marking)
                self.assertEqual((self.bar.remove_scene, removed.call_count), (AUTO, int(marking == "same")))

    def test_who_has_chosen_a_method_is_not_asked(self):
        """LaMa by hand: it would have waited for the other part, and then been done by LaMa all the same."""
        self.bar.remove_scene = ""
        with patch.object(self.bar, "_model_ids", {"LaMa": "lama-big"}), patch.object(self.bar.model_choice, "get", return_value="LaMa"):
            self.assertFalse(part_wait.asks(self.ws))

    def test_a_question_is_seen_also_after_a_keep(self):
        """It hung in the air: nothing started, and nothing said why."""
        self.wait()
        self.ws.about = {"tool": "every tool", "said_at": time.monotonic() + 1}
        self.mark((900, 900, 600, 400), key="another", steps=("Deselect", "Selection Brush"))
        self.comes.clear()
        self.later()
        self.assertEqual((part_wait.line(self.ws) or {}).get("actions"), (part_wait.GO_ON, part_wait.STOP))

    def test_go_on_pressed_at_a_bad_moment_counts(self):
        self.wait()
        self.mark((900, 900, 600, 400), key="another", steps=("Deselect", "Selection Brush"))
        self.comes.clear()
        self.later()
        self.ws.drafts["fill"].set("make it white")  # written a second ago, and then she came here
        part_wait._writes(self.ws)
        part_wait.act(self.ws, part_wait.GO_ON)
        self.picks.add.assert_not_called()
        self.ws._part_words = self.ws._part_words[0], float("-inf")
        self.later()
        self.later()
        self.picks.add.assert_called_once()

    def test_go_on_never_takes_something_else_in_its_place(self):
        """The marking could not be read, or the picture was cropped since: then nobody knows any more what was meant."""
        self.wait()
        part_wait._all(self.ws)[0].cut = None
        self.mark((900, 900, 600, 400), key="another", steps=("Deselect", "Selection Brush"))
        self.comes.clear()
        with patch.object(self.ws, "notice") as notice:
            self.later()
            part_wait.act(self.ws, part_wait.GO_ON)
        self.removed.assert_not_called()
        self.assertEqual(part_wait._all(self.ws), [])
        notice.assert_called_once_with(part_wait.LOST)

    def test_without_that_part_nothing_is_removed_roughly(self):
        """She pressed Go on without it in the setup: the part does not come, and is not here either."""
        self.wait()
        wish = Wish(made=1.0, models=["lama-big", "rorem-sdxl"], left_out=["rorem-sdxl"])
        self.comes.clear()
        with patch.object(canvas_start, "setup_here", return_value=SimpleNamespace(wish=wish, until=lambda _part: "a while")):
            self.later()
        self.removed.assert_not_called()
        self.assertEqual(part_wait._all(self.ws), [])


class SelectSecondLook(Rig):
    def setUp(self):
        super().setUp()
        self.queue = self.ws.picks = PickQueue(self.ws)
        self.service.pick.side_effect = ValueError("the test ends here")

    def test_in_select_the_question_is_seen_too(self):
        """Words were typed in Select, and something else was marked while they waited: it hung there without a word, and began as soon
        as that was deselected, however much later."""
        self.ws.navigate("select")
        self.queue.add(Pick("describe", words="the mug"))
        self.mark()
        self.assertIsNone(part_wait.line(self.ws))
        self.comes.clear()
        self.later()
        self.assertEqual((part_wait.line(self.ws) or {}).get("actions"), (part_wait.GO_ON, part_wait.STOP))

    def test_make_exact_is_over_when_its_marking_is_gone(self):
        """"Draw a rough selection first" came out of nowhere, minutes after that thing had been removed."""
        self.ws.navigate("remove")
        self.mark()
        self.queue.add(Pick("exact", tool="remove"))
        self.mark(None)
        self.comes.clear()
        with patch.object(self.ws, "notice") as notice:
            self.later()
        self.assertEqual(part_wait._all(self.ws), [])
        self.assertIsNone(self.queue.told)
        notice.assert_not_called()

    def test_the_background_does_not_trust_an_old_look(self):
        """Select was open before its part had come, and its own look says so until the next one."""
        self.ws.navigate("fill")
        point_at.background(self.ws)
        self.comes.clear()
        wish = Wish(made=1.0, models=["wevisone-vl-2b-int8"], got={"wevisone-vl-2b-int8": 5.0})
        with (patch.object(canvas_start, "setup_here", return_value=SimpleNamespace(wish=wish)),
              patch.object(canvas_start, "select_lacks", return_value=canvas_start.SELECT_NEEDS), patch.object(self.queue, "add") as add):
            self.later()
        self.assertEqual([call.args[0].words for call in add.call_args_list], [point_at.AROUND])

    def test_words_on_selects_card_wait_as_well(self):
        """macOS and Linux, where the slim bar cannot show: the search there is no pick."""
        from roodini_photocraft import canvas_select

        self.ws.navigate("select")
        self.bar.select_view_panel.query.set("the mug")
        card = self.ws.main
        canvas_select._submit(card, "describe", self.pc["documentKey"])
        self.service.start.assert_not_called()
        self.service.selection_preview.assert_not_called()
        self.assertEqual(len(part_wait._all(self.ws)), 1)
        self.comes.clear()
        with patch.object(canvas_select, "_submit") as again:
            self.later()
        again.assert_called_once()
        self.assertEqual(again.call_args.args[1], "describe")


class TheFirstMomentSecondLook(Moment):
    def test_a_crop_brings_no_new_photo(self):
        there = {"canvas": [0, 0, 1536, 824], "dialog": False}
        self.look(100.0, chrome=there, documentKey="doc", history=("Open",))
        small = {**self.mine, "width": 1600}
        self.hand.ways = (Way(101.0, 101.05, ((521, 165),)),)
        self.look(101.2, document=small, tabs=(small,), chrome=there, **self.dot(("Open", "Crop", "Selection Brush")))
        self.assertEqual(self.edits, [])

    def test_nobody_saw_it_come(self):
        """Roodini was hidden, or has just been started: the dot may be there for a long time, and be meant."""
        for ways in ((Way(60.0, 60.1, ((521, 165),)),), None):
            with self.subTest(ways):
                self.edits.clear()
                self.looks.clear()
                self.ws._moment_of = ()
                self.ws._moment_known = {}
                self.hand.ways = ways
                self.look(100.0, document=self.mine, tabs=self.tabs, **self.dot())
                self.assertEqual(self.edits, [])


class OnAnotherComputer(unittest.TestCase):
    """Edit, Remove and Select can each work on a computer of its own."""

    def setUp(self):
        import test_set_up_around as around

        self.around, self.rig = around, around.SelectsPart()
        self.addCleanup(self.rig.doCleanups)
        self.rig.setUp()
        self.rig.rows()
        self.rig.service.setup = around.setup_at(around.LINES["getting"], lesson={})
        own = self.rig.service.app
        self.there = SimpleNamespace(settings=SimpleNamespace(remote_fibo=True, fibo_source="studio"), source_label=lambda: "Studio")
        self.elsewhere = set()
        patched = patch.object(self.rig.service, "app_for", lambda mode: self.there if mode in self.elsewhere else own)
        patched.start()
        self.addCleanup(patched.stop)

    def test_what_edits_computer_has_removes_lacks(self):
        self.elsewhere = {"edit", "fill"}
        self.rig.bar.tab.set("fill")
        self.rig.there(models={"remove": [(self.around.PEOPLE, "RORem")]})
        self.assertIsNotNone(part_wait.lacking(self.rig.ws, "people"))

    def test_a_removal_on_another_computer_waits_for_nothing_here(self):
        self.elsewhere = {"remove"}
        self.rig.there(models={"remove": self.around.LAMA})
        self.assertIsNone(part_wait.lacking(self.rig.ws, "people"))

    def test_select_on_another_computer_lacks_nothing(self):
        self.elsewhere = {"select"}
        self.rig.there(self.around.SMALL)
        self.rig.bar.tab.set("remove")
        self.assertEqual(canvas_start.select_lacks(self.rig.ws), "")


assert world and Picture  # the rigs they stand on


if __name__ == "__main__":
    unittest.main()
