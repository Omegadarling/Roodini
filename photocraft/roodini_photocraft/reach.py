# SPDX-License-Identifier: Apache-2.0
"""How far a removal reaches beyond what was marked.

A border has to be repainted along with the thing, or its outline stays: the soft edge a camera draws, the bit of it the
brush missed, a line of shade. But what lies in the border is lost, and often it is something that should stay: the
moustache a scratch runs across, the handle of the car beside the container. So the border goes by the marking itself:

- by how thick it is **at that place**, not by how long or how large it is altogether. A thin line gets a few pixels
  however far it runs, and a balloon gets its border while the string under it keeps a narrow one;
- narrower where the program knows the outline to be exact (Select, Make exact): there is nothing the brush missed;
- next to nothing where somebody stands in front of an exact outline and cuts into it (``bays``).

The border fades out on the outside. All sizes are for a picture of ``SCALE`` pixels and grow with a larger one, whose
edges are as much softer and whose brush strokes are as much coarser.

Tried on 2026-12-31 with RORem, LaMa and DreamShaper on eighteen markings in photos of beginners. The border of 0.56 on
the person's own computer, up to 48 px on every side whatever was marked, took faces, a door handle and a table leg along;
with these numbers they stay. What it costs: a thing of thin parts can leave a trace (a brake cable of a bicycle), and a
model that sees more of what stands around the hole continues it (a dark shape between parked cars, not empty asphalt).
Giving a model a wider hole than the one that is shown was tried too, 16 px for RORem and 8 and 16 for DreamShaper: it was
worse on faces and no better on things."""

from __future__ import annotations

from PIL import Image, ImageChops, ImageFilter, ImageStat

SCALE = 1536  # the longer side of a picture whose border is as written here
# The measure a border is made from, by the thickness of the marking at that place: (from this thickness on, the measure).
# Half of the border's strength lies FULL measures out, and it fades over FADE measures (sigma), so a measure of 12 is
# all there up to 6 px from the marking, half there at 18 and gone at 30.
FULL, FADE = 1.5, 0.48
# Painted by hand: a small brush follows a line closely, and a thing painted over with a large one lacks a few pixels of
# its edge here and there.
HAND = ((0, 2), (36, 3), (48, 5), (64, 7), (100, 8), (160, 10), (240, 12))
# An exact outline ends where the thing ends, give or take what the camera blurs and what a model misses of the thin parts
# of a thing: the cables and the spokes of a bicycle.
EXACT = ((0, 3),)
LEAST = 1.5  # px in a picture of any size
ROOM = 40  # px at SCALE: no border is wider
GAPS = 10  # px at SCALE: strokes of a large brush not further apart than twice this are one marking
SPOKES = 6  # and what an exact outline leaves open between its own parts, if it is no wider than twice this, is the thing
# Somebody in front (``bays``), px at SCALE: how thick a thing is that somebody can stand before, half the width of what
# cuts into its outline there, and the least width that is no notch of its own.
BEFORE, HALF, NOTCH = 56, 110, 16
BESIDE = 1  # px at SCALE: the border there
THIN = 36  # px at SCALE: a marking nowhere thicker than this is a line, not a thing
# The paint covers this much of a thing, and the thing this much of the paint, for the rest of it to have been missed
# (``completed``). A piece that does not hang together with the paint must come this close to it, px at SCALE.
MISSED = (0.75, 0.4, 28)
SPARE = 3  # px at SCALE beyond the model's outline of what was missed: a thing that is out of focus has a wide rim (``spared``)
LEFT = 0.02  # of a thing that stays although most of it was painted over: worth a word (``left``)
HELD = 14  # px at SCALE that go along around what somebody holds: the model outlines the tray, and not all that lies on it
STILL = 0.9  # of an outline that must still be selected for it to count (``still_there``)
EDGE = 2  # px at SCALE: what lies this close to the exact outline belongs to it (the soft edge of a mask)


def dilate(mask: Image.Image, radius: int) -> Image.Image:
    """``mask`` grown by ``radius`` pixels at its own strength, in a square, without wrapping round at the edges, in as
    many shifts as the radius has binary digits."""
    result = mask
    for axis in (0, 1):
        covered = 0
        while covered < radius:
            step = min(covered + 1, radius - covered)
            previous = result
            for direction in (-1, 1):
                shifted = Image.new("L", mask.size)
                offset = [0, 0]
                offset[axis] = direction * step
                shifted.paste(previous, tuple(offset))
                result = ImageChops.lighter(result, shifted)
            covered += step
    return result


def erode(mask: Image.Image, radius: int) -> Image.Image:
    """The part of ``mask`` that is ``radius`` pixels from its edge. The picture's edge is no edge of the thing: what is
    cut off there goes on outside."""
    return ImageChops.invert(dilate(ImageChops.invert(mask), radius))


def thicker(core: Image.Image, thickness: float) -> Image.Image | None:
    """The part of the binary ``core`` that is at least ``thickness`` pixels thick, or None where nothing is."""
    radius = max(1, round(thickness / 2))
    inner = erode(core, radius)
    if inner.getbbox() is None:
        return None
    return ImageChops.darker(dilate(inner, radius), core)


def _soft(mask: Image.Image, reach: float) -> Image.Image:
    """``mask`` and a border of the measure ``reach``."""
    return dilate(mask, max(1, round(reach * FULL))).filter(ImageFilter.GaussianBlur(max(1.0, reach * FADE)))


def _core(mask: Image.Image) -> Image.Image:
    """Where ``mask`` has half its own strength or more: a soft selection counts from there on."""
    top = mask.getextrema()[1]
    return mask.point([0] * (top // 2 + 1) + [255] * (255 - top // 2))


def _tail(mask: Image.Image, core: Image.Image) -> int:
    """How far the soft edge of ``mask`` reaches past its ``core``: the artist's feather, which keeps its fall."""
    for width in (2, 4, 8, 16, 32, 64):
        if ImageChops.subtract(mask, dilate(core, width)).getextrema()[1] <= 8:
            return width
    return max(mask.size)


def _border(mask: Image.Image, table, scale: float) -> Image.Image:
    """``mask`` with its border by ``table`` (HAND, EXACT), at each place by the thickness there. ``scale``: what a pixel
    of the table is here."""
    if not mask.getextrema()[1]:
        return mask
    core, result = _core(mask), None
    whole, tail = core.histogram()[255], _tail(mask, core)
    for thickness, reach in reversed(table):
        reach = max(LEAST, reach * scale)
        part = thicker(core, thickness * scale) if thickness else mask
        if part is None:
            continue
        soft = _soft(ImageChops.darker(mask, dilate(part, max(tail, round(reach)))) if thickness else mask, reach)
        result = soft if result is None else ImageChops.lighter(result, soft)
        if thickness and part.histogram()[255] >= whole:
            break  # as thick as that everywhere: what the thinner steps would add lies within it
    return result


def _joined(mask: Image.Image, gap: float, thickness: float) -> Image.Image:
    """``mask`` with gaps up to twice ``gap`` between its parts filled, where they are at least ``thickness`` pixels thick:
    what shows through them is a rest of the thing. Two scratches are two scratches."""
    radius, thick = round(gap), thicker(_core(mask), thickness) if thickness else _core(mask)
    if thick is None or radius < 1:
        return mask
    level = mask.getextrema()[1]
    return ImageChops.lighter(mask, erode(dilate(thick, radius), radius).point(lambda v: level if v else 0))


def bays(mask: Image.Image, scale: float) -> Image.Image | None:
    """Where something cuts into the outline of a large thing, or None: people before a van, a table leg before a toy.
    What lies there is not the background but whoever stands in front, and a border of 4 px takes the nose off a face
    that is 45 px high. The gaps between thin parts, such as the frame of a bicycle, are none: those show background."""
    core = _core(mask)
    large = thicker(core, BEFORE * scale)
    if large is None:
        return None
    half = max(1, round(HALF * scale))
    free = Image.new("L", (mask.width + 2 * half, mask.height + 2 * half))  # so that the picture's edge makes no bay
    free.paste(large, (half, half))
    whole = erode(dilate(free, half), half).crop((half, half, half + mask.width, half + mask.height))
    return thicker(ImageChops.subtract(whole, core), NOTCH * scale)


def thin(selection: Image.Image, size) -> bool:
    """Whether nothing in ``selection``, a crop of a picture of ``size``, is thicker than a scratch or a wire painted
    over with a small brush."""
    pixel, reduced = unit(size), selection
    if pixel > 1:
        reduced = selection.resize((max(1, round(selection.width / pixel)), max(1, round(selection.height / pixel))), Image.Resampling.BOX)
    return thicker(reduced.point(lambda v: 255 if v >= 128 else 0), THIN * min(1.0, pixel)) is None


def unit(size) -> float:
    """What a pixel of the sizes in this module is in a picture of ``size``."""
    return max(size) / SCALE


def small(mask: Image.Image) -> Image.Image:
    """``mask`` at SCALE at most, as an outline is remembered: 1.5 MB for a photo of any size."""
    longest = max(mask.size)
    if longest <= SCALE:
        return mask
    return mask.resize(tuple(max(1, round(side * SCALE / longest)) for side in mask.size), Image.Resampling.BOX)


def still_there(outline: Image.Image | None, selection: Image.Image) -> bool:
    """Whether ``selection`` still has all of the ``outline`` (``small``) a pick left, give or take a little that was
    rubbed out. Paint at a place where something had been picked before is no exact outline."""
    if outline is None:
        return False
    now = selection.resize(outline.size, Image.Resampling.BOX) if selection.size != outline.size else selection
    solid = [0] * 128 + [255] * 128
    core = outline.point(solid)
    size = core.histogram()[255]
    return bool(size) and ImageChops.darker(core, now.point(solid)).histogram()[255] >= STILL * size


def part_of(outline, size, box) -> Image.Image | None:
    """The part of ``outline`` (``small``) in ``box`` of a picture of ``size``, as large as the box, or None."""
    if not isinstance(outline, Image.Image):
        return None
    across, down = outline.width / size[0], outline.height / size[1]
    # At the edge of some photos (1822 x 1093) the sum comes out a hair beyond the outline, which Pillow refuses.
    right, bottom = min(outline.width, box[2] * across), min(outline.height, box[3] * down)
    return outline.resize((box[2] - box[0], box[3] - box[1]), Image.Resampling.BILINEAR,
                          box=(box[0] * across, box[1] * down, right, bottom))


def by_hand(selection: Image.Image, exact: Image.Image | None, scale: float = 1.0) -> Image.Image | None:
    """The part of ``selection`` that is not of the ``exact`` outline, None when there is none worth the name: a few
    pixels along the outline are its own soft edge."""
    if exact is None:
        return selection
    edge = max(1, round(EDGE * scale))
    rest = ImageChops.subtract(selection.point(lambda v: 255 if v >= 128 else 0), dilate(exact.point(lambda v: 255 if v >= 64 else 0), edge))
    rest = thicker(rest, 2 * edge)
    return None if rest is None else ImageChops.darker(selection, dilate(rest, edge))


def _thing(selection: Image.Image, own: Image.Image):
    """(the paint, the thing ``own``) in black and white at SCALE, and the thing with its soft edge."""
    paint, thing = small(selection), small(own)
    if thing.size != paint.size:
        thing = thing.resize(paint.size, Image.Resampling.BILINEAR)
    solid = [0] * 128 + [255] * 128
    return paint.point(solid), thing.point(solid), thing


def completed(selection: Image.Image, own: Image.Image, pixel: float) -> Image.Image | None:
    """``selection``, painted by hand, with what the brush has missed of the thing itself, or None where nothing is
    missing or the outline ``own`` is not what was painted over. All that hangs together with the paint is added,
    however far it goes: a man was painted over with one quick stroke, and his hand stayed in the air above the quay. A
    piece on its own, behind a post, is added only where it comes close. A rest of the thing at the edge does more harm
    than a wide border: the model takes it for the beginning of the thing and paints another one."""
    from .pieces import pieces

    painted, whole, thing = _thing(selection, own)
    size, both = whole.histogram()[255], ImageChops.darker(painted, whole).histogram()[255]
    if not size or both < MISSED[0] * size or both < MISSED[1] * painted.histogram()[255]:
        return None
    rest = thicker(ImageChops.subtract(whole, painted), 2)
    if rest is None:
        return None
    near, missed = dilate(painted, max(1, round(MISSED[2] * min(1.0, pixel)))), None
    for piece in pieces(rest, touching=near):
        missed = piece if missed is None else ImageChops.lighter(missed, piece)
    if missed is None:
        return None
    missed = ImageChops.darker(thing, dilate(missed, 2))
    if missed.size != selection.size:
        missed = missed.resize(selection.size, Image.Resampling.BILINEAR)
    return ImageChops.lighter(selection, missed)


def spared(whole: Image.Image, selection: Image.Image, pixel: float) -> Image.Image:
    """``whole``, the ``completed`` selection, with a few more pixels around what was added. The paint has spare room
    beside the thing, and the model's outline has none: the blurred rim of a calendar on a wall out of focus stayed, and
    the model drew a dark strip on from it."""
    added = ImageChops.subtract(whole, selection).point(lambda v: 255 if v >= 64 else 0)
    return ImageChops.lighter(whole, dilate(added, max(1, round(SPARE * pixel))))


def left(selection: Image.Image, own: Image.Image) -> float:
    """How much of the thing ``own`` lies outside ``selection``, as a share of it. Its own edge does not count."""
    painted, whole, _soft_edge = _thing(selection, own)
    rest = thicker(ImageChops.subtract(whole, dilate(painted, EDGE)), 2 * EDGE)
    return 0.0 if rest is None else rest.histogram()[255] / max(1, whole.histogram()[255])


def with_held(selection: Image.Image, held: Image.Image, pixel: float) -> Image.Image:
    """``selection`` with what the painted person holds (``cast.held``) and a little around it."""
    margin = max(1, round(HELD * max(1.0, pixel)))
    around = dilate(held.point(lambda v: 255 if v >= 128 else 0), margin).filter(ImageFilter.GaussianBlur(max(1.0, margin / 6)))
    return ImageChops.lighter(selection, around)


# An edit of the picture around something that was drawn across the photo, such as a sky under a rectangle, fades out on the
# inside, where the new picture is, by this many px at SCALE to half its strength: else a straight line cuts through the
# houses, and what was left out stays whole. Where the selection ends at something in the photo (``follows``), its own soft
# edge is all the fade there may be: with 2 px more, a pale halo of the old sky stood around a cat's ears.
DRAWN = 16
FOLLOWS = 1.3  # as sharp as that against the photo beside it, a selection's edge lies on the edge of something


def follows(picture: Image.Image, selection: Image.Image) -> bool:
    """Whether the edge of ``selection`` lies on the edge of something in ``picture``, as after a pick, and is not drawn
    across what is there. Tried on thirteen picks (1.47 to 6.8 times as sharp as the photo beside the line) and on 32
    rectangles and ovals in eight photos (0.85 to 1.21)."""
    factor = min(1.0, SCALE / 2 / max(picture.size))
    size = tuple(max(1, round(side * factor)) for side in picture.size)
    photo = picture.convert("RGB").resize(size, Image.Resampling.BOX)
    chosen = selection.resize(size, Image.Resampling.BOX).point(lambda v: 255 if v >= 128 else 0)
    bands = ImageChops.difference(photo.filter(ImageFilter.MaxFilter(3)), photo.filter(ImageFilter.MinFilter(3))).split()
    sharp = ImageChops.lighter(ImageChops.lighter(bands[0], bands[1]), bands[2])

    def around(width: int) -> Image.Image:
        return ImageChops.subtract(dilate(chosen, width), erode(chosen, width))

    line, beside = around(1), ImageChops.subtract(around(9), around(3))
    if line.getbbox() is None or beside.getbbox() is None:
        return False
    return ImageStat.Stat(sharp, line).mean[0] >= FOLLOWS * max(1.0, ImageStat.Stat(sharp, beside).mean[0])


def inward(selection: Image.Image, width: float, pixel: float = 1.0) -> Image.Image:
    """``selection`` fading out on its inside: nothing at its edge, half its strength ``width`` px (at SCALE) in, all of
    it twice as far. Less where most of it is a narrow strip, of which nothing would be left."""
    reduced, scale = selection, min(1.0, pixel)
    if pixel > 1:
        reduced = selection.resize(tuple(max(1, round(side / pixel)) for side in selection.size), Image.Resampling.BOX)
    core = _core(reduced)
    whole, step = core.histogram()[255], max(1, round(width * scale))
    while step > 1:
        part = thicker(core, 4 * step)
        if part is not None and part.histogram()[255] >= 0.9 * whole:
            break
        step //= 2
    faded = erode(reduced, step).filter(ImageFilter.GaussianBlur(max(0.6, step / 2)))
    if faded.size != selection.size:
        faded = faded.resize(selection.size, Image.Resampling.BILINEAR)
    return ImageChops.darker(selection, faded)


def set_by_hand(selection: Image.Image, grow: int, feather: int) -> Image.Image:
    """``selection`` with the border somebody has set on the Generation card, in pixels, as an engine makes it."""
    return ImageChops.lighter(selection, dilate(selection, max(0, grow)).filter(ImageFilter.GaussianBlur(max(0.6, feather / 2))))


def removal_mask(selection: Image.Image, exact: Image.Image | None = None, pixel: float = 1.0) -> Image.Image:
    """What a removal of ``selection`` repaints and shows: the selection at its own strength and the border, fading out
    on the background's side. ``exact``: the outline Roodini's Select found, of the same size, where the program knows
    one; ``pixel``: ``unit`` of the whole picture."""
    around = selection.getbbox()
    if around is None:
        return selection
    margin = round(ROOM * max(1.0, pixel))
    box = (max(0, around[0] - margin), max(0, around[1] - margin),
           min(selection.width, around[2] + margin), min(selection.height, around[3] + margin))
    chosen, known, scale = selection.crop(box), exact.crop(box) if exact is not None else None, min(1.0, pixel)
    reduced = chosen
    if pixel > 1:  # the border is smooth: made on a smaller copy, which takes the time an ordinary photo takes
        size = (max(1, round(chosen.width / pixel)), max(1, round(chosen.height / pixel)))
        reduced = chosen.resize(size, Image.Resampling.BOX)
        known = known.resize(size, Image.Resampling.BOX) if known is not None else None
    loose = by_hand(reduced, known, scale)
    soft = Image.new("L", reduced.size) if loose is None else _border(_joined(loose, GAPS * scale, THIN * scale), HAND, scale)
    if known is not None:
        border, bay = _border(_joined(reduced, SPOKES * scale, 0), EXACT, scale), bays(known, scale)
        if bay is not None:
            border = ImageChops.lighter(ImageChops.darker(border, ImageChops.invert(bay)), dilate(reduced, round(BESIDE * scale)))
        soft = ImageChops.lighter(soft, border)
    if soft.size != chosen.size:
        soft = soft.resize(chosen.size, Image.Resampling.BILINEAR)
    result = Image.new("L", selection.size)
    result.paste(ImageChops.lighter(chosen, soft), box[:2])
    return result
