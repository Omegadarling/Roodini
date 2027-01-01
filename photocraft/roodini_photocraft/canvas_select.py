# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Select toolbar and a document-keyed preview for picking and refining a mask."""

from __future__ import annotations

import threading
import tkinter as tk

from PIL import Image, ImageDraw, ImageFilter

from . import canvas_say, canvas_start, later, outcome, point_at, quick_mask, ui, whats_next
from . import canvas_widgets as cw
from .bridge import helper_tab
from .control import TOO_OLD
from .howto import hint
from .local_removal import _dilate
from .pick_queue import Pick
from .right_tab import run_if
from .scale import px
from .selection import PICK_STALE, PICTURE_CHANGED, STALE, TAKES, active, key_for, saved_depth
from .selection_advice import picture_key
from .tips import NO_PICTURE
from .wevisone import DEEPEST

VIEWS = ("Overlay", "Matte", "Split")
ui.ICONS.setdefault("canvas-point", [("path", "M3 3L21 11L13 13L11 21Z")])
# A mask draft belongs to one picture at one canvas size (picture_key). Another one in front starts over.
OTHER_PICTURE = "PhotoCraft shows another picture or canvas size now. Press Refresh to start again."
# A pick made in the Refine card's preview: the card stays open while the model looks, and says what went wrong.
FINDING = "Finding the object…"
FINDING_WAIT = "Wait until the object is found."
# The selection a mask tool showed went away in PhotoCraft (Deselect), with nothing changed in the card.
GONE = "Nothing is selected any more. Select something in PhotoCraft, or pick an object in this preview."
PICK_OBJECT = "Pick an object"
# What a pick made in the Refine card says when the picture or its selection changed meanwhile: its dot or box is as
# good as before, so the card's button takes it again.
PICK_AGAIN = (STALE, PICK_STALE, PICTURE_CHANGED)
NO_SELECTION_YET = "Make a selection first. Click an object in the preview to select it."
MASK_TOOLS = ("paint", "erase", "add", "subtract", "mask", "overlay")
# A rough marquee or lasso made in PhotoCraft becomes the exact object in it, as Make exact does (_inside, exact.py).
INSIDE = "Select what is inside my selection"
NO_ROUGH = "Draw a rough selection around the object in PhotoCraft first, with the marquee or the lasso."
# PhotoCraft's own Selection Brush, which shows the selection in colour on the picture (_brush).
BRUSH = "Brush on the picture"
PREVIEW = (282, 172)  # the Refine card's preview, design pixels
BRUSH_ON = "PhotoCraft's Selection Brush is on. Paint on the picture to add to the selection."
# The Refine card's hint while the picture itself takes the dot or the box too (canvas_pick).
ON_PICTURE = {"click": "Click the object on the picture or in this preview.",
              "box": "Drag a box around the object on the picture or in this preview."}


def _document(bar):
    pc = bar.watcher.snapshot()
    if not pc.get("connected") or pc.get("waiting") or not pc.get("documentKey"):
        raise ValueError(NO_PICTURE)
    if bar.service.busy() or bar.service.layers:
        raise ValueError("Finish the current job or review its results first.")
    return pc


def _run(card, work, ready):
    """No editor I/O on Tk's event loop. Closing a card drops pending UI callbacks."""
    def done(result, error):
        if getattr(card, "closed", False) or not card.body.winfo_exists():
            return
        try:
            ready(result, error)
        except (ValueError, RuntimeError) as exc:
            card.ws.notice(outcome.refusal(exc))

    def worker():
        try:
            result = work()
        except Exception as exc:  # noqa: BLE001 - surface bridge or model errors in the card
            card.bar.call_soon(done, None, str(exc))
        else:
            card.bar.call_soon(done, result, "")

    threading.Thread(target=worker, daemon=True, name="Roodini selection").start()


def _request(bar, action, key, target=None, operation=None):
    """The Select job's parameters. ``operation``: this one instead of the Select bar's Replace, Add or Subtract."""
    pc = _document(bar)
    view = bar.select_view_panel
    operation = operation or view.operation
    if key != pc["documentKey"]:
        raise ValueError(STALE)
    if operation == "subtract" and not pc.get("selection"):
        raise ValueError("Make a selection before subtracting from it.")
    query = view.query.get().strip() if action == "describe" else ""
    if action == "describe" and not 1 <= len(query) <= 500:
        raise ValueError("Describe the object in 1–500 characters or use the point or box tool.")
    params = {"key": key, "action": action, "operation": operation, "query": query, "whole": view.whole.get()}
    if action in ("box", "click"):
        params["point" if action == "click" else "box"] = target
    if action == "click":
        params["depth"] = saved_depth(view.depth.get())
    return params


def _when_it_is_here(ws, words, operation):
    """Select's part has come: this card looks for the words that waited, or the line of picks, where it is gone."""
    still = ws.bar.select_view_panel.query.get().strip() == words
    if ws.mode == "select" and ws.main is not None and not _slim(ws) and still:
        _submit(ws.main, "describe", ws.bar.watcher.snapshot().get("documentKey"), operation=operation)
    else:
        ws.picks.add(Pick("describe", operation, words=words))


def _submit(card, action, key, target=None, operation=None):
    bar = card.bar
    ws = card.ws
    if getattr(ws, "_selecting", False):
        return
    if action == "describe":
        from . import part_wait  # it stands on the cards

        words, how = bar.select_view_panel.query.get().strip(), operation or bar.select_view_panel.operation
        if words and part_wait.hold(ws, "select", "select", lambda _how: _when_it_is_here(ws, words, how)):
            ws.sync()
            return
    if (action == "box" and (operation or bar.select_view_panel.operation) == "replace"
            and point_at.as_drawn(ws, action, target)):
        ws.panel(None)
        ws.picks.add(Pick("rect", target=target))
        ws.sync()
        return

    def asked():
        """The request, with the thing that Edit's words name where they point at it (point_at): a click means that,
        as on the picture itself."""
        found, named = _request(bar, action, key, target, operation), ""
        if action == "click" and found["operation"] == "replace":
            named = point_at.named(ws, target, found["depth"])
        return {**found, "named": named} if named else found

    try:
        params = asked()
    except ValueError as exc:
        ws.notice(outcome.refusal(exc))
        return

    def ready(_result, error):
        if getattr(ws, "_selecting", None) is not params:
            return
        ws._selecting = None
        if error:
            raise ValueError(error)
        if params != asked():
            raise ValueError("You changed an option. Press Select again.")
        # A stroke may have been added while the editor was preparing its preview.
        panel = getattr(ws, "_refiner", None)
        if panel and not panel.can_leave():
            return
        begin(panel)

    def begin(panel):
        try:
            bar.service.start("select", params)
        except later.Reading:
            ws.later.wait(lambda: begin(panel))
            return
        if action == "describe":
            ws._searched = params["query"], bar.service.state.snapshot().get("serial")
        if panel is not None and panel.card is card and action in ("click", "box"):
            panel.begin_pick()  # the card stays, and says under its preview what went wrong
        else:
            ws.panel(None)
        ws.sync()

    ws._selecting = params
    card.selection_request = params
    _run(card, lambda: bar.service.selection_preview(key), ready)


def _found(ws, words):
    """Whether ``words`` are those of the last search by words, and that search found something: they stay in the box,
    selected as soon as the keyboard comes there, so that typing replaces them. After a miss they are left to edit."""
    text, serial = getattr(ws, "_searched", ("", None))
    st = ws.bar.service.state.snapshot()
    if st.get("serial") == serial and st.get("state") not in ("running", "done"):
        ws._searched = "", None
        return False
    return bool(text) and words == text


def _say(line, lacks, item, on=True):
    """Show what the last pick or search left to say (``item``, canvas_say.told, or None) on ``line``, beside the
    card's own line about Select's engine and model (``lacks``, canvas_start.select_offer). Where a pick failed for
    want of one of them, that line alone says so from then on, with the button that gets it. True once nothing is
    missing any more (it came, or Select runs on another computer since): the same pick can go again."""
    item = item or {}
    stands = lacks(told=item.get("text") == outcome.SELECT_NO_MODEL, on=on)
    if stands and stands in item.get("actions", ()):
        item["lacked"] = True
    line.show(item if item and not item.get("lacked") else None)
    return bool(item.get("lacked")) and not stands


def _open(card, tool):
    ws = card.ws
    preview = getattr(ws, "_refiner", None)
    if preview:
        preview.choose(tool)
    else:
        ws._pick_tool = tool
        ws.panel("refine")


def _inside(card):
    """Select what is inside my selection: the exact object in it replaces it, as Make exact does on the slim bar and on
    the Remove bar. It runs in line with the picks, and this card's line says what became of it."""
    card.ws.invoke("exact", None, None)


def _brush(card, action="add"):
    """PhotoCraft's Selection Brush, as the Remove bar's brush and eraser switch it on: adding, also while nothing is
    selected yet, or taking away ("subtract"). The Refine card goes first (it asks to keep a draft), so the picture
    takes PhotoCraft's brush, not Roodini's arrow."""
    ws, key = card.ws, card.bar.watcher.snapshot().get("documentKey")
    if not key:
        ws.notice(NO_PICTURE)
        return
    if card.bar.watcher.snapshot().get("brushless") is True:
        ws.notice(TOO_OLD)  # and not that it is on
        return
    if getattr(ws, "_refiner", None) is not None:
        if not ws._refiner.can_leave():
            return
        ws.panel(None)
    ws.invoke(action, None, None)
    if not _slim(ws):  # the slim bar's line says what to do with it
        good = getattr(ws, "_good_news", None)
        (good if callable(good) else ws.notice)(BRUSH_ON)


def takes(card, parent, moved=None, *, small=False, **pack):
    """The slider that says how much a click takes, from the whole thing to the smallest part, with its words beside
    it: on the slim bar and on Select's card. ``moved`` is called when the artist has moved it."""
    depth, row = card.bar.select_view_panel.depth, cw.frame(parent, **pack)
    before = cw.label(row, "A click takes", color=cw.DIM)
    slider = cw.Steps(row, depth, DEEPEST, moved, wide=120 if small else 170, padx=(5, 5))
    words = cw.label(row, "")

    def say(*_changed):
        words.configure(text=TAKES[saved_depth(depth.get())])

    ui.follow(words, depth, say)
    say()
    for widget in (before, slider, words):
        ui.tip(widget, hint("select.depth"))
    return slider


def _slim(ws):
    """Whether Select shows as the slim bar of the new Select (Workspace.slim); stand-ins of the workspace lack it."""
    slim = getattr(ws, "slim", None)
    return callable(slim) and slim() is True


def _highlight(btn, selected):
    btn.configure(bg=cw.ACTIVE if selected else cw.FACE, fg=cw.MINT if selected else cw.TEXT)


def build(card):
    """Select's card, with its preview, wherever the slim bar of the new Select cannot show (canvas_select_bar)."""
    from . import canvas_select_bar

    bar, ws = card.bar, card.ws
    if _slim(ws):
        return canvas_select_bar.build(card)
    view = bar.select_view_panel
    small = ws.width < px(800)
    area = cw.frame(card.body, padx=10, pady=13)
    row = cw.frame(area)
    cw.label(row, "⠿", color=cw.DIM)
    # The first example that fits the box whole: the small card shows the example alone, another font a shorter one.
    entry = cw.entry(row, view.query, width=23 if small else 30, expand=True, fill="x",
                     placeholder=("What to select? For example: the red cup", "What to select? For example: a cup",
                                  "For example: the red cup"))
    cw.prompt_tip(entry, hint("select.words"))
    cw.select_on_click(entry, lambda: _found(ws, view.query.get().strip()))
    for mode, icon, about in (("click", "canvas-point", "select.point"), ("box", "selection", "select.box")):
        btn = cw.button(row, "", lambda mode=mode: _open(card, mode), icon=icon)
        ui.tip(btn, hint(about))

    if small:
        row = cw.frame(area, pady=(6, 0))
    choices = {}
    for op in ("replace", "add", "subtract"):
        def pick(op=op):
            view._operation(op)
            refresh()

        choices[op] = cw.button(row, op.title(), pick, expand=True, fill="x", padx=1)
        about = hint("select." + op)
        ui.tip(choices[op], about.but(about.split(" Quicker:")[0]))  # the preview knows no Shift and no Alt
    row = takes(card, area, small=small, pady=(6, 0)).master
    if small:
        row = cw.frame(area, pady=(6, 0))
    offers = whats_next.add(card, row, side="right", padx=1)
    cw.line(area).configure(width=px(270 if small else 630))
    row = cw.frame(area)
    whole = cw.check(row, "Include attached parts", view.whole.var)
    ui.tip(whole, hint("select.whole"))
    overlay = cw.button(row, "Overlay", lambda: _open(card, "overlay"), icon="canvas-eye", fill="x", expand=True)
    ui.tip(overlay, hint("select.overlay"))
    if small:
        row = cw.frame(area, pady=(6, 0))
    ui.tip(cw.button(row, "Refine mask", lambda: _open(card, "mask"), icon="canvas-brush", fill="x", expand=True),
           hint("select.refine"))

    def select(_event=None):
        """Enter and Select. With words, always a search of the whole picture for them, whatever dot or box the Refine
        card holds. Without, the dot or box made there, or the arrow to make one with (also after a miss)."""
        if _event is not None and not ui.enter_counts(entry):
            return "break"  # held down since the press that led here
        panel, words = getattr(ws, "_refiner", None), view.query.get().strip()
        if panel and not words and panel.tool in ("box", "click") and panel.fresh:
            panel.submit()
        elif panel and not panel.can_leave():
            return "break"
        elif not words:
            _open(card, "click")
        else:
            if panel:
                panel.forget()
            _submit(card, "describe", state["key"])
        return "break"

    go = cw.button(row, "Select", select, tone="go", icon="selection", fill="x", expand=True)
    ui.tip(go, hint("select.go"))
    # A rough selection made in PhotoCraft: the exact object inside it, or PhotoCraft's brush to refine it. One row;
    # on a small card the brush shows its icon alone (its words are in the tip).
    row = cw.frame(area, pady=(6, 0))
    inside = cw.button(row, INSIDE, lambda: _inside(card), icon="selection", fill="x", expand=True)
    ui.tip(inside, hint("select.exact"))
    brush = cw.button(row, "" if small else BRUSH, lambda: _brush(card), icon="canvas-brush")
    ui.tip(brush, hint("select.brush"))
    entry.bind("<Return>", select)
    entry.bind("<KP_Enter>", select)
    state = {"key": "", "op": ""}
    lacks = canvas_start.select_offer(card, area, small=small, pady=(8, 0))
    # What the last Select said (canvas_say): a miss with Draw a box, or closing words worth keeping; and how the
    # search for what is inside the selection goes, which is a pick and so has no card with a Cancel of its own.
    said = canvas_say.Line(area, ws, local={"again": lambda: canvas_select_bar.try_again(ws) or select(),
                                            "box": lambda: _open(card, "box"),
                                            canvas_select_bar.CANCEL: lambda: ws.escape()},
                           pack={"fill": "x", "pady": (8, 0)})

    def refresh():
        if _say(said, lacks, canvas_say.here(ws)):
            ws.told = None  # over, also where the toolbars cannot tell later on
        _found(ws, "")  # notes a search that missed, before another job's outcome takes its place
        pc = bar.watcher.snapshot()
        state["key"] = pc.get("documentKey")
        if state["op"] != view.operation:
            state["op"] = view.operation
            for op, button in choices.items():
                _highlight(button, view.operation == op)
        why = cw.blocked(bar.service, pc) or quick_mask.reason(pc) or (
            "Wait for the current selection to finish." if getattr(ws, "_selecting", None) else "")
        for button in (go, overlay, brush):
            cw.enable(button, not why, why, ws.notice)
        why = why or ("" if pc.get("selection") else NO_ROUGH)
        cw.enable(inside, not why, why, ws.notice)
        offers(pc)

    def cleanup():
        # A layout change rebuilds the fields in the same card. Its preview
        # request must still be allowed to finish against the original key.
        if getattr(card, "closed", True):
            ws._selecting = None

    card.field = entry
    card.numeric_fields = []
    card.cleanup = cleanup
    refresh()
    return refresh


def _mask(base, strokes, grow, feather, scale=1.0):
    """Strokes are normalized so preview edits map back to document pixels."""
    mask = base.copy()
    if strokes:
        paint = ImageDraw.Draw(mask)
        for color, radius, points in strokes:
            r = max(1, round(radius * scale))
            pts = [(round(x * (mask.width - 1)), round(y * (mask.height - 1))) for x, y in points]
            if len(pts) > 1:
                paint.line(pts, fill=color, width=2 * r + 1, joint="curve")
            for x, y in (pts[0], pts[-1]):
                paint.ellipse((x - r, y - r, x + r, y + r), fill=color)
    if grow:
        mask = _dilate(mask, round(grow * scale))
    if feather:
        mask = mask.filter(ImageFilter.GaussianBlur(feather * scale))
    return mask


def _composite(source, matte, mode):
    if mode == "Matte":
        return matte
    if mode == "Split":
        image = source.copy()
        split = image.width // 2
        image.paste(matte.crop((split, 0, *image.size)), (split, 0))
        ImageDraw.Draw(image).line((split, 0, split, image.height), fill=cw.MINT)
        return image
    image = source.copy()
    image.paste(cw.MINT, (0, 0, *image.size), matte.point(lambda p: round(p * 0.45)))
    return image


def _is(view, index, key) -> bool:
    return (view.get("session") or {}).get("active") == index and key_for(index, view.get("document") or {}) == key


def _apply(service, key, mask):
    """Load the complete draft as one undoable selection, never painting a layer."""
    if not mask.getbbox():
        raise ValueError("The draft is empty. Undo a stroke or reset the mask.")
    if not later.take(service._operation_lock):
        raise RuntimeError("PhotoCraft is busy. Try again in a moment.")
    try:
        if service.busy() or service.layers:
            raise ValueError("Finish the current job or review its results first.")
        selection, client = service.selection, service.client
        bridge = selection.bridge
        index, doc = active(client, key)
        if mask.size != (doc["width"], doc["height"]) or not doc.get("hasSelection"):
            raise ValueError(STALE)
        guide = Image.new("RGBA", mask.size, "white")
        guide.putalpha(mask)
        # Keep the normal mask filename. Watcher deliberately ignores these
        # scratch tabs, and a reordered tab must never become a close target.
        before = {d.get("name") for d in bridge.documents()}
        name = ""

        def our_copy():
            if not name:
                return None
            copies = [d["index"] for d in bridge.documents() if d.get("name") == name]
            return copies[0] if len(copies) == 1 else None

        try:
            scratch, layer = bridge._open(guide, "mask")
            candidates = [d["name"] for d in bridge.documents()
                          if helper_tab(d.get("name"), "mask") and d["name"] not in before]
            name = candidates[0] if len(candidates) == 1 else ""
            if (scratch == index or scratch != our_copy() or bridge.session().get("active") != scratch
                    or key_for(index, client.run("document.inspect", document=index)) != key):
                raise ValueError(STALE)
            client.run("document.activate", document=index)
            if our_copy() != scratch:
                raise ValueError(STALE)
            went_in, _ = run_if(client, lambda now: _is(now, index, key), "select.loadSelection",
                                channel="transparency", document=scratch, layer=layer, operation="new")
            if not went_in:  # they have gone to another photo
                raise ValueError(STALE)
            selection.remember_import(index, doc, mask)
        finally:
            copy = our_copy()
            if copy is not None and copy != index:
                bridge._close(copy)
    finally:
        service._operation_lock.release()


def _slider(parent, name, limit, step, panel):
    row = cw.frame(parent, pady=2)
    cw.label(row, name, color=cw.DIM).configure(width=8, anchor="w")
    var = tk.DoubleVar(row, 0)
    track = tk.Canvas(row, width=px(134), height=px(26), bg=cw.BG, bd=0, highlightthickness=1,
                      highlightbackground=cw.BG, highlightcolor=cw.MINT, cursor="hand2", takefocus=1)
    track.pack(side="left", fill="x", expand=True)
    number = cw.label(row, "")
    number.configure(bg=cw.FACE, width=7, pady=px(4))

    def paint(*_):
        n = var.get()
        number.configure(text=f"{n:g} px")
        end, middle = px(10), px(13)
        x = end + (track.winfo_width() - 2 * end) * n / limit
        track.delete("all")
        track.create_line(end, middle, track.winfo_width() - end, middle, fill=cw.LINE, width=px(3))
        track.create_line(end, middle, x, middle, fill=cw.MINT, width=px(3))
        track.create_oval(x - px(6), middle - px(6), x + px(6), middle + px(6), outline=cw.MINT, width=px(2),
                          fill=cw.TEXT)

    def move(n):
        if panel.saving or (panel.loading and not panel.following) or panel.base is None:
            return
        var.set(min(limit, max(0, round(n / step) * step)))
        panel.draw()

    def drag(e):
        track.focus_set()
        move((e.x - px(10)) * limit / max(1, track.winfo_width() - 2 * px(10)))

    ui.follow(row, var, paint)
    track.bind("<Configure>", paint)
    track.bind("<Button-1>", drag)
    track.bind("<B1-Motion>", drag)
    track.bind("<Left>", lambda _: move(var.get() - step))
    track.bind("<Right>", lambda _: move(var.get() + step))
    paint()
    return var


def refine(card):
    panel = _Refiner(card)
    card.ws._refiner = panel
    card.cleanup = panel.close
    panel.choose(getattr(card.ws, "_pick_tool", "mask"))
    return panel.refresh


def _bounds(pc):
    return tuple(pc.get("selection") or ())


def _preview(service, key, show_mask, read=True):
    """(picture, mask, mask at preview size, scale) for the refine preview of ``key``. Runs off Tk's thread. With
    ``read`` False nothing is read in PhotoCraft, and ValueError(STALE) says that the preview needs a fresh read."""
    service.selection_preview(key, show_mask=show_mask, read=read)
    sel = service.selection
    source, matte = sel.source, sel.matte if sel.matte_key == key else None
    if (sel.key != key or source is None or (show_mask and matte is None)
            or (matte is not None and matte.size != source.size)):
        raise ValueError(STALE)
    room = px(PREVIEW)
    scale = min(room[0] / source.width, room[1] / source.height)
    size = tuple(max(1, round(n * scale)) for n in source.size)
    pic = source.resize(size, Image.Resampling.LANCZOS)
    alpha = None if matte is None else matte.resize(size, Image.Resampling.LANCZOS)
    return pic, matte, alpha, scale


class _Refiner:
    def __init__(self, card):
        self.card, self.bar, self.ws = card, card.bar, card.ws
        self.key, self.tool, self.mode = "", "", "Overlay"
        self.base = self.photo = self.source = self.target = self.origin = None
        self.loading = self.saving = False
        # The draft (strokes and sliders) belongs to the picture the preview was read from (picture_key), never to one
        # layer or revision of it. After a layer click, a stroke or a new selection in PhotoCraft ``follow`` looks at
        # the picture again without reading it; when it needs a fresh read the preview is ``outdated`` until Refresh.
        # ``checked`` is the last document key looked at, ``waiting`` a tool chosen during that look.
        self.picture = self.bounds = self.checked = self.waiting = None
        self.outdated = self.following = False
        # ``picking``: the select job of a pick made here runs (begin_pick); the card waits for it, and ``note`` keeps
        # its error under the preview until the next click, ``told`` the same with its buttons (canvas_say) where some
        # help. ``leaving``: the pick worked and the card closes.
        self.picking = self.leaving = False
        self.note, self.told = "", None
        # ``on_canvas``: the picture itself takes the dot or the box too (canvas_pick.PicturePicker sets it).
        self.on_canvas = False
        self.strokes = []
        cw.header(card, "Refine mask")
        area = cw.frame(card.body, padx=10, pady=(2, 10))
        row = cw.frame(area, pady=(0, 7))
        self.views = {name: cw.button(row, name, lambda m=name: self.view(m), fill="x", expand=True, padx=1)
                      for name in VIEWS}
        for name, btn in self.views.items():
            ui.tip(btn, hint("refine." + name.lower()))
        self.preview = tk.Canvas(area, width=px(PREVIEW[0]), height=px(PREVIEW[1]), bg="#0c151a", bd=0,
                                 highlightthickness=0, cursor="crosshair")
        self.preview.pack()
        self.preview.bind("<ButtonPress-1>", self.press)
        self.preview.bind("<B1-Motion>", self.drag)
        self.preview.bind("<ButtonRelease-1>", self.release)
        # Include focus on sliders or toolbar buttons. Card.close would drop every stroke.
        getattr(card, "window", self.preview).bind("<Escape>", self._escape_panel)
        card.own_escape = self._escape_panel
        self.hint = cw.label(area, "", small=True, color=cw.DIM, side="top", pady=3)
        self.hint.configure(wraplength=px(PREVIEW[0]), justify="center")
        self.adjust = cw.frame(area)
        row = cw.frame(self.adjust, pady=(0, 4))
        self.tools = {}
        for tool, icon in (("paint", "canvas-brush"), ("erase", "canvas-erase")):
            self.tools[tool] = cw.button(row, "", lambda t=tool: self.choose(t), icon=icon, padx=1)
        for name, tool in (("+ Point", "add"), ("− Point", "subtract")):
            self.tools[tool] = cw.button(row, name, lambda t=tool: self.choose(t), fill="x", expand=True, padx=1)
        for tool, btn in self.tools.items():
            ui.tip(btn, hint("refine." + tool))
        ui.tip(cw.button(row, "", self.undo, icon="canvas-undo", padx=1), hint("refine.undo"))
        self.grow = _slider(self.adjust, "Grow", 32, 1, self)
        self.feather = _slider(self.adjust, "Feather", 16, 0.5, self)
        for row, name in zip(self.adjust.winfo_children()[-2:], ("grow", "feather"), strict=True):
            ui.tip(row, hint("refine." + name))
        self.footer = cw.frame(area, pady=(6, 0))
        ui.tip(cw.button(self.footer, "Reset", self.reset, expand=True, fill="x"), hint("refine.reset"))
        self.apply = cw.button(self.footer, "Apply mask", self.submit, tone="go", fill="x", expand=True)
        from .howto import Hint

        # The green button does something else as long as it is called something else (_controls).
        about, first = hint("refine.apply"), {
            "Select object": Hint("Selects what you clicked or boxed in the preview. One Undo in PhotoCraft takes it "
                                  "back.", "Select the object", topic="select"),
            PICK_OBJECT: Hint("Then click the object in the preview.", "Pick an object", topic="select"),
            "Refresh": Hint("Reads the picture again. Your corrections stay.", "Refresh", topic="select-edges")}
        ui.tip(self.apply, lambda _event: first.get(self.apply.cget("text"), about))
        self.lacks = canvas_start.select_offer(card, area, small=True, before=self.footer)
        self.said = canvas_say.Line(area, self.ws, local={"again": self.again, "box": lambda: self.choose("box")},
                                    pack={"fill": "x", "before": self.footer}, wrap=px(PREVIEW[0] - 54),
                                    on_close=self.forget)

    @property
    def dirty(self):
        return bool(self.strokes or self.grow.get() or self.feather.get())

    @property
    def fresh(self):
        """Whether the dot or box made here can be looked for as it is: not one that found nothing, which would only
        miss again until the next click or box."""
        return bool(self.target) and (not self.note or self.note in PICK_AGAIN)

    def can_leave(self, *, discard=False):
        """Keep this draft until Apply, Reset or explicit dismissal."""
        if self.saving:
            self.ws.notice("Wait for the mask to finish applying.")
            return False
        self.refresh()  # Another picture or canvas size drops the old draft.
        if self.dirty and not discard:
            self.ws.notice("Apply or reset your mask adjustments first.")
            return False
        return True

    def close(self):
        if getattr(self.ws, "_selecting", None) is getattr(self.card, "selection_request", None):
            self.ws._selecting = None
        self.ws._refiner = None
        self.ws._pick_tool = "mask"
        self.base = self.photo = self.source = None
        self.strokes.clear()
        self._follow_arrow()

    def _follow_arrow(self):
        """The picture takes picks only while this card's arrow is on: tell the picker at once, not at the next look,
        so that no click meant for PhotoCraft lands on Roodini's window after the arrow went off."""
        picker = getattr(self.ws, "picker", None)
        if picker is not None:
            try:
                picker.update()
            except tk.TclError:
                pass

    def view(self, mode):
        self.mode = mode
        for name, btn in self.views.items():
            _highlight(btn, mode == name)
        self.draw()

    def choose(self, tool):
        if self.picking:
            return  # the pick made here is still being looked for
        if self.loading or self.saving:
            if self.following:
                self.waiting = tool  # chosen during a quiet look at the picture: taken as soon as it ends
            return
        self.refresh()
        if self.following:
            self.waiting = tool
            return
        if self.dirty and tool in ("click", "box"):
            self.ws.notice("Apply or reset the draft before picking another object.")
            return
        pc = self.bar.watcher.snapshot()
        key = pc.get("documentKey")
        if tool in MASK_TOOLS and not pc.get("selection"):
            # Every mask tool needs PhotoCraft's selection: reading the picture for one without it never works.
            if self.dirty:
                # The pick tool would hide the kept strokes and then refuse a pick because of them. The draft stays
                # on show and waits for a selection, as the hint says.
                self.ws.notice(self._changed(pc))
                return
            self.ws.notice(NO_SELECTION_YET)
            tool = "click"
        elif tool in ("mask", "overlay"):
            self.mode = "Overlay" if tool == "overlay" else "Matte"
            tool = "paint"
        picking = tool in ("click", "box")
        self.note = ""  # the last pick's outcome goes with its dot
        self.tool, self.target, self.origin = tool, None, None
        if picking:
            self.mode = "Overlay"
            self.adjust.pack_forget()
        elif not self.adjust.winfo_manager():
            self.adjust.pack(before=self.footer, fill="x")
        for name, btn in self.tools.items():
            _highlight(btn, tool == name)
        self.view(self.mode)
        # A tool chosen here reads an outdated preview again (the draft stays on it), as Refresh does.
        if self.source is None or (not picking and self.base is None) or (key and self.key != key):
            self.read(key)
        self._follow_arrow()

    def read(self, key):
        try:
            pc = _document(self.bar)
            if pc["documentKey"] != key:
                raise ValueError(STALE)
        except ValueError as exc:
            self.message(str(exc))
            return
        self.loading = True
        self.key = self.checked = key
        self.outdated = False
        self.base = self.source = None
        self.message("Reading the canvas…")
        service = self.bar.service
        show_mask = self.tool not in ("click", "box")
        picture, bounds = picture_key(pc), _bounds(pc)

        def ready(result, error):
            self.loading = False
            if picture != self.picture:
                self.reset()  # nothing of another picture fits this one
            if error or key != self.bar.watcher.snapshot().get("documentKey"):
                self.message(error or STALE)  # the draft for this picture stays: Refresh reads it again
                return
            self.picture, self.bounds = picture, bounds
            self.source, self.base, self.alpha, self.scale = result
            self.draw()

        _run(self.card, lambda: _preview(service, key, show_mask), ready)

    def follow(self, key):
        """Look at the same picture again without reading anything in PhotoCraft. When the preview still shows it (only
        the active layer changed), the preview, the mask and the draft go on as they are and Apply works. Otherwise the
        preview is ``outdated``: the hint says what changed, and Refresh reads the picture again."""
        self.loading = self.following = True
        self.checked = key
        self._controls()
        service = self.bar.service
        show_mask = self.base is not None or self.tool not in ("click", "box")
        bounds = _bounds(self.bar.watcher.snapshot())

        def ready(result, error):
            self.loading = self.following = False
            if not error and key == self.bar.watcher.snapshot().get("documentKey"):
                self.key, self.bounds = key, bounds
                self.source, self.base, self.alpha, self.scale = result
                self.outdated = False
            else:
                self.outdated = True
            self.draw()
            tool, self.waiting = self.waiting, None
            if tool:
                self.choose(tool)

        _run(self.card, lambda: _preview(service, key, show_mask, read=False), ready)

    def begin_pick(self):
        """The select job of the dot or box made here has started (_submit): wait for it with the card open."""
        self.picking, self.note = True, ""
        self.draw()

    def pick_on_picture(self, tool, target):
        """A click (``tool`` "click", a point) or a box on the picture itself (canvas_pick), in fractions of the
        picture as this preview gives them: the same pick as one made here, started at once. Its dot or box shows
        here and on the picture; after a miss the card stays open and says so, as for a pick made here."""
        if self.picking or self.saving or self.source is None or (self.loading and not self.following):
            return False
        if self.dirty:
            self.ws.notice("Apply or reset the draft before picking another object.")
            return False
        self.tool, self.target, self.origin, self.note = tool, tuple(target), None, ""
        self.draw()
        self.submit()
        return True

    def missed_on_picture(self, text):
        """A click beside the picture, or a box with none of it inside: nothing is looked for, and the hint says so in
        orange until the next click."""
        if self.picking or self.saving or self.source is None:
            return
        self.target = self.origin = None
        self.note, self.told = text, None
        self.draw()

    def _pick_ended(self):
        """While the pick made here runs, nothing. Once it ended: it worked, and the card closes as it did before; it
        failed, and its message stays under the preview with the dot or box until the next click; it was cancelled,
        and the dot or box stays (the toolbars' notice says so)."""
        st = self.bar.service.state.snapshot()
        if st.get("state") == "running":
            return
        self.picking = False
        if st.get("kind") == "select" and st.get("state") == "done":
            self.leaving = True
            self.card.close()
            return
        if st.get("kind") == "select" and st.get("state") == "error":
            self.note = st.get("message") or "The operation failed."
            actions, detail = st.get("actions") or (), st.get("detail") or ""
            # The technical text of a plain miss says the same again.
            self.told = canvas_say.told(self.note, level="warn", actions=actions,
                                        detail="" if self.note in detail else detail) if actions else None
        self.draw()

    def forget(self):
        """The dot or box made here, and what its pick said, go: the words of the Select card are searched for, or the
        line was closed."""
        if self.picking or self.saving or self.source is None:
            return
        self.target = self.origin = None
        self.note = ""
        self.draw()

    def again(self):
        """Try again: the same dot or box once more, after a failure that was not about the object."""
        self.note = ""
        self.draw()
        self.submit()

    def _gone(self, pc):
        """Whether a mask tool lost its selection: the picture is in front, PhotoCraft has no selection now."""
        return self.tool not in ("click", "box") and bool(pc.get("documentKey")) and not pc.get("selection")

    def message(self, text):
        self.preview.delete("all")
        self.preview.create_text(*px((141, 86)), text=text, width=px(254), fill=cw.DIM,
                                 font=self.bar.fonts.body, justify="center")
        self.apply.configure(text="Refresh")
        cw.enable(self.apply, not self.loading, "Wait for the preview to load.", self.ws.notice)
        self.hint.configure(text="")
        self.said.show(None)

    def _lines(self):
        """The lines under the preview: what a failed pick said with its buttons, and what Select lacks here (``_say``,
        with its answer)."""
        return _say(self.said, self.lacks, self.told if self.note else None, on=self.tool in ("click", "box"))

    def refresh(self):
        if self.leaving:
            return
        if self.picking:
            self._pick_ended()
            return
        if self._lines():
            self.note = ""  # what the pick lacked is there now: the same dot or box can go again
            self.draw()
        if self.loading or self.saving or self.picture is None:
            return
        pc = self.bar.watcher.snapshot()
        key = pc.get("documentKey")
        if key and picture_key(pc) != self.picture:
            # Another picture or canvas size in front: the draft does not fit it.
            self.picture = self.bounds = None
            self.source = self.base = self.photo = None
            self.outdated = False
            self.reset()
            self.message(OTHER_PICTURE)
            return
        if self.source is None:
            return
        if key != self.key and self._gone(pc):
            # Deselect in PhotoCraft: a mask tool has nothing to show, and a quiet look could only say so. Nothing is
            # read while the artist works there. A selection made again is looked at as usual.
            if not self.outdated or key != self.checked:
                self.outdated, self.checked = True, key
                self._controls()
            return
        if key == self.key:
            if self.outdated:  # back to what the preview shows: the first layer clicked again, say
                self.outdated = False
                self._controls()
            return
        if not key or key == self.checked:
            # No picture in front for now, or one looked at already that needs a fresh read. The draft stays, and
            # the hint follows what PhotoCraft shows (it changes nothing that is already right).
            self.outdated = True
            self._controls()
            return
        self.follow(key)

    def draw(self):
        if self.source is None:
            return
        thumb = self.source
        if self.alpha is not None:
            draft = _mask(self.alpha, self.strokes, self.grow.get(), self.feather.get(), self.scale)
            thumb = _composite(thumb, draft, self.mode)
        self.photo = ui.photo(thumb)
        self.preview.delete("all")
        x, y = (px(PREVIEW[0]) - thumb.width) // 2, (px(PREVIEW[1]) - thumb.height) // 2
        self.preview.create_image(x, y, image=self.photo, anchor="nw")
        if self.target:
            coords = [round((x if i % 2 == 0 else y) + p * thumb.size[i % 2]) for i, p in enumerate(self.target)]
            colour = ui.WARN if self.note else cw.MINT  # where a pick found nothing, or went wrong
            if len(coords) == 2:
                a, b = coords
                self.preview.create_oval(a - px(5), b - px(5), a + px(5), b + px(5), fill=colour, outline=cw.DARK)
            else:
                self.preview.create_rectangle(*coords, outline=colour, width=px(2))
        self._controls()

    def _readable(self, pc):
        """Whether Refresh has something to read: the picture in front and, for the mask tools, its selection."""
        return bool(pc.get("documentKey") and (self.tool in ("click", "box") or pc.get("selection")))

    def _changed(self, pc):
        """What changed in PhotoCraft since the outdated preview was read, and what to do about it."""
        stay = " Your mask changes stay." if self.dirty else ""
        if not pc.get("documentKey"):
            return "Open this picture in PhotoCraft to go on." + stay
        if not self._readable(pc):
            return "There is no selection in PhotoCraft now. Make one, then press Refresh." + stay
        if _bounds(pc) == self.bounds:
            return "The picture changed in PhotoCraft. Press Refresh to update the preview." + stay
        if self.dirty:
            return ("The selection changed in PhotoCraft. Refresh puts your mask changes on the new selection. "
                    "Reset starts over.")
        return "The selection changed in PhotoCraft. Press Refresh to update the preview."

    def _controls(self):
        """The hint and the main button for the preview as it is now."""
        if self.source is None:
            return
        hint = {"box": "Drag a box around the object.", "click": "Click the object in this preview.",
                "paint": "Brush into the mask in this preview.", "erase": "Erase from the mask in this preview."}
        if self.on_canvas:
            hint.update(ON_PICTURE)
        picking = self.tool in ("click", "box")
        pc = self.bar.watcher.snapshot()
        # Deselect with nothing changed here: the preview offers a pick instead of a Refresh that cannot read a mask.
        gone = self.outdated and not self.dirty and self._gone(pc)
        self._lines()
        if self.saving:
            text = "Applying mask…"
        elif self.picking:
            text = FINDING
        elif self.note and self.told is None:
            text = self.note
        elif gone:
            text = GONE
        elif self.outdated:
            text = self._changed(pc)
        else:
            text = hint.get(self.tool, "Click to correct the mask.")
        wait = ("Wait for the mask to finish applying." if self.saving else
                "Wait for the preview to load." if self.loading else "")
        if self.picking:
            label, enabled, why = "Select object", False, FINDING_WAIT
        elif gone:
            label, enabled, why = PICK_OBJECT, not self.saving and not self.loading, wait
        elif self.outdated:
            label, enabled = "Refresh", not self.saving and not self.loading and self._readable(pc)
            why = wait or text
        else:
            label = "Select object" if picking else "Apply mask"
            enabled = not self.saving and not self.loading and (self.fresh if picking else self.dirty)
            first = {"click": "Click the object in the preview first.", "box": "Drag a box around the object first."}
            why = wait or self.note or first.get(self.tool, "Change the mask in the preview first.")
        if self.hint.cget("text") != text:
            self.hint.configure(text=text)
        colour = ui.WARN if self.note and text == self.note else cw.DIM
        if self.hint.cget("fg") != colour:
            self.hint.configure(fg=colour)
        if self.apply.cget("text") != label:
            self.apply.configure(text=label)
        cw.enable(self.apply, bool(enabled), why, self.ws.notice)

    def point(self, event, clamp=False):
        # Painting goes on during a quiet look at the picture (``follow``): the strokes are kept either way. While the
        # pick made here is looked for, its dot or box stays as it is.
        if self.source is None or (self.loading and not self.following) or self.saving or self.picking:
            return None
        w, h = self.source.size
        x, y = (event.x - (px(PREVIEW[0]) - w) // 2) / w, (event.y - (px(PREVIEW[1]) - h) // 2) / h
        if clamp:
            return max(0, min(1, x)), max(0, min(1, y))
        return (x, y) if 0 <= x < 1 and 0 <= y < 1 else None

    def press(self, event):
        self.preview.focus_set()
        self.origin = point = self.point(event)
        if point is None:
            return
        self.note = ""  # a new dot or box: the last pick's outcome goes
        if self.tool in ("click", "box"):
            self.target = point if self.tool == "click" else None
        else:
            color = 255 if self.tool in ("paint", "add") else 0
            self.strokes.append((color, px(5) / self.scale, [point]))
        self.draw()

    def drag(self, event):
        point = self.point(event, clamp=True)
        if point is None or self.origin is None:
            return
        if self.tool == "box":
            a, b = self.origin
            x, y = point
            self.target = (min(a, x), min(b, y), max(a, x), max(b, y)) if x != a and y != b else None
        elif self.tool in ("paint", "erase") and self.strokes:
            self.strokes[-1][2].append(point)
        self.draw()

    def release(self, event):
        self.drag(event)
        self.origin = None

    def _escape_panel(self, event):
        if self.escape(event) is None:
            self.card.close()
        return "break"

    def escape(self, _event):
        if self.saving:
            return "break"
        if self.picking:
            # Esc stops the pick, as Cancel does; the card and its dot or box stay.
            cancel = getattr(self.ws, "cancel_job", None)
            if callable(cancel):
                cancel()
            else:
                self.bar.service.cancel()
            return "break"
        if self.origin or self.target or self.strokes:
            self.undo()
        elif self.dirty:
            self.reset()
        else:
            return None
        # The toplevel also binds Escape, and closing it drops every stroke.
        return "break"

    def undo(self):
        if self.saving or self.picking:
            return
        self.origin = self.target = None
        self.note = ""
        if self.strokes:
            self.strokes.pop()
        self.draw()

    def reset(self):
        if self.saving or self.picking:
            return
        self.origin = self.target = None
        self.note = ""
        self.strokes.clear()
        self.grow.set(0)
        self.feather.set(0)
        self.draw()

    def submit(self):
        if self.saving or self.loading or self.picking:
            return
        if self.source is None:
            self.choose(self.tool)
            return
        self.refresh()
        if self.source is None or self.loading:
            return  # the preview says what changed, or a quiet look at the picture is under way
        if self.outdated:
            pc = self.bar.watcher.snapshot()
            if self._readable(pc):
                self.read(pc["documentKey"])  # Refresh: the same picture again, the draft stays on top
            elif self._gone(pc) and not self.dirty:
                # Pick an object: the pick tool. After a Deselect alone the picture read before is used again.
                self.choose("click")
        elif self.tool in ("click", "box"):
            if self.target:
                _submit(self.card, self.tool, self.key, self.target)
        elif self.base is not None and self.dirty:
            self.commit()

    def commit(self):
        try:
            if _document(self.bar)["documentKey"] != self.key:
                raise ValueError(STALE)
        except ValueError as exc:
            self.ws.notice(str(exc))
            self.refresh()
            return
        self.saving = True
        self.draw()
        key, base, service = self.key, self.base, self.bar.service
        strokes = [(color, r, tuple(pts)) for color, r, pts in self.strokes]
        grow, feather = self.grow.get(), self.feather.get()

        def ready(_, error):
            self.saving = False
            if error:
                self.draw()
                self.ws.notice(error)
            else:
                self.ws.panel(None)
                self.ws.notice("Selection updated. Undo in PhotoCraft to restore it.")

        _run(self.card, lambda: _apply(service, key, _mask(base, strokes, grow, feather)), ready)
