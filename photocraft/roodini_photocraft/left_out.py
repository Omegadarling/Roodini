# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What a removal leaves as it is, to the pixel, right beside what was marked.

A border is repainted along with the thing (``reach``), and for a tail light that is as wide as that border nothing was left of it: a container stood
behind a car, and the red edge of its light was washed out in every result, also after the person had taken the car out of the marking with
the minus. Two things say what has to stay:

- the person: what was taken out of the marking, with the minus of Select or with the eraser;
- the photo: a car, a person, a cup right beside the marked thing (``beside.Beside.stays``), where Select has outlined it.

Both are masks of the photo's size. The border, the shadow and the rim that go along stop there. What is marked itself always goes."""

from __future__ import annotations

from typing import NamedTuple

from PIL import Image, ImageChops, ImageFilter, ImageStat

from . import reach

KEPT = 8  # picks that are remembered, of all pictures together: twice 1.5 MB each at the most
WAIT = 20.0  # seconds the look at what stands beside it may take: 4 to 5 on a fast card, 9 to 15 on a slow one. After that it is as before
STRIP = 10  # px at reach.SCALE along the edge of the marking: there two outlines may run over each other (``sparing``)
RIM = 2  # px there: as far as the colors of two things run into each other where they meet (``without_its_rim``)
LOOK, BAND, EVEN = 320, (2, 10), 12  # the longer side of the thing as it is looked at, px around it, and levels (``plain``)
CRUMB = 4  # px at reach.SCALE: what the eraser took off an outline and is no thicker than that, is the edge of its brush


class _Pick(NamedTuple):
    name: str
    size: tuple[int, int]
    marked: Image.Image  # what was selected after it (``reach.small``)
    away: Image.Image | None  # and what had been taken out by then, the same size


class LeftOut:
    """``Selection.left_out``: what the picks with the minus have taken out of each selection."""

    def __init__(self) -> None:
        self.picks: tuple[_Pick, ...] = ()  # the newest first

    def note(self, doc: dict, operation: str, before, after, thing) -> None:
        """A pick has changed the selection ``before`` into ``after``. ``thing``: what it found, all of it. None: not known."""
        name, size = doc.get("name"), (doc.get("width"), doc.get("height"))
        if after is None or after.size != size:
            return
        was = self._at(name, before) if before is not None and operation != "new" else None
        away = was.away if was is not None else None
        if operation == "subtract" and thing is not None:
            thing = reach.small(thing)
            away = thing if away is None else ImageChops.lighter(away, thing)
        elif operation == "add" and away is not None and thing is not None:
            away = ImageChops.subtract(away, reach.small(thing))  # wanted after all
        self.picks = (_Pick(name, size, reach.small(after), away), *self.picks)[:KEPT]

    def _at(self, name, selection) -> _Pick | None:
        """The pick that left ``selection``, also with a little painted or rubbed out since."""
        mine = [pick for pick in self.picks if (pick.name, pick.size) == (name, selection.size)]
        solid = [0] * 128 + [255] * 128
        now = reach.small(selection).point(solid)
        area = now.histogram()[255]
        for pick in mine:
            if ImageChops.difference(pick.marked.point(solid), now).histogram()[255] < (1 - reach.STILL) * max(1, area):
                return pick
        return mine[0] if mine and reach.still_there(mine[0].marked, selection) else None

    def of(self, name, selection, outline=None) -> Image.Image | None:
        """What was taken out of ``selection``, as it is now in the picture ``name``, as a mask of its size, or None. ``outline``: what
        a pick had outlined there (``Selection.outlined``): what is missing of it was rubbed out since."""
        pick = self._at(name, selection)
        away = pick.away if pick is not None else None
        if outline is not None:
            solid, now = [0] * 128 + [255] * 128, reach.small(selection)
            gone = ImageChops.subtract(outline.point(solid), now.point(solid)) if now.size == outline.size else None
            gone = reach.thicker(gone, CRUMB * min(1.0, reach.unit(selection.size))) if gone is not None else None
            if gone is not None:
                away = gone if away is None else ImageChops.lighter(away, gone)
        if away is None or not away.getextrema()[1]:
            return None
        return away if away.size == selection.size else away.resize(selection.size, Image.Resampling.BILINEAR)


def rubbed_down(picks, name, selection: Image.Image, steps) -> Image.Image | None:
    """The outline a pick had left in the picture ``name`` before more of it was rubbed out than an outline may lack
    (``Selection.outlined``), or None. ``steps``: the picture's History, which has nothing but strokes of the brush since. ``picks``: Select."""
    from .strokes import LOADED, STEP

    steps = list(steps)
    if LOADED not in steps or set(steps[len(steps) - steps[::-1].index(LOADED):]) != {STEP}:
        return None
    last = getattr(picks, "outline", None)
    if last is None or last[:2] != (name, selection.size):
        return None
    solid = [0] * 128 + [255] * 128
    now = reach.small(selection).point(solid)

    def holds(outline) -> bool:
        return ImageChops.darker(now, outline.point(solid)).histogram()[255] >= reach.STILL * max(1, now.histogram()[255])

    if not holds(last[2]):
        return None
    mine = [last[2], *(one[2] for one in getattr(picks, "outlines", ()) if one is not None and one[:2] == last[:2] and holds(one[2]))]
    return min(mine, key=lambda outline: outline.point(solid).histogram()[255])  # after an Undo a smaller one is selected again


def plain(picture: Image.Image, marked: Image.Image) -> bool:
    """Whether there is nothing beside the marked thing but a wall, a sky, a lawn: nothing that a border could take from."""
    box = marked.getbbox()
    factor = min(1.0, LOOK / max(box[2] - box[0], box[3] - box[1]))
    room = round(BAND[1] / factor) + 1
    box = (max(0, box[0] - room), max(0, box[1] - room), min(marked.width, box[2] + room), min(marked.height, box[3] + room))
    size = tuple(max(1, round(side * factor)) for side in (box[2] - box[0], box[3] - box[1]))
    view = picture.crop(box).convert("RGB").resize(size, Image.Resampling.BOX)
    inside = marked.crop(box).resize(size, Image.Resampling.BOX).point(lambda v: 255 if v >= 64 else 0)
    band = ImageChops.subtract(reach.dilate(inside, BAND[1]), reach.dilate(inside, BAND[0]))
    return band.getbbox() is None or max(ImageStat.Stat(view, band).stddev) <= EVEN


def without_its_rim(picture: Image.Image, stays: Image.Image, marked: Image.Image) -> Image.Image:
    """``stays``, what the photo says, without the line of the marked thing that lies on its edge: where two things meet, a pixel or two
    have the colors of both, and a thin blue line stood along the car when the container had gone. Such a pixel goes where it is nearer in
    color to the marked thing than to what stays."""
    from .rim import _extend

    whole, box = picture.size, marked.getbbox()
    factor, room = min(1.0, reach.SCALE / max(whole)), round(4 * STRIP * max(1.0, reach.unit(whole)))
    box = (max(0, box[0] - room), max(0, box[1] - room), min(whole[0], box[2] + room), min(whole[1], box[3] + room))
    size = tuple(max(1, round(side * factor)) for side in (box[2] - box[0], box[3] - box[1]))
    view = picture.crop(box).convert("RGB").resize(size, Image.Resampling.BOX)
    gone, kept = (mask.crop(box).resize(size, Image.Resampling.BOX).point([0] * 128 + [255] * 128) for mask in (marked, stays))
    edge = ImageChops.darker(kept, reach.dilate(ImageChops.subtract(gone, kept), RIM))
    inner, outer = reach.erode(ImageChops.subtract(gone, kept), RIM), ImageChops.subtract(kept, reach.dilate(gone, 2 * RIM))
    if edge.getbbox() is None or inner.getbbox() is None or outer.getbbox() is None:
        return stays

    def away(known):
        red, green, blue = ImageChops.difference(view, _extend(view, known)).split()
        return ImageChops.lighter(ImageChops.lighter(red, green), blue)

    its = ImageChops.darker(edge, ImageChops.subtract(away(outer), away(inner)).point(lambda v: 255 if v > EVEN else 0))
    line = ImageChops.subtract(gone, kept)
    for _each in range(RIM):  # from the marked thing inward: behind the vase's own rim stood stems as green as the leaf
        line = ImageChops.lighter(line, ImageChops.darker(its, reach.dilate(line, 1)))
    its = ImageChops.darker(its, line)
    its = ImageChops.subtract(reach.dilate(its, 1), ImageChops.subtract(kept, its))  # with the soft pixels between the two outlines
    if its.getbbox() is None:
        return stays
    its = its.resize((box[2] - box[0], box[3] - box[1]), Image.Resampling.BILINEAR)
    whole_pixels = ImageChops.subtract(stays.crop(box), its)  # single ones in and out: as stairs they showed along the roof of the car
    even = whole_pixels.filter(ImageFilter.GaussianBlur(2)).point([0] * 128 + [255] * 128).filter(ImageFilter.GaussianBlur(0.8))
    found = stays.copy()
    found.paste(Image.composite(even, whole_pixels, reach.dilate(its, 3)), box[:2])
    return found


def joined(*masks) -> Image.Image | None:
    """All of these in one, those that are None left out."""
    found = None
    for mask in masks:
        if mask is not None:
            found = mask if found is None else ImageChops.lighter(found, mask)
    return found


def sparing(mask: Image.Image, stays: Image.Image | None, marked: Image.Image, pixel: float = 1.0) -> Image.Image:
    """``mask``, what a removal repaints, without what ``stays``, but always with what is ``marked``. Only along the edge of a thick
    marking (``STRIP``) the two outlines may both claim a place, and there the one of what stays counts: it was made from nearer by, and
    the outline of the container had half of the car's light in it. ``pixel``: ``reach.unit`` of the whole picture."""
    if stays is None:
        return mask
    asked, strip = ImageChops.darker(mask, stays).getbbox(), max(1, round(STRIP * pixel))
    if asked is None:
        return mask
    room = 5 * strip + 4  # farther than anything below reaches: in a large photo a look at all of it took two seconds
    box = max(0, asked[0] - room), max(0, asked[1] - room), min(mask.width, asked[2] + room), min(mask.height, asked[3] + room)
    found = mask.copy()
    near = _sparing(*(one.crop(box) for one in (mask, stays, marked)), strip)
    found.paste(near.crop((asked[0] - box[0], asked[1] - box[1], asked[2] - box[0], asked[3] - box[1])), asked[:2])
    return found


def _sparing(mask: Image.Image, stays: Image.Image, marked: Image.Image, strip: int) -> Image.Image:
    solid = marked.point([0] * 128 + [255] * 128)
    sure, thick = marked, reach.thicker(solid, 3 * strip) if solid.getbbox() else None
    if thick is not None:
        edge = ImageChops.subtract(reach.dilate(thick, strip), reach.erode(solid, strip))
        clearly = marked.point([0] * 192 + list(range(192, 256)))  # a light of the other car was half marked along with it
        sure = ImageChops.darker(clearly, ImageChops.invert(edge))
    return ImageChops.lighter(sure, ImageChops.darker(mask, ImageChops.invert(stays)))


def not_marked_again(way: Image.Image | None, marked: Image.Image) -> Image.Image | None:
    """``way``, where the eraser went, without what is ``marked`` all the same: painted over anew, or the eraser's stroke was undone. Where
    both paints fade out into each other a thin seam is half marked, or not at all. Nobody means that, and a line of the thing stayed."""
    around = way.getbbox() if way is not None else None
    if around is None:
        return None
    thin = max(1, round(CRUMB * reach.unit(marked.size)))
    room = 3 * thin
    box = max(0, around[0] - room), max(0, around[1] - room), min(way.width, around[2] + room), min(way.height, around[3] + room)
    left = ImageChops.darker(way.crop(box), ImageChops.invert(marked.crop(box)))
    core = reach.thicker(left.point([0] * 128 + [255] * 128), thin)
    if core is None:
        return None
    found = Image.new("L", way.size)
    found.paste(ImageChops.darker(left, reach.dilate(core, thin)), box[:2])
    return found


def rubbed(strokes, size) -> Image.Image | None:
    """Where the eraser went over a picture of ``size``: ``strokes`` with their points and width in its pixels (``strokes.Stroke``)."""
    from .strokes import drawn

    if not strokes:
        return None
    sheet = drawn(strokes, size, reach.SCALE).convert("L").filter(ImageFilter.GaussianBlur(0.7))
    return sheet.resize(size, Image.Resampling.BILINEAR) if sheet.size != tuple(size) else sheet
