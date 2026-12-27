# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 4 #31, "Help inside the app": Settings > Help and shortcuts (what each tool does, the shortcuts, where
results go, the version and Go back to the previous version), and at the first start after an update a card with
three lines of what is new (``versions.news``).

The cards are Canvas panels ("help" and "news", canvas_bar.builder). Going back itself is in versions.py."""

import sys

from . import __version__, canvas_update, ui, versions
from . import canvas_widgets as cw
from .howto import hint
from .scale import px
from .tips import TOGGLE_KEYS

HELP_TITLE = "Help and shortcuts"
OPEN_GUIDE = "Open the guide"  # guide.py, in the browser. The "?" in Settings and F1 on a hint open it too
UNDO_KEYS = "Cmd+Z" if sys.platform == "darwin" else "Ctrl+Z"
TOOLS = (
    ("Remove", "Select something and click Remove. Roodini paints in the background where it was."),
    ("Select", "Click an object, drag a box around it or type its name. Roodini selects it in PhotoCraft."),
    ("Edit", "Select an area, write what should change and press Enter."),
    ("Expand", "Makes the picture larger and paints the new area to match."),
    ("Generate", "Write what you want to see. Roodini makes a new picture, or a new layer in yours."),
)
RESULTS = ("Results come in as new layers above the layer you work on. Click a thumbnail to see one, then Keep it "
           "or Discard them all.")
SHORTCUTS = (
    (TOGGLE_KEYS, "Hide Roodini or show it again."),
    ("Enter", "Run. Shift+Enter starts a new line."),
    ("Up, Down", "Bring back your earlier prompts."),
    ("Esc", "Stop a running job, or close a card."),
    ("F1", "Open the guide at the right place, while a hint shows."),
    (UNDO_KEYS, "In PhotoCraft: brings back results you discarded. After Expand, press Bring back instead."),
)
VERSION_LINE = "Roodini for PhotoCraft {version}"
GO_BACK_PLAIN = "Go back to the previous version"
GO_BACK = GO_BACK_PLAIN + " ({version})"
NO_BACK = "No earlier version is kept on this computer."
NO_BACK_YET = NO_BACK + " After the next update there is one."  # where Roodini can update itself
CONFIRM = "Roodini starts {previous} the next time it starts. Your settings and models stay."
# Going back across the rename: the version before it keeps its own settings, as they were before this update (live,
# round 5: the 0.48 it starts reads OpenFill's folder, so what was changed in Roodini since is not there).
CONFIRM_BEFORE_RENAME = ("Roodini starts {previous} the next time it starts, with the settings it had before this "
                         "update. Your settings and models here stay as they are.")
# One installed version (updates.py): the one before the last update is kept, and takes its place again at once.
CONFIRM_NOW = ("Roodini closes for a few seconds and is {previous} again. PhotoCraft and your pictures stay open. Your settings "
               "and models stay.")
CONFIRM_GO = "Go back"
CANCEL = "Cancel"
GONE_BACK = "Close PhotoCraft and open it again to use {previous}."
STAY = "Stay on {running}"
STAYED = "Roodini stays on {running}."
NEWS_TITLE = "What's new in {version}"
NEWS_MORE = "Help and shortcuts"
NEWS_CLOSE = "Got it"
NEWS_DELAY_MS = 2500  # after the bars appear, so a first-start card of its own (the engine) goes first
NEWS_TRIES = 30       # then every NEWS_RETRY_MS while another card or a job holds the place
NEWS_RETRY_MS = 2000


def _line(parent, text, *, color=cw.TEXT, small=False, width=330, pady=(0, 3)):
    label = cw.label(cw.frame(parent, pady=pady), text, color=color, small=small)
    label.configure(wraplength=px(width), justify="left")
    return label


def build(card):
    """Settings > Help and shortcuts."""
    cw.header(card, HELP_TITLE)
    area = cw.frame(card.body, padx=12, pady=(4, 10))
    guide = cw.button(cw.frame(area, pady=(2, 8)), OPEN_GUIDE, lambda: card.bar.open_guide(), tone="active",
                      fill="x", expand=True)
    ui.tip(guide, hint("settings.guide"))
    for name, words in TOOLS:
        row = cw.frame(area, pady=(0, 3))
        cw.label(row, name, bold=True).configure(width=max(len(n) for n, _ in TOOLS) + 1, anchor="nw")
        cw.label(row, words).configure(wraplength=px(300), justify="left")
    _line(area, RESULTS, pady=(4, 3), width=400)
    cw.line(area)
    for keys, words in SHORTCUTS:
        row = cw.frame(area, pady=(0, 2))
        cw.label(row, keys, color=cw.MINT).configure(width=max(len(k) for k, _ in SHORTCUTS) + 1, anchor="nw")
        cw.label(row, words, small=True).configure(wraplength=px(290), justify="left")
    cw.line(area)
    row = cw.frame(area, pady=(2, 4))
    card.version_label = cw.label(row, VERSION_LINE.format(version=__version__), color=cw.DIM, small=True)
    words, is_new = canvas_update.row_words(card.bar)
    card.updates = cw.button(row, words + "   ›", lambda: card.ws.panel("update"), tone="flat", side="right")
    if is_new:
        card.updates.configure(fg=cw.MINT)
    ui.tip(card.updates, hint("settings.update"))
    card.go_back = going_back(card, cw.frame(area))


def confirm_text(where) -> str:
    """The question before going back to ``where.previous``."""
    text = CONFIRM_BEFORE_RENAME if getattr(where, "before_rename", None) is not None else CONFIRM
    return text.format(previous=where.previous)


def going_back(card, area):
    """The Go back row: a button, then the question, then what was done with Stay on <this version>. Returns a
    function that shows the current state (for tests)."""
    where = versions.layout()
    updates = canvas_update.updates_of(card.bar)
    one_before = updates.previous() if updates is not None and where is None else ""  # beside the one that is installed
    state = {"kept": versions.last_going_back(where) if where is not None and where.gone_back else None}

    def clear():
        for child in area.winfo_children():
            child.destroy()

    def offer():
        clear()
        previous = where.previous if where is not None else one_before or None
        if previous is None:
            why = NO_BACK_YET if updates is not None and updates.where is not None else NO_BACK
            b = cw.button(cw.frame(area), GO_BACK_PLAIN, lambda: None, tone="flat")
            ui.tip(b, hint("help.back"))
            cw.enable(b, False, why, card.ws.notice)
            _line(area, why, color=cw.DIM, small=True)
            return
        b = cw.button(cw.frame(area), GO_BACK.format(version=previous), ask, tone="flat")
        b.configure(anchor="w")
        ui.tip(b, hint("help.back"))

    def ask():
        clear()
        _line(area, CONFIRM_NOW.format(previous=one_before) if one_before else confirm_text(where), color=cw.WARN)
        row = cw.frame(area, pady=(4, 0))
        ui.tip(cw.button(row, CONFIRM_GO, go, tone="go"), hint("help.back"))
        cw.button(row, CANCEL, offer, tone="flat")

    def go():
        try:
            if one_before:
                why = canvas_update.not_now(card.ws)
                if why:
                    card.ws.notice(why)
                    return
                updates.go_back()
                card.ws._good_news(canvas_update.CLOSING)
                return
            state["kept"] = versions.go_back(where)
        except (OSError, ValueError) as exc:
            card.ws.notice(str(exc))
            offer()
            return
        if updates is not None:
            updates.left(where.running)
        done()

    def done():
        clear()
        _line(area, GONE_BACK.format(previous=where.previous), color=cw.MINT)
        if state["kept"] is not None:
            b = cw.button(cw.frame(area, pady=(4, 0)), STAY.format(running=where.running), stay, tone="flat")
            ui.tip(b, hint("help.stay"))

    def stay():
        nonlocal where
        try:
            versions.stay(where, state["kept"])
        except (OSError, ValueError) as exc:
            card.ws.notice(str(exc))
            return
        state["kept"] = None
        if updates is not None:
            updates.left("")
        where = versions.layout()
        card.ws._good_news(STAYED.format(running=where.running if where else __version__))
        offer()

    if where is not None and where.gone_back and where.starts == where.previous:
        done()
    else:
        offer()
    return {"offer": offer, "ask": ask, "go": go, "stay": stay}


# what is new at the first start after an update ----------------------------------------------------------------


def on_open(ws):
    """From Workspace.open: once per run, look a little later whether this start follows an update."""
    if getattr(ws, "news_planned", False):
        return
    ws.news_planned = True
    try:
        ws.bar.root.after(NEWS_DELAY_MS, lambda: show_news(ws, NEWS_TRIES))
    except Exception:  # noqa: BLE001 - never stop the bars for a news card
        pass


def show_news(ws, tries=0):
    """Open the news card if this start follows an update. While another card, a job or its results hold the place,
    try again a little later. Returns True when the card opened."""
    bar = ws.bar
    if not versions.news_due(bar.prefs):
        bar._save_prefs()
        return False
    busy = (not ws.active or bar.gui_hidden or ws.side is not None
            or ws._job_view(bar.service.state.snapshot()) is not None)
    if busy:
        if tries > 0:
            bar.root.after(NEWS_RETRY_MS, lambda: show_news(ws, tries - 1))
        return False
    lines = versions.news(versions.changelog(), __version__, bar.prefs.get(versions.SEEN))
    bar.prefs[versions.SEEN] = __version__
    bar._save_prefs()
    if not lines:
        return False
    ws.news_lines = lines
    ws.panel("news")
    return ws.side_key == "news"


def news_card(card):
    """Three lines of what is new in this version (CHANGELOG.md), with the way to Help and shortcuts."""
    cw.header(card, NEWS_TITLE.format(version=__version__))
    area = cw.frame(card.body, padx=12, pady=(4, 10))
    for text in getattr(card.ws, "news_lines", ()):
        _line(area, "•  " + text, width=380)
    row = cw.frame(area, pady=(6, 0))
    ui.tip(cw.button(row, NEWS_MORE + "   ›", lambda: card.ws.panel("help"), tone="flat"), hint("settings.help"))
    cw.button(row, NEWS_CLOSE, card.close, tone="go", side="right")
