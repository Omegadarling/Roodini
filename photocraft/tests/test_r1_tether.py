# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Tie the controls to PhotoCraft's main window, never to its invisible helper window.

PhotoCraft's window library (winit) keeps a 14 x 14 helper with the tool-window style that Windows reports as
visible and without an owner. At a first start it can be PhotoCraft's only window when Roodini looks. Fake
windows test the choice; on Windows real stand-in windows of this process do too, on a desktop of this test
that nobody sees.
"""

import os
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

if __package__:
    from . import test_canvas_bar as canvas
else:
    import test_canvas_bar as canvas

from roodini_photocraft import tether as tether_module  # noqa: E402
from roodini_photocraft import tips, ui  # noqa: E402
from roodini_photocraft.howto import hint  # noqa: E402
from roodini_photocraft.tether import MIN_SIZE, RELOOK_S, Tether  # noqa: E402

TOOL, APPWINDOW = 0x80, 0x40000
HELPER_EX = 0x08000000 | 0x20 | 0x80000 | TOOL  # winit: NOACTIVATE, TRANSPARENT, LAYERED and TOOLWINDOW
HELPER = (0, 0, 14, 14)
MAIN = (60, 40, 1660, 990)
SCREEN = (0, 0, 1920, 1080)
WAITING = "Waiting for PhotoCraft's window to open. Roodini appears on it by itself."
SMALL = "Waiting for PhotoCraft. Enlarge its window to show Roodini."


class Desk:
    """Fake top-level windows: what user32 and dwmapi answer about them."""

    def __init__(self):
        self.windows = {}
        self.enumerations = 0

    def add(self, hwnd, rect, *, pid=101, ex=0, visible=True, owner=0, iconic=False, cloaked=0):
        self.windows[hwnd] = dict(rect=rect, pid=pid, ex=ex, visible=visible, owner=owner, iconic=iconic,
                                  cloaked=cloaked)
        return hwnd

    def EnumWindows(self, visit, data):
        self.enumerations += 1
        for hwnd in list(self.windows):
            if not visit(hwnd, data):
                break
        return True

    def IsWindow(self, hwnd):
        return hwnd in self.windows

    def IsWindowVisible(self, hwnd):
        return self.windows[hwnd]["visible"]

    def GetWindow(self, hwnd, _command):
        return self.windows[hwnd]["owner"]

    def GetWindowLongPtrW(self, hwnd, index):
        assert index == -20  # GWL_EXSTYLE
        return self.windows[hwnd]["ex"] or None  # c_void_p turns 0 into None

    def GetWindowThreadProcessId(self, hwnd, pid):
        if pid is not None:
            pid.value = self.windows[hwnd]["pid"]
        return 5

    def GetWindowRect(self, hwnd, out):
        if hwnd not in self.windows:
            return False
        out.left, out.top, out.right, out.bottom = self.windows[hwnd]["rect"]
        return True

    def IsIconic(self, hwnd):
        return self.windows[hwnd]["iconic"]

    def MonitorFromRect(self, rect, flags):
        assert flags == 0  # MONITOR_DEFAULTTONULL
        left, top, right, bottom = SCREEN
        return 65537 if rect.left < right and rect.right > left and rect.top < bottom and rect.bottom > top else None

    def DwmGetWindowAttribute(self, hwnd, attribute, value, size):
        assert attribute == 14 and size == 4  # DWMWA_CLOAKED, a DWORD
        value.value = self.windows[hwnd]["cloaked"]
        return 0


class FindTests(unittest.TestCase):
    """Tether.find with fake windows: PID 101 is the launched PhotoCraft."""

    def setUp(self):
        self.desk = Desk()
        self.clock = SimpleNamespace(now=100.0)
        self.clock.monotonic = lambda: self.clock.now
        clock = patch.object(tether_module, "time", self.clock)
        clock.start()
        self.addCleanup(clock.stop)
        t = self.t = Tether.__new__(Tether)
        t.available, t.hwnd, t.editor_pid = True, 0, 101
        t.user32 = t.dwmapi = self.desk
        t.kernel32 = Mock()
        t.ctypes = SimpleNamespace(WINFUNCTYPE=lambda *_: lambda fn: fn, byref=lambda obj: obj, sizeof=lambda _: 4)
        t.wintypes = SimpleNamespace(BOOL=bool, HWND=int, LPARAM=int, RECT=SimpleNamespace,
                                     DWORD=lambda value=0: SimpleNamespace(value=value))

    def test_helper_window_alone_is_not_photocraft(self):
        self.desk.add(1, HELPER, ex=HELPER_EX)
        main = self.desk.add(2, MAIN, visible=False)
        self.assertEqual(self.t.find(), 0)
        self.assertIsNone(self.t.rect())
        self.desk.windows[main]["visible"] = True
        self.assertEqual(self.t.find(), main)
        self.assertEqual(self.t.rect(), MAIN)

    def test_running_editor_found_by_name_skips_the_helper_before_asking_its_program(self):
        self.t.editor_pid = None
        self.t._exe_of = Mock(return_value=r"C:\Program Files\PhotoCraft\PhotoCraft.exe")
        self.desk.add(1, HELPER, ex=HELPER_EX)
        main = self.desk.add(2, MAIN)
        self.assertEqual(self.t.find(), main)
        self.t._exe_of.assert_called_once_with(main)

    def test_tool_window_shown_in_the_taskbar_still_counts(self):
        main = self.desk.add(2, MAIN, ex=TOOL | APPWINDOW)
        self.assertEqual(self.t.find(), main)

    def test_empty_cloaked_and_off_screen_windows_do_not_count_but_a_minimized_one_does(self):
        self.desk.add(3, (500, 500, 500, 900))  # no width
        self.desk.add(4, (0, 0, 1900, 1000), cloaked=2)  # on another virtual desktop
        self.desk.add(5, (-20000, -20000, -18000, -18500))  # parked off every screen
        self.assertEqual(self.t.find(), 0)
        main = self.desk.add(6, (-32000, -32000, -31840, -31972), iconic=True)  # minimized at the start
        self.assertEqual(self.t.find(), main)
        self.assertIsNone(self.t.rect())

    def test_a_small_window_gives_way_to_the_main_window_within_a_second(self):
        helper = self.desk.add(1, HELPER)  # a helper without the tool-window style
        self.assertEqual(self.t.find(), helper)
        main = self.desk.add(2, MAIN)
        self.clock.now += RELOOK_S / 2
        self.assertEqual(self.t.find(), helper)
        self.assertEqual(self.desk.enumerations, 1)
        self.clock.now += RELOOK_S / 2
        self.assertEqual(self.t.find(), main)
        self.assertEqual(self.t.rect(), MAIN)
        self.assertEqual(self.desk.enumerations, 2)
        self.clock.now += 10 * RELOOK_S
        self.assertEqual(self.t.find(), main)
        self.assertEqual(self.desk.enumerations, 2)  # a window with room for the controls is kept

    def test_a_small_photocraft_window_stays_until_a_larger_one_appears(self):
        small = self.desk.add(5, (100, 100, 500, 400))  # 400 x 300, below MIN_SIZE
        self.assertEqual(self.t.find(), small)
        self.desk.add(6, (0, 0, 400, 300))  # just as large
        self.desk.add(7, (0, 0, 200, 100))
        for _ in range(3):
            self.clock.now += RELOOK_S
            self.assertEqual(self.t.find(), small)
        self.assertEqual(self.desk.enumerations, 4)
        self.desk.windows[small]["rect"] = (100, 100, 1300, 900)  # the artist enlarged it
        self.clock.now += RELOOK_S
        self.assertEqual(self.t.find(), small)
        self.assertEqual(self.desk.enumerations, 4)

    def test_a_minimized_window_is_kept_without_looking(self):
        main = self.desk.add(2, MAIN)
        self.assertEqual(self.t.find(), main)
        self.desk.windows[main].update(iconic=True, rect=(-32000, -32000, -31840, -31972))
        self.clock.now += 5 * RELOOK_S
        self.assertEqual(self.t.find(), main)
        self.assertIsNone(self.t.rect())
        self.assertEqual(self.desk.enumerations, 1)

    def test_looking_again_stays_with_the_launched_editor(self):
        small = self.desk.add(4, (0, 0, 300, 200))
        self.desk.add(8, (0, 0, 1900, 1000), pid=202)  # another PhotoCraft, larger
        self.assertEqual(self.t.find(), small)
        self.clock.now += RELOOK_S
        self.assertEqual(self.t.find(), small)
        main = self.desk.add(2, MAIN)
        self.clock.now += RELOOK_S
        self.assertEqual(self.t.find(), main)
        self.desk.windows[main]["pid"] = 202  # the handle now belongs to another program
        self.assertEqual(self.t.find(), small)

    def test_looking_again_stays_with_the_photocraft_found_by_name(self):
        # Attached to a PhotoCraft that was already running: no launched PID, so it was found by its program's name.
        self.t.editor_pid = None
        self.t._exe_of = Mock(return_value=r"C:\Program Files\PhotoCraft\PhotoCraft.exe")
        small = self.desk.add(4, (0, 0, 300, 200))
        self.assertEqual(self.t.find(), small)
        self.desk.add(8, (0, 0, 1900, 1000), pid=202)  # a second PhotoCraft, larger
        self.clock.now += RELOOK_S
        self.assertEqual(self.t.find(), small)
        self.assertEqual(self.t._exe_of.call_count, 1)  # looking again asks no program names
        main = self.desk.add(2, MAIN)
        self.clock.now += RELOOK_S
        self.assertEqual(self.t.find(), main)

    def test_nothing_is_looked_for_without_a_tether(self):
        self.desk.add(2, MAIN)
        self.t.available = False
        self.assertEqual(self.t.find(), 0)
        self.assertEqual(self.desk.enumerations, 0)


class JoeyTests(unittest.TestCase):
    """Joey's hint and owner with the Canvas tests' withdrawn windows and a mock tether."""

    def setUp(self):
        self.fixture = canvas.CanvasTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.bar, self.tether = self.fixture.bar, self.fixture.tether

    def tearDown(self):
        del self.bar, self.tether

    def tip(self):
        return ui.tip_of(self.bar.pill_canvas)

    def test_hint_waits_for_the_window_and_asks_to_enlarge_only_a_small_one(self):
        bar = self.bar
        joey = hint("bar.joey", keys=tips.TOGGLE_KEYS)
        self.assertEqual(self.tip(), joey)
        bar.canvas_bars.close()
        self.tether.attach.return_value = False  # PhotoCraft's main window is not on screen yet
        bar._place()
        self.assertTrue(bar.canvas_waiting)
        self.assertEqual(self.tip(), WAITING)
        self.tether.attach.return_value = True
        bar._follow()
        self.assertTrue(bar.tied)
        self.assertFalse(bar.canvas_waiting)
        self.assertEqual(self.tip(), joey)
        self.tether.rect.return_value = (10, 20, 460, 300)
        bar._follow()
        bar.canvas_bars.sync()
        self.assertTrue(bar.canvas_waiting)
        self.assertEqual(self.tip(), SMALL)

    def test_hint_is_unchanged_without_a_tether(self):
        # macOS and Linux: the controls only wait when they do not fit on the screen.
        bar = self.bar
        bar.tether.available, bar.tied, bar.canvas_waiting = False, False, True
        self.assertEqual(self.tip(), SMALL)

    def test_joey_moves_to_the_larger_window_the_tether_finds(self):
        bar = self.bar
        self.assertEqual(bar._pill_owner, 123)
        self.tether.attach.reset_mock()
        bar._follow()
        self.tether.attach.assert_not_called()
        self.tether.hwnd = 456
        self.tether.attach.return_value = False  # tried again on the next tick
        bar._follow()
        self.assertEqual(bar._pill_owner, 123)
        self.tether.attach.return_value = True
        bar._follow()
        self.tether.attach.assert_called_with(bar.pill)
        self.assertEqual(bar._pill_owner, 456)
        calls = self.tether.attach.call_count
        bar._follow()
        self.tether.hwnd = 0  # no PhotoCraft window: nothing to tie Joey to
        bar._follow()
        self.assertEqual(self.tether.attach.call_count, calls)


# real Win32 windows -------------------------------------------------------------------------------------------

PRIVATE_DESKTOP = None


def setUpModule():
    """Move this thread to a desktop of its own, so stand-in windows never reach the screen."""
    global PRIVATE_DESKTOP
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes as w

    user = ctypes.WinDLL("user32", use_last_error=True)
    user.CreateDesktopW.restype = w.HANDLE
    user.CreateDesktopW.argtypes = [w.LPCWSTR, w.LPCWSTR, w.LPVOID, w.DWORD, w.DWORD, w.LPVOID]
    user.SetThreadDesktop.argtypes = [w.HANDLE]
    desktop = user.CreateDesktopW(f"Roodini-tether-{os.getpid()}-{time.time_ns()}", None, None, 0, 0x01FF, None)
    if desktop and user.SetThreadDesktop(desktop):
        PRIVATE_DESKTOP = desktop


class StandIns:
    """PhotoCraft's windows as plain windows of this test process."""

    classes = False

    def __init__(self):
        import ctypes
        from ctypes import wintypes as w

        self.ctypes, self.w = ctypes, w
        u = self.user = ctypes.WinDLL("user32", use_last_error=True)
        u.CreateWindowExW.restype = w.HWND
        u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD] + [ctypes.c_int] * 4 + [
            w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
        u.SetWindowLongPtrW.restype = u.GetWindowLongPtrW.restype = ctypes.c_void_p
        u.SetWindowLongPtrW.argtypes = [w.HWND, ctypes.c_int, ctypes.c_void_p]
        u.GetWindowLongPtrW.argtypes = [w.HWND, ctypes.c_int]
        u.SetWindowPos.argtypes = [w.HWND, w.HWND] + [ctypes.c_int] * 4 + [w.UINT]
        u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
        u.DestroyWindow.argtypes = u.IsWindowVisible.argtypes = [w.HWND]
        u.GetWindow.argtypes = [w.HWND, w.UINT]
        u.GetWindow.restype = w.HWND
        u.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
        u.DefWindowProcW.restype = ctypes.c_ssize_t
        u.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        self.dwm = ctypes.WinDLL("dwmapi")
        self.windows = []
        if not StandIns.classes:
            proc_type = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
            StandIns.proc = proc_type(lambda h, m, a, b: u.DefWindowProcW(h, m, a, b))  # kept alive here

            class Kind(ctypes.Structure):
                _fields_ = [("size", w.UINT), ("style", w.UINT), ("proc", proc_type), ("extra", ctypes.c_int * 2),
                            ("instance", w.HINSTANCE), ("icon", w.HANDLE), ("cursor", w.HANDLE),
                            ("brush", w.HANDLE), ("menu", w.LPCWSTR), ("name", w.LPCWSTR), ("small", w.HANDLE)]

            for name in ("Winit Thread Event Target", "PhotoCraft stand-in"):
                kind = Kind(ctypes.sizeof(Kind), 3, StandIns.proc)
                kind.name = name
                if not u.RegisterClassExW(ctypes.byref(kind)) and ctypes.get_last_error() != 1410:
                    raise ctypes.WinError(ctypes.get_last_error())  # 1410: already registered
            StandIns.classes = True

    def helper(self):
        """Made as winit makes it: a tool window, then WS_VISIBLE | WS_POPUP so it gets WM_PAINT."""
        h = self.user.CreateWindowExW(HELPER_EX, "Winit Thread Event Target", None, 0, 0, 0, 0, 0,
                                      None, None, None, None)
        self.windows.append(h)
        self.user.SetWindowLongPtrW(h, -16, 0x10000000 | 0x80000000)
        self.user.SetWindowPos(h, None, 0, 0, 14, 14, 0x0002 | 0x0004 | 0x0010)  # NOMOVE, NOZORDER, NOACTIVATE
        return h

    def window(self, left, top, width, height, *, shown=True, ex=0):
        h = self.user.CreateWindowExW(ex, "PhotoCraft stand-in", "PhotoCraft", 0x00CF0000, left, top, width, height,
                                      None, None, None, None)
        self.windows.append(h)
        if shown:
            self.show(h)
        return h

    def show(self, h):
        self.user.ShowWindow(h, 4)  # SW_SHOWNOACTIVATE

    def cloak(self, h):
        on = self.w.BOOL(1)
        self.dwm.DwmSetWindowAttribute(self.w.HWND(h), 13, self.ctypes.byref(on), self.ctypes.sizeof(on))
        return h

    def size(self, h):
        rect = self.w.RECT()
        self.user.GetWindowRect(h, self.ctypes.byref(rect))
        return rect.right - rect.left, rect.bottom - rect.top

    def owner(self, toplevel):
        toplevel.update_idletasks()
        return self.user.GetWindowLongPtrW(int(toplevel.wm_frame(), 16), -8) or 0  # GWLP_HWNDPARENT

    def close(self):
        while self.windows:
            self.user.DestroyWindow(self.windows.pop())


@unittest.skipUnless(sys.platform == "win32", "PhotoCraft's windows are tied to on Windows only")
class StandInTests(unittest.TestCase):
    def setUp(self):
        if not PRIVATE_DESKTOP:
            self.skipTest("no desktop of its own for the stand-in windows")
        self.desk = StandIns()
        self.addCleanup(self.desk.close)
        self.t = Tether()
        self.t.editor_pid = os.getpid()  # the stand-ins belong to this test process

    def test_winit_helper_first_and_the_main_window_later(self):
        helper = self.desk.helper()
        # What made Roodini take it: visible, no owner, the largest window at that moment.
        self.assertTrue(self.desk.user.IsWindowVisible(helper))
        self.assertFalse(self.desk.user.GetWindow(helper, 4))
        width, height = self.desk.size(helper)
        self.assertTrue(0 < width < MIN_SIZE[0] and 0 < height < MIN_SIZE[1])
        main = self.desk.window(60, 40, 1600, 950, shown=False)
        self.assertEqual(self.t.find(), 0)
        self.desk.show(main)
        self.assertEqual(self.t.find(), main)
        self.assertEqual(self.t.rect(), MAIN)

    def test_running_editor_main_window_wins_over_hidden_and_tool_windows(self):
        self.desk.helper()
        main = self.desk.window(60, 40, 1600, 950)
        self.desk.window(-20000, -20000, 2400, 1500)  # off every screen
        self.desk.cloak(self.desk.window(0, 0, 1900, 1050))
        self.desk.window(0, 0, 2000, 1200, ex=TOOL)
        self.assertEqual(self.t.find(), main)

    def test_small_window_is_kept_until_a_larger_one_shows(self):
        small = self.desk.window(100, 100, 400, 300)
        self.assertEqual(self.t.find(), small)
        self.t._relook = 0
        self.assertEqual(self.t.find(), small)
        main = self.desk.window(60, 40, 1600, 950)
        self.t._relook = 0
        self.assertEqual(self.t.find(), main)
        self.desk.user.ShowWindow(main, 6)  # SW_MINIMIZE: kept, its rectangle is not asked for
        self.t._relook = 0
        self.assertEqual(self.t.find(), main)
        self.assertIsNone(self.t.rect())


@unittest.skipUnless(sys.platform == "win32", "PhotoCraft's windows are tied to on Windows only")
class StandInBarTests(unittest.TestCase):
    """The real Bar and Tether with stand-in windows: what the artist saw at a first start."""

    def setUp(self):
        if not PRIVATE_DESKTOP:
            self.skipTest("no desktop of its own for the stand-in windows")
        self.desk = StandIns()
        self.addCleanup(self.desk.close)  # cleanups run last first: Tk's windows go before their owners
        self.fixture = canvas.CanvasTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.bar = self.fixture.bar

    def tearDown(self):
        del self.bar

    def start(self):
        bar = self.bar
        bar.canvas_bars.close()
        bar.tether = Tether()
        bar.tether.editor_pid = os.getpid()
        bar._place()
        return bar

    def strip_owners(self, bar):
        return {self.desk.owner(s.window) for s in bar.canvas_bars.strips.values() if s.point is not None}

    def test_first_start_ties_the_controls_to_the_main_window_once_it_shows(self):
        self.desk.helper()
        main = self.desk.window(60, 40, 1600, 950, shown=False)
        bar = self.start()
        self.assertFalse(bar.tied)
        self.assertTrue(bar.canvas_waiting)
        self.assertEqual(ui.tip_of(bar.pill_canvas), WAITING)
        self.desk.show(main)
        bar._follow()
        self.assertTrue(bar.tied)
        self.assertEqual(bar.tether.hwnd, main)
        self.assertFalse(bar.canvas_waiting)
        self.assertEqual(self.desk.owner(bar.pill), main)
        self.assertEqual(self.strip_owners(bar), {main})

    def test_controls_move_from_a_small_window_to_the_main_window(self):
        self.desk.window(200, 200, 300, 200)
        main = self.desk.window(60, 40, 1600, 950, shown=False)
        bar = self.start()
        self.assertTrue(bar.tied)
        self.assertTrue(bar.canvas_waiting)
        self.assertEqual(ui.tip_of(bar.pill_canvas), SMALL)
        self.desk.show(main)
        bar.tether._relook = 0
        bar._follow()
        bar.canvas_bars.sync()
        self.assertEqual(bar.tether.hwnd, main)
        self.assertEqual(self.desk.owner(bar.pill), main)
        self.assertFalse(bar.canvas_waiting)
        self.assertEqual(self.strip_owners(bar), {main})


if __name__ == "__main__":
    unittest.main()
