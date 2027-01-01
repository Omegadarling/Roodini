# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The keys of the Canvas toolbars, wherever the keyboard is.

**PhotoCraft has the keyboard nearly all the time**, also right after a click on Roodini (Workspace._hand_back), so that its
own shortcuts always reach the picture. Four keys are Roodini's all the same while there is a use for them, borrowed from
Windows for just that long (win_shortcut.KEYS):

- **Enter** runs Remove, while the brush that Roodini has put into the hand is on and something is painted. While results
  wait it keeps the one that is shown (``ResultKeys.keeps``).
- **Esc** closes the card that is open.
- **Page Up and Page Down** move the card under the pointer, where there is more on it than it shows.

**L** stays PhotoCraft's, but Roodini hears it: with the brush in the hand that came with Remove it gives back their lasso
(``_their_letter``).

PhotoCraft does not tell whether one of its own fields has the cursor, or a menu of its menu bar is open. What the hand did
last tells (win_shortcut.Hand): once a press went to its panels or its options bar, its Enter stays its own, and the first
Esc after a menu was opened or a lasso begun ends that one. What a pen does over PhotoCraft nobody sees: both keys are
PhotoCraft's then.

**Without a mouse** Ctrl+Alt+K puts the keyboard onto the tools' row. A frame shows the control that has it, and its hint
says what it is. The arrow keys and Tab go on, Enter and Space press, Esc gives the keyboard back.

Everything here is on Tk's thread. ``step`` runs with every turn of the Bar's queue, some 30 times a second, and asks
PhotoCraft nothing: it reads what the watcher saw last."""

from __future__ import annotations

import threading
import time
import tkinter as tk
from types import SimpleNamespace

from . import canvas_actions, nearest, ui
from . import canvas_widgets as cw
from .canvas_card import FIELDS
from .canvas_pick import photocraft_on_screen
from .canvas_strip import TOOLBAR
from .lent_tool import BRUSH
from .live_rules import SCROLL_BAR
from .pick_queue import only_picks
from .removal_advice import AUTO
from .scale import px
from .selection_advice import picture_key
from .win_shortcut import NEVER, TOOLS

BUTTONS, ESCAPE = (0x01, 0x02, 0x04), 0x1B  # Windows' codes
PATIENCE = 2.0  # seconds that Enter waits at the most for a look at what was painted last, and the keyboard for a card
WROTE = 0.5  # seconds after which somebody who had the cursor in a field no longer writes
MENU_BAR = 29, 575  # points: the titles of PhotoCraft's menus, from the top left corner of its window
STROKE = 0.3  # s after a stroke of the brush: a look begun later shows what it has painted
LASSO, PATHS = "PolygonLasso", frozenset({"Pen", "CurvaturePen"})  # PhotoCraft's tools that draw a line click by click
WORK = ("results", "held", "progress")  # the cards of a job: the tools rest meanwhile
BARS = ("operations", "engine", "remove")  # in the order the keyboard walks through them
STEPS = {"Right": 1, "Tab": 1, "Left": -1, "ISO_Left_Tab": -1}
TOOL_BUTTONS = frozenset(action for action, *_ in TOOLBAR)
# Shortcuts of PhotoCraft's that mean nothing in a text field, so they go to the picture from there too.
PASSED = frozenset({"s", "o", "n", "w", "p", "0", "1", "plus", "minus", "equal"})
SIGNS = frozenset({"plus", "minus", "equal", "comma", "period", "semicolon", "apostrophe", "slash", "backslash",
                   "bracketleft", "bracketright"})
SHIFT_DOWN, CTRL_DOWN, ALT_DOWN = 0x1, 0x4, 0x20000  # of a Tk event on Windows


class Keys:
    """``Workspace.keys``."""

    def __init__(self, ws):
        self.ws, self.bar = ws, ws.bar
        self._asked = {}  # what was asked last for each borrowed key
        self._enter = None  # when Enter was pressed over the picture, until the removal begins
        self._enter_in = None  # the picture it was pressed in
        self._begun = None  # when it was, until that removal is over or the artist presses a button of the mouse again
        self._pressed, self._revision = None, None  # the last press of the mouse, and the picture's state before it
        self._watched = False
        self.inside = None  # the card the keyboard walks through
        self._back = None  # (bar, control): from where it went into that card
        self._beside = None  # the panel (ws.side) there was then: only another one has been opened from that card
        self._under = ""  # "main" or "said": the card a panel was opened from, while the keyboard is in that panel
        self._guide, self._awaits = None, float("-inf")  # the setup's card there was then; until when another is awaited
        self._since = 0.0  # when somebody began to walk
        self._saves = float("-inf")  # until then the line of a Keep that has just been made may still come (``_onto_save``)
        self._over = None  # the card of a job that has closed, and until when the bars may come back after it (``_bars_come``)
        self._owes = False  # the card it is in rested when it came (Card.rests): it goes onto its control once that works
        self._opens = float("-inf")  # until then a panel may still come that a press on one of the bars has asked for
        self._cancels = None  # Cancel on Select's bar while the keyboard is on it; True: until that button is there
        self._on = self._was_at = None  # the control of a card that had it at the last step, and where that was
        self._framed = None, lambda: None  # the card with a frame around it, and what takes that away (``_around``)
        self.wrote = float("-inf")  # when a text field had the cursor last
        self._escape_down = False  # an Esc that has done something here is not up yet (``escape_counts``)
        self._lasso = NEVER  # the last L that was answered
        self._hidden = False  # the bars had to go for a dialog of PhotoCraft's: it comes back with them
        self._left = True  # whether it was still in Roodini when the bar or card with it went (elsewhere than on Windows)

    # every turn of the queue -------------------------------------------------------------------------------------

    def step(self):
        ws, bar, tether = self.ws, self.bar, self.bar.tether
        if self._escape_down and tether.down(ESCAPE) is not True:
            self._escape_down = False
        if tether.pressed(TOOLS) is True:
            self.begin()
        self._their_letter()  # also while Roodini is hidden: the brush stays in the hand then
        if not self._watched:
            self._watched = True
            self._listen()
        rests = not ws.active or bar.gui_hidden or bar.canvas_waiting or ws.aside
        if not rests:
            if self._writes():
                self.wrote = time.monotonic()
            self._walk_on()
            self._watch_the_hand()
        if rests or ws._menu is not None:  # under an open menu of PhotoCraft's nobody sees what a key would do here
            self._enter = None
            for name in ("escape", "enter", "page_up", "page_down"):
                self._borrow(name, False)
            return
        card, under = self.closable(), self._scrolls_under()
        closes = card is not None or self._begun is not None or ws.later.waits
        brush = ws.mode == "remove" and ws.main is None and self._lent() in canvas_actions.BRUSHES
        pc = bar.watcher.snapshot() if closes or brush or self._asked.get("escape") else {}
        self._borrow("escape", closes and bool(self._esc(pc)))
        if self._asked.get("escape") and tether.pressed("escape") is True:
            both = card is not None and self._esc(pc) == "both"
            if self._begun is not None:
                self._stop_the_removal()
            else:
                self.escape()
            if both:
                self._tell_photocraft("Escape")  # it may have been for one of its fields, too
        keeps = ws.result_keys.keeps()
        self._borrow("enter", keeps or (brush and self._enter_is_ours(pc)))
        if keeps and self._asked.get("enter") and tether.pressed("enter") is True:
            ws.result_keys.keep()
        elif self._asked.get("enter") and not keeps and tether.pressed("enter") is True:
            self._enter, self._enter_in = time.monotonic(), picture_key(pc)
            self.began()
            bar.watcher.look_soon()
        if self._enter is not None:
            self._run_remove()
        for name, direction in (("page_up", -1), ("page_down", 1)):
            self._borrow(name, under is not None)
            if under is not None and tether.pressed(name) is True:
                under.page(direction)

    def began(self):
        """A run begins that was not clicked this moment: after Enter, or after a press that had to wait (later). PhotoCraft has the
        keyboard, and Esc stops the run all the same until the hand goes on."""
        self._begun = time.monotonic()
        if not self.bar.tether.has("escape"):
            self.ws._with_us = self._begun, self.bar.root.winfo_pointerxy()  # then the job's card takes the keyboard for it

    def _listen(self, system=None):
        """What Tk itself hears in Roodini's windows. Elsewhere than on Windows no key comes from PhotoCraft, so the way in
        works after a click on Roodini. On a Mac the bars cannot have the keyboard at all (ui.make_borderless)."""
        root = self.bar.root
        if self.bar.tether.available is True:
            root.bind_all("<Control-KeyPress>", self.pass_on, add="+")
            root.bind_all("<KeyRelease-Escape>", lambda _event: setattr(self, "_escape_down", False), add="+")
            for letter in "onp":  # Tk's box of lines would open or change a line with them
                root.bind_class("Text", f"<Control-Key-{letter}>", self.pass_on)
        elif (system or root.tk.call("tk", "windowingsystem")) == "x11":
            for letter in "kK":
                root.bind_all(f"<Control-Alt-Key-{letter}>", lambda _event: self.begin() or "break", add="+")
            root.bind_all("<ButtonPress>", lambda _event: self._stop(), add="+")

    def _borrow(self, name, on):
        """Take a key of win_shortcut.KEYS or give it back; Windows is asked only when that has changed. Pick takes Esc
        for itself at times (canvas_live): then it stays, and is asked for again when Pick has let go of it."""
        pick = name == "escape" and getattr(self.ws.live, "_esc", False) is True
        before = self._asked.get(name)
        if (on, pick) == before or (before is None and not on):
            return
        self._asked[name] = (on, pick) if on or pick else None
        if on or not pick:
            self.bar.tether.want(name, on)

    def _lent(self):
        """What Roodini has put into the hand: canvas_actions.BRUSHES, "pick" or ""."""
        return getattr(getattr(self.bar.service, "lent", None), "use", "")

    def _tell_photocraft(self, key):
        """One key for PhotoCraft through its control port. Off Tk's thread: it answers when it has a moment."""
        client = self.bar.service.client

        def tell():
            try:
                client.call("ui.key", key=key)
            except Exception:  # noqa: BLE001 - an older PhotoCraft; nothing was lost
                pass

        threading.Thread(target=tell, daemon=True, name="Roodini key").start()

    # where the hand is -------------------------------------------------------------------------------------------

    def _place(self, pc, x, y):
        """"roodini", "picture", "menu" for PhotoCraft's menu bar, or "beside" for a point of the screen; "" where
        PhotoCraft's canvas is not known."""
        if self.bar.root.winfo_containing(x, y) is not None:
            return "roodini"
        area, holes = self.ws._canvas_area(pc)
        if area is None:
            return ""
        window, points = photocraft_on_screen(self.bar), pc["chrome"].get("window")
        if window is not None and points:
            k = (window[2] - window[0]) / points[0]
            if 0 <= x - window[0] < MENU_BAR[1] * k and 0 <= y - window[1] < MENU_BAR[0] * k:
                return "menu"
        edge = px(SCROLL_BAR)
        inside = area[0] <= x < area[2] - edge and area[1] <= y < area[3] - edge
        over = any(left <= x < right and top <= y < bottom for left, top, right, bottom in holes)
        return "picture" if inside and not over else "beside"

    def _last_press(self, pc):
        """(where, when) of the last press on PhotoCraft or Roodini; ("", -inf) when there was none yet, and "pen" as the
        place when a pen or a finger was used since: nobody can tell where that was."""
        when, whose, point = getattr(self.bar.tether.hand(), "press", None) or (NEVER, "", None)
        pen = self._last("pen")
        if pen > when:
            return "pen", pen
        return (whose if whose in ("", "roodini") else self._place(pc, *point)), when

    def _last(self, what):
        """When the hand did ``what`` last (win_shortcut.Hand): "released", "menus", "escaped" or "pen"."""
        return getattr(self.bar.tether.hand(), what, NEVER)

    def _watch_the_hand(self):
        """After a press of the mouse: what state the picture was in before it (``_ends_there``). With a press the artist
        goes on with something else, and Esc no longer means the removal that Enter has begun."""
        ws, bar = self.ws, self.bar
        press = getattr(bar.tether.hand(), "press", None)
        if press is not None and press is not self._pressed:
            self._pressed, self._revision = press, bar.watcher.snapshot().get("revision")
        if self._begun is None:
            return
        job = ws.main is not None and ws.main.name == "progress"
        goes_on = self._enter is not None or bar._quick_remove or ws.later.waits or job or bar.service.busy() or only_picks(ws)
        # With a first result there it is no job that has just begun: Cancel on its card says what would go with it.
        made = job and bar.service.state.snapshot().get("candidatesDone")
        if not goes_on or made or (press is not None and press[0] > self._begun):
            self._begun = None

    @staticmethod
    def opened(pc):
        """Whether something of PhotoCraft's own is open or unfinished: its Enter and Esc end that."""
        return bool(pc.get("menuOpen") or pc.get("unfinished") or (pc.get("chrome") or {}).get("dialog"))

    def _their_letter(self):
        """L was pressed in PhotoCraft while they have the brush that Roodini has put into their hand unasked: they want the lasso
        (LentTool.own_letter). Not where it may have been written into a field, or belongs to something that is open."""
        struck = self._last("lasso")
        if not struck > self._lasso:
            return
        ws, lent = self.ws, getattr(self.bar.service, "lent", None)
        here = self._lent() in canvas_actions.BRUSHES
        if not here and (ws._running in canvas_actions.BRUSHES or any(action in canvas_actions.BRUSHES for action, *_ in ws._queue)):
            return  # that brush is still on its way
        if here and self.bar.tether.down(*BUTTONS) is True:
            return  # a stroke: after it
        pc = self.bar.watcher.snapshot()
        (place, when), no = self._last_press(pc), not here or not getattr(lent, "unasked", False)
        no = no or self.opened(pc) or self._last("on_bar") > NEVER
        if not no and place in ("beside", "menu"):
            away = self._place(pc, *self.bar.root.winfo_pointerxy()) not in ("picture", "roodini")
            no = self._last("wrote") > when or (away and place == "menu")
            if away and not no:
                return  # a layer was chosen, or its name is being written: that shows once the hand is over the picture again
        self._lasso = struck
        if not no:
            lent.own_letter()

    # Esc ---------------------------------------------------------------------------------------------------------

    def escape_counts(self, widget):
        """Whether this Esc of Tk's is a press of its own. One that is held down a moment too long repeats itself: it has
        closed a card, and stopped the job behind it, too."""
        tether = self.bar.tether
        if tether.available is not True:
            return ui.key_counts(widget, "escape")
        before, self._escape_down = self._escape_down, tether.down(ESCAPE) is True
        return not before

    def closable(self):
        """The card Esc closes now, or None: a panel, the setup's card, then a notice, which goes by itself as well."""
        ws = self.ws
        return next((card for card in (ws.side, ws.guide, ws.toast)
                     if card is not None and not card.closed and card.point is not None), None)

    def _esc(self, pc):
        """Whose Esc is while a card is open or Enter has begun a removal: "" PhotoCraft's, "ours", or "both". While
        Roodini has the keyboard, Tk brings it (Card.escape). A press on PhotoCraft's panels since the last one here or on
        the picture may have put the cursor into a field there, such as the name of a layer: with the pointer there Esc is
        PhotoCraft's, and with the pointer on the picture or on Roodini it gets it as well. Not while something is selected:
        with no such field its Esc would take that away. If there is one, the next Esc is PhotoCraft's."""
        tether = self.bar.tether
        if self.opened(pc) or tether.front() != "photocraft":
            return ""
        if tether.down(*BUTTONS):  # something is being drawn there
            return ""
        place, when = self._last_press(pc)
        if place == "pen" or self._ends_there(pc, place, when):
            return ""
        if place != "beside":
            return "ours"
        if self._place(pc, *self.bar.root.winfo_pointerxy()) not in ("roodini", "picture"):
            return ""
        return "ours" if pc.get("selection") else "both"

    def _ends_there(self, pc, place, when):
        """Whether the next Esc ends something of PhotoCraft's that it does not report: an open menu of its menu bar, or a
        line that is drawn click by click. The one after it is for the card: more than one does nothing there. A lasso that
        is closed has changed the selection, and Esc would take that away."""
        escaped, menus = self._last("escaped"), self._last("menus")
        if menus > max(when, escaped):
            return True
        if escaped > when:
            return False
        tool = pc.get("tool")
        return place == "menu" or (place == "picture" and (
            tool in PATHS or (tool == LASSO and pc.get("revision") == self._revision)))

    def escape(self):
        """One Esc: it closes the card that is open, else it ends what Pick does. Whether there was something."""
        ws, card = self.ws, self.closable()
        if getattr(ws, "holding", None) is not None:
            ws.holding.release()
            return True
        if ws.later.drop():  # before the line that says it waits, which goes with it
            return True
        if card is not None and card is not ws.toast:
            card.end()
            return True
        if (ws.live is not None and ws.live.escape()) or ws.picks.cancel():
            ws.last_layout = None
            ws.sync()
            return True
        if card is not None:
            card.end()
        return card is not None

    # Enter -------------------------------------------------------------------------------------------------------

    def _enter_is_ours(self, pc):
        """Whether Enter runs Remove now: the brush that Roodini has lent is on, something is painted, nothing runs, and
        neither a menu nor one of PhotoCraft's fields can be what it is meant for."""
        ws, tether = self.ws, self.bar.tether
        busy = self.bar.service.busy() and not only_picks(ws)
        if (pc.get("tool") != BRUSH or self.opened(pc) or busy or ws.pending or self.bar.service.layers
                or tether.front() != "photocraft"):
            return False
        if tether.down(*BUTTONS):  # a stroke: as before it
            return bool(self._asked.get("enter"))
        place, when = self._last_press(pc)
        if place not in ("picture", "roodini") or self._last("menus") > when:
            return False
        # The first stroke counts at once: no look has shown yet what it has painted.
        painted = pc.get("selection") or (
            place == "picture" and not self.bar.watcher.looks_since(self._last("released") + STROKE))
        return bool(painted) and self._place(pc, *self.bar.root.winfo_pointerxy()) in ("picture", "roodini")

    def _run_remove(self):
        """As a click on the green button, once a look has shown what was painted last."""
        ws, bar = self.ws, self.bar
        if picture_key(bar.watcher.snapshot()) != self._enter_in:  # it was meant for the picture it was pressed in
            self._enter = self._begun = None
            ws.notice(canvas_actions.MOVED)
            return
        if time.monotonic() - self._enter < PATIENCE and not bar.watcher.looks_since(self._enter):
            return
        self._enter = None
        ws.sync()
        state = getattr(ws.strips.get("remove"), "state", None)
        if state is None or ws.mode != "remove" or ws.main is not None:
            return
        from .canvas_bar import CHECKING

        if only_picks(ws):
            ws.invoke("go", None, None)
        elif not state.can_remove and state.remove_reason != CHECKING:
            ws.notice(state.remove_reason)
        elif bar.remove_scene == AUTO:
            ws._remove_picked()  # it begins as soon as Automatic has looked at this selection
        else:
            ws.invoke("go", None, None)

    def _stop_the_removal(self):
        """Esc after Enter, wherever the pointer is by now: the hand that painted lies on the mouse, and is never still. As
        Cancel on the job's card, also while that is not there yet."""
        ws, bar = self.ws, self.bar
        self._enter, bar._quick_remove = None, ""
        if ws.later.drop():
            pass  # it had not begun yet
        elif only_picks(ws):
            ws.picks.cancel()
        else:
            ws.cancel_job()
        ws.last_layout = None
        ws.sync()

    # Page Up and Page Down ---------------------------------------------------------------------------------------

    def _scrolls_under(self):
        """The card under the pointer that has more on it than it shows, or None."""
        ws = self.ws
        cards = [card for card in (ws.side, ws.main, ws.guide, ws.said) if card is not None and card.scrolls is True]
        if not cards:
            return None
        found = self.bar.root.winfo_containing(*self.bar.root.winfo_pointerxy())
        window = found.winfo_toplevel() if found is not None else None
        return next((card for card in cards if card.window is window), None)

    # without a mouse ---------------------------------------------------------------------------------------------

    @property
    def walking(self):
        """Whether somebody walks through the controls with the keyboard."""
        return self.ws._on_keys is True and (self.inside is not None or any(s.at for s in self.ws.strips.values()))

    def begin(self):
        """Ctrl+Alt+K, from wherever the keyboard is. While results wait it goes onto their card, on Keep, and while a job
        runs onto Cancel: there is nothing else to press then. While Select looks for something it goes onto Cancel there, as
        soon as that button has come."""
        ws, bar = self.ws, self.bar
        if bar.gui_hidden or bar.canvas_waiting or not ws.active:
            bar.show()
        if bar.gui_hidden or bar.canvas_waiting or not ws.active or ws.aside:
            return
        ws.sync()
        if ws.main is not None and ws.main.name in WORK:
            self.into(ws.main)
        else:
            self.onto("operations", ws.mode)
            self._cancels = (ws.mode == "select" and ws.picks.running is not None) or None
            self._onto_cancel()

    def _onto_cancel(self):
        """Onto Cancel on Select's bar while something is looked for there, and back up to the tool once that is over: the
        button goes then. Whether the keyboard has just gone either way."""
        ws, card = self.ws, self.ws.main
        if self._cancels is None:
            return False
        stop = getattr(card, "stop", None) if card is not None and card.name == ws.mode and card.point is not None else None
        there = stop is not None and bool(stop.winfo_manager())
        if self._cancels is True:
            if there:
                self.into(card, back=("operations", ws.mode), onto_it=False)
                stop.focus_set()
                self._cancels = stop
            elif ws.picks.running is None:
                self._cancels = None
            return there
        if there and self._cancels is stop:
            return False
        was, self._cancels = self._cancels, None
        return self._on in (None, was) and not there and self.onto("operations", ws.mode)

    def onto(self, name, action=None):
        """The keyboard onto a control of one of the bars: its first one, unless it has ``action``."""
        strip = self.ws.strips.get(name)
        if strip is None or strip.point is None or not strip.stops:
            return False
        if name == "operations" and action == self.ws.mode:
            action = getattr(self.ws, "serving", "") or action  # the one that is lit
        self._come()
        self._around(None)
        self.inside, self._under, self._hidden = None, "", False
        for other in self.ws.strips.values():
            if other is not strip:
                other.frame(None)
        strip.frame(action if action in dict(strip.stops) else strip.stops[0][0])
        strip.window.lift()
        strip.window.focus_force()
        strip.cv.focus_set()
        self._point_out(strip)
        return True

    def _come(self):
        if not self.walking:
            self._since = time.monotonic()
        self.ws._on_keys = True  # PhotoCraft does not get the keyboard back meanwhile (Workspace._hand_back)

    def _point_out(self, strip):
        """The hint of the control with the frame: with larger letters the tools have no names on them."""
        at = self._middle(strip)
        point = round(strip.cv.winfo_rootx() + at.x), round(strip.cv.winfo_rooty() + at.y)
        ui.point_out(strip.cv, strip.tip_of(strip.at) or strip._tip(at), point)

    def topic(self):
        """The section of the guide about the control that has the keyboard, "" where there is none."""
        strip = next((strip for strip in self.ws.strips.values() if strip.at), None)
        if strip is not None:
            return getattr(strip.tip_of(strip.at) or strip._tip(self._middle(strip)), "topic", "")
        try:
            widget = self.bar.root.focus_get()
            return getattr(ui.tip_of(widget, SimpleNamespace(x=1, y=1, x_root=0, y_root=0)), "topic", "") if widget is not None else ""
        except (KeyError, AttributeError, tk.TclError):  # a window Tk itself made; a hint that depends on more of the pointer
            return ""

    @staticmethod
    def _middle(strip):
        x, y, w, h = dict(strip.stops)[strip.at]
        return SimpleNamespace(x=px(x + w / 2), y=px(y + h / 2))

    def into(self, card, back=None, onto_it=True, under="", stays=False):
        """The keyboard into a card: onto what is most likely wanted there (``Card.first``), or with ``onto_it`` off onto
        none of its controls yet. ``under``: the card it comes back to afterwards (``_under``). ``stays``: it is there
        already, where the card has put it itself."""
        self._come()
        for strip in self.ws.strips.values():
            if strip.at:
                strip.frame(None)
                ui.hide_tip(strip.window)
        self.inside, self._back, self._guide = card, back or self._back, self.ws.guide
        self._awaits, self._beside, self._under = float("inf"), self.ws.side, under
        self._opens, self._hidden, self._on, self._cancels = float("-inf"), False, None, None
        if stays:
            self._owes = False
            return
        card.window.lift()
        card.window.focus_force()
        self._owes = onto_it and self._rests(card)
        target = card.first() if onto_it and not self._owes else None
        if target is not None:
            target.focus_set()

    @staticmethod
    def _rests(card):
        """Whether the buttons of ``card`` are off for a moment: the results' card shows + More's first new result by itself,
        or the job still tidies up. The keyboard went past Keep onto a small picture then, and Enter kept nothing."""
        return card.rests is not None and card.rests() is True

    def back_up(self):
        """From the first control of the tool's card, or of the line over the Remove bar, up to where on the bars the
        keyboard came from. Whether it went: nobody walks, or the tools rest while a job's card is there."""
        return (self.walking and (self.ws.main is None or self.ws.main.name not in WORK)
                and ((self._back is not None and self.onto(*self._back)) or self.onto("operations", self.ws.mode)))

    def leave(self):
        """The keyboard is PhotoCraft's again. Elsewhere than on Windows no window can be brought forward: a click on the
        picture does it there."""
        self._stop()
        self.ws._on_keys = False
        if self.bar.tether.front() == "roodini":
            self.bar.tether.give_back()

    def _stop(self):
        """Nobody walks any more. After a press of the mouse the usual ways hold for the keyboard (Workspace._hand_back)."""
        if self.inside is not None:
            self.ws._on_keys = False
        self.inside = self._back = self._cancels = None
        self._around(None)
        self._owes = self._hidden = False
        for strip in self.ws.strips.values():
            if strip.at:
                self.ws._on_keys = False
                strip.frame(None)
                ui.hide_tip(strip.window)

    def _walk_on(self):
        """The card the keyboard was in has closed: it goes on in the one that took its place, or back to where that was
        opened from. It goes into a panel that a button of its card has opened, too. A press of the mouse ends the walk."""
        ws = self.ws
        press = getattr(self.bar.tether.hand(), "press", None)
        if not self.walking or (press is not None and press[0] > self._since):
            self._stop()
            return
        side, main, guide = ws.side, ws.main, ws.guide
        job = main is not None and main.name in WORK and main.point is not None
        here = next((strip for strip in ws.strips.values() if strip.at), None) if self.inside is None else self.inside
        alive = not getattr(here, "closed", False) and here.point is not None
        if self._elsewhere(alive):
            return  # somebody waits for a job in another program, and is not called away from it
        if self._hidden and alive:
            self.into(here, onto_it=here.name != "progress", under=self._under) if here is self.inside else self.onto(here.name, here.at)
            return
        if self._onto_cancel():
            return
        if self._saves > time.monotonic() and (here is self.inside or here.at == ws.mode) and self._onto_save():
            return
        came = (guide is not None and guide is not self._guide and guide.point is not None and time.monotonic() < self._awaits
                and self._free())
        if here is not self.inside and here.point is not None and here.at not in dict(here.stops):
            self.onto(here.name, "add")  # its control has gone, as the × of a selection goes with that
            return
        shown = side is not None and not side.closed and side.point is not None
        asked = here is not self.inside and time.monotonic() < self._opens  # Windows brings the choice in a menu a moment later
        has = shown and self._in(side)  # Save a picture… puts the cursor into the name itself
        opened = shown and side is not self._beside and (here in (main, ws.said) or asked) and (has or self._free())
        if alive and not came and not opened and not (job and here not in (main, side)):
            if self._owes and here is self.inside and not self._rests(here):
                self.into(here, under=self._under)
            elif here is self.inside:
                self._look_after(here)
            else:
                self._hold(here)
            return
        if shown:
            back = (here.name, here.at) if here is not self.inside else None
            self.into(side, back, under="" if back else ("main" if here is main else "said") if opened else self._under, stays=has)
        elif came:
            self.into(guide, (here.name, here.at) if here is not self.inside else None)  # Set up Roodini: a moment after Settings has gone
        elif job:
            # A second Enter must not stop the job it has just begun: nothing is chosen on its card, and Esc stops it. Nor on
            # that of the results for somebody who has been writing the next prompt: their next space would keep one.
            self._back = None  # afterwards to the tool that did it
            self.into(main, onto_it=main.name != "progress" and time.monotonic() - self.wrote > WROTE)
        elif main is not None and main.name in WORK:
            return  # it shows in a moment
        elif getattr(here, "name", "") in WORK and self._onto_save():
            return
        elif getattr(here, "name", "") in WORK and self._bars_come(here):
            return  # the next letters went to PhotoCraft, and a picture's name into its Opacity
        elif main is not None and main.point is not None and main.name == ws.mode and here.name in TOOL_BUTTONS and here.name != ws.mode:
            self.into(main, ("operations", ws.mode))  # its card has led on to another tool's, as from What now? to Edit: into the text box
        elif self._under and (card := getattr(ws, self._under)) is not None and not card.closed and card.point is not None:
            self.into(card)
        elif (self._back and (self._back[1] not in TOOL_BUTTONS or self._back[1] == ws.mode) and self.onto(*self._back)) or self.onto("operations", ws.mode):
            self._awaits = time.monotonic() + PATIENCE
            self._saves = self._awaits if getattr(here, "name", "") in WORK else float("-inf")
        else:
            self.leave()

    def _bars_come(self, gone):
        """Whether the bars are still to come back after the card ``gone`` of a job: for a moment nothing of Roodini is on the screen."""
        row = self.ws.strips.get("operations")
        if row is None or row.point is not None:
            return False
        if self._over is None or self._over[0] is not gone:
            self._over = gone, time.monotonic() + PATIENCE
        return time.monotonic() < self._over[1]

    def _elsewhere(self, alive):
        """Whether another program has the keyboard. Only Windows tells which one is in front. Elsewhere none of Roodini's
        windows has it then: with a bar or card that has gone, already at that moment (``leaves``). ``alive``: it has not."""
        tether = self.bar.tether
        if tether.available is True:
            return tether.front() not in ("photocraft", "roodini")
        return (alive or not self._left) and not self._ours()

    def _ours(self):
        try:
            return self.bar.root.focus_displayof() is not None
        except KeyError:  # a window Tk itself made
            return True

    def leaves(self):
        """The bar or card with the keyboard goes now (Strip.hide, Card.destroy)."""
        if self.bar.tether.available is not True:
            self._left = self._ours()

    def out_of_sight(self):
        """All bars and cards go (Workspace.conceal), and Windows gives PhotoCraft the keyboard. Where a dialog of PhotoCraft's
        is the reason, it comes back with them; whoever has hidden Roodini has it for the picture from then on."""
        bar = self.bar
        if self.walking and self.ws.aside and not (bar.gui_hidden or bar.canvas_waiting):
            self._hidden = True
        else:
            self._stop()

    def _look_after(self, card):
        """The control that had the keyboard has gone: its part of the card was made anew, or Add it has done its work. There is a frame
        all the same, on what is nearest to it, and on a job's results on what is most likely wanted there."""
        try:
            field = self.bar.root.focus_get()
        except KeyError:  # a list that is open
            return
        lost, on = self._gone(card, field), None
        if lost and card.name != "progress":
            on = (card.instead() if card.instead is not None else None) or (card.first() if card.name in WORK else card.nearest_to(self._was_at))
            if on is not None:
                on.focus_set()
        if not lost:
            on = field if field is not card.window else None
        self._on, self._was_at = on, nearest.box_of(on) if on is not None else None
        self._around(card if on is None and field is card.window else None)

    def _around(self, card):
        """A frame around ``card`` itself, while the keyboard is on none of its controls; None: none."""
        if card is not self._framed[0]:
            self._framed[1]()
            self._framed = (card, cw.frame_card(card.window)) if card is not None else (None, lambda: None)

    def _gone(self, card, field):
        """Whether the control that had the keyboard at the last step is there no more, and nothing else has it. Tk leaves it on a button
        that was only taken out of its row: there was no frame then, and Enter pressed it once more."""
        on = self._on
        if on is None:
            return False
        if not on.winfo_exists():
            return field is card.window
        part = on
        while part is not None and part is not card.body and part.winfo_manager():
            part = part.master
        return field is on and part is not None and part is not card.body

    def _hold(self, strip):
        """The keyboard is where the frame is. Once it was on a button of the line under the bar as well: Windows had brought that card
        forward as another one went, and there were two frames."""
        if self.bar.tether.front() != "roodini":
            return
        try:
            field = self.bar.root.focus_get()
        except KeyError:  # a list that is open
            return
        if field is not None and field is not strip.cv and field.winfo_toplevel() is not strip.window:
            strip.window.focus_force()
            strip.cv.focus_set()

    def _onto_save(self):
        """After a Keep: onto Save a picture…, on the line that says it is not saved yet. That is what comes next, and it is
        nowhere near the tools. Whether there was such a line."""
        ws = self.ws
        told = ws.told_here()
        if "save" not in ((told or {}).get("actions") or ()):
            return False
        for card in (ws.said, ws.main):
            button = getattr(getattr(card, "line", None), "buttons", {}).get("save")
            if card is not None and not card.closed and card.point is not None and button is not None and button.winfo_exists():
                self._saves = float("-inf")
                self.into(card, onto_it=False)
                button.focus_set()
                return True
        return False

    def asked_again(self):
        """A button has opened the panel that is open already: the keyboard goes there from the card or bar with that button."""
        self._beside = None

    def setup_asked(self):
        """Somebody has asked for the setup's card (guide_card.Keeper.open): the keyboard goes there, also where it is there
        already."""
        self._guide, self._awaits = None, time.monotonic() + PATIENCE

    def _writes(self):
        """Whether the cursor is in a text field of Roodini's."""
        try:
            field = self.bar.root.focus_get()
        except KeyError:  # a window Tk itself made, such as a list that is open
            return False
        return field is not None and field.winfo_class() in FIELDS

    def _in(self, card):
        """Whether the keyboard is in ``card``."""
        try:
            field = self.bar.root.focus_get()
        except KeyError:
            return False
        return field is not None and field.winfo_toplevel() is card.window

    def _free(self):
        """Whether the keyboard may leave the card it is in: nobody types there, and Hold for original is not held down, neither
        on the results' card nor on the line."""
        try:
            self.bar.root.focus_get()
        except KeyError:  # a window Tk itself made, such as a list that is open
            return False
        ws = self.ws
        return not self._writes() and getattr(ws, "_hold_original", False) is not True and getattr(ws, "holding", None) is None

    def key(self, strip, event):
        """A key on one of the bars, which has the keyboard."""
        key = event.keysym
        self._saves = self._opens = float("-inf")
        self._cancels = None
        if key == "Escape":
            if not self.escape_counts(strip.window):
                return "break"
            if strip.at:
                self.leave()
                return "break"
            return self.ws.escape()
        if not strip.at:  # after a click the bar has the keyboard for a moment, but nobody walks
            return None
        if key == "Tab" and event.state & SHIFT_DOWN:
            key = "ISO_Left_Tab"
        if key in STEPS:
            self._go(strip, STEPS[key])
        elif key == "Down":
            self._to_the_work()
        elif key == "Up":
            if strip.name == "remove":  # over the tools there is nothing
                self.onto("operations", self.ws.mode)
        elif key in ("Home", "End"):
            strip.frame(strip.stops[0 if key == "Home" else -1][0])
            self._point_out(strip)
        elif key in ("Return", "KP_Enter", "space"):
            if ui.key_counts(strip.window, "space" if key == "space" else "enter"):
                self._press(strip)
        else:
            return None
        return "break"

    def _go(self, strip, step):
        """The next control, on the next bar after the last one of this; from the last bar into the tool's card, or onto the
        line that stands over the Remove bar. The other way round the setup's card comes first, where it is there."""
        ws = self.ws
        cards = [card for card in (ws.main or ws.said, ws.guide) if card is not None and card.point is not None]
        card = cards[0 if step > 0 else -1] if cards else None
        bars = [name for name in BARS if name in ws.strips and ws.strips[name].point is not None]
        ways = [(name, action) for name in bars for action, _bounds in ws.strips[name].stops]
        here = next((i for i, way in enumerate(ways) if way == (strip.name, strip.at)), 0)
        there = here + step
        if not 0 <= there < len(ways) and card is not None:
            self.into(card, back=(strip.name, strip.at))
        elif ways:
            self.onto(*ways[there % len(ways)])

    def _to_the_work(self):
        """What the tool in use works with: its card, or the Remove bar on the button that comes next."""
        from .canvas_bar import CHECKING

        ws = self.ws
        if ws.main is not None:
            self.into(ws.main, back=("operations", ws.mode))
        else:
            state = getattr(ws.strips.get("remove"), "state", None)
            ready = state is not None and (state.can_remove or state.remove_reason == CHECKING)  # off for a moment only
            self.onto("remove", "go" if ready else "add")

    def _press(self, strip):
        """Enter or Space: what a click on the control does."""
        from .canvas_bar import CHECKING

        ws, name, action = self.ws, strip.name, strip.at
        x, y, w, h = dict(strip.stops)[action]
        at = SimpleNamespace(x=x + w / 2, y=y + h / 2, x_root=round(strip.cv.winfo_rootx() + px(x + w / 2)),
                             y_root=round(strip.cv.winfo_rooty() + px(y + h / 2)))
        pressed, side = strip.does(action), ws.side
        ui.hide_tip(strip.window)
        if pressed is None:
            return
        self._beside = side
        if action == "go" and pressed != "go" and strip.state.remove_reason == CHECKING:
            ws._remove_picked()  # it begins as soon as Automatic has looked, as after painting
        else:
            ws.invoke(pressed, strip, at)  # "explain" for one that is off: it says why
        self._opens = time.monotonic() + PATIENCE  # from now on: a menu stays open for as long as somebody reads it
        if not ws.active or self.bar.gui_hidden:
            self.leave()
        elif ws.side is not None and ws.side is not side:
            self.into(ws.side, back=(name, action))
        elif pressed in TOOL_BUTTONS and ws.mode == pressed:
            self._to_the_work()
        elif pressed in canvas_actions.BRUSHES:
            self.leave()  # the brush is in the hand: what comes next is on the picture
        elif ws.main is None or ws.main.name not in WORK:
            self.onto(name, action)  # also after a menu, which had the keyboard

    # PhotoCraft's shortcuts --------------------------------------------------------------------------------------

    def pass_on(self, event):
        """One of PhotoCraft's own shortcuts with Ctrl, pressed while the keyboard is on Roodini: a cursor in one of its
        fields, somebody who walks through the controls. PhotoCraft gets the keyboard and the same keys again, so that a
        Ctrl+S is never lost without a word. A field keeps what it uses itself: Ctrl+C, Ctrl+V, Ctrl+Z and the like."""
        key, state = event.keysym.lower(), event.state if isinstance(event.state, int) else 0
        if not state & CTRL_DOWN or state & ALT_DOWN or not ((len(key) == 1 and key.isalnum()) or key in SIGNS):
            return None
        widget = event.widget
        if isinstance(widget, tk.Misc) and widget.winfo_class() in FIELDS and key not in PASSED:
            return None
        self.ws._on_keys = False
        if self.bar.tether.give_back():
            self.bar.tether.replay(event.keycode, shift=bool(state & SHIFT_DOWN))
        return "break"
