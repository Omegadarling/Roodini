# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Tie Roodini's windows to PhotoCraft's main window (Windows).

Windows has "owned" windows for exactly this: a window owned by PhotoCraft's stays above
PhotoCraft (and only above it), hides when PhotoCraft is minimized and comes back with
it. ``Tether`` finds PhotoCraft's main window, attaches Canvas controls and Joey,
and reports PhotoCraft's rectangle so they follow it when it moves.

Elsewhere (Wayland does not tell other programs where a window is) ``Tether`` finds
nothing and the bar stays a floating window.
"""

from __future__ import annotations

import sys
import time

from . import hands

GWLP_HWNDPARENT = -8
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = 0x80, 0x40000
WS_EX_TRANSPARENT, WS_EX_NOACTIVATE = 0x20, 0x08000000
GW_HWNDPREV = 3  # the window directly above another
# SetWindowPos moves a window in the stack and changes nothing else: no size, no place, no activation, not its owner.
RESTACK = 0x0001 | 0x0002 | 0x0010 | 0x0200
DWMWA_CLOAKED = 14
MIN_SIZE = 420, 320  # the smallest PhotoCraft window that holds the controls (canvas_bar.Workspace._layout)
RELOOK_S = 1.0  # while the window found is below MIN_SIZE, look for a larger one this often
TK_WINDOW = "TkTopLevel"  # the window class of every bar, card and dialog Tk draws itself
IN_MENU = 0x04 | 0x08 | 0x10  # GUI_INMENUMODE, GUI_SYSTEMMENUMODE, GUI_POPUPMENUMODE
SMTO_ABORTIFHUNG = 0x02
ANSWER_MS, ASK_AGAIN_S = 50, 1.0  # how long PhotoCraft's window has for an answer, and the pause after none (give_back)


class Tether:
    # Only the launcher knows the editor PID. Attach-only sessions discover it by name.
    editor_pid: int | None = None
    shortcut = None
    _ui_thread = None
    dwmapi = None  # None: nothing counts as cloaked
    _relook = 0.0
    _ask_again = 0.0  # not before then is PhotoCraft's window asked for an answer again (give_back)

    def __init__(self) -> None:
        self.hwnd = 0
        self.available = sys.platform == "win32"
        if self.available:
            import ctypes
            from ctypes import wintypes

            self.ctypes, self.wintypes = ctypes, wintypes
            self.user32 = ctypes.windll.user32
            self.kernel32 = ctypes.windll.kernel32
            self.user32.GetForegroundWindow.restype = wintypes.HWND
            self.user32.SetWindowLongPtrW.restype = ctypes.c_void_p
            self.user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
            self.user32.GetWindowLongPtrW.restype = ctypes.c_void_p
            self.user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
            self.user32.MonitorFromRect.restype = wintypes.HANDLE  # as in canvas_bar.work_area
            self.user32.GetWindow.restype = wintypes.HWND
            try:
                self.dwmapi = ctypes.windll.dwmapi
            except OSError:
                pass  # no desktop compositor

    def start_shortcut(self):
        if self.available and self.shortcut is None:
            from .win_shortcut import WinToggle

            self._ui_thread = self.kernel32.GetCurrentThreadId()
            try:
                shortcut = WinToggle(self)
                shortcut.worker.start()
                self.shortcut = shortcut
            except (AttributeError, OSError, RuntimeError):
                pass  # Keep the left-Alt polling fallback on older systems.

    def close_shortcut(self):
        if self.shortcut is not None:
            self.shortcut.close()
            self.shortcut = None

    def focused_thread(self):
        """The foreground editor or companion thread, or zero outside this workspace."""
        user = self.user32
        front = user.GetForegroundWindow()
        hwnd = self.wintypes.HWND
        if not front or (self.hwnd and user.IsIconic(hwnd(self.hwnd))):
            return 0
        thread = user.GetWindowThreadProcessId(hwnd(front), None)
        if front == self.hwnd and self._matches_pid(front):
            return thread
        return thread if thread == (self._ui_thread or self.kernel32.GetCurrentThreadId()) else 0

    def blocked_modifiers(self):
        return any(self.user32.GetAsyncKeyState(k) & 0x8000 for k in (0xA5, 0x10, 0x5B, 0x5C, 0x01))

    def toggle_pressed(self) -> bool:
        if not self.available:
            return False
        if self.shortcut is not None and self.shortcut.worker.is_alive():
            return self.shortcut.poll()
        return self.sample_toggle()

    def sample_toggle(self) -> bool:
        return self._sample("_o_down", 0x4F)

    def sample_tools(self) -> bool:
        """The same for Ctrl+Alt+K (canvas_keys)."""
        return self._sample("_k_down", 0x4B)

    def _sample(self, held, code) -> bool:
        """Whether Ctrl, the left Alt and the key ``code`` were pressed just now. ``held``: what remembers that it is down."""
        user = self.user32
        if not self.focused_thread():
            # On refocus wait for a release before accepting a held shortcut.
            setattr(self, held, True)
            return False

        def down(key):
            return bool(user.GetAsyncKeyState(key) & 0x8000)

        before, now = getattr(self, held, False), down(code)
        setattr(self, held, now)
        # Left Alt only. Right Alt can be AltGr, which also sets Control on Windows.
        return now and not before and down(0x11) and down(0xA4) and not self.blocked_modifiers()

    # finding PhotoCraft -------------------------------------------------------------

    def _pid_of(self, hwnd: int) -> int:
        pid = self.wintypes.DWORD()
        self.user32.GetWindowThreadProcessId(self.wintypes.HWND(hwnd), self.ctypes.byref(pid))
        return pid.value

    def _matches_pid(self, hwnd: int) -> bool:
        # Windows can reuse a cached HWND after its owner exits.
        return self.editor_pid is None or self._pid_of(hwnd) == self.editor_pid

    def _exe_of(self, hwnd: int) -> str:
        handle = self.kernel32.OpenProcess(0x1000, False, self._pid_of(hwnd))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ""
        try:
            buf = self.ctypes.create_unicode_buffer(1024)
            size = self.wintypes.DWORD(1024)
            if self.kernel32.QueryFullProcessImageNameW(handle, 0, buf, self.ctypes.byref(size)):
                return buf.value
            return ""
        finally:
            self.kernel32.CloseHandle(handle)

    def _window_rect(self, hwnd: int):
        rect = self.wintypes.RECT()
        return rect if self.user32.GetWindowRect(hwnd, self.ctypes.byref(rect)) else None

    def _tool_window(self, hwnd: int) -> bool:
        # Tool windows stay out of the taskbar. winit's helper is one, PhotoCraft's main window is not.
        style = self.user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) or 0
        return bool(style & WS_EX_TOOLWINDOW) and not style & WS_EX_APPWINDOW

    def _cloaked(self, hwnd: int) -> bool:
        # Windows does not draw a cloaked window: it is on another virtual desktop, or not ready yet.
        if self.dwmapi is None:
            return False
        value = self.wintypes.DWORD()
        failed = self.dwmapi.DwmGetWindowAttribute(
            self.wintypes.HWND(hwnd), DWMWA_CLOAKED, self.ctypes.byref(value), self.ctypes.sizeof(value))
        return not failed and bool(value.value)

    def _on_screen(self, hwnd: int, rect) -> bool:
        """Not empty, not cloaked and on a monitor. Windows moves minimized windows off the screens."""
        if rect.right <= rect.left or rect.bottom <= rect.top or self._cloaked(hwnd):
            return False
        # MONITOR_DEFAULTTONULL: no monitor for a window off every screen
        return bool(self.user32.IsIconic(hwnd) or self.user32.MonitorFromRect(self.ctypes.byref(rect), 0))

    def _roomy(self, hwnd: int) -> bool:
        """Big enough for the controls. A minimized window counts, as its size then says nothing."""
        if self.user32.IsIconic(hwnd):
            return True
        rect = self._window_rect(hwnd)
        if rect is None:
            return False
        return rect.right - rect.left >= MIN_SIZE[0] and rect.bottom - rect.top >= MIN_SIZE[1]

    def find(self) -> int:
        """PhotoCraft's main window: its largest visible top-level window without an owner.

        Tool windows do not count, nor do empty, cloaked or off-screen ones. PhotoCraft's window library keeps
        a 14 x 14 tool window that Windows reports as visible, and at a first start it can come before the main
        window. A remembered window too small for the controls gives way to a larger one of the same PhotoCraft,
        looked for about once a second; a minimized one stays."""
        if not self.available:
            return 0
        now, kept = time.monotonic(), 0
        if self.hwnd and self.user32.IsWindow(self.hwnd) and self._matches_pid(self.hwnd):
            if now < self._relook or self._roomy(self.hwnd):
                return self.hwnd
            kept = self.hwnd
        self._relook = now + RELOOK_S
        # Looking again stays with the PhotoCraft already found, also one found by its program's name.
        pid = self._pid_of(kept) if kept and self.editor_pid is None else self.editor_pid
        found: list[tuple[int, bool, int]] = []
        proto = self.ctypes.WINFUNCTYPE(self.wintypes.BOOL, self.wintypes.HWND, self.wintypes.LPARAM)

        def visit(hwnd, _lparam):
            if not self.user32.IsWindowVisible(hwnd) or self.user32.GetWindow(hwnd, 4):  # GW_OWNER
                return True
            if self._tool_window(hwnd):
                return True
            if pid is not None:
                if self._pid_of(hwnd) != pid:
                    return True
            elif not self._exe_of(hwnd).lower().endswith("photocraft.exe"):
                return True
            rect = self._window_rect(hwnd)
            if rect is not None and self._on_screen(hwnd, rect):
                found.append(((rect.right - rect.left) * (rect.bottom - rect.top), hwnd == kept, hwnd))
            return True

        self.user32.EnumWindows(proto(visit), 0)
        rect = self._window_rect(kept) if kept else None
        if rect is not None:  # only a larger window replaces the remembered one
            found.append((max(0, rect.right - rect.left) * max(0, rect.bottom - rect.top), True, kept))
        self.hwnd = max(found)[2] if found else 0
        return self.hwnd

    # tying windows to it ----------------------------------------------------------

    def attach(self, toplevel) -> bool:
        """Make a Tk toplevel owned by PhotoCraft's window. False when there is none."""
        owner = self.find()
        if not owner:
            return False
        toplevel.update_idletasks()
        try:
            frame = int(toplevel.wm_frame(), 16)
        except (ValueError, TypeError):
            return False
        self.user32.SetWindowLongPtrW(frame, GWLP_HWNDPARENT, owner)
        return True

    def rect(self) -> tuple[int, int, int, int] | None:
        """PhotoCraft's window (left, top, right, bottom) in screen pixels; None when it is
        minimized or gone."""
        hwnd = self.find()
        if not hwnd or self.user32.IsIconic(hwnd):
            return None
        rect = self.wintypes.RECT()
        if not self.user32.GetWindowRect(hwnd, self.ctypes.byref(rect)):
            return None
        return rect.left, rect.top, rect.right, rect.bottom

    def client_rect(self) -> tuple[int, int, int, int] | None:
        """PhotoCraft's client area (left, top, right, bottom) in screen pixels: its window without the frame and
        title bar, the part ui.inspect's window points describe (canvas_pick). None when minimized or gone."""
        if not self.available:
            return None
        hwnd = self.find()
        if not hwnd or self.user32.IsIconic(hwnd):
            return None
        rect, origin = self.wintypes.RECT(), self.wintypes.POINT(0, 0)
        if not self.user32.GetClientRect(hwnd, self.ctypes.byref(rect)):
            return None
        if not self.user32.ClientToScreen(hwnd, self.ctypes.byref(origin)):
            return None
        if rect.right <= rect.left or rect.bottom <= rect.top:
            return None
        return origin.x, origin.y, origin.x + rect.right - rect.left, origin.y + rect.bottom - rect.top

    # for the new Select ------------------------------------------------------------
    # The names its parts share. Safe everywhere; at work on Windows alone.

    @staticmethod
    def frame_of(window) -> int:
        """The window Windows knows a Tk toplevel by, 0 when there is none yet. Tk makes a new one now and then."""
        try:
            return int(window.wm_frame(), 16)
        except (ValueError, TypeError):
            return 0

    def click_through(self, window) -> None:
        """Let every click through this Tk toplevel, and never activate it. Again whenever Tk rebuilt the window. Works
        for a layered window: one with a transparent colour or an alpha."""
        frame = self.frame_of(window) if self.available else 0
        if not frame:
            return
        style = self.user32.GetWindowLongPtrW(frame, GWL_EXSTYLE) or 0
        wanted = style | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE
        if style != wanted:
            self.user32.SetWindowLongPtrW(frame, GWL_EXSTYLE, wanted)

    def put_under(self, *windows) -> None:
        """Put these Tk toplevels directly above PhotoCraft's main window, below everything else that lies over it: the
        first one lowest. One that lies right already is not touched."""
        below = self.hwnd if self.available else 0
        for window in windows if below else ():
            frame = self.frame_of(window)
            if not frame:
                continue
            above = self.user32.GetWindow(self.wintypes.HWND(below), GW_HWNDPREV)
            if above != frame:
                # Right under the window that is there now; 0 (HWND_TOP) where nothing lies above ``below``.
                self.user32.SetWindowPos(self.wintypes.HWND(frame), self.wintypes.HWND(above or 0), 0, 0, 0, 0, RESTACK)
            below = frame

    def down(self, *keys) -> bool:
        """Whether one of these keys or mouse buttons (virtual-key codes) is down now."""
        return self.available and any(hands.ask(self.user32, key) & 0x8000 for key in keys)

    def front(self) -> str:
        """Whose window is in front, and so has the keyboard: "photocraft" (any window of its process), "roodini" (one
        of the bars, cards or Joey), "menu" while one of Roodini's menus is open, "dialog" for a message box or a file
        dialog of Roodini's, or "" for every other program."""
        if not self.available:
            return ""
        user, c, wt = self.user32, self.ctypes, self.wintypes
        front = user.GetForegroundWindow()
        if not front:
            return ""
        pid = wt.DWORD()
        thread = user.GetWindowThreadProcessId(wt.HWND(front), c.byref(pid))
        if self.hwnd and pid.value == self._pid_of(self.hwnd):
            return "photocraft"
        if thread != (self._ui_thread or self.kernel32.GetCurrentThreadId()):
            return ""
        # A GUITHREADINFO as plain numbers: its size, its flags, then six windows and a rectangle.
        info = (wt.DWORD * (6 + 6 * c.sizeof(wt.HWND) // 4))()
        info[0] = c.sizeof(info)
        if user.GetGUIThreadInfo(thread, c.byref(info)) and info[1] & IN_MENU:
            return "menu"
        name = c.create_unicode_buffer(64)
        user.GetClassNameW(wt.HWND(front), name, len(name))
        return "roodini" if name.value == TK_WINDOW else "dialog"

    def give_back(self) -> bool:
        """Bring PhotoCraft's window to the front, so it has the keyboard again. Whether it did. Windows allows it while
        Roodini itself is in front (``front``); the bars stay above PhotoCraft, which owns their windows.

        Not while PhotoCraft is at work and takes no messages: Windows waits for it, and Roodini would stand still
        until then (tried: two seconds for two). The next look asks again."""
        hwnd = self.find() if self.available else 0
        wt, now = self.wintypes if hwnd else None, time.monotonic()
        if not hwnd or now < self._ask_again or self.user32.IsIconic(wt.HWND(hwnd)):
            return False
        if not self.user32.SendMessageTimeoutW(wt.HWND(hwnd), 0, wt.WPARAM(0), wt.LPARAM(0), SMTO_ABORTIFHUNG,
                                               ANSWER_MS, None):  # WM_NULL
            self._ask_again = now + ASK_AGAIN_S
            return False
        return bool(self.user32.SetForegroundWindow(wt.HWND(hwnd)))

    def replay(self, code, *, shift=False) -> None:
        """Press Ctrl and the key ``code`` (Shift as well) for the window in front, as the artist has just done on
        Roodini's: PhotoCraft, after ``give_back``. What is still held down stays down."""
        press, up = self.user32.keybd_event, 0x0002  # KEYEVENTF_KEYUP
        missing = [key for key, wanted in ((0x11, True), (0x10, shift)) if wanted and not self.down(key)]
        if self.down(code):
            press(code, 0, up, 0)  # else it would arrive as a repetition of itself, which counts for nothing
        for key in missing:
            press(key, 0, 0, 0)
        press(code, 0, 0, 0)
        press(code, 0, up, 0)
        for key in reversed(missing):
            press(key, 0, up, 0)

    def _keys(self):
        """The worker that borrows keys (win_shortcut.WinToggle), None where there is none: not on Windows, or it could
        not start."""
        keys = self.shortcut
        return keys if keys is not None and keys.worker.is_alive() else None

    def hand(self):
        """Where the last press of a mouse button went (win_shortcut.Hand), None where nobody looks."""
        keys = self._keys()
        return keys.hand if keys is not None else None

    def want(self, name, on) -> bool:
        """Take a key for Roodini, one of win_shortcut.KEYS such as "help" (F1) or "escape", or give it back once it is
        up. Whether it is Roodini's: from the next moment on, and only while PhotoCraft or Roodini is in front."""
        keys = self._keys()
        if keys is not None:
            keys.want(name, bool(on))
        return bool(on) and self.has(name)

    def has(self, name) -> bool:
        """Whether the key ``name`` can be had: False once Windows refused it, and as long as it does."""
        keys = self._keys()
        return keys is not None and name not in keys.refused

    def pressed(self, name) -> bool:
        """Whether the key ``name`` was pressed since the last question."""
        keys = self._keys()
        return keys is not None and keys.pressed(name)
