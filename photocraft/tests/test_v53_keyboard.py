# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.53, the keyboard goes back to PhotoCraft after a click on Roodini, so that its shortcuts go on working: only while
nothing of Roodini's needs it (``Workspace._hand_back``), and only on Windows (``Tether.front``, ``Tether.give_back``).

The bars are test_canvas_bar's withdrawn windows; the tether and Windows itself are stand-ins. No PhotoCraft."""

import ctypes
import sys
import unittest
from ctypes import wintypes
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
from roodini_photocraft import canvas_bar  # noqa: E402
from roodini_photocraft.tether import Tether  # noqa: E402

LEFT, TAB = 0x01, 0x09


class ItGoesBack(slim.SlimRig):
    def setUp(self):
        super().setUp()
        self.tether = self.fixture.tether
        self.tether.front.return_value = "roodini"
        self.tether.down.return_value = False
        self.cursor = None  # what has the keyboard inside Roodini
        for name, found in (("focus_get", lambda: self.cursor), ("grab_current", lambda: self.grab)):
            stub = patch.object(self.bar.root, name, side_effect=found)
            stub.start()
            self.addCleanup(stub.stop)
        self.grab = None
        self.arrange()

    def goes(self):
        """Whether PhotoCraft gets the keyboard at the next look."""
        self.tether.give_back.reset_mock()
        self.sync()
        return self.tether.give_back.called

    def test_after_a_click_on_a_bar_or_a_card(self):
        self.assertTrue(self.goes())
        self.ws.open_tool("remove")
        self.assertTrue(self.goes())
        self.cursor = self.bar.root
        self.assertTrue(self.goes())

    def test_only_from_roodinis_own_bars(self):
        for front in ("photocraft", "menu", "dialog", ""):
            self.tether.front.return_value = front
            with self.subTest(front):
                self.assertFalse(self.goes())

    def test_not_while_a_field_has_the_cursor(self):
        self.cursor = self.entry
        self.assertFalse(self.goes())
        self.cursor = self.button("Find")  # a button has no use for it
        self.assertTrue(self.goes())
        self.cursor = None
        self.ws.open_tool("generate")
        self.cursor = next(iter(slim.contract.widgets(self.ws.main.body, tk.Text)))  # its prompt
        self.assertFalse(self.goes())

    def test_leaving_a_field_with_esc_gives_it_back(self):
        card, self.cursor = self.card, self.entry
        with patch.object(card.window, "focus_set", side_effect=lambda: setattr(self, "cursor", card.window)):
            self.assertFalse(self.goes())
            self.assertEqual(card.escape(SimpleNamespace(widget=self.entry)), "break")
            self.assertTrue(self.goes())
        self.live.escape.assert_not_called()  # that Esc was the field's

    def test_not_while_a_job_can_be_cancelled_with_esc(self):
        self.arrange(job=slim.OTHER)
        self.assertFalse(self.goes())
        self.assertEqual(self.ws.main.name, "progress")

    def test_the_card_of_a_job_takes_it_over_from_the_bar_that_was_pressed(self):
        """The bar goes away as its job begins, and Windows gave its keyboard to PhotoCraft, which then heard Esc."""
        at, over = Mock(return_value=(700, 500)), Mock(return_value=None)
        with patch.object(self.bar.root, "winfo_pointerxy", at), patch.object(self.bar.root, "winfo_containing", over), \
                patch.object(tk.Toplevel, "focus_force") as takes:
            self.tether.front.return_value = "photocraft"
            self.goes()
            self.heard("<ButtonPress>")  # on the green button
            self.ws._answering = float("-inf")
            self.arrange(job=slim.OTHER)
            self.goes()
            self.assertEqual((self.ws.main.name, takes.call_count), ("progress", 1))
            self.tether.front.return_value = "roodini"
            at.return_value = (706, 494)  # a hand is never quite still
            self.assertFalse(self.goes())
            at.return_value = (900, 300)  # the artist goes on in the picture
            self.assertTrue(self.goes())
            over.return_value = self.ws.main.window  # and comes back, to press Cancel
            self.assertFalse(self.goes())
            self.assertEqual(takes.call_count, 1)
            field = SimpleNamespace(winfo_class=lambda: "Entry")  # in an open panel
            for cursor, calls in ((None, 1), (self.bar.root, 1), (field, 0)):  # the bar is still on its way out
                with self.subTest(calls=calls):
                    self.cursor = None
                    self.arrange()
                    self.goes()
                    self.arrange(job=slim.OTHER)
                    self.cursor = cursor
                    takes.reset_mock()
                    self.goes()
                    self.assertEqual(takes.call_count, calls)
            self.cursor = None

    def test_a_job_from_elsewhere_or_of_an_artist_who_went_on_takes_nothing(self):
        at, clock = Mock(return_value=(700, 500)), Mock(return_value=100.0)
        with patch.object(self.bar.root, "winfo_pointerxy", at), \
                patch.object(self.bar.root, "winfo_containing", return_value=None), \
                patch.object(canvas_bar.time, "monotonic", clock), patch.object(tk.Toplevel, "focus_force") as takes:
            self.tether.front.return_value = "photocraft"
            for name, later, point in (("the browser page", 103.5, (700, 500)), ("moved on", 100.2, (300, 300))):
                with self.subTest(name):
                    at.return_value, clock.return_value = (700, 500), 100.0
                    self.arrange()
                    self.heard("<ButtonPress>")
                    self.goes()
                    at.return_value, clock.return_value = point, later
                    self.arrange(job=slim.OTHER)
                    self.goes()
                    self.assertEqual(self.ws.main.name, "progress")
            takes.assert_not_called()

    def test_every_bar_hears_esc_as_a_whole(self):
        """After a click its window has the keyboard, not the canvas in it."""
        self.assertTrue(self.ws.strips)
        for name, strip in self.ws.strips.items():
            with self.subTest(name):
                self.assertIn("<Key-Escape>", strip.window.bind())

    def test_also_while_a_card_is_open(self):
        """Esc closes it from PhotoCraft (canvas_keys). Only where Windows refuses Roodini that key the card keeps the
        keyboard, as it did before 0.57: else Ctrl+S after a click in it went nowhere."""
        self.tether.has.return_value = True
        self.ws.panel("settings")
        self.assertTrue(self.goes())
        self.tether.has.return_value = False
        self.assertFalse(self.goes())
        self.tether.has.assert_called_with("escape")
        self.ws.panel(None)
        self.assertTrue(self.goes())
        self.ws.notice("Select something first.")  # a short notice does not count
        self.assertTrue(self.goes())

    def test_a_field_from_before_a_detour_to_photocraft_has_no_claim(self):
        """Words typed, an object clicked in PhotoCraft, then + pressed: Windows puts the cursor back into the field
        with the click, and the next letter would be typed there."""
        field, window, plus = self.entry, self.card.window, self.button("Find")
        for before, had, pressed, leaves in (
                ("photocraft", field, plus, True), ("", field, plus, False),  # from a browser, with words to paste
                ("photocraft", field, self.card.body, True), ("photocraft", field, field, False),
                ("photocraft", field, field.placeholder, False),  # the example in an empty field
                ("photocraft", plus, plus, False), ("photocraft", None, plus, False),
                ("roodini", field, plus, False)):  # words typed, + pressed, then Enter
            with self.subTest(before=before, pressed=pressed.winfo_class()), \
                    patch.object(window, "focus_lastfor", return_value=had), \
                    patch.object(window, "focus_set") as gives_up:
                self.ws._hand_on_mouse(SimpleNamespace(widget=field))
                self.tether.front.return_value = before
                self.goes()
                self.ws._hand_on_mouse(SimpleNamespace(widget=pressed))
                self.assertIs(gives_up.called, leaves)
                gives_up.reset_mock()
                self.ws._hand_on_mouse(SimpleNamespace(widget=plus))  # only the first press after it
                gives_up.assert_not_called()

    def test_that_field_keeps_it_on_a_side_card(self):
        """Such as the one for a service's key: it keeps the keyboard as long as it is open."""
        self.ws._from_photocraft = True
        side = slim.tk.Toplevel(self.bar.root)
        self.addCleanup(side.destroy)
        with patch.object(side, "focus_lastfor", return_value=self.entry), patch.object(side, "focus_set") as gives_up:
            self.ws._hand_on_mouse(SimpleNamespace(widget=slim.tk.Button(side)))
            gives_up.assert_not_called()

    def test_a_press_on_a_window_of_tks_own(self):
        self.ws._from_photocraft = True
        self.ws._hand_on_mouse(SimpleNamespace(widget=".#menu"))  # tkinter knows it by its name alone
        self.assertFalse(self.ws._from_photocraft)

    def test_only_the_program_that_was_in_front_last_counts(self):
        for programs, expected in ((("photocraft",), True), (("photocraft", ""), False), (("", "photocraft"), True),
                                   (("photocraft", "roodini"), True), ((), False)):
            self.ws._from_photocraft = False
            for self.tether.front.return_value in programs:
                self.goes()
            with self.subTest(programs):
                self.assertIs(self.ws._from_photocraft, expected)

    def test_not_for_people_who_walk_through_the_buttons(self):
        self.goes()  # the bindings are made
        for sequence, stays in (("<KeyPress-Tab>", True), ("a click", False), ("<KeyRelease-Tab>", True),
                                ("a click", False)):
            self.click() if sequence == "a click" else self.heard(sequence)
            with self.subTest(sequence):
                self.assertIs(self.goes(), not stays)

    def click(self):
        """A click on Roodini, and what comes after it: (ms until then, what is done then)."""
        self.heard("<ButtonPress>")
        with patch.object(self.bar.root, "after") as after:
            self.heard("<ButtonRelease>")
        (wait, then), _ = after.call_args
        then()
        return wait, then

    def test_not_before_a_click_has_done_its_work(self):
        """The click on Edit opens its card first, then puts the cursor into the prompt (Workspace.open_tool)."""
        clock = Mock(return_value=100.0)
        with patch.object(canvas_bar.time, "monotonic", clock):
            self.goes()
            self.heard("<ButtonPress>")
            self.tether.down.return_value = True
            for clock.return_value in (100.2, 101.0, 101.8):  # held for a while, as on a slider
                self.assertFalse(self.goes())
            self.tether.down.return_value = False  # let go: the control answers before anybody else hears of it
            clock.return_value = 101.9
            self.tether.give_back.reset_mock()
            self.assertTrue(self.ws.open_tool("fill"))
            self.tether.give_back.assert_not_called()
            with patch.object(self.bar.root, "after") as after:
                self.heard("<ButtonRelease>")
            (wait, then), _ = after.call_args
            self.assertEqual(wait, 600)  # the card shows first, then its prompt takes the cursor
            clock.return_value = 102.3
            self.assertFalse(self.goes())
            self.cursor = next(iter(slim.contract.widgets(self.ws.main.body, tk.Text)))
            clock.return_value = 102.5
            then()
            self.assertFalse(self.goes())
            self.cursor = None
            self.assertTrue(self.goes())
            self.heard("<ButtonPress>")  # its end is never heard: the card went away under the pointer
            self.assertFalse(self.goes())
            clock.return_value = 103.6
            self.assertTrue(self.goes())

    def heard(self, sequence):
        """Run what the bars bound to ``sequence`` for all windows."""
        for line in self.bar.root.bind_all(sequence).splitlines():
            if "[" in line:
                self.bar.root.tk.call(line.split("[", 1)[1].split()[0], *["2"] * 19)

    def test_not_while_a_mouse_button_or_tab_is_down(self):
        self.tether.down.side_effect = lambda *keys: LEFT in keys and TAB in keys
        self.assertFalse(self.goes())
        self.tether.down.side_effect = None

    def test_not_while_a_message_or_an_open_list_has_everything(self):
        self.grab = self.bar.root
        self.assertFalse(self.goes())
        self.grab = None
        for broken in ("focus_get", "grab_current"):  # it is a window Tk itself made
            with self.subTest(broken), patch.object(self.bar.root, broken, side_effect=KeyError("popdown")):
                self.assertFalse(self.goes())

    def test_while_results_wait_it_goes_back_too(self):
        slim.contract.canvas.CanvasTests._waiting_results(self.fixture)
        self.ws.last_layout = None
        self.assertTrue(self.goes())
        self.assertEqual(self.ws.main.name, "results")

    def test_esc_can_stop_picks_while_pick_is_off(self):
        self.arrange(picks=slim.running(), job=slim.JOB, live={"on": False, "why": ""})
        self.assertFalse(self.goes())  # Esc is Roodini's only while Pick is on
        self.arrange(picks=slim.running(), job=slim.JOB)
        self.assertTrue(self.goes())

    def test_soon_after_the_button_is_let_go(self):
        self.goes()
        self.tether.give_back.reset_mock()
        wait, _then = self.click()
        self.assertEqual(wait, 80)
        self.tether.give_back.assert_called_once_with()

    def test_the_next_click_has_begun_by_then(self):
        self.goes()
        self.heard("<ButtonPress>")
        with patch.object(self.bar.root, "after") as after:
            self.heard("<ButtonRelease>")
        self.heard("<ButtonPress>")
        self.tether.give_back.reset_mock()
        after.call_args.args[1]()
        self.tether.give_back.assert_not_called()

    def test_an_error_in_it_never_closes_the_bars(self):
        self.tether.front.side_effect = OSError("gone")
        with patch("roodini_photocraft.canvas_bar.traceback.print_exc") as printed:
            self.sync()
            self.sync()
        self.assertTrue(self.ws.active)
        self.assertEqual(printed.call_count, 1)

    def test_only_on_windows(self):
        self.tether.available = False
        self.bar.tied = False
        self.ws._hand_watched = False
        self.ws._hand_back()
        self.assertFalse(self.ws._hand_watched)
        self.tether.give_back.assert_not_called()

    def test_the_bindings_are_made_once(self):
        with patch.object(self.bar.root, "bind_all") as bind:
            for _ in range(3):
                self.ws._hand_back()
        bind.assert_not_called()  # made at the first look already
        self.assertTrue(self.ws._hand_watched)
        self.assertEqual(canvas_bar.HAND_BACK, 80)


class Windows:
    """The windows of one desktop as user32 tells them: handle: (thread, process, class)."""

    def __init__(self, windows, front):
        self.windows, self.front, self.flags, self.keys, self.brought = windows, front, 0, set(), []
        self.answers, self.asked = True, 0

    def GetForegroundWindow(self):
        return self.front

    def GetWindowThreadProcessId(self, hwnd, pid):
        thread, process, _name = self.windows[hwnd.value]
        if pid is not None:
            pid._obj.value = process
        return thread

    def GetGUIThreadInfo(self, thread, info):
        numbers = info._obj
        assert numbers[0] == ctypes.sizeof(numbers) == (72 if ctypes.sizeof(ctypes.c_void_p) == 8 else 48)
        numbers[1] = self.flags
        return thread in {row[0] for row in self.windows.values()}

    def GetClassNameW(self, hwnd, name, _size):
        name.value = self.windows[hwnd.value][2]

    def GetAsyncKeyState(self, key):
        return -0x8000 if key in self.keys else 1  # pressed since the last question is not down

    def IsIconic(self, hwnd):
        return hwnd.value == 13

    def SendMessageTimeoutW(self, hwnd, message, _word, _long, _flags, ms, _result):
        assert hwnd.value == 11 and message == 0 and ms <= 100
        self.asked += 1
        return int(self.answers)

    def SetForegroundWindow(self, hwnd):
        self.brought.append(hwnd.value)
        return 1


class TheTether(unittest.TestCase):
    PHOTOCRAFT, ROODINI = 101, 202

    def setUp(self):
        self.user = Windows({11: (5, self.PHOTOCRAFT, "Window Class"), 12: (5, self.PHOTOCRAFT, "Window Class"),
                             13: (5, self.PHOTOCRAFT, "Window Class"),
                             21: (7, self.ROODINI, "TkTopLevel"), 22: (7, self.ROODINI, "#32770"),
                             23: (8, self.ROODINI, "TkTopLevel"), 31: (9, 303, "Notepad")}, 21)
        tether = self.tether = Tether.__new__(Tether)
        tether.available, tether.hwnd, tether.editor_pid, tether._ui_thread = True, 11, None, 7
        tether.ctypes, tether.wintypes, tether.user32, tether.kernel32 = ctypes, wintypes, self.user, Mock()
        size = patch.object(wintypes, "DWORD", ctypes.c_uint32)  # as on Windows; ctypes' own has 8 bytes elsewhere
        size.start()
        self.addCleanup(size.stop)

    def test_whose_window_is_in_front(self):
        for hwnd, expected in ((11, "photocraft"), (12, "photocraft"), (21, "roodini"), (22, "dialog"), (23, ""),
                               (31, ""), (0, "")):
            self.user.front = hwnd
            with self.subTest(hwnd):
                self.assertEqual(self.tether.front(), expected)

    def test_a_menu_of_roodinis(self):
        for flags, expected in ((0x04, "menu"), (0x10, "menu"), (0x08, "menu"), (0x01, "roodini"), (0x02, "roodini")):
            self.user.flags = flags
            with self.subTest(flags):
                self.assertEqual(self.tether.front(), expected)

    def test_before_photocraft_is_found(self):
        self.tether.hwnd = 0
        self.assertEqual(self.tether.front(), "roodini")

    def test_what_is_down(self):
        self.assertFalse(self.tether.down(LEFT, TAB))
        self.user.keys = {TAB}
        self.assertTrue(self.tether.down(LEFT, TAB))
        self.assertFalse(self.tether.down(LEFT))
        self.assertFalse(self.tether.down())

    def test_photocraft_comes_to_the_front(self):
        for hwnd, expected in ((11, True), (13, False), (0, False)):  # its window, a minimized one, none
            self.user.brought.clear()
            with self.subTest(hwnd), patch.object(self.tether, "find", return_value=hwnd):
                self.assertIs(self.tether.give_back(), expected)
                self.assertEqual(self.user.brought, [hwnd] if expected else [])

    def test_not_while_photocraft_is_at_work(self):
        """Windows would hold Roodini up until PhotoCraft takes messages again. It is asked once a second."""
        clock = Mock(return_value=100.0)
        with patch("roodini_photocraft.tether.time.monotonic", clock), \
                patch.object(self.tether, "find", return_value=11):
            self.user.answers = False
            for clock.return_value, asked in ((100.0, 1), (100.25, 1), (100.9, 1), (101.1, 2)):
                self.assertFalse(self.tether.give_back())
                self.assertEqual((self.user.asked, self.user.brought), (asked, []))
            self.user.answers = True
            clock.return_value = 102.2
            self.assertTrue(self.tether.give_back())
            self.assertEqual(self.user.brought, [11])

    def test_harmless_elsewhere(self):
        self.tether.available = False
        self.assertEqual((self.tether.front(), self.tether.down(LEFT), self.tether.give_back()), ("", False, False))


if __name__ == "__main__":
    unittest.main()
