# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.53: Pick on PhotoCraft's own picture (``canvas_live.LivePick``). What lies under the pointer lights up, a click
selects exactly that, and PhotoCraft keeps every press, key and turn of the wheel.

The artist's hand, the looks at PhotoCraft and the clock are stand-ins, and threads run at once, so each test says what
happens in which order. The two windows are real Tk windows on a desktop of their own. No PhotoCraft, no network."""

import random
import sys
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

import test_v53_contract as contract  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402
from roodini_photocraft import canvas_live, canvas_pick, quick_mask, scale, service, tether, wevisone  # noqa: E402
from roodini_photocraft.canvas_live import LivePick  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.live_rules import IDLE  # noqa: E402
from roodini_photocraft.pick_queue import Pick, Told  # noqa: E402
from roodini_photocraft.selection import Outcome, Parts  # noqa: E402
from roodini_photocraft.selection_cache import Answers, Cut  # noqa: E402
from roodini_photocraft.wevisone import EngineNotRunning, NothingFound, WeVisOne  # noqa: E402

SIZE = (600, 400)  # of the picture, as large on the screen
CANVAS = [100, 100, 900, 700]  # in window points, one screen pixel each
CORNER = (200, 200)  # of the picture on the screen, at 100% in the middle of the canvas


def matte(*boxes, size=SIZE, ink=255):
    mask = Image.new("L", size)
    for box in boxes:
        ImageDraw.Draw(mask).ellipse(box, fill=ink)
    return mask


CUP, BOWL = Cut(matte((100, 100, 200, 200))), Cut(matte((300, 150, 500, 350)))
ON_CUP, ON_BOWL, ON_WALL = (350, 350), (600, 450), (250, 550)  # screen pixels


def looked(**more):
    """What the watcher tells of PhotoCraft (menu.DocInfo.snapshot)."""
    found = {"connected": True, "document": {"name": "kitchen.png", "path": "C:/art/kitchen.png", "index": 0,
                                             "width": SIZE[0], "height": SIZE[1]},
             "documentKey": "k1", "selection": None, "quickMask": False, "menuOpen": False, "tool": IDLE,
             "pickMode": None, "stamp": 1, "revision": 1, "flat": True, "chrome": None,
             "view": {"document": [0, "kitchen.png"], "zoom": 1.0, "center": [300.0, 200.0], "canvas": CANVAS,
                      "window": [1000, 800], "ppp": 1.0, "dialog": False, "holes": [[400, 110, 600, 140]],
                      "rulers": False}}
    view = more.pop("view", {})
    found.update(more)
    if found["view"] is not None:
        found["view"] = None if view is None else {**found["view"], **view}
    return found


class Watcher:
    def __init__(self, clock):
        self.clock, self.now, self.looks = clock, looked(tool="Lasso"), []
        self.asked, self.rulers_wanted = 0, False

    def look(self, **more):
        """PhotoCraft is looked at: from now on it is as told."""
        self.now = looked(**{**{"tool": self.now.get("tool")}, **more})
        self.looks.append((self.clock.now, self.now))

    def snapshot(self):
        return self.now

    def looks_since(self, began):
        return [look for look in self.looks if look[0] > began]

    def look_soon(self):
        self.asked += 1


class Hand:
    """hands.Hands, moved by the test."""

    def __init__(self, clock):
        self.clock, self.acts, self.running = clock, [], False
        self.point, self.over, self.ours, self.front = ON_WALL, True, False, True
        self.shift = self.alt = self.pen = self.holding = False
        self.moved = self.turned = self.strayed = float("-inf")
        self.heard = self.pane = None

    def start(self, _tether, view):
        self.running, self.view = True, view

    def stop(self):
        self.running = False

    def take(self):
        acts, self.acts = self.acts, []
        return acts

    def tell(self, kind, what, where="picture", **keys):
        from roodini_photocraft.hands import Placed

        act = Placed(kind, what, self.clock.now, where, self.alt, keys.get("ctrl", False), self.shift)
        act.point = self.point
        self.acts.append(act)


class Tether:
    """PhotoCraft's window, at (0, 0) and 1000 x 800 large."""

    available, hwnd = True, 7

    def __init__(self):
        self.client_rect, self.through, self.under = (lambda: (0, 0, 1000, 800)), [], []
        self.escape, self.wanted, self.known, self.given_back = False, [], True, 0

    def attach(self, _window):
        return True

    def click_through(self, window):
        self.through.append(window)

    def put_under(self, *windows):
        self.under.append(windows)

    def frame_of(self, _window):
        return 77

    def give_back(self):
        self.given_back += 1

    def want(self, _name, on):
        self.wanted.append(on)
        return on

    def has(self, _name):
        return self.known

    def pressed(self, _name):
        pressed, self.escape = self.escape, False
        return pressed


class Lent:
    """lent_tool.LentTool: PhotoCraft has the tool at once, unless the test holds the answers back."""

    def __init__(self, watcher):
        self.watcher, self.use, self.refused, self.theirs = watcher, "", False, {}
        self.log, self.held, self.error = [], None, ""
        self.transforming, self.asked, self.waits, self.hurried = "", float("-inf"), None, 0

    def want(self, use, then=None):
        self.log.append(use or "back")
        self.wait(lambda: self._now(use, then))

    def _now(self, use, then):
        if not self.error:
            if use:
                self.theirs = self.theirs or {"tool": self.watcher.now["tool"]}
            tool = IDLE if use == "pick" else self.theirs.get("tool", IDLE)
            self.watcher.now = {**self.watcher.now, "tool": tool}
            self.use = use
            self.theirs = self.theirs if use else {}
        if then is not None:
            (self.held.append if self.held is not None else lambda fn: fn())(lambda: then(self.error))

    def settle(self, then):
        self.log.append("settle")
        self.wait(lambda: then(""))

    def hurry(self):
        self.hurried += 1

    def wait(self, step):
        """The newest wish: at once, or when the transform is over (``ends``)."""
        self.asked, self.waits = self.watcher.clock.now, None
        if self.transforms:
            self.transforming, self.waits = self.watcher.now["tool"], step
        else:
            step()

    transforms = False  # something is being transformed in PhotoCraft

    def ends(self, late=0.05):
        """It is over, and a moment later PhotoCraft says so."""
        self.transforms, self.transforming = False, ""
        self.watcher.clock.now += late
        step, self.waits, self.asked = self.waits, None, self.watcher.clock.now
        if step is not None:
            step()

    def menu(self, at, then=None):
        self.log.append(("menu", [round(v) for v in at]))
        self.watcher.now = {**self.watcher.now, "tool": self.theirs["tool"]}
        if then is not None:
            then("")


class Now:
    """A thread that runs where it is started."""

    def __init__(self, target, args=(), **_more):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


def attributes(window, *given):
    """Tk's own, without the one that only Windows has: a colour through which one sees what lies below."""
    return None if given[0] == "-transparentcolor" else tk.Wm.wm_attributes(window, *given)


class Case(unittest.TestCase):
    def setUp(self):
        if sys.platform != "win32":
            stack = patch.object(tk.Toplevel, "attributes", attributes)
            stack.start()
            self.addCleanup(stack.stop)
        self.addCleanup(scale.set_scale, scale.set_scale(1.0))
        self.clock = SimpleNamespace(now=100.0)
        self.clock.monotonic = lambda: self.clock.now
        for name, value in (("time", self.clock), ("sys", SimpleNamespace(platform="win32")),
                            ("threading", SimpleNamespace(Thread=Now, Event=threading.Event)),
                            ("_one_scale", lambda _tether: True)):
            stack = patch.object(canvas_live, name, value)
            stack.start()
            self.addCleanup(stack.stop)
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.watcher, self.tether, self.light = Watcher(self.clock), Tether(), ("picture", [CUP, BOWL])
        self.read = True  # the picture has been read
        self.lent = Lent(self.watcher)
        self.service = SimpleNamespace(
            lent=self.lent, layers=[], read_took=0.1, reading=False, app=Mock(), glance=Mock(side_effect=self.glance),
            things=Mock(side_effect=lambda _cancel: self.light),
            state=SimpleNamespace(committing=False, snapshot=lambda: self.job), busy=lambda: False)
        self.job = {"state": "idle", "kind": "", "serial": 0}
        self.picks = contract.picks(refuse=Mock(side_effect=self.refuse), add=Mock(side_effect=self.add))
        self.made = []
        bar = SimpleNamespace(root=self.root, tied=True, tether=self.tether, service=self.service, watcher=self.watcher,
                              fonts=SimpleNamespace(bold="TkDefaultFont"),
                              select_view_panel=SimpleNamespace(operation="replace"))
        self.ws = SimpleNamespace(bar=bar, mode="select", _refiner=None, picks=self.picks, sync=Mock(), notice=Mock())
        self.live = LivePick(self.ws)
        self.hand = self.live.hands = Hand(self.clock)
        self.addCleanup(self.live.destroy)

    def glance(self, _cancel):
        return self.light if self.read else None, self.read

    def add(self, pick):
        self.made.append(pick)
        self.picks.running = pick
        return True

    def refuse(self, text, pick=None):
        self.picks.told = Told("refused", pick, None, text, self.clock.now)

    def done(self, kind="done", **more):
        """The running pick is over."""
        pick, self.picks.running = self.picks.running, None
        outcome = Outcome(pick.action, pick.operation, "k2") if kind == "done" else None
        self.picks.told = Told(kind, pick, outcome, "", self.clock.now)

    # time ----------------------------------------------------------------------------------------------------------

    def tick(self, seconds=0.025):
        self.clock.now += seconds
        self.live._tick()

    def looks(self, times=2, gap=0.05, **more):
        """PhotoCraft is looked at, and Pick takes that in."""
        for _ in range(times):
            self.clock.now += gap
            self.watcher.look(**more)
            self.tick(0.005)

    def begin(self, **more):
        """Pick is on, and everything known."""
        self.watcher.look(**{"tool": "Lasso", **more})
        more.pop("tool", None)
        self.live.begin()
        self.tick()
        self.looks(2, **more)
        self.tick()

    def press(self, at=None, what="left", **keys):
        if at is not None:
            self.hand.point = at
        self.hand.shift, self.hand.alt = keys.get("shift", False), keys.get("alt", False)
        self.hand.tell("press", what, keys.get("where", "picture"))

    def click(self, at, what="left", **keys):
        self.press(at, what, **keys)
        self.clock.now += 0.06
        self.hand.tell("release", what, keys.get("where", "picture"))
        self.tick()

    def lit(self):
        """What the light shows: the objects in the window."""
        shown = self.live._on_screen.get("lit") or []
        return [one for one, picture in self.live._pictures.items() if picture in shown]


class TheLight(Case):
    def test_it_follows_the_pointer(self):
        self.begin()
        self.assertEqual((self.lit(), self.live.on), ([], True))
        for at, cut in ((ON_CUP, CUP), (ON_BOWL, BOWL)):
            self.hand.point = at
            self.tick()
            self.tick()
            self.assertEqual(self.lit(), [(cut, canvas_live.COLOURS["replace"])])
        self.hand.point = ON_WALL
        self.tick()
        self.assertEqual(self.lit(), [])

    def test_it_lies_on_its_object(self):
        """The tint of a drawn object covers it on the screen, at any zoom and place, and never lies beside it."""
        self.begin()
        for zoom, center in ((1.0, [300.0, 200.0]), (0.37, [300.0, 200.0]), (2.6, [140.0, 160.0]),
                             (7.0, [150.0, 150.0])):
            with self.subTest(zoom):
                self.looks(9, view={"zoom": zoom, "center": center})
                view, window, size, box = where = self.live._where
                tint, line, left, top = canvas_live.drawn(CUP, "#8af1dd", where)
                self.assertEqual(tint.size, line.size)
                for spot, inside in (((150, 150), True), ((110, 150), True), ((90, 150), False), ((106, 106), False)):
                    at = canvas_pick.to_screen(view, window, size, (spot[0] / SIZE[0], spot[1] / SIZE[1]))
                    x, y = round(at[0]) - box[0] - left, round(at[1]) - box[1] - top
                    if 0 <= x < tint.width and 0 <= y < tint.height:
                        self.assertEqual(tint.getpixel((x, y)) == (0x8A, 0xF1, 0xDD), inside, spot)
                    else:
                        self.assertFalse(inside and box[0] <= at[0] < box[2] and box[1] <= at[1] < box[3], spot)
                self.assertLess(tint.width, box[2] - box[0] + 40)  # never larger than the canvas

    def test_it_is_drawn_as_a_click_loads_it(self):
        """The model is sure of the plate and less so of the cookies on it."""
        plate = matte((100, 100, 300, 300))
        ImageDraw.Draw(plate).ellipse((150, 150, 250, 250), fill=40)
        cut = Cut(plate)
        self.assertEqual(cut.clean().getpixel((200, 200)), 255)
        self.begin()
        tint, _line, left, top = canvas_live.drawn(cut, "#8af1dd", self.live._where)
        middle = CORNER[0] - CANVAS[0] + 200 - left, CORNER[1] - CANVAS[1] + 200 - top
        self.assertEqual(tint.getpixel(middle), (0x8A, 0xF1, 0xDD))

    def test_out_of_sight_is_not_drawn(self):
        self.begin()
        self.looks(9, view={"zoom": 8.0, "center": [500.0, 350.0]})
        self.assertIsNone(canvas_live.drawn(CUP, "#8af1dd", self.live._where))

    def test_the_modes_have_their_colours_and_signs(self):
        self.begin()
        self.hand.point = ON_CUP
        for shift, alt, mode in ((True, False, "add"), (False, True, "subtract"), (True, True, "intersect")):
            self.hand.shift, self.hand.alt = shift, alt
            self.tick()
            self.tick()
            self.assertEqual(self.lit(), [(CUP, canvas_live.COLOURS[mode])])
            self.assertEqual(self.live._on_screen["sign"], (*ON_CUP, mode))
        self.hand.shift = self.hand.alt = False
        self.tick()
        self.assertIsNone(self.live._on_screen["sign"])
        self.live.set_mode("add")
        self.tick()
        self.assertEqual((self.live.mode, self.live._on_screen["sign"][2]), ("add", "add"))

    def test_none_over_roodini_beside_the_picture_or_on_its_scroll_bars(self):
        self.begin()
        for change in ({"over": False}, {"over": False, "ours": True}, {"point": (150, 150)}, {"point": (895, 400)}):
            self.hand.point, self.hand.over = ON_CUP, True
            self.tick()
            self.tick()
            self.assertTrue(self.lit())
            with self.subTest(change):
                for name, value in change.items():
                    setattr(self.hand, name, value)
                self.tick()
                self.assertEqual(self.lit(), [])
                self.hand.ours = False

    def test_the_light_goes_when_the_wheel_turns(self):
        self.begin()
        self.hand.point = ON_CUP
        self.tick()
        self.tick()
        self.assertTrue(self.lit())
        self.clock.now += 0.02
        self.hand.turned, asked = self.clock.now, self.watcher.asked
        self.tick()
        self.assertEqual(self.lit(), [])
        self.assertGreater(self.watcher.asked, asked)  # a look is asked for at once
        self.looks(1, view={"center": [250.0, 200.0]})
        self.assertEqual(self.lit(), [])  # it moves
        self.looks(1, view={"center": [250.0, 200.0]})
        self.hand.point = (ON_CUP[0] + 50, ON_CUP[1])
        self.tick()
        self.tick()
        self.assertEqual([cut for cut, _colour in self.lit()], [CUP])  # back, on its object

    def test_shift_and_alt_hide_the_wheel_so_it_looks_more_often(self):
        """A key that is held repeats, and Windows tells of that as of the wheel."""
        self.begin()
        self.hand.point = ON_CUP
        self.looks(4)
        asked = self.watcher.asked
        for _ in range(20):
            self.tick()
        self.assertEqual(self.watcher.asked, asked)  # nothing is asked for while the hand rests
        self.hand.alt = True
        self.tick()
        self.tick()
        self.assertTrue(self.lit())
        self.assertGreater(self.watcher.asked, asked)

    def test_after_a_zoom_it_waits_until_photocraft_got_there(self):
        self.begin()
        self.hand.point = ON_CUP
        self.looks(2, view={"zoom": 1.2})
        self.assertEqual(self.lit(), [])
        self.tick(0.3)
        self.tick()
        self.assertTrue(self.lit())

    def test_quick_mask_has_no_light_and_no_pick(self):
        self.begin()
        self.hand.point = ON_CUP
        self.looks(1, quickMask=True)
        self.assertEqual((self.lit(), self.live.on), ([], True))
        self.click(ON_CUP)
        self.looks(1, quickMask=True)
        self.assertEqual((self.made, self.live.presses), ([], []))

    def test_an_object_that_was_just_picked_stays_dark_until_the_pointer_leaves_it(self):
        """PhotoCraft's own outline shows there now."""
        self.begin()
        self.click(ON_CUP)
        self.looks(1)
        self.assertEqual(self.lit(), [(CUP, canvas_live.COLOURS["replace"])])  # lit until it is in
        self.done()
        self.looks(1, documentKey="k2")
        self.tick()
        self.assertEqual(self.lit(), [])
        self.hand.point = (ON_CUP[0] + 20, ON_CUP[1])
        self.tick()
        self.tick()
        self.assertEqual(self.lit(), [])
        self.hand.alt = True  # it can be taken away again
        self.tick()
        self.tick()
        self.assertEqual(self.lit(), [(CUP, canvas_live.COLOURS["subtract"])])
        self.hand.alt = False
        for at in (ON_WALL, ON_CUP):
            self.hand.point = at
            self.tick()
            self.tick()
        self.assertTrue(self.lit())

    def test_where_nothing_lights_up_it_says_that_a_click_helps(self):
        self.hand.point = ON_CUP
        self.begin()
        self.hand.point, self.hand.moved = ON_WALL, self.clock.now
        self.tick()
        self.assertFalse(self.live.unlit)  # only passing by
        self.clock.now += canvas_live.PLAIN_REST
        self.tick()
        self.assertTrue(self.live.unlit)
        self.hand.moved = self.clock.now
        self.tick()
        self.assertTrue(self.live.unlit)  # a hand is never quite still: the line does not flicker
        self.hand.point = ON_CUP
        self.tick()
        self.assertFalse(self.live.unlit)

    def test_the_next_object_lights_up_at_once(self):
        """The hand has gone on before the pick is in: only what was picked stays dark, not what is under it now."""
        self.begin()
        for pick in (Pick("click", target=(0.25, 0.375), lit=CUP), Pick("click", target=(0.25, 0.375)),
                     Pick("box", target=(0.1, 0.2, 0.4, 0.6))):
            with self.subTest(pick.action, lit=pick.lit is not None):
                self.hand.point = ON_BOWL
                self.picks.running = pick
                self.done()
                for _ in range(3):
                    self.tick()
                self.assertEqual([cut for cut, _colour in self.lit()], [BOWL])

    def test_it_lights_up_again_once_the_pick_is_undone(self):
        self.begin()
        self.click(ON_CUP)
        self.looks(1)
        self.done()
        self.looks(1)  # PhotoCraft has not shown it yet
        for key, shown in (("k2", []), ("k2", []), ("k3", [CUP])):  # as the pick left it; then Ctrl+Z
            self.looks(1, documentKey=key)
            self.tick()
            self.tick()
            self.assertEqual([cut for cut, _colour in self.lit()], shown, key)

    def test_a_picture_that_cannot_be_looked_at_is_asked_for_now_and_then(self):
        """With a dialog open over a picture that has changed, for minutes perhaps."""
        self.begin()
        self.hand.point = ON_CUP
        glance = self.service.glance
        glance.reset_mock()
        glance.side_effect = ControlError("a dialog is open")
        self.looks(1, documentKey="k9")
        for _ in range(20):  # half a second
            self.tick()
        self.assertIn(glance.call_count, (2, 3))
        glance.side_effect = self.glance
        self.tick(0.3)
        self.looks(2, documentKey="k9")
        self.tick()
        self.assertEqual([cut for cut, _colour in self.lit()], [CUP])

    def test_it_lights_up_when_pick_goes_on_again(self):
        """That pick is long over, whatever is selected by now."""
        self.begin()
        self.click(ON_CUP)
        self.looks(1)
        self.done()
        self.looks(2, documentKey="k2")
        self.assertEqual(self.lit(), [])
        self.live.hide()
        self.hand.point = ON_WALL
        self.begin(documentKey="k5")
        self.hand.point = ON_CUP
        self.tick()
        self.tick()
        self.assertEqual([cut for cut, _colour in self.lit()], [CUP])

    def test_what_was_picked_before_anything_lit_up_stays_dark_too(self):
        self.begin()
        for pick in (Pick("click", target=(0.25, 0.375)), Pick("box", target=(0.1, 0.2, 0.4, 0.6))):
            with self.subTest(pick.action):
                self.hand.point = ON_CUP
                self.picks.running = pick
                self.done()
                for _ in range(3):
                    self.tick()
                self.assertEqual(self.lit(), [])
                for at in (ON_WALL, ON_CUP):
                    self.hand.point = at
                    self.tick()
                    self.tick()
                self.assertTrue(self.lit())

    def test_the_objects_of_another_picture_light_nothing_up(self):
        """While a pick runs nothing is asked, and the artist may have gone to another picture."""
        self.light = service.Light(("picture", [CUP, BOWL]))
        self.light.picture = ("C:/art/kitchen.png", "kitchen.png", *SIZE)
        self.begin()
        self.click(ON_CUP)
        self.looks(1)
        other = {"document": {"name": "b.png", "path": "C:/art/b.png", "index": 1, "width": SIZE[0], "height": SIZE[1]},
                 "documentKey": "b1", "view": {"document": [1, "b.png"]}}
        self.hand.point = ON_BOWL
        self.looks(4, **other)
        self.assertEqual(self.lit(), [])
        self.clock.now += 1
        self.click(ON_BOWL)
        self.looks(1, **other)
        self.assertEqual((self.made[-1].picture[1], self.made[-1].lit), ("b.png", None))
        self.done()
        self.hand.point = ON_CUP
        self.looks(4)  # and back
        self.tick()
        self.assertEqual([cut for cut, _colour in self.lit()], [CUP])

    def test_letting_go_of_shift_or_alt_lights_nothing_up(self):
        """They are let go with the click. What they did shows, not what the next click would do."""
        self.begin()
        for number, (key, shown) in enumerate((("shift", "subtract"), ("alt", "add"))):
            with self.subTest(key):
                self.hand.point = ON_WALL
                self.tick()
                self.click(ON_CUP, **{key: True})
                self.looks(1, documentKey=f"k{number}")
                self.done()
                self.hand.shift = self.hand.alt = False
                self.looks(1, documentKey=f"n{number}")
                self.tick()
                self.tick()
                self.assertEqual(self.lit(), [])
                self.hand.alt, self.hand.shift = key == "shift", key == "alt"  # the other key: that would do something
                self.tick()
                self.tick()
                self.assertEqual(self.lit(), [(CUP, canvas_live.COLOURS[shown])])
                self.hand.shift = self.hand.alt = False
                self.tick()
                self.assertEqual(self.lit(), [])
                self.hand.over, self.hand.ours = False, True  # to Roodini's bar and back
                self.tick()
                self.hand.over, self.hand.ours = True, False
                self.tick()
                self.tick()
                self.assertEqual(self.lit(), [(CUP, canvas_live.COLOURS["replace"])])

    def test_what_hangs_on_the_last_object_lights_up_and_stays(self):
        self.begin()
        leash = Cut(matte((200, 140, 290, 160)))
        self.picks.parts = Parts(leash, CUP)
        self.tick()
        self.tick()
        self.assertEqual(self.lit(), [(leash, canvas_live.COLOURS["add"])])
        self.picks.parts = None
        self.tick()
        self.assertEqual(self.lit(), [])

    def test_light_and_click_choose_the_same_object(self):
        """Thin, small, faint and nested things, and points beside them: the light, a click on what is lit, and a click
        that has to ask are all chosen by wevisone.choose."""
        rng, same = random.Random(5), 0
        for _scene in range(6):
            mattes = []
            for _ in range(12):
                mask = Image.new("L", SIZE, rng.choice((0, 0, 3)))
                draw = ImageDraw.Draw(mask)
                x, y, ink = rng.randrange(SIZE[0] - 60), rng.randrange(SIZE[1] - 60), rng.choice((255, 255, 90))
                if rng.random() < 0.3:
                    draw.line((x, y, x + rng.randrange(20, 200), y + rng.randrange(-60, 60)), fill=ink, width=1)
                else:
                    draw.ellipse((x, y, x + rng.randrange(4, 220), y + rng.randrange(4, 180)), fill=ink)
                mattes.append(mask.filter(ImageFilter.GaussianBlur(1)) if rng.random() < 0.5 else mask)
            cuts = [Cut(mask) for mask in mattes]
            self.live.things = "picture", cuts
            for _ in range(250):
                point = rng.random(), rng.random()
                self.live._spot = "picture", point
                lit = self.live._hovered("replace")
                try:
                    asked = wevisone.choose_matte(mattes, point)
                except NothingFound:
                    asked = None
                self.assertEqual(asked is None, lit is None)
                if lit is not None:
                    self.assertEqual(lit.clean().tobytes(), asked.tobytes())
                    same += 1
        self.assertGreater(same, 200)


class ThePicks(Case):
    def test_a_click_selects_exactly_what_is_lit(self):
        self.begin()
        self.click(ON_CUP)
        self.assertEqual(self.made, [])  # PhotoCraft has not answered yet
        self.assertEqual(self.live._on_screen["spots"], [(*ON_CUP, canvas_live.COLOURS["replace"])])  # the dot is there
        self.assertGreater(self.watcher.asked, 0)
        self.looks(1)
        (pick,) = self.made
        self.assertEqual((pick.action, pick.operation, pick.lit, pick.source), ("click", "replace", CUP, "picture"))
        self.assertEqual([round(v, 3) for v in pick.target], [0.25, 0.375])
        self.assertEqual(pick.picture, ("C:/art/kitchen.png", "kitchen.png", *SIZE))

    def test_the_keys_of_the_press_count(self):
        self.begin()
        for keys, mode in (({"shift": True}, "add"), ({"alt": True}, "subtract"),
                           ({"shift": True, "alt": True}, "intersect")):
            self.clock.now += 1
            self.click(ON_CUP, **keys)
            self.hand.shift = self.hand.alt = False  # let go before PhotoCraft answers
            self.looks(1)
            self.assertEqual(self.made[-1].operation, mode)

    def test_where_nothing_is_lit_the_model_is_asked(self):
        self.begin()
        self.click(ON_WALL)
        self.looks(1)
        self.assertEqual((self.made[0].lit, self.made[0].source), (None, None))

    def test_a_light_from_an_older_picture_is_not_used(self):
        self.begin()
        self.light, self.read = None, False  # the artist painted: the picture has to be read again
        self.hand.over = False
        self.looks(1, documentKey="k9")
        self.tick()
        self.hand.over = True
        self.hand.moved = self.clock.now
        self.click(ON_CUP)
        self.assertEqual(self.lit(), [])
        self.looks(1, documentKey="k9")
        self.assertIsNone(self.made[0].lit)

    def test_a_box(self):
        self.begin()
        self.press((330, 330))
        self.tick()
        self.hand.point = (331, 332)
        self.tick()
        self.assertIsNone(self.live._on_screen.get("box"))  # a hand is never quite still
        self.hand.point = (420, 440)
        self.looks(1)
        self.assertEqual(self.live._on_screen["box"], (330, 330, 420, 440, canvas_live.COLOURS["replace"]))
        self.assertEqual(self.lit(), [])
        self.hand.tell("release", "left")
        self.tick()
        self.assertEqual(self.made, [])  # placed with the first look after its end
        self.looks(1)
        (pick,) = self.made
        self.assertEqual((pick.action, pick.lit), ("box", None))
        self.assertEqual([round(v, 3) for v in pick.target], [0.217, 0.325, 0.367, 0.6])

    def loop(self, *points):
        """Press at the first, come by the others, let go at the last."""
        self.press(points[0])
        self.tick()
        for point in points[1:]:
            self.hand.point = point
            self.tick()

    def test_a_loop_means_the_box_round_all_of_it(self):
        """As with a lasso: the hand ends where it began. It used to be the little box between the two ends."""
        self.begin()
        self.loop((340, 330), (420, 335), (430, 400), (400, 440), (335, 430), (330, 360), (345, 336))
        self.looks(1)
        self.assertEqual(self.live._on_screen["box"], (330, 330, 430, 440, canvas_live.COLOURS["replace"]))
        self.hand.tell("release", "left")
        self.looks(1)
        (pick,) = self.made
        self.assertEqual((pick.action, pick.lit), ("box", None))
        self.assertEqual([round(v, 3) for v in pick.target], [0.217, 0.325, 0.383, 0.6])

    def test_a_box_that_was_drawn_too_large_and_taken_back_is_the_one_it_ends_as(self):
        self.begin()
        self.loop((330, 330), (430, 440), (480, 470), (420, 440))
        self.looks(1)
        self.assertEqual(self.live._on_screen["box"], (330, 330, 420, 440, canvas_live.COLOURS["replace"]))
        self.hand.tell("release", "left")
        self.looks(1)
        self.assertEqual([round(v, 3) for v in self.made[0].target], [0.217, 0.325, 0.367, 0.6])

    def test_a_hand_that_trembled_clicked(self):
        """All round the place, but no wider than a hand trembles."""
        self.begin()
        x, y = ON_CUP
        self.loop((x, y), (x + 7, y + 1), (x + 6, y + 8), (x - 3, y + 6), (x + 1, y))
        self.hand.tell("release", "left")
        self.looks(1)
        (pick,) = self.made
        self.assertEqual((pick.action, pick.lit), ("click", CUP))

    def test_a_hand_that_slipped_in_a_straight_line_clicked(self):
        """That is no box. Nor was it beside the picture."""
        self.begin()
        self.press(ON_CUP)
        self.looks(1)
        self.hand.point = (ON_CUP[0], ON_CUP[1] + 9)
        self.hand.tell("release", "left")
        self.looks(1)
        (pick,) = self.made
        self.assertEqual((pick.action, pick.lit), ("click", CUP))
        self.assertEqual([round(v, 3) for v in pick.target], [0.25, 0.375])

    def test_a_box_on_a_picture_that_moved_meanwhile(self):
        self.begin()
        self.press((330, 330))
        self.looks(1)
        self.hand.point = (420, 440)
        self.looks(3, view={"center": [250.0, 200.0]})
        self.hand.tell("release", "left")
        self.tick()
        self.looks(1, view={"center": [250.0, 200.0]})
        self.assertEqual((self.made, self.picks.told.text), ([], canvas_live.MOVING))

    def test_a_double_click_counts_once(self):
        self.begin()
        for _ in range(3):
            self.click(ON_CUP)
            self.clock.now += 0.1
        self.looks(1)
        self.assertEqual(len(self.made), 1)
        self.clock.now += 0.1
        self.click(ON_BOWL)  # another place
        self.looks(1)
        self.assertEqual(len(self.made), 2)
        self.clock.now += 0.6
        self.click(ON_BOWL)  # and a click of its own
        self.looks(1)
        self.assertEqual(len(self.made), 3)

    def test_a_click_right_after_a_zoom(self):
        self.begin()
        self.looks(1, view={"zoom": 2.0})
        self.click(ON_CUP)
        self.looks(1, view={"zoom": 2.0})
        self.assertEqual((self.made, self.picks.told.text), ([], canvas_live.MOVING))

    def test_a_click_beside_the_picture_on_the_canvas(self):
        self.begin()
        self.click((150, 150))
        self.looks(1)
        self.assertEqual((self.made, self.picks.told.text), ([], canvas_pick.OUTSIDE))
        self.assertIn((150, 150, canvas_pick.WARN), self.live._on_screen["spots"])  # where it was
        self.tick(canvas_live.SHOWN + 0.1)
        self.assertEqual(self.live._on_screen["spots"], [])

    def test_what_waits_and_what_was_not_found_stay_marked(self):
        self.begin()
        waiting = Pick("box", "add", (0.1, 0.1, 0.2, 0.2), picture=("C:/art/kitchen.png", "kitchen.png", *SIZE))
        self.click(ON_WALL)
        self.looks(1)
        self.picks.waiting = (waiting,)
        self.tick()
        self.assertEqual(self.live._on_screen["spots"], [(*ON_WALL, canvas_live.COLOURS["replace"]),
                                                         (260, 240, 320, 280, canvas_live.COLOURS["add"])])
        self.picks.waiting = ()
        self.done("nothing")
        self.tick()
        self.assertEqual(self.live._on_screen["spots"], [(*ON_WALL, canvas_pick.WARN)])

    def test_the_first_clicks_need_no_light(self):
        """Pick was just switched on: PhotoCraft may not even have the tool yet."""
        self.lent.held = []
        self.watcher.look(tool="Lasso")
        self.live.begin()
        self.tick()
        self.clock.now += 0.02
        self.looks(1, tool="Lasso")
        self.looks(1, tool="Lasso")
        self.click(ON_CUP)
        self.looks(1, tool="Lasso")
        self.assertEqual((self.made, len(self.live.presses), self.live.on), ([], 1, True))
        self.lent.held.pop()()
        self.tick()
        self.looks(1, tool=IDLE)
        self.assertEqual(len(self.made), 1)

    def test_a_click_and_at_once_a_tools_letter(self):
        """PhotoCraft was busy: both are known when its first look comes back. The click goes in, Pick is off."""
        self.begin()
        self.click(ON_CUP)
        self.hand.tell("key", "L", "")
        self.hand.tell("up", "L", "")
        self.looks(2, 0.5, tool="Lasso")
        self.assertEqual([(pick.action, pick.lit) for pick in self.made], [("click", CUP)])
        self.assertEqual((self.live.picking, self.live.why, self.picks.told), (False, "Lasso tool", None))

    def test_a_press_that_was_photocrafts_is_dropped_without_a_word(self):
        self.begin()
        self.hand.tell("key", "space")
        self.click(ON_CUP)
        self.hand.tell("up", "space")
        self.looks(2)
        self.assertEqual((self.made, self.picks.told), ([], None))

    def test_a_click_on_a_layer_and_at_once_on_the_picture(self):
        self.begin()
        self.hand.tell("press", "left", "beside")
        self.hand.tell("release", "left", "beside")
        self.tick()
        self.click(ON_CUP)
        self.looks(1, stamp=2, revision=2, documentKey="k2")  # another layer is chosen
        self.assertEqual(len(self.made), 1)
        self.assertTrue(self.live.on)

    def test_the_click_that_wakes_it_up_is_not_lost(self):
        """After a click on the tab in front, say, Pick rests, and the bar says to click the picture."""
        for menu in (None, True):  # and with a menu of PhotoCraft's still open, whose row lay there
            with self.subTest(menu=menu):
                self.made.clear()
                self.picks.running, self.ws._menu = None, None
                self.begin()
                self.hand.tell("press", "left", "beside")
                self.hand.tell("release", "left", "beside")
                self.looks(1, 0.6)
                self.assertFalse(self.live.on)
                self.ws._menu = menu
                self.click(ON_CUP)
                self.looks(1)
                self.assertEqual(self.made, [], "nobody knows yet what lay there")
                self.looks(1, 0.6)
                self.assertEqual([(pick.action, pick.lit) for pick in self.made], [] if menu else [("click", CUP)])
                self.live.hide()

    def test_a_pick_that_goes_in_is_no_choice_of_the_artists(self):
        self.begin()
        self.click(ON_CUP)
        self.looks(1)
        self.hand.tell("press", "left", "beside")  # History opens from its icon meanwhile
        self.hand.tell("release", "left", "beside")
        self.service.state.committing = True
        self.tick()
        self.service.state.committing = False
        self.done()
        self.looks(1, stamp=2, revision=2, documentKey="k2")
        self.looks(1, 0.6, stamp=2, revision=2, documentKey="k2")
        self.assertTrue(self.live.turn.aside)
        self.assertFalse(self.live.on)


    def test_a_window_that_photocraft_counts_as_no_dialog(self):
        """Its updates window, and the question about shortcuts at a first start."""
        self.begin()
        over = {"chrome": {"dialog": True, "tab": None}}
        self.looks(1, **over)
        self.hand.point = ON_CUP
        self.tick()
        self.assertEqual(self.lit(), [])
        self.click(ON_CUP)
        self.looks(1, **over)
        self.assertEqual((self.made, self.live.presses), ([], []))


class TheFirstLook(Case):
    def setUp(self):
        super().setUp()
        self.read, self.light = False, None
        self.found = "picture", [CUP]
        self.service.things.side_effect = lambda _cancel: self.found

    def begin(self, **more):
        self.hand.over = False  # the pointer is somewhere else
        super().begin(**more)
        self.hand.over, self.hand.moved = True, self.clock.now

    def rest(self, seconds):
        self.hand.moved = self.clock.now
        steps = max(1, round(seconds / 0.05))
        for _ in range(steps):
            self.looks(1, **self.more)

    def test_one_layer_when_the_pointer_first_rests_on_it(self):
        self.more = {}
        self.begin()
        self.hand.over = False
        self.rest(0.5)
        self.service.things.assert_not_called()  # the pointer is somewhere else
        self.hand.over, self.hand.point = True, ON_CUP
        self.rest(0.2)
        self.service.things.assert_called_once()
        self.tick()
        self.tick()
        self.assertEqual([cut for cut, _colour in self.lit()], [CUP])

    def test_layers_are_read_only_after_a_second_of_rest(self):
        self.more = {"flat": False}
        self.begin(flat=False)
        self.hand.point = ON_CUP
        self.rest(0.7)
        self.hand.holding = True
        self.rest(1.2)  # a key is down
        self.service.things.assert_not_called()
        self.hand.holding = False
        self.rest(1.15)
        self.service.things.assert_called_once()

    def test_a_picture_that_took_long_is_not_read_by_pointing(self):
        self.more = {"flat": False}
        self.service.read_took = 3.5
        self.begin(flat=False)
        self.hand.point = ON_CUP
        self.rest(2)
        self.service.things.assert_not_called()
        self.click(ON_CUP)
        self.looks(1, flat=False)
        self.assertEqual(len(self.made), 1)
        self.read = True  # the click has read it
        self.done()
        self.looks(1, documentKey="k2", flat=False)
        self.tick()
        self.service.things.assert_called_once()

    def test_the_look_never_starts_an_engine(self):
        """The line says that nothing lights up; asked again after half a minute, or after a pick."""
        self.more = {}
        self.service.things.side_effect = EngineNotRunning("not running")
        self.begin()
        self.hand.point = ON_CUP
        self.rest(0.3)
        self.assertTrue(self.live.dark)
        self.assertFalse(self.live.looking)
        self.rest(5)
        self.assertEqual(self.service.things.call_count, 1)
        self.click(ON_CUP)
        self.looks(1)
        self.assertEqual(len(self.made), 1)  # that one starts it
        self.read = True
        self.service.things.side_effect = lambda _cancel: self.found
        self.done()
        self.looks(1, documentKey="k2")
        self.tick()
        self.tick()
        self.assertEqual((self.service.things.call_count, self.live.dark), (2, False))

    def test_closing_select_ends_it(self):
        ends = []

        def things(cancel):
            ends.append(cancel)
            raise RuntimeError("busy")

        self.more = {}
        self.service.things.side_effect = things
        self.begin()
        self.hand.point = ON_CUP
        with patch.object(self.live, "_answered"):  # it goes on
            self.rest(0.3)
            self.assertTrue(self.live.looking)
            self.assertFalse(ends[0]())
            self.live.hide()
        self.assertTrue(ends[0]())
        self.assertFalse(self.live.looking)

    def test_an_answer_for_another_picture_is_asked_for_again(self):
        """The artist went to it and came back while the question ran."""
        self.more = {}
        self.begin()
        self.found = service.Light(("other", [BOWL]))
        self.found.picture = ("C:/art/b.png", "b.png", *SIZE)
        self.hand.point = ON_CUP
        self.rest(0.2)
        self.assertEqual(self.service.things.call_count, 1)
        self.assertEqual(self.lit(), [])
        self.found = "picture", [CUP]
        for _ in range(4):
            self.tick()
        self.assertEqual(self.service.things.call_count, 2)
        self.assertEqual([cut for cut, _colour in self.lit()], [CUP])

    def test_nothing_is_read_while_a_menu_may_be_open(self):
        self.more = {}
        self.begin()
        self.hand.point = ON_CUP
        self.hand.tell("press", "left", "menu")
        self.hand.tell("release", "left", "menu")
        self.rest(1)
        self.service.things.assert_not_called()


class OnAndOff(Case):
    def test_it_begins_with_the_mode_of_the_artists_tool(self):
        for tool, mode, begins in (("Lasso", "add", "add"), ("Brush", None, "replace"), (IDLE, "subtract", "replace")):
            with self.subTest(tool):
                self.watcher.now = looked(tool=tool, pickMode=mode)
                self.ws.bar.select_view_panel.operation = "intersect"
                self.live.begin()
                self.assertEqual((self.live.mode, self.live.why, self.hand.running), (begins, "", True))
                self.live.hide()

    def test_the_button(self):
        self.watcher.look(tool="Lasso")
        self.assertEqual((self.live.on, self.live.why), (False, "never"))
        self.live.toggle()
        self.assertTrue(self.live.on)
        self.live.toggle()
        self.assertEqual((self.live.on, self.live.why, self.hand.running), (False, "", False))
        self.assertEqual(self.lent.log, ["pick", "back"])
        self.assertIsNone(self.live._timer)

    def test_without_its_model_photocraft_keeps_its_tool(self):
        """Nothing could light up, and the artist would stand there with a tool that does nothing."""
        self.watcher.look(tool="Lasso")
        with patch.object(canvas_live.canvas_start, "select_lacks", return_value="It is here in 3 minutes."):
            self.live.begin()  # Select was opened: its line says what is missing
            self.assertEqual((self.live.on, self.hand.running, self.lent.log), (False, False, []))
            self.ws.notice.assert_not_called()
            self.live.toggle()  # Pick was pressed
            self.assertEqual((self.live.on, self.lent.log), (False, []))
            self.ws.notice.assert_called_once_with("It is here in 3 minutes.")
        self.live.toggle()  # now it is here
        self.assertEqual((self.live.on, self.lent.log), (True, ["pick"]))
        self.ws.notice.assert_called_once()

    def test_pressing_it_ends_a_rest(self):
        self.begin()
        self.hand.tell("press", "left", "beside")
        self.hand.tell("release", "left", "beside")
        self.tick()
        self.looks(1, 0.6)
        self.looks(1, 0.6)
        self.assertEqual((self.live.on, self.live.picking), (False, True))
        self.live.toggle()
        self.tick()
        self.looks(2)
        self.assertTrue(self.live.on)
        self.assertEqual(self.lent.log, ["pick", "settle", "pick"])  # settle: was it a transform's button?

    def test_pick_goes_off_for(self):
        """Everything that ends it, what PhotoCraft's tool is then, and what the bar says."""

        def chosen():
            old = self.watcher.now
            for _ in range(2):  # one look can still show a letter's tool, just let go
                self.clock.now += 0.05
                self.watcher.look(tool="Gradient")
            with patch.object(self.watcher, "snapshot", return_value=old):  # the looks came right after the question
                self.tick()

        def painted():
            self.lent.use = "add"
            self.looks(2, tool="SelectionBrush")

        def unknown():
            self.looks(1, view=None)
            self.live.update()
            self.assertTrue(self.live.picking)  # a zoom to fit takes a moment
            self.looks(1, 1.6, view=None)
            self.live.update()

        def change(**more):
            def act():
                for name, value in more.items():
                    setattr(self.ws if hasattr(self.ws, name) else self.service, name, value)
                self.live.update()
            return act

        def run():
            self.job = {"state": "running", "kind": "fill", "serial": 5}
            self.live.update()

        table = {
            "the button": (self.live.toggle, "back", ""),
            "Esc": (self.live.escape, "back", ""),
            "a tool chosen in PhotoCraft": (chosen, "back", "Gradient tool"),
            "Paint": (painted, None, ""),
            "another tool of Roodini's": (change(mode="fill"), "back", ""),
            "its Refine card": (change(_refiner=object()), "back", ""),
            "results that wait": (change(layers=[1]), "back", ""),
            "a run": (run, "back", ""),
            "a hidden Roodini": (self.live.hide, "back", ""),
            "a view that cannot be told": (unknown, "back", ""),
        }
        for name, (end, given, why) in table.items():
            with self.subTest(name):
                self.ws.mode, self.ws._refiner, self.service.layers, self.job = "select", None, [], {"state": "idle"}
                self.lent.use, self.lent.theirs = "", {}
                self.watcher.looks.clear()
                self.begin()
                self.assertTrue(self.live.on)
                self.lent.log.clear()
                end()
                self.assertEqual((self.live.on, self.live.picking, self.live.why), (False, False, why))
                self.assertEqual(self.lent.log, [given] if given else [])
                self.assertFalse(self.hand.running)
                self.assertFalse(self.live.shown)

    def test_a_connection_check_and_a_grow_do_not_end_it(self):
        """The one keeps the service busy without a job, the other is one that changes the selection."""
        self.begin()
        self.service.busy = lambda: True
        for job in ({"state": "idle", "kind": "", "serial": 0}, {"state": "running", "kind": "select", "serial": 5}):
            self.job = job
            self.live.update()
            self.assertTrue(self.live.on)

    def test_never_where_something_else_has_the_picture(self):
        self.watcher.look(tool="Lasso")
        self.service.layers = [1]
        self.live.begin()
        self.assertEqual((self.live.on, self.live.why, self.lent.log), (False, "never", []))

    def test_an_older_photocraft_keeps_the_old_card(self):
        self.lent.error, self.watcher.now = "unknown tool `EditToolbar`", looked(tool="Lasso")
        self.assertTrue(canvas_live.usable(self.ws, self.watcher.now))
        self.live.begin()
        self.lent.refused = True
        self.tick()
        self.assertFalse(self.live.on)
        self.ws.notice.assert_not_called()  # nothing is wrong: the card with the preview is there
        self.assertFalse(canvas_live.usable(self.ws, self.watcher.now))
        self.assertFalse(canvas_live.possible(self.ws.bar))

    def test_a_tool_that_could_not_be_lent_is_told(self):
        self.lent.error, self.watcher.now = "PhotoCraft is not answering", looked(tool="Lasso")
        self.live.begin()
        self.tick()
        self.assertFalse(self.live.on)
        self.ws.notice.assert_called_once_with("PhotoCraft is not answering")

    def test_a_press_that_ends_pick_takes_the_others_with_it(self):
        """A run or results can turn up between two clicks that PhotoCraft answers at once."""
        self.begin()
        self.click(ON_CUP)
        self.clock.now += 0.1
        self.click(ON_BOWL)
        self.assertEqual(len(self.live.presses), 2)
        self.ws.sync.side_effect = self.live.hide
        self.looks(1)
        self.assertEqual((len(self.made), self.live.picking, self.live.why), (1, False, ""))
        self.assertFalse(getattr(self.ws, "live_broken", False))

    def test_an_error_brings_the_old_card_and_the_tool_back(self):
        self.begin()
        for broken in ("hands", "windows", "drawing"):
            with self.subTest(broken), patch("traceback.print_exc") as said:
                self.ws.live_broken, self.hand.point = False, ON_WALL
                self.begin() if not self.live.on else None
                self.lent.log.clear()
                self.hand.point = ON_CUP
                where = {"hands": patch.object(self.hand, "take", side_effect=OSError("odd")),
                         "windows": patch.object(self.live, "_lay", side_effect=tk.TclError("odd")),
                         "drawing": patch.object(canvas_live, "drawn", side_effect=MemoryError)}[broken]
                with where:
                    self.tick()
                    self.tick()
                said.assert_called()
                self.assertEqual((self.live.on, self.lent.log, self.live._timer), (False, ["back"], None))
                self.assertFalse(self.live.shown)
                self.assertFalse(canvas_live.usable(self.ws, self.watcher.now))
                self.live.begin()
                self.assertFalse(self.live.on)  # not again in this session

    def test_when_it_can_work(self):
        self.assertTrue(canvas_live.usable(self.ws, looked()))
        self.assertTrue(canvas_live.usable(self.ws, looked(document=None, view=None)))  # no picture open
        for change in ({"tool": None}, {"view": None}):
            with self.subTest(change):
                self.assertFalse(canvas_live.usable(self.ws, looked(**change)))
        self.assertFalse(canvas_live.usable(self.ws, {"connected": False}))
        for name, value in (("tied", False), ("tied", Mock())):
            with patch.object(self.ws.bar, name, value):
                self.assertFalse(canvas_live.usable(self.ws, looked()))
        with patch.object(canvas_live, "_one_scale", return_value=False):  # on a screen of another scale
            self.assertFalse(canvas_live.usable(self.ws, looked()))
            self.assertTrue(canvas_live.possible(self.ws.bar))
        with patch.object(canvas_live, "sys", SimpleNamespace(platform="darwin")):
            self.assertFalse(canvas_live.usable(self.ws, looked()))

    def test_what_changes_shows_on_the_bar_at_once(self):
        self.begin()
        self.ws.sync.reset_mock()
        self.tick()
        self.ws.sync.assert_not_called()
        self.live.set_mode("add")
        self.tick()
        self.ws.sync.assert_called_once()

    def transform(self):
        """Ctrl+T, which opens one."""
        self.hand.tell("key", "T", "", ctrl=True)
        self.hand.tell("up", "T", "")
        self.lent.transforms = True
        self.tick()
        self.looks(1)

    def test_a_dialog_ends_nothing_however_long_it_is_open(self):
        """PhotoCraft reports no canvas meanwhile."""
        for shown in ({"chrome": {"dialog": True}}, {"menuOpen": True}):  # Select and Mask is one of the second
            with self.subTest(shown):
                self.begin()
                for _ in range(4):
                    self.looks(1, 1.0, view=None, **shown)
                    self.assertTrue(self.live.update())
                self.assertEqual((self.live.picking, self.lit(), self.live._esc), (True, [], False))
                self.looks(2)
                self.click(ON_CUP)
                self.looks(1)
                self.assertEqual((len(self.made), self.live.on), (1, True))
                self.made.clear()
                self.live.hide()

    def test_a_transform_that_is_open_when_select_opens_lives_on(self):
        """PhotoCraft would drop it with its tool. Its handles lie over the picture."""
        self.lent.transforms = True
        self.begin(tool="Move")
        self.tick()
        self.assertEqual((self.live.picking, self.live.turn.transforming, self.lent.use), (True, True, ""))
        self.click(ON_CUP)
        self.looks(1, 0.6, tool="Move")
        self.assertEqual((self.made, self.lit(), self.live.on), ([], [], False))
        self.lent.ends()
        self.tick()
        self.assertEqual(self.lent.use, "pick")
        self.looks(2, tool=IDLE)
        self.assertEqual((self.made, self.live.on), ([], True))
        self.click(ON_CUP)
        self.looks(1, tool=IDLE)
        self.assertEqual(len(self.made), 1)

    def test_a_tool_chosen_in_the_middle_of_it_stays(self):
        self.lent.transforms = True
        self.begin(tool="Move")
        self.tick()
        self.looks(2, tool="Brush")
        self.assertEqual((self.live.picking, self.live.why, self.lent.log[-1]), (False, "Brush tool", "back"))

    def test_a_transform_ends_however_the_artist_ends_it(self):
        """Its Cancel button changes nothing that a look shows, nor does Done where nothing was moved."""
        self.begin()
        self.transform()
        self.assertEqual((self.live.turn.transforming, self.lent.log), (True, ["pick"]))
        self.looks(1, 0.3)  # a moment later, when PhotoCraft can tell of it
        self.tick()
        self.assertEqual((self.lent.log, self.lent.hurried), (["pick", "settle"], 0))
        self.click(ON_CUP, where="beside")  # a button in PhotoCraft's own bar
        self.assertEqual((self.lent.hurried, self.live.turn.transforming), (1, True))
        self.looks(3, 0.6)
        self.assertEqual((self.lent.log, self.lent.hurried), (["pick", "settle"], 1))
        self.lent.ends()
        self.tick()
        self.looks(1)
        self.assertEqual((self.live.turn.aside, self.live.on), (False, True))

    def test_ctrl_t_that_opens_nothing(self):
        self.begin()
        self.transform()
        self.lent.transforms = False
        self.looks(1, 0.3)
        self.tick()
        self.assertEqual((self.lent.log[-1], self.live.turn.aside), ("settle", False))

    def test_an_answer_from_before_the_newest_key_does_not_count(self):
        self.begin()
        self.transform()
        self.looks(1, 0.3)
        asked = self.lent.asked
        self.clock.now += 0.1
        self.hand.tell("key", "T", "", ctrl=True)
        self.hand.tell("up", "T", "")
        self.tick()
        self.live._settled(self.live._round, asked)
        self.assertTrue(self.live.turn.transforming)

    def test_an_answer_from_the_tick_of_the_key_is_asked_for_again(self):
        """Windows' clock moves on in steps of 16 ms, and PhotoCraft can answer within one."""
        self.begin()
        self.transform()
        self.looks(1, 0.3)
        self.tick()
        self.assertTrue(self.live.turn.transforming)
        self.hand.tell("key", "esc", "")
        self.hand.tell("up", "esc", "")
        self.lent.hurry = lambda: self.lent.ends(0)  # over already, says PhotoCraft
        self.tick(0)
        self.tick(0)
        self.assertTrue(self.live.turn.transforming)
        self.lent.log.clear()
        self.looks(1, 0.3)
        self.tick()
        self.assertEqual((self.lent.log, self.live.turn.aside), (["settle"], False))

    def test_a_transform_from_photocrafts_menus_is_found(self):
        """No look shows it: only a click on a row of a menu could have been it."""
        self.begin()
        self.click(ON_WALL, where="menu")
        self.looks(2, 0.3)
        self.assertEqual(self.lent.log, ["pick"])  # a menu's title is no choice
        self.lent.transforms = True
        self.click(ON_CUP)  # its row
        self.looks(2, 0.3)
        self.assertEqual((self.lent.log[-1], self.live.turn.transforming), ("settle", True))
        self.lent.ends()
        self.tick()
        self.assertFalse(self.live.turn.aside)

    def test_pick_goes_off_in_the_middle_of_a_transform(self):
        self.begin()
        self.transform()
        self.live.hide()
        self.assertEqual(self.lent.log[-1], "back")  # LentTool waits with it


class EscAndTheRightButton(Case):
    def test_esc_is_roodinis_over_the_picture_only(self):
        self.begin()
        self.assertEqual(self.tether.wanted, [True])
        self.hand.over = False  # over another window
        self.tick()
        self.assertEqual(self.tether.wanted, [True, False])
        self.hand.ours = True  # over Roodini's bar
        self.tick()
        self.assertEqual(self.tether.wanted[-1], True)

    def test_esc_is_photocrafts_over_its_panels(self):
        """So it still ends the renaming of a layer, and closes a menu or a dialog."""
        self.begin()
        for name, change in {"a panel": lambda: setattr(self.hand, "point", (950, 400)),
                             "another program": lambda: setattr(self.hand, "front", False),
                             "a dialog": lambda: self.looks(1, menuOpen=True),
                             "its menu bar": lambda: (self.hand.tell("press", "left", "menu"), self.tick())}.items():
            with self.subTest(name):
                self.hand.point, self.hand.front = ON_WALL, True
                self.looks(2)
                self.live.turn._back()
                self.tick()
                self.assertTrue(self.live._esc)
                change()
                self.tick()
                self.assertFalse(self.live._esc)

    def test_esc_stops_first_and_switches_off_next(self):
        self.begin()
        self.press((330, 330))  # a box
        self.hand.point = (420, 440)
        self.tick()
        self.tether.escape = True
        self.tick()
        self.assertEqual((self.live.presses, self.live.on), ([], True))
        self.picks.cancel.return_value = True  # picks run
        self.tether.escape = True
        self.tick()
        self.picks.cancel.assert_called_once_with()
        self.assertTrue(self.live.on)
        self.picks.cancel.return_value = False
        self.tether.escape = True
        self.tick()
        self.assertFalse(self.live.picking)
        self.assertEqual((self.lent.log[-1], self.tether.wanted[-1]), ("back", False))
        self.assertFalse(self.live.escape())  # nothing more to end here

    def test_where_windows_refuses_the_key_it_still_ends_pick(self):
        self.tether.known = False
        self.begin()
        self.hand.tell("key", "esc", "")
        self.tick()
        self.assertEqual((self.live.picking, self.live.why, self.lent.log[-1]), (False, "", "back"))

    def test_while_photocrafts_menu_bar_has_the_keyboard_esc_ends_both(self):
        """Alt was held to see what it would take away, and let go. Without Roodini's Esc PhotoCraft leaves its menu
        bar, so that the next letter is a tool again, and Pick ends with the same key."""
        self.begin()
        self.hand.tell("key", "alt", "")
        self.tick()
        self.assertEqual((self.live.on, self.live._esc), (True, False))
        self.hand.tell("key", "esc", "")
        self.tick()
        self.assertEqual((self.live.picking, self.lent.log[-1]), (False, "back"))

    def test_esc_closes_a_menu_opened_with_alt_and_a_letter(self):
        self.begin()
        for name in ("alt", "S"):
            self.hand.tell("key", name, "")
            self.hand.tell("up", name, "")
        self.looks(2)
        self.assertEqual((self.live.turn.aside, self.live._esc, self.lit()), (True, False, []))
        self.click(ON_CUP)  # one of its rows
        self.looks(1)
        self.assertEqual(self.made, [])
        self.hand.tell("key", "esc", "")
        self.hand.tell("up", "esc", "")
        self.looks(2)
        self.assertEqual((self.live.picking, self.live.turn.aside), (True, False))

    def right(self, at=ON_WALL):
        self.click(at, "right")

    def test_a_click_beside_the_menu_changes_nothing(self):
        """Also with a text or an adjustment layer, where PhotoCraft has no task bar of its own over the picture."""
        for bars in ([[400, 110, 600, 140]], []):
            with self.subTest(bars):
                self.begin(view={"holes": bars})
                self.right()
                self.looks(1, tool="Lasso", menuOpen=True, view={"holes": bars})
                self.click(ON_CUP)
                self.looks(1, tool="Lasso", view={"holes": bars})
                self.tick()
                self.looks(1, tool=IDLE, view={"holes": bars})
                self.assertEqual((self.lent.log[-1], self.live.on, self.live.turn.aside, self.made),
                                 ("pick", True, False, []))
                self.live.hide()

    def test_the_right_button_shows_the_artists_menu_and_ends(self):
        self.begin()
        self.right()
        self.assertEqual(self.lent.log, ["pick", ("menu", list(ON_WALL))])
        self.assertEqual(self.lit(), [])
        self.looks(2, tool="Lasso", menuOpen=True)
        self.click(ON_CUP)  # a row of it, or a click that closes it
        self.looks(1, tool="Lasso", menuOpen=True)
        self.assertEqual(self.made, [])
        self.looks(1, tool="Lasso")  # it is gone
        self.assertEqual(self.lent.log[-1], "pick")
        self.tick()
        self.looks(2, tool=IDLE)
        self.assertTrue(self.live.on)
        self.click(ON_CUP)
        self.looks(1, tool=IDLE)
        self.assertEqual(len(self.made), 1)

    def test_a_painting_tool_stays_away(self):
        """PhotoCraft's brush picker would come, and the click that closes it paints a dab."""
        for tool in ("Brush", "Eraser", "CloneStamp", "MagicEraser"):
            with self.subTest(tool):
                self.begin(tool=tool)
                self.lent.log.clear()
                self.right()
                self.looks(1)
                self.assertEqual((self.lent.log, self.live.on), ([], True))
                self.click(ON_CUP)
                self.looks(1)
                self.assertEqual(len(self.made), 1)
                self.made.clear()
                self.live.hide()

    def test_the_menu_waits_until_the_picture_is_read(self):
        """With layers Roodini's copy is in front for a moment, and a menu that is open goes with the change."""
        self.begin()
        self.service.reading = True
        self.right()
        for _ in range(3):
            self.tick()
        self.assertEqual((self.lent.log, self.live.turn.idle and self.live._menu is None), (["pick"], False))
        self.service.reading = False
        self.tick()
        self.assertEqual(self.lent.log, ["pick", ("menu", list(ON_WALL))])
        self.looks(1, tool="Lasso", menuOpen=True)
        self.looks(1, tool="Lasso", stamp=5, revision=2)
        self.assertEqual(self.lent.log[-1], "pick")

    def test_esc_in_it_goes_on_at_once(self):
        self.begin()
        self.right()
        self.looks(1, tool="Lasso", menuOpen=True)
        self.assertFalse(self.live._esc)  # PhotoCraft's own
        self.hand.tell("key", "esc", "")
        self.tick()
        self.looks(1, tool="Lasso")
        self.assertEqual((self.lent.log[-1], self.live.picking), ("pick", True))

    def test_a_dialog_from_it_is_no_hurry(self):
        """While the menu is open its end is awaited look by look; Feather... can stay open for minutes."""
        self.begin()
        self.right()
        self.looks(1, tool="Lasso", menuOpen=True)
        asked = self.watcher.asked
        self.tick()
        self.assertGreater(self.watcher.asked, asked)
        self.lent.held = []  # LentTool waits until the dialog is closed
        self.looks(2, view=None, chrome={"dialog": True})
        asked = self.watcher.asked
        for _ in range(5):
            self.tick()
        self.assertEqual(self.watcher.asked, asked)

    def test_a_click_before_the_menu_comes_goes_on_without_it(self):
        """It would open late, where nobody expects it any more, and take the next click."""
        self.begin()
        self.service.reading = True
        self.right()
        self.click(ON_CUP)
        self.service.reading = False
        self.looks(2)
        self.assertEqual((self.lent.log, [pick.lit for pick in self.made]), (["pick"], [CUP]))
        self.assertTrue(self.live.on)

    def test_a_menu_that_does_not_come(self):
        self.begin()
        self.right()
        self.looks(1, tool="Lasso")
        self.assertNotEqual(self.lent.log[-1], "pick")
        self.looks(1, 0.6, tool="Lasso")
        self.assertEqual(self.lent.log[-1], "pick")

    def test_a_transform_from_it_rests_until_it_is_over(self):
        """A change of the tool would drop it: LentTool waits, and its handles are PhotoCraft's."""
        self.begin()
        self.right()
        self.looks(1, tool="Lasso", menuOpen=True)
        self.lent.transforms = True
        self.looks(1, tool="Lasso")
        self.tick()
        self.assertTrue(self.live.turn.transforming)
        self.looks(2, 0.6, tool="Lasso")
        self.assertFalse(self.live.on)
        for act in (lambda: self.click(ON_CUP), lambda: self.hand.tell("key", "enter", "")):  # a handle; then Enter
            asked = self.lent.hurried
            act()
            self.tick()
            self.assertEqual(self.lent.hurried, asked + 1)  # is it over?
            self.looks(1, tool="Lasso")  # no, PhotoCraft still works on it
            self.assertEqual((self.live.turn.transforming, self.lit(), self.made), (True, [], []))
        self.lent.ends()
        self.tick()
        self.looks(2, tool=IDLE)
        self.assertEqual((self.live.on, self.live.turn.aside, self.live._menu), (True, False, None))

    def test_a_tool_chosen_while_it_rests_stays(self):
        self.begin()
        self.right()
        self.looks(1, tool="Lasso", menuOpen=True)
        self.lent.transforms = True
        self.looks(1, tool="Lasso")
        self.tick()
        self.looks(2, tool="Brush")
        self.assertEqual((self.live.picking, self.live.why), (False, "Brush tool"))

    def test_with_ctrl_or_pulled_it_is_photocrafts(self):
        self.begin()
        self.hand.tell("press", "right", ctrl=True)
        self.hand.tell("release", "right", ctrl=True)
        self.press(ON_WALL, "right")
        self.hand.point = (ON_WALL[0] + 40, ON_WALL[1])
        self.hand.tell("release", "right")
        self.tick()
        self.assertEqual(self.lent.log, ["pick"])

    def test_not_while_a_box_is_drawn(self):
        self.begin()
        self.press((330, 330))
        self.hand.point = (420, 440)
        self.tick()
        self.click((420, 440), "right")
        self.assertEqual(self.lent.log, ["pick"])
        self.hand.tell("release", "left")
        self.looks(1)
        self.assertEqual([pick.action for pick in self.made], ["box"])


class APen(Case):
    """pen.py: the pane Windows gives a pen's presses to."""

    def test_where_the_pane_may_lie(self):
        self.begin()
        canvas = (100, 100, 884, 684)  # without PhotoCraft's scroll bars
        self.assertEqual(self.hand.pane, (canvas, [(400, 110, 600, 140)], 77))  # its task bar stays free
        for name, change, back in (
                ("a menu", lambda: (self.hand.tell("press", "left", "menu"), self.tick()), self.live.turn._back),
                ("a dialog", lambda: self.looks(1, menuOpen=True), lambda: self.looks(1)),
                ("a key", lambda: (self.hand.tell("key", "space", ""), self.tick()),
                 lambda: self.hand.tell("up", "space", "")),
                ("the picture moves", lambda: self.looks(1, view={"zoom": 1.4}), lambda: self.looks(8))):
            with self.subTest(name):
                change()
                self.assertIsNone(self.hand.pane)
                back()
                self.tick()
                self.looks(1)
                self.assertEqual(self.hand.pane[0], canvas)
        self.click(ON_WALL, "right")
        self.assertIsNone(self.hand.pane)  # the menu of the artist's tool

    def test_what_it_does_beside_the_pane_makes_pick_rest(self):
        self.begin()
        self.hand.pen, self.hand.strayed = True, self.clock.now
        self.tick()
        self.assertEqual((self.live.on, self.live.turn.aside, self.hand.pane), (True, True, None))
        self.looks(2, 0.4)
        self.assertEqual((self.live.on, self.live.picking), (False, True))
        self.looks(1, stamp=4)  # another layer was chosen with it
        self.tick()
        self.assertTrue(self.live.on)
        self.assertIsNotNone(self.hand.pane)

    def test_photocraft_comes_to_the_front_with_its_press(self):
        self.begin()
        self.hand.front = False
        self.click(ON_CUP)
        self.assertEqual(self.tether.given_back, 0)  # a mouse does that by itself
        self.hand.pen = True
        self.click(ON_BOWL)
        self.assertEqual(self.tether.given_back, 1)


class TheWindows(Case):
    def test_they_are_tied_and_put_right_above_photocraft(self):
        self.begin()
        self.root.update()
        windows = self.live.pink, self.live.light, self.live.marks
        self.assertEqual(self.tether.under[-1], windows)
        self.assertEqual(set(self.tether.through), set(windows))
        self.assertTrue(self.live.shown)
        self.assertEqual([window.geometry() for window in windows], ["784x584+100+100"] * 3)  # not over PhotoCraft's scroll bars
        self.looks(9, view={"rulers": True})
        self.assertEqual(self.live._box, (118, 118, 884, 684))

    def test_never_a_window_over_every_program(self):
        self.tether.attach = lambda _window: False
        self.watcher.look(tool="Lasso")
        self.live.begin()
        self.assertEqual((self.live.on, self.lent.log), (False, []))

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_the_windows_let_every_click_through(self):
        """Also after Tk rebuilt one of them. Asked of Windows itself."""
        import ctypes
        from ctypes import wintypes

        user = ctypes.WinDLL("user32")
        user.WindowFromPoint.argtypes, user.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
        user.GetAncestor.restype = wintypes.HWND
        below = tk.Toplevel(self.root)
        below.geometry("400x300+100+100")
        below.update()
        real = tether.Tether()
        real.hwnd = real.frame_of(below)
        real.find = lambda: real.hwnd
        self.ws.bar.tether = real
        self.assertTrue(self.live._windows())
        light, marks = self.live.light, self.live.marks
        for canvas in (self.live.light_cv, self.live.marks_cv):
            canvas.create_rectangle(0, 0, 400, 300, fill="#8af1dd")
        for window in (light, marks):
            window.geometry("400x300+100+100")
            window.deiconify()
        self.root.update()

        def check():
            for window in (light, marks):
                real.click_through(window)
            real.put_under(light, marks)
            self.root.update()
            for window in (light, marks):
                style = user.GetWindowLongW(wintypes.HWND(real.frame_of(window)), tether.GWL_EXSTYLE)
                self.assertTrue(style & tether.WS_EX_TRANSPARENT and style & tether.WS_EX_NOACTIVATE)
            above, order = real.hwnd, []
            for _ in range(2):
                above = real.user32.GetWindow(wintypes.HWND(above), tether.GW_HWNDPREV)
                order.append(above)
            self.assertEqual(order, [real.frame_of(light), real.frame_of(marks)])
            under = user.WindowFromPoint(wintypes.POINT(250, 220))
            if under:  # none on a desktop nobody looks at
                self.assertEqual(user.GetAncestor(wintypes.HWND(under), 2), real.hwnd)

        check()
        for window in (light, marks):  # what makes Tk build a window anew
            window.withdraw()
            window.overrideredirect(False)
            window.overrideredirect(True)
            window.deiconify()
        self.root.update()
        check()


# The model ------------------------------------------------------------------------------------------------------------


class TheModel(unittest.TestCase):
    def test_a_cut_gives_the_same_matte_back(self):
        mattes = [matte(box).filter(ImageFilter.GaussianBlur(2)) for box in ((10, 10, 90, 70), (0, 0, 599, 399))]
        answers = Answers(10_000_000, 2)
        answers.put("k", "", mattes)
        _text, back = answers.get("k")
        for before, after in zip(mattes, back, strict=True):
            self.assertEqual(after.tobytes(), before.point(lambda v: 0 if v < 6 else v).tobytes())
        cuts = answers.cuts("k")
        self.assertIs(answers.cuts("k")[0], cuts[0])  # the very same: what lit is what a click hands on
        self.assertIsNone(answers.cuts("other"))

    def test_sixty_objects_and_six_pictures_are_remembered(self):
        """Full masks of a photo filled the memory with 32 objects of one picture."""
        size, model = (1536, 1024), WeVisOne(".")
        things = [matte((x * 24, 40, x * 24 + 180, 320), size=size) for x in range(60)]
        model._listed = None
        with patch.object(model, "_ask", side_effect=lambda *a: a[-1].put(a[1], "", things) or things):
            for number in range(7):
                model._instances(Mock(base_url="u"), "m", Image.new("RGB", (30, 20), (number, 0, 0)), "q", None,
                                 lambda: False)
        self.assertEqual(len(model._listed._entries), 6)
        kept = [len(cuts) for _cost, _text, cuts in model._listed._entries.values()]
        self.assertEqual(kept, [60] * 6)
        self.assertLess(model._listed._size, model._listed.limit)

    def test_a_lit_click_asks_no_model(self):
        model = WeVisOne(".")
        model._client = Mock(side_effect=AssertionError("asked"))
        found = model.mask(None, None, "q", (0.2, 0.3), None, None, lit=CUP)
        self.assertEqual(found.tobytes(), CUP.clean().tobytes())

    def test_a_click_before_the_list_shares_the_question(self):
        """The light's look is asking for the picture's objects when the click comes."""
        model, asked, go = WeVisOne("."), [], threading.Event()

        def ask(_client, key, _source, _data, _progress, _cancel, answers):
            asked.append(key)
            go.wait(5)
            answers.put(key, "", [matte((100, 100, 200, 200))])
            return [matte((100, 100, 200, 200))]

        client, picture, found = Mock(base_url="u"), Image.new("RGB", SIZE), []
        with patch.object(model, "_ask", side_effect=ask), patch.object(wevisone, "encoder", return_value="m"), \
                patch.object(model, "_courtesy_client", return_value=(client, 9.0)), \
                patch.object(model, "_client", return_value=client):
            look = threading.Thread(target=lambda: found.append(model.objects(None, picture, lambda: False)))
            look.start()
            while not asked:
                time.sleep(0.005)
            click = threading.Thread(target=lambda: found.append(model.mask(
                None, picture, wevisone.DEFAULT_QUERY, (0.25, 0.375), lambda *_: None, lambda: False)))
            click.start()
            time.sleep(0.1)
            self.assertEqual(len(asked), 1)
            go.set()
            look.join(5)
            click.join(5)
        self.assertEqual((len(asked), len(found)), (1, 2))
        cuts, clicked = sorted(found, key=lambda one: isinstance(one, Image.Image))
        self.assertEqual(clicked.tobytes(), cuts[0].clean().tobytes())

    def test_a_click_that_waits_for_that_question_says_what_the_engine_says_of_it(self):
        """Behind other people's work the line said only "Finding it…", for half a minute and more."""
        model, begun, go, said = WeVisOne("."), threading.Event(), threading.Event(), []

        def ask(_client, key, _source, _data, progress, _cancel, answers):
            progress(0.1, "3 jobs ahead of yours…")
            begun.set()
            go.wait(5)
            answers.put(key, "", [matte((100, 100, 200, 200))])
            return [matte((100, 100, 200, 200))]

        client, picture = Mock(base_url="u"), Image.new("RGB", SIZE)
        with patch.object(model, "_ask", side_effect=ask), patch.object(wevisone, "encoder", return_value="m"), \
                patch.object(model, "_courtesy_client", return_value=(client, 9.0)), \
                patch.object(model, "_client", return_value=client):
            look = threading.Thread(target=lambda: model.objects(None, picture, lambda: False))
            look.start()
            self.assertTrue(begun.wait(5))
            click = threading.Thread(target=lambda: model.mask(
                None, picture, wevisone.DEFAULT_QUERY, (0.25, 0.375), lambda _part, text: said.append(text),
                lambda: False))
            click.start()
            end = time.monotonic() + 5
            while not said and time.monotonic() < end:
                time.sleep(0.01)
            time.sleep(0.15)
            self.assertEqual(said, ["3 jobs ahead of yours…"])  # once, not twenty times a second
            go.set()
            look.join(5)
            click.join(5)
        self.assertEqual(model._said[1], "")  # nothing of it is left for the next question

    def test_a_click_that_waits_for_that_question_can_be_stopped(self):
        model = WeVisOne(".")
        with model._one_list(lambda: False), self.assertRaises(service.GenerationCancelled):
            model._instances(Mock(base_url="u"), "m", Image.new("RGB", (30, 20)), "q", None,
                             Mock(side_effect=[False, True]))

    def test_the_objects_come_from_an_engine_that_runs_already(self):
        model = WeVisOne(".")
        model._client = Mock(side_effect=EngineNotRunning("not running"))
        for ask in (lambda: model.ready(None, lambda: False),
                    lambda: model.objects(None, Image.new("RGB", SIZE), lambda: False)):
            with self.assertRaises(EngineNotRunning):
                ask()
        self.assertEqual({call.kwargs["start"] for call in model._client.call_args_list}, {False})

    def test_a_close_up_never_takes_a_pictures_place(self):
        model = WeVisOne(".")
        with patch.object(model, "_client", return_value=Mock(base_url="u")), \
                patch.object(wevisone, "encoder", return_value="m"), \
                patch.object(model, "_ask", side_effect=lambda *a: a[-1].put(a[1], "", [matte((1, 1, 9, 9))]) or [
                    matte((1, 1, 9, 9))]):
            (cut,) = model.listed(None, Image.new("RGB", (400, 300)), None, lambda: False)
        self.assertIsInstance(cut, Cut)
        self.assertIsNone(model._listed)


class TheWords(unittest.TestCase):
    def test_they_are_the_plans(self):
        self.assertEqual(quick_mask.WORDS, "Quick Mask is on. Press Q in PhotoCraft to go back.")
        self.assertEqual(canvas_live.MOVING, "The picture was still moving. Click again.")
        self.assertEqual(canvas_pick.OUTSIDE, "That was outside the picture. Click on the picture itself.")


class TheService(unittest.TestCase):
    """``Service.things``: what the light asks."""

    def setUp(self):
        self.svc = object.__new__(service.Service)
        self.svc._operation_lock, self.svc.layers, self.svc.app_for = threading.Lock(), [], lambda _mode: "app"
        document = {"name": "a.png", "width": 30, "height": 20}
        self.svc.client = Mock(**{"call.return_value": {
            "session": {"active": 0, "documents": [{"index": 0, "path": "C:/art/a.png"}]}, "document": document}})
        self.busy, self.known = [], None

        def look(_key, *, read=True):
            if self.known is None:
                if not read:
                    raise ValueError(service.STALE)
                self.known = self.svc.selection.source = object()

        self.svc.busy = lambda: bool(self.busy)
        model = SimpleNamespace(ready=Mock(), objects=Mock(return_value=[CUP]))
        self.svc.selection = SimpleNamespace(source=None, look=Mock(side_effect=look), model=model)

    def test_once_for_each_picture(self):
        source, cuts = light = self.svc.things(lambda: False)
        self.assertIs(source, self.known)
        self.assertEqual(cuts, [CUP])
        self.assertEqual(light.picture, ("C:/art/a.png", "a.png", 30, 20))  # as the watcher names it
        self.assertEqual(self.svc.things(lambda: False), (source, cuts))
        self.svc.selection.model.objects.assert_called_once()
        self.known = None  # a stroke
        self.assertIsNot(self.svc.things(lambda: False)[0], source)
        self.assertEqual(self.svc.selection.model.objects.call_count, 2)

    def test_without_an_engine_nothing_is_read(self):
        self.svc.selection.model.ready.side_effect = EngineNotRunning("not running")
        with self.assertRaises(EngineNotRunning):
            self.svc.things(lambda: False)
        self.assertIsNone(self.known)
        self.assertFalse(self.svc._operation_lock.locked())

    def test_the_model_is_asked_outside_the_lock(self):
        def objects(_app, _source, _cancel):
            self.assertFalse(self.svc._operation_lock.locked())
            return []

        self.svc.selection.model.objects = objects
        self.svc.things(lambda: False)

    def test_what_is_known_without_reading(self):
        self.assertEqual(self.svc.glance(lambda: False), (None, False))
        light = self.svc.things(lambda: False)
        self.assertEqual(self.svc.glance(lambda: False), (light, True))
        self.svc._light = None
        self.assertEqual(self.svc.glance(lambda: False), (None, True))

    def test_never_beside_a_job_and_given_up_when_not_wanted(self):
        self.busy = [1]
        with self.assertRaises(service.GenerationCancelled):
            self.svc.things(Mock(side_effect=[False, True]))
        self.svc.selection.look.assert_not_called()
        self.assertFalse(self.svc._operation_lock.locked())


# The workspace --------------------------------------------------------------------------------------------------------


class TheWorkspace(contract.Rig):
    def setUp(self):
        super().setUp()
        self.made = []

        def make(ws):
            live = contract.live(picking=False, begin=Mock())
            live.begin.side_effect = lambda: setattr(live, "on", True)
            self.made.append(live)
            return live

        for name, value in (("LivePick", make), ("usable", Mock(side_effect=lambda *_a: self.usable))):
            stack = patch.object(canvas_live, name, value)
            stack.start()
            self.addCleanup(stack.stop)
        self.usable = True

    def test_pick_goes_on_only_by_the_artist(self):
        self.ws.mode = "select"
        self.bar.prefs["canvasTool"] = "select"
        self.sync()  # Roodini starts in Select
        (live,) = self.made
        live.begin.assert_not_called()
        self.assertTrue(self.ws.navigate("fill"))
        live.begin.assert_not_called()
        self.assertTrue(self.ws.navigate("select"))
        live.begin.assert_called_once_with()
        self.assertTrue(self.ws.navigate("select"))  # pressed again
        live.begin.assert_called_once_with()

    def test_the_old_card_where_it_cannot_work(self):
        self.usable = False
        self.assertTrue(self.ws.navigate("select"))
        self.assertEqual(self.made, [])
        self.assertEqual(self.ws.main.name, "select")

    def test_the_rulers_are_asked_for_while_it_is_on(self):
        self.ws.navigate("select")
        self.assertFalse(self.bar.watcher.rulers_wanted)
        self.made[0].picking = True
        self.sync()
        self.assertTrue(self.bar.watcher.rulers_wanted)

    def test_an_error_in_it_leaves_the_bars_alone(self):
        self.ws.navigate("select")
        self.made[0].update.side_effect = RuntimeError("odd")
        with patch("traceback.print_exc") as said:
            self.sync()
            self.sync()
        said.assert_called_once()

    def test_the_card_shows_replace_for_the_overlap(self):
        self.ws.navigate("select")
        view = self.bar.select_view_panel
        view.operation = "intersect"
        self.made[0].picking = True
        self.sync()
        self.assertEqual(view.operation, "intersect")
        self.made[0].picking = False
        with patch.object(self.ws, "slim", return_value=False):
            self.sync()
        self.assertEqual(view.operation, "replace")


if __name__ == "__main__":
    unittest.main()
