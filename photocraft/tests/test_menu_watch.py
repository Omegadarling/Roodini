# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Roodini's bars are out of sight while a menu of PhotoCraft's menu bar is open (menu_watch, Workspace.menu_open). The
screen and the hands are played: the colours are those PhotoCraft 0.25 showed. No screen is read, no thread runs."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_canvas_bar as canvas  # noqa: E402
import test_r3_bar as bar_rig  # noqa: E402
from roodini_photocraft import hands, menu, menu_watch, win_shortcut  # noqa: E402
from roodini_photocraft.menu_watch import ALT, ENTER, ESC, F10, LEFT, MenuWatch, lit  # noqa: E402
from roodini_photocraft.tether import Tether  # noqa: E402

BAR, LIT, LIGHT, HOME, OURS = (83, 83, 83), (22, 122, 210), (124, 180, 255), (45, 120, 200), (22, 33, 39)
TITLES = {"File": (36, 68), "Edit": (72, 105), "Filter": (303, 345), "Help": (511, 549)}  # points, as at 100 %


class Screen:
    """PhotoCraft's menu bar, and the hands: what menu_watch._Windows asks Windows for."""

    def __init__(self, k=1.0, left=100, top=50):
        self.k, self.corner = k, (left, top)
        self.at, self.keys, self.tapped = (0, 0), set(), set()
        self.open, self.focus, self.blind, self.in_front, self.covered = "", "", False, True, False
        self.asked, self.lines, self.other = [], 0, None
        self.bars = ()  # Roodini's own over the menu bar, each from where to where in points

    def client(self):
        return (*self.corner, self.corner[0] + round(1536 * self.k), self.corner[1] + round(824 * self.k))

    def pointer(self):
        return (*self.at, 1)

    def under(self, x, y):
        at = (x - self.corner[0]) / self.k, (y - self.corner[1]) / self.k
        if any(a <= at[0] < b and at[1] < 26 for a, b in self.bars):
            return "roodini"
        return "" if self.covered else "photocraft"

    def front(self):
        return self.in_front

    def state(self, code):
        self.asked.append(code)
        tapped = code in self.tapped
        self.tapped.discard(code)
        return code in self.keys, tapped

    def hovered(self):
        x, y = (self.at[0] - self.corner[0]) / self.k, (self.at[1] - self.corner[1]) / self.k
        return next((name for name, (a, b) in TITLES.items() if a <= x < b and 0 <= y < 30), "")

    def line(self, x, y, wide):
        """The thin line as PhotoCraft draws it: the title under the pointer, that of the open menu, the one with the keyboard."""
        assert (x, y) == (self.corner[0], self.corner[1] + round(menu_watch.LINE * self.k))
        self.lines += 1
        if self.blind:
            return None
        if self.other:  # the picture of the window that was in front before
            return self.other[:wide]
        colours = [BAR] * wide
        for at in range(8, 20):
            colours[round(at * self.k)] = HOME  # PhotoCraft's little sign at the left end: too narrow for a title
        for name in {self.hovered(), self.open, self.focus} - {""}:
            a, b = (round(n * self.k) for n in TITLES[name])
            colours[a:b] = [LIGHT if name == self.focus else LIT] * (b - a)
        for a, b in ((round(n * self.k) for n in bar) for bar in self.bars):
            colours[a:b] = [OURS] * (b - a)
        return colours[:wide]


class TheLine(unittest.TestCase):
    def test_lit_titles(self):
        screen = Screen()
        self.assertEqual(lit(screen.line(100, 57, 575), 1.0), [])
        screen.open = "File"
        self.assertEqual(lit(screen.line(100, 57, 575), 1.0), [(36, 68)])
        screen.at = 100 + 320, 60
        self.assertEqual(lit(screen.line(100, 57, 575), 1.0), [(36, 68), (303, 345)])
        self.assertEqual(lit([], 1.0), [])
        # On a bright PhotoCraft, and at the right end of the line.
        self.assertEqual(lit([(240, 240, 240)] * 60 + [LIT] * 30, 1.0), [(60, 90)])
        self.assertEqual(lit([BAR] * 40 + [(95, 95, 95)] * 40, 1.0), [])  # hardly another colour
        self.assertEqual(lit(Screen(1.5).line(100, 50 + round(7 * 1.5), 800), 1.5), [])

    def test_what_is_no_menu_bar(self):
        page = [LIGHT, HOME, BAR, (255, 255, 255), (12, 12, 12)]
        self.assertEqual(lit([colour for colour in page for _ in range(40)], 1.0), [])  # a picture, all sorts of colours
        self.assertEqual(lit([BAR] * 400 + [(30, 30, 30)] * 160, 1.0), [])  # the tab of a browser


class Watch(unittest.TestCase):
    def setUp(self):
        self.screen, self.now, self.told = Screen(), 10.0, []
        self.start()

    def start(self):
        wide = 1536
        bar = SimpleNamespace(watcher=Mock(), call_soon=lambda fn, *args: fn(*args), tether=None)
        bar.watcher.snapshot.return_value = {"chrome": {"window": [wide, 824]}}
        self.watch = MenuWatch(bar, self.told.append)
        self.pass_time(0.5)

    def pass_time(self, seconds):
        for _ in range(round(seconds / 0.02)):
            self.now += 0.02
            self.watch.look(self.screen, self.now)

    def point(self, name, down=12):
        a, b = TITLES[name]
        k, (left, top) = self.screen.k, self.screen.corner
        self.screen.at = left + round((a + b) / 2 * k), top + round(down * k)

    def press(self, code=LEFT, held=0.08):
        self.screen.keys.add(code)
        self.pass_time(held)
        self.screen.keys.discard(code)
        self.pass_time(0.06)

    def choose(self, name):
        """A click on a title: PhotoCraft opens its menu, or closes the one that is open there."""
        self.point(name)
        self.pass_time(0.1)
        self.screen.open = "" if self.screen.open == name else name
        self.press()

    def test_hovering_alone_hides_nothing(self):
        before = self.screen.lines  # the few looks as PhotoCraft came to the front
        for name in TITLES:
            self.point(name)
            self.pass_time(0.5)
        self.assertEqual(self.told, [])
        self.assertEqual(self.screen.lines, before)  # the screen is not even read for it

    def test_a_menu_opens_is_walked_through_and_closes(self):
        for k in (1.0, 1.25, 1.5, 2.0):
            with self.subTest(k=k):
                self.screen, self.told = Screen(k), []
                self.start()
                self.choose("File")
                self.assertEqual(self.told, [True])
                self.pass_time(1.0)
                self.point("Filter")  # over to another title: PhotoCraft opens that one
                self.screen.open = "Filter"
                self.pass_time(1.0)
                self.screen.at = self.screen.corner[0] + round(330 * k), self.screen.corner[1] + round(300 * k)  # down into it
                self.pass_time(3.0)
                self.assertEqual(self.told, [True])
                self.screen.open = ""  # something was chosen
                self.press()
                self.pass_time(0.3)
                self.assertEqual(self.told, [True, False])

    def test_two_looks_without_a_lit_title_and_no_less(self):
        self.choose("File")
        self.screen.at = 140, 400
        self.pass_time(0.5)
        self.screen.open = ""  # between two menus PhotoCraft draws none for a moment
        self.pass_time(0.1)
        self.screen.open = "Edit"
        self.pass_time(1.0)
        self.assertEqual(self.told, [True])

    def test_esc_and_a_second_press_with_the_pointer_left_on_the_title(self):
        """The title stays lit: only what the hand did tells that its menu has gone."""
        for close in ("esc", "press"):
            with self.subTest(close=close):
                self.told.clear()
                self.choose("Edit")
                self.pass_time(0.5)
                self.assertEqual(self.told, [True])
                if close == "esc":
                    self.screen.open = ""
                    self.press(ESC)
                else:
                    self.choose("Edit")
                self.pass_time(0.3)
                self.assertEqual(self.told, [True, False])
                self.pass_time(1.0)
                self.assertEqual(self.told, [True, False])

    def test_enter_with_the_pointer_left_on_the_title(self):
        """Opened with the mouse, and a row chosen with the arrow keys. Nobody can tell whether that ran something or opened a
        further menu, and the bars must not lie over that one: they wait until the pointer has left the title."""
        for further in (True, False):
            with self.subTest(further_menu=further):
                self.told.clear()
                self.choose("File")
                self.pass_time(0.5)
                self.screen.open = "File" if further else ""
                self.press(ENTER)
                self.pass_time(3.0)
                self.assertEqual(self.told, [True])
                self.screen.at = 140, 300
                self.pass_time(1.0)
                self.assertEqual(self.told, [True] if further else [True, False])
                self.screen.open = ""
                self.pass_time(0.5)
                self.assertEqual(self.told, [True, False])

    def test_a_press_on_the_title_after_enter_may_open_it_again(self):
        self.choose("File")
        self.screen.open = ""
        self.press(ENTER)
        self.pass_time(0.5)
        self.choose("File")
        self.pass_time(1.0)
        self.assertEqual(self.told, [True])
        self.screen.at = 140, 300
        self.pass_time(1.0)
        self.assertEqual(self.told, [True])
        self.point("File")
        self.pass_time(0.3)
        self.choose("File")  # and now a second press closes it, as ever
        self.pass_time(0.3)
        self.assertEqual(self.told, [True, False])

    def test_a_key_that_ends_a_menu_the_arrows_have_led_to(self):
        """The pointer rests on File, and Edit is open. PhotoCraft may draw it away a little after the key."""
        for key in (ENTER, ESC):
            for late in (0, 0.04, 0.1, 0.5):
                for phase in range(5):
                    with self.subTest(key=key, late=late, phase=phase):
                        self.screen, self.told = Screen(), []
                        self.start()
                        self.choose("File")
                        self.pass_time(0.5)
                        self.screen.open = "Edit"
                        self.pass_time(0.5 + phase * 0.02)
                        self.screen.keys.add(key)
                        if not late:
                            self.screen.open = ""
                        self.pass_time(late)
                        self.screen.open = ""
                        self.pass_time(0.1)
                        self.screen.keys.discard(key)
                        self.pass_time(0.5)
                        self.assertEqual(self.told, [True, False])

    def test_a_further_menu_of_one_the_arrows_have_led_to(self):
        self.choose("File")
        self.pass_time(0.5)
        self.screen.open = "Edit"
        self.pass_time(0.5)
        self.press(ENTER)
        self.pass_time(2.0)
        self.screen.open = "File"  # and later on back to the first one
        self.pass_time(2.0)
        self.assertEqual(self.told, [True])

    def test_alt_and_f10_lead_into_the_menu_bar(self):
        self.screen.at = 700, 500
        self.press(F10)
        self.pass_time(0.5)
        self.assertEqual(self.told, [])  # nothing is lit
        self.screen.focus = "File"
        self.press(F10)
        self.pass_time(0.2)
        self.assertEqual(self.told, [True])
        self.screen.focus = ""
        self.press(ESC)
        self.pass_time(0.3)
        self.assertEqual(self.told, [True, False])
        self.screen.keys.add(ALT)  # held, and then the letter
        self.pass_time(0.8)
        self.screen.open = "Edit"
        self.pass_time(0.2)
        self.assertEqual(self.told, [True, False, True])

    def test_alt_while_painting_reads_nothing_into_the_pointer(self):
        self.point("File")  # it rests on a title, and the title is lit for that alone
        self.press(ALT, held=0.5)
        self.pass_time(0.5)
        self.assertEqual(self.told, [])

    def test_presses_elsewhere_are_nobody_s_business(self):
        self.screen.at = 700, 500
        self.screen.asked.clear()
        self.press()
        self.assertNotIn(LEFT, self.screen.asked)
        self.screen.at = 100 + 900, 60  # the bar at the top, right of the titles: it only moves the window
        self.press()
        self.point("File")
        self.screen.covered = True  # another window lies there
        self.press()
        self.pass_time(0.5)
        self.assertEqual(self.told, [])

    def test_a_tap_that_is_over_between_two_looks(self):
        self.point("File")
        self.pass_time(0.1)
        self.screen.open = "File"
        self.screen.tapped.add(LEFT)
        self.pass_time(0.2)
        self.assertEqual(self.told, [True])

    def test_an_older_tap_that_windows_still_tells_of_opens_nothing(self):
        self.screen.at = 700, 500
        self.pass_time(0.1)
        self.screen.tapped.add(LEFT)  # it was on the picture
        self.point("File")
        self.pass_time(0.5)
        self.assertEqual(self.told, [])

    def test_a_finger_whose_press_comes_with_the_pointer(self):
        self.screen.at = 700, 500
        self.pass_time(0.1)
        self.point("File")
        self.screen.open = "File"
        self.press()
        self.pass_time(0.2)
        self.assertEqual(self.told, [True])

    def test_another_program_in_front_and_back_to_a_menu_that_is_still_open(self):
        self.choose("File")
        self.screen.at = 700, 500
        self.pass_time(0.5)
        self.screen.in_front = False
        self.pass_time(0.2)
        self.assertEqual(self.told, [True, False])
        self.screen.in_front = True
        self.pass_time(0.3)
        self.assertEqual(self.told, [True, False, True])

    def test_what_the_window_before_has_left_on_the_screen(self):
        """The guide in the browser, then a click on Roodini's bar: it went out of sight under the hand, and the click fell into the
        picture. The browser's own picture was still there where PhotoCraft's titles are."""
        browser = [(43, 43, 43)] * 30 + [(200, 200, 200)] * 45 + [(43, 43, 43)] * 500
        for still in (0.02, 0.06, 0.1, 0.14, 0.18):  # s for which it stays
            for moves in (False, True):  # it shrinks into the taskbar
                with self.subTest(still=still, moves=moves):
                    self.screen, self.told = Screen(), []
                    self.start()
                    self.screen.at, self.screen.covered, self.screen.in_front = (700, 700), True, False
                    self.pass_time(0.5)
                    self.screen.covered, self.screen.in_front = False, True
                    for step in range(round(still / 0.02)):
                        self.screen.other = browser[13 * step * moves:] + browser
                        self.pass_time(0.02)
                    self.screen.other = None
                    self.pass_time(1.0)
                    self.assertEqual(self.told, [])

    def test_roodini_s_own_bar_over_the_menu_bar_is_no_menu(self):
        """Letters at 175 %: the bars reached up to the menu bar, and when PhotoCraft came to the front the piece of one that
        lay there was taken for an open menu. Everything of Roodini's went away and came back, just as somebody pressed Save."""
        for bars in (((420, 500),), ((36, 100),), ((250, 330), (400, 460)), ((200, 575),), ((0, 575),)):
            for k in (1.0, 1.75):
                with self.subTest(bars=bars, k=k):
                    self.screen, self.told = Screen(k), []
                    self.start()
                    self.screen.at, self.screen.covered, self.screen.in_front = (900, 900), True, False
                    self.pass_time(0.5)
                    self.screen.bars, self.screen.covered, self.screen.in_front = bars, False, True
                    self.pass_time(1.0)
                    self.assertEqual(self.told, [])

    def test_a_menu_beside_roodini_s_own_bar(self):
        self.screen.bars = (300, 575),
        self.choose("File")
        self.pass_time(0.3)
        self.assertEqual(self.told, [True])
        self.choose("File")
        self.pass_time(0.5)
        self.assertEqual(self.told, [True, False])

    def test_a_quick_click_on_a_title_right_out_of_another_program(self):
        """It was over between two looks, and the menu lay under the bars until the pointer went away and came back."""
        self.screen.at, self.screen.covered, self.screen.in_front = (700, 500), True, False
        self.pass_time(0.5)
        self.screen.tapped.add(LEFT)  # a click in the other program
        self.pass_time(0.1)
        self.screen.covered, self.screen.in_front = False, True
        self.point("Edit")
        self.pass_time(0.5)
        self.assertEqual(self.told, [])  # the title is lit for the pointer alone
        self.screen.at, self.screen.covered, self.screen.in_front = (700, 500), True, False
        self.pass_time(0.5)
        self.screen.covered, self.screen.in_front = False, True
        self.point("File")
        self.screen.open = "File"
        self.screen.tapped.add(LEFT)
        self.pass_time(0.2)
        self.assertEqual(self.told, [True])

    def test_back_to_the_open_menu_with_the_pointer_still_on_its_title(self):
        """A question of Windows' own lay over everything for a moment."""
        self.choose("File")
        self.pass_time(0.5)
        self.screen.covered, self.screen.in_front = True, False
        self.pass_time(0.5)
        self.screen.covered, self.screen.in_front = False, True
        self.pass_time(0.5)
        self.assertEqual(self.told, [True, False, True])
        self.screen.at, self.screen.open = (700, 500), ""
        self.pass_time(0.5)
        self.assertEqual(self.told, [True, False, True, False])
        self.point("File")  # it was that one, but now nothing is open
        self.press(ALT)
        self.pass_time(0.5)
        self.assertEqual(self.told, [True, False, True, False])

    def test_where_the_screen_cannot_be_read(self):
        """Out of sight from a press on the menu bar until the next one that is not on it."""
        self.screen.blind = True
        self.choose("File")
        self.pass_time(2.0)
        self.assertEqual(self.told, [True])
        self.screen.at = 140, 300
        self.pass_time(1.0)
        self.assertEqual(self.told, [True])
        self.press()
        self.assertEqual(self.told, [True, False])
        self.press(ALT)  # a key alone says too little there
        self.pass_time(0.5)
        self.assertEqual(self.told, [True, False])

    def test_an_error_never_leaves_the_bars_out_of_sight(self):
        self.watch.open = True
        windows = Mock()
        windows.client.side_effect = OSError("gone")
        self.watch._make = Mock(return_value=windows)
        with patch.object(self.watch._stop, "wait", side_effect=lambda _s: self.watch.stop()):
            self.watch._run()
        self.assertEqual(self.told, [False])

    def test_elsewhere_than_on_windows_nothing_is_watched(self):
        with patch.object(menu_watch.sys, "platform", "linux"), patch.object(menu_watch, "threading") as threads:
            self.watch.start()
            threads.Thread.assert_not_called()


class User:
    """user32: that a button was pressed since the last question it tells only once, whoever asks first."""

    def __init__(self):
        self.down, self.note = set(), set()

    def GetAsyncKeyState(self, code):
        answer = (-0x8000 if code in self.down else 0) | (code in self.note)
        self.note.discard(code)
        return answer

    def GetSystemMetrics(self, _which):
        return 0


class ShortTaps(unittest.TestCase):
    """A tap on a touchpad is down for a few milliseconds. The menu watch, the keys, Pick and Tk's thread all ask Windows."""

    def windows(self, user, screen=None):
        with patch.object(hands.c, "WinDLL", Mock(), create=True):  # there is none elsewhere than on Windows
            found = hands._Windows(SimpleNamespace(hwnd=1))
        found.user = user
        for name in ("client", "pointer", "under", "front", "line") if screen else ():
            setattr(found, name, getattr(screen, name))
        return found

    def tap(self, at):
        """(what the menu watch told, whether the keys know of a press) after a tap of 5 ms on File, ``at`` ms from the start."""
        screen, user, told, now = Screen(), User(), [], [10.0]
        bar = SimpleNamespace(watcher=Mock(), call_soon=lambda fn, *args: fn(*args), tether=None)
        bar.watcher.snapshot.return_value = {"chrome": {"window": [1536, 824]}}
        watch, hand = MenuWatch(bar, told.append), win_shortcut.Hand(self.windows(user, screen))
        windows, tether = self.windows(user, screen), Tether.__new__(Tether)
        tether.available, tether.user32 = True, user
        screen.at = screen.corner[0] + 50, screen.corner[1] + 12
        with patch.object(win_shortcut, "time", SimpleNamespace(monotonic=lambda: now[0])):
            for ms in range(800):
                now[0] += 0.001
                if ms == at:
                    user.down.add(LEFT)
                    user.note.add(LEFT)
                elif ms == at + 5:
                    user.down.discard(LEFT)
                    screen.open = "File"
                if ms % 33 == 0:
                    tether.down(LEFT)  # canvas_keys, first_lesson, make_room
                if ms % 16 == 0:
                    hand.look()
                if ms % 31 == 0:
                    watch.look(windows, now[0])
        return told, hand.press is not None

    def test_nobody_takes_it_away_from_the_others(self):
        for at in range(400, 500, 7):
            with self.subTest(at):
                self.assertEqual(self.tap(at), ([True], True))

    def test_each_of_them_is_told_once(self):
        user = User()
        one, other = self.windows(user), self.windows(user)
        user.down, user.note = {LEFT}, {LEFT}
        self.assertEqual([one.state(LEFT), one.state(LEFT)], [(True, True), (True, False)])
        user.down = set()
        self.assertEqual([other.state(LEFT), other.state(LEFT), one.state(LEFT)], [(False, True), (False, False), (False, False)])
        user.note = {LEFT}
        one.wait(0.005)  # Pick looks at the mouse in between, too
        self.assertEqual([other.state(LEFT), one.state(LEFT), one.state(LEFT)], [(False, True), (False, True), (False, False)])


class OutOfSight(bar_rig.Rig):
    """What the bars do with it."""

    def setUp(self):
        super().setUp()
        self.pc["chrome"] = menu.chrome_of(bar_rig.chrome())
        self.looks = []
        self.bar.watcher.looks_since.side_effect = lambda _since: self.looks
        self.after = []
        after = self.bar.root.after
        kept = patch.object(self.bar.root, "after",
                            side_effect=lambda ms, fn=None, *args: self.after.append(fn) if fn == self.ws._menu_gone else after(ms, fn, *args))
        kept.start()
        self.addCleanup(kept.stop)

    def solid(self):
        return {name: float(strip.window.attributes("-alpha")) for name, strip in self.ws.strips.items()}

    def test_they_go_and_come_back_as_they_were(self):
        ws = self.ws
        ws.navigate("fill")
        ws.notice("Something to read.")
        ws.sync()
        before = {strip.name: strip.point for strip in ws.strips.values()}, ws.main, ws.main.point, ws.toast
        ws.menu_open(True)
        self.assertEqual(set(self.solid().values()), {0.0})  # Windows gives every click to what lies under them
        self.assertEqual({float(card.window.attributes("-alpha")) for card in (ws.main, ws.toast)}, {0.0})
        self.pc["document"] = dict(self.pc["document"], name="Other.png")
        ws.sync()
        self.assertEqual(({strip.name: strip.point for strip in ws.strips.values()}, ws.main, ws.main.point, ws.toast), before)
        ws.menu_open(False)
        self.assertEqual(set(self.solid().values()), {0.0})  # not before PhotoCraft was looked at: a dialog may come now
        self.assertEqual(self.after, [ws._menu_gone])
        self.looks.append((1.0, self.pc))
        self.after.pop()()
        self.assertEqual(set(self.solid().values()), {1.0})
        self.assertEqual(float(ws.main.window.attributes("-alpha")), 1.0)
        self.assertEqual(ws.main.point, before[2])

    def test_a_dialog_that_was_chosen_in_the_menu_takes_their_place(self):
        ws = self.ws
        ws.menu_open(True)
        ws.menu_open(False)
        self.pc["chrome"] = dict(self.pc["chrome"], dialog=True)  # Export As
        self.looks.append((1.0, self.pc))
        shown = []
        with patch.object(ws, "_seen_through", side_effect=lambda on: shown.append((on, ws.aside))):
            self.after.pop()()
        self.assertEqual(shown, [(False, "dialog")])  # they had gone for it before they could be seen again
        self.assertIsNone(ws.strips["operations"].point)

    def test_the_next_menu_comes_before_the_last_one_has_gone(self):
        ws = self.ws
        ws.menu_open(True)
        ws.menu_open(False)
        ws.menu_open(True)
        self.looks.append((1.0, self.pc))
        self.after.pop()()
        self.assertEqual(set(self.solid().values()), {0.0})
        ws.menu_open(False)
        self.assertEqual(set(self.solid().values()), {1.0})

    def test_without_an_answer_from_photocraft_they_come_back_after_a_second(self):
        ws, now = self.ws, [50.0]
        with patch("roodini_photocraft.canvas_bar.time.monotonic", lambda: now[0]):
            ws.menu_open(True)
            ws.menu_open(False)
            now[0] += 1.1
            self.after.pop()()
        self.assertEqual(set(self.solid().values()), {1.0})

    def test_the_watch_begins_only_over_a_real_window(self):
        self.assertIsNone(self.ws.menus)
        self.assertIsInstance(self.fixture, canvas.CanvasTests)


if __name__ == "__main__":
    unittest.main()
