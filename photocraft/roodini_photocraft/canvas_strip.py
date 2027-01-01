# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The six movable surfaces of the Canvas bar. The image stays in PhotoCraft."""

from __future__ import annotations

import sys
import time
import tkinter as tk
from dataclasses import dataclass
from tkinter import font as tkfont
from types import SimpleNamespace

from . import layer_scope, scale, ui
from .howto import Hint, hint
from .scale import px, unpx
from .setup_words import BAR as SETUP_WORDS
from .setup_words import NO_SHADOW_YET
from .tips import NO_SELECTION, TOGGLE_KEYS

# An unsteady hand: a press on a control still clicks it when the pointer is released
# this many pixels outside it, and a control that just took another's place under the
# pointer ignores presses for this many seconds.
SLACK = 8
SETTLE = 0.5
# The one bar (round 3 #20): the tools and the computer side by side, the chosen tool's work (its card, or the Remove
# bar) under them. PhotoCraft has its own file name and Undo, so the file-name and Undo bars are gone.
SIZES = {"operations": (666, 54), "engine": (268, 48), "remove": (666, 116)}
# The row is as wide in every tool, and the computer stands right beside it. Where the window is too narrow for both, the
# computer's box gets shorter: down to its dot, its arrow and its three buttons, and in the smallest windows without the one for
# Save a picture… (it is on the line after Keep and in the right-click menu too).
# Windows narrower or lower than this get the small bars. A laptop of 1920 x 1080 at 150% has 1280 x 672: the row with the names is no
# higher than the one without them, so that is no reason to take them away.
NARROW, LOW = 1160, 560
# There the names stand under the icons, in a row as wide as the small Remove bar: whoever has chosen larger letters wanted larger
# words, not none. Icons alone, with a name under the one in use, are for the Compact toolbar and where that has no room either.
NAMED_TOOLS, NAMED_CELL = (401, 54), 59
COMPACT_TOOLS = (317, 54)
TINY_TOOLS = (276, 54)  # in the smallest windows, without the button for Toolbar placement (it is in Settings too)
WITH_SAVE, ENGINE_LEAST = 168, 134
ENGINE_WORDS = 264  # with less than this its name is cut off, then it is gone, and with it how far the setup is
# The tools' buttons in order, (action, words, icon, x, width) in design pixels: Expand is a tool of its own right
# after Edit (round 4 #28), where people who know generative expand look for it.
TOOLBAR = (
    ("generate", "Generate", "canvas-create", 138, 116), ("select", "Select", "selection", 256, 96),
    ("fill", "Edit", "canvas-pencil", 354, 84), ("expand", "Expand", "canvas-expand", 440, 102),
    ("remove", "Remove", "canvas-erase", 544, 113),
)
# The compact Remove bar has two rows. Before a run that may be paid, or with a selection, it gets a third for the
# line the full bar shows beside its shadow switch: who may get the picture, and how much of it is selected.
COMPACT_REMOVE, COMPACT_PAID = (401, 102), (401, 126)
# The button that does it, under the tool Remove: two buttons of one name made people press the wrong one, or both.
REMOVE_IT = "Remove it"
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
    # Tried beside an arrow into a tray: that one is Download, here and everywhere.
    "save": "M5 3H16L21 8V19A2 2 0 0 1 19 21H5A2 2 0 0 1 3 19V5A2 2 0 0 1 5 3Z M7 3V8H15V3 M7 21V13H17V21",
    "expand": "M4 9V4H9 M4 4L10 10 M20 15V20H15 M20 20L14 14 M15 4H20V9 M9 20H4V15",
}.items():
    ui.ICONS.setdefault("canvas-" + _name, [("path", _path)])
# What a button does. One icon can stand for different things, so the words tell them apart.
SCREEN_TIP = "Switch PhotoCraft to its next screen mode, such as full screen."


@dataclass(frozen=True)
class Display:
    document: str
    selection: str  # the Remove bar's words for the selection ("Selected: 4.6% of the picture"), or ""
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
    paid: bool = False  # ``count`` is a line to read before Remove is pressed: it may cost money, or comes out better a little later
    engine_state: str = ""  # engine_link's state of the tool's computer; ``status`` holds its words
    engine_tip: str = ""  # the Computer bar's tooltip
    scope: str = ""  # the layer choice's button ("Photo and below", "Whole picture"); "" when there is no choice
    scope_tip: str = ""
    scope_line: str = ""  # what the result covers and what stays on top, or why the chosen layer cannot be used
    scope_warn: bool = False  # the line in the cards' amber
    viewable: bool = False  # Fit, zoom, the eye and screen mode can act (also while results wait)
    outline_hidden: bool = False  # Roodini hid the selection outline while results wait (uncover)
    selection_short: str = ""  # ``selection`` where the bar has less room ("Selected: 4.6%")
    selection_tip: str = ""  # its tooltip: the bounds, and what a click does
    paid_row: bool = False  # a removal that may be paid: the compact bar's third row also holds ``count``
    method_tip: str = ""  # the method button's hint; ``explanation`` is the count's
    go_tip: str = ""  # Remove's
    can_exact: bool = False  # the wand that makes a rough selection exact (exact.py)
    exact_reason: str = ""  # why it is off, or ""
    exacting: bool = False  # it looks for the object now: drawn lit
    brush: str = ""  # PhotoCraft's brush is in the hand because a button here was pressed, "add" or "subtract": drawn lit
    ring: str = ""  # the button the first removal points to, "add" or "go" (first_lesson)
    shines: bool = False  # and "Show me" is about to press it
    cast_waits: str = ""  # why the tick for shadows can do nothing yet (Service.shadow_waits), or ""
    setup_line: str = ""  # how far the setup of this computer is: it stands in place of ``status``, and leads to its card
    can_save: bool = False  # Save a picture… can read the picture in front
    step: tuple | None = None  # what comes next on the Remove bar (next_step.Step): a sentence and a button in place of ``count``
    step_lit: bool = False  # a button that is off was pressed: that sentence is lit for a moment


# The Computer bar's second line while the AI is being set up on this computer.
SETUP_TIP = Hint("Click to see how far it is, and what comes next.", "Set up Roodini", topic="install")
CROSS = 25  # the small cross that takes the selection away, with the room before it
SELECTIONS = "Selected: 88.8% of the picture", "Selected: 88.8%"  # as wide as the words before it get, in their two forms
# The ring around the button that the first removal points to: this wide, and so far from the button.
RING, RING_GAP = 3, 2
SHINES = "#f0fffb"
FRAME = 3  # so far from a control lies the frame that shows where the keyboard is
# The eye's tip while Roodini hides the selection outline for the results.
EDGES_HIDDEN_TIP = "Show the selection outline again. Roodini hides it while you choose a result."


def about_layers(words):
    """The hint of the layer choice, on the Remove bar and the cards, in the words of the choice made
    (``layer_scope.View.tip``). Its picture shows the chosen layer with what lies under it, so not for Whole picture."""
    return hint("layers.all" if words == layer_scope.PICTURE_TIP else "layers").but(words)


GRIPS = ("explain", "visibility")  # what may be pressed and also takes the block along when it is pulled


def moved(start, current, least=4):
    return max(abs(a - b) for a, b in zip(start, current, strict=True)) >= least


def near(bounds, point, slack=SLACK):
    """Whether ``point`` lies in ``bounds`` (x, y, width, height) or within ``slack`` pixels of it."""
    x, y, w, h = bounds
    return x - slack <= point[0] < x + w + slack and y - slack <= point[1] < y + h + slack


# Drawing helpers for the toolbars: sizes in design pixels, images in screen pixels (scale.px).
def _rrect(w, h, r, fill, bg, border=None):
    return ui.rrect(px(w), px(h), r * scale.SCALE, fill, bg, border, max(1, px(1)))


def _icon(name, ink, size, fill):
    return ui.icon(name, ink, px(size), fill)


def _dot(color, bg, size):
    return ui.dot(color, bg, px(size))


def _measure(font, text):
    """How wide ``text`` is in ``font``, in design pixels."""
    return unpx(font.measure(text))


def _fit(text, font, width):
    """``text`` cut with "..." to ``width`` design pixels."""
    return ui.ellipsize(text, font, px(width))


class Strip:
    """One owned window. Its background, its dots and Roodini's name drag it, and the whole block with it (Workspace.drag);
    a press on any other control never does.

    Its paint methods, hit areas and SIZES are in the design's pixels, as at 100%. The drawing helpers here turn them
    into screen pixels (scale.px), and a pointer position on the bar into design pixels (``_design``): ``width`` and
    ``height`` are the window's screen pixels, ``dw`` and ``dh`` its design size."""

    def __init__(self, owner, name):
        self.owner, self.name = owner, name
        self.dw, self.dh = SIZES[name]
        self.width, self.height = px(SIZES[name])
        self.window = w = tk.Toplevel(owner.bar.root, bg=BG)
        w.withdraw()
        w.title("Roodini · " + name.title())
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
        self.about = {}  # what the switched-off controls are for, by their bounds: their hits hold why they are off
        self.hover = self.press = self.state = None
        self.dragged = False
        self.images = []
        f = owner.bar.fonts
        self.normal, self.bold, self.tiny = f.body, f.bold, f.tiny
        self.brand = tkfont.Font(root=w, family=f.family, size=-px(16), weight="bold")
        self._attached = 0
        self.point = None
        self.settle_until = 0.0  # a bar on its way out ignores presses until then
        c.bind("<Motion>", self._move)
        c.bind("<Leave>", lambda _: self._hover(None))
        c.bind("<ButtonPress-1>", self._down)
        c.bind("<B1-Motion>", self._drag)
        c.bind("<ButtonRelease-1>", self._up)
        c.bind("<<ContextMenu>>", lambda e: None if self.settling() else owner.context_menu(name, c, e))
        # The keyboard walks through its controls (canvas_keys). After a click too the window has it, not the canvas in it.
        self.stops, self.at = [], None  # [(what it does, its bounds)] in order; the one the frame is around
        for key in ("Escape", "Tab", "Left", "Right", "Up", "Down", "Home", "End", "Return", "KP_Enter", "space"):
            w.bind(f"<{key}>", lambda event: owner.keys.key(self, event))
        if w.tk.call("tk", "windowingsystem") == "x11":
            w.bind("<ISO_Left_Tab>", lambda event: owner.keys.key(self, event))
        ui.tip(c, self._tip)
        c.tip_area = self._tip_area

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
        """``size`` in screen pixels, as the layout gives it."""
        if size != (self.width, self.height):
            self.width, self.height = size
            self.dw, self.dh = (round(unpx(n)) for n in size)
            self.cv.configure(width=self.width, height=self.height)
            self.state = self.point = None

    def hide(self):
        if self.at:
            self.owner.keys.leaves()
        self.press = self.hover = self.point = None
        self.state = None
        self.settle_until = 0.0
        self.window.withdraw()

    @staticmethod
    def _design(event):
        """A pointer event's place on the bar in design pixels (the hit areas'), as an object with x and y."""
        return SimpleNamespace(x=unpx(event.x), y=unpx(event.y))

    def _target(self, event):
        """The hit area under ``event`` (design pixels, ``_design``) and its bounds."""
        for x, y, w, h, action, _ in self.hits:
            if x <= event.x < x + w and y <= event.y < y + h:
                return action, (x, y, w, h)
        return None, None

    def _hit(self, event):
        """(action, tip) under ``event``, in design pixels (``_design``; Workspace.invoke passes them so)."""
        for x, y, w, h, action, tip in self.hits:
            if x <= event.x < x + w and y <= event.y < y + h:
                return action, tip
        return None, ""

    def does(self, stop):
        """What Enter does on a control the keyboard goes to (``stops``): its own action while it is on. The words "needs you"
        lie over the middle of the computer's box and are another one. Off, it says why, or nothing (None)."""
        if any(hit[4] == stop for hit in self.hits):
            return stop
        x, y, w, h = dict(self.stops)[stop]
        return self._hit(SimpleNamespace(x=x + w / 2, y=y + h / 2))[0]

    def tip_of(self, stop):
        """The hint of such a control while it is on, else None."""
        return next((hit[5] for hit in self.hits if hit[4] == stop), None)

    def _tip(self, event):
        at = self._design(event)
        about = self.about.get(self._target(at)[1], "")
        return ui.tip_off(about, self._hit(at)[1]) or hint("bar.move")

    def _tip_area(self, x, y):
        """The control at ``x``, ``y`` of the bar for its tip (ui.Tips), all in screen pixels; None between them."""
        bounds = self._target(SimpleNamespace(x=unpx(x), y=unpx(y)))[1]
        return px(bounds) if bounds else None

    def frame(self, action):
        """The frame around the control that has the keyboard; None: none has."""
        if action:
            getattr(self.cv._root(), "_roodini_frame", lambda: None)()  # the one of a card's button (cw.frame_focus): one at a time
        if self.at != action:
            self.at = action
            if self.state:
                self.draw(self.state, force=True)

    def _hover(self, action):
        if self.hover != action:
            self.hover = action
            if self.state:
                self.draw(self.state, force=True)
        # A switched-off button keeps the plain pointer. A click on it only says why.
        self.cv.configure(cursor={None: "fleur", "explain": "arrow"}.get(action, "hand2"))

    def _move(self, event):
        if self.press is None:
            self._hover(self._hit(self._design(event))[0])

    def _down(self, event):
        if self.settling():
            return  # a second click meant for the control that was just here
        at = self._design(event)
        action, bounds = self._target(at)
        self.press = ((event.x_root, event.y_root), self.point, action, bounds, (at.x, at.y))
        self.dragged = False
        self.window.lift()

    def _drag(self, event):
        if not self.press:
            return
        (x, y), start, action = self.press[:3]
        if action and action not in GRIPS:
            return  # a press on a control clicks it or nothing; it never moves the bar
        # A switched-off control only says why it is off, so a drag that starts on it may move the bar. The kangaroo and
        # the name are where people take hold of it first: pulled they move it, clicked they hide it.
        now = event.x_root, event.y_root
        # A shaky click on the name still hides Roodini: a pull there begins where a slip on a control ends.
        if self.dragged or moved((x, y), now, SLACK if action == "visibility" else 4):
            self.dragged = True
            self.cv.configure(cursor="fleur")
            self.owner.drag(self, (start[0] + now[0] - x, start[1] + now[1] - y))

    def _up(self, event):
        if not self.press:
            return
        self._drag(event)
        (x, y), _, action, bounds, (px_, py) = self.press
        self.press = None
        self._hover(None)
        if self.dragged:
            self.owner.pin(self)
        elif action and near(bounds, (px_ + unpx(event.x_root - x), py + unpx(event.y_root - y))):
            # Released on the control or just beside it. Anchor any menu where it was pressed (design pixels).
            self.owner.invoke(action, self, SimpleNamespace(x=px_, y=py, x_root=event.x_root, y_root=event.y_root))

    # drawing, in design pixels --------------------------------------------------------------------------------

    def _image(self, x, y, image):
        self.images.append(image)
        self.cv.create_image(px(x), px(y), image=image, anchor="nw")

    def _label(self, x, y, value, color=TEXT, font=None):
        self.cv.create_text(px(x), px(y), anchor="w", text=value, fill=color, font=font or self.normal)

    def _line(self, x1, y1, x2, y2, color=LINE):
        self.cv.create_line(px(x1), px(y1), px(x2), px(y2), fill=color, width=max(1, px(1)))

    def _measure_normal(self, text):
        return _measure(self.normal, text)

    def _spot(self, bounds, action, tip, enabled=True, reason=""):
        """A hit area. Switched off, it says why: on hover, after what it is for, and as a notice when clicked."""
        if action not in dict(self.stops):  # the count opens the method's menu too: once is enough for the keyboard
            self.stops.append((action, bounds))
        if enabled:
            self.hits.append((*bounds, action, tip))
        else:
            self.hits.append((*bounds, "explain" if reason else None, reason or tip))
            self.about[tuple(bounds)] = tip

    def _button(self, bounds, action, tip, *, icon="", text="", tone="", arrow=False, enabled=True, reason="", under=""):
        """``under``: a name in small letters below the icon. Its face is as wide as that where the button is narrower."""
        x, y, w, h = bounds
        self._spot(bounds, action, tip, enabled, reason)
        if under:
            wide = max(w, round(_measure(self.tiny, under)) + 8)
            x, w = x - (wide - w) // 2, wide
        fill, ink = {
            "": (BG, DIM), "field": (FACE, TEXT), "active": ("#244a44", MINT), "go": (MINT, DARK),
        }[tone]
        if not enabled:
            fill, ink = (FACE if tone else BG), DISABLED
        elif self.hover == action:
            fill = "#b2f8e9" if tone == "go" else HOVER
        if fill != BG:
            self._image(x, y, _rrect(w, h, 8, fill, BG))
        font = self.bold if tone in ("active", "go") else self.normal
        iw = 18 if icon else 0
        gap = 7 if icon and text else 0
        text = _fit(text, font, w - 12 - iw - gap - (22 if arrow else 0)) if text else ""
        start = x + 10 if arrow else x + (w - iw - gap - _measure(font, text)) // 2
        if icon:
            self._image(start, y + (3 if under else (h - iw) // 2), _icon(icon, ink, iw, fill))
        if under:
            self.cv.create_text(px(x + w / 2), px(y + h - 9), text=under, fill=ink, font=self.tiny)
        if text:
            self._label(start + iw + gap, y + h // 2, text, ink, font)
        if arrow:
            self._image(x + w - 23, y + h // 2 - 7, _icon("chevron", ink, 14, fill))

    def _ring(self, bounds, state, action):
        """Around the button that the first removal points to, drawn before the button itself."""
        if state.ring == action:
            x, y, w, h = bounds
            color, far = SHINES if state.shines else MINT, RING + RING_GAP
            self._image(x - far, y - far, _rrect(w + 2 * far, h + 2 * far, 8 + far, color, BG))
            if not state.shines:  # it fills up for the moment before the button is pressed
                self._image(x - RING_GAP, y - RING_GAP, _rrect(w + 2 * RING_GAP, h + 2 * RING_GAP, 8 + RING_GAP, BG, color))

    def draw(self, state, *, force=False):
        if self.state == state and not force:
            return
        self.state = state
        self.cv.delete("all")
        self.images.clear()
        self.hits.clear()
        self.about.clear()
        self.stops.clear()
        self._image(0, 0, _rrect(self.dw, self.dh, 12, BG, self.outside, LINE))
        getattr(self, "_paint_" + self.name)(state)
        bounds = dict(self.stops).get(self.at)
        if bounds is not None:
            x, y, w, h = bounds
            self._image(x - FRAME, y - FRAME, ui.ring(px(w + 2 * FRAME), px(h + 2 * FRAME), px(8 + FRAME), TEXT, max(2, px(2))))

    def _paint_operations(self, state):
        from .canvas_live import possible  # not at the top: it may draw with this module's colours

        compact, named = self.dw < SIZES["operations"][0], self.dw == NAMED_TOOLS[0]
        cell = NAMED_CELL if named else 41
        select = "mode.select" if possible(self.owner.bar) else "mode.select.card"  # the card with its small preview
        self._dots(27)
        self.hits.append((25, 6, 35 if compact else 104, 42, "visibility", hint("bar.name", keys=TOGGLE_KEYS)))
        self.stops.append(("visibility", (25, 8, 35 if compact else 104, 38)))
        self._image(27, 13, ui.app_icon(px(28), BG))
        if not compact:
            self._label(60, 27, "Roodini", TEXT, self.brand)
            self._line(131, 13, 131, 41)
        # The five tools. Expand has a button of its own, right after Edit (round 4 #28: it was reached through Edit).
        for i, (action, text, icon, x, width) in enumerate(TOOLBAR):
            more = dict(tone="active" if action == state.mode else "", enabled=not state.locked, reason=state.reason)
            about = hint(select if action == "select" else "mode." + action)
            if compact:
                under = text if named or action == state.mode else ""
                self._button((61 + i * cell, 8, cell - 2, 38), action, about, icon=icon, under=under, **more)
            else:
                self._button((x, 8, width, 38), action, about, icon=icon, text=text, **more)
        if compact and self.dw >= COMPACT_TOOLS[0]:
            self._button((62 + len(TOOLBAR) * cell, 8, 37, 38), "layout", hint("bar.layout"), icon="canvas-full")

    def _dots(self, middle):
        """At the left end of a bar: here it is taken hold of."""
        for dx in (13, 18):
            for dy in (-5, 0, 5):
                self._image(dx, middle + dy, _dot("#8498a2", BG, 3))

    def _paint_engine(self, state):
        # The tool's computer on two lines: its name, and what it is doing now in words, so the dot's colour is never
        # the only sign. A ring while it connects or starts, mint when it answers, orange when it does not.
        kind = state.engine_state
        waiting = kind in ("connecting", "starting") or state.setup_line not in ("", SETUP_WORDS["needs"])
        color = MINT if kind in ("ready", "cloud") else DIM if waiting else WARN
        if waiting:
            self._image(12, 20, _rrect(9, 9, 4.5, BG, BG, DIM))
        else:
            self._image(13, 20, _dot(color, BG, 8))
        saves = self.dw >= WITH_SAVE
        x, y, w, h = 23, 6, self.dw - (138 if saves else 104), 36  # what is left beside the buttons
        room = w - 42  # for letters, beside the arrow
        status, inked = state.status, color if not waiting else DIM
        if state.setup_line:
            # The setup of the AI here: its line leads to its card, all of the words where it needs the person. The name
            # and the arrow stay what they are, the way to another computer.
            needs = state.setup_line == SETUP_WORDS["needs"]
            top = y if needs else y + 19
            self._spot((x, top, w - 24, y + h - top), "setup", SETUP_TIP)
            status, inked = state.setup_line, WARN if needs else MINT if self.hover == "setup" else DIM
        self._spot((x, y, w, h), "engine", state.engine_tip or state.source)
        if self.hover in ("engine", "setup"):
            self._image(x, y, _rrect(w, h, 8, HOVER, BG))
        fill = HOVER if self.hover in ("engine", "setup") else BG
        if room >= 48:
            self._label(x + 10, y + 11, _fit(state.source, self.normal, room), TEXT)
            self._label(x + 10, y + 26, _fit(status, self.tiny, room), inked, self.tiny)
        elif room >= 34:  # what it does says more than half of its name. With less there are the dot and the arrow, and the hint
            self._label(x + 10, y + h // 2, _fit(status, self.tiny, room), inked, self.tiny)
        self._image(x + w - 23, y + h // 2 - 7, _icon("chevron", DIM, 14, fill))
        end = self.dw - 74
        first = end - 34 if saves else end
        self._line(first - 4, 10, first - 4, 38)
        if saves:
            self._button((first, 6, 34, 36), "save", hint("bar.save"), icon="canvas-save", enabled=state.can_save, reason=state.reason)
        self._button((end, 6, 34, 36), "settings", hint("bar.settings"), icon="canvas-sliders")
        self._button((end + 34, 6, 34, 36), "fold", hint("bar.hide", keys=TOGGLE_KEYS), icon="close")

    def _share_and_count(self, state, middle, top, left, right, count=""):
        """A row of the Remove bar from ``left`` to ``right``: how much of the picture is selected at the left, and
        ``count`` (the repairs, or who may get the picture) at the right, centred on ``middle``. The count comes first:
        the selection's words take the room left over, in their short form where the long one does not fit.

        The words open Refine selection, as the size label on the picture did, and the small cross after them takes the
        selection away. Like any live control a press on them never moves the bar (its dots and background do); switched
        off they only say why, and drag like background. The count opens the method menu."""
        font = self.normal
        if state.step is not None:
            count, right = "", self._next_step(state, middle, left, right) - 12
        text = _fit(count, font, right - left) if count else ""
        room = right - left - (_measure(font, text) + 18 if text else 0) - CROSS
        words = next((w for w in (state.selection, state.selection_short)
                      if w and _measure(font, w) <= room), "")
        width = 0
        if words:
            on = state.can_grow and not state.busy
            # The cross keeps its place when the figure comes: it ran away from under the pointer, and a click hit the words.
            width = max([_measure(font, words), *(n for n in (_measure(font, w) for w in SELECTIONS) if n <= room)])
            self._spot((left - 4, top, width + 8, 2 * (middle - top)), "refine", state.selection_tip, on, state.reason)
            self._label(left, middle, words, MINT if self.hover == "refine" else DIM)
            cross = left + width + 5, middle - 11, CROSS - 5, 22
            self._spot(cross, "deselect", hint("bar.deselect"), on, state.reason)
            lit = on and self.hover == "deselect"
            if lit:
                self._image(cross[0], cross[1], _rrect(cross[2], cross[3], 6, HOVER, BG))
            self._image(cross[0] + (cross[2] - 11) // 2, middle - 6,
                        _icon("close", DISABLED if not on else TEXT if lit else DIM, 11, HOVER if lit else BG))
            width += CROSS
        if text:
            x = right - _measure(font, text)
            self._label(x, middle, text, PAID if state.paid else DIM)
            start = max(x - 6, left + (width + 6 if words else 0))
            self._spot((start, top, right + 4 - start, 2 * (middle - top)), "method", state.explanation, not state.busy, state.reason)

    def _next_step(self, state, middle, left, right):
        """What comes next, at the right end of the row: a sentence in the bright letters of the controls, and its button.
        Returns where the sentence begins."""
        step, font = state.step, self.normal
        high = 26 if self.dw >= SIZES["remove"][0] else 22
        end = right
        if step.button:
            wide = _measure(font, step.button) + 24
            self._button((right + 4 - wide, middle - high // 2, wide, high), step.action, hint(step.about), text=step.button,
                         tone="go" if step.action == "start_ai" else "field")
            end -= wide + 6
        text = _fit(step.text, font, end - left)
        width = _measure(font, text)
        if step.brush:  # one more way to the brush, for whoever takes the sentence for the button
            self._spot((end - width - 4, middle - high // 2, width + 8, high), "add",
                       hint("remove.brush.on" if state.brush else "remove.brush"), state.editable, state.reason)
        elif step.count:
            self._spot((end - width - 4, middle - high // 2, width + 8, high), "method", state.explanation, not state.busy, state.reason)
        if state.step_lit:
            self._image(end - width - 8, middle - high // 2, _rrect(width + 16, high, 6, MINT, BG))
        self._label(end - width, middle, text, DARK if state.step_lit else DIM if step.count else TEXT)
        return end - width

    def _paint_remove(self, state):
        if self.dw < SIZES["remove"][0]:
            self._small_remove(state)
            return
        self._dots(32)
        button = self._button
        why, unselected = state.reason, state.reason or NO_SELECTION
        button((33, 13, 190, 40), "method", state.method_tip, text=state.method, arrow=True, tone="field",
               enabled=not state.busy, reason=why)
        for bounds, action in (((231, 13, 39, 40), "add"), ((522, 13, 130, 40), "go")):
            self._ring(bounds, state, action)
        button((231, 13, 39, 40), "add", hint("remove.brush.on" if state.brush == "add" else "remove.brush"),
               icon="canvas-brush", tone="active" if "add" in (state.ring, state.brush) else "field",
               enabled=state.editable, reason=why)
        button((278, 13, 39, 40), "subtract", hint("remove.less"), icon="canvas-erase",
               tone="active" if state.brush == "subtract" else "field", enabled=state.can_grow, reason=unselected)
        button((325, 13, 39, 40), "exact", hint("remove.exact"), icon="canvas-wand",
               tone="active" if state.exacting else "field", enabled=state.can_exact, reason=state.exact_reason)
        self._line(375, 18, 375, 48)
        button((380, 13, 49, 40), "grow", hint("remove.grow", pixels=state.grow), text="Grow", tone="field",
               enabled=state.can_grow, reason=unselected)
        button((430, 13, 80, 40), "pixels", hint("remove.pixels"), text=f"{state.grow} px",
               tone="field", arrow=True, enabled=not state.busy, reason=why)
        button((522, 13, 130, 40), "go", state.go_tip, icon="canvas-wand", text=REMOVE_IT, tone="go",
               enabled=state.can_remove, reason=state.remove_reason)
        self._line(17, 65, 649, 65)
        waits, ticked = bool(state.cast_waits), state.cast and not state.cast_waits
        shadows = NO_SHADOW_YET[0] if waits else "Include shadows and reflections"
        end = 46 + self._measure_normal(shadows) + 8  # the switch ends with its words
        self._spot((15, 72, end - 15, 36), "cast", hint("remove.cast").but(state.cast_waits) if waits else hint("remove.cast"),
                   not (state.busy or waits), why or state.cast_waits)
        self._image(19, 81, _rrect(18, 18, 5, MINT if ticked else FACE, BG, MINT if ticked else LINE))
        if ticked:
            self._image(21, 83, _icon("check", DARK, 14, MINT))
        self._label(46, 90, shadows, DIM if waits else TEXT if self.hover != "cast" else MINT)
        self._share_and_count(state, 90, 72, end + 10, 645, state.count)
        if state.scope:
            self._scope_row(state, 112, 17, 649)

    def _scope_row(self, state, top, left, right):
        """The layer choice under the Remove bar's rows (``Display.scope``): its menu button and its line, the whole
        line as the tip where it is cut."""
        self._line(left, top, right, top)
        width = min(190, max(120, self._measure_normal(state.scope) + 44))
        self._button((left - 2, top + 5, width, 30), "scope", about_layers(state.scope_tip), text=state.scope,
                     arrow=True, tone="field", enabled=not state.busy, reason=state.reason or state.scope_tip)
        x = left + width + 8
        text = _fit(state.scope_line, self.normal, right - x)
        self._label(x, top + 20, text, PAID if state.scope_warn else DIM)
        if state.scope_line:
            self.hits.append((x, top + 5, right - x, 30, None, state.scope_line))

    def _small_remove(self, state):
        why, unselected = state.reason, state.reason or NO_SELECTION
        for bounds, action in (((166, 10, 36, 37), "add"), ((286, 55, 105, 37), "go")):
            self._ring(bounds, state, action)
        self._button((10, 10, 151, 37), "method", state.method_tip, text=state.method,
                     arrow=True, tone="field", enabled=not state.busy, reason=why)
        for x, action, icon, about in ((166, "add", "canvas-brush", "remove.brush"),
                                       (207, "subtract", "canvas-erase", "remove.less")):
            if action == state.brush == "add":
                about = "remove.brush.on"
            self._button((x, 10, 36, 37), action, hint(about), icon=icon,
                         tone="active" if action in (state.ring, state.brush) else "field",
                         enabled=state.editable if action == "add" else state.can_grow,
                         reason=why if action == "add" else unselected)
        self._button((249, 10, 54, 37), "grow", hint("remove.grow", pixels=state.grow), text="Grow", tone="field",
                     enabled=state.can_grow, reason=unselected)
        self._button((308, 10, 83, 37), "pixels", hint("remove.pixels"), text=f"{state.grow} px", arrow=True,
                     tone="field", enabled=not state.busy, reason=why)
        waits, ticked = bool(state.cast_waits), state.cast and not state.cast_waits
        self._button((10, 55, 226, 37), "cast", hint("remove.cast").but(state.cast_waits) if waits else hint("remove.cast"),
                     text=NO_SHADOW_YET[1] if waits else ("✓  " if ticked else "□  ") + "Shadows and reflections",
                     tone="active" if ticked else "", enabled=not (state.busy or waits), reason=why or state.cast_waits)
        self._button((245, 55, 36, 37), "exact", hint("remove.exact"), icon="canvas-wand",
                     tone="active" if state.exacting else "field", enabled=state.can_exact, reason=state.exact_reason)
        self._button((286, 55, 105, 37), "go", state.go_tip, icon="canvas-wand", text=REMOVE_IT, tone="go",
                     enabled=state.can_remove, reason=state.remove_reason)
        base = self.dh - (SCOPE_ROW[1] if state.scope else 0) + 1  # its height comes back from whole pixels of the screen, so up to one too low
        if state.scope:
            self._scope_row(state, base, 12, 389)
        if base >= COMPACT_PAID[1]:
            # The third row (canvas_bar: a removal that may be paid, or a selection) holds the full bar's line: how
            # much is selected, and before a paid run who may get the picture, or what Remove waits for. As there,
            # the selection's words open Refine selection, and the rest opens the method menu and explains on hover.
            # What comes next (next_step) stands there too.
            self._share_and_count(state, 110, 99, 12, 389, state.count if state.paid_row else "")
