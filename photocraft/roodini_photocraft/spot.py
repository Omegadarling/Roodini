# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The spot a batch of results changed, and pictures of it from memory: the thumbnails, Compare and Hold show the
changed area before and after, up to full size, without opening any tab in PhotoCraft.

Only PIL. ``Review`` is built once per batch from the canvas the job read (``PCImage.source``) and is read-only after
that, so the Tk thread and Compare's worker can both use it."""

from __future__ import annotations

import io
import math
import threading
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from PIL import Image, ImageChops, ImageFilter

from .staged_preview import _strip_preview

Box = tuple[int, int, int, int]  # left, top, right, bottom in canvas pixels

GREY = (128, 128, 128)
AREA_MIN = 1440  # the kept area is at least this wide and high (or the whole canvas)
BEFORE_SIDE = 2560  # the kept "before" picture is at most this long ...
BEFORE_PIXELS = 6_000_000  # ... and this many pixels
NEAR_PIXELS = 8_000_000  # the full-size copy around the spot, for pictures shown at 100%
NEAR_ROOM = (1400, 700)  # it covers at least this much around the spot (Compare's largest pictures)
STRIPS = 4 * 1024 * 1024  # larger regions are reduced in strips, with a bounded working set


def _origin(layer) -> Box | None:
    o = getattr(layer, "origin", None)
    try:
        x, y = int(getattr(o, "x", 0)), int(getattr(o, "y", 0))
        w, h = int(o.width), int(o.height)
    except (AttributeError, TypeError, ValueError):
        return None
    return (x, y, x + w, y + h) if w > 0 and h > 0 else None


def _clip(box: Box | None, limit: Box | None) -> Box | None:
    if box is None or limit is None:
        return None
    left, top = max(box[0], limit[0]), max(box[1], limit[1])
    right, bottom = min(box[2], limit[2]), min(box[3], limit[3])
    return (left, top, right, bottom) if right > left and bottom > top else None


def _pad(box: Box, room: int) -> Box:
    return box[0] - room, box[1] - room, box[2] + room, box[3] + room


def union(boxes) -> Box | None:
    """The smallest box holding every box given (None entries are skipped)."""
    found = [b for b in boxes if b is not None]
    if not found:
        return None
    return min(b[0] for b in found), min(b[1] for b in found), max(b[2] for b in found), max(b[3] for b in found)


def _plane(mode: str, size, data) -> Image.Image:
    return Image.frombuffer(mode, size, data, "raw", mode, 0, 1)


def changed_box(layer, canvas) -> Box | None:
    """Where ``layer`` can change the picture, in canvas pixels: its mask's box grown by its grow and feather, or its
    opaque pixels when it has no mask; inside its own origin and the canvas (width, height)."""
    origin = _origin(layer)
    if origin is None:
        return None
    limit = _clip(origin, (0, 0, int(canvas[0]), int(canvas[1])))
    kind = getattr(layer, "mask_kind", "") or ""
    feather = math.ceil(max(0.0, float(getattr(layer, "feather", 0) or 0)))
    width, height = origin[2] - origin[0], origin[3] - origin[1]
    try:
        if kind == "pixels" and getattr(layer, "mask", None) is not None and len(layer.mask) == width * height:
            found = _plane("L", (width, height), layer.mask).getbbox()
            if found is None:
                return None
            box = (found[0] + origin[0], found[1] + origin[1], found[2] + origin[0], found[3] + origin[1])
            return _clip(_pad(box, feather), limit)
        if kind == "selection":
            chosen = getattr(layer, "selection", None)
            if chosen is not None and len(chosen) == int(canvas[0]) * int(canvas[1]):
                found = _plane("L", (int(canvas[0]), int(canvas[1])), chosen).getbbox()
                if found is None:
                    return None
                grow = max(0, int(getattr(layer, "grow", 0) or 0))
                return _clip(_pad(found, grow + feather), limit)
            return limit
        rgba = getattr(layer, "rgba", None)
        if rgba is not None and len(rgba) == width * height * 4:
            found = _plane("RGBA", (width, height), rgba).getchannel("A").getbbox()
            if found is None:
                return None
            return _clip((found[0] + origin[0], found[1] + origin[1], found[2] + origin[0], found[3] + origin[1]),
                         limit)
    except (TypeError, ValueError):
        pass
    return limit


def view_box(spot: Box, frame, limit: Box) -> Box:
    """The part of the canvas a frame of ``frame`` (width, height) shows for ``spot``: the spot with room around it,
    widened to the frame's proportions and never smaller than the frame (nothing is shown above 100%), moved inside
    ``limit``. Where ``limit`` is narrower than that, the box stops at it and the frame shows bars. Whole pixels."""
    fw, fh = max(1, int(frame[0])), max(1, int(frame[1]))
    width, height = spot[2] - spot[0], spot[3] - spot[1]
    room = max(24, round(0.15 * max(width, height)))
    bw, bh = width + 2 * room, height + 2 * room
    if bw * fh < bh * fw:
        bw = math.ceil(bh * fw / fh)
    else:
        bh = math.ceil(bw * fh / fw)
    if bw < fw or bh < fh:
        bw, bh = fw, fh
    bw, bh = min(bw, limit[2] - limit[0]), min(bh, limit[3] - limit[1])
    cx, cy = (spot[0] + spot[2]) / 2, (spot[1] + spot[3]) / 2
    left = min(max(limit[0], round(cx - bw / 2)), limit[2] - bw)
    top = min(max(limit[1], round(cy - bh / 2)), limit[3] - bh)
    return left, top, left + bw, top + bh


def fit(box: Box, frame) -> tuple[int, int]:
    """The size ``box`` is shown at in a frame of ``frame``: as large as fits, at most full size."""
    width, height = box[2] - box[0], box[3] - box[1]
    scale = min(frame[0] / width, frame[1] / height, 1.0)
    return max(1, round(width * scale)), max(1, round(height * scale))


def _reduce(plane: Image.Image, region: Box, size) -> Image.Image:
    """``region`` of ``plane`` at ``size``. Only the region is ever copied: PIL's resize of a whole RGBA picture would
    first make a premultiplied copy of all of it, so the region is cut out first, and a large one is reduced in strips
    with a bounded working set (staged_preview._strip_preview)."""
    width, height = region[2] - region[0], region[3] - region[1]
    if (width, height) == tuple(size):
        return plane.crop(region)
    if width * height > STRIPS and max(width, height) <= 16384:
        return _strip_preview(plane, region, tuple(size))
    return plane.crop(region).resize(tuple(size), Image.Resampling.BILINEAR)


def _grow(mask: Image.Image, radius: int) -> Image.Image:
    """The selection grown by ``radius`` pixels as PhotoCraft's mask is (staged_preview's estimate)."""
    if radius <= 0:
        return mask
    if radius <= 8:
        return mask.filter(ImageFilter.MaxFilter(2 * radius + 1))
    return mask.filter(ImageFilter.GaussianBlur(radius / 2)).point(lambda v: 255 if v >= 8 else 0)


def _matte(layer, box: Box, canvas, scale: float) -> Image.Image | None:
    """The layer's mask over ``box`` (canvas pixels) before its own alpha, at ``scale``; None: fully open."""
    origin = _origin(layer)
    kind = getattr(layer, "mask_kind", "") or ""
    feather = max(0.0, float(getattr(layer, "feather", 0) or 0))
    out = (max(1, round((box[2] - box[0]) * scale)), max(1, round((box[3] - box[1]) * scale)))
    if kind == "pixels" and getattr(layer, "mask", None) is not None and origin is not None:
        size = origin[2] - origin[0], origin[3] - origin[1]
        if len(layer.mask) != size[0] * size[1]:
            return None
        plane, offset, limit = _plane("L", size, layer.mask), origin[:2], (0, 0, *size)
    elif kind == "selection":
        chosen = getattr(layer, "selection", None)
        size = int(canvas[0]), int(canvas[1])
        if chosen is None or len(chosen) != size[0] * size[1]:
            return None
        plane, offset, limit = _plane("L", size, chosen), (0, 0), (0, 0, *size)
    else:
        return None
    grow = max(0, int(getattr(layer, "grow", 0) or 0)) if kind == "selection" else 0
    # A window around the box with room for the grow and the blur, inside the plane: the blur clamps at the plane's
    # edges as bridge._mask_image's blur of the whole mask does, and is exact inside.
    room = grow + math.ceil(3 * feather) + 4
    local = (box[0] - offset[0], box[1] - offset[1], box[2] - offset[0], box[3] - offset[1])
    window = _clip(_pad(local, room), limit)
    full = Image.new("L", out, 0)
    if window is None:
        return full
    if scale >= 0.5:
        part = _grow(plane.crop(window), grow)
        if feather > 0:
            part = part.filter(ImageFilter.GaussianBlur(feather / 2))
        wide = Image.new("L", (local[2] - local[0], local[3] - local[1]), 0)
        wide.paste(part, (window[0] - local[0], window[1] - local[1]))
        return wide if wide.size == out else wide.resize(out, Image.Resampling.BILINEAR)
    small = (max(1, round((window[2] - window[0]) * scale)), max(1, round((window[3] - window[1]) * scale)))
    part = _grow(_reduce(plane, window, small), round(grow * scale))
    if feather > 0:
        part = part.filter(ImageFilter.GaussianBlur(feather * scale / 2))
    full.paste(part, (round((window[0] - local[0]) * scale), round((window[1] - local[1]) * scale)))
    return full


def _laid(layer, box: Box, shown, canvas):
    """What ``layer`` puts over ``box`` drawn at ``shown`` (width, height): (its pixels, how much each covers, where they
    go), or None where it has nothing there."""
    origin = _origin(layer)
    rgba = getattr(layer, "rgba", None)
    if origin is None or rgba is None:
        return None
    size = origin[2] - origin[0], origin[3] - origin[1]
    if len(rgba) != size[0] * size[1] * 4:
        return None
    part = _clip(box, origin)
    if part is None:
        return None
    sx, sy = shown[0] / (box[2] - box[0]), shown[1] / (box[3] - box[1])
    at = (round((part[0] - box[0]) * sx), round((part[1] - box[1]) * sy))
    out = (max(1, round((part[2] - part[0]) * sx)), max(1, round((part[3] - part[1]) * sy)))
    local = (part[0] - origin[0], part[1] - origin[1], part[2] - origin[0], part[3] - origin[1])
    pixels = _reduce(_plane("RGBA", size, rgba), local, out)  # read in place: no copy of the whole layer
    alpha = pixels.getchannel("A")
    matte = _matte(layer, part, canvas, min(sx, sy))
    if matte is not None:
        if matte.size != alpha.size:
            matte = matte.resize(alpha.size, Image.Resampling.BILINEAR)
        alpha = ImageChops.multiply(alpha, matte)
    return pixels, alpha, at


def cover(layer, box: Box, size, canvas) -> Image.Image:
    """How much ``layer`` covers of ``box``, drawn at ``size``, 0 to 255: outside it a result leaves the photo alone."""
    found = Image.new("L", tuple(size), 0)
    laid = _laid(layer, box, size, canvas)
    if laid is not None:
        found.paste(laid[1], laid[2])
    return found


def _layer_over(base: Image.Image, layer, box: Box, canvas) -> Image.Image:
    """``base`` (the picture of ``box``) with ``layer`` on top, as PhotoCraft shows it at 100% opacity."""
    laid = _laid(layer, box, base.size, canvas)
    if laid is None:
        return base
    pixels, alpha, at = laid
    picture = base.copy()
    picture.paste(pixels.convert("RGB"), at, alpha)
    return picture


def layer_picture(layer, box: Box, size, canvas=None) -> Image.Image:
    """The result alone over neutral grey, for a batch whose original Roodini did not keep."""
    origin = _origin(layer)
    canvas = canvas or ((origin[2], origin[3]) if origin else (box[2], box[3]))
    return _layer_over(Image.new("RGB", tuple(size), GREY), layer, box, canvas)


@dataclass(frozen=True)
class _Copy:
    box: Box  # the canvas area it holds
    scale: float
    image: Image.Image  # RGB over grey


class Whole:
    """All of the picture as the job read it, at its own size, for a closer look (``closer``). It would be 72 MB for a photo of
    24 megapixels, for as long as the results wait, so it is packed as a very good JPEG, on a thread of its own: the
    results do not wait for it. Both pictures of Compare are drawn on it, so where nothing was changed they are the same."""

    QUALITY = 96

    def __init__(self, source: Image.Image, offset, canvas) -> None:
        self._at, self._canvas = (int(offset[0]), int(offset[1])), (int(canvas[0]), int(canvas[1]))
        self._packed = b""
        self._packing = threading.Thread(target=self._pack, args=(source,), name="Roodini whole picture", daemon=True)
        self._packing.start()

    def _pack(self, source: Image.Image) -> None:
        try:
            if source.mode == "RGBA" and source.getchannel("A").getextrema()[0] < 255:
                plain = _before(source, (0, 0), (0, 0, *source.size), 1.0)  # its see-through parts grey, as everywhere here
            else:
                plain = source.convert("RGB")
            out = io.BytesIO()
            plain.save(out, "JPEG", quality=self.QUALITY, subsampling=0)
            self._packed = out.getvalue()
        except Exception:  # noqa: BLE001 - then a closer look has what the review keeps by itself
            self._packed = b""

    def open(self) -> _Copy | None:
        """The picture, unpacked; None where it could not be kept. Not for Tk's thread: it can take a moment."""
        self._packing.join()
        if not self._packed:
            return None
        with Image.open(io.BytesIO(self._packed)) as packed:
            image = packed.convert("RGB")
        if image.size != self._canvas or self._at != (0, 0):  # after an Expand it lies inside the new canvas
            image = _before(image, self._at, (0, 0, *self._canvas), 1.0)
        return _Copy((0, 0, *self._canvas), 1.0, image)


@dataclass(frozen=True)
class Review:
    """The picture as the job read it, around the changed spot, kept for one batch."""

    canvas: tuple[int, int]
    spot: Box
    area: Box
    copies: tuple[_Copy, ...] = field(default=())
    above: str = ""  # the chosen layer's name when the job read the picture without the layers above it, else ""
    whole: Whole | None = field(default=None, compare=False)  # all of it at its own size, where the copies do not hold that
    later: bool = False  # Roodini had changed this picture before the job: what it read is not the photo as it was
    first: Callable[[], Image.Image] | None = field(default=None, compare=False)  # reads that photo then, where its file can show it

    @property
    def limit(self) -> Box:
        """How far a closer look may go."""
        return (0, 0, *self.canvas) if self.whole is not None or self.complete else self.area

    @property
    def complete(self) -> bool:
        """Whether the copies hold all of the picture at its own size."""
        return any(copy.scale >= 1.0 and copy.box == (0, 0, *self.canvas) for copy in self.copies)

    def beginning(self) -> Review | None:
        """This review with the photo as it was before all of Roodini's changes in place of what the job read. None where that is
        not to be had. Not for Tk's thread: it reads the photo's file."""
        try:
            photo = self.first() if self.first is not None else None
            if photo is None or photo.size != self.canvas:
                return None
            everything = (0, 0, *self.canvas)
            return replace(self, copies=(_Copy(everything, 1.0, _before(photo, (0, 0), everything, 1.0)),), whole=None, first=None)
        except Exception:  # noqa: BLE001 - moved or damaged meanwhile: then there is the state before this step
            return None

    @classmethod
    def build(cls, source, offset, layers, canvas=None) -> Review | None:
        """From ``source`` (the job's first read of the canvas, RGBA) placed at ``offset`` in today's canvas (an Expand
        moved it), and ``layers`` (the batch). None when there is nothing to show; never raises."""
        try:
            return cls._build(source, offset, list(layers or ()), canvas)
        except Exception:  # noqa: BLE001 - the thumbnails then show the results alone
            return None

    @classmethod
    def _build(cls, source, offset, layers, canvas):
        if not isinstance(source, Image.Image) or not layers:
            return None
        dx, dy = int(offset[0]), int(offset[1])
        if canvas is None:
            right = max([source.width + dx] + [b[2] for b in map(_origin, layers) if b])
            bottom = max([source.height + dy] + [b[3] for b in map(_origin, layers) if b])
            canvas = (right, bottom)
        canvas = (int(canvas[0]), int(canvas[1]))
        whole = (0, 0, *canvas)
        spot = union(changed_box(layer, canvas) for layer in layers)
        if spot is None:
            return None
        width, height = spot[2] - spot[0], spot[3] - spot[1]
        grow_x = max(width, (AREA_MIN - width + 1) // 2)
        grow_y = max(height, (AREA_MIN - height + 1) // 2)
        area = _shift_inside((spot[0] - grow_x, spot[1] - grow_y, spot[2] + grow_x, spot[3] + grow_y), whole)
        aw, ah = area[2] - area[0], area[3] - area[1]
        scale = min(1.0, BEFORE_SIDE / max(aw, ah), math.sqrt(BEFORE_PIXELS / (aw * ah)))
        copies = [_Copy(area, scale, _before(source, (dx, dy), area, scale))]
        if scale < 1.0:
            near = _shift_inside(view_box(spot, NEAR_ROOM, whole), whole)
            if (near[2] - near[0]) * (near[3] - near[1]) <= NEAR_PIXELS:
                copies.insert(0, _Copy(near, 1.0, _before(source, (dx, dy), near, 1.0)))
        return cls(canvas, spot, area, tuple(copies))

    def picture(self, layer, box: Box, size, whole: _Copy | None = None) -> Image.Image:
        """``box`` of the canvas at ``size`` (RGB): the original (``layer`` None), or the original with ``layer``.
        ``whole``: all of it at its own size, for a closer look."""
        size = (max(1, int(size[0])), max(1, int(size[1])))
        need = min(size[0] / (box[2] - box[0]), size[1] / (box[3] - box[1]))
        held = [c for c in (*self.copies, *((whole,) if whole is not None else ())) if _clip(box, c.box) == box]
        fine = [c for c in held if c.scale >= need - 1e-9]
        choices = fine or sorted(held, key=lambda c: -c.scale) or list(self.copies)
        base = Image.new("RGB", size, GREY)
        part = _clip(box, choices[0].box) if choices else None
        if part is not None:
            copy = choices[0]
            sx, sy = size[0] / (box[2] - box[0]), size[1] / (box[3] - box[1])
            # A whole number of pixels stands for its box, so its true scale is a hair off ``copy.scale``: with that one the part
            # reached beyond its edge in about one of ten large places, and Pillow refuses such a part.
            (left, top, right, bottom), (wide, high) = copy.box, copy.image.size
            across, down = wide / (right - left), high / (bottom - top)
            inner = ((part[0] - left) * across, (part[1] - top) * down,
                     min(wide, (part[2] - left) * across), min(high, (part[3] - top) * down))
            out = (max(1, round((part[2] - part[0]) * sx)), max(1, round((part[3] - part[1]) * sy)))
            if copy.scale == 1.0 and out == (part[2] - part[0], part[3] - part[1]):
                region = copy.image.crop(tuple(round(v) for v in inner))  # 100%: the very pixels
            else:
                region = copy.image.resize(out, Image.Resampling.BILINEAR, box=inner)
            base.paste(region, (round((part[0] - box[0]) * sx), round((part[1] - box[1]) * sy)))
        return base if layer is None else _layer_over(base, layer, box, self.canvas)

    def full_size(self, box: Box, size) -> bool:
        """Whether ``box`` shown at ``size`` is the picture at 100%, pixel for pixel."""
        return (box[2] - box[0], box[3] - box[1]) == tuple(size) and any(
            c.scale >= 1.0 and _clip(box, c.box) == box for c in self.copies)


def _shift_inside(box: Box, limit: Box) -> Box:
    """``box`` moved inside ``limit``, and cut to it where it is larger."""
    width, height = min(box[2] - box[0], limit[2] - limit[0]), min(box[3] - box[1], limit[3] - limit[1])
    left = min(max(limit[0], box[0]), limit[2] - width)
    top = min(max(limit[1], box[1]), limit[3] - height)
    return left, top, left + width, top + height


def _before(source: Image.Image, offset, area: Box, scale: float) -> Image.Image:
    """``area`` of the canvas as the job read it, RGB over grey (the band an Expand added stays grey), at ``scale``."""
    out = (max(1, round((area[2] - area[0]) * scale)), max(1, round((area[3] - area[1]) * scale)))
    picture = Image.new("RGB", out, GREY)
    placed = (offset[0], offset[1], offset[0] + source.width, offset[1] + source.height)
    part = _clip(area, placed)
    if part is None:
        return picture
    local = (part[0] - offset[0], part[1] - offset[1], part[2] - offset[0], part[3] - offset[1])
    size = (max(1, round((part[2] - part[0]) * scale)), max(1, round((part[3] - part[1]) * scale)))
    at = (round((part[0] - area[0]) * scale), round((part[1] - area[1]) * scale))
    if source.mode == "RGBA":
        pixels = _reduce(source, local, size)
        picture.paste(pixels.convert("RGB"), at, pixels.getchannel("A"))  # transparent parts stay grey
    else:
        picture.paste(_reduce(source, local, size).convert("RGB"), at)
    return picture
