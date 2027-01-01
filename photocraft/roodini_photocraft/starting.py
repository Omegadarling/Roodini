# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""A small window at once when Roodini starts (round 4, #27): PhotoCraft takes some seconds to open and the toolbars
come after it, so a start, also one whose computer is off, never looks like nothing happened. It goes when the
toolbars are made (__main__), before any message box, and at the end of the start in any case.

One at a time, on the main thread. Without Tk or a display there is none, and nothing else changes."""

from __future__ import annotations

import contextlib
import ctypes
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

TITLE = "Roodini"
TEXT = "Starting PhotoCraft with Roodini…"
DETAIL = "The Roodini toolbars appear in PhotoCraft in a few seconds."
AGAIN = "Roodini was updated", "The toolbars are back in PhotoCraft in a few seconds."  # PhotoCraft is open already
WAITS = "Waiting for PhotoCraft…", "The toolbars come as soon as it answers."
MOMENT = "One moment…", "Roodini opens in a few seconds."  # before the setup's window ("Roodini setup.pyw")
BG, TEXT_COLOR, DIM = "#202124", "#e8eaed", "#9aa0a6"

_current = None  # the open window's Tk root, or None
_words: list[Any] = []  # and its two lines
_first: Any = None  # on macOS: that of the first window, also when it has gone (``on_quit``)


def show(text: str = TEXT, detail: str = DETAIL, above: bool = False) -> bool:
    """Put the window up (centred on the main screen, never in front of a dialog's keyboard focus), or give the one that is up
    these words. True if it shows. With other words it stands for an update too (updates.main). ``above``: over every other window,
    as nobody has clicked it and the folder it was opened from would hide it."""
    global _current, _first
    if _current is not None:
        with contextlib.suppress(Exception):  # closed by the system: ``pump`` finds that out
            for line, words in zip(_words, (text, detail), strict=True):
                line.configure(text=words)
        return True
    try:
        import tkinter as tk

        from . import scale

        scale.screen_aware()  # the same pixels as the toolbars, before the first Tk window of this process
        root = tk.Tk(className="Roodini")
    except Exception:  # noqa: BLE001 - no Tk or no display: the start goes on as before
        return False
    if sys.platform == "darwin" and _first is None:
        _first = root
    try:
        root.withdraw()
        if sys.platform == "win32":  # for the windows that come after it too: Tk asks for that before its first one shows
            with contextlib.suppress(Exception):
                root.iconbitmap(default=str(Path(__file__).with_name("static") / "joey.ico"))
        root.title(TITLE)
        root.overrideredirect(True)
        root.configure(bg=BG, highlightthickness=1, highlightbackground="#5f6368")
        _words[:] = (tk.Label(root, text=text, bg=BG, fg=TEXT_COLOR, font=("Segoe UI", 12, "bold"), padx=22, pady=0),
                     tk.Label(root, text=detail, bg=BG, fg=DIM, font=("Segoe UI", 9), padx=22))
        for line, room in zip(_words, ((16, 2), (0, 16)), strict=True):
            line.pack(anchor="w", pady=room)
        root.update_idletasks()
        width, height = root.winfo_reqwidth(), root.winfo_reqheight()
        x = (root.winfo_screenwidth() - width) // 2
        y = (root.winfo_screenheight() - height) // 3
        root.geometry(f"{width}x{height}+{x}+{y}")
        if above:
            root.attributes("-topmost", True)
        root.deiconify()
        root.update()
    except Exception:  # noqa: BLE001
        try:
            root.destroy()
        except Exception:  # noqa: BLE001
            pass
        return False
    _current = root
    return True


def showing() -> bool:
    return _current is not None


def wait(seconds: float) -> None:
    """Sleep ``seconds`` while the window keeps drawing (it would look frozen otherwise)."""
    end = time.monotonic() + seconds
    while True:
        pump()
        left = end - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(0.05, left))


def meanwhile(work: Callable[..., Any], *args: Any) -> Any:
    """``work``, which may take its time, on another thread, while the window goes on drawing."""
    found: list[Any] = []

    def do() -> None:
        try:
            found.append((True, work(*args)))
        except BaseException as err:  # noqa: BLE001 - raised again below
            found.append((False, err))

    thread = threading.Thread(target=do, name="Roodini start")
    thread.start()
    while thread.is_alive():
        pump()
        thread.join(0.05)
    good, answer = found[0]
    if not good:
        raise answer
    return answer


def pump() -> None:
    global _current
    if _current is None:
        return
    try:
        _current.update()
    except Exception:  # noqa: BLE001 - closed by the system: forget it
        _current = None


def on_quit(root: Any, do: Callable[[], Any]) -> None:
    """On macOS ``do`` is what happens at "Quit", in the menu and in the Dock, and when the person signs out. Tk tells that only to
    the first Tk of a program. Here this is the one of the small window, so it is kept, and not ``root``, the toolbars' own."""
    (_first or root).createcommand("::tk::mac::Quit", do)


class _Itself(ctypes.Structure):
    """This process, as macOS' older functions name it (kCurrentProcess)."""

    _fields_ = [("high", ctypes.c_uint32), ("low", ctypes.c_uint32)]


def leave_the_dock() -> None:
    """On macOS a program that has shown a window stays in the Dock until it ends, and one that has nothing more to show does not
    answer there. A message can still come."""
    if sys.platform == "darwin":
        try:
            services = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
            services.TransformProcessType(ctypes.byref(_Itself(0, 2)), 4)  # kProcessTransformToUIElementApplication
        except (OSError, AttributeError) as err:
            print("the Dock:", err)


def close(alone: bool = False) -> None:
    """Take the window away (any number of times). ``alone``: the toolbars do not come after it, but a message or nothing at all.
    macOS takes a closed window off the screen only while its program looks at events, which it does for a moment then."""
    global _current
    root, _current = _current, None
    _words.clear()
    if root is None:
        return
    try:
        root.destroy()
        end = time.monotonic() + (0.4 if alone and sys.platform == "darwin" else 0.0)  # it takes 0.27 s
        while time.monotonic() < end:
            root.tk.dooneevent(2)  # without waiting for one (_tkinter.DONT_WAIT)
            time.sleep(0.005)
    except Exception:  # noqa: BLE001
        pass
