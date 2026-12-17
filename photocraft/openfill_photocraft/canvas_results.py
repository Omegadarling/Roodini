# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Progress, review and side-by-side previews for the movable Canvas bar."""

from __future__ import annotations

import io
import json
import threading
import time
import tkinter as tk
import uuid

from PIL import Image

from . import canvas_say, engine_link, sharpness, spot, ui
from . import canvas_widgets as cw
from .bar import rounded
from .tips import WAIT_EDITOR, WAIT_JOB

MORE_CHECK = "Review the method and selection before adding more results."


def _automatic_removal(card):
    """Whether these are the repairs of an Automatic removal. Automatic cannot run again over them, so + More offers one
    repair with a method the artist picks (canvas_dropdown.more_methods), and Automatic stays the Remove method."""
    from .removal_advice import AUTO

    return getattr(getattr(card, "ws", None), "mode", "") == "remove" and getattr(card.bar, "remove_scene", "") == AUTO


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
    return link if link is not None and link.state() == engine_link.NOT_ANSWERING else None


def progress(card):
    """Use the worker's actual elapsed time and draft frames, including partial repairs."""
    service = card.bar.service
    width = max(290, min(562, card.ws.width - 62))
    head = cw.frame(card.body, padx=12, pady=(12, 8))
    cw.label(head, "⠿", color=cw.DIM)
    title = cw.label(head, "", bold=True)
    elapsed = cw.label(head, "", color=cw.DIM, side="right")
    model = cw.label(card.body, "", color=cw.DIM, side="top")
    model.configure(wraplength=width - 4, justify="left")
    model.pack_forget()
    track = tk.Canvas(card.body, width=width, height=4, bd=0, bg=cw.LINE, highlightthickness=0)
    track.pack(padx=16, fill="x")
    bar = track.create_rectangle(0, 0, 0, 4, fill=cw.MINT, width=0)
    actions = cw.frame(card.body, padx=10, pady=(4, 7))
    preview = cw.button(actions, "Preview", lambda: _show_preview(card), tone="flat", enabled=False)
    preview.configure(fg=cw.MINT)
    cancel = cw.button(actions, "■   Cancel", service.cancel, tone="flat", side="right")
    percent = cw.label(actions, "", color=cw.DIM, side="right")

    def refresh():
        st = service.state.snapshot()
        if st["state"] != "running":
            _busy(cancel, True)
            return
        fraction = min(1.0, max(0.0, st["fraction"]))
        minutes, seconds = divmod(int(st["elapsed"]), 60)
        with service.state.lock:
            ready = bool(service.state.preview)
            stopping = bool(getattr(service.state, "cancel_requested", False))
            repair = getattr(service.state, "candidate_at", None) is not None
            # Automatic Edit may run several passes with the same model.
            # This is the planned candidate count, not a count of unique models.
            candidates = service.state.stage[1] if getattr(service.state, "stage_word", "") == "Edit" else 0
        message = st["text"] or st["title"] or "Working…"
        transfer = st.get("transfer")
        if stopping:
            message = "Stopping…"
        if st.get("committing") and not transfer:
            message = "Adding result to PhotoCraft…"
        # The job's computer has gone quiet: say so, and how long OpenFill has waited. The job keeps waiting for a
        # result that may still come (a time-out is not a stop) until its own limit, or until Stop waiting.
        quiet = None if stopping or st.get("committing") else _quiet_computer(service)
        if quiet is not None:
            minutes_quiet, seconds_quiet = divmod(int(quiet.quiet()), 60)
            message = f"{quiet.label} is not answering"
        title.configure(text=ui.ellipsize(message, card.bar.fonts.bold, width - 87))
        ui.tip(title, "\n".join([message, *st.get("notices", [])]))
        detail = st.get("model") or ""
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
                model.pack(before=track, padx=16, pady=(0, 6), fill="x")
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
        _busy(cancel, stopping or st.get("committing") or st.get("ready"))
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
    width = max(290, min(562, card.ws.width - 62))
    head = cw.frame(card.body, padx=12, pady=(12, 4))
    cw.label(head, "⠿", color=cw.DIM)
    question = cw.label(head, "", bold=True)
    question.configure(wraplength=width - 40, justify="left")
    where = cw.label(card.body, "", color=cw.DIM, side="top")
    where.configure(wraplength=width - 4, justify="left")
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
                where.pack(before=actions, padx=16, pady=(0, 4), fill="x")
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
                buttons[choice].pack(side="left" if choice == "discard" else "right", padx=3)
    refresh()
    return refresh


# Compare and Hold show the changed area from memory (spot.Review): no tab opens in PhotoCraft.
NO_ORIGINAL = "OpenFill has no copy of the original for these results."
LOADING = "Loading…"
COMPARE_TIP = "See the changed area before and after, side by side."
HOLD_TIP = "Hold to see the changed area as it was before."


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
        width = max(240, min(564, ws.width - 74))
        height = max(120, min(285, ws.height - 230))
    else:
        width = max(240, min(max(564, min(1400, ws.width // 3)), ws.width - 74))
        height = max(120, min(640, round(0.42 * ws.height), ws.height - 330))
    size = (width // 2 - 6 if split else width, height)
    surface = tk.Canvas(card.body, width=width, height=height, bg=cw.FIELD, bd=0, highlightthickness=0)
    surface.pack(padx=12, pady=8)
    status = cw.label(cw.frame(card.body, padx=10, pady=(0, 10)), "", color=cw.DIM, small=True)
    frames = []
    previous = None
    working = False
    closed = False
    kept = {}  # the last pictures made: "original", "result", "caption", "holding", "full", "n"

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
                surface.create_text(x, height / 2, width=width / columns - 12, justify="center",
                                    text=item, fill=cw.DIM, font=card.bar.fonts.small)
        status.configure(text=ui.ellipsize(caption, card.bar.fonts.small, width - 8))
        ui.tip(status, caption)

    def show():
        """Paint the kept pictures; while Hold is pressed with Compare open, the right one is the original too."""
        holding = bool(getattr(ws, "_hold_original", False)) and split
        kept["holding"] = holding
        original, result, n = kept.get("original"), kept.get("result"), kept.get("n", 1)
        left = original if original is not None else NO_ORIGINAL
        if not split:
            paint([left], "Release to return to your result")
        elif holding and original is not None:
            paint([original, original], f"Original  /  Original · release to see Result {n}")
        else:
            caption = f"Original  /  Result {n}" + (" · shown at full size" if kept.get("full") else "")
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
                            "full": bool(review is not None and review.full_size(box, out))}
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
                                 name="OpenFill comparison").start()
            elif not working and kept and kept.get("holding") != (bool(getattr(ws, "_hold_original", False))
                                                                  and split):
                show()  # Hold pressed or let go with Compare open: the right picture flips at once

    card.cleanup = cleanup
    refresh()
    return refresh


def _filed_as(method):
    """The method a rating is filed under. Round 1 added who was paid to the card's title ("Made by fal.ai · paid");
    ratings keep the earlier names ("fal.ai cloud"), so ratings from before and after group together."""
    if method.startswith("Made by ") and method.endswith(" · paid"):
        return method[len("Made by "):-len(" · paid")] + " cloud"
    return method[:-len(" · paid")] if method.endswith(" · paid") else method


class _Review:
    """One small local file per batch with feedback. No prompts, paths or pixels."""
    def __init__(self, profile, batch, mode):
        self.path = profile / "canvas-reviews" / f"{uuid.uuid4().hex}.json"
        self.batch = batch
        self.mode = mode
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
            temp = self.path.with_suffix(".tmp")
            temp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            temp.replace(self.path)
        else:
            self.path.unlink(missing_ok=True)
        self.dirty = False


def _review(card, st):
    group = getattr(card.ws, "_review_group", None)
    if group is None or group.batch != st["variationSet"]:
        group = card.ws._review_group = _Review(card.bar.profile, st["variationSet"], card.ws.mode)
    return group


def _thumb(parent, layer, index, width, chosen, command, picture=None, height=83):
    """One result's thumbnail: ``picture`` (the changed area with this result, spot.Review) centred in its frame, with
    bars where its shape differs; its number, ring and keys."""
    cv = tk.Canvas(parent, width=width, height=height, bg=cw.BG, bd=0, highlightthickness=0,
                   takefocus=1, cursor="hand2")
    cv.pack(side="left", padx=1)
    if isinstance(picture, Image.Image):
        cv.thumbnail = ui.photo(rounded(picture.convert("RGB"), 5, cw.BG))
        cv.create_image(width / 2, height / 2, image=cv.thumbnail)
    else:
        cv.create_text(width / 2, height / 2 + 3, text="Preview\nunavailable", font=ui.fonts(cv).small, fill=cw.DIM)
    cv.create_rectangle(7, 7, 28, 27, fill=cw.MINT if chosen else cw.BG, width=0)
    cv.create_text(18, 17, text=str(index + 1), font=ui.fonts(cv).bold, fill=cw.DARK if chosen else cw.TEXT)
    label = getattr(layer, "label", "")
    shown = sharpness.figure(getattr(layer, "drawn", None))
    if shown:
        # How much of the picture's resolution it was drawn at, in the corner over the picture, on the card's own
        # dark colour so it reads on a bright thumbnail too.
        figure = cv.create_text(width - 8, height - 8, text=shown, anchor="se", font=ui.fonts(cv).small,
                                fill=cw.TEXT, tags="drawn")
        left, top, right, bottom = cv.bbox(figure)
        cv.tag_lower(cv.create_rectangle(left - 3, top - 1, right + 3, bottom + 1, fill=cw.BG, width=0, tags="drawn"),
                     figure)
    cv.create_rectangle(1, 1, width - 1, height - 1, width=2, outline=cw.MINT if chosen else cw.BG, tags="ring")
    cv.bind("<Button-1>", lambda _: command(index))
    cv.bind("<Return>", lambda _: command(index))
    cv.bind("<space>", lambda _: command(index))
    if not chosen:
        cv.bind("<FocusIn>", lambda _: cv.itemconfigure("ring", outline=cw.TEXT))
        cv.bind("<FocusOut>", lambda _: cv.itemconfigure("ring", outline=cw.BG))
    ui.tip(cv, sharpness.THUMB_TIP.format(label or f"Result {index + 1}", shown) if shown
           else label or f"Show result {index + 1}")


class _Results:
    def __init__(self, card):
        self.card, self.service = card, card.bar.service
        self.pending = self.closed = self.loading = False
        self.current = self.thumbs_key = self.timer = None
        self.page = self.rating = 0
        self.method = ""
        self.narrow = card.ws.width < 900
        self.small = card.ws.width < 560
        self.wide = card.ws.width >= 1800  # larger thumbnails on large screens
        self.in_compare = False  # Hold was pressed with Compare open: its right picture flips instead
        self._pictures, self._pictures_set = {}, None  # thumbnails made for this batch, by (review, layer, box, size)
        self.note = tk.StringVar(master=card.body)
        self.stars = []
        # The line under the results (canvas_say.Line): a Keep, Discard or switch that failed while the card stays,
        # else the batch's notes, the most important first. ``notes``: every note of this batch, across + More runs.
        self.problem = ""
        self.notes, self.notes_batch, self.notes_closed = [], None, False
        self._build()
        self.note.trace_add("write", self.changed)
        card.cleanup = self.cleanup
        self.refresh()

    def _build(self):
        body = self.card.body
        top = cw.frame(body, padx=10, pady=(6, 3))
        cw.label(top, "⠿", color=cw.DIM)
        self.position = cw.label(top, "", color=cw.MINT, bold=True)
        self.title = cw.label(top, "", bold=True, padx=8)
        self.pin = cw.symbol_button(top, "◇", self.toggle_pin, tone="flat", side="right")
        ui.tip(self.pin, "Pin these controls here or return them to their default position.")
        if self.small:
            top = cw.frame(body, padx=10)
        hold = cw.button(top, "Hold for original", lambda: None, tone="flat")
        hold.bind("<ButtonPress-1>", self.hold)
        hold.bind("<ButtonRelease-1>", self.release)
        hold.bind("<KeyPress-space>", self.hold)
        hold.bind("<KeyRelease-space>", self.release)
        hold.bind("<Unmap>", self.release)
        ui.tip(hold, HOLD_TIP)
        compare_button = cw.button(top, "Compare", lambda: _show_preview(self.card), tone="flat")
        ui.tip(compare_button, COMPARE_TIP)
        line = cw.frame(body, padx=11, pady=(0, 9))
        side = "top" if self.narrow else "left"
        self.strip = cw.frame(line, side=side, fill=None, padx=2)
        if not self.narrow:
            tk.Frame(line, bg=cw.LINE, width=1).pack(side="left", fill="y", padx=9, pady=3)
        controls = cw.frame(line, side=side, expand=True)
        feedback = cw.frame(controls, pady=4)
        cw.label(feedback, "Rate", color=cw.DIM)
        for i in range(1, 6):
            star = cw.symbol_button(feedback, "☆", lambda n=i: self.rate(n), tone="flat", padx=0)
            star.configure(font=(self.card.bar.fonts.family, -19))
            ui.tip(star, f"{i} of 5. Click again to clear.")
            self.stars.append(star)
        if self.small:
            feedback = cw.frame(controls, pady=3)
        self.saved = cw.label(feedback, "Note", color=cw.DIM, small=True, padx=(8, 2))
        entry = cw.entry(feedback, self.note, width=17, placeholder="Optional comment", fill="x", expand=True)
        ui.tip(entry, "Optional notes for this result. Saved on this computer alongside its rating.")
        entry.bind("<Return>", lambda _: self.save() and "break")
        entry.bind("<FocusOut>", lambda _: self.save())
        buttons = cw.frame(controls, pady=3)
        self.actions = [hold, compare_button]

        def add(text, fn, tip, tone=""):
            b = cw.button(buttons, text, fn, tone=tone, fill="x", expand=True)
            if self.small:
                b.configure(padx=5)
            ui.tip(b, tip)
            self.actions.append(b)
            return b

        add("Discard", lambda: self.act("none"), "Discard all results from this batch.")
        self.more = add("+ More ▾" if _automatic_removal(self.card) else "+ More", lambda: self.act("more"),
                        self._more_tip)
        add("Keep all", lambda: self.act("all"), "Keep every result. Only the selected one stays visible.")
        caption = {"fill": "Keep edit", "remove": "Keep repair"}.get(self.card.ws.mode, "Keep")
        # With several results the button names the one it keeps (refresh): "Keep only 2".
        self.keep_text = "Keep" if self.small else caption
        self.keep_button = add(self.keep_text, lambda: self.act("selected"), "Keep only this result.", "go")
        width = 300 if self.small else min(620, max(300, self.card.ws.width - 140))
        self.line = canvas_say.Line(body, self.card.ws, local={"again": lambda: self.act("more")}, panels=False,
                                    pack={"fill": "x", "padx": 12, "pady": (0, 8)}, wrap=width,
                                    on_close=self.close_line)

    def _more_tip(self, _event=None):
        """+ More runs the current controls again: with a cloud model picked by hand, that is another paid request.
        It exists for Edit and Remove only, which send the whole picture (canvas_cloud.paid_line)."""
        from . import canvas_cloud

        if _automatic_removal(self.card):
            return "Add one repair with a method you choose."
        text = "Make more results with the same settings."
        model = getattr(self.card.bar, "_model", lambda: "")()
        if canvas_cloud.manual(model):
            text += f" This uses {canvas_cloud.provider_name(model)} (paid) again and sends the whole picture."
        return text

    def toggle_pin(self):
        ws = self.card.ws
        if "results" in ws.pins:
            ws.reset("results")
        elif self.card.point:
            ws.pin(self.card)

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
        if self.current is None or not self.book.dirty:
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
        if self.loading or self.current is None:
            return
        self.book.set(self.current[1] + 1, _filed_as(self.method), self.rating, self.note.get())
        if self.timer is not None:
            self.card.body.after_cancel(self.timer)
        self.timer = self.card.body.after(450, self.save)

    def rate(self, number):
        if self.current is not None:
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
        self.pending = True
        self.problem = ""  # a new try: the last one's problem goes
        self.refresh()
        batch = self.current

        def done(error, note=""):
            self.pending = False
            ws = self.card.ws
            if note:
                # The result a Keep kept when it was not the one this card showed, or that it is hidden. The Keep
                # usually closes this card first, so the note goes on the tool's card line, where it stays.
                tell = getattr(ws, "tell", None)
                tell(note) if callable(tell) else ws.notice(note)
            if not self.closed:
                if error:
                    self.problem = error  # on the card's own line, while the card stays
                    self.refresh_line()
                ws.sync()
            elif error:
                ws.notice(error)

        def run():
            note = ""
            try:
                st = self.service.state.snapshot()
                if (st["variationSet"], st["shown"]) != batch:
                    raise RuntimeError("Your result changed. Check it before trying again.")
                if isinstance(action, int):
                    self.service.show_variation(action)
                else:
                    note = self.service.keep(action)
            except Exception as exc:  # noqa: BLE001 - communicate a failed editor operation to the artist
                self.card.bar.call_soon(done, str(exc))
            else:
                self.card.bar.call_soon(done, "", note if isinstance(note, str) else "")

        threading.Thread(target=run, name="OpenFill review", daemon=True).start()

    def can_append(self):
        mode = self.card.ws.mode
        return (mode in ("fill", "remove") and self.card.bar.tab.get() == mode
                and getattr(self.service, "_choice_kind", "") == "fill")

    def turn(self, direction):
        self.page += direction
        self.refresh()

    def refresh(self):
        if self.closed:
            return
        marker = "◆" if "results" in getattr(self.card.ws, "pins", {}) else "◇"
        if self.pin.cget("text") != marker:
            self.pin.configure(text=marker)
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
            self.book = _review(self.card, st)
            item = self.book.items.get(i + 1, {})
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
                width, height = (140 if n > limit else 156), 108
            else:
                width, height = (100 if n > limit else 115), 83
            pictures = self._thumbnails(layers, st["variationSet"], (width - 10, height - 10), range(start, end))
            if n > limit:
                prev = cw.symbol_button(self.strip, "‹", lambda: self.turn(-1), enabled=self.page > 0, padx=0)
                ui.tip(prev, "Previous results")
            for j in range(start, end):
                _thumb(self.strip, layers[j], j, width, j == i, self.act, pictures.get(j), height)
            if n > limit:
                # Reserve empty thumbnail slots so paging never moves Keep or the arrows.
                gap = (start + limit - end) * (width + 2)
                nxt = cw.symbol_button(self.strip, "›", lambda: self.turn(1), enabled=end < n, padx=(gap, 0))
                ui.tip(nxt, "Next results")
            self.keep_button.configure(text=f"Keep only {i + 1}" if n > 1 else self.keep_text)
            # Hold and Compare move to their own line on the smallest cards.
            width = 220 if self.small else min(254, self.card.ws.width - 420)
            # A result drawn well below the picture's resolution says by how much ("Qwen · 58%"). Ratings keep the
            # plain method (self.method).
            drawn = getattr(layers[i], "drawn", None)
            shown = sharpness.figure(drawn)
            self.title.configure(text=sharpness.caption(self.method or f"Result {i + 1}", drawn), wraplength=width,
                                 justify="left")
            ui.tip(self.title, "\n".join([self.method, *([sharpness.DRAWN.format(shown)] if shown else [])]))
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
            item = canvas_say.told(notes[0][0], level=notes[0][1], more=notes[1:])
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
        if blocked and not self.service.busy():
            # The picture changed after these results, or another picture is in front: say why on a dark + More.
            on, why = False, blocked
        if self.more.cget("text") != text:
            self.more.configure(text=text)
        cw.enable(self.more, on, why, getattr(self.card.ws, "notice", None))


def results(card):
    return _Results(card).refresh
