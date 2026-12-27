# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Prompt toolbars, settings and floating Canvas menus."""

import tkinter as tk
from tkinter import filedialog

from . import (
    canvas_cloud,
    canvas_dropdown,
    canvas_reach,
    canvas_say,
    canvas_start,
    canvas_update,
    generate_size,
    layer_scope,
    names,
    quick_mask,
    scale,
    sharpness,
    ui,
)
from . import canvas_widgets as cw
from .canvas_help import HELP_TITLE
from .canvas_strip import about_layers
from .canvas_submit import selection_id, skip_text, whole_picture
from .edit_plan import AUTO_EDIT
from .howto import hint
from .pick_queue import only_picks
from .removal_advice import AUTO
from .scale import px
from .selection import MAX_GROW_PIXELS
from .tips import MAKE_SELECTION, NO_PICTURE, WAIT_EDITOR, WAIT_JOB

# Generate with a selection (round 3 #26): said large over the prompt, with the other choice beside it.
FILLS_SELECTION = "This fills only the selection"
FILLS_WHOLE = "This fills the whole picture"
WHOLE_PICTURE = "Whole picture"
ONLY_SELECTION = "Only the selection"
# Edit with a model that can change the whole picture by an instruction (0.51): the same choice, in Edit's words.
EDITS_SELECTION = "This changes only the selection"
EDITS_WHOLE = "This changes the whole picture"
EDIT_WHOLE_TITLE = "Edit whole picture"
# Hints where the table's words would promise something else: Run edit in that case, the settings of Generate and Expand,
# which have no Change amount, and Generation where the tool works on a ComfyUI of the artist's own.
RUN_WHOLE = "Changes the whole picture the way you wrote it. You then choose one of the results."
SETTINGS_NO_AMOUNT = "Things to avoid, and a fixed seed."
GENERATION_THERE = "How the edge of an edit blends in. Only for an Edit with a model you chose yourself."
# Edit's line without a selection; its button beside it opens Select (tips.MAKE_SELECTION).
SELECT_FIRST = "Select an area in PhotoCraft first. Select All edits the whole image."
# Settings > Interface size (round 3 #22): the factor every size follows (scale.px), used from the next start.
INTERFACE_TITLE = "Interface size"
INTERFACE_NEXT = "Roodini uses the new size the next time it starts."
# Settings > Hints: ui.TIP_KINDS in words.
HINTS_TITLE = "Hints"
HINT_KINDS = {"pictures": "With pictures", "words": "Words only", "off": "Off"}


def _large(widget):
    """The cards' title type, larger: for what a run will do that is easy to miss."""
    fonts = ui.fonts(widget)
    font = getattr(fonts, "large", None)
    if font is None:
        font = fonts.large = fonts.sized(fonts.bold.copy(), 17)
    return font


def _choice(parent, getter, items, apply):
    def popup():
        menu = tk.Menu(parent, tearoff=False, background=cw.BG, foreground=cw.TEXT,
                       activebackground=cw.ACTIVE, activeforeground=cw.MINT, font=ui.fonts(parent).body)
        for caption, value in items():
            menu.add_command(label=caption, command=lambda v=value: apply(v))
        cw.popup(b, menu)

    b = cw.button(parent, getter() + "   ▾", popup)
    return b


layer_choice = layer_scope.on_layer


def scope_row(pad, bar, ws, after):
    """The layer choice under a card's main row (``layer_scope``): a menu button, "Photo and below" or "Whole
    picture", and the line that says what the result covers and what stays on top. Shown only for a picture of several
    layers (or a hidden chosen layer). ``refresh(pc, mode, margins, shown)`` updates it and returns its ``View``."""
    row = cw.frame(pad, pady=(5, 0))
    current = {"view": layer_scope.View()}

    def items():
        menu = current["view"].menu or layer_scope.LAYER_ITEM.format(name="the chosen layer")
        return [(menu, True), (layer_scope.PICTURE_ITEM, False)]

    def busy():
        return bar.service.busy() and not only_picks(ws)  # the run then waits behind the picks, so it can be prepared

    def apply(on):
        if busy():
            ws.notice(WAIT_JOB)
            return
        choice = getattr(bar, "layer_and_below", None)
        if choice is not None:
            choice.set(bool(on))
        ws.sync()

    button = _choice(row, lambda: layer_scope.PICTURE_ITEM, items, apply)
    ui.tip(button, lambda _event: about_layers(current["view"].tip))
    line = cw.label(row, "", color=cw.DIM, small=True, padx=(8, 3))
    line.configure(justify="left")
    row.pack_forget()

    def refresh(pc, mode, margins=None, shown=True):
        view = layer_scope.view(pc, mode, layer_choice(bar), margins)
        current["view"] = view
        if not (shown and view.show):
            if row.winfo_manager():
                row.pack_forget()
            return view
        _text(button, view.button + "   ▾")
        room = max(px(200), min(px(560), ws.width - px(74)) - button.winfo_reqwidth() - px(12))
        _text(line, _wrap_label(view.line, bar.fonts.small, room) if view.line else "")
        tone = canvas_cloud.PAID if view.warn else cw.DIM
        if line.cget("fg") != tone:
            line.configure(fg=tone)
        cw.enable(button, not busy(), WAIT_JOB, ws.notice)
        if not row.winfo_manager():
            row.pack(fill="x", pady=px((5, 0)), after=after)
        return view

    return refresh


def _text(widget, value):
    if widget.cget("text") != value:
        widget.configure(text=value)


def _wrap_label(text, font, width):
    """Pixel-wrap even on Aqua, where ttk buttons have no wraplength option."""
    lines = []
    for paragraph in text.split("\n"):
        rest = " ".join(paragraph.split())
        while rest and font.measure(rest[:width]) > width:
            # Find the longest prefix that fits, then prefer a word boundary.
            lo, hi = 1, min(width, len(rest))
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if font.measure(rest[:mid]) <= width:
                    lo = mid
                else:
                    hi = mid - 1
            split = rest.rfind(" ", 0, lo + 1)
            cut = split if split > 0 else lo
            lines.append(rest[:cut])
            rest = rest[cut:].lstrip()
        lines.append(rest)
    return "\n".join(lines)


def _status_text(paid, issue, font, width):
    """The line under the run button. The paid line is never cut, as its end says what is sent: where it does not fit,
    each of its sentences and the issue after it start a line, and a line still too long wraps."""
    if not paid:
        return ui.ellipsize(issue, font, width)
    parts = [*paid.replace(". ", ".\n").split("\n"), *([issue] if issue else [])]
    whole = " ".join(parts)
    return whole if font.measure(whole) <= width else _wrap_label("\n".join(parts), font, width)


def _method_text(bar, width):
    # A few plain words for the model; its full name, with its codes and its computer, is in the button's hint.
    label = names.shown_model(bar, bar.model_choice.get()) or "Choose model"
    return _wrap_label(label, bar.fonts.body, width) + "   ▾"


def about_model(bar):
    """The hint of a card's model button: what Automatic does, or the full name of the model in use."""
    model = bar.model_choice.get()
    return hint("card.model") if model in ("", AUTO) else hint("card.model.own", model=model)


def about_settings(mode):
    """The hint of the button that opens the settings of the tool ``mode``."""
    return hint("card.settings").but(None if mode == "fill" else SETTINGS_NO_AMOUNT)


def _variation_buttons(row, bar, compact):
    """Keep the whole choice on the card, including on Aqua with native menus."""
    cw.label(row, "Count" if compact else "Results", small=True, color=cw.DIM, padx=(6, 3))
    buttons = {}

    def refresh():
        single = bar.single_result_edit(bar.tab.get())
        selected = 1 if single else bar.variations.get()
        for n, b in buttons.items():
            bg, fg = (cw.MINT, cw.DARK) if n == selected else (cw.FACE, cw.TEXT)
            if (str(b["state"]) == "disabled") != single:
                b.configure(state="disabled" if single else "normal")
            if b.cget("bg") != bg:
                b.configure(bg=bg, fg=fg)

    def about(n):
        if bar.single_result_edit(bar.tab.get()):
            return hint("card.count").off(str(hint("card.count.one")))
        if bar.tab.get() == "fill" and bar._model() == AUTO_EDIT:
            return hint("card.count.automatic", count=f"{n} result" + ("s" if n != 1 else ""))
        return hint("card.count")

    def choose(n):
        if bar.single_result_edit(bar.tab.get()):
            return "break"
        bar.pick_variations(n)
        refresh()
        return "break"

    def move(n):
        buttons[n].focus_set()
        return choose(n)

    for n in range(1, 6):
        b = buttons[n] = cw.symbol_button(row, str(n), lambda i=n: choose(i), padx=1)
        # A little mouse drift within a number must not move or pin the panel.
        b.no_drag = True
        b.bind("<Return>", lambda _, i=n: choose(i))
        b.bind("<Left>", lambda _, i=n: move(max(1, i - 1)))
        b.bind("<Right>", lambda _, i=n: move(min(5, i + 1)))
        ui.tip(b, lambda _event, i=n: about(i))
    refresh()
    return refresh


# The grey examples in an empty prompt box. It shows the first that fits it whole: the compact cards, other fonts and
# screen scales get a shorter one.
EXAMPLES = {
    "generate": ("Describe the picture, for example: a lighthouse at dusk",
                 "Describe the picture, for example: a lighthouse", "For example: a lighthouse at dusk"),
    "fill": ("What should change? For example: make the coat blue",
             "What should change? For example: make it blue", "For example: make it blue"),
}
NEXT_PROMPT = "Next prompt"
# Automatic in the Model details card (review: "Choose from available methods" read as an instruction).
AUTOMATIC_TIP = "Tries the models that suit your request. You keep the best result."


def run_from_prompt(ws):
    """Enter in a prompt box. While a job runs, or PhotoCraft is busy, it only says so: the text stays in the box,
    and nothing waits to start by itself. Only picks are no such job: as the button does, the run waits behind them."""
    if ws.bar.service.busy() and not only_picks(ws):
        ws.notice(WAIT_JOB)
    elif getattr(ws, "pending", False):
        ws.notice(WAIT_EDITOR)
    elif missing := canvas_start.lacks(ws):  # its line stands over Run, which is off
        ws.notice(missing.words)
    else:
        ws.submit()


def recall_prompt(ws, mode, step):
    """Up on the prompt's first line (``step`` 1) and Down on its last (-1) go through the earlier prompts in History,
    as the native bar's prompt does (``Bar._recall``). Text History does not hold yet goes to its top first
    (``Bar.keep_unsent``), so Down brings it back. Where it is in History is kept per tool on the workspace."""
    bar, var = ws.bar, ws.drafts[mode]
    places = getattr(ws, "prompt_recall", None)
    if places is None:
        places = ws.prompt_recall = {}
    at, shown = places.get(mode, (-1, ""))
    past = bar.prefs.get("prompts", [])
    text = var.get()
    if text != shown:
        at = -1  # typed or set since: start again from the text in the box
    text = text.strip()
    if text and text != (past[at] if 0 <= at < len(past) else ""):
        bar.keep_unsent(text)
        past = bar.prefs.get("prompts", [])
        at = past.index(text) if text in past else -1
    if not past:
        return "break"
    at = max(-1, min(len(past) - 1, at + step))
    value = past[at] if at >= 0 else ""
    var.set(value)
    places[mode] = (at, value)
    return "break"


def _measure_again(ws):
    """The prompt box grew or shrank: lay the cards out again once Tk is idle (and not in the middle of a layout)."""
    if getattr(ws, "_measure_due", False):
        return
    ws._measure_due = True

    def again():
        if getattr(ws, "syncing", False):
            ws.bar.root.after(50, again)
            return
        ws._measure_due = False
        ws.sync()

    ws.bar.root.after_idle(again)


def prompt_field(parent, ws, mode, *, width):
    """The prompt box of ``mode`` (Generate or Edit), on its card or on the running job's card. Its text is the
    tool's draft, ``ws.drafts[mode]``, which History, Recent and the job read and set."""
    return cw.prompt_box(parent, ws.drafts[mode], width=width, placeholder=EXAMPLES[mode],
                         on_enter=lambda: run_from_prompt(ws), on_recall=lambda step: recall_prompt(ws, mode, step),
                         on_lines=lambda _count: _measure_again(ws), fill="x", expand=True)


def next_prompt(card, width):
    """The running job's card, for a Generate or an Edit job: the tool's prompt box, so the next prompt can be
    written while this one runs. Enter there waits for the job (``run_from_prompt``). Returns the box, or None for
    other jobs."""
    ws = card.ws
    mode, drafts = getattr(ws, "mode", ""), getattr(ws, "drafts", None)
    if mode not in EXAMPLES or not isinstance(drafts, dict) or mode not in drafts:
        return None
    pad = cw.frame(card.body, padx=12, pady=(0, 10))
    cw.label(pad, NEXT_PROMPT, color=cw.DIM, small=True, side="top", pady=(0, 3))
    field = prompt_field(cw.frame(pad), ws, mode, width=max(20, width // 10))
    cw.prompt_tip(field, hint("words.next"))
    return field


def prompt(card):
    bar, ws = card.bar, card.ws
    generate = ws.mode == "generate"
    compact = ws.width < px(800)
    var = ws.drafts[ws.mode]
    gap = 4 if compact else 8
    pad = cw.frame(card.body, padx=8 if compact else 10, pady=5 if compact else 10)
    head = cw.frame(pad, pady=(0, 4 if compact else 6))
    cw.label(head, "⠿", color=cw.DIM)
    title = cw.label(head, "Generate" if generate else "Edit selection", bold=True)
    recent = None
    if generate:
        from . import canvas_recents
        recent = canvas_recents.populate(card, cw.frame(pad) if compact else head, var)
    ui.tip(cw.button(head, "History", lambda: ws.panel("history"), tone="flat", side="right"), hint("card.history"))
    if not generate:
        expand = cw.button(head, "Expand canvas", lambda: ws.open_tool("expand"), tone="flat", side="right")
        ui.tip(expand, hint("card.expand"))
    # What the last run of this tool left to say (canvas_say): over the field, until closed or the next run.
    said = canvas_say.Line(pad, ws, local={"again": lambda: ws.submit(),
                                           "model": lambda: canvas_dropdown.show(ws, model)},
                           pack={"fill": "x", "pady": (0, 6), "after": head})
    # With a selection, a new layer fills only the selection: said large, with "Whole picture" beside it. Edit shows
    # the same choice for a model that can change the whole picture by an instruction.
    fills = cw.frame(pad, pady=(0, 6))
    fills_text = tk.Label(fills, text="", fg=cw.TEXT, bg=fills["bg"], font=_large(fills), anchor="w", bd=0,
                          padx=0, pady=0)
    fills_text.pack(side="left", padx=px(3))
    chosen = "whole_for" if generate else "edit_whole_for"

    def toggle():
        key = selection_id(bar.watcher.snapshot())
        setattr(ws, chosen, None if key is None or getattr(ws, chosen, None) == key else key)
        ws.sync()

    fills_button = cw.button(fills, WHOLE_PICTURE, toggle, side="right")
    fills.pack_forget()
    # Leave room for the field border, card padding and workspace margins at 800 px.
    field = prompt_field(cw.frame(pad), ws, ws.mode, width=38 if compact else 80)
    cw.prompt_tip(field, hint("words." + ws.mode))
    if generate:
        sizing = cw.frame(pad, pady=(gap, 0))
        ratio = _choice(sizing, bar.size_name.get, lambda: [(r, r) for r in generate_size.RATIOS], bar.pick_size)
        ui.tip(ratio, hint("card.ratio"))
        mp = cw.number(sizing, bar.megapixels, width=5)
        mp.bind("<Return>", lambda _: field.focus_set())
        ui.tip(mp, hint("card.size"))
        unit = cw.label(sizing, "MP", color=cw.DIM)
        dimensions = cw.label(sizing, "", color=cw.MINT, small=True, padx=(7 if compact else 14, 3))
        dimensions.configure(justify="left")  # a layer's figure wraps on the narrowest cards
        # Only for an area longer than the model draws: the picture is cropped to fill it.
        crop_row = cw.frame(pad)
        crop = cw.label(crop_row, "", color=cw.DIM, small=True, padx=(7 if compact else 14, 3))
        crop.configure(justify="left")
        crop_row.pack_forget()
    row = cw.frame(pad, pady=(gap, 0))
    # Where this computer lacks what the tool needs: why, and the button that helps, over the row with Run.
    lacks = canvas_start.part_line(card, pad, wrap=lambda: max(px(280), min(px(670), ws.width - px(74))), pady=(gap, 0), before=row)
    model = cw.button(row, "Choose model", lambda: canvas_dropdown.show(ws, model), fill="y")
    model.configure(justify="left", pady=px(2 if compact else 6))
    ui.tip(model, lambda _event: about_model(bar))
    model_key = None
    if generate:

        def pick(choice):
            ws.target = choice
            ws.sync()

        destination = _choice(row, lambda: "New image",
                              lambda: [("New image", "image"), ("New layer", "auto")], pick)
        ui.tip(destination, hint("card.target"))
        refs = cw.button(head, "Reference", lambda: ws.panel("references"), side="right")
    else:
        refs = cw.button(row, "Reference", lambda: ws.panel("references"))
    ui.tip(refs, hint("card.references"))
    if compact:
        row = cw.frame(pad, pady=(5, 0))
    refresh_count = _variation_buttons(row, bar, compact)
    settings_button = cw.button(row, "", lambda: ws.panel("advanced"), icon="canvas-sliders")
    ui.tip(settings_button, about_settings(ws.mode))
    # Edit references and a model that cannot use them: Run says that it goes without them, and only a press of it
    # does. Enter in the prompt says what to do instead (canvas_submit.submit).
    skip = {"on": False, "shown": None}
    # On a compact card "Run without references" is too wide for the row of the counts: Run then has a line of its
    # own. It belongs to the card's frame for that, and is packed in its row (made before Run, so it stays under it).
    run_line = None
    if compact and not generate:
        run_line = cw.frame(pad, pady=(5, 0))
        run_line.pack_forget()
    run = cw.button(pad, "Generate" if generate else "Run edit", lambda: ws.submit(skip_references=skip["on"]),
                    icon="canvas-create" if generate else "canvas-wand", tone="go", side="right",
                    fill="x", expand=True, in_=row)
    about_run, edits = hint("go." + ws.mode), {"whole": False}  # whether Run changes the whole picture (refresh)
    ui.tip(run, lambda _event: about_run.but(RUN_WHOLE if edits["whole"] else None))
    run_row, skip_row = row, None
    if not generate:
        skip_row = cw.frame(pad, pady=(5, 0))
        skip_line = cw.label(skip_row, "", color=cw.DIM, small=True)
        skip_line.configure(justify="left")
        pick = cw.button(skip_row, "Choose a model that can",
                         lambda: canvas_dropdown.show(ws, pick, "reference_models"), tone="flat", side="right")
        ui.tip(pick, hint("card.able"))
        skip_row.pack_forget()
    scope = scope_row(pad, bar, ws, run_row)
    status_row = cw.frame(pad)
    status = cw.label(status_row, "", color=cw.DIM, small=True, pady=(5, 0))
    status.configure(justify="left")  # a wrapped paid line
    # The soft line's tooltip says what each result is drawn at. ui.tip keeps no empty text, so it reads this instead.
    status_tip = [""]
    ui.tip(status, lambda _event: status_tip[0])
    # Beside Edit's line that something must be selected first: the way to do it.
    make = None
    if not generate:
        make = cw.button(status_row, MAKE_SELECTION, lambda: ws.open_tool("select"), tone="flat", side="right")
        make.configure(pady=px(1))
        ui.tip(make, hint("card.make"))
        make.pack_forget()
    # A fixed seed, Avoid text or Change amount that every run uses, with Reset (round 4 #30).
    every_run = canvas_reach.row(pad, ws, ws.mode, bar)
    card.settings_line = every_run

    def refresh():
        nonlocal model_key
        every_run()
        said.show(canvas_say.here(ws))
        lacking = lacks()
        pc = bar.watcher.snapshot()
        doc = pc.get("document")
        # Compact cards put the variation controls on their own row.
        width = min(px(318), ws.width - px(208 if compact else 584))
        key = bar.model_choice.get(), width
        if key != model_key:
            _text(model, _method_text(bar, width))
            model_key = key
        refresh_count()
        issue = ""
        size = None  # the picture Generate asks for, which decides where Automatic may send it
        # A run that will come out soft. It takes the paid line's place (a paid route's size is the provider's, so the
        # two never meet), before any issue, and it never stops the run.
        soft, soft_tip = "", ""
        layer_line, shown = "", ""   # a Generate layer's size line, and what it is drawn at where that shows
        if generate:
            layer = bool(doc and ws.target != "image")
            selected = bool(layer and pc.get("selection"))
            whole = selected and whole_picture(ws, pc)
            in_selection = selected and not whole
            _text(title, ("Selection layer" if in_selection else "New layer") if layer else "New image")
            if selected:
                _text(fills_text, FILLS_WHOLE if whole else FILLS_SELECTION)
                _text(fills_button, ONLY_SELECTION if whole else WHOLE_PICTURE)
                ui.tip(fills_button, hint("card.only.generate" if whole else "card.whole.generate"))
                if not fills.winfo_manager():
                    fills.pack(fill="x", pady=px((0, 6)), after=head)
            elif fills.winfo_manager():
                fills.pack_forget()
            _text(destination, ("New layer" if layer else "New image") + "   ▾")
            cw.enable(destination, bool(doc), "With no picture open, Generate makes a new image.", ws.notice)
            _text(ratio, bar.size_name.get() + "   ▾")
            note = ""
            if layer:
                for widget in (ratio, mp, unit):
                    widget.pack_forget()
                w, h = pc["selection"][2:4] if in_selection else (doc["width"], doc["height"])
                size = w, h
                # What the model draws for the layer, which is then enlarged to fit it: shown when it is noticeably
                # below the layer's own pixels, and said in the status row when the layer will look soft.
                drawn = bar.layer_size(var.get().strip(), w, h)
                share = drawn["share"] if drawn else None
                shown = sharpness.figure(share)
                layer_line = f"{w} × {h} px  ·  Matches " + ("selection" if in_selection else "canvas")
                soft = sharpness.generate_line(share)
                soft_tip = sharpness.generate_tip(drawn) if soft else ""
                note = bar.crop_note(var.get().strip(), w, h)
            else:
                if not ratio.winfo_manager():
                    for widget in (ratio, mp, unit):
                        widget.pack(side="left", padx=px(3), before=dimensions)
                try:
                    plan = bar.creation_size(var.get().strip())
                    size = plan.get("width"), plan.get("height")
                    _text(dimensions, generate_size.caption(plan, compact=compact))
                except ValueError as err:
                    _text(dimensions, "")
                    issue = str(err)
            room = max(px(280), min(px(670), ws.width - px(74)))
            _text(crop, _wrap_label(note, bar.fonts.small, room) if note else "")
            if note and not crop_row.winfo_manager():
                crop_row.pack(fill="x", pady=px((3, 0)), after=sizing)
            elif not note and crop_row.winfo_manager():
                crop_row.pack_forget()
        whole = False  # Edit changes the whole picture by an instruction (canvas_cloud.whole_edit)
        if not generate:
            whole = edits["whole"] = canvas_cloud.whole_edit(bar, pc, prompt=var.get())
            asked = canvas_cloud.wants_whole(bar, pc)
            # The choice, where the model can edit a selection and the whole picture (or Whole picture was chosen for
            # a model that cannot: Only the selection takes it back).
            choice = bool(doc and pc.get("selection") and canvas_cloud.edits_selection(bar)
                          and (asked or canvas_cloud.can_instruct(bar, pc, prompt=var.get())))
            _text(title, EDIT_WHOLE_TITLE if whole else "Edit selection")
            if choice:
                _text(fills_text, EDITS_WHOLE if asked else EDITS_SELECTION)
                _text(fills_button, ONLY_SELECTION if asked else WHOLE_PICTURE)
                ui.tip(fills_button, hint("card.only.fill" if asked else "card.whole.fill"))
                if not fills.winfo_manager():
                    fills.pack(fill="x", pady=px((0, 6)), after=head)
            elif fills.winfo_manager():
                fills.pack_forget()
        images = len(bar.references.current_rows())
        limit, _ = bar._reference_options(bar.refresher.get())
        _text(refs, f"Reference · {images}" if images else "Reference")
        cloud = canvas_cloud.manual(bar._model())
        # While only picks run a selection is on its way: Run stays on, and the run waits behind them.
        picking = only_picks(ws)
        unselected = not generate and not pc.get("selection") and not whole and not picking
        if unselected:
            issue = (quick_mask.reason(pc) or SELECT_FIRST) if doc else NO_PICTURE
        elif not generate and pc.get("selection") and canvas_cloud.wants_whole(bar, pc) and not whole:
            issue = canvas_cloud.SELECTION_ONLY
        elif cloud and images and not limit and canvas_cloud.reference_limit(bar, consent=False):
            issue = canvas_cloud.REFERENCES_OFF
        elif images and not limit:
            if generate:
                issue = "Choose a model that takes references or clear the list to generate."
            elif bar.references.adding:
                issue = "Loading reference images…"
            # Otherwise an Edit: the line under Run says the model cannot use them, and Run that it goes without them.
        elif images > limit:
            noun = "reference" if limit == 1 else "references"
            issue = f"This model takes {limit} {noun}. Remove extras or change models."
        elif bar.references.adding:
            issue = "Loading reference images…"
        cw.enable(refs, not (cloud and not images and not limit), "This cloud model cannot use reference images.",
                  ws.notice)
        if issue and cloud:
            pass  # the selection or references line above says what to do first
        elif cloud and canvas_cloud.pending_settings(ws):
            issue = "Reset Advanced settings to use this cloud model."
        elif bar.model_choice.get() == canvas_cloud.UNAVAILABLE:
            issue = "Select a model or check Cloud services in Manage models."
        elif lacking:
            issue = lacking
        elif not cloud and bar.needs_computer() and not (computer := bar.computer()).live:
            issue = computer.sentence  # connecting, or why the computer does not answer: never "waiting for models"
        elif bar._model_ids and not bar.model_choice.get():
            issue = "Choose a model to continue. Charges may apply to cloud models."
        elif not bar._model_ids:
            # Never "waiting" for models that are not coming: still looking, none installed yet, or none there.
            issue = ("No models shown. Check visibility in Manage models."
                     if bar.model_box.get() == "No models shown"
                     else canvas_start.no_models_line(bar, bar.computer()))
        busy = bar.service.busy() and not picking
        # Edit, and Generate on a layer: which layers the run reads and where its result goes. + More goes on with its
        # first run's layer, so the choice is not shown then.
        on_layer = not generate or bool(doc and ws.target != "image")
        more = bool(getattr(bar.service, "layers", None))
        chosen = scope(pc, ws.mode, shown=on_layer and not more)
        blocked = chosen.blocked if on_layer and not more else ""  # said in the row's own line
        # The shared button (bar.go) is off for a pick's own job too: meanwhile what the line says decides.
        unready = bool(issue) if picking else bar.go.disabled
        off = bool(((generate or cloud) and issue) or unready or busy or unselected or blocked or lacking
                   or issue == canvas_cloud.SELECTION_ONLY)
        # Before a run that may cost money: who, and whether the picture is sent. Never asks the network. Whenever
        # Run is on, also beside an issue that does not stop the run, and first. References an Edit's model cannot use
        # have a line of their own, under Run.
        paid = "" if off else canvas_cloud.paid_line(bar, ws.mode, pc, prompt=var.get(), size=size,
                                                      values=canvas_reach.sent(bar, ws.mode, ws.settings[ws.mode]),
                                                      references=bool(images), whole=whole)
        if not generate and not off and not paid:
            soft, soft_tip = bar.edit_drawn(pc, var.get())
        if layer_line:  # the figure is this computer's model's: a paid provider draws at a size of its own
            line = layer_line + (f"  ·  drawn at {shown}" if shown and not paid else "")
            # the status row's room, less this label's padding
            room = max(px(280), min(px(670), ws.width - px(74))) - px(17)
            _text(dimensions, line if bar.fonts.small.measure(line) <= room
                  else _wrap_label(line.replace("  ·  drawn", "\nDrawn"), bar.fonts.small, room))
        caution = paid or ("" if off else soft)  # in the cards' amber, wrapped by its sentences where it is long
        # Quick Mask is said once: by the card's own line while that shows, with the button that leaves it.
        said_above = lacking or ((canvas_say.here(ws) or {}).get("text") if issue == quick_mask.WORDS else "")
        below = "" if said_above == issue else issue
        message = " ".join(text for text in (caution, below) if text)
        room = max(px(280), min(px(670), ws.width - px(74)))
        if issue == SELECT_FIRST:  # wrapped beside its button, never cut
            _text(status, _wrap_label(issue, bar.fonts.small, room - make.winfo_reqwidth() - px(12)))
        else:
            _text(status, _status_text(caution, below, bar.fonts.small, room))
        if make is not None and (issue == SELECT_FIRST) != bool(make.winfo_manager()):
            if issue == SELECT_FIRST:
                make.pack(side="right", padx=px(3))
            else:
                make.pack_forget()
        status_tip[0] = hint("card.soft", detail=soft_tip) if soft and caution == soft else ""
        tone = canvas_cloud.PAID if caution else cw.DIM
        if status.cget("fg") != tone:
            status.configure(fg=tone)
        # Empty packed frames otherwise retain the height of the last message.
        if message and not status_row.winfo_manager():
            status_row.pack(fill="x")
        elif not message and status_row.winfo_manager():
            status_row.pack_forget()
        cw.enable(run, not off, (WAIT_JOB if busy else issue or blocked) or "Choose a model first.", ws.notice)
        if skip_row is not None:
            skip["on"] = bool(images and not limit and not bar.references.adding
                              and (pc.get("selection") or whole or picking)
                              and bar.model_choice.get() in bar._model_ids)
            _text(run, "  Run without references" if skip["on"] else "  Run edit")
            room = max(px(280), min(px(670), ws.width - px(74))) - pick.winfo_reqwidth() - px(12)
            shown = (skip_text(bar), max(px(120), room)) if skip["on"] else None
            if shown != skip["shown"]:
                was, skip["shown"] = skip["shown"], shown
                if shown:
                    skip_line.configure(text=f"{shown[0]} can't use your references.", wraplength=shown[1])
                    if was is None:
                        above = run_row
                        if run_line is not None:
                            run_line.pack(fill="x", pady=px((5, 0)), after=run_row)
                            run.pack_configure(in_=run_line)
                            above = run_line
                        skip_row.pack(fill="x", pady=px((5, 0)), after=above)
                else:
                    skip_row.pack_forget()
                    if run_line is not None:
                        run.pack_configure(in_=run_row)
                        run_line.pack_forget()
        if callable(recent):
            recent()

    card.field = field
    card.numeric_fields = [mp] if generate else []
    return refresh


def method(card):
    bar, ws = card.bar, card.ws
    remove = ws.mode == "remove"
    cw.header(card, "Removal method" if remove else "Model")
    rows = cw.frame(card.body, padx=9, pady=6)
    last = None

    def refresh():
        nonlocal last
        auto = remove and bar.remove_scene == AUTO
        current = AUTO if auto else bar.model_choice.get()
        values = list(bar._model_ids)
        if remove and AUTO not in values:
            values.insert(0, AUTO)
        shown = names.shown_models(bar, ws.mode)
        key = tuple(values), current
        if key == last:
            return
        last = key
        for child in rows.winfo_children():
            child.destroy()
        for value in values:
            def pick(label=value):
                if remove:
                    ws._method(label)
                elif label in bar._model_ids:
                    bar._model_picked(label)
                if not card.pinned:
                    card.close()
                ws.sync()

            tip = AUTOMATIC_TIP if value == AUTO else bar._model_tip(value)
            if value != AUTO:  # the details: its full name, with its codes and its computer
                tip = "\n".join(part for part in (f"Full name: {value.strip()}", tip) if part)
            selected = value == current
            font = bar.fonts.bold if selected else bar.fonts.body
            name = _wrap_label(("✓ " if selected else "") + shown.get(value, value), font, px(308))
            b = cw.button(rows, name, pick, tone="active" if value == current else "flat",
                          side="top", fill="x", pady=(2, 0))
            b.configure(anchor="w", justify="left")
            if tip:
                about = next((line for line in tip.splitlines() if not line.startswith("Full name: ")), "")
                if about:
                    b.configure(text=name + "\n" + ui.ellipsize(about, font, px(308)))
                ui.tip(b, hint("method.choose", about=tip))

    manage = cw.button(card.body, "Manage models", lambda: ws.panel("models"), tone="flat", side="bottom", pady=7)
    ui.tip(manage, hint("method.manage"))
    refresh()
    return refresh


def _whole(text):
    """The whole number a field shows, or None. Spaces around it are fine; signs and other digits are not."""
    text = text.strip()
    return int(text) if text.isascii() and text.isdecimal() else None


def pixels(card):
    ws = card.ws
    cw.header(card, "Grow amount")
    body = cw.frame(card.body, padx=10, pady=10)
    row = cw.frame(body)
    cw.label(row, "Document pixels")
    var = tk.StringVar(card.body, str(ws.pixels))
    cw.label(row, "px", color=cw.DIM, side="right")
    field = cw.number(row, var, width=6, side="right")
    row = cw.frame(body, pady=8)
    presets = {n: cw.button(row, str(n), lambda v=n: var.set(str(v)), padx=2) for n in canvas_dropdown.GROW_AMOUNTS}
    for widget in (field, *presets.values()):
        ui.tip(widget, hint("grow.field", most=MAX_GROW_PIXELS))
    info = cw.label(cw.frame(body), "", color=cw.DIM, small=True)
    # The field shows the toolbar amount until the artist enters another one. That value is a draft: it stays,
    # marked, when the toolbar menu picks another amount, and Set amount applies exactly what the field shows.
    state = {"amount": ws.pixels, "error": False}

    def show():
        value = _whole(var.get())
        for n, b in presets.items():
            bg, fg = (cw.ACTIVE, cw.MINT) if n == value else (cw.FACE, cw.TEXT)
            if b.cget("bg") != bg:
                b.configure(bg=bg, fg=fg)
        if state["error"]:
            text, color = f"Use a whole number from 1 to {MAX_GROW_PIXELS}.", "#ffbd73"
        elif value != ws.pixels:
            text, color = f"Not set yet. Grow uses {ws.pixels} px.", cw.MINT
        else:
            text, color = f"Choose 1–{MAX_GROW_PIXELS} px, then click Grow.", cw.DIM
        if (info.cget("text"), info.cget("fg")) != (text, color):
            info.configure(text=text, fg=color)

    def edited(*_):
        state["error"] = False
        show()

    def refresh():
        if ws.pixels != state["amount"]:
            # The amount changed, as from the toolbar menu. A field without a draft follows it.
            follow = _whole(var.get()) == state["amount"]
            state["amount"] = ws.pixels
            if follow:
                var.set(str(ws.pixels))
        show()

    def save():
        value = _whole(var.get())
        if value is None or not 1 <= value <= MAX_GROW_PIXELS:
            state["error"] = True
            show()
            return
        ws._amount(value)
        card.close()

    ui.follow(body, var, edited)
    field.bind("<Return>", lambda _: save())
    row = cw.frame(body, pady=(10, 0))
    cw.button(row, "Cancel", card.close, fill="x", expand=True)
    ui.tip(cw.button(row, "Set amount", save, tone="go", fill="x", expand=True), hint("grow.set"))
    refresh()
    return refresh


def view(card):
    cw.header(card, "Canvas view")
    ws, key = card.ws, card.ws.document_key

    def choose(value):
        if not card.pinned:
            card.close()
        ws._editor(value, key)

    for label, value in canvas_dropdown.VIEW_ACTIONS:
        b = cw.button(card.body, label, lambda v=value: choose(v), tone="flat", side="top", fill="x", padx=9, pady=2)
        b.configure(anchor="w", width=23)
        ui.tip(b, hint("view.command"))


KEPT_PROMPT = "The prompt you were writing is at the top of History."


def use_prompt(bar, var, value):
    """Put ``value`` in the prompt field ``var``. Text it replaces that History does not hold yet goes to the top of
    History first (``Bar.keep_unsent``). True when it was saved there: then say so with KEPT_PROMPT."""
    kept = bar.keep_unsent(var.get(), value)
    var.set(value)
    return kept


def history(card):
    head = cw.header(card, "Prompt history")
    body = cw.frame(card.body, padx=9, pady=8)
    bar = card.bar
    if not bar.prefs.get("prompts", []):
        cw.label(body, "Prompts will appear here after your first run.", color=cw.DIM, pady=10)
        return None
    entries = []
    cleared = []  # what Clear history took, for Undo while this card is open
    last_width = None

    def show_entries():
        nonlocal last_width
        for text in bar.prefs.get("prompts", []):
            def recall(value=text):
                ws = card.ws
                kept = use_prompt(bar, ws.drafts[ws.mode], value)
                card.close()
                if kept:
                    ws.notice(KEPT_PROMPT)

            b = cw.button(body, " ", recall, tone="flat", side="top", fill="x")
            b.configure(anchor="w", justify="left")
            entries.append((b, text))
        last_width = None

    def clear():
        cleared[:] = bar.clear_prompts()
        for button, _text in entries:
            button.destroy()
        entries.clear()
        clear_button.pack_forget()
        row = cw.frame(body, pady=4)
        cw.label(row, "History cleared.", color=cw.DIM)
        ui.tip(cw.button(row, "Undo", lambda: undo(row), tone="flat", side="right"), hint("history.undo"))

    def undo(row):
        bar.restore_prompts(cleared)
        cleared.clear()
        row.destroy()
        show_entries()
        clear_button.pack(side="right", padx=px(3))
        refresh()

    # In the header row, so a full history still fits the card.
    clear_button = cw.button(head, "Clear history", clear, tone="flat", side="right")
    ui.tip(clear_button, hint("history.clear"))
    show_entries()

    def refresh():
        nonlocal last_width
        # Allow for the frame, padding and a vertical scrollbar on a full history.
        width = min(px(520), card.ws.width - px(90))
        if width != last_width:
            for button, value in entries:
                _text(button, _wrap_label(value, card.bar.fonts.body, width))
            last_width = width

    refresh()
    return refresh


def references(card):
    bar = card.bar
    generate = card.ws.mode == "generate"
    header = cw.header(card, ("Generate" if generate else "Edit") + " references")
    model = cw.button(header, "Model   ▾", lambda: canvas_dropdown.show(card.ws, model), tone="flat", side="right")
    ui.tip(model, lambda _event: about_model(bar))
    area = cw.frame(card.body, padx=11, pady=9)
    description = cw.label(cw.frame(area), "", color=cw.DIM, small=True)
    description.configure(wraplength=px(340), justify="left")
    rows = cw.frame(area, pady=6)
    controls = cw.frame(area)

    def add():
        paths = filedialog.askopenfilenames(parent=card.window, title="Add reference images",
                                           filetypes=(("Images", "*.jpg *.png *.jpeg *.webp"), ("All files", "*.*")))
        if paths:
            bar.references._add_files(paths)

    add_btn = cw.button(controls, "+ Add image", add)
    ui.tip(add_btn, hint("refs.add"))
    clear_btn = cw.button(controls, "Clear list", bar.references._clear, tone="flat")
    ui.tip(clear_btn, hint("refs.clear"))
    cw.button(controls, "Done", card.close, tone="go", side="right")
    last = None

    def refresh():
        nonlocal last
        values = bar.references.current_rows()
        limit, syntax = bar._reference_options(bar.refresher.get())
        text = bar.references.help.cget("text")
        if bar.references.note.winfo_manager():
            text = bar.references.note["text"]
        _text(description, text)
        busy = bar.references.adding or (bar.service.busy() and not only_picks(card.ws))
        add_btn.configure(state="disabled" if busy or len(values) >= limit else "normal")
        clear_btn.configure(state="disabled" if busy or not values else "normal")
        key = tuple(v["id"] for v in values), syntax, busy
        if key == last:
            return
        last = key
        for child in rows.winfo_children():
            child.destroy()
        for index, image in enumerate(values):
            row = cw.frame(rows, pady=2)
            label = bar.references.token(index) + "  " + image["name"]
            ui.tip(cw.label(row, ui.ellipsize(label, bar.fonts.body, px(204))), label)
            remove = cw.symbol_button(row, "×", lambda k=image["id"]: bar.references._remove(k),
                                      side="right", enabled=not busy)
            ui.tip(remove, hint("refs.remove"))
            for delta, label in ((1, "↓"), (-1, "↑")):
                move = cw.symbol_button(row, label, lambda i=index, d=delta: bar.references._move(i, d),
                                        side="right", enabled=not busy and 0 <= index + delta < len(values))
                ui.tip(move, hint("refs.up" if delta < 0 else "refs.down"))

    return refresh


def advanced(card):
    bar, ws = card.bar, card.ws
    mode = ws.mode
    cw.header(card, {"generate": "Generate", "fill": "Edit", "expand": "Expand"}[mode] + " settings")
    area = cw.frame(card.body, padx=11, pady=10)
    values = ws.settings[mode]
    seed = tk.StringVar(area, str(values.get("seed", "Random")))
    avoid = tk.StringVar(area, values.get("negative", ""))
    strength = tk.DoubleVar(area, values.get("strength", 0.7))
    manual = tk.BooleanVar(area, "strength" in values)
    line = cw.frame(area, pady=(0, 7))
    cw.label(line, "Model")
    model = cw.button(line, _method_text(bar, px(246)), lambda: canvas_dropdown.show(ws, model), side="right")
    model.configure(justify="left")
    ui.tip(model, lambda _event: about_model(bar))
    model_row = line
    cloud_needs = "Cloud models need a random seed and an empty Avoid field."
    if mode == "fill":
        cloud_needs += " Leave Change amount off."
    guidance = cw.frame(area, pady=(0, 5))
    note = cw.label(guidance, cloud_needs, small=True, color=cw.DIM)
    note.configure(wraplength=px(320), justify="left")
    # What the model in use leaves out (canvas_reach): its line here, and those settings greyed (round 4 #30).
    unused_row = cw.frame(area, pady=(0, 5))
    unused = cw.label(unused_row, "", small=True, color=cw.WARN)
    unused.configure(wraplength=px(320), justify="left")
    unused_row.pack_forget()
    amount = []  # Change amount's tick and slider
    if mode == "fill":
        line = cw.frame(area, pady=(0, 7))
        amount.append(cw.check(line, "Change amount", manual))
        scale_bar = tk.Scale(line, from_=0.01, to=1.0, resolution=0.01, orient="horizontal", variable=strength,
                             command=lambda _: manual.set(True), length=px(165), highlightthickness=0, bd=0,
                             bg=cw.BG, fg=cw.TEXT, activebackground=cw.MINT, troughcolor=cw.FIELD)
        scale_bar.pack(side="right")
        amount.append(scale_bar)
        for control in amount:
            ui.tip(control, hint("run.amount"))
    row = cw.frame(area)
    cw.label(row, "Seed")
    ui.tip(cw.button(row, "Random", lambda: seed.set("Random"), side="right"), hint("run.random"))
    ui.tip(cw.number(row, seed, width=15, side="right"), hint("run.seed"))
    avoid_title = cw.label(cw.frame(area, pady=(10, 4)), "Avoid")
    avoid_field = cw.entry(cw.frame(area), avoid, width=39, placeholder="Optional. For example: text, people",
                           fill="x", expand=True)
    avoid_field.configure(disabledbackground=cw.FIELD, disabledforeground=cw.DISABLED)
    cw.prompt_tip(avoid_field, hint("run.avoid"))
    card.avoid_field, card.amount_controls, card.unused_line = avoid_field, amount, unused
    refs = cw.frame(area, pady=(8, 0))
    ui.tip(cw.button(refs, "Reference images   +", lambda: ws.panel("references"), tone="flat"),
           hint("card.references"))
    rule = cw.line(area)

    # The menu leaves this inspector open. Refresh only the parts that depend
    # on the model, preserving focus and all the fields the artist is editing.
    last = None

    def refresh():
        nonlocal last
        cloud = canvas_cloud.manual(bar._model())
        show_refs = mode in ("fill", "generate") and (not cloud or bool(bar.references.current_rows())
                                                       or bool(canvas_cloud.reference_limit(bar)))
        reach = canvas_reach.reach(bar, mode)
        key = bar.model_choice.get(), cloud, show_refs, reach
        if key == last:
            return
        last = key
        _text(model, _method_text(bar, px(246)))
        if cloud:
            guidance.pack(after=model_row, fill="x", pady=px((0, 5)))
        else:
            guidance.pack_forget()
        _text(unused, reach.line)
        if reach.line:
            unused_row.pack(after=model_row, fill="x", pady=px((0, 5)))
        else:
            unused_row.pack_forget()
        why = reach.line or ""
        cw.enable(avoid_field, reach.negative, why, ws.notice)
        avoid_title.configure(fg=cw.TEXT if reach.negative else cw.DISABLED)
        for control in amount:
            cw.enable(control, reach.strength, why, ws.notice)
            if isinstance(control, tk.Scale):  # its value stays bright otherwise, as if it still counted
                control.configure(fg=cw.TEXT if reach.strength else cw.DISABLED)
        if show_refs:
            refs.pack(before=rule, fill="x", pady=px((8, 0)))
        else:
            refs.pack_forget()

    def reset():
        seed.set("Random")
        avoid.set("")
        strength.set(0.7)
        manual.set(False)

    def apply_settings():
        try:
            raw = seed.get().strip()
            value = -1 if raw.lower() in ("", "random") else int(raw)
            if not -1 <= value <= 2**32 - 1:
                raise ValueError
        except ValueError:
            ws.notice("Use Random or a seed from 0 to 4294967295.")
            return False
        values.clear()
        if value >= 0:
            values["seed"] = value
        if mode == "fill" and manual.get():
            values["strength"] = strength.get()
        values["negative"] = avoid.get().strip()
        return True

    def done():
        if apply_settings():
            card.close()

    card.apply_settings = apply_settings

    row = cw.frame(area, pady=(6, 0))
    ui.tip(cw.button(row, "Reset", reset), hint("run.reset"))
    cw.button(row, "Done", done, tone="go", fill="x", expand=True)
    refresh()
    return refresh


def settings(card):
    head = cw.header(card, "Settings")
    ui.tip(cw.button(head, "?", lambda: card.bar.open_guide(), tone="flat", side="right"), hint("settings.guide"))
    if canvas_start.setup_here(card.ws) is not None:
        def set_up():
            card.close()  # the setup's card waits while this one is open
            canvas_start.open_setup(card.ws)

        row = cw.button(card.body, canvas_start.MENU, set_up, tone="flat", side="top", fill="x", padx=9, pady=2)
        row.configure(width=25, anchor="w")
        ui.tip(row, hint("setup.open"))

    def about(entry):
        there = entry == "generation" and card.bar.service.app_for(card.ws.mode).settings.remote_fibo
        return hint("settings." + entry).but(GENERATION_THERE if there else None)

    update, is_new = canvas_update.row_words(card.bar)
    for text, target in (("Computer", "engine"), ("Cloud services", "cloud"), ("Manage models", "models"),
                         ("Generation", "generation"), ("Toolbar placement", "layout"), (update, "update"),
                         (HELP_TITLE, "help")):
        row = cw.button(card.body, text + "   ›", lambda k=target: card.ws.panel(k), tone="flat",
                        side="top", fill="x", padx=9, pady=2)
        row.configure(width=25, anchor="w")
        if target == "update" and is_new:
            row.configure(fg=cw.MINT)
        ui.tip(row, lambda _event, entry="computer" if target == "engine" else target: about(entry))
    from . import canvas_results

    # Rate results: the stars and note on the results card, for the artist's own records. The next results card
    # follows it (the panel cannot open while results wait).
    bar = card.bar
    cw.line(card.body)
    area = cw.frame(card.body, padx=10, pady=(0, 8))
    rate = tk.BooleanVar(area, canvas_results.rating_on(bar))

    def change():
        bar.prefs[canvas_results.RATE_RESULTS] = bool(rate.get())
        bar._save_prefs()

    ui.tip(cw.check(cw.frame(area), canvas_results.RATE_TITLE, rate, change), hint("settings.rate"))
    line = cw.label(cw.frame(area), canvas_results.RATE_LINE, color=cw.DIM, small=True)
    line.configure(wraplength=px(240), justify="left")
    hints_choice(card)
    interface_size(card)


def hints_choice(card):
    """Settings > Hints: with pictures, words only or none, kept in bar.json and followed at once (ui.set_hints)."""
    bar = card.bar
    row = cw.frame(cw.frame(card.body, padx=10, pady=(0, 8)))
    cw.label(row, HINTS_TITLE)

    def current():
        kind = bar.prefs.get("hints")
        return kind if kind in ui.TIP_KINDS else ui.TIP_KINDS[0]

    def apply(kind):
        bar.prefs["hints"] = kind
        bar._save_prefs()
        ui.set_hints(bar.root, kind)
        _text(button, HINT_KINDS[kind] + "   ▾")

    button = _choice(row, lambda: HINT_KINDS[current()], lambda: [(words, kind) for kind, words in HINT_KINDS.items()],
                     apply)
    ui.tip(button, hint("settings.hints"))
    card.hints_choice = button


def interface_size(card):
    """Settings > Interface size: Automatic (the screen's scale) or a fixed size, kept in bar.json and used from the
    next start, when the fonts, toolbars and cards are made at that size (scale.setup)."""
    bar = card.bar
    cw.line(card.body)
    row = cw.frame(cw.frame(card.body, padx=10, pady=(0, 8)))
    cw.label(row, INTERFACE_TITLE)
    current = {"value": scale.chosen(bar.prefs)}

    def apply(value):
        if value == current["value"]:
            return
        current["value"] = value
        if value == "auto":
            bar.prefs.pop(scale.INTERFACE_SIZE, None)
        else:
            bar.prefs[scale.INTERFACE_SIZE] = value
        bar._save_prefs()
        _text(button, scale.label(value) + "   ▾")
        card.ws.notice(INTERFACE_NEXT)

    button = _choice(row, lambda: scale.label(current["value"]),
                     lambda: [(scale.label(v), v) for v in ("auto", *scale.SIZES)], apply)
    ui.tip(button, hint("settings.size"))
    card.interface_size = button
    return button


def layout(card):
    ws, bar = card.ws, card.bar
    cw.header(card, "Toolbar placement")
    area = cw.frame(card.body, padx=10, pady=10)
    cw.label(cw.frame(area), "Dock the toolbar or drag any group freely.", color=cw.DIM, small=True)
    grid = cw.frame(area, pady=9)
    for j in range(3):
        row = cw.frame(grid)
        for i in range(3):
            def dock(x=i, y=j):
                ws.pins["operations"] = [x / 2, y / 2]
                ws._save()

            b = cw.button(row, ("↖↑↗", "←✥→", "↙↓↘")[j][i], dock, fill="x", expand=True, pady=2)
            b.configure(width=5)
            ui.tip(b, hint("layout.place"))
    remember = tk.BooleanVar(area, ws.remember)
    compact = tk.BooleanVar(area, bar.prefs.get("canvasCompact", False))

    def change():
        bar.prefs["canvasRemember"] = ws.remember = remember.get()
        bar.prefs["canvasCompact"] = compact.get()
        ws._save()

    ui.tip(cw.check(cw.frame(area), "Compact toolbar", compact, change), hint("layout.compact"))
    ui.tip(cw.check(cw.frame(area), "Remember positions", remember, change), hint("layout.remember"))
    restore = cw.button(cw.frame(area, pady=(7, 0)), "Restore default positions", lambda: ws.reset("", all_bars=True),
                        tone="active", fill="x", expand=True)
    ui.tip(restore, hint("layout.restore"))
