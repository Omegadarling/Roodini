# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Progress, review and side-by-side previews for the movable Canvas bar."""

from __future__ import annotations

import io
import json
import threading
import time
import tkinter as tk
import uuid
from pathlib import Path

from PIL import Image

from . import (
    canvas_dropdown,
    canvas_hold,
    canvas_save,
    canvas_say,
    canvas_start,
    canvas_submit,
    closer,
    engine_link,
    gray_strip,
    guide_card,
    keep_order,
    names,
    point_at,
    relatives,
    result_keys,
    sharpness,
    spot,
    time_left,
    ui,
    writing,
)
from . import canvas_widgets as cw
from .bar import rounded
from .canvas_strip import SHINES
from .howto import hint
from .peek import Peek
from .scale import px
from .tips import WAIT_EDITOR, WAIT_JOB

MORE_CHECK = "Review the method and selection before adding more results."
# Generate's pictures on this card (round 3 #26): "Change this one" keeps the picture shown and opens Edit on it.
CHANGE = "Change this one"

# Stop and use this one (Service.use_finished): on the progress card while Automatic works on more candidates.
STOPPING_REST = "Stopping the other results…"
STARTING = "Starting..."  # a job's first words (Service.start): the picture and the selection are being read
HELPER_TAB = "PhotoCraft shows a helper tab for a moment. It goes by itself."
LONG = 8.0  # seconds without anything to count, after which the card of a run says how long that can take
MINUTE, LATE = 60.0, 180.0  # and when it says something else: a first run needs well over a minute on many a computer
ABOUT_A_MINUTE, FIRST_TIME, TAKES_LONGER = "this can take about a minute", "getting the AI ready can take a little longer", "this takes longer than usual, and goes on"
THE_FIRST = "the first time, this can take a few minutes"  # with a model that has made nothing since Roodini was opened


def use_label(n):
    return "Stop and use this one" if n == 1 else f"Stop and use these {n}"


def cancel_tip(n):
    return (f"Stops the job. The {n} finished {'result is' if n == 1 else 'results are'} not kept: "
            "Stop and use keeps them.")


# Discard sits alone at the left end of the results card, this far from + More (Keep and its neighbours at the right).
DISCARD_GAP = 48

# The small pictures: so many are seen at once, and none is made narrower for that than so many design pixels.
MOST, LEAST = 5, 84

# After + More the first new result is shown by itself. For REST s after that a press on the card does nothing: it was meant
# for what stood there before. STILL: a pointer that has moved no further, in pixels, lies where + More was pressed.
REST, STILL = 0.5, 4

EXPAND_MORE_TIP = "Draw the new area again: one Wide and one Close result where the computer offers both."
MORE_TIP_GENERATE = "Makes more from the same words, or more that take after the one you see."
LIKE, LIKE_THIS = "More like {number}", "More like this"  # relatives of the result shown (relatives)
MORE_TIP_WHOLE = "Makes more to compare, with the same settings."  # results.more for a run that had no selection


def _automatic_removal(card):
    """Whether these are the repairs of an Automatic removal. Automatic cannot run again over them, so + More offers one
    repair with a method the artist picks (canvas_dropdown.more_methods), and Automatic stays the Remove method."""
    from .removal_advice import AUTO

    return getattr(getattr(card, "ws", None), "mode", "") == "remove" and getattr(card.bar, "remove_scene", "") == AUTO


def _generated(service):
    """Whether the waiting results are Generate's pictures: no original to hold or compare."""
    from . import generate

    return getattr(service, "_choice_kind", "") == generate.KIND


def _more_pictures(service):
    """Whether there can be more of Generate's pictures: not of some that have come back from an earlier version's run."""
    return getattr(type(service), "more_offered", None) is not None and service.more_offered()


def _busy(button, disabled):
    target = "disabled" if disabled else "normal"
    if button.cget("state") != target:
        button.configure(state=target)


def _show_preview(card):
    card.ws.panel("compare")


def _quiet_computer(service):
    """The link of the running job's computer while it does not answer, else None. A cloud job and Local repair use
    no computer."""
    if getattr(service, "_cloud_active", False) is True or getattr(service.state, "local_removal", False) is True:
        return None
    link = engine_link.for_app(getattr(service, "_job_app", None))
    return link if link is not None and link.away() else None


def _loads_first(service, st) -> bool:
    """Whether the job's model is used on this computer for the first time since Roodini was opened: it has to be loaded."""
    app = getattr(service, "app", None)
    made = getattr(service, "worked_here", None)
    return isinstance(made, set) and getattr(service, "_job_app", None) is app and app.settings.remote_fibo is False and bool(st.get("model")) and st["model"] not in made


def progress(card):
    """Use the worker's actual elapsed time and draft frames, including partial repairs."""
    service = card.bar.service
    width = max(px(290), min(px(562), card.ws.width - px(62)))
    head = cw.frame(card.body, padx=12, pady=(12, 8))
    cw.grip(card, head)
    title = cw.label(head, "", bold=True)
    elapsed = cw.label(head, "", color=cw.DIM, side="right")
    model = cw.label(card.body, "", color=cw.DIM, side="top")
    model.configure(wraplength=width - px(4), justify="left")
    model.pack_forget()
    track = tk.Canvas(card.body, width=width, height=px(4), bd=0, bg=cw.LINE, highlightthickness=0)
    track.pack(padx=px(16), fill="x")
    bar = track.create_rectangle(0, 0, 0, px(4), fill=cw.MINT, width=0)
    actions = cw.frame(card.body, padx=10, pady=(4, 7))
    preview = cw.button(actions, "Preview", lambda: _show_preview(card), tone="flat", enabled=False)
    preview.configure(fg=cw.MINT)
    ui.tip(preview, hint("job.preview"))

    def use_finished():
        try:
            service.use_finished()
            card.ws.writing.wants_them()
        except RuntimeError as err:
            card.ws.notice(str(err))
        refresh()

    def stop():
        service.cancel()
        card.ws.writing.wants_them()  # the earlier results, after + More

    cancel = cw.button(actions, "■   Cancel", stop, tone="flat", side="right")
    card.wants = cancel
    finished = {"n": 0}  # the finished candidates Cancel would drop, for its hint
    ui.tip(cancel, lambda _event=None: hint("job.cancel").but(cancel_tip(finished["n"]) if finished["n"] else None))
    percent = cw.label(actions, "", color=cw.DIM, side="right")
    # A Generate or Edit job: the tool's prompt box stays usable below, for the next prompt (canvas_tools).
    from .canvas_tools import next_prompt

    field = next_prompt(card, width)
    if field is not None:
        card.field, card.numeric_fields = field, []
    # Stop and use this one, beside Preview: made the first time Automatic has a finished candidate and works on more,
    # so the row is Preview, Cancel and the percent until then.
    made = {}

    def offer(n, on):
        """Show Stop and use for ``n`` finished candidates, or hide it."""
        finished["n"] = n if on else 0
        use = made.get("use")
        if not on:
            if use is not None and use.winfo_manager():
                use.pack_forget()
            return
        if use is None:
            use = made["use"] = cw.button(actions, use_label(n), use_finished, tone="flat")
            use.configure(fg=cw.MINT)
            ui.tip(use, hint("job.finished"))
            use.pack_forget()
            cancel.lift()  # the arrow keys go from left to right: Left from here led onto Cancel, not onto Preview
        if use.cget("text") != use_label(n):
            use.configure(text=use_label(n))
        if not use.winfo_manager():
            use.pack(side="left", padx=px(3), after=preview)

    def they_wait(count):
        """What has come waits until the words for the next change are written (writing.Writing)."""
        title.configure(text=writing.READY[count > 1].format(n=count))
        model.configure(text=writing.COME[count == 1])
        model.pack(before=track, padx=px(16), pady=px((0, 6)), fill="x")
        track.coords(bar, 0, 0, max(width, track.winfo_width()), px(4))
        if "shows" not in made:
            offer(0, False)
            for part in (preview, percent, cancel):
                part.pack_forget()
            made["shows"] = cw.button(actions, writing.SHOW[count > 1], lambda: card.ws.writing.show(), tone="go", side="right")
            ui.tip(made["shows"], hint("job.show"))

    def refresh():
        st = service.state.snapshot()
        if st["state"] == "running" and st.get("held"):
            they_wait(int(st.get("heldCount") or 1))
            return
        if st["state"] != "running" and service.layers and st.get("variations"):
            they_wait(len(st["variations"]))
            return
        if "shows" in made:  # a dialog of PhotoCraft's has gone, and the run goes on
            made.pop("shows").destroy()
            preview.pack(side="left", padx=px(3))
            cancel.pack(side="right", padx=px(3))
            percent.pack(side="right", padx=px(3))
        if st["state"] != "running":
            _busy(cancel, True)
            offer(0, False)
            return
        fraction = min(1.0, max(0.0, st["fraction"]))
        minutes, seconds = divmod(int(st["elapsed"]), 60)
        with service.state.lock:
            ready = bool(service.state.preview)
            stopping = bool(getattr(service.state, "cancel_requested", False))
            using = bool(getattr(service.state, "use_finished", False))
            repair = getattr(service.state, "candidate_at", None) is not None
            # Automatic Edit may run several passes with the same model.
            # This is the planned candidate count, not a count of unique models.
            candidates = service.state.stage[1] if getattr(service.state, "stage_word", "") == "Edit" else 0
            planned = service.state.stage[1] if isinstance(getattr(service.state, "stage", None), tuple) else 1
            parts = getattr(service.state, "parts", None)
        message = st["text"] or st["title"] or "Working…"
        transfer = st.get("transfer")
        done = int(st.get("candidatesDone") or 0)
        offer(done, done >= 1 and planned > 1 and not (stopping or using or transfer or st.get("committing")
                                                        or st.get("ready")))
        if using and not stopping:
            message = STOPPING_REST
        if stopping:
            message = "Stopping…"
        if st.get("committing") and not transfer:
            message = "Adding result to PhotoCraft…"
        # The job's computer has gone quiet: say so, and how long Roodini has waited. The job keeps waiting for a
        # result that may still come (a time-out is not a stop) until its own limit, or until Stop waiting.
        quiet = None if stopping or st.get("committing") else _quiet_computer(service)
        if quiet is not None:
            minutes_quiet, seconds_quiet = divmod(int(quiet.quiet()), 60)
            message = f"{quiet.label} is not answering"
        title.configure(text=ui.ellipsize(message, card.bar.fonts.bold, width - px(87)))
        ui.tip(title, "\n".join([message, *st.get("notices", [])]))
        detail = names.made_by(st.get("model") or "", st.get("tool") or st.get("kind") or "")  # what it is good for, then its name
        # Nothing has been counted yet: the model is still on its way into the graphics card. "0%" for two minutes looked like a card that
        # has died, so the clock, a bar that moves and these words stand there until there is something to count.
        uncounted = not transfer and fraction <= 0 and not (stopping or st.get("committing"))
        if uncounted and quiet is None and st["elapsed"] >= LONG:
            long = (THE_FIRST if _loads_first(service, st) else ABOUT_A_MINUTE) if st["elapsed"] < MINUTE else FIRST_TIME if st["elapsed"] < LATE else TAKES_LONGER
            if long is TAKES_LONGER or "first time" not in message:  # else the line above says it: the engine is starting
                detail = f"{detail}  |  {long}" if detail else long[0].upper() + long[1:]
        rest = time_left.words(parts.left()) if isinstance(parts, time_left.Parts) and not (stopping or transfer or st.get("committing")) else ""
        if rest:
            detail = f"{rest[0].upper()}{rest[1:]}" + (f"  |  {detail}" if detail else "")
        if candidates > 1 and not (stopping or transfer or st.get("committing")):
            detail = f"Automatic · {candidates} results to compare" + (f"  |  {detail}" if detail else "")
        if quiet is not None:
            unchanged = "Nothing has changed in PhotoCraft." if st.get("kind") == "generate" else (
                "Your picture is unchanged.")
            detail = f"Waiting · {minutes_quiet}:{seconds_quiet:02d}. {unchanged}"
        elif not stopping and (transfer or st.get("committing") or (st.get("kind") != "generate" and st["text"] == STARTING) or (
                getattr(service.state, "local_removal", False) is True and not guide_card.leads(card.ws))):  # the lesson's own card says it
            detail = HELPER_TAB  # a second tab flashes up while the picture is read and when the results go in. The patch is made in one
        label = "■   Stop waiting" if quiet is not None else "■   Cancel"
        if cancel.cget("text") != label:
            cancel.configure(text=label)
        if detail != model["text"]:
            model.configure(text=detail)
            if detail:
                model.pack(before=track, padx=px(16), pady=px((0, 6)), fill="x")
                ui.tip(model, detail)
            else:
                model.pack_forget()
        elapsed.configure(text=f"{minutes:02d}:{seconds:02d}")
        length = max(width, track.winfo_width())
        if transfer:
            current, count = transfer
            percent.configure(text=f"{current} / {count}" if count else "")
            # Opening, group import and cleanup have no fractional progress.
            # Show activity without guessing how long they will take.
            if count > 1:
                track.coords(bar, 0, 0, fraction * length, px(4))
            else:
                offset = length * 0.75 * abs(st["elapsed"] % 2 - 1)
                track.coords(bar, offset, 0, offset + length * 0.25, px(4))
        elif uncounted:
            percent.configure(text="")
            offset = length * 0.75 * abs(st["elapsed"] % 2 - 1)
            track.coords(bar, offset, 0, offset + length * 0.25, px(4))
        else:
            percent.configure(text=f"{fraction:.0%}")
            track.coords(bar, 0, 0, fraction * length, px(4))
        preview.configure(
            text="Preview first result" if repair else "Preview" if ready or transfer else "Waiting for preview"
        )
        _busy(preview, not ready)
        # Finished results are never thrown away by Cancel: only Discard on their card does that.
        # Nor the ones Stop and use keeps: Cancel goes dark once it was pressed.
        _busy(cancel, stopping or using or st.get("committing") or st.get("ready"))
    refresh()
    return refresh


# The waiting card's buttons (Service.decide): Discard, New picture, Add; labels for one result and for several.
HELD_BUTTONS = {
    "discard": ("Discard", "Discard"),
    "new": ("Open as new picture", "Open as new picture"),
    "add": ("Add result", "Add results"),
}


def held_label(choice, reason, count):
    """A waiting card button's words: Try again and New picture on the card that says PhotoCraft did not take them."""
    if reason == "blocked" and choice == "add":
        return "Try again"
    if reason == "blocked" and choice == "new":
        return "New picture"
    one, many = HELD_BUTTONS[choice]
    return one if count == 1 else many


def held(card):
    """Finished results held for the artist's word (``Service._ask``), or waiting while a PhotoCraft dialog is open:
    the question, the picture's name, and only the answers it offers. Esc and Cancel do nothing here."""
    service = card.bar.service
    width = max(px(290), min(px(562), card.ws.width - px(62)))
    head = cw.frame(card.body, padx=12, pady=(12, 4))
    cw.grip(card, head)
    question = cw.label(head, "", bold=True)
    question.configure(wraplength=width - px(40), justify="left")
    where = cw.label(card.body, "", color=cw.DIM, side="top")
    where.configure(wraplength=width - px(4), justify="left")
    actions = cw.frame(card.body, padx=10, pady=(6, 9))
    buttons = {}

    def answer(choice):
        try:
            service.decide(choice)
        except RuntimeError as err:
            card.ws.notice(str(err))

    order = ("discard", "add", "new")  # Discard on the left; Add (or Try again) at the right end, New picture beside it
    for choice in order:
        tone = "go" if choice == "add" else "" if choice == "new" else "flat"
        buttons[choice] = cw.button(actions, HELD_BUTTONS[choice][0], lambda c=choice: answer(c), tone=tone,
                                    side="left" if choice == "discard" else "right")
        ui.tip(buttons[choice], hint("held." + choice))
    shown = {}

    def refresh():
        st = service.state.snapshot()
        reason, count = st.get("held") or "", int(st.get("heldCount") or 1)
        offered = tuple(st.get("heldChoices") or ())
        if question["text"] != (st.get("text") or ""):
            question.configure(text=st.get("text") or "")
        name = st.get("heldName") or ""
        line = f"In {name}" if name else ""
        if where["text"] != line:
            where.configure(text=line)
            if line:
                where.pack(before=actions, padx=px(16), pady=px((0, 4)), fill="x")
            else:
                where.pack_forget()
        # The keyboard goes onto what keeps them, never onto Discard, which stands first (canvas_keys).
        layout = (reason, count, offered)
        if shown.get("layout") == layout:
            return
        shown["layout"] = layout
        for button in buttons.values():
            button.pack_forget()
        for choice in order:
            buttons[choice].configure(text=held_label(choice, reason, count))
            if choice in offered:
                buttons[choice].pack(side="left" if choice == "discard" else "right", padx=px(3))
    card.first = lambda: next((buttons[choice] for choice in ("add", "new") if choice in shown["layout"][2]), None)
    refresh()
    return refresh


# Compare and Hold show the changed area from memory (spot.Review): no tab opens in PhotoCraft.
NO_ORIGINAL = "Roodini has no copy of the original for these results."
# In "This layer and what is below it" the job reads the picture without the layers above the chosen one, so before and
# after are shown without them too (spot.Review.above).
WITHOUT_ABOVE = " · without the layers above {name}"
LOADING = "Loading…"
ORIGINAL, STEP = "Original", "Before this step"  # the photo as it was before all of Roodini's changes, and before the last of them
FIRST = "first"  # what stands at Compare's left: that photo; None for what this run has read; else a result's place
BESIDE = "Compare with"  # before the buttons that choose Compare's left picture


def _review_of(service):
    """The waiting batch's spot.Review, or None (a Mock service or a batch whose original was not kept)."""
    review = getattr(service, "review", None)
    return review if isinstance(review, spot.Review) else None


def _at_first(service) -> bool:
    """Whether Compare can show the photo as it was before all of Roodini's changes, where this is not the first of them."""
    review = _review_of(service)
    return review is not None and review.first is not None


def _named(service, place) -> str:
    """What stands at Compare's left, in words. The first change of a photo has one before, the original."""
    review = _review_of(service)
    if place is None:
        return STEP if review is not None and review.later else ORIGINAL
    return ORIGINAL if place == FIRST else f"Result {place + 1}"


def _layer_area(layers):
    """Without a review: the area all ``layers`` changed (one box for the batch) and the canvas it lies in."""
    origins = [o for o in (spot._origin(layer) for layer in layers) if o]
    if not origins:
        return None, None
    canvas = (max(o[2] for o in origins), max(o[3] for o in origins))
    area = spot.union(spot.changed_box(layer, canvas) for layer in layers) or spot.union(origins)
    return area, (0, 0, *canvas)


def _view(service, layers, frame):
    """(box, picture size) the pictures of this batch show in a frame of ``frame``, or (None, None)."""
    review = _review_of(service)
    if review is not None:
        box = spot.view_box(review.spot, frame, review.area)
    elif _generated(service):
        # Generate's pictures: each whole, in its own shape, as Recent shows the batch just made.
        box = spot.union(spot._origin(layer) for layer in layers)
        if box is None:
            return None, None
    else:
        area, limit = _layer_area(layers)
        if area is None:
            return None, None
        box = spot.view_box(area, frame, limit)
    return box, spot.fit(box, frame)


def _picture(service, layer, box, size):
    """The result ``layer`` (None: the original) over ``box`` at ``size``; None when it cannot be shown."""
    review = _review_of(service)
    if review is not None:
        return review.picture(layer, box, size)
    return spot.layer_picture(layer, box, size) if layer is not None else None


COMPARE_REST = 104  # design pixels: what Compare has above and below its pictures, and the gap to the results
SHOW_CHANGED = "compareChanged"  # bar.json: the tick for the line around what a result changes, as it was left
CHANGED = "Show what changed"
CHANGES_ALL = "it changes the whole photo"  # in place of a line that would lie on the photo's edge
COME_CLOSER = "turn the wheel to come closer"
SHOWS_ALL = "double-click shows all of it"
COMPARE_WIDE = 0.6  # Compare's two pictures take no more than this share of the window's width


def _shape(card) -> float:
    """The picture's width over its height; 0 where that is not known."""
    try:
        doc = card.bar.watcher.snapshot().get("document") or {}
        return float(doc["width"]) / float(doc["height"])
    except (AttributeError, KeyError, TypeError, ValueError, ZeroDivisionError):
        return 0.0


def compare(card):
    """Live progress preview, a held original, or the current result beside its source, both from memory."""
    ws, service = card.ws, card.bar.service
    running = service.state.snapshot()["state"] == "running"
    held = not running and getattr(ws, "_hold_original", False)
    split = not running and not held
    start = FIRST if _at_first(service) and not (split and getattr(ws, "compare_step", False)) else None
    cw.header(card, "Live preview" if running else _named(service, start) if held else "Compare")
    shape = _shape(card)

    def fitting():
        """How wide and high the pictures can be now."""
        if running:
            return max(px(240), min(px(564), ws.width - px(74))), max(px(120), min(px(285), ws.height - px(230)))
        wide = max(px(240), min(max(px(564), min(px(1400), ws.width // 3)), ws.width - px(74)))
        room = ws.height - px(330)
        main = getattr(ws, "main", None)
        if main is not None and main.point is not None:  # beside the results, however tall a note has made their card
            (_x, y), (_w, tall) = main.point, main.size
            room = min(room, max(y - ws.bounds[1], ws.bounds[3] - y - tall) - px(COMPARE_REST))
        high = max(px(120), min(px(640), round(0.42 * ws.height), room))
        if split:  # two pictures side by side want more width than one, by the picture's shape: 280 px each were too small to see a change
            wide = max(wide, min(round(2 * high * shape) + px(12), round(COMPARE_WIDE * ws.width), ws.width - px(74)))
        return wide, high

    width, height = fitting()
    size = (width // 2 - px(6) if split else width, height)
    row = cw.frame(card.body, padx=10, pady=(4, 0)) if split else None
    surface = tk.Canvas(card.body, width=width, height=height, bg=cw.FIELD, bd=0, highlightthickness=0)
    surface.pack(padx=px(12), pady=px(8))
    line = cw.frame(card.body, padx=10, pady=(0, 10))
    status = cw.label(line, "", color=cw.DIM, small=True)
    changed = tick = None
    if split:  # a thin line around what the result changes, on both pictures: they had to be searched for it
        changed = tk.BooleanVar(card.body, bool(card.bar.prefs.get(SHOW_CHANGED, False)))

        def tick_changed():
            card.bar.prefs[SHOW_CHANGED] = bool(changed.get())
            card.bar._save_prefs()
            refresh()

        tick = cw.check(line, CHANGED, changed, tick_changed, side="right", padx=0)
        tick.configure(font=card.bar.fonts.small, pady=0)
        ui.tip(tick, hint("compare.changed"))
    frames = []
    previous = None
    working = False
    closed = False
    kept = {}  # the last pictures made: "original", "left", "result", "holding", "full", "above", "n", "beside", "scale", "all"
    view = closer.View()  # where one looks, nearer than Compare opens. It stays while the results are switched
    opened = {}  # for (its review), unpacked or read once and gone with the card: "whole", what the job has read at its own size,
    # and "first", the photo as it was before all of Roodini's changes (spot.Review.beginning)
    pulled = {"from": None}
    beside = {"left": start, "shown": None}  # what stands at the left (FIRST)

    def choose(place):
        beside["left"] = place
        if place in (None, FIRST) and _at_first(service):
            ws.compare_step = place is None  # the next Compare opens with it
        refresh()

    def offer(st):
        """The buttons above the pictures, once there is more than one result: what stands at the left. The result at the
        right is the one in the picture, which the small pictures choose."""
        n, shown = len(st["variations"]), st["shown"]
        before = (FIRST, None) if _at_first(service) else (None,)
        choices = [*before, *(place for place in range(n) if place != shown)]
        if beside["left"] not in choices:
            beside["left"] = before[-1] if getattr(ws, "compare_step", False) else before[0]
        state = choices, shown, beside["left"]
        if row is None or state == beside["shown"]:
            return
        beside["shown"] = state
        for child in row.winfo_children():
            child.destroy()
        if len(choices) < 2:
            row.pack_forget()
            return
        cw.label(row, BESIDE, color=cw.DIM, small=True)
        for place in choices:
            b = cw.button(row, str(place + 1) if isinstance(place, int) else _named(service, place), lambda p=place: choose(p),
                          tone="active" if place == beside["left"] else "flat")
            ui.tip(b, hint("compare.left"))
        row.update_idletasks()  # its height is known for ``fit``

    def fit():
        """The results' card gets taller while this one is open, as with a note or another line: the pictures get smaller
        instead of lying on it. The buttons above them take their room from the pictures as well."""
        nonlocal width, height, size
        wide, high = fitting()
        high -= row.winfo_reqheight() + px(4) if row is not None and row.winfo_manager() else 0
        if (wide, high) != (width, height):
            width, height = wide, high
            size = (width // 2 - px(6) if split else width, height)
            surface.configure(width=width, height=height)

    def cleanup():
        nonlocal closed
        closed = True
        opened.clear()

    def paint(slots, caption):
        """``slots``: per column a picture, or the words to show in its place."""
        surface.delete("all")
        frames.clear()
        columns = 2 if split else 1
        for i in range(columns):
            x = width * (2 * i + 1) / (2 * columns)
            item = slots[i] if i < len(slots) else None
            if isinstance(item, Image.Image):
                frames.append(ui.photo(item))
                surface.create_image(x, height / 2, image=frames[-1])
            elif item:
                surface.create_text(x, height / 2, width=width / columns - px(12), justify="center",
                                    text=item, fill=cw.DIM, font=card.bar.fonts.small)
        room = width - px(8) - (tick.winfo_reqwidth() + px(8) if tick is not None else 0)
        status.configure(text=ui.ellipsize(caption, card.bar.fonts.small, room))
        ui.tip(status, caption)

    def show():
        """Paint the kept pictures; while Hold is pressed with Compare open, the right one is what was there before too."""
        holding = bool(getattr(ws, "_hold_original", False)) and split
        kept["holding"] = holding
        place = kept.get("beside")
        original, result, n = kept.get("left" if place == FIRST else "original"), kept.get("result"), kept.get("n", 1)
        left = original if original is not None else NO_ORIGINAL
        first = left if place in (None, FIRST) else kept.get("left")
        named, was = _named(service, place), _named(service, FIRST if place == FIRST else None)
        without = WITHOUT_ABOVE.format(name=kept["above"]) if kept.get("above") else ""
        if kept.get("all"):
            without += f" · {CHANGES_ALL}"
        scale = kept.get("scale")
        if scale:
            without += f" · {scale:.0%} · {SHOWS_ALL}"
        elif split and not (holding or without) and _review_of(service) is not None:
            without += f" · {COME_CLOSER}"
        surface.configure(cursor="fleur" if scale else "")
        if not split:
            paint([left], "Release to return to your result" + without)
        elif holding and original is not None:
            paint([first, original], f"{named}  /  {was} · release to see Result {n}" + without)
        else:
            caption = f"{named}  /  Result {n}" + (" · shown at full size" if kept.get("full") else "") + without
            paint([first, result if result is not None else ""], caption)

    def rendered(key, pictures):
        nonlocal working
        working = False
        if not closed and previous == key and surface.winfo_exists():
            if pictures is None:
                paint([NO_ORIGINAL], "")
                return
            kept.update(pictures)
            show()
            refresh()  # the wheel has gone on, or the hand, while these were made

    def nearer(review, layer, look, frame):
        """The picture of ``layer`` (None: the original) where one looks, from the photo at its own size."""
        return closer.picture(review, layer, look, frame, cw.FIELD, at_its_size(review))

    def at_its_size(review):
        """All of what the job has read, at its own size (spot.Whole)."""
        whose, whole = opened.get("whole", (None, None))
        if review.whole is not None and whose is not review.whole:
            whole = review.whole.open()
            if not closed:
                opened["whole"] = review.whole, whole
        return whole

    def beginning(review):
        """``review`` with the photo as it was before all of Roodini's changes (spot.Review.beginning), or None."""
        whose, found = opened.get("first", (None, None))
        if whose is not review:
            found = review.beginning()
            if not closed:
                opened["first"] = review, found
        return found

    def seen(place, frame):
        """(The part of the photo, its size on the screen) that Compare opens with: the changed place, or the whole photo beside the
        photo as it was at first, for there may be changes everywhere."""
        review = _review_of(service)
        if place == FIRST and review is not None:
            box = 0, 0, *review.canvas
            return box, spot.fit(box, frame)
        return _view(service, tuple(service.layers), frame)

    def fetch(key, layers):
        pictures = None
        try:
            i, other, frame, look, lined = key[1], key[3], key[4], key[5], key[6]
            layer = layers[i] if 0 <= i < len(layers) else None
            review = _review_of(service)
            begun = beginning(review) if other == FIRST and review is not None else None
            if other == FIRST and begun is None:
                other = None  # its file is gone meanwhile
            box, out = seen(other, frame)
            if box is not None:
                if look is not None and review is not None:
                    make, cover = (lambda one, of=review: nearer(of, one, look, frame)), (lambda one: closer.covered(review, one, look, frame))
                else:
                    look = None
                    all_of_it = at_its_size(review) if begun is not None else None
                    make = (lambda one, of=review: of.picture(one, box, out, all_of_it if of is review else None)) if begun is not None else (
                        lambda one: _picture(service, one, box, out))
                    cover = lambda one: spot.cover(one, box, out, review.canvas)  # noqa: E731
                original = make(None)
                result = make(layer) if split and layer is not None else None
                left = make(None, begun) if begun is not None else make(layers[other]) if split and other is not None else None
                pictures = {"original": original, "result": result, "n": i + 1, "left": left, "beside": other,
                            "full": bool(look is None and review is not None and review.full_size(box, out)),
                            "above": review.above if review is not None else "", "scale": look and look[2], "all": False}
                if lined and review is not None and result is not None:
                    where = cover(layer)
                    pictures["all"] = look is None and closer.everywhere(where)
                    pictures["original"], pictures["result"] = around(original, where), around(result, where)
                    if left is not None:
                        pictures["left"] = around(left, where if other == FIRST else cover(layers[other]))
        except Exception:  # noqa: BLE001 - a picture that cannot be made shows the words instead
            pictures = None
        if not closed:
            card.bar.call_soon(rendered, key, pictures)

    def around(shown, where):
        return closer.outline(shown, where, max(1, px(1)), cw.MINT, cw.BG)

    def base():
        """What Compare shows before anybody has come closer (``closer.View``), or None where nobody can."""
        review = _review_of(service)
        if not split or review is None or getattr(ws, "_hold_original", False):
            return None
        box, out = seen(beside["left"], size)
        return None if box is None else (box, out, size, (0, 0, *review.canvas) if beside["left"] == FIRST else review.limit)

    def middle():
        """The pointer, from the middle of the picture it is over: both show the same place."""
        x, y = surface.winfo_pointerx() - surface.winfo_rootx(), surface.winfo_pointery() - surface.winfo_rooty()
        columns = width / 2
        return (x % columns if 0 <= x < width else columns / 2) - columns / 2, y - height / 2

    def wheel(event):
        found = base()
        if found is not None and view.turn(closer.turns(event.delta), middle(), found):
            refresh()
        return "break"  # neither the card nor PhotoCraft moves with it

    def press(event):
        pulled["from"] = event.x, event.y
        return "break"

    def pull(event):
        if pulled["from"] is not None:
            (x, y), pulled["from"], found = pulled["from"], (event.x, event.y), base()
            if found is not None and view.pull(event.x - x, event.y - y, found):
                refresh()
        return "break"

    def twice(_event):
        found = base()
        if found is not None and (view.all() or view.to(1.0, middle(), found) or view.to(2.0, middle(), found)):
            refresh()
        return "break"

    if split:
        surface.bind("<MouseWheel>", wheel)
        surface.bind("<ButtonPress-1>", press)
        surface.bind("<B1-Motion>", pull)
        surface.bind("<Double-Button-1>", twice)

    def refresh():
        nonlocal previous, working
        if closed:
            return
        st = service.state.snapshot()
        if running != (st["state"] == "running") or (not running and not st["variations"]):
            if getattr(ws, "side", card) is card:
                card.close()
            return
        if running:
            if previous == st["previewSeq"]:
                return
            previous = st["previewSeq"]
            with service.state.lock:
                data = service.state.preview
            try:
                with Image.open(io.BytesIO(data)) as frame:
                    frame.thumbnail(size)
                    paint([frame.convert("RGB")], st["text"])
            except (OSError, ValueError):
                paint(["Waiting for a preview…"], "Waiting for a preview…")
        else:
            offer(st)
            fit()
            if previous is not None and previous[0] != st["variationSet"]:
                view.all()  # another run's results, perhaps at another place
            key = (st["variationSet"], st["shown"], id(_review_of(service)), beside["left"], size, view.key,
                   changed is not None and bool(changed.get()))
            if previous != key and not working:
                nearby = previous is not None and previous[:4] == key[:4]  # the same pictures, at another place: they stay till then
                previous, working = key, True
                if not nearby:
                    paint([LOADING, LOADING if split else None], LOADING)
                threading.Thread(target=fetch, args=(key, tuple(service.layers)), daemon=True,
                                 name="Roodini comparison").start()
            elif not working and kept and kept.get("holding") != (bool(getattr(ws, "_hold_original", False))
                                                                  and split):
                show()  # Hold pressed or let go with Compare open: the right picture flips at once

    card.cleanup = cleanup
    refresh()
    return refresh


# The method a rating is filed under (keep_order.filed_as), which also reads the ratings back.
_filed_as = keep_order.filed_as


REVIEWS = "canvas-reviews"  # the profile's folder of ratings, one file per batch (_Review)
# Settings > Rate results: the stars and note on the results card. Off in a new profile; a profile that already has
# ratings starts with it on, until the artist sets it (bar.json).
RATE_RESULTS = "canvasRateResults"
RATE_TITLE = "Rate results"
RATE_LINE = "Stars and a note on each result, kept on this computer for your own records."


def has_ratings(profile):
    """Whether the profile's canvas-reviews folder holds anything: ratings made before Rate results was a setting."""
    try:
        return any((Path(profile) / REVIEWS).iterdir())
    except (OSError, TypeError):
        return False


def rating_on(bar):
    """Rate results: the artist's own choice once made, else on only where ratings already exist."""
    chosen = (getattr(bar, "prefs", None) or {}).get(RATE_RESULTS)
    if isinstance(chosen, bool):
        return chosen
    return has_ratings(getattr(bar, "profile", None))


class _Review:
    """One small local file per batch with feedback. No prompts, paths or pixels. ``kind``: the kind of edit of an
    Automatic batch (keep_order), so its stars order the next run of that kind."""
    def __init__(self, profile, batch, mode, kind=None):
        self.path = profile / REVIEWS / f"{uuid.uuid4().hex}.json"
        self.batch = batch
        self.mode = mode
        self.kind = kind if isinstance(kind, str) and kind else None
        self.kinds = {}  # by number, where a result counts for another kind than the batch (keep_order.kind_of)
        self.items = {}
        self.dirty = False

    def set(self, number, method, rating, note):
        if not rating and not note.strip():
            self.items.pop(number, None)
        else:
            self.items[number] = {"method": method, "rating": rating, "note": note}
        self.dirty = True

    def save(self):
        if not self.dirty:
            return
        if self.items:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            items = {number: {**item, "kind": self.kinds[number]} if number in self.kinds else item for number, item in self.items.items()}
            record = {"time": round(time.time()), "operation": self.mode, "results": items}
            if self.kind:
                record["kind"] = self.kind
            temp = self.path.with_suffix(".tmp")
            temp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            temp.replace(self.path)
        else:
            self.path.unlink(missing_ok=True)
        self.dirty = False


def _review(card, st):
    group = getattr(card.ws, "_review_group", None)
    if group is None or group.batch != st["variationSet"]:
        info = getattr(card.bar.service, "_choice_info", None)
        kind = info.get("kind") if isinstance(info, dict) else None
        group = card.ws._review_group = _Review(card.bar.profile, st["variationSet"], card.ws.mode, kind)
    layers = getattr(card.bar.service, "layers", None)
    if group.kind and isinstance(layers, list):
        painted = getattr(card.bar.service, "_painted_share", None)
        kinds = {number: keep_order.kind_of(layer, group.kind, painted) for number, layer in enumerate(layers, 1)}
        group.kinds = {number: kind for number, kind in kinds.items() if kind != group.kind}
    return group


def _thumb(parent, layer, index, width, chosen, command, picture=None, height=83):
    """One result's thumbnail: ``picture`` (the changed area with this result, spot.Review) centred in its frame, with
    bars where its shape differs; its number, ring and keys."""
    cv = tk.Canvas(parent, width=width, height=height, bg=cw.BG, bd=0, highlightthickness=0,
                   takefocus=1, cursor="hand2")
    cv.pack(side="left", padx=px(1))
    if isinstance(picture, Image.Image):
        cv.thumbnail = ui.photo(rounded(picture.convert("RGB"), px(5), cw.BG))
        cv.create_image(width / 2, height / 2, image=cv.thumbnail)
    else:
        cv.create_text(width / 2, height / 2 + px(3), text="Preview\nunavailable", font=ui.fonts(cv).small, fill=cw.DIM)
    cv.create_rectangle(px(7), px(7), px(28), px(27), fill=cw.MINT if chosen else cw.BG, width=0)
    cv.create_text(px(18), px(17), text=str(index + 1), font=ui.fonts(cv).bold, fill=cw.DARK if chosen else cw.TEXT)
    label = names.result(getattr(layer, "label", ""))  # "Patch without AI", never the log's "Local"
    shown = sharpness.figure(getattr(layer, "drawn", None))
    soft = sharpness.word(getattr(layer, "drawn", None), getattr(layer, "looks", None))
    if soft:
        # That it looks blurry beside the rest of the picture, in the corner over the picture, on the card's own dark colour
        # so it reads on a bright thumbnail too. What it was drawn at is in the hint.
        figure = cv.create_text(width - px(8), height - px(8), text=soft, anchor="se", font=ui.fonts(cv).small,
                                fill=cw.TEXT, tags="drawn")
        left, top, right, bottom = cv.bbox(figure)
        cv.tag_lower(cv.create_rectangle(left - 3, top - 1, right + 3, bottom + 1, fill=cw.BG, width=0, tags="drawn"),
                     figure)
    cv.create_rectangle(1, 1, width - 1, height - 1, width=px(2), outline=cw.MINT if chosen else cw.BG, tags="ring")
    cv.bind("<Button-1>", lambda _: command(index))
    cv.bind("<Return>", lambda _: command(index))
    cv.bind("<space>", lambda _: command(index))
    cv.bind("<FocusIn>", lambda _: cv.itemconfigure("ring", outline=cw.TEXT))
    cv.bind("<FocusOut>", lambda _: cv.itemconfigure("ring", outline=cw.MINT if chosen else cw.BG))
    # Its method first, which the card shows for the chosen result only, and what it was drawn at.
    about = hint("results.show").section("soft" if shown else "")  # why it is blurry, for whoever reads by how much
    ui.tip(cv, about.but("\n".join(text for text in (
        sharpness.THUMB_TIP.format(label or f"Result {index + 1}", shown) if shown else label, about) if text)))


class _Results:
    generated = False  # Generate has made them (``_generated``)

    def __init__(self, card):
        self.card, self.service = card, card.bar.service
        self.pending = self.closed = self.loading = False
        self.current = self.thumbs_key = self.timer = None
        self.page = self.rating = 0
        self.method = ""
        self.narrow = card.ws.width < px(900)
        self.small = card.ws.width < px(560)
        self.wide = card.ws.width >= px(1800)  # larger thumbnails on large screens
        self.in_compare = False  # Hold was pressed with Compare open: its right picture flips too
        self.held_card = False  # Hold shows the original on a card of its own
        self.watching = None  # the timer that looks whether it is held still
        self.goal = None  # the result the arrow keys are on the way to
        self.fresh = None  # + More's first new result, until it is shown (_show_fresh)
        self.leads = None  # the timer that shows it
        self.led = False  # it is on its way: Keep is off until it is there
        self.tries = 0
        self._pictures, self._pictures_set = {}, None  # thumbnails made for this batch, by (review, layer, box, size)
        self.note = tk.StringVar(master=card.body)
        self.stars = []
        self.rating_on = rating_on(card.bar)  # Rate results (Settings): the stars and note are built only then
        self.book = None
        # The line under the results (canvas_say.Line): a Keep, Discard or switch that failed while the card stays,
        # else the batch's notes, the most important first. ``notes``: every note of this batch, across + More runs.
        self.problem = ""
        self.notes, self.notes_batch, self.notes_closed = [], None, False
        self._build()
        ui.follow(card.body, self.note, self.changed)
        card.cleanup = self.cleanup
        self.refresh()

    def _build(self):
        body = self.card.body
        top = cw.frame(body, padx=10, pady=(6, 3))
        cw.grip(self.card, top)
        self.position = cw.label(top, "", color=cw.MINT, bold=True)
        self.title = cw.label(top, "", bold=True, padx=8)
        self.generated = _generated(self.service)
        self.actions = []
        if not self.generated:  # a generated picture has no original to hold or compare it with
            if self.small:
                top = cw.frame(body, padx=10)
            hold = self.hold_button = cw.button(top, "Hold for original", lambda: None, tone="flat")
            hold.bind("<ButtonPress-1>", self.hold)
            hold.bind("<ButtonRelease-1>", self.release)
            hold.bind("<Unmap>", self.release)
            self.hold_keys = canvas_hold.Keys(hold, self.hold, self.release)
            ui.tip(hold, hint("results.hold"))
            compare_button = cw.button(top, "Compare", lambda: _show_preview(self.card), tone="flat")
            ui.tip(compare_button, hint("results.compare"))
            self.actions = [hold, compare_button]
        line = cw.frame(body, padx=11, pady=(0, 3))
        side = "top" if self.narrow else "left"
        self.strip = cw.frame(line, side=side, fill=None, padx=2)
        if self.rating_on and not self.narrow:
            tk.Frame(line, bg=cw.LINE, width=1).pack(side="left", fill="y", padx=px(9), pady=px(3))
        controls = cw.frame(line, side=side, expand=True)
        if self.rating_on:
            # Stars and a note for the artist's own records, only with Rate results on (rating_on).
            feedback = cw.frame(controls, pady=4)
            cw.label(feedback, "Rate", color=cw.DIM)
            for i in range(1, 6):
                star = cw.symbol_button(feedback, "☆", lambda n=i: self.rate(n), tone="flat", padx=0)
                star.configure(font=(self.card.bar.fonts.family, -px(19)))
                ui.tip(star, hint("results.star"))
                self.stars.append(star)
            if self.small:
                feedback = cw.frame(controls, pady=3)
            self.saved = cw.label(feedback, "Note", color=cw.DIM, small=True, padx=(8, 2))
            entry = cw.entry(feedback, self.note, width=17, placeholder="Optional comment", fill="x", expand=True)
            ui.tip(entry, hint("results.note"))
            entry.bind("<Return>", lambda _: self.save() and "break")
            entry.bind("<FocusOut>", lambda _: self.save())
        # The answers, in a row of their own across the card: Discard alone at its left end, + More, Keep all and Keep
        # together at the right, so a slip from + More never lands on Discard.
        row = cw.frame(body, padx=11, pady=(0, 9))

        def add(text, fn, about, tone="", parent=None, **pack):
            b = cw.button(buttons if parent is None else parent, text, fn, tone=tone,
                          **(pack or {"fill": "x", "expand": True}))
            if self.small:
                b.configure(padx=px(5))
            ui.tip(b, about)
            self.actions.append(b)
            return b

        self.discard = add("Discard", lambda: self.act("none"), hint("results.discard"), parent=row, side="left")
        buttons = cw.frame(row, side="left", expand=True, padx=(DISCARD_GAP // 2 if self.small else DISCARD_GAP, 0))
        self.more = self.change = self.like = None
        if not self.generated or _more_pictures(self.service):
            self.more = add("+ More ▾" if self.generated or _automatic_removal(self.card) else "+ More", lambda: self.act("more"),
                            self._more_tip)
        if not self.generated and self._kin():  # one press makes more of the same, as it always did; this is the other way
            self.like = add(LIKE.format(number=1), lambda: self.act("like"), hint("results.like"))
        self.all = add("Keep all", lambda: self.act("all"), hint("results.all"))
        self.all_place = self.all.pack_info()
        if self.generated:
            self.change = add(CHANGE, lambda: self.act("change"), hint("results.change"))
        caption = {"fill": "Keep edit", "remove": "Keep result"}.get(self.card.ws.mode, "Keep")
        # With several results the button names the one it keeps (refresh): "Keep only 2".
        self.keep_text = "Keep" if self.small else caption
        # The first removal points to Keep with a ring (first_lesson): room for it is made only then.
        self.ring = None
        if guide_card.ring(self.card.ws)[0] == "keep":
            self.ring = tk.Frame(buttons, bg=cw.MINT)
            self.ring.pack(side="left", fill="x", expand=True, padx=px(3))
            gap = tk.Frame(self.ring, bg=cw.BG)
            gap.pack(fill="x", padx=px(3), pady=px(3))
        self.keep_button = add(self.keep_text, lambda: self.act("selected"), hint("results.keep"), "go",
                               **({"parent": gap, "fill": "x", "expand": True, "padx": 2, "pady": 2} if self.ring else {}))
        self.card.wants, self.card.rests = self.keep_button, self._rests  # where the keyboard goes, and when (canvas_keys)
        width = px(300) if self.small else min(px(620), max(px(300), self.card.ws.width - px(140)))
        offers = {"again": lambda: self.act("again"), "point": lambda: point_at.instead(self), "mark": lambda: self.act("mark"),
                  **{key: self.keep_shadow for key in ("shadow", "reflection", "both")}}
        self.line = canvas_say.Line(body, self.card.ws, local=offers, panels=False,
                                    pack={"fill": "x", "padx": 12, "pady": (0, 8)}, wrap=width,
                                    on_close=self.close_line)

    def _more_tip(self, _event=None):
        """+ More runs the current controls again: with a cloud model picked by hand, that is another paid request.
        It exists for Edit and Remove only, which send the whole picture (canvas_cloud.paid_line)."""
        from . import canvas_cloud

        if _automatic_removal(self.card):
            return hint("results.method")
        about = hint("results.more")
        if getattr(self, "generated", False):
            used = str((getattr(self.service, "_batch", None) or {}).get("asked", {}).get("model", ""))
            paid = f" The same words use {canvas_cloud.provider_name(used)} (paid) again." if canvas_cloud.manual(used) else ""
            return about.but(MORE_TIP_GENERATE + paid)
        if getattr(getattr(self.card, "ws", None), "mode", "") == "expand":
            return about.but(EXPAND_MORE_TIP)
        made_on = getattr(getattr(self, "service", None), "made_on", None)
        found = made_on() if callable(made_on) else None
        if not (isinstance(found, tuple) and found[0]):
            about = about.but(MORE_TIP_WHOLE)
        model = getattr(self.card.bar, "_model", lambda: "")()
        if canvas_cloud.manual(model):
            about = about.but(f"{about} This uses {canvas_cloud.provider_name(model)} (paid) again and sends the "
                              "whole picture.")
        return about

    def _kin(self) -> str:
        """The model that can make relatives of the picture shown (``relatives``), "" where none can."""
        whole = getattr(type(self.service), "whole_results", None)
        if whole is None or not self.service.whole_results():
            return ""
        facts = self.card.bar.refresher.get()
        rows = facts.get("rows") if isinstance(facts, dict) else None
        used = (getattr(self.service, "_batch", None) or {}).get("asked", {}).get("model", "")
        return relatives.model_for(rows if isinstance(rows, list) else (), used)

    def _peek(self):
        """What shows the original in the photo itself (peek.Peek), or None where only a card can: after an Expand, whose
        original has another size, and while another picture is in front."""
        peek = getattr(self.service, "peek", None)
        return peek if isinstance(peek, Peek) and peek.possible() else None

    def hold(self, event):
        ws = self.card.ws
        if self._ready() and not getattr(ws, "_hold_original", False):
            # The photo itself shows the original, and with Compare open its right picture does too.
            self.in_compare = bool(getattr(ws, "side", None) and getattr(ws, "side_key", None) == "compare")
            ws._hold_original = True
            if self.in_compare:
                self._refresh_side()
            peek = self._peek()
            if peek is not None:
                peek.want(True, lambda: self.card.bar.call_soon(self._hold_on_a_card))
            else:
                self._hold_on_a_card()
            self.hold_button.configure(bg=cw.ACTIVE, fg=cw.MINT)  # nothing on the card moves away from under the pointer
            self._watch(getattr(event, "num", None) == 1)  # Tk tells the release, but not always
        return "break"

    def _watch(self, by_mouse):
        """Let go where nobody hears of it, the photo stayed the old one, and Keep did nothing."""
        self.watching = self.card.body.winfo_toplevel().after(canvas_hold.EVERY, self._look_at_hold, by_mouse)

    def _look_at_hold(self, by_mouse):
        self.watching = None
        if canvas_hold.still(getattr(self.card.bar, "tether", None), by_mouse):
            self._watch(by_mouse)
        else:
            self.release(None)

    def _hold_on_a_card(self):
        """The original on a card of its own, where the photo cannot show it."""
        if not self.closed and not self.in_compare and getattr(self.card.ws, "_hold_original", False):
            self.held_card = True
            _show_preview(self.card)

    def release(self, _event):
        ws = self.card.ws
        if self.watching is not None:
            self.card.body.winfo_toplevel().after_cancel(self.watching)
            self.watching = None
        if getattr(ws, "_hold_original", False):
            ws._hold_original = False
            peek = getattr(self.service, "peek", None)
            if isinstance(peek, Peek):
                peek.want(False)
            held, self.held_card = self.held_card, False
            if not self.closed:
                self.hold_button.configure(bg=cw.BG, fg=cw.DIM)
                if self.in_compare:
                    self._refresh_side()
                elif held:
                    ws.panel(None)
                self.refresh()
        return "break"

    def _refresh_side(self):
        refresh = getattr(getattr(self.card.ws, "side", None), "refresh", None)
        if callable(refresh):
            refresh()

    def cleanup(self):
        self.closed = True
        if self.leads is not None:
            self.card.body.winfo_toplevel().after_cancel(self.leads)
            self.leads = None
        if getattr(self.card.ws, "_hold_original", False):
            self.release(None)  # whatever took the card away: the result comes back
        self.save()

    def save(self):
        if self.timer is not None:
            self.card.body.after_cancel(self.timer)
            self.timer = None
        if self.current is None or self.book is None or not self.book.dirty:
            return True
        try:
            self.book.save()
        except OSError:
            self.saved.configure(text="Unsaved", fg=ui.WARN)
            self.card.ws.notice("Could not save this result's local feedback. Copy the note before closing.")
            return False
        self.saved.configure(text="Note", fg=cw.DIM)
        return True

    def changed(self, *_args):
        if self.loading or self.current is None or self.book is None:
            return
        self.book.set(self.current[1] + 1, _filed_as(self.method), self.rating, self.note.get())
        if self.timer is not None:
            self.card.body.after_cancel(self.timer)
        self.timer = self.card.body.after(450, self.save)

    def rate(self, number):
        if self.current is not None and self.book is not None:
            self.rating = 0 if self.rating == number else number
            self._stars()
            self.changed()
            self.save()

    def _stars(self):
        for i, star in enumerate(self.stars):
            star.configure(text="★" if i < self.rating else "☆", fg=cw.MINT if i < self.rating else cw.DIM)

    def ready(self):
        """Whether Keep would keep the result that is shown."""
        return self._ready() and self.fresh is None

    def _ready(self):
        st = self.service.state.snapshot()
        return (not self.closed and not self.pending and not self.service.busy() and st["state"] != "running"
                and not getattr(self.card.ws, "_hold_original", False)
                and bool(st["variations"]) and self.current == (st["variationSet"], st["shown"]))

    def step(self, by):
        """Left or Right: the result before the one shown, or the next one. Pressed while PhotoCraft still switches, it goes
        on from the one that is on its way."""
        n = len(self.service.state.snapshot()["variations"])
        if self.closed or self.current is None or not n:
            return
        here = self.goal if self.pending and self.goal is not None else self.current[1]
        self.goal = max(0, min(n - 1, here + by))
        if not self.pending:
            self.act(self.goal)
            if not self.pending:  # no switch has begun, so none ends that would forget it: the next click would lead there
                self.goal = None

    def keep_shadow(self):
        """The button beside the note that the shadow went too: one more result that leaves it in the photo."""
        blocked = self.service.state.snapshot().get("moreBlocked") or ""
        if not self._ready() or not self.save():
            return
        if blocked or not self.can_append():
            self.card.ws.notice(blocked or MORE_CHECK)
        else:
            canvas_dropdown.keep_shadow(self.card.ws)

    def _hand_on_it(self, batch, shown):
        """Whether somebody has had this card in hand since + More was pressed: another result is shown, or the pointer has
        come to one of its buttons or small pictures. Then the photo stays as it is, so that nobody keeps another result
        than the one in front of their eyes."""
        pressed = getattr(self.card.ws, "more_from", None)
        known, was, before = pressed if isinstance(pressed, tuple) else (None, None, None)
        if known == batch and was != shown:
            return True
        body = self.card.body
        x, y = body.winfo_pointerxy()
        if known == batch and before is not None and abs(x - before[0]) + abs(y - before[1]) <= STILL:
            return False
        over = body.winfo_containing(x, y)
        while over is not None:
            if over in self.actions or over is self.strip:
                return True
            over = over.master
        return False

    def _rests(self):
        """Whether Keep is off only for a moment, and nobody has pressed anything here: until + More's first new result is shown,
        or while the job that has just made these still tidies up (Service._job), and until this card has noticed its end."""
        waits = self.led or not self.pending
        return not self.closed and (self.fresh is not None or (waits and str(self.keep_button["state"]) == "disabled"))

    def _lead(self, wait):
        if self.leads is None:
            self.leads = self.card.body.winfo_toplevel().after(wait, self._show_fresh)

    def _show_fresh(self):
        """After + More the first new result is shown: the small pictures turned to the new ones, and the photo and Keep
        stayed at the old one, which looked as if nothing had come. The buttons rest until it is there, and a moment more
        (``Card.settle``)."""
        self.leads = None
        if self.closed or self.fresh is None:
            return
        self.tries += 1
        placed = getattr(self.card, "point", None) is not None and self.keep_button.winfo_viewable()
        if not placed or not self._ready():
            self._lead(60 if self.tries < 50 else 250)  # PhotoCraft may be behind another program: then once it is back
            return
        place, self.fresh = self.fresh, None
        kept = self._hand_on_it(*self.current)
        self.service.app.log.info("results: after + More %s", "the photo stays, somebody was at the card" if kept else f"result {place + 1} is shown")
        if kept:
            self.refresh()
            return
        self.led = True
        self.act(place, led=True)

    def act(self, action, led=False):
        """What a press on the card does. ``led``: Roodini does it by itself (``_show_fresh``)."""
        self.fresh = None  # whoever does something here themselves is not led anywhere
        # Wait for the editor to confirm a thumbnail switch before allowing Keep.
        if not self._ready() or not self.save():
            return
        if action == "again" and (known := getattr(self.card.ws, "last_more", None) or (None,))[0] == self.current[0]:
            canvas_submit.more_pictures(self.card.ws, *known[1:])  # the one that failed, once more
            return
        if action == "like" or (action in ("more", "again") and self.generated):
            ws = self.card.ws
            if self.generated:
                canvas_dropdown.more_pictures(ws, self.more, self.current[1], self._kin())
            elif self.can_append():
                canvas_submit.more_pictures(ws, self.current[1], self._kin())
            else:
                ws.notice(MORE_CHECK)
            return
        if action in ("more", "again"):
            ws = self.card.ws
            if _automatic_removal(self.card):
                if self.can_append():
                    canvas_dropdown.try_again(ws) if action == "again" else canvas_dropdown.more_methods(ws, self.more)
                else:
                    ws.notice(MORE_CHECK)
                return
            if self.can_append() and not self.card.bar.go.disabled:
                # As the batch went: without the references its model cannot use when Run said so.
                ws.submit(skip_references=getattr(ws, "skipped_references", False))
                ws.sync()
            else:
                ws.notice(MORE_CHECK)
            return
        if action == self.current[1]:
            return
        if action == "change":
            self._change()
            return
        self.pending = True
        self.problem = ""  # a new try: the last one's problem goes
        self.refresh()
        batch = self.current

        def done(error, note="", aside="", behind=None):
            self.pending = self.led = False
            ws = self.card.ws
            tell = getattr(ws, "tell", None)
            if action in ("selected", "all") and not error:
                self._words_done(ws)
            if (action in ("selected", "all") and not error and callable(tell) and canvas_save.was_kept(self.service)
                    and canvas_save.kept(ws, note, self.service.aside_count() if aside else 0)):
                pass  # that it is kept, that the photo's file is not changed, and Save a picture…
            elif aside and callable(tell):
                # The results this Discard or Keep took out can come back until the next run: the line under the
                # tool says so, with Bring back (canvas_say, Service.bring_back), after the Keep's own note.
                tell(" ".join(text for text in (note, aside) if text), actions=("bring",))
            elif note:
                # The result a Keep kept when it was not the one this card showed, or that it is hidden. The Keep
                # usually closes this card first, so the note goes on the tool's card line, where it stays.
                tell(note) if callable(tell) else ws.notice(note)
            if not self.closed:
                if led:
                    self.card.settle(REST)
                if error:
                    self.problem = error  # on the card's own line, while the card stays
                    self.refresh_line()
                ws.sync()
                goal, self.goal = self.goal, None
                if not error and isinstance(action, int) and goal is not None:
                    self.act(goal)
            elif error:
                ws.notice(error)
            if behind is not None:  # Mark them: Select opens with what was marked, and what stands behind goes along
                point_at.add_more(ws, *behind)

        def run():
            note, aside, behind = "", "", None
            try:
                st = self.service.state.snapshot()
                if (st["variationSet"], st["shown"]) != batch:
                    raise RuntimeError("Your result changed. Check it before trying again.")
                if isinstance(action, int):
                    self.service.show_variation(action)
                else:
                    if action == "mark":
                        note, behind = self.service.mark_behind()
                    else:
                        note = self.service.keep(action)
                    words = getattr(self.service, "aside_words", None) if action in ("none", "selected", "mark") else None
                    aside = words() if callable(words) else ""
            except Exception as exc:  # noqa: BLE001 - communicate a failed editor operation to the artist
                self.card.bar.call_soon(done, str(exc))
            else:
                self.card.bar.call_soon(done, "", note if isinstance(note, str) else "",
                                        aside if isinstance(aside, str) else "", behind)

        threading.Thread(target=run, name="Roodini review", daemon=True).start()

    def _words_done(self, ws):
        """A result was kept: what was written for it leaves the box. "Add two people" stood there over the place for a plant. After a
        Discard it stays, for a word to be changed."""
        mode, words = getattr(ws, "ran", None) or ("", "")
        if words and self.service.state.snapshot().get("tool") == mode:
            ws.ran = None
            canvas_start.used_up(ws, mode, words)

    def _change(self):
        """Change this one: Keep the picture shown, select all of its picture, and open Edit there (round 3 #26)."""
        self.pending = True
        self.problem = ""
        self.refresh()

        def done(error, note="", selected=False):
            self.pending, self.goal = False, None  # an arrow key pressed meanwhile leads nowhere: no switch comes after this
            ws = self.card.ws
            if error:
                if not self.closed:
                    self.problem = error
                    self.refresh_line()
                    ws.sync()
                else:
                    ws.notice(error)
                return
            from .service import CHANGE_SELECT

            self._words_done(ws)
            open_tool = getattr(ws, "open_tool", None)
            if callable(open_tool):
                open_tool("fill")
            count = getattr(self.service, "aside_count", None)
            taken = count() if callable(count) else 0
            aside = self.service.aside_words() if type(taken) is int and taken else ""
            text = " ".join(part for part in (note or ("" if selected else CHANGE_SELECT), aside) if part)
            if text:
                tell = getattr(ws, "tell", None)
                tell(text, **({"actions": ("other" if taken == 1 else "others",)} if aside else {})) if callable(tell) else ws.notice(text)

        def run():
            try:
                note, selected = self.service.change_this_one()
            except Exception as exc:  # noqa: BLE001 - communicate a failed editor operation to the artist
                self.card.bar.call_soon(done, str(exc))
            else:
                self.card.bar.call_soon(done, "", note if isinstance(note, str) else "", bool(selected))

        threading.Thread(target=run, name="Roodini change this one", daemon=True).start()

    def can_append(self):
        mode = self.card.ws.mode
        if mode == "expand":
            # After an Expand on a shared computer, which runs through Edit (Workspace._tab): its frame drawn again.
            more = getattr(self.service, "expand_more", None)
            return (getattr(self.service, "_choice_kind", "") == "expand" and callable(more) and not more()
                    and self.card.bar.tab.get() == "fill")
        return (mode in ("fill", "remove") and self.card.bar.tab.get() == mode
                and getattr(self.service, "_choice_kind", "") == "fill")

    def _strip_room(self):
        """How wide the row of small pictures may be: no wider than the buttons under it, and beside the stars where those are on."""
        stars = px(400) if self.rating_on and not self.narrow else 0
        return min(px(MOST * (156 if self.wide else 115)), self.card.ws.width - px(100) - stars)

    def _page_size(self, n):
        """So many small pictures are seen at once: all of a run, up to five. "The fourth is hidden behind the arrow", and it was the best
        one, twice. Where there is less room, as many as do not become too small."""
        few = 2 if self.small else 3
        return few if n <= few else max(few, min(MOST, n, (self._strip_room() - px(48)) // px(LEAST)))

    def _start(self, n, limit):
        """The first small picture of the page. The last page is a full one too: a new result then stands beside the ones
        before it, not alone, and neither Keep nor the arrows ever move."""
        return max(0, min(self.page * limit, n - limit))

    def turn(self, direction):
        self.fresh = None
        self.page += direction
        self.refresh()

    def refresh(self):
        if self.closed:
            return
        if self.ring is not None:
            points, shines = guide_card.ring(self.card.ws)
            self.ring.configure(bg=cw.BG if points != "keep" else SHINES if shines else cw.MINT)
        st = self.service.state.snapshot()
        layers = tuple(self.service.layers)
        n = len(layers)
        i = st.get("shown", 0)
        if not 0 <= i < n or n != len(st["variations"]):
            return
        key = (st["variationSet"], i)
        limit = self._page_size(n)
        first = self._first_new(st["variationSet"], n)
        if self.current != key:
            self.save()
            self.current = key
            if not self._start(n, limit) <= i < self._start(n, limit) + limit:
                self.page = i // limit
            self.method = getattr(layers[i], "label", "") or st.get("model", "")
            # Without Rate results nothing is filed: no book, no file in canvas-reviews.
            self.book = _review(self.card, st) if self.rating_on else None
            item = self.book.items.get(i + 1, {}) if self.book is not None else {}
            self.rating = item.get("rating", 0)
            self.loading = True
            self.note.set(item.get("note", ""))
            self.loading = False
            self._stars()
        if first is not None:
            # + More's: they are to be seen, all of them where the last page has room for that
            self.page = (n - 1) // limit if first >= n - limit else first // limit
            if first != i:
                self.fresh, self.tries = first, 0
                self._lead(30)
        self.page = max(0, min((n - 1) // limit, self.page))
        spot_key = tuple(st.get("spot") or ()) or None
        thumb_key = (key, n, self.page, spot_key, id(_review_of(self.service)), self.wide)
        if self.thumbs_key != thumb_key:
            self.thumbs_key = thumb_key
            before = self._with_keys()
            for child in self.strip.winfo_children():
                child.destroy()
            start = self._start(n, limit)
            end = min(start + limit, n)
            if self.wide:
                width, height = px((140 if n > limit else 156, 108))
            else:
                width, height = px((100 if n > limit else 115, 83))
            if limit > 3:
                width = min(width, (self._strip_room() - (px(48) if n > limit else 0)) // limit - px(2))
            inner = width - px(10), height - px(10)
            pictures = self._thumbnails(layers, st["variationSet"], inner, range(start, end))
            if n > limit:
                prev = cw.symbol_button(self.strip, "‹", lambda: self.turn(-1), enabled=self.page > 0, padx=0)
                ui.tip(prev, hint("results.before"))
            for j in range(start, end):
                _thumb(self.strip, layers[j], j, width, j == i, self.act, pictures.get(j), height)
            if n > limit:
                nxt = cw.symbol_button(self.strip, "›", lambda: self.turn(1), enabled=end < n, padx=0)
                ui.tip(nxt, hint("results.after"))
            if before is not None:  # the one that was chosen has the keyboard still, though it was made anew
                again = [child for child in self.strip.winfo_children() if child.winfo_class() == "Canvas"]
                (again[i - start] if start <= i < end else self.keep_button).focus_set()
            self.keep_button.configure(text=f"Keep only {i + 1}" if n > 1 else self.keep_text)
            if self.like is not None:
                self.like.configure(text=LIKE.format(number=i + 1) if n > 1 else LIKE_THIS)
            if (n > 1) != bool(self.all.winfo_manager()):  # with a single result it would be a second Keep
                if n > 1:
                    self.all.pack(**self.all_place, before=self.change or self.ring or self.keep_button)
                else:
                    self.all.pack_forget()
            # Hold and Compare move to their own line on the smallest cards.
            width = px(220) if self.small else min(px(254), self.card.ws.width - px(420))
            # A result that looks blurry says so ("Qwen · blurry"), and its hint what it was drawn at. Ratings keep the plain
            # method (self.method).
            drawn = getattr(layers[i], "drawn", None)
            shown = sharpness.figure(drawn)
            said = names.result(self.method)  # shown in the round 4 words; the rating files self.method as it is
            # As wide as the longest title of these results: with each step to another one the card changed its width, and
            # Keep went away from under the pointer.
            bold = ui.fonts(self.title).bold
            titles = [sharpness.caption(names.result(getattr(layer, "label", "") or self.method) or f"Result {k + 1}",
                                        getattr(layer, "drawn", None), getattr(layer, "looks", None)) for k, layer in enumerate(layers)]
            widest = max(min(width, bold.measure(title)) for title in titles)
            self.title.configure(text=sharpness.caption(said or f"Result {i + 1}", drawn, getattr(layers[i], "looks", None)), wraplength=width,
                                 justify="left", width=-(-widest // max(1, bold.measure("0"))))
            ui.tip(self.title, "\n".join([said, *([sharpness.DRAWN.format(shown)] if shown else [])]))
        # Where the results are when another picture is in front: "2 of 3 · in Lake.pcraft". Keep, Discard and the
        # thumbnails still work there, on that picture.
        where = st.get("reviewWhere") or ""
        position = f"{i + 1} of {n}" + (f" · in {where}" if where else "")
        if self.position.cget("text") != position:
            self.position.configure(text=position)
        # The button that is held stays as it is: switched off, it would never hear that it was let go.
        disabled = (not self._ready() and not getattr(self.card.ws, "_hold_original", False)) or self.fresh is not None
        for b in self.actions:
            if b is not self.more and b is not self.like:
                _busy(b, disabled)
        if self.more is not None:
            self._more_state(disabled, st.get("moreBlocked") or "")
        if self.like is not None:
            why = "" if self.service.busy() else st.get("moreBlocked") or ""
            cw.enable(self.like, not (disabled or why), why, getattr(self.card.ws, "notice", None))
        self._gather(st)
        self.refresh_line(st)

    def _with_keys(self):
        """The small picture, or the arrow beside them, that has the keyboard; None: none has."""
        try:
            has = self.strip.focus_get()
        except KeyError:  # a list that is open
            return None
        return has if has in self.strip.winfo_children() else None

    def _first_new(self, batch, n):
        """The place of the first result that + More has just added to ``batch``, else None. This card is made anew after
        every run, so how many there were before is kept with the workspace."""
        ws = self.card.ws
        (known, before), ws._results_seen = getattr(ws, "_results_seen", None) or (None, 0), (batch, n)
        return before if known == batch and n > before else None

    def _gather(self, st):
        """The batch's notes, with those of its earlier runs (Service._join_notes), without repeats."""
        batch = st.get("variationSet")
        if batch != self.notes_batch:
            self.notes_batch, self.notes, self.notes_closed = batch, [], False
        notes = st.get("notes") or [{"text": text, "level": "info"} for text in st.get("notices", ())]
        for text, level in canvas_say.ordered(notes):
            if all(text != seen for seen, _level in self.notes):
                self.notes.append((text, level))
                self.notes_closed = False

    def refresh_line(self, st=None):
        """A local problem first, then a failed + More (the tool's line), then the batch's notes. Among those is the offer to hide
        PhotoCraft's gray strip, before what is only good to know."""
        if self.closed:
            return
        ws = self.card.ws
        failed = canvas_say.here(ws)
        if self.problem:
            item = canvas_say.told(self.problem, level="fail")
        elif failed is not None and failed.get("level") == "fail":
            item = failed
        elif notes := canvas_say.ordered([*([(gray_strip.OVER, "info")] if gray_strip.over_results(ws, getattr(self, "notes_batch", None)) else []),
                                          *([] if self.notes_closed else self.notes)]):
            if notes[0][0] == gray_strip.OVER:
                gray_strip.said_there(ws, self.notes_batch)
            layers = getattr(getattr(self, "service", None), "layers", None) or ()
            item = canvas_say.told(notes[0][0], level=notes[0][1], more=notes[1:], actions=canvas_say.answers(notes[0][0], layers))
        else:
            item = None
        self.line.show(item)

    def close_line(self):
        if self.problem:
            self.problem = ""
        else:
            failed = canvas_say.here(self.card.ws)
            dismiss = getattr(self.card.ws, "dismiss", None)
            if failed is None or failed.get("level") != "fail":  # else the notes were not to be seen: now they are
                if gray_strip.over_results(self.card.ws, self.notes_batch):
                    gray_strip.known(self.card.ws)
                self.notes_closed = True
                read = getattr(self.service, "notes_read", None)
                if callable(read):
                    read()
            elif callable(dismiss):  # a line that is not shown here, such as one about the picture, stays
                dismiss()
        self.refresh_line()
        sync = getattr(self.card.ws, "sync", None)
        if callable(sync):
            sync()

    def _thumbnails(self, layers, batch, frame, wanted):
        """The pictures of results ``wanted``: one box for the whole batch (every thumbnail shows the same area, the
        changed spot), each the original with that result on top. Kept for the batch, so paging is quick."""
        if self._pictures_set != batch:
            self._pictures, self._pictures_set = {}, batch
        try:
            box, size = _view(self.service, layers, frame)
        except Exception:  # noqa: BLE001 - the thumbnails then say "Preview unavailable"
            box = size = None
        out = {}
        if box is None:
            return out
        review = _review_of(self.service)
        for j in wanted:
            key = (id(review), id(layers[j]), box, size)
            if key not in self._pictures:
                try:
                    self._pictures[key] = _picture(self.service, layers[j], box, size)
                except Exception:  # noqa: BLE001
                    self._pictures[key] = None
            out[j] = self._pictures[key]
        return out

    def _more_state(self, disabled, blocked=""):
        """+ More: the same settings again, or after an Automatic removal a menu of methods with a reason when off."""
        bar = self.card.bar
        if _automatic_removal(self.card):
            from . import canvas_dropdown

            text = "+ More ▾"
            if self.service.busy():
                why = WAIT_JOB
            elif disabled:
                why = WAIT_EDITOR  # a switch to another result is still under way
            elif not canvas_dropdown.repair_methods(bar, self.service.layers):
                why = canvas_dropdown.NO_OTHER_METHOD
            else:
                why = "" if self.can_append() else MORE_CHECK
            on = not why
        elif self.generated:
            text, why, on = "+ More ▾", "", not disabled
        else:
            text, why = "+ More", ""
            on = not (disabled or not self.can_append() or bar.go.disabled)
            more = getattr(self.service, "expand_more", None)
            if not on and not disabled and getattr(getattr(self.card, "ws", None), "mode", "") == "expand" \
                    and callable(more):
                why = more()   # an Expand that cannot make more says why on the dark + More
        if blocked and not self.service.busy():
            # The picture changed after these results, or another picture is in front: say why on a dark + More.
            on, why = False, blocked
        if self.more.cget("text") != text:
            self.more.configure(text=text)
        cw.enable(self.more, on, why, getattr(self.card.ws, "notice", None))


def results(card):
    card.results = made = _Results(card)
    result_keys.bind(card)
    return made.refresh


def bring_back(ws):
    """Bring back on the line under a tool (canvas_say): the results the last Discard or Keep took out go into their
    picture again (Service.bring_back), and their results card opens as it was. The line goes once they are back; a
    refusal says why and leaves it, so the artist can try again."""
    service = ws.bar.service
    reason = cw.blocked(service, pending=getattr(ws, "pending", False))
    if reason:
        ws.notice(reason)
        return

    def done(error):
        if error:
            ws.notice(error)
        else:
            dismiss = getattr(ws, "dismiss", None)
            dismiss() if callable(dismiss) else ws.sync()

    def run():
        try:
            service.bring_back()
        except Exception as exc:  # noqa: BLE001 - said on a notice, the line stays for another try
            ws.bar.call_soon(done, str(exc))
        else:
            ws.bar.call_soon(done, "")

    threading.Thread(target=run, name="Roodini bring back", daemon=True).start()
