# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Select's pick arrow on the picture itself.

While the Refine card picks (its tool is the dot or the box) and PhotoCraft reports where the picture sits in its window
(``menu.view_of``), Roodini lays two windows of its own over PhotoCraft's canvas: one that takes the clicks and boxes,
nearly invisible, and one that shows where they landed. A click or a box goes to the Refine card as if it were made in
its preview (``canvas_select._Refiner.pick_on_picture``), at the artist's zoom. Nothing is ever clicked in PhotoCraft:
these windows only take Roodini's own pointer events, and they go as soon as the arrow is off, the card closes, a
PhotoCraft dialog opens, Roodini is hidden or the view cannot be told. Without the view, the preview in the card stays
the only place to pick, as before; it stays either way.

A picture pixel ``p`` is at ``m + (p - c) * zoom / ppp`` window points (``canvas_layout.spot_fractions``), ``m`` the
canvas rectangle's middle and ``c`` the view's centre. Window points become screen pixels by their share of PhotoCraft's
window (``view['window']``) laid over its client area on screen (``tether.Tether.client_rect``), so the screen's scale
never enters. Only where the Canvas bar is tied to PhotoCraft's window (Windows)."""

from __future__ import annotations

import math
import sys
import tkinter as tk

from . import scale, ui
from .canvas_select import FINDING_WAIT as WAIT

ALPHA = 0.01  # the catching window: invisible, yet Windows still sends it the clicks (0 would let them through)
KEY = "#010101"  # see-through and click-through, as at the toolbars' corners (canvas_strip)
SHADE = "#1d2a30"  # the catching window's colour, at ALPHA
DRAG = 4  # a press that moves this many design pixels draws a box (canvas_strip.moved)
RULER = 18  # points: PhotoCraft's rulers, over the canvas it reports, along its left and its top edge
OUTSIDE = "That was outside the picture. Click on the picture itself."
MINT, WARN, DARK = "#8af1dd", ui.WARN, "#102b2b"


def _rect(value):
    """(left, top, right, bottom) as floats when ``value`` is four finite numbers enclosing an area, else None."""
    if (isinstance(value, (list, tuple)) and len(value) == 4
            and all(type(v) in (int, float) and math.isfinite(v) for v in value)
            and value[2] > value[0] and value[3] > value[1]):
        return tuple(float(v) for v in value)
    return None


def inner(view):
    """The canvas of the watcher's ``view`` less the strips of PhotoCraft's rulers while they show: the picture is
    centred in what they leave, and a press on them is not on the picture."""
    left, top, right, bottom = view["canvas"]
    strip = RULER if view.get("rulers") is True else 0
    return [left + strip, top + strip, right, bottom]


def _frame(view):
    """(canvas rectangle in window points, window width and height in points, zoom, centre x, centre y, pixels per
    point) from the watcher's ``view``, or None when any of it is missing or not usable."""
    try:
        canvas = _rect(inner(view))
        width, height = (float(n) for n in view["window"])
        zoom, ppp = float(view["zoom"]), float(view["ppp"])
        cx, cy = (float(n) for n in view["center"])
    except (KeyError, TypeError, ValueError):
        return None
    numbers = (width, height, zoom, ppp, cx, cy)
    if canvas is None or not all(math.isfinite(n) for n in numbers) or min(width, height, zoom, ppp) <= 0:
        return None
    return canvas, width, height, zoom, cx, cy, ppp


def _size(size):
    try:
        width, height = (float(n) for n in size)
    except (TypeError, ValueError):
        return None
    return (width, height) if width > 0 and height > 0 else None


def canvas_on_screen(view, window):
    """PhotoCraft's canvas (left, top, right, bottom) in screen pixels, for its window's client area at ``window``;
    None when that cannot be told."""
    frame, win = _frame(view), _rect(window)
    if frame is None or win is None:
        return None
    (left, top, right, bottom), width, height = frame[0], frame[1], frame[2]
    sx, sy = (win[2] - win[0]) / width, (win[3] - win[1]) / height
    box = (round(win[0] + left * sx), round(win[1] + top * sy), round(win[0] + right * sx), round(win[1] + bottom * sy))
    return box if box[2] > box[0] and box[3] > box[1] else None


def holes(view, window):
    """What PhotoCraft shows over its own canvas and keeps clickable (its floating task bar), in screen pixels."""
    frame, win = _frame(view), _rect(window)
    if frame is None or win is None:
        return []
    width, height = frame[1], frame[2]
    sx, sy = (win[2] - win[0]) / width, (win[3] - win[1]) / height
    found = []
    for hole in view.get("holes") or ():
        r = _rect(hole)
        if r is not None:
            found.append((round(win[0] + r[0] * sx), round(win[1] + r[1] * sy),
                          round(win[0] + r[2] * sx), round(win[1] + r[3] * sy)))
    return found


def to_picture(view, window, size, point):
    """The picture position under the screen ``point``, as fractions of the picture's width and height (not cut to
    the picture), or None when the view cannot be told."""
    frame, win, size = _frame(view), _rect(window), _size(size)
    if frame is None or win is None or size is None:
        return None
    (left, top, right, bottom), width, height, zoom, cx, cy, ppp = frame
    px = (point[0] - win[0]) / (win[2] - win[0]) * width
    py = (point[1] - win[1]) / (win[3] - win[1]) * height
    x = cx + (px - (left + right) / 2) * ppp / zoom
    y = cy + (py - (top + bottom) / 2) * ppp / zoom
    return x / size[0], y / size[1]


def to_screen(view, window, size, fraction):
    """The screen point of a position on the picture given as fractions (``to_picture`` the other way)."""
    frame, win, size = _frame(view), _rect(window), _size(size)
    if frame is None or win is None or size is None:
        return None
    (left, top, right, bottom), width, height, zoom, cx, cy, ppp = frame
    px = (left + right) / 2 + (fraction[0] * size[0] - cx) * zoom / ppp
    py = (top + bottom) / 2 + (fraction[1] * size[1] - cy) * zoom / ppp
    return win[0] + px / width * (win[2] - win[0]), win[1] + py / height * (win[3] - win[1])


def target(view, window, size, start, end):
    """What a press at ``start`` released at ``end`` (screen pixels) picks: ("click", (x, y)) or ("box", (left, top,
    right, bottom)) in fractions of the picture, as the Refine card's preview gives them. None when it missed the
    picture: a click beside it, or a box with no part of the picture in it."""
    first = to_picture(view, window, size, start)
    if first is None:
        return None
    if max(abs(start[0] - end[0]), abs(start[1] - end[1])) < scale.px(DRAG):
        return ("click", first) if 0 <= first[0] < 1 and 0 <= first[1] < 1 else None
    last = to_picture(view, window, size, end)
    x1, x2 = sorted(min(1.0, max(0.0, v)) for v in (first[0], last[0]))
    y1, y2 = sorted(min(1.0, max(0.0, v)) for v in (first[1], last[1]))
    width, height = _size(size)
    if (x2 - x1) * width < 1 or (y2 - y1) * height < 1:
        return None  # nothing of the picture, or less than a pixel of it, is inside
    return "box", (x1, y1, x2, y2)


def photocraft_on_screen(bar):
    """PhotoCraft's client area on screen while the Canvas bar is tied to its window, else None. Where the client area
    cannot be read, the whole window (as the results card's spot uses it)."""
    if not getattr(bar, "tied", False):
        return None
    tether = getattr(bar, "tether", None)
    client = getattr(tether, "client_rect", None)
    try:
        rect = _rect(client()) if callable(client) else None
        if rect is None and tether is not None:
            rect = _rect(tether.rect())
    except (OSError, TypeError, ValueError, AttributeError):
        return None
    return tuple(round(v) for v in rect) if rect is not None else None


def ready(ws, pc):
    """(the Refine card's panel, the view) while the picture itself may take picks, else None: the card is open with
    the dot or the box, its preview is read and current (or its own pick runs), and PhotoCraft shows that picture with
    no dialog open, in a view Roodini can follow."""
    bar = ws.bar
    if not getattr(ws, "active", False) or getattr(bar, "gui_hidden", False) or getattr(bar, "canvas_waiting", False):
        return None
    if not getattr(bar, "tied", False) or sys.platform != "win32":
        return None
    panel = getattr(ws, "_refiner", None)
    if panel is None or getattr(panel.card, "closed", False) or panel.tool not in ("click", "box"):
        return None
    if (panel.source is None or panel.saving or panel.leaving or panel.outdated
            or (panel.loading and not panel.following)):
        return None
    if not pc.get("connected") or pc.get("waiting") or getattr(bar.service, "layers", None):
        return None
    if not panel.picking and panel.key != pc.get("documentKey"):
        return None
    view, doc = pc.get("view"), pc.get("document") or {}
    if not isinstance(view, dict) or view.get("dialog"):
        return None
    if list(view.get("document") or []) != [doc.get("index"), doc.get("name")]:
        return None
    return panel, view


class PicturePicker:
    """The two windows over PhotoCraft's canvas while the picture itself takes picks (``ready``)."""

    def __init__(self, ws):
        self.ws, self.bar = ws, ws.bar
        root = ws.bar.root
        self.catcher, self.catch_cv = self._window(root, "Roodini · Pick on the picture", SHADE)
        self.marker, self.mark_cv = self._window(root, "Roodini · Where you picked", KEY)
        if sys.platform == "win32":
            for window in (self.catcher, self.marker):
                try:
                    window.attributes("-transparentcolor", KEY)
                except tk.TclError:
                    pass  # no holes: PhotoCraft's task bar is covered while the arrow is on
            try:
                self.catcher.attributes("-alpha", ALPHA)
            except tk.TclError:
                pass
        self.shown = False
        self.box = self.window = self.view = self.size = self.panel = None
        self.press = self.drag = self.stray = None
        self.attached = 0
        self._drawn = None

    def _window(self, root, title, colour):
        window = tk.Toplevel(root, bg=colour)
        window.withdraw()
        window.title(title)
        ui.make_borderless(window, keyboard=False)
        canvas = tk.Canvas(window, bg=colour, bd=0, highlightthickness=0, cursor="crosshair", takefocus=1)
        canvas.pack(fill="both", expand=True)
        canvas.bind("<ButtonPress-1>", self._down)
        canvas.bind("<B1-Motion>", self._move)
        canvas.bind("<ButtonRelease-1>", self._up)
        canvas.bind("<Escape>", self._escape)
        canvas.bind("<MouseWheel>", lambda _event: "break")  # never handed on to PhotoCraft
        return window, canvas

    # showing --------------------------------------------------------------------------------------------------

    def update(self):
        """Show the windows over the canvas, or take them away, for what PhotoCraft and the Refine card show now."""
        pc = self.bar.watcher.snapshot()
        found = ready(self.ws, pc)
        window = photocraft_on_screen(self.bar) if found else None
        box = canvas_on_screen(found[1], window) if window else None
        if box is None:
            self.hide()
            return False
        doc = pc.get("document") or {}
        panel, self.view, self.window = found[0], found[1], window
        self.size = (doc.get("width") or 0, doc.get("height") or 0)
        if panel is not self.panel:
            self._tell(False)
            self.panel = panel
            self.stray = None
        if box != self.box:
            self.box = box
            geometry = f"{box[2] - box[0]}x{box[3] - box[1]}+{box[0]}+{box[1]}"
            for window_ in (self.catcher, self.marker):
                window_.geometry(geometry)
            for canvas in (self.catch_cv, self.mark_cv):
                canvas.configure(width=box[2] - box[0], height=box[3] - box[1])
        self.catch_cv.delete("hole")
        for left, top, right, bottom in holes(self.view, self.window):
            self.catch_cv.create_rectangle(left - box[0], top - box[1], right - box[0], bottom - box[1],
                                           fill=KEY, outline=KEY, tags="hole")
        if not self.shown and not self._show():
            self.hide()
            return False
        self._tell(True)
        self.draw()
        return True

    def _show(self):
        """Tie both windows to PhotoCraft's, put them on, and Roodini's toolbars and cards back above them."""
        tether = self.bar.tether
        if self.attached != tether.hwnd:
            if not (tether.attach(self.catcher) and tether.attach(self.marker)):
                return False  # never a window over every program
            self.attached = tether.hwnd
            for window in (self.catcher, self.marker):
                window.attributes("-topmost", False)
        for window in (self.catcher, self.marker):
            window.deiconify()
            window.lift()
        self.shown = True
        self._drawn = None
        self._lift_ours()
        return True

    def _lift_ours(self):
        """Roodini's toolbars and cards above the two windows. Windows raises a window it activates, and a click on
        the catching window activates it (live, round 3): without this its next click would land under it."""
        for strip in (getattr(self.ws, "strips", None) or {}).values():
            if getattr(strip, "point", None) is not None:
                strip.window.lift()
        for name in ("main", "side", "toast", "said"):
            card = getattr(self.ws, name, None)
            if card is not None and not getattr(card, "closed", False) and getattr(card, "point", None) is not None:
                card.window.lift()

    def hide(self):
        if self.shown:
            for window in (self.catcher, self.marker):
                window.withdraw()
        self.shown = False
        self.box = None
        self.press = self.drag = self.stray = None
        self._drawn = None
        self._tell(False)
        self.panel = None

    def destroy(self):
        self.hide()
        for window in (self.catcher, self.marker):
            try:
                window.destroy()
            except tk.TclError:
                pass

    def _tell(self, on):
        """Let the Refine card's hint say that the picture takes picks too."""
        panel = self.panel
        if panel is None or getattr(panel, "on_canvas", False) == on:
            return
        panel.on_canvas = on
        try:
            if panel.preview.winfo_exists() and panel.source is not None:
                panel._controls()
        except tk.TclError:
            pass

    def draw(self):
        """Where the pick landed: the card's dot or box (orange after a miss), a box being drawn, or a click beside
        the picture."""
        if not self.shown or self.box is None:
            return
        panel = self.panel
        mark = None
        if self.drag is not None:
            mark = ("box", self.drag, MINT)
        elif self.stray is not None:
            mark = ("dot", self.stray, WARN)
        elif panel is not None and panel.target:
            colour = WARN if panel.note else MINT
            t = panel.target
            if len(t) == 2:
                spot = to_screen(self.view, self.window, self.size, t)
                mark = None if spot is None else ("dot", spot, colour)
            else:
                a = to_screen(self.view, self.window, self.size, t[:2])
                b = to_screen(self.view, self.window, self.size, t[2:])
                mark = None if a is None or b is None else ("box", (*a, *b), colour)
        key = (self.box, mark)
        if key == self._drawn:
            return
        self._drawn = key
        cv = self.mark_cv
        cv.delete("all")
        if mark is None:
            return
        kind, where, colour = mark
        x0, y0 = self.box[0], self.box[1]
        if kind == "dot":
            x, y = where[0] - x0, where[1] - y0
            r = scale.px(7)
            cv.create_oval(x - r, y - r, x + r, y + r, fill=colour, outline=DARK, width=scale.px(2))
        else:
            left, top, right, bottom = where[0] - x0, where[1] - y0, where[2] - x0, where[3] - y0
            edge = scale.px(1)
            cv.create_rectangle(left - edge, top - edge, right + edge, bottom + edge, outline=DARK, width=scale.px(4))
            cv.create_rectangle(left, top, right, bottom, outline=colour, width=scale.px(2))

    # the artist's pointer -------------------------------------------------------------------------------------

    def _down(self, event):
        panel = self.panel
        if not self.shown or panel is None:
            return "break"
        try:
            event.widget.focus_set()  # Esc goes to the card, as in its preview
        except tk.TclError:
            pass
        if panel.picking:
            self.press = None
            self.ws.notice(WAIT)
            return "break"
        self.press, self.drag, self.stray = (event.x_root, event.y_root), None, None
        return "break"

    def _move(self, event):
        start = self.press
        if start is None:
            return "break"
        end = event.x_root, event.y_root
        if self.drag is not None or max(abs(start[0] - end[0]), abs(start[1] - end[1])) >= scale.px(DRAG):
            self.drag = (min(start[0], end[0]), min(start[1], end[1]), max(start[0], end[0]), max(start[1], end[1]))
            self.draw()
        return "break"

    def _up(self, event):
        start, self.press, self.drag = self.press, None, None
        if self.shown:
            self._lift_ours()  # the press raised the catching window above them
        if start is None or not self.shown:
            return "break"
        end = event.x_root, event.y_root
        pc = self.bar.watcher.snapshot()
        found = ready(self.ws, pc)
        if found is None or found[0] is not self.panel:
            self.update()  # the arrow went off meanwhile: nothing is picked
            return "break"
        doc = pc.get("document") or {}
        self.view, self.size = found[1], (doc.get("width") or 0, doc.get("height") or 0)
        hit = target(self.view, self.window, self.size, start, end)
        if hit is None:
            self.stray = end
            self.panel.missed_on_picture(OUTSIDE)
        else:
            self.panel.pick_on_picture(*hit)
        self.draw()
        return "break"

    def _escape(self, event):
        panel = self.panel
        if panel is not None:
            self.stray = None
            panel._escape_panel(event)  # takes the dot or box back, or closes the card (the arrow goes off)
            self.update()
        return "break"
