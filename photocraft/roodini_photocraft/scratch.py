# SPDX-License-Identifier: Apache-2.0
"""A thin line under a wide brush: the scratch in an old photo, the cable on a wall, the wires before the mountains.

Whoever wants a scratch gone paints along it with the brush there is, 69 pixels wide over a line of three, and everything
under the brush was repainted: the great-grandfather got other eyes and another moustache. So a removal looks into the
stroke first. Where a thin line runs along it, the line is what goes, and the rest of the paint is only where to look.

How: the stroke is laid straight along its middle, as an upright strip of the photo (``_unroll``). In it a line is a
narrow place that stands out from both its sides, brighter or darker (``_ridges``), and the best way from the top of the
strip to its end through such places is followed (``_follow``). There is always a best way, also through grass. It is a
line when it stands out nearly everywhere and clearly more than the next best ways do: that tells a scratch across hair
from the hair. And it is a line only, and not the light along a pole, when there are no edges that run along with it
(``_beside``): a pole, an arm, a table leg fill their stroke and end somewhere in it, all the way along.

What fills its stroke is not the only thing that has a line in it. Paint that was made by going back and forth over
something (``_filled``, ``_widest``) follows no line, whatever seam runs through what lies under it. And bulbs hang on a
wire, buttons stand beside the edge of a coat, words above the line under them (``_besides``): then all of it was meant.

What is not sure is said to be so (``Line.sure``): then the removal shows both, the line alone and the whole stroke.

Tried on 2026-12-31 on 1,600 strokes over lines, scratches drawn into copies and things, 20 to 110 px wide, and on 3,360 over
things that were filled by going back and forth: of those only the wires were taken as a line. Chosen by chance after the
numbers below: 220 strokes over drawn scratches, 144 with the line sure or first, 24 not found; 120 over strings of bulbs,
flags and beads, 11 wrongly sure. Pillow only, 0.05 to 0.2 s, 0.4 s in a photo of 24 MP."""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass
from itertools import pairwise

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from . import reach
from .rim import _ring_mean

# All px are for a picture of ``reach.SCALE``, like those in ``reach``.
WIDTHS = (1.5, 3, 5, 8, 12)  # px: how wide a line is looked for. What is wider is a thing
FINE = 40  # px: a stroke is not looked at smaller than this wide, so that a hair in a large scan is still one
LONG = 1.7  # a stroke is about this many times as long as wide, or it is a dab
WIDEST = 160  # px: nobody follows a line with a wider brush. A person who was painted over is long too, and has seams
STEP = 6  # px along the stroke, one piece of the strip
CAP = 48  # levels: what stands out more than this counts no more, or a few specks would outweigh a long faint line
SEEN = 10  # levels a line stands out by to be seen at all
ASIDE = (2, 4)  # levels: what a step aside costs the way through the strip, by one px and by two
STEADY = (3, 10)  # the same once the line is known: it does not turn off to something else that is bright
STROKES = 5  # more pieces of paint than this are dabs over specks: only the largest are looked at
REST = 40, 2  # a patch of paint beside a line that is smaller than a square of so many px is a dab over a speck, and no thing.
# One that hangs together with the line's stroke is a thing from so many times the brush's width squared on
# The verdict (``_verdict``). LINE: how much of the way is a line, against the next best ways; EDGE: how much edges that
# run along with it weigh against the line itself. (sure, perhaps)
LINE = (1.35, 0.92)
EDGE = (0.10, 0.40)
LIKELY = 1.6, 0.05  # a line wider than SLIM is the likelier one from this LINE on, up to this EDGE
LIKELY_SLIM = 1.25, 1.5  # and one that is not: from here on where it is as wide everywhere, and from there on in any case
SEVERAL = 1.2  # and this much of a line it takes to see several: in gravel there is always another one beside the first
UNEVEN = 2.4  # a line of several px that is so many times as wide here as there: the light along a tube, then the tube
SHORT = 170  # px: a stroke shorter than that has too little to tell by: the light on a handlebar is as good a line
CALM = 3  # levels: an edge as faint as that is none
# A round brush drawn once along something leaves a stroke as wide as itself everywhere, also in several goes along the
# same line. A thing filled by going back and forth is wider than the brush, and its outline has the brush's small corners.
HANDY = 20  # px: whoever fills a thing by going back and forth paints it wider than this; a thinner stroke is not asked
BRUSH = 0.6  # of the width of the paint: what no brush so wide can have made, and more of it than GOES of that width
GOES = 0.03  # squared, was filled
# What stands in the stroke besides the line (``_besides``), in px of the strip and levels.
APART, ALIKE = 50, (3, 0.5)  # so far from what lies outside. So many things alike, with so much of all that stands there: a row
STEPS = 5.5  # or so many alike in even steps, times the share of the steps that are even
LOOSE = 60  # px²: beside a line wider than SLIM that is a joint, a clamp, a second cable, and would be left in the air
WRITTEN = 0.7, 0.5  # what has the line's own colour, on calm ground, and is so much of the line: letters, underlined
# A line wider than SLIM px may as well be the light along a pole, or all there is of a pole. It has to be more of a line.
SLIM, LINE_WIDE = 5, (2.3, 0.95)
# Where it is not sure, what is wider than THICK px, or not MUCH narrower than the brush, is no line either: for a branch as thick as an arm
# one result of three took out the light along it. Scratches, wires and cables were 2 to 5 px wide there, a twig 11 and the branch 16.
THICK, MUCH = 10, 4
UNBROKEN, PIECES = 0.8, 0.6  # of the way that has to stand out for a line, and for one that may be a line in pieces
FAINT = 13  # levels a line stands out by on the average, at least
TWIN = 0.75  # another line under the same stroke stands out by this share of the first at least, and has its colour
PAPER, PAPER_WIDE = 190, 10  # of 255 in each colour: the paper that shows through where a photo is scratched; px
CLOSE, PAIR = 12, (0.6, 0.6)  # px: the second wire of a pair runs so near, and needs less of that and of UNBROKEN
GONE = 0.42  # of what the line stood out by that may be left where it was taken out (``remains``). Good repairs: up to 0.18
STAYS = 0.6  # the same where the line alone is one result beside those of all that was painted: only a repair that did nothing
TILE = 24  # px of it that are judged at a time


@dataclass
class Line:
    """What was found: ``mask`` is the line alone (as large as the picture), ``sure`` whether it is only the line that was
    meant. ``first``: whether the line is the likelier one where that is not sure."""

    mask: Image.Image
    sure: bool
    first: bool
    count: int = 1
    width: float = 0.0  # px in the picture
    contrast: float = 0.0  # levels it stands out by
    light: bool = False  # lighter than what lies beside it and only a few px wide: a scratch or a fold, which casts no shadow
    rest: bool = False  # something else was painted over in the same go: a ball on the lawn, the mast the wires hang on (``REST``)

    def words(self) -> str:
        """For the log."""
        what = "a thin line" if self.count == 1 else f"{self.count} thin lines"
        kind = "" if self.sure else ", not sure" + (": the line first" if self.first else ": the whole stroke first")
        return f"{what} in the stroke, about {self.width:.0f} px wide{kind}"


# -- the stroke ---------------------------------------------------------------------------------------------------------


def _solid(mask: Image.Image) -> Image.Image:
    return mask.point([0] * 128 + [255] * 128)


def _disc(mask: Image.Image, radius: float) -> Image.Image:
    """``mask`` grown by a disc of ``radius`` px, or nearly: three boxes, one upon the other."""
    grown = mask
    for wide, high in ((1, 0.38), (0.71, 0.71), (0.38, 1)):
        one = mask
        for axis, by in enumerate((round(radius * wide), round(radius * high))):
            covered = 0
            while covered < by:
                step, before = min(covered + 1, by - covered), one
                for way in (-step, step):
                    moved = Image.new("L", mask.size)
                    moved.paste(before, (way, 0) if axis == 0 else (0, way))
                    one = ImageChops.lighter(one, moved)
                covered += step
        grown = ImageChops.lighter(grown, one)
    return grown


def _filled(core: Image.Image, wide: float, ends) -> bool:
    """Whether the paint ``core``, ``wide`` px at its widest, was made by going back and forth over something (``GOES``).
    ``ends``: on which sides, left, top, right and below, it lies at the picture's edge, which cuts it off."""
    room, size = 24, [max(1, round(side * 40 / wide)) for side in core.size]
    small = _solid(core.resize(size, Image.Resampling.BICUBIC).filter(ImageFilter.GaussianBlur(1.5)))
    paint = Image.new("L", (size[0] + 2 * room, size[1] + 2 * room))
    paint.paste(small, (room, room))
    inner, (width, height) = (room, room, room + size[0], room + size[1]), paint.size
    for side, line, place, over in zip(ends, ((room, 0, room + 1, height), (0, room, width, room + 1), (inner[2] - 1, 0, inner[2], height),
                                              (0, inner[3] - 1, width, inner[3])), ((0, 0), (0, 0), (inner[2], 0), (0, inner[3])),
                                       ((room, height), (width, room), (room, height), (width, room)), strict=True):
        if side:  # past it the paint goes on
            paint.paste(paint.crop(line).resize(over), place)
    kept = reach.dilate(_disc(ImageChops.invert(_disc(ImageChops.invert(paint), 20 * BRUSH)), 20 * BRUSH), 1)  # the stairs of its edge are none
    return ImageChops.subtract(paint, kept).crop(inner).histogram()[255] > GOES * 1600


def _widest(core: Image.Image) -> float:
    """How wide ``core`` is where it is widest, in px. Measured with a square, upright and standing on its corner: a
    stroke that runs aslant looks narrower to one of the two."""
    shrunk = max(1.0, max(core.size) / 384)
    small = _solid(core.resize((max(1, round(core.width / shrunk)), max(1, round(core.height / shrunk))), Image.Resampling.BOX))
    room = Image.new("L", (small.width + 2, small.height + 2))
    room.paste(small, (1, 1))
    low = 0
    for turned in (room, room.rotate(45, expand=True)):
        outside, high = ImageChops.invert(turned), max(low + 1, min(turned.size))
        if low and reach.dilate(outside, low + 1).getextrema()[0]:
            continue  # no wider this way
        while high - low > 1:
            middle = (low + high) // 2
            if reach.dilate(outside, middle).getextrema()[0] == 0:
                low = middle
            else:
                high = middle
    return (2 * low + 1.5) * shrunk


NEAR = tuple((dx, dy, math.hypot(dx, dy)) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy)


def _sweep(inside, start, cost):
    """The cell of ``inside`` farthest from ``start``, the way back from each cell, and what was reached."""
    far, back, heap, last = {start: 0.0}, {}, [(0.0, start)], start
    while heap:
        so_far, here = heapq.heappop(heap)
        if so_far > far[here]:
            continue
        last = here
        for dx, dy, step in NEAR:
            there = (here[0] + dx, here[1] + dy)
            if there in inside:
                total = so_far + step * cost[there]
                if total < far.get(there, math.inf):
                    far[there], back[there] = total, here
                    heapq.heappush(heap, (total, there))
    return last, back, far


def _depths(inside) -> dict:
    """How many cells each cell of ``inside`` lies from the edge."""
    depth, number = {}, 1
    layer = [(x, y) for x, y in inside if not {(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)} <= inside]
    seen = set(layer)
    while layer:
        depth.update(dict.fromkeys(layer, number))
        after = []
        for x, y in layer:
            for there in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if there in inside and there not in seen:
                    seen.add(there)
                    after.append(there)
        layer, number = after, number + 1
    return depth


def _spines(core: Image.Image, wide: float):
    """The middles of the strokes ``core`` is made of, the longest first, each as (its points, its cells), and the size of
    a cell. A crossing or a fork is one stroke along its longest way, and what is left of its arms is another."""
    cell = max(1.0, wide / 9)
    across, down = max(1, round(core.width / cell)), max(1, round(core.height / cell))
    small = core.resize((across, down), Image.Resampling.BOX).tobytes()
    inside = {(x, y) for y in range(down) for x in range(across) if small[y * across + x] >= 110}
    if not inside:
        return [], cell
    depth = _depths(inside)
    top = max(depth.values())
    even = dict.fromkeys(inside, 1.0)
    middle = {spot: 1 + 6 * (1 - value / top) ** 2 for spot, value in depth.items()}  # the way keeps to the middle
    found, rest, around = [], inside, max(2, top + 1)
    disc = [(dx, dy) for dx in range(-around, around + 1) for dy in range(-around, around + 1) if dx * dx + dy * dy <= around * around]
    while rest and len(found) < 2 * STROKES:
        one, _back, reached = _sweep(rest, next(iter(rest)), even)
        part = set(reached)
        one, _back, _far = _sweep(part, one, even)
        end, back, _far = _sweep(part, one, middle)
        way = [end]
        while way[-1] in back:
            way.append(back[way[-1]])
        covered = part & {(x + dx, y + dy) for x, y in way for dx, dy in disc}
        found.append(([((x + 0.5) * cell, (y + 0.5) * cell) for x, y in way], covered))
        rest = rest - covered
    return found, cell


def _even(points, smooth: float):
    """``points`` made STEP apart, without the corners the cells and a shaking hand gave them."""
    spaced, need = [points[0]], float(STEP)
    for (ax, ay), (bx, by) in pairwise(points):
        length, at = math.hypot(bx - ax, by - ay), 0.0
        while length - at >= need:
            at += need
            spaced.append((ax + (bx - ax) * at / length, ay + (by - ay) * at / length))
            need = float(STEP)
        need -= length - at
    if math.dist(spaced[-1], points[-1]) > STEP / 2:
        spaced.append(points[-1])
    count, half = len(spaced), max(1, round(smooth / STEP / 2))
    for _twice in range(2):
        first, last = spaced[0], spaced[-1]
        # Past both ends the way goes on as it came, turned round, so that they stay where they are.
        ahead = [tuple(2 * a - b for a, b in zip(first, spaced[min(count - 1, i)], strict=True)) for i in range(half, 0, -1)]
        after = [tuple(2 * a - b for a, b in zip(last, spaced[max(0, count - 1 - i)], strict=True)) for i in range(1, half + 1)]
        run, size = [*ahead, *spaced, *after], 2 * half + 1
        spaced = [(sum(p[0] for p in run[i:i + size]) / size, sum(p[1] for p in run[i:i + size]) / size) for i in range(count)]
    return spaced


def _turned(points, wide: float) -> int:
    """Where ``points``, STEP apart, turn a corner, or 0. A hand that follows a line turns none: there another stroke
    crosses this one, and the way through the paint has changed from one to the other."""
    span, sharpest, at = max(3, round(0.8 * wide / STEP)), math.cos(math.radians(CORNER)), 0
    for i in range(span, len(points) - span):
        (ax, ay), (x, y), (bx, by) = points[i - span], points[i], points[i + span]
        along = (x - ax) * (bx - x) + (y - ay) * (by - y)
        straight = along / ((math.hypot(x - ax, y - ay) * math.hypot(bx - x, by - y)) or 1.0)
        if straight < sharpest:
            sharpest, at = straight, i
    return at


def _strokes(points, cells, cell: float, wide: float, paint):
    """A way through the ``paint`` as the strokes it is made of, each as (its points STEP apart, its cells)."""
    parts, whole = [_even(points, wide / 2)], []
    while parts and len(parts) + len(whole) < 2 * STROKES:
        part = parts.pop()
        at = _turned(part, wide)
        if not at:
            whole.append(part)
            continue
        for piece in (part[:at + 1], part[at:][::-1]):  # both run into the corner, and straight on through the crossing
            back = min(len(piece) - 1, max(3, round(wide / STEP)))
            (x, y), (fx, fy) = piece[-1 - back // 2], piece[-1 - back]
            length = math.hypot(x - fx, y - fy) or 1.0
            dx, dy, more = (x - fx) / length, (y - fy) / length, (back - back // 2) * STEP
            while more < 4 * wide and (int((x + dx * (more + STEP)) / cell), int((y + dy * (more + STEP)) / cell)) in paint:
                more += STEP
            parts.append(_even([*piece[:-back // 2], (x + dx * more, y + dy * more)], STEP))
    whole += parts
    if len(whole) == 1:
        return [(whole[0], cells)]
    owned: list[set] = [set() for _part in whole]
    for spot in cells:
        middle = ((spot[0] + 0.5) * cell, (spot[1] + 0.5) * cell)
        owned[min(range(len(whole)), key=lambda i: min(math.dist(middle, point) for point in whole[i][::2]))].add(spot)
    return list(zip(whole, owned, strict=True))


def _capped(points, wide: float):
    """``points`` with both ends straight on. The way through the cells ends in a corner of the round end of the stroke,
    and a strip laid along that would lead the line aside, into a child's face."""
    for _twice in range(2):
        points = points[::-1]
        at, length = 0, 0.0
        while at < len(points) - 2 and length < wide / 2:
            length += math.dist(points[at], points[at + 1])
            at += 1
        far, more = at, 0.0
        while far < len(points) - 1 and more < 0.8 * wide:
            more += math.dist(points[far], points[far + 1])
            far += 1
        (x, y), (fx, fy) = points[at], points[far]
        if more > wide / 4:
            points = [(x + (x - fx) * length / more, y + (y - fy) * length / more), *points[at:]]
    return points


def _frames(points):
    """Each point with the direction across the stroke there."""
    found = []
    for i, (x, y) in enumerate(points):
        (ax, ay), (bx, by) = points[max(0, i - 1)], points[min(len(points) - 1, i + 1)]
        length = math.hypot(bx - ax, by - ay) or 1.0
        found.append((x, y, (ay - by) / length, (bx - ax) / length))
    return found


def _unroll(picture: Image.Image, frames, half: int) -> Image.Image:
    """The band of ``picture`` along the stroke as an upright strip, ``half`` px to either side of the middle."""
    width, reach_, mesh = 2 * half + 1, half + 0.5, []
    for i, (a, b) in enumerate(pairwise(frames)):
        corners = (a, -reach_), (b, -reach_), (b, reach_), (a, reach_)
        mesh.append(((0, i * STEP, width, (i + 1) * STEP), tuple(v for f, out in corners for v in (f[0] + f[2] * out, f[1] + f[3] * out))))
    return picture.transform((width, STEP * (len(frames) - 1)), Image.Transform.MESH, mesh, Image.Resampling.BILINEAR)


# -- the line in it -----------------------------------------------------------------------------------------------------


def _shift(strip: Image.Image, right: int) -> Image.Image:
    """``strip`` moved to the right, its edge going on into what comes free."""
    moved = Image.new(strip.mode, strip.size)
    moved.paste(strip, (right, 0))
    if right > 0:
        moved.paste(strip.crop((0, 0, 1, strip.height)).resize((right, strip.height)), (0, 0))
    elif right < 0:
        moved.paste(strip.crop((strip.width - 1, 0, strip.width, strip.height)).resize((-right, strip.height)), (strip.width + right, 0))
    return moved


def _most(picture: Image.Image) -> Image.Image:
    red, green, blue = picture.split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue)


def _ridges(strip: Image.Image) -> list:
    """For each of WIDTHS how far each place stands out from the nearer of its two sides, as (brighter, darker)."""
    calm = strip.filter(ImageFilter.BoxBlur((0, 2)))
    side, found = calm.filter(ImageFilter.BoxBlur((1, 0))), []
    for width in WIDTHS:
        middle, off = calm.filter(ImageFilter.BoxBlur(((width - 1) / 2, 0))), round(width / 2 + 2.5)
        left_, right = _shift(side, off), _shift(side, -off)
        found.append((_most(ImageChops.darker(ImageChops.subtract(middle, left_), ImageChops.subtract(middle, right))),
                      _most(ImageChops.darker(ImageChops.subtract(left_, middle), ImageChops.subtract(right, middle)))))
    return found


def _follow(rows, costs) -> list[int]:
    """The way down through ``rows`` of values that adds up to the most. ``costs``: what a step one aside costs, two, …"""
    width, never = len(rows[0]), -1e9
    best, kept = list(rows[0]), []
    for row in rows[1:]:
        ways = [best]
        for aside, less in enumerate(costs, 1):
            taken = [value - less for value in best]
            ways += [[never] * aside + taken[:-aside], taken[aside:] + [never] * aside]
        kept.append(best)
        best = list(map(sum, zip(map(max, *ways), row, strict=True)))
    x = max(range(width), key=best.__getitem__)
    way, bend = [x], len(costs)
    for row in reversed(kept):
        x = max((row[x + k] - (costs[abs(k) - 1] if k else 0), -abs(k), x + k) for k in range(-bend, bend + 1) if 0 <= x + k < width)[2]
        way.append(x)
    return way[::-1]


def _rows(plane: Image.Image) -> list[bytes]:
    data, width = plane.tobytes(), plane.width
    return [data[start:start + width] for start in range(0, len(data), width)]


def _straight(strip: Image.Image, way, pack: int, half: int) -> Image.Image:
    """``strip`` with each row moved so that ``way`` runs down the middle."""
    moved, y = Image.new(strip.mode, strip.size), 0
    while y < len(way):
        end = y
        while end < len(way) and way[end] == way[y]:
            end += 1
        band = strip.crop((0, pack * y, strip.width, min(strip.height, pack * end)))
        moved.paste(_shift(band, half - way[y]), (0, pack * y))
        y = end
    return moved


def _beside(level: Image.Image, half: int, clear: int) -> list[float]:
    """How strong the edge is that runs along with the line, on its left and on its right, ``clear`` px from it and more:
    the step that is there in three quarters of the length. ``level``: the straightened strip, averaged along the line."""
    side = level.filter(ImageFilter.BoxBlur((1, 0)))
    before, behind = _shift(side, 2), _shift(side, -2)
    steps, found = (_most(ImageChops.subtract(behind, before)), _most(ImageChops.subtract(before, behind))), []
    for left_, right in ((1, half - clear), (half + clear + 1, level.width - 1)):
        strongest = 0.0
        if right - left_ >= 4:
            for plane in steps:
                rows = _rows(plane.crop((left_, 0, right, plane.height)))
                way = _follow([[min(value, 96) for value in row] for row in rows], (4,))
                seen = sorted(row[x] for row, x in zip(rows, way, strict=True))
                strongest = max(strongest, seen[len(seen) // 4] + seen[len(seen) // 2] / 4)
        found.append(strongest)
    return found


BLOCK = 8  # px along the line that its width is measured in
GIVE = 1  # px a line may be wider at one place than it is elsewhere
CORNER = 50  # degrees: what turns more within its own width is two strokes
GAP = 5  # BLOCKs without anything of the line are a gap in it
ASKEW = 0.55  # px aside for each px along: a line that bends away like that from the stroke has ended
ONE_COLOUR = 0.7  # of the line has to have its colour for the rest to be followed by it


def _breadth(level: Image.Image, half: int, width: float):
    """How far the line of about ``width`` px reaches from the middle, for each row of ``level``: [(to the left, to the
    right, how far it stands out)], and whether it goes on where a line of that width should have ended."""
    span, near, limit = round(width / 4), round(width / 2 + 4), round(width / 2 + 4)
    data, across, found, over = level.tobytes(), level.width, [], 0
    for y in range(level.height):
        row = data[3 * across * y:3 * across * (y + 1)]

        def mean(first, last, row=row):
            first, last = max(0, first), min(across, last + 1)
            return [sum(row[3 * first + c:3 * last + c:3]) / max(1, last - first) for c in range(3)]

        core = mean(half - span, half + span)
        sides = [mean(half - near - 3, half - near), mean(half + near, half + near + 3)]
        out, stands = [], []
        for sign, side in ((-1, sides[0]), (1, sides[1])):
            apart = [abs(a - b) for a, b in zip(core, side, strict=True)]
            c = apart.index(max(apart))
            stands.append(apart[c])
            at = 0
            while at < limit and abs(row[3 * (half + sign * (at + 1)) + c] - side[c]) > 0.3 * apart[c]:
                at += 1
            out.append(at)
        over += max(out) >= limit and min(stands) >= SEEN
        found.append((out[0], out[1], min(stands)))
    return found, over / max(1, level.height)


def _settled(found, there, limit: int):
    """How wide the line is drawn at each place: as wide as it is nearly everywhere, give or take ``GIVE`` px, and None
    where there is none. ``there``: how much of the line stands out at each place, in its own colour."""
    count = len(found)
    seen = [one for one, much in zip(found, there, strict=True) if min(one[2], much) >= SEEN] or found
    usual = [_middle([one[side] for one in seen]) for side in (0, 1)]
    drawn = []
    for i in range(count):
        near = [one for one, much in zip(found[max(0, i - 2):i + 3], there[max(0, i - 2):i + 3], strict=True) if min(one[2], much) >= SEEN]
        drawn.append(tuple(min(limit, max(usual[side] - 1, min(usual[side] + GIVE, _middle([one[side] for one in near] or [usual[side]]))))
                           for side in (0, 1)))
    # From where to where it goes: the stretch with the most of it. A scratch ends before the paint does, and beyond its
    # end the way only looks for something else to follow.
    least = SEEN
    best, start, total, reach_ = -1.0, 0, 0.0, (0, count)
    for i, much in enumerate(there):
        total += much - least
        if total < 0:
            total, start = 0.0, i + 1
        elif total > best:
            best, reach_ = total, (start, i + 1)
    # Where nothing of it is to be seen for a while, there is nothing to take out.
    empty = 0
    for i in range(count + 1):
        if i < count and there[i] < SEEN / 2:
            empty += 1
            continue
        if empty >= GAP:
            drawn[i - empty:i] = [None] * empty
        empty = 0
    return [one if reach_[0] <= i < reach_[1] else None for i, one in enumerate(drawn)]


@dataclass
class _Found:
    """What one stroke holds."""

    lines: list  # [(the way in the strip, the settled widths)]
    line: float  # against LINE
    edge: float  # against EDGE
    faint: float  # levels it stands out by on the average
    over: float  # share of it that is wider than a line of its width
    uneven: float  # how many times as wide as at its narrow places it is at its wide ones
    seen: float  # share of the way that stands out
    width: float = 0.0
    one_colour: bool = True
    light: bool = False
    paper: bool = False
    long: int = 0  # px of the strip
    scale: float = 1.0  # px of the picture for one of the strip
    colour: tuple = (0, 0, 0)  # of the first line
    patch: bool = False  # the paint fills something and does not follow a line
    row: bool = False  # things alike stand along it: bulbs, buttons, letters
    loose: float = 0.0  # px² of what stands in the paint besides, and ends in it


def _along(plane: Image.Image, way, pack: int) -> list[list[int]]:
    """What ``plane`` holds along the way, for each of its bands."""
    data, across, bands = plane.tobytes(), plane.width, len(plane.getbands())
    spots = [bands * (min(plane.height - 1, pack * y) * across + x) for y, x in enumerate(way)]
    return [[data[spot + band] for spot in spots] for band in range(bands)]


def _middle(values) -> float:
    return sorted(values)[len(values) // 2]


def _alike(strip: Image.Image, way, pack: int, lighter: bool):
    """The colour of the line, where the strip has it (white), and the strip to read other lines' colours from. A scratch
    is the paper that shows through, and has one colour from end to end; what else stands out in a face has not."""
    calm = strip.filter(ImageFilter.BoxBlur((0, 2)))
    pick = ImageChops.lighter if lighter else ImageChops.darker
    core = pick(pick(_shift(calm, 1), _shift(calm, -1)), calm)  # the way may run a pixel beside its middle
    seen = _along(core, way, pack)
    colour = [_middle(band) for band in seen]
    spread = max(_middle([abs(value - usual) for value in band]) for band, usual in zip(seen, colour, strict=True))
    apart = _most(ImageChops.difference(core, Image.new("RGB", strip.size, tuple(round(value) for value in colour))))
    near = 30 + 2.5 * spread
    return colour, apart.point([round(255 * max(0.0, min(1.0, (near + 40 - value) / 40))) for value in range(256)]), core


def _without(rows, way, clear: int) -> list[bytes]:
    """``rows`` with nothing left along ``way`` and ``clear`` px to either side of it."""
    across = len(rows[0])
    return [row[:max(0, x - clear)] + bytes(min(across, x + clear + 1) - max(0, x - clear)) + row[x + clear + 1:]
            for row, x in zip(rows, way, strict=True)]


def _near(rows, way) -> list[int]:
    """What ``rows`` hold along ``way``, give or take a pixel."""
    return [max(row[max(0, x - 1):x + 2]) for row, x in zip(rows, way, strict=True)]


def _worth(rows, way) -> tuple[float, float]:
    """How much stands out along ``way`` on the average, and the share of it where something does."""
    values = [min(CAP, value) for value in _near(rows, way)]
    return sum(values) / len(values), sum(value >= SEEN for value in values) / len(values)


def _over(strip: Image.Image, way, pack: int, clear: int) -> Image.Image:
    """``strip`` with what lies beside ``way`` drawn over it: another line is no edge of the first."""
    made, y = strip.copy(), 0
    while y < len(way):
        end = y
        while end < len(way) and way[end] == way[y]:
            end += 1
        x = min(strip.width - 1, way[y] + clear + 1)
        band = strip.crop((x, pack * y, x + 1, min(strip.height, pack * end)))
        made.paste(band.resize((2 * clear + 1, band.height)), (way[y] - clear, pack * y))
        y = end
    return made


def _look(strip: Image.Image, inside: Image.Image, half: int) -> _Found:
    """The thin line in ``strip``, or the best there is."""
    pack, ridges = _pack(strip.height), _ridges(strip)
    capped = [min(value, CAP) for value in range(256)]

    def packed(plane):
        return ImageChops.darker(plane, inside).reduce((1, pack))

    def strongest(planes):
        bright, dark = planes[0]
        for one, other in planes[1:]:
            bright, dark = ImageChops.lighter(bright, one), ImageChops.lighter(dark, other)
        return bright, dark

    bright, dark = strongest(ridges)
    raw = packed(ImageChops.lighter(bright, dark))
    raw, rows = _rows(raw), _rows(raw.point(capped))
    by_width = [_rows(packed(ImageChops.lighter(one, other))) for one, other in ridges]

    def width_of(way):
        """The place in WIDTHS of the narrowest that says nearly as much as the best."""
        sums = [sum(_near(rows, way)) for rows in by_width]
        return next(i for i, total in enumerate(sums) if total >= 0.88 * max(sums))

    first = _follow(rows, ASIDE)
    # Once more, now that its colour is known: where the scratch is lost on a white collar the way goes straight on, and
    # not round by the edge of the collar. And as wide as it is: beside the bridge of a nose it hardly stands out, and
    # the nose does.
    lighter = sum(a >= b for a, b in zip(_along(bright, first, pack)[0], _along(dark, first, pack)[0], strict=True)) / len(rows)
    colour, alike, core = _alike(strip, first, pack, lighter >= 0.5)
    bright, dark = strongest(ridges[:width_of(first) + 2])
    one_colour = sum(value >= 128 for value in _along(alike, first, pack)[0]) >= ONE_COLOUR * len(rows)
    if one_colour:
        plane = bright if lighter >= 0.85 else dark if lighter <= 0.15 else ImageChops.lighter(bright, dark)
        own = packed(plane).point(capped)
        own = _rows(ImageChops.multiply(own, alike.resize(own.size, Image.Resampling.BOX)))
    else:  # light in one part and dark in another
        own = _rows(packed(ImageChops.lighter(bright, dark)).point(capped))
    ways = [_follow(own, STEADY)]
    strength, seen = _worth(raw, ways[0])
    # A second line, or a third, is one that stands out as much, all the way, and has the first one's colour.
    clear, mine = round(WIDTHS[width_of(ways[0])] / 2 + 2.5), own
    for _more in (1, 2):
        mine = _without(mine, ways[-1], clear)
        way = _follow(mine, STEADY)
        much, there = _worth(mine, way)
        least = PAIR if _middle([abs(a - b) for a, b in zip(way, ways[0], strict=True)]) <= CLOSE else (TWIN, UNBROKEN)
        if (much < least[0] * strength or there < least[1]
                or max(abs(a - _middle(b)) for a, b in zip(colour, _along(core, way, pack), strict=True)) > 40):
            break
        ways.append(way)
    # What else stands out in the stroke as a line would: the next best way but one, for the very next is often the
    # other side of the same thing.
    if len(ways) == 1:
        rest = _without(rows, first, 6)
        rest = _without(rest, _follow(rest, ASIDE), 6)
    else:  # between two light lines there is a dark one
        rest = _rows(packed(strongest(ridges)[lighter < 0.5]).point(capped))
    for way in ways:
        rest = _without(rest, way, 6)
    rival = _worth(rest, _follow(rest, ASIDE))[0]
    line = min(much * there for much, there in (_worth(raw, way) for way in ways)) / (8 + rival)
    found = _measured(strip, half, pack, ways, [WIDTHS[width_of(way)] for way in ways], own, raw, line, strength, seen)
    found.one_colour, found.long, found.light = one_colour, strip.height, lighter >= 0.85 and found.width <= SLIM
    found.paper = lighter >= 0.5 and min(colour) >= PAPER
    found.colour = tuple(round(value) for value in colour)
    return found


CELL = 3  # px of the strip: how finely it is looked at for what stands beside the line


def _besides(found: _Found, strip: Image.Image, inside: Image.Image, half: int) -> None:
    """What stands in the paint besides the line, clear of what lies outside it, and ends in it (``found.row``,
    ``found.loose``): the bulbs of a string of lights, the buttons beside the edge of a coat, the joint of a lamp. Of a
    face there is much as well, but hardly ever three things alike and little else, or many in even steps."""
    across, down = strip.width // CELL, strip.height // CELL
    if down < 4:
        return
    small = strip.resize((across, down), Image.Resampling.BOX)
    painted = inside.resize((across, down), Image.Resampling.BOX).tobytes()
    margin = max(2, round(max(8, half / 3) / CELL / 1.3))
    outside = [small.crop((a, 0, b, down)).resize((1, down), Image.Resampling.BOX).filter(ImageFilter.BoxBlur((0, 6))).resize(small.size)
               for a, b in ((0, margin), (across - margin, across))]
    far = ImageChops.darker(*(_most(ImageChops.difference(small, side)) for side in outside)).tobytes()
    own = _most(ImageChops.difference(small, Image.new("RGB", small.size, found.colour))).tobytes()
    pack = _pack(strip.height)
    middles = [[way[min(len(way) - 1, y * CELL // pack)] / CELL for way, _widths in found.lines] for y in range(down)]

    def clear(by):
        """The paint, without the line and ``by`` px to either side of it."""
        off = (found.width / 2 + by) / CELL + 0.5
        return {y * across + x for y in range(down) for x in range(across)
                if painted[y * across + x] >= 128 and all(abs(x - middle) > off for middle in middles[y])}

    beside = clear(3)  # as far as its border goes
    inner = {spot for spot in range(across + 1, across * (down - 1) - 1) if spot % across not in (0, across - 1)
             and painted[spot - 1] >= 128 and painted[spot + 1] >= 128}

    def described(spots):
        """(how large, how far beside the line, how far down, its colour), or None: too large, a sliver, or cut off by the paint."""
        size, xs, ys = len(spots), [spot % across for spot in spots], [spot // across for spot in spots]
        wide, high = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
        if size * CELL**2 < 54 or size <= 0.4 * wide * high or max(wide, high) > 2.5 * min(wide, high) or len(inner.intersection(spots)) < 0.8 * size:
            return None
        colour = [sum(band) / size for band in zip(*(small.getpixel((x, y)) for x, y in zip(xs, ys, strict=True)), strict=True)]
        return size, sum(xs) / size - middles[sum(ys) // size][0], sum(ys) / size, colour

    def like(one, other, size, colour):
        return (one[0] / size <= other[0] <= size * one[0] and abs(one[1] - other[1]) * CELL <= 6
                and max(abs(a - b) for a, b in zip(one[3], other[3], strict=True)) <= colour)

    # What stands out from both sides of the stroke. A speck does not count, nor what goes on outside.
    total, written, things = 0, 0, []
    for spots in _patches({spot for spot in beside if far[spot] > APART}, across):
        if len(spots) >= 4 and len(inner.intersection(spots)) > 0.7 * len(spots):
            total += len(spots)
            written += len(spots) if _middle([own[spot] for spot in spots]) <= 30 else 0
            things.append(described(spots))
    things = [thing for thing in things if thing]
    alike = max(([other[0] for other in things if like(one, other, 2, 40)] for one in things), key=len, default=[])
    calm = sum(far[spot] <= 15 for spot in beside) >= WRITTEN[0] * len(beside)
    found.loose = total * CELL**2
    found.row = ((len(alike) >= ALIKE[0] and sum(alike) >= ALIKE[1] * total)
                 or (calm and written * CELL**2 >= WRITTEN[1] * found.width * strip.height))
    if found.row:
        return
    # On a lively ground much else stands out. But bulbs, flags and beads hang in even steps, each of one colour.
    things = [described(spots) for spots in _patches(clear(1), across, small.tobytes(), len(beside) // 8)]
    things = [thing for thing in things if thing]
    for one in things:
        row = sorted(other[2] for other in things if like(one, other, 1.6, 25))
        steps = [b - a for a, b in pairwise(row) if b - a > 1]
        if len(steps) >= 4:
            step = _middle(steps)
            even = sum(0.75 * step <= value <= 1.25 * step or 1.6 * step <= value <= 2.4 * step for value in steps)
            if len(row) * even / len(steps) >= STEPS:
                found.row = True
                return


def _patches(spots: set, across: int, colours: bytes | None = None, most: int = 1 << 30) -> list:
    """The pieces ``spots`` fall into, side by side in rows of ``across``. ``colours``: and each of one colour, none larger
    than ``most``."""
    rest, found = set(spots), []
    for first in sorted(rest):
        if first not in rest:
            continue
        rest.remove(first)
        piece, i = [first], 0
        if colours is not None:
            red, green, blue = colours[3 * first:3 * first + 3]
        while i < len(piece):
            spot = piece[i]
            i += 1
            for there in (spot - 1, spot + 1, spot - across, spot + across):
                if there in rest and (colours is None or (abs(colours[3 * there] - red) <= 22 and abs(colours[3 * there + 1] - green) <= 22
                                                          and abs(colours[3 * there + 2] - blue) <= 22)):
                    rest.remove(there)
                    piece.append(there)
        if len(piece) <= most:
            found.append(piece)
    return found


def _measured(strip, half: int, pack: int, ways, wide, own, raw, line: float, strength: float, seen: float) -> _Found:
    """How wide the lines are at each place, from where to where they go, and what runs along beside them."""
    drawn, edges, over, widths, uneven = [], [], [], [], []
    for way, width in zip(ways, wide, strict=True):
        alone = strip
        for other in ways:
            if other is not way:
                alone = _over(alone, other, pack, round(width / 2 + 2))
        straight = _straight(alone, way, pack, half)
        level = straight.resize((straight.width, max(4, straight.height // BLOCK)), Image.Resampling.BOX)
        breadth, wider = _breadth(level, half, width)
        much = _near(own, way)
        ends = [round(i * len(way) / level.height) for i in range(level.height + 1)]
        there = [sum(much[a:b]) / max(1, b - a) for a, b in pairwise(ends)]
        # Where it turns off sideways it is hardly the same line any more: what comes after has to be worth it.
        for i in range(len(there)):
            low, high = max(0, i - 1), min(len(there), i + 2)
            if abs(way[ends[low]] - way[min(len(way), ends[high]) - 1]) > ASKEW * BLOCK * (high - low):
                there[i] = -2.0 * CAP
        limit = round(width / 2 + 4)
        settled = _settled(breadth, there, limit)
        reached = [one[0] + one[1] + 1 for one in settled if one]
        widths.append(_middle(reached) if reached else width)
        beside = [max(0.0, value - CALM) for value in _beside(level, half, max(limit, round(widths[-1] / 2 + 3)))]
        stands = sum(min(120, value) for value in _near(raw, way)) / len(way)
        drawn.append((way, settled))
        edges.append((min(beside) + 0.35 * max(beside)) / max(12.0, stands))
        over.append(wider)
        spans = [one[0] + one[1] + 1 for one, enough in zip(breadth, there, strict=True) if min(one[2], enough) >= 2 * SEEN]
        spans = sorted(_middle(spans[max(0, i - 2):i + 3]) for i in range(len(spans))) or [1]
        uneven.append(spans[len(spans) * 9 // 10] / spans[len(spans) // 10])
    return _Found(drawn, line, max(edges), strength, max(over), max(uneven), seen, max(widths))


def _verdict(found: _Found) -> int:
    """0: no line. 1: perhaps, the whole stroke is likelier. 2: perhaps, and likelier than not. 3: a line, and nothing else."""
    slim, paper = found.width <= SLIM, found.paper and found.width <= PAPER_WIDE
    sure, perhaps = LINE if slim else LINE_WIDE
    if len(found.lines) > 1:
        perhaps = max(perhaps, SEVERAL)
    if found.faint < FAINT or found.seen < PIECES or found.line < perhaps or found.edge > EDGE[1]:
        return 0
    calm = found.edge <= (EDGE[0] if slim else LIKELY[1])
    hangs = found.row or (not slim and not paper and found.loose >= LOOSE)
    alike = found.one_colour and (found.width < SLIM or found.uneven <= UNEVEN)
    if found.edge > 2 * EDGE[0] or found.over >= 0.3 or (found.seen < UNBROKEN and not slim) or (hangs and not paper):
        verdict = 1
    elif found.line >= sure and calm and alike and not hangs and found.seen >= UNBROKEN and found.long >= SHORT:
        verdict = 3
    elif paper:  # hardly anything that is long and thin is as white as paper
        verdict = 2 if slim or calm else 1
    elif not calm or found.long < SHORT / 2:
        verdict = 1
    elif slim:
        verdict = 2 if found.line >= LIKELY_SLIM[1] or (found.line >= LIKELY_SLIM[0] and found.uneven <= UNEVEN) else 1
    else:  # several pixels wide and hardly more of a line than what else is there: more often a thing than not
        verdict = 2 if found.line >= LIKELY[0] else 1
    # Whoever filled something by going back and forth meant all of it, whatever seam runs through it.
    return verdict if not found.patch else 1 if verdict == 3 else 0


def _draw(mask: Image.Image, frames, found: _Found, half: int, pack: int, scale: float, origin) -> None:
    """The lines of one stroke into ``mask``, which is as large as the picture."""
    draw = ImageDraw.Draw(mask)

    def spot(y: float, x: float):
        at = min(len(frames) - 1.001, y / STEP)
        i = int(at)
        a, b, t = frames[i], frames[i + 1], at - i
        px, py, nx, ny = (one + (two - one) * t for one, two in zip(a, b, strict=True))
        return ((px + nx * (x - half)) * scale + origin[0], (py + ny * (x - half)) * scale + origin[1])

    for way, widths in found.lines:
        height, rows = STEP * (len(frames) - 1), []
        for i, x in enumerate(way):
            y = min(height, pack * (i + 0.5))
            wide = widths[min(len(widths) - 1, int(y * len(widths) / height))]
            rows.append(None if wide is None else (spot(y, x - wide[0] - 0.5), spot(y, x + wide[1] + 0.5)))
        if rows[0]:  # to the very ends of the paint
            wide = widths[0]
            rows.insert(0, (spot(0, way[0] - wide[0] - 0.5), spot(0, way[0] + wide[1] + 0.5)))
        if rows[-1]:
            wide = widths[-1]
            rows.append((spot(height, way[-1] - wide[0] - 0.5), spot(height, way[-1] + wide[1] + 0.5)))
        for one, two in pairwise(rows):
            if one and two:
                draw.polygon([one[0], one[1], two[1], two[0]], fill=255)
                draw.line([one[0], two[0]], fill=255)
                draw.line([one[1], two[1]], fill=255)


def _crop(picture: Image.Image, box, scale: float) -> Image.Image:
    """``picture`` in ``box``, ``scale`` times smaller, and mirrored where the box reaches past its edge."""
    size = tuple(round((box[i + 2] - box[i]) / scale) for i in (0, 1))
    inner = (max(0, box[0]), max(0, box[1]), min(picture.width, box[2]), min(picture.height, box[3]))
    left_, top = round((inner[0] - box[0]) / scale), round((inner[1] - box[1]) / scale)
    if scale > 1:
        wide = max(1, min(size[0] - left_, round((inner[2] - inner[0]) / scale)))
        high = max(1, min(size[1] - top, round((inner[3] - inner[1]) / scale)))
        part = picture.resize((wide, high), Image.Resampling.BOX, box=inner)
    else:
        part = picture.crop(inner)
        wide, high = part.size
    part = part.convert("RGB")
    if part.size == size:
        return part
    whole = Image.new("RGB", size)
    whole.paste(part, (left_, top))
    if left_:
        whole.paste(ImageOps.mirror(part.crop((0, 0, min(wide, left_), high))), (left_ - min(wide, left_), top))
    if (more := min(wide, size[0] - left_ - wide)) > 0:
        whole.paste(ImageOps.mirror(part.crop((wide - more, 0, wide, high))), (left_ + wide, top))
    if top:
        room = min(high, top)
        whole.paste(ImageOps.flip(whole.crop((0, top, size[0], top + room))), (0, top - room))
    if (more := min(high, size[1] - top - high)) > 0:
        whole.paste(ImageOps.flip(whole.crop((0, top + high - more, size[0], top + high))), (0, top + high))
    return whole


def _pack(height: int) -> int:
    """How many rows of a strip ``height`` px long are looked at as one: the time goes with their number."""
    return 2 if height < 900 else 3 if height < 1350 else 4


def find(visible: Image.Image, selection: Image.Image | None, trace: list | None = None) -> Line | None:
    """The thin line that runs along what was painted, or None: none there, not a stroke, or not to be told apart.

    ``selection`` is what somebody painted by hand; an outline of Select's is never asked about. What was painted besides,
    a stain beside the scratch, stays in the line's mask as it was painted. ``trace`` gets what was measured."""
    from .pieces import pieces

    box = selection.getbbox() if selection is not None else None
    if box is None or selection.size != visible.size:
        return None
    pixel = max(1.0, reach.unit(visible.size))
    core = _solid(selection.crop(box))
    parts = pieces(core, block=max(4, round(4 * pixel)))
    if not parts or len(parts) > 4 * STROKES:
        return None
    mask, verdicts, told, lined, rest = Image.new("L", visible.size), [], [], 0, False
    for number, part in enumerate(parts):
        there = part.getbbox()
        inner = (box[0] + there[0], box[1] + there[1])
        stroke = part.crop(there)
        found = _stroke(visible, stroke, inner, pixel, mask, trace) if number < STROKES else None
        if found is None:
            mask.paste(255, inner, stroke)
            rest = rest or stroke.histogram()[255] >= (REST[0] * pixel) ** 2
            continue
        lined += stroke.histogram()[255]
        rest = rest or found[2]
        verdicts.append(found[0])
        told += found[1]
    # A line beside a much larger patch: the patch is what was meant, and the paint as it is does for both.
    if not verdicts or lined < 0.5 * core.histogram()[255]:
        return None
    least = min(verdicts)
    return Line(mask, least == 3, least >= 2, sum(len(one.lines) for one in told), max(one.width for one in told) * told[0].scale,
                min(one.faint for one in told), all(one.light for one in told), rest)


def _stroke(visible, core, origin, pixel: float, mask: Image.Image, trace):
    """The lines in one piece of paint, drawn into ``mask``: (the verdict, [_Found], whether a thing hangs together with them), or
    None where there is none."""
    wide = _widest(core)
    if wide > WIDEST * pixel:
        return None
    ends = (origin[0] <= 0, origin[1] <= 0, origin[0] + core.width >= visible.width, origin[1] + core.height >= visible.height)
    patch = wide >= HANDY * pixel and _filled(core, wide, ends)  # enlarged to be looked at, a thin one is many times the photo
    scale = max(1.0, min(pixel, wide / FINE))
    margin = round(wide * 0.6 + 14 * scale)
    # A whole number of cells, so that a place in the small copy is that place in the photo.
    size = tuple(math.ceil((side + 2 * margin) / scale) for side in core.size)
    around = (origin[0] - margin, origin[1] - margin)
    place = (*around, around[0] + round(size[0] * scale), around[1] + round(size[1] * scale))
    picture = _crop(visible, place, scale)
    paint = Image.new("L", (place[2] - place[0], place[3] - place[1]))
    paint.paste(core, (margin, margin))
    if scale > 1:
        paint = _solid(paint.resize(size, Image.Resampling.BOX))
    wide /= scale
    spines, cell = _spines(paint, wide)
    if not spines:
        return None
    half = round(wide / 2 + max(8, wide / 4))
    verdicts, told, kept, looked = [], [], set(), False
    covered = set().union(*(held for _way, held in spines))
    for points, cells in [stroke for way, held in spines if len(way) > 3 for stroke in _strokes(way, held, cell, wide, covered)]:
        long_ = sum(math.dist(a, b) for a, b in pairwise(points))
        area = len(cells) * cell * cell
        if long_ * long_ < LONG * area or area < (1.2 * wide * wide if looked else 0) or len(points) < 4:
            # A bulge at the side of the stroke is the hand's; a real patch stays painted.
            if area > 0.75 * wide * wide:
                kept |= cells
            continue
        frames = _frames(_even(_capped(points, wide), wide))
        if len(frames) < 6:
            continue
        strip, inside = _unroll(picture, frames, half), _solid(_unroll(paint, frames, half))
        found = _look(strip, inside, half)
        found.scale, found.patch = scale, patch
        verdict = _verdict(found)
        if verdict > 1:
            _besides(found, strip, inside, half)
            verdict = _verdict(found)
        if verdict in (1, 2) and not (found.paper and found.width <= PAPER_WIDE) and found.width > min(THICK * pixel / scale, wide / MUCH):
            verdict = 0  # a branch, or the light along it: they meant all of it
        looked = True
        if trace is not None:
            trace.append((verdict, found, strip, half, frames))
        if not verdict:
            kept |= cells
            continue
        verdicts.append(verdict)
        told.append(found)
        _draw(mask, frames, found, half, _pack(strip.height), scale, around)
    if not looked or not verdicts:
        return None
    if kept:
        spots = Image.new("L", (max(1, round(paint.width / cell)), max(1, round(paint.height / cell))))
        for spot in kept:
            spots.putpixel(spot, 255)
        rest = ImageChops.darker(paint, reach.dilate(spots, 1).resize(paint.size, Image.Resampling.NEAREST))
        if rest.size != (place[2] - place[0], place[3] - place[1]):
            rest = rest.resize((place[2] - place[0], place[3] - place[1]), Image.Resampling.NEAREST)
        whole = Image.new("L", mask.size)
        whole.paste(rest, place[:2])
        mask.paste(255, (0, 0), whole)
    return min(verdicts), told, len(kept) * cell * cell >= REST[1] * wide * wide


def around(line: Line, size) -> tuple[int, int, int, int]:
    """The part of a picture of ``size`` that ``left`` looks at."""
    box, margin = line.mask.getbbox() or (0, 0, 1, 1), round(24 * max(1.0, reach.unit(size)))
    return max(0, box[0] - margin), max(0, box[1] - margin), min(size[0], box[2] + margin), min(size[1], box[3] + margin)


def left(line: Image.Image, before: Image.Image, after: Image.Image, pixel: float = 1.0, sure: bool = True) -> bool:
    """Whether the ``line`` still stands out in ``after`` as it did in ``before`` (all three ``around`` it): a repair that
    kept the picture's faces and took the line is the good one, however little it changed. ``pixel``: ``reach.unit`` of the
    whole picture. ``sure``: ``Line.sure``."""
    return remains(line, before, after, pixel) > (GONE if sure else STAYS)


def remains(line: Image.Image, before: Image.Image, after: Image.Image, pixel: float = 1.0) -> float:
    """How much of the ``line`` is left, 0 to 1 (``left``): how far its place still lies towards the line's colour from what
    lies on both sides of it, stretch by stretch. In fur, in leaves and along an edge the photo itself lies there now and
    then, and a repair that brings that back is a perfect one: what the places right beside the line show as well does not
    count."""
    chosen, old, new = _solid(line), before.convert("RGB"), after.convert("RGB")
    if pixel > 1:
        size = tuple(max(1, round(side / pixel)) for side in chosen.size)
        chosen = chosen.resize(size, Image.Resampling.BOX).point(lambda value: 255 if value >= 96 else 0)
        old, new = old.resize(size, Image.Resampling.BOX), new.resize(size, Image.Resampling.BOX)
    beside = ImageChops.subtract(reach.dilate(chosen, 9), reach.dilate(chosen, 4))
    ground = _ring_mean(old, beside, 9)[0].tobytes()
    taken, across, there, now = chosen.tobytes(), chosen.width, old.tobytes(), new.tobytes()
    tiles: dict = {}
    for spot in (spot for spot, value in enumerate(taken) if value):
        tiles.setdefault((spot % across // TILE, spot // across // TILE), []).append(spot)
    spans = {tile: (min(spot % across for spot in spots), max(spot % across for spot in spots),
                    min(spots) // across, max(spots) // across) for tile, spots in tiles.items()}
    stood = remained = 0.0
    for (x, y), spots in tiles.items():
        near = [spans[tile] for tile in ((x + i, y + j) for i in (-1, 0, 1) for j in (-1, 0, 1)) if tile in spans]
        wide = max(span[1] for span in near) - min(span[0] for span in near)
        high = max(span[3] for span in near) - min(span[2] for span in near)
        aside = (1 if high >= wide else across) * (8 + round(len(spots) / TILE / 2))  # clear of the line and its border
        own, still, sides = 0, 0, [0, 0]
        for spot in spots:
            for band in range(3 * spot, 3 * spot + 3):
                level = ground[band]
                apart = there[band] - level
                if apart:
                    own += apart * apart
                    still += apart * (now[band] - level)
                    for side, step in enumerate((-3 * aside, 3 * aside)):
                        if 0 <= band + step < len(now):
                            sides[side] += apart * (now[band + step] - level)
        if own:
            usual = max(0.0, min(0.9, max(sides) / own))
            stood += own * (1 - usual)
            remained += own * max(0.0, min(1.0, still / own) - usual)
    return remained / stood if stood else 0.0
