# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Which layers a job works on (no Tk, no PhotoCraft calls).

"This layer and what is below it" (the default) reads the layer the artist chose in PhotoCraft and the layers under it,
and puts the result directly above that layer, so text, logos and colour layers above it stay on top of the result and
are never baked into it. "Whole picture" reads everything the artist sees and puts the result on top, as before.

Roodini's own results directly above the chosen layer count as part of it (``_part_of``): a job reads the picture with
the earlier repairs, and its result goes above them. They are known by their names (``is_result``), so also after the
picture was closed and opened again. A layer the artist renamed is theirs.

The layer tree is ``document.inspect``'s (top first; folders hold ``children``). ``resolve`` finds the chosen layer in
it, ``summary`` keeps what the cards need (the watcher stores it with each look), and ``view`` turns that into the
card's button, tip, line and the job's parameters. The same sentences go to the browser view (``web.Api.state``).
``again`` says which layer is chosen after a Keep or Discard.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from functools import lru_cache

LAYER, PICTURE = "layer", "picture"
OPTION = "layerAndBelow"  # the shared setting (web.PANEL_OPTIONS): on means "This layer and what is below it"
MODES = ("fill", "remove", "expand", "generate")  # the tools that read or add to the picture's layers

PICTURE_ITEM = "Whole picture"
LAYER_ITEM = "This layer and what is below it ({name})"
LAYER_BUTTON = "{name} and below"
LAYER_TIP = "Roodini looks at “{name}” and the layers under it. The result goes directly above it."
CLIP_TIP = " The result is clipped to “{base}”, like a layer you add there in PhotoCraft."
PICTURE_TIP = "Roodini looks at everything you see. The result goes on top of all layers."
COVER_ONE = "The result will cover 1 layer: {name}."
COVER_MANY = "The result will cover {n} layers: {names}."
STAYS_ONE = "{name} stays on top of the result."
STAYS_MANY = "{names} stay on top of the result."
# With the photo chosen PhotoCraft puts a new layer directly above the photo, so under the results kept before.
UNDER = "{name} is under {result}. Drag it up in the Layers panel."
HIDDEN = "{name} is hidden. Show it in the Layers panel, or choose Whole picture."
IN_HIDDEN = "{name} is in the hidden folder {folder}. Show the folder, or choose Whole picture."
# Refusals and notices of a job (PhotoCraftBridge.layer_place, _copy_in_place).
LAYER_CHANGED = "Another layer is selected now. Check the card and try again."
LAYER_GONE = "The layer you chose is no longer in the picture. Choose a layer and try again."
READ_CHANGED = "The picture changed while Roodini read it. Try again."
MOVED_TO_TOP = "{name} is no longer in the picture, so the result went on top of all layers."
NOT_ABOVE_TOP = "The result could not go above {name}, so it went on top of all layers."
NOT_DIRECTLY_ABOVE = "The result could not go directly above {name}. Check its place in the Layers panel."
NOT_CLIPPED = "The result could not be clipped to {base}. Check it in the Layers panel."
NO_TREE = "This PhotoCraft does not list its layers, so Roodini worked on the whole picture."
BAD_SCOPE = "Choose Whole picture or This layer and what is below it."



class LayerRefused(RuntimeError):
    """A job in "This layer and what is below it" that cannot start (``PhotoCraftBridge.layer_place``): its message is
    the sentence the artist reads, and nothing was changed."""


NAME_LENGTH = 24
# The kinds of layers that are only ever added over a photo. (A new number of a "Pixel" or "Smart Object" layer says
# little: the photo gets one when it is no longer the Background, or becomes a Smart Object.)
LATER = ("type", "adjustment", "fill", "shape")
UNNAMED = "Unnamed layer"

# How Roodini names its results and their folders: by the tool, with the artist's words after a colon (roodini.app), or
# by the kind of job and the paid service that made it (cloud_jobs.fill). A number in brackets may follow.
TOOL_NAMES = "Object Removal|Generative Fill|Generative Expand"
PAID_NAMES = "Edit|Remove|Outpaint"
PICTURES = ("pixel", "smart object")  # the kinds of layers a photo can be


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


def _clipped(row: dict) -> bool:
    return row.get("clipped") is True


@lru_cache(maxsize=1)
def _result_name() -> re.Pattern:
    from .cloud_settings import PROVIDERS  # only here: this module is read long before anything of a paid service

    services = "|".join(re.escape(name) for name, _key in PROVIDERS.values())
    return re.compile(rf"(?:{TOOL_NAMES})(?=$|[ :(])|(?:{PAID_NAMES}) \((?:{services})\)")


def is_result(row: dict) -> bool:
    """Whether a layer or a folder is one of Roodini's results, by its name: every file format keeps it. A picture made
    with Generate is none (it is a picture of its own), nor is a text layer, which PhotoCraft names after its words."""
    name = re.sub(r"\s+", " ", str(row.get("name") or "")).strip()
    return _kind(row).casefold() != "type" and _result_name().match(name) is not None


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
    # The layer the result goes directly above: itself, or the topmost of Roodini's results on it (``_part_of``).
    below: int | None = None
    result: bool = False  # it is one of Roodini's results itself (``_patch``), which takes nothing along
    # The names of Roodini's results above one of ``above``: the job reads them, but its result goes under them too.
    older: list[str] = field(default_factory=list)
    under: str = ""  # the name of an earlier result that lies over it although it was added later (``LATER``)
    off: bool = False  # the artist switched a layer off that lies above the place of the result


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


def _shown(siblings: list, k: int) -> bool:
    """Whether ``siblings[k]`` shows in its folder: its eye is on, and that of the layer it is clipped to, and a folder
    holds something that shows."""
    row = siblings[k]
    base = next((r for r in siblings[k:] if isinstance(r, dict) and not _clipped(r)), row)
    return _visible(row) and _visible(base) and (not is_folder(row) or _since(row) is not None)


def _since(row: dict) -> int | None:
    """When a layer was made, as PhotoCraft's number of it. For a folder that of the oldest layer shown in it: a folder
    is often made later than what it holds. None: nothing shows in it."""
    if not is_folder(row):
        return row.get("id")
    inside = [_since(r) for r in row.get("children") or [] if isinstance(r, dict) and _visible(r)]
    return min((number for number in inside if number is not None), default=None)


def _part_of(siblings: list, k: int, newer: int | None = None) -> tuple[set[int], int, int | None]:
    """The items above ``siblings[k]`` that count as part of it, and the one the next result goes directly above (their
    places in ``siblings``; the second is ``k`` itself where nothing lies directly on it).

    They are Roodini's results, shown or hidden, each with what the artist clipped to it. Those directly above the layer
    take the next result on top of them. A layer of the artist's ends that run, unless it is hidden and shows nothing.
    A result clipped to another layer of theirs never counts: it belongs to that one, and shows only inside it.
    Results above such a layer still count when they are older than it, so that nothing of it can be in them: with the
    photo chosen, PhotoCraft puts every new layer directly above the photo, under the results kept before. It numbers
    the layers in the order they are made; a .pcraft file keeps the numbers, other files number them from the lowest
    up, and a result above a layer is then taken for the newer one.

    ``newer``: the lowest number of the artist's layers passed so far. The third value is that after this level, for the
    level above, where the folder ``siblings`` are in is one of the items."""
    mine: set[int] = set()
    top = k
    base = None  # whether the layer that the clipped ones above it are clipped to counts; None: the chosen one's clip
    for j in range(k - 1, -1, -1):
        row = siblings[j]
        if _clipped(row) and base is not None:
            counts = base
        else:
            counts = is_result(row) and (newer is None or row.get("id") < newer)
        if counts:
            mine.add(j)
            if newer is None:
                top = j
        elif not is_result(row) and _shown(siblings, j):
            newer = _since(row) if newer is None else min(newer, _since(row))
        if not _clipped(row):
            base = counts
    return mine, top, newer


def _in_results(trail, folders):
    """``trail`` (``_locate``) cut off at the outermost folder of Roodini's results on it: one it made in this session
    (``folders``), or one with a result's name."""
    for i, (siblings, k) in enumerate(trail):
        if siblings[k].get("id") in folders or (is_folder(siblings[k]) and is_result(siblings[k])):
            return trail[: i + 1]
    return trail


def _patch(trail, folders) -> bool:
    """Whether the item ``trail`` leads to is a result of Roodini's on something of the artist's. One that covers the
    whole picture is not (``folders`` holds its id too): it is the photo from then on. Nor is one with nothing shown
    under it: PhotoCraft gives a photo merged with a result the result's name."""
    siblings, k = trail[-1]
    row = siblings[k]
    if not is_result(row) or (row.get("id") in folders and not is_folder(row)):
        return False
    return any(_visible(r) for rows, j in trail for r in rows[j + 1:] if isinstance(r, dict))


def resolve(tree, layer_id, folders=frozenset()) -> Scope | None:
    """The layer ``layer_id`` in ``tree``, or None when it is not there. A layer inside a folder of Roodini's results
    counts as that folder, so a result never goes into it. ``folders``: the ids of those Roodini made in this picture,
    and of results that cover all of it (``PhotoCraftBridge.result_groups``). A result that is switched off stands for
    the layer it lies on: Keep all leaves those, and PhotoCraft opens a file with its topmost layer chosen."""
    trail = _locate(tree, layer_id)
    if not trail:
        return None
    trail = _in_results(trail, folders)
    siblings, k = trail[-1]
    if is_result(siblings[k]) and not _visible(siblings[k]):
        k = next((j for j in range(k + 1, len(siblings)) if _visible(siblings[j])), k)
        trail = (*trail[:-1], (siblings, k))
    row = siblings[k]
    ancestors = [s[j] for s, j in trail[:-1]]
    scope = Scope(int(row["id"]), short(row.get("name")), _kind(row),
                  parent=ancestors[-1].get("id") if ancestors else None,
                  path=[str(a.get("name") or "") for a in ancestors], hidden=not _visible(row))
    scope.folder = next((short(a.get("name")) for a in ancestors if not _visible(a)), "")
    scope.result = _patch(trail, folders)
    mine, top, newer = (set(), k, 0) if scope.result else _part_of(siblings, k)
    scope.below = int(siblings[top]["id"])
    stack_top = k  # the topmost layer of the clip it is in, or that is on it
    while stack_top > 0 and _clipped(siblings[stack_top - 1]):
        stack_top -= 1
    if top < stack_top:
        pass  # the result goes above the whole clip, where nothing is clipped
    elif _clipped(row):
        base = next((r for r in siblings[k + 1:] if isinstance(r, dict) and not _clipped(r)), None)
        scope.clip, scope.base = "clipped", short(base.get("name")) if base else ""
    elif stack_top < k:
        scope.clip, scope.base = "base", scope.name
    later = _kind(row).casefold() in LATER and not _clipped(row)
    for depth in range(len(trail) - 1, -1, -1):  # the items above it, then those above each folder it is in, inside out
        items, at = trail[depth]
        if depth < len(trail) - 1:
            mine, top, newer = _part_of(items, at, newer)
        over = at if items is not siblings else top  # those before it lie above the place of the result
        shown = [(j, r) for j, r in enumerate(items[:at]) if isinstance(r, dict) and _shown(items, j)]
        scope.above.extend(_named(r) for j, r in shown if j not in mine)
        scope.older.extend(short(r.get("name")) for j, r in shown if j in mine and j < over)
        scope.off |= any(not _visible(r) and not is_result(r) for r in items[:over] if isinstance(r, dict))
        if later and not scope.under:
            scope.under = next((short(r.get("name")) for j, r in reversed(shown)
                                if j in mine and is_result(r) and r.get("id") < row["id"]), "")
    if is_folder(row):
        scope.own[:0] = _drawn_inside(row)
    elif _kind(row).casefold() not in ("pixel", ""):
        scope.own.insert(0, _named(row))
    return scope


def joins_clip(tree, layer_id) -> bool:
    """Whether PhotoCraft clips a layer it puts directly above ``layer_id``: it does when the one above that is clipped,
    so in between the layers of a clip, and not above the topmost."""
    trail = _locate(tree, layer_id)
    if not trail:
        return False
    siblings, k = trail[-1]
    return k > 0 and _clipped(siblings[k - 1])


def _count(tree) -> int:
    """How many visible layers the picture shows (folders' contents counted, the folders themselves not). A result of
    Roodini's, with what is clipped to it, counts with what lies under it; with nothing under it, it is the photo."""
    total, on_patch = 0, False
    for row in reversed(tree if isinstance(tree, list) else []):  # from the lowest up
        if not isinstance(row, dict):
            continue
        patch = is_result(row) and total > 0
        if not _clipped(row):
            on_patch = patch
        if not _visible(row) or patch or on_patch:
            continue
        total += _count(row.get("children")) if is_folder(row) and not is_result(row) else 1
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


def _fills(row: dict, size: tuple[int, int]) -> bool:
    """Whether a layer's pixels may reach over the whole canvas; its mask is not known here."""
    where = extent(row)
    if not isinstance(where, list):
        return where is not None
    x, y, width, height = where
    return x <= 0 and y <= 0 and x + width >= size[0] and y + height >= size[1]


def _photo_under(siblings: list, k: int, size: tuple[int, int], folders) -> int | None:
    """The artist's picture layer that the result ``siblings[k]`` lies on, None when there is none, or when a result in
    between may cover it."""
    for j in range(k, len(siblings)):
        row = siblings[j]
        base = next((r for r in siblings[j:] if not _clipped(r)), row)
        if not _visible(row):
            continue
        if row.get("id") in folders and not is_folder(row):
            return int(row["id"])  # it covers the picture: the photo from then on (``_patch``)
        if is_result(row):
            if _fills(row, size):
                return None
        elif not is_result(base):
            return int(row["id"]) if k in _part_of(siblings, j)[0] and _kind(row).casefold() in PICTURES else None
    return None


def again(tree, home: int, kept: bool, size: tuple[int, int], folders=frozenset(), *,
          left_out: bool = False) -> int | None:
    """The layer to choose after a Keep or a Discard: ``home``, the one the artist had chosen, so PhotoCraft's own tools
    see the photo and not the patch. None to leave the choice as it is. ``kept``: whether results stay in the picture;
    after a Discard it is ``home`` whatever that is. ``size``: the canvas.

    PhotoCraft opens a file with its topmost layer chosen, often a result of Roodini's. When the run read everything
    above it too (not ``left_out``), nobody chose that one on purpose, and the photo under it is chosen. Else the artist
    did, and the kept result stays chosen: the next run goes on with it."""
    trail = _locate(tree, home)
    if not trail:
        return None
    siblings, k = trail[-1]
    if not kept or not is_result(siblings[k]):
        return home
    scope = resolve(tree, home, folders)
    if not scope.result:
        return scope.id  # it is the photo by now (``_patch``), or it is switched off: the layer it lies on
    return None if left_out else _photo_under(*_in_results(trail, folders)[-1], size, folders)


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
    # Only a result that would land on a layer the artist switched off is told its place (``Scope.off``).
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


def _stays(items: list[str]) -> str:
    items = list(dict.fromkeys(items))  # Roodini's results often have the same name
    if not items:
        return ""
    if len(items) == 1:
        return STAYS_ONE.format(name=items[0])
    return STAYS_MANY.format(names=names(items))


def _here(s: dict) -> dict:
    return {"scope": LAYER, "layer": s["id"], "layerName": s["name"]}


def view(pc: dict | None, mode: str, on_layer: bool, margins=None) -> View:
    """The choice as a card shows it for ``mode`` (Edit "fill", "remove", "expand", Generate on a layer
    "generate"), from the watcher's ``pc`` snapshot. Without a layered picture there is nothing to choose and the job
    works as before (no ``params``)."""
    pc = pc if isinstance(pc, dict) else {}
    s = pc.get("layers") if pc.get("document") else None
    if mode not in MODES or not isinstance(s, dict):
        return View()
    if not (s.get("count", 0) >= 2 or s.get("hidden") or s.get("folder") or (s.get("result") and s.get("above"))):
        # One visible layer, with Roodini's results on it: the result lands on top, as it always did. Not on a layer the
        # artist switched off, say a cut-out person while the background is repaired: shown again, it would be covered.
        under_one = on_layer and s.get("off") and not s.get("above") and not s.get("older")
        return View(params=_here(s) if under_one else {})
    out = View(show=True, menu=LAYER_ITEM.format(name=s["name"]), params={"scope": PICTURE})
    if on_layer:
        out.scope, out.button = LAYER, LAYER_BUTTON.format(name=s["name"])
        out.tip = LAYER_TIP.format(name=s["name"]) + (CLIP_TIP.format(base=s["base"]) if s.get("clip") else "")
        out.params = _here(s)
        if s.get("hidden"):
            out.blocked = HIDDEN.format(name=s["name"])
        elif s.get("folder"):
            out.blocked = IN_HIDDEN.format(name=s["name"], folder=s["folder"])
        if out.blocked:
            out.line, out.warn = out.blocked, True
            return out
        covered = list(s.get("own") or [])
        stays = [item["name"] for item in s.get("above") or []] + list(s.get("older") or [])
        out.line = " ".join(part for part in (_cover(covered), _stays(stays)) if part)
        out.warn = bool(covered)
        if s.get("under"):
            out.line, out.warn = UNDER.format(name=s["name"], result=s["under"]), True
        return out
    area = "outside" if margins else pc.get("selection")
    covered = [i for i in list(s.get("above") or []) + list(s.get("own") or [])
               if i.get("kind", "").casefold() not in ("pixel", "") and meets(i.get("extent"), area)]
    out.line, out.warn = _cover(covered), bool(covered)
    if s.get("under"):
        out.line, out.warn = UNDER.format(name=s["name"], result=s["under"]), True
    return out
