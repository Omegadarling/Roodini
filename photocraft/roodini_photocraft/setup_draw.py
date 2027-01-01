# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""One way to draw a :class:`setup_view.View`: in the window before PhotoCraft (488 px wide) and in the card inside it (320 px).

One canvas for the whole screen, as the toolbars have it (canvas_strip): every size here is a design pixel, ``scale.px`` turns it
into the screen's. A new view of the same screen changes the words, bars and dots that are different and leaves the rest alone, so
nothing flickers. Everything one can press is a ``Spot``, for the mouse and for the keyboard: Tab goes through them, Enter presses
the bright button, Esc is Back or the cross."""

from __future__ import annotations

import time
import tkinter as tk
from collections.abc import Callable
from tkinter import font as tkfont
from typing import Any, NamedTuple

from PIL import Image, ImageDraw

from . import canvas_widgets as cw
from . import letters, scale, ui
from . import setup_words as w
from .canvas_strip import BG, DARK, DIM, FACE, HOVER, LINE, MINT, SLACK, TEXT, WARN, near
from .canvas_widgets import ACTIVE, FIELD
from .howto import Hint, hint
from .scale import px, unpx
from .setup_view import View

CARD, WINDOW = 320, 488  # design pixels
CALM = 0.5  # seconds after another screen has come: an Enter of the black window, or the second click of a double click, is not for it
BRIGHT, PRESSED, UNDERLINE = "#b2f8e9", "#6fdcc7", "#5f7079"
STEP = {"paint": 0, "more": 0, "beside": 0, "too_much": 0, "again": 0, "press": 1, "working": 1, "failed": 1, "keep": 2}  # the lit one of CHIPS
MARKS = {"done": MINT, "now": TEXT, "amber": WARN, "": DIM}
LOG_LINES = 9  # of Details in sight; the rest scrolls
TALLEST = 0.84  # of the screen's height, for a window; what is longer scrolls


class Spot(NamedTuple):
    """Something to press, with its place in design pixels."""

    kind: str  # main, more, link, row, choice, cross
    action: str
    part: str
    words: str
    x: float
    y: float
    w: float
    h: float

    @property
    def key(self) -> tuple[str, str, str]:
        return self.kind, self.action, self.part

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        return self.x, self.y, self.w, self.h


def draw(parent: tk.Misc, view: View, act: Callable[[str, str], None], *, width: int, cross: bool | None = None, most: int | None = None) -> Drawn:
    """Draw ``view`` into ``parent``; the caller packs or places ``Drawn.frame``. ``act(action, part)`` gets every press. ``width``:
    ``CARD`` or ``WINDOW``. ``cross``: with a cross of its own at the top right, as the card has it; a window's is in its title bar.
    ``most``: the height it may have, in the screen's pixels: a window's own by the screen, a card's by the card around it."""
    return Drawn(parent, view, act, width, cross, most)


class Drawn:
    """A drawn screen. ``update`` changes words and bars in place, and builds anew only when the screen is another one."""

    def __init__(self, parent: tk.Misc, view: View, act: Callable[[str, str], None], width: int, cross: bool | None = None, most: int | None = None) -> None:
        self.parent, self.act, self.width, self.view = parent, act, width, view
        self.window = width >= 400
        self.cross = not self.window if cross is None else cross
        self.pad = 24 if self.window else 14
        self.inner = width - 2 * self.pad
        self.frame = tk.Frame(parent, bg=BG, bd=0, highlightthickness=0)
        self.cv = cv = tk.Canvas(self.frame, bg=BG, bd=0, highlightthickness=0, takefocus=1, width=px(width), height=1)
        cv.pack()
        cv.no_drag = False  # a card moves when its background is dragged, never when something on it is pressed
        self.most = most if most is not None else int(cv.winfo_screenheight() * TALLEST) if self.window else None
        self.slider = _Slider(self.frame, cv.yview)
        cv.configure(yscrollcommand=self.slider.set)
        self.fonts = _fonts(parent)
        self.spots: list[Spot] = []
        self.height = 0
        self._specs: list[tuple] = []  # what stands on the canvas, in order
        self._ids: list[int] = []
        self._images: dict[int, Any] = {}  # Tk forgets a picture nobody holds
        self._hover: tuple | None = None
        self._down: tuple | None = None
        self._at: tuple | None = None  # the key of the spot the keyboard is on
        self._ring = False  # shown once the keyboard is used
        self._chosen = ""
        self._came = 0.0
        self._log: tk.Frame | None = None
        for sequence, handler in (("<Motion>", self._move), ("<Leave>", lambda _e: self._over(None)), ("<ButtonPress-1>", self._press), ("<ButtonRelease-1>", self._release),
                                  ("<Tab>", lambda _e: self._go(1)), ("<Shift-Tab>", lambda _e: self._go(-1)), ("<Return>", self._enter), ("<KP_Enter>", self._enter),
                                  ("<space>", self._space), ("<Escape>", lambda _e: self.escape()), ("<Up>", lambda _e: self._choose(-1)), ("<Down>", lambda _e: self._choose(1)),
                                  ("<Left>", lambda _e: self._go(-1)), ("<Right>", lambda _e: self._go(1)),
                                  ("<FocusIn>", lambda _e: self._draw()), ("<FocusOut>", lambda _e: self._draw()), ("<MouseWheel>", self._wheel)):
            cv.bind(sequence, handler)
        if str(cv.tk.call("tk", "windowingsystem")) == "x11":
            for sequence, handler in (("<ISO_Left_Tab>", lambda _e: self._go(-1)), ("<Button-4>", lambda _e: self._roll(-1)), ("<Button-5>", lambda _e: self._roll(1))):
                cv.bind(sequence, handler)
        ui.tip(cv, self._tip)
        cv.tip_area = self._tip_area
        self.update(view, anew=True)
        if self.window:  # its only window, so the keyboard belongs to it; a card never takes it from PhotoCraft
            cv.focus_set()

    # ---- what others use ---------------------------------------------------------------------------------------------------------

    def update(self, view: View, anew: bool = False) -> bool:
        """Show ``view``. True when it was built anew or has another size: whoever placed it measures it again."""
        if view == self.view and not anew:
            return False
        another = anew or view.key != self.view.key
        self.view, before = view, (self.height, self._log is not None)
        if another:
            self.cv.yview_moveto(0)
            self._came = time.monotonic()
            self._hover = self._down = self._at = None
            self._ring = False
            self._chosen = next((c[0] for c in view.choices if c[3]), view.choices[0][0] if view.choices else "")
        elif view.choices and self._chosen not in {c[0] for c in view.choices}:
            self._chosen = next((c[0] for c in view.choices if c[3]), view.choices[0][0])
        self._draw()
        self._details()
        return another or before != (self.height, self._log is not None)

    def press(self) -> None:
        """Enter: the bright button."""
        if self.view.main:
            self._do(self.view.main[0], self.view.part)

    def escape(self) -> str:
        """Esc: Back where there is one, else the cross."""
        back = any(b[0] == "back" for b in ((self.view.main,) if self.view.main else ()) + self.view.more)
        self.act("back" if back else "close", self.view.part)
        return "break"

    @property
    def size(self) -> tuple[int, int]:
        """What it needs, in the screen's pixels."""
        self.frame.update_idletasks()
        return self.frame.winfo_reqwidth(), self.frame.winfo_reqheight()

    # ---- the drawing ---------------------------------------------------------------------------------------------------------------

    def _draw(self) -> None:
        """Lay the screen out and change on the canvas only what is different."""
        page = _Page(self)
        height = page.fill()
        self.spots = page.spots
        if len(page.specs) != len(self._specs) or any(a[0] != b[0] for a, b in zip(page.specs, self._specs, strict=True)):
            self.cv.delete("all")
            self._images.clear()
            self._ids = [self._make(spec) for spec in page.specs]
        else:
            for i, (new, old) in enumerate(zip(page.specs, self._specs, strict=True)):
                if new != old:
                    self._change(self._ids[i], new, old)
        self._specs = page.specs
        if height != self.height:
            above, self.height, whole = self.cv.canvasy(0), height, px(height)
            self.slider.wanted = bool(self.most) and whole > self.most
            self.cv.configure(height=min(whole, self.most or whole), scrollregion=(0, 0, px(self.width), whole))
            self.cv.yview_moveto(above / whole)  # whoever has scrolled reads on where they are

    def _make(self, spec: tuple) -> int:
        kind, x, y, *what = spec
        if kind == "text":
            words, font, color, anchor = what
            return self.cv.create_text(px(x), px(y), text=words, font=self.fonts[font], fill=color, anchor=anchor)
        if kind == "rule":
            return self.cv.create_line(px(x), px(y), px(x + what[0]), px(y), fill=what[1], width=max(1, px(1)))
        image = _picture(kind, what)
        made = self.cv.create_image(px(x), px(y), image=image, anchor="nw")
        self._images[made] = image
        return made

    def _change(self, made: int, new: tuple, old: tuple) -> None:
        kind, x, y, *what = new
        if kind == "text":
            words, font, color, anchor = what
            self.cv.itemconfigure(made, text=words, font=self.fonts[font], fill=color, anchor=anchor)
            self.cv.coords(made, px(x), px(y))
        elif kind == "rule":
            self.cv.itemconfigure(made, fill=what[1])
            self.cv.coords(made, px(x), px(y), px(x + what[0]), px(y))
        else:
            if new[3:] != old[3:]:
                image = _picture(kind, what)
                self.cv.itemconfigure(made, image=image)
                self._images[made] = image
            self.cv.coords(made, px(x), px(y))

    def _details(self) -> None:
        """What the engine said itself, to read and to copy, under everything else."""
        if self._log is not None and (not self.view.log or self._log.lines != self.view.log):
            self._log.destroy()
            self._log = None
        if not self.view.log or self._log is not None:
            return
        self._log = box = tk.Frame(self.frame, bg=BG, bd=0)
        box.lines = self.view.log
        text = tk.Text(box, height=min(LOG_LINES, len(self.view.log)), width=1, wrap="char", bg=FIELD, fg=DIM, bd=0, highlightthickness=1, highlightbackground=LINE,
                       highlightcolor=MINT, font=self.fonts["tiny"], padx=px(8), pady=px(6), insertwidth=0, selectbackground=ACTIVE, selectforeground=TEXT)
        text.tag_configure("said", rmargin=px(6))  # the slider's lane
        text.insert("1.0", "\n".join(self.view.log), "said")
        text.configure(state="disabled")  # read only, but one can still mark a piece of it
        slider = _Slider(text, text.yview, FIELD)
        slider.wanted = len(self.view.log) > LOG_LINES
        text.configure(yscrollcommand=slider.set)
        text.see("end")
        text.pack(fill="x")
        text.bind("<Escape>", lambda _e: self.escape())
        text.bind("<Shift-Tab>", lambda _e: self._back_from(text))  # Tk itself keeps it there
        _Small(box, "Copy", self._copy, self.fonts["body"]).pack(anchor="w", pady=(px(8), 0))
        box.pack(fill="x", padx=px(self.pad), pady=(0, px(self.pad)))

    def _back_from(self, text: tk.Text) -> str:
        text.tk_focusPrev().focus_set()
        return "break"

    def _copy(self) -> str:
        self.cv.clipboard_clear()
        self.cv.clipboard_append("\n".join(self.view.log))
        return "Copied"

    # ---- the mouse -----------------------------------------------------------------------------------------------------------------

    def _on_page(self, x: float, y: float) -> tuple[float, float]:
        """A point of the canvas in design pixels of the whole page, wherever it is scrolled to."""
        return unpx(x), unpx(self.cv.canvasy(y))

    def _spot(self, event: Any) -> Spot | None:
        at = self._on_page(event.x, event.y)
        return next((s for s in self.spots if near(s.bounds, at, 0)), None)

    def _wheel(self, event: Any) -> str | None:
        return self._roll(-1 if event.delta > 0 else 1)

    def _roll(self, step: int) -> str | None:
        if self.cv.yview() == (0.0, 1.0):
            return None  # the card around it may have something to scroll
        self.cv.yview_scroll(step, "units")
        return "break"

    def _move(self, event: Any) -> None:
        if self._down is None:
            self._over(self._spot(event))

    def _over(self, spot: Spot | None) -> None:
        key = spot.key if spot else None
        if key != self._hover:
            self._hover = key
            self.cv.configure(cursor="hand2" if spot else "")
            self._draw()

    def _calm(self) -> bool:
        """Another screen has just come: a press now was meant for the one before."""
        return time.monotonic() - self._came < CALM

    def _press(self, event: Any) -> None:
        spot = self._spot(event)
        self.cv.no_drag = spot is not None
        if spot is None or self._calm():
            return
        self._ring = False
        self._down = self._at = spot.key
        self._draw()

    def _release(self, event: Any) -> None:
        down, self._down = self._down, None
        if down is None:
            return
        spot = next((s for s in self.spots if s.key == down), None)  # it may have moved a little since
        self._over(self._spot(event))
        self._draw()
        if spot is not None and near(spot.bounds, self._on_page(event.x, event.y), SLACK):
            self._use(spot)

    # ---- the keyboard ----------------------------------------------------------------------------------------------------------------

    def has_keyboard(self) -> bool:
        try:
            return self.cv.focus_get() is self.cv
        except KeyError:  # it is in a window tkinter does not know, such as a menu's
            return False

    def _go(self, step: int) -> str:
        """Tab and Shift+Tab: from the bright button on, through everything, and out at the end."""
        keys = [s.key for s in self.spots]
        now = self._at if self._at in keys else next((k for k in keys if k[0] == "main"), None)
        if self._ring or now is not None:
            i = (keys.index(now) if now in keys else -1) + step
        else:
            i = 0 if step > 0 else len(keys) - 1
        if not 0 <= i < len(keys):
            self._at, self._ring = None, False
            other = self.cv.tk_focusNext() if step > 0 else self.cv.tk_focusPrev()
            if other is not None and other is not self.cv:
                self._draw()
                other.focus_set()
                return "break"
            i = 0 if step > 0 else len(keys) - 1  # nothing else here to go to: round again
        if keys:
            self._at, self._ring = keys[i], True
            self._show(self.spots[i])
        self._draw()
        return "break"

    def come_to(self, key: tuple) -> None:
        """The keyboard onto the spot with this ``key``, or onto the one in its place: the same card was here at another size."""
        spot = next((s for s in self.spots if s.key == key), None) or next((s for s in self.spots if s.action in letters.STEP), None)
        if spot is not None:
            self._at, self._ring = spot.key, True
            self._show(spot)
            self._draw()

    def _show(self, spot: Spot) -> None:
        """Scroll until the keyboard's place is in sight."""
        top, bottom = self.cv.yview()
        if spot.y / self.height < top or (spot.y + spot.h) / self.height > bottom:
            self.cv.yview_moveto(max(0.0, (spot.y - 20) / self.height))

    def _enter(self, _event: Any = None) -> str:
        if ui.enter_counts(self.cv) and not self._calm():
            spot = next((s for s in self.spots if self._ring and s.key == self._at), None)
            if spot is not None and spot.kind != "choice":
                self._use(spot)
            else:
                self.press()
        return "break"

    def _space(self, _event: Any = None) -> str:
        spot = next((s for s in self.spots if self._ring and s.key == self._at), None)
        if ui.key_counts(self.cv, "space") and spot is not None and not self._calm():
            self._use(spot)
        return "break"

    def _choose(self, step: int) -> str:
        """Up and Down move the dot; where there is none they go on as Tab does."""
        keys = [c[0] for c in self.view.choices]
        if not keys:
            return self._go(step)
        self._chosen = keys[max(0, min(len(keys) - 1, (keys.index(self._chosen) if self._chosen in keys else 0) + step))]
        self._at = next((s.key for s in self.spots if s.kind == "choice" and s.part == self._chosen), self._at)
        self._draw()
        return "break"

    # ---- pressing ----------------------------------------------------------------------------------------------------------------------

    def _use(self, spot: Spot) -> None:
        if spot.kind == "choice":
            self._chosen = spot.part
            self._draw()
        elif spot.kind == "row":
            self._offer(spot)
        else:
            self._do(spot.action, spot.part)

    def _do(self, action: str, part: str) -> None:
        self.act(action, self._chosen if self.view.choices and action == "use" else part)

    def _offer(self, spot: Spot) -> None:
        """What one can do with a part, in a small menu under its row: nothing of 6 GB is loaded or deleted by one stray click."""
        menu = tk.Menu(self.cv, tearoff=False, background=FACE, foreground=TEXT, activebackground=ACTIVE, activeforeground=MINT, bd=0, font=self.fonts["body"])
        menu.add_command(label=spot.words, command=lambda: self.act(spot.action, spot.part))
        x, y = px((round(spot.x + 24), round(spot.y + spot.h)))
        cw.popup(self.cv, menu, offset=(x, y - round(self.cv.canvasy(0))))

    # ---- hints ----------------------------------------------------------------------------------------------------------------------------

    def _tip(self, event: Any) -> str:
        """What a button does. In the card it is a hint like every other one of Roodini's, with the way to its place in the guide (F1);
        before PhotoCraft there is no F1."""
        spot = self._spot(event) if event is not None else None
        words = self.view.tips.get(spot.action) or w.HINT.get(spot.action, "") if spot else ""
        if spot is not None and spot.action in letters.STEP:
            return hint("size." + spot.action)
        if not words or self.window:
            return words
        lesson = self.view.key.startswith(("sky.", "person.")) or spot.action == "demo"
        return Hint(words, spot.words, topic="first-removal" if lesson else "install")

    def _tip_area(self, x: int, y: int) -> tuple | None:
        spot = next((s for s in self.spots if near(s.bounds, self._on_page(x, y), 0)), None)
        if spot is None:
            return None
        left, top, wide, high = px(tuple(round(v) for v in spot.bounds))
        return left, top - round(self.cv.canvasy(0)), wide, high


class _Slider(tk.Canvas):
    """A slim scrollbar in our colours, at the right edge of what it scrolls. Away while everything is in sight."""

    def __init__(self, parent: tk.Misc, view: Callable[..., Any], under: str = BG) -> None:
        super().__init__(parent, width=px(6), height=1, bg=under, bd=0, highlightthickness=0, cursor="arrow")
        self.view, self.span, self.grip = view, (0.0, 1.0), 0.0
        self.wanted = True  # False: all of it has room, whatever Tk says before the window has its size
        self.no_drag = True
        self.bind("<Configure>", lambda _e: self._paint())
        self.bind("<ButtonPress-1>", self._take)
        self.bind("<B1-Motion>", lambda e: self.view("moveto", (e.y - self.grip) / max(1, self.winfo_height())))

    def set(self, first: Any, last: Any) -> None:
        self.span = float(first), float(last)
        if self.span == (0.0, 1.0) or not self.wanted:
            self.place_forget()
        elif not self.winfo_manager():
            self.place(relx=1, x=-px(2), y=px(3), anchor="ne", relheight=1, height=-px(6))
        self._paint()

    def _paint(self) -> None:
        self.delete("all")
        high = self.winfo_height()
        top, bottom = (round(v * high) for v in self.span)
        self.image = ui.rrect(px(6), max(px(18), bottom - top), px(6) / 2, UNDERLINE, str(self.cget("bg")))
        self.create_image(0, min(top, high - max(px(18), bottom - top)), image=self.image, anchor="nw")

    def _take(self, event: Any) -> None:
        self.grip = event.y - self.span[0] * self.winfo_height()


class _Small(tk.Canvas):
    """One more button in the look of the others, for the box under the page. ``command`` returns its words from then on."""

    def __init__(self, parent: tk.Misc, words: str, command: Callable[[], str], font: tkfont.Font) -> None:
        self.words, self.command, self.font = words, command, font
        self.wide = font.measure("Copied") + px(24)
        super().__init__(parent, width=self.wide, height=px(30), bg=BG, bd=0, highlightthickness=0, takefocus=1, cursor="hand2")
        self.no_drag = True
        self.face = FACE
        for sequence, face in (("<Enter>", HOVER), ("<Leave>", FACE), ("<ButtonPress-1>", ACTIVE)):
            self.bind(sequence, lambda _e, face=face: self._paint(face))
        self.bind("<ButtonRelease-1>", lambda e: self._use(0 <= e.x < self.wide and 0 <= e.y < px(30)))
        for key in ("<Return>", "<space>"):
            self.bind(key, lambda _e: self._use(True))
        for change in ("<FocusIn>", "<FocusOut>"):
            self.bind(change, lambda _e: self.after_idle(self._paint, self.face))
        self._paint(FACE)

    def _paint(self, face: str) -> None:
        self.face = face
        self.delete("all")
        ring = MINT if self.focus_displayof() is self else None
        self.image = ui.rrect(self.wide, px(30), 8 * scale.SCALE, face, BG, ring, max(1, px(1)))
        self.create_image(0, 0, image=self.image, anchor="nw")
        self.create_text(self.wide / 2, px(15), text=self.words, font=self.font, fill=TEXT)

    def _use(self, inside: bool) -> str:
        if inside:
            self.words = self.command()
        self._paint(HOVER if inside else FACE)
        return "break"


class _Page:
    """One layout of a screen: goes down the page and notes what stands where. In design pixels."""

    def __init__(self, drawn: Drawn) -> None:
        self.d, self.v = drawn, drawn.view
        self.specs: list[tuple] = []
        self.spots: list[Spot] = []
        self.pad, self.inner, self.right = drawn.pad, drawn.inner, drawn.width - drawn.pad

    # tools

    def measure(self, words: str, font: str = "body") -> float:
        return unpx(self.d.fonts[font].measure(words))

    def text(self, x: float, y: float, words: str, font: str = "body", color: str = TEXT, anchor: str = "w") -> None:
        """One line; ``y`` is its middle."""
        self.specs.append(("text", x, y, words, font, color, anchor))

    def wrap(self, x: float, y: float, words: str, width: float, font: str = "body", color: str = TEXT, step: float = 19) -> float:
        """Lines from ``y`` on, ``step`` apart. Returns where the next thing may begin."""
        for line in wrapped(words, self.d.fonts[font], px(round(width))):
            self.text(x, y + step / 2, line, font, color)
            y += step
        return y

    def box(self, x: float, y: float, width: float, height: float, fill: str, radius: float = 8, line: str | None = None, thick: int = 1, under: str = BG) -> None:
        self.specs.append(("box", x, y, round(width), round(height), fill, radius, line, thick, under))

    def bar(self, y: float, share: float, color: str = MINT) -> None:
        self.specs.append(("bar", self.pad, y, self.inner, 5, max(0.0, min(1.0, share)), color))

    def spot(self, kind: str, action: str, part: str, words: str, x: float, y: float, width: float, height: float) -> str:
        """Note something to press; answers how it looks now: down, over, ring (the keyboard is on it) or ""."""
        s = Spot(kind, action, part, words, x, y, width, height)
        self.spots.append(s)
        if self.d._down == s.key:
            return "down"
        if self.d._ring and self.d._at == s.key and self.d.has_keyboard():
            return "ring"
        return "over" if self.d._hover == s.key and self.d._down is None else ""

    # the page

    def fill(self) -> float:
        y = self.title(16 if self.d.window else 11)
        y = self.rows(y)
        y = self.lines(y)
        y = self.choices(y)
        y = self.table(y)
        if self.v.fraction is not None:
            self.bar(y + 5, self.v.fraction)
            y += 20
        y = self.steps(y)
        y = self.letters(y)
        y = self.buttons(y)
        y = self.links(y)
        y = self.foot(y)
        return round(y + (self.pad - 4 if self.d.window else 8))

    def title(self, y: float) -> float:
        if self.d.window:
            return self.wrap(self.pad, y, self.v.title, self.inner - (26 if self.d.cross else 0), "head", step=28) + 8
        bottom = self.wrap(self.pad, y, self.v.title, self.inner - (22 if self.d.cross else 0), "bold") + 8
        if self.d.cross:
            x = self.d.width - 32
            look = self.spot("cross", "close", self.v.part, "", x, y - 3, 26, 26)
            if look:
                self.box(x, y - 3, 26, 26, HOVER if look != "down" else FACE, 7, MINT if look == "ring" else None)
            self.specs.append(("icon", x + 6, y + 3, "close", 14, TEXT if look else DIM, BG if not look else HOVER if look != "down" else FACE))
        return bottom

    def rows(self, y: float) -> float:
        for i, (part, name, state, act, _fraction) in enumerate(self.v.rows):
            mark = self.v.marks[i] if i < len(self.v.marks) else ""
            beside = self.measure(name) + 18 + 14 + self.measure(state, "tiny") <= self.inner
            height = 24 if beside else 40
            under = BG
            if act:
                look = self.spot("row", act[0], part, act[1], self.pad - 6, y, self.inner + 12, height)
                if look:
                    under = HOVER if look != "down" else FACE
                    self.box(self.pad - 6, y, self.inner + 12, height, under, 7, MINT if look == "ring" else None)
            color = MARKS[mark]
            self.specs.append(("dot", self.pad, y + 9, 8, color if mark else LINE, under))
            self.text(self.pad + 18, y + 12, name, color=TEXT if mark or under != BG else DIM)
            if beside:
                self.text(self.right, y + 12.5, state, "tiny", color, "e")
            else:
                self.text(self.pad + 18, y + 28, state, "tiny", color)
            y += height
        return y + (7 if self.v.rows else 0)

    def lines(self, y: float) -> float:
        for i, words in enumerate(self.v.lines):
            tone = self.v.tones[i] if i < len(self.v.tones) else ""
            y = self.wrap(self.pad, y, words, self.inner, "bold" if tone == "strong" else "body", WARN if tone == "amber" else TEXT) + 6
        return y

    def choices(self, y: float) -> float:
        """Rows with a dot, one of them chosen."""
        for key, name, second, *_more in self.v.choices:
            on = key == self.d._chosen
            under = [line for line in wrapped(second, self.d.fonts["tiny"], px(self.inner - 26))] if second else []
            names = wrapped(name, self.d.fonts["body"], px(self.inner - 26))
            height = 19 * len(names) + 16 * len(under) + 10
            look = self.spot("choice", "choose", key, name, self.pad - 6, y, self.inner + 12, height)
            face = BG if not look else HOVER if look != "down" else FACE
            if look:
                self.box(self.pad - 6, y, self.inner + 12, height, face, 7, MINT if look == "ring" else None)
            self.box(self.pad, y + 8, 15, 15, face, 7.5, MINT if on else UNDERLINE, 2 if on else 1, face)
            self.specs.append(("dot", self.pad + 4, y + 12, 7, MINT if on else face, face))
            at = y + 5
            for line in names:
                self.text(self.pad + 26, at + 9.5, line, color=TEXT)
                at += 19
            for line in under:
                self.text(self.pad + 26, at + 8, line, "tiny", DIM)
                at += 16
            y += height
        return y + (6 if self.v.choices else 0)

    def table(self, y: float) -> float:
        """What gets installed: each thing with its size, and below it where it comes from and its license. Names and licenses lead to
        their pages."""
        for key, name, size, source, license_ in self.v.table:
            room = self.inner - (self.measure(size, "tiny") + 12 if size else 0)
            names = wrapped(name, self.d.fonts["body"], px(round(room)))
            wide = max(self.measure(line) for line in names)
            look = self.spot("link", "link", key, name, self.pad, y, wide, 19 * len(names)) if key else ""
            for i, line in enumerate(names):
                self.text(self.pad, y + 9.5 + 19 * i, line, color=MINT if look else TEXT)
            if size:
                self.text(self.right, y + 10, size, "tiny", DIM, "e")
            y += 19 * len(names)
            self.text(self.pad, y + 7, source + " · ", "tiny", DIM)
            x, wide = self.pad + self.measure(source + " · ", "tiny"), self.measure(license_, "tiny")
            look = self.spot("link", "link", key + ".license", license_, x, y, wide, 15)
            self.link(x, y + 7, license_, wide, look)
            y += 21
        for words in self.v.below:
            y = self.wrap(self.pad, y + 4, words, self.inner, "tiny", DIM, 15)
        return y + (4 if self.v.table else 0)

    def link(self, x: float, y: float, words: str, wide: float, look: str) -> None:
        self.text(x, y, words, "tiny", MINT if look else DIM)
        self.specs.append(("rule", x, y + 8, wide, MINT if look else UNDERLINE))

    def steps(self, y: float) -> float:
        """1 Paint, 2 Remove, 3 Keep: under a lesson's words, the one that is on lit."""
        _task, _, step = self.v.key.partition(".")
        if step not in STEP:
            return y
        x = self.pad
        for i, words in enumerate(w.CHIPS):
            on = i == STEP[step]
            wide = self.measure(words, "bold") + 20  # as wide lit as not, so nothing moves when the next one is on
            self.box(x, y + 3, wide, 26, ACTIVE if on else BG, 13, MINT if on else LINE)
            self.text(x + wide / 2, y + 16, words, "bold" if on else "body", MINT if on else DIM, "center")
            x += wide + 8
        return y + 39

    def buttons(self, y: float) -> float:
        v = self.v
        if v.main:
            words = next((c[4] for c in v.choices if c[0] == self.d._chosen and len(c) > 4 and c[4]), v.main[1])
            wide = self.inner if not self.d.window or v.key in ("plan", "plan_way") else self.measure(words, "bold") + 32
            look = self.spot("main", v.main[0], v.part, words, self.pad, y + 4, wide, 36)
            self.box(self.pad, y + 4, wide, 36, PRESSED if look == "down" else BRIGHT if look == "over" else MINT, 8, TEXT if look == "ring" else None, 2)
            self.text(self.pad + wide / 2, y + 22, words, "bold", DARK, "center")
            y += 49
        elif v.more and v.fraction is None and v.key.partition(".")[2] not in STEP:
            y += 3  # right under the text it would look squeezed
        x = self.pad
        for action, words in v.more:
            wide = self.measure(words) + 24
            if x > self.pad and x + wide > self.right:
                x, y = self.pad, y + 38
            look = self.spot("more", action, v.part, words, x, y + 2, wide, 30)
            self.box(x, y + 2, wide, 30, ACTIVE if look == "down" else HOVER if look == "over" else FACE, 8, MINT if look == "ring" else None)
            self.text(x + wide / 2, y + 17, words, "body", TEXT, "center")
            x += wide + 8
        return y + (42 if v.more else 2)

    def links(self, y: float) -> float:
        x = self.pad
        for action, words in self.v.links:
            wide = self.measure(words, "tiny")
            if x > self.pad and x + wide > self.right:
                x, y = self.pad, y + 22
            look = self.spot("link", action, self.v.part, words, x, y, wide, 18)
            self.link(x, y + 9, words, wide, look)
            x += wide + 18
        return y + (26 if self.v.links else 0)

    def letters(self, y: float) -> float:
        """The question whether the letters are too small. Not in the smallest type: it is for somebody who cannot read that. Over the
        buttons: at the next size there is nothing to press where the pointer rests, and not Skip."""
        if not self.v.letters:
            return y
        question, *ways = self.v.letters
        x = self.pad
        self.text(x, y + 11, question, "body", DIM)
        x += self.measure(question) + 12
        for action, words in ways:
            wide = self.measure(words)
            look = self.spot("link", action, "", words, x - 5, y, wide + 10, 23)
            self.text(x, y + 11, words, "body", MINT if look else TEXT)
            self.specs.append(("rule", x, y + 20, wide, MINT if look else UNDERLINE))
            if look == "ring":
                self.box(x - 5, y, wide + 10, 23, BG, 7, MINT)
                self.text(x, y + 11, words, "body", MINT)
            x += wide + 16
        if not self.v.keys:
            return y + 31
        y += 25
        for line in self.v.keys.split("\n"):  # what else helps whoever needs larger letters
            y = self.wrap(self.pad, y, line, self.inner, color=DIM)
        return y + 8

    def foot(self, y: float) -> float:
        if not self.v.foot:
            return y
        words, share, amber = self.v.foot
        self.specs.append(("rule", self.pad, y + 1, self.inner, LINE))
        self.bar(y + 13, share, WARN if amber else MINT)
        return self.wrap(self.pad, y + 24, words, self.inner, "tiny", WARN if amber else DIM, 16) + 2


def wrapped(words: str, font: Any, width: int) -> list[str]:
    """``words`` in lines of at most ``width`` screen pixels. A path or an address that is longer than a line breaks after a separator. No
    single word is left alone in the last line."""
    lines, line = [], ""
    for word in words.split():
        trial = f"{line} {word}" if line else word
        if font.measure(trial) <= width:
            line = trial
            continue
        if line:
            lines.append(line)
        while font.measure(word) > width and len(word) > 1:
            fits = next(n for n in range(len(word) - 1, 0, -1) if n == 1 or font.measure(word[:n]) <= width)
            cut = max((word.rfind(sign, 0, fits) + 1 for sign in "\\/.-_"), default=0)
            cut = cut if cut > fits // 2 else fits
            lines.append(word[:cut])
            word = word[cut:]
        line = word
    if lines and line and " " not in line and lines[-1].count(" ") > 1:
        start, _, last = lines[-1].rpartition(" ")
        if font.measure(f"{last} {line}") <= width:
            lines[-1], line = start, f"{last} {line}"
    return [*lines, line] if line else lines


def _picture(kind: str, what: list) -> Any:
    """The picture of a spec, in the screen's pixels."""
    if kind == "box":
        wide, high, fill, radius, line, thick, under = what
        return ui.rrect(px(wide), px(high), radius * scale.SCALE, fill, under, line, max(1, px(thick)))
    if kind == "dot":
        size, color, under = what
        return ui.dot(color, under, px(size))
    if kind == "icon":
        name, size, color, under = what
        return ui.icon(name, color, px(size), under)
    wide, high, share, color = what
    return ui.photo(bar_image(px(round(wide)), px(high), share, color))


def bar_image(wide: int, high: int, share: float, color: str) -> Image.Image:
    """The track, and on it as much as is done. Not kept: every step of a bar is another picture."""
    fine = ui.SS
    image = Image.new("RGB", (wide * fine, high * fine), BG)
    pen = ImageDraw.Draw(image)
    for part, fill in ((wide, LINE), (max(high, round(wide * share)) if share > 0 else 0, color)):
        if part:
            pen.rounded_rectangle((0, 0, part * fine - 1, high * fine - 1), high * fine / 2, fill)
    return image.resize((wide, high), Image.BOX)


def _fonts(parent: tk.Misc) -> dict[str, tkfont.Font]:
    """The app's type, and one larger size for the window's title."""
    f = ui.fonts(parent)
    head = getattr(f, "head", None)
    if head is None:
        given = f.bold.actual()
        head = f.head = f.sized(tkfont.Font(parent, family=f.bold.cget("family"), weight=given["weight"], size=-px(20)), 20)
    return {"body": f.body, "bold": f.bold, "tiny": f.tiny, "small": f.small, "head": head}
