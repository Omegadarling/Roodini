# SPDX-License-Identifier: Apache-2.0
"""Read-only PhotoCraft pixel sampling for removal suggestions."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from statistics import median

from .control import ControlError

# The steps of PhotoCraft's History that leave another selection than there was before, under the names of 0.25 and of
# earlier versions.
SELECTING = frozenset({
    "Rectangular Marquee", "Elliptical Marquee", "Single Row Marquee", "Single Column Marquee", "Lasso", "Polygonal Lasso",
    "Magnetic Lasso", "Quick Selection", "Object Selection", "Magic Wand", "Selection Brush", "Select Subject", "Select Sky",
    "Focus Area", "Color Range", "Grow", "Similar", "Select and Mask", "Load Selection", "Load Transparency",
    "Load Layer Mask", "Make Selection", "Type Mask", "Selection Change", "Add to Selection", "Subtract from Selection",
    "Intersect with Selection", "Expand Selection", "Contract Selection", "Border", "Border Selection", "Smooth",
    "Smooth Selection", "Feather", "Feather Selection", "Inverse", "Select Inverse", "Reselect", "Transform Selection",
    "Free Transform Selection", "Move Selection", "Enter Quick Mask", "Exit Quick Mask",
})
AFRESH = ("Open", "Deselect", "Select All", "Select Canvas")  # nothing or everything is selected then


def document_key(index, name, revision, width, height, bounds, active_layer=None):
    """Identify the view used for a click, including documents without a selection."""
    if index is None or not name:
        return ""
    fields = [index, name, revision, active_layer, width, height, list(bounds) if bounds else None]
    return hashlib.sha256(json.dumps(fields, ensure_ascii=True).encode()).hexdigest()[:24]


def selection_key(index, name, revision, width, height, bounds, active_layer=None):
    return document_key(index, name, revision, width, height, bounds, active_layer) if bounds else ""


def picture_key(snapshot):
    """The picture an unsent draft belongs to: its file (for a picture never saved, its tab), name and canvas size.
    Unlike documentKey it stays the same across layer clicks, strokes and selections, and two open files of one name
    (IMG_0001.JPG from two folders) are two pictures. A snapshot without a name falls back to its documentKey."""
    doc = snapshot.get("document") or {}
    size = doc.get("width"), doc.get("height")
    if doc.get("name") and all(size):
        return doc.get("path") or doc.get("index"), doc["name"], *size
    return snapshot.get("documentKey")


def tab_file(view):
    """The file of the tab in front of a ``ui.inspect`` reply, or "" for a picture never saved."""
    session = view.get("session") or {}
    row = next((d for d in session.get("documents") or [] if d.get("index") == session.get("active")), None) or {}
    return str(row.get("path") or (view.get("document") or {}).get("path") or "")


def live_selection_key(client):
    ui = client.call("ui.inspect")
    return _selected((ui.get("session") or {}).get("active"), ui.get("document") or {})


def _selected(index, doc):
    return selection_key(
        index,
        doc.get("name"),
        doc.get("revision"),
        doc.get("width"),
        doc.get("height"),
        doc.get("selectionBounds") if doc.get("hasSelection") else None,
        doc.get("activeLayer"),
    )


ALL = "100.0%"  # the measured share of a whole picture


def remember_area(bridge, index, doc, mask):
    """Measure the original selection on the reader's thread. Never read the editor from a badge poll."""
    key = _selected(index, doc)
    if not key or doc.get("revision") is None or mask is None or mask.mode != "L":
        return
    if mask.size != (doc.get("width"), doc.get("height")) or not all(mask.size):
        return
    # Feathered edges contribute proportionally. Keep only the answer and revision together,
    # never the full-size mask here and never the wider shadow or repair mask.
    total = mask.width * mask.height * 255
    weight = sum(value * count for value, count in enumerate(mask.histogram()))
    if weight == 0:
        return
    label = share_label(weight / total)
    bridge.selection_area = (key, label, _same_selection(index, doc, doc.get("selectionBounds"), selected_by(doc.get("history"))),
                             doc["revision"])
    bridge.whole_of = _named(doc) if label == ALL else None


def remember_all(bridge, index, doc):
    """Everything has just been selected in ``doc``: nothing has to be measured."""
    if _selected(index, doc) and doc.get("revision") is not None:
        bridge.selection_area = (_selected(index, doc), ALL, _same_selection(index, doc, doc.get("selectionBounds"),
                                                                            selected_by(doc.get("history"))), doc["revision"])
        bridge.whole_of = _named(doc)


def _named(doc):
    return doc.get("name"), doc.get("width"), doc.get("height")


def all_selected(bridge, snapshot) -> bool:
    """Whether the whole picture is known to be selected, not only something that reaches all its edges, as the picture
    around a dog does. Known, too, when the picture has changed since it was measured, as after a Discard."""
    from .selection import EVERYTHING, MASK_ONLY_EDITS

    doc, bounds = snapshot.get("document") or {}, snapshot.get("selection")
    if not bounds or list(bounds) != [0, 0, doc.get("width"), doc.get("height")]:
        return False
    if share := area_label(bridge, snapshot):
        return share == ALL
    # The newest step that has to do with the selection: PhotoCraft's own Select All, or an Inverse, which is none.
    last = next((step for step in reversed(snapshot.get("history") or ()) if step in MASK_ONLY_EDITS and step != "Save Selection"), "")
    # What was all of it once counts only while no such step is there: a backdrop taken with the Magic Wand reaches all the edges too.
    return last in EVERYTHING or (not last and getattr(bridge, "whole_of", None) == _named(doc))


def share_label(share):
    """A share of the picture as the bars write it: "4.6%", "<0.1%" or ">99.9%"."""
    label = f"{share:.1%}"
    if label == "0.0%":
        return "<0.1%"
    return ">99.9%" if label == "100.0%" and share < 1 else label


def selected_by(history):
    """The steps of a picture's History that have made the selection there is: those from the one on that left nothing or
    everything selected last. Layers and runs in between do not count, and an Undo takes its step out of the History."""
    steps = [str(step) for step in history or ()]
    first = max((i for i, step in enumerate(steps) if step in AFRESH), default=0)
    return tuple(step for step in steps[first:] if step in SELECTING or step in AFRESH)


def _same_selection(index, doc, bounds, steps):
    """What stays the same as long as a selection does, whatever else happens in the picture. ``steps``: ``selected_by``."""
    return index, doc.get("name"), doc.get("width"), doc.get("height"), tuple(bounds or ()), tuple(steps or ())


def note_area(bridge, snapshot, share):
    """The share of the picture that the selection of this ``snapshot`` covers, as it was measured (measure.Measure)."""
    label = share_label(share)
    bridge.selection_area = snapshot.get("documentKey"), label, _seen(snapshot), snapshot.get("revision")
    bridge.whole_of = _named(snapshot.get("document") or {}) if label == ALL else None


def _seen(snapshot):
    """``_same_selection`` of the watcher's snapshot."""
    doc = snapshot.get("document") or {}
    return _same_selection(doc.get("index"), doc, snapshot.get("selection"), snapshot.get("selectedBy"))


def let_go(bridge, snapshot):
    """The figure goes for good as soon as its picture is seen with another selection: the way back there may lead to
    one that only looks the same (the Magic Wand's step undone, and made again in another place)."""
    cached = getattr(bridge, "selection_area", None)
    if not isinstance(cached, tuple) or len(cached) < 4:
        return
    now, was, revision = _seen(snapshot), cached[2], snapshot.get("revision")
    # An older look at the picture than the one the figure is from says nothing.
    if now[:4] == was[:4] and now != was and None not in (revision, cached[3]) and revision > cached[3]:
        bridge.selection_area = None


def measured(bridge, snapshot):
    """Whether the share was measured for this very state of the picture."""
    cached = getattr(bridge, "selection_area", None)
    return isinstance(cached, tuple) and bool(snapshot.get("selection")) and cached[0] == snapshot.get("documentKey")


def area_label(bridge, snapshot):
    """The measured share of the picture, "" until there is one. It is kept as long as the selection is the same, so also
    after a run and Discard, or a click on a layer: every step there gives the picture another key. The same is a selection
    with the same bounds that no other step has made (``selected_by``): what the Magic Wand takes out of the whole
    picture leaves its bounds as they were."""
    cached = getattr(bridge, "selection_area", None)
    if not isinstance(cached, tuple) or not snapshot.get("selection"):
        return ""
    if cached[0] == snapshot.get("documentKey") or (
            len(cached) > 2 and (snapshot.get("document") or {}).get("name") and cached[2] == _seen(snapshot)):
        return cached[1]
    return ""


def inspect_pixels(size, bounds, pixel):
    """Sample the composite around the bounding box. Coordinates are always inside the canvas."""
    width, height = size
    left, top, w, h = bounds
    right, bottom = left + w, top + h
    inset = max(1, min(8, round(min(w, h) / 40)))
    step = max(1, min(5, round(max(width, height) / 450)))
    span = max(2, round(min(w, h) * 0.12))
    ring, differences, inside, jumps, bends = [], [], [], [], []
    previous = {}
    cache = {}

    def read(x, y):
        if not (0 <= x < width and 0 <= y < height):
            return None
        if (x, y) not in cache:
            cache[x, y] = pixel(x, y)
        rgba = cache[x, y]
        return rgba[:3] if rgba[3] >= 0.85 else None

    def outside(side, x, y, dx, dy, outward_x, outward_y):
        a = read(x, y)
        if a is None:
            return
        if side in previous:
            jumps.append(max(abs(v - k) for v, k in zip(a, previous[side], strict=True)))
        previous[side] = a
        ring.append(a)
        b, c = read(x + dx, y + dy), read(x - dy, y + dx)
        neighbors = [n for n in (b, c) if n is not None]
        if neighbors:
            differences.append(max(max(abs(v - k) for v, k in zip(a, n, strict=True)) for n in neighbors))
        # A defocused edge can look flat at pixel scale. Sample the lighting farther out.
        mid = read(x + outward_x, y + outward_y)
        far = read(x + 2 * outward_x, y + 2 * outward_y)
        if mid is not None and far is not None:
            bends.append(max(abs((u + v) / 2 - m) for u, v, m in zip(a, far, mid, strict=True)))

    for i in range(7):
        x = left + int((i + 0.5) * w / 7)
        y = top + int((i + 0.5) * h / 7)
        outside("top", x, top - inset - step, step, 0, 0, -span)
        outside("bottom", x, bottom + inset + step - 1, step, 0, 0, span)
        outside("left", left - inset - step, y, 0, step, -span, 0)
        outside("right", right + inset + step - 1, y, 0, step, span, 0)
    for j in range(4):
        for i in range(4):
            color = read(left + int((i + 0.5) * w / 4), top + int((j + 0.5) * h / 4))
            if color is not None:
                inside.append(color)

    def percentile(values, fraction):
        values = sorted(values)
        return values[round((len(values) - 1) * fraction)] if values else 0.0

    def luminance(c):
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

    luminances = [luminance(c) for c in ring]
    return {
        "coverage": w * h / (width * height),
        "aspect": max(w, h) / min(w, h),
        "samples": len(differences),
        "detail": percentile(differences, 0.75),
        "edge": percentile(differences, 0.9),
        "bend": percentile(bends, 0.9),
        "jump": percentile(jumps, 0.9),
        "range": percentile(luminances, 0.9) - percentile(luminances, 0.1),
        "cool": sum(c[2] > c[0] + 0.14 and c[1] > c[0] + 0.09 for c in ring) / max(1, len(ring)),
        "highlights": sum(min(c) > 0.80 for c in inside) / max(1, len(inside)),
        "chroma": median(max(c) - min(c) for c in ring) if ring else 0.0,
    }


LOOK_AGAIN = 2.0  # seconds after which a selection that could not be read is read once more


def points(size, bounds):
    """Every pixel that ``inspect_pixels`` may ask for."""
    asked = []
    inspect_pixels(size, bounds, lambda x, y: asked.append((x, y)) or (0.5, 0.5, 0.5, 1.0))
    return asked


class SelectionSampler:
    """Only sample on demand. Coalesce panel polls and discard obsolete work."""

    def __init__(self, client):
        self.client = client
        self.lock = threading.Lock()
        self.wanted = ""
        self.running = False
        self.completed = ""
        self.result = None
        self.failed = 0.0

    def request(self, snapshot):
        key = snapshot.get("selectionKey") or ""
        with self.lock:
            self.wanted = key
            if not key:
                self.completed, self.result = "", None
                return {"status": "empty", "tip": "Select the object and any shadow you want removed."}
            if key == self.completed:
                # A dialog of PhotoCraft's may have been open. Look again, and say what is known until then: else Remove would stay
                # off until the selection is made anew.
                if (self.result["status"] == "unavailable" and not self.running
                        and time.monotonic() - self.failed >= LOOK_AGAIN):
                    self.running, self.failed = True, time.monotonic()
                    threading.Thread(target=self._sample, args=(snapshot, key), name="roodini-advice", daemon=True).start()
                return dict(self.result, key=key)
            if not self.running:
                self.running = True
                threading.Thread(target=self._sample, args=(snapshot, key), name="roodini-advice", daemon=True).start()
        return {"status": "sampling", "tip": "Reading colors and edges around the selection…", "key": key}

    def _at_once(self, asked):
        """These pixels' colors, or None where PhotoCraft has to be asked for one after another."""
        each = getattr(self.client, "each", None)
        if each is None:
            return None
        try:
            colors = each("document.sampleColor", [dict(x=x, y=y, size=1, sampleLayer="all") for x, y in asked])
        except ControlError:
            return None
        return dict(zip(asked, colors, strict=True))

    def _sample(self, snapshot, key):
        result = None
        try:
            if live_selection_key(self.client) != key:
                return
            doc = snapshot["document"]

            reads = 0

            def pixel(x, y):
                nonlocal reads
                reads += 1
                if self.wanted != key or (reads % 16 == 0 and live_selection_key(self.client) != key):
                    raise InterruptedError
                return self.client.run("document.sampleColor", x=x, y=y, size=1, sampleLayer="all")

            size, bounds = (doc["width"], doc["height"]), snapshot["selection"]
            known = self._at_once(points(size, bounds))
            if self.wanted != key:
                return
            values = inspect_pixels(size, bounds, pixel if known is None else lambda x, y: known[x, y])
            if live_selection_key(self.client) == key:
                result = {"status": "ready", "features": values}
        except InterruptedError:
            pass
        except Exception:  # A manual method is always usable if the host cannot sample.
            result = {"status": "unavailable", "tip": "PhotoCraft could not sample this selection. Choose a Method."}
            self.failed = time.monotonic()
        finally:
            with self.lock:
                if result is not None and self.wanted == key:
                    self.completed, self.result = key, result
                self.running = False
