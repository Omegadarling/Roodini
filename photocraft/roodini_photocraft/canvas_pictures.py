# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The Computer card's lines about the pictures Roodini keeps in ComfyUI's folders, and its Delete them row.

Nothing here reads a disk or asks an engine on Tk's thread: the service looks in a thread of its own
(``Service.pictures_soon``) and its answer comes back through ``bar.call_soon``. ``refresh`` only reads what came.
"""

import time
import tkinter as tk

from . import canvas_widgets as cw
from . import engine_pictures as ep
from . import ui
from .canvas_strip import SETTLE
from .howto import hint
from .scale import px

WARNING = "#ffbd86"
TONES = {"text": cw.TEXT, "dim": cw.DIM, "warn": WARNING, "ok": cw.MINT}


class Pictures:
    """Below the Computer card's actions: what Roodini keeps here, and Delete them → Keep them / Delete for good."""

    def __init__(self, card, parent):
        self.card, self.bar = card, card.bar
        self.service = self.bar.service
        self.computer = ep.here_label(ep.known_sources(self.service))
        self.frame = cw.frame(parent, pady=(6, 0))
        cw.line(self.frame)
        self.lines = cw.frame(self.frame)
        self.row = cw.frame(self.frame, pady=(6, 0))
        self.report = None  # the service's last answer
        self.result = None  # (text, tone) of the last Delete for good, shown until the next Delete them
        self.phase = "checking"  # checking, shown, confirm or deleting
        self.asked = 0  # the newest question to the service; answers to older ones are dropped
        self.shown_at = 0.0  # when the confirm row appeared
        self.key = None  # the computer assignments the last look was for
        self.busy = None  # whether Delete them last showed a job running
        self.delete_button = self.keep_button = self.confirm_button = None
        self.check()

    def alive(self):
        return not getattr(self.card, "closed", False) and self.frame.winfo_exists()

    # the service ------------------------------------------------------------------------------------------------

    def check(self):
        self.asked += 1
        asked, self.phase = self.asked, "checking"
        self.draw()
        self.service.pictures_soon(lambda answer: self.bar.call_soon(self.arrived, asked, answer))

    def arrived(self, asked, answer):
        if asked != self.asked or not self.alive():
            return
        if not isinstance(answer, dict) or not isinstance(answer.get("lines"), list):
            answer = {"lines": [[ep.CHECK_FAILED.format(computer=self.computer), "warn"]], "deletable": False}
        self.report, self.phase = answer, "shown"
        self.draw()

    def ask(self):
        """Delete them: the row turns into the question, Keep them where Delete them was."""
        if self.phase != "shown" or not (self.report or {}).get("deletable") or self.service.busy():
            return
        self.result, self.phase, self.shown_at = None, "confirm", time.monotonic()
        self.draw()
        if self.keep_button is not None:
            self.keep_button.focus_set()  # Enter, Space and Esc mean Keep them
        settle = getattr(self.card, "settle", None)
        if callable(settle):
            settle(SETTLE)  # a double click on Delete them must not confirm

    def keep(self, _event=None):
        if self.phase == "confirm":
            self.phase = "shown"
            self.draw()
        return "break"

    def delete(self):
        """Delete for good, once the question has been on screen for a moment."""
        if self.phase != "confirm" or time.monotonic() - self.shown_at < SETTLE:
            return
        self.asked += 1
        asked, self.phase = self.asked, "deleting"
        self.draw()
        self.service.pictures_soon(lambda answer: self.bar.call_soon(self.deleted, asked, answer), delete=True)

    def deleted(self, asked, answer):
        if asked != self.asked or not self.alive():
            return
        if isinstance(answer, RuntimeError):  # refused: a job runs, or a check holds the service
            self.result = str(answer), "warn"
        elif isinstance(answer, dict) and answer.get("line"):
            self.result = str(answer["line"]), "warn" if answer.get("tone") == "warn" else "ok"
        else:
            self.result = ep.DELETE_FAILED.format(computer=self.computer), "warn"
        self.check()  # measure again; the result stays above

    # the card ---------------------------------------------------------------------------------------------------

    def escape(self):
        """Esc on the card: in the question it means Keep them (True); otherwise the card handles it."""
        if self.phase != "confirm":
            return False
        self.keep()
        return True

    def refresh(self, key):
        """No I/O: look again only when the computer assignments changed, and show whether a job is running."""
        if key != self.key:
            first, self.key = self.key is None, key
            if not first and self.phase != "deleting":
                self.result = None
                self.check()
        busy = bool(self.service.busy())
        if self.delete_button is not None and busy != self.busy and self.delete_button.winfo_exists():
            self.busy = busy
            cw.enable(self.delete_button, not busy, ep.BUSY, getattr(self.card.ws, "notice", None))

    def _line(self, text, tone, tip=""):
        label = cw.label(self.lines, text, small=True, color=TONES.get(tone, cw.DIM), side="top", anchor="w",
                         fill="x")
        label.configure(wraplength=px(352), justify="left", anchor="w")
        if tip:
            ui.tip(label, tip)
        return label

    def draw(self):
        for child in (*self.lines.winfo_children(), *self.row.winfo_children()):
            child.destroy()
        self.delete_button = self.keep_button = self.confirm_button = None
        self.busy = None
        lines = [self.result] if self.result and self.phase in ("checking", "shown") else []
        if self.phase == "checking":
            lines.append((ep.CHECKING.format(computer=self.computer), "dim"))
        elif self.phase == "shown":
            lines.extend(tuple(line) for line in self.report.get("lines", ()) if isinstance(line, (list, tuple)))
        elif self.phase == "confirm":
            lines.append((self.report.get("confirm") or "", "text"))
        else:
            lines.append((ep.DELETING, "dim"))
        for index, (text, tone) in enumerate(lines):
            self._line(str(text), tone, hint("stored.what") if index == 0 else "")
        if self.phase == "shown" and self.report.get("deletable"):
            self.delete_button = cw.button(self.row, "Delete them", self.ask)
            ui.tip(self.delete_button, hint("stored.delete"))
            self.refresh(self.key)
        elif self.phase in ("confirm", "deleting"):
            self.keep_button = cw.button(self.row, "Keep them", self.keep)
            self.confirm_button = cw.button(self.row, "Delete for good", self.delete, side="right")
            ui.tip(self.keep_button, hint("stored.keep"))
            ui.tip(self.confirm_button, hint("stored.confirm"))
            try:
                self.confirm_button.configure(fg=WARNING, activeforeground=WARNING)
            except tk.TclError:  # Aqua's themed button has no active colour of its own
                self.confirm_button.configure(fg=WARNING)
            for button in (self.keep_button, self.confirm_button):
                button.bind("<Return>", self.keep)
                button.bind("<KP_Enter>", self.keep)
                if self.phase == "deleting":
                    cw.enable(button, False, ep.DELETING)
