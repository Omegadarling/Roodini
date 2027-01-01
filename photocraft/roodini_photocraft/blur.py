# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Whether a result looks blurry beside what lies around it, at full size.

"A bit blurry" said how large a model had drawn, not how the picture looks. A smear without one feather in it had no such word, because LaMa had
drawn it at the photo's own size, and a cat with sunglasses had it in every result, though it was as sharp as the photo. So the photo
is asked, in two ways:

- A result that was drawn smaller and enlarged (``PCLayer.drawn``) lacks what is finer than that. What is as fine as that around the place? The photo
  there is made as small and enlarged again: what it loses by that, as a share of what it shows, is what the result lacks beside it. In a photo
  that is soft itself, or before a background out of focus, that is nothing.
- Whatever made it: where the same ground goes on into the new part, by its colour, its texture has to go on as well. Where most of that is
  lost, the place is a smear.

Tried on 31 December 2026. By eye at 100% the first loss begins to be seen at 0.3 (a cat at 60%, a market at 60%), and at 0.45 nobody overlooks it;
at 81% thirteen photos lost 0.12 to 0.29, and a soft photo of 6000 x 4000 at 41% lost 0.15. Of 199 removals the second finds 14, all of them smeared,
foggy or with the straw gone from the ground, and of four results on the belly of that bird only the smear of LaMa.
Pillow only."""

from __future__ import annotations

from PIL import Image, ImageChops, ImageFilter

from .reach import dilate, erode, unit
from .sharpness import BIT_SOFT, SHOWN, VERY_SOFT, known

TILE = 16  # px: detail is compared from place to place
AROUND = 70  # px at reach.SCALE: how far around is looked
FADED, WHOLE, CLEAR = 16, 240, 3  # of 255: where the result begins to show, and where it is all there; px left out besides
BUSY = 1.5  # levels a place has to vary by to show anything; and so much of it has to be busy
SOME = 0.1
SEEN, MUCH = 0.3, 0.45  # of what the photo shows there
NEXT = 3  # tiles, more in a large photo, whose results fade out more widely: from so far away the same ground goes on into the new part
ALIKE = 26  # levels a colour may be off to be the same ground
TEXTURE, LOST = 2.5, 0.45  # levels of texture worth missing, and less than so much of it is a place without
PLACES, SMEAR = 30, 0.6  # so many places have to be judged, and so many of them be without
WINDOW, WINDOWS = 1024, 5  # px, and how many of them are looked at where more of the photo has changed
ALL_ALONG = 0.12  # and so much of all the places along the edge: beside a wall some people stand whose coats have its color


def _tiles(plane: Image.Image, times: int = 1) -> bytes:
    """The averages of ``plane`` in squares of TILE px, ``times`` as large, so that they keep their fractions."""
    width, height = plane.width // TILE * TILE, plane.height // TILE * TILE
    plane = plane.crop((0, 0, width, height))
    return (plane.point([min(255, value * times) for value in range(256)]) if times > 1 else plane).reduce(TILE).tobytes()


def _blurred(plane: Image.Image, radius: float) -> Image.Image:
    return plane.filter(ImageFilter.GaussianBlur(radius))


def _full(mask: Image.Image) -> list[bool]:
    return [value >= 230 for value in _tiles(mask)]


def _busy(light: Image.Image) -> bytes:
    return _tiles(ImageChops.difference(light, _blurred(light, 3)), 8)


def _missing(light: Image.Image, around: list[bool], drawn: float) -> tuple[int, int, int]:
    """What the photo shows ``around`` the place, in how many places, and how much of it would be gone if it had been drawn at the share
    ``drawn`` too: (gone, shown, places)."""
    small = light.resize(tuple(max(1, round(side * drawn)) for side in light.size), Image.Resampling.BICUBIC)
    lost = _tiles(ImageChops.difference(light, small.resize(light.size, Image.Resampling.BICUBIC)), 8)
    there = [(a, b) for a, b, near in zip(lost, _busy(light), around, strict=True) if near and b >= 8 * BUSY]
    return sum(a for a, _b in there), sum(b for _a, b in there), len(there)


def _smeared(before: Image.Image, after: Image.Image, inside: list[bool], around: list[bool], close: list[bool], far: int) -> tuple[int, int, int]:
    """Where the ground goes on into the new part, from ``far`` tiles away: in how many places it has lost its texture, how many could be
    judged, and how many there are along the edge."""
    wide, high = before.width // TILE, before.height // TILE

    def texture(picture):
        light = picture.convert("L")
        fine, middle = _blurred(light, 0.8), _blurred(light, 2.0)
        return [a + b for a, b in zip(_tiles(ImageChops.difference(light, fine), 8), _tiles(ImageChops.difference(fine, middle), 8), strict=True)]

    def colours(picture):
        return list(zip(*(_tiles(band) for band in picture.split()), strict=True))

    old, new, was, now = texture(before), texture(after), colours(before), colours(after)
    places = lost = along = 0
    for at in (at for at, here in enumerate(inside) if here and close[at]):
        along += 1
        x, y = at % wide, at // wide
        near = [old[there] for b in range(max(0, y - far), min(high, y + far + 1))
                for there in range(b * wide + max(0, x - far), b * wide + min(wide, x + far + 1))
                if around[there] and max(abs(p - q) for p, q in zip(now[at], was[there], strict=True)) <= ALIKE]
        if len(near) < 3:
            continue
        usual = sorted(near)[len(near) // 2]
        if usual >= 8 * TEXTURE:
            places += 1
            lost += new[at] < LOST * usual
    return lost, places, along


def word(before: Image.Image, after: Image.Image, changed: Image.Image, drawn=None, pixel: float = 1.0) -> str:
    """How sharp the new part looks: "", "a bit blurry" or "blurry". ``before`` and ``after``: the photo and the same with the
    result, both RGB, ``changed``: what is new in it, all of one size and with some room around it. ``drawn``: the share of the photo's resolution the
    result was drawn at, None where nobody knows; ``pixel``: ``reach.unit`` of the whole photo."""
    found = [0] * 9
    for window in _windows(changed):
        for at, much in enumerate(_look(*(picture.crop(window) for picture in (before, after, changed)), known(drawn), max(1.0, pixel))):
            found[at] += much
    lost, places, along, gone, shown, busy, around, shows, inside = found
    if places >= PLACES and lost >= max(SMEAR * places, ALL_ALONG * along):
        return VERY_SOFT
    if not shown or busy < SOME * around or shows < SOME * inside:
        return ""  # plain, there or here: nothing in it that could be blurry
    return VERY_SOFT if gone >= MUCH * shown else BIT_SOFT if gone >= SEEN * shown else ""


def _windows(changed: Image.Image) -> list[tuple[int, int, int, int]]:
    """Where to look: everywhere, or in a large photo at some places along the edge of what has ``changed``, so that it takes no time."""
    width, height = changed.size
    if width * height <= WINDOWS * WINDOW * WINDOW:
        return [(0, 0, width, height)]
    small, found = changed.reduce(8), []
    for top in range(0, height, WINDOW):
        for left in range(0, width, WINDOW):
            box = (left, top, min(width, left + WINDOW), min(height, top + WINDOW))
            low, high = small.crop((box[0] // 8, box[1] // 8, max(box[0] // 8 + 1, box[2] // 8), max(box[1] // 8 + 1, box[3] // 8))).getextrema()
            if high >= WHOLE and low < FADED:
                found.append(box)
    found = found or [(max(0, width // 2 - WINDOW // 2), max(0, height // 2 - WINDOW // 2),
                       min(width, width // 2 + WINDOW // 2), min(height, height // 2 + WINDOW // 2))]
    return found[::-(-len(found) // WINDOWS)]


def _look(before: Image.Image, after: Image.Image, changed: Image.Image, share, scale: float) -> tuple:
    """The sums ``word`` decides by, for one window."""
    nothing = (0,) * 9
    if min(before.size) < TILE:
        return nothing
    light = before.convert("L")
    near, whole = (changed.point([0] * level + [255] * (256 - level)) for level in (FADED, WHOLE))
    near = dilate(near, CLEAR)
    around = _full(ImageChops.subtract(dilate(near, round(AROUND * scale)), near))
    inside = _full(erode(whole, CLEAR))
    if not any(inside):
        return nothing
    far = round(NEXT * min(3.0, scale))
    close = [value > 0 for value in _tiles(dilate(ImageChops.invert(near), far * TILE))]
    smeared = _smeared(before, after, inside, around, close, far) if any(around) else (0, 0, 0)
    if share is None or share >= SHOWN:
        return *smeared, *(0,) * 6
    shows = sum(value >= 8 * BUSY for value, here in zip(_busy(after.convert("L")), inside, strict=True) if here)
    if sum(around) < PLACES:
        around = [True] * len(around)  # where all of the photo has changed, the photo itself is what it is held against
    return *smeared, *_missing(light, around, share), sum(around), shows, sum(inside)


def of(photo: Image.Image, layer, selection=None) -> str | None:
    """``word`` for the result ``layer`` on ``photo``, the canvas its job has read, or None where that cannot be told. ``selection``: what
    masks a result that is not in the picture yet and has no mask of its own."""
    from . import spot

    by_selection = (layer.mask_kind == "selection" and getattr(layer, "selection", None) is None
                    and selection is not None and selection.size == photo.size)
    box = selection.getbbox() if by_selection else spot.changed_box(layer, photo.size)
    if box is None:
        return None
    pixel = unit(photo.size)
    room = round(AROUND * max(1.0, pixel)) + 4 * TILE
    box = (max(0, box[0] - room), max(0, box[1] - room), min(photo.width, box[2] + room), min(photo.height, box[3] + room))
    before = photo.crop(box).convert("RGB")
    after = spot._layer_over(before, layer, box, photo.size)
    changed = spot.cover(layer, box, before.size, photo.size)
    if by_selection:
        mask = selection.crop(box)
        after, changed = Image.composite(after, before, mask), ImageChops.multiply(changed, mask)
    return word(before, after, changed, getattr(layer, "drawn", None), pixel)
