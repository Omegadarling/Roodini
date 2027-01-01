# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What Select does with a selection by itself, without asking a model: everything else (``rest``), the drawn box as it
is (``rect``), the selected thing alone on a layer of its own (``cut``), and the same with white under it (``white``),
or with another plain color that was written into Edit (plain_background).
Where the background is selected, ``bare`` and ``blank`` do the same with what stands in front of it.
``shadow`` puts a soft shadow (soft_shadow) between such a color and the thing that stands on it.

A cut-out is made by PhotoCraft from the picture as it is seen, at its own depth and in its own colours: a new layer on
top, with the selection as its mask, so its edge is exactly the selection's and nothing is lost. The other layers are
only switched off. All of it is one step in the History, so one Undo takes it back, with the selection."""

from __future__ import annotations

import contextlib
import re
from typing import NamedTuple

from roodini.backend import GenerationCancelled
from roodini.geometry import Rect

from . import plain_background, soft_shadow
from .bridge import (
    NO_LAYERS,
    BridgeError,
    LayerPlace,
    PCImage,
    PCLayer,
    PhotoCraftBridge,
    _colour_mode,
    _tab_path,
    flat_tree,
    history_steps,
    layer_ids,
)
from .control import TOO_OLD, ControlError, unknown
from .menu import brushless

ALONE = ("cut", "white", "bare", "blank")  # the ones that make a new layer and hide the rest
COLOURED = ("white", "blank")  # and put a color under it
ACTIONS = ("rest", "rect", *ALONE, "shadow")
LAYS = (*ALONE, "shadow")  # and the ones that make a new layer: a step like a Keep
LAYER, WHITE = "Cut out", "White background"
LOADED = ("Load Selection", "Load Transparency")  # what PhotoCraft calls the step in which a pick goes in
PLAIN = ("#ffffff", "white")  # the color under a cut-out, and its name
GROUND = re.compile(r"(?:(?:Light|Dark) )?(\w+) background", re.I)
# How many states the steps of each can leave. The eyes leave none where the artist has set PhotoCraft so.
STEPS = {"cut": (3, 4), "white": (5, 6), "bare": (4, 5), "blank": (6, 7)}
NO_FEET = "It gets no shadow: it is not clear where it stands."
NOT_THERE = "A soft shadow goes under something that was cut out onto a plain color."
MODES = {"replace": "replace", "add": "add", "subtract": "subtract", "intersect": "intersect"}


class Done(NamedTuple):
    """What came of it."""

    layer: int | None = None  # of a cut-out: its layer
    joined: bool = False  # it is one step of the History with the pick before it
    cut_off: bool = False  # the lower edge of the picture goes through what was cut out, so that it stands on nothing


class NoShadow(ValueError):
    """A soft shadow cannot be there. Nothing was changed."""


def do(bridge: PhotoCraftBridge, action: str, operation: str, index: int, doc: dict, box=None,
       stopped=lambda: False, begin=lambda: None, colour=PLAIN, joins=False) -> Done:
    """Do ``action`` in the picture ``doc``, the tab ``index`` in front. ``stopped()``: Esc or Cancel was pressed: what is
    half made is taken back. ``begin()`` is called right before what cannot be stopped any more; it raises
    GenerationCancelled where it was stopped just then, and from then on nobody can (pick_queue.PickQueue.cancel).
    ``colour``: (the color, its name) that ``white`` and ``blank`` put under it. ``joins``: the step before it, in which a pick has just
    selected the thing, becomes one with it."""
    image = PCImage(bridge, doc["name"], index, path=_tab_path(doc), anchors=layer_ids(doc.get("layers")))
    bridge.gone_to(image)  # from now on
    try:
        if action == "rest":
            begin()
            bridge.run_in(image, "select.inverse")
        elif action == "rect":
            x, y, width, height = pixels(box, (doc["width"], doc["height"]))
            begin()
            bridge.run_in(image, "select.rect", x=x, y=y, width=width, height=height, mode=MODES[operation])
        else:
            mode = _colour_mode(doc)
            if mode in NO_LAYERS:
                raise ValueError(NO_LAYERS[mode])
            if action == "shadow":
                return _shadow(bridge, image, doc, stopped, begin)
            return _cut_out(bridge, image, action, stopped, begin, colour or PLAIN, joins)
        return Done()
    finally:
        bridge.put_back(bridge.gone_to(image))  # whoever went on in another photo meanwhile is there again


def is_ground(name) -> bool:
    """Whether a layer of this name is the plain color under a cut-out: "White background", "Light blue background"."""
    named = GROUND.fullmatch(name) if isinstance(name, str) else None
    return named is not None and named[1].lower() in plain_background.COLOURS


def switched_off(bridge) -> dict[int, tuple[int, ...]]:
    """What the cut-outs made since Roodini was started have hidden, by the layer of each: for a look at the original (look_back).
    No two layers have one number, so the picture need not be named, which Ctrl+S calls otherwise."""
    return {layer: hidden for made in getattr(bridge, "cut_outs", {}).values() for layer, hidden in made.items()}


def beneath(tree, known: dict[int, tuple[int, ...]]):
    """The layer ``tree`` of a picture as if what its visible cut-outs have hidden showed. ``known``: ``switched_off``."""
    rows = {row.get("id"): row for row in flat_tree(tree)}
    chain, covered = [i for i, row in rows.items() if i in known and row.get("visible") is not False], set()
    while chain:
        for layer in known.get(chain.pop(), ()):
            if layer in rows and layer not in covered:
                covered.add(layer)
                chain.append(layer)  # a cut-out of a cut-out

    def shown(level):
        return [{**row, **({"visible": True} if row.get("id") in covered else {}),
                 **({"children": shown(row["children"])} if row.get("children") else {})} for row in level if isinstance(row, dict)]

    return shown(tree) if covered else tree


def standing(tree) -> tuple[int, int] | None:
    """(the layer of a cut-out, that of the plain color under it) in the layer ``tree`` of a picture, where a soft shadow can go between
    them: both show, the color is light enough, and there is none yet."""
    rows = [row for row in flat_tree(tree) if row.get("visible") is not False]
    cut = next((i for i, row in enumerate(rows) if row.get("name") == LAYER), None)
    if cut is None or cut + 1 >= len(rows) or not is_ground(rows[cut + 1].get("name")) or rows[cut + 1].get("parent") != rows[cut].get("parent"):
        return None
    name = str(rows[cut + 1]["name"]).casefold().split()
    return (rows[cut]["id"], rows[cut + 1]["id"]) if soft_shadow.shows_on(plain_background.shade(name)) else None


def pixels(box, size) -> tuple[int, int, int, int]:
    """A box in fractions of the picture as (x, y, width, height) in its pixels, one pixel wide at least."""
    left, right = sorted(min(size[0], max(0, round(n * size[0]))) for n in box[::2])
    top, bottom = sorted(min(size[1], max(0, round(n * size[1]))) for n in box[1::2])
    left, top = min(left, size[0] - 1), min(top, size[1] - 1)
    return left, top, max(1, right - left), max(1, bottom - top)


def _cut_out(bridge, image, action, stopped, begin, colour, joins=False) -> Done:
    white, under_it = action in COLOURED, WHITE if colour[1] == "white" else f"{colour[1].capitalize()} background"
    if white and brushless(bridge.client.call("ui.inspect")):
        raise ValueError(TOO_OLD)  # before the first step: what puts the color under it is as new as that brush
    before, others = bridge.history(image), []

    def run(command, **params):
        """One step. In a large picture each takes a second or more, and PhotoCraft ends the one it is at."""
        if stopped():
            raise GenerationCancelled("stopped while it was cut out")
        return bridge.run_in(image, command, **params)

    try:
        if action in ("bare", "blank"):
            run("select.inverse")
        doc = image._inspect()
        box = doc.get("selectionBounds")
        cut_off = isinstance(box, (list, tuple)) and box[1] + box[3] >= doc["height"]
        layer = _on_top(bridge, image, run)
        run("layer.stampVisible")  # into the empty layer just made
        run("layer.layerMask.revealSelection", layer=layer)
        others = _others(bridge._flat_layers(image), layer)
        if others:
            run("layer.setProps", layers=others, visible=False)
        if white:
            under = (run("layer.fillBehind", layer=layer, color=colour[0]) or {}).get("layer")
            if under is not None:
                run("layer.setProps", layer=under, name=under_it)
            run("layer.select", layer=layer)
        made = history_steps(before, bridge.history(image))
        begin()
    except (BridgeError, ControlError, GenerationCancelled) as err:
        _take_back(bridge, image, before, others)
        if unknown(err):
            raise ValueError(TOO_OLD) from err
        raise
    joined = False
    if made is not None and len(made) in STEPS[action]:
        left = len(bridge.history(image)) - len(made)
        joined = joins and left >= 2 and before[-1] in LOADED
        if left >= 1:  # else a full History has lost the state before it: the steps stay as they are
            bridge.collapse(image, left - joined, under_it if white else LAYER)
    bridge.__dict__.setdefault("cut_outs", {}).setdefault(image.name, {})[layer] = tuple(others)
    return Done(layer, joined, cut_off)


def _shadow(bridge, image, doc, stopped, begin) -> Done:
    """The shadow of the cut-out in the picture ``doc``, on a layer of its own directly above the color. Nothing is seen of it while it is
    drawn: what it is drawn from is read through a copy, as for every run."""
    found = standing(doc.get("layers"))
    if found is None:
        raise NoShadow(NOT_THERE)
    cut, ground = found
    image.excluded_layers, image.given = tuple(_others(bridge._flat_layers(image), cut)), True  # what is selected is not asked for
    outline = bridge._snapshot(image)[0].getchannel("A")
    drawn = soft_shadow.draw(outline)
    if drawn is None:
        raise NoShadow(NO_FEET)
    if stopped():
        raise GenerationCancelled("stopped while the shadow was drawn")
    picture, (x, y) = drawn
    image.place = LayerPlace(cut, LAYER)  # chosen for the copy, and so it is the chosen one after an Undo too
    layer = PCLayer(None, soft_shadow.LAYER, Rect(x, y, *picture.size), picture.tobytes())
    image.pending, before = [layer], bridge.history(image)
    begin()
    try:
        bridge.commit(image)
        bridge.run_in(image, "layer.moveTo", layer=layer.id, target=ground, position="above")
        bridge.run_in(image, "layer.select", layer=cut)
        made = history_steps(before, bridge.history(image))
        if made is not None and 1 <= len(made) <= 2:
            bridge.collapse(image, len(bridge.history(image)) - len(made), soft_shadow.LAYER)
    except (BridgeError, ControlError):
        _take_back(bridge, image, before, ())
        raise
    finally:
        bridge.discard(image)
    return Done(layer.id)


def _others(rows, layer) -> list[int]:
    """What has to be switched off so that ``layer`` alone shows: whatever lies beside it and beside the folders it is
    in (an artboard keeps a new layer inside)."""
    parents = {row.get("id"): row.get("parent") for row in rows}
    chain, up = {layer}, parents.get(layer)
    while up is not None and up not in chain:
        chain.add(up)
        up = parents.get(up)
    return [row["id"] for row in rows if row.get("id") not in chain and row.get("visible") is not False
            and (row.get("parent") is None or row["parent"] in chain)]


def _on_top(bridge, image, run) -> int:
    """A new empty layer above all others, outside every folder, chosen now."""
    rows = bridge._flat_layers(image)
    top, reopen = bridge._top_layer(image, rows), None
    try:
        if top is not None:
            reopen = bridge._shut(image, rows, top)  # in an open folder the layer would go inside it
            run("layer.select", layer=top)
        layer = int((run("layer.new.layer", name=LAYER) or {})["layer"])
    finally:
        if reopen is not None:
            with contextlib.suppress(BridgeError, ControlError):
                bridge.run_in(image, "layer.setExpanded", layer=reopen, expanded=True)
    return layer


def _take_back(bridge, image, before, others) -> None:
    """After a failure or a stop halfway: the picture as it was, with its selection. ``others``: the layers that were switched off,
    which the way back through the History leaves so where PhotoCraft counts no eyes there."""
    with contextlib.suppress(BridgeError, ControlError, TypeError, KeyError):
        now = bridge.history(image)
        made = history_steps(before, now)
        if made:
            bridge.rewind(image, len(now) - len(made))
        dark = {row.get("id") for row in bridge._flat_layers(image) if row.get("visible") is False}
        if left := [layer for layer in others if layer in dark]:
            bridge.run_in(image, "layer.setProps", layers=left, visible=True)
