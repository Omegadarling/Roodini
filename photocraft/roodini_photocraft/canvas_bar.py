# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""PhotoCraft-owned controls for the Canvas bar. Each toolbar and inspector moves independently."""

from __future__ import annotations

import sys
import threading
import time
import tkinter as tk
import traceback
from collections import deque
from dataclasses import replace
from types import SimpleNamespace

from roodini.config import model_visible

from . import (
    canvas_actions,
    canvas_cloud,
    canvas_layout,
    canvas_say,
    canvas_start,
    engine_link,
    guide_card,
    layer_scope,
    names,
    outcome,
    quick_mask,
    removal_plan,
    scale,
    ui,
    uncover,
)
from . import canvas_widgets as cw
from .bridge import CONVERTED
from .canvas_card import FIELDS, Card, ModelsCard
from .canvas_strip import (
    COMPACT_PAID,
    COMPACT_REMOVE,
    COMPACT_TOOLS,
    COMPACT_WORDS,
    SCOPE_ROW,
    SETTLE,
    SIZES,
    SLACK,
    WORDS,
    WORDS_MODES,
    Display,
    Strip,
)
from .cloud_settings import PROVIDERS
from .engine_routes import mode_for
from .howto import hint
from .pick_queue import Pick, PickQueue, is_pick, only_picks
from .removal_advice import AUTO
from .scale import px
from .selection import saved_grow_pixels
from .selection_advice import area_label, picture_key
from .service import DISCARDED, HELD_FIRST, MADE_STAYS, selection_share
from .tips import MAKE_SELECTION, NO_SELECTION

CANCELLED = outcome.CANCELLED
# A toast lives this long at least, and longer for a long sentence (seconds per word); the pointer on it holds it,
# and it stays HOLD seconds more after the pointer leaves.
TOAST_SECONDS, TOAST_PER_WORD, HOLD = 7.0, 0.4, 2.0
# What a job's model says while a request to a paid provider is out ("Rendering with OpenAI...", cloud_jobs._Session).
PROVIDER_NAMES = frozenset(name for name, _key in PROVIDERS.values())
# Quick PhotoCraft commands clicked while one runs wait their turn, up to this many.
QUEUE_LIMIT = 10
# Clicks made this soon after Roodini's own command may still carry the document as it was before it.
SETTLING_KEYS = 1.0
TOOL_MODES = ("generate", "select", "fill", "remove", "expand")
# The results card's pin in its right-click menu: it stays where it is instead of its usual place.
KEEP_HERE = "Keep the results here"
# The selection outline, in the right-click menu since the Undo bar and its eye are gone (PhotoCraft has Undo, Redo,
# Fit and screen modes of its own). While Roodini hides the outline for the results it says how to bring it back.
EDGES_MENU = "Show or hide the selection outline"
EDGES_BACK = "Show the selection outline again"
# The line on the tool in use while PhotoCraft draws no outline and Roodini did not hide it (_outline_line), and, in
# bar.json, that the artist has closed it: it then waits until the outline was seen on.
NO_OUTLINE = "PhotoCraft shows no outline around selections."
OUTLINE_CLOSED = "canvasOutlineClosed"
# The Remove bar's count while PhotoCraft's Quick Mask is on; its line and its hints say it whole (quick_mask.WORDS).
QUICK_MASK = "Quick Mask is on"
CHECKING = "Checking the selection…"  # why Remove is off while Automatic looks at what was selected
STILL = 0.6  # seconds PhotoCraft's task bar lies still before the bars make room for it; its looks come every 0.4
SLIM_STAYS = 1.5  # seconds Select's slim bar stays when Pick cannot tell where the picture is (Workspace.slim)
# ms after a mouse button was let go on Roodini that PhotoCraft gets the keyboard back; the longer one where the click
# has opened a card with a prompt, which takes the cursor as soon as it shows (Workspace.open_tool).
HAND_BACK, HAND_OPENS = 80, 600
HAND_HELD = 1.0  # seconds after which a press on Roodini whose end was never heard is over
HAND_KEYS = (0x01, 0x02, 0x04, 0x09)  # Windows' codes of the mouse buttons and Tab
HAND_RESTS = 12  # screen pixels: a pointer that has moved no farther rests where it was
HAND_JOB = 3.0  # seconds after a press in which the card of the job it began may show
TWICE = 0.5  # seconds between two presses on Make exact, or on Paint, that are a double click, which counts once
UNSEEN = 0.01  # how solid a card is that nobody sees any more, but that still takes a click (Workspace._retire)


def work_area(rect):
    """Clip a partly off-screen editor to the monitor containing most of its window."""
    area = ui.screen_area(rect)
    if area is None:
        return rect
    return max(area[0], rect[0]), max(area[1], rect[1]), min(area[2], rect[2]), min(area[3], rect[3])


def visible_sizes(pc):
    """The toolbars to show, in screen pixels: the tools' row and the computer, and with a picture the Remove bar
    (the one bar, round 3 #20: no file-name or Undo bar)."""
    names = ["operations", "engine"]
    if pc.get("document"):
        names.append("remove")
    return {key: px(SIZES[key]) for key in names}


def _percent(share):
    """A share of the picture as the bar writes it: "4.6%", "<0.1%" or ">99.9%" (selection_advice.remember_area)."""
    label = f"{share:.1%}"
    if label == "0.0%":
        return "<0.1%"
    return ">99.9%" if label == "100.0%" and share < 1 else label


def selection_words(bar, pc):
    """(words, short words, tooltip) for the selection on the Remove bar, or ("", "", "") without one. The share is
    measured (soft edges by opacity) once Roodini has read the selection; until then it is the share of its bounds,
    the most it can cover, said as "up to". Never reads the editor (selection_advice.area_label)."""
    bounds, share = pc.get("selection"), selection_share(pc)
    if not bounds or share is None:
        return "", "", ""
    size = f"{bounds[2]} × {bounds[3]}"
    area = area_label(bar.service.bridge, pc)
    if area:
        return (f"Selected: {area} of the picture", f"Selected: {area}",
                f"Selection bounds {size} px. The percentage counts soft edges by opacity. Click to refine the mask.")
    most = _percent(share)
    return (f"Selected: up to {most} of the picture", f"Selected: up to {most}",
            f"Selection bounds {size} px, {most} of the picture. The selected pixels inside are not measured yet. "
            "Click to measure them and refine the mask.")


def _selected_hint(bar, pc):
    """What the words of ``selection_words`` say when the pointer rests on them."""
    width, height = pc["selection"][2:4]
    measured = area_label(bar.service.bridge, pc)
    return hint("bar.selected" if measured else "bar.selected.most", size=f"{width} × {height}")


def _computer_hint(computer):
    """What the Computer bar says: the computer's own sentence, and what a click does."""
    click = {engine_link.NOT_ANSWERING: " Click to reconnect or choose another computer.",
             engine_link.NOT_INSTALLED: canvas_start.CLICK, engine_link.NO_MODELS: canvas_start.CLICK_MODEL,
             engine_link.NOT_RUNNING: canvas_start.CLICK_SETTINGS}.get(computer.state)
    click = canvas_start.CLICK_SETUP.get(getattr(computer, "setup", ""), click)
    about = hint("bar.computer", sentence=computer.sentence)
    return about if click is None else about.but(computer.sentence + click)


def _method_hint(bar, method, waits, paid):
    """What the method's button says: the chosen method's full name, or how Automatic goes about it on this computer;
    why it is not to be had now (``waits``); and who gets the picture (``paid``)."""
    if waits:
        about = hint("remove.method").but(waits[1])
    elif method and method != AUTO:
        about = hint("remove.method.own", model=_method_tip(bar, method))
    else:
        about, advice = hint("remove.method"), bar._advice if method == AUTO else {}
        said = advice.get("tip", "") if advice.get("status") in ("ready", "offline", "unavailable") else ""
        if said and not said.startswith(removal_plan.TIP):  # what is not as usual, such as a method it lacks here
            about = about.but(said)
    return about.but(f"{about} {paid}") if paid else about


def describe(bar, pc, pixels, pending, mode="remove", locked=False, quick=False):
    """``quick``: what keeps Roodini busy is its own quick commands (Undo, Grow and the like),
    so their buttons stay live and further clicks wait their turn. Picks of the new Select are no job here: the tools
    stay on, and Remove waits behind them (``Workspace._after_picks``)."""
    from . import canvas_select_bar

    service, ws = bar.service, getattr(bar, "canvas_bars", None)
    facts = bar.refresher.get()
    picking = ws is not None and only_picks(ws)
    masked = quick_mask.on(pc)  # PhotoCraft reports no selection meanwhile, though the artist sees one
    working = service.busy() and not picking
    busy = bool(pending or working or service.layers or pc.get("waiting"))
    held = bool(((pending or working) and not quick) or service.layers or pc.get("waiting"))
    editable = bool(pc.get("documentKey") and pc.get("connected") and not held and not masked)
    # Fit, zoom, the eye and screen mode change only the view: they stay on while results wait (not during a job).
    viewable = bool(pc.get("documentKey") and pc.get("connected")
                    and not ((pending and not quick) or working or pc.get("waiting")))
    have_selection = bool(editable and pc.get("selection"))
    method = AUTO if bar.remove_scene == AUTO else bar.model_choice.get()
    share = selection_share(pc)
    bounds = pc.get("selection")
    # The size of the selection is said on the Remove bar only, never on the picture.
    words, short_words, _tip = selection_words(bar, pc)
    computer = bar.computer(mode_for(mode) if mode in TOOL_MODES else None)
    waits = _waits(bar, computer, method) if mode == "remove" else None
    ready = not bar.go.disabled
    if picking:  # that button is off for a pick's own job too: what else would keep it off decides
        ready = not waits and (method == AUTO or method in bar._model_ids)
    can_remove = bool((have_selection or (picking and editable)) and not busy and ready)
    said = ""  # what the count's hint says in place of its usual words
    if masked:
        count, said = QUICK_MASK, quick_mask.WORDS
    elif picking:
        count = canvas_select_bar.FINDING
    elif not bounds:
        count = MAKE_SELECTION
    elif busy:
        count = "Working…" if not service.layers else "Review results"
    elif not can_remove and waits:
        count, said = waits  # Remove waits for its computer, or the method is not on it
    elif not can_remove:
        count = "Checking selection…" if bar._advice.get("status") in ("sampling", "loading") else "Check method"
    elif method == AUTO and bar._advice.get("method") == removal_plan.AUTO_REMOVAL:
        available = {i for i, _ in (facts.get("models") or {}).get("remove", [])
                     if model_visible(service.app.settings, i, "remove")}
        n = removal_plan.planned(share, available) if share is not None else 0
        count = f"≈ {n} result" + ("s" if n != 1 else "") if n else "Automatic results"
    else:
        n = bar.variation_count(mode)
        count = f"{n} result" + ("s" if n != 1 else "")
    # Before a removal that may cost money, the line under Remove says who gets the picture.
    paid = canvas_cloud.paid_line(bar, "remove", pc) if mode == "remove" else ""
    short = canvas_cloud.paid_line(bar, "remove", pc, short=True) if paid else ""
    if paid and can_remove:
        count, said = short, f"{paid} Click to change the method."
    if bar._note:
        count = said = bar._note[0]
    # The layer choice (layer_scope): its row under the bar, and a hidden chosen layer stops Remove with its reason.
    scope = None
    if mode == "remove" and not service.layers:
        scope = layer_scope.view(pc, "remove", layer_scope.on_layer(bar))
    if scope is not None and scope.blocked and can_remove:
        can_remove = False
    free = SimpleNamespace(busy=lambda: False, layers=service.layers) if picking else service
    reason = cw.blocked(free, pc, pending) or quick_mask.reason(pc)
    if can_remove:
        why_not = ""
    elif reason or not (bounds or picking):
        why_not = reason or NO_SELECTION
    elif scope is not None and scope.blocked:
        why_not = scope.blocked
    elif bar._note:
        why_not = bar._note[0]
    elif waits:
        why_not = waits[1]
    elif bar._advice.get("status") in ("sampling", "loading"):
        why_not = CHECKING
    else:
        why_not = "Choose a removal method first."
    not_exact = canvas_select_bar.why_not_exact(ws, pc) if ws is not None and mode == "remove" else NO_SELECTION
    go_tip, count_tip = hint("remove.go"), hint("remove.count")
    return Display((pc.get("document") or {}).get("name", ""), words, computer.name,  # a cloud model names its provider
                   computer.words, _method_name(bar, method) or "Choose method",
                   count_tip.but(said) if said else count_tip, count, pixels,
                   bar.remove_cast.get(), editable, can_remove, have_selection, busy, mode, locked,
                   reason=reason, remove_reason=why_not, paid=bool(short) and count == short,
                   engine_state=getattr(computer, "tone", "") or computer.state, engine_tip=_computer_hint(computer),
                   scope=scope.button if scope is not None and scope.show else "",
                   scope_tip=scope.tip if scope is not None else "", scope_line=scope.line if scope is not None else "",
                   scope_warn=bool(scope is not None and scope.warn),
                   viewable=viewable, outline_hidden=uncover.outline_hidden(service),
                   selection_short=short_words, selection_tip=_selected_hint(bar, pc) if words else "",
                   paid_row=bool(short), method_tip=_method_hint(bar, method, waits, paid),
                   go_tip=go_tip.but(f"{go_tip} {paid}") if paid else go_tip,
                   can_exact=not not_exact, exact_reason=not_exact,
                   exacting=mode == "remove" and ws is not None and canvas_select_bar.exacting(ws),
                   setup_line=guide_card.bar_line(ws) if computer.key == "own" else "")


def _method_name(bar, method):
    """The Remove bar's method in its plain name (round 4 #29), without the words of what it is good for, which the
    menu says: "RORem", "Patch without AI". Its full name is the tooltip."""
    if not method or method == AUTO:
        return method
    return names.shown_model(bar, method, "remove").split(" · ")[0]


def _method_tip(bar, method):
    """The Remove bar method's tooltip: its full name, with its codes and its computer. A method whose full name is old
    words (the patch without AI's saved key "Local background repair") says its plain words instead."""
    said = names.result(method)
    if said != method:
        shown = names.shown_model(bar, method, "remove")
        return shown if shown != method else said
    return method


def _waits(bar, computer, method):
    """(count line, tooltip) while Remove waits for its computer or its method is not there, else None."""
    name = computer.name
    if bar.needs_computer() and not computer.live:
        if computer.state == engine_link.CONNECTING:
            return f"Connecting to {name}…", f"Roodini is connecting to {name}. Remove works as soon as it answers."
        if computer.state == engine_link.NOT_INSTALLED:
            return "No AI engine yet · patch without AI only", (
                computer.sentence + " Patch without AI works without it: pick it under Method.")
        if computer.state == engine_link.NOT_RUNNING:
            return "AI engine not running · patch without AI only", (
                computer.sentence + " Patch without AI works without it: pick it under Method.")
        if computer.state == engine_link.READY:
            return f"Reading the models on {name}…", computer.sentence
        return f"{name} is not answering", (f"{name} is not answering, so Remove waits. Patch without AI works "
                                            "without it: pick it under Method.")
    if (computer.live and computer.remote and method and method != AUTO and method not in bar._model_ids
            and not canvas_cloud.manual(bar._model())):
        return (f"Not on {name} · choose a method",
                f"{name} has no {method}. Pick another method, or switch back to a computer that has it.")
    return None


def builder(name):
    from . import (
        canvas_engine,
        canvas_expand,
        canvas_help,
        canvas_results,
        canvas_select,
        canvas_tools,
        canvas_update,
    )

    return {
        "generate": canvas_tools.prompt, "fill": canvas_tools.prompt, "history": canvas_tools.history,
        "expand": canvas_expand.build, "advanced": canvas_tools.advanced, "references": canvas_tools.references,
        "select": canvas_select.build, "refine": canvas_select.refine,
        "engine": canvas_engine.engine, "cloud": canvas_engine.cloud, "models": canvas_engine.models,
        "generation": canvas_engine.generation, "local_engine": canvas_engine.local_engine,
        "reconnect": canvas_engine.reconnect, "settings": canvas_tools.settings, "layout": canvas_tools.layout,
        "method": canvas_tools.method, "pixels": canvas_tools.pixels, "view": canvas_tools.view,
        "results": canvas_results.results, "progress": canvas_results.progress, "compare": canvas_results.compare,
        "held": canvas_results.held, "said": canvas_say.dock, "guide": guide_card.build,
        "help": canvas_help.build, "news": canvas_help.news_card, "update": canvas_update.build,
    }[name]


def _settle_focus(field):
    """Aqua can give the focus back to the card itself after the first redraw. Keep it in the box."""
    if not field.winfo_exists():
        return
    try:
        current = field.focus_get()
    except (KeyError, tk.TclError):
        return
    if current is not None and current is not field and current.winfo_toplevel() is field.winfo_toplevel():
        field.focus_set()


def _reflow_prompt(card):
    """Keep the native window active and preserve the edit position across a resize."""
    def fields():
        """The prompt (a box of lines on Generate, Edit and the running job's card, a field on Expand and Select) and
        the number fields. A card whose field never takes the cursor by itself has it among these and None as
        ``field``."""
        return [field for field in (card.field, *getattr(card, "numeric_fields", ())) if field is not None]

    focus = card.window.focus_get()
    # Value, cursor, selection and scroll (canvas_widgets.edit_state).
    states = [(cw.edit_state(field), focus is field) for field in fields()]

    if card.cleanup:
        card.cleanup()
        card.cleanup = None
    for child in card.body.winfo_children():
        child.destroy()
    card.refresh = builder(card.name)(card)
    # Select's card and its slim bar take each other's place here: an error for a field more would close all the bars.
    for field, (state, focused) in zip(fields(), states, strict=False):
        if state[0] != field.get():  # A document switch can reset Expand during reflow.
            continue
        cw.restore_edit_state(field, state)
        if focused:
            field.focus_set()


class Workspace:
    # A run pressed while picks run, (tool, time.monotonic()), until it starts or is dropped (``_after_picks``).
    _behind = None
    _slim_until = float("-inf")  # (``slim``)
    # The tool whose brush button switched PhotoCraft's Selection Brush on, "" once it is to go (``_follow_brush``).
    _brush_tool = None
    _hand_watched = False  # the bindings of ``_hand_back`` are made
    _on_keys = False  # Tab was used since the last press of a mouse button: the artist walks through the controls
    _answering = float("-inf")  # until then a click on Roodini is still being answered (``_keeps_keyboard``)
    _card_clicked = None  # the work card there was at the last press
    _from_photocraft = False  # since the last press on Roodini PhotoCraft was in front, and no other program after it
    _with_us = float("-inf"), None  # when Roodini had the keyboard last, and where the pointer was then
    _in_job, _job_from = False, None  # a job's card shows (``_hold_for_job``), and where the pointer was as it began
    _exact_pressed = float("-inf")

    def __init__(self, bar):
        self.bar = bar
        self.active = self.pending = False
        self.strips = {}
        self.mode = bar.prefs.get("canvasTool", "remove")
        if self.mode not in ("remove", "generate", "fill", "expand", "select"):
            self.mode = "remove"
        self.drafts = {name: tk.StringVar(bar.root) for name in ("generate", "fill", "expand")}
        self.settings = {name: {} for name in self.drafts}
        self.target = "auto"
        self.main = self.side = self.toast = self.side_key = self.last_error = None
        self.guide = None  # the setup's card (guide_card), which has a place of its own beside whatever else is open
        # What the last job left to say on its tool's card (canvas_say.after, or tell()), until it is closed or a run
        # starts; the Remove bar's docked panel that shows it there; the finished job it was read from.
        self.told = self.said = None
        self._outline_said = False  # once a session (_outline_line)
        self._done_key = None
        self._was_running = False
        self.toast_until = 0.0
        self.toast_held = False
        self._refiner = None
        self._told = []  # the job's notes about its result already shown as a notice (_surfaces)
        self.syncing = self.failed = False
        # The outages, (computer, episode), whose reconnect card has opened: one card per outage, however many jobs,
        # side cards or tool visits come between (engine_link.EngineLink.episode).
        self.reconnect_seen = set()
        self.remember = bar.prefs.get("canvasRemember", True)
        self.width = self.height = 0
        self.last_layout = None
        self.bounds = None
        self.pins = canvas_layout.clean_pins(bar.prefs.get("canvasPins"))
        self.models_size = ModelsCard.saved_size(bar.prefs) if self.remember else None
        if not self.remember:
            self.pins.clear()
        self.pixels = saved_grow_pixels(bar.prefs.get("canvasGrow", bar.service.selection.grow_pixels))
        self.document_key = ""
        self.selection_key = None
        self.growing = False
        # Quick commands clicked in a row: (action, document key, document name, tab), the one running,
        # whether they hold ``pending``, and when the last of them ended.
        self._queue = deque()
        self._running = None
        self._quick = False
        self._quick_at = 0.0
        # Cards and the Remove bar that were just replaced under the pointer, kept still and deaf
        # until the card in their place has settled: [(until, card)] and {strip name: until}.
        self._lingering = []
        self._linger = {}  # 0.0 while asked for and not yet needed
        self._linger_asked = 0.0
        # Whether a job runs (None: not seen running), and the paid providers it sent a request to, for its Cancelled
        # notice.
        self._run = None
        self._paid = []
        # The last Edit went without the references its model could not use ("Run without references"): + More too.
        self.skipped_references = False
        # The waiting batch's changed spot as fractions of PhotoCraft's window, decided once per batch
        # ((variationSet, fractions)), and the batch whose card the artist moved themselves.
        self._spot = None
        self._spot_pinned = None
        # Select's pick arrow on the picture itself (canvas_pick.PicturePicker), made the first time it is needed.
        self.picker = None
        # The new Select: its picks in line, and Pick on the picture (canvas_live.LivePick), made when it is needed.
        self.picks = PickQueue(self)
        self.live = None
        self._alone_said = set()  # the errors printed once by ``_alone``
        # Why the toolbars and cards stand aside for PhotoCraft now ("dialog", "tab"), or None (``aside``).
        self.aside = None
        bar.root._roodini_tip_zone = self.tip_zone  # where no tooltip may lie (ui.Tips)

    def open(self):
        """Resume this workspace, including any job or review already in progress."""
        bar = self.bar
        if bar.tether.available and not bar.tied:
            bar._show_joey(waiting=True)
            return False
        if not self.active:
            try:
                bar.model_box.close()
                bar._quick_remove = ""
                bar.select_tab(self._tab())
                self.active = True
            except Exception:  # noqa: BLE001 - Joey remains available to retry setup
                traceback.print_exc()
                bar._show_joey()
                return False
        self.sync()
        if self.active:
            from . import canvas_help, canvas_update

            canvas_help.on_open(self)  # round 4 #31: what is new, at the first start after an update
            canvas_update.on_open(self)
        return self.active and not bar.gui_hidden and not bar.canvas_waiting

    def close(self):
        if self.active:
            self.active = False
            self.last_layout = None
            self._queue.clear()
            self._settled(everything=True)
            for slot in ("side", "toast", "said", "guide", "main"):
                self._drop(slot)
            for strip in self.strips.values():
                strip.hide()
            if self.picker is not None:
                self.picker.hide()
            self._rest_picks()

    def _alone(self, step):
        """Run ``step`` in a guard of its own: an error in it is printed, once however often it comes, and the rest goes
        on. ``sync`` answers any other error by closing all of Roodini's bars."""
        try:
            step()
        except Exception as err:  # noqa: BLE001 - the bars matter more
            said = getattr(step, "__qualname__", ""), repr(err)
            if said not in self._alone_said:
                self._alone_said.add(said)
                traceback.print_exc()

    def _rest_picks(self):
        """Roodini goes out of sight: Pick goes off, and the picks and the run that wait go. One that runs goes in."""
        if getattr(self, "live", None) is not None:
            self._alone(self.live.hide)
        if getattr(self, "picks", None) is not None:
            self._alone(self.picks.drop_waiting)

    def fold(self):
        self.bar.hide()

    def _drop(self, attr):
        card = getattr(self, attr)
        if card:
            setattr(self, attr, None)
            card.destroy()
            self.last_layout = None

    def under_pointer(self, rect, window=None):
        """Whether the pointer rests on ``rect`` (x, y, width, height) or just beside it. With
        ``window``, only while that window is on screen."""
        try:
            if window is not None and not window.winfo_viewable():
                return False
            x, y = self.bar.root.winfo_pointerxy()
        except tk.TclError:
            return False
        if (x, y) == (-1, -1):  # the pointer is on another screen
            return False
        left, top, width, height = rect
        slack = px(SLACK)
        return left - slack <= x < left + width + slack and top - slack <= y < top + height + slack

    def _retire_main(self):
        self._retire("main")

    def _retire(self, attr, *, unseen=False):
        """Take the work card away, or the card in another slot. If it lies under the pointer, a second click meant for it would
        land on whatever comes next: leave it in place, greyed and deaf, until that has settled. ``unseen``: nothing takes
        its place, so for the eye it goes at once."""
        card = getattr(self, attr)
        if not card:
            return
        x, y = card.point or (0, 0)
        w, h = card.size or (0, 0)
        if card.point and self.under_pointer((x, y, w, h), card.window) and card.retire():
            setattr(self, attr, None)
            self.last_layout = None
            if unseen:
                card.window.attributes("-alpha", UNSEEN)
            self._lingering.append((time.monotonic() + SETTLE, card))
            self.bar.root.after(round(SETTLE * 1000) + 20, self.sync)
        else:
            self._drop(attr)

    def _settled(self, everything=False):
        """Remove what was left in place for a moment once its time is up (or at once)."""
        now = time.monotonic()
        keep = []
        for until, card in self._lingering:
            if everything or now >= until:
                card.destroy()
            else:
                keep.append((until, card))
        self._lingering = keep
        for name, until in list(self._linger.items()):
            # A bar asked to stay that no card replaced (the job did not start) is let go too.
            if everything or (now >= until if until else now - self._linger_asked > 1.0):
                del self._linger[name]
                self.last_layout = None

    def _tab(self):
        # A shared server outpaints using its edit models. Local installations have Expand.
        if self.mode == "expand" and self.bar.service.app_for("fill").settings.remote_fibo:
            return "fill"
        return self.mode

    def _apply_advanced(self):
        # The visible draft belongs to the current mode. Commit before replacing
        # the card or running a job, but leave X/Escape as explicit cancellation.
        return not self.side or self.side_key != "advanced" or self.side.apply_settings()

    def _mask_ready(self, *, discard=False):
        return self._refiner is None or self._refiner.can_leave(discard=discard)

    def navigate(self, mode):
        service = self.bar.service
        # Only a connection check running (no job), or only picks: the tools stay free, and those go on by themselves.
        free = engine_link.connecting(service) or only_picks(self)
        if self.pending or (service.busy() and not free) or service.layers:
            self.notice(cw.blocked(service, pending=self.pending))
            return False
        if not self._mask_ready() or not self._apply_advanced():
            return False
        if self.side and (not self.side.pinned or self.side_key not in cw.PERSISTENT_PANELS):
            self._drop("side")
        self._retire_main()
        self.mode = mode
        self.bar.select_tab(self._tab())
        self.bar.prefs["canvasTool"] = mode
        self.bar._save_prefs()
        self.last_layout = None
        self.sync()
        live = getattr(self, "live", None)
        if mode == "select" and live is not None and not live.on:
            live.begin()  # the artist opened Select: the picture answers
            self.sync()
        return True

    def open_tool(self, mode):
        """Switch tools after a click on Roodini, then put the cursor in the tool's text box.

        A tool change from PhotoCraft's menu, a finished job or a resize leaves the keyboard alone.
        """
        if not self.navigate(mode):
            return False
        field = getattr(self.main, "field", None)
        if field is not None and field.winfo_exists() and self.main.point is not None:
            cw.cursor_to_end(field)  # a long draft shows its end, where the cursor is; a short one its start
            field.focus_force()
            field._root().after_idle(_settle_focus, field)
        elif mode == "remove":
            # Without a picture the Remove tools stay hidden, and the click would seem to do nothing.
            reason = "" if only_picks(self) else cw.blocked(self.bar.service, self.bar.watcher.snapshot())
            if reason:
                self.notice(reason)
        return True

    def _job_view(self, state):
        if state["state"] == "running" and not self.growing and not is_pick(self, state):
            # Finished results waiting for the artist's word, or for a PhotoCraft dialog to close (Service._ask).
            return "held" if state.get("held") else "progress"
        if self.bar.service.layers and state.get("variations"):
            return "results"
        return None

    def not_now(self):
        """Why no panel opens now, or "": a job runs, or its results wait."""
        job = self._job_view(self.bar.service.state.snapshot())
        return {None: "", "held": HELD_FIRST,
                "results": "Keep or discard the current results before opening this panel."}.get(
            job, "Wait for the current operation to finish before opening this panel.")

    def panel(self, name):
        if not self.active:
            return
        if self.side and self.side_key == name:
            self.side.window.lift()
            return
        if name and name != "compare":
            why = self.not_now()
            if why:
                self.notice(why)
                return
        if not self._mask_ready(discard=name is None) or (name and not self._apply_advanced()):
            return
        self._drop("side")
        self.side_key = name
        if name:
            try:
                if name == "refine":
                    # Opening the mask editor cancels a queued automatic removal.
                    self.bar._quick_remove = ""
                card_type = ModelsCard if name == "models" else Card
                self.side = card_type(self, "panel:" + name, builder(name))
            except Exception:  # noqa: BLE001 - retain a route to the tools on older editor versions
                traceback.print_exc()
                self.notice("This panel could not open. Close it and try again.")
                return
        self.last_layout = None
        self.sync()

    def notice(self, text, *, tone="warn"):
        """A short notice beside the card in use: amber, or mint for good news (``tone`` "ok"). It lives at least
        TOAST_SECONDS, longer for a long one, and never goes while the pointer rests on it."""
        self._drop("toast")
        self.toast_held = False
        if text and self.active:
            def message(card):
                row = cw.frame(card.body, padx=9, pady=6)
                color = cw.MINT if tone == "ok" else cw.WARN
                cw.label(row, str(text), color=color).configure(
                    wraplength=max(px(160), min(px(460), self.width - px(105))))
                cw.button(row, "", card.close, icon="close", tone="flat")
            self.toast = Card(self, "panel:notice", message)
            words = len(str(text).split())
            self.toast_until = time.monotonic() + max(TOAST_SECONDS, TOAST_PER_WORD * words)
            toast = self.toast

            def enter(_event):
                if self.toast is toast:
                    self.toast_held = True

            def leave(_event):
                if self.toast is toast:
                    self.toast_held = False
                    self.toast_until = max(self.toast_until, time.monotonic() + HOLD)

            toast.window.bind("<Enter>", enter, add="+")
            toast.window.bind("<Leave>", leave, add="+")
        self.sync()

    def _good_news(self, text):
        """A notice in mint. A stand-in ``notice`` (tests, older callers) takes the text alone."""
        if getattr(self.notice, "__func__", None) is Workspace.notice:
            self.notice(text, tone="ok")
        else:
            self.notice(text)

    # the line a job leaves on its tool's card (canvas_say) -------------------------------------------------------

    def tell(self, text, *, level="info", detail="", actions=(), tool=None):
        """Put ``text`` on the line of a tool's card (the one in use by default), as a finished job does. It stays
        until it is closed or a run starts."""
        st = self.bar.service.state.snapshot()
        self.told = canvas_say.told(text, level=level, detail=detail, actions=actions, tool=tool or self.mode,
                                    serial=st.get("serial", 0), document=st.get("document", ""))
        self.last_layout = None
        self.sync()

    def dismiss(self):
        """The line's ×: it goes, on every card. One about Quick Mask, a run that waits or a Make exact goes alone: what
        the last job left is there again after it."""
        from . import canvas_select_bar

        own = canvas_select_bar.line(self)
        if own is not None:
            own["close"]()
        else:
            if (self.told or {}).get("text") == NO_OUTLINE:
                self._outline_known(True)
            self.told = None
        self._drop("said")
        self.last_layout = None
        self.sync()

    def told_here(self):
        """The line for the tool in use, or None: a line stays with its tool, and comes back when it is opened. What
        stands in the way now, or is on its way, comes first (canvas_select_bar.line)."""
        from . import canvas_select_bar

        own = canvas_select_bar.line(self)
        if own is not None:
            return own
        told = self.told
        return told if told is not None and told.get("tool") == self.mode else None

    def _follow_job(self, st, own_pick=False):
        """A run that starts clears the line; a run that ends leaves what it has to say (canvas_say.after). A pick of
        the new Select does neither: its own bar says what became of it, and a line such as Bring back's stays."""
        running, pick = st["state"] == "running", is_pick(self, st)
        if running and not pick:
            if not self._was_running:
                self.told = None
            self._was_running = True
            return
        self._was_running = False
        if running:
            return
        key = st.get("serial", 0), st.get("finished"), st["state"], st.get("message")
        if key == self._done_key:
            return
        self._done_key = key
        if pick or st["state"] == "idle":  # idle: nothing ran since Roodini started
            return
        if own_pick and st.get("kind") == "select" and st["state"] != "done":
            return  # the Refine card says under its preview what went wrong; once a pick worked that card is gone
        self.told = canvas_say.after(st, self.mode)

    def _review_ended(self, st):
        """Why the results card ended by itself (Service._end_review: undone, deleted, picture closed), once. A
        workspace that opens later starts at the current note and says nothing old. A later empty note means the card
        came back (Redo, Service._look_for_redo): the notice that said it ended goes if it still shows."""
        ended = st.get("reviewNote") or {}
        if getattr(self, "_review_note_seq", None) is None:
            self._review_note_seq = ended.get("seq", 0)
        elif ended.get("seq", 0) != self._review_note_seq:
            self._review_note_seq = ended.get("seq", 0)
            if ended.get("text"):
                self.notice(ended["text"])
                self._review_toast = self.toast
            elif self.toast is not None and self.toast is getattr(self, "_review_toast", None):
                self._drop("toast")

    def _made_line(self, st):
        """The tool's line that says Generate's new picture stayed open (MADE_STAYS) goes once that picture is closed
        (Service._look_made_left)."""
        if (getattr(self, "told", None) or {}).get("text") == MADE_STAYS and not st.get("madeStays"):
            self.told = None
            self.last_layout = None

    def _outline_known(self, closed):
        """Remember that the artist knows of the missing outline (no line about it), or that it was seen on."""
        if bool(self.bar.prefs.get(OUTLINE_CLOSED)) != closed:
            self.bar.prefs[OUTLINE_CLOSED] = closed
            self.bar._save_prefs()

    def _outline_line(self, idle):
        """PhotoCraft draws no outline around the selection there is, and Roodini did not hide it (up to 0.51 it was
        lost for good when PhotoCraft was closed while results waited): said once a session on the tool in use, with a
        button that shows it. The line goes once the outline is on. Not said to an artist who has closed it before, or
        who switched the outline off with Roodini's own menu, until the outline was seen on."""
        seen = getattr(self.bar.service, "uncover", None)
        if not isinstance(seen, uncover.Uncover):
            return
        # On again; or a Redo brought results back, and Show it would be refused.
        if (seen.shown is True or self.bar.service.layers) and (self.told or {}).get("text") == NO_OUTLINE:
            self.told = self.last_layout = None
        if seen.shown is True:
            self._outline_known(False)
        elif seen.theirs:
            self._outline_known(True)
        elif (idle and self.told is None and not self._outline_said and seen.no_outline()
              and not self.bar.prefs.get(OUTLINE_CLOSED)):
            self._outline_said = True
            self.told = canvas_say.told(NO_OUTLINE, actions=("outline",), tool=self.mode)
            self.last_layout = None

    def _cancelled(self, st, pc):
        """Say what a stopped run left behind: the service's own words never reach the toolbars. Cancel does not take
        back a request already sent to a paid provider, so the notice then names who may still charge for it."""
        if is_pick(self, st):  # its own bar says "Stopped."
            self._run, self._paid = None, []
            return
        if st["state"] == "running":
            if self._run is None and not self.growing:
                self._run, self._paid = True, []
            if self._run is not None and st.get("model") in PROVIDER_NAMES and st["model"] not in self._paid:
                self._paid.append(st["model"])
            return
        run, paid, self._run, self._paid = self._run, self._paid, None, []
        if run is None or st["state"] != "cancelled":
            return
        if st.get("message") == DISCARDED:  # finished results the artist let go on their card
            words = getattr(self.bar.service, "aside_words", None)
            words = words() if callable(words) else ""
            if isinstance(words, str) and words:  # they can still be added until the next run: Bring back
                self.tell(words, actions=("bring",))
            else:
                self.notice(DISCARDED)
            return
        if st.get("left"):  # an Expand whose new canvas could not be taken back (Service._take_back): it says how
            self.tell(st["message"], level="warn")
            return
        if self.bar.service.layers:
            text = "Cancelled. Your earlier results are still here."
        else:
            text = "Cancelled. Nothing was changed in PhotoCraft." if paid else CANCELLED
        if paid:
            names = paid[0] if len(paid) == 1 else ", ".join(paid[:-1]) + " and " + paid[-1]
            text += f" {names} may still charge for the request{'s' if len(paid) > 1 else ''} already sent."
        self.notice(text)

    def _surfaces(self, pc):
        from . import canvas_engine

        service = self.bar.service
        st = service.state.snapshot()
        pick = is_pick(self, st)
        if self.growing and (pick or not service.busy()):
            self.growing = False
        # The job's note that PhotoCraft converts the result to the picture's CMYK or Lab colours (bridge.CONVERTED)
        # is a notice, once per run: on the cards it is only in a title's tooltip. A notice of the same moment below
        # (an error, Generate's closing words, Cancelled) still has the last word.
        notes = [text for text in st.get("notices", ()) if text in CONVERTED.values()]
        fresh = [text for text in notes if text not in self._told]
        self._told = notes  # the next run starts without them
        if fresh:
            self.notice(fresh[-1])
        self._review_ended(st)
        computer = self.bar.computer(mode_for(self.mode) if self.mode in TOOL_MODES else None)
        down = canvas_engine.unavailable(self.bar, computer)
        outage = (computer.key, computer.episode)
        # A pick made in the Refine card's preview: the card stays open and says under the preview what went wrong. A
        # pick of the new Select: its own bar says it.
        own_pick = pick or bool(self._refiner and self._refiner.picking and st.get("kind") == "select")
        # A failure, and Generate's or Select's closing words, stay on the tool's card as its line (canvas_say), not
        # as a toast that goes: the reconnect card still opens for a computer that stopped answering.
        if st["state"] == "error" and not pick:
            self.last_error = st.get("finished"), st.get("message")
        else:
            self.last_error = None
        self._follow_job(st, own_pick)
        self._made_line(st)
        self._cancelled(st, pc)
        task = self._job_view(st)
        job = task is not None
        idle = not (job or service.layers or self.pending or service.busy())
        self._outline_line(idle)
        if idle and self.bar.tab.get() != self._tab():
            # Expand runs through Edit on a shared computer and as a tool of its own on this computer's engine. After
            # the Edit computer changed (the toolbar's menu, the Computer card, the browser page) Expand follows it.
            try:
                self.bar.select_tab(self._tab())
            except Exception:  # noqa: BLE001 - the next refresh tries again
                traceback.print_exc()
        if not job and self.mode != "remove":
            task = self.mode
        keep_mask = self._refiner and (self._refiner.dirty or self._refiner.saving or self._refiner.picking)
        if self.side and not keep_mask and job != (self.side_key == "compare"):
            self._drop("side")
        reconnecting = bool(self.side and self.side_key == "reconnect")
        if reconnecting and getattr(self.side, "computer_key", computer.key) != computer.key:
            self._drop("side")  # it was about another tool's computer
        elif reconnecting and computer.state == engine_link.READY:
            if getattr(self.side, "saw_outage", False):  # a card opened by hand on a working computer stays
                self._drop("side")
                self._good_news(f"{computer.name} is answering again.")
        elif reconnecting and down:
            self.reconnect_seen.add(outage)
            self.side.saw_outage = True
        elif down and outage not in self.reconnect_seen and not job and not self.side and not self.pending:
            # Once per outage, as soon as nothing is in its way: also after a job or a side card that was open.
            self.panel("reconnect")
            if self.side and self.side_key == "reconnect":
                self.reconnect_seen.add(outage)
                self.side.saw_outage = True
        self.failed = down
        if self.toast and not self.toast_held and time.monotonic() >= self.toast_until:
            self._drop("toast")
        # Results and the editing tools switch layouts at different widths.
        thresholds = (560, 900, 1800) if task == "results" else (800,)
        version = task, tuple(self.width < px(w) for w in thresholds), task == "select" and self.slim()
        if self.main and self.main_version != version:
            if self.main.name == task and hasattr(self.main, "field"):
                _reflow_prompt(self.main)
            else:
                self._retire_main()
        if task and not self.main:
            self.main = Card(self, task, builder(task))
        self.main_version = version
        sizes = visible_sizes(pc)
        # Edit and Expand: the tools' row also says how much is selected (Strip._paint_operations).
        words = self.mode in WORDS_MODES and bool(pc.get("document"))
        if self.compact:
            sizes["operations"] = px(COMPACT_WORDS if words else COMPACT_TOOLS)
        elif words:
            sizes["operations"] = px((SIZES["operations"][0] + WORDS, SIZES["operations"][1]))
        if self.compact and "remove" in sizes:
            # Before a removal that may be paid a third row says so, and with a selection it says how much of the
            # picture is selected (Strip._small_remove): the size is said on the bar, never on the picture.
            paid = not self.main and canvas_cloud.paid_line(self.bar, "remove", pc, short=True)
            selected = not self.main and selection_share(pc) is not None
            sizes["remove"] = px(COMPACT_PAID if paid or selected else COMPACT_REMOVE)
        if "remove" in sizes and not self.main:
            # The layer choice is a row of its own under the Remove bar, for a picture of several layers.
            scope = layer_scope.view(pc, "remove", layer_scope.on_layer(self.bar))
            if scope.show and not service.layers:
                width, height = sizes["remove"]
                sizes["remove"] = (width, height + px(SCOPE_ROW[1] if self.compact else SCOPE_ROW[0]))
        if self.main:
            sizes.pop("remove", None)
        # The Remove bar's line, in a panel docked just above it, so the bar stays usable.
        if self.mode == "remove" and not self.main and self.told_here() is not None and "remove" in sizes:
            if self.said is None:
                self.said = Card(self, "panel:said", builder("said"))
                self.last_layout = None
        elif self.said is not None:
            self._drop("said")
        # The setup of the AI on this computer. It decides by itself whether it has something to show.
        guide_card.offer(self, calm=not down and not job)
        for card in (self.main, self.side, self.said, self.guide):
            if card and not card.closed and card.refresh:
                card.refresh()
        if self.main:
            sizes[self.main.name] = self.main.measure()
        return sizes, job

    def _spot_box(self, pc, rect):
        """The waiting results' changed spot on screen, or None. Its place in PhotoCraft's window is decided once per
        batch, at the first layout with the results, so zooming or panning never moves the card under the pointer;
        moving or resizing the window does. Known only where PhotoCraft's window is: tied (``rect``), or filling the
        screen."""
        service = self.bar.service
        st = service.state.snapshot()
        spot, batch = st.get("spot"), st.get("variationSet")
        if not service.layers or not spot or not st.get("variations"):
            self._spot = None
            return None
        if self._spot is None or self._spot[0] != batch:
            view = pc.get("view")
            image = getattr(service, "image", None)
            mine = (isinstance(view, dict) and image is not None
                    and list(view.get("document") or []) == [getattr(image, "index", None),
                                                               getattr(image, "name", None)])
            self._spot = batch, canvas_layout.spot_fractions(view, spot) if mine else None
        fractions = self._spot[1]
        if fractions is None:
            return None
        if rect is None:
            view = pc.get("view") or {}
            try:
                # PhotoCraft's window is in points; the screen in pixels, which are its points times ppp where Roodini
                # sees real pixels (Linux, and Windows once aware: scale.screen_aware), else its points.
                real = sys.platform.startswith("linux") or (sys.platform == "win32" and scale.aware())
                factor = float(view.get("ppp") or 1) if real else 1.0
                width, height = (float(n) * factor for n in view.get("window") or ())
                screen = self.bar.root.winfo_screenwidth(), self.bar.root.winfo_screenheight()
            except (TypeError, ValueError, tk.TclError):
                return None
            if abs(width - screen[0]) > 0.08 * screen[0] or abs(height - screen[1]) > 0.08 * screen[1]:
                return None
            rect = 0, 0, screen[0], screen[1]
        return canvas_layout.spot_on_screen(fractions, rect)

    @staticmethod
    def stand_aside(pc):
        """Why Roodini's toolbars and cards make way for PhotoCraft now, or None: a PhotoCraft dialog is open (its
        OK and Cancel must never be covered), or Tab has hidden PhotoCraft's panels (a clear screen means a clear
        screen). Read from the watcher's ``chrome`` (menu.chrome_of); unknown counts as no."""
        chrome = pc.get("chrome") if isinstance(pc, dict) else None
        if not isinstance(chrome, dict):
            return None
        if chrome.get("dialog") is True:
            return "dialog"
        if chrome.get("tab") is True:
            return "tab"
        return None

    def _canvas_area(self, pc):
        """(PhotoCraft's canvas area on screen, what must stay clickable over it) where the watcher reports them and
        Roodini is tied to PhotoCraft's window; else (None, []), and the toolbars keep their usual margins."""
        from .canvas_pick import photocraft_on_screen

        chrome = pc.get("chrome") if isinstance(pc, dict) else None
        if not isinstance(chrome, dict) or not self.bar.tied:
            return None, []
        client = photocraft_on_screen(self.bar)
        return canvas_layout.area_on_screen(chrome, client), canvas_layout.holes_on_screen(chrome, client)

    def _at_rest(self, avoid, where, view):
        """What the bars keep clear of now: ``avoid``, PhotoCraft's task bar. That hangs under the picture and goes
        along while the picture is moved, and bars that follow it jump about on what the artist wants to see. So they
        stay until it has lain still for STILL. Where the picture did not move it is followed at once (a new selection
        takes it along), and so it is in a window or canvas (``where``) of another size."""
        now, lies = time.monotonic(), (view or {}).get("zoom") and (view["zoom"], list(view.get("center") or ()))
        place, lay, newest, kept, since = getattr(self, "_task_bar", None) or (None, None, avoid, avoid, now)
        if place != where or (avoid != newest and lies == lay):
            kept = avoid
        if avoid != newest:
            since = now
        if avoid != kept:
            if now - since >= STILL:
                kept = avoid
            elif getattr(self, "_follows", None) is None:
                self._follows = self.bar.root.after(round(STILL * 1000) + 50, self._follow)
        self._task_bar = where, lies, avoid, kept, since
        return kept

    def _follow(self):
        self._follows = None
        self.sync()

    def _layout(self, pc):
        bar = self.bar
        guide_card.follow(self, pc)
        aside = self.stand_aside(pc)
        if aside:
            if getattr(self, "aside", None) != aside:
                self.aside = aside
                self.conceal()  # nothing is lost: everything comes back where it was once PhotoCraft is done
            return True
        if getattr(self, "aside", None):
            self.aside = None
            self.last_layout = None
        rect = None
        if bar.tied:
            rect = bar.tether.rect()
            if rect is None:
                return bool(self.last_layout)
            bounds = work_area(rect)
        else:
            bounds = 0, 0, bar.root.winfo_screenwidth(), bar.root.winfo_screenheight()
        if any(s.press for s in self.strips.values()) or any(
                s and (s.press or s.tap) for s in (self.main, self.side, self.toast, self.said, self.guide)):
            return True
        self.bounds = bounds
        self.width, self.height = bounds[2] - bounds[0], bounds[3] - bounds[1]
        if self.width < px(420) or self.height < px(320):
            return False
        self.compact = (bool(bar.prefs.get("canvasCompact")) or self.width < px(1160)
                        or self.height < px(675))
        sizes, job = self._surfaces(pc)
        for card in (self.main, self.side, self.toast, self.said, self.guide):
            if card and card.settling():
                card.settle(0)  # controls a refresh has just built ignore presses too
        extras = [card for card in (self.said, self.side, self.toast) if card]
        popups = {card.name: card.measure() for card in extras}
        guide = self.guide
        if guide is not None and self.side is not None:  # another card is open: this one waits out of sight
            if guide.point is not None:
                guide.put_away()
            guide = None
        if guide is not None:
            popups[guide.name] = guide.measure()
        spot = self._spot_box(pc, rect)
        batch = self.bar.service.state.snapshot().get("variationSet") if spot is not None else None
        area, avoid = self._canvas_area(pc)
        avoid = self._at_rest(avoid, (bounds, area), pc.get("view"))
        key = (bounds, tuple(sizes.items()), tuple(popups.items()), bar.tether.hwnd, tuple(sorted(self._linger)),
               spot, self._spot_pinned == batch, area, tuple(avoid))
        state = describe(bar, pc, self.pixels, self.pending, self.mode, job,
                         quick=self._quick or self.growing or only_picks(self))
        points, shines = guide_card.ring(self)
        if points or shines:
            state = replace(state, ring=points, shines=shines)
        self.document_key = pc.get("documentKey") or ""
        self.selection_key = pc.get("selectionKey")
        if key != self.last_layout:
            # Inside PhotoCraft's canvas where it reports it (off its menus, panels and task bar), else fixed margins.
            insets = (canvas_layout.insets_for(bounds, area) if area is not None
                      else None if bar.tied else px((20, 32, 20, 64)))
            points = canvas_layout.positions(bounds, sizes, self.pins, insets=insets, spot=spot,
                                             yield_pins=self._spot_pinned != batch, avoid=avoid)
            if spot is not None and not canvas_layout.fits(bounds, sizes, points):
                spot = None  # no room off the spot (a small window): the usual places
                points = canvas_layout.positions(bounds, sizes, self.pins, insets=insets, avoid=avoid)
            if not canvas_layout.fits(bounds, sizes, points):
                return False
            for name, strip in self.strips.items():
                if name not in sizes:
                    if name in self._linger and strip.point is not None:
                        # The Remove bar just pressed stays put, greyed and deaf, while the job's card settles.
                        if not self._linger[name]:
                            self._linger[name] = time.monotonic() + SETTLE
                            bar.root.after(round(SETTLE * 1000) + 20, self.sync)
                        strip.settle_until = self._linger[name]
                        strip.draw(state)
                    else:
                        strip.hide()
            for name, point in points.items():
                if self.main and name == self.main.name:
                    self.main.show(point)
                    continue
                if name not in self.strips:
                    self.strips[name] = Strip(self, name)
                strip = self.strips[name]
                strip.resize(sizes[name])
                new = strip.point is None
                strip.place(point)
                strip.draw(state)
                strip.attach()
                if new:
                    strip.window.deiconify()
            for card in extras:
                point = self._float(card, bounds, sizes, points, spot)
                if card.point is not None:
                    card.window.lift()  # before it moves: Windows then tells Tk the place it had, and Tk would forget the new one
                card.show(point)
                points[card.name], sizes[card.name] = point, card.size
            if guide is not None:
                if guide.room is not None:
                    guide.room = None  # it was made shorter (``_float``): with more room it is whole again
                    guide.measure()
                point = canvas_layout.corner(bounds, guide.size, guide.name, self.pins, sizes, points, area, avoid, spot)
                # Without a picture PhotoCraft shows its start page, with New and Open at the top left.
                if not pc.get("document") or (point is None and guide_card.has_to_come(self)):
                    point = self._float(guide, bounds, sizes, points, spot)
                if point is not None:
                    guide.show(point)
                elif guide.point is not None:
                    guide.put_away()
            self.last_layout = key
        else:
            for name in sizes:
                if name in self.strips:
                    self.strips[name].draw(state)
        return True

    def _float(self, card, bounds, sizes, points, spot):
        """Where a card beside the bar goes (canvas_layout.floating). A card that would cover the tools' row (one as
        tall as the window, at a large Interface size) is made shorter, to scroll, and placed again off the row: its
        full height is tried first at every layout, so it grows back where there is room."""
        if getattr(card, "room", None) is not None:
            card.room = None
            card.measure()
        # Open already, in a window that is as it was: its upper edge stays where it is.
        stays = card is getattr(self, "side", None) and card.point and getattr(card, "within", None) == bounds
        top, card.within = card.point[1] if stays else None, bounds
        point = canvas_layout.floating(bounds, card.size, card.name, self.pins, sizes, points, spot=spot, top=top)
        # A pinned card, and Manage models at a size the artist dragged it to, keep what the artist chose.
        chosen = card.name in self.pins or (isinstance(card, ModelsCard) and getattr(self, "models_size", None))
        room = None if chosen else canvas_layout.room(bounds, card.size, point, sizes, points)
        if room is not None and hasattr(card, "room"):
            card.room = room
            card.measure()
            point = canvas_layout.floating(bounds, card.size, card.name, self.pins, sizes, points, spot=spot, top=top)
        return point

    def tip_zone(self, window):
        """Where on screen no tooltip of a control in ``window`` may lie (ui.Tips): on the one bar, all of its parts
        that lie together (the tools' row, the computer, the Remove bar or the tool's card, and its line). None for any
        other window: a tooltip keeps clear of that window alone."""
        parts = {strip.window: canvas_layout._box(strip.point, (strip.width, strip.height))
                 for strip in self.strips.values() if strip.point is not None}
        parts.update({card.window: canvas_layout._box(card.point, card.size)
                      for card in (self.main, self.said) if card and not card.closed and card.point is not None})
        own = parts.pop(window, None)
        return canvas_layout.together(own, list(parts.values())) if own else None

    def conceal(self):
        """Unmap existing controls without destroying fields, pins or work in progress."""
        self.last_layout = None
        self._queue.clear()  # quick commands waiting their turn would run unseen
        self._settled(everything=True)
        for strip in self.strips.values():
            strip.hide()
        if self.picker is not None:
            self.picker.hide()  # the picture takes PhotoCraft's clicks again while Roodini is hidden
        if getattr(self, "aside", None) != "dialog" or self.bar.gui_hidden or self.bar.canvas_waiting:
            # Not for a dialog of PhotoCraft's alone: Pick only rests until that is closed, and what waits goes on.
            self._rest_picks()
        for card in (self.main, self.side, self.toast, self.said, self.guide):
            if card:
                card.put_away()

    def sync(self):
        if not self.active or self.syncing or self.bar.gui_hidden:
            return
        self.syncing = True
        try:
            self._settled()
            self._pump()
            laid_out = self._layout(self.bar.watcher.snapshot())
            if not laid_out:
                if not self.bar.canvas_waiting:
                    self.bar._show_joey(waiting=True)
            elif self.bar.canvas_waiting:
                self.bar._dismiss_joey()
            self._follow_pick(laid_out)
            for step in (self.picks.pump, self._follow_brush, self._hand_back):
                self._alone(step)
        except Exception:  # noqa: BLE001 - retain a retry target if a native window is lost
            traceback.print_exc()
            self.close()
            self.bar._show_joey()
        finally:
            self.syncing = False

    def _follow_pick(self, laid_out):
        """The picks on the picture itself. While the Refine card picks, canvas_pick's windows lie over the canvas and
        take the clicks; else in Select, where PhotoCraft lets it (canvas_live.usable), Pick watches the artist's hand.
        Without either the card's preview alone picks."""
        from . import canvas_live, canvas_pick

        pc, live = self.bar.watcher.snapshot(), getattr(self, "live", None)
        hidden = not laid_out or not self.active or self.bar.gui_hidden or getattr(self, "aside", None)
        if self.picker is None and not hidden and canvas_pick.ready(self, pc) is not None:
            self.picker = canvas_pick.PicturePicker(self)
        if self.picker is not None:
            self.picker.hide() if hidden else self.picker.update()
        if live is None and not hidden and self.mode == "select" and canvas_live.usable(self, pc):
            live = self.live = canvas_live.LivePick(self)
        if live is not None:
            self._alone(live.update)
        picking, view = getattr(live, "picking", False) is True, self.bar.select_view_panel
        if not picking and self.mode == "select" and view.operation == "intersect" and not self.slim():
            view.operation = "replace"  # the card has no button for the overlap
        self.bar.watcher.rulers_wanted = picking or bool(self.picker is not None and self.picker.shown)

    def slim(self) -> bool:
        """Whether Select shows as the new slim bar instead of its card: while Pick can work (canvas_live.usable), and
        SLIM_STAYS longer, so that a view unknown for a moment, as during a zoom to fit, never swaps the two."""
        from . import canvas_live

        now = time.monotonic()
        if canvas_live.usable(self, self.bar.watcher.snapshot()):
            self._slim_until = now + SLIM_STAYS
        return now < self._slim_until

    def _after_picks(self, tool, run):
        """A run of ``tool`` pressed while picks run: it waits behind them (PickQueue.then), and the tool's line says
        so. An artist who has gone to another tool meanwhile has changed their mind: then it does not start. Nor does it
        ever in another picture than the one it was pressed on."""
        picture = picture_key(self.bar.watcher.snapshot())

        def start():
            self._behind = None
            if self.active and self.mode == tool:
                pc = self.bar.watcher.snapshot()
                if pc.get("document") and picture_key(pc) != picture:
                    self.notice(canvas_actions.MOVED)
                else:
                    run()  # without a picture it says why it cannot

        self._behind = tool, time.monotonic()
        self.picks.then(tool, start)
        self.last_layout = None
        self.sync()

    def _remove_picked(self):
        """Remove what the picks have just selected. Automatic first looks at the new selection (Bar._update)."""
        from . import canvas_select_bar

        pc = self.bar.watcher.snapshot()
        why = canvas_select_bar.blocked(self, pc)
        self.document_key, self.selection_key = pc.get("documentKey") or "", pc.get("selectionKey")  # as it is now
        if why:
            self.notice(why)
        elif self.selection_key and self.bar.remove_scene == AUTO:
            self.bar._quick_remove = self.selection_key
        else:
            self.invoke("go", None, None)

    def _follow_brush(self):
        """At the end of every ``sync``: PhotoCraft's Selection Brush, switched on with a brush button here, goes back
        to the artist's own tool (LentTool) once the tool it was pressed in is left or a run starts, so that its pink
        never lies over results. While Roodini is hidden nothing comes here, and the artist goes on painting."""
        lent, brushes = getattr(self.bar.service, "lent", None), canvas_actions.BRUSHES
        if getattr(lent, "use", "") not in brushes:
            if self._running not in brushes and not any(action in brushes for action, *_ in self._queue):
                self._brush_tool = None  # else it is on its way, for the tool it was pressed in
        elif self._brush_tool is None:
            self._brush_tool = self.mode
        elif self._brush_tool and (self._brush_tool != self.mode
                                   or self._job_view(self.bar.service.state.snapshot()) is not None):
            self._brush_tool = ""  # asked once: where it cannot be now, LentTool tries again itself
            lent.want("")

    def _hand_back(self):
        """At the end of every ``sync``, and soon after a mouse button is let go on Roodini: PhotoCraft gets the
        keyboard back once nothing of Roodini's needs it. Windows only: elsewhere no window can be brought forward."""
        tether, root = self.bar.tether, self.bar.root
        if tether.available is not True:
            return
        if not self._hand_watched:
            self._hand_watched = True
            for sequence, act in (("<ButtonPress>", self._hand_on_mouse), ("<ButtonRelease>", self._hand_lets_go),
                                  ("<KeyPress-Tab>", self._hand_on_keys), ("<KeyRelease-Tab>", self._hand_on_keys)):
                root.bind_all(sequence, act, add="+")
        front = tether.front()
        if front in ("photocraft", ""):
            self._from_photocraft = front == "photocraft"
        if front == "roodini":
            self._with_us = time.monotonic(), root.winfo_pointerxy()
        self._hold_for_job(front)
        if not self._keeps_keyboard() and front == "roodini":
            tether.give_back()

    def _hold_for_job(self, front):
        """A job has begun: the bar or card it was started from goes away, and Windows gives its keyboard to PhotoCraft.
        The job's own card takes it over, so that Esc stops the job (``_at_job``)."""
        card, began = self.main, self._in_job
        self._in_job = card is not None and card.name == "progress"
        if self._in_job and not began:
            last, self._job_from = self._with_us
            field = self.bar.root.focus_get() if front == "roodini" else None  # one the artist types in keeps it
            if (front in ("photocraft", "roodini") and time.monotonic() - last < HAND_JOB and self._at_job()
                    and not (field is not None and field.winfo_class() in FIELDS)):
                card.window.focus_force()

    def _at_job(self):
        """Whether Esc may still mean the job that runs: the pointer is on Roodini, or rests where it was as the job
        began. Once the artist goes on in the picture the keyboard is PhotoCraft's again."""
        root, was = self.bar.root, self._job_from
        at = root.winfo_pointerxy()
        rests = was is not None and max(abs(a - b) for a, b in zip(at, was, strict=True)) <= HAND_RESTS
        return rests or root.winfo_containing(*at) is not None

    def _keeps_keyboard(self):
        """Whether something of Roodini's needs the keyboard, or may in a moment."""
        root, now = self.bar.root, time.monotonic()
        answering = now < self._answering
        if self.bar.tether.down(*HAND_KEYS):
            if answering:
                self._answering = now + HAND_HELD
            return True
        if answering or self._on_keys:
            return True
        try:
            grab, field = root.grab_current(), root.focus_get()
        except KeyError:  # they have a window Tk itself made, such as a list that is open
            return True
        if grab is not None or (field is not None and field.winfo_class() in FIELDS):
            return True
        if self.bar.gui_hidden or self.bar.canvas_waiting:
            return False  # Joey alone, who needs none
        live = getattr(self, "live", None)
        return bool(self.side is not None
                    or (self.main is not None and self.main.name == "progress" and self._at_job())
                    # Esc stops the picks and the run behind them. While Pick is on it does so from PhotoCraft too.
                    or (self._picking() and not (live is not None and live.on)))

    def _hand_on_mouse(self, event):
        self._on_keys, self._card_clicked, self._answering = False, self.main, time.monotonic() + HAND_HELD
        self._with_us = time.monotonic(), self.bar.root.winfo_pointerxy()
        back, self._from_photocraft = self._from_photocraft, False
        if back:
            self._out_of_old_field(event.widget)

    def _out_of_old_field(self, pressed):
        """The first press on the work card after the artist was in PhotoCraft: Windows puts the cursor back into the
        text field that had it before. A press beside that field means something else, so the cursor leaves it, and the
        next letter is PhotoCraft's again. The words stay."""
        try:
            card = pressed.winfo_toplevel()
            if (getattr(self.main, "window", None) is not card  # another one keeps the keyboard anyway
                    or any(widget.winfo_class() in FIELDS for widget in (pressed, pressed.master))):
                return  # into a field, or on the example an empty one shows
            field = card.focus_lastfor()
            if field is not None and field.winfo_class() in FIELDS:
                card.focus_set()
        except (AttributeError, KeyError, tk.TclError):
            pass  # a window Tk itself made

    def _hand_on_keys(self, _event):
        self._on_keys = True

    def _hand_lets_go(self, _event):
        """Bound to all windows, so it comes after the control's own answer to the click."""
        opened = self.main is not self._card_clicked and getattr(self.main, "field", None) is not None
        wait = HAND_OPENS if opened else HAND_BACK
        until = self._answering = time.monotonic() + wait / 1000

        def over():
            if self._answering == until:  # else the next click has begun
                self._answering = float("-inf")
            self._alone(self._hand_back)

        self.bar.root.after(wait, over)

    def drag(self, strip, point):
        size = strip.size if isinstance(strip, Card) else (strip.width, strip.height)
        strip.place(canvas_layout.clamp(self.bounds, size, point))

    def pin(self, strip):
        size = strip.size if isinstance(strip, Card) else (strip.width, strip.height)
        self.pins[strip.name] = canvas_layout.pin(self.bounds, size, strip.point)
        service = self.bar.service
        if strip.name in canvas_layout.WORKFLOWS and service.layers:
            # Moved by the artist while results wait: their place wins over the changed spot for this batch.
            self._spot_pinned = service.state.snapshot().get("variationSet")
        self._save()

    def reset(self, name, *, all_bars=False):
        if all_bars or name == "panel:models":
            self.models_size = None
        if all_bars:
            self.pins.clear()
        else:
            self.pins.pop(name, None)
        if self.side:
            self.side.within = None  # back to its usual place, not only as high as it is now (_float)
        self._save()

    def _scope(self, on):
        """The Remove bar's layer menu (canvas_dropdown._scope): the choice every tool shares, kept for next time."""
        choice = getattr(self.bar, "layer_and_below", None)
        if choice is not None:
            choice.set(bool(on))
        self._save()

    def _save(self):
        self.last_layout = None
        self.bar.prefs["canvasPins"] = dict(self.pins) if self.remember else {}
        if self.remember and self.models_size:
            self.bar.prefs["canvasModelsSize"] = list(self.models_size)
        else:
            self.bar.prefs.pop("canvasModelsSize", None)
        self.bar._save_prefs()
        self.sync()

    def _method(self, value):
        if value == AUTO:
            self.bar._scene_picked(AUTO)
        elif value in self.bar._model_ids:
            self.bar._model_picked(value)
        self.bar._save_prefs()
        self.sync()

    def _amount(self, pixels):
        self.bar.prefs["canvasGrow"] = self.pixels = pixels
        self._save()

    def _editor(self, action, key):
        """Queue a quick PhotoCraft command. Clicks made while one runs wait their turn, so three
        quick clicks on Undo undo three steps instead of being refused."""
        if not self.active or not key or len(self._queue) >= QUEUE_LIMIT:
            return
        doc = self.bar.watcher.snapshot().get("document") or {}
        # The tab too, (its place, its file): two open pictures can share a name (canvas_actions._same_tab).
        tab = None if doc.get("index") is None else (doc["index"], doc.get("path") or "")
        self._queue.append((action, key, doc.get("name") or "", tab))
        self._pump()
        self.sync()

    def _own_work(self):
        """Whether Roodini's own quick commands are running, waiting their turn or have just ended, or its picks are."""
        return bool(self._quick or self.growing or self._queue or self._picking()
                    or time.monotonic() - self._quick_at < SETTLING_KEYS)

    def _picking(self):
        """Whether picks of the new Select run or wait: quick commands clicked meanwhile come after them."""
        return getattr(getattr(self, "picks", None), "busy", False) is True

    def _pump(self):
        """Start the next queued command once the one before it has ended, and no pick runs or waits."""
        service = self.bar.service
        if self._running == "grow":
            over = not (self.growing and service.busy())
            st = service.state.snapshot()
            pick = is_pick(self, st)  # one that began right after it: how the Grow ended is not known any more
            if over or pick:
                self._running = None
                self._quick_at = time.monotonic()
                if not pick and st.get("state") != "done":
                    self._queue.clear()  # the clicks after it counted on it
        picking = self._picking()
        while self._running is None and self._queue and not picking:
            if not self.active:
                self._queue.clear()
            elif self.pending and not self._quick:
                return  # another canvas operation ends first
            else:
                action, key, name, tab = self._queue.popleft()
                self.pending = self._quick = True
                if action == "grow":
                    self._grow(key, name, tab)
                else:
                    self._command(action, key, name, tab)
        if self._running is None and self._quick and (picking or not self._queue):
            self.pending = self._quick = False
            self._quick_at = time.monotonic()

    def _command(self, action, key, name, tab=None):
        self._running = action

        def done(error):
            self._running = None
            self._quick_at = time.monotonic()
            if error:
                self._queue.clear()  # the clicks after it counted on it
                self.notice(error)
            self._pump()
            self.sync()

        def run():
            try:
                canvas_actions.run_editor(self.bar.service, action, key, name=name, wait=2.0, tab=tab)
            except Exception as exc:  # noqa: BLE001 - report unsupported editor commands on the bar
                self.bar.call_soon(done, str(exc))
            else:
                self.bar.call_soon(done, "")

        threading.Thread(target=run, daemon=True, name="Roodini canvas control").start()

    def _grow(self, key, name, tab=None):
        """Grow the selection in front. Roodini's own command before it may have changed the
        document since the click, so the same picture in front, by name and tab, is enough."""
        service = self.bar.service
        try:
            canvas_actions.grow_selection(service, canvas_actions.front(service, name, tab) or key, self.pixels)
        except (ValueError, RuntimeError, OSError) as exc:
            self._queue.clear()
            self._quick_at = time.monotonic()
            self.bar._say(str(exc), ui.BAD)
            return
        self.growing = True
        self._running = "grow"

    def escape(self):
        """Esc on a toolbar or work card stops the running job, as its Cancel does. Without one it ends a box or the
        picks, with the run that waits for them, then switches Pick off (LivePick). It does nothing else: hiding Roodini
        stays with the logo, the close button and the shortcut."""
        if self.main and self.main.name == "progress" and not self.main.closed:
            self.cancel_job()
        elif (self.live is not None and self.live.escape()) or self.picks.cancel():
            self.last_layout = None
            self.sync()
        return "break"

    def cancel_job(self):
        """Cancel the running job whenever its Cancel button would, not while it stops or adds its result."""
        service = self.bar.service
        st = service.state.snapshot()
        if st["state"] != "running" or st.get("committing") or st.get("ready") or self.growing:
            return False  # finished results are never thrown away by Esc: only Discard on their card
        with service.state.lock:
            if getattr(service.state, "cancel_requested", False):
                return False
        service.cancel()
        self.sync()
        return True

    def _card(self, name):
        """The open card called ``name`` (a work card, a panel or the Remove bar's line), or None."""
        return next((card for card in (self.main, self.side, self.said, self.toast, self.guide)
                     if card is not None and not card.closed and card.name == name), None)

    def keep_choice(self, name):
        """(label, on, change) for the right-click menu's pin of the card ``name``, or None: the choice its title's
        small diamond made before. A panel stays open when switching tools (cw.PERSISTENT_PANELS) or after choosing
        (Method, View); the results card stays where it is instead of its usual place (canvas_layout.pin)."""
        card = self._card(name)
        if card is None:
            return None
        if name == "results":
            def keep_here():
                if "results" in self.pins:
                    self.reset("results")
                elif card.point:
                    self.pin(card)
            return KEEP_HERE, "results" in self.pins, keep_here
        label = cw.keep_open(card)
        return (label, bool(card.pinned), card.pin_toggle) if label else None

    def context_menu(self, name, widget, event):
        """Right-click on a toolbar or card: keep a card open or in its place (keep_choice), or put it, or every
        toolbar and card, back in its default place."""
        if not self.active or self.bar.gui_hidden or not widget.winfo_exists():
            return
        menu = tk.Menu(widget, tearoff=False, background=cw.BG, foreground=cw.TEXT, font=self.bar.fonts.body,
                       activebackground=cw.ACTIVE, activeforeground=cw.MINT, selectcolor=cw.MINT)
        keep = self.keep_choice(name)
        if keep is not None:
            label, on, change = keep
            menu.keep = tk.BooleanVar(menu, on)  # the menu owns its tick
            menu.add_checkbutton(label=label, variable=menu.keep, command=change)
            menu.add_separator()
        if self.document_key and name in self.strips:  # on the toolbars
            hidden = uncover.outline_hidden(self.bar.service)
            menu.add_command(label=EDGES_BACK if hidden else EDGES_MENU,
                             command=lambda: self.invoke("edges", None, None))
            menu.add_separator()
        placed = name in self.pins or (name == "panel:models" and self.models_size)
        menu.add_command(label="Reset position", command=lambda: self.reset(name),
                         state="normal" if placed else "disabled")
        menu.add_command(label="Reset all positions", command=lambda: self.reset(name, all_bars=True),
                         state="normal" if self.pins or self.models_size else "disabled")
        cw.popup(widget, menu, offset=(event.x_root - widget.winfo_rootx(), event.y_root - widget.winfo_rooty()))

    def invoke(self, action, strip, event):
        bar = self.bar
        key = self.document_key
        if action == "explain":
            # A switched-off button. Say why, in the words of its tooltip.
            why = strip._hit(event)[1] if strip is not None and event is not None else ""
            if why:
                self.notice(why)
                if why == CHECKING and guide_card.ring(self)[0]:
                    self._remove_picked()  # in the first removal a press that comes a moment too soon counts all the same
            return
        if action in ("undo", "redo", "add", "subtract", "grow", "go", "exact") and not self._mask_ready():
            return
        if action == "visibility":
            bar.toggle_gui()
        elif action == "fold":
            self.fold()
        elif action in ("generate", "select", "fill", "remove", "expand"):
            self.open_tool(action)
        elif action == "refine":
            self._pick_tool = "mask"
            self.panel("refine")
        elif action in ("method", "pixels", "view", "engine", "scope"):
            from . import canvas_dropdown

            # Anchor to the actual hit, including compact strips and the repair-count link.
            for x, y, width, height, name, _ in strip.hits:
                if name == action and x <= event.x < x + width and y <= event.y < y + height:
                    canvas_dropdown.show(self, strip.cv, action, (px(x), px(y + height)))  # hits: design pixels
                    break
        elif action in ("settings", "layout"):
            self.panel(action)
        elif action == "setup":
            guide_card.open_card(self)
        elif action == "cast":
            bar.remove_cast.set(not bar.remove_cast.get())
            self._save()
        elif action == "exact":
            before, self._exact_pressed = self._exact_pressed, time.monotonic()
            if self._exact_pressed - before >= TWICE:
                # In line with the other picks, with its own outcome on the line of the tool it was asked in.
                self.picks.add(Pick("exact", tool=self.mode))
                self.last_layout = None
                self.sync()
        elif action == "go" and only_picks(self) and bar.tab.get() == "remove":
            self._after_picks("remove", self._remove_picked)
        elif action in ("grow", "go"):
            # A Grow clicked while Roodini's own Grow or Undo runs, or has just run, waits its turn: its
            # document key may predate that command, so the same picture in front will do (_grow).
            own = action == "grow" and self._own_work()
            if bar.service.layers or (not own and (self.pending or bar.service.busy())):
                return
            pc = bar.watcher.snapshot()
            stale = key != pc.get("documentKey") or self.selection_key != pc.get("selectionKey")
            if (not key or (stale and not own) or not pc.get("selection") or not pc.get("connected")
                    or pc.get("waiting") or bar.tab.get() != "remove"):
                self.notice("Selection changed. Check the current selection.")
                self.sync()
                return
            if action == "grow":
                self._editor("grow", key)
            else:
                if strip is not None and strip.point is not None and self.under_pointer(
                        (*strip.point, strip.width, strip.height), strip.window):
                    # When the job's card takes over, this bar stays a moment so a second click
                    # lands on it instead of on the picture. The moment starts when it would go (_layout).
                    self._linger[strip.name] = 0.0
                    self._linger_asked = time.monotonic()
                bar.generate(canvas=True)
                self.sync()
        else:
            if not key:  # Show it, on a card whose picture was closed meanwhile
                self.notice(cw.blocked(self.bar.service, self.bar.watcher.snapshot()))
            if action in canvas_actions.BRUSHES:
                self._brush_tool = self.mode  # its brush goes when this tool is left (_follow_brush)
            self._editor(action, key)

    def submit(self, margins=None, *, skip_references=False):
        from .canvas_submit import submit

        if self._mask_ready() and self._apply_advanced():
            submit(self, margins, skip_references=skip_references)

    def add_repair(self, method):
        """+ More after an Automatic removal: one repair with the method picked from its menu."""
        from .canvas_submit import add_repair

        if self._mask_ready():
            add_repair(self, method)
