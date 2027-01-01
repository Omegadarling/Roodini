# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Whether a menu of PhotoCraft's menu bar is open: Roodini's bars and cards are out of sight as long as one is.

They lie above PhotoCraft's window, so also above its menus, and File, Export, Export As lay exactly under them. PhotoCraft
does not tell of an open menu. What can be seen is its title: it is drawn on another colour, as that of a title under the
pointer is. So hovering alone says nothing, and this is the rule:

- A press on a title begins it. So does a key that leads into the menu bar (Alt, F10), once a title is lit on which the
  pointer does not rest, and PhotoCraft's coming to the front with such a title, or with the one whose menu was open as it
  went to the back: that menu has stayed open meanwhile. For a moment the screen still shows the window that was in front
  before, whose tabs and buttons are no menu titles: there two looks have to show the same, and none is taken at once.
- From then on a thin line of the screen through the menu bar is looked at ten times a second. As long as a title is lit
  a menu is open: the pointer may walk from File to Filter, or down into the menu.
- It is over when no title is lit any more for two looks. While the pointer rests on the lit one that says nothing again;
  then Esc ends it, or a second press on the same title. Enter says nothing there: it runs the chosen row, or opens a
  further menu, and Roodini must not lie over that one. So it is over once the pointer has left the title.
- The arrow keys lead to another title than the one the pointer rests on. When that one goes out soon after Esc or Enter
  its menu has gone, and not back to the first.

Nothing is hooked or taken from PhotoCraft, and the screen is read only between those two moments. Windows only: elsewhere
no program can tell where another one's window is or that it was pressed on. Where the screen cannot be read it is over
with the next press that is not on the menu bar."""

from __future__ import annotations

import ctypes as c
import sys
import threading
import time
from ctypes import wintypes as w
from itertools import groupby
from typing import Any

from .hands import _Windows as _Hands

BAR = 26, 575  # points: PhotoCraft's menu bar, from the top left corner of its window
LINE = 7  # points: that far down the titles have their colour and not yet their letters
TITLE = 22, 110  # points: a title is as wide as this at least, and at most
PLAIN = 0.6  # a menu bar has one colour on so much of that line, whichever of its titles are lit
STEP, SEEN = 6, 60  # points between two places where it is asked whose window lies there; so much of the bar must be in sight
OTHER = 40  # of 255: so much another colour than the bar's
PERIOD, AWAY = 0.02, 0.05  # s between two looks at the mouse: PhotoCraft is in front; another program is
LOOK = 0.1  # s between two looks at the screen
LIT_BY = 0.3  # s after a press or a key by which its title is lit
GONE = 2  # looks without a lit title after which the menu is gone
CLOSES = 1.0  # s after Esc or Enter by which its title goes out: PhotoCraft may do first what was chosen
LEFT, RIGHT, ALT, F10, ESC, ENTER = 0x01, 0x02, 0x12, 0x79, 0x1B, 0x0D


class _BitmapInfo(c.Structure):
    _fields_ = [("size", w.DWORD), ("width", w.LONG), ("height", w.LONG), ("planes", w.WORD), ("bits", w.WORD),
                ("compression", w.DWORD), ("image", w.DWORD), ("x", w.LONG), ("y", w.LONG), ("used", w.DWORD),
                ("important", w.DWORD), ("colours", w.DWORD * 3)]


class _Windows(_Hands):
    """What is asked of Windows here, all of it only read."""

    def __init__(self, tether: Any) -> None:
        super().__init__(tether)
        self.gdi, vp = c.WinDLL("gdi32"), c.c_void_p
        self.user.GetDC.argtypes, self.user.GetDC.restype = [vp], vp
        self.user.ReleaseDC.argtypes = [vp, vp]
        self.gdi.CreateCompatibleDC.argtypes, self.gdi.CreateCompatibleDC.restype = [vp], vp
        self.gdi.CreateDIBSection.argtypes = [vp, vp, w.UINT, c.POINTER(vp), vp, w.DWORD]
        self.gdi.CreateDIBSection.restype = vp
        self.gdi.SelectObject.argtypes, self.gdi.SelectObject.restype = [vp, vp], vp
        self.gdi.BitBlt.argtypes = [vp, *[c.c_int] * 4, vp, c.c_int, c.c_int, w.DWORD]
        self.gdi.DeleteObject.argtypes = self.gdi.DeleteDC.argtypes = [vp]

    def client(self) -> tuple | None:
        return self.tether.client_rect()

    def line(self, x: int, y: int, wide: int) -> list[tuple] | None:
        """The colours of the screen from (x, y) on to the right; None where it cannot be read."""
        g, vp = self.gdi, c.c_void_p
        screen = self.user.GetDC(None)
        if not screen:
            return None
        memory = bitmap = old = None
        try:
            memory = g.CreateCompatibleDC(screen)
            about, bits = _BitmapInfo(size=40, width=wide, height=-1, planes=1, bits=32), vp()
            bitmap = g.CreateDIBSection(screen, c.byref(about), 0, c.byref(bits), None, 0)
            if not memory or not bitmap:
                return None
            old = g.SelectObject(memory, bitmap)
            if not g.BitBlt(memory, 0, 0, wide, 1, screen, x, y, 0x00CC0020):  # SRCCOPY
                return None
            g.GdiFlush()
            raw = c.string_at(bits, 4 * wide)
            return [(raw[i + 2], raw[i + 1], raw[i]) for i in range(0, 4 * wide, 4)]
        finally:
            if old:
                g.SelectObject(memory, old)
            if bitmap:
                g.DeleteObject(bitmap)
            if memory:
                g.DeleteDC(memory)
            self.user.ReleaseDC(None, screen)


def lit(line: list[tuple], k: float) -> list[tuple[int, int]]:
    """The lit titles on a line through the menu bar, each from where to where. ``k``: the screen's pixels in a point."""
    if not line:
        return []
    much, base = max((sum(1 for _ in same), colour) for colour, same in groupby(sorted(line)))
    if much < PLAIN * len(line):
        return []  # another window lies there
    found, start = [], None
    for x, colour in enumerate([*line, base]):
        other = max(abs(a - b) for a, b in zip(colour, base, strict=True)) > OTHER
        if other and start is None:
            start = x
        elif not other and start is not None:
            if TITLE[0] * k <= x - start <= TITLE[1] * k:
                found.append((start, x))
            start = None
    return found


def bare(line: list[tuple], ours: list[bool], step: int, least: int) -> list[tuple]:
    """``line`` with the colour of the menu bar where a window of Roodini's lies over it (``ours``: whether, at every ``step``
    pixels): with large letters the bars reach up there. [] where less than ``least`` pixels of it are left."""
    hidden = [any(ours[max(0, i - 1):i + 2]) for i in range(len(ours))]  # their edges lie between two of the places
    seen = [colour for x, colour in enumerate(line) if not hidden[min(x // step, len(hidden) - 1)]]
    if len(seen) < least:
        return []
    _much, base = max((sum(1 for _ in same), colour) for colour, same in groupby(sorted(seen)))
    return [base if hidden[min(x // step, len(hidden) - 1)] else colour for x, colour in enumerate(line)]


class MenuWatch:
    """``start`` it once. ``tell(True)`` on Tk's thread when a menu has opened, ``tell(False)`` when it is gone."""

    def __init__(self, bar: Any, tell: Any, windows: Any = None) -> None:
        self.bar, self.tell = bar, tell
        self._make = windows or _Windows
        self._stop = threading.Event()
        self.open = False
        self._was: dict[int, bool] = {}  # which of the keys and buttons were down at the last look
        self._away = True  # another program was in front then
        self._since = float("-inf")  # a press on the menu bar, or a key: until LIT_BY after it a title may light up
        self._by_key = False
        self._came = False  # it was PhotoCraft's coming to the front that began this watch
        self._once: tuple | None = None  # the title that one look has shown since
        self._next = 0.0  # when the screen is looked at again
        self._title: tuple | None = None  # the one that was lit last
        self._left: tuple | None = None  # the one whose menu was open when another program came in front
        self._over = float("-inf")  # Esc or Enter was pressed, or that title a second time: until then it may go out for that
        self._unsure = False  # Enter, with the pointer on that title: nobody can tell what a press on it does then
        self._none = 0  # looks without a lit title
        self._blind = False  # the screen could not be read

    def start(self) -> None:
        if self._make is _Windows and sys.platform != "win32":
            return
        threading.Thread(target=self._run, name="Roodini menus", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        try:
            windows = self._make(self.bar.tether)
        except (AttributeError, OSError):
            return  # the bars then stay where they are, as before 0.57
        while not self._stop.is_set():
            try:
                front = self.look(windows, time.monotonic())
            except Exception:  # noqa: BLE001 - never leave the bars out of sight
                front = False
                self._say(False)
            self._stop.wait(PERIOD if front else AWAY)

    def _say(self, on: bool) -> None:
        if self.open != on:
            self.open = on
            self.bar.call_soon(self.tell, on)

    def _pressed(self, windows: Any, code: int, first: bool = False) -> bool:
        """Whether this key or button went down since the last look. ``first``: what to say of one that is down when it
        is asked about for the first time. A tap that was over between two looks counts from the second one on: Windows'
        note of it may be older than that."""
        (down, tapped), was = windows.state(code), self._was.get(code)
        self._was[code] = down
        return (down or tapped) and not was if was is not None else down and first

    def look(self, windows: Any, now: float) -> bool:
        """One look at the hands, and where there is reason to at the screen. Whether the next one is due soon."""
        client = windows.client()
        x, y, _shape = windows.pointer()
        k = self._scale(client) if client is not None else 1.0
        on_bar = (client is not None and 0 <= y - client[1] < BAR[0] * k and 0 <= x - client[0] < BAR[1] * k
                  and windows.under(x, y) == "photocraft")
        if client is None or not (on_bar or windows.front()):
            # Whoever comes from another program may press a title at once, and be done before the next look. What Windows tells of then
            # is no older than this one.
            self._was = {LEFT: windows.state(LEFT)[0]}
            self._left = self._title if self.open else self._left
            self._since, self._away = float("-inf"), True
            self._say(False)  # the other program lies over it
            return False
        if self._away:
            self._away, self._since, self._by_key, self._next = False, now + LOOK, True, now + LOOK
            self._came, self._once = True, None
        # The mouse is asked about only where it counts. A press that is there with the pointer, as of a finger, counts too:
        # a title has to be lit under it.
        if on_bar or self.open:
            pressed = self._pressed(windows, LEFT, first=on_bar)
        else:
            pressed = False
            self._was.pop(LEFT, None)
        keys = [self._pressed(windows, code) for code in (ALT, F10)]
        if self.open:
            escape, enter = [self._pressed(windows, code) for code in (ESC, ENTER)]
            on_title = on_bar and self._title is not None and self._title[0] <= x - client[0] < self._title[1]
            self._unsure = self._unsure or (enter and on_title)
            if escape or (enter and on_bar and not on_title) or (pressed and on_title and not self._unsure):
                self._over = now + CLOSES
            if pressed and self._blind and not on_bar:
                self._say(False)
                return True
        else:
            self._was.pop(ESC, None)
            self._was.pop(ENTER, None)
            if pressed and on_bar:
                self._since, self._by_key, self._next, self._came = now, False, now, False
            elif any(keys):
                self._since, self._by_key, self._next, self._came = now, True, now, False
            elif self._by_key and any(self._was.get(code) for code in (ALT, F10)):
                self._since = now  # held: Alt and then a letter
        if now >= self._next and (self.open or now - self._since <= LIT_BY):
            self._next = now + LOOK
            self._see(windows, client, k, x - client[0] if on_bar else None, now < self._over)
        return True

    def _see(self, windows: Any, client: tuple, k: float, at: int | None, over: bool) -> None:
        """Look at the menu bar on the screen. ``at``: how far from its left end the pointer is, None beside it. ``over``:
        the hand has just ended the menu, as far as one can tell."""
        left, y = client[0], client[1] + round(LINE * k)
        line = windows.line(left, y, min(round(BAR[1] * k), client[2] - left))
        self._blind = line is None
        if line is None:
            if not self.open and not self._by_key:
                self._over, self._unsure = float("-inf"), False
                self._say(True)
            return
        step = max(1, round(STEP * k))
        ours = [windows.under(left + x, y) == "roodini" for x in range(0, len(line), step)]
        titles = lit(bare(line, ours, step, round(SEEN * k)) if any(ours) else line, k)
        under = next((title for title in titles if at is not None and title[0] <= at < title[1]), None)
        others = [title for title in titles if title != under]
        if not self.open:
            title = under if not self._by_key else others[0] if others else under if under == self._left else None
            sure, self._once = not self._came or title == self._once, title
            if not self._came:
                self._left = None
            if title is not None and sure:
                self._title, self._none, self._left = title, 0, None
                self._over, self._unsure = float("-inf"), False
                self._say(True)
            return
        if others:
            self._title, self._none, self._unsure = others[0], 0, False  # nobody points at it: its menu is open
        elif under is not None and not over:
            self._title, self._none = under, 0
        else:
            self._none += 1
            if under is not None or self._none >= GONE:
                self._say(False)

    def _scale(self, client: tuple) -> float:
        """The screen's pixels in one of PhotoCraft's window points."""
        window = (self.bar.watcher.snapshot().get("chrome") or {}).get("window")
        return (client[2] - client[0]) / window[0] if window and window[0] else 1.0
