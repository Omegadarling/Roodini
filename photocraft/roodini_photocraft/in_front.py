# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""A window that somebody has asked for comes up over what is open, and does not stay above everything.

The setup's window opens some seconds after the double-click, from a program that is no longer the one in front. Windows may
then refuse it the keyboard, and when the starter's black window closes, the folder window comes forward again: three people
saw nothing but a dark edge behind it. So the window lies above the others until the person has pressed something in it, or has
gone to another window with a click or a key of their own. That it has the keyboard is not enough: two more people had it before
them, and when another program brought the folder forward, that lay over it and took the press on its button."""

from __future__ import annotations

import ctypes
import sys
from collections.abc import Callable
from typing import Any

EVERY = 100  # ms between two looks
JUST_NOW = 10  # looks: a press that is no older has changed what is in front
LONGEST = 120.0  # seconds in which it could be seen, and nobody has touched it
HAND = 0x01, 0x02, 0x12, 0x5B, 0x5C, 0x0D, 0x20, 0x09, 0x1B  # the mouse's buttons, Alt and the Windows key, Enter, Space, Tab and Esc
FIRST = 200  # ms it lies above the others where Windows does not say what is in front


class Watch:
    """What is in front, look by look. ``look`` says when it is over: "ours", "theirs" (another window) or "late"; "" until then."""

    def __init__(self, ours: int, front: Callable[[], int], there: Callable[[int], bool], hand: Callable[[], bool] = lambda: True) -> None:
        self.ours, self.front, self.there, self.hand = ours, front, there, hand
        self.before = 0  # what lay in front when it opened, as long as that can be seen
        self.looks = 0
        self.seen = 0  # looks at a screen that shows something: not while it is locked, or somebody else's is shown
        self.pressed = -JUST_NOW - 1  # the look at which the person has last pressed something

    def look(self) -> str:
        now, self.looks = self.front() or 0, self.looks + 1
        self.seen += bool(now)
        if self.hand():
            self.pressed = self.looks
            if now == self.ours:
                return "ours"
        if now not in (0, self.ours, self.before):
            if self.before and self.there(self.before) and self.looks - self.pressed <= JUST_NOW:
                return "theirs"  # the one before is still open, and the person has pressed something
            self.before = now  # the first look, or the black window has closed and the folder is in front again
        return "late" if self.seen * EVERY >= LONGEST * 1000 else ""


def rise(root: Any, watch: Watch | None = None) -> None:
    """Show ``root``, a Tk window that is laid out already, over the others."""
    root.attributes("-topmost", True)
    watch = watch or _watch(root)
    if watch is None:
        root.after(FIRST, lambda: root.attributes("-topmost", False))
        return

    def look() -> None:
        over = watch.look()
        if not over:
            root.after(EVERY, look)
            return
        root.attributes("-topmost", False)  # it is the first of the ordinary windows now
        if over == "theirs":
            _under(watch.ours, watch.front())

    root.after(EVERY, look)


def _watch(root: Any) -> Watch | None:
    if sys.platform != "win32":
        return None
    try:
        user32 = ctypes.WinDLL("user32")
        for ask in (user32.GetForegroundWindow, user32.GetParent):
            ask.restype = ctypes.c_void_p
        user32.GetParent.argtypes = user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
        user32.GetAsyncKeyState.restype = ctypes.c_short

        def hand() -> bool:
            return any([user32.GetAsyncKeyState(key) & 0x8001 for key in HAND])  # each of them: it is asked for what was pressed since

        hand()  # the double-click that has opened the window is none
        ours = user32.GetParent(root.winfo_id())
        # Visible, not only there: a black window that is hidden before it is closed was still open for IsWindow, and the folder behind it
        # then counted as the person's choice.
        return Watch(ours, user32.GetForegroundWindow, lambda window: bool(user32.IsWindowVisible(window)), hand) if ours else None
    except (AttributeError, OSError):
        return None


def taskbar_button() -> None:
    """A button of its own in the taskbar for the setup, with Roodini's icon; else Windows shows Python's. Before its first window."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Roodini.PhotoCraft.Setup")
    except (AttributeError, OSError):
        pass


def _under(ours: int, theirs: int) -> None:
    """Right behind the window the person has gone to."""
    if theirs and sys.platform == "win32":
        user32 = ctypes.WinDLL("user32")
        user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, *[ctypes.c_int] * 4, ctypes.c_uint]
        user32.SetWindowPos(ours, theirs, 0, 0, 0, 0, 0x0013)  # neither moved nor resized nor activated
