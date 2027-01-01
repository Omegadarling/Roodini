# SPDX-License-Identifier: Apache-2.0
"""The shade a thing leaves on the ground it stands on, found in the photo itself.

An exact outline ends where the thing ends. The soft dark patch under a toy truck stays, and whatever paints the hole
then paints something that would make such a patch: a cushion, a smear. The model that names shadows mostly answers with
the thing itself there, and ``rim`` only trusts plain walls. So the photo is asked: straight out from the outline, does
the ground begin dark and get lighter, softly, until it stays as it is? Then the part that is darker is shade.

What stands beside the thing does not do that. A table leg is as light at the thing as farther out and ends in an edge;
hair in front of a van goes over into a face with an edge and in another colour. Either ends the look there, and a few
neighbours along the outline have to agree before anything is taken. Pillow only, on a copy of at most ``WORK`` px."""

from __future__ import annotations

import math

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat

from .reach import dilate, erode, unit

WORK = 480  # px of the longer side of the copy looked at
FAR = 0.5  # how far out is looked, as a share of the shorter side of the thing
LEAST, MOST = 8, 90  # and in px of the copy
STEP = 24  # levels a pixel: a faster change is an edge, not the end of a shade; but right at the thing
SOFT, NARROW = 0.25, 8  # a shade wider than NARROW px gets light over at least this share of its width, or it is a thing
FLAT = 0.6  # levels a pixel over SPAN pixels: there the ground is as light as it gets
SPAN = 8
DARK = 0.84  # of the ground's light at the outline, or there is no shade worth taking
NIGHT = 24  # levels: darker ground shows no shade
CLEAR = 0.95  # of the ground's light: from there on it is ground
TINT = 13  # levels a channel may be off the ground's own colour, made darker
GLOW = 45  # and so many more towards the thing's own colour, which its light throws on the ground: the shade under green leaves is green
COLOURED = 12  # levels a thing's colour has to be off gray for that
FOOT = 0.5  # only the lower part of the thing stands on something: from this share of its height on. All of a thing may lie on it, where
# nobody stands before the thing, or it is known who does (``lies``)
DOWN = 0.15  # an outline faces the ground when it faces down by this much
WINDOW, AGREE = 9, 0.6  # rays to either side, and the share of them that has to see shade as well
BRIDGE = 32  # rays: a gap no longer than this between two stretches of shade is shade as well
SMALLEST = 0.012  # of the thing: less is not worth a wider hole
POCKET = 12  # px of a picture of ``reach.SCALE``: a spot no wider than twice this between a thing and its shade is shade

BAY = 32  # px there: and a gap no wider than twice this between two pieces of shade, where it is as dark (``lies``)


def _profile(px, size, inside, x, y, dx, dy, far):
    """The colours straight out from the outline, until the picture or the free ground ends."""
    out = []
    for i in range(1, far + 1):
        a, b = round(x + dx * i), round(y + dy * i)
        if not (0 <= a < size[0] and 0 <= b < size[1]):
            break
        if inside[a, b] >= 128:
            if i > 2:
                break
            continue
        out.append(px[a, b])
    return out


def _glow(px, size, inside, x, y, dx, dy):
    """Which way the thing's own colour just inside the outline is off gray, as a direction of length 1, or None where it is gray."""
    own = []
    for i in range(2, 8):
        a, b = round(x - dx * i), round(y - dy * i)
        if 0 <= a < size[0] and 0 <= b < size[1] and inside[a, b] >= 128:
            own.append(px[a, b])
    if not own:
        return None
    mean = [sum(c[k] for c in own) / len(own) for k in range(3)]
    off = [value - sum(mean) / 3 for value in mean]
    length = math.hypot(*off)
    return [value / length for value in off] if length >= COLOURED else None


def _extent(colours, glow=None) -> int:
    """How many pixels of ``colours``, from the outline out, lie in shade. ``glow``: the thing's own colour (``_glow``)."""
    if len(colours) < SPAN:
        return 0
    light = [sum(c) / 3 for c in colours]
    # The outline's own soft edge is a pixel or two of the thing.
    first = min(range(min(4, len(light))), key=light.__getitem__)
    ground = None
    for i in range(first + 1, len(light)):
        if i > NARROW and abs(light[i] - light[i - 1]) > STEP:
            return 0
        ahead = light[i:i + SPAN]
        if len(ahead) < SPAN:
            break
        # The darkest of a deep shade is as even as the ground: only what is clearly lighter than it can be the ground.
        if light[i] >= NIGHT and light[i] * DARK > light[first] and ahead[-1] - ahead[0] < FLAT * SPAN:
            ground = i
            break
    if ground is None:
        return 0
    base = [sum(c[k] for c in colours[ground:ground + SPAN]) / SPAN for k in range(3)]
    level = sum(base) / 3
    end = ground
    for i in range(ground, first, -1):
        if light[i] < CLEAR * level:
            end = i + 1
            break
    if end > NARROW:
        dark, bright = (light[first] + (level - light[first]) * part for part in (0.2, 0.8))
        rise = sum(dark < light[i] < bright for i in range(first, end))
        if rise < SOFT * end:
            return 0
    tinted = False
    for i in range(first, end):
        share = light[i] / level
        off = [colours[i][k] - share * base[k] for k in range(3)]
        if glow is not None and max(map(abs, off)) > TINT:
            much = max(0.0, min(GLOW, sum(a * b for a, b in zip(off, glow, strict=True))))
            off, tinted = [a - much * b for a, b in zip(off, glow, strict=True)], True
        if share > 1.06 or max(map(abs, off)) > TINT:
            return 0
    return 0 if tinted and end < NARROW else end  # so narrow, it is the thing's own soft edge


def find(picture: Image.Image, selection: Image.Image, lies: bool = False) -> Image.Image | None:
    """The shade beside ``selection`` in ``picture``, as a mask of its size, or None. ``lies``: look along all of its underside, as of a
    flower that lies on the table, and not only at its foot (``FOOT``)."""
    box = selection.getbbox()
    if box is None:
        return None
    pad = round(0.5 * min(box[2] - box[0], box[3] - box[1])) + 24
    crop = (max(0, box[0] - pad), max(0, box[1] - pad), min(selection.width, box[2] + pad), min(selection.height, box[3] + pad))
    whole = (crop[2] - crop[0], crop[3] - crop[1])
    scale = min(1.0, WORK / max(whole))
    size = tuple(max(1, round(side * scale)) for side in whole)
    small = picture.crop(crop).convert("RGB").resize(size, Image.Resampling.BOX).filter(ImageFilter.GaussianBlur(1.6))
    chosen = selection.crop(crop).convert("L").resize(size, Image.Resampling.BOX)
    solid = chosen.point(lambda v: 255 if v >= 128 else 0)
    count, place = solid.histogram()[255], solid.getbbox()
    if not count:
        return None
    far = max(LEAST, min(MOST, round(FAR * min(place[2] - place[0], place[3] - place[1]))))
    soft = solid.filter(ImageFilter.GaussianBlur(3)).load()
    px, inside = small.load(), solid.load()
    foot = place[1] + (0 if lies else FOOT * (place[3] - place[1]))
    lowest = {}
    rim = _outline(solid)
    for x, y in rim:
        lowest[x] = max(y, lowest.get(x, 0))
    rays = []
    for x, y in rim:
        gx = soft[max(0, x - 1), y] - soft[min(size[0] - 1, x + 1), y]
        gy = soft[x, max(0, y - 1)] - soft[x, min(size[1] - 1, y + 1)]
        length = math.hypot(gx, gy)
        if length < 1 or gy < DOWN * length or y < foot or y < lowest[x] - 2:
            rays.append((x, y, 0, 0, 0))
            continue
        dx, dy = gx / length, gy / length
        rays.append((x, y, dx, dy, _extent(_profile(px, size, inside, x, y, dx, dy, far), _glow(px, size, inside, x, y, dx, dy))))
    found = Image.new("L", size)
    draw, n = ImageDraw.Draw(found), len(rays)
    reaches = []
    for i, (_x, _y, dx, dy, _own) in enumerate(rays):
        near = sorted(rays[(i + k) % n][4] for k in range(-WINDOW, WINDOW + 1))
        agreed = (dx or dy) and sum(v > 0 for v in near) >= AGREE * len(near)
        reaches.append(near[len(near) // 2] if agreed else 0)
    for (x, y, dx, dy, _own), reach in zip(rays, _bridged(rays, reaches), strict=True):
        if reach:
            draw.line((x, y, x + dx * reach, y + dy * reach), fill=255, width=3)
    if found.histogram()[255] < SMALLEST * count:
        return None
    found = _without_pockets(found.filter(ImageFilter.MaxFilter(5)), solid, round(POCKET * unit(selection.size) * scale))
    if lies:
        found = _with_bays(small, found, solid, round(BAY * unit(selection.size) * scale))
    found = found.filter(ImageFilter.GaussianBlur(1.5))
    out = Image.new("L", selection.size)
    out.paste(found.resize(whole, Image.Resampling.BILINEAR), crop[:2])
    return out


def _bridged(rays, reaches) -> list[int]:
    """``reaches`` with the short stretches filled in where shade was seen on both sides and the outline faces the ground all
    along: a scratch in the table under a mug hid the shade there, and a dark spot stayed between two clean places."""
    out, last = list(reaches), None
    for i, reach in enumerate(reaches):
        if not reach:
            continue
        if last is not None and 1 < i - last <= BRIDGE and all(dx or dy for _x, _y, dx, dy, _own in rays[last:i]):
            out[last + 1:i] = [min(reaches[last], reach)] * (i - last - 1)
        last = i
    return out


def _with_bays(picture: Image.Image, found: Image.Image, solid: Image.Image, radius: int) -> Image.Image:
    """``found`` with what is as dark between two pieces of it: where the stem of a tulip meets the flower the outline turns, no ray faces
    the ground there, and a gray crumb of the shade stayed on the table."""
    both = ImageChops.lighter(found, solid)
    beyond = ImageChops.subtract(dilate(both, 2 * SPAN), dilate(both, SPAN))
    if radius < 1 or beyond.getbbox() is None:
        return found
    light = picture.convert("L")
    ground = ImageStat.Stat(light, beyond).median[0]
    half, shaded = max(1, radius // 2), light.point(lambda v: 255 if v < CLEAR * ground else 0)
    bay = ImageChops.lighter(erode(dilate(found, radius), radius),
                             ImageChops.darker(erode(dilate(both, half), half), dilate(found, half)))  # and a narrow one beside its shadow
    dark = ImageChops.darker(ImageChops.subtract(bay, both), shaded)
    if dark.getbbox() is None:
        return found
    # On to where it has faded out: cut off at the bay's own straight line, a hook of it stayed.
    return ImageChops.lighter(found, ImageChops.darker(dilate(erode(dark, 1), SPAN), ImageChops.lighter(shaded, dilate(dark, 2))))


def _without_pockets(found: Image.Image, solid: Image.Image, radius: int) -> Image.Image:
    """``found`` with the small spots closed that no ray went through, between a wheel and what stands beside it: the
    darkest of the shade lies there, and a black dot on the carpet is what stayed of it."""
    if radius < 1:
        return found
    closed = erode(dilate(ImageChops.lighter(found, solid), radius), radius)
    pocket = ImageChops.subtract(ImageChops.darker(closed, dilate(found, 2 * radius)), solid)
    # And two pixels of the thing around it: what comes out is softened, which must leave no line between the two.
    return ImageChops.lighter(found, ImageChops.darker(dilate(pocket, 2), closed))


def _outline(solid: Image.Image) -> list[tuple[int, int]]:
    """The pixels along the edge of ``solid``, each beside the next one, the longest edge of every piece in turn."""
    width, height = solid.size
    px = solid.load()
    rim = {(x, y) for y in range(height) for x in range(width)
           if px[x, y] and any(not (0 <= a < width and 0 <= b < height) or not px[a, b]
                               for a, b in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)))}
    out = []
    for at in sorted(rim, key=lambda p: (p[1], p[0])):  # once: a selection by color can have ten thousand pieces
        if at not in rim:
            continue
        rim.discard(at)
        while at is not None:
            out.append(at)
            x, y = at
            at = next((p for p in ((x + 1, y), (x, y + 1), (x - 1, y), (x, y - 1), (x + 1, y + 1), (x - 1, y + 1), (x - 1, y - 1), (x + 1, y - 1))
                       if p in rim), None)
            if at is not None:
                rim.discard(at)
    return out
