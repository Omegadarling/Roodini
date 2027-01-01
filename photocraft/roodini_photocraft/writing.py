# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Somebody writes, and the card with their box goes away.

"The box vanished under my fingers." He had clicked into Your next change on the card of the run. Before the first letter the results'
card stood in its place, his sentence went to PhotoCraft as shortcuts, which gave him the eraser, and the box was empty.

So results wait for whoever has the cursor in that box (``waits``): the card says that they are ready, with a button that shows them, and
they come by themselves QUIET seconds after the last letter, or FIRST seconds after the click into the box before there is a letter.

And whichever box goes while the cursor is in it, the letters of the next moment stay here (``leaves``): a field that nobody sees has the
keyboard until AFTER seconds have passed without a letter. What is typed there while the results come goes on with the words that wait in
the tool's box. Somebody who looked at their keys and not at the card may begin later than that: where results have come by themselves it
has the keyboard for up to LATER seconds, as long as the pointer rests where it was, and an arrow key shows the next result as ever. Where
the next card has a box of the same tool the cursor goes into that."""

from __future__ import annotations

import time
import tkinter as tk
from typing import Any

from . import canvas_widgets as cw
from . import ui
from .canvas_card import FIELDS

QUIET, FIRST = 5.0, 20.0
AFTER, LATER = 1.5, 30.0
RESTS = 4  # pixels a hand that lies on the mouse moves it at the most
LOOK = 100  # ms between two looks at such a field
READY = ("Your result is ready", "Your {n} results are ready")
SHOW = ("Show it", "Show them")
COME = "They come when you stop typing.", "It comes when you stop typing."


class Writing:
    """``Workspace.writing``."""

    def __init__(self, ws: Any) -> None:
        self.ws = ws
        self.waits = False  # somebody writes, so what comes from the run waits
        self._box: Any = None  # the box for the next words that has the cursor, since when, and what stood in it at the last look
        self._since = 0.0
        self._words = ""
        self._shown = False  # the button was pressed
        self._goes_on = False  # they were writing as the box went
        self._timer: str | None = None
        self._spare: tk.Entry | None = None  # the field that nobody sees, in a window of its own
        self._entry: tk.Entry | None = None  # the same while it has the keyboard
        self._until = self._later = 0.0
        self._pointer = (0, 0)  # where it was then
        self._looks: str | None = None

    # results that wait -------------------------------------------------------------------------------------------

    def look(self) -> None:
        """At the beginning of every ``Workspace.sync``, before it empties the box: does somebody write on the card of the run, or is
        about to?"""
        card, self.waits = self.ws.main, False
        box = getattr(card, "field", None) if card is not None and card.name == "progress" and not card.closed else None
        if box is None or not self._has(box):
            self._box = None
            return
        now, words = time.monotonic(), box.get()
        if box is not self._box or words != self._words:
            self._box, self._since, self._words = box, now, words
        left = self._since + (QUIET if words.strip() else FIRST) - now
        self.waits = left > 0 and not self._shown
        if self.waits and self._timer is None:
            self._timer = self.ws.bar.root.after(round(min(left, 1.0) * 1000) + 20, self._again)

    def _again(self) -> None:
        self._timer = None
        if self.ws.active:
            self.ws.sync()

    def show(self) -> None:
        """Show them, or Enter in the box."""
        self._shown = True
        self.ws.sync()

    def wants_them(self) -> None:
        """Stop and use these was pressed, or Cancel: whoever wants to see them does not wait for the cursor to rest."""
        self._shown = True

    def begins(self) -> None:
        """A run's card has come."""
        self._shown, self._box = False, None

    # the letters after the box has gone --------------------------------------------------------------------------

    def _focus(self) -> Any:
        try:
            return self.ws.bar.root.focus_get()
        except (KeyError, tk.TclError):  # a window Tk itself made
            return None

    def _has(self, field: Any) -> bool:
        """Whether ``field`` has the cursor, or has it again as soon as they come back from another program."""
        if (now := self._focus()) is not None:
            return now is field
        tether = self.ws.bar.tether
        return tether.available is True and tether.front() == "" and field.winfo_toplevel().focus_lastfor() is field

    def leaves(self, card: Any) -> None:
        """``card`` goes in a moment, and nobody has pressed anything for it. If the cursor is in one of its fields the keyboard goes
        into the field that nobody sees, before Windows gives it to PhotoCraft."""
        field = self._focus()
        if self._entry is not None or not isinstance(field, tk.Misc) or field.winfo_class() not in FIELDS or field.winfo_toplevel() is not card.window:
            return
        self._goes_on = field is self._box and self._words.strip() != "" and time.monotonic() - self._since < QUIET
        if (entry := self._made()) is None:
            return
        self._entry = entry
        entry.winfo_toplevel().geometry(f"1x1+{card.window.winfo_rootx()}+{card.window.winfo_rooty()}")
        entry.focus_force()
        self._until, self._later = time.monotonic() + AFTER, 0.0
        self._looks = self.ws.bar.root.after(LOOK, self._look)

    def _made(self) -> tk.Entry | None:
        """The field that nobody sees. It is made as soon as somebody writes anywhere (``follow``): a window that has come this very moment
        gets the keyboard a moment later, and in between PhotoCraft had it."""
        root = self.ws.bar.root
        if self._spare is not None and self._spare.winfo_exists():
            return self._spare
        if root.tk.call("tk", "windowingsystem") == "aqua":
            return None  # a window without a title cannot have the keyboard there
        window = tk.Toplevel(root)
        window.withdraw()
        ui.make_borderless(window)
        window.attributes("-alpha", 0.0)
        window.geometry("1x1+0+0")
        self._spare = entry = tk.Entry(window, bd=0, highlightthickness=0)
        entry.pack()
        entry.bind("<KeyPress>", self._typed)
        for key in ("<Tab>", "<Return>", "<KP_Enter>"):
            entry.bind(key, lambda _event: "break")
        for key, by in (("<Escape>", 0), ("<Left>", -1), ("<Right>", 1)):
            entry.bind(key, lambda _event, by=by: self._key(by))
        window.deiconify()
        window.update_idletasks()
        return entry

    def _typed(self, _event: Any) -> None:
        self._until = time.monotonic() + AFTER

    def _key(self, by: int) -> str:
        """Esc, or an arrow key for the results: whoever presses those no longer writes."""
        results = getattr(self.ws.main, "results", None)
        self._over()
        if by and results is not None:
            self.ws.result_keys._wrote = ()  # as there: whoever chooses one may keep it with Enter
            results.step(by)
        return "break"

    def follow(self) -> None:
        """At the end of every ``Workspace.sync``: where the letters go, now that the next card is there."""
        entry, main = self._entry, self.ws.main
        if entry is None:
            if self._spare is None and self.ws.keys._writes():
                self._made()
            return
        if not self._has(entry):  # they have clicked somewhere, or a card has taken the keyboard
            self._over()
            return
        mode = self.ws.mode
        field = getattr(main, "field", None)
        if self._goes_on and main is not None and main.name == mode and field is not None and main.point is not None:
            field.focus_force()  # the run has failed while they wrote: their words are in the tool's box, and they go on there
            cw.cursor_to_end(field)
            field.insert("insert", entry.get())
            self._over()
        elif main is not None and main.name in ("results", "held", mode) and mode in self.ws.next_words and not str(entry.cget("textvariable")):
            early = entry.get()
            if main.name == "results":
                self._later, self._pointer = time.monotonic() + LATER, self.ws.bar.root.winfo_pointerxy()
            entry.configure(textvariable=self.ws.drafts[mode])
            entry.insert("end", early)
            entry.icursor("end")

    def has(self, field: Any) -> bool:
        """Whether ``field`` is the one that nobody sees."""
        return field is not None and field is self._entry

    def _look(self) -> None:
        self._looks = None
        if self._entry is None:
            return
        now = time.monotonic()
        waits = now < self._until or (now < self._later and self._rests())
        if not waits or not self._has(self._entry):
            self._over()
        else:
            self._looks = self.ws.bar.root.after(LOOK, self._look)

    def _rests(self) -> bool:
        return max(abs(a - b) for a, b in zip(self.ws.bar.root.winfo_pointerxy(), self._pointer, strict=True)) <= RESTS

    def _over(self) -> None:
        """No letter for a while: the keyboard is whoever's it would have been."""
        entry, had, self._entry = self._entry, self._focus() is self._entry, None
        if self._looks is not None:
            self.ws.bar.root.after_cancel(self._looks)
            self._looks = None
        if entry is None or not entry.winfo_exists():
            return
        entry.configure(textvariable="")
        entry.delete(0, "end")
        if had:
            entry.winfo_toplevel().focus_set()  # off the field, so that ``_hand_back`` gives the keyboard to PhotoCraft
            self.ws._alone(self.ws._hand_back)
        if self.ws.bar.tether.available is not True:  # elsewhere than on Windows PhotoCraft gets it once this window has gone
            entry.winfo_toplevel().destroy()
            self._spare = None

    def end(self) -> None:
        """Roodini goes out of sight, or makes way for a dialog of PhotoCraft's."""
        if self._entry is not None:
            self._over()
