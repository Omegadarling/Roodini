# SPDX-License-Identifier: Apache-2.0
"""An edit of what lies behind things, the table under a plate or the sky over a roof: the new surface goes right up to
what stands on it.

Until 0.57 the edit faded out on the inside of such a selection, over a tenth of its area (Auto-feather). In that band the
old surface showed through: a dark ring lay around a plate on a table that was made light. And what the outline of the
selection had left out stayed as it was: dark wood between the teeth of the fork.

So the edit now ends a little way **inside** the thing (``RIM``, ``FADE``). These models paint the whole picture, the plate
too and at the same place, so its edge there is the model's own: clean against the new surface, without a halo of the old
one or of the plate. Further in the photo itself shows again. And narrow pieces that the outline has missed are found by
what the model has made of them (``missed``): they looked like the old surface beside them, and look like the new one now.

Tried on 2026-12-31 on twelve surfaces in the photos of beginners, with the models of a strong computer. Only Pillow."""

from __future__ import annotations

import math

from PIL import Image, ImageChops, ImageFilter, ImageMath, ImageStat

from roodini.geometry import flatten_over_mean

from . import edit_plan, reach
from .pieces import pieces
from .reach import dilate, erode, small, thicker, unit

# All in px of a picture of ``reach.SCALE``.
RIM = 1  # the model's picture is shown this far over the edge of what stands on the surface
FADE = 3  # and is gone over so many more
RELIT = 0.3  # of what lies farther from the surface has been changed as much as that has
SEAM = 3  # px here: no thin line of the old surface stays between two gaps
THROUGH = 0.25  # of the change of the surface: so much of it shows through the edge of a thing
ALIKE = 0.93  # the squared cosine between two changes of color that are the same one
HAZE = 12  # a soft edge wider than this is none
ROOM = 7  # a model that paints only the selection may paint so far over the edge: more, and it draws another fork
BLUR = 3  # how the way there is measured (``_ramp``)
INSIDE = 3  # the soft edge of the selection says nothing about the surface's color
NEAR = 14  # the color of the surface at a place is that of the surface so far around it
TOUCH = 6  # a gap that begins so near to the selection goes on from it
EDGE = 5  # so near to the edge of the picture a selection reaches it
THICK = 28  # what was left out and is nowhere thicker than this is a hose, a wire or a leash, and has no soft edge of hair
LINE = 14  # one nowhere thicker than this may be painted over by the model, and is not to go
NARROW = 26  # what is missed between the teeth of a fork is narrower than this. What is wider was left out on purpose
# How far a pixel may be from the surface's color there and still count as the surface: this, and so many times what the
# surface itself varies (levels of 255); at most MOST.
LEVELS, VARIES, MOST = 12, 2, 60
SOFT = 0.12  # more of the selection than this lies in its soft edge: the artist's own feather, and it stays


def concerns(photo: Image.Image, selection: Image.Image, exact=None) -> bool:
    """Whether ``selection`` is what lies behind something and ends at its edge. Drawn across the photo, or feathered by
    the artist, it has no such edge."""
    if feathered(selection):
        return False
    found = small(selection)
    # The model lets the outline of a floor end a pixel or two before the edge of the picture.
    fringe = max(1, round(EDGE * unit(found.size)))
    if not edit_plan.around_something(dilate(_solid(found), fringe)):
        return False
    return isinstance(exact, Image.Image) or reach.follows(photo, selection)


def feathered(selection: Image.Image) -> bool:
    counts = selection.histogram()
    return sum(counts[32:224]) > SOFT * max(1, sum(counts[32:]))


def widened(selection: Image.Image) -> Image.Image:
    """``selection`` with a little room, for a model that paints only there."""
    margin = max(2, round(ROOM * unit(selection.size)))
    return ImageChops.lighter(selection, dilate(_solid(selection), margin))


def _solid(mask: Image.Image) -> Image.Image:
    return mask.point([0] * 128 + [255] * 128)


def _closed(mask: Image.Image, gap: int) -> Image.Image:
    """``mask`` without the gaps in it that are up to twice ``gap`` wide."""
    return erode(dilate(mask, gap), gap)


def _around(picture: Image.Image, where: Image.Image, radius: float) -> tuple[Image.Image, Image.Image]:
    """The mean color of ``picture`` in ``where`` around each pixel, and how much of ``where`` there is near it.
    Premultiplied alpha (RGBa) does the division."""
    rgba = picture.convert("RGBA")
    rgba.putalpha(where)
    blurred = rgba.convert("RGBa").filter(ImageFilter.GaussianBlur(radius)).convert("RGBA")
    return blurred.convert("RGB"), blurred.getchannel("A")


def _most(picture: Image.Image) -> Image.Image:
    red, green, blue = picture.split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue)


def _apart(one: Image.Image, two: Image.Image) -> Image.Image:
    return _most(ImageChops.difference(one, two))


def _like(picture: Image.Image, surface: Image.Image, scale: float) -> tuple[Image.Image, Image.Image, Image.Image]:
    """Where ``picture`` looks like its ``surface`` nearby; where it does or is darker, as in the shade between the teeth of
    a fork; and the color of the surface."""
    color = Image.new("RGB", picture.size, tuple(round(level) for level in ImageStat.Stat(picture, surface).mean))
    for radius in (4 * NEAR, NEAR):  # with too little of it near a color is a guess
        nearer, near = _around(picture, surface, radius * scale)
        color.paste(nearer, mask=near.point([0] * 40 + [255] * 216))
    apart, only = _apart(picture, color), [255] + [0] * 255
    varies = _around(Image.merge("RGB", [apart] * 3), surface, 3 * NEAR * scale)[0].getchannel("R")
    allowed = varies.point([min(MOST, VARIES * level + LEVELS) for level in range(256)])
    shade = ImageChops.lighter(_most(ImageChops.subtract(picture, color)), _tinted(picture, color))
    return ImageChops.subtract(apart, allowed).point(only), ImageChops.subtract(shade, allowed).point(only), color


def _tinted(picture: Image.Image, color: Image.Image) -> Image.Image:
    """How far ``picture`` is from ``color`` made as light or dark as it is: beer beside a light table is no shade of it."""
    level, full = _most(picture), _most(color)
    bands = [ImageMath.lambda_eval(lambda v: v["convert"](v["min"](abs(v["a"] - v["b"] * v["l"] / v["f"]), 255), "L"),
                                   a=one, b=two, l=level, f=full.point([1, *range(1, 256)])) for one, two in
             zip(picture.split(), color.split(), strict=True)]
    return _most(Image.merge("RGB", bands))


def _through(photo: Image.Image, made: Image.Image, old: Image.Image, new: Image.Image) -> Image.Image:
    """Where the surface has a share in what is seen: the model has changed the photo there as it has changed the surface,
    from ``old`` to ``new``, only less. A wall that it has put into another light changes in another way."""
    before, after, was, now = (picture.split() for picture in (photo, made, old, new))
    bands = {f"{name}{i}": band for name, four in zip("abcd", (before, after, was, now), strict=True) for i, band in enumerate(four)}

    def share(v):
        turn = [v[f"d{i}"] - v[f"c{i}"] for i in range(3)]
        done = [v[f"b{i}"] - v[f"a{i}"] for i in range(3)]
        along = turn[0] * done[0] + turn[1] * done[1] + turn[2] * done[2]
        length = turn[0] * turn[0] + turn[1] * turn[1] + turn[2] * turn[2] + 1
        size = done[0] * done[0] + done[1] * done[1] + done[2] * done[2]
        good = v["min"](along > THROUGH * length, size > 2 * LEVELS * LEVELS)
        return v["convert"](v["min"](good, along * along > ALIKE * length * size) * 255, "L")

    return ImageMath.lambda_eval(share, **{name: band.convert("F") for name, band in bands.items()})


def missed(photo: Image.Image, made: Image.Image, selection: Image.Image,
           scale: float = 1.0) -> tuple[Image.Image | None, Image.Image | None]:
    """What the outline and what the model has missed.

    First the gaps in a thing that ``selection`` has left out though the surface shows in them, or None: between the teeth of a
    fork, among curls. The model has ``made`` something else of them, which looks like the new surface, as they looked like
    the old one in the ``photo``. Where it has changed something broad beside the selection too, that was left out on
    purpose, such as the grass beside a path. Pictures of one size, RGB, not larger than ``reach.SCALE``.

    What was left out and is thin itself, a hose or a cable, stays whole: there only what looked like the surface counts,
    and what lies on its other side was left out like it. Second, where the model has painted over such a thing, or None: a
    hose was torn where leaves lay on it."""
    solid = _solid(selection)
    surface = erode(solid, max(1, round(INSIDE * scale)))
    if surface.getbbox() is None:
        return None, None
    same, was, old = _like(photo, surface, scale)
    alike, now, new = _like(made, surface, scale)
    line = _lines(solid, scale)
    lost = None
    if line is not None:  # it was no surface there, and is some now
        lost = ImageChops.darker(ImageChops.subtract(alike, same), line).filter(ImageFilter.MedianFilter(5))
    change, apart = _apart(old, new), _apart(photo, made)

    least = change.point([max(LEVELS, level // 2) for level in range(256)])
    half = ImageChops.subtract(ImageChops.subtract(apart, least).point([0] + [255] * 255), solid).filter(ImageFilter.MedianFilter(3))
    things = ImageChops.invert(dilate(solid, round(3 * NEAR * scale)))
    if ImageChops.darker(things, half).histogram()[255] > RELIT * things.histogram()[255]:
        return None, lost  # it has put everything into another light: what it has changed says nothing about the surface
    found = ImageChops.darker(ImageChops.darker(was, now), half)
    # Close to the edge the old surface shines through hair and over a rim: a part of its change is enough there.
    shines = ImageChops.subtract(_through(photo, made, old, new), solid).filter(ImageFilter.MedianFilter(3))
    close = ImageChops.darker(shines, dilate(solid, round(NEAR * scale)))
    # Something broad has been changed too: the surface beside this one, or a whole tower that stands in another light.
    width = NARROW * scale
    for what, changed in ((found, ImageChops.darker(now, half)), (close, shines)):
        broad = thicker(changed.filter(ImageFilter.MedianFilter(5)), width)
        if broad is not None:
            what.paste(0, mask=dilate(broad, round(width)))
    # The same surface again inside a coil of the hose, whether the model has changed all of it or only laid some leaves there.
    beyond = thicker(_closed(ImageChops.subtract(same, solid).filter(ImageFilter.MedianFilter(5)), SEAM), width)
    left_out = ImageChops.invert(solid)
    if beyond is not None:
        beyond = dilate(beyond, SEAM)
        found.paste(0, mask=beyond)
        left_out = ImageChops.subtract(left_out, beyond)
    thick = thicker(left_out, THICK * scale)
    close = ImageChops.darker(close, dilate(thick, round(NEAR * scale))) if thick is not None else ImageChops.darker(close, found)
    for piece in pieces(found, touching=dilate(solid, max(3, round(TOUCH * scale))), block=1, most=200):
        close = ImageChops.lighter(close, piece)
    # The teeth of a fork count one by one. A wing whose feathers have all become a little like the snow is no gap.
    broad = thicker(_closed(close, SEAM), width)
    if broad is not None:
        close.paste(0, mask=dilate(broad, round(width / 2)))
    if close.getbbox() is None:
        return None, lost
    gaps = ImageChops.subtract(_closed(ImageChops.lighter(solid, close), SEAM), solid)
    # Between two gaps, and not between the grass on both sides of a hose, or in the letters of a date.
    gaps = ImageChops.darker(gaps, dilate(close, SEAM))
    return (gaps if lost is None else ImageChops.subtract(gaps, dilate(lost, SEAM))), lost


def _lines(solid: Image.Image, scale: float) -> Image.Image | None:
    """What the selection has left out that is as thin as a hose, a wire or the letters of a date, or None. Not the tips and
    curls of something larger."""
    left_out = ImageChops.invert(solid)
    larger = thicker(left_out, LINE * scale)
    if larger is None:
        return left_out if left_out.getbbox() is not None else None
    found = None
    beyond = ImageChops.invert(dilate(larger, max(1, round(LINE * scale))))  # no line ends as near as that to what it hangs on
    for piece in pieces(ImageChops.subtract(left_out, dilate(larger, 1)), touching=beyond, block=1, most=100):
        found = piece if found is None else ImageChops.lighter(found, piece)
    return found


def shown(selection: Image.Image, more: Image.Image | None = None, lost: Image.Image | None = None,
          scale: float = 1.0) -> Image.Image:
    """Where the edit shows: all of ``selection`` and what of the surface it has ``missed``, and over the edge of the
    things on it. Not over what the model has ``lost``."""
    core = _solid(selection)
    if more is not None:
        core = ImageChops.lighter(core, more)
    mask = core.filter(ImageFilter.GaussianBlur(BLUR * scale)).point(_RAMP)
    if lost is not None:  # with a rim from both sides a hose would be gone: it keeps the edge that the selection has there
        mask = Image.composite(ImageChops.darker(mask, selection), mask, dilate(lost, round(LINE * scale)))
    # Where Select's model was not sure, far back in a lawn, the outline is no edge but a wide haze. It stays one: cut at
    # its half, it made hard patches of snow on the grass.
    haze = thicker(selection.point([0] * 24 + [255] * 208 + [0] * 24), HAZE * scale)
    if haze is None:
        return mask
    width = max(1, round(HAZE * scale / 2))
    soft = selection.filter(ImageFilter.GaussianBlur(width))  # its own is full of steps
    return Image.composite(soft, mask, dilate(haze, width).filter(ImageFilter.GaussianBlur(width / 2)))


def _ramp() -> list[int]:
    """The levels of a mask that is all there up to RIM beside a straight edge, and gone FADE further, made from one
    blurred by BLUR: round where a dilation by a square makes steps."""
    full, none = (128 * math.erfc(far / BLUR / math.sqrt(2)) for far in (RIM, RIM + FADE))
    return [max(0, min(255, round(255 * (level - none) / (full - none)))) for level in range(256)]


_RAMP = _ramp()


class Behind:
    """The edits of one job that change what lies behind things. ``settings``: what the engine's part does then. It does not
    fade the edit out, and hands out the model's whole picture: what lies deep between the teeth of a fork is in that."""

    settings = {"auto_feather": False, "whole_picture": True}

    def __init__(self, service, image, visible: Image.Image, selection: Image.Image) -> None:
        self.service, self.image, self.visible, self.selection = service, image, visible, selection
        image.widened = widened(selection)

    def fit(self, layers) -> None:
        """Every one of ``layers``, a model's new results, shows up to the things. One that cannot be read keeps the mask
        it came with, which goes a little further."""
        for layer in layers:
            try:
                self._fit(layer)
            except Exception as err:  # noqa: BLE001 - never worth an edit
                self.service.app.log.info("surface: an edit keeps its mask (%s)", err)

    def _fit(self, layer) -> None:
        photo, selection, pixel = self.visible, self.selection, unit(self.visible.size)
        size = tuple(max(1, round(side / max(1.0, pixel))) for side in photo.size)
        across, down = size[0] / photo.width, size[1] / photo.height
        small = photo.convert("RGB").resize(size, Image.Resampling.BOX)
        at, made = layer.origin, small.copy()
        place = (round(at.x * across), round(at.y * down), round((at.x + at.width) * across), round((at.y + at.height) * down))
        part = Image.frombytes("RGBA", (at.width, at.height), layer.rgba)
        part = part.resize((max(1, place[2] - place[0]), max(1, place[3] - place[1])), Image.Resampling.BOX)
        made.paste(part.convert("RGB"), place[:2], part.getchannel("A"))
        chosen, scale = selection.resize(size, Image.Resampling.BOX), min(1.0, pixel)
        found, lost = missed(small, made, chosen, scale)
        if found is not None:
            # The next model paints there too. What is shown of its picture is told from that alone: it may have left whole
            # what this one has painted over.
            more = widened(ImageChops.lighter(_solid(chosen), found)).resize(photo.size, Image.Resampling.BILINEAR)
            self.image.widened = ImageChops.lighter(self.image.widened, more)
            self.service.app.log.info("surface: the outline had missed %.2f %% of the picture",
                                      100 * found.histogram()[255] / (size[0] * size[1]))
        mask = shown(chosen, found, lost, scale)
        if size != photo.size:
            mask = mask.resize(photo.size, Image.Resampling.BILINEAR)
        box = (at.x, at.y, at.x + at.width, at.y + at.height)
        mask, own = mask.crop(box), Image.frombytes("RGBA", (at.width, at.height), layer.rgba)
        # The photo itself lies where nothing is shown, as when the engine lays it back.
        back = Image.frombytes("RGBA", own.size, flatten_over_mean(photo.crop(box).convert("RGBA").tobytes()))
        back.paste(own, mask=mask.point([0] + [255] * 255))
        layer.rgba, layer.mask = back.tobytes(), mask.tobytes()
        layer.mask_kind, layer.feather, layer.grow = "pixels", 0.0, 0


class Nothing:
    """An edit of anything else."""

    settings: dict = {}

    def fit(self, layers) -> None:
        pass


def begin(service, image, selection: Image.Image | None = None) -> Behind | Nothing:
    """For the edit of ``image`` that begins now. ``selection``: what it works in, where that is not the artist's own."""
    try:
        visible, own = service.bridge._snapshot(image)
        selection = own if selection is None else selection
        if selection is not None and selection.getbbox() is not None and concerns(visible, selection, getattr(image, "exact", None)):
            return Behind(service, image, visible, selection)
    except Exception as err:  # noqa: BLE001 - never worth an edit
        service.app.log.info("surface: the edge of the selection stays as it is (%s)", err)
    return Nothing()
