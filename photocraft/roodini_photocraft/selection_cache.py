# SPDX-License-Identifier: Apache-2.0
"""Bounded, per-engine answers for repeated questions about exactly the same pixels, and an object as a cut-out."""

from __future__ import annotations

import hashlib
import io
import threading
from collections import OrderedDict

from PIL import Image, ImageChops


def png(picture):
    stream = io.BytesIO()
    picture.save(stream, "PNG", compress_level=1)
    return stream.getvalue()


def fingerprint(picture):
    """Hash before PNG compression. The upload still uses the hash of the actual file.

    Palette, colour profile, transparency key or orientation can affect how the server
    opens the picture. In those cases use the actual PNG and keep it for this upload.
    """
    if picture.mode in ("RGB", "RGBA", "L") and not any(
        field in picture.info for field in ("exif", "icc_profile", "transparency")
    ):
        return (picture.mode, picture.size, hashlib.sha256(picture.tobytes()).digest()), None
    data = png(picture)
    return ("png", picture.size, hashlib.sha256(data).digest()), data


class Cut:
    """One found object, kept as its box and the pixels in it: on a photo about a thirtieth of the full mask. It answers
    what choosing an object asks of a mask (``size``, ``width``, ``height``, ``getpixel``, ``crop``, ``getextrema``,
    ``histogram``, ``point``) exactly as the full mask does."""

    __slots__ = ("_clean", "_counts", "_extrema", "_loose", "_main", "_pieces", "box", "pixels", "size")

    def __init__(self, matte):
        solid = matte.point(lambda alpha: 0 if alpha < 6 else alpha)  # wevisone.clean_matte drops the rest first thing
        self.size: tuple[int, int] = matte.size
        self.box: tuple[int, int, int, int] = solid.getbbox() or (0, 0, 1, 1)
        self.pixels = solid.crop(self.box)
        low, high = self.pixels.getextrema()
        self._extrema = (low if self.pixels.size == self.size else 0, high)
        counts = self.pixels.histogram()
        counts[0] += self.size[0] * self.size[1] - self.pixels.width * self.pixels.height
        self._counts, self._clean, self._main, self._pieces = counts, None, None, None
        self._loose = None  # ((where each loose piece is, their sizes) or (), {piece: the cut-out without the strays beside that one})

    @property
    def width(self):
        return self.size[0]

    @property
    def height(self):
        return self.size[1]

    def getextrema(self):
        return self._extrema

    def histogram(self):
        return list(self._counts)

    def getpixel(self, xy):
        (x, y), (left, top, right, bottom) = xy, self.box
        return self.pixels.getpixel((x - left, y - top)) if left <= x < right and top <= y < bottom else 0

    def crop(self, box):
        left, top = self.box[:2]
        return self.pixels.crop((box[0] - left, box[1] - top, box[2] - left, box[3] - top))

    def point(self, table):
        return self.image().point(table)

    def image(self) -> Image.Image:
        """The full mask, a fresh one."""
        full = Image.new("L", self.size)
        full.paste(self.pixels, self.box[:2])
        return full

    def main(self) -> tuple[Image.Image, int, int]:
        """(the pieces of a part that are no crumbs, its left, its top), made once (wevisone.main_pieces)."""
        if self._main is None:
            from .wevisone import main_pieces

            pixels, wide = main_pieces(self.pixels)
            self._main = pixels, self.box[0] - wide, self.box[1] - wide
        return self._main

    def pieces(self) -> tuple[Cut, ...]:
        """The pieces of a part that is several at once, made once, so that one that is lit stays the same one; () where it hangs
        together (wevisone.separate)."""
        if self._pieces is None:
            from .wevisone import separate

            made = []
            for pixels in separate(self.pixels):
                full = Image.new("L", self.size)
                full.paste(pixels, self.box[:2])
                made.append(Cut(full))
            self._pieces = tuple(made)
        return self._pieces

    def without_strays(self, point, most) -> Cut:
        """Without the crumbs under ``most`` of what is at ``point`` that lie away from it (wevisone.strays): the same one each time,
        itself where there are none."""
        from .wevisone import loose_pieces, strays

        if self._loose is None:
            self._loose = loose_pieces(self.pixels) or (), {}
        found, made = self._loose
        if not found:
            return self
        x, y = (min(side - 1, int(share * side)) - low for share, side, low in zip(point, self.size, self.box[:2], strict=True))
        slip = 6  # a click just beside a thin one is on it, too
        here = found[0].crop((x - slip, y - slip, x + slip + 1, y + slip + 1)).getextrema()
        number = found[0].getpixel((x, y)) if 0 <= x < self.pixels.width and 0 <= y < self.pixels.height else 0
        number = number or here[1]
        if not number:
            return self
        number = number, most
        if number not in made:
            gone = strays(*found, number[0], max(self.size), most)
            if gone is None:
                made[number] = self
            else:
                full = Image.new("L", self.size)
                full.paste(ImageChops.subtract(self.pixels, gone), self.box[:2])
                made[number] = Cut(full)
        return made[number]

    def clean(self) -> Image.Image:
        """The full mask as a pick loads it (wevisone.clean_matte), made once: the same picture each time, so nobody
        draws on it."""
        if self._clean is None:
            from .wevisone import clean_matte  # it keeps its answers here

            self._clean = clean_matte(self.image())
        return self._clean


def alike(one, other) -> bool:
    """Whether two cut-outs of one picture show the same object: their boxes are nearly the same, and so is how much
    of them is filled."""
    (a, b, c, d), (e, f, g, h) = one.box, other.box
    both = max(0, min(c, g) - max(a, e)) * max(0, min(d, h) - max(b, f))
    areas = sorted(sum(cut.histogram()[128:]) for cut in (one, other))
    return one.size == other.size and both >= 0.8 * ((c - a) * (d - b) + (g - e) * (h - f) - both) and areas[0] >= 0.8 * areas[1]


class Answers:
    """Keep successful answers only. Limits apply to both count and retained payload.

    The mattes are kept as cut-outs (``Cut``), which count with the pixels in their boxes. A caller may edit the mattes
    ``get`` returns: each hit makes fresh ones. ``cuts`` hands out the kept ones themselves, the same each time.
    The cache stores neither source pictures nor filenames on a possibly restarted server.
    """

    def __init__(self, limit, count):
        self.limit, self.count = limit, count
        self._entries = OrderedDict()
        self._size = 0
        self._lock = threading.Lock()

    def _find(self, key):
        with self._lock:
            item = self._entries.get(key)
            if item is not None:
                self._entries.move_to_end(key)
            return item

    def get(self, key):
        item = self._find(key)
        return None if item is None else (item[1], [cut.image() for cut in item[2]])

    def cuts(self, key):
        """The mattes of an answer as cut-outs, or None where it is not kept."""
        item = self._find(key)
        return None if item is None else list(item[2])

    def put(self, key, text, mattes):
        # Each returned matte is L. Do not pin an empty result or let an unusually
        # long response or large list evict earlier, reusable answers.
        if text.strip() or any(m.getextrema()[1] >= 8 for m in mattes):
            self.keep(key, [Cut(m) for m in mattes], text)

    def keep(self, key, cuts, text=""):
        """Keep an answer as it is, cut-outs already, also an empty one: that there is nothing is an answer too."""
        kept = tuple(cuts)
        cost = 4 * len(text) + sum(cut.pixels.width * cut.pixels.height for cut in kept)
        if cost > self.limit:
            return
        with self._lock:
            old = self._entries.pop(key, None)
            if old is not None:
                self._size -= old[0]
            self._entries[key] = cost, text, kept
            self._size += cost
            while self._size > self.limit or len(self._entries) > self.count:
                self._size -= self._entries.popitem(last=False)[1][0]
