# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""A closer look at Compare's two pictures: the wheel comes nearer at the place of the pointer, pulling moves both, and
turning back or a double-click shows all of it again.

On a small screen a face is no bigger than a thumbnail there, and whoever wanted to know whether an eye was still right
turned the wheel over it and nothing happened. ``View`` is where one looks, ``picture`` what is seen there, cut out of the
full pictures (``spot.Review``). ``outline`` draws the thin line around what a result changes. No Tk."""

from __future__ import annotations

import math
import sys

from PIL import Image, ImageChops, ImageFilter

from . import spot

STEP = 1.25  # one turn of the wheel
MOST = 4.0   # screen pixels for each pixel of the photo
STOPS = (1.0, 2.0)  # the wheel stops at the photo's own pixels, and at twice that
SOLID = 26   # from here on (of 255) a result covers the photo


def turns(delta: int, platform: str = sys.platform) -> float:
    """How many turns of the wheel an event stands for. A Mac counts in ones and sends many of them."""
    if platform == "darwin" and abs(delta) < 120:
        return max(-1.0, min(1.0, delta / 4))
    return max(-3.0, min(3.0, delta / 120))


class View:
    """Where in the photo one looks: the middle, in the photo's pixels, and how large. ``scale`` None: all of it, as Compare
    opens. ``base`` is that first picture: (the part of the photo, the size it is shown at, the frame, how far one may go)."""

    def __init__(self) -> None:
        self.scale: float | None = None
        self.middle = 0.0, 0.0

    @property
    def key(self) -> tuple[float, float, float] | None:
        return None if self.scale is None else (*self.middle, self.scale)

    def all(self) -> bool:
        """Show all of it again. True when that changes anything."""
        changed, self.scale = self.scale is not None, None
        return changed

    def _now(self, base) -> tuple[float, float, float, float]:
        """(The least scale, the scale, the middle) of what is seen now."""
        (left, top, right, bottom), size, _frame, _limit = base
        least = size[0] / (right - left)
        if self.scale is None:
            return least, least, (left + right) / 2, (top + bottom) / 2
        return least, self.scale, *self.middle

    def turn(self, by: float, at, base) -> bool:
        """Come nearer by so many turns of the wheel, or go back (``by`` under 0). The place under the pointer stays there:
        ``at``, from the middle of the frame. True when that changes anything."""
        _least, scale, _x, _y = self._now(base)
        wanted = min(MOST, scale * STEP ** by)
        for stop in STOPS:
            if min(scale, wanted) < stop - 1e-6 and max(scale, wanted) > stop + 1e-6:
                wanted = stop
                break
        return self.to(wanted, at, base)

    def to(self, wanted: float, at, base) -> bool:
        least, scale, x, y = self._now(base)
        if wanted <= least * 1.02:
            return self.all()
        before = self.key
        self.scale = wanted
        self._go(x + at[0] / scale - at[0] / wanted, y + at[1] / scale - at[1] / wanted, base)
        return self.key != before

    def pull(self, dx: float, dy: float, base) -> bool:
        """The photo moves with the hand by so many pixels of the screen."""
        if self.scale is None or not (dx or dy):
            return False
        before = self.key
        self._go(self.middle[0] - dx / self.scale, self.middle[1] - dy / self.scale, base)
        return self.key != before

    def _go(self, x: float, y: float, base) -> None:
        """Look at ``x``, ``y``, but never past the photo's edge."""
        _box, _size, frame, limit = base
        found = []
        for want, side, low, high in ((x, frame[0], limit[0], limit[2]), (y, frame[1], limit[1], limit[3])):
            half = side / self.scale / 2
            found.append((low + high) / 2 if high - low <= 2 * half else min(max(want, low + half), high - half))
        self.middle = found[0], found[1]


def _placed(key, frame, canvas):
    """The whole pixels of the photo that a frame of ``frame`` shows for ``View.key``, the size they are drawn at, and where
    their corner lies in the frame."""
    x, y, scale = key
    left, top = x - frame[0] / scale / 2, y - frame[1] / scale / 2
    box = (max(0, math.floor(left)), max(0, math.floor(top)),
           min(canvas[0], math.ceil(left + frame[0] / scale)), min(canvas[1], math.ceil(top + frame[1] / scale)))
    size = max(1, round((box[2] - box[0]) * scale)), max(1, round((box[3] - box[1]) * scale))
    return box, size, (round((box[0] - left) * scale), round((box[1] - top) * scale))


def picture(review: spot.Review, layer, key, frame, paper=(0, 0, 0), whole=None) -> Image.Image:
    """What a frame of ``frame`` shows of the original (``layer`` None) or of the result ``layer`` for ``View.key``.
    ``whole``: all of the original at its own size (``spot.Whole.open``)."""
    box, size, at = _placed(key, frame, review.canvas)
    shown = Image.new("RGB", tuple(frame), paper)
    shown.paste(review.picture(layer, box, size, whole), at)
    return shown


def covered(review: spot.Review, layer, key, frame) -> Image.Image:
    """Where ``layer`` covers the photo in the same frame, 0 to 255."""
    box, size, at = _placed(key, frame, review.canvas)
    shown = Image.new("L", tuple(frame), 0)
    shown.paste(spot.cover(layer, box, size, review.canvas), at)
    return shown


def outline(shown: Image.Image, cover: Image.Image, width: int, light, dark) -> Image.Image:
    """``shown`` with a thin line around what ``cover`` covers, ``width`` pixels wide. Just outside it, so that it hides
    nothing of the change, and with a dark one around it, so that it is seen on a bright photo too."""
    solid = cover.point(lambda v: 255 if v >= SOLID else 0)
    if solid.getbbox() is None or solid.getextrema()[0] == 255:
        return shown
    near = solid.filter(ImageFilter.MaxFilter(2 * width + 1))
    far = near.filter(ImageFilter.MaxFilter(2 * width + 1))
    drawn = shown.copy()
    drawn.paste(dark, mask=ImageChops.subtract(far, near))
    drawn.paste(light, mask=ImageChops.subtract(near, solid))
    return drawn


def everywhere(cover: Image.Image) -> bool:
    """Whether there is no line to draw, because the result covers all of it."""
    return cover.getextrema()[0] >= SOLID
