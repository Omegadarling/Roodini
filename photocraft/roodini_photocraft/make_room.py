# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The photo gets what Roodini's toolbars leave free of PhotoCraft's canvas.

PhotoCraft shows a photo it opens whole and in the middle of its canvas, and Roodini's block then lies on its lower part.
The block has one place and stays there (canvas_layout), so the photo makes room: ``Room`` sets PhotoCraft's view, zoom and
centre, once, a little smaller and a little higher, with PhotoCraft's own strip ("Remove background", "Deselect") under it.
PhotoCraft keeps such a view as it is, also while helper tabs come and go.

**What it never does:** touch a view that the person has chosen. It acts on two views alone, the one PhotoCraft makes itself
(just opened, or after Fit on Screen) and the one it has set, and on that one only when the window, the canvas, the block
or the size of the picture has changed. Never while a mouse button is down, a job runs, something is open or unfinished in
PhotoCraft or the first removal is under way (that sets a view of its own, first_lesson); and while results wait only after
Fit on Screen, which asks for the whole picture beside their card.

Whoever zooms in from a view that was set here with the keys or the View menu goes to its middle, as PhotoCraft does it, and
that is the photo's foot: it was moved up. Then what is selected, else the middle of the photo, comes to the middle
(``closer_view``), and what waiting results have changed comes beside their card (``beside_view``). From then on the view is theirs.

When results come and what they have changed lies under their card, because the person has zoomed in, the view moves once as
well: the card stays where the block was, and the changed spot comes out from under it (``show_spot``). The same for a place that
Select's bar speaks of (``show_place``, show_place.py); once Select is left, a photo that was shown whole has its own place again.
Whoever has zoomed in there keeps their size, and once an offer is answered their view is the one it was (``show_theirs``).

While the person has Roodini hidden, a photo that lies as it was set here gets all of the canvas again (``give_back``).

Only where Roodini knows PhotoCraft's window, so on Windows: ``_points`` says None elsewhere, and the photo stays as it is.

The sums are in PhotoCraft's window points. **Threads:** ``Room`` lives on Tk's thread and looks at what the watcher knows
already. Only a view that is to be set asks PhotoCraft anything, on a thread of its own."""

from __future__ import annotations

import threading
import time
from collections.abc import Mapping
from math import hypot
from typing import Any, NamedTuple

from PIL import ImageStat

from . import canvas_layout
from .canvas_pick import RULER, inner, photocraft_on_screen
from .control import ControlError
from .lent_tool import AT_REST, _offered
from .live_rules import SCROLL_BAR
from .menu import RULERS, facts_of, view_of
from .scale import px

PREF = "canvasClearPhoto"  # bar.json, the tick in Toolbar placement: on unless it is False
ASIDE = 0.6  # how much smaller a photo may be for lying in the middle: this share, were it as far off as the canvas is wide and high
# A photo that would have to be made smaller than this share of what it was stays as it is. On a screen of 1366 x 768 it takes 0.49
# of what Fit on Screen shows.
SMALLEST = 0.44
# PhotoCraft's strip is worth less: it keeps its room only as long as the photo has half its size.
WITH_STRIP = 0.5
# Where the photo is smaller than this along its longer side (points), the strip lies out of sight under the row of tools. On a laptop
# of 1536 x 864 its room would take a fifth of the photo's area, and that is what people paint on.
LARGE = 800
MARGIN = 0.97  # of the canvas: about what PhotoCraft's Fit on Screen leaves around a photo
STRIP, STRIP_GAP = (303, 36), 12  # points: PhotoCraft's strip under the photo, and the distance between the two
RESULTS = 620, 210  # design pixels: a job's card with a line under its results
BY = 1.0  # points by which a photo that PhotoCraft has centred may be off the middle
AGAIN = 1.0  # seconds until a view that could not be set is tried once more
TRIES = 5  # such tries, for one view
PATIENT = 10  # while Roodini is hidden it goes on trying, each time after a second more, up to this many
WAITS = 2.0  # seconds that the view of new results waits for a mouse button to be let go
KEPT = 20  # pictures whose views are remembered
# Of a place that is to come into sight in a view of the person's own: as much is enough, and where it has no room for that, so much more
# than is seen now is worth moving the photo.
ENOUGH, MORE = 0.75, 0.25
CLEAR = 0.95  # of what waiting results have changed: so much of it lies beside their card, where it can (``beside_view``)

Box = tuple[float, float, float, float]  # left, top, right, bottom


# ---- the sums ------------------------------------------------------------------------------------------------------------------------


def free(canvas: Box, used: list, gap: float) -> list[Box]:
    """The largest free rectangles of ``canvas`` beside what lies on it, ``gap`` away from everything."""
    left, top, right, bottom = canvas[0] + gap, canvas[1] + gap, canvas[2] - gap, canvas[3] - gap
    used = [(a - gap, b - gap, c + gap, d + gap) for a, b, c, d in used]
    xs = sorted({left, right, *(n for u in used for n in (u[0], u[2]) if left < n < right)})
    ys = sorted({top, bottom, *(n for u in used for n in (u[1], u[3]) if top < n < bottom)})
    found = [(a, b, c, d) for i, a in enumerate(xs) for c in xs[i + 1:] for j, b in enumerate(ys) for d in ys[j + 1:]
             if not any(a < u[2] and u[0] < c and b < u[3] and u[1] < d for u in used)]
    return [f for f in found if not any(g != f and g[0] <= f[0] and g[1] <= f[1] and g[2] >= f[2] and g[3] >= f[3] for g in found)]


def put(thing: tuple, room: tuple, size: tuple, middle: tuple, zoom: float, air: float, center: Any = None) -> tuple[list, list]:
    """(the picture's point that lies in the ``middle`` of the canvas, how far the picture was moved to the left and up) when ``thing``
    ([x, y, width, height] in the picture's pixels) is brought into ``room``, with ``air`` around it where there is any. ``center``:
    that point before, the picture's middle when nothing is said."""
    center, moved = list(center or (size[0] / 2, size[1] / 2)), [0.0, 0.0]
    for axis in (0, 1):
        at, length, low, end = thing[axis], thing[axis + 2], room[axis], room[axis + 2]
        pad = min(air, (end - low - length * zoom) / 2)
        first = middle[axis] + (at - center[axis]) * zoom - pad
        last = middle[axis] + (at + length - center[axis]) * zoom + pad
        moved[axis] = first - low if first < low else last - end if last > end else 0.0
        center[axis] += moved[axis] / zoom
    return center, moved


def on_canvas(zoom: float, center: Any, middle: Any, box: Any) -> Box:
    """Where a box of the picture (left, top, right, bottom) lies with this view."""
    return tuple(middle[i % 2] + (n - center[i % 2]) * zoom for i, n in enumerate(box))


WIDEST_BAR = 1.5 * SCROLL_BAR


class Lies(NamedTuple):
    """How a picture lies in PhotoCraft's window, in its points."""

    scale: float  # window points for one pixel of the picture
    center: tuple[float, float]  # the picture's point in the middle of the canvas
    middle: tuple[float, float]  # that middle
    canvas: Box  # the canvas without its scroll bars and rulers
    size: tuple[int, int]

    def box(self, box: Any) -> Box:
        return on_canvas(self.scale, self.center, self.middle, box)

    @property
    def photo(self) -> Box:
        return self.box((0, 0, *self.size))

    @property
    def home(self) -> tuple[float, float]:
        """Where a picture in the middle of the canvas has its own middle."""
        return (self.canvas[0] + self.canvas[2]) / 2, (self.canvas[1] + self.canvas[3]) / 2

    @property
    def centred(self) -> bool:
        """Whether PhotoCraft shows the whole picture in the middle, as it does after opening it and after Fit on Screen. Whoever
        zooms out from there moves the middle by a few points already: that view is theirs."""
        left, top, right, bottom = self.photo
        photo = (left + right) / 2, (top + bottom) / 2
        ruled = tuple(n + RULER / 2 for n in self.home)  # its rulers show, and nobody has asked about them yet
        return self.whole and any(max(abs(a - b) for a, b in zip(photo, at, strict=True)) <= BY
                                  for at in (self.home, self.middle, ruled))

    @property
    def whole(self) -> bool:
        left, top, right, bottom = self.photo
        return (left >= self.canvas[0] - BY and top >= self.canvas[1] - BY and right <= self.canvas[2] + BY
                and bottom <= self.canvas[3] + BY)

    @property
    def largest(self) -> float:
        """The scale at which the whole picture just fits into the canvas."""
        return min((self.canvas[2] - self.canvas[0]) / self.size[0], (self.canvas[3] - self.canvas[1]) / self.size[1])

    def at(self, scale: float, center: Any) -> Lies:
        return self._replace(scale=scale, center=tuple(center))


def lies(view: Mapping | None, size: Any, bar: float = SCROLL_BAR) -> Lies | None:
    """From the watcher's ``view`` (menu.view_of) and the picture's size. ``bar``: how wide the scroll bars are (``Room.bar``)."""
    try:
        left, top, right, bottom = (float(n) for n in inner(view))
        cx, cy = (float(n) for n in view["center"])
        scale = float(view["zoom"]) / float(view["ppp"])
        wide, high = int(size[0]), int(size[1])
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None
    if scale <= 0 or min(wide, high) <= 0 or right - left <= 2 * SCROLL_BAR or bottom - top <= 2 * SCROLL_BAR:
        return None
    return Lies(scale, (cx, cy), ((left + right) / 2, (top + bottom) / 2), (left, top, right - bar, bottom - bar), (wide, high))


class Block(NamedTuple):
    """What of Roodini's lies over the canvas, in PhotoCraft's window points."""

    solid: tuple  # the block, as every tool has it: off the photo, and off PhotoCraft's strip
    tall: tuple  # a job's card: off the photo
    gap: float  # kept between them and the photo


def _clear(box: Box, used: Any) -> bool:
    return not any(box[0] < u[2] and u[0] < box[2] and box[1] < u[3] and u[1] < box[3] for u in used)


def _under(box: Box, parts: Any) -> bool:
    """Whether one of ``parts`` hides all of it."""
    return any(p[0] <= box[0] and p[1] <= box[1] and box[2] <= p[2] and box[3] <= p[3] for p in parts)


def _strip(photo: Box, strip: Any) -> Box:
    middle = (photo[0] + photo[2]) / 2
    return middle - strip[0] / 2, photo[3] + STRIP_GAP, middle + strip[0] / 2, photo[3] + STRIP_GAP + strip[1]


def _fits(now: Lies, block: Block, strip: Any) -> bool:
    """Whether the photo and the strip under it lie free."""
    photo = now.photo
    return _clear(photo, (*block.solid, *block.tall)) and (not strip or _clear(_strip(photo, strip), block.solid))


def clear_view(now: Lies, block: Block, strip: Any, most: float, least: float) -> Lies | None:
    """The whole photo beside the block, and PhotoCraft's strip (its width and height, None for none) under it: as large as it can be,
    never larger than ``most``, and near the middle. It goes aside only where that makes it clearly larger: an upright photo jumped to
    the right for one percent. None where it would be smaller than ``least``."""
    home = now.at(most, [now.size[i] / 2 - (now.home[i] - now.middle[i]) / most for i in (0, 1)])
    if _fits(home, block, strip):
        return home
    (wide, high), best = now.size, None
    across = hypot(now.canvas[2] - now.canvas[0], now.canvas[3] - now.canvas[1])
    for left, top, right, bottom in free(now.canvas, [*block.solid, *block.tall], block.gap):
        end = bottom
        if strip:  # it may go on lower than the photo, down to the block
            below = [u[1] - block.gap for u in block.solid if u[0] < right and left < u[2] and u[1] >= bottom]
            end = min(bottom, min([now.canvas[3] - block.gap, *below]) - STRIP_GAP - strip[1])
        scale = min(most, (right - left) / wide, (end - top) / high)
        if scale < least:
            continue
        x = max(left, min(now.home[0] - wide * scale / 2, right - wide * scale))
        y = max(top, min(now.home[1] - high * scale / 2, end - high * scale))
        far = hypot(x + wide * scale / 2 - now.home[0], y + high * scale / 2 - now.home[1])
        worth = scale * (1 - ASIDE * far / across)
        if best is None or worth > best[0]:
            best = worth, scale, ((now.middle[0] - x) / scale, (now.middle[1] - y) / scale)
    return now.at(*best[1:]) if best else None


def room_for(now: Lies, block: Block, strip: Any, most: float) -> Lies | None:
    """``clear_view`` for a photo that PhotoCraft showed at ``most``, or, after it has become larger (Expand), would show at the
    least it needs to be seen whole. In a small window the photo comes first: PhotoCraft's strip then lies under the row of tools, or
    wherever it falls. Where there is no room even so, a view that no longer shows all of the photo gives way to one that does, with the
    block on it."""
    most = min(most, now.largest)
    small, half = SMALLEST * most, WITH_STRIP * most
    found = clear_view(now, block, strip, most, min(most, max(half, LARGE / max(now.size)))) if strip else None
    if found is None:
        found = clear_view(now, block, None, most, small)
        if strip and found is not None and not _under(_strip(found.photo, strip), block.solid):
            found = clear_view(now, block, strip, most, half) or found
    found = found or clear_view(now, block._replace(tall=()), None, most, small)
    if found is None and not now.whole:
        found = now.at(MARGIN * most, closer_view(now.at(MARGIN * most, now.center)).center)
    return found


def closer_view(now: Lies, thing: Any = None) -> Lies:
    """As large as ``now``, with the middle of ``thing`` (left, top, right, bottom in the picture; None: of the picture) where a
    picture in the middle of the canvas has its own. No farther than to the edges of the picture: beyond them PhotoCraft puts a view
    right as soon as a tab comes or goes, and the photo would jump."""
    center = []
    for i in (0, 1):
        half, off = (now.middle[i] - now.canvas[i]) / now.scale, (now.middle[i] - now.home[i]) / now.scale
        at = (thing[i] + thing[i + 2]) / 2 if thing else now.size[i] / 2
        center.append(max(half, min(at + off, now.size[i] - half)) if 2 * half < now.size[i] else now.size[i] / 2 + off)
    return now.at(now.scale, center)


def beside_view(now: Lies, cover: Any, spot: Any, gap: float, air: float) -> Lies:
    """``closer_view`` of the changed ``spot`` while the results' card (``cover``) lies over the canvas: its middle, or as far beside
    it as the card takes. What was to be judged at 100% lay under the card, with free room above it."""
    middle, thing = closer_view(now, spot), (spot[0], spot[1], max(1, spot[2] - spot[0]), max(1, spot[3] - spot[1]))
    ways = [now.at(now.scale, put(thing, room, now.size, now.middle, now.scale, air, middle.center)[0]) for room in free(now.canvas, [cover], gap)]

    def worth(way: Lies) -> tuple:
        return round(in_sight(way, [cover], spot), 2), -hypot(way.center[0] - middle.center[0], way.center[1] - middle.center[1])

    # One that PhotoCraft leaves as it is comes first, unless too much stays hidden: what stood at the foot of a photo has to be lifted.
    stay, go = max((middle, *map(righted, ways)), key=worth), max((middle, *ways), key=worth)
    return go if worth(stay)[0] < CLEAR and worth(go)[0] >= worth(stay)[0] + 0.1 else stay


def _parts(now: Lies, covers: list, spot: Any, mask: Any) -> tuple[float, float, float]:
    """(all of ``spot``, what the canvas shows of it, what of that lies under ``covers``), each as an area."""
    box = now.box(spot)
    if mask is not None:
        wide, high = (mask.width / max(1e-6, box[2] - box[0]), mask.height / max(1e-6, box[3] - box[1]))

        def lit(part: Any) -> float:
            """How much of the thing is in ``part`` of the canvas."""
            if part is not box:
                part = [(min, max)[i < 2](part[i], now.canvas[i]) for i in range(4)]
            at = [round((part[i] - box[i % 2]) * (wide, high)[i % 2]) for i in range(4)]
            at = [max(0, min((mask.width, mask.height)[i % 2], n)) for i, n in enumerate(at)]
            return ImageStat.Stat(mask.crop(at)).sum[0] if at[0] < at[2] and at[1] < at[3] else 0.0

        return lit(box), lit(now.canvas), sum(lit(c) for c in covers)
    left, top, right, bottom = (*(max(box[i], now.canvas[i]) for i in (0, 1)), *(min(box[i], now.canvas[i]) for i in (2, 3)))
    whole = max(0.0, right - left) * max(0.0, bottom - top)
    lost = sum(max(0.0, min(right, c[2]) - max(left, c[0])) * max(0.0, min(bottom, c[3]) - max(top, c[1])) for c in covers)
    return (box[2] - box[0]) * (box[3] - box[1]), whole, lost


def hidden(now: Lies, covers: list, spot: Any, mask: Any = None) -> float:
    """How much of ``spot`` (left, top, right, bottom in the picture) lies under ``covers``, 0 to 1 of what the canvas shows of it; 1 as
    well where the canvas shows nothing of it. ``mask``: a small picture of that box, white where the thing is. What hangs on a calendar
    is a strip above it and one below."""
    _whole, seen, lost = _parts(now, covers, spot, mask)
    return min(1.0, lost / seen) if seen > 0 else 1.0


def in_sight(now: Lies, covers: list, spot: Any, mask: Any = None) -> float:
    """How much of all of ``spot`` one sees, 0 to 1."""
    whole, seen, lost = _parts(now, covers, spot, mask)
    return max(0.0, seen - lost) / whole if whole > 0 else 0.0


def spot_view(now: Lies, card: Any, spot: Any, gap: float, air: float, *more: Any) -> Lies | None:
    """The changed ``spot`` (left, top, right, bottom in the picture) out from under the ``card``: moved as little as that takes, and
    smaller only where it does not fit beside it. None where it would have to be much smaller. ``more``: what else it keeps off.
    A photo that is shown whole goes aside only where that makes it clearly larger, as in ``clear_view``: Yuki's fox jumped into the
    right corner for one percent, and left the middle of the window empty."""
    thing = spot[0], spot[1], max(1, spot[2] - spot[0]), max(1, spot[3] - spot[1])
    best, across = None, hypot(now.canvas[2] - now.canvas[0], now.canvas[3] - now.canvas[1]) if now.whole else 0
    for room in free(now.canvas, [card, *more], gap):
        scale = min(now.scale, (room[2] - room[0] - 2 * air) / thing[2], (room[3] - room[1] - 2 * air) / thing[3])
        if scale < SMALLEST * now.scale:
            continue
        center, moved = put(thing, room, now.size, now.middle, scale, air, now.center)
        score = -round(scale * (1 - ASIDE * hypot(*moved) / across) if across else scale, 5), hypot(*moved)
        if best is None or score < best[0]:
            best = score, scale, center
    return now.at(*best[1:]) if best else None


def righted(now: Lies) -> Lies:
    """The view as PhotoCraft leaves it once a tab has come or gone, as with every pick: a picture that is larger than the canvas goes no
    farther than to its edges."""
    center = []
    for i in (0, 1):
        half = (now.middle[i] - now.canvas[i]) / now.scale
        center.append(max(half, min(now.center[i], now.size[i] - half)) if 2 * half < now.size[i] else now.center[i])
    return now.at(now.scale, center)


def moved_view(now: Lies, covers: list, spot: Any, gap: float, air: float, mask: Any = None) -> Lies | None:
    """What ``spot_view`` does, for somebody who has chosen how large the picture is: it is moved, and never smaller. A view that
    PhotoCraft leaves as it is comes first. Where the spot has no room beside ``covers`` its middle comes into the best place, if clearly
    more of it is seen there than now."""
    thing = spot[0], spot[1], max(1, spot[2] - spot[0]), max(1, spot[3] - spot[1])
    ways = [now.at(now.scale, put(thing, room, now.size, now.middle, now.scale, air, now.center)[0]) for room in free(now.canvas, covers, gap)]
    if not ways:
        return None

    def sight(way: Lies) -> float:
        return in_sight(way, covers, spot, mask)

    def worth(way: Lies) -> tuple:
        return round(sight(way), 1), -hypot(way.center[0] - now.center[0], way.center[1] - now.center[1])

    stay, go = max(map(righted, ways), key=worth), max(ways, key=worth)
    found = stay if sight(stay) >= ENOUGH else go
    return found if sight(found) >= sight(now) + MORE else None


# ---- setting it ----------------------------------------------------------------------------------------------------------------------


class _Set(NamedTuple):
    """A view that Roodini has set."""

    zoom: float
    center: tuple[float, float]
    most: float  # what PhotoCraft showed the picture at before, in points for a pixel
    sign: tuple  # the window, the canvas, the block and the picture's size it was made for
    theirs: bool = False  # the person has zoomed in there: it is no longer touched, but for the next steps closer


class _Seen(NamedTuple):
    """The picture as it lay at the last look."""

    key: tuple
    size: tuple
    lay: tuple  # zoom and centre
    ours: bool  # PhotoCraft's own view of it, or the one set here


def _lay(view: Mapping) -> tuple:
    return float(view["zoom"]), tuple(float(n) for n in view["center"])


def _same(one: tuple, other: tuple, off: float = 0.5) -> bool:
    """Whether two (zoom, centre) are one view, ``off`` by no more than that on the screen. PhotoCraft keeps them with fewer
    digits."""
    return (abs(one[0] - other[0]) <= 0.001 * other[0]
            and max(abs(a - b) for a, b in zip(one[1], other[1], strict=True)) * other[0] <= off)


class Room:
    """``Workspace.room``."""

    def __init__(self, ws: Any) -> None:
        self.ws = ws
        self.kept: dict[tuple, _Set] = {}
        self._left: tuple | None = None  # the view and the place of the block for which nothing is to be done
        self._seen: _Seen | None = None
        self._working = False  # a thread is setting a view
        self.made: tuple | None = None  # the last view set here that PhotoCraft has shown: a line beside the bar finds its place anew
        self.bar: float = SCROLL_BAR  # how wide PhotoCraft's scroll bars are (``_measure_bars``)
        self._met: set = set()  # the photos that have been in front
        self._told = ""  # why the last one was not set, for the log
        self._tries, self._not_before = 0, 0.0
        self._since: tuple[Any, float] = None, 0.0  # results that wait for a mouse button, and since when
        self._late = False  # it was held for longer than that
        self._shows: tuple | None = None  # (the picture, the view) that was set for a place Select speaks of
        self._misses, self._back_at = 0, 0.0  # views that could not be given back, and when that is tried again (give_back)
        self._theirs: tuple | None = None  # (the picture, that view, the person's own before it), to be brought back

    @property
    def on(self) -> bool:
        return self.ws.bar.prefs.get(PREF) is not False

    # what the workspace asks -------------------------------------------------------------------------------------------------------

    def look(self, pc: dict, calm: bool, card: Any = None) -> None:
        """At the end of every layout: does the photo have to make room? ``calm``: nothing runs, waits or is being asked. ``card``:
        that is so but for results that wait, and this is where their card lies on the screen."""
        view, doc = pc.get("view"), pc.get("document")
        if "tabs" in pc:  # a photo that is opened again is a new one
            there = {self._key(tab) for tab in (*pc["tabs"], *([doc] if doc else ()))}
            self._moved_up(there)
            self._renamed(view, doc, there)
            self.kept = {key: kept for key, kept in self.kept.items() if key in there}
            self._met &= there
        if not self.on or not view or not doc:
            return
        size = doc.get("width") or 0, doc.get("height") or 0
        key = self._key(doc)
        if list(view.get("document") or ()) != [doc.get("index"), doc.get("name")]:
            return
        self._measure_bars(view, size, key not in self._met)
        self._met.add(key)
        now = lies(view, size, self.bar)
        if now is None:
            return
        lay, kept = _lay(view), self.kept.get(key)
        # Closer or farther from a view of theirs is theirs as well: PhotoCraft leaves its middle to the last digit then, and Fit on
        # Screen does not.
        theirs = kept is not None and kept.theirs and max(abs(a - b) for a, b in zip(lay[1], kept.center, strict=True)) <= 0.02
        ours = not theirs and (now.centred or (kept is not None and _same(lay, (kept.zoom, kept.center))))
        if kept is not None and _same(lay, (kept.zoom, kept.center)) and self.made != (key, kept.zoom, kept.center):
            self.made, self.ws.last_layout = (key, kept.zoom, kept.center), None
        seen = self._seen
        if not ours and seen is not None and seen.key == key and seen.ours and (seen.size != size or _same(lay, seen.lay)):
            ours = True  # Expand has made the picture larger, and PhotoCraft has kept the view as it could
        self._seen = _Seen(key, size, lay, ours)
        if not (calm or card) or self._working or time.monotonic() < self._not_before:
            return
        if not ours:
            if kept is not None and not now.whole and self._zoomed_in(lay, kept):
                self._come_closer(pc, now, key, kept, card)
            return
        if card and not now.centred:
            return
        if self._shows is not None:
            if self.ws.mode == "select" and self._shows[0] == key and _same(lay, self._shows[1]):
                return  # it lies as it does for what Select speaks of
            self._shows = None
        block = self._block(view, card)
        if block is None:
            return
        strip = STRIP if (pc.get("chrome") or {}).get("strip") else None
        sign = tuple(view["canvas"]), tuple(view["window"]), block, size, strip
        if kept is not None and kept.sign == sign and _same(lay, (kept.zoom, kept.center)):
            return
        if self._left == (key, lay, sign):
            return
        # In a small window the view that is set here lies in the middle as well, and is no measure of how large the photo was.
        mine = kept is not None and _same(lay, (kept.zoom, kept.center))
        most = kept.most if mine else now.scale if now.centred or kept is None else kept.most

        def plan(fresh: Lies) -> Lies | None:
            found = room_for(fresh, block, strip, most)
            if found is None and mine:  # larger bars, say, and no room beside them any more: not small and under them as well
                found = room_for(fresh, Block((), (), block.gap), None, most)
            return found

        found = plan(now)
        if found is None or _same(lay, self._units(view, found)):
            self._left = key, lay, sign
            if found is not None:
                self._remember(key, _Set(*lay, most, sign))
            return
        if self._busy():
            return  # the next look

        def done(error: str, lay_now: tuple | None) -> None:
            if lay_now:
                self._tries, self._left = 0, None
                self._remember(key, _Set(*lay_now, most, sign))
                return
            self._tries += 1
            self._not_before = time.monotonic() + AGAIN
            if self._tries >= TRIES:
                self._tries, self._left = 0, (key, lay, sign)

        self._set(view, size, plan, done)

    def _measure_bars(self, view: dict, size: tuple, new: bool) -> None:
        """How wide PhotoCraft's scroll bars are. It does not say so: with "Comfortable" in its Preferences they have 18 points, and
        nothing else that it tells is different. But it shows a ``new`` photo, and any after Fit on Screen, in the middle of what they
        leave free: off the middle of the canvas by half a bar both ways."""
        now = lies(view, size)
        if now is None:
            return
        across, down = ((now.center[i] - now.size[i] / 2) * now.scale for i in (0, 1))
        bar = across + down
        if abs(across - down) <= BY and SCROLL_BAR - BY <= bar <= WIDEST_BAR:
            there = lies(view, size, bar)
            if there is not None and there.whole and (new or abs(there.largest - there.scale) <= 0.002 * there.scale):
                self.bar = bar if bar > SCROLL_BAR + BY else SCROLL_BAR

    def _moved_up(self, there: set) -> None:
        """A tab before pictures without a file was closed, and they have another number now (``_key``), whichever is in front:
        what is known of a view goes along to the one open picture of that name. ``there``: the pictures that are open."""
        for key in [key for key in self.kept if key not in there and isinstance(key[0], int)]:
            now = [other for other in there if other[1] == key[1] and isinstance(other[0], int)]
            if len(now) == 1 and now[0] not in self.kept:
                self.kept[now[0]] = self.kept.pop(key)
                if self._seen is not None and self._seen.key == key:
                    self._seen = self._seen._replace(key=now[0])

    def _renamed(self, view: Any, doc: Any, there: set) -> None:
        """The picture in front was saved under another name: it lies as it lay at the last look, and what is known of its view
        goes along. ``there``: the pictures that are open."""
        seen, key = self._seen, self._key(doc) if doc else None
        if (view and key and seen is not None and seen.key in self.kept and seen.key not in there and key not in self.kept
                and seen.size == (doc.get("width") or 0, doc.get("height") or 0) and seen.lay == _lay(view)):
            self.kept[key], self._seen = self.kept.pop(seen.key), seen._replace(key=key)

    @staticmethod
    def _zoomed_in(lay: tuple, kept: _Set) -> bool:
        """Whether this is the view that was set here, only closer: as the keys and the View menu do it."""
        return lay[0] > 1.001 * kept.zoom and _same(lay, (lay[0], kept.center))

    def _come_closer(self, pc: dict, now: Lies, key: tuple, kept: _Set, card: Any) -> None:
        """The person has zoomed in from the view that was set here: what is selected, or what waiting results have changed,
        comes to the middle, else the middle of the photo."""
        view, (x, y, wide, high) = pc["view"], pc.get("selection") or (0, 0, *now.size)
        spot = self.ws.bar.service.state.snapshot().get("spot") if card and self.ws.results_here(pc) else None
        lay, points = _lay(view), self._points(view) if spot else None

        def closer(lies_now: Lies) -> Lies:
            if points is None:
                return closer_view(lies_now, spot or (x, y, x + wide, y + high))
            return beside_view(lies_now, self._in_points([card], points)[0], spot, px(canvas_layout.GAP) / points[2], px(canvas_layout.SPOT_PAD) / points[2])

        def done(error: str, lay_now: tuple | None) -> None:
            self._tries += 1
            if lay_now is None and self._tries < TRIES:
                self._not_before = time.monotonic() + AGAIN
                return
            self._tries = 0
            self._remember(key, _Set(*(lay_now or lay), kept.most, (), True))

        if _same(lay, self._units(view, closer(now)), SCROLL_BAR):  # from the second step on: no more than half its bars
            done("", lay)
        elif not self._busy():
            self._set(view, now.size, closer, done, lambda other: self._zoomed_in(other, kept))

    def show_spot(self, pc: dict, card: Any, spot: Any, batch: Any) -> bool | None:
        """New results lie under their ``card`` (its box on the screen): the picture moves out from under it, or will as soon as the
        hand lets it. None once that takes long: it still will, and the card makes room meanwhile. False where it cannot."""
        view, doc = pc.get("view"), pc.get("document") or {}
        size = doc.get("width") or 0, doc.get("height") or 0
        now = lies(view, size, self.bar) if self.on and view else None
        points = self._points(view) if now is not None else None
        if points is None:
            return False
        k, under = points[2], self._in_points([card], points)[0]
        found, block = None, self._block(view, card) if now.centred else None
        if block is not None:  # as PhotoCraft shows it, such as after Roodini was hidden meanwhile: it makes room as for the toolbars
            found = room_for(now, block, STRIP if (pc.get("chrome") or {}).get("strip") else None, now.scale)
        if found is None or not _clear(found.box(spot), (under,)):
            found = spot_view(now, under, spot, px(canvas_layout.GAP) / k, px(canvas_layout.SPOT_PAD + 2) / k)
        if found is None:
            return False
        if self._since[0] != batch:
            self._since, self._late = (batch, time.monotonic()), False
        if self._busy() or self._working:
            self.ws._spot = (*self.ws._spot[:2], None)  # the hand may be moving the photo: it need not lie as it does now
            self._late = time.monotonic() - self._since[1] >= WAITS
            return None if self._late else True
        if self._late:  # let go now: there is as much time again to see where the photo lies
            self._since, self._late = (batch, time.monotonic()), False
        zoom, center = self._units(view, found)
        key, seen = self._key(doc), self._seen
        most = self.kept[key].most if key in self.kept else now.scale
        theirs = seen is None or seen.key != key or not seen.ours
        before = self.ws._spot[1]

        def done(error: str, lay_now: tuple | None) -> None:
            if lay_now is None and time.monotonic() - self._since[1] < WAITS:
                self.ws._spot = batch, before, None  # tried again with the next look, however the photo lies then
            elif lay_now is None:
                self.ws.spot_stays(batch)  # the card makes room, as it does where PhotoCraft tells nothing
            elif not theirs:  # it gets its place again when these results are over, and all of the canvas when Roodini is hidden
                self._remember(key, _Set(*lay_now, most, ()))

        # Where the spot will be, before PhotoCraft has shown it so.
        there = canvas_layout.spot_fractions({**view, "zoom": zoom, "center": list(center)}, spot)
        self.ws._spot = batch, there, (zoom, center)
        self._set(view, size, lambda _fresh: found, done)
        return True

    def give_back(self, pc: dict) -> None:
        """With every look while the person has Roodini hidden (``Workspace.sync``): a photo that lies as it was set here gets all of
        the canvas again, as large as it was before. That waits for the hand, for a job of Roodini's and for what is open in PhotoCraft,
        and another photo gets it when it comes to the front. It makes room anew once Roodini is back (``look`` finds it in the
        middle). A view of the person's own stays."""
        view, doc = pc.get("view"), pc.get("document")
        if not self.on or not view or not doc or list(view.get("document") or ()) != [doc.get("index"), doc.get("name")]:
            return
        size = doc.get("width") or 0, doc.get("height") or 0
        now, kept = lies(view, size, self.bar), self.kept.get(self._key(doc))
        if now is None or kept is None or kept.theirs or not _same(_lay(view), (kept.zoom, kept.center)):
            return
        nothing = Block((), (), px(canvas_layout.GAP))
        found = room_for(now, nothing, None, kept.most)
        if found is None or _same(_lay(view), self._units(view, found)):
            return
        if (time.monotonic() < self._back_at or self._working or view.get("dialog") or pc.get("menuOpen")
                or self.ws.bar.service.busy() or self._busy()):
            return  # the next look

        def done(error: str, _lay_now: tuple | None) -> None:
            # The next look may still show the old view; and what stands in the way, such as a transform, can last.
            self._misses = min(self._misses + 1, PATIENT) if error else 0
            self._back_at = time.monotonic() + AGAIN * max(1, self._misses)

        self._set(view, size, lambda fresh: room_for(fresh, nothing, None, kept.most), done)

    def show_place(self, pc: dict, covers: list, spot: Any, part: float, mask: Any = None, failed: Any = None, offer: bool = False) -> bool | None:
        """Select speaks of ``spot`` (left, top, right, bottom in the picture), and more than ``part`` of it lies under ``covers`` (boxes
        on the screen) or none of it is on the canvas: the picture moves out from under them. A view of the person's own is only moved,
        and for an ``offer``, which nobody has asked for, kept for ``show_theirs``. ``mask``: as for ``hidden``. True when it will or need
        not, False where it cannot as it lies now, None for ask again: the hand or a command of Roodini's own is at work this moment.
        ``failed`` is called when PhotoCraft has not done it after all."""
        view, doc = pc.get("view"), pc.get("document") or {}
        size = doc.get("width") or 0, doc.get("height") or 0
        now = lies(view, size, self.bar) if self.on and view else None
        points = self._points(view) if now is not None else None
        if points is None or list(view.get("document") or ()) != [doc.get("index"), doc.get("name")]:
            return False
        boxes = self._in_points(covers, points)
        if not boxes or hidden(now, boxes, spot, mask) <= part:
            return True
        if self._busy() or self._working:
            return None
        k, key, seen, before = points[2], self._key(doc), self._seen, _lay(view)
        gap, air = px(canvas_layout.GAP) / k, px(canvas_layout.SPOT_PAD) / k
        ours = seen is not None and seen.key == key and seen.ours and now.whole
        most = self.kept[key].most if key in self.kept else now.scale

        def plan(fresh: Lies) -> Lies | None:
            return spot_view(fresh, boxes[0], spot, gap, air, *boxes[1:]) if ours else moved_view(fresh, boxes, spot, gap, air, mask)

        if plan(now) is None:
            return False

        def done(error: str, lay_now: tuple | None) -> None:
            if lay_now is None:
                if failed is not None:
                    failed()
            elif ours:  # all of the photo was seen: it gets its place again once Select is left
                self._remember(key, _Set(*lay_now, most, ()))
                self._shows = key, lay_now
            else:
                self._theirs = (key, lay_now, before) if offer else None

        self._set(view, size, plan, done)
        return True

    def show_theirs(self, pc: dict, wanted: bool = True) -> bool:
        """The offer for which a view of the person's own was moved is over: that view again, if nobody has moved the picture since. False:
        ask again. Not ``wanted``: they work on where they are."""
        if self._working:
            return False
        view, doc, kept = pc.get("view"), pc.get("document") or {}, self._theirs
        size = doc.get("width") or 0, doc.get("height") or 0
        now = lies(view, size, self.bar) if kept is not None and wanted and self.on and view and self._key(doc) == kept[0] else None
        ways = [now.at(kept[1][0] / float(view["ppp"]), kept[1][1])] if now is not None else []
        if any(_same(_lay(view), self._units(view, way), 2.0) for way in (*ways, *map(righted, ways))):  # as it was set, or put right since
            if self._busy():
                return False
            zoom, center = kept[2]
            self._set(view, size, lambda fresh: fresh.at(zoom / float(view["ppp"]), center), lambda _error, _lay_now: None)
        self._theirs = None
        return True

    def photo_on_screen(self, pc: dict) -> tuple | None:
        """Where the photo lies, in the screen's pixels; None where that is not known."""
        view, doc = pc.get("view"), pc.get("document") or {}
        now = lies(view, (doc.get("width") or 0, doc.get("height") or 0), self.bar) if view else None
        points = self._points(view) if now is not None else None
        if points is None:
            return None
        return tuple(round((points[0], points[1])[i % 2] + n * points[2]) for i, n in enumerate(now.photo))

    # what it knows -----------------------------------------------------------------------------------------------------------------

    @staticmethod
    def _key(doc: dict) -> tuple:
        return doc.get("path") or doc.get("index"), doc.get("name")

    @staticmethod
    def _units(view: Mapping, found: Lies) -> tuple:
        """(zoom, centre) as ``ui.set`` takes them."""
        return round(found.scale * float(view["ppp"]), 4), tuple(round(n, 1) for n in found.center)

    def to_hand_over(self) -> dict:
        """What the Roodini after an update has to know of the views that were set here, for bar.json; {} for nothing."""
        views = [[*key, *kept.center, kept.zoom, kept.most, kept.theirs] for key, kept in self.kept.items()]
        return {"views": views, "bar": self.bar} if views else {}

    def take_over(self, told: Mapping) -> None:
        """What ``to_hand_over`` of the one before has said. A view that somebody has changed since is theirs, as always."""
        try:
            for where, name, x, y, zoom, most, theirs in told["views"]:
                self.kept.setdefault((where, name), _Set(float(zoom), (float(x), float(y)), float(most), (), theirs is True))
            self.bar = min(WIDEST_BAR, max(SCROLL_BAR, float(told["bar"])))
        except (KeyError, TypeError, ValueError) as err:  # a file that was changed by hand
            print("the views before the update:", err)

    def _remember(self, key: tuple, kept: _Set) -> None:
        self.kept.pop(key, None)
        self.kept[key] = kept
        while len(self.kept) > KEPT:
            self.kept.pop(next(iter(self.kept)))

    def _hands(self) -> bool:
        return self.ws.bar.tether.down(1, 2, 4) is True  # Windows' codes of the mouse buttons

    def _busy(self) -> bool:
        """The hand or a command of Roodini's own is at work in PhotoCraft this very moment."""
        return self._hands() or bool(self.ws.bar.service._operation_lock.locked())

    def _points(self, view: Mapping) -> tuple | None:
        """(left, top, Roodini's pixels for one of PhotoCraft's window points)."""
        client = photocraft_on_screen(self.ws.bar)
        try:
            wide = float(view["window"][0])
            return (client[0], client[1], (client[2] - client[0]) / wide) if client and wide > 0 and client[2] > client[0] else None
        except (KeyError, TypeError, ValueError):
            return None

    @staticmethod
    def _in_points(boxes: list, points: tuple) -> tuple:
        left, top, k = points
        return tuple(tuple(round((n - (left, top)[i % 2]) / k, 1) for i, n in enumerate(box)) for box in boxes)

    def _block(self, view: Mapping, card: Any = None) -> Block | None:
        """Where the block lies for each tool, whichever is open now, and a job's card: so the photo does not move again with the
        next one. ``card``: where that of waiting results lies now."""
        ws, points = self.ws, self._points(view)
        if points is None or ws.bounds is None or not ws.row_parts:
            return None
        row, work = ws.row_parts, ws.work_wide

        def laid(parts: dict, alone: bool = False) -> list:
            found = canvas_layout.positions(ws.bounds, parts, ws.pins, insets=ws.insets, row=canvas_layout.row_size(row) if alone else None)
            return [canvas_layout._box(found[name], parts[name]) for name in parts]

        solid = laid({**row, "remove": (work, px(canvas_layout.STAND))})
        tall = [*laid({"results": (min(px(RESULTS[0]), ws.width), px(RESULTS[1]))}, True), *([card] if card else [])]
        return Block(self._in_points(solid, points), self._in_points(tall, points), px(canvas_layout.GAP) / points[2])

    # on a thread of its own --------------------------------------------------------------------------------------------------------

    def _set(self, view: dict, size: tuple, plan: Any, done: Any, still: Any = None) -> None:
        """Set the view that ``plan`` gives for the picture as it lies now, if it still lies as in ``view``. Then ``done(why not, the
        (zoom, centre) that was set)`` on Tk's thread, one of them empty. ``still``: whether another (zoom, centre) will do as
        well; the zoom is then left alone, as the person may be at the next step."""
        self._working = True
        call_soon = self.ws.bar.call_soon

        def over(error: str, lay: tuple | None) -> None:
            self._working = False
            if error != self._told:
                self._told = error
                log = getattr(getattr(self.ws.bar.service, "app", None), "log", None)
                if error and log is not None:
                    log.info("the photo did not make room: %s", error)
            done(error, lay)

        def run() -> None:
            try:
                error, lay = self._ask(view, size, plan, still)
            except Exception as err:  # noqa: BLE001 - the photo stays as it is, and Roodini goes on
                error, lay = str(err) or type(err).__name__, None
            call_soon(over, error, lay)

        threading.Thread(target=run, name="Roodini makes room", daemon=True).start()

    def _ask(self, view: dict, size: tuple, plan: Any, still: Any = None) -> tuple[str, tuple | None]:
        service = self.ws.bar.service
        client = service.client
        if service._operation_lock.locked() or service.busy():
            # A helper tab may be in front, and the view would be that one's. The lock is not taken here: a run that is started in
            # this moment must not be refused for a view.
            return "a command of Roodini's runs", None
        ui = client.call("ui.inspect")
        session = ui.get("session") or {}
        docs = session.get("documents") or []
        active = next((d for d in docs if d.get("index") == session.get("active")), None)
        now = view_of(ui, active, docs)
        if now is None or now["document"] != view["document"] or not (still(_lay(now)) if still else _same(_lay(now), _lay(view))):
            return "the picture lies otherwise by now", None
        if now["dialog"] or facts_of(ui)["menuOpen"]:
            return "something is open in PhotoCraft", None
        offered = _offered(client.call("ui.menu.list"))  # PhotoCraft tells of a transform in its menus alone (lent_tool)
        told = [offered[item] for item in AT_REST if item in offered]
        if told and not any(told):
            return "something is being transformed", None
        try:
            rulers = client.run("prefs.get", path=RULERS)
        except ControlError:
            rulers = None
        now["rulers"] = (rulers.get("value") if isinstance(rulers, dict) else rulers) is True
        fresh = lies(now, size, self.bar)
        found = plan(fresh) if fresh is not None else None
        if found is None:
            return "there is no room", None
        if self._hands():
            return "a mouse button is down", None
        zoom, center = self._units(now, found)
        client.call("ui.set", **({} if still else {"zoom": zoom}), center=list(center))
        return "", (zoom, center)
