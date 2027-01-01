# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""A soft shadow under a thing that was cut out onto a plain color: drawn from its outline, without AI.

Somebody who sells mugs asked Edit for "a soft shadow under the mug" on plain white, and a model painted a beige room with two
shadows in it. Here only the outline is needed: where the thing stands is what its lower edge shows. ``feet`` finds that, and
``draw`` puts a gray, soft patch there, dark where it touches and paler around. What hangs over does not stand: a handle, leaves.

No PhotoCraft and no Tk here. ``cut_out`` puts the picture on a layer of its own between the color and the thing."""

from __future__ import annotations

import re
from itertools import pairwise
from typing import NamedTuple

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .not_wanted import POLITE

LAYER = "Soft shadow"
LINE = "Roodini can put a soft shadow under it. The rest stays as it is."
WORKS_AT = 720  # the longer side of the small outline it is made from, in pixels: all of it is soft
INK = (24, 24, 26)
LIGHT_ENOUGH = 70  # the color it falls on, 0 to 255: on a darker one nobody would see it
# The lower edge goes up no faster than this where the thing stands. Seen from a little above, the back legs of a chair lie higher than
# its front ones; beside a broad foot such as a pot's, what comes down almost as far are leaves.
STEEP, FLAT = 0.7, 0.25
NARROW, LEG, HIGHER = 0.14, 0.06, 0.35  # a leg: how wide at most and how long at least, as shares of the thing; how much higher the back ones may stand
CORD, CORD_LONG, PLUMB = 0.03, 0.1, 0.08  # what it hangs on: thin, long, and right above its middle


# The wish for one, written into Edit: every word of it is about the shadow, where it goes, or says that the rest stays as it is.
_SOFT = (r"(?:soft|softer|light|gentle|natural|subtle|realistic|slight|small|little|tiny|gr[ae]y|drop|contact|ground|faint|simple|nice|diffuse|blurred|blurry|smooth|"
         r"fine|delicate|weak|thin|bit|very|really|some|more|professional|product|photo)")
_WHERE = r"(?:under|underneath|below|beneath|at the (?:bottom|base|foot|feet)(?: of)?|on the (?:ground|floor|white|surface|background)|for|from|of|behind|around|to)"
_THE = r"(?:the|my|this|that|these|those|his|her|its)"
_WISH = re.compile(rf"(?:(?:{POLITE}|i|id|we|want|need|would|like|love|can|could|you|just|only|also|now|and|then|there|should|must|be|is|to|have|has|get|let|"
                   rf"it|them|give|{_THE} [\w-]+|with|add|adds|put|make|draw|paint|create|cast|casts|casting|place|a|an|the|its|one|same) )*"
                   rf"(?:(?:{_SOFT}|a|the|its) )*shadows?(?: (?:{_WHERE}(?: {_THE}(?: [\w-]+){{1,3}}?| it| them)?|there|too|again|please|only|now|so it does not float|as well|"
                   rf"{POLITE}|for me|instead|like in a shop|like in a catalog|on (?:a |the )?(?:(?:pure|plain|clean) )?white(?: background)?))*")
_STAYS = re.compile(r"(?:(?:but|and|please) )*(?:(?:keep|leave) .+|(?:dont|do not|without) (?:change|changing|touch|touching) .+|nothing else\b.*|(?:everything|the rest|all the rest)\b.*|"
                    r"(?:the )?(?:(?:pure|plain|clean) )?(?:white )?background (?:stays|remains|should stay|must stay)\b.*|on (?:the |a )?(?:(?:pure|plain|clean|same) )?white(?: background)?|"
                    rf"(?:very |really )?(?:soft|light|subtle|natural|gray|grey)|no (?:hard|harsh|dark) (?:edges?|lines?)|{POLITE})")
_NOT = re.compile(r"\b(?:no|not|without|remove|delete|erase|less|darker|lighter|stronger|hard|long|colou?red|(?:on|against) the wall|behind) (?:[\w-]+ ){0,3}?shadows?\b|\bshadows? (?:on|against) (?:the|a) wall\b|"
                  r"\bshadows? of (?:a|an|another)\b|\bshadows? (?:[\w-]+ ){1,4}(?:eyes?|face|cheeks?|nose|chin|neck|lips?|letters?|words?|text|title|logo)\b")


def asked(words: str) -> bool:
    """Whether ``words`` ask for a shadow under the thing and for nothing else. Rather one wish too few than one taken away wrongly."""
    text = re.sub("['\u2019]", "", str(words or "").casefold())
    if "shadow" not in text or len(text) > 200 or _NOT.search(" ".join(re.sub(r"[^\w -]+", " ", text).split())):
        return False
    text = re.sub(rf"\b({_SOFT}),\s*(?=(?:{_SOFT},?\s+)*(?:{_SOFT}\s+)?shadow)", r"\1 ", text)  # "a soft, natural shadow"
    parts = [" ".join(re.sub(r"[^\w -]+", " ", part).split()) for part in re.split(r"[,.;:!?\n]+| but | and (?=keep |leave |dont |do not |nothing |the )", text)]
    parts = [part for part in parts if part]
    return any(_WISH.fullmatch(part) for part in parts) and all(_WISH.fullmatch(part) or _STAYS.fullmatch(part) for part in parts)


class Feet(NamedTuple):
    """Where a thing stands, in the pixels of the outline it was found in."""

    line: list[tuple[int, int]]  # along the lowest points, from left to right
    touches: list[list[tuple[int, int]]]  # where the thing itself is on the ground: for each foot its lowest points
    legs: bool = False  # it stands on two or more legs, with air between them


def feet(outline: Image.Image) -> Feet | None:
    """Where the thing with this ``outline`` ("L", 255 = the thing) stands. None where that cannot be told: it hangs, or the
    lower edge of the picture cuts it off."""
    solid = outline.point([0] * 128 + [255] * 128)
    box = solid.getbbox()
    if box is None:
        return None
    left, top, right, bottom = box
    wide, high = right - left, bottom - top
    if min(wide, high) < 8 or _cut_off(solid, box) or _hangs(solid, box):
        return None
    columns = solid.crop(box).transpose(Image.Transpose.TRANSPOSE).tobytes()
    lowest = [columns[x * high:(x + 1) * high].rfind(255) for x in range(wide)]  # of each column; -1: empty
    points = [(x, y) for x, y in enumerate(lowest) if y >= 0]
    low = max(points, key=lambda p: (p[1], -abs(p[0] - wide / 2)))
    near = max(1.5, 0.015 * min(wide, 1.2 * high))

    def standing(steep):
        line = [*reversed(_along([p for p in points if p[0] <= low[0]][::-1], steep)), *_along([p for p in points if p[0] >= low[0]], steep)[1:]]
        runs, ground = [], dict(_between(line))
        for x, y in points:
            if x in ground and ground[x] - y <= near:
                if runs and x - runs[-1][1] <= 2:
                    runs[-1][1:] = [x, max(runs[-1][2], y)]
                else:
                    runs.append([x, x, y])
        return line, runs

    line, runs = standing(STEEP)
    main = next(run for run in runs if run[0] <= low[0] <= run[1])
    legs = len(runs) > 1 and main[1] - main[0] <= NARROW * wide
    if legs:
        runs += _legs_behind(columns, lowest, wide, high, runs)
    elif main[1] - main[0] > NARROW * wide:
        # Its own foot, which may be round, and beside that only what is about as low: the back wheel, and no leaf.
        flat, others = standing(FLAT)
        ends = min(main[0], flat[0][0]), max(main[1], flat[-1][0])
        line = [p for p in line if main[0] <= p[0] <= main[1]]
        line = [*(p for p in flat if p[0] < line[0][0] and ends[0] <= p[0]), *line, *(p for p in flat if p[0] > line[-1][0])]
        runs = [main, *(run for run in others if run[1] < main[0] or run[0] > main[1])]
    return Feet([(x + left, y + top) for x, y in line], [[(x + left, lowest[x] + top) for x in range(a, b + 1) if lowest[x] >= 0] for a, b, _y in sorted(runs)], legs)


def _cut_off(solid, box) -> bool:
    """Whether the picture's lower edge goes through the thing."""
    return box[3] >= solid.height - 1 and solid.crop((0, solid.height - 2, solid.width, solid.height)).histogram()[255] > 0


def _hangs(solid, box) -> bool:
    """Whether a cord, a hook or a thread goes up from it, right above its middle, as it does where something hangs."""
    left, top, right, bottom = box
    wide, high = right - left, bottom - top
    thin, middle = max(3, CORD * max(wide, high)), None
    for y in range(top, top + max(4, round(CORD_LONG * high))):
        row = solid.crop((left, y, right, y + 1)).getbbox()
        if row is None or row[2] - row[0] > thin:
            return False
        middle = left + (row[0] + row[2]) / 2
    weight = [n * x for x, n in enumerate(solid.crop(box).resize((wide, 1), Image.Resampling.BOX).tobytes())]
    whole = sum(solid.crop(box).resize((wide, 1), Image.Resampling.BOX).tobytes())
    return bool(whole) and abs(left + sum(weight) / whole - middle) <= PLUMB * wide


def _along(points, steep) -> list[tuple[int, int]]:
    """From the lowest point (the first) to one side: what the thing would stand on, a line that never rises faster than ``steep``
    and has all of the thing above it."""
    found = [points[0]]
    while True:
        x, y = found[-1]
        ahead = [(abs(p[0] - x), y - p[1], p) for p in points if abs(p[0] - points[0][0]) > abs(x - points[0][0])]
        if not ahead:
            return found
        rise, _far, best = min((up / far, -far, p) for far, up, p in ahead)
        if rise > steep:
            return found
        found.append(best)


def _between(line):
    """(x, y) of every column along ``line``."""
    yield line[0]
    for (a, b), (c, d) in pairwise(line):
        for x in range(a + 1, c + 1):
            yield x, b + (d - b) * (x - a) / (c - a)


def _legs_behind(columns, lowest, wide, high, runs) -> list[list[int]]:
    """The feet of a chair's back legs: they end higher, between or beside the ones in front."""
    found, x, aside, ground = [], 0, max(3, round(0.04 * wide)), max(run[2] for run in runs)
    while x < wide:
        y, start = lowest[x], x
        while x < wide and y >= 0 and abs(lowest[x] - y) <= 0.03 * high:
            y, x = max(y, lowest[x]), x + 1
        if x == start:
            x += 1
            continue
        own = [i for i in range(start, x) if y - lowest[i] <= 0.03 * high]  # without the slope that leads down to it
        a, b = own[0], own[-1]
        if not 2 <= b - a <= NARROW * wide or ground - y > HIGHER * high:
            continue
        sides = [lowest[i] for i in (a - aside, b + aside) if 0 <= i < wide]
        long = max(lowest[i] - columns[i * high:i * high + lowest[i] + 1].rfind(0) for i in own)  # a paw is flat, and the leg stands on its heel
        if all(y - side > LEG * high for side in sides) and long > LEG * high and all(b < left or a > right for left, right, _y in runs):
            found.append([a, b, y])
    return found

def _around(points) -> list[tuple[float, float]]:
    """The smallest shape without dents around ``points``."""
    def half(row):
        made = []
        for p in row:
            while len(made) > 1 and (made[-1][0] - made[-2][0]) * (p[1] - made[-2][1]) <= (made[-1][1] - made[-2][1]) * (p[0] - made[-2][0]):
                made.pop()
            made.append(p)
        return made[:-1]

    row = sorted(set(points))
    return row if len(row) < 3 else half(row) + half(row[::-1])


def draw(outline: Image.Image) -> tuple[Image.Image, tuple[int, int]] | None:
    """(the shadow as an RGBA picture, where it lies) for the thing with this ``outline``, in the size of the outline; None where the
    thing does not stand on anything that can be seen."""
    share = min(1.0, WORKS_AT / max(outline.size))
    size = tuple(max(1, round(n * share)) for n in outline.size)
    stands = feet(outline if share == 1.0 else outline.resize(size, Image.Resampling.BOX))
    if stands is None:
        return None
    box = outline.resize(size, Image.Resampling.BOX).getbbox() or (0, 0, *size)
    line, touches = stands.line, stands.touches
    ground = [*line, *(p for foot in touches for p in foot)]
    unit = max(10.0, min(max(ground)[0] - min(ground)[0], 1.2 * (box[3] - box[1])))
    if stands.legs:
        under = ground
    else:  # the far side of its foot, which it hides itself
        under = [*line, *((x, y - 0.07 * unit) for x, y in (line[0], line[-1]))]
    shape = _around(under)
    middle = (min(x for x, _y in shape) + max(x for x, _y in shape)) / 2

    def patch(shift, wider, blur):
        """What lies under it, as far as its feet reach: ``shift`` lower, ``wider`` at both ends, with a soft rim."""
        made = Image.new("L", size, 0)
        if len(shape) > 2:
            ImageDraw.Draw(made).polygon([(middle + (x - middle) * (1 + wider), y + shift) for x, y in shape], fill=255)
        return made.filter(ImageFilter.GaussianBlur(blur))

    touch = Image.new("L", size, 0)
    pen = ImageDraw.Draw(touch)
    for x, y in (p for foot in touches for p in foot):
        pen.line((x, y - 0.018 * unit, x, y + 0.009 * unit), fill=255)
    weight = 0.65 if stands.legs else 1.0  # of a chair less light is lost than of a mug
    parts = [(touch.filter(ImageFilter.GaussianBlur(max(0.8, 0.012 * unit))), 0.5), (patch(0.016 * unit, 0.02, 0.032 * unit), 0.4 * weight),
             (patch(0.04 * unit, 0.1, 0.09 * unit), 0.34 * weight)]
    left = Image.new("L", size, 255)  # what is left of the light
    for part, strong in parts:
        left = ImageChops.multiply(left, part.point([round(255 - n * strong) for n in range(256)]))
    shade = ImageChops.invert(left)
    if share != 1.0:
        shade = shade.resize(outline.size, Image.Resampling.BICUBIC)
    where = shade.getbbox()
    if where is None:
        return None
    made = Image.new("RGBA", (where[2] - where[0], where[3] - where[1]), (*INK, 0))
    made.putalpha(shade.crop(where))
    return made, where[:2]


def shows_on(colour: str) -> bool:
    """Whether a shadow would be seen on the color ``colour`` ("#ffffff")."""
    red, green, blue = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    return 0.299 * red + 0.587 * green + 0.114 * blue >= LIGHT_ENOUGH
