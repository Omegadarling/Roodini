# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Select's "What now?": what can be done with the thing that is selected, in one menu, for somebody who has just
picked it and sees no way on. It is on the slim bar and on Select's card, and only while something is selected.

The rows depend on what is selected: a thing, the picture around one, or all of it. Where nobody can tell the first two
apart (sides.background) they speak of "what is selected", which is right both ways.

Remove it and Change it go on in Roodini's own tools. The others are picks that ask no model (``cut_out``): they go in
line with the picks, and the bar's line says what became of them, with Undo."""

from __future__ import annotations

import tkinter as tk

from . import canvas_cloud, quick_mask, ui
from . import canvas_widgets as cw
from .howto import hint
from .pick_queue import Pick
from .scale import px
from .selection import NOTHING_YET
from .selection_advice import all_selected

TITLE = "What now?"
# The rows of the menu: what they say, and what they do; None draws a line between them.
ROWS = (("Remove it", "remove"), ("Change it…", "fill"), None,
        ("Cut it out, with no background", "cut"), ("Cut it out, on a white background", "white"), None,
        ("Select everything else instead", "rest"))
# The same where the picture around something is selected ("the background", or everything else). "Remove background" is
# what other programs call the second one.
BACKGROUND = (("Change the background…", "fill"), ("Take the background away", "bare"),
              ("Make the background white", "blank"), None, ("Select the thing itself instead", "rest"))
EITHER = (("Change it…", "fill"), ("Remove it, and fill the gap", "remove"), None,
          ("Keep only what is selected", "cut"), ("Keep only what is selected, on white", "white"),
          ("Take what is selected away", "bare"), ("Make what is selected white", "blank"), None,
          ("Select everything else instead", "rest"))
ALL = (("Change the whole photo…", "fill"),)  # there is nothing beside it: nothing to cut out, and nothing else to select
WAIT = "Wait until the object is selected."


def choose(ws, what) -> None:
    """A row of the menu was chosen."""
    if what == "fill":
        ws.open_tool("fill")
    elif what == "remove":
        # What is paid for, or may be with Automatic, starts from the Remove bar, which says first who gets the picture.
        if ws.open_tool("remove") and not canvas_cloud.manual(ws.bar._model()):
            ws._remove_picked(free=True)
    elif ws._mask_ready():  # else the Refine card asks first what becomes of the changes in it
        ws.picks.add(Pick(what))
        ws.sync()


def show(ws, button) -> None:
    menu = tk.Menu(button, tearoff=False, background=cw.BG, foreground=cw.TEXT, font=ws.bar.fonts.body,
                   activebackground=cw.ACTIVE, activeforeground=cw.MINT)

    def run(what):
        # Windows can bring the answer after the menu has gone: look again whether it can be done now.
        why = why_not(ws, ws.bar.watcher.snapshot())
        ws.notice(why) if why else choose(ws, what)

    for row in rows(ws, ws.bar.watcher.snapshot()):
        if row is None:
            menu.add_separator()
        else:
            menu.add_command(label=row[0], command=lambda what=row[1]: run(what))
    button.menu = menu  # the newest one, for tests
    cw.popup(button, menu)


def rows(ws, pc):
    """The rows that suit what is selected."""
    from . import canvas_select_bar  # it has this button: imported here, not at the top

    if all_selected(getattr(ws.bar.service, "bridge", None), pc):
        return ALL
    return {True: BACKGROUND, False: ROWS, None: EITHER}[canvas_select_bar.background(ws, pc)]


def why_not(ws, pc) -> str:
    """Why nothing can be done with the selection now, or ""."""
    from . import canvas_select_bar  # it has this button: imported here, not at the top

    if getattr(getattr(ws, "picks", None), "busy", False) is True:
        return WAIT
    return (canvas_select_bar.blocked(ws, pc) or quick_mask.reason(pc)
            or (canvas_select_bar.TRANSFORMING if canvas_select_bar.transforming(ws, pc) else "")
            or ("" if pc.get("selection") else NOTHING_YET))


def add(card, row, **pack):
    """The button in ``row``, which is as high with it as without. Returns its refresh: it takes PhotoCraft's last look,
    and whether there is room for the button."""
    ws = card.ws
    small = pack.get("side") == "left"  # on the small bar, among the other buttons
    button = cw.button(row, TITLE if small else TITLE + "   ▾", lambda: show(ws, button), tone="go", **pack)
    button.configure(pady=px(3), **({"padx": px(7)} if small else {}))
    ui.tip(button, hint("select.next"))
    place = button.pack_info()
    if small:
        button.lower()  # Tab goes from left to right
    cw.frame(row, side="right", fill="none").configure(width=1, height=button.winfo_reqheight())
    button.pack_forget()

    def refresh(pc, room=True):
        on = bool(room and pc.get("selection"))
        if on != bool(button.winfo_manager()):
            if on:
                button.pack(**place)
            else:
                button.pack_forget()
        if on:
            why = why_not(ws, pc)
            cw.enable(button, not why, why, ws.notice)

    refresh.button = button
    return refresh
