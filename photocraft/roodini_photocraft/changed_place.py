# SPDX-License-Identifier: Apache-2.0
"""Where an edit of the whole photo has really changed something.

A model that edits the whole photo paints all of it anew. When it takes a mug from a table, the faces in the background
stay the same people, but every spot of the photo is a little different: moved by a pixel, a trace bluer, sharper. "Very
pretty, but it is not the fish from my kitchen", said somebody who had asked only for a ring around the plate to go.

``place`` finds what differs by more than that, and only this is shown of the result; everywhere else the photo itself stays.
It is for wishes about one thing (``concerns``): for a new light or a painting everything has to change.
Tried on 2026-12-31 on edits of whole photos. Only Pillow, one to two seconds."""

from __future__ import annotations

import math
import re

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat

from . import added, edit_check, edit_plan, named_thing, same_photo
from .edit_plan import _parts
from .reach import dilate, erode

SIDE = 1024  # the longer side of the copies that are compared: a wire is still a line there
# Everything below in pixels of these copies, and in levels of 255.
MOVED = 5  # the width of the filter that allows for a photo drawn a little beside itself
CLEAR, SLIGHT = 32, 13  # a change is one of a clear difference, with all of the slight one around it, such as a shadow
BUSY = 0.5  # this share of the fine detail of a place is no change of it
TONES = 12  # a result is made lighter or darker by so much at most (``fitted``)
SPOT = 10  # so many pixels of a clear difference make one: a crumb on a plate, and not the grain of the photo
# A wire far away is so faint at its ends that only a part of it would go. A piece longer than this, no wider and with fewer
# clear pixels for each one of its length says so: then all of the result is shown, as it always was.
LONG, THIN, FAINT = 80, 14, 0.4
GAP = 4  # parts of a change so near to each other are one
RIM, FADE = 8, 6  # around it, and how softly it ends there
MOST = 0.37  # of the photo: with more than this nothing is gained by it
# Beyond the place, so far, nothing may still have changed (``_cuts``). An even spot has less detail than EVEN; there a step of
# STEP levels is seen. In 160 results about one thing at most 0.14 of the even ground around it differed so much, in two rooms
# that were made brighter 0.70 and 0.76.
BEYOND, EVEN, STEP, GOES_ON = 14, 9, 9, 0.35


# Thin things that come or go: the faint ends of them would stay (``LONG``), whatever this module finds.
_WIRES = re.compile(r"\b(?:wires?|lines?|cables?|cords?|strings?|threads?|ropes?|scratch\w*|cracks?|dust|hairs?|rain\w*|snow\w*|"
                    r"cobwebs?|webs?|fences?|nets?|branch\w*|twigs?|creases?|folds?)\b", re.IGNORECASE)
# And what lies over all of a photo, or a large part of it, and ends nowhere.
_ALL_OVER = re.compile(r"\b(?:flare|haze|fog|smoke|mist|darkness|noise|grain|blur\w*|vignette)\b", re.IGNORECASE)
# What makes another picture of all of it, where nobody has to be told that: "turn it into a painting", "in the style of Monet". "The painting on
# the wall" and "add a poster" name things in the photo.
_KIND = (r"(?:paint(?:ing|ed)|drawing|drawn|sketch\w*|cartoon\w*|comics?|anime|manga|watercolou?r\w*|illustration|poster|"
         r"pixel art|oil|pencil|crayon\w*|charcoal|sculpture|statue|lego|emoji|sticker|icon|logo)\b")
_ART = re.compile(rf"\b(?:into|as|like|to|look|it|us|me|them|photo|picture|image|this(?= an? )|everything) (?:(?!(?:in|on|at|of|to|from|with|behind|the|this|that|my|our|his|her|their|its)\b)[\w'-]+ ){{0,3}}?{_KIND}|"
                  rf"^(?:(?:an?|please) )*(?:[\w-]+ )?{_KIND}|\bin (?:the|an?) (?:[\w-]+ ){{0,3}}?style\b|\b(?!the|this|that|my|our|his|her)[\w-]+ style$", re.IGNORECASE)
ANEW = "The whole photo was painted anew. Look at faces and small things."
ANEW_THERE = "In {} the whole photo was painted anew. Look at faces and small things."


def concerns(prompt: str) -> bool:
    """Whether ``prompt``, a wish for the whole photo, is about one thing in one place of it."""
    if _ALL_OVER.search(prompt):
        return False
    if named_thing.recolored(prompt):
        return True  # hair or a fence too: it stays where it is
    return not _WIRES.search(prompt) and (added.keeps_the_photo(prompt) or named_thing.replaced(prompt))


def anew_line(layers) -> str:
    """What the card with the results ``layers`` says of those for which all of the photo was painted anew, "" for none."""
    found = [number for number, layer in enumerate(layers, 1) if getattr(layer, "anew", False) is True]
    return "" if not found else ANEW if len(found) == len(layers) else ANEW_THERE.format(added.numbered(found))


def finish(service, image, prompt: str, layers: list, beside=()) -> None:
    """The results of an edit of the whole photo are ready: each shows only the place it has changed, where the wish is about
    one thing. Where all of a photo was painted anew the line under the results says so. ``beside``: all results of the run in
    their order, where others than these ``layers`` are among them."""
    try:
        photo, selection = service.bridge._snapshot(image)
        counts = selection.histogram() if selection is not None else None
        if counts is not None and sum(level * n for level, n in enumerate(counts)) < edit_plan.WHOLE * 255 * sum(counts):
            return
        fits, art = concerns(prompt), _ART.search(prompt) is not None
        for layer in layers:
            if (getattr(layer.found, "new", False) or getattr(layer.found, "cut_out", False)
                    or layer.origin.width != photo.width or layer.origin.height != photo.height):
                continue  # another picture altogether, or the photo itself with something cut out of it: they have a line of their own
            if edit_check.unchanged(photo, selection, [layer]):
                continue
            layer.anew = not (fits and _only_there(photo, layer)) and not art
        card = (*(getattr(service, "layers", None) or ()), *(beside or layers))
        if anew_line(card):
            service._tell_apart(card, lines=False)
        elif fits:
            service.app.log.info("whole photo: only what has changed is shown")
    except Exception as err:  # noqa: BLE001 - never worth an edit
        service.app.log.info("whole photo: shown as it came (%s)", err)


def _only_there(photo: Image.Image, layer) -> bool:
    """``layer`` shows only what it has changed. False where that is all of it, or nothing."""
    made = Image.frombytes("RGBA", photo.size, layer.rgba)
    before, after = photo.convert("RGB"), made.convert("RGB")
    # Never a patchwork of the photo and of another picture.
    another = layer.found is None and same_photo.likeness(before, after) < same_photo.ANOTHER  # else that is known
    mask = None if another else place(before, after)
    if mask is None:
        return False
    shown = fitted(before, after, mask).convert("RGBA")
    shown.putalpha(made.getchannel("A"))
    layer.rgba, layer.mask = shown.tobytes(), mask.tobytes()
    layer.mask_kind, layer.feather, layer.grow = "pixels", 0.0, 0
    return True


def place(photo: Image.Image, result: Image.Image) -> Image.Image | None:
    """The mask of what has changed in ``result``, as large as ``photo`` (both RGB, of one size). None where that is nothing,
    or so much that the edit is one of all of it."""
    factor = min(1.0, SIDE / max(photo.size))
    size = tuple(max(1, round(side * factor)) for side in photo.size)
    was, now = (picture.resize(size, Image.Resampling.BOX) for picture in (photo, result))
    now = _toned(was, now)
    # The color on its own too: between a bright sky and a dark window the narrow roof of a gray car may have any brightness
    # and stay what it was, but not turn red. A trace of color along an edge is none: it is no wider than two pixels.
    colored = _differs(_hues(was), _hues(now)).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))
    differs = ImageChops.lighter(_differs(was, now), colored)
    clear = differs.point([0] * CLEAR + [255] * (256 - CLEAR))
    if clear.getbbox() is None:
        return None
    joined = dilate(differs.point([0] * SLIGHT + [255] * (256 - SLIGHT)), GAP)
    data, width, found = clear.tobytes(), clear.width, Image.new("L", size)
    draw = ImageDraw.Draw(found)
    for part in _parts(joined):
        sure = sum(data.count(255, y * width + start, y * width + end) for y, start, end in part)
        if sure >= SPOT:
            across = max(end for _y, _start, end in part) - min(start for _y, start, _end in part)
            long = math.hypot(across, part[-1][0] - part[0][0])
            if long > LONG and sum(end - start for _y, start, end in part) < THIN * long and sure < FAINT * long:
                return None
            for y, start, end in part:
                draw.line([(start, y), (end - 1, y)], fill=255)
    if found.getbbox() is None:
        return None
    mask = dilate(ImageChops.lighter(erode(found, GAP), clear), RIM)
    if mask.histogram()[255] > MOST * mask.width * mask.height:
        return None
    if _cuts(was, now, mask):
        return None
    return mask.filter(ImageFilter.GaussianBlur(FADE / 2)).resize(photo.size, Image.Resampling.BILINEAR)


def _cuts(was: Image.Image, now: Image.Image, mask: Image.Image) -> bool:
    """Whether the change goes on where the ``mask`` ends: a wall that has become lighter all over, and only here and there
    clearly so. It showed as clouds with an edge. Told on even surfaces, where such an edge is seen."""
    around = ImageChops.subtract(dilate(mask, BEYOND), mask)
    around = ImageChops.darker(around, _busy(was).point([255] * EVEN + [0] * (256 - EVEN)))
    one, two = (picture.filter(ImageFilter.GaussianBlur(BEYOND / 4)) for picture in (was, now))
    counts = _most(ImageChops.difference(one, two)).histogram(around)
    return sum(counts) > 100 and sum(counts[STEP:]) > GOES_ON * sum(counts)


def _differs(was: Image.Image, now: Image.Image) -> Image.Image:
    """How much of ``now`` is not in ``was`` there, and the other way round: a wire that was taken away is nowhere near in
    the result, and one that was added is not in the photo. Without what grass, leaves and the skin of a fish differ by,
    which are drawn anew blade by blade and stay grass, leaves and skin."""
    return ImageChops.subtract(ImageChops.lighter(_beside(now, was), _beside(was, now)),
                               _busy(was).point([min(255, round(BUSY * level)) for level in range(256)]))


def _hues(picture: Image.Image) -> Image.Image:
    """How far the three colors of each pixel are from each other, whatever its brightness: 128 is not at all."""
    red, green, blue = picture.split()
    return Image.merge("RGB", [ImageChops.subtract(one, two, 1, 128) for one, two in ((red, green), (green, blue), (blue, red))])


def _most(picture: Image.Image) -> Image.Image:
    red, green, blue = picture.split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue)


def _beside(one: Image.Image, other: Image.Image) -> Image.Image:
    """How far each pixel of ``one`` is from everything ``other`` has around that place."""
    one, other = (picture.filter(ImageFilter.GaussianBlur(0.6)) for picture in (one, other))
    above = ImageChops.subtract(one, other.filter(ImageFilter.MaxFilter(MOVED)))
    below = ImageChops.subtract(other.filter(ImageFilter.MinFilter(MOVED)), one)
    return _most(ImageChops.lighter(above, below))


def _busy(picture: Image.Image) -> Image.Image:
    """How much of fine detail there is around each pixel."""
    return _most(ImageChops.subtract(picture.filter(ImageFilter.MaxFilter(3)), picture.filter(ImageFilter.MinFilter(3)))
                 ).filter(ImageFilter.GaussianBlur(MOVED))


def fitted(photo: Image.Image, result: Image.Image, mask: Image.Image) -> Image.Image:
    """``result`` in the tones the photo has around the ``mask`` (all of one size): in a clear sky a trace of another blue
    shows as a band where a wire was."""
    factor = min(1.0, SIDE / 4 / max(photo.size))
    size = tuple(max(1, round(side * factor)) for side in photo.size)
    outside = ImageChops.invert(dilate(mask.resize(size, Image.Resampling.BOX).point([0] + [255] * 255), 1))
    if outside.getbbox() is None:
        return result
    was, now = (_mean_around(picture.resize(size, Image.Resampling.BOX), outside) for picture in (photo, result))
    limit = [min(TONES, level) for level in range(256)] * 3
    more, less = (ImageChops.subtract(one, two).point(limit).resize(photo.size, Image.Resampling.BICUBIC)
                  for one, two in ((was, now), (now, was)))
    return ImageChops.subtract(ImageChops.add(result, more), less)


def _mean_around(picture: Image.Image, where: Image.Image) -> Image.Image:
    """The mean color of ``picture`` in ``where`` near each pixel, and of all of it where there is none near."""
    found = Image.new("RGB", picture.size, tuple(round(level) for level in ImageStat.Stat(picture, where).mean))
    rgba = picture.convert("RGBA")
    rgba.putalpha(where)
    for radius in (32, 8):
        near = rgba.convert("RGBa").filter(ImageFilter.GaussianBlur(radius)).convert("RGBA")
        found.paste(near.convert("RGB"), mask=near.getchannel("A").point([0] * 24 + [255] * 232))
    return found.filter(ImageFilter.GaussianBlur(4))


def _toned(was: Image.Image, now: Image.Image) -> Image.Image:
    """``now`` without the trace of another color that lies over all of it."""
    alike = _most(ImageChops.difference(was, now)).point([255] * 32 + [0] * 224)
    if alike.getbbox() is None:
        return now
    off = [round(a - b) for a, b in zip(ImageStat.Stat(was, alike).mean, ImageStat.Stat(now, alike).mean, strict=True)]
    return Image.merge("RGB", [band.point([max(0, min(255, level + by)) for level in range(256)])
                               for band, by in zip(now.split(), off, strict=True)])
