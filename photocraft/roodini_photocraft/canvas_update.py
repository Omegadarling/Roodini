# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The card "Update" (Settings > Updates): the newer version there is and what is new in it, the one click that puts it in
place, and whether Roodini looks for new ones by itself. What it does is in updates.py; here are the words and the buttons.

The card opens by itself once for each new version, when nothing else is open and nobody is typing."""

import time
import tkinter as tk

from . import __version__, ui, updates
from . import canvas_widgets as cw
from .howto import hint
from .scale import px

TITLE = "Update"
ROW, ROW_NEW = "Updates", "Update to {newest}"  # Settings and Help lead here
HAVE = "This is Roodini {version}."
CURRENT = "This is Roodini {version}, the newest version."
HERE = "There is a newer Roodini: {newest}. You have {version}."
STAYS_OPEN = "Roodini closes for a few seconds. PhotoCraft and your pictures stay open."
AT_THE_END = "It is installed when you close PhotoCraft. You can also do it now."
GO, LATER, LOOK, STOP = "Update now", "Later", "Look for a new version", "Stop"
LOOKING, LOADING, TRYING = "Looking for a new version…", "Downloading Roodini {newest}…", "Trying it on this computer…"
MEGABYTES = "{done:.1f} of {size:.1f} MB"
CLOSING = "Roodini closes now, and is back in a few seconds."
NOT_INSTALLED = "This copy was not put here by Roodini's installer, so it cannot update itself."
FAILED = "The update to {to} did not work, so you still have {version}. {why}"
BACK_FAILED = "Going back did not work, so you still have {version}. {why}"
ASK_DAILY = "Look for new versions once a day"
BY_ITSELF = "Install them when I close PhotoCraft, without asking"
WIDTH = 330  # design pixels
FIRST_MS, AGAIN_MS = 5000, 3000  # after the bars appear, when nothing else is open; then every few seconds
DRAFTS = "draftsForUpdate"  # bar.json: what stands in the prompt boxes when Roodini closes for its update
VIEWS = "viewsForUpdate"  # and how the photos lie that have made room for the toolbar (make_room)
DRAFTS_LAST = 600.0  # seconds


def _line(parent, text, *, color=cw.TEXT, small=False, pady=(0, 3)):
    label = cw.label(cw.frame(parent, pady=pady), text, color=color, small=small)
    label.configure(wraplength=px(WIDTH), justify="left")
    return label


def updates_of(bar):
    found = getattr(bar.service, "updates", None)
    return found if isinstance(found, updates.Updates) else None


def row_words(bar) -> tuple[str, bool]:
    """(what the way to this card is called now, whether there is something new behind it)."""
    mine = updates_of(bar)
    found = mine.newest if mine is not None and mine.where is not None else None
    return (ROW_NEW.format(newest=found.version), True) if found is not None else (ROW, False)


def not_now(ws) -> str:
    """Why Roodini cannot close for its update at this moment, or ""."""
    from . import part_wait  # it asks the start card, which asks this module

    return updates.not_now(ws.bar.service) or (updates.JOB_FIRST if ws.pending else updates.WAITS_FIRST if part_wait.waits(ws) else "")


def leave(ws) -> bool:
    """Everything is ready: this Roodini closes, and the new one opens."""
    why = not_now(ws)
    if why:
        ws.notice(why)
        return False
    if not updates_of(ws.bar).leave():
        return False
    ws._good_news(CLOSING)
    return True


def on_leave(ws) -> None:
    """From Bar.run, before the toolbars go."""
    if not getattr(getattr(ws.bar.service, "updates", None), "leaving", ""):
        return
    texts = {name: draft.get() for name, draft in ws.drafts.items() if draft.get().strip()}
    if texts:
        ws.bar.prefs[DRAFTS] = {"at": time.time(), "texts": texts}
    views = ws.room.to_hand_over() if ws.room is not None else {}
    if views:
        ws.bar.prefs[VIEWS] = {"at": time.time(), **views}
    if texts or views:
        ws.bar._save_prefs()


def bring_drafts_back(ws) -> None:
    kept = ws.bar.prefs.pop(DRAFTS, None)
    if not isinstance(kept, dict):
        return
    ws.bar._save_prefs()
    at, texts = kept.get("at"), kept.get("texts")
    if isinstance(at, (int, float)) and 0 <= time.time() - at < DRAFTS_LAST and isinstance(texts, dict):
        for name, draft in ws.drafts.items():
            if isinstance(texts.get(name), str) and not draft.get().strip():
                draft.set(texts[name])


def bring_views_back(ws) -> None:
    """PhotoCraft has stayed open, and its photos lie as the Roodini before the update has set them: they get their size back when this
    one is hidden."""
    kept = ws.bar.prefs.pop(VIEWS, None)
    if not isinstance(kept, dict):
        return
    ws.bar._save_prefs()
    at = kept.get("at")
    if ws.room is not None and isinstance(at, (int, float)) and 0 <= time.time() - at < DRAFTS_LAST:
        ws.room.take_over(kept)


def build(card):
    bar, ws = card.bar, card.ws
    mine = updates_of(bar)
    cw.header(card, TITLE)
    area = cw.frame(card.body, padx=12, pady=(4, 10))
    if mine is None or mine.where is None:
        _line(area, HAVE.format(version=__version__))
        _line(area, NOT_INSTALLED, color=cw.DIM, small=True)
        return None
    top, live = cw.frame(area), {}

    def go():
        why = not_now(ws)
        if why:
            ws.notice(why)
        elif not (mine.phase == "ready" and mine.is_sure() and leave(ws)):
            mine.get(then=lambda: bar.call_soon(leave, ws))
            refresh()

    def later():
        mine.told(mine.newest.version)
        card.close()

    def look():
        mine.look()
        refresh()

    def stop():
        mine.stop()
        refresh()

    def draw(st):
        for child in top.winfo_children():
            child.destroy()
        live.clear()
        words = {"version": __version__, "newest": st["newest"]}
        last = st["last"]
        if last.get("ok") is False and last.get("from") == __version__:
            told = BACK_FAILED if last.get("what") == "back" else FAILED
            _line(top, told.format(to=last.get("to", ""), why=last.get("why", ""), **words), color=cw.WARN, pady=(0, 6))
        if st["newest"]:
            _line(top, HERE.format(**words)).configure(font=ui.fonts(top).bold)
            for text in st["news"]:
                _line(top, "•  " + text)
        elif st["phase"] == "looking":
            _line(top, LOOKING, color=cw.DIM)
        else:
            _line(top, (CURRENT if st["current"] else HAVE).format(**words))
        if st["why"]:
            _line(top, st["why"], color=cw.WARN, pady=(2, 3))
        if st["phase"] in ("loading", "trying"):
            _line(top, TRYING if st["phase"] == "trying" else LOADING.format(**words), color=cw.DIM, small=True, pady=(6, 3))
            live["bar"] = ui.Progress(cw.frame(top, pady=(2, 2)), px(WIDTH), cw.BG)
            live["bar"].pack(anchor="w")
            live["line"] = _line(top, "", color=cw.DIM, small=True)
        buttons = cw.frame(top, pady=(6, 0))
        if st["phase"] == "loading":
            ui.tip(cw.button(buttons, STOP, stop), hint("update.stop"))
        elif st["phase"] in ("looking", "trying"):
            pass  # there is nothing to press for a moment
        elif st["newest"]:
            ui.tip(cw.button(buttons, GO, go, tone="go"), hint("update.go"))
            ui.tip(cw.button(buttons, LATER, later, tone="flat"), hint("update.later"))
            _line(top, AT_THE_END if st["atEnd"] else STAYS_OPEN, color=cw.DIM, small=True, pady=(4, 0))
        else:
            ui.tip(cw.button(buttons, LOOK, look), hint("update.look"))
        mine.seen()

    def refresh():
        st = mine.state()
        for box, chosen in ((daily, st["look"]), (by_itself, st["auto"])):  # chosen on the page in the browser, perhaps
            if box.get() != chosen:
                box.set(chosen)
        key = tuple(str(st[name]) for name in ("newest", "news", "phase", "why", "atEnd", "current", "last"))
        if live.get("key") != key:
            draw(st)
            live["key"] = key
        if "bar" in live:
            live["bar"].set(st["done"] / st["size"] if st["size"] and st["phase"] == "loading" else float(st["phase"] == "trying"))
            text = st["waits"] and st["waits"] + ". It goes on by itself."
            if not text and st["size"] and st["phase"] == "loading":
                text = MEGABYTES.format(done=st["done"] / 1e6, size=st["size"] / 1e6)
            if live["line"].cget("text") != text:
                live["line"].configure(text=text)

    def daily_changed():
        mine.choose(look=daily.get())
        refresh()

    def by_itself_changed():
        mine.choose(auto=by_itself.get())
        refresh()

    cw.line(area)
    daily, by_itself = tk.BooleanVar(area, mine.looks), tk.BooleanVar(area, mine.by_itself)
    ui.tip(cw.check(cw.frame(area), ASK_DAILY, daily, daily_changed), hint("update.daily"))
    ui.tip(cw.check(cw.frame(area), BY_ITSELF, by_itself, by_itself_changed), hint("update.by_itself"))
    card.go, card.look, card.later, card.choices = go, look, later, (daily, by_itself)  # for tests
    refresh()
    return refresh


# by itself ------------------------------------------------------------------------------------------------------------


def on_open(ws) -> None:
    """From Workspace.open, once per run: what was typed before an update comes back, and from now on the card opens by itself
    when there is something to tell."""
    if getattr(ws, "updates_planned", False):
        return
    ws.updates_planned = True
    try:
        bring_drafts_back(ws)
        bring_views_back(ws)
        ws.bar.root.after(FIRST_MS, lambda: tell(ws))
    except Exception as err:  # noqa: BLE001 - never stop the bars for this
        print("updates:", err)


def tell(ws) -> bool:
    """Open the card when there is a new version nobody has seen it for, or the last update did not work. Asks again a little
    later in any case. True when it opened now."""
    bar, opened = ws.bar, False
    mine = updates_of(bar)
    if mine is None or mine.where is None:
        return False
    if (mine.tells or mine.has_failed()) and _quiet(ws):
        ws.panel("update")
        opened = ws.side_key == "update"
    bar.root.after(AGAIN_MS, lambda: tell(ws))
    return opened


def _quiet(ws) -> bool:
    """Nothing else is open, no job runs, and nobody is typing."""
    bar = ws.bar
    if not ws.active or bar.gui_hidden or ws.side is not None or ws._job_view(bar.service.state.snapshot()) is not None:
        return False
    try:
        typing = bar.root.focus_get()
    except (KeyError, tk.TclError):  # a menu has the keyboard
        return False
    return typing is None or typing.winfo_class() not in ("Entry", "Text", "Spinbox")
