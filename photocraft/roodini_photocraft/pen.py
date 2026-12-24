# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""A pen on the picture while Pick is on (``hands.Hands``).

Over PhotoCraft's own window Windows tells nobody else of a pen: neither where it is nor that it presses, and the
pointer stays where the mouse left it. So while a pen is used a pane of Roodini's lies over PhotoCraft's canvas, as good
as unseen, and what the pen does on it counts as done on the picture. PhotoCraft has the tool that does nothing then and
misses nothing. The pane is gone at once for the mouse, for a finger, and while a key is held that makes the pen
PhotoCraft's.

``Pen`` holds the rules and asks nobody; ``Pane`` is the window. Windows only, and only on a computer with a pen."""

from __future__ import annotations

import ctypes as c
from ctypes import wintypes as w
from typing import NamedTuple

from .live_rules import SETTLE

SHOWN, SUPPRESSED = 1, 2  # CURSORINFO.flags: a pointer is on the screen; a pen or a finger was used last
GAP = 0.05  # s: a pen near the tablet is heard of all the time, so a longer silence means that it was away
COMES, HIDDEN = 4, 2  # times in a row that Windows hears of something unseen: a pen; so many while it shows no pointer
PAUSE = 2.0  # s after the wheel in which that says nothing: a touchpad sounds the same
AWAY = 1.0  # s without the pen after which the pane is gone, where the screen takes fingers too
COMING = 0.1  # s: while a pen comes over the pane, Windows moves the pointer there once


class Stroke(NamedTuple):
    """What the pane was told of."""

    kind: str  # "move", "press", "release", "leave"; "lost": the press ended without a word; "other": wheel or finger
    at: tuple[int, int] = (0, 0)  # on the screen; of the last two nothing
    side: bool = False  # with the button at the pen's side: the right button


class Pen:
    """Whether a pen is used, and what it does. ``look`` hears every 10 ms what there is to know."""

    used: bool  # the pane lies over the canvas for it, where Pick lets it (Hands.pane)
    at: tuple[int, int] | None  # where it is on the screen, while it is over the pane
    pressed: str  # the button that is down there: "left", "right" or ""
    strayed: float  # when it was last over something of PhotoCraft's own, where nobody can tell what it does

    def __init__(self, known, fingers, now):
        """``known``: this computer has a pen. Pick may have been pressed with it, so the pane waits until the mouse
        shows up. ``fingers``: its screen takes fingers too, and those are PhotoCraft's."""
        self.known, self.fingers = known, fingers
        self.used, self.at, self.pressed, self.strayed = known, None, "", float("-inf")
        self._near = self._last = self._since = now  # when it was heard of; or the mouse; since when it is unseen
        self._over = float("-inf")  # when it was over the pane last, or could not have been yet
        self._heard = 0  # times in a row that it was unseen
        self._sure = False  # what is unseen is a pen and no wheel: it was over the pane, or Windows shows no pointer
        self._ours = False  # it is over a window of Roodini's, where Windows makes a mouse of it
        self._quiet = float("-inf")  # until then what is heard says nothing

    def look(self, now, strokes, *, heard, still, under, shape, laid):
        """[("press" or "release", "left" or "right", where)]. ``heard``: Windows had input that neither its pointer nor
        a key explains; ``still``: the pointer did not move; ``under``: whose window that is over, "pane" for the pane;
        ``shape``: its CURSORINFO.flags; ``laid``: the pane lies there."""
        if shape == SUPPRESSED and not self.fingers:
            self.known = True
        acts = [act for stroke in strokes for act in self._told(stroke, now)]
        if heard or strokes:
            self._near = now
        if strokes or not laid:
            self._over = now
        if not still and (under == "photocraft" or (under == "pane" and now - self._over > COMING)):
            self.used = self._sure = False  # the mouse
        elif self.fingers and now - self._near > AWAY:
            self.used = False
        if not self.used:
            self.at = None
        if strokes or not still:
            self._last, self._heard, self._ours = now, 0, not still and under == "roodini"
        if strokes or not still or not laid:
            self._since = now
        if heard and not strokes:
            if now - self._last > GAP:
                self._since, self._heard, self._ours = now, 0, False
            self._last, self._heard, self._sure = now, self._heard + 1, self._sure or shape != SHOWN
            if not self.used:
                enough = self._heard >= (HIDDEN if self._sure else COMES)
                self.used = self.known and enough and now >= self._quiet
            elif self.at is None and self._sure and not self._ours and now - self._since >= SETTLE:
                self.strayed = now
        return acts

    def _told(self, stroke, now):
        kind, where, side = stroke
        ends = []
        if self.pressed and kind not in ("move", "press"):
            ends, self.pressed = [("release", self.pressed, where if kind == "release" else self.at or where)], ""
        if kind == "other":
            self.used, self.at, self._sure, self._quiet = False, None, False, now + PAUSE
        elif kind == "leave":
            self.at = None
        elif kind != "lost":
            self.used, self.at, self._sure = True, where, True
            if kind == "press" and not self.pressed:
                self.pressed = "right" if side else "left"
                return [("press", self.pressed, where)]
        return ends


# The window -----------------------------------------------------------------------------------------------------------

MESSAGES = {0x0245: "move", 0x0249: "move", 0x0246: "press", 0x0247: "release", 0x024A: "leave", 0x024C: "lost"}
WHEELS = (0x020A, 0x020E)
ACTIVATE, NO_ACTIVATE = (0x0021, 0x024B), 3  # WM_MOUSEACTIVATE and WM_POINTERACTIVATE, and the same answer to both
SIDE, PRIMARY, FINGER = 0x20, 0x2000, 2  # flags of a pointer's message; PT_TOUCH
UNSEEN = 3  # of 255: how strongly it is drawn; with 0 Windows would let every press through
# WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE; WS_POPUP
STYLE, POPUP = 0x80000 | 0x80 | 0x08000000, 0x80000000
PLACE, RESTACK = 0x0004 | 0x0010 | 0x0200, 0x0001 | 0x0002 | 0x0010 | 0x0200  # for SetWindowPos; never activated


class _Class(c.Structure):
    _fields_ = [("style", w.UINT), ("proc", c.c_void_p), ("extra", c.c_int * 2), ("instance", w.HINSTANCE),
                ("icon", w.HANDLE), ("cursor", w.HANDLE), ("brush", w.HANDLE), ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]


class Pane:
    """A window of its own, without Tk: Tk hears of a pen only what Windows makes of it for the mouse, later and not
    where it was pressed. It belongs to the thread that made it, and to no other window: a window of PhotoCraft's as its
    owner would tie PhotoCraft's input to this thread. That thread keeps it right above the light instead."""

    def __init__(self):
        u = self.user = c.WinDLL("user32")
        self.gdi = c.WinDLL("gdi32")
        self._strokes, self._where, self.shown = [], None, False
        u.DefWindowProcW.argtypes, u.DefWindowProcW.restype = [w.HWND, w.UINT, w.WPARAM, w.LPARAM], c.c_ssize_t
        u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *[c.c_int] * 4, w.HWND, w.HANDLE,
                                      w.HINSTANCE, c.c_void_p]
        u.CreateWindowExW.restype = u.GetWindow.restype = w.HWND
        u.GetWindow.argtypes = [w.HWND, w.UINT]
        u.SetWindowPos.argtypes = [w.HWND, w.HWND, *[c.c_int] * 4, w.UINT]
        u.ShowWindow.argtypes = [w.HWND, c.c_int]
        u.SetWindowRgn.argtypes = [w.HWND, w.HANDLE, w.BOOL]
        u.SetLayeredWindowAttributes.argtypes = [w.HWND, w.DWORD, c.c_ubyte, w.DWORD]
        u.LoadCursorW.argtypes, u.LoadCursorW.restype = [w.HINSTANCE, c.c_void_p], w.HANDLE
        u.PeekMessageW.argtypes = [c.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT]
        u.DestroyWindow.argtypes = [w.HWND]
        self.gdi.CreateRectRgn.restype = w.HANDLE
        self.gdi.CombineRgn.argtypes, self.gdi.DeleteObject.argtypes = [w.HANDLE] * 3 + [c.c_int], [w.HANDLE]
        proc = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
        self._proc = proc(self._message)  # Windows calls it as long as the window lives
        self._name = f"RoodiniPen{id(self)}"
        kind = _Class(proc=c.cast(self._proc, c.c_void_p), name=self._name, cursor=u.LoadCursorW(None, 32512))
        if not u.RegisterClassW(c.byref(kind)):
            raise OSError("Windows refused the class of the pen's window")
        self.window = u.CreateWindowExW(STYLE, self._name, "Roodini · Pen", POPUP, 0, 0, 1, 1, None, None, None, None)
        if not self.window:
            raise OSError("Windows refused the pen's window")
        u.SetLayeredWindowAttributes(self.window, 0, UNSEEN, 2)

    def _message(self, window, message, wide, long):
        kind = MESSAGES.get(message)
        if kind is not None:
            flags, sort = wide >> 16, w.DWORD()
            if flags & PRIMARY:
                at = c.c_short(long & 0xFFFF).value, c.c_short(long >> 16 & 0xFFFF).value
                if (kind not in ("leave", "lost") and self.user.GetPointerType(wide & 0xFFFF, c.byref(sort))
                        and sort.value == FINGER):
                    kind = "other"
                self._strokes.append(Stroke(kind, at, bool(flags & SIDE)))
            return 0  # so Windows does not make a mouse of it
        if message in WHEELS:
            self._strokes.append(Stroke("other"))
            return 0
        if message in ACTIVATE:
            return NO_ACTIVATE
        return self.user.DefWindowProcW(window, message, wide, long)

    def lay(self, box, holes, below):
        """Show it over ``box`` of the screen, but not over ``holes``, right above the window ``below``."""
        if (box, holes) != self._where:
            self._where = box, holes
            left, top, right, bottom = box
            self.user.SetWindowPos(self.window, None, left, top, right - left, bottom - top, PLACE)
            area = self.gdi.CreateRectRgn(0, 0, right - left, bottom - top)
            for hole in holes:
                cut = self.gdi.CreateRectRgn(hole[0] - left, hole[1] - top, hole[2] - left, hole[3] - top)
                self.gdi.CombineRgn(area, area, cut, 4)
                self.gdi.DeleteObject(cut)
            self.user.SetWindowRgn(self.window, area, False)  # the area is the window's now
        if not self.shown:
            self.shown = True
            for _ in range(2):  # Windows can ignore the first time in a process
                self.user.ShowWindow(self.window, 8)  # SW_SHOWNA
        above = self.user.GetWindow(below, 3)  # GW_HWNDPREV
        if above != self.window:
            self.user.SetWindowPos(self.window, above, 0, 0, 0, 0, RESTACK)

    def hide(self):
        if self.shown:
            self.shown = False
            self.user.ShowWindow(self.window, 0)

    def strokes(self):
        """What it was told of since the last question. The window hears nothing between two of them."""
        message = w.MSG()
        while self.user.PeekMessageW(c.byref(message), None, 0, 0, 1):
            self.user.TranslateMessage(c.byref(message))
            self.user.DispatchMessageW(c.byref(message))
        found, self._strokes = self._strokes, []
        return found

    def close(self):
        self.user.DestroyWindow(self.window)
        self.user.UnregisterClassW(self._name, None)
