# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The six movable surfaces of the Canvas bar. The image stays in PhotoCraft."""

from __future__ import annotations

import sys
import time
import tkinter as tk
from dataclasses import dataclass
from tkinter import font as tkfont
from types import SimpleNamespace

from . import ui
from .tips import CONTROLS, NO_SELECTION, TOGGLE_KEYS

# An unsteady hand: a press on a control still clicks it when the pointer is released
# this many pixels outside it, and a control that just took another's place under the
# pointer ignores presses for this many seconds.
SLACK = 8
SETTLE = 0.5
SIZES = {
    "operations": (560, 54), "engine": (234, 48), "remove": (622, 116),
    "selection": (192, 36), "document": (246, 40), "tools": (190, 40),
}
# The compact Remove bar has two rows. Before a run that may be paid it gets a third for the line the full bar shows
# beside its shadow switch: who may get the picture.
COMPACT_REMOVE, COMPACT_PAID = (401, 102), (401, 126)
# For a picture of several layers the Remove bar gets one more row, the layer choice (layer_scope): this much taller,
# full and compact.
SCOPE_ROW = (40, 38)
BG, LINE, FACE, HOVER = "#152127", "#49575f", "#2b3942", "#384952"
TEXT, DIM, MINT, DARK = "#f3f7f9", "#c1cdd3", "#8af1dd", "#102b2b"
DISABLED = "#8b9aa1"
PAID = "#ffbd86"  # a line before a run that may be paid, on the toolbars and the cards (canvas_cloud.PAID)
WARN = "#ffbd73"  # a computer that does not answer, or no engine yet
# Icons are in the same 24-unit coordinate system as the rest of the companion.
for _name, _path in {
    "create": "M4 6H12 M4 18H20 V12 M4 6V18 M4 16L9 11L13 15L15 13L20 18 M18 2V10 M14 6H22",
    "pencil": "M3 21L5 15L17 3L21 7L9 19Z M14 6L18 10",
    "erase": "M11 20H7L2 15L14 3L22 11L13 20H21 M7 10L15 18",
    "brush": "M9 14L17 4C21 0 24 4 20 8L11 16 M9 14C4 12 6 18 2 19C9 23 14 17 9 14Z",
    "wand": "M3 18L15 6L18 9L6 21Z M12 9L15 12 M6 3V9 M3 6H9 M20 14V20 M17 17H23 M18 1V4",
    "sliders": "M3 7H7 M12 7H21 M3 17H13 M18 17H21 M7 7A2.5 2.5 0 1 0 12 7A2.5 2.5 0 1 0 7 7 "
               "M13 17A2.5 2.5 0 1 0 18 17A2.5 2.5 0 1 0 13 17",
    "undo": "M8 4L3 9L8 14 M3 9H15C23 9 23 20 15 20H10",
    "redo": "M16 4L21 9L16 14 M21 9H9C1 9 1 20 9 20H14",
    "eye": "M2 12C7 2 17 2 22 12C17 22 7 22 2 12Z M9 12A3 3 0 1 0 15 12A3 3 0 1 0 9 12",
    "full": "M3 9V3H9 M15 3H21V9 M21 15V21H15 M9 21H3V15",
}.items():
    ui.ICONS.setdefault("canvas-" + _name, [("path", _path)])
# What a button does. One icon can stand for different things, so the words tell them apart.
LAYOUT_TIP = "Toolbar placement: dock the toolbar, switch the compact layout or restore the default positions."
SCREEN_TIP = "Switch PhotoCraft to its next screen mode, such as full screen."
BRUSH_TIPS = {"add": "Selection Brush: paint in PhotoCraft to add to the selection.",
              "subtract": "Selection Brush: paint in PhotoCraft to take away from the selection."}


@dataclass(frozen=True)
class Display:
    document: str
    selection: str
    source: str
    status: str
    method: str
    explanation: str
    count: str
    grow: int
    cast: bool
    editable: bool
    can_remove: bool
    can_grow: bool
    busy: bool
    mode: str = "remove"
    locked: bool = False
    reason: str = ""  # why the tools cannot act now, or ""
    remove_reason: str = ""  # why Remove is switched off, or ""
    paid: bool = False  # ``count`` is the line before a removal that may be paid
    engine_state: str = ""  # engine_link's state of the tool's computer; ``status`` holds its words
    engine_tip: str = ""  # the Computer bar's tooltip
    scope: str = ""  # the layer choice's button ("Photo and below", "Whole picture"); "" when there is no choice
    scope_tip: str = ""
    scope_line: str = ""  # what the result covers and what stays on top, or why the chosen layer cannot be used
    scope_warn: bool = False  # the line in the cards' amber
    viewable: bool = False  # Fit, zoom, the eye and screen mode can act (also while results wait)
    outline_hidden: bool = False  # OpenFill hid the selection outline while results wait (uncover)


# The eye's tip while OpenFill hides the selection outline for the results.
EDGES_HIDDEN_TIP = "Show the selection outline again. OpenFill hides it while you choose a result."


def moved(start, current):
    return max(abs(a - b) for a, b in zip(start, current, strict=True)) >= 4


def near(bounds, point, slack=SLACK):
    """Whether ``point`` lies in ``bounds`` (x, y, width, height) or within ``slack`` pixels of it."""
    x, y, w, h = bounds
    return x - slack <= point[0] < x + w + slack and y - slack <= point[1] < y + h + slack


class Strip:
    """One owned window. Its background and dots drag it; a press on a control never does."""

    def __init__(self, owner, name):
        self.owner, self.name = owner, name
        self.width, self.height = SIZES[name]
        self.window = w = tk.Toplevel(owner.bar.root, bg=BG)
        w.withdraw()
        w.title("OpenFill · " + name.title())
        if isinstance(getattr(owner.bar, "mac_menu", None), tk.Menu):
            w.configure(menu=owner.bar.mac_menu)
        w.resizable(False, False)
        ui.make_borderless(w, keyboard=False)
        w.protocol("WM_DELETE_WINDOW", owner.fold)
        self.outside = BG
        if sys.platform == "win32":
            # A color key only at the four rounded corners. No canvas-sized overlay.
            try:
                w.attributes("-transparentcolor", "#010101")
                self.outside = "#010101"
            except tk.TclError:
                pass
        self.cv = c = tk.Canvas(w, bg=self.outside, bd=0, highlightthickness=0, takefocus=1,
                                width=self.width, height=self.height)
        c.pack()
        self.hits = []
        self.hover = self.press = self.state = None
        self.dragged = False
        self.images = []
        f = owner.bar.fonts
        self.normal, self.bold, self.tiny = f.body, f.bold, f.tiny
        self.brand = tkfont.Font(root=w, family=f.family, size=-16, weight="bold")
        self._attached = 0
        self.point = None
        self.settle_until = 0.0  # a bar on its way out ignores presses until then
        c.bind("<Motion>", self._move)
        c.bind("<Leave>", lambda _: self._hover(None))
        c.bind("<ButtonPress-1>", self._down)
        c.bind("<B1-Motion>", self._drag)
        c.bind("<ButtonRelease-1>", self._up)
        c.bind("<<ContextMenu>>", lambda e: None if self.settling() else owner.context_menu(name, c, e))
        c.bind("<Escape>", lambda _: owner.escape())
        ui.tip(c, self._tip)

    def settling(self):
        return time.monotonic() < self.settle_until

    def attach(self):
        tether = self.owner.bar.tether
        if self.owner.bar.tied and self._attached != tether.hwnd:
            if not tether.attach(self.window):
                raise RuntimeError("PhotoCraft window is unavailable")
            self._attached = tether.hwnd
            self.window.attributes("-topmost", False)
        elif not self.owner.bar.tied:
            self.window.attributes("-topmost", True)

    def place(self, xy):
        if self.point != xy:
            self.point = xy
            self.window.geometry(f"{self.width}x{self.height}+{xy[0]}+{xy[1]}")

    def resize(self, size):
        if size != (self.width, self.height):
            self.width, self.height = size
            self.cv.configure(width=self.width, height=self.height)
            self.state = self.point = None

    def hide(self):
        self.press = self.hover = self.point = None
        self.state = None
        self.settle_until = 0.0
        self.window.withdraw()

    def _target(self, event):
        for x, y, w, h, action, _ in self.hits:
            if x <= event.x < x + w and y <= event.y < y + h:
                return action, (x, y, w, h)
        return None, None

    def _hit(self, event):
        for x, y, w, h, action, tip in self.hits:
            if x <= event.x < x + w and y <= event.y < y + h:
                return action, tip
        return None, ""

    def _tip(self, event):
        return self._hit(event)[1] or "Drag to position. Right-click to reset positions."

    def _hover(self, action):
        if self.hover != action:
            self.hover = action
            if self.state:
                self.draw(self.state, force=True)
        # A switched-off button keeps the plain pointer. A click on it only says why.
        self.cv.configure(cursor={None: "fleur", "explain": "arrow"}.get(action, "hand2"))

    def _move(self, event):
        if self.press is None:
            self._hover(self._hit(event)[0])

    def _down(self, event):
        if self.settling():
            return  # a second click meant for the control that was just here
        action, bounds = self._target(event)
        self.press = ((event.x_root, event.y_root), self.point, action, bounds, (event.x, event.y))
        self.dragged = False
        self.window.lift()

    def _drag(self, event):
        if not self.press:
            return
        (x, y), start, action = self.press[:3]
        if action and action != "explain":
            return  # a press on a control clicks it or nothing; it never moves the bar
        # A switched-off control only says why it is off, so a drag that starts on it may move the bar: while results
        # wait, nearly every tool is off and the bar would otherwise be hard to grab.
        now = event.x_root, event.y_root
        if self.dragged or moved((x, y), now):
            self.dragged = True
            self.cv.configure(cursor="fleur")
            self.owner.drag(self, (start[0] + now[0] - x, start[1] + now[1] - y))

    def _up(self, event):
        if not self.press:
            return
        self._drag(event)
        (x, y), _, action, bounds, (px, py) = self.press
        self.press = None
        self._hover(None)
        if self.dragged:
            self.owner.pin(self)
        elif action and near(bounds, (px + event.x_root - x, py + event.y_root - y)):
            # Released on the control or just beside it. Anchor any menu where it was pressed.
            self.owner.invoke(action, self, SimpleNamespace(x=px, y=py, x_root=event.x_root, y_root=event.y_root))

    def _image(self, x, y, image):
        self.images.append(image)
        self.cv.create_image(x, y, image=image, anchor="nw")

    def _label(self, x, y, value, color=TEXT, font=None):
        self.cv.create_text(x, y, anchor="w", text=value, fill=color, font=font or self.normal)

    def _spot(self, bounds, action, tip, enabled=True, reason=""):
        """A hit area. Switched off, it says why: on hover and as a notice when clicked."""
        if enabled:
            self.hits.append((*bounds, action, tip))
        else:
            self.hits.append((*bounds, "explain" if reason else None, reason or tip))

    def _button(self, bounds, action, tip, *, icon="", text="", tone="", arrow=False, enabled=True, reason=""):
        x, y, w, h = bounds
        self._spot(bounds, action, tip, enabled, reason)
        fill, ink = {
            "": (BG, DIM), "field": (FACE, TEXT), "active": ("#244a44", MINT), "go": (MINT, DARK),
        }[tone]
        if not enabled:
            fill, ink = (FACE if tone else BG), DISABLED
        elif self.hover == action:
            fill = "#b2f8e9" if tone == "go" else HOVER
        if fill != BG:
            self._image(x, y, ui.rrect(w, h, 8, fill, BG))
        font = self.bold if tone in ("active", "go") else self.normal
        iw = 18 if icon else 0
        gap = 7 if icon and text else 0
        text = ui.ellipsize(text, font, w - 12 - iw - gap - (22 if arrow else 0)) if text else ""
        start = x + 10 if arrow else x + (w - iw - gap - font.measure(text)) // 2
        if icon:
            self._image(start, y + (h - iw) // 2, ui.icon(icon, ink, iw, fill))
        if text:
            self._label(start + iw + gap, y + h // 2, text, ink, font)
        if arrow:
            self._image(x + w - 23, y + h // 2 - 7, ui.icon("chevron", ink, 14, fill))

    def draw(self, state, *, force=False):
        if self.state == state and not force:
            return
        self.state = state
        self.cv.delete("all")
        self.images.clear()
        self.hits.clear()
        radius = 18 if self.name == "selection" else 12
        self._image(0, 0, ui.rrect(self.width, self.height, radius, BG, self.outside, LINE))
        getattr(self, "_paint_" + self.name)(state)

    def _paint_operations(self, state):
        compact = self.width < 560
        self.hits.append((6, 6, 42, 42, "visibility", f"Hide OpenFill controls ({TOGGLE_KEYS})"))
        self._image(14, 13, ui.app_icon(28, BG))
        if not compact:
            self.hits.append((48, 6, 74, 42, "visibility", f"Hide OpenFill controls ({TOGGLE_KEYS})"))
            self._label(48, 27, "OpenFill", TEXT, self.brand)
            self.cv.create_line(123, 13, 123, 41, fill=LINE)
        active = "fill" if state.mode == "expand" else state.mode
        for i, (action, text, icon, x, width) in enumerate((
            ("generate", "Generate", "canvas-create", 131, 119), ("select", "Select", "selection", 251, 99),
            ("fill", "Edit", "canvas-pencil", 351, 86), ("remove", "Remove", "canvas-erase", 439, 112),
        )):
            if compact:
                x, width = 49 + i * 41, 39
            self._button((x, 8, width, 38), action, CONTROLS["mode." + action], icon=icon,
                         text="" if compact else text, tone="active" if action == active else "",
                         enabled=not state.locked, reason=state.reason)
        if compact:
            self._button((219, 8, 37, 38), "layout", LAYOUT_TIP, icon="canvas-full")

    def _paint_engine(self, state):
        # The tool's computer on two lines: its name, and what it is doing now in words, so the dot's colour is never
        # the only sign. A ring while it connects or starts, mint when it answers, orange when it does not.
        kind = state.engine_state
        waiting = kind in ("connecting", "starting")
        color = MINT if kind in ("ready", "cloud") else DIM if waiting else WARN
        if waiting:
            self._image(12, 20, ui.rrect(9, 9, 4.5, BG, BG, DIM))
        else:
            self._image(13, 20, ui.dot(color, BG, 8))
        x, y, w, h = 23, 6, 130, 36
        self._spot((x, y, w, h), "engine", state.engine_tip or state.source)
        if self.hover == "engine":
            self._image(x, y, ui.rrect(w, h, 8, HOVER, BG))
        fill = HOVER if self.hover == "engine" else BG
        self._label(x + 10, y + 11, ui.ellipsize(state.source, self.normal, w - 42), TEXT)
        self._label(x + 10, y + 26, ui.ellipsize(state.status, self.tiny, w - 42), color if not waiting else DIM,
                    self.tiny)
        self._image(x + w - 23, y + h // 2 - 7, ui.icon("chevron", DIM, 14, fill))
        self.cv.create_line(156, 10, 156, 38, fill=LINE)
        self._button((160, 6, 34, 36), "settings", "Engine, toolbar layout and models", icon="canvas-sliders")
        self._button((194, 6, 34, 36), "fold", f"Hide OpenFill controls ({TOGGLE_KEYS})", icon="close")

    def _paint_document(self, state):
        self._image(14, 11, ui.icon("image", DIM, 18, BG))
        name = ui.ellipsize(state.document, self.normal, 126)
        if name != state.document:
            self.hits.append((0, 0, 171, 40, None, state.document))  # the whole name where it is cut
        self._label(40, 20, name, TEXT)
        self.cv.create_line(171, 9, 171, 31, fill=LINE)
        self._button((176, 4, 64, 32), "view", "Fit, actual pixels and zoom", text="Fit", arrow=True,
                     enabled=bool(state.document) and (state.viewable or not state.busy), reason=state.reason)

    def _paint_tools(self, state):
        edges = EDGES_HIDDEN_TIP if state.outline_hidden else "Toggle selection edges"
        for i, (name, tip, icon) in enumerate((
            ("undo", "Undo in PhotoCraft", "undo"), ("redo", "Redo in PhotoCraft", "redo"),
            ("edges", edges, "eye"), ("screen", SCREEN_TIP, "full"),
        )):
            # Undo and Redo change the picture; the eye and screen mode only the view, so they work while results wait.
            on = state.editable or (state.viewable and name in ("edges", "screen"))
            self._button((7 + 45 * i, 4, 41, 32), name, tip, icon="canvas-" + icon, enabled=on,
                         reason=state.reason)

    def _paint_selection(self, state):
        self._image(14, 10, ui.icon("selection", TEXT, 16, BG))
        bounds, _, area = state.selection.partition(" · ")
        suffix = " · " + area if area else ""
        # Keep the area visible even for five-digit canvas dimensions.
        label = ui.ellipsize(bounds, self.normal, 140 - self.normal.measure(suffix)) + suffix
        self._label(38, 18, label)
        tip = (f"Selection bounds {bounds} px. " +
               ("The percentage counts soft edges by opacity. Click to refine the mask."
                if area.endswith("%") else "Click to measure selected pixels and refine the mask."))
        # The icon end is the handle: a press on the label never moves the badge. Switched off, the label says why.
        # A click on the handle does nothing, so its words point to the label.
        self.hits.append((0, 0, 34, 36, None, "Drag to position. Click the size to refine the mask."))
        self._spot((34, 0, 158, 36), "refine", tip, state.can_grow and not state.busy, state.reason)

    def _paint_remove(self, state):
        if self.width < 622:
            self._small_remove(state)
            return
        for dx in (13, 18):
            for dy in (27, 32, 37):
                self._image(dx, dy, ui.dot("#8498a2", BG, 3))
        button = self._button
        why, unselected = state.reason, state.reason or NO_SELECTION
        button((33, 13, 190, 40), "method", state.explanation, text=state.method, arrow=True, tone="field",
               icon="canvas-wand" if state.method == "Automatic" else "", enabled=not state.busy, reason=why)
        button((231, 13, 39, 40), "add", BRUSH_TIPS["add"], icon="canvas-brush", tone="field",
               enabled=state.editable, reason=why)
        button((278, 13, 39, 40), "subtract", BRUSH_TIPS["subtract"], icon="canvas-erase",
               tone="field", enabled=state.can_grow, reason=unselected)
        self.cv.create_line(329, 18, 329, 48, fill=LINE)
        button((335, 13, 49, 40), "grow", f"Grow the selection by {state.grow} px now", text="Grow",
               enabled=state.can_grow, reason=unselected)
        button((385, 13, 80, 40), "pixels", "Set the amount, then click Grow", text=f"{state.grow} px",
               tone="field", arrow=True, enabled=not state.busy, reason=why)
        button((478, 13, 130, 40), "go", state.explanation, icon="canvas-wand", text="Remove", tone="go",
               enabled=state.can_remove, reason=state.remove_reason)
        self.cv.create_line(17, 65, 605, 65, fill=LINE)
        self._spot((15, 72, 276, 36), "cast", CONTROLS["remove.cast"], not state.busy, why)
        self._image(19, 81, ui.rrect(18, 18, 5, MINT if state.cast else FACE, BG, MINT if state.cast else LINE))
        if state.cast:
            self._image(21, 83, ui.icon("check", DARK, 14, MINT))
        self._label(46, 90, "Include shadows and reflections", TEXT if self.hover != "cast" else MINT)
        text = ui.ellipsize(state.count, self.normal, 289)
        self._label(601 - self.normal.measure(text), 90, text, PAID if state.paid else DIM)
        self._spot((306, 71, 299, 36), "method", state.explanation, not state.busy, why)
        if state.scope:
            self._scope_row(state, 112, 17, 605)

    def _scope_row(self, state, top, left, right):
        """The layer choice under the Remove bar's rows (``Display.scope``): its menu button and its line, the whole
        line as the tip where it is cut."""
        self.cv.create_line(left, top, right, top, fill=LINE)
        width = min(190, max(120, self.normal.measure(state.scope) + 44))
        self._button((left - 2, top + 5, width, 30), "scope", state.scope_tip, text=state.scope, arrow=True,
                     tone="field", enabled=not state.busy, reason=state.reason or state.scope_tip)
        x = left + width + 8
        text = ui.ellipsize(state.scope_line, self.normal, right - x)
        self._label(x, top + 20, text, PAID if state.scope_warn else DIM)
        if state.scope_line:
            self.hits.append((x, top + 5, right - x, 30, None, state.scope_line))

    def _small_remove(self, state):
        why, unselected = state.reason, state.reason or NO_SELECTION
        self._button((10, 10, 151, 37), "method", state.explanation, text=state.method,
                     arrow=True, tone="field", enabled=not state.busy, reason=why)
        for x, action, icon in ((166, "add", "canvas-brush"), (207, "subtract", "canvas-erase")):
            self._button((x, 10, 36, 37), action, BRUSH_TIPS[action], icon=icon, tone="field",
                         enabled=state.editable if action == "add" else state.can_grow,
                         reason=why if action == "add" else unselected)
        self._button((249, 10, 54, 37), "grow", "Grow selection now", text="Grow", enabled=state.can_grow,
                     reason=unselected)
        self._button((308, 10, 83, 37), "pixels", "Set grow amount", text=f"{state.grow} px", arrow=True,
                     tone="field", enabled=not state.busy, reason=why)
        self._button((10, 55, 226, 37), "cast", CONTROLS["remove.cast"],
                     text=("✓  " if state.cast else "□  ") + "Shadows and reflections",
                     tone="active" if state.cast else "", enabled=not state.busy, reason=why)
        self._button((245, 55, 146, 37), "go", state.explanation, icon="canvas-wand",
                     text="Remove", tone="go", enabled=state.can_remove, reason=state.remove_reason)
        base = self.height - (SCOPE_ROW[1] if state.scope else 0)
        if state.scope:
            self._scope_row(state, base, 12, 389)
        if base >= COMPACT_PAID[1]:
            # The third row (canvas_bar: a removal that may be paid) holds the full bar's line: who may get the
            # picture, or what Remove waits for. Like that line, it opens the method menu and explains on hover.
            self._label(12, 110, ui.ellipsize(state.count, self.normal, 377), PAID if state.paid else DIM)
            self._spot((10, 99, 381, 23), "method", state.explanation, not state.busy, why)
