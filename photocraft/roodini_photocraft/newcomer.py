# SPDX-License-Identifier: Apache-2.0
"""What a removal has put where something was taken away.

"I said take away and it parks a new car there." A painter fills a hole with what belongs into such a scene, and where cars
stand around it that is a car. So Select's model is asked what stands there, once in a result and once in the photo. A thing
that is mostly inside the hole has come in with the result. A small one may be one of those that stuck out from behind the
old thing and is only whole now; a large one leaves the place anything but empty, whatever it is.

Of a result the model sees little more than the hole. With more around it, a stranger who had come into a row of friends, arm
in arm, was one thing with the friend beside her, or nothing at all; a thing that goes on past the edge of that view is one of
those around the hole, like the armchair somebody sat in. The photo it sees with more around the hole, for what stands behind.

Asked is with a list of plain nouns. "All distinct visible foreground objects" gave the shoes of the people and the door
behind a bin, and left out the dark car behind a container; the nouns gave every car, cup and person, and no door. Trees are
left out on purpose: they belong to the ground a hole is filled from."""

from __future__ import annotations

from typing import NamedTuple

from PIL import Image, ImageChops, ImageFilter

from .reach import dilate, unit
from .selection_cache import Cut
from .wevisone import model_frame

KINDS = ("cars. vans. trucks. motorcycles. bicycles. boats. people. animals. cups. bottles. bags. boxes. bins. chairs. "
         "sofas. cabinets. signs. logs")
FIRST = 20.0  # s for the first question, which may have to load the model (``first_wait``)
NEXT = 15.0  # s for each one after it: the model is there now, and an answer takes two to five. It is known by then that
#              the painter has put something there, so what helps is worth a moment more
SMALL_ONE, LARGE_ONE = "small", "large"  # what ``came`` found
AROUND, LEAST = 0.6, 60  # of the hole's longer side, and px: so much around it is looked at in the photo, on every side
CLOSE, LEAST_CLOSE = 0.12, 24  # and so much in a result
EDGE = 6  # px of a view: what comes this close to its edge goes on past it
FEET = 0.25  # of its longer side: what runs over that edge no further than this nearly ends there, like somebody's feet
INSIDE, LARGE = 0.7, 0.15  # so much of the thing is in the hole, and so much of the hole is the thing
FULL = 0.3  # of the hole: with a thing as large as that the place is not empty, even if it had been behind there
WAS_THERE = 0.8  # of what stuck out of a thing behind: a thing in the result that has all of it is that one, whole now
BEHIND = 0.3  # of a thing of the photo in the hole at most: else it is what was taken away
NEAR, ALONG = 8, 0.1  # so much of the outline of what is hidden runs along the hole, this close to it (px at reach.SCALE)
LOWER = 0.02  # of the view's height: what ends lower in the picture than the marked thing stands in front of it
SMALLER = 1.0  # what is hidden shows less of itself than the thing before it. What shows more stands in front, or beside


def _solid(mask: Image.Image) -> Image.Image:
    return mask.convert("L").point([0] * 128 + [255] * 128)


def _count(mask: Image.Image) -> int:
    return mask.histogram()[255]


class _View:
    """A part of the photo, as the model is shown it, with the hole in it."""

    def __init__(self, size, around, room: int, marked: Image.Image, gone: Image.Image):
        left, top, right, bottom = around
        self.box = max(0, left - room), max(0, top - room), min(size[0], right + room), min(size[1], bottom + room)
        self.goes_on = self.box[0] > 0, self.box[1] > 0, self.box[2] < size[0], self.box[3] < size[1]
        self.size = model_frame(Image.new("L", (self.box[2] - self.box[0], self.box[3] - self.box[1]))).size
        self.hole, self.gone = self.part(marked), self.part(gone)

    def of(self, picture: Image.Image) -> Image.Image:
        return model_frame(picture.crop(self.box).convert("RGB"))

    def part(self, mask: Image.Image) -> Image.Image:
        return _solid(mask.crop(self.box).resize(self.size, Image.Resampling.BILINEAR))

    def ends_in(self, thing: Image.Image) -> bool:
        """Whether all of ``thing`` is in this view."""
        left, top, right, bottom = thing.getbbox() or (0, 0, 0, 0)
        near = left < EDGE, top < EDGE, right > thing.width - EDGE, bottom > thing.height - EDGE
        return not any(more and there for more, there in zip(self.goes_on, near, strict=True))

    def nearly_ends_in(self, thing: Image.Image) -> bool:
        (width, height), (left, top, right, bottom) = thing.size, thing.getbbox()
        strips = ((0, 0, EDGE, height), (0, 0, width, EDGE), (width - EDGE, 0, width, height), (0, height - EDGE, width, height))
        over = sum(_count(thing.crop(strip)) for more, strip in zip(self.goes_on, strips, strict=True) if more) / EDGE
        return over <= FEET * max(right - left, bottom - top)


def first_wait(took: float) -> float:
    """How long the first question may take after a removal that has painted for ``took`` seconds: on a slow computer a
    third of that, and no longer than a minute."""
    return min(60.0, max(FIRST, took / 3))


def patiently(segment_within, first: float):
    """``segment(picture, words)`` where every question has a time of its own, so that a slow first answer takes nothing
    from the second one. ``segment_within(seconds)`` makes it."""
    answered = False

    def segment(picture, words):
        nonlocal answered
        mattes = segment_within(NEXT if answered else first)(picture, words)
        answered = True
        return mattes

    return segment


class Behind(NamedTuple):
    """What stands behind a thing whose removals have something new in them, for Mark them."""

    cut: Cut | None  # None where the model did not say in time: Select opens all the same, and a click adds each
    marked: Cut  # what was to go
    words: str  # what the card says of it

    def for_picture(self, doc: dict) -> Cut | None:
        """What Mark them adds to the selection of ``doc``, as PhotoCraft describes the picture now. What was marked goes
        along where it is not selected any more. None in a picture of another size: it was cropped meanwhile."""
        if self.cut is None or (doc.get("width"), doc.get("height")) != self.cut.size:
            return None
        left, top, right, bottom = self.marked.box
        x, y, width, height = (doc.get("selectionBounds") if doc.get("hasSelection") else None) or (0, 0, 0, 0)
        if x <= left + 1 and y <= top + 1 and x + width >= right - 1 and y + height >= bottom - 1:
            return self.cut
        return Cut(ImageChops.lighter(self.cut.image(), self.marked.image()))


class Newcomers:
    """The look at the results of one removal. ``visible``: the photo; ``marked``: what was taken away; ``gone``: the same
    with the shadow and what else went along; ``segment(picture, words)``: Select's model (``wevisone.questions``)."""

    def __init__(self, visible: Image.Image, marked: Image.Image, gone: Image.Image, segment, things: list | None = None):
        self.visible, self.segment, self.marked = visible, segment, _solid(marked)
        gone = ImageChops.lighter(self.marked, _solid(gone))

        def view(around, share, least):
            longer = max(around[2] - around[0], around[3] - around[1])
            return _View(marked.size, around, max(least, round(share * longer)), self.marked, gone)

        self.wide, self.close = view(self.marked.getbbox(), AROUND, LEAST), view(gone.getbbox(), CLOSE, LEAST_CLOSE)
        self._photo = None
        self.things = things  # of the photo in the wide view, where a look at the same marking has asked already (``beside``)

    def _things(self, view: _View, picture: Image.Image) -> list[Image.Image]:
        return [_solid(matte) for matte in self.segment(view.of(picture), KINDS)]

    def _others(self) -> list[Image.Image]:
        """The things of the photo beside and behind the one that was taken away, in the wide view."""
        if self._photo is None:
            if self.things is None:
                self.things = self._things(self.wide, self.visible)
            self._photo = [thing for thing in self.things
                           if _count(ImageChops.darker(thing, self.wide.gone)) < BEHIND * _count(thing)]
        return self._photo

    def _whole(self, thing: Image.Image) -> Image.Image:
        """A thing of the wide view as a mask of the photo's size."""
        (left, top, right, bottom), whole = self.wide.box, Image.new("L", self.marked.size)
        whole.paste(thing.resize((right - left, bottom - top), Image.Resampling.BILINEAR), (left, top))
        return whole

    def came(self, picture: Image.Image) -> str:
        """Whether something stands where the old thing was in ``picture``, the photo with a result in it: ``LARGE_ONE``,
        ``SMALL_ONE`` or ""."""
        hole, found = max(1, _count(self.close.hole)), ""
        for thing in self._things(self.close, picture):
            inside = _count(ImageChops.darker(thing, self.close.gone))
            if inside < max(LARGE * hole, INSIDE * _count(thing)):
                continue
            outside = _count(thing) - inside
            if not self.close.ends_in(thing):
                outside = self._beyond(thing, outside)
            if outside is not None and inside >= INSIDE * (inside + outside):
                if inside >= FULL * hole:
                    return LARGE_ONE
                if inside >= LARGE * hole and not self._was_there(thing):
                    found = SMALL_ONE
        return found

    def _beyond(self, thing: Image.Image, here_already: int) -> float | None:
        """How much of a thing that goes on past the close view lies outside the hole, as the photo shows it. Where it
        shows no such thing: ``here_already`` of one that nearly ends in the view, else None."""
        sticks_out = ImageChops.subtract(thing, self.close.gone)
        known, total = None, 0.0
        smaller = (self.close.size[0] / (self.close.box[2] - self.close.box[0])) ** 2
        for one in self._others():
            whole = self._whole(one)
            here = ImageChops.subtract(self.close.part(whole), self.close.gone)
            if here.getbbox() and _count(ImageChops.darker(here, sticks_out)) >= 0.5 * _count(here):
                total += _count(_solid(whole)) * smaller
                known = here if known is None else ImageChops.lighter(known, here)
        if known is None or _count(ImageChops.darker(known, sticks_out)) < 0.5 * _count(sticks_out):
            return here_already if self.close.nearly_ends_in(thing) else None
        return total

    def _was_there(self, thing: Image.Image) -> bool:
        for one in self._others():
            stuck_out = ImageChops.subtract(self.close.part(self._whole(one)), self.close.gone)
            if stuck_out.getbbox() and _count(ImageChops.darker(stuck_out, thing)) >= WAS_THERE * _count(stuck_out):
                return True
        return False

    def behind(self, hidden: Image.Image | None, words: str) -> Behind:
        return Behind(None if hidden is None else Cut(hidden), Cut(self.marked), words)

    def same_place(self, behind: Behind) -> bool:
        """Whether this removal takes away what the one before did, which found ``behind``."""
        return self.marked.size == behind.marked.size and self.marked.getbbox() == behind.marked.box

    def hidden(self) -> Image.Image | None:
        """The things of the photo that stick out from behind the one that was taken away, as a mask of the photo's size,
        or None: what Mark them marks. Once they go as well, a model has nothing to go on from. Not what only stands
        near it (the next bottle, a calendar on the wall) or in front of it, and nothing that is not all in the view:
        half of somebody would go."""
        near = self.wide.part(dilate(self.marked, max(1, round(NEAR * unit(self.marked.size)))))
        lowest = self.wide.hole.getbbox()[3] + LOWER * self.wide.hole.height
        found = None
        for thing in self._others():
            outline = ImageChops.subtract(thing, thing.filter(ImageFilter.MinFilter(3)))
            if (0 < _count(thing) < SMALLER * _count(self.wide.hole) and self.wide.ends_in(thing)
                    and thing.getbbox()[3] <= lowest
                    and _count(ImageChops.darker(outline, near)) >= ALONG * _count(outline)):
                found = thing if found is None else ImageChops.lighter(found, thing)
        return None if found is None else self._whole(found)
