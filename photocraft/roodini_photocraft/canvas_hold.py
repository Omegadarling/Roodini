# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The button Hold for original on the line after Keep and after a save (canvas_say.Line): the photo looks as it did before
Roodini's changes for as long as the button is held, or the space bar or Enter on it (look_back).

Letting go is what brings the picture back, so it must not be missed: Tk tells it also outside the window, but not where
another program has come to the front meanwhile or Windows has taken the mouse away. So while it is held a look every
``EVERY`` tells whether it still is. Esc lets go as well, and so does whatever takes the button away.

A key that is held repeats itself, and on Linux and macOS each time a release comes before the press. So a release of a key
counts only where no press follows it at once: else the layers would go off and on for as long as the key is down."""

from __future__ import annotations

import tkinter as tk
from typing import Any

from . import canvas_widgets as cw
from . import ui

EVERY = 100  # ms
REPEATS = 60  # ms: the press of a key that repeats follows its release at once, or as soon as Tk comes to it
KEYS = ("space", "Return", "KP_Enter")
MOUSE, ESCAPE = (0x01, 0x02), 0x1B  # Windows' codes: the left button, also where left and right are swapped, and Esc
NOT_NOW = "The original cannot be shown just now. Try again in a moment."


def still(tether: Any, by_mouse: bool) -> bool:
    """Whether a button that was pressed can be held still, asked every ``EVERY``: Tk does not tell that it was let go where
    another program has come to the front meanwhile."""
    if tether is None or tether.available is not True:
        return True
    return (tether.front() in ("photocraft", "roodini") and tether.down(ESCAPE) is not True
            and not (by_mouse and tether.down(*MOUSE) is False))


class Keys:
    """The space bar and Enter hold ``button`` as the mouse does, for a button with a ``press`` and a ``release`` of its own (the
    results' card). Another control that gets the keyboard gets the release too, so then it is let go."""

    def __init__(self, button: tk.Widget, press: Any, release: Any) -> None:
        self.button, self.press, self.release, self.held, self._up = button, press, release, False, None
        for key in KEYS:
            button.bind(f"<KeyPress-{key}>", self.down)
            button.bind(f"<KeyRelease-{key}>", self.up)
        button.bind("<FocusOut>", self.gone)

    def down(self, event: Any) -> str:
        if self._up is not None:  # it only repeats itself
            self.button.after_cancel(self._up)
            self._up = None
        elif not self.held and (event.keysym not in KEYS[1:] or ui.enter_counts(self.button)):
            self.held = True
            self.press(event)
        return "break"

    def up(self, event: Any) -> str | None:
        if self.held and self._up is None:
            self._up = self.button.after(REPEATS, self.gone)
        return "break" if event.keysym not in KEYS[1:] else None  # Enter's release is heard for all buttons (ui.enter_counts)

    def gone(self, _event: Any = None) -> None:
        if self._up is not None:
            self.button.after_cancel(self._up)
        held, self.held, self._up = self.held, False, None
        if held:
            self.release(None)


class Hold:
    """What one press does. ``ws.holding`` is the one that is held now."""

    def __init__(self, ws: Any, button: tk.Widget) -> None:
        self.ws, self.button = ws, button
        self.look = ws.bar.service.look_back
        self.held, self.by_mouse, self.seen, self._next, self._up = False, False, False, None, None
        for event, act in (("<ButtonPress-1>", self.press), ("<ButtonRelease-1>", self.release), ("<Escape>", self.escape),
                           ("<Unmap>", self.release), ("<Destroy>", self.release), ("<FocusOut>", self._keys_gone),
                           *((f"<KeyPress-{key}>", self.press) for key in KEYS),
                           *((f"<KeyRelease-{key}>", self._key_up) for key in KEYS)):
            button.bind(event, act)

    def press(self, event: Any) -> str:
        self._still_down()
        if self._counts(event) and not self.held:
            self.held, self.by_mouse, self.ws.holding = True, getattr(event, "num", None) == 1, self
            self.seen = self.button.winfo_viewable()
            self.button.configure(bg=cw.ACTIVE, fg=cw.MINT)
            self.look.want(True, lambda: self.ws.bar.call_soon(self._cannot))
            self._next = self.button.after(EVERY, self._watch)
        return "break"

    def _counts(self, event: Any) -> bool:
        """Whether this press is one of its own: an Enter that is still down has pressed what stood here before."""
        return getattr(event, "keysym", None) not in KEYS[1:] or ui.enter_counts(self.button)

    def _still_down(self) -> None:
        if self._up is not None:
            self.button.after_cancel(self._up)
            self._up = None

    def _key_up(self, event: Any) -> str | None:
        """A key was let go, unless it only repeats itself."""
        if self.held and not self.by_mouse and self._up is None:
            self._up = self.button.after(REPEATS, self.release)
        return "break" if event.keysym not in KEYS[1:] else None  # Enter's release is heard for all buttons (ui.enter_counts)

    def release(self, _event: Any = None) -> str:
        if self.held:
            self.held, self.ws.holding = False, None
            self.look.want(False)
            try:
                self._still_down()
                if self._next is not None:
                    self.button.after_cancel(self._next)
                self.button.configure(bg=self.button.master["bg"], fg=cw.DIM)
            except tk.TclError:  # it is just being taken away
                pass
            self._next = None
        return "break"

    def escape(self, _event: Any = None) -> str | None:
        """Esc lets go. While nothing is held it means what it means everywhere."""
        return self.release() if self.held else None

    def _keys_gone(self, _event: Any) -> None:
        if not self.by_mouse:
            self.release()

    def _cannot(self) -> None:
        if self.held:
            self.release()
            self.ws.notice(NOT_NOW)

    def _watch(self) -> None:
        """Whether it is held still."""
        self._next = None
        if not self.held:
            return
        gone = self.seen and not self.button.winfo_viewable()  # its card was put away: Tk tells the button nothing of that
        if gone or not still(self.ws.bar.tether, self.by_mouse):
            self.release()
        else:
            self._next = self.button.after(EVERY, self._watch)
