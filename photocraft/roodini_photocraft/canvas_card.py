# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Keyboard-capable owned windows for the Canvas tools. No input layer over the image."""

import sys
import time
import tkinter as tk

from . import canvas_widgets as cw
from . import nearest, ui
from .canvas_strip import BG, DIM, LINE, SETTLE, SLACK, moved
from .howto import hint
from .scale import px

# Put first in the bind tags of every widget of a card that is settling, so a press
# reaches neither the button under it nor the card's own drag handling.
SETTLING = "RoodiniSettling"
CONTROLS = ("Button", "TButton", "Checkbutton", "Entry", "Text", "Scale")
FIELDS = ("Entry", "Text", "Spinbox", "TEntry", "TCombobox", "TSpinbox")
ARROWS = {"Up": -1, "Left": -1, "Down": 1, "Right": 1}  # Home and End as well (Card._arrow_key): from one control of a card to the next


def _card_of(event):
    widget = getattr(event, "widget", None)
    try:
        top = widget.winfo_toplevel()
    except (AttributeError, KeyError, tk.TclError):
        return None
    return getattr(top, "roodini_card", None)


def _swallow_press(event):
    card = _card_of(event)
    if card is None:
        return None
    # A press whose release never came (the card was hidden meanwhile) must not eat the next click.
    card.swallowed = card.settling()
    return "break" if card.swallowed else None


def _swallow_rest(event):
    card = _card_of(event)
    return "break" if card is not None and card.swallowed else None


def _swallow_release(event):
    card = _card_of(event)
    if card is not None and card.swallowed:
        card.swallowed = False
        return "break"
    return None


def _tagged(widget):
    if SETTLING not in widget.bindtags():
        widget.bindtags((SETTLING, *widget.bindtags()))
    for child in widget.winfo_children():
        _tagged(child)


def _enabled(widget):
    try:
        return str(widget.cget("state")) != "disabled"
    except tk.TclError:
        return False


def _controls(parent):
    """What can have the keyboard in ``parent``, in the order Tab goes through it."""
    for child in parent.winfo_children():
        if child.winfo_manager():
            kind, takes = child.winfo_class(), str(child.cget("takefocus"))
            if (kind in CONTROLS and takes != "0" and _enabled(child)) or (kind == "Canvas" and takes == "1"):
                yield child
            else:
                yield from _controls(child)


class Card:
    """A floating group with a measured content area and a draggable frame."""

    def __init__(self, ws, name, build):
        self.ws, self.name, self.bar = ws, name, ws.bar
        self.window = w = tk.Toplevel(ws.bar.root, bg=LINE)
        w.withdraw()
        title = name.removeprefix("panel:")
        title = {"engine": "Computer", "fill": "Edit", "refine": "Refine selection", "held": "Results",
                 "said": "Remove"}.get(
            title, title.title())
        w.title("Roodini · " + title)
        if isinstance(getattr(self.bar, "mac_menu", None), tk.Menu):
            w.configure(menu=self.bar.mac_menu)
        if w.tk.call("tk", "windowingsystem") == "aqua":
            # Native buttons use the window's appearance even on a dark Tk frame.
            try:
                w.attributes("-appearance", "dark")
            except tk.TclError:
                pass
        w.resizable(False, False)
        ui.make_borderless(w)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.roodini_card = self
        root = ws.bar.root
        if not getattr(root, "_roodini_settling", False):
            root._roodini_settling = True
            root.bind_class(SETTLING, "<ButtonPress>", _swallow_press)
            root.bind_class(SETTLING, "<B1-Motion>", _swallow_rest)
            root.bind_class(SETTLING, "<ButtonRelease>", _swallow_release)
        self.point = self.press = self.cleanup = self.refresh = None
        self.tap = None  # a press on an enabled control: (where, the control)
        self.turns = None  # the results' card: an arrow key shows another result (result_keys)
        self.settle_until = 0.0
        self.grew_at = None  # where the pointer rested as this card came at another size (letters.back): until it has moved no press counts
        self.swallowed = False
        self.attached = None
        self.pinned = bool(self.bar.prefs.get("canvasPin_" + name, False))
        self.size = None
        self.shows = 0  # how much of it is in sight, in height. Tk says one pixel of a card that has come this moment
        # The most height the layout gives it (screen pixels, canvas_layout.room), so a card as tall as the window
        # stays off the tools' row and scrolls instead; None: the window's height.
        self.room = None
        self.closed = False
        self.viewport = view = tk.Canvas(w, bg=BG, bd=0, highlightthickness=0, width=1, height=1)
        view.pack(padx=1, pady=1, fill="both", expand=True)
        self.body = tk.Frame(view, bg=BG, bd=0)
        self.item = view.create_window(0, 0, anchor="nw", window=self.body)
        self.vertical = cw.ScrollBar(w, orient="vertical", command=view.yview, width=px(11))
        self.horizontal = cw.ScrollBar(w, orient="horizontal", command=view.xview, width=px(11))
        self.titled, self.above = "", None  # its title (cw.header), and the frame that shows it again while it scrolls
        view.configure(yscrollcommand=self._scrolled, xscrollcommand=self.horizontal.set)
        # Binding to the toplevel includes descendants, even dynamically inserted rows.
        w.bind("<ButtonPress-1>", self.down, add="+")
        w.bind("<B1-Motion>", self.motion, add="+")
        w.bind("<ButtonRelease-1>", self.up, add="+")
        w.bind("<<ContextMenu>>", self.context_menu, add="+")
        w.bind("<MouseWheel>", self.wheel, add="+")
        w.bind("<Escape>", self.escape, add="+")
        for key, direction in (("<Prior>", -1), ("<Next>", 1)):
            w.bind(key, lambda event, direction=direction: self._page_key(event, direction), add="+")
        for key in (*ARROWS, "Home", "End"):
            w.bind(f"<{key}>", self._arrow_key, add="+")
        for key in ("<Tab>", "<Shift-Tab>", *(("<ISO_Left_Tab>",) if w.tk.call("tk", "windowingsystem") == "x11" else ())):
            w.bind(key, self._tab, add="+")
        w.bind("<FocusIn>", self.into_sight, add="+")
        try:
            self.refresh = build(self)
        except Exception:
            self.destroy()
            raise

    def settling(self):
        if self.grew_at is not None:
            if not moved(self.grew_at, self.bar.root.winfo_pointerxy(), SLACK):
                return True
            self.grew_at = None
        return time.monotonic() < self.settle_until

    def settle(self, seconds):
        """Ignore presses on this card for ``seconds``, as when it appears under a resting pointer."""
        self.settle_until = max(self.settle_until, time.monotonic() + seconds)
        _tagged(self.window)

    def escape(self, event):
        """Esc leaves a text field, then closes a panel or notice. On a work card it stops a running
        job, as Cancel does. It never hides Roodini: the logo, the close button and the shortcut do."""
        keys = getattr(self.ws, "keys", None)
        if self.closed or (keys is not None and not keys.escape_counts(self.window)):
            return "break"
        widget = getattr(event, "widget", None)
        try:
            typing = widget is not None and widget.winfo_class() in FIELDS
        except (AttributeError, tk.TclError):
            typing = False
        if typing:
            self.window.focus_set()
        elif self.ws.side is self or self.ws.toast is self or getattr(self.ws, "guide", None) is self:
            self.close()
        else:
            self.ws.escape()
        return "break"

    order = None  # how Tab goes through the controls where that is not from left to right: a function of them all, for what was just offered
    instead = None  # a function that gives the control the keyboard goes to when the one that had it goes away, or None for the nearest
    stop = None  # a button that ends what goes on here, on a card where that is no job (Select's Cancel); canvas_keys
    rests = None  # whether its buttons wait for something and work in a moment (canvas_keys): then a function that says so
    own_escape = None  # what Esc does here first, for a card with something of its own to take back, given an event

    def end(self):
        """Esc while PhotoCraft has the keyboard (canvas_keys): as in the card itself, off its text fields."""
        if self.own_escape is not None:
            self.own_escape(None)
        else:
            self.close()

    def controls(self):
        """All that can have the keyboard here, in the order Tab goes through it."""
        found = list(_controls(self.body))
        return self.order(found) if self.order is not None else found

    def nearest_to(self, box):
        """The control that is nearest to where another one was, or ``first`` where nobody knows."""
        found = [(part, at) for part in self.controls() if (at := nearest.box_of(part)) is not None] if box is not None else []
        return found[nearest.nearest(box, [at for _part, at in found])][0] if found else self.first()

    def first(self):
        """The control the keyboard goes to when it comes into this card (canvas_keys): what its builder has named
        (``wants``), its text field, or the first one under its title."""
        wants = getattr(self, "wants", None)
        for named in (wants, getattr(self, "field", None)):
            if named is not None and named.winfo_exists() and named.winfo_manager() and _enabled(named):
                return named
        # Not tk_focusNext: a card that has come this moment is not on the screen yet for Tk, and has nothing to go to.
        head = getattr(self, "heading", None)
        found = [part for part in _controls(self.body) if part.master is not head]
        return next(iter(found or _controls(self.body)), None)

    def pin_toggle(self):
        """Keep this panel open when switching tools, or this menu after choosing (its right-click menu)."""
        self.pinned = not self.pinned
        self.bar.prefs["canvasPin_" + self.name] = self.pinned
        self.bar._save_prefs()

    def close(self):
        if self.ws.side is self:
            self.ws.panel(None)
        elif self.ws.toast is self:
            self.ws.notice("")
        elif getattr(self.ws, "said", None) is self:
            self.ws.dismiss()  # the Remove bar's line (canvas_say.dock): it goes, the bar stays
        elif getattr(self.ws, "guide", None) is self:
            from . import guide_card  # it draws on this card: imported here, not at the top

            guide_card.close(self)
        else:
            self.ws.fold()

    def _keyboard_leaves(self):
        """Before the window goes (canvas_keys)."""
        keys = getattr(self.ws, "keys", None)
        if keys is not None and keys.inside is self:
            keys.leaves()

    def destroy(self):
        if self.closed:
            # A retired card keeps its window until the card that replaced it has settled.
            if self.window.winfo_exists():
                self.window.destroy()
            return
        self._keyboard_leaves()
        self.closed = True
        try:
            if self.cleanup:
                self.cleanup()
        finally:
            self.window.destroy()

    def retire(self):
        """Close the card but leave its window where it is, greyed and deaf to presses, so that a
        second click meant for it reaches neither PhotoCraft's picture nor the card taking its place.
        ``destroy`` removes the window later. False if the card was already closed."""
        if self.closed:
            return False
        self._keyboard_leaves()
        self.closed = True
        self.press = self.tap = None
        ui.hide_tip(self.window)
        try:
            if self.cleanup:
                self.cleanup()
        finally:
            self.settle_until = float("inf")
            _tagged(self.window)
            try:
                focus = self.window.focus_get()
                if focus is not None and focus.winfo_toplevel() is self.window:
                    self.window.focus_set()  # typing must not reach a field that is going away
            except (KeyError, tk.TclError):
                pass
            stack = [self.body]
            while stack:
                widget = stack.pop()
                stack.extend(widget.winfo_children())
                if isinstance(widget, (tk.Button, tk.Checkbutton)):
                    try:
                        widget.configure(state="disabled")
                    except tk.TclError:
                        pass
        return True

    def measure(self):
        # The scrollbars are only needed if a user resizes below the compact layout.
        self.body.update_idletasks()
        return self._fit()

    def _fit(self, preferred=None, footer=0):
        width, height = self.body.winfo_reqwidth(), self.body.winfo_reqheight()
        max_w, max_h = max(px(80), self.ws.width - px(12)), max(px(80), self.ws.height - px(16) - footer)
        if getattr(self, "room", None):
            max_h = min(max_h, max(px(80), self.room - footer))
        bar = px(13)  # a scrollbar's room
        v = bar if height + 2 > max_h else 0
        h = bar if width + v + 2 > max_w else 0
        if height + h + 2 > max_h:
            v = bar
        if preferred:
            width = max(width, min(max_w, preferred[0]) - v - 2)
            height = max(height, min(max_h, preferred[1] - footer) - h - 2)
        ww, hh = min(width + v + 2, max_w), min(height + h + 2, max_h)
        size = ww, hh + footer
        measured = width, height, size
        if measured != getattr(self, "measured", None):
            self.measured = measured
            self.size = size
            self.shows = hh - h - 2
            if preferred:
                self.viewport.itemconfigure(self.item, width=width, height=height)
            self.viewport.configure(scrollregion=(0, 0, width, height))
            self.viewport.pack_configure(padx=(1, 1 + v), pady=(1, 1 + h + footer))
            if v:
                self.vertical.place(x=ww - v - 1, y=1, width=v, height=hh - h - 2)
            else:
                self.vertical.place_forget()
            if h:
                self.horizontal.place(x=1, y=hh - h - 1, height=h, width=ww - v - 2)
            else:
                self.horizontal.place_forget()
        return size

    def place(self, point):
        self.point = point
        w, h = self.size
        self.window.geometry(f"{w}x{h}+{point[0]}+{point[1]}")
        self._straightened = 0

    def straighten(self):
        """Back to its place, if the window is not there. Windows tells Tk where a window was just raised, and Tk then
        forgets the place it was given in the meantime: live, the card of Edit lay over the tools' row for good. A few
        times at most, in case a screen reports other figures than the ones asked for."""
        if sys.platform != "win32" or self.point is None or self._straightened >= 3 or not self.window.winfo_viewable():
            return
        if (self.window.winfo_rootx(), self.window.winfo_rooty()) != tuple(self.point):
            tries = self._straightened + 1
            self.place(self.point)
            self._straightened = tries

    def show(self, point):
        new = self.point is None
        self.place(point)
        tether = self.bar.tether
        if self.bar.tied and self.attached != tether.hwnd:
            if not tether.attach(self.window):
                raise RuntimeError("PhotoCraft is unavailable")
            self.window.attributes("-topmost", False)
            self.attached = tether.hwnd
        elif not self.bar.tied:
            self.window.attributes("-topmost", True)
        if new:
            self.window.deiconify()
            self.window.lift()
            w, h = self.size
            if self.ws.under_pointer((point[0], point[1], w, h)):
                # A click meant for what was here a moment ago must not press this card's controls.
                self.settle(SETTLE)

    def put_away(self):
        """Out of sight, with everything on it: ``show`` brings it back."""
        self.cancel_drag()
        self.point = None
        self.window.withdraw()

    def wheel(self, event):
        if self.vertical.winfo_manager() and event.delta:
            self.viewport.yview_scroll(-1 if event.delta > 0 else 1, "units")
            return "break"
        return None

    # a card with more than it shows ----------------------------------------------------------------------------------

    @property
    def scrolls(self):
        """Whether there is more on it than it shows now."""
        return not self.closed and self.point is not None and bool(self.vertical.winfo_manager())

    def page(self, direction):
        """Page Up (-1) or Page Down (1), with the keyboard here or, while the pointer is over the card, in PhotoCraft
        (canvas_keys)."""
        self.viewport.yview_scroll(direction, "pages")

    def _page_key(self, event, direction):
        widget = event.widget
        # A box of several lines, a list or a slider has pages of its own.
        if self.scrolls and isinstance(widget, tk.Misc) and widget.winfo_class() not in ("Text", "Listbox", "Scale"):
            self.page(direction)
            return "break"
        return None

    def _scrolled(self, first, last):
        """What it shows has moved. Its title and its cross go out of sight with the rest of it, so they stand again at
        its top from the first pixel on: whoever has read to the end finds the way out, and what they were reading."""
        self.vertical.set(first, last)
        if self.titled and self.vertical.winfo_manager() and float(first) > 0:
            if self.above is None:
                self.above = tk.Frame(self.window, bg=BG, bd=0)
                head = cw.heading(self.above, self.titled, self.close)
                for add in self.in_title:
                    add(head)
                for child in self.above.winfo_children():
                    for part in child.winfo_children():
                        if isinstance(part, tk.Button):
                            part.configure(takefocus=0)  # Tab goes to the first one, which comes into sight for it
            if not self.above.winfo_manager():
                self.above.place(x=1, y=1, width=max(1, self.size[0] - px(13) - 2))
                self.above.lift()
        elif self.above is not None:
            self.above.place_forget()

    def _arrow_key(self, event):
        """The arrows go where they point (nearest.towards), and from the top of the tool's card or of the Remove bar's line back up
        to the toolbar. Left and Right go on in the next row, as Tab does. Home and End go to the first and the last one under the
        title. A text field, a slider and whatever else has a use for them itself keeps them; out of a field of one line Up and Down lead
        whoever walks with the keyboard."""
        if self.turns is not None and self.turns(event):
            return "break"
        here, step, upright = event.widget, ARROWS.get(event.keysym), event.keysym in ("Up", "Down")
        own = here is not self.window and isinstance(here, tk.Misc) and (
            (here.winfo_class() in (*FIELDS, "Scale", "TScale", "Listbox") and not (upright and here.winfo_class() == "Entry" and self.ws.keys.walking))
            or here.bind(f"<{event.keysym}>"))
        found = [] if own or self.closed else self.controls()
        if not found:
            return None
        if step is None:
            head = getattr(self, "heading", None)
            found = [part for part in found if part.master is not head] or found
            there = found[0 if event.keysym == "Home" else -1]
        elif here not in found:  # on none of them yet
            there = (self.first() or found[0]) if step > 0 else found[-1]
        else:
            there, known = self._points_at(here, found, event.keysym)
            under = self in (self.ws.main, self.ws.said, self.ws.guide)  # the toolbar lies over it
            if there is None and under and step < 0 and (upright or here is found[0]) and self.ws.keys.back_up():
                return "break"
            if there is None and upright and known:
                if under:
                    return "break"  # there is nothing that way
                there = found[-1 if step < 0 else 0]  # a panel goes round
            there = there or found[(found.index(here) + step) % len(found)]  # a row goes on in the next one
        there.focus_set()
        self.ws._hand_on_keys(event)  # as with Tab: PhotoCraft does not get the keyboard back meanwhile
        return "break"

    @staticmethod
    def _points_at(here, found, key):
        """(the control the arrow key points at from ``here``, or None; whether that is known: a card that has just come has no places)."""
        others = [(part, box) for part in found if part is not here and (box := nearest.box_of(part)) is not None]
        mine = nearest.box_of(here)
        at = nearest.towards(mine, [box for _part, box in others], key) if mine is not None else None
        return others[at][0] if at is not None else None, mine is not None

    def _tab(self, event):
        """Tab, where the card has an order of its own (``order``)."""
        found = self.controls() if self.order is not None and not self.closed else []
        if not found:
            return None
        back = event.keysym == "ISO_Left_Tab" or bool(event.state & 0x1)
        if event.widget in found:
            there = found[(found.index(event.widget) + (-1 if back else 1)) % len(found)]
        else:
            there = found[-1] if back else self.first() or found[0]
        there.focus_set()
        if isinstance(there, tk.Entry):
            there.selection_range(0, "end")
        self.ws._hand_on_keys(event)
        return "break"

    def into_sight(self, event):
        """The keyboard has come to a control that may be out of sight: Tab walks through all of the card."""
        widget = event.widget
        if isinstance(widget, tk.Misc) and str(widget).startswith(str(self.body) + "."):
            self.show_part(widget)

    def show_part(self, widget):
        """Scroll as far as it needs to have all of ``widget`` in sight."""
        if not self.scrolls:
            return
        room, whole = self.shows, self.body.winfo_height()
        top = widget.winfo_rooty() - self.body.winfo_rooty()
        bottom, here = top + widget.winfo_height(), self.viewport.canvasy(0)
        above = self.above.winfo_reqheight() if self.above is not None else px(40)  # the title stands over its first lines
        if whole > 0 and (top < here + above or bottom > here + room):
            place = top - above - px(6) if top < here + above else bottom - room + px(6)
            self.viewport.yview_moveto(max(0, place) / whole)

    def context_menu(self, event):
        if not self.closed and isinstance(event.widget, (tk.Frame, tk.Label, tk.Button, tk.Checkbutton)):
            self.ws.context_menu(self.name, event.widget, event)

    def down(self, event):
        hit = event.widget
        if not self.point or not (isinstance(hit, (tk.Label, tk.Frame, tk.Button, tk.Checkbutton)) or hasattr(hit, "no_drag")):
            return
        if getattr(hit, "no_drag", False):
            return
        if isinstance(hit, (tk.Button, tk.Checkbutton)) and _enabled(hit):
            # Only the background, the title and the dots drag. A control is clicked, never moved.
            self.tap = (event.x_root, event.y_root), hit
            self.window.lift()
            return
        self.press = (event.x_root, event.y_root), self.point, hit
        self.dragged = False
        self.window.lift()

    def motion(self, event):
        if not self.press:
            return
        (x, y), start, hit = self.press
        if self.dragged or moved((x, y), (event.x_root, event.y_root), SLACK if getattr(hit, "steady", False) else 4):
            if not self.dragged and isinstance(hit, (tk.Button, tk.Checkbutton)):
                # Suppress the native button class's release action, including after
                # returning to the original coordinates. Restore the state on release.
                self.before = hit["state"]
                hit.configure(state="disabled")
            self.dragged = True
            self.ws.drag(self, (start[0] + event.x_root - x, start[1] + event.y_root - y))

    def cancel_drag(self):
        """Release temporary button state even if hiding swallows the mouse-up."""
        self.tap = None
        if not self.press:
            return False
        _, _, hit = self.press
        self.press = None
        moved_card, self.dragged = self.dragged, False
        if moved_card and isinstance(hit, (tk.Button, tk.Checkbutton)) and hit.winfo_exists():
            hit.configure(state=self.before, relief="flat")
        return moved_card

    def up(self, event):
        tap = self.tap
        if self.cancel_drag():
            self.ws.pin(self)
        elif tap and not self.closed:
            self._near_click(tap[1], event)

    @staticmethod
    def _near_click(control, event):
        """Tk clicks a control only when the pointer is released on it. Count a release just beside
        it too, so a pen that slips a few pixels still presses the button it was put down on."""
        if not control.winfo_exists() or not _enabled(control):
            return
        x, y = event.x_root, event.y_root
        left, top = control.winfo_rootx(), control.winfo_rooty()
        right, bottom = left + control.winfo_width(), top + control.winfo_height()
        inside = left <= x < right and top <= y < bottom
        if not inside and left - SLACK <= x < right + SLACK and top - SLACK <= y < bottom + SLACK:
            control.invoke()


class ModelsCard(Card):
    """Resize the model manager without rebuilding its search field or model list."""

    GRIP_HEIGHT = 19  # design pixels

    @staticmethod
    def saved_size(prefs):
        pair = prefs.get("canvasModelsSize")
        if isinstance(pair, list) and len(pair) == 2 and all(type(n) is int and n > 0 for n in pair):
            return tuple(pair)
        return None

    def __init__(self, ws, name, build):
        super().__init__(ws, name, build)
        self.grips = {}
        # The default position is near the right edge. A left grip lets the window
        # grow into the canvas without first moving the whole panel.
        footer = tk.Frame(self.window, bg=BG, bd=0)
        footer.place(x=1, rely=1, y=-1, anchor="sw", relwidth=1, width=-2, height=px(self.GRIP_HEIGHT))
        for direction, edge in [(-1, "left"), (1, "right")]:
            grip = tk.Canvas(footer, bg=BG, width=px(24), bd=0, highlightthickness=0)
            try:
                grip.configure(cursor=f"bottom_{edge}_corner")
            except tk.TclError:
                # Some Tk builds do not provide diagonal resize cursors.
                grip.configure(cursor="arrow")
            grip.pack(side=edge, fill="y")
            self.grips[direction] = grip
            x = px(21 if direction > 0 else 3)
            for offset in px((4, 8, 12)):
                grip.create_line(x - direction * offset, px(15), x, px(15) - offset, width=px(2), fill=DIM)
            ui.tip(grip, hint("models.size"))
        if self.window.tk.call("tk", "windowingsystem") == "x11":
            self.window.bind("<Button-4>", self.wheel, add="+")
            self.window.bind("<Button-5>", self.wheel, add="+")

    def wheel(self, event):
        num = getattr(event, "num", None)
        if num in (4, 5):
            event.delta = 120 if num == 4 else -120
        listing = getattr(self, "model_list", None)
        if listing:
            # On a very short display the outer panel can scroll too. Keep the
            # list itself scrollable when the pointer is over one of its rows.
            widget = getattr(event, "widget", None)
            while widget and widget is not listing.canvas:
                widget = getattr(widget, "master", None)
            if widget is listing.canvas or not self.vertical.winfo_manager():
                return listing.wheel(event)
        return super().wheel(event)

    def page(self, direction):
        listing = getattr(self, "model_list", None)
        if listing is not None and not self.vertical.winfo_manager():
            listing.page(direction)
        else:
            super().page(direction)

    @property
    def scrolls(self):
        listing = getattr(self, "model_list", None)
        return super().scrolls or (not self.closed and self.point is not None and listing is not None
                                   and tuple(listing.canvas.yview()) != (0.0, 1.0))

    def measure(self):
        self.body.update_idletasks()
        preferred = self.ws.models_size or (px(520), min(px(950), round(self.ws.height * 0.84)))
        return self._resize(*preferred)

    def _resize(self, width, height):
        return self._fit((max(px(430), width), max(px(440), height)), px(self.GRIP_HEIGHT))

    def down(self, event):
        if not self.point or event.widget not in self.grips.values():
            return super().down(event)
        self.press = (event.x_root, event.y_root), self.point, event.widget
        self.original_size = self.size
        self.dragged = False
        self.window.lift()

    def motion(self, event):
        if not self.press or self.press[2] not in self.grips.values():
            return super().motion(event)
        origin, (x, y), grip = self.press
        if not self.dragged and not moved(origin, (event.x_root, event.y_root)):
            return
        self.dragged = True
        left = grip is self.grips[-1]
        dx, dy = event.x_root - origin[0], event.y_root - origin[1]
        w, h = self.original_size
        self._resize(w - dx if left else w + dx, h + dy)
        self.ws.drag(self, (x + w - self.size[0] if left else x, y))

    def up(self, event):
        if self.press and self.press[2] in self.grips.values() and self.dragged:
            # The normal pin operation saves the new position and size together.
            self.ws.models_size = self.size
        super().up(event)
        listing = getattr(self, "model_list", None)
        if listing and not self.closed:
            listing.fit_width()
