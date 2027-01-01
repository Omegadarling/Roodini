# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.53, what Pick is told of the artist's hand (``hands.Hands``) and of PhotoCraft (``menu.Watcher``): each press and
key once and in order, and a look at once where one is asked for. Windows is a stand-in; no window, no network."""

import ctypes
import ctypes.wintypes
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import test_v53_contract as contract  # noqa: E402
from roodini_photocraft import canvas_pick, hands, menu, pen  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.hands import ALT, BUTTONS, KEYS, LEFT_ALT, SHIFT, Hands  # noqa: E402
from roodini_photocraft.pen import SHOWN, SUPPRESSED, Stroke  # noqa: E402

VIEW = {"canvas": [42, 94, 1108, 876], "window": [1440, 900], "holes": []}


class Desk:
    """What Windows answers. ``press`` and ``let`` change the state; a press is also "since the last question"."""

    def __init__(self, tether=None):
        self.now, self.since, self.at, self.shape = set(), set(), (300, 300), SHOWN
        self.over, self.photocraft, self.swap, self.tick = "photocraft", True, False, 1
        self.began = self.ended = 0
        self.pen, self.fingers, self.done, self.laid = False, False, [], None

    def __call__(self, _tether):
        return self

    def begin(self):
        self.began += 1

    def end(self):
        self.ended += 1

    def press(self, *codes):
        self.now |= set(codes)
        self.since |= set(codes)
        self.tick += 1

    def let(self, *codes):
        self.now -= set(codes)
        self.tick += 1

    def move(self, x, y):
        self.at = x, y
        self.tick += 1

    def state(self, code):
        found = code in self.now, code in self.since
        self.since.discard(code)
        return found

    def wait(self, seconds):
        time.sleep(seconds)

    def others(self):
        found = (self.now | self.since) & hands.OTHERS
        self.since -= hands.OTHERS
        return bool(found)

    def swapped(self):
        return self.swap

    def pointer(self):
        return (*self.at, self.shape)

    def pens(self):
        return self.pen, self.fingers

    def lay(self, where):
        self.laid = where
        return where is not None

    def strokes(self):
        done, self.done = self.done, []
        return done

    def under(self, _x, _y):
        return self.over

    def front(self):
        return self.photocraft

    def last_input(self):
        return self.tick

    def in_points(self, x, y, _view):
        return x, y


LEFT, RIGHT, MIDDLE = BUTTONS["left"], BUTTONS["right"], BUTTONS["middle"]


class TheHand(unittest.TestCase):
    def setUp(self):
        self.desk, self.clock = Desk(), 10.0
        self.hands = Hands(self.desk)
        self.ask()  # the first answers tell of presses from before
        self.assertEqual(self.hands.take(), [])

    def ask(self, times=1):
        for _ in range(times):
            self.clock += 0.01
            self.hands._look(self.desk, lambda: VIEW, self.clock)

    def told(self):
        self.ask()
        return [(act.kind, act.what, act.place) for act in self.hands.take()]

    def test_a_click(self):
        self.desk.press(LEFT)
        self.assertEqual(self.told(), [("press", "left", "picture")])
        self.assertEqual(self.told(), [])  # still held
        self.desk.move(320, 310)
        self.desk.let(LEFT)
        self.ask()
        (act,) = self.hands.take()
        self.assertEqual((act.kind, act.what, act.place, act.point), ("release", "left", "picture", (320, 310)))

    def test_a_tap_shorter_than_two_questions_is_not_lost(self):
        self.desk.press(LEFT, KEYS["B"])
        self.desk.let(LEFT, KEYS["B"])
        self.assertEqual(self.told(), [("key", "B", ""), ("up", "B", ""), ("press", "left", "picture"),
                                       ("release", "left", "picture")])
        self.assertEqual(self.told(), [])

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_a_tap_on_a_touchpad_is_not_lost(self):
        """It is down for 2 ms only, and another program has taken away the note that Windows keeps of it."""
        windows, asked = hands._Windows(Mock(hwnd=0)), []

        def down(code):
            asked.append(code)
            return -0x8000 if code == LEFT and asked.count(LEFT) == 2 else 0  # at the second glance

        windows.user = Mock(GetAsyncKeyState=down)
        since, waits = time.perf_counter(), 0
        while asked.count(LEFT) < 2 and waits < 50:  # a busy computer can sleep through one whole wait
            windows.wait(hands.PERIOD)
            waits += 1
        self.assertGreaterEqual(time.perf_counter() - since, waits * hands.PERIOD)
        self.assertGreaterEqual(asked.count(LEFT), 2)
        self.assertEqual([windows.state(code) for code in (LEFT, RIGHT, LEFT)],
                         [(False, True), (False, False), (False, False)])  # told once

    def test_the_keys_of_a_press_are_read_with_it(self):
        self.desk.press(SHIFT, ALT)
        self.ask()
        self.assertEqual((self.hands.shift, self.hands.alt), (True, True))
        self.desk.press(LEFT)
        self.ask()
        (act,) = self.hands.take()  # Shift and Alt themselves are nothing PhotoCraft's tools do
        self.assertEqual((act.shift, act.alt, act.ctrl), (True, True, False))

    def test_the_main_button_may_be_the_right_one(self):
        self.desk.swap = True
        self.desk.press(RIGHT)
        self.assertEqual(self.told(), [("press", "left", "picture")])
        self.desk.press(LEFT)
        self.assertEqual(self.told(), [("press", "right", "picture")])

    def test_space_and_the_button_at_once_are_a_pan(self):
        self.desk.press(LEFT, KEYS["space"])
        self.assertEqual([act[1] for act in self.told()], ["space", "left"])

    def test_only_photocrafts_main_window_has_places(self):
        for over, ours in (("roodini", True), ("", False)):
            with self.subTest(over):
                self.desk.over = over
                self.desk.press(LEFT)
                self.assertEqual(self.told(), [("press", "left", "")])
                self.assertEqual((self.hands.over, self.hands.ours), (False, ours))
                self.desk.let(LEFT)
                self.told()

    def test_keys_count_only_while_photocraft_has_them(self):
        self.desk.press(KEYS["L"])
        self.assertEqual(self.told(), [("key", "L", "")])
        self.desk.photocraft = False  # another program came to the front: nobody hears when it is let go
        self.assertEqual(self.told(), [("up", "L", "")])
        self.desk.press(KEYS["B"])
        self.assertEqual(self.told(), [])
        self.desk.photocraft = True
        self.assertEqual(self.told(), [])  # pressed for the other program
        self.desk.let(KEYS["B"], KEYS["L"])
        self.told()
        self.desk.press(KEYS["B"])
        self.assertEqual(self.told(), [("key", "B", "")])

    def test_a_click_counts_while_another_program_has_the_keyboard(self):
        self.desk.photocraft = False
        self.desk.press(LEFT)
        self.assertEqual(self.told(), [("press", "left", "picture")])
        self.assertFalse(self.hands.front)

    def test_space_held_since_before_makes_that_click_photocrafts(self):
        self.desk.photocraft = False
        self.desk.press(KEYS["space"])
        self.ask()
        self.desk.press(LEFT)
        self.assertEqual([act[:2] for act in self.told()], [("key", "space"), ("press", "left")])

    def test_what_was_down_before_is_told_of_only_when_pressed_anew(self):
        self.desk.press(LEFT, KEYS["H"])
        fresh = Hands(self.desk)
        for _ in range(2):
            fresh._look(self.desk, lambda: VIEW, 1.0)
        self.desk.let(LEFT, KEYS["H"])
        fresh._look(self.desk, lambda: VIEW, 1.1)
        self.assertEqual(fresh.take(), [])
        self.desk.press(LEFT)
        fresh._look(self.desk, lambda: VIEW, 1.2)
        self.assertEqual([act.kind for act in fresh.take()], ["press"])

    def test_the_wheel_is_what_windows_heard_and_nothing_else_explains(self):
        before = self.hands.turned
        self.desk.move(310, 300)
        self.ask()
        self.assertEqual((self.hands.turned, self.hands.moved), (before, self.clock))
        self.desk.press(KEYS["F"])
        self.ask()
        self.desk.tick += 1  # it repeats while it is held
        self.ask()
        self.desk.let(KEYS["F"])
        self.ask()
        self.desk.press(SHIFT)
        self.ask()
        self.desk.let(SHIFT)
        self.ask()
        self.assertEqual(self.hands.turned, before)
        self.desk.tick += 1
        self.ask()
        self.assertEqual(self.hands.turned, self.clock)

    def alt_with(self, meanwhile, before=()):
        """What is told of Alt held for a moment while ``meanwhile`` happens."""
        self.desk.press(*before)
        self.ask()
        self.desk.press(ALT, LEFT_ALT)
        self.ask(3)
        meanwhile()
        self.ask()
        self.desk.let(ALT, LEFT_ALT)
        self.ask()
        found = [act.what for act in self.hands.take() if act.kind == "key"]
        self.desk.let(*self.desk.now)
        self.ask()
        self.hands.take()
        return found.count("alt")

    def test_alt_tapped_alone_is_told_of(self):
        """It puts the keyboard on PhotoCraft's menu bar. Tried in PhotoCraft with a real keyboard, each of them."""
        backspace, tab = 0x08, 0x09
        for name, meanwhile in {"nothing": lambda: None, "the pointer moves": lambda: self.desk.move(700, 400),
                                "the wheel": lambda: setattr(self.desk, "tick", self.desk.tick + 1)}.items():
            with self.subTest(name):
                self.assertEqual(self.alt_with(meanwhile), 1)
        self.assertEqual(self.alt_with(lambda: None, [KEYS["space"]]), 1)
        self.desk.press(tab)  # pressed and let go long before
        self.desk.let(tab)
        self.assertEqual(self.alt_with(lambda: None), 1)
        for name, meanwhile in {"a letter": lambda: self.desk.press(KEYS["S"]),
                                "a click": lambda: self.desk.press(LEFT),
                                "a key that is not watched": lambda: self.desk.press(backspace),
                                "the same, let go at once": lambda: (self.desk.press(backspace),
                                                                     self.desk.let(backspace)),
                                "Shift": lambda: (self.desk.press(SHIFT), self.ask(), self.desk.let(SHIFT)),
                                "another program": lambda: setattr(self.desk, "photocraft", False)}.items():
            with self.subTest(name):
                self.assertEqual(self.alt_with(meanwhile), 0)
                self.desk.photocraft = True
                self.ask()
        for held in (LEFT, KEYS["ctrl"], SHIFT):  # a box is drawn; both together keep the overlap
            self.assertEqual(self.alt_with(lambda: None, [held]), 0)

    def test_the_right_alt_writes(self):
        """AltGr is no Alt: it makes [ and ] on many keyboards."""
        self.desk.press(ALT)
        self.ask(3)
        self.desk.let(ALT)
        self.assertEqual(self.told(), [])

    def test_somebody_is_woken_by_acts_and_the_wheel_only(self):
        self.hands.heard = Mock()
        self.desk.move(400, 300)
        self.ask(3)
        self.hands.heard.assert_not_called()
        self.desk.press(LEFT)
        self.ask(3)
        self.assertEqual(self.hands.heard.call_count, 1)
        self.desk.let(LEFT)
        self.ask()
        self.desk.tick += 1
        self.ask()
        self.assertEqual(self.hands.heard.call_count, 3)

    def test_a_view_that_is_unknown_gives_no_place(self):
        self.desk.press(LEFT)
        self.hands._look(self.desk, lambda: None, 11.0)
        self.assertEqual(self.hands.take()[0].place, "")


PANE = (42, 94, 1092, 860), [], 7


class ThePen(unittest.TestCase):
    """Over PhotoCraft's own window Windows tells nothing of a pen, so one is followed on a pane over the canvas."""

    def setUp(self):
        self.desk, self.clock = Desk(), 10.0
        self.desk.pen, self.desk.over, self.desk.at = True, "roodini", (500, 700)  # Pick was pressed on Roodini's bar
        self.begin()

    def begin(self):
        self.hands = Hands(self.desk)
        self.ask()
        self.hands.pane = PANE
        self.ask(20)

    def ask(self, times=1, *, heard=False):
        for _ in range(times):
            self.clock += 0.01
            self.desk.tick += heard
            self.hands._look(self.desk, lambda: VIEW, self.clock)

    def pen(self, *strokes):
        """What the pen does on the pane, one look each."""
        for kind, at, *side in strokes:
            self.desk.done.append(Stroke(kind, at, *side))
            self.ask(heard=True)

    def told(self):
        return [(act.kind, act.what, act.place, act.point) for act in self.hands.take()]

    def test_it_is_followed_and_presses_where_it_presses(self):
        self.assertEqual((self.desk.laid, self.hands.pen, self.hands.over), (PANE, True, False))
        self.pen(("move", (300, 200)))
        self.assertEqual((self.hands.point, self.hands.over, self.hands.ours), ((300, 200), True, False))
        self.pen(("press", (301, 200)), ("move", (340, 260)))
        self.assertTrue(self.hands.holding)
        self.pen(("release", (341, 261)))
        self.assertEqual(self.told(), [("press", "left", "picture", (301, 200)),
                                       ("release", "left", "picture", (341, 261))])
        self.pen(("leave", (341, 261)))
        self.assertEqual((self.hands.over, self.desk.laid), (False, PANE))  # lifted: nothing lights up, the pane waits

    def test_a_tap_within_one_look(self):
        self.desk.done += [Stroke("move", (300, 200)), Stroke("press", (300, 200)), Stroke("release", (300, 200)),
                           Stroke("leave", (300, 200))]
        self.ask(heard=True)
        self.assertEqual([act[:3] for act in self.told()], [("press", "left", "picture"),
                                                            ("release", "left", "picture")])

    def test_the_button_at_its_side_is_the_right_one(self):
        self.pen(("press", (300, 200), True), ("release", (300, 200)))
        self.assertEqual([act[:3] for act in self.told()], [("press", "right", "picture"),
                                                            ("release", "right", "picture")])

    def test_the_keys_that_make_it_photocrafts(self):
        self.pen(("move", (300, 200)))
        for key in ("space", "ctrl", "H"):
            with self.subTest(key):
                self.desk.press(KEYS[key])
                self.ask()
                self.assertIsNone(self.desk.laid)  # at once: PhotoCraft gets the next press of the pen
                self.pen(("leave", (300, 200)))
                self.desk.let(KEYS[key])
                self.ask()
                self.assertEqual(self.desk.laid, PANE)
        self.desk.press(SHIFT, ALT)
        self.ask()
        self.assertEqual(self.desk.laid, PANE)  # add, take away
        self.pen(("press", (300, 200)))
        (act,) = [act for act in self.hands.take() if act.kind == "press"]
        self.assertEqual((act.shift, act.alt), (True, True))

    def test_a_press_that_began_is_never_cut_off(self):
        self.pen(("press", (300, 200)))
        self.desk.press(KEYS["B"])
        self.desk.over = "pane"
        self.desk.move(320, 320)  # somebody bumps into the mouse
        self.ask()
        self.assertEqual(self.desk.laid, PANE)
        self.pen(("release", (300, 200)))
        self.assertIsNone(self.desk.laid)

    def test_a_press_that_ends_without_a_word_ends_where_the_pen_was(self):
        for kind in ("lost", "leave", "other"):  # the pane went, or somebody turned the wheel
            with self.subTest(kind):
                self.pen(("press", (300, 200)), ("move", (340, 260)))
                self.hands.take()
                self.desk.done.append(Stroke(kind, (5, 9)))
                self.ask()
                self.assertEqual(self.told(), [("release", "left", "picture", (340, 260))])
        self.pen(("lost", (5, 9)))
        self.assertEqual(self.told(), [])

    def test_the_mouse_takes_the_pane_away(self):
        self.desk.over = "pane"
        self.desk.move(320, 320)
        self.ask()
        self.assertEqual((self.desk.laid, self.hands.pen, self.hands.point, self.hands.over),
                         (None, False, (320, 320), True))
        self.desk.over = "photocraft"
        for _ in range(30):
            self.desk.move(self.desk.at[0] + 5, 320)
            self.ask()
        self.assertIsNone(self.desk.laid)
        self.desk.press(LEFT)
        self.ask()
        self.assertEqual(self.told(), [("press", "left", "picture", self.desk.at)])

    def test_the_pointer_jumps_to_a_pen_that_comes(self):
        """Once, when the pane is laid under a pen or a pen comes over it; so that is not the mouse."""
        self.test_the_mouse_takes_the_pane_away()
        self.desk.let(LEFT)
        self.ask(20)
        self.ask(4, heard=True)
        self.desk.over = "pane"
        self.desk.move(664, 306)
        self.ask()
        self.pen(("move", (664, 306)))
        self.desk.move(620, 304)
        self.pen(("move", (620, 304)))
        self.assertEqual((self.desk.laid, self.hands.pen, self.hands.point), (PANE, True, (620, 304)))

    def test_a_pen_that_comes_is_noticed(self):
        """Windows hears of something all the time, and its pointer does not move."""
        self.test_the_mouse_takes_the_pane_away()
        self.desk.let(LEFT)
        self.ask(20)
        self.ask(3, heard=True)
        self.assertIsNone(self.desk.laid)  # it can be the wheel
        self.ask(1, heard=True)
        self.assertEqual((self.desk.laid, self.hands.pen), (PANE, True))
        self.assertLess(self.hands.turned, self.clock - 0.005)  # and that is no turn of the wheel

    def test_a_wheel_or_a_key_is_no_pen(self):
        self.test_the_mouse_takes_the_pane_away()
        self.desk.let(LEFT)
        for _ in range(12):
            self.ask(1, heard=True)
            self.ask(6)  # the notches of a wheel lie further apart
        self.desk.press(SHIFT)
        self.ask(60, heard=True)  # it repeats
        self.desk.let(SHIFT)
        self.ask(20)
        self.assertFalse(self.hands.pen)

    def test_a_touchpad_loses_one_step_and_no_more(self):
        """It sounds like a pen."""
        self.test_the_mouse_takes_the_pane_away()
        self.desk.let(LEFT)
        self.ask(20)
        self.ask(4, heard=True)
        self.assertEqual(self.desk.laid, PANE)
        self.desk.done.append(Stroke("other"))
        self.ask(1, heard=True)
        self.assertIsNone(self.desk.laid)
        self.ask(190, heard=True)
        self.assertFalse(self.hands.pen)
        self.assertEqual(self.hands.strayed, float("-inf"))

    def test_beside_the_pane_nobody_can_tell_what_it_does(self):
        self.pen(("move", (300, 200)), ("leave", (300, 95)))
        self.ask(45, heard=True)
        self.assertEqual(self.hands.strayed, float("-inf"))  # it may only have gone a little too far
        self.ask(8, heard=True)
        self.assertGreater(self.hands.strayed, self.clock - 0.03)

    def test_lifted_or_on_roodinis_bar_it_did_not_stray(self):
        self.pen(("move", (300, 200)), ("leave", (300, 95)))
        self.ask(300)
        self.pen(("move", (300, 200)), ("leave", (300, 695)))
        self.desk.move(510, 700)  # there Windows makes a mouse of it
        self.ask()
        self.ask(100, heard=True)
        self.assertEqual(self.hands.strayed, float("-inf"))
        self.assertTrue(self.hands.ours)
        self.ask(20)  # lifted, and set down on one of PhotoCraft's panels
        self.ask(60, heard=True)
        self.assertGreater(self.hands.strayed, 0)

    def test_where_the_screen_takes_fingers_the_pane_goes_with_the_pen(self):
        self.desk.fingers = True
        self.begin()
        self.pen(("move", (300, 200)), ("leave", (300, 200)))
        self.ask(90)
        self.assertEqual(self.desk.laid, PANE)
        self.ask(20)
        self.assertIsNone(self.desk.laid)
        self.desk.shape = SUPPRESSED
        self.ask(100)
        self.assertIsNone(self.desk.laid)  # Windows still shows no pointer: nothing came
        self.ask(2, heard=True)
        self.assertEqual(self.desk.laid, PANE)

    def test_without_a_pen_there_is_never_a_pane(self):
        for fingers in (False, True):
            with self.subTest(fingers=fingers):
                self.desk.pen, self.desk.fingers = False, fingers
                self.begin()
                self.ask(100, heard=True)
                self.assertIsNone(self.desk.laid)
                self.assertEqual(self.hands.turned, self.clock)  # the wheel

    def test_only_where_and_while_pick_allows_it(self):
        self.hands.pane = None
        self.ask()
        self.assertIsNone(self.desk.laid)

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_the_mouse_goes_on_where_windows_refuses_the_pane(self):
        windows = hands._Windows(Mock(hwnd=0))
        with patch.object(hands, "Pane", side_effect=OSError("refused")) as pane:
            self.assertFalse(windows.lay(PANE))
            self.assertFalse(windows.lay(PANE))
        pane.assert_called_once_with()
        self.assertEqual((windows.strokes(), windows.under(0, 0)), ([], ""))
        self.assertFalse(windows.lay(None))

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_its_window(self):
        """What Windows sends for a pen, handed to the real window."""
        pane = pen.Pane()
        self.addCleanup(pane.close)
        user, area = pane.user, ctypes.wintypes.RECT()

        def shown():  # WS_VISIBLE: on a desktop nobody looks at IsWindowVisible says no
            return bool(user.GetWindowLongW(ctypes.wintypes.HWND(pane.window), -16) & 0x10000000)

        self.assertFalse(shown())
        pane.lay((100, 120, 500, 420), [(200, 130, 300, 160)], 0)
        user.GetWindowRect(ctypes.wintypes.HWND(pane.window), ctypes.byref(area))
        self.assertEqual((area.left, area.top, area.right, area.bottom), (100, 120, 500, 420))
        self.assertTrue(shown())
        style = user.GetWindowLongW(ctypes.wintypes.HWND(pane.window), -20)
        self.assertTrue(style & 0x08000000)  # WS_EX_NOACTIVATE
        self.assertFalse(style & 0x20)  # WS_EX_TRANSPARENT would let everything through
        user.SendMessageW.argtypes = [ctypes.wintypes.HWND, ctypes.wintypes.UINT, ctypes.wintypes.WPARAM,
                                      ctypes.wintypes.LPARAM]
        at = (240 << 16) | 180
        for message, flags in ((0x0249, 0x6002), (0x0246, 0x6016), (0x0247, 0x6002), (0x0246, 0x6026), (0x024C, 0x6002),
                               (0x0245, 0x4002), (0x024A, 0x6000)):
            self.assertEqual(user.SendMessageW(pane.window, message, flags << 16 | 1, at), 0)
        self.assertEqual(user.SendMessageW(pane.window, 0x0021, 0, 0), 3)  # never activated
        user.SendMessageW(pane.window, 0x020A, 0, 0)
        self.assertEqual([(stroke.kind, stroke.side) for stroke in pane.strokes()], [
            ("move", False), ("press", False), ("release", False), ("press", True), ("lost", False),
            ("leave", False), ("other", False)])
        self.assertEqual(pane.strokes(), [])
        user.SendMessageW(pane.window, 0x0245, 0x6002 << 16 | 1, (-5 & 0xFFFF) << 16 | 180)
        self.assertEqual(pane.strokes()[0].at, (180, -5))  # a screen above the first one
        pane.hide()
        self.assertFalse(shown())


class TheThread(unittest.TestCase):
    def test_it_runs_only_between_start_and_stop(self):
        desk = Desk()
        watch = Hands(desk)
        watch.start(Mock(), lambda: VIEW)
        watch.start(Mock(), lambda: VIEW)  # again is harmless
        time.sleep(0.05)
        desk.press(LEFT)
        until, found = time.monotonic() + 3, []
        while not found and time.monotonic() < until:
            found = watch.take()
            time.sleep(0.005)
        self.assertEqual([act.kind for act in found], ["press"])
        watch.stop()
        watch.stop()
        self.assertEqual((desk.began, desk.ended), (1, 1))
        self.assertNotIn("Roodini hands", [thread.name for thread in threading.enumerate()])

    def test_an_error_in_it_comes_with_the_next_question(self):
        desk = Desk()
        desk.under = Mock(side_effect=OSError("odd"))
        watch = Hands(desk)
        watch.start(Mock(), lambda: VIEW)
        time.sleep(0.05)
        with self.assertRaisesRegex(OSError, "odd"):
            watch.take()
        self.assertEqual(watch.take(), [])
        watch.stop()

    def test_elsewhere_than_on_windows_it_does_nothing(self):
        with patch.object(hands.sys, "platform", "linux"):
            watch = Hands()
            watch.start(Mock(), lambda: VIEW)
            self.assertIsNone(watch._thread)
            watch.stop()

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_what_was_pressed_on_another_screen_of_windows_is_forgotten(self):
        """Such as its question about an administrator, or signing in. Windows shows no program where the pointer is meanwhile, and
        told of that press afterwards: it counted as a click beside the picture, and Pick was paused for nothing."""
        found, notes, shown = hands._Windows(Mock(hwnd=0)), {LEFT}, [1]

        def pressed(code):
            before = code in notes
            notes.discard(code)
            return int(before)

        found.user = Mock(GetCursorInfo=lambda _info: shown[0], GetAsyncKeyState=pressed)
        found.pointer()
        self.assertEqual(found.state(LEFT), (False, True), "a tap here counts")
        shown[0] = 0
        found.pointer()
        notes.update((LEFT, KEYS["enter"]))
        found.tapped.add(RIGHT)  # that somebody else who asks has told of
        shown[0] = 1
        found.pointer()
        self.assertEqual([found.state(code) for code in (LEFT, RIGHT, KEYS["enter"])], [(False, False)] * 3)
        notes.add(LEFT)
        found.pointer()
        self.assertEqual(found.state(LEFT), (False, True), "and the next one does again")

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_windows_is_asked_with_the_size_it_wants_every_time(self):
        """It clears the size of a CURSORINFO, and refuses a question without one."""
        found = hands._Windows(Mock(hwnd=0))
        sizes = []

        def answer(info):
            sizes.append(info._obj.size)
            info._obj.size = 0
            return 1

        found.user = Mock(GetCursorInfo=answer, GetLastInputInfo=answer)
        for _ in range(2):
            found.pointer()
            found.last_input()
        cursor, last = ctypes.sizeof(hands._CursorInfo), ctypes.sizeof(hands._LastInput)
        self.assertEqual(sizes, [cursor, last, cursor, last])


# The looks at PhotoCraft ----------------------------------------------------------------------------------------------


class Watched:
    """A PhotoCraft that answers at once, and counts."""

    def __init__(self):
        self.ui, self.looks, self.rulers, self.asked = contract.report(), 0, False, []

    def call(self, method, **_params):
        self.looks += method == "ui.inspect"
        return self.ui

    def run(self, command, **params):
        self.asked.append((command, params))
        if isinstance(self.rulers, Exception):
            raise self.rulers
        return self.rulers


class TheLooks(unittest.TestCase):
    def watcher(self, **more):
        self.editor = Watched()
        found = menu.Watcher(self.editor, Mock(), **more)
        self.addCleanup(found.stop)
        return found

    @staticmethod
    def wait(done, seconds=3.0):
        until = time.monotonic() + seconds
        while not done() and time.monotonic() < until:
            time.sleep(0.002)
        return done()

    def test_look_soon_wakes_and_stop_still_stops(self):
        watcher = self.watcher(interval=30)
        watcher.start()
        self.assertTrue(self.wait(lambda: self.editor.looks == 1))
        asked = time.monotonic()
        watcher.look_soon()
        self.assertTrue(self.wait(lambda: watcher.looks_since(asked)))
        self.assertLess(time.monotonic() - asked, 1.0)
        began, shown = watcher.looks_since(asked)[0]
        self.assertGreater(began, asked)
        self.assertEqual(shown["document"]["name"], "kitchen.png")
        watcher.stop()
        self.assertTrue(self.wait(lambda: "roodini-watch" not in [t.name for t in threading.enumerate()]))

    def test_never_faster_than_twenty_a_second(self):
        watcher = self.watcher(interval=30)
        watcher.start()
        since = time.monotonic()
        while self.editor.looks < 10 and time.monotonic() - since < 30:  # a busy computer may take its time for them
            watcher.look_soon()
            time.sleep(0.001)
        took = time.monotonic() - since
        looks = self.editor.looks
        self.assertGreaterEqual(looks, 10)
        self.assertLessEqual(looks, took / 0.05 + 2)

    def test_extra_looks_are_not_time(self):
        """The results card takes two looks in a row for 0.4 s (Service.follow_results), and Uncover does the same."""
        watcher = self.watcher()
        watcher.on_view, watcher.on_ui = Mock(), Mock()
        watcher.poll()
        for _ in range(3):
            watcher.poll(extra=True)
        self.assertEqual((watcher.on_view.call_count, watcher.on_ui.call_count), (1, 1))
        self.assertEqual(len(watcher.looks_since(0.0)), 4)

    def test_the_last_eight_and_none_of_roodinis_own_tabs(self):
        watcher = self.watcher()
        for _ in range(10):
            watcher.poll()
        looks = watcher.looks_since(0.0)
        self.assertEqual(len(looks), menu.LOOKS_KEPT)
        self.assertEqual(sorted(looks, key=lambda look: look[0]), looks)
        self.editor.ui = contract.report()
        self.editor.ui["session"]["documents"][0]["name"] = "Roodini mask.png"
        last = looks[-1][0]
        watcher.poll()
        self.assertEqual(watcher.looks_since(last), [])
        self.assertEqual(watcher.snapshot()["document"]["name"], "kitchen.png")

    def test_a_picture_that_closed_is_a_look_too(self):
        watcher = self.watcher()
        self.editor.ui = contract.report(session={"active": None, "documents": []}, document=None)
        watcher.poll()
        self.assertIsNone(watcher.looks_since(0.0)[0][1]["document"])

    def test_the_rulers_are_asked_for_while_the_picture_takes_picks(self):
        watcher = self.watcher()
        watcher.poll()
        self.assertEqual((self.editor.asked, watcher.snapshot()["view"]["rulers"]), ([], None))
        watcher.rulers_wanted, self.editor.rulers = True, True
        watcher.poll(extra=True)  # nothing is known of them yet: at once
        self.assertEqual(self.editor.asked, [("prefs.get", {"path": "unitsAndRulers.showRulers"})])
        self.assertIs(watcher.snapshot()["view"]["rulers"], True)
        watcher.poll(extra=True)
        self.assertEqual(len(self.editor.asked), 1)
        self.editor.rulers = {"path": "unitsAndRulers.showRulers", "value": False}
        watcher.poll()
        self.assertIs(watcher.snapshot()["view"]["rulers"], False)
        self.editor.rulers = ControlError("unavailable while a modal dialog is open")
        watcher.poll()
        self.assertIs(watcher.snapshot()["view"]["rulers"], False)  # what was heard last stays

    def test_rulers_move_the_picture(self):
        view = {"canvas": [40, 100, 1040, 900], "window": [1440, 900], "zoom": 1.0, "ppp": 1.0, "center": [500, 400],
                "rulers": False}
        window, size = (0, 0, 1440, 900), (1000, 800)
        middle = canvas_pick.to_screen(view, window, size, (0.5, 0.5))
        ruled = dict(view, rulers=True)
        self.assertEqual([round(v, 6) for v in middle], [540, 500])
        moved = canvas_pick.to_screen(ruled, window, size, (0.5, 0.5))
        self.assertEqual([round(v, 6) for v in moved], [549, 509])
        back = canvas_pick.to_picture(ruled, window, size, moved)
        self.assertEqual([round(v, 6) for v in back], [0.5, 0.5])
        self.assertEqual(canvas_pick.canvas_on_screen(ruled, window), (58, 118, 1040, 900))
        for unknown in (None, "yes"):
            self.assertEqual(canvas_pick.inner(dict(view, rulers=unknown)), view["canvas"])


if __name__ == "__main__":
    unittest.main()
