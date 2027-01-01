# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What comes next on the Remove bar, in the row where else the share of the picture and the number of results stand: a
sentence and a button beside it, for whoever has a photo open and has never seen this bar.

- Nothing is marked: paint over it, or click on it. The brush is in the hand already (``entered``).
- Only a dot is marked: they clicked on the thing instead of painting it. Take the whole thing.
- A ring has marked its inside too (``strokes``): keep only the ring.
- The first thing was marked with a click: one more click for the next. The brush is in the hand again by then, and somebody who
  clicked the second thing in the same way got a pink dot.
- The AI engine is off: start it.

Nothing here asks PhotoCraft anything: ``step`` reads what its last look showed. ``brush_again`` runs with every
``Workspace.sync``."""

from __future__ import annotations

import contextlib
import threading
import time
from typing import NamedTuple

from . import canvas_actions, canvas_start, engine_link, guide_card, point_at, quick_mask
from . import canvas_widgets as cw
from .canvas_pick import canvas_on_screen, holes, photocraft_on_screen, to_picture
from .control import ControlError
from .first_lesson import OWN_BRUSH
from .live_rules import IDLE
from .pick_queue import Pick, only_picks
from .selection_advice import AFRESH, picture_key
from .strokes import lies
from .tips import NO_SELECTION

PAINT, CLICK = "Paint over what should go", "or click on it"
CIRCLE = "Circle it with the lasso"  # in a PhotoCraft without a Selection Brush (menu.brushless)
OFF, START = "The AI is off.", "Start the AI"
DOT, WHOLE = "Only a dot?", "Take the whole thing"
INSIDE, RING = "The inside is marked too", "Only the ring"
MORE = "Click one more"
AFTER = 2.0  # seconds in which a Keep shows in PhotoCraft: nothing is marked any more
COMES_WITH = 200  # pixels: the size of PhotoCraft's Selection Brush until somebody changes it
FITTED = "canvasBrushSize"  # bar.json: the size Roodini gave it last. PhotoCraft keeps it over a restart
GIVEN = 2.0  # seconds after LentTool has put a tool back in which that shows here
FIRST_TOOL = "Move"  # PhotoCraft's, until somebody chooses another
LATELY = 1.0  # seconds before a press: a dialog that a look has shown then may have been open still
LIT = 1.2  # seconds the sentence is lit after a press on the button that is off
STROKE = "Selection Brush"
# PhotoCraft's own tools that mark something, or draw a line that becomes a selection: whoever holds one knows what to do.
THEIRS = frozenset({
    "RectMarquee", "EllipseMarquee", "SingleRowMarquee", "SingleColumnMarquee", "Lasso", "PolygonLasso", "MagneticLasso",
    "MagicWand", "QuickSelection", "ObjectSelection", "SelectionBrush", "VerticalTypeMask", "Pen", "FreeformPen",
    "CurvaturePen", "AddAnchorPoint", "DeleteAnchorPoint", "ConvertPoint", "PathSelection", "DirectSelection"})


class Step(NamedTuple):
    text: str
    button: str
    action: str  # what ``act`` does
    about: str  # its hint (howto)
    # Whether the sentence can be pressed too: it is about the brush, and one more way to it.
    brush: bool = False
    # The sentence is what else stands there, how many results come: the button comes beside it, not in its place.
    count: bool = False


NOTHING = Step(PAINT, CLICK, "click_it", "remove.click", True)
# In the first removal, whose card leads them; and as long as a click would find nothing: it led to a card full of buttons that said so.
NO_CLICK = NOTHING._replace(button="")
NO_BRUSH, NO_BRUSH_NO_CLICK = (one._replace(text=CIRCLE, brush=False) for one in (NOTHING, NO_CLICK))
AT_FIRST = (NOTHING, NO_CLICK, NO_BRUSH, NO_BRUSH_NO_CLICK)  # nothing is marked
IS_OFF = Step(OFF, START, "start_ai", "engine.start")
A_DOT = Step(DOT, WHOLE, "whole_thing", "remove.whole")
A_RING = Step(INSIDE, RING, "only_ring", "remove.ring")
ONE_MORE = Step("", MORE, "one_more", "remove.more", count=True)
MARKED = (A_DOT, A_RING, ONE_MORE)


def step(ws, pc) -> Step | None:
    """What to say now, or None: then the row says how much is marked and how many results come."""
    service = ws.bar.service
    if (ws.mode != "remove" or not pc.get("documentKey") or not pc.get("connected") or pc.get("waiting") or service.layers
            or (service.busy() and not engine_link.connecting(service)) or only_picks(ws) or getattr(ws, "growing", False) or quick_mask.on(pc)):
        return None
    if canvas_start.engine_off(ws) is not None and ws.bar.needs_computer():
        return IS_OFF
    if not pc.get("selection"):
        no_click = guide_card.leads(ws) or (canvas_start.select_lacks(ws) and canvas_start.engine_off(ws) is None)
        if pc.get("brushless") is True:
            return NO_BRUSH_NO_CLICK if no_click else NO_BRUSH
        return NO_CLICK if no_click else NOTHING
    strokes = getattr(ws, "strokes", None)
    if strokes is not None and strokes.ring is not None and strokes.ring.key == pc["documentKey"]:
        return A_RING
    if dot(pc) is not None and not canvas_start.select_lacks(ws):
        return A_DOT
    return ONE_MORE if getattr(ws, "clicked", None) == picture_key(pc) else None


def dot(pc) -> tuple[float, float] | None:
    """Where the one dot is, in fractions of the picture, when nothing else is marked: one press of the brush without a
    way. Else None."""
    bounds, size, doc = pc.get("selection"), pc.get("brush"), pc.get("document") or {}
    steps = [one for one in pc.get("selectedBy") or () if one not in AFRESH]
    if not bounds or not size or steps != [STROKE] or not doc.get("width") or not doc.get("height"):
        return None
    left, top, wide, high = bounds
    most = 1.3 * size + 4  # a hand that slips a little; PhotoCraft's bounds are some pixels wider than the brush
    if max(wide, high) > most:
        return None
    return min(0.9999, (left + wide / 2) / doc["width"]), min(0.9999, (top + high / 2) / doc["height"])


def act(ws, action) -> bool:
    """A press on the button. False: it is none of these."""
    pc = ws.bar.watcher.snapshot()
    if action == "click_it":
        point_at.begin(ws, "remove")
    elif action == "one_more":
        point_at.begin(ws, "remove", more=True)
    elif action == "start_ai":
        canvas_start.start_engine(ws)
    elif action == "whole_thing":
        at = dot(pc)
        if at is not None:
            ws.picks.add(Pick("click", "replace", at, tool="remove"))  # all of it, wherever Select's slider stands
    elif action == "only_ring":
        ws.strokes.keep_ring()
    else:
        return False
    ws.last_layout = None
    ws.sync()
    return True


def light_up(ws, why) -> bool:
    """A button that is off because nothing is marked was pressed: the sentence that says what to do is lit for a moment.
    False: it is not there, and a notice has to say why."""
    if why != NO_SELECTION or step(ws, ws.bar.watcher.snapshot()) not in AT_FIRST:
        return False
    _light(ws)
    ws.sync()
    return True


def _light(ws) -> None:
    ws.step_lit = time.monotonic() + LIT
    ws.bar.root.after(round(LIT * 1000) + 20, ws.sync)


# The brush ------------------------------------------------------------------------------------------------------------


def entered(ws) -> None:
    """Remove was opened with a press. With nothing marked the brush is in the hand at once, or the next drag would push the
    photo about: PhotoCraft's own first tool is Move."""
    pc = ws.bar.watcher.snapshot()
    if clicks_next(ws, pc):
        return
    if step(ws, pc) is not None and not pc.get("selection") and wanted(ws, pc) and not guide_card.leads(ws):
        take_brush(ws)


def wanted(ws, pc) -> bool:
    """Whether the brush may be put into their hand. Not when they hold a tool that marks, when something is unfinished in
    PhotoCraft, when they have put this brush down before (``ws.brush_down``), or when their PhotoCraft has none. Nor, where nobody
    hears their L (Tether.hand), when they know Roodini from before it did so: with this brush in the hand that letter no longer brings
    the lasso."""
    if pc.get("brushless") is True or (getattr(ws, "from_before", False) and ws.bar.tether.hand() is None):
        return False
    tool = pc.get("tool")
    if tool == IDLE:  # Pick has just gone off: what they had before it
        tool = getattr(getattr(ws.bar.service, "lent", None), "theirs", {}).get("tool", "")
    return not getattr(ws, "brush_down", False) and isinstance(tool, str) and tool not in THEIRS and not _unfinished(pc)


# The way that marked the last thing --------------------------------------------------------------------------------------


def began(ws) -> None:
    """A removal has begun: what was marked for it with a click is clicked in the next photo too. He had said that he likes clicking,
    and for the next car the brush was in his hand again."""
    watcher = getattr(ws.bar, "watcher", None)  # stand-ins lack it
    if ws.mode != "remove" or watcher is None:
        return
    pc = watcher.snapshot()
    if getattr(ws, "clicked", None) == picture_key(pc):
        ws.by_click = True
    elif STROKE in (pc.get("selectedBy") or ()):
        ws.by_click = False


def clicks_next(ws, pc) -> bool:
    """Whether the thing in this photo is going to be clicked in a moment: then nobody gives them the brush, which would end that."""
    return getattr(ws, "_click_comes", False) or _to_be_clicked(ws, pc)


def _to_be_clicked(ws, pc) -> bool:
    """Whether this is the next photo after a removal whose thing was clicked, nothing is marked in it, and a click can find it."""
    if not getattr(ws, "by_click", False) or picture_key(pc) == getattr(ws, "_click_seen", None) or pc.get("selection"):
        return False
    lent = getattr(ws.bar.service, "lent", None)
    theirs = pc.get("tool") in THEIRS and getattr(lent, "use", "") not in canvas_actions.BRUSHES
    side = getattr(ws, "side", None)  # a card that is open, such as the name of a picture to be saved, would go with it
    reads = side is not None and not (side.pinned and ws.side_key in cw.PERSISTENT_PANELS)
    return step(ws, pc) is NOTHING and not (theirs or reads or ws.pending or _unfinished(pc) or canvas_start.select_lacks(ws)) and ws.slim() is True


def click_again(ws) -> None:
    """With every ``Workspace.sync``: the next photo has come to the front in Remove. Once for each photo: whoever paints there, or
    presses Remove, has the brush."""
    pc = ws.bar.watcher.snapshot()
    if not pc.get("document"):
        return
    here = picture_key(pc)
    if ws.mode == "remove" and _to_be_clicked(ws, pc):
        ws._click_seen, ws._click_comes = here, True
        ws.bar.call_soon(_click, ws, here)
    elif (ws.serving == "remove" and point_at.points_in(ws, here)) or pc.get("selection") or not getattr(ws, "by_click", False):
        ws._click_seen = here


def _click(ws, here) -> None:
    ws._click_comes = False
    pc = ws.bar.watcher.snapshot()
    if ws.active and ws.mode == "remove" and picture_key(pc) == here and not pc.get("selection"):
        point_at.begin(ws, "remove")


def take_brush(ws) -> None:
    """Put the brush into their hand, unasked."""
    pc = ws.bar.watcher.snapshot()
    if pc.get("documentKey"):
        ws._brush_tool = ws.mode  # it goes when this tool is left (Workspace._follow_brush)
        lent = getattr(ws.bar.service, "lent", None)
        if lent is not None:
            lent.offered = THEIRS  # and their letter L stays their lasso
        fit_brush(ws, pc)
        ws._editor("add", pc["documentKey"])


def fit_brush(ws, pc) -> None:
    """A size that suits the photo, as in the first lesson, while PhotoCraft's brush still has the one it comes with or the one
    Roodini gave it for another photo. The first is a seventh of a small photo wide, and a stroke with it takes half the table
    along; and one that suits that photo draws a thread across a large one. A size chosen by hand stays."""
    doc, (share, least, most) = pc.get("document") or {}, OWN_BRUSH
    if not doc.get("width") or not doc.get("height"):
        return
    ws._brush_for = doc["width"], doc["height"]
    size = round(min(most, max(least, share * max(ws._brush_for))))
    if pc.get("brush") != (ws.bar.prefs.get(FITTED) or COMES_WITH) or pc["brush"] == size:
        return
    bar = ws.bar

    def run():
        with contextlib.suppress(ControlError):
            bar.service.client.call("ui.set", selectionBrush={"size": size})
            bar.call_soon(fitted, bar, size)

    threading.Thread(target=run, name="Roodini brush", daemon=True).start()


def fitted(bar, size) -> None:
    """Roodini has given PhotoCraft's brush this size. Tk's thread."""
    if bar.prefs.get(FITTED) != size:
        bar.prefs[FITTED] = size
        bar._save_prefs()


def fits_on(ws) -> None:
    """With every ``Workspace.sync``: the brush is in the hand, and a photo of another size has come to the front."""
    pc = ws.bar.watcher.snapshot()
    doc = pc.get("document") or {}
    if (getattr(getattr(ws.bar.service, "lent", None), "use", "") in canvas_actions.BRUSHES and pc.get("documentKey")
            and getattr(ws, "_brush_for", None) != (doc.get("width"), doc.get("height")) and not guide_card.leads(ws)
            and ws.bar.tether.down(1, 2) is not True):
        fit_brush(ws, pc)


def touched(ws) -> None:
    """With every ``Workspace.sync``. Remove was open already as PhotoCraft started, so nobody pressed it, and the first
    thing they do is to click on what should go, or to rub over it. With PhotoCraft's Move tool in the hand a click does nothing
    in a photo of one locked layer, and rubbing brings a dialog that says so ("A Background layer cannot be moved ..."). The bar
    answers, once that is closed: its sentence is lit, and the brush is in the hand for the next try. Whoever moves layers has
    some that can be moved, and never sees it. Windows only, as the press is.

    Not every press inside the photo's edges is one on the photo. It may have chosen something in a menu that hung over it, or
    have closed a dialog in front of it, and both are gone by the time PhotoCraft is looked at. So it counts only where
    nothing was open as it began and nothing has changed through it, not even the view: with Space held it moves that. And
    whoever has chosen the Move tool wants it."""
    ways = getattr(ws.bar.tether.hand(), "ways", None)
    pc = ws.bar.watcher.snapshot()
    chosen = _move_is_chosen(ws, pc)
    if not isinstance(ways, tuple):
        return
    new = bool(ways) and ways[-1] is not getattr(ws, "_way_seen", None)
    if new and not ws.bar.watcher.looks_since(ways[-1].ended):
        return  # what it has done shows with the next look at PhotoCraft
    rest = getattr(ws, "_seen_at_rest", {})
    before, now = _state(rest), _state(pc)
    if ws.bar.tether.down(1, 2) is not True:  # Windows' codes of the mouse buttons: in the middle of a press nothing is at rest
        ws._seen_at_rest = dict(pc)
    refused = getattr(ws, "_refused", None)  # how it was before the press that has brought a dialog
    count = False
    if refused is not None and not now.open:
        count, ws._refused = refused == now, None
    if new:
        way, ws._way_seen = ways[-1], ways[-1]
        if (not before.open and ws._menu is None and way.began > ws.menu_ended and not _open_lately(ws, way.began)
                and _on_the_photo(ws, rest, way.points[0])):  # with a dialog open PhotoCraft does not tell how the photo lies
            count = count or now == before
            if now.open and now[:2] == before[:2]:
                ws._refused = before
    if (count and not chosen and not getattr(ws, "brush_down", False) and pc.get("tool") == FIRST_TOOL and pc.get("flat") is True
            and step(ws, pc) in (NOTHING, NO_CLICK) and not guide_card.leads(ws)):
        _light(ws)
        take_brush(ws)


class State(NamedTuple):
    """What a press on a photo in which nothing can move leaves as it was."""

    key: str
    tool: str | None
    lies: tuple | None
    stamp: int | None  # all that a menu, a panel or the options bar can change (menu.facts_of)
    open: bool


def _state(pc) -> State:
    return State(pc.get("documentKey"), pc.get("tool"), lies(pc), pc.get("stamp"), _unfinished(pc))


def _on_the_photo(ws, pc, point) -> bool:
    """Whether this place on the screen is one of the photo's. One that is shown large goes on under the panels, and
    PhotoCraft's own strip lies on it."""
    window, view, doc = photocraft_on_screen(ws.bar), pc.get("view"), pc.get("document")
    if window is None or not isinstance(view, dict) or not doc:
        return False
    x, y = point
    at, canvas = to_picture(view, window, (doc["width"], doc["height"]), point), canvas_on_screen(view, window)
    if at is None or canvas is None or not (0 <= at[0] < 1 and 0 <= at[1] < 1):
        return False
    return all((left <= x < right and top <= y < bottom) is wanted for (left, top, right, bottom), wanted in (
        (canvas, True), *((hole, False) for hole in holes(view, window))))


def _open_lately(ws, began) -> bool:
    """Whether a look at PhotoCraft shortly before this press has shown a dialog or something unfinished."""
    return any(_unfinished(seen) for at, seen in ws.bar.watcher.looks_since(began - LATELY) if at <= began)


def _move_is_chosen(ws, pc) -> bool:
    """Whether the Move tool is in the hand because they have chosen it after another one. Not the one PhotoCraft began with,
    nor the one Roodini has put back (LentTool.given)."""
    tool, was = pc.get("tool"), getattr(ws, "_tool_seen", None)
    if isinstance(tool, str) and tool != was:
        back, at = getattr(getattr(ws.bar.service, "lent", None), "given", ("", 0.0))
        ws._tool_seen = tool
        ws._move_chosen = was is not None and tool == FIRST_TOOL and not (back == tool and time.monotonic() - at < GIVEN)
    return getattr(ws, "_move_chosen", False)


def _unfinished(pc) -> bool:
    return bool(pc.get("unfinished") or pc.get("menuOpen") or (pc.get("chrome") or {}).get("dialog"))


def brush_again(ws) -> None:
    """The brush goes back to PhotoCraft when a removal begins. Once that is kept and nothing is marked any more, whoever
    had it has it again: the bar says "Paint over what should go". Not when they have chosen another tool while the job ran or
    its results waited: it is there no more, the one LentTool put back then."""
    lent, state, pc = getattr(ws.bar.service, "lent", None), ws.bar.service.state.snapshot(), ws.bar.watcher.snapshot()
    if pc.get("documentKey") and not pc.get("selection") and getattr(ws, "clicked", None) == picture_key(pc):
        ws.clicked = None  # nothing is marked any more, so the row has the button for the first thing again
    held = getattr(lent, "use", "") in canvas_actions.BRUSHES
    if not getattr(ws, "held_brush", 0.0):
        return
    now = time.monotonic()
    if ws._job_view(state) is not None or ws.bar.service.busy() or ws.pending:
        ws.held_brush = now + AFTER
    elif held or ws.mode != "remove" or getattr(ws, "brush_down", False) or now > ws.held_brush:
        ws.held_brush = 0.0  # thrown away, say: the marking is still there, and they go on with a tool of their own
    elif pc.get("documentKey") and not pc.get("selection") and not getattr(lent, "theirs", None):
        ws.held_brush = 0.0
        tool = pc.get("tool")
        if tool and tool == getattr(lent, "given", ("", 0.0))[0] and tool not in (*THEIRS, IDLE) and not _unfinished(pc):
            take_brush(ws)
