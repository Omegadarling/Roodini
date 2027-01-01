# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What the artist's hands do while Pick is on: the pointer, the mouse buttons and the keys, watched and never taken.

A thread asks Windows every 10 ms which buttons and keys are down and where the pointer is. Nothing is hooked and
nothing is kept from PhotoCraft: it gets every press itself, and ``live_rules`` tells afterwards which one was meant as
a pick. Only a pen needs a window to press on (``pen``). Windows only, and only while Pick is on."""

from __future__ import annotations

import ctypes as c
import sys
import threading
import time
import weakref
from collections import deque
from ctypes import wintypes as w

from .live_rules import Act, place
from .pen import Pane, Pen

PERIOD = 0.01  # s between two questions
GLANCE = 0.002  # s between two glances at the mouse's buttons meanwhile: a tap on a touchpad is as short as 2 ms
SHAKE = 3  # screen pixels: a hand that rests, above all one with a pen, is never quite still
BUTTONS = {"left": 0x01, "right": 0x02, "middle": 0x04}
KEYS = {**{chr(code): code for code in range(ord("A"), ord("Z") + 1)}, "space": 0x20, "ctrl": 0x11, "enter": 0x0D,
        "esc": 0x1B}
SHIFT, ALT, LEFT_ALT = 0x10, 0x12, 0xA4  # the right one can be AltGr, which writes
OTHERS = frozenset(range(0x08, 0xFF)) - {ALT, LEFT_ALT, 0xA5, *KEYS.values()}  # every other key there is
HELD = ("space", "ctrl")  # with one of them down, a press on the picture is PhotoCraft's
SM_SWAPBUTTON, SM_DIGITIZER, GA_ROOT = 23, 94, 2
FINGERS, PENS = 0x1 | 0x2, 0x4 | 0x8  # of SM_DIGITIZER: built into the screen, or on a tablet


class Placed(Act):
    """An ``Act`` that also knows where on the screen the pointer was."""

    point: tuple[int, int] = (0, 0)


class _CursorInfo(c.Structure):
    _fields_ = [("size", w.DWORD), ("flags", w.DWORD), ("cursor", w.HANDLE), ("point", w.POINT)]


class _LastInput(c.Structure):
    _fields_ = [("size", w.UINT), ("tick", w.DWORD)]


_ASKING = weakref.WeakSet()  # every _Windows there is
_TELLING = threading.RLock()


def ask(user, code):
    """GetAsyncKeyState. That a key or button was pressed since the last question Windows tells only once, whoever asks first,
    and several ask here: Pick, the keys, the menus. So everybody hears of it (``_Windows.tapped``)."""
    with _TELLING:
        answer = user.GetAsyncKeyState(code)
        if answer & 1:
            for one in _ASKING:
                one.tapped.add(code)
        return answer


class _Windows:
    """What is asked of Windows, all of it only read. Functions of its own, so nobody else's settings change."""

    away = False  # Windows shows another screen than the one with the programs

    def __init__(self, tether):
        self.tether = tether
        u = self.user = c.WinDLL("user32")
        u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = [w.POINT], w.HWND
        u.GetAncestor.argtypes, u.GetAncestor.restype = [w.HWND, w.UINT], w.HWND
        u.GetForegroundWindow.restype = w.HWND
        u.GetWindowThreadProcessId.argtypes = [w.HWND, c.POINTER(w.DWORD)]
        u.GetAsyncKeyState.argtypes, u.GetAsyncKeyState.restype = [c.c_int], c.c_short
        u.GetClientRect.argtypes = [w.HWND, c.POINTER(w.RECT)]
        u.ClientToScreen.argtypes = [w.HWND, c.POINTER(w.POINT)]
        self.timer = c.WinDLL("winmm")
        self.cursor, self.last = _CursorInfo(), _LastInput()
        self.own = c.WinDLL("kernel32").GetCurrentProcessId()
        self.tapped = set()  # what was pressed since the last question about it
        with _TELLING:
            _ASKING.add(self)
        self.pane = None  # pen.Pane, made when a pen is used for the first time; False where Windows refused it

    def begin(self):
        self.timer.timeBeginPeriod(1)  # else Windows wakes a thread every 16 ms at best

    def end(self):
        self.timer.timeEndPeriod(1)
        if self.pane:
            self.pane.close()

    def _process(self, window):
        pid = w.DWORD()
        self.user.GetWindowThreadProcessId(window, c.byref(pid))
        return pid.value

    def wait(self, seconds):
        """Until the next question. What was down for a moment only is seen here: Windows keeps a note of it, but any
        other program can take that away."""
        over = time.perf_counter() + seconds
        while time.perf_counter() < over:
            time.sleep(GLANCE)
            self.tapped.update([code for code in BUTTONS.values() if ask(self.user, code) & 0x8001])

    def state(self, code):
        """(down now, pressed since the last question) of a key or mouse button."""
        with _TELLING:  # else somebody else's answer could come in between, and count as one more press
            answer, tapped = ask(self.user, code), code in self.tapped
            self.tapped.discard(code)
        return bool(answer & 0x8000), tapped

    def others(self):
        """Whether one of OTHERS is down or was pressed since the last question."""
        return any([self.user.GetAsyncKeyState(code) & 0x8001 for code in OTHERS])  # each is asked: it tells only once

    def swapped(self):
        """Whether the artist's main button is the right one."""
        return bool(self.user.GetSystemMetrics(SM_SWAPBUTTON))

    def pointer(self):
        """(x, y, CURSORINFO.flags: whether Windows shows a pointer; pen.SHOWN)."""
        self.cursor.size = c.sizeof(self.cursor)  # each time: Windows clears it, and then refuses the next question
        there = bool(self.user.GetCursorInfo(c.byref(self.cursor)))
        if there and self.away:
            self._forget()
        self.away = not there
        return self.cursor.point.x, self.cursor.point.y, self.cursor.flags

    def _forget(self):
        """Another screen of Windows' was shown, such as its question whether a program may change this computer, or the one where
        somebody signs in. What was pressed there was no press here, and Windows would tell of it now: it counted as a click beside
        the picture, and Pick rested as if a menu were open."""
        for code in range(1, 0xFF):
            self.user.GetAsyncKeyState(code)
        with _TELLING:
            self.tapped.clear()

    def pens(self):
        """(this computer has a pen, its screen takes fingers)."""
        found = self.user.GetSystemMetrics(SM_DIGITIZER)
        return bool(found & PENS), bool(found & FINGERS)

    def lay(self, where):
        """Lay the pane for the pen there (Hands.pane), or take it away (None). Whether it lies there."""
        if where is None:
            if self.pane:
                self.pane.hide()
            return False
        if self.pane is None:
            try:
                self.pane = Pane()
            except OSError:
                self.pane = False  # the mouse goes on without it
        if self.pane:
            self.pane.lay(*where)
        return bool(self.pane)

    def strokes(self):
        """What a pen did on that pane since the last question."""
        return self.pane.strokes() if self.pane else []

    def under(self, x, y):
        """Whose window a press here goes to: "photocraft" (its main one), "roodini", "pane" (for the pen) or ""."""
        window = self.user.WindowFromPoint(w.POINT(x, y))
        window = window and (self.user.GetAncestor(window, GA_ROOT) or window)
        if not window:
            return ""
        if window == self.tether.hwnd:
            return "photocraft"
        if self.pane and window == self.pane.window:
            return "pane"
        return "roodini" if self._process(window) == self.own else ""

    def front(self):
        """Whether PhotoCraft has the keyboard: its main window, or another of its own."""
        window, main = self.user.GetForegroundWindow(), self.tether.hwnd
        return bool(window and main) and (window == main or self._process(window) == self._process(main))

    def main(self):
        """The same for its main window alone: not one of Windows' in which it asks for the name of a file."""
        return bool(self.tether.hwnd) and self.user.GetForegroundWindow() == self.tether.hwnd

    def last_input(self):
        """When Windows last heard of any input: a number that changes with each."""
        self.last.size = c.sizeof(self.last)
        self.user.GetLastInputInfo(c.byref(self.last))
        return self.last.tick

    def in_points(self, x, y, view):
        """A point of the screen in PhotoCraft's window points (canvas_pick.to_picture has the same sum), or None."""
        area, corner = w.RECT(), w.POINT(0, 0)
        main = self.tether.hwnd
        if not (self.user.GetClientRect(main, c.byref(area)) and self.user.ClientToScreen(main, c.byref(corner))):
            return None
        width, height = area.right - area.left, area.bottom - area.top
        if width <= 0 or height <= 0:
            return None
        return (x - corner.x) / width * view["window"][0], (y - corner.y) / height * view["window"][1]


class Hands:
    """``start`` it when Pick goes on and ``stop`` it when Pick goes off. Everything else is what it saw last; an error
    in its thread is raised by the next ``take``."""

    point: tuple[int, int]  # the pointer on the screen
    over: bool  # it is over PhotoCraft's main window
    ours: bool  # it is over one of Roodini's own windows
    front: bool  # PhotoCraft has the keyboard
    shift: bool  # down now, whoever has the keyboard
    alt: bool
    moved: float  # time.monotonic() when the pointer last moved
    turned: float  # when Windows last heard of something else: the wheel, a touchpad, a key that is not watched
    pen: bool  # a pen is used (pen.Pen); while it is over the picture ``point`` is where that is
    strayed: float  # when the pen was last over something of PhotoCraft's own, where nobody can tell what it does
    pane: tuple | None  # set from outside: where the pane for the pen may lie now, as pen.Pane.lay takes it
    heard = None  # called on the watching thread with every act and every turn of the wheel: a look is wanted

    def __init__(self, windows=_Windows):
        self._windows, self._thread, self._stop = windows, None, threading.Event()
        self._reset()

    def _reset(self):
        self.point, self.over, self.ours, self.front = (0, 0), False, False, False
        self.shift = self.alt = self.pen = False
        self.moved = self.turned = self.strayed = float("-inf")
        self.pane, self._pen, self._laid = None, None, False
        self._mouse = self._still = (0, 0)  # where Windows has its pointer; where the artist's rests, or passed last
        # What was told as down; what was down before Pick or for another window, and is told of no more than its end.
        self._down, self._stale = set(), None
        self._acts, self._told, self._error = deque(), 0, None
        self._tick, self._mods = None, (False, False)
        self._alt, self._alone = False, False  # the left Alt is down; and nothing else was pressed with it

    def start(self, tether, view) -> None:
        """Watch, until ``stop``. ``view()`` gives the newest view of the picture, for live_rules.place."""
        if self._thread is not None or (sys.platform != "win32" and self._windows is _Windows):
            return
        self._reset()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(self._windows(tether), view, self._stop), daemon=True,
                                        name="Roodini hands")
        self._thread.start()

    def stop(self) -> None:
        """Watch no longer. Again is harmless."""
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.join(1.0)  # a few milliseconds, so that nothing of this time turns up in the next one

    def take(self) -> list[Act]:
        """What was done since the last question, in order."""
        if self._error is not None:
            error, self._error = self._error, None
            raise error
        found = []
        while self._acts:
            found.append(self._acts.popleft())
        return found

    def _run(self, windows, view, stop):
        windows.begin()
        try:
            while not stop.is_set():
                self._look(windows, view, time.monotonic())
                windows.wait(PERIOD)
        except Exception as error:  # noqa: BLE001 - Pick is switched off with it (``take``)
            self._error = error
        finally:
            windows.end()

    def _look(self, windows, view, now):
        """One question to Windows, and what changed since the one before."""
        tick, (x, y, shape) = windows.last_input(), windows.pointer()
        codes = dict(BUTTONS, left=BUTTONS["right"], right=BUTTONS["left"]) if windows.swapped() else BUTTONS
        buttons = {name: windows.state(code) for name, code in codes.items()}
        keys = {name: windows.state(code) for name, code in KEYS.items()}
        mods = self.shift, self.alt = windows.state(SHIFT)[0], windows.state(ALT)[0]
        under, self.front = windows.under(x, y), windows.front()
        first, before = self._stale is None, self._told
        still, self._mouse = first or (x, y) == self._mouse, (x, y)
        if first:  # these answers tell of presses from before
            self._stale = {name for name, (down, _since) in {**buttons, **keys}.items() if down}
            self._tick, self._mods, self._pen = tick, mods, Pen(*windows.pens(), now)
        pen, unseen = self._pen, tick != self._tick and still and mods == self._mods and not self.holding
        strokes = pen.look(now, windows.strokes(), heard=unseen, still=still, under=under, shape=shape, laid=self._laid)
        self.pen, self.strayed = pen.used, pen.strayed
        if pen.at is not None:
            (x, y), under = pen.at, "photocraft"
        elif pen.used and under != "roodini":
            under = ""  # Windows has its pointer where the mouse left it
        self.over, self.ours = under in ("photocraft", "pane"), under == "roodini"
        self.point = x, y
        if max(abs(x - self._still[0]), abs(y - self._still[1])) > SHAKE:
            self._still, self.moved = (x, y), now
        if first:
            return

        def tell(kind, what, where="", at=None):
            act = Placed(kind, what, now, where, self.alt, keys["ctrl"][0], self.shift)
            act.point = at or (x, y)
            self._told += 1
            self._acts.append(act)

        # Keys first: Space and the button that go down together are a pan.
        for name, (down, since) in keys.items():
            if name in self._down:
                if not (down and self.front):
                    self._down.discard(name)
                    tell("up", name)
            elif name in self._stale or not self.front:
                (self._stale.add if down else self._stale.discard)(name)
            elif down or since:
                self._down.add(name)
                tell("key", name)
                if not down:  # up again already
                    self._down.discard(name)
                    tell("up", name)
        for name, (down, since) in buttons.items():
            if name in self._stale:
                if not down:
                    self._stale.discard(name)
            elif name in self._down:
                if not down:
                    self._down.discard(name)
                    tell("release", name, self._where(windows, view, x, y))
            elif down or since:
                spot = self._where(windows, view, x, y)
                for key in HELD if spot else ():  # pressed while another window had the keyboard: they count as well
                    if keys[key][0] and key not in self._down:
                        self._stale.discard(key)
                        self._down.add(key)
                        tell("key", key)
                self._down.add(name)
                tell("press", name, spot)
                if not down:
                    self._down.discard(name)
                    tell("release", name, spot)
        for kind, name, at in strokes:
            tell(kind, name, self._where(windows, view, *at, over=True), at)
        if self._tapped(windows, self._told == before):
            tell("key", "alt")
        # Space, Ctrl, a letter or a button of the mouse: what the pen does now is PhotoCraft's.
        self._laid = windows.lay(self.pane if pen.used and (pen.pressed or not (self._down or self._stale)) else None)
        # A key that is held repeats, and Windows hears that too: then nothing can be said about the wheel. Nor with a
        # pen, which is heard of all the time.
        did, turned = self._told > before, unseen and not self.holding and not pen.used
        self._tick, self._mods = tick, mods
        if turned and not did:
            self.turned = now
        if self.heard is not None and (did or turned):
            self.heard()

    def _tapped(self, windows, quiet):
        """Whether the left Alt was let go now and nothing else was down since it was pressed: that puts the keyboard on
        PhotoCraft's menu bar. The wheel, the pointer and Space make no difference there. ``quiet``: this look told of
        nothing."""
        was, self._alt = self._alt, windows.state(LEFT_ALT)[0]
        if self._alt and not was:
            windows.others()  # tells of what was pressed before it, too
            self._alone = True
        if self._alt or was:
            self._alone = (self._alone and quiet and self.front and not self._down.intersection((*BUTTONS, "ctrl"))
                           and not windows.others())
        return was and not self._alt and self._alone

    @property
    def holding(self):
        """Whether a key or a button is down."""
        pressed = self._pen is not None and self._pen.pressed
        return bool(self._down or self._stale or pressed or self.shift or self.alt)

    def _where(self, windows, view, x, y, over=False):
        """live_rules.place of the pointer on PhotoCraft's main window, "" on any other."""
        shown = view() if over or self.over else None
        at = windows.in_points(x, y, shown) if shown else None
        return place(shown, *at) if at else ""
