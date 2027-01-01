# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Whether an edit of the whole photo is still that photo, or another picture of the same words.

An edit of a selection has the photo around it. One of the whole photo has nothing that holds it, and once in a while a
model draws a new picture from the words alone: H3 did in 3 of 205 edits, each time where something was to be added (55 of
them), and with other noise the same wish gave the photo again. Qwen did in none of 173 (2026-12-31, 56 wishes that nearly
all leave the scene as it is; in 17 more edits of that kind H3 did twice).

``likeness`` compares where the edges lie and which way they run, on a copy 64 pixels long: a new light, a season, a
painting of the photo or a blurred background keep enough of them, whatever becomes of the colours, and one thing added
or taken away changes them in its own place only. The frame may have moved or grown by a few hundredths. The least like
the photo among those edits of it was a pencil drawing (0.40). The new pictures had 0.17 to 0.29, two photos of different
things 0.29 at most, and the artist's eighteen "changed too much" with one star 0.36 at most (a beach, whose horizon stays).

It cannot tell a good result from a bad one where the wish itself moves somebody elsewhere or asks for another view: a
couple rightly put on a beach had 0.18 to 0.40, a castle rightly seen from above 0.26 to 0.42. No limit parts these from new
pictures, so nobody may ask for such a wish (``added.keeps_the_photo``).
"""

from __future__ import annotations

from math import sqrt

from PIL import Image

SIDE = 64       # the longer side of the copies that are compared
PATCH = 8       # they are compared patch by patch, each this many pixels wide and high
REACH = 3       # the whole result may have moved by so many of these pixels, and each patch by one more
ZOOMS = (0.95, 1.05)   # and it may be drawn a little larger or smaller; tried where it does not fit as it is
FITS = 0.7      # so well that no other size is tried
ANOTHER = 0.36  # a result less like the photo than this is another picture, where the wish leaves the scene as it is
PLAIN = 10.0    # edges of fewer levels than this on average say nothing (a sky, a wall): a photo of only these cannot be compared


def _edges(picture: Image.Image, size: tuple[int, int], zoom: float = 1.0) -> list[complex]:
    """Each pixel's edge: its strength, and its direction as an angle taken twice, so that light on dark and dark on light
    are the same edge (a street by day and by night)."""
    width, height = size
    across, down = picture.width / zoom, picture.height / zoom
    left, top = (picture.width - across) / 2, (picture.height - down) / 2
    if zoom < 1:   # what lies beyond the picture is a plain grey
        larger = Image.new("L", (round(across), round(down)), 128)
        larger.paste(picture, (round(-left), round(-top)))
        picture, box = larger, None
    else:
        box = (left, top, left + across, top + down)
    grey = picture.resize((width + 2, height + 2), Image.Resampling.BOX, box=box).tobytes()
    row, found = width + 2, []
    for y in range(1, height + 1):
        for at in range(y * row + 1, y * row + 1 + width):
            x_way, y_way = grey[at + 1] - grey[at - 1], grey[at + row] - grey[at - row]
            strength = sqrt(x_way * x_way + y_way * y_way)
            found.append(complex(x_way, y_way) ** 2 / strength if strength else 0j)
    return found


def _agree(one: list[complex], two: list[complex]) -> float:
    return sum(a.real * b.real + a.imag * b.imag for a, b in zip(one, two, strict=True))


def _moved(photo: list[complex], result: list[complex], size: tuple[int, int]) -> tuple[int, int]:
    """How far ``result`` lies beside the photo as a whole. Strong and weak edges count nearly alike here."""
    width, height = size
    one, two = ([edge / (abs(edge) + 6) for edge in edges] for edges in (photo, result))
    best, place = 0.0, (0, 0)
    for down in range(-REACH, REACH + 1):
        for across in range(-REACH, REACH + 1):
            first, length = max(0, -across), width - abs(across)
            fit = sum(_agree(one[y * width + first:y * width + first + length],
                             two[(y + down) * width + first + across:(y + down) * width + first + across + length])
                      for y in range(max(0, -down), min(height, height - down)))
            if fit > best:
                best, place = fit, (across, down)
    return place


def _alike(photo: list[complex], result: list[complex], size: tuple[int, int]) -> float | None:
    """How well the patches of the photo are found in ``result``, 0 to 1, each counted by the strength of its edges.
    None for a photo without any."""
    width, height = size
    moved = _moved(photo, result, size)
    strong, other = ([abs(edge) ** 2 for edge in edges] for edges in (photo, result))

    def patch(values: list, x: int, y: int) -> list:
        return [value for row in range(y, y + PATCH) for value in values[row * width + x:row * width + x + PATCH]]

    found = []
    for y in range(0, height - PATCH + 1, PATCH // 2):
        for x in range(0, width - PATCH + 1, PATCH // 2):
            here, strength, best = patch(photo, x, y), sum(patch(strong, x, y)), 0.0
            for down in range(y + moved[1] - 1, y + moved[1] + 2):
                for across in range(x + moved[0] - 1, x + moved[0] + 2):
                    if 0 <= across <= width - PATCH and 0 <= down <= height - PATCH and strength:
                        there = sum(patch(other, across, down))
                        if there:
                            best = max(best, _agree(here, patch(result, across, down)) / sqrt(strength * there))
            found.append((sqrt(strength), best))
    found.sort(reverse=True)
    least = max(PLAIN * PATCH, found[len(found) // 4][0] / sqrt(8))
    found = [(strength, fit) for strength, fit in found if strength >= least]
    total = sum(strength for strength, _fit in found)
    return sum(strength * fit for strength, fit in found) / total if total else None


def likeness(photo: Image.Image, result: Image.Image) -> float:
    """How much of ``photo`` is left in ``result``, an edit of all of it (both without see-through parts): 1 for the very
    photo, about 0.2 for a picture of something else. 1 for a photo too plain to tell, or too narrow."""
    scale = SIDE / max(photo.size)
    size = round(photo.width * scale), round(photo.height * scale)
    if min(size) < 2 * PATCH:
        return 1.0
    photo, result = (picture.convert("L").resize((size[0] * 4, size[1] * 4), Image.Resampling.BOX) for picture in (photo, result))
    edges = _edges(photo, size)
    best = 0.0
    for zoom in (1.0, *ZOOMS):
        alike = _alike(edges, _edges(result, size, zoom), size)
        if alike is None:
            return 1.0
        best = max(best, alike)
        if best >= FITS:
            break
    return best
