# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Roodini's entries in PhotoCraft's Filter > Plug-ins menu, and the watch that notices them.

PhotoCraft's plug-ins are sandboxed WebAssembly filters that cannot reach anything
outside the pixels they are given. So each Roodini entry is a filter that changes
nothing: picking it leaves a history step named after it, which ``Watcher`` sees on
its next look at the document. The watcher deletes that step (so Undo and Redo never
meet it) and tells the companion which entry was picked.

The modules are written here, byte by byte (ABI v1 in PhotoCraft's docs/plugins.md):
no imports, a manifest in a data segment, a bump allocator and a ``pc_filter`` that
returns 0.
"""

from __future__ import annotations

import base64
import json
import math
import struct
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from . import brand, layer_scope
from .control import ControlClient, ControlError
from .right_tab import in_front, run_if, same_tab
from .selection_advice import document_key, selected_by, selection_key, tab_file

# (action, menu label). The label is also the name of the history step the entry leaves.
# One entry: everything else is in the Roodini bar it opens.
ENTRIES = (("panel", brand.MENU_LABEL),)
# Entries earlier versions added (removed from a PhotoCraft that still has them).
OLD_ACTIONS = ("fill", "remove", "expand", "txt2img")
PLUGIN_PREFIX = brand.PLUGIN_PREFIX
# OpenFill's ids, up to 0.48: a PhotoCraft it set up and Roodini attached to may still have them. Removed, as the old
# actions are; a pick of one still left (its label is the old name) still opens the bar (LABEL_ACTION).
LEGACY_PREFIXES = brand.LEGACY_PLUGIN_PREFIXES
LEGACY_ENTRIES = tuple(("panel", label) for label in brand.LEGACY_MENU_LABELS)
VERSION = "1.0.0"


# WebAssembly --------------------------------------------------------------------------


def _uleb(n: int) -> bytes:
    out = bytearray()
    while True:
        byte, n = n & 0x7F, n >> 7
        out.append(byte | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _sleb(n: int) -> bytes:
    out = bytearray()
    while True:
        byte, n = n & 0x7F, n >> 7
        done = (n == 0 and not byte & 0x40) or (n == -1 and byte & 0x40)
        out.append(byte if done else byte | 0x80)
        if done:
            return bytes(out)


def _vec(items: list[bytes]) -> bytes:
    return _uleb(len(items)) + b"".join(items)


def _section(kind: int, body: bytes) -> bytes:
    return bytes([kind]) + _uleb(len(body)) + body


def _name(text: str) -> bytes:
    raw = text.encode("utf-8")
    return _uleb(len(raw)) + raw


def _func(local_i32: int, code: bytes) -> bytes:
    body = _vec([_uleb(local_i32) + b"\x7f"] if local_i32 else []) + code + b"\x0b"
    return _uleb(len(body)) + body


I32, I64 = 0x7F, 0x7E


def plugin_module(manifest: dict[str, Any]) -> bytes:
    """A filter plug-in that leaves the pixels as they are."""
    data = json.dumps(manifest, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    base = 1024
    types = [
        b"\x60" + _vec([]) + _vec([bytes([I32])]),  # () -> i32
        b"\x60" + _vec([]) + _vec([bytes([I64])]),  # () -> i64
        b"\x60" + _vec([bytes([I32])]) + _vec([bytes([I32])]),  # (i32) -> i32
        b"\x60" + _vec([bytes([I32])] * 8) + _vec([bytes([I32])]),  # pc_filter
    ]
    abi = _func(0, b"\x41" + _sleb(1))
    manifest_ptr = _func(0, b"\x42" + _sleb((len(data) << 32) | base))
    # pc_alloc(size): grow by ceil(size / 64 KiB) pages and return the old end, or 0
    alloc = _func(
        1,
        b"\x20\x00\x41"
        + _sleb(0xFFFF)
        + b"\x6a\x41"
        + _sleb(16)
        + b"\x76"  # (size + 65535) >> 16
        + b"\x40\x00\x22\x01"  # memory.grow, local.tee 1
        + b"\x41"
        + _sleb(-1)
        + b"\x46"  # == -1
        + b"\x04\x7f\x41\x00\x05\x20\x01\x41"
        + _sleb(16)
        + b"\x74\x0b",  # if 0 else old << 16
    )
    no_op = _func(0, b"\x41\x00")
    exports = [
        _name("memory") + b"\x02\x00",
        _name("pc_abi_version") + b"\x00\x00",
        _name("pc_manifest") + b"\x00\x01",
        _name("pc_alloc") + b"\x00\x02",
        _name("pc_filter") + b"\x00\x03",
    ]
    return (
        b"\x00asm"
        + struct.pack("<I", 1)
        + _section(1, _vec(types))
        + _section(3, _vec([_uleb(i) for i in range(4)]))
        + _section(5, _vec([b"\x00" + _uleb(1)]))
        + _section(7, _vec(exports))
        + _section(10, _vec([abi, manifest_ptr, alloc, no_op]))
        + _section(11, _vec([b"\x00\x41" + _sleb(base) + b"\x0b" + _uleb(len(data)) + data]))
    )


def manifest(action: str, label: str) -> dict[str, Any]:
    return {
        "id": PLUGIN_PREFIX + action,
        "name": label,
        "version": VERSION,
        "kind": "filter",
        "author": brand.PLUGIN_AUTHOR,
        "description": "Opens Roodini (runs next to PhotoCraft). Changes nothing by itself.",
        "params": {},
        "overlap": 0,
        "area": "content",
    }


class MenuNotReady(ControlError):
    """PhotoCraft has plug-ins but refused to add Roodini's entry for now, as while one of its dialogs is open."""


# What a PhotoCraft without plug-ins answers to plugin.install, and one that takes none from another program: 0.25
# switched the command off for automation. Any other refusal is tried again (keep_installing).
NO_PLUGINS = ("unknown command", "unknown method", "ambient filesystem paths and is disabled")
NONE_ADDED = "(this PhotoCraft takes no entry from an add-on)"
# Seconds between the tries after a refusal at start; the last one from then on.
RETRY_DELAYS = (2, 3, 5, 10)


def install(client: ControlClient) -> list[str]:
    """Add Roodini's entries to Filter > Plug-ins (plug-ins last as long as the PhotoCraft
    process). The labels installed; empty when this PhotoCraft takes none (NO_PLUGINS). MenuNotReady
    when PhotoCraft refused for another reason, as while a dialog is open."""
    for plugin_id in old_plugin_ids():
        try:
            client.run("plugin.remove", id=plugin_id)
        except ControlError:
            pass  # not installed
    done = []
    for action, label in ENTRIES:
        data = base64.b64encode(plugin_module(manifest(action, label))).decode("ascii")
        try:
            client.run("plugin.install", data=data, replace=True)
            done.append(label)
        except ControlError as err:
            if any(words in str(err).casefold() for words in NO_PLUGINS):
                break  # and none of the others
            raise MenuNotReady(str(err)) from err
    return done


def old_plugin_ids() -> list[str]:
    """The ids of entries this companion no longer adds, all of them its own (its prefix, or OpenFill's): the actions
    of earlier versions under either prefix, and OpenFill's ids of the current entries."""
    ids = [PLUGIN_PREFIX + action for action in OLD_ACTIONS]
    for prefix in LEGACY_PREFIXES:
        ids += [prefix + action for action in (*(action for action, _label in ENTRIES), *OLD_ACTIONS)]
    return ids


def keep_installing(client: ControlClient, stop: threading.Event, say: Callable[..., None] = print,
                    delays: tuple[float, ...] = RETRY_DELAYS) -> list[str]:
    """Add the entries in the background after PhotoCraft refused them at start (a dialog was open, say). Tries again
    after each of ``delays`` and then every last one, until it works or ``stop`` is set (PhotoCraft closed, Roodini
    stops). Says why it waits only when the reason changes, and when it worked."""
    told, tries = None, 1
    while True:
        if stop.wait(delays[min(tries - 1, len(delays) - 1)]):
            return []
        tries += 1
        try:
            labels = install(client)
        except ControlError as err:  # MenuNotReady too
            if str(err) != told:
                told = str(err)
                say("Filter > Plug-ins: not added yet:", told)
            continue
        say("Filter > Plug-ins:", f"{', '.join(labels)} (added on try {tries})" if labels else NONE_ADDED)
        return labels


# Watching -----------------------------------------------------------------------------

LABEL_ACTION = {label: action for action, label in (*LEGACY_ENTRIES, *ENTRIES)}
# The History steps a pick of an entry leaves (Service.MENU_LABELS, selection.PICK_STEPS): Roodini's and OpenFill's.
PICK_LABELS = frozenset(LABEL_ACTION)
# Roodini's own short-lived tabs: its copies, and the helper pictures it opens under a few fixed names or, when those
# are all in use, a one-off name (bridge.PhotoCraftBridge._write).
SCRATCH_NAME = brand.SCRATCH_TAB


@dataclass
class DocInfo:
    """What the companion shows about PhotoCraft (refreshed by ``Watcher``)."""

    connected: bool = False
    error: str = ""
    name: str = ""
    index: int | None = None
    width: int = 0
    height: int = 0
    mode: str = ""
    selection: list[int] | None = None
    selected_by: tuple = ()  # the steps of its History that have made it (selection_advice.selected_by)
    active_layer_kind: str = ""
    documents: int = 0
    updated: float = 0.0
    waiting: bool = False  # PhotoCraft has stopped answering (window hidden on Wayland)
    revision: int = 0
    active_layer: int | None = None
    # The tab's file, "" for a picture never saved. With the tab's place it tells two open pictures of one name apart.
    path: str = ""
    # The chosen layer and the layers around it (``layer_scope.summary``); None without a layer tree.
    layers: dict | None = None
    # How the picture in front sits in PhotoCraft's window (``view_of``); None when that cannot be told. Not part of
    # the document or selection keys: zooming never makes a click stale.
    view: dict | None = None
    # PhotoCraft's window around the picture (``chrome_of``): its canvas area, its floating task bar, an open dialog,
    # panels hidden with Tab. Read on every look, with or without a picture; None before the first.
    chrome: dict | None = None
    # What the new Select reads from every look (``facts_of``), with or without a picture. None: not reported.
    tool: str | None = None
    pick_mode: str | None = None  # the selection mode of that tool; ``mode`` above is the picture's colour mode
    quick_mask: bool = False
    menu_open: bool = False
    stamp: int = 0
    brush: float | None = None  # how wide PhotoCraft's Selection Brush paints, in the picture's pixels
    brushless: bool = False  # this PhotoCraft has none (``brushless``)
    flat: bool | None = None
    unfinished: bool = False  # a transform or a crop is not applied yet (``unfinished_of``)
    rulers: bool | None = None  # whether PhotoCraft shows its rulers: a preference, which ``ui.inspect`` does not tell
    history: tuple = ()  # the names of the picture's steps, oldest first: what its selection was made with (sides)
    tabs: tuple = ()  # every open picture (``tabs_of``): the first removal looks for its sample among them

    def facts(self) -> dict[str, Any]:
        """The same under the names of ``facts_of``, with the rulers and the picture's revision."""
        return {"tool": self.tool, "pickMode": self.pick_mode, "quickMask": self.quick_mask, "menuOpen": self.menu_open,
                "stamp": self.stamp, "flat": self.flat, "unfinished": self.unfinished, "rulers": self.rulers,
                "revision": self.revision, "tabs": self.tabs, "brush": self.brush, "brushless": self.brushless}

    def snapshot(self) -> dict[str, Any]:
        if not self.connected:
            return {"connected": False, "error": self.error}
        if not self.name:
            return {"connected": True, "document": None, "waiting": self.waiting, "chrome": self.chrome, **self.facts()}
        return {
            "connected": True,
            "waiting": self.waiting,
            "document": {"name": self.name, "width": self.width, "height": self.height, "mode": self.mode,
                         "index": self.index, "path": self.path},
            "selection": self.selection,
            "selectedBy": self.selected_by,
            "documentKey": document_key(
                self.index, self.name, self.revision, self.width, self.height, self.selection, self.active_layer
            ),
            "selectionKey": selection_key(
                self.index, self.name, self.revision, self.width, self.height, self.selection, self.active_layer
            ),
            "layers": self.layers,
            "view": self.view,
            "chrome": self.chrome,
            "history": self.history,
            **self.facts(),
        }


def _number(value) -> float | None:
    return float(value) if type(value) in (int, float) and math.isfinite(value) else None


def canvas_of(rects, index):
    """The canvas of the open picture at ``index`` in a ``ui.inspect`` reply's ``rects``: PhotoCraft names each by its
    picture's place among the open ones ("canvas.0", "canvas.1") and leaves out those not in its main window: another
    tab's, or a picture in a window of its own. Never another picture's canvas: clicks would land on the wrong one."""
    return rects.get(f"canvas.{index}") if isinstance(rects, dict) else None


def view_of(ui: dict, active: dict | None, docs: list) -> dict | None:
    """Where the picture in front sits in PhotoCraft's window, from a ``ui.inspect`` reply: its zoom and centre
    (``views``, the entry of the picture's size, or the one at its tab's place when sizes collide), its canvas
    rectangle (``canvas_of``, window points) and the window (points, pixels per point). None when any of it is
    missing, while a fit or fill is pending, for a rotated or mirrored view, or when pictures are not shown as tabs:
    the results card then keeps its usual place. These names come from an older PhotoCraft and are read defensively."""
    try:
        if not isinstance(ui, dict) or not isinstance(active, dict):
            return None
        view, views = ui.get("view") or {}, ui.get("views")
        rect = canvas_of(ui.get("rects"), active.get("index"))
        window = ui.get("window") or {}
        if not isinstance(views, list) or not views or not isinstance(rect, (list, tuple)) or len(rect) != 4:
            return None
        # The current PhotoCraft (live, round 3) reports no "arrange"; a picture floating in its own window
        # has no canvas in ``rects`` there, which the check above refuses. An older "arrange" other than tabs still
        # refuses.
        if view.get("arrange", "tabs") != "tabs" or view.get("flip_horizontal") is not False:
            return None
        size = [int(active.get("width") or 0), int(active.get("height") or 0)]
        same = [v for v in views if isinstance(v, dict) and list(v.get("doc_size") or []) == size]
        if len(same) > 1:
            place = next((i for i, d in enumerate(docs) if d is active), None)
            same = [views[place]] if place is not None and len(views) == len(docs) and views[place] in same else []
        if len(same) != 1:
            return None
        v = same[0]
        if v.get("fit_pending") or v.get("fill_pending") or (_number(v.get("rotation")) or 0.0) != 0.0:
            return None
        zoom, center = _number(v.get("zoom")), v.get("center")
        width, height, ppp = (_number(window.get(k)) for k in ("width", "height", "pixelsPerPoint"))
        canvas = [_number(n) for n in rect]
        if (not zoom or zoom <= 0 or not isinstance(center, (list, tuple)) or len(center) != 2
                or None in canvas or not width or not height or not ppp or ppp <= 0):
            return None
        cx, cy = _number(center[0]), _number(center[1])
        if cx is None or cy is None:
            return None
        # For the pick on the picture (canvas_pick): an open dialog (as PhotoCraftBridge.dialog_open reads it), and
        # PhotoCraft's floating task bar over the canvas (window points), which must stay clickable. Missing: none.
        dialogs = ui.get("dialogs")
        holes = []
        task_bar = ui.get("taskBar")
        if isinstance(task_bar, dict) and task_bar.get("visible") is True:
            hole = task_bar.get("rect")
            if isinstance(hole, (list, tuple)) and len(hole) == 4 and None not in (box := [_number(n) for n in hole]):
                holes.append(box)
        return {"document": [active.get("index"), active.get("name")], "zoom": zoom, "center": [cx, cy],
                "canvas": canvas, "window": [width, height], "ppp": ppp,
                "dialog": isinstance(dialogs, list) and len(dialogs) > 0, "holes": holes}
    except (AttributeError, TypeError, ValueError):
        return None


def _rect_of(value) -> list[float] | None:
    if isinstance(value, (list, tuple)) and len(value) == 4:
        box = [_number(n) for n in value]
        if None not in box and box[2] > box[0] and box[3] > box[1]:
            return box
    return None


# The panels Tab hides in PhotoCraft (as in Photoshop): the tools, the options bar and the dock.
TAB_PANELS = ("dock", "toolbar", "options_bar")
# Flags a PhotoCraft may give for panels hidden with Tab. 0.25 gives none of them, and does not say it in ``panels``
# either: ``_all_away`` finds it out there.
TAB_FLAGS = ("panelsHidden", "panels_hidden", "hidePanels", "hide_panels")
EDGE = 14  # points: the canvas is that near to the window's side while no panel stands there (10 in 0.25)
UNSAVED = "discard"  # what 0.25 calls its question whether the changes shall be saved, before it closes a picture or itself


def _docks(layout) -> set[str]:
    """The sides ("Start", "End") at which PhotoCraft's own list of its panels (``docking.layout``) has some."""
    found, rest = set(), [layout]
    while rest:
        one = rest.pop()
        if isinstance(one, dict):
            dock = one.get("Dock")
            if isinstance(dock, dict) and any(group.get("panels") for column in dock.get("columns") or ()
                                              for group in column.get("groups") or ()):
                found.add(str(dock.get("side")))
            rest += one.values()
        elif isinstance(one, list):
            rest += one
    return found


def _all_away(ui: dict, canvas, window) -> bool | None:
    """Whether Tab has hidden PhotoCraft's panels, as 0.25 shows it: its list of them goes on naming what stands at the
    sides, and the canvas reaches the window's edge there all the same. An artist who has closed them for good has none
    in that list. Not in Full Screen Mode, where the edge is always reached; None where any of it is not told."""
    docking = ui.get("docking")
    if canvas is None or None in window or not isinstance(docking, dict) or not isinstance(docking.get("layout"), dict):
        return None
    if (ui.get("view") or {}).get("screen_mode") == "fullScreen":
        return False
    room = {"Start": canvas[0], "End": window[0] - canvas[2]}
    sides = _docks(docking["layout"].get("root")) & set(room)
    return bool(sides) and all(room[side] <= EDGE for side in sides)


def _canvas_area(rects: dict, index) -> list[float] | None:
    """The part of PhotoCraft's main window that the toolbars belong on: the canvas of the picture in front, at
    ``index``, or the first one there where that picture has a window of its own."""
    places = [int(name[7:]) for name in rects if str(name).startswith("canvas.") and str(name)[7:].isdecimal()]
    for place in (index, *sorted(places)):
        box = _rect_of(canvas_of(rects, place))
        if box is not None:
            return box
    return None


def chrome_of(ui: dict) -> dict | None:
    """What of PhotoCraft's window Roodini's toolbars must keep clear of, from a ``ui.inspect`` reply, in window
    points: ``canvas`` (``_canvas_area``, the area the picture is shown in) and ``window`` (its width and height);
    ``holes`` (PhotoCraft's floating task bar while it shows); ``strip``, whether that one hangs under the picture (it is
    switched on, and nobody has moved or pinned it); ``dialog``, True while a dialog is open (``dialogs``,
    confirmed live, or the start-up shortcuts question ``kysOffer`` or the updates window ``updatesOpen``); and
    ``tab``, True while Tab has hidden PhotoCraft's panels: a flag of TAB_FLAGS, ``panels`` reporting each of
    TAB_PANELS off, or ``_all_away``. A missing field is None (or [] for holes): the toolbars then keep their usual
    ways."""
    try:
        if not isinstance(ui, dict):
            return None
        rects = ui.get("rects") if isinstance(ui.get("rects"), dict) else {}
        window = ui.get("window") if isinstance(ui.get("window"), dict) else {}
        size = [_number(window.get(k)) for k in ("width", "height")]
        holes = []
        task_bar = ui.get("taskBar")
        if isinstance(task_bar, dict) and task_bar.get("visible") is True:
            hole = _rect_of(task_bar.get("rect"))
            if hole is not None:
                holes.append(hole)
        strip = isinstance(task_bar, dict) and task_bar.get("enabled") is True and not (
            task_bar.get("pinned") or task_bar.get("at") or task_bar.get("offset"))
        dialog = None
        if isinstance(ui.get("dialogs"), list):
            dialog = len(ui["dialogs"]) > 0
        if ui.get("kysOffer") or ui.get("updatesOpen") is True:
            dialog = True
        asks = next((one["fields"] for one in ui.get("dialogs") or () if isinstance(one, dict) and one.get("id") == UNSAVED and isinstance(one.get("fields"), dict)), None)
        view = ui.get("view") if isinstance(ui.get("view"), dict) else {}
        tab = None
        panels = ui.get("panels")
        if isinstance(panels, dict) and all(k in panels for k in TAB_PANELS):
            tab = all(panels[k] is False for k in TAB_PANELS)
        if any(ui.get(k) is True or view.get(k) is True for k in TAB_FLAGS):
            tab = True
        session = ui.get("session") if isinstance(ui.get("session"), dict) else {}
        canvas = _canvas_area(rects, session.get("active"))
        away = _all_away(ui, canvas, size)
        if away is not None:
            tab = tab or away
        found = {"canvas": canvas, "window": size if None not in size and min(size) > 0 else None,
                 "holes": holes, "strip": strip, "dialog": dialog, "tab": tab}
        return found if asks is None else {**found, "asks": {name: asks.get(name) for name in ("document", "command", "remaining")}}
    except (AttributeError, TypeError, ValueError):
        return None


MODES = ("replace", "add", "subtract", "intersect")
# PhotoCraft keeps a selection mode for these tools alone; for every other one it reports 0 (its state/tool_options.rs).
MODE_TOOLS = frozenset({"RectMarquee", "EllipseMarquee", "SingleRowMarquee", "SingleColumnMarquee", "Lasso",
                        "PolygonLasso", "MagneticLasso", "MagicWand", "ObjectSelection", "Patch", "ContentAwareMove"})
# Something is open or unfinished over the picture while one of these holds anything (its control/inspect.rs).
OPEN = ("canvasToolMenu", "layerMenu", "brushModeMenu", "brushPicker", "layerPicker", "textEdit", "camTransform",
        "typeTransform", "perspectiveCrop")
# What a menu, a panel or the options bar can change. Not the zoom and place of the picture ("views").
CHANGES = ("tool", "selectionMode", "toolOptions", "artboardTool", "brush", "selectionBrush", "panels", "dockTabs",
           "docking", "optionsBar", "view", "session", "document", "dialogs", "distort", "windows")


def facts_of(ui: dict) -> dict:
    """What the new Select reads from every look at PhotoCraft, a ``ui.inspect`` reply. ``tool``: its tool.
    ``pickMode``: that tool's selection mode (MODES), None for a tool without one. ``quickMask``: whether it is on.
    ``menuOpen``: something is open or unfinished over the picture that PhotoCraft reports. ``stamp``: a number that
    changes with everything a menu, a panel or the options bar can change, and not with the zoom. ``flat``: the picture
    is one layer. ``brush``: how wide its Selection Brush paints. What an older PhotoCraft does not report is None or False."""

    def part(name):
        return ui.get(name) if isinstance(ui.get(name), dict) else {}

    tool, doc, mode = ui.get("tool"), part("document"), ui.get("selectionMode")
    tool = tool if isinstance(tool, str) else None
    magnetic = part("magnetic")
    opened = (any(ui.get(name) for name in OPEN) or ui.get("strokeOptionsOpen") is True
              or part("toolPresetPicker").get("open") is True  # always filled: with the presets it would list
              or bool(magnetic.get("path") or magnetic.get("anchors"))  # always filled: with empty lists
              or any(part("distort").values()))  # Puppet Warp, Perspective Warp, Select and Mask and their like
    layers = doc.get("layers")
    return {
        "tool": tool,
        "pickMode": MODES[mode] if tool in MODE_TOOLS and type(mode) is int and 0 <= mode < 4 else None,
        "quickMask": doc.get("quickMask") is True,
        "menuOpen": opened,
        "brush": _number(part("selectionBrush").get("size")),
        "stamp": hash(json.dumps([ui.get(name) for name in CHANGES], sort_keys=True, default=str)),
        "flat": len(layers) == 1 and not layers[0].get("children") if isinstance(layers, list) and layers else None,
    }


def brushless(ui: dict) -> bool:
    """Whether this PhotoCraft is too old to have a Selection Brush: its report tells of its ordinary brush and of no other (0.23.1).
    Asked for it all the same, it writes "unknown command" in orange into its own status line."""
    return isinstance(ui, dict) and "brush" in ui and "selectionBrush" not in ui


def unfinished_of(ui: dict) -> bool:
    """Whether a transform or a crop is not applied yet: PhotoCraft's Esc and Enter end it. No look names one, but
    meanwhile the menu of the Layers panel cannot make a new layer (0.25), or it is gone. False where that menu is not
    reported, as by an older PhotoCraft."""
    if not isinstance(ui.get("document"), dict) or not isinstance(ui.get("panelMenus"), dict):
        return False
    rows = ui["panelMenus"].get("layers")
    if not isinstance(rows, list) or not rows:
        return False
    return not any(isinstance(row, dict) and row.get("id") == "layer.new.layer" and row.get("enabled") is not False
                   for row in rows)


def tabs_of(ui: dict) -> tuple:
    """Every open picture in a ``ui.inspect`` reply, in the order of its tabs, under the names of ``pc["document"]``."""
    session = ui.get("session") if isinstance(ui.get("session"), dict) else {}
    return tuple({"index": d.get("index"), "name": str(d.get("name") or ""), "path": d.get("path") or "",
                  "width": d.get("width") or 0, "height": d.get("height") or 0}
                 for d in session.get("documents") or () if isinstance(d, dict))


LOOK_GAP = 0.05  # s from the beginning of a look to that of one asked for (Watcher.look_soon)
LOOKS_KEPT = 8
RULERS = "unitsAndRulers.showRulers"


@dataclass
class Watcher:
    """Polls PhotoCraft: keeps ``info`` current and reports picks of Roodini's entries."""

    client: ControlClient
    on_pick: Callable[[str], None]
    interval: float = 0.4
    info: DocInfo = field(default_factory=DocInfo)
    lock: threading.Lock = field(default_factory=threading.Lock)
    _seen: dict[tuple[int, str], int] = field(default_factory=dict)
    # How far the steps Roodini's entries leave, and their deletion, moved each document's revision (own_revisions).
    _own: dict[tuple[int, str], int] = field(default_factory=dict)
    _stop: threading.Event = field(default_factory=threading.Event)
    # Told every regular look's ui.inspect reply (Service.follow_results): the results card follows Undo, Save As and
    # closing. Not the looks asked for in between (``look_soon``): it takes two looks in a row for 0.4 s.
    on_view: Callable[[dict], None] | None = None
    # The folders Roodini made for results in a picture, by its name (PhotoCraftBridge.result_groups): a layer chosen
    # inside one counts as that folder (layer_scope.resolve).
    result_groups: Callable[[str], frozenset] = lambda _name: frozenset()
    # Told the same but those of Roodini's own short-lived tabs (uncover.Uncover.watch, lent_tool.LentTool.watch).
    on_ui: Callable[[dict], None] | None = None
    # Whether PhotoCraft is asked if it shows its rulers, which lie over the canvas it reports: while the picture itself
    # takes picks (canvas_pick, canvas_live).
    rulers_wanted: bool = False
    _wake: threading.Event = field(default_factory=threading.Event)
    _asked: float = float("-inf")
    _looks: deque = field(default_factory=lambda: deque(maxlen=LOOKS_KEPT))

    def start(self) -> None:
        threading.Thread(target=self._loop, name="roodini-watch", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    @property
    def stopping(self) -> threading.Event:
        """Set once the watch ends (stop): work in the background tied to PhotoCraft waits on it (keep_installing)."""
        return self._stop

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            return self.info.snapshot()

    def look_soon(self) -> None:
        """Look at PhotoCraft again at once instead of at the end of ``interval``, though never sooner than LOOK_GAP
        after the look before. A look that is under way does not count: it began before this was asked."""
        self._asked = time.monotonic()
        self._wake.set()

    def looks_since(self, began: float) -> list[tuple[float, dict]]:
        """The looks begun after ``began`` (time.monotonic()), oldest first, each as (the moment before the call,
        snapshot): the last LOOKS_KEPT at most, and none of Roodini's own tabs."""
        with self.lock:
            return [look for look in self._looks if look[0] > began]

    def _keep(self, began: float) -> None:
        with self.lock:
            self._looks.append((began, self.info.snapshot()))

    def _rulers(self) -> bool | None:
        """Whether PhotoCraft shows its rulers. Where it does not say (one of its dialogs is open), what was heard
        last stays."""
        try:
            said = self.client.run("prefs.get", path=RULERS)
        except ControlError:
            return self.info.rulers
        said = said.get("value") if isinstance(said, dict) else said
        return said if isinstance(said, bool) else self.info.rulers

    def _facts(self, ui: dict) -> dict[str, Any]:
        """``facts_of`` under DocInfo's names. An odd reply leaves them unknown and never stops the watch. The rulers
        are no part of it: what was heard of them last stays."""
        try:
            found = facts_of(ui)
        except (AttributeError, TypeError, ValueError):
            found = {}
        try:
            tabs = tabs_of(ui)
        except (AttributeError, TypeError, ValueError):
            tabs = ()
        try:
            unfinished = unfinished_of(ui)
        except (AttributeError, TypeError, ValueError):
            unfinished = False
        return {"tool": found.get("tool"), "pick_mode": found.get("pickMode"),
                "quick_mask": found.get("quickMask", False), "menu_open": found.get("menuOpen", False),
                "stamp": found.get("stamp", 0), "brush": found.get("brush"), "flat": found.get("flat"), "unfinished": unfinished, "rulers": self.info.rulers,
                "tabs": tabs, "brushless": brushless(ui)}

    def own_revisions(self, index: int, name: str) -> int:
        """How far picks of Roodini's entries have moved this document's revision so far: each pick leaves a step and
        the watcher deletes it (``poll``), which changes the revision but not the document. A job that compares the
        revision with the one it started from (``Service._unchanged``) allows for this."""
        with self.lock:
            return self._own.get((int(index), str(name)), 0)

    def _follow(self, docs) -> None:
        """Keep each document's pick count with it when its tab moves (a tab before it closed): a count whose
        (index, name) is no longer open goes to the one open document of that name that has none; a closed
        document's count is dropped. A tab renamed in place (Save As) keeps its count when no open tab has the old
        name and the tab in that place, which has no count, is at the revision last seen there."""
        with self.lock:
            if not self._own:
                return
            revisions = {(int(d["index"]), str(d.get("name"))): d.get("revision") for d in docs
                         if d.get("index") is not None}
            open_now = set(revisions)
            for key in [key for key in self._own if key not in open_now]:
                count = self._own.pop(key)
                moved = [other for other in open_now if other[1] == key[1] and other not in self._own]
                renamed = not moved
                if renamed:
                    moved = [other for other in open_now if other[0] == key[0] and other not in self._own
                             and key in self._seen and revisions[other] == self._seen[key]]
                if len(moved) == 1:
                    self._own[moved[0]] = count
                    if renamed:
                        self._seen[moved[0]] = self._seen.pop(key)

    def _loop(self) -> None:
        due = float("-inf")  # when the next regular look begins
        while not self._stop.is_set():
            self._wake.clear()
            asked = self._asked  # one asked for meanwhile wakes the next round
            while time.monotonic() <= asked and not self._stop.is_set():
                self._stop.wait(0.002)  # its clock can stand still for 16 ms: a look asked for begins after the asking
            began = time.monotonic()
            regular = began >= due
            try:
                self.poll(extra=not regular)
            except Exception as err:  # noqa: BLE001 - keep watching
                with self.lock:
                    self.info.connected, self.info.error = False, str(err)
            if regular:
                due = time.monotonic() + self.interval
            if self._wake.wait(max(0.0, due - time.monotonic())):
                self._stop.wait(max(0.0, began + LOOK_GAP - time.monotonic()))

    def poll(self, extra: bool = False) -> str | None:
        """One look at PhotoCraft; the action picked from the menu since the last look, if any. ``extra``: one asked for
        between the regular ones."""
        began = time.monotonic()
        ui = self.client.call("ui.inspect")
        chrome, facts = chrome_of(ui), self._facts(ui)
        session = ui.get("session") or {}
        docs = session.get("documents") or []
        self._follow(docs)
        if self.on_view is not None and not extra:
            try:
                self.on_view(ui)
            except Exception:  # noqa: BLE001 - never stop watching
                pass
        active = next((d for d in docs if d.get("index") == session.get("active")), None)
        if active is None:
            with self.lock:
                self.info = DocInfo(connected=True, documents=len(docs), updated=time.time(), waiting=self.info.waiting,
                                    chrome=chrome, **facts)
            self._keep(began)
            return None
        if SCRATCH_NAME.fullmatch(str(active.get("name") or "")):
            return None  # Roodini's own short-lived document: keep showing the user's
        if self.on_ui is not None and not extra:
            try:
                self.on_ui(ui)
            except Exception:  # noqa: BLE001 - never stop watching
                pass
        key = (int(active["index"]), str(active.get("name")))
        revision = int(active.get("revision") or 0)
        doc = ui.get("document") or {}
        path = tab_file(ui)  # another file of the same name in this tab is another picture
        view = view_of(ui, active, docs)
        if self.rulers_wanted and (not extra or facts["rulers"] is None):
            facts["rulers"] = self._rulers()
        if view is not None:
            view["rulers"] = facts["rulers"]
        if (
            self.info.connected
            and self._seen.get(key) == revision
            and (self.info.index, self.info.name, self.info.path) == (*key, path)
            and (
                not doc
                or (
                    doc.get("activeLayer") == self.info.active_layer
                    and (doc.get("selectionBounds") if doc.get("hasSelection") else None) == self.info.selection
                )
            )
        ):
            with self.lock:  # a zoom or pan alone, another tool or panel: they follow, nothing else is read again
                self.info.view, self.info.chrome = view, chrome
                for name, value in facts.items():
                    setattr(self.info, name, value)
            self._keep(began)
            return None
        d = ui.get("document") or self.client.run("document.inspect") or {}
        history = list(d.get("history") or [])
        picked = None
        if history and history[-1] in LABEL_ACTION:
            picked = LABEL_ACTION[history[-1]]
            try:  # the entry changed nothing: take its step out of the history (and Redo)
                seen = int(d.get("revision") or revision)   # with the entry's step
                # Never out of another picture's, nor another step: what is deleted does not come back.
                gone, _ = run_if(self.client, lambda now: same_tab(active, [in_front(now)]), "history.deleteState", state=len(history) - 1)
                if not gone:
                    return None  # something else was done in this moment: the next look sees the step again
                d = self.client.run("document.inspect", document=key[0]) or d
                with self.lock:   # the entry's step moved the revision by one, as every step does, and so did its deletion
                    self._own[key] = self._own.get(key, 0) + 1 + max(0, int(d.get("revision") or seen) - seen)
            except ControlError:
                pass
        bounds = d.get("selectionBounds") if d.get("hasSelection") else None
        layer_kind = ""
        for row in d.get("layers") or []:
            if row.get("id") == d.get("activeLayer"):
                layer_kind = str(row.get("kind") or "")
        with self.lock:
            self.info = DocInfo(
                connected=True,
                name=key[1],
                index=key[0],
                width=int(d.get("width") or 0),
                height=int(d.get("height") or 0),
                mode=str(d.get("mode") or ""),
                selection=[int(v) for v in bounds] if bounds else None,
                selected_by=selected_by(d.get("history")) if bounds else (),
                active_layer_kind=layer_kind,
                documents=len(docs),
                updated=time.time(),
                waiting=self.info.waiting,
                revision=int(d.get("revision", revision)),
                active_layer=d.get("activeLayer"),
                path=path,
                history=tuple(map(str, d.get("history") or ())),
                layers=self._layers(d, key[1]),
                view=view,
                chrome=chrome,
                **facts,
            )
        self._keep(began)
        self._seen[key] = int(d.get("revision") or revision) if picked else revision
        if picked:
            self.on_pick(picked)
        return picked

    def _layers(self, doc: dict, name: str) -> dict | None:
        """``layer_scope.summary`` of the document read in this look; None when it lists no layers."""
        try:
            return layer_scope.summary(doc.get("layers"), doc.get("activeLayer"), self.result_groups(name))
        except Exception:  # noqa: BLE001 - an odd tree: the cards then offer no choice, and jobs work as before
            return None

    def set_waiting(self, waiting: bool) -> None:
        with self.lock:
            self.info.waiting = waiting
