# SPDX-License-Identifier: Apache-2.0
"""Snapshot the artist's canvas, then apply one native, undoable selection change."""

from __future__ import annotations

import base64
import io
import math
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from PIL import Image, ImageChops

from roodini.supervisor import read_json, write_json

from . import brand, cut_out, exact, marked, right_tab, sides
from .bridge import BridgeError, PCImage, history_steps, layer_ids
from .control import ControlError
from .left_out import LeftOut
from .local_removal import grow_support
from .reach import STILL, small, still_there
from .right_tab import Tab, at_once, run_if
from .selection_advice import document_key, remember_area
from .selection_cache import Cut
from .tips import NO_PICTURE
from .wevisone import DEEPEST, DEFAULT_QUERY, HAZE, SURE, WeVisOne

STALE = "The document or selection changed. Use the updated preview and try again."
# A pick that ends after the picture or the selection changed (``Selection.run``): no preview is open by then.
PICK_STALE = "The picture or selection changed while Roodini was looking, so nothing was selected. Try again."
# A pick that ends after the picture itself changed (a stroke, a move, an Undo): a layer click or a selection does not.
PICTURE_CHANGED = "The picture changed while Roodini was looking, so nothing was selected. Pick again."
# The merged copy a layered document is read through. The document watcher ignores tabs of this name (menu.SCRATCH_NAME).
COPY_NAME = brand.EXPORT_TAB
COPY_NAMES = brand.EXPORT_TABS  # Roodini's, and OpenFill's a PhotoCraft it attached to may still show
NO_COPY = "PhotoCraft did not bring up the copy the preview is read from. Roodini tries again in a moment."
# What tells one tab from another in the session's list (its position can change when another tab closes).
TAB_IDENTITY = ("name", "path", "width", "height")
# Where a document is sampled (fractions of its width and height) to tell its merged copy from the copy of another
# tab of the same size. PhotoCraft 0.24.3 gives a composite pixel as [r, g, b, a] from 0 to 1 in every mode and depth,
# and a document and its merged copy agree within 0.009 (CMYK; 0.002 in RGB, also under faint layers; less in 16 bit).
PROBE_POINTS = (
    (0.5, 0.5),
    (0.17, 0.21),
    (0.83, 0.19),
    (0.21, 0.81),
    (0.79, 0.83),
    (0.5, 0.16),
    (0.15, 0.5),
    (0.85, 0.52),
    (0.48, 0.86),
)
# Read as well when those all show one colour (a plain or empty background), which tells one picture from no other.
PROBE_MORE = tuple(((column + 0.5) / 4, (row + 0.5) / 4) for row in range(4) for column in range(4))
PROBE_TOLERANCE = 0.03
# A copy that differs from its unchanged document this many reads in a row is not another document's (that takes a
# click in one instant): the pixels of that document cannot be compared, and its size alone is trusted from then on.
PROBE_DOUBTS = 2
OPERATIONS = {"replace": "new", "add": "add", "subtract": "subtract", "intersect": "intersect"}
# What each needs a selection for, said where there is none.
NOTHING_TO = {"subtract": "Nothing is selected yet, so there is nothing to take away.",
              "intersect": "Nothing is selected yet, so there is no overlap to keep."}
DRAW_FIRST = "Draw a rough selection around the object in PhotoCraft first, with the marquee or the lasso."
NOT_READ = "Roodini could not read PhotoCraft's selection. Try again."
NOTHING_YET = "Nothing is selected yet. Click an object first."
OTHER_PICTURE = "Another picture is in front now, so nothing was selected."
# A pick that would take the place of what the artist has selected since they clicked (``newer``).
NEWER = "You selected something else meanwhile, so this pick was left out."
# A click on a thing this large in the picture may have meant a part of it, so the bar says how to pick one.
PARTED = 0.05
OUTLINES = 8  # of the picks that are remembered, of all pictures together: 1.5 MB each (reach.small)
# What a click takes at each step of the slider (wevisone.at_depth), as the words beside it say.
TAKES = ("the whole thing", "a part of it", "a smaller part", "the smallest part")
DEFAULT_GROW_PIXELS = 4
MAX_GROW_PIXELS = 500
# These editor history commands only change the selection, or keep a copy of it (Save Selection): the names that every
# selection command of PhotoCraft 0.24.6 leaves, and those of earlier versions. Unknown steps, Undo, rewritten history
# and missed revisions take a fresh flat export. "Type Mask" is not one: its step can also take out the text layer it
# was made from, or print the letters into the picture.
MASK_ONLY_EDITS = {
    "Quick Selection", "Object Selection", "Magic Wand", "Lasso", "Polygonal Lasso", "Magnetic Lasso",
    "Rectangular Marquee", "Elliptical Marquee", "Single Row Marquee", "Single Column Marquee", "Selection Brush",
    "Load Selection", "Load Transparency", "Load Layer Mask", "Selection Change", "Make Selection", "Save Selection",
    "Add to Selection", "Subtract from Selection", "Intersect with Selection",
    "Select All", "Select Canvas", "Deselect", "Inverse", "Select Inverse", "Reselect", "Select Subject", "Select Sky", "Focus Area",
    "Expand Selection", "Contract Selection", "Border Selection", "Smooth Selection", "Feather Selection",
    "Grow", "Similar", "Color Range", "Transform Selection", "Move Selection", "Select and Mask",
    "Enter Quick Mask", "Exit Quick Mask",
}
EVERYTHING = ("Select All", "Select Canvas")  # what Select, All is called; the second one since PhotoCraft 0.25
# Select and Mask leaves this one name whatever it puts out. As a layer mask or a new layer it changes the picture, and
# nothing is selected after it (``selection_only``).
SELECT_AND_MASK = "Select and Mask"
# Steps a pick goes in after: the selection's own, and the one a pick of Roodini's menu entry leaves (menu.ENTRIES).
PICK_STEPS = MASK_ONLY_EDITS | set(brand.LEGACY_MENU_LABELS) | {brand.MENU_LABEL}


# After more of these the picture is read again without a further thought (``same_picture``).
MOVES = 100


class Refused(ValueError):
    """A pick that cannot be made as things are now. Nothing was looked for."""


@dataclass
class Outcome:
    """What became of a pick (``Service.pick``)."""

    action: str
    operation: str  # both as in pick_queue.Pick
    key: str  # the document key right after it
    empty: bool = False  # nothing is selected now
    reaches: bool = False  # exact: more than 10% of it lies outside the drawn shape
    large: bool = False  # a lit click on something that is PARTED of the picture or more
    rough: bool = False  # drawn by hand, some of it at least: a box, or a selection that is not known to be the picks' own
    part: bool = False  # a click or a box that took a part of a thing (wevisone.at_depth)
    no_part: bool = False  # one that was to, but there was none, so it took the whole thing
    words: str = ""
    # What is selected now is the picture around this thing, "" where it is a thing itself, None where nobody knows
    # (sides). Of a cut-out: what it was made of.
    around: str | None = ""
    named: str = ""  # the thing Edit's words name, where the click lay on it and it was taken ("the red leather jacket")
    other: tuple | None = None  # and what else the click may have meant: ("person" or "all", a Cut)
    there: Image.Image | None = None  # and where that thing lies, on a small copy
    matte: Image.Image | None = None  # the found object at the picture's size, for Service.parts
    layer: int | None = None  # the new layer of a cut-out
    cut_off: bool = False  # and whether the lower edge of the picture goes through it (cut_out.Done)


class Parts(NamedTuple):
    """What hangs on a picked object (``Service.parts``)."""

    extra: Cut  # lights up
    whole: Cut  # is loaded with "add"
    name: str = ""  # what it is, "the shoe", where the model says so


def valid_grow_pixels(value):
    return type(value) is int and 1 <= value <= MAX_GROW_PIXELS


def saved_grow_pixels(value):
    return value if valid_grow_pixels(value) else DEFAULT_GROW_PIXELS


def saved_depth(value) -> int:
    """How deep a click goes (``wevisone.at_depth``), as it was saved or sent: 0, the whole thing, for anything else."""
    return value if type(value) is int and 0 <= value <= DEEPEST else 0


def key_for(index, doc):
    return document_key(
        index,
        doc.get("name"),
        doc.get("revision"),
        doc.get("width"),
        doc.get("height"),
        doc.get("selectionBounds") if doc.get("hasSelection") else None,
        doc.get("activeLayer"),
    )


def pick_key(index, doc):
    """``key_for`` without the active layer: choosing another layer changes neither the picture nor the selection, so
    a pick (``Selection.run``) still goes in after it. A new step, a new revision or another tab still stop it."""
    return document_key(
        index,
        doc.get("name"),
        doc.get("revision"),
        doc.get("width"),
        doc.get("height"),
        doc.get("selectionBounds") if doc.get("hasSelection") else None,
    )


def tab_size(row):
    return (row.get("width"), row.get("height"))


def copies(tabs):
    """The tabs named as the merged copy is, lowest first."""
    return sorted(tab for tab, row in tabs.items() if row.get("name") in COPY_NAMES)


def _names(view, index, doc):
    """Whether the tab ``index`` is in front in a look at PhotoCraft, with a picture of ``doc``'s name."""
    return (view.get("session") or {}).get("active") == index and (view.get("document") or {}).get("name") == doc.get("name")


def newest_copy(tabs, leftovers):
    """The tab of the merged copy just made: the last of its name when there are more of them than the
    ``leftovers`` open before it. PhotoCraft adds a new tab after the others and keeps the name it is given."""
    named = copies(tabs)
    return named[-1] if len(named) > leftovers else None


def rivals(tabs, size, *not_these):
    """The rows of the tabs of ``size`` other than ``not_these``: what a copy of that size could also be a copy of."""
    return [row for tab, row in tabs.items() if tab not in not_these and tab_size(row) == size]


def same_pixels(one, other):
    """Whether two samples of the same points (``Selection._sample``) can be of one picture: every channel of every
    point agrees, as a document and its merged copy do."""
    return len(one) == len(other) and all(
        abs(a - b) <= PROBE_TOLERANCE
        for first, second in zip(one, other, strict=True)
        for a, b in zip(first, second, strict=True)
    )


def plain(sample):
    """Whether every point of a sample shows the same colour."""
    return same_pixels(sample, [sample[0]] * len(sample))


def active(client, expected):
    view = client.call("ui.inspect")
    doc = view.get("document") or {}
    if not doc:
        raise ValueError(NO_PICTURE)
    index = (view.get("session") or {}).get("active")
    if not expected or key_for(index, doc) != expected:
        raise ValueError(STALE)
    return index, doc


def _history(doc):
    """The History ``document.inspect`` and ``ui.inspect`` report, or None from a host that reports none."""
    history = doc.get("history") if isinstance(doc, dict) else None
    return list(history) if isinstance(history, list) else None


def selection_only(steps, doc, known=MASK_ONLY_EDITS):
    """Whether ``steps``, the newest in the History of ``doc``, left its picture as it was. Select and Mask counts only
    as the last step, with something selected after it: only then is it known to have put out a selection."""
    if any(step not in known for step in steps) or SELECT_AND_MASK in steps[:-1]:
        return False
    return steps[-1:] != [SELECT_AND_MASK] or bool(doc.get("hasSelection"))


def same_picture(old, now, doc):
    """Whether ``doc`` still shows the picture that was read, after the artist picked, undid, redid or chose another
    layer. ``old`` and ``now``: (History, revision, chosen layer). True only when nothing but selection steps can have
    come or gone. The History has names alone, and one stroke is called as the next. But PhotoCraft moves the revision
    by one for each step, Undo, Redo, jump in the History and click on a layer, and a full History loses its oldest
    state with every new one: so every way there is from ``old`` to ``now`` is looked at, and none may touch the
    picture."""
    (before, then, layer), (history, revision, chosen) = old, now
    if then is None or revision is None:
        return False
    if (before, then) == (history, revision):
        return True
    known, found = MASK_ONLY_EDITS - {SELECT_AND_MASK}, False
    moves = revision - then - (chosen != layer)
    if moves > MOVES:
        return False
    for dropped in range(min(len(before), moves + 1)):
        rest, alike = before[dropped:], 0
        while alike < min(len(rest), len(history)) and rest[alike] == history[alike]:
            alike += 1
        for kept in range(alike, -1, -1):  # so many states are those from before; what follows was made since
            gone, made = rest[kept:], history[kept:]
            left = moves - len(made) - bool(gone)  # back over any number of steps is one jump
            if left < 0:
                break
            if dropped > len(made):
                continue
            if not set(gone) <= known or not selection_only(made, doc):
                return False
            # What is left over: more Undos, more clicks on layers, or a step undone and made again. Else it is an eye.
            found = found or left != 1 or len(gone) > 1 or chosen != layer
    return found


def _state(doc):
    """What ``same_picture`` compares of a document."""
    return doc.get("history") or [], doc.get("revision"), doc.get("activeLayer")


def _eyes(rows):
    """Which layers show. An eye leaves no step in the History where the artist has set PhotoCraft so, and the revision
    then moves as with a click on a layer (``same_picture``)."""
    return [(row.get("id"), row.get("visible"), _eyes(row.get("children"))) for row in rows or ()]


def pick_anchor(client, index, doc):
    """What a pick (``Selection.run``) compares the picture with when the model is done: its tab, size, History,
    revision and active layer as the pick found them."""
    return {"index": index, "name": doc.get("name"), "size": (doc.get("width"), doc.get("height")),
            "history": _history(doc), "revision": doc.get("revision"), "active": doc.get("activeLayer")}


def carries_on(client, anchor, index, doc):
    """Raise unless ``doc`` (the tab at ``index``) is the picture the pick looked at, the same as far as a pick goes:
    another tab in front says PICK_STALE; a new step that is not a selection's, an Undo, or a revision moved with no
    step and no layer clicked says PICTURE_CHANGED. A layer click, a new selection or a Deselect is no change. A host
    that reports no History is judged by the revision and the active layer alone."""
    if (index, doc.get("name")) != (anchor["index"], anchor["name"]):
        raise ValueError(PICK_STALE)
    if (doc.get("width"), doc.get("height")) != anchor["size"]:
        raise ValueError(PICTURE_CHANGED)
    now = _history(doc)
    added = history_steps(anchor["history"], now) if anchor["history"] is not None and now is not None else []
    if added is None or not selection_only(added, doc, PICK_STEPS):
        raise ValueError(PICTURE_CHANGED)
    if not added and doc.get("revision") != anchor["revision"] and doc.get("activeLayer") == anchor["active"]:
        raise ValueError(PICTURE_CHANGED)


def still_selected(anchor, doc):
    """Whether ``doc`` still has the selection ``anchor`` (``pick_anchor``) found a moment ago: not one step since, and
    a revision that moved at most with a click on another layer. Without a History the revision alone says so."""
    now = _history(doc)
    return now == anchor["history"] and (
        doc.get("revision") == anchor["revision"] or (now is not None and doc.get("activeLayer") != anchor["active"]))


def newer(operation, anchor, doc):
    """Raise where a pick that replaces the selection comes after one the artist has made since ``anchor``: what the
    hand did last counts. A pick that adds, takes away or keeps the overlap still goes in (``carries_on``)."""
    if operation == "new" and doc.get("hasSelection") and not still_selected(anchor, doc):
        raise Refused(NEWER)


def still(client, anchor, view=None):
    """The tab in front and its document while they are the picture a pick found (``carries_on``). ``view``: a look at PhotoCraft
    somebody has taken just now."""
    view = client.call("ui.inspect") if view is None else view
    doc = view.get("document") or {}
    if not doc:
        raise ValueError(NO_PICTURE)
    index = (view.get("session") or {}).get("active")
    carries_on(client, anchor, index, doc)
    return index, doc


def taken_away(selected, found):
    """The selection ``selected`` without the mask ``found``. PhotoCraft's own Subtract multiplies the two, which leaves
    a faint rim wherever both have a soft edge: half of a half is still a quarter. Here every pixel the found mask
    touches goes, and the one or two right beside it, where two looks at the same object differ. Only an edge shared
    with something that stays solidly selected right beside it keeps PhotoCraft's soft ramp, so nothing is eaten from
    what stays. A matte that is nowhere sure (glass) has no such edge: its ramp would stay as a band inside it.

    On 26 stored mattes (2048 to 2496 pixels) PhotoCraft's way left a rim 5.5 pixels wide, up to a quarter selected (up
    to half where the selection had a hard edge); this leaves none, but for a trace here and there beside a neighbour
    that touches. Clearing every touched pixel leaves none either, but took 3.1 pixels (8.8 at most) from such a
    neighbour; this takes half a pixel, as PhotoCraft's does.

    The soft edge of a feathered selection reaches further out than all that. Its faint end goes with the object too:
    what lies near the object and has nothing at least half selected close by. And where nothing at all stays half
    selected PhotoCraft draws no outline, so nothing stays selected."""
    box = found.getbbox()
    if box is None:
        return selected
    longer = max(found.size)
    step = max(2, round(longer / 1000))
    reach = step + max(12, round(HAZE * longer))  # across a whole soft edge, from its outer end to its inner one
    margin = 2 * step + reach
    box = (max(0, box[0] - margin), max(0, box[1] - margin),
           min(found.width, box[2] + margin), min(found.height, box[3] + margin))
    here, taken = selected.crop(box), found.crop(box)
    touched = grow_support(taken, step)
    left = ImageChops.darker(here, ImageChops.invert(touched))
    ring = ImageChops.subtract(grow_support(touched, step), touched)
    solid = here.point(lambda alpha: 255 if alpha >= SURE else 0)
    shared, bare = ImageChops.darker(ring, solid), ImageChops.subtract(ring, solid)
    if shared.getbbox() and taken.getextrema()[1] >= SURE:
        # Each pixel of the soft edge goes with what is nearest right outside it: something that stays, or nothing.
        # Beside nothing the same ramp is the rim itself.
        stride = -(-reach // 3)
        for _turn in range(3):
            bare = ImageChops.subtract(grow_support(bare, stride), shared)
            shared = ImageChops.subtract(grow_support(shared, stride), bare)
        ramp = ImageChops.multiply(here, ImageChops.invert(taken))
        left = ImageChops.lighter(left, ImageChops.darker(ramp, shared))
    whole = ImageChops.darker(here, touched).getextrema()[1] >= SURE  # the object was selected, not a haze over it
    if whole:
        stays = grow_support(left.point(lambda alpha: 255 if alpha >= SURE else 0), reach)
        left = ImageChops.darker(left, ImageChops.lighter(stays, ImageChops.invert(grow_support(touched, reach))))
    result = selected.copy()
    result.paste(left, box[:2])
    if whole and result.getextrema()[1] < SURE:
        return Image.new("L", selected.size, 0)
    return result


def lit_in(selection, params) -> Cut | None:
    """The object of ``params`` that was lit under the click, where the picture it was found in is still the one read;
    what Service.parts offers is good for the selection it was made from. No engine is asked for either."""
    lit = params.get("lit")
    if not isinstance(lit, Cut):
        return None
    if params.get("action") == "parts":
        return lit
    source = params.get("source")
    return lit if params.get("action") == "click" and source is not None and source is selection.source else None


class Selection:
    # What PhotoCraft said of the picture ``source`` was read from, when it was read or after a pick's own step
    # (``_note``); "" and None while nothing is known.
    document, revision, history, layer, eyes, noted = None, None, (), None, (), ""
    outcome: Outcome | None = None  # what became of the last pick (``run``)
    outline: tuple | None = None  # (picture's name, size, the outline the picks left in it: reach.small)
    outlines: tuple = ()  # those before it, the newest first: an Undo or a look at another picture leads back to them
    seen = None  # (the tab in front, its document) as the last ``look`` left them
    left_out: LeftOut | None = None  # what was taken out of a marking, for the removal after it

    def __init__(self, bridge):
        self.bridge = bridge
        self.model = WeVisOne(bridge.profile)
        self.key, self.source, self.preview = "", None, None
        self.matte_key, self.matte = "", None
        self.document, self.revision, self.history = None, None, []
        # The documents (index, path, name) whose direct PNG save answered with a warning: PhotoCraft showed a
        # notice for it, so they are read through a merged copy from then on.
        self._warned = set()
        # Documents whose merged copy is not compared with them pixel by pixel any more, and the last such
        # comparison that failed, ((document, revision), times in a row): see ``_doubt``.
        self._unsampled, self._doubted = set(), None
        self._settings_path = Path(bridge.profile) / "selection-settings.json"
        stored = read_json(self._settings_path)
        self.grow_pixels = saved_grow_pixels(stored.get("grow_pixels") if isinstance(stored, dict) else None)

    def _shows(self, index, doc):
        """Whether ``doc``, the tab at ``index``, still shows the picture read last (``source``)."""
        return (self.document == self._which(index, doc) and self.source is not None
                and same_picture((self.history, self.revision, self.layer), _state(doc), doc)
                and self.eyes == _eyes(doc.get("layers")))

    @staticmethod
    def _which(index, doc):
        return index, doc.get("path"), doc.get("name"), doc.get("width"), doc.get("height")

    def _note(self, index, doc):
        self.document, self.noted = self._which(index, doc), key_for(index, doc)
        (self.history, self.revision, self.layer), self.eyes = _state(doc), _eyes(doc.get("layers"))

    def look(self, key, *, mask=False, read=True, seen=None):
        """Know the picture ``key`` names (``source``) and, with ``mask``, its selection's real mask (``matte``). Only
        what is not known yet is read in PhotoCraft (``same_picture``). With ``read`` False nothing is copied or saved
        there: STALE is raised where something would have to be read again. Returns the key of the picture as it is
        afterwards: another one when the artist chose a layer or selected something meanwhile. ``seen``: what the
        caller has just been told of the tab in front, so that PhotoCraft is not asked twice."""
        client = self.bridge.client
        index, doc = self.seen = seen or active(client, key)
        selected = bool(doc.get("hasSelection"))
        if self.key == key and (not mask or not selected or (self.matte_key == key and self.matte is not None)):
            return key
        same = self._shows(index, doc)
        matte = self.matte if selected and self.matte_key == key else None
        if matte is None and selected and same and self.matte_key == self.noted:
            history, revision, layer = _state(doc)
            if history == self.history and (revision == self.revision
                                            or (layer != self.layer and revision == self.revision + 1)):
                matte = self.matte  # not one step since: only another layer was chosen, so the selection is that one
        wanted = mask and selected and matte is None
        if not read and (wanted or not same):
            raise ValueError(STALE)
        source = self.source
        if wanted and same:
            matte = self._selected(index, doc, None)
            if matte is None:
                raise ValueError(NOT_READ)
        elif not same:
            # Older PhotoCraft versions expose the exact selection through a scratch document only.
            full, matte = (self.bridge._snapshot(PCImage(self.bridge, doc["name"], index)) if wanted
                           else (self._read_flat(index, doc), matte))
            source = Image.new("RGB", full.size, (112, 112, 112))
            source.paste(full, mask=full.getchannel("A"))
        if wanted or not same:  # that took a moment
            view = client.call("ui.inspect")
            front, now = (view.get("session") or {}).get("active"), view.get("document") or {}
            if (front != index or self._which(front, now) != self._which(index, doc)
                    or not same_picture(_state(doc), _state(now), now)):
                raise ValueError(STALE)
            if key_for(front, now) != key:
                key, doc = key_for(front, now), now
                matte = None  # the artist may have selected something else
            self.seen = front, now
        self._note(index, doc)
        self.matte_key, self.matte = key, matte
        self.key, self.source = key, source
        return key

    def capture(self, key, *, show_mask=False, read=True):
        """The preview of ``key``. With ``read`` False nothing is copied or saved in PhotoCraft: only a picture and
        mask already read are used, and STALE is raised where they would have to be read again."""
        if self.look(key, mask=show_mask, read=read) != key:
            raise ValueError(STALE)
        mask = self.matte
        if (self.preview is not None and self.preview["key"] == key
                and (not show_mask or self.preview["maskShown"] or mask is None)):
            return self.preview
        thumb = self.source.copy()
        thumb.thumbnail((720, 500), Image.Resampling.LANCZOS)
        if mask is not None:
            overlay = mask.resize(thumb.size, Image.Resampling.LANCZOS).point(lambda a: round(a * 0.48))
            thumb.paste((55, 175, 255), (0, 0, *thumb.size), overlay)
        stream = io.BytesIO()
        thumb.save(stream, "JPEG", quality=90)
        self.preview = {
            "key": key,
            "width": self.document[3],
            "height": self.document[4],
            "maskShown": mask is not None,
            "image": base64.b64encode(stream.getvalue()).decode("ascii"),
        }
        return self.preview

    def _read_flat(self, index, doc):
        """The active document's flat picture. A PNG save of a layered document flattens it and PhotoCraft shows a
        notice over the artist's work each time, so a layered one is saved through a merged copy; only a single
        layer document is saved directly (a flat PNG export leaves its tab, file and history in place)."""
        client, target = self.bridge.client, (index, doc.get("path"), doc.get("name"))
        path = self.bridge._file("preview")
        try:
            if target in self._warned or len(self.bridge._layer_rows()) != 1:
                self._save_merged_copy(index, doc, path)
                return self.bridge._read(path).convert("RGBA")
            reply = client.call("app.save", path=path)
            # At most one notice for an unusual single-layer document. A warning for another tab, one the artist
            # went to just before the save, says nothing about this one.
            if isinstance(reply, dict) and reply.get("warnings") and self._tabs()[0] == index:
                self._warned.add(target)
            return self.bridge._read(path).convert("RGBA")
        finally:
            self.bridge._forget(path)

    def _tabs(self):
        """(the tab in front, {tab index: its row in the session}) for every open tab."""
        session = self.bridge.session()
        return session.get("active"), {row.get("index"): row for row in session.get("documents") or []}

    def _sample(self, size, points):
        """The composite pixels of the tab in front at ``points`` (fractions of ``size``), each (r, g, b, a) from 0
        to 1. None when this PhotoCraft cannot be asked for them: the check they are for is then left out."""
        sample = []
        for x, y in points:
            try:
                pixel = self.bridge.client.run("document.pixel", x=int(size[0] * x), y=int(size[1] * y))
            except ControlError as error:
                if "unknown command" in str(error):
                    return None
                raise
            if (
                not isinstance(pixel, (list, tuple))
                or len(pixel) != 4
                or not all(type(v) in (int, float) for v in pixel)
            ):
                return None
            sample.append(tuple(float(v) for v in pixel))
        return sample

    def _save_merged_copy(self, index, doc, path):
        """Save a merged copy of the artist's document ``index`` to ``path`` and close the copy again.

        PhotoCraft copies and saves whichever tab is in front and cannot be told which document to copy, so the
        tab in front is checked around each step, and the copy is checked to be this document's: by its size, and
        when another open tab has that size by its pixels, read from the document before the copy and from the
        copy before it is saved. The copy is the only tab this opens, saves or closes. An artist who goes to
        another tab meanwhile stays there and the read ends as stale, so a picture that may be another document's
        is never kept for this one. Two cases are put back on this document, both a click onto another tab in
        the instant before the copy is made: onto a tab of this document's size (differing pixels do not prove
        such a click, the document may have changed instead), and onto one of several tabs that share another
        size (which of them cannot be known). Showing the artist a tab they did not choose would be worse than a
        lost click. What is left: two documents of one size that show the same at every sampled point are not
        told apart, and a document in ``_unsampled`` or a PhotoCraft without document.pixel is told by size only."""
        client = self.bridge.client
        size = (doc.get("width"), doc.get("height"))
        target = (index, doc.get("path"), doc.get("name"))

        def in_front():
            front, tabs = self._tabs()
            mine = tabs.get(index) or {}
            if front != index or mine.get("name") != doc.get("name") or tab_size(mine) != size:
                raise ValueError(STALE)
            return tabs, mine

        before, mine = in_front()
        points, probe = PROBE_POINTS, None
        sampled = bool(rivals(before, size, index))
        if sampled and target not in self._unsampled:
            probe = self._sample(size, points)
            if probe is not None and plain(probe):
                more = self._sample(size, PROBE_MORE)
                points, probe = points + PROBE_MORE, None if more is None else probe + more
            before, mine = in_front()  # still in front after those reads, right before the copy
        leftovers = len(copies(before))
        home = mine  # the tab to show again once the copy is closed
        try:
            if not run_if(client, lambda now: _names(now, index, doc), "image.duplicate", name=COPY_NAME, mergedOnly=True)[0]:
                raise ValueError(STALE)  # the artist chose another tab right before
            self.bridge.lie_alike()
            front, tabs = self._tabs()
            copy = newest_copy(tabs, leftovers)
            if copy is None or front == index:
                raise RuntimeError(NO_COPY)  # no copy, or one that did not come to the front
            if front != copy:
                raise ValueError(STALE)  # the artist chose another tab right after
            made = tab_size(tabs[copy])
            others = rivals(tabs, made, index, copy)
            if made != size or (others and not sampled):
                # Another document's copy: of another size, or of a tab of this size that was not there a moment
                # ago. The artist went to that tab just before the copy was made; with one such tab it is the
                # one they chose, so it is the tab to show again.
                home = others[0] if len(others) == 1 else mine
                raise ValueError(STALE)
            if others and probe is not None:
                theirs = self._sample(size, points)
                if self._tabs()[0] != copy:
                    raise ValueError(STALE)  # the artist left during those reads: they say nothing about the copy
                if theirs is not None and not same_pixels(probe, theirs):
                    self._doubt(target, doc.get("revision"))
                    raise ValueError(STALE)  # not this document as it was a moment ago: nothing of it is saved
                self._doubted = None

            def its_copy(view):
                row = right_tab.in_front(view)
                if row.get("index") != copy or row.get("name") not in COPY_NAMES:
                    raise ValueError(STALE)
                return "app.save", {"path": path}

            at_once(client, its_copy)
            at_once(client, lambda view: its_copy(view) and None)  # nor has another tab come to the front while it was saved
        finally:
            self._close_copy(leftovers, home)

    def _doubt(self, target, revision):
        """Note a copy whose pixels were not the document's. Once is a click onto another tab or a change to the
        document; PROBE_DOUBTS times in a row for the same unchanged document is a document whose copy never
        matches it, which would stop every read: that document is no longer sampled."""
        same, count = self._doubted or (None, 0)
        count = count + 1 if same == (target, revision) else 1
        self._doubted = ((target, revision), count)
        if count >= PROBE_DOUBTS:
            self._unsampled.add(target)

    def _close_copy(self, leftovers, home):
        """Close the merged copy if it is open and, when closing it is what moved PhotoCraft, show ``home`` (a
        tab's row) again. PhotoCraft closes a tab by its position only, so the copy is found by its name right
        before each close, and once more if a tab the artist closed meanwhile moved it. A tab that cannot be told
        apart is left alone. Never raises: the read's own error is the one to report."""
        try:
            front, tabs = self._tabs()
            copy, was_front = newest_copy(tabs, leftovers), False
            for _ in range(2):
                if copy is None:
                    break
                was_front = was_front or front == copy
                self.bridge._close(Tab(copy, tabs[copy].get("name")))
                front, tabs = self._tabs()
                copy = newest_copy(tabs, leftovers)
            if not was_front:
                return  # a tab the artist chose is in front: nothing moves
            same = [tab for tab, row in tabs.items() if all(row.get(k) == home.get(k) for k in TAB_IDENTITY)]
            target = home.get("index") if home.get("index") in same else same[0] if len(same) == 1 else None
            if target is not None and front != target:
                self.bridge.client.run("document.activate", document=target)
        except ControlError:
            pass

    def validate(self, params, seen=None):
        """Raise where ``params`` ask for nothing that can be done now. ``seen``: as for ``look``."""
        action = params.get("action")
        _, doc = seen or active(self.bridge.client, params.get("key"))
        if action == "grow":
            if not doc.get("hasSelection"):
                raise ValueError("Make a selection before growing it.")
            pixels = params.get("pixels")
            if not valid_grow_pixels(pixels):
                raise ValueError(f"Choose a whole number from 1 to {MAX_GROW_PIXELS} pixels.")
            return
        if (action not in ("click", "box", "describe", "exact", "parts")
                or params.get("operation", "replace") not in OPERATIONS):
            raise ValueError("Choose a valid selection action.")
        if type(params.get("whole", True)) is not bool:
            raise ValueError("Attached parts must be on or off.")
        if saved_depth(params.get("depth", 0)) != params.get("depth", 0):
            raise ValueError("What a click takes is a step of the slider.")
        if self.key != params.get("key") or self.source is None:
            raise ValueError(STALE)
        query = params.get("query", "")
        if action == "describe" and (not isinstance(query, str) or len(query) > 500 or not query.strip()):
            raise ValueError("Describe what to select in 1–500 characters.")
        if action == "click":
            point = params.get("point")
            if (
                not isinstance(point, (list, tuple))
                or len(point) != 2
                or not all(type(p) in (int, float) and math.isfinite(p) and 0 <= p < 1 for p in point)
            ):
                raise ValueError("Click inside the image preview.")
        if action == "box":
            box = params.get("box")
            if (
                not isinstance(box, (list, tuple))
                or len(box) != 4
                or not all(type(p) in (int, float) and 0 <= p <= 1 for p in box)
                or box[0] == box[2]
                or box[1] == box[3]
            ):
                raise ValueError("Drag a box around the object in the image preview.")
        if action == "exact" and not doc.get("hasSelection"):
            raise ValueError(DRAW_FIRST)
        if action == "parts" and lit_in(self, params) is None:
            raise ValueError(STALE)
        if params.get("operation") == "subtract" and not doc.get("hasSelection"):
            raise ValueError("Make a selection before subtracting from it.")
        if params.get("operation") == "intersect" and not doc.get("hasSelection"):
            raise ValueError(NOTHING_TO["intersect"])

    def remember_import(self, index, doc, mask, shown=None):
        """Only cache the mask for the single new selection step, never a later stroke. Without a ``mask`` the picture
        alone is still known after the step. ``shown``: the mask as far as ``marked`` knows it, where nobody has read it: for
        the pink, never to select with. Returns PhotoCraft's own description after it, where it gives one."""
        try:
            updated = self.bridge.client.run("document.inspect", document=index)
        except ControlError:
            return None  # The import itself already succeeded.
        if (updated.get("revision") == doc.get("revision", 0) + 1
                and all(updated.get(field) == doc.get(field) for field in ("name", "width", "height", "activeLayer"))):
            if self._shows(index, doc):
                self._note(index, updated)
            if mask is not None and updated.get("hasSelection"):
                self.matte_key, self.matte = key_for(index, updated), mask
                remember_area(self.bridge, index, updated, mask)
            marked.note(self.bridge, index, doc, updated, mask if mask is not None else shown)
        return updated

    def _selected(self, index, doc, kept):
        """``doc``'s selection as a mask: the ``kept`` matte when it is this selection's, else read (only the mask is
        written). None when it cannot be read."""
        if kept is None:
            image = PCImage(self.bridge, doc["name"], index, anchors=layer_ids(doc.get("layers")))
            try:
                read = self.bridge.capture_selection(image) is True
            except (BridgeError, ControlError, OSError):
                return None
            if not read or len(image.selection) != doc["width"] * doc["height"]:
                return None
            kept = Image.frombytes("L", (doc["width"], doc["height"]), image.selection)
        return kept

    def run(self, app, params, progress, cancel, begin_commit):
        key, action = params.get("key"), params.get("action")
        client = self.bridge.client
        index, doc = active(client, key)
        self.validate(params, (index, doc))
        if action == "grow":
            begin_commit()
            pixels = params["pixels"]
            if not run_if(client, lambda now: key_for((now.get("session") or {}).get("active"), now.get("document") or {}) == key,
                          "select.modify.expand", radius=pixels)[0]:
                raise ValueError(STALE)
            message = f"Selection grew by {pixels} px."
            if pixels != self.grow_pixels:
                try:
                    write_json(self._settings_path, {"grow_pixels": pixels})
                except OSError:
                    return f"{message} Could not save this amount for next time."
                self.grow_pixels = pixels
            return message
        self.outcome, taken, other = None, "", None
        # The artist may choose another layer, or select something, while the model looks: the pick still goes in
        # (``carries_on``). A real change to the picture, or another tab in front, drops it with the reason.
        anchor = pick_anchor(client, index, doc)
        lit, reaches = lit_in(self, params), False
        # Words are for a search of the whole picture. A click or a box says by itself what is meant: words left in the
        # field, which every view sends along, never steer it.
        described = params["query"].strip() if action == "describe" else ""
        depth = params.get("depth", 0) if action == "click" else 0
        part = lit is not None and depth > 0 and params.get("noPart") is not True  # as the light knows it
        if action == "parts":
            mask = lit.image()
        elif action == "exact":
            progress(0.05, "Looking for the object in your selection…")
            rough = self._selected(index, doc, self.matte if self.matte_key == key else None)
            if rough is None:
                raise ValueError(NOT_READ)
            mask, reaches = exact.find(self.model, app, self.source, rough, progress, cancel)
        else:
            progress(0.05, "Finding the object with WeVisOne-VL…")
            point = params.get("point") if action == "click" else None
            box = params["box"] if action == "box" else None
            named = str(params.get("named") or "") if point is not None and params.get("operation", "replace") == "replace" else ""
            mask, other = self.model.named_at(app, self.source, named, point, lit, progress, cancel) if named else (None, None)
            if mask is not None:  # the jacket that Edit's words name, not the woman who wears it
                lit, part, taken = None, False, named
            else:
                how = {"box": box} if lit is None else {"box": box, "lit": lit}
                if depth and lit is None:
                    how["depth"] = depth
                mask = self.model.mask(app, self.source, described or DEFAULT_QUERY, point, progress, cancel, **how)
                if lit is None:
                    part = getattr(self.model, "part", False) is True
        if lit is None:  # that took a while
            index, doc = still(client, anchor)
        size = (doc["width"], doc["height"])
        if mask.size != size:
            mask = mask.resize(size, Image.Resampling.BILINEAR)
        found = mask
        # What is exact takes the place of the rough selection it was found in, whatever the mode is.
        asked = "replace" if action == "exact" else params.get("operation", "replace")
        if asked in NOTHING_TO and not doc.get("hasSelection"):
            raise Refused(NOTHING_TO[asked])  # deselected while the model looked
        operation = OPERATIONS[asked] if doc.get("hasSelection") else "new"
        with_parts = missed = False
        around = getattr(self.model, "around", "") if action == "describe" else ""
        around = around if isinstance(around, str) else ""
        # Subtract trims a part away: what the model counts as attached to that part is no part of the trim.
        # Nothing hangs on the picture around something, and what was named is meant alone.
        if (params.get("whole", True) and operation in ("new", "add") and action in ("click", "box", "describe")
                and self.source.size == size and not (part or around or taken)):  # a part is meant without what it hangs on
            # The bin's wheel, the skier's skis, the umbrella in a hand: asked for, they come along.
            progress(0.7, "Looking for parts of the object the selection left out…")
            completed = self.model.whole(app, self.source, mask, described, cancel)
            with_parts, mask = completed is not mask, completed
            missed = not with_parts and getattr(self.model, "parts_missed", False)
        begin_commit()
        index, doc = still(client, anchor)
        newer(operation, anchor, doc)

        def kept(doc):
            """The matte of the selection the pick started from, while ``doc`` still has it: not one drawn meanwhile."""
            same = _history(doc) == anchor["history"] and doc.get("revision") == anchor["revision"]
            return self.matte if same and self.matte_key == key else None

        before = sides.side_of(self.bridge, index, doc)  # a thing, or the picture around one
        load, read = operation, pick_anchor(client, index, doc)
        selected = self._selected(index, doc, kept(doc)) if operation == "subtract" else None
        # What is added to a loose lasso, or taken from it, does not make it exact.
        was = selected or kept(doc)
        rough = operation != "new" and not self._outlines_all(doc, was)
        if selected is not None:
            mask, load = taken_away(selected, mask), "new"  # what is left goes in as the selection
        guide = Image.new("LA", size, (255, 0))  # half the work of a coloured one, and PhotoCraft loads it the same
        guide.putalpha(mask)
        scratch, layer = self.bridge._open(guide, "mask", back=index)
        try:
            def fits(view):
                """In the same moment as the pick goes in: never into another tab the artist has gone to meanwhile."""
                nonlocal index, doc
                index, doc = still(client, anchor, view)
                newer(operation, read, doc)
                if load != operation and not still_selected(read, doc):
                    raise ValueError(PICK_STALE)  # selected anew after the selection was read: never written over
                return True

            run_if(client, fits, "select.loadSelection", channel="transparency", document=scratch, layer=layer, operation=load)
            # A stroke after the import must never acquire the model's old overlay.
            known_mask, shown = (mask if load == "new" else None), None
            if load in ("add", "intersect"):  # as PhotoCraft does it, for what follows
                meet = ImageChops.screen if load == "add" else ImageChops.multiply
                if kept(doc) is not None:
                    known_mask = meet(self.matte, mask)
                elif (was := marked.of(self.bridge, index, doc)) is not None and was.size == mask.size:  # after an Undo, say
                    shown = meet(was, mask)
            updated = self.remember_import(index, doc, known_mask, shown)
        finally:
            self.bridge._close(scratch)
        self._remember_outline(doc, operation, mask, selected)
        self._note_left_out(doc, operation, was, known_mask, found)
        around = sides.after(operation, before, around)
        self.outcome = self._became(index, doc, updated, action, operation, reaches, lit, described,
                                    None if around else found)
        self.outcome.rough = rough
        self.outcome.named, self.outcome.other = taken, other
        if taken:
            self.outcome.there = small(found)
        self._now(index, updated, around)
        asked = lit is not None or getattr(self.model, "unasked", False) is not True
        self.outcome.part, self.outcome.no_part = part, depth > 0 and not part and asked
        message = {
            "new": "Object selected.",
            "add": "Added to the selection.",
            "subtract": "Subtracted from the selection.",
            "intersect": "Kept the overlap.",
        }[operation][:-1] + (", with its attached parts." if with_parts else ".")
        if self.outcome.no_part:
            message += " No smaller part was found there."  # the slim bar says it in its own words (canvas_select_bar)
        if missed:
            message += " The computer was too busy to look for attached parts."
        return message

    def _now(self, index, updated, around):
        """The last pick has left ``around`` selected (``sides``). Known as long as nothing else happened meanwhile."""
        self.outcome.around = around
        if self.outcome.key:
            sides.remember(self.bridge, index, updated, around)

    def plain(self, params, seen, stopped=lambda: False, begin=lambda: None) -> Outcome:
        """A pick that asks no model (``cut_out.ACTIONS``) in the tab and document ``seen``: PhotoCraft does it, in one
        step of its History. ``stopped`` and ``begin``: as for ``cut_out.do``."""
        index, doc = seen
        action, box = params["action"], params.get("box")
        operation = params.get("operation", "replace") if action == "rect" else "replace"
        if action not in ("rect", "shadow") and not doc.get("hasSelection"):
            raise Refused(NOTHING_YET)
        matte = self.matte if self.matte_key == key_for(index, doc) else None
        before = sides.side_of(self.bridge, index, doc)
        exact = matte is not None and self._fitting(doc.get("name"), matte) is not None
        try:
            made = cut_out.do(self.bridge, action, operation, index, doc, box, stopped, begin, params.get("colour") or cut_out.PLAIN,
                              params.get("joins") is True)
        except cut_out.NoShadow as err:  # said for a moment: what the line offers, Save a picture and Undo, holds as before
            raise Refused(str(err)) from err
        mask = shown = None
        was = marked.of(self.bridge, index, doc) if matte is None else None
        if action == "rest":
            mask, shown = (None if known is None else ImageChops.invert(known) for known in (matte, was))
        elif action == "rect":
            size = doc["width"], doc["height"]
            x, y, width, height = cut_out.pixels(box, size)
            drawn = Image.new("L", size, 0)
            drawn.paste(255, (x, y, x + width, y + height))
            if operation == "replace" or not doc.get("hasSelection"):
                mask = drawn
            else:
                meet = {"add": ImageChops.lighter, "subtract": ImageChops.subtract, "intersect": ImageChops.darker}[operation]
                mask, shown = (None if known is None or known.size != size else meet(known, drawn) for known in (matte, was))
        if action == "rest" and mask is not None and exact:  # an outline that is turned around is as exact as it was
            self._remember_outline(doc, "replace", mask)
        elif action in ("rest", "rect") and operation == "replace":
            self._keep_outline(None)  # a box drawn by hand is the outline of nothing
        updated = self.remember_import(index, doc, mask, shown)  # the picture is the same one but after a cut-out
        if action in ("rest", "rect"):
            how = OPERATIONS[operation] if doc.get("hasSelection") else "new"
            self._note_left_out(doc, how, matte, mask, drawn if action == "rect" else None)
        if made.joined and _history(doc):
            doc = {**doc, "history": _history(doc)[:-1]}  # it is one step with the pick before it, and one Undo
        outcome = self._became(index, doc, updated, action, operation, False, None, "", None)
        outcome.layer, outcome.cut_off = made.layer, made.cut_off
        outcome.empty = outcome.empty and action in ("rest", "rect")  # a cut-out uses the selection up as its mask
        outcome.rough = action == "rect" or (action == "rest" and not exact)  # turned around, a rough lasso is as rough
        around = before  # what a cut-out was made of
        if action == "rest":
            size, bounds = (doc["width"], doc["height"]), (updated or {}).get("selectionBounds")
            around = sides.turned(before, doc.get("selectionBounds"), bounds, size)
        elif action == "rect":
            around = sides.after("new" if operation == "replace" or not doc.get("hasSelection") else operation, before, "")
        self.outcome = outcome
        self._now(index, updated, around)
        return outcome

    def _note_left_out(self, *step) -> None:
        self.left_out = self.left_out or LeftOut()
        self.left_out.note(*step)

    def _remember_outline(self, doc, operation, mask, selected=None):
        """What the picks have outlined by now, for a removal: it needs no wide border there (``reach``). What was drawn
        by hand before a pick was added to it or taken from it is not part of it. ``selected``: all that was selected
        before, where it is known."""
        size, found = (doc.get("width"), doc.get("height")), small(mask)
        before = self._fitting(doc.get("name"), selected) if selected is not None else None
        if before is None and operation in ("add", "subtract"):
            before = self._outline_before(doc)
        if before is not None and operation == "add":
            found = ImageChops.lighter(before, found)
        elif operation == "subtract":  # ``mask`` is what is left of the selection
            found = None if before is None else ImageChops.darker(before, found)
        self._keep_outline(None if found is None else (doc.get("name"), size, found))

    def _keep_outline(self, outline):
        if self.outline is not None:
            self.outlines = (self.outline, *self.outlines)[:OUTLINES - 1]
        self.outline = outline

    def _outlines_all(self, doc, selected):
        """Whether all that is selected in ``doc`` was outlined by the picks. By its bounds where ``selected``, its mask, is
        not known: to read it takes a moment."""
        return (self._fitting(doc.get("name"), selected) if selected is not None else self._outline_before(doc, last=False)) is not None

    def _outline_before(self, doc, last=True):
        """The outline of what was selected in ``doc`` before a pick: the newest one with the selection's bounds, which
        after an Undo is an older one, else the last pick's, or None without ``last``."""
        picture, bounds = (doc.get("name"), (doc.get("width"), doc.get("height"))), doc.get("selectionBounds")
        last = self.outline[2] if last and self.outline is not None and self.outline[:2] == picture else None
        if not bounds:
            return last
        x, y, width, height = bounds
        longest = max(picture[1])

        def here(outline):
            # Whether PhotoCraft counts the faint end of a soft edge is not known: either way will do.
            return any(box is not None and all(abs(edge * longest / max(outline.size) - now) <= longest / 100 for edge, now in zip(
                box, (x, y, x + width, y + height), strict=True)) for box in (outline.getbbox(), outline.point([0] * 128 + [255] * 128).getbbox()))

        mine = (kept[2] for kept in (self.outline, *self.outlines) if kept is not None and kept[:2] == picture)
        return next(filter(here, mine), last)

    def outlined(self, name, selection):
        """The outline of the picks in the picture ``name``, where ``selection`` still has it, or None: the one that is all
        of it, which after an Undo is an older one, else the last pick's, with paint around it. An older one never counts
        with paint around it: a large patch painted later over a small thing that was picked once is not that thing."""
        fits, last = self._fitting(name, selection), self.outline
        if fits is None and last is not None and last[:2] == (name, selection.size) and still_there(last[2], selection):
            return last[2]
        return fits

    def _fitting(self, name, selection):
        """The outline that is ``selection`` and nothing more or less, of several the one that is nearest to it, or None.
        The last one alone is not asked: what an Undo brought back can have all of it and more. All of the photo is not the
        same as all of it but a small thing."""
        mine = [kept[2] for kept in (self.outline, *self.outlines) if kept is not None and kept[:2] == (name, selection.size)]
        if not mine:
            return None
        solid = [0] * 128 + [255] * 128
        now = small(selection).point(solid)
        area = now.histogram()[255]
        near = {n: ImageChops.difference(outline.point(solid), now).histogram()[255] for n, outline in enumerate(mine)}
        best = min(near, key=near.get)
        return mine[best] if near[best] < (1 - STILL) * min(area, now.width * now.height - area) else None

    @staticmethod
    def _became(index, doc, updated, action, operation, reaches, lit, words, found):
        """The ``Outcome`` of a pick that went into ``doc``, which PhotoCraft now describes as ``updated``. Its key is
        "" where more than the pick's own step came in between, or PhotoCraft does not say: an Undo would then take
        back something else."""
        updated = updated if isinstance(updated, dict) else {}
        before, now = _history(doc), _history(updated)
        steps = history_steps(before, now) if before and now else None
        own = len(steps) == 1 if steps is not None else updated.get("revision") == doc.get("revision", 0) + 1
        large = lit is not None and action == "click" and sum(lit.histogram()[128:]) >= PARTED * lit.width * lit.height
        looked = action in ("click", "box", "describe") and operation in ("new", "add")
        return Outcome(action, "replace" if operation == "new" else operation, key_for(index, updated) if own else "",
                       empty=updated.get("hasSelection") is False, reaches=reaches, large=large, words=words,
                       matte=found if looked else None)
