# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Roodini's look in Tk: the design's colours, type and sizes, its icons, and the controls
the bar is made of (segmented controls, buttons, inputs, the prompt box, selects, cards,
progress bars and message boxes).

Sizes are pixels (fonts too: a negative Tk font size is pixels, so text is the same size
whatever DPI Tk assumes). The Canvas toolbars and cards write them as on a 100% screen and
turn them into screen pixels with ``scale.px``; the fonts here follow it. Rounded shapes
and icons are drawn with Pillow at four times the size and scaled down, so their edges are
smooth; Tk only places them.
"""

from __future__ import annotations

import contextlib
import gc
import io
import itertools
import math
import re
import sys
import time
import tkinter as tk
from collections.abc import Callable, Sequence
from pathlib import Path
from tkinter import font as tkfont
from typing import Any

from PIL import Image, ImageDraw

from . import howto, scale

BG, PANEL, LINE, TEXT, DIM, ACCENT, BAD, OK, WARN = (
    "#1e1f22",
    "#2b2d31",
    "#3a3c42",
    "#e8e8ea",
    "#9a9ba2",
    "#4a8ef0",
    "#e5534b",
    "#3fb950",
    "#e8a33d",
)
SEG_ON = "#45474e"  # the selected segment
WELL = "#191a1d"  # the Expand editor's background
PLACEHOLDER_FG = "#757575"  # a text box placeholder, as the browser draws one
ACCENT_HOVER = "#5d9cf5"
WHITE = "#ffffff"

W = 400  # window width
PAD = 16  # side padding
CW = W - 2 * PAD  # content width
LABEL_W = 84  # label column of a form row
FIELD_W = CW - LABEL_W - 12  # the control in a form row
SS = 4  # supersampling for drawn shapes


# ---- type ----------------------------------------------------------------------------------

# The letters, the first that is there. On Linux those about as wide as Windows' come first: DejaVu Sans is a tenth wider,
# and with it "This computer" was cut on the toolbar.
LETTERS = {"win32": ("Segoe UI",), "darwin": ("Noto Sans", "DejaVu Sans"),
           "linux": ("Noto Sans", "Ubuntu", "Cantarell", "Liberation Sans", "DejaVu Sans")}


class Fonts:
    """The design's type: 11 px labels, 12 px hints, 13 px body; 600 weight for titles. The sizes are design pixels:
    each font is ``scale.px`` of its size, so it grows with the interface's size, and follows when that changes."""

    def __init__(self, root: tk.Misc) -> None:
        families = set(tkfont.families(root))
        wanted = LETTERS.get(sys.platform, LETTERS["linux"])
        family = next((f for f in wanted if f in families), tkfont.nametofont("TkDefaultFont").actual("family"))
        semibold = "Segoe UI Semibold" if sys.platform == "win32" and "Segoe UI Semibold" in families else ""
        self.family = family
        self._sized: list[tuple[tkfont.Font, int]] = []

        def make(size: int, strong: bool = False) -> tkfont.Font:
            if strong and semibold:
                return self.sized(tkfont.Font(root, family=semibold, size=-scale.px(size)), size)
            weight = "bold" if strong else "normal"
            return self.sized(tkfont.Font(root, family=family, size=-scale.px(size), weight=weight), size)

        self.body = make(13)
        self.bold = make(13, True)
        self.small = make(12)
        self.small_bold = make(12, True)
        self.label = make(11, True)
        self.tiny = make(11)
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont"):
            try:
                self.sized(tkfont.nametofont(name), 13).configure(family=family)
            except tk.TclError:
                pass
        scale.on_change(self.rescale)

    def sized(self, font: tkfont.Font, size: int) -> tkfont.Font:
        """``font`` at ``size`` design pixels, kept at that size when the interface's size changes."""
        font.configure(size=-scale.px(size))
        self._sized.append((font, size))
        return font

    def rescale(self) -> None:
        for font, size in self._sized:
            try:
                font.configure(size=-scale.px(size))
            except tk.TclError:
                pass


FONTS: Fonts | None = None


def fonts(root: tk.Misc) -> Fonts:
    global FONTS
    if FONTS is None or str(FONTS.body.cget("family")) == "":
        FONTS = Fonts(root)
    return FONTS


def forget() -> None:
    """The Tk of a question has gone (__main__.tell). Its letters and pictures serve no other one: the toolbars asked for them, and
    did not come. What is left of it is collected here, on its own thread."""
    global FONTS
    FONTS = None
    _cache.clear()
    gc.collect()


def ellipsize(text: str, font: tkfont.Font, width: int) -> str:
    """``text`` cut to ``width`` pixels with "..." (as CSS text-overflow: ellipsis)."""
    if font.measure(text) <= width:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if font.measure(text[:mid].rstrip() + "...") <= width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + "..."


# ---- images ----------------------------------------------------------------------------------

_cache: dict[tuple, tk.PhotoImage] = {}


def photo(image: Image.Image) -> tk.PhotoImage:
    """A Tk image from a Pillow one, through PNG (Tk reads PNG itself; no ImageTk needed)."""
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return tk.PhotoImage(data=buf.getvalue())


def _rgb(color: str) -> tuple[int, int, int]:
    color = color.lstrip("#")
    return int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)


def rrect_image(w: int, h: int, r: float, fill: str, bg: str, border: str | None = None, bw: int = 1) -> Image.Image:
    """A rounded rectangle on ``bg`` (antialiased), optionally with a ``bw`` px border."""
    big = Image.new("RGB", (max(1, w) * SS, max(1, h) * SS), _rgb(bg))
    d = ImageDraw.Draw(big)
    box = (0, 0, w * SS - 1, h * SS - 1)
    if border:
        d.rounded_rectangle(box, radius=r * SS, fill=_rgb(border))
        inset = bw * SS
        d.rounded_rectangle(
            (inset, inset, w * SS - 1 - inset, h * SS - 1 - inset), radius=max(0, (r - bw) * SS), fill=_rgb(fill)
        )
    else:
        d.rounded_rectangle(box, radius=r * SS, fill=_rgb(fill))
    return big.resize((max(1, w), max(1, h)), Image.BOX)


def rrect(w: int, h: int, r: float, fill: str, bg: str, border: str | None = None, bw: int = 1) -> tk.PhotoImage:
    key = ("rrect", w, h, r, fill, bg, border, bw)
    if key not in _cache:
        if len(_cache) > 600:
            _cache.clear()
        _cache[key] = photo(rrect_image(w, h, r, fill, bg, border, bw))
    return _cache[key]


def ring(w: int, h: int, r: float, color: str, bw: int) -> tk.PhotoImage:
    """The outline of a rounded rectangle, ``bw`` pixels thick, with nothing in it: what lies under it shows."""
    key = ("ring", w, h, r, color, bw)
    if key not in _cache:
        big = Image.new("L", (max(1, w) * SS, max(1, h) * SS), 0)
        d = ImageDraw.Draw(big)
        d.rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), radius=r * SS, fill=255)
        inset = bw * SS
        d.rounded_rectangle((inset, inset, w * SS - 1 - inset, h * SS - 1 - inset), radius=max(0, (r - bw) * SS), fill=0)
        image = Image.new("RGBA", (max(1, w), max(1, h)), (*_rgb(color), 0))
        image.putalpha(big.resize(image.size, Image.BOX))
        _cache[key] = photo(image)
    return _cache[key]


def tick(on: bool | None, size: int, bg: str, fill: str, line: str) -> tk.PhotoImage:
    """The box of a switch, ``size`` pixels a side, with its mark when it is on, and a bar when it is so for some (None). The room beside
    it belongs to the words."""
    key = ("tick", on, size, bg, fill, line)
    if key not in _cache:
        wide = size * SS
        big = Image.new("RGB", (wide, wide), _rgb(bg))
        d = ImageDraw.Draw(big)
        d.rounded_rectangle((0, 0, wide - 1, wide - 1), radius=wide * 0.2, fill=_rgb(fill), outline=_rgb(line), width=max(SS, wide // 14))
        if on:
            d.line([(wide * 0.24, wide * 0.52), (wide * 0.43, wide * 0.71), (wide * 0.77, wide * 0.3)], fill=_rgb("#102b2b"),
                   width=max(SS, wide // 8), joint="curve")
        elif on is None:
            d.rounded_rectangle((wide * 0.24, wide * 0.42, wide * 0.76, wide * 0.58), radius=wide * 0.05, fill=_rgb(line))
        _cache[key] = photo(big.resize((size, size), Image.BOX))
    return _cache[key]


def dot(color: str, bg: str, size: int = 6) -> tk.PhotoImage:
    return rrect(size, size, size / 2, color, bg)


# ---- icons (24 px grid, 1.5 px stroke at any size, as in the design) ---------------------------

ICONS: dict[str, list[tuple]] = {
    "gear": [
        ("circle", 12, 12, 3),
        (
            "path",
            "M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 "
            "1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 "
            "0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 "
            "1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 "
            "1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z",
        ),
    ],
    "collapse": [("path", "M6 9l6 6 6-6")],
    "chevron": [("path", "M6 9l6 6 6-6")],
    "back": [("path", "M19 12H5"), ("path", "M12 19l-7-7 7-7")],
    "check": [("path", "M20 6L9 17l-5-5")],
    "warn": [
        ("path", "M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"),
        ("path", "M12 9v4"),
        ("path", "M12 17h.01"),
    ],
    "error": [("circle", 12, 12, 10), ("path", "M12 8v4"), ("path", "M12 16h.01")],
    "info": [("circle", 12, 12, 10), ("path", "M12 16v-4"), ("path", "M12 8h.01")],
    "close": [("path", "M18 6L6 18"), ("path", "M6 6l12 12")],
    "folder": [("path", "M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z")],
    "selection": [("rect", 3, 3, 18, 18, 2, (4, 3))],
    "image": [("rect", 3, 3, 18, 18, 2, None), ("circle", 8.5, 8.5, 1.5), ("path", "M21 15l-5-5L5 21")],
    "trash": [("path", "M3 6h18"), ("path", "M8 6V4h8v2"), ("path", "M19 6l-1 14H6L5 6")],
    "download": [("path", "M12 3v12"), ("path", "M7 10l5 5 5-5"), ("path", "M5 21h14")],
    "arrow": [("path", "M5 12h14"), ("path", "M12 5l7 7-7 7")],
}

_TOKEN = re.compile(r"[MmLlHhVvAaZzCc]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")
_ARGS = {"M": 2, "L": 2, "H": 1, "V": 1, "A": 7, "C": 6, "Z": 0}


def _arc(x1, y1, rx, ry, phi, large, sweep, x2, y2) -> list[tuple[float, float]]:
    """Points along an SVG elliptical arc (endpoint form, SVG 1.1 appendix F.6.5)."""
    if not rx or not ry:
        return [(x2, y2)]
    cp, sp = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p, y1p = cp * dx + sp * dy, -sp * dx + cp * dy
    rx, ry = abs(rx), abs(ry)
    lam = x1p**2 / rx**2 + y1p**2 / ry**2
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    coef = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large == sweep:
        coef = -coef
    cxp, cyp = coef * rx * y1p / ry, -coef * ry * x1p / rx
    cx, cy = cp * cxp - sp * cyp + (x1 + x2) / 2, sp * cxp + cp * cyp + (y1 + y2) / 2

    def angle(ux, uy, vx, vy):
        return math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)

    t1 = angle(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = angle((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    steps = max(4, int(abs(dt) / (math.pi / 24)))
    out = []
    for i in range(1, steps + 1):
        t = t1 + dt * i / steps
        out.append(
            (cp * rx * math.cos(t) - sp * ry * math.sin(t) + cx, sp * rx * math.cos(t) + cp * ry * math.sin(t) + cy)
        )
    return out


def path_polylines(d: str) -> list[tuple[list[tuple[float, float]], bool]]:
    """An SVG path (M L H V A C Z, absolute and relative) as polylines: [(points, closed)]."""
    tokens = _TOKEN.findall(d)
    out: list[tuple[list[tuple[float, float]], bool]] = []
    pts: list[tuple[float, float]] = []
    x = y = sx = sy = 0.0
    cmd = ""
    i = 0
    while i < len(tokens):
        if tokens[i].isalpha():
            cmd = tokens[i]
            i += 1
        up, rel = cmd.upper(), cmd.islower()
        n = _ARGS[up]
        if up == "Z":
            if pts:
                out.append((pts, True))
            pts, x, y = [], sx, sy
            continue
        args = [float(t) for t in tokens[i : i + n]]
        i += n
        if up == "M":
            if pts:
                out.append((pts, False))
            x, y = (x + args[0], y + args[1]) if rel else (args[0], args[1])
            sx, sy = x, y
            pts = [(x, y)]
            cmd = "l" if rel else "L"
        elif up == "L":
            x, y = (x + args[0], y + args[1]) if rel else (args[0], args[1])
            pts.append((x, y))
        elif up == "H":
            x = x + args[0] if rel else args[0]
            pts.append((x, y))
        elif up == "V":
            y = y + args[0] if rel else args[0]
            pts.append((x, y))
        elif up == "A":
            ex, ey = (x + args[5], y + args[6]) if rel else (args[5], args[6])
            pts += _arc(x, y, args[0], args[1], args[2], int(args[3]), int(args[4]), ex, ey)
            x, y = ex, ey
        elif up == "C":
            c = [(x + args[k], y + args[k + 1]) if rel else (args[k], args[k + 1]) for k in (0, 2, 4)]
            for s in range(1, 13):
                t = s / 12
                a, b = (1 - t), t
                px = a**3 * x + 3 * a * a * b * c[0][0] + 3 * a * b * b * c[1][0] + b**3 * c[2][0]
                py = a**3 * y + 3 * a * a * b * c[0][1] + 3 * a * b * b * c[1][1] + b**3 * c[2][1]
                pts.append((px, py))
            x, y = c[2]
    if pts:
        out.append((pts, False))
    return out


def _round_rect_points(x, y, w, h, r) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for cx, cy, start in (
        (x + w - r, y + r, -90),
        (x + w - r, y + h - r, 0),
        (x + r, y + h - r, 90),
        (x + r, y + r, 180),
    ):
        for k in range(7):
            a = math.radians(start + k * 15)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return [*pts, pts[0]]


def _dashes(points, on: float, off: float) -> list[list[tuple[float, float]]]:
    out, cur, pos, drawing = [], [points[0]], 0.0, True
    left = on
    for (ax, ay), (bx, by) in itertools.pairwise(points):
        seg = math.hypot(bx - ax, by - ay)
        t = 0.0
        while seg - t > 1e-9:
            step = min(left, seg - t)
            t += step
            left -= step
            p = (ax + (bx - ax) * t / seg, ay + (by - ay) * t / seg)
            if drawing:
                cur.append(p)
            if left <= 1e-9:
                if drawing:
                    out.append(cur)
                drawing = not drawing
                left = on if drawing else off
                cur = [p]
        pos += seg
    if drawing and len(cur) > 1:
        out.append(cur)
    return out


def icon_image(name: str, color: str, size: int = 16, bg: str | None = None) -> Image.Image:
    """Icon ``name`` at ``size`` px in ``color`` (1.5 px round strokes), on ``bg`` or transparent."""
    k = size * SS / 24
    width = 1.5 * SS
    mask = Image.new("L", (size * SS, size * SS), 0)
    d = ImageDraw.Draw(mask)

    def stroke(points: list[tuple[float, float]]) -> None:
        pts = [(px * k, py * k) for px, py in points]
        if len(pts) > 1:
            d.line(pts, fill=255, width=round(width), joint="curve")
        rad = width / 2
        for px, py in pts:
            d.ellipse((px - rad, py - rad, px + rad, py + rad), fill=255)

    for item in ICONS[name]:
        if item[0] == "path":
            for points, closed in path_polylines(item[1]):
                stroke([*points, points[0]] if closed else points)
        elif item[0] == "circle":
            _, cx, cy, r = item
            stroke(
                [(cx + r * math.cos(a / 48 * 2 * math.pi), cy + r * math.sin(a / 48 * 2 * math.pi)) for a in range(49)]
            )
        elif item[0] == "rect":
            _, x, y, w, h, r, dash = item
            points = _round_rect_points(x, y, w, h, r)
            for part in _dashes(points, *dash) if dash else [points]:
                stroke(part)
    mask = mask.resize((size, size), Image.BOX)
    out = Image.new("RGBA", (size, size), (*_rgb(color), 0))
    out.putalpha(mask)
    if bg:
        base = Image.new("RGBA", (size, size), (*_rgb(bg), 255))
        base.alpha_composite(out)
        return base.convert("RGB")
    return out


def icon(name: str, color: str, size: int = 16, bg: str = BG) -> tk.PhotoImage:
    key = ("icon", name, color, size, bg)
    if key not in _cache:
        _cache[key] = photo(icon_image(name, color, size, bg))
    return _cache[key]


def app_icon_image(size: int = 64) -> Image.Image:
    """Joey on transparency, shared by the window, panel and dialogs."""
    with Image.open(Path(__file__).with_name("static") / "joey.png") as icon:
        return icon.resize((size, size), Image.LANCZOS)


def app_icon(size: int, bg: str) -> tk.PhotoImage:
    key = ("app", size, bg)
    if key not in _cache:
        base = Image.new("RGBA", (size, size), (*_rgb(bg), 255))
        base.alpha_composite(app_icon_image(size))
        _cache[key] = photo(base.convert("RGB"))
    return _cache[key]


# ---- simple parts ------------------------------------------------------------------------------


def frame(parent: tk.Misc, bg: str = BG, **kw) -> tk.Frame:
    return tk.Frame(parent, bg=bg, bd=0, highlightthickness=0, **kw)


LINE_HEIGHT = {11: 14, 12: 16, 13: 18}  # px line height for each font size, as in the design


class Para(tk.Canvas):
    """Text with the design's line height (Tk's labels use the font's, a pixel or two more):
    wrapped at ``wrap`` px (0: one line, as wide as the text). ``configure(text=, fg=, font=)``
    and ``cget("text")`` work as on a label."""

    def __init__(
        self,
        parent: tk.Misc,
        value: str = "",
        font: tkfont.Font | None = None,
        fg: str = TEXT,
        bg: str = BG,
        wrap: int = 0,
        anchor: str = "w",
        justify: str = "left",
        **kw: Any,
    ) -> None:
        super().__init__(parent, width=1, height=1, bg=bg, bd=0, highlightthickness=0, **kw)
        self._text, self._fg, self._font = value, fg, font or fonts(parent).body
        self._wrap, self._center = wrap, anchor == "center" or justify == "center"
        self._render()

    def _lines(self) -> list[str]:
        f, out = self._font, []
        for para in self._text.split("\n"):
            if not self._wrap:
                out.append(para)
                continue
            line = ""
            for word in para.split(" "):
                trial = f"{line} {word}" if line else word
                if f.measure(trial) <= self._wrap or not line:
                    line = trial
                else:
                    out.append(line)
                    line = word
                while f.measure(line) > self._wrap and len(line) > 1:  # a word longer than the line
                    cut = len(line)
                    while cut > 1 and f.measure(line[:cut]) > self._wrap:
                        cut -= 1
                    out.append(line[:cut])
                    line = line[cut:]
            out.append(line)
        return out

    def _render(self) -> None:
        self.delete("all")
        size = abs(int(self._font.cget("size")))
        lh = LINE_HEIGHT.get(size, self._font.metrics("linespace"))
        lines = self._lines() if self._text else []
        width = self._wrap or max([self._font.measure(t) for t in lines] or [0])
        super().configure(width=max(1, width), height=max(1, lh * len(lines)) if lines else 1)
        for i, line in enumerate(lines):
            x, anchor = (width / 2, "center") if self._center else (0, "w")
            self.create_text(x, i * lh + lh / 2, text=line, font=self._font, fill=self._fg, anchor=anchor)

    def configure(self, cnf=None, **kw):  # type: ignore[override]
        changed = False
        for key, attr in (("text", "_text"), ("fg", "_fg"), ("foreground", "_fg"), ("font", "_font")):
            if key in kw:
                value = kw.pop(key)
                if getattr(self, attr) != value:
                    setattr(self, attr, value)
                    changed = True
        if "wraplength" in kw:
            self._wrap, changed = int(kw.pop("wraplength")), True
        if cnf or kw:
            super().configure(cnf, **kw)
        if changed:
            self._render()

    config = configure

    def cget(self, key: str) -> Any:
        if key == "text":
            return self._text
        if key in ("fg", "foreground"):
            return self._fg
        return super().cget(key)


def text(parent: tk.Misc, value: str = "", font=None, fg: str = TEXT, bg: str = BG, wrap: int = 0, **kw) -> Para:
    """Text, left aligned, wrapping at ``wrap`` px when given."""
    return Para(parent, value, font or fonts(parent).body, fg, bg, wrap, **kw)


def small(parent: tk.Misc, value: str = "", fg: str = DIM, bg: str = BG, wrap: int = CW, **kw) -> Para:
    """12 px text (hints and status lines), grey by default."""
    return Para(parent, value, fonts(parent).small, fg, bg, wrap, **kw)


def caption(parent: tk.Misc, value: str, bg: str = BG) -> Para:
    """An 11 px uppercase section label."""
    return Para(parent, value.upper(), fonts(parent).label, DIM, bg)


def divider(parent: tk.Misc, color: str = LINE) -> tk.Frame:
    return tk.Frame(parent, bg=color, height=1, bd=0, highlightthickness=0)


def gap(parent: tk.Misc, px: int, bg: str = BG) -> tk.Frame:
    return tk.Frame(parent, bg=bg, height=px, width=1, bd=0, highlightthickness=0)


def round_corners(widget: tk.Misc, r: int, inside: str, outside: str, border: str | None = None) -> list[tk.Label]:
    """Round a rectangular frame's corners: four small images placed over them."""
    size = 2 * r + 2
    whole = rrect_image(size, size, r, inside, outside, border)
    labels = []
    for ix, iy in ((0, 0), (1, 0), (0, 1), (1, 1)):
        part = whole.crop((ix * (size - r), iy * (size - r), ix * (size - r) + r, iy * (size - r) + r))
        key = ("corner", r, inside, outside, border, ix, iy)
        if key not in _cache:
            _cache[key] = photo(part)
        lab = tk.Label(widget, image=_cache[key], bd=0, highlightthickness=0, padx=0, pady=0, bg=outside)
        lab.place(relx=ix, rely=iy, x=-r * ix, y=-r * iy, width=r, height=r)
        labels.append(lab)
    return labels


class Card(tk.Frame):
    """The job and setup card: PANEL, 12 px padding, rounded corners."""

    def __init__(self, parent: tk.Misc, width: int = CW, bg: str = BG) -> None:
        super().__init__(parent, bg=PANEL, bd=0, highlightthickness=0, width=width)
        self.inner = frame(self, PANEL)
        self.inner.pack(fill="x", padx=12, pady=12)
        self._corners = round_corners(self, 4, PANEL, bg)

    def lift_corners(self) -> None:
        for c in self._corners:
            c.lift()


class Box(tk.Frame):
    """A list box: 1 px LINE border with rounded corners; rows go in ``inner``."""

    def __init__(self, parent: tk.Misc, bg: str = BG) -> None:
        super().__init__(parent, bg=LINE, bd=0, highlightthickness=0)
        self.inner = frame(self, bg)
        self.inner.pack(fill="x", padx=1, pady=1)
        self._corners = round_corners(self, 4, bg, BG, LINE)

    def lift_corners(self) -> None:
        for c in self._corners:
            c.lift()


# ---- controls -------------------------------------------------------------------------------------


class Seg(tk.Canvas):
    """A segmented control: one of ``items`` (key, label) is selected. 32 px tall."""

    def __init__(
        self,
        parent: tk.Misc,
        items: Sequence[tuple[Any, str]],
        command: Callable[[Any], None] | None = None,
        width: int = CW,
        size: int = 13,
        fit: bool = False,
        bg: str = BG,
    ) -> None:
        super().__init__(parent, width=width, height=32, bg=bg, bd=0, highlightthickness=0)
        self.items, self.command, self.w, self.size, self.fit, self.bgc = list(items), command, width, size, fit, bg
        self.value: Any = self.items[0][0] if self.items else None
        f = fonts(self)
        self.f_on, self.f_off = (f.bold, f.body) if size == 13 else (f.small_bold, f.small)
        self.bind("<Button-1>", self._click)
        self._cells: list[tuple[int, int]] = []
        self._draw()

    def _layout(self) -> list[tuple[int, int]]:
        n = len(self.items)
        inner = self.w - 4 - 2 * (n - 1)
        if not self.fit:
            edges = [round(inner * i / n) for i in range(n + 1)]
            return [(2 + edges[i] + 2 * i, edges[i + 1] - edges[i]) for i in range(n)]
        pad = 8 if self.size == 13 else 4
        base = [self.f_on.measure(label) + 2 * pad for _k, label in self.items]
        extra = (inner - sum(base)) / n
        widths, x, out = [b + extra for b in base], 2.0, []
        for w in widths:
            out.append((round(x), round(x + w) - round(x)))
            x += w + 2
        return out

    def _draw(self) -> None:
        self.delete("all")
        self.create_image(0, 0, image=rrect(self.w, 32, 4, PANEL, self.bgc), anchor="nw")
        self._cells = self._layout()
        for (key, label), (x, w) in zip(self.items, self._cells, strict=False):
            on = key == self.value
            if on:
                self.create_image(x, 2, image=rrect(w, 28, 3, SEG_ON, PANEL), anchor="nw")
            font = self.f_on if on else self.f_off
            self.create_text(
                x + w / 2, 16, text=ellipsize(label, font, w - 4), font=font, fill=TEXT if on else DIM, anchor="center"
            )

    def set(self, key: Any) -> None:
        if key != self.value:
            self.value = key
            self._draw()

    def get(self) -> Any:
        return self.value

    def invoke(self, key: Any) -> None:
        self.set(key)
        if self.command:
            self.command(key)

    def key_at(self, x: int) -> Any:
        """The key of the segment at ``x``, or None between and outside them."""
        for (key, _label), (left, w) in zip(self.items, self._cells, strict=False):
            if left - 1 <= x < left + w + 1:
                return key
        return None

    def set_tips(self, tips: Callable[[Any], str]) -> None:
        """Show ``tips(key)`` over each segment."""
        self.tips = tips
        tip(self, lambda event: tips(self.key_at(event.x)) if event is not None else "")

    def _click(self, event) -> None:
        key = self.key_at(event.x)
        if key is not None:
            self.invoke(key)


class Button(tk.Canvas):
    """A button. kind: primary (36 px, the bottom actions), secondary, accent (a small primary)."""

    def __init__(
        self,
        parent: tk.Misc,
        label: str,
        command: Callable[[], Any] | None = None,
        kind: str = "secondary",
        width: int | None = None,
        height: int | None = None,
        bg: str = BG,
    ) -> None:
        self.kind, self.label, self.command, self.bgc = kind, label, command, bg
        self.h = height or (36 if kind == "primary" else 32)
        f = fonts(parent)
        self.font = f.bold if kind in ("primary", "accent") else f.body
        self.w = width or (self.font.measure(label) + 24)
        super().__init__(parent, width=self.w, height=self.h, bg=bg, bd=0, highlightthickness=0, cursor="hand2")
        self.disabled = False
        self.hover = False
        self.bind("<Enter>", lambda _e: self._hover(True))
        self.bind("<Leave>", lambda _e: self._hover(False))
        self.bind("<ButtonRelease-1>", self._release)
        self._draw()

    def _colors(self) -> tuple[str, str, str | None]:
        if self.kind in ("primary", "accent"):
            if self.disabled:
                return LINE, DIM, None
            return (ACCENT_HOVER if self.hover else ACCENT), WHITE, None
        if self.disabled:
            return self.bgc, DIM, LINE
        return (SEG_ON if self.hover else PANEL), TEXT, LINE

    def _draw(self) -> None:
        self.delete("all")
        fill, fg, border = self._colors()
        self.create_image(0, 0, image=rrect(self.w, self.h, 4, fill, self.bgc, border), anchor="nw")
        self.create_text(
            self.w / 2, self.h / 2, text=ellipsize(self.label, self.font, self.w - 16), font=self.font, fill=fg
        )
        self.configure(cursor="" if self.disabled else "hand2")

    def _hover(self, on: bool) -> None:
        self.hover = on
        self._draw()

    def _release(self, event) -> None:
        if 0 <= event.x < self.w and 0 <= event.y < self.h:
            self.invoke()

    def invoke(self) -> Any:
        if not self.disabled and self.command:
            return self.command()
        return None

    def set(self, label: str | None = None, width: int | None = None, disabled: bool | None = None) -> None:
        changed = False
        if label is not None and label != self.label:
            self.label, changed = label, True
        if width is not None and width != self.w:
            self.w, changed = width, True
            self.configure(width=width)
        if disabled is not None and disabled != self.disabled:
            self.disabled, changed = disabled, True
        if changed:
            self._draw()

    def cget_text(self) -> str:
        return self.label


class IconButton(tk.Canvas):
    """A 28 px square button with a 16 px icon; ``active`` gives it the panel colour."""

    def __init__(
        self, parent: tk.Misc, name: str, command: Callable[[], Any] | None = None, bg: str = BG, active: bool = False
    ) -> None:
        super().__init__(parent, width=28, height=28, bg=bg, bd=0, highlightthickness=0, cursor="hand2")
        self.name, self.command, self.bgc, self.active, self.hover = name, command, bg, active, False
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<ButtonRelease-1>", lambda e: self.invoke() if 0 <= e.x < 28 and 0 <= e.y < 28 else None)
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        filled = self.active or self.hover
        back = PANEL if filled else self.bgc
        if filled:
            self.create_image(0, 0, image=rrect(28, 28, 4, PANEL, self.bgc), anchor="nw")
        self.create_image(
            6, 6, image=icon(self.name, TEXT if self.active or self.hover else DIM, 16, back), anchor="nw"
        )

    def _set_hover(self, on: bool) -> None:
        self.hover = on
        self._draw()

    def set_active(self, on: bool) -> None:
        if on != self.active:
            self.active = on
            self._draw()

    def invoke(self) -> Any:
        return self.command() if self.command else None


class Field(tk.Canvas):
    """A one-line input, 32 px tall, with a grey placeholder while it is empty."""

    def __init__(
        self,
        parent: tk.Misc,
        width: int = CW,
        placeholder: str = "",
        secret: bool = False,
        value: str = "",
        bg: str = BG,
        on_enter: Callable[[], Any] | None = None,
    ) -> None:
        super().__init__(parent, width=width, height=32, bg=bg, bd=0, highlightthickness=0)
        self.w, self.bgc, self.placeholder, self.secret = width, bg, placeholder, secret
        f = fonts(self)
        self.entry = tk.Entry(
            self,
            bg=PANEL,
            fg=TEXT,
            insertbackground=TEXT,
            selectbackground=ACCENT,
            selectforeground=WHITE,
            disabledbackground=PANEL,
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=f.body,
        )
        self._bgimg = self.create_image(0, 0, anchor="nw")
        self.create_window(10, 16, window=self.entry, anchor="w", width=width - 20, height=20)
        self.showing_placeholder = False
        self.entry.bind("<FocusIn>", lambda _e: self._focus(True), add="+")
        self.entry.bind("<FocusOut>", lambda _e: self._focus(False), add="+")
        self.entry.bind("<KeyPress>", self._key, add="+")
        self.entry.bind("<<Paste>>", lambda _e: self._clear_placeholder(), add="+")
        self.entry.bind("<Button-1>", self._click, add="+")
        self.bind("<Button-1>", lambda _e: self.entry.focus_force())
        if on_enter:
            self.entry.bind("<Return>", lambda _e: on_enter())
            self.entry.bind("<KP_Enter>", lambda _e: on_enter())
        self._focused = False
        self._draw()
        self.set(value)

    def _draw(self) -> None:
        self.itemconfigure(self._bgimg, image=rrect(self.w, 32, 4, PANEL, self.bgc, ACCENT if self._focused else LINE))

    def _focus(self, on: bool) -> None:
        self._focused = on
        self._draw()
        if on and self.showing_placeholder:
            self.entry.icursor(0)

    def _click(self, _event) -> str | None:
        self.entry.focus_force()
        if self.showing_placeholder:
            self.entry.icursor(0)
            return "break"
        return None

    def _show_placeholder(self) -> None:
        self.showing_placeholder = bool(self.placeholder)
        if self.placeholder:
            self.entry.configure(show="", fg=DIM)
            self.entry.insert(0, self.placeholder)
            self.entry.icursor(0)

    def _clear_placeholder(self) -> None:
        if self.showing_placeholder:
            self.showing_placeholder = False
            self.entry.delete(0, "end")
            self.entry.configure(fg=TEXT, show="*" if self.secret else "")

    def _key(self, event) -> str | None:
        if event.keysym in ("Return", "KP_Enter", "Tab", "Escape", "Up", "Down", "Shift_L", "Shift_R"):
            return None
        if self.showing_placeholder:
            if event.keysym in ("BackSpace", "Delete", "Left", "Right", "Home", "End"):
                return "break"
            if event.char and event.char.isprintable():
                self._clear_placeholder()
            return None
        if event.keysym in ("BackSpace", "Delete"):
            self.after_idle(self._maybe_empty)
        return None

    def _maybe_empty(self) -> None:
        if not self.entry.get() and not self.showing_placeholder:
            self._show_placeholder()

    def get(self) -> str:
        return "" if self.showing_placeholder else self.entry.get()

    def set(self, value: str) -> None:
        self.showing_placeholder = False
        self.entry.delete(0, "end")
        self.entry.configure(fg=TEXT, show="*" if self.secret else "")
        if value:
            self.entry.insert(0, value)
        else:
            self._show_placeholder()


class PromptBox(tk.Canvas):
    """The prompt: three lines, PANEL fill, 1 px LINE border, a grey placeholder inside.

    Enter submits (``on_submit``), Shift+Enter adds a line; Up on the first line and Down
    on the last go through the earlier prompts (``on_recall(step)``)."""

    def __init__(
        self,
        parent: tk.Misc,
        on_submit: Callable[[], Any],
        on_recall: Callable[[int], Any],
        width: int = CW,
        height: int = 76,
        bg: str = BG,
    ) -> None:
        super().__init__(parent, width=width, height=height, bg=bg, bd=0, highlightthickness=0)
        self.w, self.h, self.bgc = width, height, bg
        f = fonts(self)
        self.text = tk.Text(
            self,
            bg=PANEL,
            fg=TEXT,
            insertbackground=TEXT,
            selectbackground=ACCENT,
            selectforeground=WHITE,
            inactiveselectbackground=SEG_ON,
            relief="flat",
            bd=0,
            highlightthickness=0,
            padx=0,
            pady=0,
            wrap="word",
            font=f.body,
            spacing1=0,
            spacing3=0,
            undo=True,
        )
        self.text.tag_configure("placeholder", foreground=PLACEHOLDER_FG)
        self._bgimg = self.create_image(0, 0, anchor="nw")
        self.create_window(10, 8, window=self.text, anchor="nw", width=width - 20, height=height - 16)
        self.placeholder = ""
        self.showing_placeholder = False
        self._focused = False
        self.on_submit, self.on_recall = on_submit, on_recall
        t = self.text
        t.bind("<FocusIn>", lambda _e: self._focus(True), add="+")
        t.bind("<FocusOut>", lambda _e: self._focus(False), add="+")
        t.bind("<Return>", lambda _e: (self.on_submit(), "break")[1])
        t.bind("<KP_Enter>", lambda _e: (self.on_submit(), "break")[1])
        t.bind("<Shift-Return>", self._newline)
        t.bind("<Up>", lambda _e: self._arrow(1))
        t.bind("<Down>", lambda _e: self._arrow(-1))
        t.bind("<KeyPress>", self._key, add="+")
        t.bind("<<Paste>>", lambda _e: self._clear_placeholder(), add="+")
        t.bind("<Button-1>", self._click, add="+")
        t.bind("<Tab>", lambda _e: (t.tk_focusNext().focus_set(), "break")[1])
        self.bind("<Button-1>", lambda _e: t.focus_force())
        self._draw()
        self._show_placeholder()

    def _draw(self) -> None:
        self.itemconfigure(self._bgimg, image=rrect(self.w, self.h, 4, PANEL, self.bgc, LINE))

    def _focus(self, on: bool) -> None:
        self._focused = on
        if on and self.showing_placeholder:
            self.text.mark_set("insert", "1.0")

    def _click(self, _event) -> str | None:
        self.text.focus_force()
        if self.showing_placeholder:
            self.text.mark_set("insert", "1.0")
            return "break"
        return None

    def _newline(self, _event) -> str:
        self._clear_placeholder()
        self.text.insert("insert", "\n")
        return "break"

    def _arrow(self, step: int) -> str | None:
        if self.showing_placeholder:
            return self.on_recall(step)
        line = int(self.text.index("insert").split(".")[0])
        last = int(self.text.index("end-1c").split(".")[0])
        if (step > 0 and line == 1) or (step < 0 and line == last):
            return self.on_recall(step)
        return None

    def set_placeholder(self, value: str) -> None:
        self.placeholder = value
        if self.showing_placeholder or not self.get():
            self._show_placeholder()

    def _show_placeholder(self) -> None:
        self.text.delete("1.0", "end")
        self.showing_placeholder = bool(self.placeholder)
        if self.placeholder:
            self.text.insert("1.0", self.placeholder, "placeholder")
            self.text.mark_set("insert", "1.0")
        self.text.edit_reset()

    def _clear_placeholder(self) -> None:
        if self.showing_placeholder:
            self.showing_placeholder = False
            self.text.delete("1.0", "end")

    def _key(self, event) -> str | None:
        if event.keysym in ("Return", "KP_Enter", "Tab", "Escape", "Up", "Down", "Shift_L", "Shift_R"):
            return None
        if self.showing_placeholder:
            if event.keysym in ("BackSpace", "Delete", "Left", "Right", "Home", "End", "Prior", "Next"):
                return "break"
            if event.char and event.char.isprintable():
                self._clear_placeholder()
            return None
        if event.keysym in ("BackSpace", "Delete") or (event.state & 4 and event.keysym.lower() in ("x", "z")):
            self.after_idle(self._maybe_empty)
        return None

    def _maybe_empty(self) -> None:
        if not self.showing_placeholder and not self.text.get("1.0", "end-1c"):
            self._show_placeholder()

    def get(self) -> str:
        return "" if self.showing_placeholder else self.text.get("1.0", "end-1c")

    def set(self, value: str) -> None:
        self.showing_placeholder = False
        self.text.delete("1.0", "end")
        if value:
            self.text.insert("1.0", value)
            self.text.mark_set("insert", "end-1c")
        else:
            self._show_placeholder()

    def select_all(self) -> None:
        if not self.showing_placeholder:
            self.text.tag_add("sel", "1.0", "end-1c")
            self.text.mark_set("insert", "end-1c")

    def focus(self) -> None:
        self.text.focus_set()


def follow(widget: tk.Misc, variable: tk.Variable, changed: Callable[..., Any]) -> None:
    """``changed`` at every change of ``variable``, as long as ``widget`` is there. Tcl keeps what watches a variable,
    and with it the whole card it belongs to, until it is taken off again: closing the card alone does not do it."""
    watch = variable.trace_add("write", changed)

    def gone(event: Any) -> None:
        if event.widget is widget:
            variable.trace_remove("write", watch)

    widget.bind("<Destroy>", gone, add="+")


class Checkbox(tk.Canvas):
    """A 16 px check box and its text, 32 px tall."""

    def __init__(self, parent: tk.Misc, label: str, width: int = CW, bg: str = BG) -> None:
        super().__init__(parent, width=width, height=32, bg=bg, bd=0, highlightthickness=0, cursor="hand2")
        self.var = tk.BooleanVar(self, False)
        self.label, self.bgc = label, bg
        self.bind("<Button-1>", lambda _e: self.var.set(not self.var.get()))
        follow(self, self.var, lambda *_a: self._draw())
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        on = self.var.get()
        if on:
            self.create_image(0, 8, image=rrect(16, 16, 3, ACCENT, self.bgc), anchor="nw")
            self.create_image(2, 10, image=icon("check", WHITE, 12, ACCENT), anchor="nw")
        else:
            self.create_image(0, 8, image=rrect(16, 16, 3, PANEL, self.bgc, LINE), anchor="nw")
        self.create_text(26, 16, text=self.label, font=fonts(self).body, fill=TEXT, anchor="w")

    def get(self) -> bool:
        return bool(self.var.get())

    def set(self, value: bool) -> None:
        self.var.set(bool(value))


class Progress(tk.Canvas):
    """A 4 px progress bar (LINE track, rounded ends)."""

    def __init__(self, parent: tk.Misc, width: int, bg: str = PANEL) -> None:
        super().__init__(parent, width=width, height=4, bg=bg, bd=0, highlightthickness=0)
        self.w, self.bgc = width, bg
        self.value, self.color = -1.0, ACCENT
        self.set(0.0)

    def set(self, fraction: float, color: str = ACCENT) -> None:
        fraction = max(0.0, min(1.0, fraction))
        if abs(fraction - self.value) < 0.002 and color == self.color:
            return
        self.value, self.color = fraction, color
        self.delete("all")
        self.create_image(0, 0, image=rrect(self.w, 4, 2, LINE, self.bgc), anchor="nw")
        fill = round(self.w * fraction)
        if fill >= 1:
            # the filled part is cut by the track's rounded ends, as overflow: hidden does
            key = ("bar", self.w, fill, color, self.bgc)
            if key not in _cache:
                track = rrect_image(self.w, 4, 2, LINE, self.bgc)
                full = rrect_image(self.w, 4, 2, color, self.bgc)
                track.paste(full.crop((0, 0, fill, 4)), (0, 0))
                if len(_cache) > 600:
                    _cache.clear()
                _cache[key] = photo(track)
            self.create_image(0, 0, image=_cache[key], anchor="nw")


class Select(tk.Canvas):
    """A select, 32 px tall: the current choice and a chevron; a click opens the list of
    choices below it (``manage`` adds a divider and "Manage models...")."""

    def __init__(
        self,
        parent: tk.Misc,
        width: int = FIELD_W,
        command: Callable[[str], Any] | None = None,
        manage: Callable[[], Any] | None = None,
        bg: str = BG,
    ) -> None:
        super().__init__(parent, width=width, height=32, bg=bg, bd=0, highlightthickness=0, cursor="hand2")
        self.w, self.bgc, self.command, self.manage = width, bg, command, manage
        self.values: list[str] = []
        self.value = ""
        self.popdown: Popdown | None = None
        self._native_menu: tk.Menu | None = None
        self.item_tip: Callable[[str], str] | None = None
        self.bind("<Button-1>", lambda _e: self.toggle())
        self._draw()

    def set_tips(self, about: str | Callable[[], str], item: Callable[[str], str] | None = None) -> None:
        """``about`` over the closed select, followed by ``item(value)`` for the current choice;
        ``item(row)`` beside each row of the open list."""
        self.item_tip = item

        def text(_event) -> str:
            current = item(self.value) if item else ""
            head = about() if callable(about) else about
            return "\n\n".join(part for part in (head, current) if part)

        tip(self, text)

    def _draw(self) -> None:
        self.delete("all")
        self.create_image(
            0,
            0,
            image=rrect(self.w, 32, 4, PANEL, self.bgc, ACCENT if self.popdown or self._native_menu else LINE),
            anchor="nw",
        )
        f = fonts(self).body
        self.create_text(10, 16, text=ellipsize(self.value, f, self.w - 38), font=f, fill=TEXT, anchor="w")
        self.create_image(self.w - 24, 8, image=icon("chevron", DIM, 16, PANEL), anchor="nw")

    def set_values(self, values: list[str]) -> None:
        self.values = list(values)

    def set(self, value: str) -> None:
        if value != self.value:
            self.value = value
            self._draw()

    def get(self) -> str:
        return self.value

    def toggle(self) -> None:
        if self.popdown is not None:
            self.close()
            return
        if not self.values and not self.manage:
            return
        if sys.platform == "darwin":
            self._mac_menu()
            return
        self.popdown = Popdown(self)
        self._draw()

    def _mac_menu(self) -> None:
        """Let Aqua manage selection and dismissal instead of grabbing a borderless window."""
        menu = self._native_menu = tk.Menu(self, tearoff=False)
        selected = tk.StringVar(self, value=self.value)
        picked: list[str] = []
        for value in self.values:
            menu.add_radiobutton(label=value, value=value, variable=selected, command=lambda v=value: picked.append(v))
        if self.manage:
            if self.values:
                menu.add_separator()
            menu.add_command(label=MANAGE, command=lambda: picked.append(MANAGE))
        previous = self.focus_get()
        self._draw()
        try:
            # Aqua returns after the native menu has been dismissed. Defer actions
            # until then, so they cannot destroy a menu during native tracking.
            menu.tk_popup(self.winfo_rootx(), self.winfo_rooty() + 32)
        finally:
            self.close()
            try:
                self.winfo_toplevel().focus_force()
                if previous is not None and previous.winfo_exists():
                    previous.focus_set()
            except tk.TclError:
                pass
        if picked:
            self.pick(picked[-1])

    def close(self) -> None:
        if self._native_menu is not None:
            menu, self._native_menu = self._native_menu, None
            try:
                menu.unpost()
                menu.destroy()
            except tk.TclError:
                pass
            self._draw()
        if self.popdown is not None:
            pop, self.popdown = self.popdown, None
            pop.destroy_quietly()
            self._draw()

    def pick(self, value: str) -> None:
        self.close()
        if value == MANAGE:
            if self.manage:
                self.manage()
            return
        self.set(value)
        if self.command:
            self.command(value)


MANAGE = "Manage models..."


class Popdown(tk.Toplevel):
    """A select's open list: 28 px rows, the current one in the accent colour."""

    ROW = 28

    def __init__(self, select: Select) -> None:
        super().__init__(select, bg=BG)
        self.select = select
        self.withdraw()
        self.tk.call("wm", "overrideredirect", self._w, True)
        try:
            self.attributes("-topmost", True)
        except tk.TclError:
            pass
        rows = [*select.values]
        self.rows = rows + ([MANAGE] if select.manage else [])
        self.w = select.w + 2
        extra = 7 if select.manage and rows else 0
        self.h = 8 + 2 + len(self.rows) * self.ROW + max(0, len(self.rows) - 1) + extra
        self.canvas = tk.Canvas(self, width=self.w, height=self.h, bg=BG, bd=0, highlightthickness=0)
        self.canvas.pack()
        self.hover = -1
        self._tops: list[int] = []
        y = 5
        for i, _row in enumerate(self.rows):
            if select.manage and i == len(rows) and rows:
                y += 7  # a divider before "Manage models..."
            self._tops.append(y)
            y += self.ROW + 1
        self._draw()
        x, top = select.winfo_rootx() - 1, select.winfo_rooty() + 34
        if top + self.h > select.winfo_screenheight():
            top = max(0, select.winfo_rooty() - 2 - self.h)
        self.geometry(f"{self.w}x{self.h}+{x}+{top}")
        self.deiconify()
        self.lift()
        self.canvas.bind("<Motion>", self._motion)
        self.canvas.bind("<Leave>", lambda _e: self._set_hover(-1))
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.bind("<ButtonPress-1>", self._press_outside)
        self.bind("<Escape>", lambda _e: select.close())
        self.bind("<Return>", lambda _e: self._choose(self.hover))
        self.bind("<Up>", lambda _e: self._set_hover(max(0, self.hover - 1)))
        self.bind("<Down>", lambda _e: self._set_hover(min(len(self.rows) - 1, self.hover + 1)))
        self.after(10, self._grab)

    def _grab(self) -> None:
        try:
            self.grab_set()
            self.focus_force()
        except tk.TclError:
            pass

    def _draw(self) -> None:
        c = self.canvas
        c.delete("all")
        c.create_image(0, 0, image=rrect(self.w, self.h, 4, PANEL, BG, LINE), anchor="nw")
        f = fonts(self).body
        current = self.select.value
        n_values = len(self.select.values)
        if self.select.manage and n_values:
            y = self._tops[n_values] - 4
            c.create_line(5, y, self.w - 5, y, fill=LINE)
        for i, (row, top) in enumerate(zip(self.rows, self._tops, strict=False)):
            manage = row == MANAGE and i >= n_values
            on = row == current and not manage
            if on or i == self.hover:
                c.create_image(
                    5, top, image=rrect(self.w - 10, self.ROW, 3, ACCENT if on else SEG_ON, PANEL), anchor="nw"
                )
            color = WHITE if on else (DIM if manage and i != self.hover else TEXT)
            c.create_text(15, top + self.ROW / 2, text=ellipsize(row, f, self.w - 30), font=f, fill=color, anchor="w")

    def _row_at(self, y: int) -> int:
        for i, top in enumerate(self._tops):
            if top <= y < top + self.ROW:
                return i
        return -1

    def _set_hover(self, index: int, at: tuple[int, int] | None = None) -> None:
        if index != self.hover:
            self.hover = index
            self._draw()
        elif at is None:
            return
        self._row_tip(at)

    def _row_tip(self, at: tuple[int, int] | None = None) -> None:
        """The hovered row's tip, beside the list so it covers no other row. ``at``: the pointer, None for a row reached
        by key."""
        tips, text = _tips(self), ""
        if self.select.item_tip and 0 <= self.hover < len(self.rows):
            text = self.select.item_tip(self.rows[self.hover])
        if not text:
            tips.hide()
            return
        x, y = self.winfo_rootx(), self.winfo_rooty() + self._tops[self.hover]
        tips.wait(self, text, lambda: (x + self.w + 6, y), lambda width: (x - width - 6, y), at)

    def _motion(self, event) -> None:
        self._set_hover(self._row_at(event.y), (event.x_root, event.y_root))
        if event.state & HELD:
            _tips(self).hide()

    def _release(self, event) -> None:
        self._choose(self._row_at(event.y))

    def _choose(self, index: int) -> None:
        if 0 <= index < len(self.rows):
            self.select.pick(self.rows[index])

    def _press_outside(self, event) -> None:
        x, y = event.x_root - self.winfo_rootx(), event.y_root - self.winfo_rooty()
        if not (0 <= x < self.w and 0 <= y < self.h):
            sx, sy = event.x_root - self.select.winfo_rootx(), event.y_root - self.select.winfo_rooty()
            self.select.close()
            if 0 <= sx < self.select.w and 0 <= sy < 32:
                return  # a click on the select itself only closes it
        else:
            _tips(self).hide()

    def destroy_quietly(self) -> None:
        _tips(self).hide()
        try:
            self.grab_release()
        except tk.TclError:
            pass
        try:
            self.destroy()
        except tk.TclError:
            pass


# ---- tooltips ------------------------------------------------------------------------------------

TIP_DELAY = 500  # ms the pointer rests before a tip appears
TIP_STILL = 4  # px: a hand that strays no further still rests
TIP_LOOK = 200  # ms between two looks at a tip that shows, or at a control just pressed (Tips._look)
TIP_AWAY = 0.3  # seconds: a pointer that was off the control it has pressed for less has not gone anywhere
TIP_CAME = 1.5  # seconds: a bar or card that came or moved no longer ago may have come to a pointer that rests
TIP_PUT = 40  # ms until a look whether a hint is where it was put (Tips._put)
TIP_WRAP = 300  # px
TIP_GAP = 8  # px between a tip and the bar or card it keeps clear of
TIP_REACH = 300  # px: a tip further from the pointer than this is easily missed
TIP_BG = "#101113"
TIP_PICTURE = 264  # px, the width of a hint's how-to picture. They are drawn at twice that (the folder howto)
TIP_PICTURES = 6  # so many of them stay open
TIP_WHY = "#ffbd73"  # why a control is off now: the cards' amber
TIP_CAP = "#2b3a43"  # the key in the last line of a hint
TIP_GUIDE = "shows this in the guide"  # beside that key, F1
TIP_KINDS = ("pictures", "words", "off")  # Settings > Hints (set_hints). The first is for whoever never chose
# The first bind tag of every widget with a tip. Tk serves each tag by itself, so a <ButtonPress-1> or a "break" of the
# widget's own no longer keeps a press from the tip, as it did while the tip's bindings were the widget's.
TIP_TAG = "RoodiniTip"
HELD = 0x1F00  # an event's state while a mouse button is down (Button1Mask to Button5Mask)


def screen_area(box: tuple[int, int, int, int]) -> tuple[int, int, int, int] | None:
    """(left, top, right, bottom) of the screen that shows most of ``box``, without its taskbar. None but on Windows:
    Tk itself does not tell one screen from the next."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes as wt

    class Monitor(ctypes.Structure):
        _fields_ = [("size", wt.DWORD), ("screen", wt.RECT), ("work", wt.RECT), ("flags", wt.DWORD)]

    user = ctypes.windll.user32
    user.MonitorFromRect.restype = wt.HANDLE
    monitor = user.MonitorFromRect(ctypes.byref(wt.RECT(*box)), 2)
    data = Monitor()
    data.size = ctypes.sizeof(data)
    if not monitor or not user.GetMonitorInfoW(wt.HANDLE(monitor), ctypes.byref(data)):
        return None
    return data.work.left, data.work.top, data.work.right, data.work.bottom


def _on_screen(widget: tk.Misc, part=None) -> tuple[int, int, int, int]:
    """(left, top, right, bottom) on screen of ``widget``, or of ``part`` of it (left, top, width, height)."""
    left, top, width, height = part or (0, 0, widget.winfo_width(), widget.winfo_height())
    left, top = left + widget.winfo_rootx(), top + widget.winfo_rooty()
    return left, top, left + width, top + height


def _part_at(widget: tk.Misc, x: int, y: int):
    """The control at a point of the screen where ``widget`` is a drawn bar of several (its ``tip_area``), as (left,
    top, width, height) inside it. None between them, and for a widget that is one control."""
    find = getattr(widget, "tip_area", None)
    return find(x - widget.winfo_rootx(), y - widget.winfo_rooty()) if callable(find) else None


def _inside(box, x: int, y: int, slack: int = 0) -> bool:
    return box[0] - slack <= x < box[2] + slack and box[1] - slack <= y < box[3] + slack


def _away(point: tuple[int, int], place: tuple[int, int], width: int, height: int) -> int:
    """How far a point of the screen is from a tip of this size at ``place``, in pixels."""
    return max(place[0] - point[0], point[0] - place[0] - width, place[1] - point[1], point[1] - place[1] - height)


def _with_tip(widget) -> tk.Misc | None:
    """The widget whose tip an event on ``widget`` is about: itself, or the one it lies in (``tip``)."""
    return widget if hasattr(widget, "tip_text") else getattr(widget, "tip_owner", None)


class Tips:
    """The interpreter's one tooltip: a small window that never takes focus or the pointer.

    It comes once the pointer has rested on a control. It goes when the pointer leaves, when the control is pressed,
    used by key, hidden or destroyed, when its bar or card changes, and while a mouse button is held. A press or a key
    answers the question the tip was for: it stays away until the pointer has left that control (``_quiet``), also when
    the control is built anew under the pointer or moves along with it. Nor does it come where a bar or card came to a
    pointer that rests: that pointer asked nothing, and has to move first (``_rests``). It never lies on its control, nor on
    the rest of the bar or card, except deep in a large card (``_clear_of``).

    A plain text is shown as it is. A hint (howto.Hint) is a small card: its title, its text, a picture that shows how,
    why its control is off now, and that F1 opens the guide at its section (``_fill``)."""

    def __init__(self, root: tk.Misc) -> None:
        self.root = root
        self.window: tk.Toplevel | None = None
        self.owner: tk.Misc | None = None
        self.text = ""
        self._timer: str | None = None
        self._looks: str | None = None
        self._at: tuple[int, int] | None = None  # where the pointer rests. None: the tip is of a row reached by key
        self._kept: tuple | None = None  # the bar or card the tip that shows keeps clear of (``_zone``)
        self._quiet: tuple | None = None  # the control pressed last: (its widget, its part, where that was on screen)
        self._off: float | None = None  # since when the pointer is off that one
        self._held = False  # a mouse button is down
        self._came: dict[str, float] = {}  # when each window with a tip came onto the screen or moved last
        self._lay: dict[str, tuple[int, int]] = {}  # where the pointer lay then
        self._last: tuple[int, int] | None = None  # where it was seen last (``seen``)
        self._resting: tuple[int, int] | None = None  # where the pointer lay when one came to it
        self._keyed = False  # the tip is of a control the keyboard has: the pointer has no say in it (point_out)
        self.kind = TIP_KINDS[0]  # what the artist wants of the hints (set_hints)
        self._pictures: dict[tuple[str, int], tk.PhotoImage] = {}  # the how-to pictures shown last, the latest last
        self._topic = ""  # the section of the guide F1 opens while this hint shows
        for sequence, act in (("<Enter>", self._over), ("<Motion>", self._over), ("<Leave>", self._left),
                              ("<ButtonPress>", self._pressed), ("<ButtonRelease>", self._released),
                              ("<KeyPress>", self._key), ("<Map>", self._moved), ("<Configure>", self._moved),
                              ("<Unmap>", lambda event: self.gone(event.widget)),
                              ("<Destroy>", lambda event: self.gone(event.widget))):
            root.bind_class(TIP_TAG, sequence, act)

    # the pointer and the keys on the widgets with a tip (TIP_TAG) ------------------------------------------------

    def _over(self, event) -> None:
        widget = _with_tip(event.widget)
        if widget is None:
            return
        self._held = bool(event.state & HELD)
        if self._held:
            self.hide()
        elif self._hushed(event.x_root, event.y_root):
            self._quiet_too(widget, event.x_root, event.y_root)
        elif not self._rests(widget, event):
            self.wait(widget, tip_of(widget, event), at=(event.x_root, event.y_root))

    def _quiet_too(self, widget: tk.Misc, x: int, y: int) -> None:
        """Another control has come under the pointer that has just pressed: Find goes, and Remove it lies there. They have not
        gone to that one either, so its hint stays away too until the pointer has left it, and was not only moved a little."""
        if widget is not self._quiet[0]:
            part = _part_at(widget, x, y)
            self._quiet = widget, part, _on_screen(widget, part)
            self._keep_looking()

    def _moved(self, event) -> None:
        window = event.widget
        if isinstance(window, tk.Misc) and window.winfo_toplevel() is window:  # not a control inside one
            self._came[str(window)] = time.monotonic()
            self.seen()
            if self._last is not None:
                self._lay[str(window)] = self._last

    def seen(self) -> None:
        """Where the pointer lies, for as long as Windows tells (``_nowhere``). The bar asks so a few times a second."""
        at = self.root.winfo_pointerxy()
        if not self._nowhere(*at):
            self._last = at

    def _rests(self, widget: tk.Misc, event) -> bool:
        """Whether a bar or card came to the pointer, which has not moved since: Tk tells the control under it then that
        the pointer has entered, as if it had gone there. Where somebody else had the screen meanwhile, or it was locked, Tk tells so much
        later, and at the very spot where the pointer lay: a hand that goes there comes over the control's edge."""
        here, window = (event.x_root, event.y_root), str(widget.winfo_toplevel())
        came, lay = self._came.get(window), self._lay.get(window)
        if event.type == tk.EventType.Enter and came is not None and (
                time.monotonic() - came < TIP_CAME
                or (lay is not None and max(abs(here[0] - lay[0]), abs(here[1] - lay[1])) <= scale.px(TIP_STILL))):
            self._resting = here
        rests = self._resting
        if rests is not None and max(abs(here[0] - rests[0]), abs(here[1] - rests[1])) > scale.px(TIP_STILL):
            self._resting = None
        return self._resting is not None

    def _left(self, event) -> None:
        if _with_tip(event.widget) is not None:
            self.hide()
            self._resting = None
            self._held = bool(event.state & HELD)
            if not self._held:  # a bar that is dragged can lag behind the pointer
                self._hushed(event.x_root, event.y_root)

    def _pressed(self, event) -> None:
        widget = _with_tip(event.widget)
        if widget is not None:
            self._held = True
            self._hush(widget, event.x_root, event.y_root)

    def _released(self, _event) -> None:
        self._held = False
        if self._quiet is not None:
            self._keep_looking()

    def _key(self, event) -> None:
        if getattr(event, "keysym", "") == "F1":
            return  # it asks for more of the hint, and does not use the control (``answered``)
        widget = _with_tip(event.widget)
        x, y = self.root.winfo_pointerxy()
        if widget is not None and _inside(_on_screen(widget), x, y):
            self._hush(widget, x, y)

    def gone(self, widget) -> None:
        """``widget``, a control or a window around some, was taken off the screen or destroyed, or its card closes."""
        owner, went = str(self.owner or ""), str(widget)
        self._came.pop(went, None)
        self._lay.pop(went, None)
        if owner and (owner == went or owner.startswith(went.rstrip(".") + ".")):
            self.hide()

    def _hush(self, widget: tk.Misc, x: int, y: int) -> None:
        """The control at this point was used: no tip there before the pointer has left it."""
        self.hide()
        part = _part_at(widget, x, y)
        self._quiet, self._off = (widget, part, _on_screen(widget, part)), None
        self._keep_looking()

    def news(self) -> None:
        """Something new shows in the photo, what was marked or a result: the hint gives way, also one that is about to come, and stays
        away as after a press. It lay just where somebody had to look."""
        if self.owner is not None and not self._keyed:
            self._hush(self.owner, *self.root.winfo_pointerxy())
        else:
            self.hide()

    def answered(self) -> None:
        """F1 opened the guide at what the hint says: it goes, and stays away as after a press."""
        if self.owner is not None:
            self._hush(self.owner, *self.root.winfo_pointerxy())

    def _nowhere(self, x: int, y: int) -> bool:
        """Whether this is on no screen. Windows says so of a pointer it does not tell about: it shows its lock screen, or asks for
        an administrator, or somebody else is at the computer. Nobody has moved the pointer then."""
        return not _inside(self._screen((x, y, x + 1, y + 1)), x, y)

    def _hushed(self, x: int, y: int) -> bool:
        """Whether the pointer is still on the control used last: where that was, whatever is there by now, or where it
        is now (a bar that moved with the pointer). Next to it on the same drawn bar is another control. Off it for a moment
        and back is still on it (TIP_AWAY)."""
        if self._quiet is None:
            return False
        if self._nowhere(x, y):
            return True
        widget, part, was = self._quiet
        still = _inside(was, x, y)
        try:
            if widget.winfo_viewable():
                still = still or _inside(_on_screen(widget, part), x, y)
                if part is None and _part_at(widget, x, y) is not None:
                    still = False  # pressed between the controls of a bar, and now on one of them
        except tk.TclError:
            pass  # built anew since
        now = time.monotonic()
        if self._off is not None and now - self._off >= TIP_AWAY:
            self._quiet = self._off = None
            return False
        self._off = None if still else self._off or now
        return still

    def _keep_looking(self) -> None:
        if self._looks is None:
            self._looks = self.root.after(TIP_LOOK, self._look)

    def _look(self) -> None:
        """Whether the pointer is still on the control. Tk sends no <Leave> for a window that is destroyed, and tells
        nothing to the controls inside a frame or a window that is taken off the screen."""
        self._looks = None
        x, y = self.root.winfo_pointerxy()
        if self.window is not None and (self._outdated() or not self._there(x, y)):
            self.hide()
        # A held button keeps it quiet: the release looks again, and one that never comes keeps nothing going.
        if self.window is not None or (not self._held and (self._hushed(x, y) or self._quiet is not None)):
            self._keep_looking()

    def _outdated(self) -> bool:
        """Whether the hint still says why its control is off, and that is on by now (canvas_widgets.enable)."""
        return bool(getattr(self.text, "reason", "")) and getattr(self.owner, "why", None) == ""

    def _there(self, x: int, y: int) -> bool:
        """Whether the pointer is still on the control, and its bar or card is as it was: a line that has come on the
        bar since would lie under the tip."""
        try:
            return bool(self.owner is not None and self.owner.winfo_viewable()
                        and (self._at is None or self._keyed or _inside(_on_screen(self.owner), x, y, scale.px(TIP_STILL)))
                        and (self._kept is None or self._kept == self._zone()))
        except tk.TclError:
            return False

    # the tip ------------------------------------------------------------------------------------------------------

    def wait(self, owner: tk.Misc, text: str, place: Callable[[], tuple[int, int]] | None = None,
             flipped: Callable[[int], tuple[int, int]] | None = None, at: tuple[int, int] | None = None) -> None:
        """Show ``text`` for ``owner`` once the pointer has rested ``at`` a point of the screen; moving on starts the
        wait again. Without ``at`` it does not depend on the pointer. ``place()`` gives the top-left corner (by default
        clear of the bar or card of the control); ``flipped(width)`` is used instead when the tip would leave the screen
        on the right."""
        if self.kind == "off":
            text = ""
        if owner is self.owner and _same(text, self.text):
            if self._timer is None or at is None or (self._at is not None and max(
                    abs(at[0] - self._at[0]), abs(at[1] - self._at[1])) <= scale.px(TIP_STILL)):
                return
            self.root.after_cancel(self._timer)
        else:
            self.hide()
            if not text:
                return
            self.owner, self.text = owner, text
        self._at = at
        self._timer = self.root.after(TIP_DELAY, lambda: self._rested(place, flipped))

    def point_out(self, owner: tk.Misc, text: str, at: tuple[int, int]) -> None:
        """The same for a control the keyboard has come to, ``at`` its middle on the screen."""
        self.hide()
        self.wait(owner, text, at=at)
        self._keyed = self.owner is owner

    def _rested(self, place, flipped) -> None:
        self._timer = None
        if self._there(*self.root.winfo_pointerxy()):
            self.show(place, flipped)
        else:
            self.hide()

    def show(self, place=None, flipped=None) -> None:
        self._timer = None
        try:
            window = self.window = tk.Toplevel(self.root, bg=LINE)
            window.withdraw()
            window.tk.call("wm", "overrideredirect", window._w, True)
            try:
                window.attributes("-topmost", True)
            except tk.TclError:
                pass
            text = self.text
            self._topic = getattr(text, "topic", "")
            guide = bool(self._topic) and self._tell_bar(self._topic)
            pictured = self._fill(window, text, guide, self.kind == TIP_KINDS[0])
            window.update_idletasks()
            if self.window is not window:  # its control went meanwhile
                return
            if place is None:
                self._kept = self._zone()
                at = self._settle(window, text, guide, pictured)
                if at is None:
                    return
                x, y = at
            else:
                width, height = window.winfo_reqwidth(), window.winfo_reqheight()
                x, y = place()
                left, top, right, bottom = self._screen(_on_screen(self.owner))
                if x + width > right:
                    x = flipped(width)[0] if flipped else right - width
                x, y = max(left, x), max(top, min(y, bottom - height))
            window.geometry(f"+{x}+{y}")
            window.deiconify()
            window.lift()
            if sys.platform != "win32":
                self.root.after(TIP_PUT, self._put, window, (x, y))
            self._keep_looking()
        except tk.TclError:  # the panel is closing
            self.hide()

    def _put(self, window: tk.Toplevel, place: tuple[int, int]) -> None:
        """Once more, where it is not there. Linux tells of a new window's first place, 0, 0, a moment late, and Tk then took that for
        the one the hint was given: now and then it came up in the corner of the screen."""
        try:
            if self.window is window and (window.winfo_rootx(), window.winfo_rooty()) != place:
                window.geometry("+{}+{}".format(*place))
        except tk.TclError:
            pass  # it has gone meanwhile

    def _fill(self, window: tk.Toplevel, text: str, guide: bool, pictured: bool) -> bool:
        """Put what the tip says in its window: a hint's title, text, picture (when ``pictured``), why its control is
        off now, and the key that opens the guide (``guide``). Whether there is a picture now."""
        for old in window.winfo_children():
            old.destroy()
        f = fonts(self.root)
        if not isinstance(text, howto.Hint):
            tk.Label(window, text=text, justify="left", wraplength=scale.px(TIP_WRAP), bg=TIP_BG, fg=TEXT,
                     font=f.small, padx=scale.px(8), pady=scale.px(6), bd=0).pack(padx=1, pady=1)
            return False
        picture = self._picture(text.picture) if pictured and text.picture else None
        wide = scale.px(TIP_WRAP if picture is None else TIP_PICTURE)
        body = tk.Frame(window, bg=TIP_BG, bd=0, padx=scale.px(10), pady=scale.px(8))
        body.pack(padx=1, pady=1)

        def line(words: str, font: tkfont.Font, color: str = TEXT, above: int = 0) -> None:
            tk.Label(body, text=words, justify="left", wraplength=wide, bg=TIP_BG, fg=color, font=font, bd=0, padx=0,
                     pady=0).pack(anchor="w", pady=(scale.px(above), 0))

        if text.title:
            line(text.title, f.bold)
        line(str(text), f.small, above=2 if text.title else 0)
        if picture is not None:
            tk.Label(body, image=picture, bg=TIP_BG, bd=0, padx=0, pady=0).pack(anchor="w", pady=(scale.px(8), 0))
        if text.reason:
            line(text.reason, f.small, TIP_WHY, above=8)
        if guide:
            row = tk.Frame(body, bg=TIP_BG, bd=0)
            row.pack(anchor="w", pady=(scale.px(8), 0))
            for words, back, color, inside in (("F1", TIP_CAP, TEXT, 5), (TIP_GUIDE, TIP_BG, DIM, 6)):
                tk.Label(row, text=words, bg=back, fg=color, font=f.tiny, bd=0, padx=scale.px(inside),
                         pady=scale.px(1)).pack(side="left")
        return picture is not None

    def _settle(self, window: tk.Toplevel, text: str, guide: bool, pictured: bool) -> tuple[int, int] | None:
        """Where the filled ``window`` goes. A hint keeps its picture where it lies on no other bar or card
        (``_covers``) and near the pointer, or no farther from it than the words alone would. None when the control went
        meanwhile."""
        size = window.winfo_reqwidth(), window.winfo_reqheight()
        if not pictured:
            return self._clear_of(*size)

        def room(reach: int) -> tuple[int, int] | None:
            at = self._clear_of(*size, reach)
            return None if at is None or self._covers(at, *size) else at

        def fill(picture: bool) -> bool:
            self._fill(window, text, guide, picture)
            window.update_idletasks()
            return self.window is window

        near = scale.px(TIP_REACH)
        at = room(near)
        if at is not None:
            return at
        if not fill(False):
            return None
        words = window.winfo_reqwidth(), window.winfo_reqheight()
        there = self._clear_of(*words)
        away = _away(self._at or self.root.winfo_pointerxy(), there, *words)
        at = room(away) if away > near else None
        if at is None:
            return there
        return at if fill(True) else None

    def _covers(self, place: tuple[int, int], width: int, height: int) -> bool:
        """Whether a tip of this size at ``place`` would lie on another bar or card, but for its rim: a window that has
        tips itself. One that lets every click through, as the light on the picture, has none. Or on what is marked in the photo
        (``_on_marked``)."""
        if self._on_marked(place, width, height):
            return True
        rim = scale.px(TIP_GAP)
        left, top, right, bottom = place[0] + rim, place[1] + rim, place[0] + width - rim, place[1] + height - rim
        for window in self.root.winfo_children():
            if isinstance(window, tk.Toplevel) and TIP_TAG in window.bindtags() and window.winfo_viewable():
                box = _on_screen(window)
                if left < box[2] and box[0] < right and top < box[3] and box[1] < bottom:
                    return True
        return False

    def _marked(self) -> tuple[int, int, int, int] | None:
        """Where on the screen the marked thing lies (``root._roodini_tip_marked``, canvas_bar.Workspace), for the hint of a control that
        was reached by key. It comes at every step, and nobody has asked for it there. One of the pointer's keeps its place."""
        find = getattr(self.root, "_roodini_tip_marked", None) if self._keyed else None
        return find() if callable(find) else None

    def _on_marked(self, place: tuple[int, int], width: int, height: int) -> bool:
        box = self._marked()
        return box is not None and place[0] < box[2] and box[0] < place[0] + width and place[1] < box[3] and box[1] < place[1] + height

    def _picture(self, name: str) -> tk.PhotoImage | None:
        """A hint's how-to picture at the interface's size, or None without its file. Opened when it is first shown; the
        last few stay open."""
        width = scale.px(TIP_PICTURE)
        found = self._pictures.pop((name, width), None)
        if found is None:
            try:
                with Image.open(howto.picture(name)) as file:
                    height = max(1, round(file.height * width / file.width))
                    found = photo(file.convert("RGB").resize((width, height), Image.Resampling.LANCZOS))
            except OSError:
                return None
        self._pictures[name, width] = found
        while len(self._pictures) > TIP_PICTURES:
            del self._pictures[next(iter(self._pictures))]
        return found

    def _tell_bar(self, topic: str) -> bool:
        """Say that a hint with the section ``topic`` of the guide shows, or ("") that it has gone: meanwhile F1 opens
        the guide there (``root._roodini_help``, bar.Bar). Whether it does."""
        tell = getattr(self.root, "_roodini_help", None)
        return bool(tell(topic)) if callable(tell) else False

    def _screen(self, box) -> tuple[int, int, int, int]:
        """The screen ``box`` is on. Where Tk cannot tell screens apart: all of them, and what it left out around it."""
        area = screen_area(box)
        if area is None:
            left, top = self.root.winfo_vrootx(), self.root.winfo_vrooty()
            right = left + max(self.root.winfo_vrootwidth(), self.root.winfo_screenwidth())
            bottom = top + max(self.root.winfo_vrootheight(), self.root.winfo_screenheight())
            area = min(left, box[0]), min(top, box[1]), max(right, box[2]), max(bottom, box[3])
        return area

    def _zone(self) -> tuple[int, int, int, int]:
        """The whole bar or card the tip's control is on. ``root._roodini_tip_zone(window)`` gives the bar where several
        windows make one (canvas_bar.Workspace)."""
        find = getattr(self.root, "_roodini_tip_zone", None)
        window = self.owner.winfo_toplevel()
        zone, bar = _on_screen(window), find(window) if callable(find) else None
        if bar and _inside(bar, *(self._at or self.root.winfo_pointerxy())):  # else a window manager has moved it
            # And the window as it is on the screen: on macOS a card has a title bar that its measures leave out.
            zone = min(bar[0], zone[0]), min(bar[1], zone[1]), max(bar[2], zone[2]), max(bar[3], zone[3])
        return zone

    def _clear_of(self, width: int, height: int, reach: int | None = None) -> tuple[int, int] | None:
        """Where a tip of this size goes: off the whole bar or card its control is on (``_kept``), on the control's
        screen. Above it, else below, else beside it at the control's height: the first of these with room and within
        TIP_REACH of the pointer, or the nearest one with room. Where there is none, or that one lies far from a control
        deep in a card that stands by itself: on the card's other rows, just below the control, for its name stands above
        it, or else above it, never on it. With ``reach``: None unless one of them has room and lies within so many
        pixels."""
        at_x, at_y = self._at or self.root.winfo_pointerxy()
        box, zone = _on_screen(self.owner, _part_at(self.owner, at_x, at_y)), self._kept
        left, top, right, bottom = self._screen(box)
        gap = scale.px(TIP_GAP)
        # From the control's left edge; on a wide one, near the pointer.
        x = max(left, min(max(box[0], min(at_x - scale.px(24), box[2] - width)), right - width))
        level = max(top, min(box[1], bottom - height))

        def far(place) -> int:
            return _away((at_x, at_y), place, width, height)

        sides = sorted(((zone[0] - gap - width, level), (zone[2] + gap, level)), key=far)
        places = [place for place in ((x, zone[1] - gap - height), (x, zone[3] + gap), *sides)
                  if left <= place[0] <= right - width and top <= place[1] <= bottom - height]
        if self._keyed and (marked := self._marked()) is not None:
            beside = [(there, zone[1] - gap - height) for there in (marked[0] - gap - width, marked[2] + gap)
                      if left <= there <= right - width and top <= zone[1] - gap - height]
            places = [place for place in (*places, *beside) if not self._on_marked(place, width, height)] or places
        near = scale.px(TIP_REACH)
        best = next((place for place in places if far(place) <= near), min(places, key=far, default=None))
        if reach is not None:
            return best if best and far(best) <= reach else None
        if best and (far(best) <= near or zone != _on_screen(self.owner.winfo_toplevel())):
            return best
        rows = [(x, y) for y in (box[3] + gap, box[1] - gap - height) if top <= y <= bottom - height]
        return min((*rows[:1], *places), key=far, default=(x, max(top, min(box[3] + gap, bottom - height))))

    def hide(self) -> None:
        if self._timer is not None:
            try:
                self.root.after_cancel(self._timer)
            except tk.TclError:
                pass
            self._timer = None
        window, self.window = self.window, None
        self.owner, self.text, self._kept, self._keyed = None, "", None, False
        if self._topic:
            self._topic = ""
            self._tell_bar("")
        if window is not None:
            try:
                window.destroy()
            except tk.TclError:
                pass


def _tips(widget: tk.Misc) -> Tips:
    root = widget._root()
    tips = getattr(root, "_roodini_tips", None)
    if tips is None:
        tips = root._roodini_tips = Tips(root)
    return tips


def pointer_seen(widget: tk.Misc) -> None:
    """``Tips.seen``, where this Tk has hints."""
    tips = getattr(widget._root(), "_roodini_tips", None)
    if tips is not None:
        tips.seen()


def news(widget: tk.Misc) -> None:
    """``Tips.news``, where this Tk has hints."""
    tips = getattr(widget._root(), "_roodini_tips", None)
    if tips is not None:
        tips.news()


def _same(one: str, other: str) -> bool:
    """Whether two tips show the same. A hint is a text and equals one with its words: the rest of it counts too."""
    return one == other and all(getattr(one, part, "") == getattr(other, part, "") for part in ("topic", "reason"))


def set_hints(widget: tk.Misc, kind: str) -> None:
    """Settings > Hints, from now on: with "pictures", "words" only, or "off". Anything else counts as the first."""
    tips = _tips(widget)
    tips.kind = kind if kind in TIP_KINDS else TIP_KINDS[0]
    tips.hide()


def tip(widget: tk.Misc, text: str | Callable[[Any], str]) -> None:
    """Give ``widget`` and the widgets inside it a tooltip: a string, or a function of the pointer
    event that returns the text for the part under the pointer ("" for none)."""
    if not text:
        return
    first = not hasattr(widget, "tip_text")
    widget.tip_text = text  # also read by ``tip_of``; setting it again replaces the text
    if not first:
        return
    _tips(widget)  # it listens to TIP_TAG
    children = widget.winfo_children()
    for child in children:
        child.tip_owner = widget  # never of the widget itself: a cycle would keep its pictures until some later cleanup
    for target in (widget, *children, widget.winfo_toplevel()):  # the window too: gone off the screen, so is the tip
        tags = target.bindtags()
        if TIP_TAG not in tags:
            target.bindtags((TIP_TAG, *tags))


def tip_of(widget: tk.Misc, event: Any = None) -> str:
    """The tip ``widget`` shows (at ``event`` for a widget whose tip depends on the pointer)."""
    text = getattr(widget, "tip_text", "")
    return text(event) if callable(text) else text


def tip_off(about: str, why: str) -> str:
    """The tip of a control that is switched off: what it is for, then why it is off now. A hint (howto.Hint) stays one
    and has the reason in a line of its own."""
    if not about or not why or str(about) == str(why):
        return about or why
    return about.off(why) if isinstance(about, howto.Hint) else f"{about}\n{why}"


def hide_tip(window: tk.Misc) -> None:
    """No tip for a control in ``window`` any longer: its card closes, though the window stays for a moment."""
    _tips(window).gone(window)


def point_out(widget: tk.Misc, text: str, at: tuple[int, int]) -> None:
    """The tip of a control the keyboard has come to, for people who work without a mouse (canvas_keys)."""
    _tips(widget).point_out(widget, text, at)


# ---- Enter, the space bar and Esc: one press, one action ------------------------------------------

ENTER_AGAIN = 1.1  # s: a key that is held down repeats after a second at the latest, and then many times a second
REPEATS = 60  # ms: on Linux and macOS a key that repeats is let go before each press, which follows at once (canvas_hold)
ONCE = {"enter": ("Return", "KP_Enter"), "space": ("space",), "escape": ("Escape",)}  # the keys that count once, by Tk's names


def enter_counts(widget: tk.Misc) -> bool:
    """Whether this Enter is a press of its own. One that is still held down repeats, and must not press what has come
    under the keyboard since."""
    return key_counts(widget, "enter")


def key_counts(widget: tk.Misc, key: str) -> bool:
    """The same for each of ``ONCE``."""
    root, now = widget._root(), time.monotonic()
    before = getattr(root, "_roodini_" + key, None)
    setattr(root, "_roodini_" + key, now)
    if getattr(root, "_roodini_ups", None) is None:
        root._roodini_ups = {}  # the keys that were let go a moment ago: the timer after which that counts
        for name, codes in ONCE.items():
            for code in codes:
                root.bind_all(f"<KeyRelease-{code}>", lambda _event, name=name: _let_go(root, name), add="+")
    _still_down(root, key)
    return before is None or now - before > ENTER_AGAIN


def _still_down(root: tk.Misc, key: str) -> None:
    timer = getattr(root, "_roodini_ups", None) and root._roodini_ups.pop(key, None)
    if timer:
        root.after_cancel(timer)


def _let_go(root: tk.Misc, key: str) -> None:
    _still_down(root, key)
    root._roodini_ups[key] = root.after(REPEATS, key_is_up, root, key)


def key_is_up(root: tk.Misc, key: str) -> None:
    _still_down(root, key)
    setattr(root, "_roodini_" + key, None)


def enter_is_up(root: tk.Misc) -> None:
    key_is_up(root, "enter")


def _enter_presses(event) -> str:
    if enter_counts(event.widget):
        event.widget.invoke()
    return "break"


def _space_presses(event) -> str:
    if key_counts(event.widget, "space"):
        event.widget.invoke()
    return "break"


def enter_presses(widget: tk.Misc) -> None:
    """From now on Enter presses the button or the switch that has the keyboard, as the space bar does, in every window of
    this Tk, and either counts once until it is let go. One that does something else with them has a binding of its own,
    which comes first."""
    root = widget._root()
    if not getattr(root, "_roodini_enter_presses", False):
        root._roodini_enter_presses = True
        for kind in ("Button", "Checkbutton", "TButton"):
            for key in ("<Return>", "<KP_Enter>"):
                root.bind_class(kind, key, _enter_presses)
            root.bind_class(kind, "<space>", _space_presses)


def answer_tip(widget: tk.Misc) -> None:
    """The guide opened at what the hint that shows says (``Tips.answered``)."""
    _tips(widget).answered()


# ---- borderless windows --------------------------------------------------------------------------


def make_borderless(window: tk.Wm, *, keyboard: bool = True) -> str:
    """No title bar or frame: Roodini's own header is the drag handle.

    On X11 (and XWayland) the window manager is asked through _MOTIF_WM_HINTS to leave out
    its decorations, so the window stays a normal managed window (it gets keyboard focus,
    a taskbar entry and Alt+Tab). macOS keeps a normal titled window so it can receive
    keyboard input. Where X11 hints cannot be set, and on Windows, Tk's
    override-redirect is used; on Windows the bar is then tied to PhotoCraft's window (an
    owned window), which keeps it above PhotoCraft and minimizes and restores it with it.
    Returns "motif", "managed" or "override". Call it before the window is first shown."""
    if sys.platform == "darwin" and keyboard:
        # Aqua override-redirect windows cannot become key windows. Tk focus_force
        # alone can report a focused Text widget while native typing never arrives.
        return "managed"
    if sys.platform.startswith("linux") or "bsd" in sys.platform:
        try:
            if str(window.tk.call("tk", "windowingsystem")) == "x11" and _motif_hints(window):
                return "motif"
        except Exception:  # noqa: BLE001 - fall back to override-redirect
            pass
    # Aqua Tk can return "None" for this setter; tkinter tries to parse it as a boolean.
    window.tk.call("wm", "overrideredirect", window._w, True)
    return "override"


def _motif_hints(window: tk.Wm) -> bool:
    """Set _MOTIF_WM_HINTS (no decorations) on ``window``'s frame now and whenever it maps."""
    import ctypes
    import ctypes.util

    name = ctypes.util.find_library("X11") or "libX11.so.6"
    x11 = ctypes.cdll.LoadLibrary(name)
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XInternAtom.restype = ctypes.c_ulong
    x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x11.XChangeProperty.argtypes = [
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_ulong,
        ctypes.c_ulong,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_int,
    ]
    x11.XFlush.argtypes = [ctypes.c_void_p]
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    display = x11.XOpenDisplay(str(window.winfo_screen()).encode())
    if not display:
        return False
    x11.XCloseDisplay(display)

    x11.XQueryTree.argtypes = [
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.POINTER(ctypes.c_ulong),
        ctypes.POINTER(ctypes.c_ulong),
        ctypes.POINTER(ctypes.POINTER(ctypes.c_ulong)),
        ctypes.POINTER(ctypes.c_uint),
    ]
    x11.XFree.argtypes = [ctypes.c_void_p]

    def wrapper(dpy) -> int:
        """Tk's wrapper window (the parent of the toplevel's own window): the one the window
        manager manages. ``wm frame`` names the window manager's frame once it has reparented."""
        root, parent = ctypes.c_ulong(), ctypes.c_ulong()
        children, count = ctypes.POINTER(ctypes.c_ulong)(), ctypes.c_uint()
        if not x11.XQueryTree(
            dpy,
            window.winfo_id(),
            ctypes.byref(root),
            ctypes.byref(parent),
            ctypes.byref(children),
            ctypes.byref(count),
        ):
            return 0
        if children:
            x11.XFree(children)
        return parent.value if parent.value and parent.value != root.value else window.winfo_id()

    def apply(_event=None) -> None:
        dpy = x11.XOpenDisplay(str(window.winfo_screen()).encode())
        if not dpy:
            return
        try:
            frame_id = wrapper(dpy)
            if not frame_id:
                return
            atom = x11.XInternAtom(dpy, b"_MOTIF_WM_HINTS", 0)
            hints = (ctypes.c_long * 5)(2, 0, 0, 0, 0)  # flags: decorations; decorations: none
            x11.XChangeProperty(dpy, frame_id, atom, atom, 32, 0, ctypes.cast(hints, ctypes.c_void_p), 5)
            x11.XFlush(dpy)
        finally:
            x11.XCloseDisplay(dpy)

    own_tag(window).bind_class(own_tag_name(window), "<Map>", lambda _e: apply(), add="+")
    window.update_idletasks()
    apply()
    return True


_frozen_depth = 0


class _Curtain:
    """A still picture of the screen around a window, shown just above it while it changes
    (Windows): what is seen stays as it was until the window is completely repainted, then
    the curtain goes in one step. Click-through, never activated, and placed directly above
    the window in z-order, so it never covers anything that covers the window."""

    def __init__(self, window: tk.Misc) -> None:
        import ctypes
        from ctypes import wintypes

        self.ok = False
        self.ct, self.wt = ctypes, wintypes
        u, g = ctypes.windll.user32, ctypes.windll.gdi32
        self.u, self.g = u, g
        vp = ctypes.c_void_p
        u.GetDC.restype, u.GetDC.argtypes = vp, [vp]
        u.ReleaseDC.argtypes = [vp, vp]
        g.CreateCompatibleDC.restype, g.CreateCompatibleDC.argtypes = vp, [vp]
        g.CreateCompatibleBitmap.restype, g.CreateCompatibleBitmap.argtypes = vp, [vp, ctypes.c_int, ctypes.c_int]
        g.SelectObject.restype, g.SelectObject.argtypes = vp, [vp, vp]
        g.BitBlt.argtypes = [
            vp,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            vp,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.DWORD,
        ]
        g.DeleteObject.argtypes = [vp]
        g.DeleteDC.argtypes = [vp]
        u.CreateWindowExW.restype = vp
        u.CreateWindowExW.argtypes = (
            [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD] + [ctypes.c_int] * 4 + [vp, vp, vp, vp]
        )
        u.DestroyWindow.argtypes = [vp]
        u.GetWindowRect.argtypes = [vp, ctypes.POINTER(wintypes.RECT)]
        u.GetWindow.restype, u.GetWindow.argtypes = vp, [vp, wintypes.UINT]
        u.GetAncestor.restype, u.GetAncestor.argtypes = vp, [vp, wintypes.UINT]
        u.SetWindowPos.argtypes = [vp, vp, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        u.UpdateLayeredWindow.argtypes = [vp, vp, vp, vp, vp, vp, wintypes.DWORD, vp, wintypes.DWORD]
        self.hwnd = self.mem = None
        self.old_ctx = None
        if not scale.aware():
            # Tk's windows and this curtain must use the same pixels as the screen picture. A process that sees the
            # screen's real pixels (scale.screen_aware) already does; one that does not switches this thread for a
            # moment, as before.
            try:
                self.old_ctx = u.SetThreadDpiAwarenessContext(vp(-4))  # per-monitor aware: real pixels
            except (AttributeError, OSError):
                self.old_ctx = None
        try:
            self._show(window)
        except Exception:
            self.release()  # never leave a picture standing over the panel
            raise
        finally:
            if self.old_ctx:
                u.SetThreadDpiAwarenessContext(self.old_ctx)
        if self.ok:
            # a safety net: the curtain goes after 400 ms even if the change never finishes
            # (a nested event loop, an error that skips the normal path)
            window.after(400, self.release)

    def _show(self, window: tk.Misc) -> None:
        ctypes, wintypes, u, g, vp = self.ct, self.wt, self.u, self.g, self.ct.c_void_p
        frame = u.GetAncestor(vp(window.winfo_id()), 2)  # GA_ROOT: the window Windows manages
        r = wintypes.RECT()
        u.GetWindowRect(frame, ctypes.byref(r))
        sh = u.GetSystemMetrics(1)
        # the window's column, top to bottom of the screen: its new size is not known yet
        # (it keeps its bottom edge and grows upward, or starts at the top of the screen)
        x, y, w, h = r.left, 0, r.right - r.left, sh
        if w <= 0 or h <= 0:
            return
        self.frame = frame
        screen = u.GetDC(None)
        self.mem = g.CreateCompatibleDC(screen)
        self.bmp = g.CreateCompatibleBitmap(screen, w, h)
        self.old = g.SelectObject(self.mem, self.bmp)
        g.BitBlt(self.mem, 0, 0, w, h, screen, x, y, 0x00CC0020 | 0x40000000)  # SRCCOPY | CAPTUREBLT
        u.ReleaseDC(None, screen)
        # WS_POPUP; WS_EX_LAYERED | TRANSPARENT | TOOLWINDOW | NOACTIVATE
        self.hwnd = u.CreateWindowExW(
            0x00080000 | 0x00000020 | 0x00000080 | 0x08000000,
            "Static",
            "Roodini curtain",
            0x80000000,
            x,
            y,
            w,
            h,
            None,
            None,
            None,
            None,
        )
        if not self.hwnd:
            self.release()
            return
        pos, size, src = wintypes.POINT(x, y), wintypes.SIZE(w, h), wintypes.POINT(0, 0)
        shown = u.UpdateLayeredWindow(
            self.hwnd, None, ctypes.byref(pos), ctypes.byref(size), self.mem, ctypes.byref(src), 0, None, 0x00000004
        )  # ULW_OPAQUE
        above = u.GetWindow(frame, 3)  # GW_HWNDPREV: the window right above the panel
        # just above the panel: SWP_NOMOVE | NOSIZE | NOACTIVATE | SHOWWINDOW
        u.SetWindowPos(self.hwnd, above or vp(0), 0, 0, 0, 0, 0x0002 | 0x0001 | 0x0010 | 0x0040)
        if above:
            u.SetWindowPos(self.hwnd, above, 0, 0, 0, 0, 0x0002 | 0x0001 | 0x0010)
        self.ok = bool(shown)
        if not self.ok:
            self.release()

    def release(self) -> None:
        """Take the curtain away (again is harmless)."""
        u, g = self.u, self.g
        if getattr(self, "hwnd", None):
            hwnd, self.hwnd = self.hwnd, None
            try:
                self.ct.windll.dwmapi.DwmFlush()  # the repainted window has been composed once
            except OSError:
                pass
            u.DestroyWindow(hwnd)
        if getattr(self, "mem", None):
            g.SelectObject(self.mem, self.old)
            g.DeleteObject(self.bmp)
            g.DeleteDC(self.mem)
            self.mem = None


@contextlib.contextmanager
def frozen(window: tk.Misc):
    """Change a window's contents and size as one visible step (Windows).

    Every Tk widget is a child window on Windows and repaints on its own, and a resize
    first shows the window's old pixels moved, or black where it grew. So a switch showed
    several partial states. A curtain (a still picture of what is on screen there) is put
    just above the window; drawing is suspended on Tk's own window (WM_SETREDRAW, always
    turned back on) while the contents and size change, so the layout pass is quick; then
    the whole window is repainted in one pass under the curtain, and the curtain goes once
    the new picture has been composed: one visible change. Without a curtain (it could
    not be made) the suspended drawing alone still keeps most partial states out of
    sight. The toplevel's frame is never touched: Tk reads its visibility as the window's
    state. Elsewhere this only runs the body."""
    global _frozen_depth
    if sys.platform != "win32" or _frozen_depth or not window.winfo_viewable():
        _frozen_depth += 1
        try:
            yield
        finally:
            _frozen_depth -= 1
        return
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.RedrawWindow.argtypes = [wintypes.HWND, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _frozen_depth += 1
    curtain = None
    try:
        curtain = _Curtain(window)
    except Exception:  # noqa: BLE001 - without it, suspended drawing alone
        curtain = None
    inner = window.winfo_id()  # Tk's toplevel window, inside the frame Windows manages
    suspended = bool(inner) and bool(user32.IsWindowVisible(inner))
    if suspended:
        user32.SendMessageW(inner, 0x000B, 0, 0)  # WM_SETREDRAW off
    try:
        yield
        window.update_idletasks()  # layout and the new geometry
    finally:
        _frozen_depth -= 1
        if suspended:
            user32.SendMessageW(inner, 0x000B, 1, 0)  # WM_SETREDRAW on (always)
            # RDW_INVALIDATE | RDW_ERASE | RDW_ALLCHILDREN | RDW_UPDATENOW
            user32.RedrawWindow(inner, None, None, 0x0001 | 0x0004 | 0x0080 | 0x0100)
        try:
            window.update()  # Tk repaints every widget now, before the curtain goes
        except tk.TclError:
            pass
        if curtain is not None:
            curtain.release()


def own_tag_name(window: tk.Misc) -> str:
    return f"RoodiniTop{id(window)}"


def own_tag(window: tk.Misc) -> tk.Misc:
    """Give a toplevel a bind tag of its own (first in its bindtags), so a <Map> or <Configure>
    binding fires for the window itself only: a binding on the toplevel's name would run for
    every widget inside it (each is tagged with its toplevel), dozens of times per view switch."""
    tag = own_tag_name(window)
    tags = window.bindtags()
    if tag not in tags:
        window.bindtags((tag, *tags))
    return window


def drag_handle(widgets: Sequence[tk.Misc], window: tk.Wm, on_moved: Callable[[], Any] | None = None) -> None:
    """Dragging any of ``widgets`` moves ``window`` (the header of a window without a title bar)."""
    grab: dict[str, int] = {}

    def press(event) -> None:
        grab.update(x=event.x_root, y=event.y_root, wx=window.winfo_x(), wy=window.winfo_y())

    def motion(event) -> None:
        if grab:
            window.geometry(f"+{grab['wx'] + event.x_root - grab['x']}+{grab['wy'] + event.y_root - grab['y']}")

    def release(_event) -> None:
        if grab and on_moved:
            on_moved()
        grab.clear()

    for w in widgets:
        w.bind("<ButtonPress-1>", press, add="+")
        w.bind("<B1-Motion>", motion, add="+")
        w.bind("<ButtonRelease-1>", release, add="+")


# ---- message boxes -------------------------------------------------------------------------------


class Dialog(tk.Toplevel):
    """Roodini's own message box: its header (icon, name, close), an icon and the text, and
    buttons on the right (the last is the default, in the accent colour)."""

    WIDTH = 380

    def __init__(
        self,
        master: tk.Misc,
        message: str,
        buttons: Sequence[str] = ("OK",),
        kind: str = "info",
        title: str = "Roodini",
    ) -> None:
        super().__init__(master, bg=LINE)
        self.withdraw()
        self.title(title)
        self.result: str | None = None
        f = fonts(self)
        make_borderless(self)
        try:
            self.attributes("-topmost", True)
        except tk.TclError:
            pass
        try:
            self.iconphoto(False, photo(app_icon_image(32)))
        except tk.TclError:
            pass
        px, inside = scale.px, scale.px(self.WIDTH) - 2  # as large as the toolbars are on this screen
        box = frame(self)  # inside a 1 px LINE border
        box.pack(padx=1, pady=1)
        head = frame(box)
        head.pack(fill="x")
        head.configure(height=px(40), width=inside)
        head.pack_propagate(False)
        logo = tk.Label(head, image=app_icon(px(16), BG), bg=BG, bd=0, highlightthickness=0)
        logo.pack(side="left", padx=(px(16), 0))
        name = text(head, title, f.bold)
        name.pack(side="left", padx=(px(10), 0))
        IconButton(head, "close", lambda: self._done(None)).pack(side="right", padx=(0, px(6)))
        drag_handle((head, logo, name), self)
        divider(box).pack(fill="x")
        body = frame(box)
        body.pack(fill="x", padx=px(16), pady=px(16))
        color = {"warn": WARN, "error": BAD}.get(kind, ACCENT)
        mark = tk.Label(body, image=icon({"ask": "warn"}.get(kind, kind), color, px(20), BG), bg=BG, bd=0)
        mark.pack(side="left", anchor="n", pady=(1, 0))
        paras = frame(body)
        paras.pack(side="left", fill="x", padx=(px(12), 0))
        for i, para in enumerate(p for p in message.split("\n\n") if p.strip()):
            text(paras, para.strip(), f.body, wrap=inside - 2 * px(32)).pack(anchor="w", pady=(px(10) if i else 0, 0))
        row = frame(box)
        row.pack(fill="x", padx=px(16), pady=(0, px(16)))
        self.buttons: dict[str, Button] = {}
        for label in reversed(buttons):
            kind_ = "accent" if label == buttons[-1] else "secondary"
            b = Button(row, label, lambda v=label: self._done(v), kind_, width=px(96), height=px(32))
            b.pack(side="right", padx=(0, px(8)) if label != buttons[-1] else 0)
            self.buttons[label] = b
        self.protocol("WM_DELETE_WINDOW", lambda: self._done(None))
        self.bind("<Return>", lambda _e: self._done(buttons[-1]))
        self.bind("<KP_Enter>", lambda _e: self._done(buttons[-1]))
        self.bind("<Escape>", lambda _e: self._done(None))
        self._place(master)

    def _place(self, master: tk.Misc) -> None:
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        try:
            viewable = master.winfo_viewable()
        except tk.TclError:
            viewable = False
        if viewable:
            x = master.winfo_rootx() + (master.winfo_width() - w) // 2
            y = master.winfo_rooty() + (master.winfo_height() - h) // 3
        else:
            x = (self.winfo_screenwidth() - w) // 2
            y = (self.winfo_screenheight() - h) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def _done(self, value: str | None) -> None:
        self.result = value
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()

    def show(self) -> str | None:
        self.deiconify()
        self.lift()
        try:
            self.focus_force()
            self.grab_set()
        except tk.TclError:
            pass
        self.wait_window()
        return self.result


def message(master: tk.Misc, text_: str, kind: str = "info") -> None:
    """A Roodini message with OK."""
    Dialog(master, text_, ("OK",), kind).show()


def ask(master: tk.Misc, text_: str, ok: str = "OK", kind: str = "warn") -> bool:
    """A Roodini question with Cancel and ``ok``; True for ``ok``."""
    return Dialog(master, text_, ("Cancel", ok), kind).show() == ok
