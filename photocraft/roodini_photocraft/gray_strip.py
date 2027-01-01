# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""PhotoCraft's own small strip (its Contextual Task Bar: "Deselect" and some signs) hangs under what is marked, so after a
stroke of the brush it comes to lie on what somebody wants to paint next. People pull it away, and it is back after the
next stroke. No command moves it, but PhotoCraft can hide it. That is said once, beside the bar, with a button that does it,
and never again once the line was closed or the strip is hidden."""

from __future__ import annotations

import threading

from . import canvas_actions, canvas_say, guide_card
from .control import ControlError
from .first_lesson import is_sample
from .setup_words import OWN_FIRST, SHADOW_FIRST
from .strokes import STEP

OVER = "PhotoCraft's gray strip lies on your photo."
ACTION = "strip"  # outcome.ACTIONS: Hide it
HIDDEN = "It is hidden. To bring it back: PhotoCraft's Window menu, Contextual Task Bar."
NOT_HIDDEN = "PhotoCraft did not hide it. Click the three dots on the strip, then Hide bar."
MENU = "window.panel.contextualTaskBar"
MOSTLY = 2 / 3  # so much of it has to lie on the photo. After a stroke low down most of it hangs below, in nobody's way
KNOWN = "canvasStripKnown"  # bar.json: the line was closed, or followed


def look(ws, pc, idle) -> None:
    """At every layout. ``idle``: nothing runs, and no results wait."""
    told, bar = ws.told or {}, ws.bar
    chrome = pc.get("chrome") or {}
    if told.get("text") == OVER:
        hidden = chrome.get("strip") is False and not chrome.get("holes")  # by the way PhotoCraft has for it
        if hidden:
            known(ws)
        if hidden or not pc.get("selection"):  # with nothing marked it hangs under the photo again
            ws.told = ws.last_layout = None
        return
    if getattr(ws, "_strip_said", False) or bar.prefs.get(KNOWN) or not idle or not _painting(ws, pc):
        return
    said = canvas_say.here(ws)  # not a line that waits for another picture or tool
    if (said and said.get("text") not in (OWN_FIRST, SHADOW_FIRST)) or bar.tether.down(1) is True:
        return  # somebody else has something to say; the first words have been followed by now
    if guide_card.leads(ws) or is_sample(pc.get("document")):  # it is said once, and there they paint nothing else
        return
    if _on_the_photo(ws, pc):
        ws._strip_said = True
        ws.told = canvas_say.told(OVER, actions=(ACTION,), tool=ws.mode)
        ws.last_layout = None


def over_results(ws, batch) -> bool:
    """Whether the card of the results ``batch`` offers it too (canvas_results): the strip hangs under what was marked, so it lies on what
    is to be judged now. Once as well, and for as long as these results wait."""
    if getattr(ws, "room", None) is None or ws.bar.prefs.get(KNOWN):
        return False
    pc = ws.bar.watcher.snapshot()
    if getattr(ws, "_strip_batch", None) == batch:
        return bool((pc.get("chrome") or {}).get("holes"))
    return not (getattr(ws, "_strip_said", False) or not ws.results_here(pc) or is_sample(pc.get("document")) or not _on_the_photo(ws, pc))


def said_there(ws, batch) -> None:
    """It stands on that card, and not only under "1 more note": it has been said."""
    ws._strip_said, ws._strip_batch = True, batch


def _on_the_photo(ws, pc) -> bool:
    photo = ws.room.photo_on_screen(pc) if ws.room is not None else None
    return photo is not None and any(_over(strip, photo) for strip in ws._canvas_area(pc)[1])


def _over(strip, photo) -> bool:
    """Whether it lies on the photo, and does not only touch its edge: this is said once."""
    wide = min(strip[2], photo[2]) - max(strip[0], photo[0])
    high = min(strip[3], photo[3]) - max(strip[1], photo[1])
    return wide > 0 and high > 0 and wide * high >= MOSTLY * (strip[2] - strip[0]) * (strip[3] - strip[1])


def known(ws) -> None:
    if not ws.bar.prefs.get(KNOWN):
        ws.bar.prefs[KNOWN] = True
        ws.bar._save_prefs()


def hide(ws) -> None:
    """Hide it, on the line."""
    client, ws.last_layout = ws.bar.service.client, None
    if (ws.told or {}).get("text") == OVER:
        ws.told = None
    known(ws)

    def run():
        words, tone = HIDDEN, "ok"
        try:
            strip = client.call("ui.inspect").get("taskBar") or {}
            if strip.get("enabled") is not False:  # the entry of the menu turns it on again
                client.call("ui.menu.invoke", id=MENU)
        except (ControlError, AttributeError):
            words, tone = NOT_HIDDEN, "warn"
        ws.bar.call_soon(lambda: ws.notice(words, tone=tone))

    threading.Thread(target=run, name="Roodini strip", daemon=True).start()
    ws.sync()


def _painting(ws, pc) -> bool:
    """Whether the brush of Roodini's is in the hand and has just marked something."""
    use = getattr(getattr(ws.bar.service, "lent", None), "use", "")
    stroke = tuple(pc.get("history") or ())[-1:] == (STEP,)
    return bool(pc.get("selection")) and stroke and use in canvas_actions.BRUSHES and ws.mode == "remove"
