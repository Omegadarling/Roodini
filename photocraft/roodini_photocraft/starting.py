# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""A small window at once when Roodini starts (round 4, #27): PhotoCraft takes some seconds to open and the toolbars
come after it, so a start, also one whose computer is off, never looks like nothing happened. It goes when the
toolbars are made (__main__), before any message box, and at the end of the start in any case.

One at a time, on the main thread. Without Tk or a display there is none, and nothing else changes."""

from __future__ import annotations

import time

TITLE = "Roodini"
TEXT = "Starting PhotoCraft with Roodini…"
DETAIL = "The Roodini toolbars appear in PhotoCraft in a few seconds."
BG, TEXT_COLOR, DIM = "#202124", "#e8eaed", "#9aa0a6"

_current = None  # the open window's Tk root, or None


def show(text: str = TEXT, detail: str = DETAIL) -> bool:
    """Put the window up (centred on the main screen, never in front of a dialog's keyboard focus). True if it shows. With
    other words it stands for an update too (updates.main)."""
    global _current
    if _current is not None:
        return True
    try:
        import tkinter as tk

        from . import scale

        scale.screen_aware()  # the same pixels as the toolbars, before the first Tk window of this process
        root = tk.Tk(className="Roodini")
    except Exception:  # noqa: BLE001 - no Tk or no display: the start goes on as before
        return False
    try:
        root.withdraw()
        root.title(TITLE)
        root.overrideredirect(True)
        root.configure(bg=BG, highlightthickness=1, highlightbackground="#5f6368")
        tk.Label(root, text=text, bg=BG, fg=TEXT_COLOR, font=("Segoe UI", 12, "bold"), padx=22,
                 pady=0).pack(anchor="w", pady=(16, 2))
        tk.Label(root, text=detail, bg=BG, fg=DIM, font=("Segoe UI", 9), padx=22).pack(anchor="w", pady=(0, 16))
        root.update_idletasks()
        width, height = root.winfo_reqwidth(), root.winfo_reqheight()
        x = (root.winfo_screenwidth() - width) // 2
        y = (root.winfo_screenheight() - height) // 3
        root.geometry(f"{width}x{height}+{x}+{y}")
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


def pump() -> None:
    global _current
    if _current is None:
        return
    try:
        _current.update()
    except Exception:  # noqa: BLE001 - closed by the system: forget it
        _current = None


def close() -> None:
    """Take the window away (any number of times)."""
    global _current
    root, _current = _current, None
    if root is None:
        return
    try:
        root.destroy()
    except Exception:  # noqa: BLE001
        pass
