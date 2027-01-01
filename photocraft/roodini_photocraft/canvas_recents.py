# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Generate thumbnails for the current batch and earlier prompts.

A click on one shows that picture: by its layer while the batch is there, else in its tab, and where the picture is gone it is
opened anew. "I expect it opens big", said somebody whose best fox was in none of her pictures any more. The pictures for that stay
in memory, packed, as long as Roodini runs."""

from __future__ import annotations

import io
import threading
import time
from dataclasses import dataclass, field, replace

from PIL import Image, ImageOps

from roodini import png

from . import canvas_batch, later, ui
from . import canvas_widgets as cw
from .bar import rounded
from .howto import hint
from .scale import px

_LIMIT = 5
_EDGE = 32  # older prompts: small squares
_TILE = (80, 48)  # the pictures of the batch just made: 48 px high in their own shape, no side cut off
_lock = threading.Lock()
# A plain click only ever shows a picture, never changes the prompt. A thumbnail that cannot show its picture says so.
KEPT = 96 * 1024 * 1024  # bytes of all packed pictures together; the oldest go first
NOT_HERE = "Roodini can't show this picture from here. Find it in PhotoCraft, or Shift-click it to use its prompt."


@dataclass(frozen=True)
class Made:
    """How a batch was asked for, for Shift-click, and where it went."""

    ratio: str = ""  # "" for a layer, which has the shape of its place
    megapixels: str = ""
    references: tuple = ()
    tab: str = ""  # the name of its picture in PhotoCraft
    layers: tuple = ()


@dataclass(frozen=True)
class _Recent:
    rgb: bytes
    prompt: str
    size: tuple[int, int]
    tile: tuple[int, int] = (_EDGE, _EDGE)  # the size of ``rgb``: the picture's own shape, at most _TILE
    made: Made | None = field(default=None, compare=False)
    layer: int | None = field(default=None, compare=False)  # its layer in ``made.tab``
    whole: bytes = field(default=b"", compare=False, repr=False)  # all of it as a PNG


def _tile(image, prompt, size):
    if image.width * image.height > 64 * 1024 * 1024:
        return None  # a session thumbnail should not trigger a very large extra decode
    if not isinstance(size, (list, tuple)) or len(size) != 2 or not all(
        type(n) is int and n > 0 for n in size
    ):
        size = image.size
    thumb = ImageOps.contain(image, _TILE, method=Image.Resampling.LANCZOS)
    return _Recent(thumb.convert("RGB").tobytes(), prompt, tuple(size), thumb.size)


def _picture(recent, large):
    """The button's picture: the batch just made in its own shape, an older prompt as a small square."""
    image = Image.frombytes("RGB", recent.tile, recent.rgb)
    if large:
        size = px(image.size)  # kept at the design's size; shown at the interface's
        return image if size == image.size else image.resize(size, Image.Resampling.LANCZOS)
    return ImageOps.fit(image, px((_EDGE, _EDGE)), method=Image.Resampling.LANCZOS)


def _thumbnail(source, prompt, size):
    if isinstance(source, Image.Image):
        return _tile(source, prompt, size)
    if isinstance(source, (bytes, bytearray, memoryview)):
        with Image.open(io.BytesIO(source)) as image:
            return _tile(image, prompt, size)
    # Committed local generation layers already have their final size. Read the
    # existing RGBA buffer directly rather than round-tripping a full-sized PNG.
    with Image.frombuffer("RGBA", (source.origin.width, source.origin.height), source.rgba,
                          "raw", "RGBA", 0, 1) as image:
        return _tile(image, prompt, size)


def _packed(source) -> bytes:
    """All of a picture as a PNG, never the object it comes in."""
    if isinstance(source, (bytes, bytearray, memoryview)):
        return bytes(source)
    if isinstance(source, Image.Image):
        out = io.BytesIO()
        source.save(out, "PNG", compress_level=1)
        return out.getvalue()
    return png.encode(source.origin.width, source.origin.height, source.rgba, 4)


def _light(items) -> tuple:
    """``items`` with no more packed pictures than ``KEPT`` allows."""
    kept, total = [], 0
    for item in items:
        total += len(item.whole)
        kept.append(item if total <= KEPT else replace(item, whole=b""))
    return tuple(kept)


def open_picture(service, recent) -> None:
    """Bring the tab of ``recent`` to the front while its layer is there, else open the picture anew. Not on Tk's thread."""
    if not later.take(service._operation_lock):
        raise ValueError("Wait for Roodini to finish before switching pictures.")
    try:
        if service.busy() or service.layers:
            raise ValueError("Finish the current operation before switching pictures.")
        client, made = service.client, recent.made
        tabs = [tab for tab in ((client.call("ui.inspect").get("session") or {}).get("documents") or []) if made is not None and made.tab and tab.get("name") == made.tab]
        if len(tabs) == 1:
            doc = client.run("document.inspect", document=tabs[0]["index"]) or {}
            if any(row.get("id") == recent.layer for row in canvas_batch._tree_rows(doc.get("layers") or [])):
                client.run("document.activate", document=tabs[0]["index"])
                return
        if not recent.whole:
            raise ValueError(NOT_HERE)
        image = service.open_picture([recent.whole], f"Generate: {' '.join(recent.prompt.split())[:48]}")
        there = replace(recent, layer=image.layers[0].id, made=replace(made or Made(), tab=image.name))
        with _lock:
            service._canvas_recents = tuple(there if item is recent else item for item in service._canvas_recents)
    finally:
        service._operation_lock.release()


def record(service, png_bytes_list, prompt, size=None, made=None):
    """Called from a job after successful generation. Never retain the source object. ``made``: how it was asked for."""
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 65536:
        return False
    if isinstance(png_bytes_list, (bytes, bytearray, memoryview, Image.Image)):
        png_bytes_list = (png_bytes_list,)
    items = []
    seen = 0
    for source in png_bytes_list or ():
        seen += 1
        try:
            thumb = _thumbnail(source, prompt, size)
        except Exception:  # noqa: BLE001 - an optional bad thumbnail must not fail a committed generation
            thumb = None
        if thumb is not None:
            try:
                whole = _packed(source)
            except Exception:  # noqa: BLE001 - then a click cannot open it, as before
                whole = b""
            layer = made.layers[seen - 1] if made is not None and seen <= len(made.layers) else None
            items.append(replace(thumb, made=made, layer=layer, whole=whole))
        if len(items) == _LIMIT:
            break
    with _lock:
        service._canvas_batch = None
        if items:
            previous = vars(service).get("_canvas_recents", ())
            service._canvas_recents = _light((tuple(items) + previous)[:_LIMIT])
            service._canvas_recent_new = len(items)  # the first ones are the batch just made
    return bool(items) and seen == len(items) and isinstance(png_bytes_list, (list, tuple)) and seen == len(png_bytes_list)


def bind_batch(service, image, layer_ids):
    """Remember document and layer identities only, never the editor's image buffers."""
    ids = tuple(layer_ids)
    batch = canvas_batch.capture(service, image, ids)
    with _lock:
        service._canvas_batch = batch
    return batch is not None


def _show(card, batch, index):
    ws, bar = card.ws, card.bar
    if not ws.active or ws.pending or getattr(card, "closed", False):
        return
    if batch.shown == index:
        return
    card.showing_picture = index + 1
    ws.pending = True

    def done(error, updated=None):
        card.recent_transition = (updated, time.monotonic() + 5)
        card.showing_picture = None
        ws.pending = False
        if error:
            ws.notice(error)
        ws.sync()

    def worker():
        try:
            updated = canvas_batch.switch(bar.service, batch, index)
        except Exception as exc:  # noqa: BLE001 - an editor may have closed or changed
            bar.call_soon(done, str(exc))
        else:
            bar.call_soon(done, "", updated)

    threading.Thread(target=worker, daemon=True, name="Roodini show generated layer").start()
    ws.sync()


def _open(card, recent):
    ws, bar = card.ws, card.bar
    if not ws.active or ws.pending or getattr(card, "closed", False):
        return
    ws.pending = True

    def done(error):
        ws.pending = False
        if error:
            ws.notice(error)
        ws.sync()

    def worker():
        error = ""
        try:
            open_picture(bar.service, recent)
        except Exception as exc:  # noqa: BLE001 - PhotoCraft may have a dialog open, or be gone
            error = str(exc)
        bar.call_soon(done, error)

    threading.Thread(target=worker, daemon=True, name="Roodini open a recent picture").start()
    ws.sync()


def populate(card, row, prompt_var):
    """A click on a thumbnail shows that picture. Shift-click uses its prompt again, with the shape and the references it had."""
    holder = cw.frame(row, side="left", fill=None)
    last = label = current = None
    buttons, shown = [], []

    def recall(recent):
        from .canvas_tools import KEPT_PROMPT, use_prompt

        # The only way a thumbnail changes the prompt. Unsent text goes to the top of History first.
        if use_prompt(card.bar, prompt_var, recent.prompt):
            card.ws.notice(KEPT_PROMPT)
        if recent.made is not None:
            if recent.made.ratio:
                card.bar.pick_size(recent.made.ratio)
                card.bar.megapixels.set(recent.made.megapixels)
            card.bar.service.generate_references.put(recent.made.references)
            card.bar._fill_models()  # which models take so many references, as after any change of them
            card.ws.sync()
        return "break"

    def choose(i):
        if current and i < len(current.layers):
            _show(card, current, i)
        elif i < len(shown) and shown[i].whole:
            _open(card, shown[i])
        else:
            card.ws.notice(NOT_HERE)

    def refresh():
        nonlocal last, label, current
        service = card.bar.service
        with _lock:
            items = vars(service).get("_canvas_recents", ())
            batch = vars(service).get("_canvas_batch")
            newest = vars(service).get("_canvas_recent_new", 0)
        shown[:] = items  # also where only what a click needs has changed, which nobody sees
        showing = getattr(card, "showing_picture", None)
        if batch and not showing:
            # A successful switch has already verified the new layer in PhotoCraft.
            # The watcher can still report the previous or an intermediate revision.
            # Keep normal clicks linked during that gap. Every switch revalidates
            # the exact document and layers before writing, including on a tab change.
            awaiting, until = getattr(card, "recent_transition", (None, 0))
            if batch.key == card.ws.document_key:
                card.recent_transition = (None, 0)
            elif batch is not awaiting or time.monotonic() >= until:
                batch = None
        pending = bool(batch and card.ws.pending)
        state = (items, batch, pending, showing)
        if last == state:
            return
        current = batch
        if last is None or items != last[0]:
            # Keep each button alive across switches, including between pointer
            # entry and release. Only a different batch needs new thumbnail images.
            for old in holder.winfo_children():
                old.destroy()
            buttons.clear()
            if items:
                label = cw.label(holder, "", color=cw.DIM, small=True, padx=(4, 3))
            for i, recent in enumerate(items):
                image = _picture(recent, i < newest)
                button = cw.button(holder, "", lambda n=i: choose(n), tone="flat", padx=1)
                button.no_drag = True
                button.symbol = ui.photo(rounded(image, px(5), cw.BG))
                button.configure(image=button.symbol, padx=px(2), pady=px(2))
                button.bind("<Shift-Button-1>", lambda _, item=recent: recall(item))
                button.bind("<Shift-Key-space>", lambda _, item=recent: recall(item))
                buttons.append(button)
        last = state
        if not items:
            return
        title = f"Recent  {batch.shown+1}/{len(batch.layers)}" if batch else f"Recent  {len(items)}"
        label.configure(text=f"Showing {showing}…" if showing else title)
        for i, (button, recent) in enumerate(zip(buttons, items, strict=True)):
            linked = batch and i < len(batch.layers)
            active = linked and i == batch.shown
            button.configure(bg=cw.MINT if active else cw.BG, state="disabled" if pending else "normal")
            w, h = recent.size
            text = " ".join(recent.prompt.split())
            excerpt = text if len(text) <= 180 else text[:179] + "…"
            if linked:
                about = hint("card.recent.show", number=i + 1, count=len(batch.layers))
            else:
                about = hint("card.recent", size=f"{w} × {h}")
            ui.tip(button, about.but(f"{about}\n{excerpt}"))  # its words, which show nowhere else

    refresh()
    return refresh
