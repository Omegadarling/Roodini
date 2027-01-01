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
    first_moment,
    gray_strip,
    guide_card,
    later,
    layer_scope,
    leaving,
    letters,
    names,
    next_step,
    outcome,
    part_wait,
    point_at,
    quick_mask,
    removal_plan,
    scale,
    sharpness,
    ui,
    uncover,
    words_along,
)
from . import canvas_widgets as cw
from .bridge import CONVERTED
from .canvas_card import FIELDS, Card, ModelsCard
from .canvas_keys import Keys
from .canvas_strip import (
    COMPACT_PAID,
    COMPACT_REMOVE,
    COMPACT_TOOLS,
    ENGINE_LEAST,
    ENGINE_WORDS,
    LOW,
    NAMED_TOOLS,
    NARROW,
    SCOPE_ROW,
    SETTLE,
    SIZES,
    SLACK,
    TINY_TOOLS,
    WITH_SAVE,
    Display,
    Strip,
)
from .cloud_settings import PROVIDERS
from .engine_routes import mode_for
from .howto import hint
from .lent_tool import BRUSH as BRUSH_TOOL
from .make_room import Room, _lay, _same
from .measure import Measure
from .menu_watch import MenuWatch
from .pick_queue import Pick, PickQueue, is_pick, only_picks
from .removal_advice import AUTO
from .result_keys import ResultKeys
from .scale import px
from .selection import saved_grow_pixels
from .selection_advice import all_selected, area_label, picture_key
from .service import DISCARDED, HELD_FIRST, MADE_STAYS, selection_share
from .show_place import Places
from .strokes import Strokes
from .tether import Tether
from .tips import ALL_SELECTED, NO_SELECTION, SELECT_LESS, SELECTED
from .writing import Writing

CANCELLED = outcome.CANCELLED
TARGET = "canvasTarget"  # bar.json: New image or New layer in Generate, once somebody has chosen it (Workspace.target)
# A toast lives this long at least, and longer for a long sentence (seconds per word); the pointer on it holds it,
# and it stays HOLD seconds more after the pointer leaves.
TOAST_SECONDS, TOAST_PER_WORD, HOLD = 7.0, 0.4, 2.0
# What a job's model says while a request to a paid provider is out ("Rendering with OpenAI...", cloud_jobs._Session).
PROVIDER_NAMES = frozenset(name for name, _key in PROVIDERS.values())
# Quick PhotoCraft commands clicked while one runs wait their turn, up to this many.
QUEUE_LIMIT = 10
# Clicks made this soon after Roodini's own command may still carry the document as it was before it.
WITHOUT_IT = " Patch without AI works without it: pick it in the list at the left of this bar."
SETTLING_KEYS = 1.0
TOOL_MODES = ("generate", "select", "fill", "remove", "expand")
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
STILL = 0.6  # seconds PhotoCraft's task bar lies still before a notice makes room for it; its looks come every 0.4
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
MENU_LOOK = 1.0  # seconds after a menu of PhotoCraft's has gone in which a look at PhotoCraft is waited for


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


def selection_words(bar, pc):
    """(words, short words, tooltip) for the selection on the Remove bar, or ("", "", "") without one. The share is the
    measured one (selection_advice.area_label); until there is one, a moment after the last stroke (measure.Measure), the
    words are "Selected" alone. The share of its bounds is never said: for a few thin lines that is most of the picture.
    Never reads the editor."""
    bounds = pc.get("selection")
    if not bounds or selection_share(pc) is None:
        return "", "", ""
    size = f"{bounds[2]} × {bounds[3]}"
    area = area_label(bar.service.bridge, pc)
    if area:
        return (f"Selected: {area} of the picture", f"Selected: {area}",
                f"Selection bounds {size} px. The percentage counts soft edges by opacity. Click to refine the mask.")
    return SELECTED, SELECTED, f"Selection bounds {size} px. Click to refine the mask."


def brush_in_hand(bar, pc):
    """"add" or "subtract" while PhotoCraft's Selection Brush is in the hand because a button of Roodini's was pressed,
    else "". It follows PhotoCraft's own tool, so a button that is drawn lit never says something wrong."""
    use = getattr(getattr(bar.service, "lent", None), "use", "")
    return use if use in canvas_actions.BRUSHES and pc.get("tool") in (None, BRUSH_TOOL) else ""


def _selected_hint(bar, pc):
    """What the words of ``selection_words`` say when the pointer rests on them."""
    width, height = pc["selection"][2:4]
    measured = area_label(bar.service.bridge, pc)
    return hint("bar.selected" if measured else "bar.selected.most", size=f"{width} × {height}")


def _shadow_waits(service) -> str:
    """Why the tick for shadows can do nothing yet (Service.shadow_waits), or ""."""
    said = getattr(service, "shadow_waits", None)
    text = said() if callable(said) else ""
    return text if isinstance(text, str) else ""


def _computer_hint(computer):
    """What the Computer bar says: the computer's own sentence, and what a click does."""
    click = {engine_link.NOT_ANSWERING: " Click to reconnect or choose another computer.",
             engine_link.NOT_INSTALLED: canvas_start.CLICK, engine_link.NO_MODELS: canvas_start.CLICK_MODEL,
             engine_link.NOT_RUNNING: canvas_start.CLICK_START if getattr(computer, "startable", False) is True
             else canvas_start.CLICK_SETTINGS}.get(computer.state)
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
    if mode == "select" and computer.state == engine_link.READY:
        still = canvas_select_bar.not_ready(ws, computer.name, time.monotonic())
        if still is not None:  # "ready" stood there while somebody waited two minutes for it
            computer = replace(computer, words=still[0], sentence=still[1], tone=engine_link.STARTING)
    waits = _waits(bar, computer, method) if mode == "remove" else None
    ready = not bar.go.disabled
    if picking:  # that button is off for a pick's own job too: what else would keep it off decides
        ready = not waits and (method == AUTO or method in bar._model_ids)
    everything = mode == "remove" and have_selection and not picking and all_selected(getattr(service, "bridge", None), pc)
    can_remove = bool((have_selection or (picking and editable)) and not busy and ready and not everything)
    said = ""  # what the count's hint says in place of its usual words
    usual = False  # the count is the plain number of results: what comes next may take its place
    ways = []  # the methods that will make them
    if masked:
        count, said = QUICK_MASK, quick_mask.WORDS
    elif picking:
        count = canvas_select_bar.FINDING
    elif not bounds:
        count = ""  # what to do is said there (next_step)
    elif busy:
        count = "Working…" if not service.layers else "Review results"
    elif everything:
        count, said = SELECT_LESS, ALL_SELECTED
    elif not can_remove and waits:
        count, said = waits  # Remove waits for its computer, or the method is not on it
    elif not can_remove:
        count = "Checking selection…" if bar._advice.get("status") in ("sampling", "loading") else "Check method"
    elif method == AUTO and bar._advice.get("method") == removal_plan.AUTO_REMOVAL:
        available = {i for i, _ in (facts.get("models") or {}).get("remove", [])
                     if model_visible(service.app.settings, i, "remove")}
        # By what was measured, as the job counts them: of something slanted the bounds hold much more.
        doc = pc.get("document") or {}
        by = sharpness.share_of(area_label(getattr(service, "bridge", None), pc), bounds, (doc["width"], doc["height"])) if share is not None else None
        n, usual = removal_plan.planned(by, available) if by is not None else 0, True
        count = f"about {n} result" + ("s" if n != 1 else "") if n else "Automatic results"
        ways = [way for way, _count in removal_plan.steps(by, available)][:n] if n else []
    else:
        ways = [bar._advice.get("method") if method == AUTO else bar._model_ids.get(method)]
        n, usual = bar.variation_count(mode), True
        count = f"{n} result" + ("s" if n != 1 else "")
    # A place so large that the sharpest of them will look blurry is said to be so before the run (sharpness).
    blurry = ("", "")
    if mode == "remove" and can_remove and usual and not picking:
        blurry = sharpness.removal_line(service.app_for("remove"), pc, ways, count)
    if blurry[0]:
        count, said = blurry
    # Before a removal that may cost money, the line under Remove says who gets the picture.
    paid = canvas_cloud.paid_line(bar, "remove", pc) if mode == "remove" else ""
    short = canvas_cloud.paid_line(bar, "remove", pc, short=True) if paid else ""
    if paid and can_remove:
        count, said = short, f"{paid} Click to change the method."
    # Something large while the part that does it well is still on its way: said before Remove is pressed, not after it came out as fog.
    own = {i for i, _ in (facts.get("models") or {}).get("remove", [])}
    plain = method == AUTO or bar._model_ids.get(method) in canvas_start.PARTS["small"]
    better = canvas_start.soon_or_ready(ws, pc.get("selectionKey"), part_wait.share(bar, pc, share), own) if ws is not None and mode == "remove" and can_remove and plain and not (paid or picking) else None
    ready_now = False
    if better:
        (count, said), ready_now = better
    if bar._note:
        count = said = bar._note[0]
    usual = usual and not (better or bar._note or (paid and can_remove))
    amber = (bool(better) and not ready_now) or (bool(blurry[0]) and count == blurry[0])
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
    elif everything:
        why_not = ALL_SELECTED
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
    go_tip, count_tip = hint("remove.go"), hint("remove.count").section("soft" if said and said == blurry[1] else "")
    coming = next_step.step(ws, pc) if ws is not None and mode == "remove" else None
    if coming in next_step.MARKED and not usual:  # who gets the picture, that waiting is better, why Remove is off
        coming = None
    elif coming is not None and coming.count:
        coming = coming._replace(text=count)
    return Display((pc.get("document") or {}).get("name", ""), words, computer.name,  # a cloud model names its provider
                   computer.words, _method_name(bar, method) or "Choose method",
                   count_tip.but(said) if said else count_tip, count, pixels,
                   bar.remove_cast.get(), editable, can_remove, have_selection, busy, mode, locked,
                   reason=reason, remove_reason=why_not, paid=amber or (bool(short) and count == short),
                   engine_state=getattr(computer, "tone", "") or computer.state, engine_tip=_computer_hint(computer),
                   scope=scope.button if scope is not None and scope.show else "",
                   scope_tip=scope.tip if scope is not None else "", scope_line=scope.line if scope is not None else "",
                   scope_warn=bool(scope is not None and scope.warn),
                   viewable=viewable, outline_hidden=uncover.outline_hidden(service),
                   selection_short=short_words, selection_tip=_selected_hint(bar, pc) if words else "",
                   paid_row=bool(short or better or amber), method_tip=_method_hint(bar, method, waits, paid),
                   go_tip=go_tip.but(f"{go_tip} {paid}") if paid else go_tip,
                   can_exact=not not_exact, exact_reason=not_exact,
                   exacting=mode == "remove" and ws is not None and canvas_select_bar.exacting(ws),
                   brush=brush_in_hand(bar, pc) if mode == "remove" else "",
                   cast_waits=_shadow_waits(service) if mode == "remove" else "",
                   step=coming,
                   step_lit=time.monotonic() < getattr(ws, "step_lit", 0.0),
                   setup_line=guide_card.bar_line(ws) if computer.key == "own" else "",
                   can_save=editable)


def _method_name(bar, method):
    """The Remove bar's method in its plain name (round 4 #29), without the words of what it is good for, which the
    menu says: "RORem", "Patch without AI". Its full name is the tooltip."""
    if not method or method == AUTO:
        return method
    return names.shown_brief(bar, method, "remove")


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
                computer.sentence + WITHOUT_IT)
        if computer.state == engine_link.NOT_RUNNING:
            return f"AI engine {'off' if computer.startable else computer.words} · patch without AI only", (
                computer.sentence + WITHOUT_IT)
        if computer.state == engine_link.READY:
            return f"Reading the models on {name}…", computer.sentence
        return f"{name} is not answering", f"{name} is not answering, so Remove waits.{WITHOUT_IT}"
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
        canvas_save,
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
        "save": canvas_save.build,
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
    holding = None  # the button Hold for original while it is held (canvas_hold.Hold)
    # The tool whose brush button switched PhotoCraft's Selection Brush on, "" once it is to go (``_follow_brush``).
    _brush_tool = None
    _hand_watched = False  # the bindings of ``_hand_back`` are made
    _on_keys = False  # Tab was used since the last press of a mouse button: the artist walks through the controls
    _answering = float("-inf")  # until then a click on Roodini is still being answered (``_keeps_keyboard``)
    _card_clicked = None, None  # the work card and the panel there were at the last press
    _from_photocraft = False  # since the last press on Roodini PhotoCraft was in front, and no other program after it
    _with_us = float("-inf"), None  # when Roodini had the keyboard last, and where the pointer was then
    _in_job, _job_from = False, None  # a job's card shows (``_hold_for_job``), and where the pointer was as it began
    _exact_pressed = _brush_pressed = float("-inf")
    ran = None  # the last Edit or Generate, (tool, words), until a result of it is kept (canvas_results)
    # The tools' row and the computer as large as they are drawn now or were last, {name: (width, height)}; how wide the
    # work under them is; the margins they keep: for make_room.Room, also while a job's card stands alone.
    row_parts: dict = {}
    work_wide, insets = 0, None
    foot = None  # the lower edge of PhotoCraft's window, where its canvas is known: as far down as a tall card may go
    menus = None  # the watch for PhotoCraft's own menus (menu_watch), begun with the first ``open``
    menu_ended = float("-inf")  # when the last of them was closed
    _menu = None  # while one of them is open True, after it the time at which it had gone (``menu_open``)
    room = measure = strokes = places = None
    step_lit = 0.0  # until then the sentence on the Remove bar is lit (next_step.light_up)
    clicked = None  # the picture (picture_key) in which what is marked was clicked for Remove (point_at, next_step.ONE_MORE)
    by_click, _click_seen = False, None  # the last thing that went was clicked; the last photo in which it can be (next_step.click_again)
    serving = _serve = ""  # the tool for which Select is open, "remove" or "fill": that one stays lit (point_at, canvas_click)
    wants_larger = False  # Larger was pressed (letters)
    brush_down = False  # they have put Roodini's brush down with its button: it is not put into their hand any more
    held_brush = 0.0  # they had it as a removal began, and get it again until then (next_step.brush_again)
    side_top = None  # where the upper edge of the next panel belongs, once: it was open there before (letters.back)
    _spot_stays = None  # the batch whose changed spot could not be moved out from under its card (``spot_stays``)
    about = _own_line = None  # the lines about pictures (canvas_say.EVERY), the newest first, and the one of a tool that lies over them (``told``)
    _ran = None  # the last run after which nothing can be brought back any more (``_run_clears``)
    _unseen = None  # since when Roodini has made way for a dialog or a menu of PhotoCraft's (``_out_of_sight``)
    _toast_at = 0.0  # when the notice there is was made

    def __init__(self, bar):
        self.bar = bar
        self.active = self.pending = False
        self.strips = {}
        self.mode = bar.prefs.get("canvasTool", "remove")
        if self.mode not in ("remove", "generate", "fill", "expand", "select"):
            self.mode = "remove"
        self.drafts = {name: tk.StringVar(bar.root) for name in ("generate", "fill", "expand")}
        self.next_words = {name: tk.StringVar(bar.root) for name in words_along.TOOLS}  # written while a run goes on
        self.settings = {name: {} for name in self.drafts}
        chosen = bar.prefs.get(TARGET)
        self.chosen_target = chosen if chosen in ("image", "auto") else ""
        self.main = self.side = self.toast = self.side_key = self.last_error = None
        self.guide = None  # the setup's card (guide_card), which has a place of its own beside whatever else is open
        # What the last job left to say on its tool's card (canvas_say.after, or tell()), until it is closed or a run
        # starts; the Remove bar's docked panel that shows it there; the finished job it was read from.
        self.told = self.said = None
        self.save_draft = None  # canvas_save: a name that was typed and not used yet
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
        self.result_keys = ResultKeys(self)  # Left and Right, while results wait
        self.live = None
        self.keys = Keys(self)  # Enter, Esc and Ctrl+Alt+K, wherever the keyboard is
        self.later = later.Later(self)  # a press that came while the picture was being read
        self.writing = Writing(self)  # results wait for whoever writes, and no letter goes to PhotoCraft
        self._alone_said = set()  # the errors printed once by ``_alone``
        # Why the toolbars and cards stand aside for PhotoCraft now ("dialog", "tab"), or None (``aside``).
        self.aside = None
        self.room = Room(self)  # the photo makes room for the block
        self.measure = Measure(self)  # how much is selected
        self.strokes = Strokes(self)  # what the brush has painted, against what is selected then
        self.places = Places(self)  # what Select speaks of can be seen
        bar.root._roodini_by_keys = lambda: self._on_keys is True  # menus are marked more strongly then (cw.popup)
        bar.root._roodini_tip_zone = self.tip_zone  # where no tooltip may lie (ui.Tips)
        bar.root._roodini_tip_marked = self.marked_on_screen  # nor one that comes by key
        self._in_photo = None  # what is shown in the photo now (_hint_gives_way)

    @property
    def told(self):
        """The line that was said last: a tool's own (``tell``, canvas_say.after), else the newest about a picture (canvas_save)."""
        return self._own_line if self._own_line is not None else self.about

    @told.setter
    def told(self, line):
        """There is room for one line. What a tool has to say is soon over: a press, a run or its × ends it. What was said of a picture
        still holds then ("The new version is not saved yet"). So a tool's line lies over that and does not take its place, and None
        takes away only the upper one."""
        if line is not None and line.get("tool") == canvas_say.EVERY:
            self.about, self._own_line = line, None
        elif line is None and self._own_line is None:
            self.about = None
        else:
            self._own_line = line

    def open(self):
        """Resume this workspace, including any job or review already in progress."""
        bar = self.bar
        if bar.tether.available and not bar.tied:
            bar._show_joey(waiting=True)
            return False
        if self.menus is None and isinstance(bar.tether, Tether):
            self.menus = MenuWatch(bar, self.menu_open)
            self.menus.start()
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
            self.writing.end()
            self.last_layout = None
            self._queue.clear()
            self._settled(everything=True)
            leaving.gone(self)
            for slot in ("side", "toast", "said", "guide", "main"):
                self._drop(slot)
            for strip in self.strips.values():
                strip.hide()
            if self.picker is not None:
                self.picker.hide()
            self._rest_picks()

    def resized(self):
        """Another Interface size was chosen: every bar and card is built anew at it, and the card it was chosen on is open
        again at its place, with the keyboard where it was (``letters``), so that one sees at once whether it is right. What is
        typed in a tool stays (``drafts``)."""
        was, live = letters.note(self), self.live
        picked = getattr(live, "picking", False) is True
        self._settled(everything=True)
        for window in (live, self.picker):
            if window is not None:
                window.destroy()
        self.live = self.picker = None
        for slot in ("side", "toast", "said", "guide", "main"):
            self._drop(slot)
        for strip in self.strips.values():
            strip.window.destroy()
        self.strips.clear()
        self.bar.new_size()
        self.last_layout = self._task_bar = None
        self.sync()
        if picked and self.live is not None:
            self.live.begin()
        letters.back(self, was)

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

    @property
    def target(self):
        """Where Generate puts its picture: "image", a new one, or "auto", a layer in the one in front. What the person has chosen
        once holds; else it is a new one ("I want a new sheet"), and a layer where something is selected for it."""
        if self.chosen_target:
            return self.chosen_target
        pc = self.bar.watcher.snapshot()
        return "auto" if pc.get("selection") and not all_selected(getattr(self.bar.service, "bridge", None), pc) else "image"

    @target.setter
    def target(self, value):
        self.chosen_target = value

    def choose_target(self, value):
        self.target = self.bar.prefs[TARGET] = value
        self.bar._save_prefs()
        self.sync()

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
        if self.mode == "fill" and mode != "fill" and isinstance(getattr(service, "_lent_marking", None), tuple):
            threading.Thread(target=service.leave_marking, name="Roodini marking", daemon=True).start()
        if self.mode not in ("remove", "select") and mode in ("remove", "select"):  # also by way of Generate or Expand
            self._let_whole_go()
        words_along.along(self, mode)
        point_at.changes(self, mode)
        self.mode = mode
        self.bar.select_tab(self._tab())
        self.bar.prefs["canvasTool"] = self.serving or mode
        self.bar._save_prefs()
        self.last_layout = None
        self.sync()
        live = getattr(self, "live", None)
        if mode == "select" and live is not None and not live.on:
            live.begin()  # the artist opened Select: the picture answers
            self.sync()
        return True

    def take_whole(self):
        """Edit's button The whole photo. It is meant for Edit alone: Remove and Select begin without it."""
        self._whole_for_edit = self._document_name()
        self._editor("all", self.document_key)

    def _let_whole_go(self):
        pc, meant = self.bar.watcher.snapshot(), getattr(self, "_whole_for_edit", None)
        self._whole_for_edit = None
        if meant and meant == self._document_name() and all_selected(getattr(self.bar.service, "bridge", None), pc):
            self._editor("deselect", self.document_key)

    def _document_name(self):
        doc = self.bar.watcher.snapshot().get("document") or {}
        return (doc.get("index"), doc.get("name")) if doc else None

    def open_tool(self, mode):
        """Switch tools after a click on Roodini, then put the cursor in the tool's text box.

        A tool change from PhotoCraft's menu, a finished job or a resize leaves the keyboard alone.
        """
        if not self.navigate(mode):
            return False
        if mode == "remove":
            next_step.entered(self)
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
        waits = getattr(getattr(self, "writing", None), "waits", False)  # somebody writes the next words
        if state["state"] == "running" and not self.growing and not is_pick(self, state):
            # Finished results waiting for the artist's word, or for a PhotoCraft dialog to close (Service._ask).
            return "held" if state.get("held") and not waits else "progress"
        if self.bar.service.layers and state.get("variations"):
            return "progress" if waits else "results"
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
            self.keys.asked_again()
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
            words, self._toast_at = len(str(text).split()), time.monotonic()
            self.toast_until = self._toast_at + max(TOAST_SECONDS, TOAST_PER_WORD * words)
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

        own, told = canvas_select_bar.line(self), self.told
        if own is not None:
            own["close"]()
        elif told is not None and (told.get("tool") == canvas_say.EVERY or (self.told_here() or told) is not told):
            from . import canvas_save

            canvas_save.close(self)  # one about another picture stays for when that is in front, and one of another tool's for that
        else:
            if (told or {}).get("text") == NO_OUTLINE:
                self._outline_known(True)
            elif (told or {}).get("text") == gray_strip.OVER:
                gray_strip.known(self)
            if told is not None:
                self.told = None
        self._drop("said")
        self.last_layout = None
        self.sync()

    def told_here(self):
        """The line for the tool in use, or None: a line stays with its tool, and comes back when it is opened. What
        stands in the way now, or is on its way, comes first (canvas_select_bar.line). Under it, on every tool, is what was
        said of the picture in front, as long as it is true (canvas_save.now)."""
        from . import canvas_select_bar

        own = canvas_select_bar.line(self)
        if own is not None:
            return own
        told = self._own_line
        if told is not None and told.get("text") == engine_link.OWN_OFF and canvas_start.engine_off(self) is None:
            told = self.told = None  # it runs now, or another computer was chosen
        if told is not None and told.get("tool") == self.mode and not canvas_say.waits_for_its_picture(self, told):
            return told
        if self.about is None:
            return None
        from . import canvas_save

        return canvas_save.now(self, self.about)

    def _follow_job(self, st, own_pick=False):
        """A run that starts clears the tool's line; a run that ends leaves what it has to say (canvas_say.after). A pick of
        the new Select does neither: its own bar says what became of it, and a line such as Bring back's stays. What was said of
        a picture is there again after the run (``told``)."""
        running, pick = st["state"] == "running", is_pick(self, st)
        if running and not pick:
            if not self._was_running:
                self._run_clears(st)
                next_step.began(self)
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
        self._run_clears(st)
        left = canvas_say.after(st, self.mode)
        if left is not None:
            self.told = left

    def _run_clears(self, st):
        """A tool's line goes with the run ``st``, and so does every offer to bring something back: the service keeps nothing of it any
        more. A selection, such as Grow, is a step on the way to the next run and none itself (Service)."""
        from . import canvas_select_bar

        canvas_select_bar.gone_on(self)
        selects = st.get("kind") == "select"
        if self._own_line is not None and not (selects and canvas_say.offers_back(self._own_line)):
            self.told = None
        if not selects and self._ran != st.get("serial", 0):
            self._ran, told = st.get("serial", 0), self.about
            while told is not None:
                for line in (told, told.get("before") or {}):  # and the one that is there again after Undo of a cut-out
                    line["actions"] = tuple(key for key in line.get("actions", ()) if key not in canvas_say.BRINGS)
                told = told.get("under")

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
        elif (idle and self.told_here() is None and not self._outline_said and seen.no_outline()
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
        self._alone(lambda: gray_strip.look(self, pc, idle))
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
            self.writing.leaves(self.side)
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
        version = task, tuple(self.width < px(w) for w in thresholds), task == "select" and self.slim(), self.serving
        if self.main and self.main_version != version:
            if self.main.name == task and hasattr(self.main, "field"):
                _reflow_prompt(self.main)
            else:
                self.writing.leaves(self.main)
                self._retire_main()
        if task and not self.main:
            self.main = Card(self, task, builder(task))
            self.writing.begins()
        self.main_version = version
        sizes = visible_sizes(pc)
        sizes.update(self.row_parts)
        if self.compact and "remove" in sizes:
            # Before a removal that may be paid a third row says so, and with a selection it says how much of the
            # picture is selected (Strip._small_remove): the size is said on the bar, never on the picture.
            paid = not self.main and canvas_cloud.paid_line(self.bar, "remove", pc, short=True)
            selected = not self.main and (selection_share(pc) is not None or next_step.step(self, pc) is not None)
            sizes["remove"] = px(COMPACT_PAID if paid or selected else COMPACT_REMOVE)
        if "remove" in sizes and not self.main:
            # The layer choice is a row of its own under the Remove bar, for a picture of several layers.
            scope = layer_scope.view(pc, "remove", layer_scope.on_layer(self.bar))
            if scope.show and not service.layers:
                width, height = sizes["remove"]
                sizes["remove"] = (width, height + px(SCOPE_ROW[1] if self.compact else SCOPE_ROW[0]))
        if self.main:
            sizes.pop("remove", None)
        if job:  # its card stands alone: every tool and the computer are switched off meanwhile
            for name in canvas_layout.ROW:
                sizes.pop(name, None)
        # The Remove bar's line, in a panel docked just above it, so the bar stays usable.
        told = self.told_here() if self.mode == "remove" and not self.main else None
        # Once the photo is closed the bar is gone, and where the new file lies is still to be said: beside the tools' row then.
        if told is not None and ("remove" in sizes or (not pc.get("document") and told.get("tool") == canvas_say.EVERY)):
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
            # No taller than leaves the row its place in the window: it scrolls before the whole block has none.
            row = canvas_layout.row_size(sizes)[1]
            self.main.room = self.height - row - px(canvas_layout.GAP) if row else None
            sizes[self.main.name] = self.main.measure()
        return sizes, job

    def _row_sizes(self, bounds, insets):
        """The tools' row and the computer, as large as they are drawn in this window. Where the canvas has no room for both side by
        side, the tools' names go under their icons, so that the box can still say which computer it is and what it does; after that
        the box gets shorter, and is never apart from the row."""
        left, _top, right, _bottom = insets if insets is not None else px(canvas_layout.INSETS)
        window, gap = bounds[2] - bounds[0], px(canvas_layout.GAP)
        tools, (wide, high) = px(SIZES["operations"]), px(SIZES["engine"])
        if self.compact or tools[0] + gap + px(ENGINE_WORDS) > window - left - right:
            named = not self.bar.prefs.get("canvasCompact") and px(NAMED_TOOLS)[0] + gap + px(ENGINE_LEAST) <= window - left - right
            tools = px(NAMED_TOOLS) if named else px(COMPACT_TOOLS) if self.compact else tools
        if tools[0] + gap + px(ENGINE_LEAST) > window:
            tools = px(TINY_TOOLS)
        room = window - left - right - tools[0] - gap
        least = px(WITH_SAVE) if tools[0] + gap + px(WITH_SAVE) <= window else px(ENGINE_LEAST)
        return {"operations": tools, "engine": (max(least, min(wide, room)), high)}

    def _one_place(self, bounds):
        """The places that were saved up to 0.56, one for every bar and card, become the one of the block."""
        if any(name in self.pins for name in canvas_layout.NAMES):
            remove = px(COMPACT_REMOVE if self.compact else SIZES["remove"])
            self.pins = canvas_layout.one_place(bounds, self.pins, {**self.row_parts, "remove": remove})
            if self.remember:
                self.bar.prefs["canvasPins"] = dict(self.pins)
                self.bar._save_prefs()

    def spot_stays(self, batch):
        """The picture could not be moved from under the results of ``batch``: their card makes room instead."""
        self._spot_stays, self._spot, self.last_layout = batch, None, None

    def _uncover_spot(self, pc, rect, spot, batch, bounds, sizes, insets):
        """New results, and what they have changed lies under their card, because the person has zoomed in: the picture
        moves out from under it, once (make_room.Room.show_spot). (The spot on screen now, whether the card has to make
        room for it instead.)"""
        if spot is None or "results" not in sizes or batch == self._spot_pinned:
            return spot, False
        if batch == self._spot_stays:
            return spot, True
        row = canvas_layout.row_size(self.row_parts)
        points = canvas_layout.positions(bounds, sizes, self.pins, insets=insets, row=row)
        card = canvas_layout._box(points["results"], sizes["results"])
        if not canvas_layout._cover(card, spot):
            return spot, False
        lay = self._spot[2]
        if not self.results_here(pc) or (lay is not None and not _same(_lay(pc["view"]), lay)):
            return spot, False  # another picture is in front, or the person has chosen this view since: neither is touched
        changed = self.bar.service.state.snapshot().get("spot")
        moves = self.room is not None and self.room.show_spot(pc, card, changed, batch)
        if moves:
            return self._spot_box(pc, rect), False
        if moves is None:
            return spot, True  # only until the hand lets go
        self.spot_stays(batch)  # or the card would come back as soon as they zoom
        return self._spot_box(pc, rect), True

    def results_here(self, pc):
        """Whether the picture in front is the one the waiting results belong to."""
        image, view = getattr(self.bar.service, "image", None), pc.get("view")
        return (isinstance(view, dict) and image is not None
                and list(view.get("document") or []) == [getattr(image, "index", None), getattr(image, "name", None)])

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
            found = canvas_layout.spot_fractions(view, spot) if self.results_here(pc) else None
            # With the view it is reckoned for; None there: for any (Room.show_spot).
            self._spot = batch, found, _lay(view) if found else None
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

    def menu_open(self, on):
        """A menu of PhotoCraft's menu bar has opened: everything of Roodini's is out of sight until it is gone, and lets
        every click through. Nothing is taken down, so all of it is there again exactly as it was. What was chosen in the
        menu may open a dialog, which Roodini makes way for too: so it comes back with the first look after the menu."""
        if on:
            self._menu = True
            ui.hide_tip(self.bar.root)
            self._seen_through(True)
        elif self._menu is True:
            self._menu = self.menu_ended = time.monotonic()
            self.bar.watcher.look_soon()
            self._menu_gone()

    def _menu_gone(self):
        gone = self._menu
        if type(gone) is not float:
            return  # another one is open, or it is over
        if time.monotonic() - gone < MENU_LOOK and not self.bar.watcher.looks_since(gone):
            self.bar.root.after(30, self._menu_gone)
            return
        self._menu = None
        try:
            self.sync()  # a dialog has come instead: they go for that one
        finally:
            self._seen_through(False)

    def _seen_through(self, on):
        """Every window of Roodini's over PhotoCraft is there and not to be seen: Windows then gives every click to what
        lies under it."""
        windows = [strip.window for strip in self.strips.values()]
        windows += [card.window for card in (self.main, self.side, self.toast, self.said, self.guide) if card]
        for window in (*windows, getattr(self.bar, "pill", None)):
            try:
                if window is not None:
                    window.attributes("-alpha", 0.0 if on else 1.0)
            except tk.TclError:
                pass  # it is gone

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

    def _out_of_sight(self, on):
        """Roodini makes way for a dialog or a menu of PhotoCraft's, or is there again. A notice cannot be read meanwhile, so its time
        does not run: that a picture was not saved ran out behind PhotoCraft's question about that very picture."""
        now = time.monotonic()
        if on:
            self._unseen = now if self._unseen is None else self._unseen
        elif self._unseen is not None:
            self.toast_until += now - max(self._unseen, self._toast_at)
            self._unseen = None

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
        """What notices and lines beside the block keep clear of now: ``avoid``, PhotoCraft's task bar (the block itself
        stays where it is). That hangs under the picture and goes along while the picture is moved, and whatever follows
        it jumps about on what the artist wants to see. So they stay until it has lain still for STILL. Where the
        picture did not move it is followed at once (a new selection takes it along), and so it is in a window or canvas
        (``where``) of another size, and once the photo has made room (Room.made)."""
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
        if self._menu is not None:
            self._out_of_sight(True)
            return True  # a menu of PhotoCraft's lies here: nothing comes or goes until it is gone
        aside = self.stand_aside(pc)
        self._out_of_sight(bool(aside))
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
        if self.width < px(canvas_layout.LEAST[0]) or self.height < px(canvas_layout.LEAST[1]):
            return False
        self.compact = (bool(bar.prefs.get("canvasCompact")) or self.width < px(NARROW)
                        or self.height < px(LOW))
        area, avoid = self._canvas_area(pc)
        # Inside PhotoCraft's canvas where it reports it (off its menus, its panels and its scroll bars), else fixed
        # margins.
        area = canvas_layout.without_scroll_bars(area, pc.get("chrome"))
        self.insets = insets = (canvas_layout.insets_for(bounds, area) if area is not None
                                else None if bar.tied else px((20, 32, 20, 64)))
        self.foot = bounds[3] if area is not None else None
        self.row_parts = self._row_sizes(bounds, insets)
        self.work_wide = px(COMPACT_REMOVE if self.compact else SIZES["remove"])[0]
        self._one_place(bounds)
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
        spot, yields = self._uncover_spot(pc, rect, spot, batch, bounds, sizes, insets)
        avoid = self._at_rest(avoid, (bounds, area, self.room.made if self.room is not None else None), pc.get("view"))
        key = (bounds, tuple(sizes.items()), tuple(popups.items()), bar.tether.hwnd, tuple(sorted(self._linger)),
               spot, yields, area, tuple(avoid))
        state = describe(bar, pc, self.pixels, self.pending, self.mode, job,
                         quick=self._quick or self.growing or only_picks(self))
        if self.serving:
            state = replace(state, mode=self.serving)
        points, shines = guide_card.ring(self)
        if points or shines:
            state = replace(state, ring=points, shines=shines)
        self.document_key = pc.get("documentKey") or ""
        self.selection_key = pc.get("selectionKey")
        if key != self.last_layout:
            points = canvas_layout.positions(bounds, sizes, self.pins, insets=insets, spot=spot if yields else None,
                                             row=canvas_layout.row_size(self.row_parts), foot=self.foot)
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
                point = self._float(card, bounds, sizes, points, spot, avoid, area, pc)
                if card.point is not None:
                    card.window.lift()  # before it moves: Windows then tells Tk the place it had, and Tk would forget the new one
                card.show(point)
                points[card.name], sizes[card.name] = point, card.size
            if guide is not None:
                if guide.room is not None:
                    guide.room = None  # it was made shorter (``_float``): with more room it is whole again
                    guide.measure()
                has_to = guide_card.has_to_come(self)
                point = canvas_layout.corner(bounds, guide.size, guide.name, self.pins, sizes, points, area, avoid, spot, higher=has_to)
                # Without a picture PhotoCraft shows its start page, with New and Open at the top left.
                if not pc.get("document") or (point is None and has_to):
                    point = self._float(guide, bounds, sizes, points, spot, avoid)
                if point is not None:
                    guide.show(point)
                elif guide.point is not None:
                    guide.put_away()
            self.last_layout = key
        else:
            for name in sizes:
                if name in self.strips:
                    self.strips[name].draw(state)
            for card in (self.main, *extras):
                if card:
                    card.straighten()
        service = bar.service
        rests = not (self.pending or self.growing or service.busy() or pc.get("waiting") or pc.get("menuOpen")
                     or guide_card.leads(self))
        calm = rests and not job and not service.layers
        results = self.main if rests and job and self.main is not None and self.main.name == "results" else None
        if self.room is not None:
            card = canvas_layout._box(results.point, results.size) if results is not None and results.point else None
            self._alone(lambda: self.room.look(pc, calm, card))
            if self.places is not None:
                self._alone(lambda: self.places.look(pc, calm))
        if self.measure is not None:
            self._alone(lambda: self.measure.look(pc, calm))
        if self.strokes is not None:
            self._alone(lambda: self.strokes.look(pc))
        return True

    def _float(self, card, bounds, sizes, points, spot, avoid=(), area=None, pc=None):
        """Where a card beside the bar goes (canvas_layout.floating), off PhotoCraft's own strip (``avoid``) where there is
        room. A card that would cover the tools' row (one as tall as the window, at a large Interface size) is made
        shorter, to scroll, and placed again off the row: its full height is tried first at every layout, so it grows
        back where there is room."""
        if getattr(card, "room", None) is not None:
            card.room = None
            card.measure()
        # Open already, in a window that is as it was: its upper edge stays where it is. A line or a notice stays
        # altogether, unless that strip has come to lie under it, or the photo has just made room (Room.made).
        side = card is getattr(self, "side", None)
        block = tuple(sorted((name, point) for name, point in points.items() if name in canvas_layout.NAMES))
        made_room = getattr(self, "room", None)
        place = bounds if side else (bounds, block, card.size, spot, made_room.made if made_room is not None else None)
        stays, card.within = getattr(card, "point", None) and getattr(card, "within", None) == place, place
        if stays and card in (self.said, self.toast) and canvas_layout._clear(
                canvas_layout._box(card.point, card.size),
                [*avoid, *(canvas_layout._box(point, sizes[name]) for name, point in points.items())], 0):
            return card.point
        top = card.point[1] if stays and side else None
        if side and self.side_top is not None:  # it is the one that was here, at another Interface size (letters.back)
            top, self.side_top = self.side_top, None
        photo = made_room.photo_on_screen(pc) if made_room is not None and pc and card in (self.said, self.toast) else None
        point = canvas_layout.floating(bounds, card.size, card.name, self.pins, sizes, points, spot=spot, top=top,
                                       avoid=avoid, photo=photo, area=area)
        # A pinned card, and Manage models at a size the artist dragged it to, keep what the artist chose.
        chosen = card.name in self.pins or (isinstance(card, ModelsCard) and getattr(self, "models_size", None))
        room = None if chosen else canvas_layout.room(bounds, card.size, point, sizes, points)
        whole = canvas_layout.over_computer(bounds, card.size, sizes, points, room, top) if side and room is not None else None
        if whole is not None:
            return whole
        if room is not None and hasattr(card, "room"):
            card.room = room
            card.measure()
            point = canvas_layout.floating(bounds, card.size, card.name, self.pins, sizes, points, spot=spot, top=top,
                                           avoid=avoid)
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

    def marked_on_screen(self):
        """Where what is selected lies on the screen, with what Select offers to add, as (left, top, right, bottom); or None."""
        from .canvas_pick import photocraft_on_screen

        pc, extra = self.bar.watcher.snapshot(), getattr(getattr(self.picks, "parts", None), "extra", None)
        found = [(x, y, x + wide, y + high) for x, y, wide, high in ([pc["selection"][:4]] if pc.get("selection") else [])]
        if isinstance(getattr(extra, "box", None), tuple):
            found.append(extra.box)
        if not found:
            return None
        edges = list(zip(*found, strict=True))
        box = min(edges[0]), min(edges[1]), max(edges[2]), max(edges[3])
        return canvas_layout.spot_on_screen(canvas_layout.spot_fractions(pc.get("view"), box), photocraft_on_screen(self.bar))

    def _hint_gives_way(self):
        """With every ``sync``: a marking, an offer or a result has just appeared in the photo, and a hint may lie on it."""
        pc, st, told = self.bar.watcher.snapshot(), self.bar.service.state.snapshot(), getattr(self.picks, "told", None)
        # What is offered, and not ``parts``: that is another one as soon as it has a name (show_place).
        shown = getattr(told, "outcome", None), getattr(getattr(self.picks, "parts", None), "extra", None)
        now = tuple(pc.get("selection") or ()), st.get("variationSet"), st.get("shown"), len(st.get("variations") or ())
        before, self._in_photo = self._in_photo, (now, shown)
        if before is not None and (before[0] != now or any(a is not b for a, b in zip(before[1], shown, strict=True))):
            ui.news(self.bar.root)

    def conceal(self):
        """Unmap existing controls without destroying fields, pins or work in progress."""
        self.last_layout = None
        self.writing.end()
        self.keys.out_of_sight()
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
        if not self.active or self.syncing:
            return
        if self.bar.gui_hidden:
            if self.room is not None:
                self._alone(lambda: self.room.give_back(self.bar.watcher.snapshot()))
            return
        self.syncing = True
        try:
            self._settled()
            self._pump()
            self.writing.look()
            if self._job_view(self.bar.service.state.snapshot()) not in ("progress", "held"):
                words_along.settle(self)
            try:
                laid_out = self._layout(self.bar.watcher.snapshot())
            except tk.TclError:  # an idle task has taken a card away while it was measured: once more, with what is there now
                self.last_layout = None
                laid_out = self._layout(self.bar.watcher.snapshot())
            if not laid_out:
                if not self.bar.canvas_waiting:
                    self.bar._show_joey(waiting=True)
            elif self.bar.canvas_waiting:
                self.bar._dismiss_joey()
            self._follow_pick(laid_out)
            for step in (self.picks.pump, self._first_day, self._follow_brush, self._brush_again, self._hand_back, self.writing.follow, self.result_keys.follow, self._hint_gives_way):
                self._alone(step)
        except Exception:  # noqa: BLE001 - retain a retry target if a native window is lost
            traceback.print_exc()
            self.close()
            self.bar._show_joey()
        finally:
            self.syncing = False

    def _first_day(self):
        """What waits for a part of the AI, and what belongs to the moment a photo is opened or closed."""
        self._alone(lambda: part_wait.pump(self))
        self._alone(lambda: first_moment.look(self))
        self._alone(lambda: leaving.follow(self))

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

    def _remove_picked(self, free=False):
        """Remove what the picks have just selected. Automatic first looks at the new selection (Bar._update). ``free``:
        and it begins only where no paid service may get the picture then."""
        from . import canvas_select_bar

        pc = self.bar.watcher.snapshot()
        why = canvas_select_bar.blocked(self, pc)
        self.document_key, self.selection_key = pc.get("documentKey") or "", pc.get("selectionKey")  # as it is now
        if why:
            self.notice(why)
        elif self.selection_key and self.bar.remove_scene == AUTO:
            self.bar._quick_remove, self.bar._quick_free = self.selection_key, free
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
            self.held_brush = time.monotonic() + next_step.AFTER if self._brush_tool == self.mode == "remove" else 0.0
            self._brush_tool = ""  # asked once: where it cannot be now, LentTool tries again itself
            lent.want("")

    def _brush_again(self):
        next_step.touched(self)
        next_step.brush_again(self)
        next_step.click_again(self)
        next_step.fits_on(self)

    def _hand_back(self):
        """At the end of every ``sync``, and soon after a mouse button is let go on Roodini: PhotoCraft gets the
        keyboard back once nothing of Roodini's needs it. Windows only: elsewhere no window can be brought forward."""
        tether, root = self.bar.tether, self.bar.root
        ui.pointer_seen(root)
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
                    and not (field is not None and field.winfo_class() in FIELDS and not self.writing.has(field))):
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
        # Esc closes a card from PhotoCraft too (canvas_keys): it needs the keyboard only where Windows refuses that key.
        return bool((self.side is not None and not self.bar.tether.has("escape"))
                    or (self.main is not None and self.main.name == "progress" and self._at_job())
                    # Esc stops the picks and the run behind them. While Pick is on it does so from PhotoCraft too.
                    or (self._picking() and not (live is not None and live.on)))

    def _hand_on_mouse(self, event):
        self._on_keys, self._card_clicked, self._answering = False, (self.main, self.side), time.monotonic() + HAND_HELD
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
        main, side = self._card_clicked
        opened = ((self.main is not main and getattr(self.main, "field", None) is not None)
                  or (self.side is not side and getattr(self.side, "save", None) is not None))  # its cursor is in the name (canvas_save)
        wait = HAND_OPENS if opened else HAND_BACK
        until = self._answering = time.monotonic() + wait / 1000

        def over():
            if self._answering == until:  # else the next click has begun
                self._answering = float("-inf")
            self._alone(self._hand_back)

        self.bar.root.after(wait, over)

    @staticmethod
    def _size_of(part):
        return part.size if isinstance(part, Card) else (part.width, part.height)

    def _block(self):
        """The parts of the block that are on the screen: the tools' row, the computer and the work, or a job's card."""
        parts = [strip for strip in self.strips.values() if strip.point is not None and strip.name not in self._linger]
        return parts + ([self.main] if self.main is not None and self.main.point is not None else [])

    def drag(self, strip, point):
        """Any part of the block takes the whole block along, as far as the window goes; so do the line and the notice
        that lie beside it. A panel goes alone. A card that had to begin farther to the left than the row is lined up with
        it at once, as ``positions`` will do it: what is held stays in the hand, and nothing moves when it is let go."""
        parts = self._block()
        if strip not in parts:
            strip.place(canvas_layout.clamp(self.bounds, self._size_of(strip), point))
            return
        boxes = {part: canvas_layout._box(part.point, self._size_of(part)) for part in parts}
        top, bottom = min(box[1] for box in boxes.values()), max(box[3] for box in boxes.values())
        row = [part for part in parts if part.name in canvas_layout.ROW]
        begins = min((boxes[part][0] for part in row), default=strip.point[0])
        wide = max((boxes[part][2] for part in row), default=begins) - begins
        left = begins if strip in row else strip.point[0]
        if strip not in row:
            wide = max(wide, self._size_of(strip)[0])
        x, y = canvas_layout.clamp(self.bounds, (wide, bottom - top),
                                   (left + point[0] - strip.point[0], top + point[1] - strip.point[1]))
        beside = [card for card in (self.said, self.toast) if card and card.point and card.name not in self.pins]
        for part in parts:
            at = x + (part.point[0] - begins if part in row else 0), part.point[1] + y - top
            part.place((canvas_layout.clamp(self.bounds, self._size_of(part), at)[0], at[1]))
        for card in beside:
            card.place((card.point[0] + x - left, card.point[1] + y - top))

    def pin(self, strip):
        """It was let go: it stays there. For the block that is one place, the same for every tool, a job and its results
        (canvas_layout.PLACE)."""
        if strip in self._block():
            row = canvas_layout.row_size(self.row_parts)
            if strip.name in canvas_layout.ALONE:
                # A job's card alone: its place is where the row would have been.
                x, y = canvas_layout.row_of(self.bounds, strip.point, strip.size, row)
            else:
                # The row's own left edge: a wide card begins farther to the left where there is no room for it.
                x = next((part.point[0] for part in self._block() if part.name == "operations"), strip.point[0])
                y = min(part.point[1] for part in self._block())
            self.pins[canvas_layout.PLACE] = canvas_layout.pin_row(self.bounds, row, (x, y))
            self.pins.pop(canvas_layout.DOCK, None)
        else:
            self.pins[strip.name] = canvas_layout.pin(self.bounds, self._size_of(strip), strip.point)
        service = self.bar.service
        if strip.name in canvas_layout.WORKFLOWS and service.layers:
            # Moved by the artist while results wait: their place wins over the changed spot for this batch.
            self._spot_pinned = service.state.snapshot().get("variationSet")
        self._save()

    def dock(self, x, y):
        """The nine places of Toolbar placement: ``x`` and ``y`` 0, 0.5 or 1 of PhotoCraft's canvas."""
        self.pins[canvas_layout.PLACE] = canvas_layout.pin_dock(
            self.bounds, canvas_layout.row_size(self.row_parts), x, y, self.insets)
        self.pins[canvas_layout.DOCK] = [x, y]
        self._save()

    def _pin_name(self, name):
        """Under which name the place of a bar or card is saved."""
        return canvas_layout.PLACE if name in canvas_layout.NAMES else name

    def reset(self, name, *, all_bars=False):
        if all_bars or name == "panel:models":
            self.models_size = None
        if all_bars:
            self.pins.clear()
        else:
            self.pins.pop(self._pin_name(name), None)
            if self._pin_name(name) == canvas_layout.PLACE:
                self.pins.pop(canvas_layout.DOCK, None)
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

        gone_on = later.in_photocraft(self.bar.tether)
        if action in canvas_actions.BRUSHES:  # they begin to paint at once: the brush comes all the same
            canvas = self._canvas_area(self.bar.watcher.snapshot())[0]
            gone_on = later.in_photocraft(self.bar.tether, canvas) if canvas is not None else None

        def done(error):
            self._running = None
            self._quick_at = time.monotonic()
            if error is None:  # they paint, or do something else there: what they clicked before is over
                self._queue.clear()
            elif error:
                self._queue.clear()  # the clicks after it counted on it
                self.notice(error)
            self._pump()
            self.sync()

        def run():
            try:
                canvas_actions.run_editor(self.bar.service, action, key, name=name, wait=later.SECONDS, tab=tab, gone_on=gone_on)
            except later.GoneOn:
                self.bar.call_soon(done, None)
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
        except later.Reading:
            self._running = "waits"  # its turn is kept, and so is that of the clicks after it
            self.later.wait(lambda: self._grow(key, name, tab), self._grow_is_off, queued=True)
            return
        except (ValueError, RuntimeError, OSError) as exc:
            self._running = None
            self._queue.clear()
            self._quick_at = time.monotonic()
            self.bar._say(str(exc), ui.BAD)
            return
        self.growing = True
        self._running = "grow"

    def _grow_is_off(self):
        self._running = None
        self._queue.clear()

    def escape(self):
        """Esc on a toolbar or work card closes the panel that is open beside it, such as a job's Preview: one card with each
        press. Else it stops the running job, as its Cancel does. Without one it closes the setup's card or a notice, or ends a box or the picks, with the run that waits for them, then switches Pick off (LivePick). With nothing
        to end PhotoCraft gets the keyboard back. It never hides Roodini: that stays with the logo, the close button and
        the shortcut."""
        beside = self.side is not None and not self.side.closed and self.side.point is not None
        if self.later.drop():
            self.sync()
        elif self.main and self.main.name == "progress" and not self.main.closed and not beside:
            self.cancel_job()
        elif not self.keys.escape():
            self.keys.leave()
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
        self.writing.wants_them()
        self.sync()
        return True

    def _card(self, name):
        """The open card called ``name`` (a work card, a panel or the Remove bar's line), or None."""
        return next((card for card in (self.main, self.side, self.said, self.toast, self.guide)
                     if card is not None and not card.closed and card.name == name), None)

    def keep_choice(self, name):
        """(label, on, change) for the right-click menu's pin of the card ``name``, or None: the choice its title's
        small diamond made before. A panel stays open when switching tools (cw.PERSISTENT_PANELS) or after choosing
        (Method, View)."""
        card = self._card(name)
        if card is None:
            return None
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
            from . import canvas_save

            menu.add_command(label=canvas_save.MENU, command=lambda: canvas_save.open_card(self))
            menu.add_separator()
        if self.document_key and (name in self.strips or name == "results"):  # on the toolbars, and in their place
            hidden = uncover.outline_hidden(self.bar.service)
            menu.add_command(label=EDGES_BACK if hidden else EDGES_MENU,
                             command=lambda: self.invoke("edges", None, None))
            menu.add_separator()
        placed = self._pin_name(name) in self.pins or (name == "panel:models" and self.models_size)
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
            if next_step.light_up(self, why):
                return
            if why and not (engine_link.OWN_OFF in why and canvas_start.say_off(self)):
                self.notice(why)
                if why == CHECKING and guide_card.ring(self)[0]:
                    self._remove_picked()  # in the first removal a press that comes a moment too soon counts all the same
            return
        if action in ("undo", "redo", "add", "subtract", "grow", "go", "exact") and not self._mask_ready():
            return
        if next_step.act(self, action):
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
        elif action == "save":
            from . import canvas_save

            canvas_save.open_card(self)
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
        elif action == "go" and not self.pending and part_wait.asks(self):
            return  # whether it shall wait for the part of the AI that does this well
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
                bar._quick_free = False  # who gets the picture stood on the bar that was pressed
                bar.generate(canvas=True)
                self.sync()
        else:
            if not key:  # Show it, on a card whose picture was closed meanwhile
                self.notice(cw.blocked(self.bar.service, self.bar.watcher.snapshot()))
            if action in canvas_actions.BRUSHES and self.mode == "remove":  # Select's Paint has rules of its own
                before, self._brush_pressed = self._brush_pressed, time.monotonic()
                if brush_in_hand(bar, bar.watcher.snapshot()) == action and self._brush_pressed - before >= TWICE:
                    bar.service.lent.want("")  # it is lit: pressed again it goes out, and they have their own tool
                    self.brush_down = True
                    self.sync()
                    return
            if action in canvas_actions.BRUSHES:
                self._brush_tool = self.mode  # its brush goes when this tool is left (_follow_brush)
                self.brush_down = False
                bar.service.lent.offered = frozenset()  # they ask for it
                next_step.fit_brush(self, bar.watcher.snapshot())
            self._editor(action, key)

    def submit(self, margins=None, *, skip_references=False, all_the_same=False):
        from .canvas_submit import submit

        if self._mask_ready() and self._apply_advanced():
            submit(self, margins, skip_references=skip_references, all_the_same=all_the_same)

    def add_repair(self, method, **more):
        """+ More after an Automatic removal: one repair with the method picked from its menu."""
        from .canvas_submit import add_repair

        if self._mask_ready():
            add_repair(self, method, **more)
