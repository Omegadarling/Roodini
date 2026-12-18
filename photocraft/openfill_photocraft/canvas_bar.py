# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""PhotoCraft-owned controls for the Canvas bar. Each toolbar and inspector moves independently."""

from __future__ import annotations

import sys
import threading
import time
import tkinter as tk
import traceback
from collections import deque

from openfill.config import model_visible

from . import (
    canvas_actions,
    canvas_cloud,
    canvas_layout,
    canvas_say,
    canvas_start,
    engine_link,
    layer_scope,
    names,
    outcome,
    removal_plan,
    scale,
    ui,
    uncover,
)
from . import canvas_widgets as cw
from .bridge import CONVERTED
from .canvas_card import Card, ModelsCard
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
from .removal_advice import AUTO
from .scale import px
from .selection import saved_grow_pixels
from .selection_advice import area_label
from .service import DISCARDED, HELD_FIRST, MADE_STAYS, selection_share
from .tips import NO_SELECTION

CANCELLED = outcome.CANCELLED
# A toast lives this long at least, and longer for a long sentence (seconds per word); the pointer on it holds it,
# and it stays HOLD seconds more after the pointer leaves.
TOAST_SECONDS, TOAST_PER_WORD, HOLD = 7.0, 0.4, 2.0
# What a job's model says while a request to a paid provider is out ("Rendering with OpenAI...", cloud_jobs._Session).
PROVIDER_NAMES = frozenset(name for name, _key in PROVIDERS.values())
# Quick PhotoCraft commands clicked while one runs wait their turn, up to this many.
QUEUE_LIMIT = 10
# Clicks made this soon after OpenFill's own command may still carry the document as it was before it.
SETTLING_KEYS = 1.0
TOOL_MODES = ("generate", "select", "fill", "remove", "expand")
# The results card's pin in its right-click menu: it stays where it is instead of its usual place.
KEEP_HERE = "Keep the results here"
# The selection outline, in the right-click menu since the Undo bar and its eye are gone (PhotoCraft has Undo, Redo,
# Fit and screen modes of its own). While OpenFill hides the outline for the results it says how to bring it back.
EDGES_MENU = "Show or hide the selection outline"
EDGES_BACK = "Show the selection outline again"


def work_area(rect):
    """Clip a partly off-screen editor to the monitor containing most of its window."""
    if sys.platform != "win32":
        return rect
    import ctypes
    from ctypes import wintypes as wt

    class Monitor(ctypes.Structure):
        _fields_ = [("size", wt.DWORD), ("screen", wt.RECT), ("work", wt.RECT), ("flags", wt.DWORD)]

    user = ctypes.windll.user32
    user.MonitorFromRect.restype = wt.HANDLE
    monitor = user.MonitorFromRect(ctypes.byref(wt.RECT(*rect)), 2)
    data = Monitor()
    data.size = ctypes.sizeof(data)
    if not monitor or not user.GetMonitorInfoW(wt.HANDLE(monitor), ctypes.byref(data)):
        return rect
    w = data.work
    return max(w.left, rect[0]), max(w.top, rect[1]), min(w.right, rect[2]), min(w.bottom, rect[3])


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
    measured (soft edges by opacity) once OpenFill has read the selection; until then it is the share of its bounds,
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


def describe(bar, pc, pixels, pending, mode="remove", locked=False, quick=False):
    """``quick``: what keeps OpenFill busy is its own quick commands (Undo, Grow and the like),
    so their buttons stay live and further clicks wait their turn."""
    service = bar.service
    facts = bar.refresher.get()
    busy = bool(pending or service.busy() or service.layers or pc.get("waiting"))
    held = bool(((pending or service.busy()) and not quick) or service.layers or pc.get("waiting"))
    editable = bool(pc.get("documentKey") and pc.get("connected") and not held)
    # Fit, zoom, the eye and screen mode change only the view: they stay on while results wait (not during a job).
    viewable = bool(pc.get("documentKey") and pc.get("connected")
                    and not ((pending and not quick) or service.busy() or pc.get("waiting")))
    have_selection = bool(editable and pc.get("selection"))
    method = AUTO if bar.remove_scene == AUTO else bar.model_choice.get()
    share = selection_share(pc)
    bounds = pc.get("selection")
    # The size of the selection is said on the Remove bar only, never on the picture.
    words, short_words, words_tip = selection_words(bar, pc)
    tip = bar._advice.get("tip", "") if method == AUTO else _method_tip(bar, method)
    can_remove = bool(have_selection and not busy and not bar.go.disabled)
    computer = bar.computer(mode_for(mode) if mode in TOOL_MODES else None)
    waits = _waits(bar, computer, method) if mode == "remove" else None
    if not bounds:
        count = "Make a selection"
    elif busy:
        count = "Working…" if not service.layers else "Review results"
    elif not can_remove and waits:
        count, tip = waits  # Remove waits for its computer, or the method is not on it
    elif not can_remove:
        count = "Checking selection…" if bar._advice.get("status") in ("sampling", "loading") else "Check method"
    elif method == AUTO and bar._advice.get("method") == removal_plan.AUTO_REMOVAL:
        available = {i for i, _ in (facts.get("models") or {}).get("remove", [])
                     if model_visible(service.app.settings, i, "remove")}
        n = removal_plan.repairs(share, available) if share is not None else 0
        count = f"≈ {n} result" + ("s" if n != 1 else "") if n else "Automatic results"
    else:
        n = bar.variation_count(mode)
        count = f"{n} result" + ("s" if n != 1 else "")
    # The Computer bar: the tool's computer, the same words in every tool on it (a cloud model names its provider).
    source, status = computer.name, computer.words
    engine_tip = computer.sentence + {engine_link.NOT_ANSWERING: " Click to reconnect or choose another computer.",
                                      engine_link.NOT_INSTALLED: canvas_start.CLICK,
                                      engine_link.NO_MODELS: canvas_start.CLICK_MODEL,
                                      engine_link.NOT_RUNNING: canvas_start.CLICK_SETTINGS}.get(computer.state, "")
    # Before a removal that may cost money, the line under Remove says who gets the picture.
    paid = canvas_cloud.paid_line(bar, "remove", pc) if mode == "remove" else ""
    short = canvas_cloud.paid_line(bar, "remove", pc, short=True) if paid else ""
    if mode != "select" and canvas_cloud.manual(bar._model()):
        if mode == "remove":
            tip = method + "\n" + paid
            if can_remove:
                count = short
    elif paid and can_remove:
        tip = (tip or count) + "\n" + paid
        count = short
    if bar._note:
        tip = count = bar._note[0]
    # The layer choice (layer_scope): its row under the bar, and a hidden chosen layer stops Remove with its reason.
    scope = None
    if mode == "remove" and not service.layers:
        scope = layer_scope.view(pc, "remove", layer_scope.on_layer(bar))
    if scope is not None and scope.blocked and can_remove:
        can_remove = False
    reason = cw.blocked(service, pc, pending)
    if can_remove:
        why_not = ""
    elif reason or not bounds:
        why_not = reason or NO_SELECTION
    elif scope is not None and scope.blocked:
        why_not = scope.blocked
    elif bar._note:
        why_not = bar._note[0]
    elif waits:
        why_not = waits[1]
    elif bar._advice.get("status") in ("sampling", "loading"):
        why_not = "Checking the selection…"
    else:
        why_not = "Choose a removal method first."
    return Display((pc.get("document") or {}).get("name", ""), words, source,
                   status, _method_name(bar, method) or "Choose method", tip or count, count, pixels,
                   bar.remove_cast.get(), editable, can_remove, have_selection, busy, mode, locked,
                   reason=reason, remove_reason=why_not, paid=bool(short) and count == short,
                   engine_state=computer.state, engine_tip=engine_tip,
                   scope=scope.button if scope is not None and scope.show else "",
                   scope_tip=scope.tip if scope is not None else "", scope_line=scope.line if scope is not None else "",
                   scope_warn=bool(scope is not None and scope.warn),
                   viewable=viewable, outline_hidden=uncover.outline_hidden(service),
                   selection_short=short_words, selection_tip=words_tip, paid_row=bool(short))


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
            return f"Connecting to {name}…", f"OpenFill is connecting to {name}. Remove works as soon as it answers."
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
        "held": canvas_results.held, "said": canvas_say.dock,
        "help": canvas_help.build, "news": canvas_help.news_card,
    }[name]


def _picture(doc):
    """Which open picture a watcher snapshot's document is: its tab, where the snapshot says, and its name."""
    return doc.get("index"), doc.get("name")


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
    focus = card.window.focus_get()
    # The prompt (a box of lines on Generate, Edit and the running job's card, a field on Expand and Select) and
    # the number fields: value, cursor, selection and scroll (canvas_widgets.edit_state).
    states = [(cw.edit_state(field), focus is field)
              for field in (card.field, *getattr(card, "numeric_fields", ()))]

    if card.cleanup:
        card.cleanup()
        card.cleanup = None
    for child in card.body.winfo_children():
        child.destroy()
    card.refresh = builder(card.name)(card)
    for field, (state, focused) in zip((card.field, *getattr(card, "numeric_fields", ())), states, strict=True):
        if state[0] != field.get():  # A document switch can reset Expand during reflow.
            continue
        cw.restore_edit_state(field, state)
        if focused:
            field.focus_set()


class Workspace:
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
        # What the last job left to say on its tool's card (canvas_say.after, or tell()), until it is closed or a run
        # starts; the Remove bar's docked panel that shows it there; the finished job it was read from.
        self.told = self.said = None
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
        # The kind, canvas size and picture of the job now running, and the paid providers it sent a request to, for its
        # Cancelled notice.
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
        # Why the toolbars and cards stand aside for PhotoCraft now ("dialog", "tab"), or None (``aside``).
        self.aside = None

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
            from . import canvas_help

            canvas_help.on_open(self)  # round 4 #31: what is new, at the first start after an update
        return self.active and not bar.gui_hidden and not bar.canvas_waiting

    def close(self):
        if self.active:
            self.active = False
            self.last_layout = None
            self._queue.clear()
            self._settled(everything=True)
            for slot in ("side", "toast", "said", "main"):
                self._drop(slot)
            for strip in self.strips.values():
                strip.hide()
            if self.picker is not None:
                self.picker.hide()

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
        """Take the work card away. If it lies under the pointer, a second click meant for it would
        land on whatever comes next: leave it in place, greyed and deaf, until that has settled."""
        card = self.main
        if not card:
            return
        x, y = card.point or (0, 0)
        w, h = card.size or (0, 0)
        if card.point and self.under_pointer((x, y, w, h), card.window) and card.retire():
            self.main = None
            self.last_layout = None
            self._lingering.append((time.monotonic() + SETTLE, card))
            self.bar.root.after(round(SETTLE * 1000) + 20, self.sync)
        else:
            self._drop("main")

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
        # Only a connection check running (no job): the tools stay free, and the check goes on by itself.
        checking = engine_link.connecting(service)
        if self.pending or (service.busy() and not checking) or service.layers:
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
        return True

    def open_tool(self, mode):
        """Switch tools after a click on OpenFill, then put the cursor in the tool's text box.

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
            reason = cw.blocked(self.bar.service, self.bar.watcher.snapshot())
            if reason:
                self.notice(reason)
        return True

    def _job_view(self, state):
        if state["state"] == "running" and not self.growing:
            # Finished results waiting for the artist's word, or for a PhotoCraft dialog to close (Service._ask).
            return "held" if state.get("held") else "progress"
        if self.bar.service.layers and state.get("variations"):
            return "results"
        return None

    def panel(self, name):
        if not self.active:
            return
        if self.side and self.side_key == name:
            self.side.window.lift()
            return
        if name and name != "compare":
            job = self._job_view(self.bar.service.state.snapshot())
            if job:
                self.notice("Keep or discard the current results before opening this panel." if job == "results"
                            else HELD_FIRST if job == "held"
                            else "Wait for the current operation to finish before opening this panel.")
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
        """The line's ×: it goes, on every card."""
        self.told = None
        self._drop("said")
        self.last_layout = None
        self.sync()

    def told_here(self):
        """The line for the tool in use, or None: a line stays with its tool, and comes back when it is opened."""
        told = self.told
        return told if told is not None and told.get("tool") == self.mode else None

    def _follow_job(self, st, own_pick=False):
        """A run that starts clears the line; a run that ends leaves what it has to say (canvas_say.after)."""
        running = st["state"] == "running"
        if running:
            if not self._was_running:
                self.told = None
            self._was_running = True
            return
        self._was_running = False
        key = st.get("serial", 0), st.get("finished"), st["state"], st.get("message")
        if key == self._done_key:
            return
        self._done_key = key
        if st["state"] == "idle":
            return  # nothing ran since OpenFill started
        if own_pick and st.get("kind") == "select":
            return  # the Refine card says under its preview what went wrong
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

    def _cancelled(self, st, pc):
        """Say what a stopped run left behind: the service's own words never reach the toolbars. Cancel does not take
        back a request already sent to a paid provider, so the notice then names who may still charge for it."""
        if st["state"] == "running":
            if self._run is None and not self.growing:
                doc = pc.get("document") or {}
                self._run = st.get("kind"), (doc.get("width"), doc.get("height")), _picture(doc)
                self._paid = []
            if self._run is not None and st.get("model") in PROVIDER_NAMES and st["model"] not in self._paid:
                self._paid.append(st["model"])
            return
        run, paid, self._run, self._paid = self._run, self._paid, None, []
        if run is None or st["state"] != "cancelled":
            return
        kind, size, picture = run
        doc = pc.get("document") or {}
        if st.get("message") == DISCARDED:  # finished results the artist let go on their card
            words = getattr(self.bar.service, "aside_words", None)
            words = words() if callable(words) else ""
            if isinstance(words, str) and words:  # they can still be added until the next run: Bring back
                self.tell(words, actions=("bring",))
            else:
                self.notice(DISCARDED)
            return
        if self.bar.service.layers:
            text = "Cancelled. Your earlier results are still here."
        elif kind == "expand" and _picture(doc) != picture:
            # Another picture is in front: its size says nothing about the one the Expand worked on.
            text = f"Cancelled. The canvas of {picture[1] or 'the picture'} may already have grown."
        elif kind == "expand" and size != (doc.get("width"), doc.get("height")):
            # A local Expand grows the canvas round by round, so an early round may have stayed.
            text = "Cancelled. The canvas had already grown."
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
        if self.growing and not service.busy():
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
        # A pick made in the Refine card's preview: the card stays open and says under the preview what went wrong.
        own_pick = bool(self._refiner and self._refiner.picking and st.get("kind") == "select")
        # A failure, and Generate's or Select's closing words, stay on the tool's card as its line (canvas_say), not
        # as a toast that goes: the reconnect card still opens for a computer that stopped answering.
        if st["state"] == "error":
            self.last_error = st.get("finished"), st.get("message")
        else:
            self.last_error = None
        self._follow_job(st, own_pick)
        self._made_line(st)
        self._cancelled(st, pc)
        task = self._job_view(st)
        job = task is not None
        idle = not (job or service.layers or self.pending or service.busy())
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
        elif not down and not job:
            # A first start without the AI engine, or with no model at all: its setup card opens by itself, once.
            canvas_start.offer(self)
        self.failed = down
        if self.toast and not self.toast_held and time.monotonic() >= self.toast_until:
            self._drop("toast")
        # Results and the editing tools switch layouts at different widths.
        thresholds = (560, 900, 1800) if task == "results" else (800,)
        version = task, tuple(self.width < px(w) for w in thresholds)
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
        for card in (self.main, self.side, self.said):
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
                # PhotoCraft's window is in points; the screen in pixels, which are its points times ppp where OpenFill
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
        """Why OpenFill's toolbars and cards make way for PhotoCraft now, or None: a PhotoCraft dialog is open (its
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
        OpenFill is tied to PhotoCraft's window; else (None, []), and the toolbars keep their usual margins."""
        from .canvas_pick import photocraft_on_screen

        chrome = pc.get("chrome") if isinstance(pc, dict) else None
        if not isinstance(chrome, dict) or not self.bar.tied:
            return None, []
        client = photocraft_on_screen(self.bar)
        return canvas_layout.area_on_screen(chrome, client), canvas_layout.holes_on_screen(chrome, client)

    def _layout(self, pc):
        bar = self.bar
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
                s and (s.press or s.tap) for s in (self.main, self.side, self.toast, self.said)):
            return True
        self.bounds = bounds
        self.width, self.height = bounds[2] - bounds[0], bounds[3] - bounds[1]
        if self.width < px(420) or self.height < px(320):
            return False
        self.compact = (bool(bar.prefs.get("canvasCompact")) or self.width < px(1160)
                        or self.height < px(675))
        sizes, job = self._surfaces(pc)
        for card in (self.main, self.side, self.toast, self.said):
            if card and card.settling():
                card.settle(0)  # controls a refresh has just built ignore presses too
        extras = [card for card in (self.said, self.side, self.toast) if card]
        popups = {card.name: card.measure() for card in extras}
        spot = self._spot_box(pc, rect)
        batch = self.bar.service.state.snapshot().get("variationSet") if spot is not None else None
        area, avoid = self._canvas_area(pc)
        key = (bounds, tuple(sizes.items()), tuple(popups.items()), bar.tether.hwnd, tuple(sorted(self._linger)),
               spot, self._spot_pinned == batch, area, tuple(avoid))
        state = describe(bar, pc, self.pixels, self.pending, self.mode, job, quick=self._quick or self.growing)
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
                card.show(point)
                card.window.lift()
                points[card.name], sizes[card.name] = point, card.size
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
        point = canvas_layout.floating(bounds, card.size, card.name, self.pins, sizes, points, spot=spot)
        # A pinned card, and Manage models at a size the artist dragged it to, keep what the artist chose.
        chosen = card.name in self.pins or (isinstance(card, ModelsCard) and getattr(self, "models_size", None))
        room = None if chosen else canvas_layout.room(bounds, card.size, point, sizes, points)
        if room is not None and hasattr(card, "room"):
            card.room = room
            card.measure()
            point = canvas_layout.floating(bounds, card.size, card.name, self.pins, sizes, points, spot=spot)
        return point

    def conceal(self):
        """Unmap existing controls without destroying fields, pins or work in progress."""
        self.last_layout = None
        self._queue.clear()  # quick commands waiting their turn would run unseen
        self._settled(everything=True)
        for strip in self.strips.values():
            strip.hide()
        if self.picker is not None:
            self.picker.hide()  # the picture takes PhotoCraft's clicks again while OpenFill is hidden
        for card in (self.main, self.side, self.toast, self.said):
            if card:
                card.cancel_drag()
                card.point = None
                card.window.withdraw()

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
        except Exception:  # noqa: BLE001 - retain a retry target if a native window is lost
            traceback.print_exc()
            self.close()
            self.bar._show_joey()
        finally:
            self.syncing = False

    def _follow_pick(self, laid_out):
        """Select's pick arrow on the picture itself (canvas_pick): its windows lie over the canvas only while the
        Refine card picks and PhotoCraft reports where the picture is. Without that, the card's preview alone picks."""
        from . import canvas_pick

        if not laid_out or not self.active or self.bar.gui_hidden or getattr(self, "aside", None):
            if self.picker is not None:
                self.picker.hide()
            return
        if self.picker is None:
            if canvas_pick.ready(self, self.bar.watcher.snapshot()) is None:
                return
            self.picker = canvas_pick.PicturePicker(self)
        self.picker.update()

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
        """Whether OpenFill's own quick commands are running, waiting their turn or have just ended."""
        return bool(self._quick or self.growing or self._queue
                    or time.monotonic() - self._quick_at < SETTLING_KEYS)

    def _pump(self):
        """Start the next queued command once the one before it has ended."""
        service = self.bar.service
        if self._running == "grow" and not (self.growing and service.busy()):
            self._running = None
            self._quick_at = time.monotonic()
            if service.state.snapshot().get("state") != "done":
                self._queue.clear()  # the clicks after it counted on it
        while self._running is None and self._queue:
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
        if self._running is None and not self._queue and self._quick:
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

        threading.Thread(target=run, daemon=True, name="OpenFill canvas control").start()

    def _grow(self, key, name, tab=None):
        """Grow the selection in front. OpenFill's own command before it may have changed the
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
        """Esc on a toolbar or work card stops the running job, as its Cancel does, and does nothing
        else: hiding OpenFill stays with the logo, the close button and the shortcut."""
        if self.main and self.main.name == "progress" and not self.main.closed:
            self.cancel_job()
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
        return next((card for card in (self.main, self.side, self.said, self.toast)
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
            return
        if action in ("undo", "redo", "add", "subtract", "grow", "go") and not self._mask_ready():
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
        elif action == "cast":
            bar.remove_cast.set(not bar.remove_cast.get())
            self._save()
        elif action in ("grow", "go"):
            # A Grow clicked while OpenFill's own Grow or Undo runs, or has just run, waits its turn: its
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
