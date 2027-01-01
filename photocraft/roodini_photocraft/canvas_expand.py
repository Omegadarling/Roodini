# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Movable outpainting controls. All handles use preview coordinates."""

from __future__ import annotations

import sys
import threading
import tkinter as tk

from PIL import Image, ImageDraw

from roodini import ui_expand as geometry

from . import canvas_cloud, canvas_dropdown, canvas_reach, canvas_say, canvas_start, names, sharpness, ui
from . import canvas_widgets as cw
from .expand_view import TK_CURSORS
from .howto import hint
from .pick_queue import only_picks
from .scale import px
from .selection_advice import picture_key
from .tips import NO_PICTURE

EDGES = ("Left", "Top", "Right", "Bottom")
ZERO = (0, 0, 0, 0)
# What was typed stays with its picture and canvas size, for this many pictures (``_Expand.refresh``).
REMEMBERED = 12
# A press on a handle that moves less than this many screen pixels before its release changes no field.
SLOP = 3
# How long the margins rest (ms) before the card works out what the new area will be drawn at (``_plan``).
PLAN_DELAY = 250
# The ready-made shapes (ui_expand.PRESETS), each with a word for whoever does not think in ratios.
SHAPES = (("16:9", "16:9   wide, for screens and slides"), ("3:2", "3:2   as most cameras"), ("4:3", "4:3   as most phones"),
          ("1:1", "1:1   square"), ("4:5", "4:5   tall, for posts"), ("9:16", "9:16   tall, for a phone's screen"),
          ("original", "As it is, a quarter larger"))
# Where the new room goes, and where that leaves the picture (ui_expand.ANCHORS). A side counts only along its own
# direction: a taller shape gets its room above and below also when the left was chosen. Kept for next time.
SIDES = (("both", "New room on both sides", "center"), ("left", "New room on the left", "right"),
         ("right", "New room on the right", "left"), ("top", "New room at the top", "bottom"),
         ("bottom", "New room at the bottom", "top"))
SIDE = "expandSide"
SMALLEST = 8  # px: a shared computer adds no less on a side
# How wide the line with both sizes and the shape is: "1536 × 1024   →   2144 × 1200 px · about 16:9". A Mac's letters are wider, and there
# it says only what comes out.
SIZE_CHARS = 34 if sys.platform == "darwin" else 40
KNOWN = ("16:9", "3:2", "4:3", "5:4", "1:1", "4:5", "3:4", "2:3", "9:16")
SHAPE = "Shape"
HAS_IT = "The photo has that shape already. For more room around it, choose “As it is, a quarter larger”."
TOO_LONG = "This picture would need more than {most} px on one side for that shape."


def _parse(strings):
    if len(strings) != 4 or any(not s.isascii() or not s.isdecimal() or len(s) > 4 for s in strings):
        return None
    margins = tuple(map(int, strings))
    return margins if max(margins) <= geometry.MAX_MARGIN else None


def _side(text):
    """One field on its own: its pixels, or None while it is blank or out of range."""
    margins = _parse([text, "0", "0", "0"])
    return None if margins is None else margins[0]


def _lenient(strings):
    """Each field on its own, a blank or out-of-range one as 0: for drawing and dragging. Expand checks every field."""
    return tuple(_side(s) or 0 for s in strings)


def _incomplete(strings):
    """The edges whose field is blank or out of range."""
    return [name for name, text in zip(EDGES, strings, strict=True) if _side(text) is None]


def _words(names):
    """"Top", "Left and Top", "Left, Top and Bottom"."""
    return " and ".join(names) if len(names) < 3 else ", ".join(names[:-1]) + " and " + names[-1]


def shape_of(width, height) -> str:
    """The name of a picture's shape: "16:9", "about 16:9" where it is that but for a hundredth, or ""."""
    near = ""
    for name in KNOWN:
        across, down = map(int, name.split(":"))
        off = abs(width * down - height * across)
        if off < 1.5 * max(across, down):  # within a pixel and a half, as no whole pixel comes nearer
            return name
        near = near or (f"about {name}" if off <= 0.01 * height * across else "")
    return near


def shape_margins(size, shape, side="both"):
    """The margins that give a picture of ``size`` the ``shape`` with its new room on ``side`` (SHAPES, SIDES). It only
    ever adds: nothing to a picture that has the shape already. None where a side would need more than a field takes."""
    anchor = next((anchor for name, _words, anchor in SIDES if name == side), "center")
    width, height = geometry.target_canvas(*size, geometry.preset_ratio(shape, *size))
    wider, higher = width - size[0], height - size[1]
    if shape != "original" and ((wider and higher) or max(wider, higher) < SMALLEST):
        width, height = size  # it has that shape, or but for a few pixels: ``target_canvas`` would make it larger all round
    margins = []
    for extra, place in zip((width - size[0], height - size[1]), geometry.ANCHORS[anchor], strict=True):
        before, after = geometry.split(extra, place)
        if 0 < before < SMALLEST:
            before, after = 0, extra
        margins.append((before, after))
    (left, right), (top, bottom) = margins
    return (left, top, right, bottom) if max(left, top, right, bottom) <= geometry.MAX_MARGIN else None


def _drag(view, current, handle, dx, dy):
    m = geometry.drag_margins(geometry.Margins(*current), handle, dx, dy, view.scale)
    # Only add pixels. A stroke across the original edge must never crop the picture.
    return tuple(max(0, n) for n in (m.left, m.top, m.right, m.bottom))


def _thumbnail(service, key, deliver):
    def job():
        try:
            service.selection_preview(key)
            source = service.selection.source
            if source is None or service.selection.key != key:
                raise ValueError("The document changed.")
            thumb = source.resize(thumb_size(source.size), Image.Resampling.LANCZOS)
        except Exception:  # noqa: BLE001 - geometry and input still work without a preview
            thumb = None
        deliver(thumb)

    threading.Thread(target=job, daemon=True, name="Roodini expand preview").start()


def _plan(model, size, margins, deliver):
    """What an Expand of a picture of ``size`` by ``margins`` draws the new area at with ``model``
    (sharpness.expand_scale), worked out off the UI thread: four deep sides take about half a second. ``deliver`` gets
    the share, or None."""
    def job():
        try:
            share = sharpness.expand_scale(size, margins, model)
        except Exception:  # noqa: BLE001 - the card works without the line
            share = None
        deliver(share)

    threading.Thread(target=job, daemon=True, name="Roodini expand plan").start()


BESIDE = 404  # design pixels: how wide the line after a Keep is beside the preview


def thumb_size(size):
    factor = min(1, 720 / size[0], 320 / size[1])
    return tuple(max(1, round(n * factor)) for n in size)


def build(card):
    panel = _Expand(card)
    card.cleanup = panel.close
    return panel.refresh


class _Expand:
    def __init__(self, card):
        from .canvas_tools import about_model, about_settings, scope_row

        self.card, self.ws, self.bar = card, card.ws, card.bar
        self.key, self.size, self.drag = None, None, None
        # The picture the fields are for (picture_key): a layer click, a stroke or a new selection in PhotoCraft keep
        # it, and with it what was typed. ``shown`` is the document key the preview was read at.
        self.picture = self.shown = None
        self.view = self.thumbnail = self.photo = self.checkers = None
        self.closed = self.resetting = self.loading = self.dragged = False
        # The new area's plan (``_plan_later``): what it was asked for (picture, size, margins, model) and its timer.
        self.plan_key = self.plan_timer = None
        self.values = [tk.StringVar(card.body, "0") for _ in EDGES]
        compact = self.ws.width < px(800)
        area = cw.frame(card.body, padx=11, pady=7)
        row = cw.frame(area)
        cw.label(row, "⠿", color=cw.DIM)
        cw.label(row, "Expand" if compact else "Expand canvas", bold=True)
        for text, act, look, about in (
                ("", lambda: self.ws.panel("advanced"), {"icon": "canvas-sliders"}, about_settings("expand")),
                ("Edit", lambda: self.ws.open_tool("fill"), {"icon": "back", "tone": "flat"}, hint("card.edit")),
                ("Reset", lambda: self.set_values(ZERO), {"tone": "flat"}, hint("expand.reset"))):
            ui.tip(cw.button(row, text, act, side="right", **look), about)
        self.shape = cw.button(row, SHAPE + " ▾" if compact else SHAPE + "   ▾", self.shapes, side="right" if compact else "left",
                               padx=1 if compact else (10, 3))
        ui.tip(self.shape, hint("expand.shape"))
        # What the last Expand left to say (canvas_say), under the title row until closed or the next run.
        self.said = canvas_say.Line(area, self.ws, local={"again": self.submit},
                                    pack={"fill": "x", "pady": (2, 4), "after": row})
        if compact:
            row = cw.frame(area)
        self.size_label = cw.label(row, "", color=cw.MINT, padx=5)
        self.size_label.configure(width=SIZE_CHARS)
        # No higher than leaves the card room under the tools' row (canvas_layout.STAND): the row stays where it is.
        self.area = self.whole_area = px((320, 98) if compact else (680, 104))
        middle = cw.frame(area) if not compact else area
        if not compact:  # as wide with the line after a Keep as without it: what stands under it stays where it is
            tk.Frame(middle, bg=cw.BG, bd=0, width=self.area[0], height=1).pack(side="bottom")
        self.canvas = c = tk.Canvas(middle, bg=cw.FIELD, width=self.area[0], height=self.area[1],
                                    bd=0, highlightthickness=0)
        c.pack(pady=px(4), side="top" if compact else "left")
        # The line after a Keep stays while one goes on (canvas_say.EVERY). Over the preview it would push the row onto the
        # photo; beside it there is room, which the preview seldom needs.
        self.beside = None if compact else canvas_say.Line(middle, self.ws, pack={"side": "right", "fill": "both", "expand": True},
                                                           wrap=px(BESIDE - 50))
        card.line = self.beside or self.said
        c.bind("<ButtonPress-1>", self.press)
        c.bind("<B1-Motion>", self.move)
        c.bind("<ButtonRelease-1>", self.release)
        c.bind("<Motion>", self.hover)
        ui.tip(c, hint("expand.canvas"))
        # Before a run whose new area will be drawn soft, in the cards' amber. Packed only then, so the card keeps its
        # height otherwise.
        self.soft_row = cw.frame(area, pady=(0, 2))
        self.soft = cw.label(self.soft_row, "", color=canvas_cloud.PAID, small=True)
        self.soft.configure(justify="left", wraplength=self.area[0])
        ui.tip(self.soft, hint("card.soft").but(sharpness.ENLARGED))  # not "select a smaller area": nothing is selected
        self.soft_row.pack_forget()
        # Which layers the Expand reads and where the new area goes (canvas_tools.scope_row), under the preview.
        self.scope = scope_row(area, self.bar, self.ws, c if compact else middle)
        row = cw.frame(area, pady=(0, 4))
        prompt_row = row
        # The first example that fits the box whole: the compact card's box takes the short one.
        prompt = card.field = cw.entry(row, self.ws.drafts["expand"], width=22, fill="x", expand=True,
                                       placeholder=("Optional: what should the new area show?",
                                                    "Optional: what goes there?"))
        prompt.bind("<Return>", self._enter)
        cw.prompt_tip(prompt, hint("words.expand"))
        self.model_row = cw.frame(area, pady=(0, 4))
        self.model = cw.button(self.model_row, "", lambda: canvas_dropdown.show(self.ws, self.model),
                               expand=True, fill="x", side="top" if compact else "left")
        ui.tip(self.model, lambda _event: about_model(self.bar))
        self.model_note = cw.label(self.model_row, "", small=True, color=cw.DIM, side="bottom" if compact else "right")
        # Where this computer has no model for Expand: why, and where to get one, as on the Edit and Generate cards
        # (live, round 4: the card said nothing). Packed only then.
        self.none_row = cw.frame(area, pady=(0, 4))
        self.none = cw.label(self.none_row, "", small=True, color=cw.DIM)
        self.none.configure(justify="left", wraplength=self.area[0])
        self.none_row.pack_forget()
        # The same where the setup of this computer can help, with its button (canvas_start.part_line).
        self.lacks = canvas_start.part_line(card, area, wrap=lambda: self.whole_area[0], pady=(0, 4), after=prompt_row)
        self.prompt_row = prompt_row
        card.numeric_fields = []
        for i, name in enumerate(EDGES):
            if not i or (compact and i == 2):
                row = cw.frame(area, pady=1)
            control = cw.frame(row, side="left", expand=True, fill="x")
            cw.label(control, name, color=cw.DIM, small=True)
            for amount in (-8, 8):
                if amount > 0:
                    field = cw.number(control, self.values[i], width=4, padx=1)
                    card.numeric_fields.append(field)
                    field.configure(justify="center")
                    field.bind("<Return>", self._enter)
                    field.bind("<Up>", lambda _, i=i: self.step(i, 8))
                    field.bind("<Down>", lambda _, i=i: self.step(i, -8))
                    ui.tip(field, hint("expand.field"))
                btn = cw.symbol_button(control, "+" if amount > 0 else "−",
                                       lambda i=i, a=amount: self.step(i, a), padx=0)
                ui.tip(btn, hint("expand.more" if amount > 0 else "expand.less", pixels=abs(amount)))
        if compact:
            row = prompt_row
        self.go = cw.button(row, "Expand", self.submit, icon="canvas-full", tone="go", expand=True, fill="x")
        ui.tip(self.go, hint("go.expand"))
        # A fixed seed or Avoid text that every Expand uses, with Reset (round 4 #30).
        self.chosen = canvas_reach.row(area, self.ws, "expand", self.bar)
        card.settings_line = self.chosen
        for variable in self.values:
            ui.follow(card.body, variable, self.changed)
        self.refresh()

    def close(self):
        self.closed = True
        self.thumbnail = self.photo = self.checkers = None
        if self.plan_timer is not None:
            try:
                self.canvas.after_cancel(self.plan_timer)
            except tk.TclError:
                pass
            self.plan_timer = None

    def margins(self):
        return _parse([v.get() for v in self.values])

    def set_values(self, margins):
        self.resetting = True
        try:
            for field, margin in zip(self.values, margins, strict=True):
                if field.get() != str(margin):  # a field that keeps its text keeps its cursor too
                    field.set(str(margin))
        finally:
            self.resetting = False
        self.changed()

    def shapes(self):
        """The menu of ready-made shapes, and of the side their new room goes on."""
        menu = tk.Menu(self.shape, tearoff=False, background=cw.BG, foreground=cw.TEXT, font=self.bar.fonts.body,
                       activebackground=cw.ACTIVE, activeforeground=cw.MINT, selectcolor=cw.MINT)
        for name, words in SHAPES:
            menu.add_command(label=words, command=lambda name=name: self.take_shape(name))
        menu.add_separator()
        menu.side = tk.StringVar(menu, self.side())
        for name, words, _anchor in SIDES:
            menu.add_radiobutton(label=words, variable=menu.side, value=name, command=lambda name=name: self.move_room(name))
        self.shape.menu = menu
        cw.popup(self.shape, menu)

    def side(self):
        found = getattr(self.bar, "prefs", {}).get(SIDE)
        return found if found in [name for name, *_rest in SIDES] else "both"

    def take_shape(self, name):
        if self.closed or not self.size:
            self.ws.notice(NO_PICTURE)
            return
        margins = shape_margins(self.size, name, self.side())
        if margins is None:
            self.ws.notice(TOO_LONG.format(most=geometry.MAX_MARGIN))
        else:
            self.set_values(margins)
            if not any(margins):
                self.ws.notice(HAS_IT)

    def move_room(self, side):
        """The room there is goes to the other side, and so does that of the shapes from now on."""
        self.bar.prefs[SIDE] = side
        self.bar._save_prefs()
        margins = self.margins() if self.size and not self.closed else None
        if margins and any(margins):
            anchor = next(anchor for name, _words, anchor in SIDES if name == side)
            across, down = geometry.ANCHORS[anchor]
            left, right = geometry.split(margins[0] + margins[2], across)
            top, bottom = geometry.split(margins[1] + margins[3], down)
            if max(left, top, right, bottom) <= geometry.MAX_MARGIN:
                self.set_values((left, top, right, bottom))

    def _drafts(self):
        """What was typed for each picture. The workspace keeps it while the card is rebuilt or another tool is used."""
        drafts = getattr(self.ws, "_expand_drafts", None)
        if drafts is None:
            drafts = self.ws._expand_drafts = {}
        return drafts

    def step(self, index, delta):
        field = self.values[index]
        n = (_parse([field.get(), "0", "0", "0"]) or ZERO)[0]
        field.set(str(max(0, min(geometry.MAX_MARGIN, n + delta))))
        return "break"

    def _loaded(self, picture, key, thumbnail):
        if self.closed or self.picture != picture:
            return
        self.loading = False
        if picture_key(self.bar.watcher.snapshot()) == picture:
            self.thumbnail, self.shown, self.photo = thumbnail, key, None
            self.draw()

    def _stale(self):
        """No preview, or one read before the last change in PhotoCraft: a click on the picture reads it again."""
        return self.thumbnail is None or self.shown != self.key

    def refresh(self):
        told = canvas_say.here(self.ws)
        aside = self.beside is not None and told is not None and told.get("tool") == canvas_say.EVERY
        self.said.show(None if aside else told)
        if self.beside is not None:
            self.beside.show(told if aside else None)
            wide = self.whole_area[0] - (px(BESIDE + 6) if aside else 0)
            if wide != self.area[0] and not self.drag:
                self.area = wide, self.area[1]
                self.canvas.configure(width=wide)
                if self.size:
                    self.draw()
        if getattr(self, "chosen", None) is not None:  # made after the first refresh in __init__
            self.chosen()
        pc = self.bar.watcher.snapshot()
        key = pc.get("documentKey")
        doc = pc.get("document") or {}
        size = (doc.get("width"), doc.get("height"))
        # The built-in local Expand view already requests a thumbnail. Reuse its
        # first read, then require a fresh request if this document has changed.
        local = hasattr(self.bar, "tab") and self.bar.tab.get() == "expand"
        picture = picture_key(pc) if key else None
        if key != self.key or (self.size is None and key):
            first = not self.key
            self.key = key
            # A stroke, a layer click or a new selection keep the picture, the fields and the preview. Another picture
            # or canvas size brings back what was typed for it: after an Expand that was kept the fields start at 0,
            # after Discard they hold the margins tried. Without a document the fields stay as they are.
            if picture != self.picture or self.size is None or not (key and all(size)):
                self.picture = picture
                self.size = size if key and all(size) else None
                self.drag = self.thumbnail = self.photo = self.view = self.shown = None
                self.loading = False
                if self.size:
                    self.set_values(self._drafts().get(picture, ZERO))
                else:
                    self.changed()
                # A layered read may open a temporary copy. Never launch a new
                # one after every brush stroke while the user is in PhotoCraft.
                self.use_local_thumb = bool(first and local and self.size)
                if first and self.size and not local and not pc.get("waiting"):
                    self.load()
        elif not self.size:
            self.size_label.configure(text="Open a document in PhotoCraft")
        if local and self.size and getattr(self, "use_local_thumb", False):
            view = self.bar.expand_view
            if view.image_key == (doc["name"], *self.size) and view.thumbnail is not None:
                self.use_local_thumb = False
                self._loaded(self.picture, key, view.thumbnail)
        ready = bool(self.size and not pc.get("waiting"))
        why = "" if ready else cw.blocked(self.bar.service, pc) or NO_PICTURE
        # Keep the compact shared-engine layout when it only offers Automatic.
        choices = getattr(self.bar, "_model_ids", {})
        if any(map(canvas_cloud.manual, choices.values())) or "outpaint" in getattr(self.bar, "_cloud_picks", {}):
            if not self.model_row.winfo_manager():
                self.model_row.pack(fill="x", after=self.prompt_row, pady=px((0, 4)))
            choice = self.bar.model_choice.get()
            manual = canvas_cloud.manual(self.bar._model())
            # A cloud model picked by hand: who gets paid, and that the picture is sent.
            message = canvas_cloud.paid_line(self.bar, "expand", pc) if manual else ""
            if manual and canvas_cloud.pending_settings(self.ws):
                message = "Reset Advanced settings to use this model."
                ready, why = False, why or message
            shown, room = names.shown_model(self.bar, choice, "expand") or "Choose model", px(257)
            if self.bar.fonts.body.measure(shown) > room:  # the name stands last: "FIBO Turbo" and "FIBO Turbo, fewer refusals" looked the same
                shown = names.shown_brief(self.bar, choice, "expand")
            label = ui.ellipsize(shown, self.bar.fonts.body, room)
            if label + "   ▾" != self.model.cget("text"):
                self.model.configure(text=label + "   ▾")
            tone = canvas_cloud.PAID if manual and message.startswith("This") else cw.DIM
            if (message, tone) != (self.model_note.cget("text"), self.model_note.cget("fg")):
                self.model_note.configure(text=message, fg=tone)
            # The shared button (bar.go) is off for a pick's own job too: Expand stays on, and waits behind the picks.
            if ready and self.bar.go.disabled and not (only_picks(self.ws) and choice in choices):
                ready, why = False, cw.blocked(self.bar.service) or "Choose a model first."
        elif self.model_row.winfo_manager():
            self.model_row.pack_forget()
        lacking = self.lacks()
        if lacking and ready:
            ready, why = False, lacking
        missing = "" if choices or lacking else self._no_model()
        if missing:
            if self.none.cget("text") != missing:
                self.none.configure(text=missing)
            if not self.none_row.winfo_manager():
                self.none_row.pack(fill="x", after=self.prompt_row, pady=px((0, 4)))
            if ready:
                ready, why = False, missing
        elif self.none_row.winfo_manager():
            self.none_row.pack_forget()
        margins = self.margins() if self.size else None
        chosen = self.scope(pc, "expand", margins if margins and any(margins) else None)
        if ready and chosen.blocked:
            ready, why = False, chosen.blocked
        cw.enable(self.go, ready, why, self.ws.notice)
        self._plan_later()  # the model may have changed: another computer, a cloud pick, a model hidden

    def _no_model(self):
        """What the card says where Roodini's own engine has no model for Expand (canvas_start.no_models_line), once
        its models were read; else "". A shared computer runs Expand as an Automatic edit and offers that instead."""
        try:
            facts = self.bar.refresher.get()
            if not isinstance(facts, dict) or not facts.get("comfy_ok") or facts.get("cached") or "rows" not in facts:
                return ""
            computer = self.bar.computer()
        except Exception:  # noqa: BLE001 - a bar without facts or a computer says nothing here
            return ""
        if getattr(computer, "remote", True) is not False:
            return ""
        return canvas_start.no_models_line(self.bar, computer)

    def load(self):
        if self.loading or not self.size or self.bar.service.busy() or self.bar.service.layers:
            return
        self.loading = True
        self.draw()
        picture, key = self.picture, self.key
        _thumbnail(self.bar.service, key, lambda image: self.bar.call_soon(self._loaded, picture, key, image))

    def changed(self, *_):
        if self.resetting:
            return
        # A cleared field is an unfinished edit. Never resurrect the last valid
        # margins on a resize or tool change, even if the other sides are valid.
        raw = tuple(v.get() for v in self.values)
        if self.size:
            drafts = self._drafts()
            drafts.pop(self.picture, None)  # the picture worked on last is forgotten last
            drafts[self.picture] = raw
            while len(drafts) > REMEMBERED:
                del drafts[next(iter(drafts))]
        margins = _parse(raw)
        if not self.size:
            text = "Open a document in PhotoCraft"
        elif margins is None:
            # Say which edge needs a number. Three or four names would not fit on the line.
            names = _incomplete(raw)
            text = f"Enter 0–{geometry.MAX_MARGIN} px " + (f"for {_words(names)}" if len(names) < 3 else "per side")
        else:
            x, y = self.size
            w, h = geometry.Margins(*margins).canvas(x, y)
            shape = shape_of(w, h)
            text = f"{w} × {h} px" + (f" · {shape}" if shape else "")
            whole = f"{x} × {y}   →   {text}" if any(margins) else text
            font = self.bar.fonts.body
            text = whole if font.measure(whole) <= SIZE_CHARS * font.measure("0") else text  # never cut: what comes out matters more
        self.size_label.configure(text=text)
        self.draw()
        self._plan_later()

    def _outpaint_model(self):
        """The model the Expand runs with where its new area is planned here (sharpness.outpaint_model: a shared
        engine, which runs Expand as an Automatic edit of empty canvas), or None: on the managed engine, with a cloud
        model picked, and without FIBO or FLUX 3 shown."""
        picked = getattr(self.bar, "_model", None)
        try:
            if callable(picked) and canvas_cloud.manual(picked()):
                return None
            return sharpness.outpaint_model(self.bar.service.app_for("fill"))
        except Exception:  # noqa: BLE001 - no line rather than no card
            return None

    def _plan_later(self):
        """Work out what the new area will be drawn at once the margins rest (PLAN_DELAY), for this picture, its
        size, the margins and the model; an answer for anything else is dropped (``_planned``)."""
        margins = self.margins() if self.size else None
        key = self.picture, self.size, margins, self._outpaint_model()
        if key == self.plan_key:
            return
        self.plan_key = key
        if self.plan_timer is not None:
            self.canvas.after_cancel(self.plan_timer)
            self.plan_timer = None
        if key[3] is None or margins is None or not any(margins) or any(0 < n < 8 for n in margins):
            self._soft_line("")
            return
        self.plan_timer = self.canvas.after(PLAN_DELAY, lambda: self._plan_now(key))

    def _plan_now(self, key):
        self.plan_timer = None
        if not self.closed and key == self.plan_key:
            _plan(key[3], key[1], key[2], lambda share: self.bar.call_soon(self._planned, key, share))

    def _planned(self, key, share):
        if not self.closed and key == self.plan_key:
            self._soft_line(sharpness.expand_line(share))

    def _soft_line(self, text):
        if self.soft.cget("text") != text:
            self.soft.configure(text=text)
        if text and not self.soft_row.winfo_manager():
            self.soft_row.pack(fill="x", after=self.canvas if self.beside is None else self.canvas.master)  # that frame holds the preview
        elif not text and self.soft_row.winfo_manager():
            self.soft_row.pack_forget()

    def draw(self):
        c = self.canvas
        c.delete("all")
        if not self.size:
            return
        # A blank or out-of-range field draws as 0. The other edges still show what was typed for them.
        margins = geometry.Margins(*_lenient([v.get() for v in self.values]))
        if self.drag:
            frozen = self.drag[0]
            v = geometry.view_at(frozen.scale, frozen.ix, frozen.iy, *self.size, margins)
        else:
            v = geometry.fit_view(*self.area, *self.size, margins, thumb_px=self.area[0], pad=px(17))
        self.view = v
        right, bottom = v.fx + v.fw, v.fy + v.fh
        w = max(1, min(self.area[0], round(right)) - max(0, round(v.fx)))
        h = max(1, min(self.area[1], round(bottom)) - max(0, round(v.fy)))
        if self.checkers is None or self.checkers.size != (w, h):
            board = Image.new("RGB", (w, h), "#445f61")
            pen = ImageDraw.Draw(board)
            for y in range(0, h, 7):
                for x in range(y % 14, w, 14):
                    pen.rectangle((x, y, x + 6, y + 6), fill="#5b7878")
            self.checkers = ui.photo(board)
            self.checkers.size = w, h
        c.create_image(max(0, v.fx), max(0, v.fy), image=self.checkers, anchor="nw")
        edges = v.ix, v.iy, v.ix + v.iw, v.iy + v.ih
        if self.thumbnail is not None:
            size = max(1, round(v.iw)), max(1, round(v.ih))
            if self.photo is None or (self.photo.width(), self.photo.height()) != size:
                self.photo = ui.photo(self.thumbnail.resize(size, Image.Resampling.LANCZOS))
            c.create_image(v.ix, v.iy, image=self.photo, anchor="nw")
        else:
            c.create_rectangle(*edges, fill=cw.FACE, outline="")
            c.create_text(self.area[0] // 2, self.area[1] // 2, fill=cw.TEXT, font=self.bar.fonts.small,
                          text="Reading preview…" if self.loading else "Click to load preview")
        c.create_rectangle(*edges, outline=cw.DIM, dash=(4, 4))
        c.create_rectangle(v.fx, v.fy, right, bottom, outline=cw.MINT)
        for name, (x, y) in geometry.handle_points(v).items():
            dx = px(7 if name in ("top", "bottom") else 3)
            dy = px(7 if name in ("left", "right") else 3)
            c.create_rectangle(x - dx, y - dy, x + dx, y + dy, fill=cw.MINT, outline=cw.DARK)

    def hover(self, event):
        if self.drag or not self.view:
            return
        handle = geometry.hit_test(self.view, event.x, event.y)
        self.canvas.configure(cursor=TK_CURSORS.get(handle, "hand2" if self._stale() else ""))

    def press(self, event):
        if not self.view:
            return
        handle = geometry.hit_test(self.view, event.x, event.y)
        if handle:
            # A blank or out-of-range field starts from 0. Only the edges of this handle change (``move``).
            self.drag = self.view, _lenient([v.get() for v in self.values]), handle, event.x, event.y
            self.dragged = False
        elif self._stale():
            self.load()

    def move(self, event):
        if not self.drag:
            return
        view, start, handle, x, y = self.drag
        # A press and release in place, or with the slight slip of a click, changes nothing, not even a blank field.
        self.dragged = self.dragged or max(abs(event.x - x), abs(event.y - y)) >= SLOP
        if not self.dragged:
            return
        moved = _drag(view, start, handle, event.x - x, event.y - y)
        # Only the edges of this handle change. The others keep what was typed, a blank field too.
        values = [v.get() for v in self.values]
        for i, side in enumerate(geometry.SIDES):
            if side in handle:
                values[i] = str(moved[i])
        self.set_values(values)

    def release(self, event):
        if self.drag:
            self.move(event)
            self.drag = None
            self.draw()

    def _enter(self, event):
        """Enter in one of its fields: not one that is held down since the press that led here."""
        return self.submit() if ui.enter_counts(event.widget) else "break"

    def submit(self, _event=None):
        pc = self.bar.watcher.snapshot()
        margins = self.margins()
        if not self.size or self.key != pc.get("documentKey") or pc.get("waiting") or not pc.get("connected"):
            self.ws.notice("Check the current document before expanding.")
        elif (self.bar.service.busy() and not only_picks(self.ws)) or self.bar.service.layers:
            self.ws.notice("Finish the current job or review its results first.")
        elif margins is None:
            names = _words(_incomplete([v.get() for v in self.values]))
            self.ws.notice(f"Enter whole pixels between 0 and {geometry.MAX_MARGIN} for {names}.")
        elif not any(margins):
            self.ws.notice("Drag an edge or enter the number of pixels to add.")
        elif self.bar.service.app_for("fill").settings.remote_fibo and any(0 < n < 8 for n in margins):
            self.ws.notice("Add at least 8 px to each side you want to expand.")
        else:
            self.ws.submit(margins=margins)
        return "break"
