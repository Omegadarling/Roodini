# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""A small card under PhotoCraft's own question at closing: "Do you want to save the changes you made to Harbour 2025.jpg?", with
Save as the large blue button. Somebody had just saved the new version as a picture of its own, and that question names the old one.
Roodini had told her which button to press, on a line that makes way for every dialog, this one too.

It is there only where Roodini knows that this very state was saved as a new picture (after_keep.Saved), while that question is
open, and it never lies on it. PhotoCraft puts the question in the middle of its window and does not tell where it is once
somebody has pulled it away, so then the card goes. Where PhotoCraft's window is not known (macOS, Linux) nothing is said."""

from __future__ import annotations

from .canvas_pick import photocraft_on_screen
from .scale import px

SAVED = "Already saved as {name}"
PRESS, PHOTO = "Press Don't Save.", "Your photo stays as it was."
UNDER = 116  # PhotoCraft's points from the middle of its window to the card: half of that question, with a long name in it, and some room
WIDE = 420  # of the words, in design pixels
PULLED = 8  # screen pixels: with a press that goes this far they pull the question away


def saved(ws, pc):
    """(the file, whether the photo's own one is as it was) where the picture that PhotoCraft asks about was saved as it is now by
    Save a picture, else None."""
    asks = (pc.get("chrome") or {}).get("asks") or {}
    tabs = [tab for tab in pc.get("tabs") or () if tab.get("name") == asks.get("document")]
    known = getattr(ws.bar.service, "pictures", None)
    who = known.of(tabs[0]) if known is not None and len(tabs) == 1 else None
    file = who.save if who is not None else None
    if (file is None or file.path is None or file.changed or not file.sure or (who.keep is not None and who.keep.saved)
            or not file.path.is_file()):
        return None
    return file.path, who.as_it_was()


def follow(ws) -> None:
    """With every ``Workspace.sync``."""
    pc = ws.bar.watcher.snapshot()
    asks = (pc.get("chrome") or {}).get("asks")
    before, card = getattr(ws, "_leaving", None) or (None, None)
    if asks != before:
        gone(ws)
        ways = getattr(ws.bar.tether.hand(), "ways", ())
        card = _card(ws, saved(ws, pc)) if asks else None
        ws._leaving, ws._leaving_ways = (asks, card), ways if isinstance(ways, tuple) else ()
    if card is None or card.closed:
        return
    if saved(ws, pc) is None:  # PhotoCraft was asked once more, and something was done just before the question came
        card.destroy()
        return
    point = _place(ws, pc, card)
    if point is None or _pulled(ws):
        card.destroy()
    elif ws.bar.tether.down(1, 2) is True:  # Windows' codes of the mouse buttons: it may be taken hold of now
        if card.point is not None:
            card.put_away()
    elif card.point != point:
        card.show(point)


def gone(ws) -> None:
    """The question has been answered, or the bars go."""
    _asks, card = getattr(ws, "_leaving", None) or (None, None)
    ws._leaving = None
    if card is not None:
        card.destroy()


def _card(ws, found):
    if found is None or photocraft_on_screen(ws.bar) is None:
        return None
    from . import canvas_widgets as cw
    from .canvas_card import Card

    path, as_it_was = found

    def build(card):
        area = cw.frame(card.body, padx=14, pady=10)
        for words, bold in ((SAVED.format(name=path.name), False), (f"{PRESS} {PHOTO}" if as_it_was else PRESS, True)):
            cw.label(cw.frame(area, pady=1), words, bold=bold).configure(wraplength=px(WIDE), justify="left")

    card = Card(ws, "panel:leaving", build)
    card.close = lambda: None  # nothing on it can be pressed
    card.measure()
    return card


def _place(ws, pc, card):
    """Under the middle of PhotoCraft's window, or None where there is no room below the question."""
    client, size = photocraft_on_screen(ws.bar), (pc.get("chrome") or {}).get("window")
    if client is None or not size:
        return None
    left, top, right, bottom = client
    wide, high = card.size
    y = round((top + bottom) / 2 + UNDER * (bottom - top) / size[1])
    return (round((left + right - wide) / 2), y) if y + high <= bottom else None


def _pulled(ws) -> bool:
    ways = getattr(ws.bar.tether.hand(), "ways", ())
    fresh = [way for way in ways if way not in ws._leaving_ways] if isinstance(ways, tuple) else []
    return any(max(abs(a - b) for a, b in zip(way.points[0], point, strict=True)) >= PULLED for way in fresh for point in way.points)
