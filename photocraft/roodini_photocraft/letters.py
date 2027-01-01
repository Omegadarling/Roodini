# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Larger letters: the quiet question on the first cards somebody sees and on the Help card, and what has to be the same after
another Interface size was chosen.

Whoever needs larger letters cannot read the way to them. One of the first users found Settings, Interface size after four looks
through a magnifier. So the line "Letters too small?" stands where the eye is, with a button that takes the next size at once.

A new size builds every bar and card anew (``Workspace.resized``). ``note`` keeps what was open, where it was and where the keyboard
was on it, and ``back`` puts all of that on the new ones: the card that was used grows before one's eyes. Whoever presses twice without
looking changes nothing by it: neither on the card (``Card.grew_at``) nor, where it had to go elsewhere, in the photo (``Hush``)."""

from __future__ import annotations

import sys
import tkinter as tk
from types import SimpleNamespace
from typing import Any, NamedTuple

from . import canvas_layout, scale, ui
from . import canvas_widgets as cw
from .howto import hint
from .scale import px

SMALL, LARGE = "Letters too small?", "Letters too large?"
KEYS = "Without a mouse: Ctrl+Alt+K"  # under it once Larger was pressed: whoever needs that often goes by the keyboard, and found it in the guide alone
# Under it too: one of the first users found them after seven minutes, below the fold of that page.
THEIRS = "PhotoCraft's letters: {menu}Preferences › Interface, further down: UI Font Size"
WORDS = {"larger": "Larger", "smaller": "Smaller"}
STEP = {"larger": 1, "smaller": -1}
# The cards of the setup and the lesson that somebody sees first (setup_view.which).
FIRST = ("plan", "sky.paint", "waiting", "own")
LOOKS = 100  # ms between two looks whether the mouse has moved (Hush)
UNSEEN = 0.01  # as canvas_bar's: nobody sees it, but it takes a click


def offer(ws: Any) -> tuple:
    """(the question, (action, words), ...): Larger as long as there is a larger size, and Smaller once the size is above the
    screen's own, so that one press too many can be taken back. () where there is neither."""
    root, grown = ws.bar.root, scale.SCALE - scale.screen_scale() > 0.01
    ways = [key for key, step in STEP.items() if (step > 0 or grown) and (size := scale.next_size(root, step)) is not None
            and (step < 0 or _has_room(ws, size))]
    return (SMALL if "larger" in ways else LARGE, *((key, WORDS[key]) for key in ways)) if ways else ()


def _has_room(ws: Any, size: Any) -> bool:
    """Whether the toolbar still fits into PhotoCraft's window at ``size``. Without that all of Roodini was gone at the press, Smaller too."""
    larger, wide, high = scale.factor(size, scale.screen_scale()), getattr(ws, "width", 0), getattr(ws, "height", 0)
    if not isinstance(wide, int) or not isinstance(high, int) or not wide:
        return True  # it has not been laid out yet
    return wide >= canvas_layout.LEAST[0] * larger and high >= canvas_layout.LEAST[1] * larger


def use(ws: Any, value: Any) -> None:
    """Interface size: "auto" or a percentage. Every bar and card has it at once."""
    prefs = ws.bar.prefs
    if value == "auto":
        prefs.pop(scale.INTERFACE_SIZE, None)
    else:
        prefs[scale.INTERFACE_SIZE] = value
    ws.bar._save_prefs()
    # Once the press or the menu is over: what it hangs on is made anew too. Not as an idle task: Tk runs those while a card is being
    # measured as well, and this card was gone in the middle of it.
    ws.bar.root.after(1, ws._alone, ws.resized)


def pressed(ws: Any, action: str) -> bool:
    """Larger or Smaller. False for any other action."""
    if action not in STEP:
        return False
    value = scale.next_size(ws.bar.root, STEP[action])
    ws.wants_larger = getattr(ws, "wants_larger", False) or action == "larger"
    if value is not None:
        use(ws, value)
    return True


def by_keys(ws: Any) -> str:
    """The quiet line about the way without a mouse, "" where there is none to say. A Mac does not have that way yet."""
    return KEYS if getattr(ws, "wants_larger", False) is True and sys.platform != "darwin" else ""


def theirs(ws: Any) -> str:
    """Where PhotoCraft's own letters are made larger, once Larger was pressed; else ""."""
    return THEIRS.format(menu="" if sys.platform == "darwin" else "Edit › ") if getattr(ws, "wants_larger", False) is True else ""


def row(card: Any, parent: Any) -> None:
    """The line on a card made of controls (canvas_help)."""
    question, *ways = offer(card.ws) or ("",)
    if not ways:
        return
    line = cw.frame(parent, pady=(0, 6))
    cw.label(line, question, color=cw.DIM)
    for action, words in ways:
        b = cw.button(line, words, lambda action=action: pressed(card.ws, action))
        ui.tip(b, hint("size." + action))
        card.interface_size = getattr(card, "interface_size", b)
    for more in (by_keys(card.ws), theirs(card.ws)):
        if more:
            cw.label(cw.frame(parent, pady=(0, 6)), more, color=cw.DIM).configure(wraplength=px(400), justify="left")


# ---- the same after it as before ----------------------------------------------------------------------------------------------------


class Was(NamedTuple):
    """What there was before every bar and card was made anew."""

    side: str | None  # the panel that was open
    top: int | None  # where its upper edge was on the screen
    at: int | None  # which of its controls had the keyboard or was pressed last
    shown: float  # how far it was scrolled, 0 to 1
    spot: tuple | None  # of the setup's card: the spot (setup_draw.Spot.key) the keyboard was on
    inside: str  # "side" or "guide": the card the keyboard walked through (canvas_keys)
    rests: tuple | None  # the pointer, where it lay on one of those cards


def _place(card: Any) -> int | None:
    """Which control of the card has the keyboard, counted from its first one."""
    try:
        field = card.window.focus_get()
    except (KeyError, tk.TclError):  # a window Tk itself made
        return None
    found = card.controls()
    return found.index(field) if field in found else None


def note(ws: Any) -> Was:
    side, drawn, at = ws.side, getattr(getattr(ws, "_setup_card", None), "drawn", None), ws.bar.root.winfo_pointerxy()
    drawn = drawn if ws.guide is not None and drawn is not None and drawn._ring else None
    open_ = side is not None and not side.closed
    inside = getattr(ws.keys, "inside", None)
    return Was(ws.side_key if open_ else None, side.point[1] if open_ and side.point else None, _place(side) if open_ else None,
               side.viewport.yview()[0] if open_ else 0.0, drawn._at if drawn is not None else None,
               "" if inside is None else "side" if inside is side else "guide" if inside is ws.guide else "",
               at if _on_a_card(ws, at) else None)


def _on_a_card(ws: Any, at: tuple) -> bool:
    boxes = [canvas_layout._box(c.point, c.size) for c in (ws.side, ws.guide) if c is not None and not c.closed and c.point is not None]
    return any(left <= at[0] < right and top <= at[1] < bottom for left, top, right, bottom in boxes)


def back(ws: Any, was: Was) -> None:
    """Open again what was open, as it was. A setup's card has come by itself already."""
    _open(ws, was)
    at = ws.bar.root.winfo_pointerxy()
    for card in (ws.side, ws.guide):
        if card is not None and card.point is not None and not _again(ws, card, at):
            # Whoever presses once more without looking must not press what lies there now: it was Skip.
            card.grew_at = at
            card.settle(0)
    if was.rests is not None and not cw.moved(was.rests, at, cw.SLACK) and not _on_a_card(ws, at):
        ws.hush = Hush(ws, at)


class Hush:
    """The card that was pressed has gone from under the pointer, and the photo lies there now, with the brush in the hand, or one of
    the tools. A spot that nobody sees takes the presses until the mouse has moved; it is no larger than what counts as moved, so whoever
    goes anywhere is off it at once."""

    def __init__(self, ws: Any, at: tuple) -> None:
        self.ws, self.at, bar = ws, at, ws.bar
        last = getattr(ws, "hush", None)
        if last is not None:
            last.over()
        self.window = window = tk.Toplevel(bar.root, bg=cw.BG)
        window.withdraw()
        window.title("Roodini")
        ui.make_borderless(window, keyboard=False)
        window.geometry(f"{2 * cw.SLACK + 1}x{2 * cw.SLACK + 1}+{at[0] - cw.SLACK}+{at[1] - cw.SLACK}")
        if bar.tied and not bar.tether.attach(window):
            self.over()  # never a window over every program
            return
        window.attributes("-alpha", UNSEEN)
        window.attributes("-topmost", not bar.tied)
        window.deiconify()
        window.lift()
        self._look()

    def _look(self) -> None:
        ws = self.ws
        if self.window is None:
            return
        if not ws.active or ws.bar.gui_hidden or getattr(ws, "aside", None) or cw.moved(self.at, ws.bar.root.winfo_pointerxy(), cw.SLACK):
            self.over()
        else:
            ws.bar.root.after(LOOKS, self._look)

    def over(self) -> None:
        window, self.window = self.window, None
        if window is not None:
            window.destroy()


def _again(ws: Any, card: Any, at: tuple) -> bool:
    """Whether the pointer rests on Larger or Smaller here too."""
    drawn = getattr(getattr(ws, "_setup_card", None), "drawn", None) if card is ws.guide else None
    if drawn is not None:
        spot = drawn._spot(SimpleNamespace(x=at[0] - drawn.cv.winfo_rootx(), y=at[1] - drawn.cv.winfo_rooty()))
        return spot is not None and spot.action in STEP
    return ws.bar.root.winfo_containing(*at) is getattr(card, "interface_size", card)


def _open(ws: Any, was: Was) -> None:
    if was.side is not None:
        ws.side_top = was.top
        ws.panel(was.side)
        side = ws.side
        if side is None:
            return
        ws.bar.root.update_idletasks()
        if side.scrolls:
            side.viewport.yview_moveto(was.shown)
        found = side.controls()
        choice = found[min(was.at, len(found) - 1)] if was.at is not None and found else getattr(side, "interface_size", None)
        if choice is not None:
            side.wants = choice  # for somebody who walks with the keyboard (canvas_keys)
            side.show_part(choice)
        if was.inside == "side":
            ws.keys.into(side, under=ws.keys._under)
    elif was.inside == "guide" and ws.guide is not None and ws.guide.point is not None:
        ws.keys.into(ws.guide)
        drawn = getattr(getattr(ws, "_setup_card", None), "drawn", None)
        if drawn is not None and was.spot is not None:
            drawn.come_to(was.spot)
