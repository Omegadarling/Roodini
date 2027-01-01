# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Placement of the floating Canvas bars, in screen pixels like Tether.rect(). Sizes and positions come in screen
pixels; the margins and gaps here are design pixels, turned into screen pixels with scale.px."""

from __future__ import annotations

from collections.abc import Mapping

from .live_rules import SCROLL_BAR
from .scale import px

Point = tuple[int, int]
Bounds = tuple[int, int, int, int]  # left, top, right, bottom
Sizes = Mapping[str, Point]
# Place the large, hard-to-fit bars first.
WORKFLOWS = ("generate", "select", "fill", "expand", "results", "progress", "held")
PANELS = ("method", "pixels", "view", "engine", "models", "cloud", "settings", "reconnect",
          "advanced", "references", "history", "layout", "compare", "refine", "notice", "generation", "local_engine",
          "said", "help", "news", "guide", "update", "save")
NAMES = (*WORKFLOWS, "remove", "operations", "engine")
# The one block (round 3 #20, one place since 0.57): the tools' row (operations, the computer right beside it) over the
# work of the chosen tool (its card, or the Remove bar), as one rectangle. It is saved under one name, PLACE, whatever
# part it was dragged by, and keeps that place for every tool, for a running job and for its results.
ROW = ("operations", "engine")
PLACE = "bar"
# Beside it, which of the nine places was chosen, where it is one of them: PhotoCraft's menus and panels keep their size in a
# smaller window, so the same share of the window lies on them there.
DOCK = "dock"
# The cards of a job stand alone, without the tools' row: all of it is switched off meanwhile.
ALONE = ("progress", "held", "results")
# How tall the work under the row is reckoned at least (design pixels): Edit's card with a line under it. The row stands as
# high for every tool, or a click where a tool's button was a moment ago goes between the row and the card. The cards of
# Generate and Expand are taller. They go on downwards, over PhotoCraft's scroll bar and status bar (``positions``).
STAND = 186
INSETS = (80, 124, 350, 56)  # tool rail, menus, layers dock, status bar
LEAST = 420, 320  # of PhotoCraft's window (design pixels): in a smaller one the toolbar waits until it is larger
GAP = 10


def clamp(bounds: Bounds, size: Point, point: Point) -> Point:
    """Keep the whole bar reachable, including on monitors left of the primary one."""
    left, top, right, bottom = bounds
    w, h = size
    x, y = point
    return max(left, min(x, right - w)), max(top, min(y, bottom - h))


def pin(bounds: Bounds, size: Point, point: Point, *, snap: int = 10) -> list[float]:
    """Save the top left as fractions of the available travel, snapping near an edge (``snap`` design pixels)."""
    snap = px(snap)
    left, top, right, bottom = bounds
    w, h = size
    x, y = clamp(bounds, size, point)

    def fraction(offset: int, span: int) -> float:
        if span <= 0:
            return 0.0
        if min(offset, span - offset) <= snap:
            return 0.0 if 2 * offset <= span else 1.0
        return offset / span

    return [fraction(x - left, right - left - w), fraction(y - top, bottom - top - h)]


def clean_pins(raw: object) -> dict[str, list[float]]:
    """Drop damaged preferences one bar at a time. Missing keys use defaults."""
    if not isinstance(raw, Mapping):
        return {}
    return {
        name: list(pair)
        for name, pair in raw.items()
        if (name in NAMES or name in (PLACE, DOCK) or name in {"panel:" + key for key in PANELS})
        and isinstance(pair, (list, tuple))
        and len(pair) == 2
        and all(type(n) in (float, int) and 0 <= n <= 1 for n in pair)
    }


def _box(point: Point, size: Point) -> Bounds:
    x, y = point
    return x, y, x + size[0], y + size[1]


def _clear(box: Bounds, used: list[Bounds], gap: int) -> bool:
    x, y, right, bottom = box
    return all(right + gap <= x1 or x >= x2 + gap or bottom + gap <= y1 or y >= y2 + gap for x1, y1, x2, y2 in used)


def together(box: Bounds, others: list[Bounds]) -> Bounds:
    """``box`` and all of ``others`` that lie together with it, a GAP or less apart, as one: (left, top, right,
    bottom)."""
    rest = list(others)
    while near := [other for other in rest if not _clear(other, [box], px(GAP) + 1)]:
        rest = [other for other in rest if other not in near]
        box = tuple(pick(sides) for pick, sides in zip((min, min, max, max), zip(box, *near, strict=True), strict=True))
    return box


def fits(bounds: Bounds, sizes: Sizes, points: Mapping[str, Point]) -> bool:
    """False signals that the host should offer the compact panel instead."""
    used = []
    for name, size in sizes.items():
        if name not in points or clamp(bounds, size, points[name]) != points[name]:
            return False
        box = _box(points[name], size)
        if box[2] > bounds[2] or box[3] > bounds[3] or not _clear(box, used, 0):
            return False
        used.append(box)
    return True


def _shared(box: Bounds, other: Bounds) -> int:
    return max(0, min(box[2], other[2]) - max(box[0], other[0])) * max(0, min(box[3], other[3]) - max(box[1], other[1]))


def _slot(bounds: Bounds, size: Point, target: Point, used: list[Bounds], gap: int, *, spare: Bounds | None = None,
          band: tuple[int, int] | None = None) -> Point | None:
    """The nearest free point is on a boundary or in line with the requested position. With ``spare`` the one that covers
    the least of it comes first. ``band``: how far up and down (from where to where) the point may lie."""
    x, y = clamp(bounds, size, target)
    if _clear(_box((x, y), size), used, gap) and (spare is None or not _shared(_box((x, y), size), spare)):
        return x, y
    left, top, right, bottom = bounds
    w, h = size
    xs, ys = {x, left, right - w}, {y, top, bottom - h}
    for x1, y1, x2, y2 in used:
        xs.update((x1 - gap - w, x2 + gap))
        ys.update((y1 - gap - h, y2 + gap))
    candidates = (
        (_shared(_box((a, b), size), spare) if spare is not None else 0, (a - x) ** 2 + (b - y) ** 2, a, b)
        for a in xs if left <= a <= right - w
        for b in ys if top <= b <= bottom - h and (band is None or band[0] <= b <= band[1])
        and _clear(_box((a, b), size), used, gap)
    )
    best = min(candidates, default=None)
    return best[2:] if best else None


def _canvas(bounds: Bounds, need: Point, insets: Bounds) -> Bounds:
    """``bounds`` less ``insets``. On small displays the dock and the tool rail, then the status bar and the menus, yield
    before a block of the size ``need`` is clipped."""
    left, top, right, bottom = bounds
    rail, menus, dock, status = insets
    spare = max(0, right - left - need[0])
    rail = min(rail, spare // 2)
    dock = min(dock, spare - rail)
    spare = max(0, bottom - top - need[1])
    status = min(status, spare // 2)
    menus = min(menus, spare - status)
    return left + rail, top + menus, right - dock, bottom - status


SPOT_PAD = 24  # room kept clear around the changed spot, in design pixels


def _points_to_screen(box, window, client) -> Bounds:
    sx, sy = (client[2] - client[0]) / window[0], (client[3] - client[1]) / window[1]
    return (round(client[0] + box[0] * sx), round(client[1] + box[1] * sy),
            round(client[0] + box[2] * sx), round(client[1] + box[3] * sy))


def area_on_screen(chrome: Mapping | None, client: Bounds | None) -> Bounds | None:
    """PhotoCraft's canvas area (``menu.chrome_of``, window points) in screen pixels, for its client area at ``client``:
    each point is its share of the window laid over the client area, so the screen's scale never enters. None when
    either is unknown."""
    try:
        box, window = chrome["canvas"], chrome["window"]
        if not box or not window or client is None or min(window) <= 0:
            return None
        area = _points_to_screen(box, window, client)
    except (KeyError, TypeError, ValueError):
        return None
    return area if area[2] > area[0] and area[3] > area[1] else None


def without_scroll_bars(area: Bounds | None, chrome: Mapping | None) -> Bounds | None:
    """``area_on_screen`` less PhotoCraft's scroll bars, which lie along its right and its lower edge."""
    try:
        left, _top, right, _bottom = chrome["canvas"]
        bar = round(SCROLL_BAR * (area[2] - area[0]) / (right - left))
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return area
    return (area[0], area[1], area[2] - bar, area[3] - bar) if min(area[2] - area[0], area[3] - area[1]) > 2 * bar else area


def holes_on_screen(chrome: Mapping | None, client: Bounds | None) -> list[Bounds]:
    """What PhotoCraft shows over its canvas that must stay clickable (its floating task bar), in screen pixels."""
    try:
        window = chrome["window"]
        if not window or client is None or min(window) <= 0:
            return []
        return [_points_to_screen(box, window, client) for box in chrome.get("holes") or ()]
    except (KeyError, TypeError, ValueError):
        return []


def insets_for(bounds: Bounds, area: Bounds) -> Bounds:
    """The ``insets`` of ``positions`` that keep the toolbars inside ``area`` (the canvas on screen), a gap from its
    edges: off PhotoCraft's menus, options bar, tool rail, Layers panel and status bar, however large they are."""
    gap = px(GAP)
    return (max(0, area[0] - bounds[0] + gap), max(0, area[1] - bounds[1] + gap),
            max(0, bounds[2] - area[2] + gap), max(0, bounds[3] - area[3] + gap))


def _cover(box: Bounds, spot: Bounds | None) -> int:
    """How much of ``box`` lies over the changed spot with its room around it."""
    if spot is None:
        return 0
    pad = px(SPOT_PAD)
    x1, y1, x2, y2 = spot[0] - pad, spot[1] - pad, spot[2] + pad, spot[3] + pad
    return max(0, min(box[2], x2) - max(box[0], x1)) * max(0, min(box[3], y2) - max(box[1], y1))


def spot_fractions(view: Mapping | None, spot) -> tuple[float, float, float, float] | None:
    """The changed ``spot`` (picture pixels: left, top, right, bottom) as fractions of PhotoCraft's window, from the
    watcher's ``view`` (menu.view_of): a picture pixel ``p`` is at ``m + (p - c) * zoom / ppp`` window points, ``m``
    the canvas rectangle's middle and ``c`` the view's centre. Cut to the canvas; None when it is off screen."""
    try:
        if not view or spot is None:
            return None
        zoom, (cx, cy), ppp = float(view["zoom"]), view["center"], float(view["ppp"])
        left, top, right, bottom = (float(n) for n in view["canvas"])
        width, height = (float(n) for n in view["window"])
        if zoom <= 0 or ppp <= 0 or width <= 0 or height <= 0:
            return None
        mx, my = (left + right) / 2, (top + bottom) / 2
        x1, x2 = (mx + (float(p) - cx) * zoom / ppp for p in (spot[0], spot[2]))
        y1, y2 = (my + (float(p) - cy) * zoom / ppp for p in (spot[1], spot[3]))
        x1, y1, x2, y2 = max(x1, left), max(y1, top), min(x2, right), min(y2, bottom)
        if x2 <= x1 or y2 <= y1:
            return None
        return x1 / width, y1 / height, x2 / width, y2 / height
    except (KeyError, TypeError, ValueError):
        return None


def spot_on_screen(fractions, window: Bounds) -> Bounds | None:
    """The spot's ``fractions`` of PhotoCraft's window in screen pixels, for the window at ``window``."""
    if fractions is None or window is None:
        return None
    left, top, right, bottom = window
    w, h = right - left, bottom - top
    return (left + round(fractions[0] * w), top + round(fractions[1] * h),
            left + round(fractions[2] * w), top + round(fractions[3] * h))


def row_size(sizes: Sizes) -> Point:
    """The tools' row with the computer beside it, as one."""
    parts = [sizes[name] for name in ROW if name in sizes]
    if not parts:
        return 0, 0
    return sum(w for w, _ in parts) + px(GAP) * (len(parts) - 1), max(h for _, h in parts)


def _work(sizes: Sizes) -> str | None:
    return next((n for n in (*WORKFLOWS, "remove") if n in sizes), None)


def block_size(sizes: Sizes) -> Point:
    """The rectangle around everything in ``sizes``: the row over the work, or the card of a job alone."""
    row, work = row_size(sizes), sizes.get(_work(sizes) or "", (0, 0))
    return max(row[0], work[0]), row[1] + (px(GAP) if row[1] and work[1] else 0) + work[1]


def standing(row: Point) -> Point:
    """The size the block is reckoned with wherever it matters that nothing moves: the row over a work STAND tall."""
    return row[0], row[1] + px(GAP) + px(STAND)


def pin_row(bounds: Bounds, row: Point, point: Point) -> list[float]:
    """The place of the block, for PLACE: where its row begins, as fractions of the way the row has in the window. The
    size of the work under it has no part in it, so it is the same for every tool."""
    return pin(bounds, row, point)


def pin_dock(bounds: Bounds, row: Point, x: float, y: float, insets: Bounds | None = None) -> list[float]:
    """The same for the block at an edge, a corner or in the middle of PhotoCraft's canvas (``x`` and ``y`` 0, 0.5 or 1),
    with room for its work: off the menus and panels around it."""
    size = standing(row)
    canvas = _canvas(bounds, size, insets if insets is not None else px(INSETS))
    return pin_row(bounds, row, _unpin(canvas, size, (x, y)))


def _share(bounds: Bounds, size: Point, point: Point) -> tuple[float, float]:
    """How far along its way through ``bounds`` something of this size is at ``point``, 0 to 1 across and down."""
    def part(at, low, span):
        return max(0.0, min(1.0, (at - low) / span)) if span > 0 else 0.0

    return (part(point[0], bounds[0], bounds[2] - bounds[0] - size[0]),
            part(point[1], bounds[1], bounds[3] - bounds[1] - size[1]))


def row_of(bounds: Bounds, point: Point, size: Point, row: Point) -> Point:
    """Where the tools' row stands when the card of a job, which has its place alone, is at ``point``: ``positions`` the
    other way round. Not rounded, so that the card stays to the pixel where it was let go."""
    across, down = _share(bounds, size, point)
    wide, high = standing(row)
    return bounds[0] + across * (bounds[2] - bounds[0] - wide), bounds[1] + down * (bounds[3] - bounds[1] - high)


def _unpin(bounds: Bounds, size: Point, pair) -> Point:
    return (bounds[0] + round(pair[0] * (bounds[2] - bounds[0] - size[0])),
            bounds[1] + round(pair[1] * (bounds[3] - bounds[1] - size[1])))


def one_place(bounds: Bounds, pins: Mapping, sizes: Sizes) -> dict[str, list[float]]:
    """``pins`` with one place for the block. Up to 0.56 every bar and card had a place of its own: the row's is taken,
    else the Remove bar's, else the first of the others, whose row stood right above it. ``sizes``: of the parts as
    they were, by name; one that is not there is taken as the Remove bar."""
    found = {name: list(pair) for name, pair in pins.items() if name == PLACE or name not in NAMES}
    old = next((n for n in ("operations", "remove", *WORKFLOWS, "engine") if n in pins), None)
    row = row_size(sizes)
    if PLACE in found or old is None or not row[0]:
        return found
    size = sizes.get(old) or sizes.get("remove") or row
    x, y = _unpin(bounds, size, pins[old])
    if old == "engine":
        x += size[0] - row[0]
    elif old != "operations":
        y -= row[1] + px(GAP)
    under = (sizes.get("remove") or (0, px(STAND)) if old in ROW else size)[1]
    found[PLACE] = pin_row(bounds, row, clamp(bounds, (row[0], row[1] + px(GAP) + under), (x, y)))
    return found


def place_block(bounds: Bounds, row: Point, pins: Mapping, insets: Bounds) -> tuple[Bounds, Bounds]:
    """(the rectangle the block stands in, ``standing`` tall; where it may be): where the artist has put it, limited by
    the window alone, else at the lower edge of the canvas, centred."""
    size = standing(row)
    if PLACE in pins:
        area = bounds
        x, y = _unpin(bounds, row, pins[PLACE])
    else:
        area = _canvas(bounds, size, insets)
        x, y = max(area[0], area[0] + (area[2] - area[0] - size[0]) // 2), area[3] - size[1]
    x, y = clamp(bounds, (row[0], 0), (x, y))
    return (x, y, x + size[0], y + size[1]), area


def _within(bounds: Bounds, area: Bounds, size: Point, point: Point) -> Point:
    """``point``, moved as little as it takes for ``size`` to lie in ``area``, or in the window where that is too small."""
    fit = size[0] <= area[2] - area[0] and size[1] <= area[3] - area[1]
    return clamp(bounds, size, clamp(area, size, point) if fit else point)


def positions(
    bounds: Bounds, sizes: Sizes, pins: object = None, *, insets: Bounds | None = None, spot: Bounds | None = None,
    row: Point | None = None, foot: int | None = None,
) -> dict[str, Point]:
    """Where each part of the block goes: {name: (x, y)}. The parts keep their arrangement and are placed as one
    rectangle: the tools' row on top, the computer at its right end, the chosen tool's work under the row.

    It stands where the artist has put it (``pins[PLACE]``), else at the lower edge of the canvas, centred; only what
    does not fit there moves it, for this layout alone, and never the row to the side: a card that is too wide goes there
    alone. A card taller than STAND goes on down to ``foot``, the lower edge
    of PhotoCraft's window where that is known, before it takes the row up. The card of a job stands alone at the same edge, or as far from
    the edges as the block was; ``row`` is the size of the row then. ``spot``: where waiting results have changed the
    picture, in screen pixels, where the picture cannot be moved from under the card (make_room). The card then goes to
    the opposite edge when that covers less of it."""
    if not sizes:
        return {}
    saved, gap = clean_pins(pins), px(GAP)
    insets = insets if insets is not None else px(INSETS)
    whole, own = block_size(sizes), row_size(sizes)
    if DOCK in saved:
        saved[PLACE] = pin_dock(bounds, own if own[0] else row or (whole[0], 0), *saved[DOCK], insets)
    if own[0]:
        box, area = place_block(bounds, own, saved, insets)
        if PLACE not in saved:
            left, top, right, bottom = _canvas(bounds, whole, insets)
            area = left, top, right, max(bottom, min(foot, box[1] + whole[1])) if foot is not None else bottom
        left, y = _within(bounds, area, whole, box[:2])
        x = box[0]  # the same for every tool, or a click where a tool's button was a moment ago hits another one
        points = {"operations": (x, y + (own[1] - sizes["operations"][1]) // 2)} if "operations" in sizes else {}
        if "engine" in sizes:
            wide, high = sizes["engine"]
            points["engine"] = x + own[0] - wide, y + (own[1] - high) // 2
        work = _work(sizes)
        if work:
            points[work] = left, y + own[1] + gap
        return points
    # A job's card alone, or parts that are asked for one by one.
    row = row or (whole[0], 0)
    if PLACE in saved:
        area = bounds
        across, along = saved[PLACE]
        high = bounds[3] - bounds[1]
        down = min(1.0, along * (high - row[1]) / max(1, high - standing(row)[1]))
        x, y = _unpin(bounds, whole, (across, down))
        x, y = _within(bounds, bounds, whole, (x, y))
        low = down >= 0.5
    else:
        box, _area = place_block(bounds, row, saved, insets)
        area, low = _canvas(bounds, whole, insets), True
        x, y = _within(bounds, area, whole, ((box[0] + box[2] - whole[0]) // 2, area[3] - whole[1]))
    if spot is not None:
        across = _within(bounds, area, whole, (x, area[1] if low else area[3] - whole[1]))
        if _cover(_box(across, whole), spot) < _cover(_box((x, y), whole), spot):
            x, y = across
    return {name: (x, y) for name in sizes}


NEAR = 70  # design pixels: a line or a notice makes way for PhotoCraft's strip by no more than this up or down


def floating(bounds, size, key, pins, sizes, points, spot=None, top=None, avoid=(), photo=None, area=None):
    """Prefer an unoccupied slot near the trigger, leaving the underlying controls still. With ``spot`` (the changed
    spot in screen pixels), off it where there is room, and off what PhotoCraft shows over its canvas (``avoid``).
    ``top``: where the upper edge of a settings card is that is open already. It stays there, so what is under the
    pointer does not move when lines come or go further down. ``photo`` and ``area``: a line or a notice covers as little
    as it can of the photo, and stays within PhotoCraft's canvas."""
    left, t, r, b = bounds
    w, h = size
    if key in pins:
        u, v = pins[key]
        y = t + round(v * (b - t - h)) if top is None else top
        return clamp(bounds, size, (left + round(u * (r - left - w)), y))
    name = key.removeprefix("panel:")
    gap = px(GAP)
    target = (r - w - px(28), t + max(px(10), (b - t - h) // 2) if top is None else max(t, min(top, b - h)))
    job = next((n for n in WORKFLOWS if n in points and n in sizes), None)
    # Panels open beside the block, not on it: above it, below it where there is no room above and more below.
    work = job or ("remove" if "remove" in points and "remove" in sizes else None)
    parts = [n for n in (*ROW, work) if n and n in points and n in sizes]
    upper = min((points[n][1] for n in parts), default=None)
    lower = max((points[n][1] + sizes[n][1] for n in parts), default=None)
    upward = upper is None or upper - t >= h + gap or upper - t >= b - lower
    edge = upper if upward else lower

    def beside(x):
        return x, (edge - h - gap if upward else edge + gap)

    if name == "compare" and job is not None:
        # Beside the results card it compares, on the bar's open side.
        target = beside(points[job][0] + (sizes[job][0] - w) // 2)
    elif name in {"method", "view", "pixels", "history", "references"}:
        anchor = next((n for n in WORKFLOWS if n in points), "remove")
        x, _y = points.get(anchor, (left + px(22), b - px(80)))
        target = beside(x + (px(320) if name == "pixels" else 0)) if edge is not None else (x, b - px(80) - h - gap)
    elif name == "advanced" and job is not None and edge is not None:
        # The work card's settings, beside its right end where their button is (live, round 3: at the window's right
        # edge they opened 200 to 370 px away from the bar on a 1920 px window, further on a wider one).
        target = beside(points[job][0] + sizes[job][0] - w)
    elif name == "layout" and "operations" in points:
        x, y = points["operations"]
        target = beside(x) if edge is not None else (x, y + sizes["operations"][1] + gap)
    elif name == "said" and "remove" in points:
        # The Remove bar's line, beside the bar (canvas_say.dock), its right edge on the bar's.
        target = beside(points["remove"][0] + sizes["remove"][0] - w)
    elif name == "notice" or name == "said":
        # Beside the bar in use, where the eye already is; else at the top. The line too, once the photo and its bar are gone.
        if parts:
            x = min(points[n][0] for n in parts)
            target = beside(x + (max(points[n][0] + sizes[n][0] for n in parts) - x - w) // 2)
        else:
            target = left + (r - left - w) // 2, t + px(86)
    used = [_box(point, sizes[n]) for n, point in points.items()]
    padded = []
    if spot is not None:
        pad = px(SPOT_PAD)
        padded = [(spot[0] - pad, spot[1] - pad, spot[2] + pad, spot[3] + pad)]
    if name in ("said", "notice") and (avoid or photo) and area is not None and edge is not None:
        # The other side of the block where that spares the photo. Under it a line goes on over PhotoCraft's scroll bar and
        # status bar, as a tall card does: the buttons after Keep lay on the photo of a laptop for want of a few points.
        found, ways = [], [(upper - h - gap, area), (lower + gap, (*area[:3], max(area[3], b)))]
        for y, within in ways if upward else reversed(ways):
            point = _slot(within, size, (target[0], y), [*used, *padded, *avoid], gap, spare=photo, band=(y - px(NEAR), y + px(NEAR)))
            if point is not None:
                found.append(point)
        if found:
            return min(found, key=lambda point: _shared(_box(point, size), photo) if photo else 0)
    for more in dict.fromkeys(((*padded, *avoid), tuple(padded), tuple(avoid), ())):
        point = _slot(bounds, size, target, [*used, *more], gap)
        if point is not None:
            return point
    # With large letters in a small window a few pixels are missing: rather close to the others than on one of them.
    point = _slot(bounds, size, target, used, 0)
    if point is not None:
        return point
    # No free place: the card may cover the work card, never the tools' row with the Computer bar and its
    # Settings button (live, round 4). A card too tall for that is made shorter first (``room``).
    kept = _row_boxes(sizes, points)
    point = _slot(bounds, size, target, kept, gap) if kept else None
    return point or clamp(bounds, size, target)


def corner(bounds: Bounds, size: Point, key: str, pins, sizes: Sizes, points: Mapping[str, Point],
           area: Bounds | None = None, avoid: list[Bounds] | None = None, spot: Bounds | None = None,
           higher: bool = False) -> Point | None:
    """Where the setup's card stands (guide_card): at the top left of PhotoCraft's canvas (``area``), off Roodini's bars,
    off what PhotoCraft shows over its canvas (``avoid``) and off the changed ``spot``; or where the artist has dragged it.
    None where there is no room: the card then waits out of sight and covers nothing. ``higher``: it has to come. For want of a little
    room, with large letters in a small window, it goes up over PhotoCraft's tabs and options then, no farther than to its menus: the
    card somebody reads keeps its corner."""
    left, top, right, bottom = bounds
    if key in pins:
        u, v = pins[key]
        return clamp(bounds, size, (left + round(u * (right - left - size[0])), top + round(v * (bottom - top - size[1]))))
    gap, inset = px(GAP), px(INSETS)
    inside = area or (left + inset[0], top + inset[1], right - inset[2], bottom - inset[3])
    inside = inside[0] + gap, inside[1] + gap, inside[2] - gap, inside[3] - gap
    used = [_box(point, sizes[n]) for n, point in points.items()] + list(avoid or ())
    if spot is not None:
        pad = px(SPOT_PAD)
        used.append((spot[0] - pad, spot[1] - pad, spot[2] + pad, spot[3] + pad))
    for upper in (inside[1], *([(top + inside[1]) // 2] if higher else [])):
        found = None
        if inside[2] - inside[0] >= size[0] and inside[3] - upper >= size[1]:
            found = _slot((inside[0], upper, *inside[2:]), size, inside[:2], used, gap)
        if found is not None:
            return found
    return None


def _row_boxes(sizes, points) -> list[Bounds]:
    return [_box(points[n], sizes[n]) for n in ROW if n in points and n in sizes]


ROOM_LEAST = 240  # design pixels: a card is never made shorter than this to stay off the tools' row
MOST_OF_IT = 0.85  # a card that would show less of itself than this over the row lies on the computer's box instead (``over_computer``)


def over_computer(bounds: Bounds, size: Point, sizes: Sizes, points: Mapping[str, Point], room: int, edge: int | None = None) -> Point | None:
    """Where a card goes that has no more than ``room`` above or below the tools' row: whole, at the right, over the computer's box but
    never on the tools, nor on the card of the open tool. With large letters half of a card is one row of it, and that box is there again
    as soon as the card is closed. ``edge``: where its upper edge is already; it stays there as far as the window lets it. None where
    enough of the card shows beside the row, or where it would lie on one of those."""
    if room >= MOST_OF_IT * size[1] or "operations" not in points or "operations" not in sizes:
        return None
    tools, gap = _box(points["operations"], sizes["operations"]), px(GAP)
    _left, top, right, bottom = bounds
    x = right - size[0] - px(28)
    y = top + max(px(10), (bottom - top - size[1]) // 2) if edge is None else edge
    if x < tools[2] + gap // 2:
        return None
    point, work = clamp(bounds, size, (x, y)), _work(sizes)
    return point if work not in points or _clear(_box(point, size), [_box(points[work], sizes[work])], 0) else None


def room(bounds: Bounds, size: Point, point: Point, sizes: Sizes, points: Mapping[str, Point]) -> int | None:
    """How tall a card placed at ``point`` may be to stay off the tools' row (the tools and the Computer bar with its
    Settings button), where it covers that row now: the taller of the bands above and below the row, less a gap. None
    where it covers nothing of the row, or where that band is too short to be of use (ROOM_LEAST). Only a card as tall
    as the window, at a large Interface size, ever covers the row (live, round 4: the setup card and Manage models at
    150% in a 1440 x 900 window); at 100% nothing moves."""
    row = _row_boxes(sizes, points)
    if not row or _clear(_box(point, size), row, 0):
        return None
    gap = px(GAP)
    top, bottom = min(box[1] for box in row), max(box[3] for box in row)
    band = max(top - gap - bounds[1], bounds[3] - bottom - gap)
    return band if px(ROOM_LEAST) <= band < size[1] else None
