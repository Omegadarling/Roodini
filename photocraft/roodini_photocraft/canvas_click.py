# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Select while another tool has asked for it (point_at): Remove's "or click on it", "Click one more" and "Mark them", Edit's
"Point at it". That tool stays lit in the row above, and its card has only what this needs: the words, one line, and the brush
for whoever would rather paint. Remove it stands where it stands on the Remove bar.

He had pressed "or click on it", and found himself in Select, with nine buttons he did not know and no Remove it."""

from __future__ import annotations

import contextlib
import time

from . import (
    canvas_cloud,
    canvas_say,
    canvas_select,
    canvas_select_bar,
    canvas_start,
    outcome,
    point_at,
    quick_mask,
    ui,
    whats_next,
)
from . import canvas_widgets as cw
from .canvas_strip import REMOVE_IT
from .howto import hint
from .pick_queue import Pick
from .scale import px
from .tips import NO_SELECTION

PAINT, BACK = "Paint instead", "Back to Edit"
GO, SMALL_GO = (136, 40), (111, 37)  # Remove it and the gap before it, as on the Remove bar
NO_BOX = {"remove": "Not found. Type what it is, or paint over it instead.", "fill": "Not found. Type what it is, or take the whole box."}
SHOWN = ("undo", "cancel", "rect", "unmask")  # of the buttons beside Select's line


def remove(ws) -> None:
    """Remove it: what is marked goes, and what is still looked for goes along. What is paid for, or may be, starts from the Remove bar,
    which says first who gets the picture (whats_next.choose)."""
    ws.clicked = point_at.picture(ws)
    waits = ws.picks.busy
    if not waits:
        whats_next.choose(ws, "remove")
    elif ws.open_tool("remove") and not canvas_cloud.manual(ws.bar._model()):
        ws._after_picks("remove", lambda: ws._remove_picked(free=True))


def paint(ws) -> None:
    """The brush for the tool that has asked."""
    ws.picks.cancel()
    tool = ws.serving
    if not ws.open_tool(tool) or not ws.bar.watcher.snapshot().get("documentKey"):
        return
    ws.brush_down = False
    if getattr(ws, "_brush_tool", None) != tool or tool != "remove":  # Remove has given it by itself where nothing is marked
        ws.invoke("add", None, None)


def _text(ws, now) -> str:
    """The line's words here: some of Select's own speak of buttons that are not on this card."""
    if now.text == canvas_select_bar.MISSED["box"]:
        return NO_BOX[ws.serving]
    return now.text


def build(card):
    bar, ws, tool = card.bar, card.ws, card.ws.serving
    view, small = bar.select_view_panel, canvas_select_bar._small(ws)
    memory = canvas_select_bar.seen(ws)
    area = cw.frame(card.body, padx=canvas_select_bar.EDGE, pady=canvas_select_bar.EDGE)
    inner = px(canvas_select_bar.SMALL if small else canvas_select_bar.WIDTH) - 2 * (px(canvas_select_bar.EDGE) + canvas_select_bar.BORDER)
    cw.frame(area).configure(width=inner, height=1)

    top = cw.frame(area)
    cw.label(top, "⠿", color=cw.DIM)
    entry = cw.entry(top, view.query, width=10, expand=True, fill="both", placeholder=canvas_select_bar.EXAMPLES)
    cw.prompt_tip(entry, hint("select.words"))
    # As on Select's bar: the next words take the place of those that found something, also in the next photo.
    cw.select_on_click(entry, lambda: bool(memory.found) and entry.get().strip() == memory.found)

    def find(_event=None):
        words, mode = entry.get().strip(), view.operation
        if _event is not None and not ui.enter_counts(entry):
            return "break"
        if str(search.cget("state")) == "disabled":
            ws.notice(search.why)
        elif not words:
            entry.focus_set()
        elif not canvas_select_bar._asked(ws, bar.watcher.snapshot(), mode, words):
            ws.picks.add(Pick("describe", mode, words=words))
            ws.sync()
        return "break"

    search = cw.button(top, "Find", find, padx=(3, 1), fill="y")
    ui.tip(search, hint("select.find"))
    for key in ("<Return>", "<KP_Enter>"):
        entry.bind(key, find)

    depth = None
    if tool == "fill":  # what is to be changed is often a part of something; what is to go is all of it
        def moved():
            if getattr(ws.live, "picking", False):
                ws.live.turned()
            ws.sync()

        depth = canvas_select.takes(card, area, moved, small=small, pady=(5, 0))

    def held(parent, size):
        """A place of just that size for the button that does it."""
        place = cw.frame(parent, side="right", fill="none", padx=(6, 0))
        place.configure(width=px(size[0]), height=px(size[1]))
        place.pack_propagate(False)
        return place

    row, font = cw.frame(area, pady=(8, 0)), bar.fonts.body
    high = canvas_select_bar.ROWS * font.metrics("linespace")
    row.configure(height=high)
    row.pack_propagate(False)
    below = cw.frame(area, pady=(6, 0)) if small else row
    if tool == "remove":
        go = cw.button(held(below if small else top, SMALL_GO if small else GO), REMOVE_IT, lambda: remove(ws), tone="go", icon="canvas-wand",
                       fill="both", expand=True)
        ui.tip(go, hint("remove.go"))
    else:
        go = cw.button(top, BACK, lambda: ws.open_tool("fill"), fill="y", padx=(3, 1))
        ui.tip(go, hint("mode.fill"))
    brush = cw.button(below, PAINT, lambda: paint(ws), icon="canvas-brush", side="left" if small else "right", padx=1)
    ui.tip(brush, hint("remove.brush" if tool == "remove" else "select.brush"))

    def undo():
        canvas_select_bar.take_back(ws)

    def box():
        pick = canvas_select_bar._box_looked_in(ws, time.monotonic())
        if pick is not None:
            ws.picks.cancel()
        elif memory.told is not None and memory.told.kind == "nothing":
            pick = memory.told.pick
        if pick is not None and pick.action == "box":
            ws.picks.add(Pick("rect", pick.operation, pick.target, picture=pick.picture))
        ws.sync()

    def stop():
        ws.picks.cancel()
        ws.sync()

    more = {}
    for name, command, about in (("undo", undo, "select.undo"), ("rect", box, "select.rect"), ("cancel", stop, "job.cancel"),
                                 ("unmask", lambda: quick_mask.leave(ws), "do.unmask")):
        words = canvas_select_bar.THE_BOX if name == "rect" and small else outcome.ACTIONS[name]
        more[name] = cw.button(below, words, command, side="right", padx=1)
        ui.tip(more[name], hint(about))
        more[name].pack_forget()
    text = cw.label(row, "", color=cw.TEXT, fill="both", expand=True)  # last, so that the buttons always have their room
    text.configure(justify="left")
    end = cw.frame(below, side="left") if small else text
    places = card.places = canvas_select_bar.Places(below, more)

    under = cw.frame(area, pady=(6, 0))
    first = cw.label(under, "", color=cw.TEXT)
    first.configure(justify="left", wraplength=inner - px(6))
    under.pack_forget()
    offer = canvas_start.select_offer(card, area, small=small, pady=(8, 0))

    def lacks(**how):
        memory.lacks = offer(**how)
        return memory.lacks

    said = canvas_say.Line(area, ws, local={"again": lambda: canvas_select_bar.try_again(ws)}, pack={"fill": "x", "pady": (8, 0)},
                           wrap=inner - px(60))
    shown = {"text": None, "first": "", "told": memory.told}

    def found_words():
        """The cursor is still behind the words that have just found something, and more can be looked for (with Shift in Remove)."""
        if memory.told is None or memory.told is shown["told"]:
            return
        shown["told"] = memory.told
        with contextlib.suppress(KeyError):  # a window Tk itself made has the cursor
            if memory.told.kind == "done" and memory.found and entry.get().strip() == memory.found and entry.focus_get() is entry:
                entry.selection_range(0, "end")
                entry.icursor("end")

    def refresh():
        pc, now = bar.watcher.snapshot(), time.monotonic()
        if canvas_select._say(said, lacks, canvas_say.here(ws)):
            ws.told = None
        canvas_select_bar.look(ws, pc, now)
        found_words()
        what = canvas_select_bar.say(ws, pc, now)
        # Undo is for what was picked here, not for what was marked before.
        mine = memory.pointing is None or memory.told is not memory.pointing[2] or getattr(ws, "_gathers", False)
        places.show(tuple(name for name in what.buttons if name in SHOWN and (name != "undo" or mine)), end)
        room = inner - px(12) - (0 if small else places.width() + brush.winfo_reqwidth())
        words, color = _text(ws, what), cw.WARN if what.tone == "warn" else cw.TEXT
        if (words, room, color) != shown["text"]:
            shown["text"] = words, room, color
            text.configure(text=canvas_select_bar.fit(words, font, room), fg=color)
        wait = canvas_select_bar.first_words(ws, now).replace("“Paint”", f"“{PAINT}”")
        if wait != shown["first"]:
            shown["first"] = wait
            first.configure(text=wait)
            under.pack(fill="x", pady=px((6, 0)), after=below) if wait else under.pack_forget()
        why = canvas_select_bar.blocked(ws, pc) or quick_mask.reason(pc)
        for button in (search, brush):
            cw.enable(button, not why, why, ws.notice)
        if tool == "remove":
            why = why or (canvas_select_bar.TRANSFORMING if canvas_select_bar.transforming(ws, pc) else "")
            why = why or ("" if pc.get("selection") or ws.picks.busy else NO_SELECTION)
            cw.enable(go, not why, why, ws.notice)

    card.field = None  # as on Select's bar: PhotoCraft keeps the keys until somebody writes
    card.stop, card.wants, card.numeric_fields = more["cancel"], entry, [entry]
    card.depth = depth
    refresh()
    return refresh
