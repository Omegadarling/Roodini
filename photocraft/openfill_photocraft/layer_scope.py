# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Which layers a job works on (no Tk, no PhotoCraft calls).

"This layer and what is below it" (the default) reads the layer the artist chose in PhotoCraft and the layers under it,
and puts the result directly above that layer, so text, logos and colour layers above it stay on top of the result and
are never baked into it. "Whole picture" reads everything the artist sees and puts the result on top, as before.

The layer tree is ``document.inspect``'s (top first; folders hold ``children``). ``resolve`` finds the chosen layer in
it, ``summary`` keeps what the cards need (the watcher stores it with each look), and ``view`` turns that into the
card's button, tip, line and the job's parameters. The same sentences go to the browser view (``web.Api.state``).
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

LAYER, PICTURE = "layer", "picture"
OPTION = "layerAndBelow"  # the shared setting (web.PANEL_OPTIONS): on means "This layer and what is below it"
MODES = ("fill", "remove", "expand", "generate")  # the tools that read or add to the picture's layers

PICTURE_ITEM = "Whole picture"
LAYER_ITEM = "This layer and what is below it ({name})"
LAYER_BUTTON = "{name} and below"
LAYER_TIP = ("OpenFill works on {name} and the layers under it. The result goes directly above {name}, "
             "so the layers above it stay on top.")
CLIP_TIP = " The result is clipped to {base}, like a layer you add there in PhotoCraft."
PICTURE_TIP = "OpenFill works on everything you see. The result goes on top of all layers."
COVER_ONE = "The result will cover 1 layer: {name}."
COVER_MANY = "The result will cover {n} layers: {names}."
STAYS_ONE = "{name} stays on top of the result."
STAYS_MANY = "{names} stay on top of the result."
HIDDEN = "{name} is hidden. Show it in the Layers panel, or choose Whole picture."
IN_HIDDEN = "{name} is in the hidden folder {folder}. Show the folder, or choose Whole picture."
# Refusals and notices of a job (PhotoCraftBridge.layer_place, _copy_in_place).
LAYER_CHANGED = "Another layer is selected now. Check the card and try again."
LAYER_GONE = "The layer you chose is no longer in the picture. Choose a layer and try again."
READ_CHANGED = "The picture changed while OpenFill read it. Try again."
MOVED_TO_TOP = "{name} is no longer in the picture, so the result went on top of all layers."
NOT_ABOVE_TOP = "The result could not go above {name}, so it went on top of all layers."
NOT_DIRECTLY_ABOVE = "The result could not go directly above {name}. Check its place in the Layers panel."
NOT_CLIPPED = "The result could not be clipped to {base}. Check it in the Layers panel."
NO_TREE = "This PhotoCraft does not list its layers, so OpenFill worked on the whole picture."
BAD_SCOPE = "Choose Whole picture or This layer and what is below it."



class LayerRefused(RuntimeError):
    """A job in "This layer and what is below it" that cannot start (``PhotoCraftBridge.layer_place``): its message is
    the sentence the artist reads, and nothing was changed."""


NAME_LENGTH = 24
UNNAMED = "Unnamed layer"


def on_layer(bar) -> bool:
    """Whether a panel's shared choice is "This layer and what is below it" (``Bar.layer_and_below``, on by default)."""
    choice = getattr(bar, "layer_and_below", None)
    return bool(choice.get()) if choice is not None else True


def _kind(row: dict) -> str:
    return str(row.get("kind") or "")


def is_folder(row: dict) -> bool:
    return "children" in row or "group" in _kind(row).casefold()


def _visible(row: dict) -> bool:
    return row.get("visible") is not False


def short(name: object) -> str:
    """A layer's name as the cards say it: spaces collapsed, at most ``NAME_LENGTH`` characters."""
    text = re.sub(r"\s+", " ", str(name or "")).strip()
    if not text:
        return UNNAMED
    return text if len(text) <= NAME_LENGTH else text[: NAME_LENGTH - 1].rstrip() + "…"


def names(items: list[str], *, glue: str = ", ") -> str:
    """At most three names, then "and N more": "A", "A and B", "A, B and C", "A, B, C and 2 more"."""
    shown = [short(name) for name in items]
    if len(shown) > 3:
        return glue.join(shown[:3]) + f" and {len(shown) - 3} more"
    if len(shown) == 1:
        return shown[0]
    return glue.join(shown[:-1]) + " and " + shown[-1]


def extent(row: dict):
    """Where a layer draws: its bounds [x, y, w, h]; "all" for an adjustment or a fill layer (it changes everything
    under it); for a folder, the union of its visible children; None for an empty layer or one with no bounds."""
    kind = _kind(row).casefold()
    if "adjustment" in kind or kind == "fill":
        return "all"
    if is_folder(row):
        found = None
        for child in row.get("children") or []:
            if not isinstance(child, dict) or not _visible(child):
                continue
            inner = extent(child)
            if inner == "all":
                return "all"
            if inner is not None:
                found = inner if found is None else _union(found, inner)
        return found
    bounds = row.get("bounds")
    if isinstance(bounds, (list, tuple)) and len(bounds) == 4 and bounds[2] > 0 and bounds[3] > 0:
        return [int(v) for v in bounds]
    return None if "bounds" in row else "unknown"


def _union(a, b):
    x, y = min(a[0], b[0]), min(a[1], b[1])
    return [x, y, max(a[0] + a[2], b[0] + b[2]) - x, max(a[1] + a[3], b[1] + b[3]) - y]


def meets(where, area) -> bool:
    """Whether a layer's ``extent`` meets ``area`` ([x, y, w, h] of the selection; None: anywhere). "outside" is
    Expand's new margin: only layers that change everything count there. An unknown extent counts as meeting."""
    if where is None:
        return False
    if where in ("all", "unknown"):
        return True
    if area == "outside":
        return False
    if not area:
        return True
    x, y, w, h = where
    ax, ay, aw, ah = area
    return x < ax + aw and ax < x + w and y < ay + ah and ay < y + h


@dataclass
class Scope:
    """The chosen layer (``resolve``) and what it means for a job."""

    id: int
    name: str
    kind: str
    parent: int | None = None
    path: list[str] = field(default_factory=list)  # the names of the folders it is in, outermost first
    hidden: bool = False  # its own eye is off
    folder: str = ""  # the name of a hidden folder it is in
    above: list[dict] = field(default_factory=list)  # the visible items drawn above it: hidden in the read
    own: list[dict] = field(default_factory=list)  # what the result covers in this mode: named on the card
    clip: str = ""  # "base" (layers are clipped to it), "clipped" (it is clipped to the layer under it), ""
    base: str = ""  # the clip base's name
    below: int | None = None  # the layer the result should sit directly on: itself, or the top of its clip stack


def _locate(tree, layer_id, trail=()):
    for k, row in enumerate(tree if isinstance(tree, list) else []):
        if not isinstance(row, dict):
            continue
        here = (*trail, (tree, k))
        if row.get("id") == layer_id:
            return here
        if row.get("children"):
            found = _locate(row["children"], layer_id, here)
            if found:
                return found
    return None


def _named(row: dict) -> dict:
    return {"id": row.get("id"), "name": short(row.get("name")), "kind": _kind(row), "extent": extent(row)}


def _drawn_inside(row: dict) -> list[dict]:
    """The visible layers inside a folder that are not plain pictures (the result goes above the folder)."""
    out = []
    for child in row.get("children") or []:
        if not isinstance(child, dict) or not _visible(child):
            continue
        if is_folder(child):
            out.extend(_drawn_inside(child))
        elif _kind(child).casefold() not in ("pixel", ""):
            out.append(_named(child))
    return out


def resolve(tree, layer_id, folders=frozenset()) -> Scope | None:
    """The layer ``layer_id`` in ``tree``, or None when it is not there. A layer inside a folder OpenFill made
    (``folders``: the results' folders in this picture) counts as that folder, so a result never goes into it."""
    trail = _locate(tree, layer_id)
    if not trail:
        return None
    outer = next((i for i, (siblings, k) in enumerate(trail) if siblings[k].get("id") in folders), None)
    if outer is not None:
        trail = trail[: outer + 1]
    siblings, k = trail[-1]
    row = siblings[k]
    ancestors = [s[j] for s, j in trail[:-1]]
    scope = Scope(int(row["id"]), short(row.get("name")), _kind(row),
                  parent=ancestors[-1].get("id") if ancestors else None,
                  path=[str(a.get("name") or "") for a in ancestors], hidden=not _visible(row))
    scope.folder = next((short(a.get("name")) for a in ancestors if not _visible(a)), "")
    scope.below = scope.id
    clipped = row.get("clipped") is True
    over = [r for r in siblings[:k] if isinstance(r, dict)]
    stack_top = k  # the clipped layers directly above (a base) or around (a clipped layer)
    while stack_top > 0 and siblings[stack_top - 1].get("clipped") is True:
        stack_top -= 1
    if clipped:
        scope.clip = "clipped"
        base = next((r for r in siblings[k + 1:] if isinstance(r, dict) and r.get("clipped") is not True), None)
        scope.base = short(base.get("name")) if base else ""
        # PhotoCraft puts a copy made above a clipped layer above the whole clip stack: the clipped layers above it
        # are covered by the result, so they are read with it, and it sits on the stack's top.
        covered = [r for r in siblings[stack_top:k] if _visible(r)]
        if stack_top < k:
            scope.below = int(siblings[stack_top]["id"])
        over = [r for r in siblings[:stack_top] if isinstance(r, dict)]
        scope.own.extend(_named(r) for r in covered)
    elif stack_top < k:
        scope.clip, scope.base = "base", scope.name
    scope.above = [_named(r) for r in over if _visible(r)]
    for depth in range(len(trail) - 2, -1, -1):  # the items above each folder it is in, inside out
        outer_siblings, j = trail[depth]
        scope.above.extend(_named(r) for r in outer_siblings[:j] if isinstance(r, dict) and _visible(r))
    if is_folder(row):
        scope.own[:0] = _drawn_inside(row)
    elif _kind(row).casefold() not in ("pixel", ""):
        scope.own.insert(0, _named(row))
    return scope


def _count(tree) -> int:
    """How many visible layers the picture shows (folders' contents counted, the folders themselves not)."""
    total = 0
    for row in tree if isinstance(tree, list) else []:
        if not isinstance(row, dict) or not _visible(row):
            continue
        total += _count(row.get("children")) if is_folder(row) else 1
    return total


def summary(tree, active, folders=frozenset()) -> dict | None:
    """What the cards show for the chosen layer ``active`` (the watcher keeps it with each look); None without a layer
    tree or a chosen layer that is in it."""
    if not isinstance(tree, list) or active is None:
        return None
    scope = resolve(tree, active, folders)
    if scope is None:
        return None
    return {"count": _count(tree), **asdict(scope)}


@dataclass
class View:
    """What a card shows for the choice, and what the job is sent (``params``)."""

    show: bool = False
    scope: str = PICTURE
    button: str = PICTURE_ITEM
    menu: str = ""  # the layer item of the menu, "This layer and what is below it (Photo)"
    tip: str = PICTURE_TIP
    line: str = ""
    warn: bool = False
    blocked: str = ""
    # Nothing when there is nothing to choose (one visible layer, no layer tree): the job then works as it always did.
    params: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)


def _cover(items: list[dict]) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return COVER_ONE.format(name=items[0]["name"])
    shown = [short(i["name"]) for i in items]
    listed = ", ".join(shown) if len(shown) <= 3 else ", ".join(shown[:3]) + f" and {len(shown) - 3} more"
    return COVER_MANY.format(n=len(items), names=listed)


def _stays(items: list[dict]) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return STAYS_ONE.format(name=items[0]["name"])
    return STAYS_MANY.format(names=names([i["name"] for i in items]))


def view(pc: dict | None, mode: str, on_layer: bool, margins=None) -> View:
    """The choice as a card shows it for ``mode`` (Edit "fill", "remove", "expand", Generate on a layer
    "generate"), from the watcher's ``pc`` snapshot. Without a layered picture there is nothing to choose and the job
    works as before (no ``params``)."""
    pc = pc if isinstance(pc, dict) else {}
    s = pc.get("layers") if pc.get("document") else None
    if mode not in MODES or not isinstance(s, dict):
        return View()
    if not (s.get("count", 0) >= 2 or s.get("hidden") or s.get("folder")):
        return View()  # one visible layer: the result lands as it always did
    out = View(show=True, menu=LAYER_ITEM.format(name=s["name"]), params={"scope": PICTURE})
    if on_layer:
        out.scope, out.button = LAYER, LAYER_BUTTON.format(name=s["name"])
        out.tip = LAYER_TIP.format(name=s["name"]) + (CLIP_TIP.format(base=s["base"]) if s.get("clip") else "")
        out.params = {"scope": LAYER, "layer": s["id"], "layerName": s["name"]}
        if s.get("hidden"):
            out.blocked = HIDDEN.format(name=s["name"])
        elif s.get("folder"):
            out.blocked = IN_HIDDEN.format(name=s["name"], folder=s["folder"])
        if out.blocked:
            out.line, out.warn = out.blocked, True
            return out
        covered, stays = list(s.get("own") or []), list(s.get("above") or [])
        out.line = " ".join(part for part in (_cover(covered), _stays(stays)) if part)
        out.warn = bool(covered)
        return out
    area = "outside" if margins else pc.get("selection")
    covered = [i for i in list(s.get("above") or []) + list(s.get("own") or [])
               if i.get("kind", "").casefold() not in ("pixel", "") and meets(i.get("extent"), area)]
    out.line, out.warn = _cover(covered), bool(covered)
    return out
