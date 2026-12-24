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

from . import canvas_say, engine_link, guide_card, keep_order, names, sharpness, spot, ui
from . import canvas_widgets as cw
from .bar import rounded
from .canvas_strip import SHINES
from .howto import hint
from .scale import px, unpx
from .tips import WAIT_EDITOR, WAIT_JOB

MORE_CHECK = "Review the method and selection before adding more results."
# Generate's pictures on this card (round 3 #26): "Change this one" keeps the picture shown and opens Edit on it.
CHANGE = "Change this one"

# Stop and use this one (Service.use_finished): on the progress card while Automatic works on more candidates.
STOPPING_REST = "Stopping the other results…"


def use_label(n):
    return "Stop and use this one" if n == 1 else f"Stop and use these {n}"


def cancel_tip(n):
    return (f"Stops the job. The {n} finished {'result is' if n == 1 else 'results are'} not kept: "
            "Stop and use keeps them.")


# Discard sits alone at the left end of the results card, this far from + More (Keep and its neighbours at the right).
DISCARD_GAP = 48

EXPAND_MORE_TIP = "Draw the new area again: one Wide and one Close result where the computer offers both."
MORE_TIP_WHOLE = "Makes more to compare, with the same settings."  # results.more for a run that had no selection


def _automatic_removal(card):
    """Whether these are the repairs of an Automatic removal. Automatic cannot run again over them, so + More offers one
    repair with a method the artist picks (canvas_dropdown.more_methods), and Automatic stays the Remove method."""
    from .removal_advice import AUTO

    return getattr(getattr(card, "ws", None), "mode", "") == "remove" and getattr(card.bar, "remove_scene", "") == AUTO


def _generated(service):
    """Whether the waiting results are Generate's pictures: no original to hold or compare, no + More."""
    from . import generate

    return getattr(service, "_choice_kind", "") == generate.KIND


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


def progress(card):
    """Use the worker's actual elapsed time and draft frames, including partial repairs."""
    service = card.bar.service
    width = max(px(290), min(px(562), card.ws.width - px(62)))
    head = cw.frame(card.body, padx=12, pady=(12, 8))
    cw.label(head, "⠿", color=cw.DIM)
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
        except RuntimeError as err:
            card.ws.notice(str(err))
        refresh()

    cancel = cw.button(actions, "■   Cancel", service.cancel, tone="flat", side="right")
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
        if use.cget("text") != use_label(n):
            use.configure(text=use_label(n))
        if not use.winfo_manager():
            use.pack(side="left", padx=px(3), after=preview)

    def refresh():
        st = service.state.snapshot()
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
        detail = names.result(st.get("model") or "")  # the patch without AI by its name, not "Local background repair"
        if candidates > 1 and not (stopping or transfer or st.get("committing")):
            detail = f"Automatic · {candidates} results to compare" + (f"  |  {detail}" if detail else "")
        if quiet is not None:
            unchanged = "Nothing has changed in PhotoCraft." if st.get("kind") == "generate" else (
                "Your picture is unchanged.")
            detail = f"Waiting · {minutes_quiet}:{seconds_quiet:02d}. {unchanged}"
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
                track.coords(bar, 0, 0, fraction * length, 4)
            else:
                offset = length * 0.75 * abs(st["elapsed"] % 2 - 1)
                track.coords(bar, offset, 0, offset + length * 0.25, 4)
        else:
            percent.configure(text=f"{fraction:.0%}")
            track.coords(bar, 0, 0, fraction * length, 4)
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
    cw.label(head, "⠿", color=cw.DIM)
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
    refresh()
    return refresh


# Compare and Hold show the changed area from memory (spot.Review): no tab opens in PhotoCraft.
NO_ORIGINAL = "Roodini has no copy of the original for these results."
# In "This layer and what is below it" the job reads the picture without the layers above the chosen one, so before and
# after are shown without them too (spot.Review.above).
WITHOUT_ABOVE = " · without the layers above {name}"
LOADING = "Loading…"


def _review_of(service):
    """The waiting batch's spot.Review, or None (a Mock service or a batch whose original was not kept)."""
    review = getattr(service, "review", None)
    return review if isinstance(review, spot.Review) else None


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


def compare(card):
    """Live progress preview, a held original, or the current result beside its source, both from memory."""
    ws, service = card.ws, card.bar.service
    running = service.state.snapshot()["state"] == "running"
    held = not running and getattr(ws, "_hold_original", False)
    split = not running and not held
    cw.header(card, "Live preview" if running else "Original" if held else "Compare")
    if running:
        width = max(px(240), min(px(564), ws.width - px(74)))
        height = max(px(120), min(px(285), ws.height - px(230)))
    else:
        width = max(px(240), min(max(px(564), min(px(1400), ws.width // 3)), ws.width - px(74)))
        height = max(px(120), min(px(640), round(0.42 * ws.height), ws.height - px(330)))
    size = (width // 2 - px(6) if split else width, height)
    surface = tk.Canvas(card.body, width=width, height=height, bg=cw.FIELD, bd=0, highlightthickness=0)
    surface.pack(padx=px(12), pady=px(8))
    status = cw.label(cw.frame(card.body, padx=10, pady=(0, 10)), "", color=cw.DIM, small=True)
    frames = []
    previous = None
    working = False
    closed = False
    kept = {}  # the last pictures made: "original", "result", "caption", "holding", "full", "above", "n"

    def cleanup():
        nonlocal closed
        closed = True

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
        status.configure(text=ui.ellipsize(caption, card.bar.fonts.small, width - px(8)))
        ui.tip(status, caption)

    def show():
        """Paint the kept pictures; while Hold is pressed with Compare open, the right one is the original too."""
        holding = bool(getattr(ws, "_hold_original", False)) and split
        kept["holding"] = holding
        original, result, n = kept.get("original"), kept.get("result"), kept.get("n", 1)
        left = original if original is not None else NO_ORIGINAL
        without = WITHOUT_ABOVE.format(name=kept["above"]) if kept.get("above") else ""
        if not split:
            paint([left], "Release to return to your result" + without)
        elif holding and original is not None:
            paint([original, original], f"Original  /  Original · release to see Result {n}" + without)
        else:
            caption = f"Original  /  Result {n}" + (" · shown at full size" if kept.get("full") else "") + without
            paint([left, result if result is not None else ""], caption)

    def rendered(key, pictures):
        nonlocal working
        working = False
        if not closed and previous == key and surface.winfo_exists():
            if pictures is None:
                paint([NO_ORIGINAL], "")
                return
            kept.update(pictures)
            show()

    def fetch(key, layers):
        pictures = None
        try:
            i = key[1]
            layer = layers[i] if 0 <= i < len(layers) else None
            box, out = _view(service, layers, size)
            if box is not None:
                original = _picture(service, None, box, out)
                result = _picture(service, layer, box, out) if split and layer is not None else None
                review = _review_of(service)
                pictures = {"original": original, "result": result, "n": i + 1,
                            "full": bool(review is not None and review.full_size(box, out)),
                            "above": review.above if review is not None else ""}
        except Exception:  # noqa: BLE001 - a picture that cannot be made shows the words instead
            pictures = None
        if not closed:
            card.bar.call_soon(rendered, key, pictures)

    def refresh():
        nonlocal previous, working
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
            key = st["variationSet"], st["shown"], id(_review_of(service))
            if previous != key and not working:
                previous, working = key, True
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
            record = {"time": round(time.time()), "operation": self.mode, "results": self.items}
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
    if shown:
        # How much of the picture's resolution it was drawn at, in the corner over the picture, on the card's own
        # dark colour so it reads on a bright thumbnail too.
        figure = cv.create_text(width - px(8), height - px(8), text=shown, anchor="se", font=ui.fonts(cv).small,
                                fill=cw.TEXT, tags="drawn")
        left, top, right, bottom = cv.bbox(figure)
        cv.tag_lower(cv.create_rectangle(left - 3, top - 1, right + 3, bottom + 1, fill=cw.BG, width=0, tags="drawn"),
                     figure)
    cv.create_rectangle(1, 1, width - 1, height - 1, width=px(2), outline=cw.MINT if chosen else cw.BG, tags="ring")
    cv.bind("<Button-1>", lambda _: command(index))
    cv.bind("<Return>", lambda _: command(index))
    cv.bind("<space>", lambda _: command(index))
    if not chosen:
        cv.bind("<FocusIn>", lambda _: cv.itemconfigure("ring", outline=cw.TEXT))
        cv.bind("<FocusOut>", lambda _: cv.itemconfigure("ring", outline=cw.BG))
    # Its method first, which the card shows for the chosen result only, and what it was drawn at.
    about = hint("results.show")
    ui.tip(cv, about.but("\n".join(text for text in (
        sharpness.THUMB_TIP.format(label or f"Result {index + 1}", shown) if shown else label, about) if text)))


class _Results:
    def __init__(self, card):
        self.card, self.service = card, card.bar.service
        self.pending = self.closed = self.loading = False
        self.current = self.thumbs_key = self.timer = None
        self.page = self.rating = 0
        self.method = ""
        self.narrow = card.ws.width < px(900)
        self.small = card.ws.width < px(560)
        self.wide = card.ws.width >= px(1800)  # larger thumbnails on large screens
        self.in_compare = False  # Hold was pressed with Compare open: its right picture flips instead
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
        cw.label(top, "⠿", color=cw.DIM)
        self.position = cw.label(top, "", color=cw.MINT, bold=True)
        self.title = cw.label(top, "", bold=True, padx=8)
        # To keep the card where it is: its right-click menu (Workspace.keep_choice), no longer a diamond here.
        self.generated = _generated(self.service)
        self.actions = []
        if not self.generated:  # a generated picture has no original to hold or compare it with
            if self.small:
                top = cw.frame(body, padx=10)
            hold = cw.button(top, "Hold for original", lambda: None, tone="flat")
            hold.bind("<ButtonPress-1>", self.hold)
            hold.bind("<ButtonRelease-1>", self.release)
            hold.bind("<KeyPress-space>", self.hold)
            hold.bind("<KeyRelease-space>", self.release)
            hold.bind("<Unmap>", self.release)
            ui.tip(hold, hint("results.hold"))
            compare_button = cw.button(top, "Compare", lambda: _show_preview(self.card), tone="flat")
            ui.tip(compare_button, hint("results.compare"))
            self.actions = [hold, compare_button]
        line = cw.frame(body, padx=11, pady=(0, 3))
        side = "top" if self.narrow else "left"
        self.strip = cw.frame(line, side=side, fill=None, padx=2)
        if not self.narrow:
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
        self.more = self.change = None
        if not self.generated:  # Generate runs again from its own card, after Keep or Discard
            self.more = add("+ More ▾" if _automatic_removal(self.card) else "+ More", lambda: self.act("more"),
                            self._more_tip)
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
        width = px(300) if self.small else min(px(620), max(px(300), self.card.ws.width - px(140)))
        self.line = canvas_say.Line(body, self.card.ws, local={"again": lambda: self.act("more")}, panels=False,
                                    pack={"fill": "x", "padx": 12, "pady": (0, 8)}, wrap=width,
                                    on_close=self.close_line)

    def _more_tip(self, _event=None):
        """+ More runs the current controls again: with a cloud model picked by hand, that is another paid request.
        It exists for Edit and Remove only, which send the whole picture (canvas_cloud.paid_line)."""
        from . import canvas_cloud

        if _automatic_removal(self.card):
            return hint("results.method")
        about = hint("results.more")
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

    def hold(self, _event):
        ws = self.card.ws
        if self._ready() and not getattr(ws, "_hold_original", False):
            # With Compare open its right picture turns to the original at once; else a card shows the original.
            self.in_compare = bool(getattr(ws, "side", None) and getattr(ws, "side_key", None) == "compare")
            ws._hold_original = True
            if self.in_compare:
                self._refresh_side()
            else:
                _show_preview(self.card)
        return "break"

    def release(self, _event):
        ws = self.card.ws
        if getattr(ws, "_hold_original", False):
            ws._hold_original = False
            if not self.closed:
                if self.in_compare:
                    self._refresh_side()
                else:
                    ws.panel(None)
        return "break"

    def _refresh_side(self):
        refresh = getattr(getattr(self.card.ws, "side", None), "refresh", None)
        if callable(refresh):
            refresh()

    def cleanup(self):
        self.closed = True
        self.card.ws._hold_original = False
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

    def _ready(self):
        st = self.service.state.snapshot()
        return (not self.closed and not self.pending and not self.service.busy() and st["state"] != "running"
                and bool(st["variations"]) and self.current == (st["variationSet"], st["shown"]))

    def act(self, action):
        # Wait for the editor to confirm a thumbnail switch before allowing Keep.
        if not self._ready() or not self.save():
            return
        if action == "more":
            ws = self.card.ws
            if _automatic_removal(self.card):
                from . import canvas_dropdown

                if self.can_append():
                    canvas_dropdown.more_methods(ws, self.more)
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

        def done(error, note="", aside=""):
            self.pending = False
            ws = self.card.ws
            tell = getattr(ws, "tell", None)
            if aside and callable(tell):
                # The results this Discard or Keep took out can come back until the next run: the line under the
                # tool says so, with Bring back (canvas_say, Service.bring_back), after the Keep's own note.
                tell(" ".join(text for text in (note, aside) if text), actions=("bring",))
            elif note:
                # The result a Keep kept when it was not the one this card showed, or that it is hidden. The Keep
                # usually closes this card first, so the note goes on the tool's card line, where it stays.
                tell(note) if callable(tell) else ws.notice(note)
            if not self.closed:
                if error:
                    self.problem = error  # on the card's own line, while the card stays
                    self.refresh_line()
                ws.sync()
            elif error:
                ws.notice(error)

        def run():
            note = aside = ""
            try:
                st = self.service.state.snapshot()
                if (st["variationSet"], st["shown"]) != batch:
                    raise RuntimeError("Your result changed. Check it before trying again.")
                if isinstance(action, int):
                    self.service.show_variation(action)
                else:
                    note = self.service.keep(action)
                    words = getattr(self.service, "aside_words", None) if action in ("none", "selected") else None
                    aside = words() if callable(words) else ""
            except Exception as exc:  # noqa: BLE001 - communicate a failed editor operation to the artist
                self.card.bar.call_soon(done, str(exc))
            else:
                self.card.bar.call_soon(done, "", note if isinstance(note, str) else "",
                                        aside if isinstance(aside, str) else "")

        threading.Thread(target=run, name="Roodini review", daemon=True).start()

    def _change(self):
        """Change this one: Keep the picture shown, select all of its picture, and open Edit there (round 3 #26)."""
        self.pending = True
        self.problem = ""
        self.refresh()

        def done(error, note="", selected=False):
            self.pending = False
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

            open_tool = getattr(ws, "open_tool", None)
            if callable(open_tool):
                open_tool("fill")
            text = note or ("" if selected else CHANGE_SELECT)
            if text:
                tell = getattr(ws, "tell", None)
                tell(text) if callable(tell) else ws.notice(text)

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

    def turn(self, direction):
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
        limit = 2 if self.small else 3
        if self.current != key:
            self.save()
            self.current, self.page = key, i // limit
            self.method = getattr(layers[i], "label", "") or st.get("model", "")
            # Without Rate results nothing is filed: no book, no file in canvas-reviews.
            self.book = _review(self.card, st) if self.rating_on else None
            item = self.book.items.get(i + 1, {}) if self.book is not None else {}
            self.rating = item.get("rating", 0)
            self.loading = True
            self.note.set(item.get("note", ""))
            self.loading = False
            self._stars()
        self.page = max(0, min((n - 1) // limit, self.page))
        spot_key = tuple(st.get("spot") or ()) or None
        thumb_key = (key, n, self.page, spot_key, id(_review_of(self.service)), self.wide)
        if self.thumbs_key != thumb_key:
            self.thumbs_key = thumb_key
            for child in self.strip.winfo_children():
                child.destroy()
            start = self.page * limit
            end = min(start + limit, n)
            if self.wide:
                width, height = px((140 if n > limit else 156, 108))
            else:
                width, height = px((100 if n > limit else 115, 83))
            inner = width - px(10), height - px(10)
            pictures = self._thumbnails(layers, st["variationSet"], inner, range(start, end))
            if n > limit:
                prev = cw.symbol_button(self.strip, "‹", lambda: self.turn(-1), enabled=self.page > 0, padx=0)
                ui.tip(prev, hint("results.before"))
            for j in range(start, end):
                _thumb(self.strip, layers[j], j, width, j == i, self.act, pictures.get(j), height)
            if n > limit:
                # Reserve empty thumbnail slots so paging never moves Keep or the arrows.
                gap = (start + limit - end) * (width + 2 * px(1))
                nxt = cw.symbol_button(self.strip, "›", lambda: self.turn(1), enabled=end < n, padx=(unpx(gap), 0))
                ui.tip(nxt, hint("results.after"))
            self.keep_button.configure(text=f"Keep only {i + 1}" if n > 1 else self.keep_text)
            if (n > 1) != bool(self.all.winfo_manager()):  # with a single result it would be a second Keep
                if n > 1:
                    self.all.pack(**self.all_place, before=self.change or self.ring or self.keep_button)
                else:
                    self.all.pack_forget()
            # Hold and Compare move to their own line on the smallest cards.
            width = px(220) if self.small else min(px(254), self.card.ws.width - px(420))
            # A result drawn well below the picture's resolution says by how much ("Qwen · 58%"). Ratings keep the
            # plain method (self.method).
            drawn = getattr(layers[i], "drawn", None)
            shown = sharpness.figure(drawn)
            said = names.result(self.method)  # shown in the round 4 words; the rating files self.method as it is
            self.title.configure(text=sharpness.caption(said or f"Result {i + 1}", drawn), wraplength=width,
                                 justify="left")
            ui.tip(self.title, "\n".join([said, *([sharpness.DRAWN.format(shown)] if shown else [])]))
        # Where the results are when another picture is in front: "2 of 3 · in Lake.pcraft". Keep, Discard and the
        # thumbnails still work there, on that picture.
        where = st.get("reviewWhere") or ""
        position = f"{i + 1} of {n}" + (f" · in {where}" if where else "")
        if self.position.cget("text") != position:
            self.position.configure(text=position)
        disabled = not self._ready()
        for b in self.actions:
            if b is not self.more:
                _busy(b, disabled)
        if self.more is not None:
            self._more_state(disabled, st.get("moreBlocked") or "")
        self._gather(st)
        self.refresh_line(st)

    def _gather(self, st):
        """The batch's notes, across its + More runs, without repeats: each run starts its own (Service._start)."""
        batch = st.get("variationSet")
        if batch != self.notes_batch:
            self.notes_batch, self.notes, self.notes_closed = batch, [], False
        notes = st.get("notes") or [{"text": text, "level": "info"} for text in st.get("notices", ())]
        for text, level in canvas_say.ordered(notes):
            if all(text != seen for seen, _level in self.notes):
                self.notes.append((text, level))
                self.notes_closed = False

    def refresh_line(self, st=None):
        """A local problem first, then a failed + More (the tool's line), then the batch's notes."""
        if self.closed:
            return
        ws = self.card.ws
        failed = canvas_say.here(ws)
        if self.problem:
            item = canvas_say.told(self.problem, level="fail")
        elif failed is not None and failed.get("level") == "fail":
            item = failed
        elif self.notes and not self.notes_closed:
            notes = canvas_say.ordered(self.notes)
            item = canvas_say.told(notes[0][0], level=notes[0][1], more=notes[1:], actions=canvas_say.answers(notes[0][0]))
        else:
            item = None
        self.line.show(item)

    def close_line(self):
        if self.problem:
            self.problem = ""
        else:
            self.notes_closed = True
            dismiss = getattr(self.card.ws, "dismiss", None)
            if callable(dismiss) and getattr(self.card.ws, "told", None) is not None:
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
