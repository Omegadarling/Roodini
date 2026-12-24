# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The line a finished job leaves on its tool's card: what happened, in plain words, until the artist closes it
or runs anything again.

A failure is amber with the buttons that help (outcome.ACTIONS) and its technical text under Details. Notes about
a result are ordered by what matters most (warn, done, info), one shown and the rest under "N more". The Remove bar
has no card of its own, so its line is a small panel docked just above it (``dock``), and the bar stays usable.
"""

from __future__ import annotations

import tkinter as tk

from . import canvas_widgets as cw
from . import outcome, quick_mask, ui
from .howto import HINTS, hint
from .scale import px
from .setup_words import BETTER

LEVELS = ("fail", "warn", "done", "info")
SMALL_BAR = 314  # the text of a line over the small Remove bar, in design pixels: the line is no wider than the bar
ABOUT = {"undo": "select.undo", "parts": "select.parts"}  # an action's hint. The others have one called "do." + key
# Actions that open a panel: the results card cannot open one while its results wait (Workspace.panel).
PANELS = {"computer": "engine", "setup": "local_engine", "models": "models", "cloud": "cloud"}
DETAIL_LINES = 6


def ordered(notes):
    """Notes as (text, level) pairs, the most important first: fail, warn, done, info; in order within each."""
    pairs = []
    for note in notes or ():
        if isinstance(note, dict):
            pairs.append((str(note.get("text", "")), note.get("level", "info")))
        elif isinstance(note, (tuple, list)) and len(note) == 2:
            pairs.append((str(note[0]), note[1]))
        else:
            pairs.append((str(note), "info"))
    rank = {level: i for i, level in enumerate(LEVELS)}
    return sorted((pair for pair in pairs if pair[0]), key=lambda pair: rank.get(pair[1], len(LEVELS)))


def _quiet(message: str) -> bool:
    """A Select line that says only that it worked ("Object selected."): nothing to keep on the card."""
    return len([part for part in message.replace("…", ".").split(". ") if part.strip()]) <= 1


def told(text, *, level="info", detail="", actions=(), tool="", serial=0, document="", more=()):
    """What a Line shows, as the Workspace keeps it (``Workspace.told``)."""
    return {"text": str(text), "level": level if level in LEVELS else "info", "detail": detail or "",
            "actions": tuple(actions), "tool": tool, "serial": serial, "document": document or "",
            "more": tuple(more)}


def after(st, tool=""):
    """What a finished job leaves on its tool's card, from ``JobState.snapshot``: a failure; Generate's notes; or
    Select's closing words when they say more than that it worked. None otherwise (a cancel has round 1's notice; a
    results card shows its own notes). ``tool``: the card's tool when the snapshot names none."""
    kind = st.get("kind", "")
    tool = st.get("tool") or ("generate" if kind == "generate" else "") or tool or kind
    base = {"tool": tool, "serial": st.get("serial", 0), "document": st.get("document", "")}
    state = st.get("state")
    if state == "error":
        text = st.get("message") or "The operation failed."
        return told(text, level="fail", detail=st.get("detail", ""), actions=st.get("actions", ()), **base)
    if state != "done" or st.get("variations"):
        return None
    if st.get("kind") == "select":
        message = st.get("message") or ""
        if message and not _quiet(message):
            return told(message, level="info", **base)
        return None
    notes = ordered(st.get("notes") or [(text, "info") for text in st.get("notices", ())])
    if tool == "generate" and notes:
        (text, level), rest = notes[0], notes[1:]
        return told(text, level=level, more=rest, **base)
    return None


def answers(text):
    """The buttons of a note under the results: Get it, where one more part of the AI does better (Service._better_part)."""
    return ("better",) if text.startswith(BETTER[0].partition("{")[0]) else ()


def here(ws):
    """``ws.told_here()``, or None for a workspace without lines (test doubles)."""
    found = getattr(ws, "told_here", None)
    item = found() if callable(found) else None
    return item if isinstance(item, dict) else None


class Line:
    """A line on a card, packed only while there is something to say. ``local``: what Try again (``again``) and the
    other card-made actions (``box``, ``model``) do here. ``panels`` False: leave out the actions that open a panel
    (the results card, where none opens)."""

    def __init__(self, parent, ws, *, local=None, panels=True, pack=None, wrap=None, on_close=None):
        self.ws, self.local, self.panels, self.on_close = ws, dict(local or {}), panels, on_close
        self.pack = cw.spaced(dict(pack or {"fill": "x", "pady": (0, 6)}))  # design pixels
        self.wrap = wrap
        self.frame = tk.Frame(parent, bg=cw.BG, bd=0)
        self.key = None
        self.told = None
        self.open = self.listed = False
        self.text = self.details = self.listing = None
        self.buttons = {}

    def _width(self):
        if self.wrap:
            return self.wrap
        return max(px(260), min(px(560), getattr(self.ws, "width", px(800)) - px(120)))

    def _front(self):
        try:
            doc = self.ws.bar.watcher.snapshot().get("document") or {}
        except Exception:  # noqa: BLE001 - a double without a watcher
            return None
        return doc.get("name")

    def _words(self, item):
        text = item["text"]
        front = self._front()
        if item.get("document") and front is not None and front != item["document"]:
            text = f"In {item['document']}: {text}"
        return text

    def show(self, item):
        """Show ``item`` (``told``), or hide the line for None. Rebuilt only when what it says changes."""
        key = None if item is None else (item.get("text"), item.get("level"), item.get("detail"),
                                         tuple(item.get("actions", ())), tuple(item.get("more", ())),
                                         item.get("document"), self._front(), self.wrap)
        if key == self.key:
            return
        self.key, self.told = key, item
        for child in self.frame.winfo_children():
            child.destroy()
        self.buttons, self.open, self.listed, self.details, self.listing = {}, False, False, None, None
        if item is None:
            if self.frame.winfo_manager():
                self.frame.pack_forget()
            return
        self._build(item)
        if not self.frame.winfo_manager():
            self.frame.pack(**self.pack)

    def _build(self, item):
        level = item.get("level", "info")
        amber = level in ("fail", "warn")
        color = cw.WARN if amber else cw.TEXT if level == "done" else cw.DIM
        top = cw.frame(self.frame)
        if amber:
            picture = ui.icon("warn", cw.WARN, px(14), cw.BG)
            mark = tk.Label(top, image=picture, bg=cw.BG, bd=0)
            mark.picture = picture  # Tk keeps no reference of its own
            mark.pack(side="left", anchor="n", padx=px((3, 4)), pady=px(2))
        self.text = cw.label(top, self._words(item), color=color, small=True)
        self.text.configure(wraplength=self._width(), justify="left")
        close = cw.button(top, "", self.close, icon="close", tone="flat", side="right")
        ui.tip(close, hint("line.close"))
        self.buttons["close"] = close
        row = cw.frame(self.frame, pady=(2, 0))
        actions = [key for key in item.get("actions", ()) if self._can(key)]
        for key in sorted(actions, key=lambda k: list(outcome.ACTIONS).index(k) if k in outcome.ACTIONS else 99):
            self.buttons[key] = cw.button(row, outcome.ACTIONS.get(key, key), lambda key=key: self.act(key),
                                          tone="flat")
            about = ABOUT.get(key, "do." + key)
            if about in HINTS:
                ui.tip(self.buttons[key], hint(about))
        if item.get("more"):
            self.buttons["more"] = cw.button(row, f"{len(item['more'])} more", self.toggle_more, tone="flat")
            ui.tip(self.buttons["more"], lambda _event: "" if self.listed else hint("line.more"))  # then it says Less
        if item.get("detail"):
            self.buttons["details"] = cw.button(row, "Details", self.toggle_details, tone="flat")
            ui.tip(self.buttons["details"], hint("line.details"))
        if len(self.buttons) == 1:
            row.pack_forget()

    def _can(self, key):
        if key in self.local:
            return True
        if key in PANELS:
            return self.panels
        if key == "log":
            return callable(getattr(getattr(getattr(self.ws.bar, "service", None), "app", None), "open_log_folder",
                                    None))
        if key == "bring":
            return callable(getattr(getattr(self.ws.bar, "service", None), "bring_back", None))
        if key == "better":
            return True
        if key == "outline":
            return callable(getattr(self.ws, "invoke", None))
        if key == "unmask":
            return callable(getattr(getattr(getattr(self.ws.bar, "service", None), "client", None), "run", None))
        return False

    def _away(self):
        """Whether the tool's computer does not answer now: a run would only be refused."""
        from . import canvas_engine  # its cards show this line too: imported here, not at the top

        try:
            return canvas_engine.unavailable(self.ws.bar)
        except Exception:  # noqa: BLE001 - a double without a computer
            return False

    def act(self, key):
        if key == "again" and self._away():
            from . import canvas_engine

            canvas_engine.connect_again(self.ws)
        elif key in self.local:
            self.local[key]()
        elif key in PANELS:
            self.ws.panel(PANELS[key])
        elif key == "log":
            self.ws.bar.service.app.open_log_folder()
        elif key == "bring":
            from . import canvas_results  # it shows this line too: imported here, not at the top

            canvas_results.bring_back(self.ws)
        elif key == "better":
            from . import canvas_start  # it stands on the cards, which show this line

            canvas_start.get_better(self.ws)
            self.close()
        elif key == "outline":
            self.ws.invoke("outline", None, None)
        elif key == "unmask":
            quick_mask.leave(self.ws)

    def close(self):
        if self.on_close is not None:
            self.on_close()
        else:
            self.ws.dismiss()

    def toggle_details(self):
        self.open = not self.open
        button = self.buttons.get("details")
        if self.open:
            detail = (self.told or {}).get("detail", "")
            lines = max(1, min(DETAIL_LINES, len(detail.splitlines()) or 1))
            area = cw.frame(self.frame, pady=(2, 0))
            box = tk.Text(area, height=lines, width=1, wrap="word", bg=cw.FIELD, fg=cw.TEXT, bd=0,
                          highlightthickness=0, font=ui.fonts(area).small, padx=px(6), pady=px(4))
            box.insert("1.0", detail)
            box.configure(state="disabled")  # read-only, still selectable
            box.pack(side="left", fill="x", expand=True)
            copy = cw.button(area, "Copy", self.copy, tone="flat", side="right")
            ui.tip(copy, hint("line.copy"))
            self.details = area
            if button is not None:
                button.configure(text="Hide details")
        else:
            if self.details is not None:
                self.details.destroy()
            self.details = None
            if button is not None:
                button.configure(text="Details")
        self._resized()

    def _resized(self):
        if hasattr(self.ws, "last_layout"):
            self.ws.last_layout = None
        sync = getattr(self.ws, "sync", None)
        if callable(sync):
            sync()

    def copy(self):
        detail = (self.told or {}).get("detail", "")
        self.frame.clipboard_clear()
        self.frame.clipboard_append(detail)

    def toggle_more(self):
        self.listed = not self.listed
        button = self.buttons.get("more")
        more = (self.told or {}).get("more", ())
        if self.listed:
            area = cw.frame(self.frame, pady=(2, 0))
            for text, level in more:
                color = cw.WARN if level in ("fail", "warn") else cw.TEXT if level == "done" else cw.DIM
                cw.label(cw.frame(area), text, color=color, small=True).configure(
                    wraplength=self._width(), justify="left")
            self.listing = area
            if button is not None:
                button.configure(text="Less")
        else:
            if self.listing is not None:
                self.listing.destroy()
            self.listing = None
            if button is not None:
                button.configure(text=f"{len(more)} more")
        self._resized()


def dock(card):
    """``panel:said``: the Remove bar's line, in a small panel just above the bar (Workspace._surfaces)."""
    from . import canvas_select_bar  # its bar shows this line too: imported here, not at the top

    ws = card.ws
    pad = cw.frame(card.body, padx=8, pady=6)
    line = Line(pad, ws, local={"again": lambda: canvas_select_bar.try_again(ws) or ws.invoke("go", None, None),
                                canvas_select_bar.CANCEL: ws.escape}, pack={"fill": "x"})
    card.line = line

    def refresh():
        line.wrap = px(SMALL_BAR) if getattr(ws, "compact", False) else None
        line.show(here(ws))

    refresh()
    return refresh
