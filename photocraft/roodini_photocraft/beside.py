# SPDX-License-Identifier: Apache-2.0
"""What stands right beside or before a thing that is to go: the car before the container, the cup beside the vase. A removal leaves it
as it is, to the pixel (``left_out``). Select's model is asked with the same list of plain nouns and the same part of the photo as in the
look at the results (``newcomer``), which need not ask about the photo again then."""

from __future__ import annotations

from PIL import Image, ImageChops, ImageDraw

from .newcomer import AROUND, KINDS, LEAST, _count, _solid
from .reach import dilate, erode, unit
from .wevisone import cut_off, model_frame

BEHIND = 0.3  # of a thing of the photo in the hole at most: else it is what was taken away
NEAR = 40  # px at reach.SCALE: what comes this close to the hole can have been hidden by it
SMALLER = 1.0  # what is hidden shows less of itself than the thing before it. What shows more stands in front, or beside
CUT = 10  # px at reach.SCALE: what comes as close as this to the hole was cut off by it
SCRAP = 0.1  # of the hole: what shows no more of itself than this is a piece in any case, also when it only stands near
NOTCH = 0.2  # so much of a thing lies in a notch of the marking: it stands in front, as a man before a boat does
TOUCHES = 6  # px at reach.SCALE: what comes as close as this stands right beside the marking (``stays``)
FOOT, CARRIES = 0.5, 0.5  # of the height of the marking, its lower part; what is under so much of its underside there carries it
STRIP = 10  # px at reach.SCALE: so far two outlines may run over each other (``left_out.STRIP``)
HULL = 256  # px: the longer side of the copies on which two shapes are held against each other (``_nearer``)
CLEARLY = 40, 1.5  # px there, and so many times as much as the other way round


def _hull(mask: Image.Image) -> Image.Image:
    """The convex hull of a black-and-white ``mask``."""
    spots = []
    for y in range(mask.height):
        row = mask.crop((0, y, mask.width, y + 1)).getbbox()
        if row:
            spots += [(row[0], y), (row[2] - 1, y)]
    spots = sorted(set(spots))

    def side(along):
        way = []
        for x, y in along:
            while len(way) > 1 and (way[-1][0] - way[-2][0]) * (y - way[-2][1]) <= (way[-1][1] - way[-2][1]) * (x - way[-2][0]):
                way.pop()
            way.append((x, y))
        return way[:-1]

    around = side(spots) + side(spots[::-1])
    if len(around) < 3:
        return mask
    hull = Image.new("L", mask.size)
    ImageDraw.Draw(hull).polygon(around, fill=255, outline=255)
    return hull


class Beside:
    """``visible``: the photo; ``marked``: what is to go; ``segment(picture, words)``: Select's model (``wevisone.questions``)."""

    def __init__(self, visible: Image.Image, marked: Image.Image, segment):
        self.visible, self.segment, self.marked = visible, segment, _solid(marked)
        left, top, right, bottom = self.marked.getbbox()
        room = max(LEAST, round(AROUND * max(right - left, bottom - top)))
        self.box = (max(0, left - room), max(0, top - room), min(marked.width, right + room), min(marked.height, bottom + room))
        self.hole = _solid(self.marked.crop(self.box).resize(self._view(visible).size, Image.Resampling.BILINEAR))
        self.things, self._around = None, {}

    def _view(self, picture: Image.Image) -> Image.Image:
        """The part of a picture that the model is shown."""
        return model_frame(picture.crop(self.box).convert("RGB"))

    def stays(self) -> Image.Image | None:
        """What stands right beside or before the marked thing, as a mask of the photo's size, or None: a removal leaves it as
        it is, to the pixel. Not what stands behind the marked thing, whose rim lies on it, nor what it stands on, where its
        shade lies."""
        mattes = [matte.convert("L") for matte in self.segment(self._view(self.visible), KINDS)]
        self.things, found = [_solid(matte) for matte in mattes], []
        for matte, thing in zip(mattes, self.things, strict=True):
            shows = ImageChops.subtract(thing, self.hole)
            if _count(thing) - _count(shows) >= BEHIND * _count(thing) or not self._reaches(shows, TOUCHES) or self._carries(shows):
                continue
            nearer = self._nearer(shows)
            if nearer or (nearer is None and not self._cut(shows)):
                found.append(self._without_crumbs(matte, thing, shows))  # with its soft edge
        return self._whole(found)

    def _without_crumbs(self, matte: Image.Image, thing: Image.Image, shows: Image.Image) -> Image.Image:
        """``matte`` without the crumbs of it that lie in the marking by themselves: the outline of a bowl had some on the chair behind it,
        and they stood in the air when the chair had gone."""
        pixel = self.hole.width / (self.box[2] - self.box[0]) * unit(self.marked.size)
        line = erode(shows, max(1, round(2 * pixel)))
        for _each in range(round(STRIP * pixel / 2) + 2):
            line = ImageChops.darker(dilate(line, 2), thing)
        return ImageChops.darker(matte, dilate(line, 1))

    def _nearer(self, thing: Image.Image) -> bool | None:
        """Whether ``thing`` stands before the marked thing, or that before it; None where nobody can tell, as of two that stand side by
        side. By their shapes: the one behind is the one that has a piece missing where the other one is, so that its convex hull
        goes over it. On 104 markings that told the car before the container, the man before the boat and the cat on the skateboard from
        the sofa behind the table and the boat behind the man."""
        size = tuple(max(1, round(side * HULL / max(self.hole.size))) for side in self.hole.size)
        mine, its = (_solid(mask.resize(size, Image.Resampling.BILINEAR)) for mask in (self.hole, thing))
        over_me = _count(ImageChops.darker(ImageChops.darker(_hull(its), mine), dilate(its, HULL // 10)))
        over_it = _count(ImageChops.darker(ImageChops.darker(_hull(mine), its), dilate(mine, HULL // 10)))
        most, least = max(over_me, over_it), min(over_me, over_it)
        return over_it > over_me if most >= CLEARLY[0] and most > CLEARLY[1] * least else None

    def _carries(self, thing: Image.Image) -> bool:
        """Whether the marked thing stands or lies on ``thing``: it is under most of its underside."""
        step = max(1, round(TOUCHES * self.hole.width / (self.box[2] - self.box[0]) * unit(self.marked.size)))
        under = Image.new("L", self.hole.size)
        under.paste(self.hole, (0, step))
        under = ImageChops.subtract(under, self.hole)
        lowest = self.hole.getbbox()[3]
        under.paste(0, (0, 0, under.width, round(lowest - FOOT * (lowest - self.hole.getbbox()[1]))))
        return _count(ImageChops.darker(under, thing)) >= CARRIES * max(1, _count(under))

    def _close(self, thing: Image.Image) -> bool:
        left, top, right, bottom = self.box
        goes_on = left > 0, top > 0, right < self.marked.width, bottom < self.marked.height  # what is cut off is larger
        return _count(thing) < SMALLER * _count(self.hole) and not cut_off(thing, goes_on) and self._reaches(thing, NEAR)

    def _cut(self, thing: Image.Image) -> bool:
        return (self._close(thing) and not self._in_front(thing)
                and (_count(thing) <= SCRAP * _count(self.hole) or self._reaches(thing, CUT)))

    def _reaches(self, thing: Image.Image, near: int) -> bool:
        """Whether ``thing`` comes as close as ``near`` to the hole, px at reach.SCALE."""
        if near not in self._around:
            around = dilate(self.marked, round(near * unit(self.marked.size)))
            self._around[near] = _solid(around.crop(self.box).resize(self.hole.size, Image.Resampling.BILINEAR))
        return ImageChops.darker(thing, self._around[near]).getbbox() is not None

    def _in_front(self, thing: Image.Image) -> bool:
        """Whether the marking goes round ``thing``: it goes on behind it on both sides, so what stands there is nearer."""
        left, top, right, bottom = thing.getbbox() or (0, 0, 0, 0)
        radius = min(right - left, bottom - top) // 2 + 2  # a gap as wide as the thing itself closes
        room = Image.new("L", (self.hole.width + 2 * radius, self.hole.height + 2 * radius))  # the picture's edge is no notch
        room.paste(self.hole, (radius, radius))
        filled = erode(dilate(room, radius), radius).crop((radius, radius, radius + self.hole.width, radius + self.hole.height))
        return _count(ImageChops.darker(ImageChops.subtract(filled, self.hole), thing)) >= NOTCH * max(1, _count(thing))

    def _whole(self, things: list[Image.Image]) -> Image.Image | None:
        """``things``, masks of the part that is looked at, as one mask of the photo's size."""
        if not things:
            return None
        found = things[0]
        for thing in things[1:]:
            found = ImageChops.lighter(found, thing)
        left, top, right, bottom = self.box
        whole = Image.new("L", self.marked.size)
        whole.paste(found.resize((right - left, bottom - top), Image.Resampling.BILINEAR), (left, top))
        return whole
