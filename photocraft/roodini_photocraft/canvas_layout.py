# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Placement of the floating Canvas bars, in screen pixels like Tether.rect(). Sizes and positions come in screen
pixels; the margins and gaps here are design pixels, turned into screen pixels with scale.px."""

from __future__ import annotations

from collections.abc import Mapping

from .scale import px

Point = tuple[int, int]
Bounds = tuple[int, int, int, int]  # left, top, right, bottom
Sizes = Mapping[str, Point]
# Place the large, hard-to-fit bars first.
WORKFLOWS = ("generate", "select", "fill", "expand", "results", "progress", "held")
PANELS = ("method", "pixels", "view", "engine", "models", "cloud", "settings", "reconnect",
          "advanced", "references", "history", "layout", "compare", "refine", "notice", "generation", "local_engine",
          "said", "help", "news", "guide", "update")
NAMES = (*WORKFLOWS, "remove", "operations", "engine")
# The one bar (round 3 #20): the tools' row (operations, then the computer at its right) over the work of the chosen
# tool (its card, or the Remove bar), together at the lower edge of the canvas.
ROW = ("operations", "engine")
INSETS = (80, 124, 350, 56)  # tool rail, menus, layers dock, status bar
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
        if (name in NAMES or name in {"panel:" + key for key in PANELS})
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


def _slot(bounds: Bounds, size: Point, target: Point, used: list[Bounds], gap: int) -> Point | None:
    """The nearest free point is on a boundary or in line with the requested position."""
    x, y = clamp(bounds, size, target)
    if _clear(_box((x, y), size), used, gap):
        return x, y
    left, top, right, bottom = bounds
    w, h = size
    xs, ys = {x, left, right - w}, {y, top, bottom - h}
    for x1, y1, x2, y2 in used:
        xs.update((x1 - gap - w, x2 + gap))
        ys.update((y1 - gap - h, y2 + gap))
    candidates = (
        ((a - x) ** 2 + (b - y) ** 2, a, b)
        for a in xs if left <= a <= right - w
        for b in ys if top <= b <= bottom - h and _clear(_box((a, b), size), used, gap)
    )
    best = min(candidates, default=None)
    return best[1:] if best else None


def _canvas(bounds: Bounds, sizes: Sizes, insets: Bounds) -> Bounds:
    """Yield space from the dock and tool rail on small displays before clipping a bar."""
    left, top, right, bottom = bounds
    rail, menus, dock, status = insets
    spare = max(0, right - left - max(w for w, _ in sizes.values()))
    rail = min(rail, spare // 2)
    dock = min(dock, spare - rail)
    width = right - left - rail - dock
    gap = px(GAP)
    needed = sum(h + gap for _, h in sizes.values()) - gap
    for a, b in (("operations", "engine"), ("document", "tools")):
        if a in sizes and b in sizes and sizes[a][0] + gap + sizes[b][0] <= width:
            needed -= min(sizes[a][1], sizes[b][1]) + gap
    spare = max(0, bottom - top - needed)
    status = min(status, spare // 2)
    menus = min(menus, spare - status)
    return left + rail, top + menus, right - dock, bottom - status


SPOT_PAD = 24  # room kept clear around the changed spot, in design pixels
# A canvas wider than WIDE keeps the toolbars in its middle BAND, so they stay together (design pixels).
WIDE, BAND = 1800, 1600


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


def _group(canvas: Bounds, bounds: Bounds, sizes: Sizes, saved: Mapping, spot: Bounds | None, gap: int,
           avoid=()) -> dict:
    """Where the one bar's parts go by default: {name: (x, y)} for the tools' row and the work below it.

    At the lower edge of the canvas, centred, the work under the row, left-aligned with it. When the waiting results'
    changed ``spot`` lies there and the upper edge covers less of it, the whole bar goes to the upper edge (the row on
    top, the work under it). A pinned work card keeps its pin and the row goes just above it (below where there is no
    room); a pinned row keeps its pin and the work goes just below it (above where there is no room)."""
    work = next((n for n in (*WORKFLOWS, "remove") if n in sizes), None)
    left, top, right, bottom = canvas
    ow, oh = sizes.get("operations", (0, 0))
    ew, eh = sizes.get("engine", (0, 0))
    row_w = ow + ew + (gap if ow and ew else 0)
    row_h = max(oh, eh)
    ww, wh = sizes[work] if work else (0, 0)
    width = max(row_w, ww)
    under = wh + gap if work else 0  # the work's room under the row

    def pinned(name):
        u, v = saved[name]
        w, h = sizes[name]
        return bounds[0] + round(u * (bounds[2] - bounds[0] - w)), bounds[1] + round(v * (bounds[3] - bounds[1] - h))

    if work in saved:
        x0, y_work = pinned(work)
        y_row = y_work - gap - row_h
        if y_row < bounds[1]:
            y_row = y_work + wh + gap
    elif "operations" in saved:
        x0, y_row = pinned("operations")
        y_work = y_row + row_h + gap
        if y_work + wh > bounds[3]:
            y_work = y_row - gap - wh
    else:
        x0 = max(left, left + (right - left - width) // 2)
        y_row = max(top, bottom - under - row_h)
        # Over PhotoCraft's floating task bar (``avoid``): the whole bar moves up, to just above it.
        for hole in sorted(avoid, key=lambda box: -box[3]):
            if not _clear((x0, y_row, x0 + width, y_row + row_h + under), [hole], gap):
                y_row = max(top, hole[1] - gap - under - row_h)
        if spot is not None:
            high = top
            box_low = (x0, y_row, x0 + width, bottom)
            box_high = (x0, high, x0 + width, high + row_h + under)
            if high + row_h + under <= bottom and _cover(box_high, spot) < _cover(box_low, spot):
                y_row = high
        y_work = y_row + row_h + gap
    targets = {"operations": (x0, y_row + (row_h - oh) // 2),
               "engine": (x0 + max(row_w, width) - ew, y_row + (row_h - eh) // 2)}
    if work:
        targets[work] = (x0, y_work)
    return targets


def positions(
    bounds: Bounds, sizes: Sizes, pins: object = None, *, insets: Bounds | None = None, spot: Bounds | None = None,
    yield_pins: bool = True, avoid: list[Bounds] | None = None,
) -> dict[str, Point]:
    """Lay out visible bars. A resize can displace a pinned bar without altering its saved position.

    The tools' row, the computer and the chosen tool's work make one bar (``_group``). ``spot``: where waiting
    results changed the picture, in screen pixels. The bar then goes to the top of the canvas when that covers less of
    it than its usual place, and with ``yield_pins`` a pinned job card that would cover it takes its usual places for
    this layout; its saved pin is never changed. ``avoid``: what no bar may cover where
    there is room elsewhere (PhotoCraft's floating task bar, ``holes_on_screen``). On a canvas wider than WIDE the bars
    keep to its middle BAND."""
    if not sizes:
        return {}
    saved = clean_pins(pins)
    if spot is not None and yield_pins:
        for name in [n for n in saved if n in WORKFLOWS and n in sizes]:
            u, v = saved[name]
            w, h = sizes[name]
            x = bounds[0] + round(u * (bounds[2] - bounds[0] - w))
            y = bounds[1] + round(v * (bounds[3] - bounds[1] - h))
            if _cover(_box((x, y), (w, h)), spot):
                del saved[name]
    canvas = _canvas(bounds, sizes, insets if insets is not None else px(INSETS))
    gap = px(GAP)
    if canvas[2] - canvas[0] > px(WIDE):
        spare = (canvas[2] - canvas[0] - px(BAND)) // 2
        canvas = canvas[0] + spare, canvas[1], canvas[2] - spare, canvas[3]
    group = _group(canvas, bounds, sizes, saved, spot, gap, avoid or ())
    result: dict[str, Point] = {}
    used = list(avoid or ())
    for name in sorted(NAMES, key=lambda k: k not in saved):
        if name not in sizes:
            continue
        w, h = sizes[name]
        area = canvas
        if name in saved:
            area = bounds
            u, v = saved[name]
            x = bounds[0] + round(u * (bounds[2] - bounds[0] - w))
            y = bounds[1] + round(v * (bounds[3] - bounds[1] - h))
        else:
            x, y = group[name]  # the one bar (_group)
            if any(n in saved and n in sizes for n in (*ROW, *WORKFLOWS, "remove")):
                area = bounds  # beside a pinned part, wherever that is
        point = _slot(area, (w, h), (x, y), used, gap)
        if point is None and area != bounds:
            point = _slot(bounds, (w, h), (x, y), used, gap)
        if point is None and avoid:
            point = _slot(bounds, (w, h), (x, y), used[len(avoid):], gap)  # no room beside the task bar: over it
        if point is None:
            point = _slot(bounds, (w, h), (x, y), used[len(avoid or ()):], 0) or clamp(bounds, (w, h), (x, y))
        result[name] = point
        used.append(_box(point, (w, h)))
    if saved and not fits(bounds, sizes, result):
        # A pin in the middle of a shrunken window can block both sides of a wide
        # bar. Reflow with defaults for this size only. The pins remain intact.
        return positions(bounds, sizes, insets=insets, spot=spot, yield_pins=yield_pins, avoid=avoid)
    return result


def floating(bounds, size, key, pins, sizes, points, spot=None, top=None):
    """Prefer an unoccupied slot near the trigger, leaving the underlying controls still. With ``spot`` (the changed
    spot in screen pixels), off it where there is room. ``top``: where the upper edge of a settings card is that is open
    already. It stays there, so what is under the pointer does not move when lines come or go further down."""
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
    # The one bar's edge away from the work: just above the tools' row when the row is over the work (the bar at the
    # lower edge), just below the work when the row is at the top. Panels open there, beside the bar, not on it.
    work = job or ("remove" if "remove" in points and "remove" in sizes else None)
    parts = [n for n in (*ROW, work) if n and n in points and n in sizes]
    row = next((n for n in ROW if n in points and n in sizes), None)
    upward = work is None or row is None or points[row][1] <= points[work][1]
    edge = (min(points[n][1] for n in parts) if upward else max(points[n][1] + sizes[n][1] for n in parts)) \
        if parts else None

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
    elif name == "layout":
        x, y = points["operations"]
        target = beside(x) if edge is not None else (x, y + sizes["operations"][1] + gap)
    elif name == "said" and "remove" in points:
        # The Remove bar's line, beside the bar (canvas_say.dock), its right edge on the bar's.
        target = beside(points["remove"][0] + sizes["remove"][0] - w)
    elif name == "notice":
        # Beside the bar in use, where the eye already is; else at the top.
        if parts:
            x = min(points[n][0] for n in parts)
            target = beside(x + (max(points[n][0] + sizes[n][0] for n in parts) - x - w) // 2)
        else:
            target = left + (r - left - w) // 2, t + px(86)
    used = [_box(point, sizes[n]) for n, point in points.items()]
    if spot is not None:
        pad = px(SPOT_PAD)
        padded = (spot[0] - pad, spot[1] - pad, spot[2] + pad, spot[3] + pad)
        point = _slot(bounds, size, target, [*used, padded], gap)
        if point is not None:
            return point
    point = _slot(bounds, size, target, used, gap)
    if point is None:
        # No free place: the card may cover the work card, never the tools' row with the Computer bar and its
        # Settings button (live, round 4). A card too tall for that is made shorter first (``room``).
        kept = _row_boxes(sizes, points)
        point = _slot(bounds, size, target, kept, gap) if kept else None
    return point or clamp(bounds, size, target)


def corner(bounds: Bounds, size: Point, key: str, pins, sizes: Sizes, points: Mapping[str, Point],
           area: Bounds | None = None, avoid: list[Bounds] | None = None, spot: Bounds | None = None) -> Point | None:
    """Where the setup's card stands (guide_card): at the top left of PhotoCraft's canvas (``area``), off Roodini's bars,
    off what PhotoCraft shows over its canvas (``avoid``) and off the changed ``spot``; or where the artist has dragged it.
    None where there is no room: the card then waits out of sight and covers nothing."""
    left, top, right, bottom = bounds
    if key in pins:
        u, v = pins[key]
        return clamp(bounds, size, (left + round(u * (right - left - size[0])), top + round(v * (bottom - top - size[1]))))
    gap, inset = px(GAP), px(INSETS)
    inside = area or (left + inset[0], top + inset[1], right - inset[2], bottom - inset[3])
    inside = inside[0] + gap, inside[1] + gap, inside[2] - gap, inside[3] - gap
    if inside[2] - inside[0] < size[0] or inside[3] - inside[1] < size[1]:
        return None
    used = [_box(point, sizes[n]) for n, point in points.items()] + list(avoid or ())
    if spot is not None:
        pad = px(SPOT_PAD)
        used.append((spot[0] - pad, spot[1] - pad, spot[2] + pad, spot[3] + pad))
    return _slot(inside, size, inside[:2], used, gap)


def _row_boxes(sizes, points) -> list[Bounds]:
    return [_box(points[n], sizes[n]) for n in ROW if n in points and n in sizes]


ROOM_LEAST = 240  # design pixels: a card is never made shorter than this to stay off the tools' row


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
