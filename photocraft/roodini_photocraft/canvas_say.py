# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The line a finished job leaves on its tool's card: what happened, in plain words, until the artist closes it
or runs anything again.

A failure is amber with the buttons that help (outcome.ACTIONS) and its technical text under Details. Notes about
a result are ordered by what matters most (which, warn, done, info), one shown and the rest under "N more notes". The Remove bar
has no card of its own, so its line is a small panel docked just above it (``dock``), and the bar stays usable.
"""

from __future__ import annotations

import tkinter as tk
from pathlib import PurePath

from . import canvas_hold, cast, outcome, quick_mask, ui
from . import canvas_widgets as cw
from .changed_place import ANEW
from .howto import HINTS, hint
from .scale import px
from .setup_words import BETTER

LEVELS = ("fail", "which", "warn", "done", "info")  # "which": which result is which, what was left alone, made without AI
SMALL_BAR = 314  # the text of a line over the small Remove bar, in design pixels: the line is no wider than the bar
ABOUT = {"undo": "select.undo", "beside": "select.both", "parts": "select.parts", "rect": "select.rect", "reflection": "do.shadow", "both": "do.shadow", "plain": "edit.plain"}  # an action's hint. The others have one called "do." + key
# Actions that open a panel: the results card cannot open one while its results wait (Workspace.panel).
PANELS = {"computer": "engine", "setup": "local_engine", "models": "models", "cloud": "cloud"}
DETAIL_LINES = 6
EVERY = "every tool"  # the tool of a line that is about the picture: it stays while the tools change, and goes with the picture
BRIGHT = ("save", "folder", "next")  # what the line is there for: a button that looks like one
POINTED = ("person", "all", "else", "plain")  # what Edit's "Point at it" is about (point_at)
BRINGS = ("bring", "other", "others")
# In the row of the line about the picture (``Line._build_row``), where the whole words leave the sentence too little room.
SHORT = {"other": "Bring back", "others": "Bring back", "tour": "Other tools"}
ROW_LINES, ROW_LEAST = 3, 120  # so many lines beside the buttons are no taller than they are; so wide at least (design pixels)


def ordered(notes):
    """Notes as (text, level) pairs, the most important first (``LEVELS``); in order within each."""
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


def more_notes(n):
    return f"{n} more note{'' if n == 1 else 's'}"


def answers(text, layers=()):
    """The buttons of a note under the results: Get it, where one more part of the AI does better (Service._better_part), Point
    at it, where all of the photo was painted anew though only one thing in it may have been meant, Mark them, where
    the results of a removal have something new in them (Service._without_newcomers), and Keep its shadow under what says that it
    went too (``cast.notice``), until one of the results ``layers`` has it."""
    from . import gray_strip  # it speaks through this line: imported here, not at the top

    if text == ANEW:
        return ("point",)
    if text == gray_strip.OVER:
        return (gray_strip.ACTION,)
    if text.startswith((outcome.SOMETHING_NEW, outcome.MAYBE_NEW)):
        return ("mark",)
    if text.startswith(BETTER[0].partition("{")[0]):
        return ("better",)
    along = cast.along(layers)
    return (cast.keeps(along),) if along and text == cast.notice(along) else ()


def pictures(ws):
    """The newest line about a picture (EVERY), also where a tool's own line lies over it (Workspace.told); None where there is none."""
    found = getattr(ws, "about", None) or getattr(ws, "told", None)
    return found if isinstance(found, dict) and found.get("tool") == EVERY else None


def offers_back(told) -> bool:
    """Whether ``told`` offers the results that a Keep or a Discard has taken out."""
    return bool(set((told or {}).get("actions", ())) & set(BRINGS))


def waits_for_its_picture(ws, told) -> bool:
    """Whether a tool's line ``told`` offers something that belongs to another picture than the one in front. It is there again when
    that is. One that says what went wrong there is no offer. The service knows into which picture the results can come back; where it
    has none, the name must do, and a picture that PhotoCraft has saved has the name of its new file."""
    document = told.get("document")
    if not document or not offers_back(told):
        return False
    from .canvas_save import _here  # it speaks through these lines: imported here, not at the top

    anywhere = getattr(ws.bar.service, "aside_anywhere", None)
    if callable(anywhere) and anywhere() is True:  # with another picture open nothing offered the foxes that were discarded
        return False
    here, count = _here(ws), getattr(ws.bar.service, "aside_count", None)
    if here is not None and callable(count) and type(count()) is int and count():
        return not count(here)
    pc = ws.bar.watcher.snapshot()
    front = (pc.get("document") or {}).get("name")
    if not front or front == document:
        return False
    there = {tab.get("name") for tab in pc.get("tabs") or ()}
    return document in there or PurePath(front).stem != PurePath(document).stem


def here(ws):
    """``ws.told_here()``, or None for a workspace without lines (test doubles)."""
    found = getattr(ws, "told_here", None)
    item = found() if callable(found) else None
    return item if isinstance(item, dict) else None


def _wrapped(text, font, width) -> list[str]:
    """``text`` in lines of ``width`` pixels, as a label breaks it."""
    lines = [""]
    for word in text.split():
        longer = f"{lines[-1]} {word}".strip()
        if lines[-1] and font.measure(longer) > width:
            lines.append(word)
        else:
            lines[-1] = longer
    return lines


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
        card = getattr(parent.winfo_toplevel(), "roodini_card", None)
        if card is not None:
            card.line = self  # canvas_keys looks for Save on it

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
        if item.get("document") and front is not None and front != item["document"] and not item.get("plain"):
            text = f"In {item['document']}: {text}"
        return text

    def show(self, item):
        """Show ``item`` (``told``), or hide the line for None. Rebuilt only when what it says changes."""
        key = None if item is None else (item.get("text"), item.get("level"), item.get("detail"),
                                         tuple(item.get("actions", ())), tuple(item.get("more", ())),
                                         item.get("document"), self._front(), self.wrap)
        if key == self.key or self._held(item):
            return
        holding = getattr(self.ws, "holding", None)
        if item is not None and holding is not None and getattr(holding, "button", None) is self.buttons.get("hold"):
            return  # a button that is held down must not go under the hand: what is new is shown once it is let go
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

    def _held(self, item):
        """Whether its Hold for original is held down, and stays on it. Made anew the button would let go."""
        holding = getattr(self.ws, "holding", None)
        return holding is not None and holding.button is self.buttons.get("hold") and "hold" in (item or {}).get("actions", ())

    def _button(self, row, key, text, **pack):
        """The button of one action."""
        if key == "hold":
            button = cw.button(row, text, lambda: None, tone="flat", **pack)
            canvas_hold.Hold(self.ws, button)
        else:
            from . import part_wait  # it speaks through this line: imported here, not at the top

            button = cw.button(row, text, lambda: self.act(key),
                               # Start it is the one press that is all it takes.
                               tone="" if key in (*BRIGHT, "strip", "plain", *part_wait.BUTTONS[1:]) else "go" if key in ("start", part_wait.WAIT) else "flat", **pack)
        about = ABOUT.get(key, "do.bring" if key in BRINGS else "do." + key)
        if about in HINTS:
            ui.tip(button, hint(about))
        self.buttons[key] = button
        return button

    def _close_button(self, parent):
        close = cw.button(parent, "", self.close, icon="close", tone="flat", side="right")
        ui.tip(close, hint("line.close"))
        self.buttons["close"] = close
        return close

    def _build_row(self, item):
        """The line about the picture, after a Keep, a cut-out or a save, which stays while one goes on: the sentence, its
        buttons and the × in one row, so that the card does not grow over the photo. On small bars the buttons go below."""
        words, color = self._words(item), cw.TEXT if item.get("level") == "done" else cw.DIM
        actions = sorted((key for key in item.get("actions", ()) if self._can(key) or (key == "undo" and item.get("cut"))), key=list(outcome.ACTIONS).index)
        total = self.wrap + px(50) if self.wrap else (getattr(self.ws, "work_wide", 0) or px(666)) - px(36)
        top = cw.frame(self.frame)
        self.text = cw.label(top, words, color=color, small=True)
        self.text.configure(justify="left")
        close = self._close_button(top)
        row = cw.frame(top, side="right", fill=None, padx=(6, 0))
        made = [self._button(row, key, outcome.ACTIONS[key]) for key in actions]
        font, left = ui.fonts(self.frame).small, total - close.winfo_reqwidth() - px(14)
        wides = [button.winfo_reqwidth() + 2 * px(3) for button in made]

        def room():
            return left - sum(button.winfo_reqwidth() + 2 * px(3) for button in made)

        def lines(wide):
            return len(_wrapped(words, font, wide)) if wide >= px(ROW_LEAST) else 99

        high = font.metrics("linespace")
        below = lines(left) + (max((button.winfo_reqheight() for button in made), default=0) + px(2)) / high
        if lines(room()) > ROW_LINES:
            for key, button in zip(actions, made, strict=True):
                button.configure(text=SHORT.get(key, outcome.ACTIONS[key]))
        if made and lines(room()) <= max(ROW_LINES, below):  # no taller than with the buttons under it
            wide = room()
            while wide > px(ROW_LEAST) and lines(wide - px(6)) == lines(room()):
                wide -= px(6)  # its lines about as long as each other, not one word alone on the last
            self.text.configure(wraplength=wide)
            for widget in (self.text, *made, close):
                widget.lift()  # Tab goes from left to right
            return
        for key, button in zip(actions, made, strict=True):
            button.configure(text=SHORT.get(key, outcome.ACTIONS[key]))
        # Under it, with the short words where those save a row: in a small window each row of large letters counts.
        shorts, words = [button.winfo_reqwidth() + 2 * px(3) for button in made], outcome.ACTIONS
        if sum(wides) > total >= sum(shorts):
            wides, words = shorts, {**outcome.ACTIONS, **SHORT}
        row.destroy()
        self.text.configure(wraplength=left)
        used, row = total, None
        for key, wide in zip(actions, wides, strict=True):
            if row is None or used + wide > total:
                row, used = cw.frame(self.frame, pady=(2, 0)), 0
            self._button(row, key, words[key])
            used += wide

    def _build(self, item):
        if item.get("tool") == EVERY:
            self._build_row(item)
            return
        level = item.get("level", "info")
        amber = level in ("fail", "warn")
        color = cw.WARN if amber else cw.TEXT if level in ("which", "done") else cw.DIM
        top = cw.frame(self.frame)
        if amber:
            picture = ui.icon("warn", cw.WARN, px(14), cw.BG)
            mark = tk.Label(top, image=picture, bg=cw.BG, bd=0)
            mark.picture = picture  # Tk keeps no reference of its own
            mark.pack(side="left", anchor="n", padx=px((3, 4)), pady=px(2))
        self.text = cw.label(top, self._words(item), color=color, small=True)
        self.text.configure(wraplength=self._width(), justify="left")
        self._close_button(top)
        actions = [key for key in item.get("actions", ()) if self._can(key)]
        # Undo alone stands in the row of its sentence: the card does not grow over the photo for it.
        row = cw.frame(top, side="right", fill=None, padx=(6, 0)) if actions == ["undo"] else cw.frame(self.frame, pady=(2, 0))
        for key in sorted(actions, key=lambda k: list(outcome.ACTIONS).index(k) if k in outcome.ACTIONS else 99):
            self._button(row, key, outcome.ACTIONS.get(key, key))
        if item.get("more"):
            self.buttons["more"] = cw.button(row, more_notes(len(item["more"])), self.toggle_more, tone="flat")
            ui.tip(self.buttons["more"], lambda _event: "" if self.listed else hint("line.more"))  # then it says Less
        if item.get("detail"):
            self.buttons["details"] = cw.button(row, "Details", self.toggle_details, tone="flat")
            ui.tip(self.buttons["details"], hint("line.details"))
        if len(self.buttons) == 1:
            row.pack_forget()

    def _can(self, key):
        from . import part_wait  # as above

        if key in self.local or key in part_wait.BUTTONS:
            return True
        if key in PANELS:
            return self.panels
        if key == "log":
            return callable(getattr(getattr(getattr(self.ws.bar, "service", None), "app", None), "open_log_folder",
                                    None))
        if key == "point":
            return False  # only under the results, whose card does it
        if key in BRINGS:
            return callable(getattr(getattr(self.ws.bar, "service", None), "bring_back", None))
        if key == "hold":
            return getattr(getattr(self.ws.bar, "service", None), "look_back", None) is not None
        if key in ("better", "folder", "tour", "start", "strip", "soft", *POINTED):
            return True
        if key == "next":
            return callable(getattr(getattr(getattr(self.ws.bar, "service", None), "bridge", None), "open_photo", None))
        if key == "save":
            return self.panels and callable(getattr(getattr(self.ws.bar, "service", None), "read_picture", None))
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
        from . import part_wait  # as above

        if key in part_wait.BUTTONS:
            part_wait.act(self.ws, key)
        elif key == "again" and self._away():
            from . import canvas_engine

            canvas_engine.connect_again(self.ws)
        elif key in self.local:
            self.local[key]()
        elif key in PANELS:
            self.ws.panel(PANELS[key])
        elif key == "log":
            self.ws.bar.service.app.open_log_folder()
        elif key in BRINGS:
            from . import canvas_results  # it shows this line too: imported here, not at the top

            canvas_results.bring_back(self.ws)
        elif key == "better":
            from . import canvas_start  # it stands on the cards, which show this line

            canvas_start.get_better(self.ws)
            self.close()
        elif key == "next":
            from . import next_photo  # as above

            next_photo.ask(self.ws, self.told, self.frame.winfo_toplevel())
        elif key in BRIGHT:
            from . import canvas_save  # it speaks through this line: imported here, not at the top

            canvas_save.open_card(self.ws) if key == "save" else canvas_save.show_folder(self.ws)
        elif key in POINTED:
            from . import point_at  # as above

            point_at.act(self.ws, key)
        elif key == "tour":
            from . import guide_card  # it stands beside the cards that show this line

            self.close()
            guide_card.tour(self.ws)
        elif key == "start":
            from . import canvas_start  # as above

            self.close()
            canvas_start.start_engine(self.ws)
        elif key == "strip":
            from . import gray_strip  # it speaks through this line

            gray_strip.hide(self.ws)
        elif key == "soft":
            from .canvas_select_bar import soft_shadow  # as above

            soft_shadow(self.ws)
        elif key == "undo":  # a cut-out
            from .canvas_select_bar import take_back  # as above

            take_back(self.ws)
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
                color = cw.WARN if level in ("fail", "warn") else cw.TEXT if level in ("which", "done") else cw.DIM
                cw.label(cw.frame(area), text, color=color, small=True).configure(
                    wraplength=self._width(), justify="left")
                for key in answers(text, getattr(self.ws.bar.service, "layers", None) or ()):
                    if self._can(key) and key not in self.buttons:
                        offer = cw.button(cw.frame(area), outcome.ACTIONS[key], lambda key=key: self.act(key), tone="flat")
                        ui.tip(offer, hint(ABOUT.get(key, "do." + key)))
            self.listing = area
            if button is not None:
                button.configure(text="Less")
        else:
            if self.listing is not None:
                self.listing.destroy()
            self.listing = None
            if button is not None:
                button.configure(text=more_notes(len(more)))
        self._resized()


def dock(card):
    """``panel:said``: the Remove bar's line, in a small panel just above the bar (Workspace._surfaces)."""
    from . import canvas_select_bar  # its bar shows this line too: imported here, not at the top

    ws = card.ws
    pad = cw.frame(card.body, padx=8, pady=6)
    line = Line(pad, ws, local={"again": lambda: canvas_select_bar.try_again(ws) or ws.invoke("go", None, None),
                                canvas_select_bar.CANCEL: ws.escape}, pack={"fill": "x"})

    def refresh():
        line.wrap = px(SMALL_BAR) if getattr(ws, "compact", False) else None
        line.show(here(ws))
        # Without a mouse the keyboard comes here onto what the line offers, not onto its ×, which stands first.
        card.wants = next((button for key, button in line.buttons.items() if key != "close"), None)

    refresh()
    return refresh
