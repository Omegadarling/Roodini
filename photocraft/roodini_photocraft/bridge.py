# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""PhotoCraft's side of Roodini: the functions ``roodini.app.App`` calls on ``App.io``.

It mirrors ``roodini.gimp_io`` over PhotoCraft's control channel. Pixels travel as
PNG files through the folder PhotoCraft was given as its automation root.

The user's document is only read until a job's result is ready, and then changed in
one step, so one Undo takes a fill back:

- out: the document is duplicated as one merged layer and saved; the selection is
  saved into that duplicate (not into the document) and saved from there.
- in: results are kept here (``PCImage.pending``) while Roodini still works on them
  (seam correction, grain, ranking). They are then built in scratch documents (a
  canvas-sized PNG per layer, so each lands pixel-exact, its mask and group) and
  copied into the document with one ``layer.copyToDocument``. The clipboard is never
  used.
"""

from __future__ import annotations

import contextlib
import io as _io
import itertools
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from weakref import WeakSet

from PIL import Image, ImageChops, ImageFilter

from roodini import job_inputs, png
from roodini.backend import GenerationCancelled
from roodini.geometry import Rect, cover_box, flatten_over_mean, plan_native_removal
from roodini.workflow import txt2img_crops

from . import brand, edit_plan, layer_scope, left_out, profiles, qwen_guide, reach
from .control import NOT_RUN_PATIENCE_S, ControlClient, ControlError
from .layer_steps import all_steps, keep_out, knows_single, let_in, single_steps
from .local_removal import (
    SMOOTH_DIRECTIONS,
    grow_support,
    smooth_background,
    smooth_directions,
    texture_donors,
)
from .reach import part_of, removal_mask, unit
from .removal_blend import blend_reconstruction, match_h3_lighting
from .removal_structure import structured_background
from .removal_variations import distinct_repairs, render_views
from .right_tab import RUN, TURNS, Tab, at_once, command, in_front, same_tab
from .selection_advice import remember_area

# How often a mask is tried before a job's result fails (see ``_add_mask``).
MASK_ATTEMPTS = 4
READS = 3  # and how often a picture is read before Roodini gives up, where another tab keeps coming to the front
KEPT_LEAVING = "Another photo came to the front again and again. Leave this one in front for a moment, then try again."

# PhotoCraft lists every file it opens under Recent Files. The helper pictures Roodini opens there take the lowest free
# of a few fixed names per kind, "Roodini layer.png", "Roodini layer 2.png" and so on (``_free_name``), so the list
# keeps the artist's own files; a one-off name only when all of them are in use. Files PhotoCraft saves for Roodini are
# not listed there and keep their one-off names (``_file``).
HELPER_NAMES = 8
# Generate's new picture is named after its prompt: "Generate A fox.png", "Generate A fox 2.png" while that is open.
NEW_IMAGE_NAMES = 99
_NAMING = threading.RLock()  # held from choosing a name to the open, so two opens never take the same one
# Roodini's names, and OpenFill's from before the rename, which a PhotoCraft it attached to may still show.
_HELPER_TAB = brand.HELPER_TAB
# A helper's file is in the exchange folder only while PhotoCraft opens it. One older than this was left there by an
# Roodini that ended meanwhile (a crash), so ``_free_name`` takes its name back: no open waits that long.
LEFT_BEHIND_S = 2 * NOT_RUN_PATIENCE_S
# A photo from another drive lies in a folder of this name there while PhotoCraft opens it (``open_photo``). A virus scanner may hold
# the copy: so many seconds are waited for it, and what is left even then goes with the next one.
PHOTO_ROOM, HELD_S = "photo-", 5.0

# PhotoCraft cannot add a layer to a picture in these colour modes (``_colour_mode``): a job stops before any work.
NO_LAYERS = {
    "indexed": "This picture uses indexed colors. Choose Image > Mode > RGB Color, then try again.",
    "bitmap": "This picture is in Bitmap mode. Choose Image > Mode > Grayscale, then try again.",
    "multichannel": "This picture is in Multichannel mode. Change it to RGB Color under Image > Mode, then try again.",
}
# Roodini reads and makes RGB pictures. PhotoCraft converts the result into these modes; said once per picture.
CONVERTED = {
    "cmyk": "This picture uses CMYK colors. Roodini makes the result in RGB, and PhotoCraft converts it to CMYK.",
    "lab": "This picture uses Lab colors. Roodini makes the result in RGB, and PhotoCraft converts it to Lab.",
}


def helper_tab(name: object, stem: str | None = None) -> bool:
    """Whether ``name`` is the tab of a helper picture Roodini opened (``_write``), of kind ``stem`` when one is given:
    "Roodini mask.png", "Roodini mask 2.png" or a one-off "Roodini mask 4108-7.png"."""
    found = _HELPER_TAB.fullmatch(name) if isinstance(name, str) else None
    return found is not None and (stem is None or found.group(1) == stem)


def helper_name(name: object) -> bool:
    """Whether ``name`` is a tab Roodini opens for itself: a helper picture (``helper_tab``), or the copies it reads
    the canvas and the selection through ("Roodini export", "Roodini mask")."""
    return helper_tab(name) or (isinstance(name, str) and brand.COPY_TAB.fullmatch(name) is not None)


# A helper tab that could not be closed while a dialog was open, and that the artist then worked in (``sweep``).
LEFT_OPEN = "A tab Roodini opened is still open: {name}. Close it without saving."


def eight_bit(image: Image.Image) -> Image.Image:
    """``image`` with 8 bits per channel. From a 16-bit document PhotoCraft saves the selection, and a grey picture, as
    a 16-bit grey PNG, which Pillow opens as "I;16" (older versions: "I"). Pillow's own conversion to "L" or "RGBA"
    cuts every value above 255 off, so a soft edge became hard and a grey picture white. Here they keep the high byte,
    as Pillow does for a 16-bit colour PNG. Any other picture is copied as it is."""
    if image.mode in ("I", "I;16"):
        return image.point(lambda v: v * (1 / 256)).convert("L")
    if image.mode.startswith("I;16"):  # I;16B, I;16L: point() scales only I and I;16
        return image.convert("I").point(lambda v: v * (1 / 256)).convert("L")
    return image.copy()


def _colour_mode(doc: object) -> str:
    """document.inspect's "mode" in lower case without a trailing "Color" ("rgb", "grayscale", "indexed", "cmyk", "lab",
    "bitmap", "multichannel", "duotone"); "" when the reply names none."""
    mode = doc.get("mode") if isinstance(doc, dict) else None
    return mode.replace(" ", "").casefold().removesuffix("color") if isinstance(mode, str) else ""


def sample_tab(tab: object, name: str, size: Sequence[int] = ()) -> bool:
    """Whether an open picture is the one ``PhotoCraftBridge.open_sample`` opened as ``name``: "Beach walk.png", or "Beach
    walk 2.png" beside another picture of that name. One with a file behind it was saved by the person and is theirs."""
    if not isinstance(tab, dict) or tab.get("path") or not re.fullmatch(re.escape(name) + r"( \d+)?\.png", str(tab.get("name") or "")):
        return False
    return not size or not tab.get("width") or [tab.get("width"), tab.get("height")] == list(size)


def _left_behind(path: Path) -> bool:
    """Whether the file at ``path`` was last written more than ``LEFT_BEHIND_S`` ago (``_free_name``)."""
    try:
        return time.time() - path.stat().st_mtime > LEFT_BEHIND_S
    except OSError:
        return False


class BridgeError(RuntimeError):
    """PhotoCraft did not do what Roodini asked."""


class PictureGone(BridgeError):
    """The picture is no longer open in PhotoCraft: closed, or another picture took its tab
    (``PhotoCraftBridge._find``). Nothing is written to any picture then."""


class ReadChanged(BridgeError, layer_scope.LayerRefused):
    """Another tab came to the front while Roodini hid layers in its copy of the picture: nothing was changed."""


class PicturesAlike(BridgeError):
    """Two open pictures cannot be told apart (one name, no file and no layer that tells them apart), so Roodini writes
    to neither."""


def _tab_path(row: object) -> str | None:
    """A tab's file as PhotoCraft reports it, or None: a picture opened over automation, or never saved, has none."""
    path = row.get("path") if isinstance(row, dict) else None
    return path.replace("\\", "/") if isinstance(path, str) and path else None


def _same_file(image: PCImage, row: dict) -> bool:
    """Whether the tab ``row`` may hold ``image``'s file: unknown on either side counts as the same."""
    mine, theirs = image.path, _tab_path(row)
    return mine is None or theirs is None or mine.casefold() == theirs.casefold()


def layer_ids(tree: object) -> set[int]:
    """Every layer id in a ``document.inspect`` layer tree (folders and what they hold)."""
    found: set[int] = set()
    stack = list(tree) if isinstance(tree, list) else []
    while stack:
        row = stack.pop()
        if not isinstance(row, dict):
            continue
        if type(row.get("id")) is int:
            found.add(row["id"])
        stack.extend(row.get("children") or [])
    return found


def flat_tree(tree: object, parent: int | None = None) -> list[dict]:
    """A ``document.inspect`` layer tree as flat rows with ``parent``, like ``layer.list`` with ``flat``."""
    rows: list[dict] = []
    for row in tree if isinstance(tree, list) else []:
        if not isinstance(row, dict):
            continue
        rows.append({**{k: v for k, v in row.items() if k != "children"}, "parent": row.get("parent", parent)})
        if row.get("children"):
            rows.extend(flat_tree(row["children"], row.get("id")))
    return rows


def history_dropped(now: list, expected: list) -> int | None:
    """How many of ``expected``'s oldest History states are gone in ``now``, which is otherwise ``expected``: 0 when
    the two are equal. PhotoCraft keeps a limited number of states (50 by default) and drops the oldest when a step is
    added, also the step of a menu pick that Roodini's watcher takes out again. None when ``now`` is anything else.
    The revision, read net of those picks, tells real changes from dropped states."""
    if now == expected:
        return 0
    dropped = len(expected) - len(now)
    return dropped if 0 < dropped < len(expected) and now == expected[dropped:] else None


def history_added(after: list, before: list, steps: int) -> int | None:
    """How many of ``before``'s oldest states PhotoCraft dropped when ``steps`` new states were added, when ``after``
    is exactly that; else None (another step slipped in, or one was taken back)."""
    if steps < 0 or len(after) < steps:
        return None
    dropped = len(before) + steps - len(after)
    if dropped < 0 or (dropped and dropped >= len(before)):
        return None
    return dropped if after[: len(before) - dropped] == before[dropped:] else None


def history_steps(before: list, now: list) -> list | None:
    """The steps added since the History was ``before``, when ``now`` is that History with steps added and its oldest
    states possibly dropped (a full History drops one per step); None when a step of ``before`` was undone or the
    History rewritten. With no step added it is [] (``now`` is ``before``, or that less its oldest states)."""
    if not before:
        return list(now)
    for dropped in range(len(before)):
        kept = len(before) - dropped
        if now[:kept] == before[dropped:]:
            return list(now[kept:])
    return None


def _where_it_lies(doc: dict) -> tuple[list[int], tuple[int, int]] | None:
    """The bounds of what is selected in ``doc``, and the size of the picture (``PCImage.lay``); None with nothing selected."""
    bounds = doc.get("selectionBounds") if doc.get("hasSelection") else None
    return (list(bounds), (doc.get("width"), doc.get("height"))) if bounds else None


@dataclass(eq=False)
class PCLayer:
    """A layer Roodini made: its pixels, and its id in PhotoCraft once it is in the document."""

    id: int | None
    name: str
    origin: Rect
    rgba: bytes  # origin-sized RGBA
    group: int | None = None
    visible: bool = True
    # How its mask is made: "" none, "selection" (the job's selection grown by ``grow``),
    # "pixels" (``mask``, origin-sized); both feathered by ``feather``.
    mask_kind: str = ""
    grow: int = 0
    feather: float = 0.0
    mask: bytes | None = None
    selection: bytes | None = None  # the job's selection (canvas-sized), for a "selection" mask built later
    label: str = ""  # the method that made it, shown with its thumbnail (removals)
    method: str = ""  # a removal: that method's own name, which + More and the next removal in this photo go by
    # The share of the picture's resolution it was drawn at, where known (App.generative_fill tells ``drawn_at``):
    # under 1 the model drew it smaller and it was enlarged to fit. The review card shows it (sharpness.figure).
    drawn: float | None = None
    looks: str | None = None  # "blurry" beside what lies around it, "" where it is as sharp, None where nobody has looked (``blur``)
    found: object = None  # what the look for the added thing found out about it (``added.Found``)
    see_through: float = 0.0  # the share of what it covers where the model left its picture see-through: the photo shows there
    line: bool = False  # a removal of only the thin line under a wide brush (``scratch``)
    line_rest: bool = False  # and of what else was painted over with it (``scratch.Line.rest``)
    # The shadow or reflection that was taken out along with the thing (``cast.Cast.words``); with ``spared`` the one that
    # was left in, because the artist wanted it ("Keep its shadow").
    cast: str = ""
    spared: bool = False
    anew: bool = False  # an edit of the whole photo that painted all of it anew (``changed_place.finish``)
    relative: bool = False  # made after another result (``relatives``)
    new_thing: bool = False  # something new seems to stand where the thing was (``RemovalChecks.replacements``)
    # The folder it is in once it is in the document (``_take_ids``): its group, or the chosen layer's folder when it
    # went in above a layer inside one (``LayerPlace``); None at the top level.
    parent: int | None = None

    # A layer retained by a caller can outlive the batch. Never reference its
    # original PCImage here, which would also keep the other variations alive.
    _target: PCImage | None = field(default=None, init=False, repr=False)

    def get_name(self) -> str:
        return self.name

    def get_width(self) -> int:
        return self.origin.width

    def get_height(self) -> int:
        return self.origin.height


@dataclass
class LayerPlace:
    """Where a job in "This layer and what is below it" works (``PhotoCraftBridge.layer_place``): ``target``, the
    layer the artist chose, found again by ``path`` (its folders' names) and ``name`` when its id is gone; ``hide``,
    the visible items above it, left out of what the job reads; ``clip`` ("base", "clipped" or "") and ``base``, the
    clip base's name; ``below``, the layer the result goes directly above: the chosen one, or the topmost of Roodini's
    results on it. ``anchor`` is the last result copied there, so later results of the same set stack above that one."""

    target: int
    name: str
    hide: tuple[int, ...] = ()
    path: tuple[str, ...] = ()
    clip: str = ""
    base: str = ""
    below: int | None = None
    anchor: int | None = None


@dataclass(eq=False)
class PCImage:
    """The PhotoCraft document a job works on, found again by its tab position and name, its file where PhotoCraft
    reports one, and its layers: PhotoCraft gives each layer an id no other open picture has, so a layer it is known to
    hold tells it from another picture of the same name (``PhotoCraftBridge._find``)."""

    bridge: PhotoCraftBridge
    name: str
    index: int | None = None
    layers: list[PCLayer] = field(default_factory=list)
    pending: list[PCLayer] = field(default_factory=list)  # made, not yet in the document
    pending_group: str = ""  # the group several pending variations go into
    selection: bytes | None = None  # the job's selection, canvas-sized 8-bit
    _snapshot: tuple[int, Image.Image, Image.Image | None] | None = None  # (revision, visible, selection)
    shift: tuple[int, int] = (0, 0)  # where the job's original (0, 0) is now (an expand grows the canvas)
    excluded_layers: tuple[int, ...] = ()  # existing choices omitted from an appended edit's input
    rgb_profile: bytes | None = None  # RGB space of the exported source pixels
    widened: Image.Image | None = None  # this job's selection with more added (Remove: the object's shadow or reflection)
    painted: Image.Image | None = None  # the canvas with this job's earlier parts on it (an outpaint paints a band in parts)
    path: str | None = None  # the tab's file (``_tab_path``), None when PhotoCraft reports none
    anchors: set[int] = field(default_factory=set)  # ids of layers known to be in this picture (its own and results)
    steps: int = 0  # History states this job added to the picture (commit, resize_canvas, ...)
    renamed: bool = False  # found again in its tab under another name (Save As)
    # A job that keeps the picture as it found it (``pinned``): its canvas, selection, size and colour mode are read
    # once and kept (``facts``, ``_snapshot``), so what the artist does meanwhile never changes what its later steps
    # see, and no later read brings its tab to the front. An Expand that grows the canvas itself is not pinned.
    pinned: bool = False
    facts: dict = field(default_factory=dict)
    # (layers, folder name, copied id) between the copy into the picture and taking the copies' ids (``commit``): a
    # commit tried again then only takes the ids and copies nothing a second time.
    landed: tuple | None = None
    # "This layer and what is below it": where the job reads and its results go (``LayerPlace``). None is "Whole
    # picture": the whole canvas is read and the results go on top, exactly as before.
    place: LayerPlace | None = None
    look: object = None  # what looks for the added thing in this job's results (``added.Look``)
    # The canvas as this job first read it and ``shift`` then: what the results card shows as the original
    # (spot.Review). The very picture the read made, never copied; let go at the job's end (``discard``).
    source: tuple[Image.Image, tuple[int, int]] | None = None
    # The selection the job read with the picture, None when nothing was selected. The service keeps it with the
    # results and hands it to + More (``given``), which works on the selection its first results were made with,
    # whatever is selected in the picture by then.
    chosen: Image.Image | None = None
    given: bool = False
    # The outline Roodini's own Select left in the picture (``reach.small``), where the job's selection still has it
    # (Service._know_outline): a removal keeps a narrow border there.
    exact: Image.Image | None = None
    marked: Image.Image | None = None  # the selection with what a brush missed of the object (Service._complete)
    stays: Image.Image | None = None  # what the removal leaves alone beside it (``left_out``, Service._leave_beside)
    things: tuple | None = None  # (the marking, the things Select's model saw around it), for the look at the results (``beside``, ``newcomer``)
    line: object = None  # the thin line that was found under a wide brush (``scratch.Line``, Service._take_line)
    # For an Expand that stopped partway (Service._take_back): the History its first new canvas went on, the History its
    # last read of the picture found with ``steps`` then, and the size it last gave the canvas (``resize_canvas``).
    below: list[str] | None = None
    read: tuple[list[str], int] | None = None
    # Where the selection lay that this job read, its bounds as PhotoCraft gives them, and the size of the picture then:
    # whether it is the same one still (Service._used_marking). None when the job read none.
    lay: tuple[list[int], tuple[int, int]] | None = None
    canvas: tuple[int, int] | None = None
    # Generate's "Whole picture" with a selection (round 3 #26): the job sees no selection, so its new layer covers
    # the whole canvas and gets no mask. Only Generate sets it.
    whole: bool = False
    # The layer the artist had chosen when Roodini last chose one itself (a result, to show it): chosen again after Keep
    # and Discard (``choose_again``). For + More the first run's. ``picked``: the layer Roodini chose to copy results
    # above, and those results (``pending``): where PhotoCraft refused the copy, the next try does not take that layer
    # for the artist's choice.
    home: int | None = None
    picked: tuple[int, list[PCLayer]] | None = None

    def _inspect(self) -> dict:
        return self.bridge.run_in(self, "document.inspect")

    def get_width(self) -> int:
        return int(self._inspect()["width"])

    def get_height(self) -> int:
        return int(self._inspect()["height"])

    def undo_group_start(self) -> None:
        """Results reach the document in one step anyway (see the module docstring)."""

    def undo_group_end(self) -> None:
        pass


class _Progress:
    """Stand-in for GIMP's status-bar progress (``App.check_backend`` uses it)."""

    def __init__(self, title: str, sink: Callable[[float, str], None] | None = None) -> None:
        self.title, self.sink = title, sink

    def restart(self) -> None:
        pass

    def __call__(self, fraction: float, text: str) -> None:
        if self.sink:
            self.sink(fraction, text)

    def done(self) -> None:
        pass


def _fitted(picture: Image.Image, size: tuple[int, int]) -> Image.Image:
    """A generated ``picture`` at the ``size`` of the box it fills. For a box longer than the models draw
    (``txt2img_crops``) the middle of the picture fills it, scaled the same both ways, so round things stay round;
    any other picture is resized to the box as it is."""
    box = cover_box(picture.width, picture.height, *size) if txt2img_crops(*size) else None
    return picture.resize(size, Image.LANCZOS, box=box)


class PhotoCraftBridge:
    """``App.io`` for PhotoCraft (same function names as ``roodini.gimp_io``)."""

    # A generated picture for a box longer than the models draw is cropped to it (``_fitted``), never squashed.
    crops_long_boxes = True

    def __init__(
        self,
        client: ControlClient,
        exchange_dir: Path,
        profile: Path,
        notify: Callable[[str], None] | None = None,
        read_root: Path | None = None,
    ) -> None:
        self.client = client
        self.exchange = Path(exchange_dir)  # PhotoCraft's automation write root
        # Its read root: the exchange folder, or a folder that holds it (the home folder, so the
        # launcher can open images there too). Paths for app.open are relative to it.
        self.read_root = Path(read_root) if read_root else self.exchange
        self.profile = Path(profile)
        self.notify = notify or (lambda _text: None)
        self.on_region: Callable[[tuple[int, int, int, int]], None] | None = None
        self.before_open: Callable[[], None] | None = None
        self.sign: Callable[[str], str] = str  # a layer's name with the method that made it (Service._sign)
        # Called before Roodini opens a helper tab or copy (``_open``, ``_read_snapshot``, ``capture_selection``):
        # the service waits there while PhotoCraft shows a dialog, so no helper tab is opened that cannot be closed.
        self.before_helpers: Callable[[], None] | None = None
        # Helper tabs whose close PhotoCraft refused (a dialog was open): (index, name, revision), closed by ``sweep``.
        self._leftovers: list[tuple[int, str, int]] = []
        self._names = itertools.count(1)
        self._known_images: WeakSet[PCImage] = WeakSet()
        self._noted_modes: set[tuple[str, str]] = set()  # (picture, mode) whose conversion was said (check_mode)
        self._photos: list[tuple[str, frozenset[int], Path]] = []  # what ``open_photo`` opened (``photo_file``)
        self.listed = False  # PhotoCraft has opened a file of Roodini's own, and lists it on its start page (recent_files)
        self.exchange.mkdir(parents=True, exist_ok=True)

    # session ------------------------------------------------------------------

    def session(self) -> dict:
        return self.client.call("ui.inspect").get("session") or {}

    def documents(self) -> list[dict]:
        return list(self.session().get("documents") or [])

    def active_image(self) -> PCImage | None:
        session = self.session()
        active = session.get("active")
        for d in session.get("documents") or []:
            if d.get("index") == active:
                return PCImage(self, str(d.get("name")), int(d["index"]), path=_tab_path(d))
        return None

    def _find(self, image: PCImage, session: dict | None = None) -> dict:
        docs = (session or self.session()).get("documents") or []
        for d in docs:  # where it was, if it is still there (two tabs may share a name)
            if d.get("index") == image.index and d.get("name") == image.name and _same_file(image, d):
                return d
        return self._locate(image, docs)

    def _locate(self, image: PCImage, docs: list[dict]) -> dict:
        """``image`` when it is not where it was (``_find``), never "the first tab of that name": the one open tab of
        its name and file (narrowed by a layer it is known to hold when there are several, or to check the one); else
        its own tab under another name, when that tab holds one of its layers (Save As in place). Two that cannot be
        told apart raise PicturesAlike, none PictureGone. A failed read raises ControlError: not proof of anything."""
        named = [d for d in docs if d.get("name") == image.name and _same_file(image, d)]
        if image.anchors and named:
            named = [d for d in named if self._holds(image, d)]
        if len(named) > 1:
            raise PicturesAlike(f"more than one open picture is named '{image.name}'")
        if named:
            return self._moved(image, named[0])
        here = next((d for d in docs if d.get("index") == image.index), None)
        if here is not None and image.anchors and self._holds(image, here):
            image.renamed = True
            return self._moved(image, here)
        raise PictureGone(f"the document '{image.name}' is no longer open in PhotoCraft")

    @staticmethod
    def _moved(image: PCImage, d: dict) -> dict:
        image.index, image.name = int(d["index"]), str(d.get("name"))
        image.path = _tab_path(d) or image.path
        return d

    def _holds(self, image: PCImage, d: dict) -> bool:
        """Whether the tab ``d`` holds one of the layers ``image`` is known to hold, read without bringing it forward.
        Layer ids are unique across the open pictures, so one is enough. A reply without layers holds none."""
        doc = self.client.run("document.inspect", document=int(d["index"]))
        return isinstance(doc, dict) and not image.anchors.isdisjoint(layer_ids(doc.get("layers")))

    def behind(self, image: PCImage) -> dict | None:
        """The other picture the artist has in front of ``image`` now (its tab), for ``put_back`` once Roodini worked in
        ``image``. None when ``image`` itself is in front, or it is not known. Never raises."""
        try:
            session = self.session()
            front = next((d for d in session.get("documents") or [] if d.get("index") == session.get("active")), None)
            if front is None or helper_name(front.get("name")) or self._find(image, session)["index"] == front["index"]:
                return None
            return front
        except (BridgeError, ControlError):
            return None

    def put_back(self, front: dict | None) -> None:
        """Bring the picture ``behind`` or ``gone_to`` found to the front again. One that was closed or renamed meanwhile is left."""
        if not front:
            return
        with contextlib.suppress(ControlError):
            tab = self._like(front, self.documents())
            if tab is not None:
                self._show(tab)

    def confirm(self, image: PCImage) -> dict:
        """Before Roodini writes to ``image`` or decides about its results: its tab, checked to still hold one of its
        known layers, so a picture that came into its tab (the artist closed it and opened another of the same name)
        is never taken for it. A picture with no known layers is found as before."""
        d = self._find(image)
        if image.anchors and not self._holds(image, d):
            raise PictureGone(f"the document '{image.name}' is no longer open in PhotoCraft")
        return d

    def presence(self, image: PCImage) -> str:
        """"here", "gone" (closed, PictureGone) or "alike" (PicturesAlike) for ``image`` (``confirm``). A failed read
        raises ControlError."""
        try:
            self.confirm(image)
        except PicturesAlike:
            return "alike"
        except PictureGone:
            return "gone"
        return "here"

    def in_front(self, image: PCImage) -> bool:
        """Whether ``image`` is the tab in front. PictureGone and PicturesAlike as ``_find`` raises them."""
        session = self.session()
        return self._find(image, session).get("index") == session.get("active")

    def layer_rows(self, image: PCImage) -> tuple[dict[int, dict], list[str]] | None:
        """``image``'s layers as flat rows by id (with ``parent`` and ``visible``) and its History, read in one reply
        without bringing it forward; None when the reply has no layer list (an older host)."""
        d = self.confirm(image)
        doc = self.client.run("document.inspect", document=int(d["index"]))
        if not isinstance(doc, dict) or not isinstance(doc.get("layers"), list):
            return None
        rows = {row["id"]: row for row in flat_tree(doc["layers"]) if type(row.get("id")) is int}
        return rows, list(doc.get("history") or [])

    # How the picture in front lies in PhotoCraft's window (the watcher's view), None where nobody can say.
    lies: Callable[[], dict | None] = staticmethod(lambda: None)

    def lie_alike(self) -> None:
        """A helper copy of the picture has just come to the front, for a moment. PhotoCraft shows it as a new picture, in the
        middle of its canvas, while the picture itself has made room for the toolbars (make_room) or was moved by the
        artist: shown in the same place, nothing jumps. A photo somebody has gone to meanwhile is not moved."""
        view = self.lies()
        if not isinstance(view, dict):
            return

        def decide(now: dict) -> tuple[str, dict] | None:
            alike = {"zoom": view["zoom"], "center": list(view["center"])}
            return ("ui.set", alike) if helper_name(in_front(now).get("name")) else None

        with contextlib.suppress(ControlError, KeyError, TypeError):  # it is only a moment
            self._at_once(decide)

    def activate(self, image: PCImage) -> None:
        session = self.session()
        d = self._find(image, session)
        self._see(in_front({"session": session}))
        if d.get("index") != session.get("active"):
            self._show(d)

    def run_in(self, image: PCImage | Tab, command: str, /, **params):
        """One command in ``image``, or in a helper tab of Roodini's. PhotoCraft gives every command to the tab in front, and in a large
        photo each takes a second or more: somebody can have clicked another tab since the last one, and what is meant for this photo
        would hit that one. Where another one was in front ``gone_to`` tells its tab, for ``put_back`` once all of it is done."""
        return self._in(image, RUN, lambda _view: {"command": command, "params": params})

    def _at_once(self, decide: Callable[[dict], tuple[str, dict] | None]):
        before = None

        def anew(view: dict) -> tuple[str, dict] | None:
            nonlocal before
            if before is not None:  # what the last look came to was not sent: nothing of it has happened
                self._person, self._shown = before
            before = self._person, self._shown
            return decide(view)

        return at_once(self.client, anew, lambda: {"session": self.session()})

    def _in(self, where: PCImage | Tab | None, method: str, params: Callable[[dict], dict]):
        """``method`` with what ``params`` makes of a look at PhotoCraft, in the same moment in which that look finds ``where`` in front
        (``right_tab``); it is brought there where it is not. None: whatever is in front, for a command that names its tabs. Tabs among
        the parameters are given by the number they have in that look."""
        there = False

        def decide(view: dict) -> tuple[str, dict]:
            nonlocal there
            session = view.get("session") or {}
            front = session.get("active")
            index = front if where is None else self._number(where, view)
            there = index == front
            self._see(in_front(view))
            if not there:
                return self._bring(index, view)
            told = params(view)
            if method == RUN:
                given = {key: self._number(value, view) if isinstance(value, Tab) else value for key, value in told["params"].items()}
                told = {**told, "params": given}
            return method, told

        for _turn in range(TURNS):
            reply = self._at_once(decide)
            if there:
                return reply
        if isinstance(where, PCImage):
            self.put_back(self.gone_to(where))
        raise BridgeError(KEPT_LEAVING)

    def _number(self, where: PCImage | Tab, view: dict) -> int:
        """The number the tab of ``where`` has in this look at PhotoCraft (``ui.inspect``)."""
        session = view.get("session") or {}
        docs = session.get("documents") or []
        if isinstance(where, Tab):
            named = [d["index"] for d in docs if d.get("name") == where.name]
            if int(where) in named or not docs:
                return int(where)
            if len(named) == 1:
                return int(named[0])  # a tab before it was closed
            raise BridgeError(f"the picture '{where.name}' that Roodini opened is no longer open in PhotoCraft")
        found = self._find(where, session)
        if where.anchors and sum(d.get("name") == where.name for d in docs) > 1:  # another one of that name may have come to its place
            if found.get("index") != session.get("active"):
                same = self._holds(where, found)
            else:
                layers = (view.get("document") or {}).get("layers")
                same = not layers or not where.anchors.isdisjoint(layer_ids(layers))
            if not same:
                found = self._locate(where, docs)
        return int(found["index"])

    def _made(self, where: PCImage | Tab, name: str, base: str, /, **params) -> Tab:
        """The tab that ``name``, a command run in ``where``, opens for Roodini. It is called ``base``, or "``base`` 2" and so on beside
        another one, and known by the number and the name PhotoCraft answers with, never by being in front."""
        asked = ""

        def told(view: dict) -> dict:
            nonlocal asked
            taken = {str(d.get("name") or "").casefold() for d in (view.get("session") or {}).get("documents") or []}
            names = itertools.chain([base], (f"{base} {number}" for number in itertools.count(2)))
            asked = next(name for name in names if name.casefold() not in taken)
            return {"command": name, "params": {**params, "name": asked}}

        reply = self._in(where, RUN, told)
        self._shown = None  # the new tab is in front from now on
        made = reply.get("document") if isinstance(reply, dict) else None
        if type(made) is int:
            return Tab(made, reply.get("name") or asked)
        named = [d["index"] for d in self.documents() if d.get("name") == asked]  # a PhotoCraft that does not tell
        if len(named) != 1:
            raise BridgeError("PhotoCraft did not open the copy Roodini reads the picture through")
        return Tab(named[0], asked)

    def _copy(self, where: PCImage | Tab, merged: bool = True) -> Tab:
        """A copy of ``where`` in a tab of its own, in front for a moment."""
        made = self._made(where, "image.duplicate", brand.EXPORT_TAB, mergedOnly=merged)
        self.lie_alike()
        return made

    def _saved(self, tab: Tab, stem: str) -> str:
        """Save the helper tab ``tab`` as a file of the exchange folder: its name there. PhotoCraft saves the tab in front. That it is
        this one is seen right before. Where that was perhaps not in the same moment, and another one is there afterwards, it is saved
        once more. Else not: a large photo takes a second, and who sees their tab go clicks it again and again."""
        for _turn in range(READS):
            rel = self._file(stem)
            self._in(tab, "app.save", lambda _view, rel=rel: {"path": rel})
            if getattr(self.client, "together", False) is True:
                return rel
            session = self.session()
            if self._number(tab, {"session": session}) == session.get("active"):
                return rel
            self._forget(rel)
        raise BridgeError(KEPT_LEAVING)

    # Where somebody is while Roodini brings one tab after the other to the front: in the photo that was there last without having been
    # brought there by Roodini (``_shown``, its place, name and file).
    _person: dict | None = None
    _shown: tuple | None = None

    def _see(self, front: dict) -> None:
        """``front``: the tab in front in a look at PhotoCraft."""
        if front and not helper_name(front.get("name")) and self._key(front) != self._shown:
            self._person, self._shown = front, None

    def _show(self, row: dict) -> None:
        self._shown = self._key(row)
        self.client.run("document.activate", document=int(row["index"]))

    @staticmethod
    def _key(row: dict) -> tuple:
        return row.get("index"), row.get("name"), _tab_path(row)

    def _bring(self, index: int, view: dict) -> tuple[str, dict]:
        """The command that brings the tab ``index`` of a look at PhotoCraft to the front, for Roodini's own work."""
        row = next((d for d in (view.get("session") or {}).get("documents") or [] if d.get("index") == index), None)
        self._shown = self._key(row) if row is not None else None
        return command("document.activate", document=int(index))

    def gone_to(self, image: PCImage) -> dict | None:
        """The tab somebody has gone to while Roodini worked in ``image`` or in a helper tab for it, {} where they are in ``image``
        itself, None where it is not known. It is forgotten with that: what comes next begins anew."""
        gone, self._person, self._shown = self._person, None, None
        return {} if gone is not None and (gone.get("index"), gone.get("name")) == (image.index, image.name) else gone

    def _home(self, image: PCImage) -> None:
        """Before Roodini's helper tabs are closed: the picture itself is in front again, or the one somebody has gone to meanwhile. A
        closed tab in front would show the last open picture for a moment."""
        def decide(view: dict) -> tuple[str, dict] | None:
            front = in_front(view)
            self._see(front)
            there = self._like(self._person, (view.get("session") or {}).get("documents") or [])
            goal = there["index"] if there is not None else self._number(image, view)
            return command("document.activate", document=int(goal)) if front.get("index") != goal else None

        self._at_once(decide)
        self.gone_to(image)

    def _put_away(self, image: PCImage, *tabs: int) -> None:
        """Close the helper ``tabs``. PhotoCraft shows one of the other open pictures when the tab in front is closed, and nobody has gone
        to that one: so ``image`` is in front first, unless somebody is in a photo already."""
        def decide(view: dict) -> tuple[str, dict] | None:
            self._see(in_front(view))
            return self._bring(self._number(image, view), view) if helper_name(in_front(view).get("name")) else None

        with contextlib.suppress(BridgeError, ControlError):  # closed meanwhile, or a dialog is open: the tabs go all the same
            self._at_once(decide)
        for tab in tabs:
            self._close(tab)

    @staticmethod
    def _like(row: dict | None, docs: list[dict]) -> dict | None:
        """The open tab that ``row``, of an earlier look at PhotoCraft, describes; None where it was closed or renamed since."""
        named = [d for d in docs if row is not None and d.get("name") == row.get("name") and _tab_path(d) == _tab_path(row)]
        return next((d for d in named if d.get("index") == row.get("index")), named[0] if len(named) == 1 else None)

    def close_tab(self, row: dict) -> bool:
        """Close the tab that ``row``, of a look at PhotoCraft, describes, without asking: only while it is still at its place and nothing
        was done in it since (``same_tab``). Whether it was."""
        done = False

        def decide(view: dict) -> tuple[str, dict] | None:
            nonlocal done
            done = same_tab(row, (view.get("session") or {}).get("documents") or [])
            return command("file.close", document=int(row["index"])) if done else None

        self._at_once(decide)
        return done

    def has_image(self, image: PCImage) -> bool:
        try:
            self._find(image)
        except BridgeError:
            return False
        return True

    def _revision(self, image: PCImage) -> int:
        return int(self._find(image).get("revision") or 0)

    def _file(self, stem: str) -> str:
        """A fresh name in the exchange folder (relative, as PhotoCraft wants it)."""
        return f"{brand.helper_file(stem)} {os.getpid()}-{next(self._names)}.png"

    def _read(self, rel: str) -> Image.Image:
        path = self.exchange / rel
        for _ in range(50):  # the save returns when written; allow a slow disk a moment
            if path.is_file():
                break
            time.sleep(0.05)
        with Image.open(path) as im:
            im.load()
            out = eight_bit(im)  # a 16-bit document's selection or grey picture, scaled, not cut off
        self._forget(rel)
        return out

    def _free_name(self, base: str, count: int) -> str | None:
        """The first of "{base}.png", "{base} 2.png" ... "{base} {count}.png" that no open tab has, held by an empty
        file in the exchange folder until the caller writes it (a name whose file is already there is left alone,
        unless a Roodini that ended left it there long ago, ``LEFT_BEHIND_S``); None when all are taken. Called with
        ``_NAMING`` held, so no other open comes in between."""
        taken = {str(d.get("name") or "").casefold() for d in self.documents()}
        for number in range(1, count + 1):
            rel = f"{base}.png" if number == 1 else f"{base} {number}.png"
            if rel.casefold() in taken:
                continue
            path = self.exchange / rel
            try:
                path.open("xb").close()
            except FileExistsError:  # there already: an open still going on, or left behind
                if not _left_behind(path):
                    continue
                try:  # its Roodini ended while PhotoCraft opened it: the name is free again
                    path.unlink()
                    path.open("xb").close()
                except OSError:
                    continue
            except OSError:
                continue
            return rel
        return None

    def _write(self, image: Image.Image, stem: str) -> str:
        """Save ``image`` for app.open as "Roodini {stem}.png", or the next free of its few fixed names
        (``HELPER_NAMES``), or a one-off name when all are in use. Called with ``_NAMING`` held."""
        rel = self._free_name(brand.helper_file(stem), HELPER_NAMES) or self._file(stem)
        try:
            image.save(self.exchange / rel, compress_level=1)
        except BaseException:
            self._forget(rel)
            raise
        return rel

    def _open_path(self, rel: str) -> str:
        """``rel`` (in the exchange folder) as app.open wants it: relative to the read root."""
        self.listed = True
        return os.path.relpath(self.exchange / rel, self.read_root).replace(os.sep, "/")  # PhotoCraft wants /

    def open_sample(self, picture: Path, name: str, *, fresh: bool = False) -> int:
        """Open a picture that came with Roodini as "``name``", or bring the open one to the front: the document's index. The tab
        has no file behind it, so Save asks where to and nothing of Roodini's is overwritten. ``fresh``: another one beside it,
        because the open one was worked on."""
        with Image.open(picture) as im:
            session = self.session()
            open_one = next((d for d in session.get("documents") or [] if sample_tab(d, name, im.size)), None)
            if open_one is not None and not fresh:
                if open_one.get("index") != session.get("active"):
                    self.client.run("document.activate", document=int(open_one["index"]))
                return int(open_one["index"])
            shown = im.convert("RGB")
        return self._open_named(shown, name)

    def _open_named(self, picture: Image.Image, name: str) -> int:
        """Open ``picture`` as a tab called "``name``.png", through the exchange folder: the document's index."""
        with _NAMING:
            rel = self._free_name(name, NEW_IMAGE_NAMES) or f"{name} {next(self._names)}.png"
            try:
                picture.save(self.exchange / rel, compress_level=1)
                opened = self.client.call("app.open", path=self._open_path(rel)) or {}
            finally:
                self._forget(rel)
            return self._opened(opened, rel)

    def open_photo(self, path: Path, lock: contextlib.AbstractContextManager | None = None) -> None:
        """Open a photo of the person's from wherever it lies. PhotoCraft may only read below ``read_root``; one from another
        drive comes through the exchange folder, as a copy under its own name. Never written to: its tab has no file behind it.
        ``lock`` is held while PhotoCraft opens it, and not while it is copied, which a slow stick can make long."""
        path, lock = Path(path), lock or contextlib.nullcontext()
        try:
            near = Path(os.path.relpath(path.resolve(), self.read_root.resolve())).parts[0] != ".."
        except ValueError:  # another drive (Windows)
            near = False
        if near:
            with lock:
                self.open_file(str(path))
                self._remember_photo(path)
            return
        for room in self.exchange.glob(PHOTO_ROOM + "*"):
            if room.is_dir() and _left_behind(room):
                shutil.rmtree(room, ignore_errors=True)
        room = Path(tempfile.mkdtemp(prefix=PHOTO_ROOM, dir=self.exchange))
        try:
            shutil.copyfile(path, room / path.name)
            self.listed = True
            with lock:
                self.client.call("app.open", path=os.path.relpath(room / path.name, self.read_root).replace(os.sep, "/"))
                self._remember_photo(path)
        finally:
            end = time.monotonic() + HELD_S
            shutil.rmtree(room, ignore_errors=True)
            while room.exists() and time.monotonic() < end:
                time.sleep(0.1)
                shutil.rmtree(room, ignore_errors=True)

    def _remember_photo(self, path: Path) -> None:
        """PhotoCraft does not know the file of a picture that Roodini opened (its tab has no path). Its layers, whose ids no
        other picture has, lead back to it: a new file of it belongs beside the photo (``photo_file``)."""
        with contextlib.suppress(BridgeError, ControlError, KeyError, TypeError, ValueError):
            session = self.session()
            tab = next(d for d in session.get("documents") or [] if d.get("index") == session.get("active"))
            if str(tab.get("name")).casefold() == path.name.casefold():
                doc = self.client.run("document.inspect", document=int(tab["index"]))
                self._photos.append((path.name.casefold(), frozenset(layer_ids(doc.get("layers"))), path))

    def photo_file(self, tab: dict, doc: dict) -> Path | None:
        """The file the open picture ``tab`` came from: the one PhotoCraft names, or the photo Roodini opened there; None
        where neither is known. ``doc``: its ``document.inspect``."""
        named = _tab_path(tab)
        if named:
            return Path(named)
        ids = layer_ids(doc.get("layers"))
        return next((path for _name, mine, path in reversed(self.__dict__.get("_photos") or []) if mine & ids), None)

    def open_file(self, path: str) -> dict:
        """Open an image the user picked (inside the read root) in PhotoCraft."""
        try:
            rel = os.path.relpath(Path(path).resolve(), self.read_root.resolve())
        except ValueError:  # another drive (Windows)
            rel = ".."
        if rel.startswith(".."):
            raise BridgeError(f"PhotoCraft may only open files in {self.read_root} for Roodini")
        return self.client.call("app.open", path=rel.replace(os.sep, "/")) or {}

    def _forget(self, rel: str) -> None:
        try:
            (self.exchange / rel).unlink()
        except OSError:
            pass

    def _open(self, image: Image.Image, stem: str, back: int | None = None) -> tuple[int, int]:
        """Open ``image`` as a scratch document; (its index, its one layer's id). Its tab is named after ``stem``, a
        kind such as "layer" or "mask", and no other open tab has its name (``_write``), so it is found by that name,
        not by being in front: the artist may click their own tab while PhotoCraft opens it (``_opened``). A failure
        once it is open closes it again (``_close`` notes it when PhotoCraft refuses that). ``back``: the artist's tab,
        brought to the front again at once, for a scratch document that need not be there: their picture then only
        flickers, instead of being away for as long as everything asked afterwards takes."""
        self._helpers_ok()
        with _NAMING:
            rel = self._write(image, stem)
            try:
                def decide(view: dict, path: str = self._open_path(rel)) -> tuple[str, dict]:
                    self._see(in_front(view))  # from where the helper tab takes them
                    return "app.open", {"path": path}

                opened = self._at_once(decide)
                self._shown = None
                if back is not None:
                    with contextlib.suppress(ControlError):  # the caller looks who is in front before it goes on
                        self.client.run("document.activate", document=back)
            finally:
                self._forget(rel)
            index = self._opened(opened, rel, show=back is None)
        try:
            layers = (self._told("layer.list", document=index) or {}).get("layers") or []
            if not layers:
                raise BridgeError("PhotoCraft opened an empty document")
        except BaseException:
            self._close(index)
            raise
        return index, int(layers[0]["id"])

    def _opened(self, reply: object, rel: str, show: bool = True) -> int:
        """The tab of the picture app.open just opened from the file ``rel`` (``reply``: app.open's), found by its
        name and, with ``show``, brought to the front again when a click took the artist to another tab meanwhile, so no
        command for the picture Roodini opened reaches theirs. A session that lists no tabs: the tab in front, as
        before."""
        named = reply.get("name") if isinstance(reply, dict) else None
        names = {str(named or rel).casefold(), rel.casefold()}
        found: list[int] = []

        def decide(view: dict) -> tuple[str, dict] | None:
            session = view.get("session") or {}
            tabs, front = session.get("documents") or [], session.get("active")
            if not tabs:
                found[:] = [int(front)]
                return None
            mine = [d for d in tabs if str(d.get("name") or "").casefold() in names]
            if len(mine) > 1:  # another tab of that name came up meanwhile: the one in front, if it is one of them
                mine = [d for d in mine if d.get("index") == front] or mine
            if not mine:
                raise BridgeError(f"the picture '{named or rel}' that Roodini opened is no longer open in PhotoCraft")
            if len(mine) > 1:
                raise BridgeError(f"more than one tab in PhotoCraft is named '{named or rel}'")
            found[:] = [Tab(mine[0]["index"], mine[0].get("name") or rel)]
            self._see(in_front(view))
            return command("document.activate", document=int(found[0])) if show and found[0] != front else None

        self._at_once(decide)
        return found[0]

    def _close(self, index: int) -> None:
        """Close a helper tab; never raises. PhotoCraft closes whatever has the number it is told, without asking, and with all that was
        not saved: so in the same moment the tab is found by its name (``Tab``), and one that bears none of Roodini's helper names stays
        open, whatever its number. A close PhotoCraft refuses (a dialog was open) is noted for ``sweep``."""
        row = None

        def decide(view: dict) -> tuple[str, dict] | None:
            nonlocal row
            self._see(in_front(view))
            row = self._helper_row(index, (view.get("session") or {}).get("documents") or [])
            return command("file.close", document=int(row["index"])) if row is not None else None

        try:
            self._at_once(decide)
        except ControlError:
            if row is not None:
                leftovers = self.__dict__.setdefault("_leftovers", [])
                leftovers.append((int(row["index"]), str(row["name"]), int(row.get("revision") or 0)))

    @staticmethod
    def _helper_row(index: int, docs: list[dict]) -> dict | None:
        """The row of the helper tab ``index`` in a look at PhotoCraft; None where it is gone, or cannot be told from another one."""
        row = next((d for d in docs if d.get("index") == int(index)), None)
        if isinstance(index, Tab) and (row is None or row.get("name") != index.name):
            named = [d for d in docs if d.get("name") == index.name]
            row = named[0] if len(named) == 1 else None
        return row if row is not None and helper_name(row.get("name")) else None

    def sweep(self) -> bool:
        """Close the helper tabs whose close PhotoCraft refused (``_close``), now that it may take commands again. Each
        is found where it was and under its name, else as the only tab of its name. One whose revision moved (the
        artist worked in it) is left open and named once. True when none is left."""
        leftovers = self.__dict__.get("_leftovers") or []
        if not leftovers:
            return True
        docs = self.documents()
        left: list[tuple[int, str, int]] = []
        for index, name, revision in sorted(leftovers, reverse=True):  # the highest first: a close moves the later ones
            named = [d for d in docs if d.get("name") == name]
            row = next((d for d in named if d.get("index") == index), None) or (named[0] if len(named) == 1 else None)
            if row is None:
                continue  # closed meanwhile
            if int(row.get("revision") or 0) != revision:
                self.notify(LEFT_OPEN.format(name=name))
                continue
            try:
                if not self.close_tab(row):  # another tab was closed in this moment: at the next look
                    left.append((int(row["index"]), name, revision))
            except ControlError:
                left.append((int(row["index"]), name, revision))
        self._leftovers = left
        return not left

    def _helpers_ok(self) -> None:
        """Before a helper tab or copy is opened: the service's wait while a dialog is open (``before_helpers``)."""
        gate = self.__dict__.get("before_helpers")
        if gate is not None:
            gate()

    def dialog_open(self) -> bool:
        """Whether PhotoCraft lists an open dialog (ui.inspect "dialogs"); while one is, it refuses commands. A reply
        without the list, or a failed read, counts as none."""
        try:
            view = self.client.call("ui.inspect")
        except Exception:  # noqa: BLE001 - not proof of a dialog
            return False
        dialogs = view.get("dialogs") if isinstance(view, dict) else None
        return isinstance(dialogs, list) and len(dialogs) > 0

    @staticmethod
    def modal(err: BaseException) -> bool:
        """Whether PhotoCraft refused a command because a dialog was open."""
        return isinstance(err, ControlError) and "modal dialog" in str(err)

    def picture_state(self, image: PCImage) -> dict:
        """What a job compares its picture with, read without bringing it forward: "where" ("here", "gone" when it was
        closed or another picture took its tab, "alike" when it cannot be told from another), and while it is here its
        tab's size and revision, its History, its active layer and whether something is selected in it."""
        try:
            row = self.confirm(image)
        except PicturesAlike:
            return {"where": "alike"}
        except PictureGone:
            return {"where": "gone"}
        doc = self.client.run("document.inspect", document=int(row["index"]))
        doc = doc if isinstance(doc, dict) else {}
        return {"where": "here", "width": row.get("width", doc.get("width")),
                "height": row.get("height", doc.get("height")), "revision": int(row.get("revision") or 0),
                "history": list(doc.get("history") or []), "active": doc.get("activeLayer"),
                "hasSelection": bool(doc.get("hasSelection"))}

    def result_groups(self, name: str) -> frozenset[int]:
        """The ids of the folders Roodini made for its results in the picture named ``name`` (``_take_ids``): a layer
        inside one counts as that folder (``layer_scope.resolve``), so a result never goes into it. And of the kept
        results that cover that whole picture (``choose_again``), which count as the photo there."""
        return frozenset((self.__dict__.get("_made_groups") or {}).get(name, ()))

    def layer_place(self, image: PCImage, layer_id: int | None, name: str | None = None) -> LayerPlace | None:
        """Where a job in "This layer and what is below it" works in ``image``, read once at its start without bringing
        the picture forward. ``layer_id`` is the layer the card showed: another active layer now raises
        ``layer_scope.LAYER_CHANGED`` (the card was a look behind), one no longer there ``LAYER_GONE``, a hidden one
        the card's reason. A PhotoCraft without a layer list works on the whole picture: None, said once."""
        try:
            doc = self.client.run("document.inspect", document=int(self._find(image)["index"]))
        except ControlError:
            doc = image._inspect()  # a host that takes no document: the tab in front, once it is the picture's
        doc = doc if isinstance(doc, dict) else {}
        tree, active = doc.get("layers"), doc.get("activeLayer")
        if isinstance(tree, list) and tree and "activeLayer" in doc and active is None:
            return None  # none is chosen, as after a click beside a layer with the Move tool: all that shows is meant
        if not isinstance(tree, list) or active is None:
            if not self.__dict__.get("_said_no_tree"):
                self._said_no_tree = True
                self.notify(layer_scope.NO_TREE)
            return None
        scope = layer_scope.resolve(tree, active, self.result_groups(image.name))
        # A layer inside one of Roodini's results folders counts as that folder (resolve), on the card too: the card
        # names the folder while the layer in it is active (live, round 3: after Recent showed a kept picture).
        if layer_id is not None and active != layer_id and (scope is None or scope.id != layer_id):
            raise layer_scope.LayerRefused(layer_scope.LAYER_CHANGED)
        if scope is None:
            raise layer_scope.LayerRefused(layer_scope.LAYER_GONE)
        if scope.hidden:
            raise layer_scope.LayerRefused(layer_scope.HIDDEN.format(name=scope.name))
        if scope.folder:
            raise layer_scope.LayerRefused(layer_scope.IN_HIDDEN.format(name=scope.name, folder=scope.folder))
        hide = tuple(dict.fromkeys(int(item["id"]) for item in scope.above if type(item.get("id")) is int))
        return LayerPlace(scope.id, scope.name, hide, tuple(scope.path), scope.clip, scope.base, scope.below)

    def open_as_picture(self, image: PCImage, name: str) -> PCImage:
        """The picture as the job found it (its kept canvas, ``_snapshot``) opened as a new picture named ``name``, for
        results whose own picture was closed or changed size. BridgeError when the job kept no canvas."""
        kept = image._snapshot
        if not kept or kept[1] is None:
            raise BridgeError("the job kept no copy of the picture")
        frame = kept[1].copy()
        if image.rgb_profile:
            frame.info["icc_profile"] = image.rgb_profile
        stem = re.sub(r"[^A-Za-z0-9 ,._()-]+", "", name).strip()[:60] or brand.RESULTS_PICTURE
        with _NAMING:
            rel = self._free_name(stem, NEW_IMAGE_NAMES) or f"{stem} {next(self._names)}.png"
            try:
                frame.save(self.exchange / rel, compress_level=1)
                opened = self.client.call("app.open", path=self._open_path(rel)) or {}
            finally:
                self._forget(rel)
            index = self._opened(opened, rel)
        made = self.track(PCImage(self, str(opened.get("name") or rel), index, rgb_profile=image.rgb_profile))
        made.pinned, made._snapshot = True, (0, kept[1], kept[2])
        return made

    # the functions App calls ----------------------------------------------------

    def profile_dir(self) -> str:
        return str(self.profile)

    def message(self, text: str) -> None:
        self.notify(text)

    def GimpProgress(self, title: str) -> _Progress:  # noqa: N802 - the name App calls
        return _Progress(title)

    def is_indexed(self, image: PCImage) -> bool:
        """PhotoCraft opens a palette PNG or GIF in Indexed Color mode, which takes no new layer (``check_mode``)."""
        return _colour_mode(self._facts(image)) == "indexed"

    @staticmethod
    def _facts(image: PCImage) -> dict:
        """``image``'s document as ``document.inspect`` reports it; for a pinned job the first answer, kept, so a later
        step neither sees the artist's new selection nor brings the tab to the front again."""
        pinned = getattr(image, "pinned", False) is True
        if pinned and "doc" in image.facts:
            return image.facts["doc"]
        doc = image.bridge.seen_from_afar(image) if pinned and isinstance(image.bridge, PhotoCraftBridge) else None
        if doc is None:
            doc = image._inspect()
        if pinned and isinstance(doc, dict):
            image.facts["doc"] = doc
        return doc

    def seen_from_afar(self, image: PCImage) -> dict | None:
        """``document.inspect`` of ``image`` while somebody is in another picture, which stays in front: a job that only wanted to know
        the color mode brought its own photo there. None where ``image`` is in front itself, or PhotoCraft's answer is not about it."""
        session = self.session()
        row = self._find(image, session)
        if row.get("index") == session.get("active"):
            return None
        doc = self.client.run("document.inspect", document=int(row["index"]))
        return doc if isinstance(doc, dict) and doc.get("name") == row.get("name") else None

    def check_mode(self, image: PCImage) -> None:
        """At the start of a job, before any work: stop on a picture that cannot take a new layer (``NO_LAYERS``), and
        say once per picture that the result for a CMYK or Lab one is converted (``CONVERTED``). Read without bringing
        the picture to the front: from ui.inspect while it is the tab in front (``active_image`` found it so), else by
        its tab."""
        view = self.client.call("ui.inspect")
        doc = view.get("document") if isinstance(view, dict) else None
        shown = (view.get("session") or {}).get("active") if isinstance(view, dict) else None
        if not isinstance(doc, dict) or shown != image.index or doc.get("name") != image.name:
            doc = {} if image.index is None else self.client.run("document.inspect", document=int(image.index))
        mode = _colour_mode(doc)
        if mode in NO_LAYERS:
            from roodini.app import UnsupportedImage  # the core's error for a picture that cannot take a result

            raise UnsupportedImage(NO_LAYERS[mode])
        if mode in CONVERTED and (image.name, mode) not in self._noted_modes:
            self._noted_modes.add((image.name, mode))
            self.notify(CONVERTED[mode])

    def image_rect(self, image: PCImage) -> Rect:
        d = self._facts(image)
        return Rect(0, 0, int(d["width"]), int(d["height"]))

    def selection_rect(self, image: PCImage) -> Rect | None:
        if getattr(image, "whole", False) is True:
            return None  # Generate's "Whole picture": the selection is left alone and the layer fills the canvas
        if image.widened is not None:
            box = image.widened.getbbox()
            return Rect(box[0], box[1], box[2] - box[0], box[3] - box[1]) if box else None
        if getattr(image, "given", False) is True:  # + More: the selection its first results were made with
            box = image.chosen.getbbox() if image.chosen is not None else None
            return Rect(box[0], box[1], box[2] - box[0], box[3] - box[1]) if box else None
        d = self._facts(image)
        bounds = d.get("selectionBounds") if d.get("hasSelection") else None
        if not bounds:
            return None
        x, y, w, h = (int(v) for v in bounds)
        return Rect(x, y, w, h) if w > 0 and h > 0 else None

    def _snapshot(self, image: PCImage) -> tuple[Image.Image, Image.Image | None]:
        """The canvas and this job's selection: the document's, or the job's widened one."""
        visible, selection = self._read_snapshot(image)
        if image.painted is not None and image.painted.size == visible.size:
            visible = image.painted   # what a later part of the job carries on from; the document itself is unchanged
        if image.widened is not None and image.widened.size == visible.size:
            return visible, image.widened
        return visible, selection

    def _read_snapshot(self, image: PCImage) -> tuple[Image.Image, Image.Image | None]:
        """Read the canvas and selection through a duplicate without changing the source. A pinned job reads them once
        and keeps them, whatever the artist does in the picture meanwhile."""
        if getattr(image, "pinned", False) is True and image._snapshot:
            return image._snapshot[1], image._snapshot[2]
        self.commit(image)
        revision = self._revision(image)
        if image._snapshot and image._snapshot[0] == revision:
            return image._snapshot[1], image._snapshot[2]
        self._helpers_ok()
        self.gone_to(image)  # from now on
        doc = image._inspect()
        if getattr(image, "pinned", False) is True:
            image.facts.setdefault("doc", doc)  # asked for later, it would bring this photo to the front again (``_facts``)
        image.read = list(doc.get("history") or []), image.steps
        image.lay = _where_it_lies(doc)
        given = getattr(image, "given", False) is True  # + More has its selection already (PCImage.chosen)
        has_selection = bool(doc.get("hasSelection")) and not given
        # Left out of what the job sees: + More's earlier results, and in "This layer and what is below it" the
        # layers above the chosen one (LayerPlace.hide). With none, the read is the merged copy it always was.
        place = getattr(image, "place", None)
        excluded = tuple(image.excluded_layers)
        hidden = tuple(dict.fromkeys(excluded + (tuple(place.hide) if place is not None else ())))
        original_layers = self._flat_layers(image) if hidden else []
        duplicate = self._copy(image, merged=not hidden)
        scratch = [duplicate]  # every document opened here, closed again on every path
        mask_rel = None
        try:
            if hidden:
                copied_layers = self._layer_rows(duplicate)

                def structure(rows):
                    return [(row.get("name"), row.get("depth"), row.get("kind")) for row in rows]

                if structure(original_layers) != structure(copied_layers):
                    raise BridgeError("Could not match the source layers in the export copy.")
                copied_ids = {
                    row["id"]: copied["id"] for row, copied in zip(original_layers, copied_layers, strict=True)
                }
                for layer_id in hidden:
                    if layer_id not in copied_ids:
                        if layer_id in excluded:
                            raise BridgeError("A previous variation is missing from the document.")
                        raise ReadChanged(layer_scope.READ_CHANGED)
                    self.run_in(duplicate, "layer.setProps", layer=copied_ids[layer_id], visible=False)
                # A PNG save of a layered document flattens it and PhotoCraft shows a notice over the artist's work
                # each time; a merged copy of the copy saves quietly. The layered copy stays open to host the selection.
                scratch.append(self._copy(duplicate))
            visible_rel = self._saved(scratch[-1], "visible")
            if has_selection:
                mask_rel = self._save_selection(image, duplicate, scratch)
        finally:
            try:
                self._home(image)
            finally:
                self._close_scratch(scratch)
        visible = self._read(visible_rel).convert("RGBA")
        profile = visible.info.get("icc_profile") or b""
        image.rgb_profile = profile if profile[16:20] == b"RGB " and profile[36:40] == b"acsp" else None
        if not given:
            image.chosen = self._read(mask_rel).convert("L") if mask_rel is not None else None
            remember_area(self, image.index, doc, image.chosen)
        selection = image.chosen
        image._snapshot = (revision, visible, selection)
        if getattr(image, "source", None) is None:
            image.source = (visible, tuple(image.shift))
        return visible, selection

    def _save_selection(self, image: PCImage, host: Tab, scratch: list[int]) -> str:
        """Save ``image``'s selection as a mask PNG (its exchange name; 16-bit from a 16-bit document, which ``_read``
        makes 8-bit) through ``host``, a same-size scratch document. The mask document is added to ``scratch`` for the
        caller to close."""
        self.run_in(image, "select.saveSelection", name=brand.SELECTION_CHANNEL, document=host)
        scratch.append(self._made(host, "channel.duplicate", brand.MASK_TAB, channel=brand.SELECTION_CHANNEL, document="new"))
        self.lie_alike()
        return self._saved(scratch[-1], "mask")

    def _close_scratch(self, scratch: list[int]) -> None:
        for index in sorted(scratch, reverse=True):  # the highest first: closing a tab moves the ones after it
            self._close(index)

    def capture_selection(self, image: PCImage) -> bool:
        """Keep the document's selection as ``image.selection`` (canvas-sized, 8-bit, 255 = selected) without saving
        or reading the picture: only the mask is written. False, and no selection kept, when nothing is selected."""
        self.commit(image)
        if getattr(image, "given", False) is True and image.chosen is not None:  # + More: the one its first results were made with
            image.selection = image.chosen.tobytes()
            return True
        self._helpers_ok()
        self.gone_to(image)  # from now on
        image.selection = None
        doc = image._inspect()
        if not doc.get("hasSelection"):
            return False
        image.read, image.lay = (list(doc.get("history") or []), image.steps), _where_it_lies(doc)
        # The merged copy only hosts the selection's channel (the same size as the canvas); it is never saved.
        scratch = [self._copy(image)]
        try:
            mask_rel = self._save_selection(image, scratch[0], scratch)
        finally:
            try:
                self._home(image)
            finally:
                self._close_scratch(scratch)
        mask = self._read(mask_rel).convert("L")
        remember_area(self, image.index, doc, mask)
        image.selection = mask.tobytes()
        return True

    def read_whole(self, image: PCImage) -> Image.Image:
        """The picture as it is seen, for a file of the artist's own (save_picture): what its visible layers come to, in
        full size, with its colour profile (``info``), in the colours PhotoCraft writes. Nothing is kept of it here."""
        self._helpers_ok()
        self.gone_to(image)  # from now on
        scratch = [self._copy(image)]
        try:
            rel = self._saved(scratch[0], "visible")
        finally:
            try:
                self._home(image)
            finally:
                self._close_scratch(scratch)
        return self._read(rel)

    def unmark(self, image: PCImage, own: bool) -> None:
        """Take the marking away (Deselect) once its results are kept. ``own``: the newest History state is the kept
        result's, and the two become one, so that one Undo takes the result back and the marking is there again."""
        before = self.history(image)
        if not self.deselect(image):
            return
        after = self.history(image)
        if own and len(after) > 2 and history_added(after, before, 1) is not None:
            self.collapse(image, len(after) - 2, before[-1])
        image._snapshot = None

    def deselect(self, image: PCImage) -> bool:
        """Take away what is selected in ``image``. Where nothing is, PhotoCraft is not asked: it refuses, and writes so in orange at
        the foot of its window. Whether there was something."""
        doc = image._inspect()
        if isinstance(doc, dict) and doc.get("hasSelection") is False:
            return False
        self.run_in(image, "select.deselect")
        return True

    def export_region(self, image: PCImage, rect: Rect, transparent_outside: bool = False) -> tuple[bytes, bytes]:
        """(opaque RGBA PNG, raw RGBA) of ``rect``; outside the canvas is transparent before
        flattening over the mean colour, as GIMP does for an expand."""
        full, _selection = self._snapshot(image)
        if self.on_region:  # where this round's preview frames belong, in the job's first canvas
            self.on_region((rect.x - image.shift[0], rect.y - image.shift[1], rect.width, rect.height))
        crop = full.crop((rect.x, rect.y, rect.x + rect.width, rect.y + rect.height))
        flat = flatten_over_mean(crop.tobytes())
        return job_inputs.encode(rect, flat, 4), flat

    def export_region_png(self, image: PCImage, rect: Rect, transparent_outside: bool = False) -> bytes:
        return self.export_region(image, rect, transparent_outside)[0]

    def export_selection_mask(self, image: PCImage, rect: Rect) -> tuple[bytes, bytes]:
        """(8-bit PNG, raw bytes) of the selection inside ``rect``; 255 = selected. The whole
        selection is kept for the result's mask, so it is exactly this one even if the user
        changes the selection while the job runs."""
        full, selection = self._snapshot(image)
        if selection is None:
            selection = Image.new("L", full.size, 255)
        image.selection = selection.tobytes()
        crop = selection.crop((rect.x, rect.y, rect.x + rect.width, rect.y + rect.height))
        raw = crop.tobytes()
        return job_inputs.encode(rect, raw, 1), raw

    def export_selection_mask_png(self, image: PCImage, rect: Rect) -> bytes:
        return self.export_selection_mask(image, rect)[0]

    def mask_png_from_bytes(self, rect: Rect, pixels: bytes) -> bytes:
        return png.encode(rect.width, rect.height, pixels, 1)

    def remove_with_texture(self, image: PCImage, variations: int, seed: int, progress, cancelled, *, smooth_only=False) -> list[PCLayer]:
        """Synthesize from surrounding pixels in scratch documents, then stage the masked results.
        With ``smooth_only``, only where the surroundings are smooth enough to interpolate (a studio
        backdrop, a wall, a clear sky): elsewhere nothing is staged and the list is empty."""
        visible, selection = self._snapshot(image)
        bounds = selection.getbbox() if selection is not None else None
        if bounds is None:
            raise BridgeError("Select the object and its shadow before pressing Remove.")
        if selection.getextrema()[0] > 0:
            raise BridgeError("Leave some background outside the selection so Roodini can sample it.")
        left, top, right, bottom = bounds
        target = Rect(left, top, right - left, bottom - top)
        context = plan_native_removal(target, Rect(0, 0, *visible.size)).context
        box = (context.x, context.y, context.right, context.bottom)
        source = visible.crop(box)
        alpha = self.removal_border(image, selection.crop(box), box[:2])
        results = self._sample_texture(
            image, source, alpha, variations, seed, progress, cancelled, smooth_only=smooth_only, follow_surroundings=True
        )
        if not results:
            return []
        results = distinct_repairs(results, source, alpha)
        return self.insert_results(image, results, context, "Object Removal", 0, None, mask_pixels=alpha.tobytes())

    def removal_guide(self, image, size, rgba, mask, seed, progress, cancelled, *, sample_detail=False) -> bytes:
        """Make a clean plate from the exact source crop and mask captured for this AI job."""
        source = Image.frombytes("RGBA", size, rgba)
        alpha = Image.frombytes("L", size, mask)
        data = self._sample_texture(image, source, alpha, 1, seed, progress, cancelled, sample_detail=sample_detail)[0]
        # Texture synthesis also clears its narrow donor guard. The model should
        # see the original scene everywhere outside the actual removal layer.
        with Image.open(_io.BytesIO(data)) as repair:
            guide = Image.composite(
                repair.convert("RGB"), source.convert("RGB"), alpha.point(lambda v: 255 if v else 0)
            )
        buffer = _io.BytesIO()
        guide.save(buffer, format="PNG", compress_level=1)
        return buffer.getvalue()

    def removal_locator(self, size, rgba: bytes, mask: bytes, selection: bytes | None = None) -> bytes:
        """The guide an instruction editor (Qwen) gets for a removal: the place ``mask`` (the prepared removal mask)
        clears filled from its surroundings and outlined in red (``qwen_guide``; it asks with ``qwen_guide.PROMPT``).
        ``selection`` is the selection before it was prepared."""
        return qwen_guide.guide(size, rgba, mask, selection)

    render_removal_views = staticmethod(render_views)

    @staticmethod
    def distinct_removal_images(images, size, rgba, mask):
        return distinct_repairs(
            images, Image.frombytes("RGBA", size, rgba), Image.frombytes("L", size, mask) if mask is not None else None
        )

    def prepare_removal_mask(self, size, pixels: bytes, image: PCImage | None = None, origin=(0, 0), own=None) -> bytes:
        """What a removal repaints and shows: ``pixels``, the selection in the crop of ``size`` at ``origin`` of
        ``image``, with its border (``reach``). ``own``: the border the person has set on the Generation card, as
        (px it grows, px it fades), which then counts instead."""
        selection = Image.frombytes("L", size, pixels)
        if own:
            kept = getattr(image, "_snapshot", None)
            pixel = unit(kept[1].size) if isinstance(kept, tuple) and len(kept) == 3 else 1.0
            return left_out.sparing(reach.set_by_hand(selection, *own), PhotoCraftBridge._stays(image, size, origin), selection, pixel).tobytes()
        return self.removal_border(image, selection, origin).tobytes()

    @staticmethod
    def _stays(image: PCImage | None, size, origin) -> Image.Image | None:
        """What a removal leaves alone in the crop of ``size`` at ``origin`` (``PCImage.stays``)."""
        stays = getattr(image, "stays", None)
        return stays.crop((*origin, origin[0] + size[0], origin[1] + size[1])) if isinstance(stays, Image.Image) else None

    def prepare_edit_mask(self, size, pixels: bytes, image: PCImage | None = None, origin=(0, 0), own=None) -> bytes:
        """What an edit by a starter model repaints and shows. The picture around something (everything but the dog, a
        sky) never grows into what was left out: that is what must stay, and the paws of a dog are so narrow that a
        border from both sides ate them. Drawn across the photo it fades on the inside, and along an outline it keeps the
        soft edge it has (``reach.follows``). Any other selection gets a removal's border, because the old thing's
        outline must go too."""
        kept = getattr(image, "_snapshot", None)
        whole = kept[2] if isinstance(kept, tuple) and len(kept) == 3 else None
        if whole is None or not edit_plan.around_something(getattr(image, "widened", None) or whole):
            return self.prepare_removal_mask(size, pixels, image, origin, own)
        if isinstance(getattr(image, "exact", None), Image.Image) or reach.follows(kept[1], whole):
            return pixels
        width = own[1] * 2 / 3 / unit(whole.size) if own else reach.DRAWN
        return reach.inward(Image.frombytes("L", size, pixels), width, unit(whole.size)).tobytes()

    @staticmethod
    def removal_border(image: PCImage | None, selection: Image.Image, origin=(0, 0)) -> Image.Image:
        """``selection``, a crop of the job's at ``origin``, with its border: narrow where the job knows an exact
        outline (``PCImage.exact``), and none where something stays as it is (``PCImage.stays``)."""
        kept = getattr(image, "_snapshot", None)
        whole = kept[1].size if isinstance(kept, tuple) and len(kept) == 3 else selection.size
        box = (origin[0], origin[1], origin[0] + selection.width, origin[1] + selection.height)
        border = removal_mask(selection, part_of(getattr(image, "exact", None), whole, box), unit(whole))
        return left_out.sparing(border, PhotoCraftBridge._stays(image, selection.size, origin), selection, unit(whole))

    def blend_removal_results(self, clean_plate: bytes, mask: bytes, proposals: list[bytes], *, h3=False) -> list[bytes]:
        with Image.open(_io.BytesIO(clean_plate)) as image:
            plate = image.convert("RGB")
        selection = Image.frombytes("L", plate.size, mask)
        results = []
        for index, data in enumerate(proposals, 1):
            with Image.open(_io.BytesIO(data)) as proposal:
                if h3:
                    matched, fallback = match_h3_lighting(plate, proposal, selection), False
                else:
                    matched, fallback = blend_reconstruction(plate, proposal, selection)
            if fallback:
                self.notify(
                    f"Variation {index} uses the local repair because the AI reconstruction differed sharply from the sampled background."
                )
            buffer = _io.BytesIO()
            matched.save(buffer, format="PNG", compress_level=1)
            results.append(buffer.getvalue())
        return results

    def _sample_texture(self, image, source, alpha, variations, seed, progress, cancelled, *, sample_detail=False,
                        smooth_only=False, follow_surroundings=False) -> list[bytes]:
        # Every selected pixel is excluded from the donor pool. Apply the artist's
        # soft edge only once, on the result layer in the original document.
        support = grow_support(alpha, 2)
        if not ImageChops.subtract(source.getchannel("A"), support).getbbox():
            raise BridgeError(
                "No visible background surrounds this selection. To erase to transparency, clear the selection on the object's layer."
            )
        smooth_results = []
        # Local's own repair interpolates first in the direction the surroundings are layered (a
        # studio sweep along its rows, a side-lit wall along its columns); see smooth_directions.
        # The clean plate made for an AI method keeps the fixed order.
        directions = smooth_directions(source, alpha) if follow_surroundings else SMOOTH_DIRECTIONS
        for index, horizontal in enumerate(SMOOTH_DIRECTIONS[:variations]):

            def report(fraction, message, i=index):
                progress((i + fraction) / variations, f"Repair {i + 1}/{variations}: {message}")

            smooth = structured_background(source, alpha, report, cancelled, horizontal=horizontal)
            if smooth is None:
                along = directions[index] if index < len(directions) else horizontal
                smooth = smooth_background(source, alpha, report, cancelled, horizontal=along)
            if smooth is None:
                break  # This scene needs sampled texture.
            if sample_detail:
                # Continue fine surface grain separately from the interpolated lighting.
                # The scratch image contains only detail from the cleared background.
                plate = Image.composite(smooth, source.convert("RGB"), alpha.point(lambda v: 255 if v else 0))
                detail = ImageChops.subtract(plate, plate.filter(ImageFilter.GaussianBlur(8)), offset=128)
                detail.putalpha(source.getchannel("A"))
                sample = self._sample_patches(image, detail, support, 1, seed, progress, cancelled)[0]
                with Image.open(_io.BytesIO(sample)) as grain:
                    textured = ImageChops.add(smooth, grain.convert("RGB"), offset=-128)
                smooth = Image.blend(smooth, textured, 0.5)
            buffer = _io.BytesIO()
            smooth.save(buffer, format="PNG", compress_level=1)
            smooth_results.append(buffer.getvalue())
        if smooth_results or smooth_only:
            return smooth_results
        return self._sample_patches(image, source, support, variations, seed, progress, cancelled)

    def _sample_patches(self, image, source, support, variations, seed, progress, cancelled) -> list[bytes]:
        donors = texture_donors(source, support)
        guide = Image.new("RGBA", source.size, "white")
        guide.putalpha(support)
        first_seed = secrets.randbits(32) if seed < 0 else seed
        results = []
        self.gone_to(image)  # from now on
        # Opened as masks and a layer, so they share those kinds' few fixed names (_write) and Recent Files entries.
        mask_doc, mask_layer = self._open(guide, "mask")
        donor_doc = None
        progress_label = "Sampling nearby texture"
        try:
            if donors is not None:
                guide.putalpha(donors)
                donor_doc, donor_layer = self._open(guide, "mask")
                progress_label = "Sampling matching background texture"
            for index in range(variations):
                if cancelled():
                    raise GenerationCancelled("Object removal cancelled.")
                progress(index / variations, f"{progress_label} ({index + 1}/{variations})...")
                scratch, layer = self._open(source, "layer")
                rel = ""
                try:
                    options = {"sampling": "auto"}
                    if donor_doc is not None:
                        self.run_in(
                            scratch, "select.loadSelection", channel="transparency", layer=donor_layer, document=donor_doc
                        )
                        self.run_in(scratch, "select.saveSelection", name=brand.SAMPLES_CHANNEL, document=scratch)
                        options = {"sampling": "custom", "channel": brand.SAMPLES_CHANNEL}
                    self.run_in(scratch, "select.loadSelection", channel="transparency", layer=mask_layer, document=mask_doc)
                    self.run_in(
                        scratch,
                        "edit.contentAwareFill",
                        layer=layer,
                        output="current",
                        seed=(first_seed + index) % (1 << 64),
                        **options,
                    )
                    rel = self._saved(scratch, "removal result")
                    results.append((self.exchange / rel).read_bytes())
                finally:
                    if rel:
                        self._forget(rel)
                    self._close(scratch)
        finally:
            try:
                self._home(image)
            finally:
                if donor_doc is not None:
                    self._close(donor_doc)
                self._close(mask_doc)
        return results

    # writing ------------------------------------------------------------------------

    def insert_results(
        self,
        image: PCImage,
        images: list[bytes],
        origin: Rect,
        base_name: str,
        feather: float,
        temp_dir: Path | None,
        use_selection_mask: bool = True,
        group_variations: bool = True,
        mask_pixels: bytes | None = None,
        grow: int = 0,
        scale_to_origin: bool = False,
    ) -> list[PCLayer]:
        """Generated PNGs as layers at ``origin`` with a mask (see ``gimp_io.insert_results``).
        Several variations go into a group; only the first is visible. They reach the document
        at the end of the job (``commit``)."""
        transfer = getattr(self, "on_transfer", None)
        if transfer:
            transfer("Preparing layers for PhotoCraft…")
        self.commit(image)  # an earlier round's results come first
        layers: list[PCLayer] = []
        for index, data in enumerate(images):
            name = base_name if len(images) == 1 else f"{base_name} ({index + 1})"
            with Image.open(_io.BytesIO(data)) as im:
                rgba = im.convert("RGBA")
            if scale_to_origin and rgba.size != (origin.width, origin.height):
                rgba = _fitted(rgba, (origin.width, origin.height))
            kind = "" if not use_selection_mask else ("pixels" if mask_pixels is not None else "selection")
            layers.append(
                PCLayer(
                    None,
                    name,
                    origin,
                    rgba.tobytes(),
                    None,
                    index == 0,
                    kind,
                    grow,
                    feather,
                    mask_pixels,
                    image.selection,
                )
            )
        image.pending = layers
        image.pending_group = base_name if group_variations and len(images) > 1 else ""
        image.layers.extend(layers)
        if getattr(image, "look", None) is not None:
            image.look.take(self, layers)
        return layers

    @staticmethod
    def drawn_at(layers: list, share: float) -> None:
        """What App.generative_fill tells an editor that shows it: the share of the picture's resolution ``layers``
        were drawn at (``PCLayer.drawn``). Anything that is not one of Roodini's layers is left alone."""
        for layer in layers:
            if isinstance(layer, PCLayer):
                layer.drawn = float(share)

    @staticmethod
    def see_through(layers: list, parts: list[bytes]) -> None:
        """What App.generative_fill tells an editor that wants to know: ``parts``, a small picture for each of ``layers``,
        white where the photo shows instead of what the model drew (``PCLayer.see_through``)."""
        for layer, data in zip(layers, parts, strict=True):
            if not isinstance(layer, PCLayer):
                continue
            with Image.open(_io.BytesIO(data)) as im:
                part = im.convert("L")
            shown = Image.new("L", part.size, 255)
            if layer.mask_kind == "pixels" and layer.mask is not None:
                shown = Image.frombuffer("L", (layer.origin.width, layer.origin.height), layer.mask, "raw", "L", 0, 1)
                shown = shown.resize(part.size, Image.Resampling.BOX)
            counts = part.histogram(shown)
            layer.see_through = sum(level * n for level, n in enumerate(counts)) / 255 / max(1, sum(counts))

    def layer_rgba(self, layer: PCLayer) -> bytes:
        return layer.rgba

    def set_layer_rgba(self, layer: PCLayer, data: bytes) -> None:
        """Replace a layer's pixels: here while it is pending; in the document, a copy with the
        new pixels, its mask, name and visibility goes above it and the old one is deleted."""
        layer.rgba = data
        if layer.id is None:
            return
        image = self._image_of(layer)
        place = getattr(image, "place", None)
        scratch, _ids, top = self._build(image, [layer], "")
        try:
            joins = layer_scope.joins_clip(self._tree(image), layer.id)
            self.run_in(image, "layer.select", layer=layer.id)
            copied = self._copy_in(image, scratch, top)
        finally:
            self._put_away(image, scratch)
        if place is not None and place.clip and not joins and layer.group is None:
            self._clip(image, copied, place)
        self.run_in(image, "layer.delete", layer=layer.id)
        image.steps += 2  # the copy and the deletion
        if place is not None and place.anchor == layer.id:
            place.anchor = copied
        layer.id = copied
        image.anchors.add(copied)
        self.run_in(image, "layer.select", layer=copied)

    def _mask_image(self, image: PCImage, layer: PCLayer, size: tuple[int, int]) -> Image.Image | None:
        """The canvas-sized 8-bit mask ``layer`` gets before PhotoCraft grows or feathers it."""
        if layer.mask_kind == "pixels" and layer.mask is not None:
            mask = Image.frombytes("L", (layer.origin.width, layer.origin.height), layer.mask)
            if layer.feather > 0:
                # Feathered here, not by PhotoCraft: a Gaussian blur that clamps at the canvas
                # edges keeps the generated area fully opaque (the canvas an expand extended is
                # filled with the background colour, which a soft edge would let through).
                mask = mask.filter(ImageFilter.GaussianBlur(float(layer.feather) / 2))
            full = Image.new("L", size, 0)
            full.paste(mask, (layer.origin.x, layer.origin.y))
            return full
        if layer.mask_kind == "selection":
            selection = layer.selection if layer.selection is not None else image.selection
            if selection is not None and len(selection) == size[0] * size[1]:
                return Image.frombytes("L", size, selection)
            return Image.new("L", size, 255)
        return None

    def _build(self, image: PCImage, layers: list[PCLayer], group_name: str) -> tuple[int, list[int], int]:
        """Build ``layers`` (top first) with masks, names and visibility in a scratch document
        the size of the canvas; (its index, the layer ids there, the id to copy)."""
        d = image._inspect()
        size = (int(d["width"]), int(d["height"]))
        scratch, ids = None, []
        try:
            for layer in reversed(layers):  # each copy lands above the last, so bottom first
                full = Image.new("RGBA", size, (0, 0, 0, 0))
                full.paste(
                    Image.frombytes("RGBA", (layer.origin.width, layer.origin.height), layer.rgba),
                    (layer.origin.x, layer.origin.y),
                )
                # These pixels use the exported document's RGB coordinates. A
                # differently tagged scratch document triggers a second color
                # conversion in PhotoCraft's layer.copyToDocument.
                if image.rgb_profile:
                    full.info["icc_profile"] = image.rgb_profile
                index, layer_id = self._open(full, "layer")
                if scratch is None:
                    scratch = index
                    ids.insert(0, layer_id)
                else:
                    try:
                        copied = self._told("layer.copyToDocument", document=scratch, source=index, layers=[layer_id])
                    finally:
                        self._close(index)  # also when the copy was refused: no layer tab is left open
                    ids.insert(0, int((copied or {}).get("layers", [0])[0]))
            assert scratch is not None
            masks: dict[tuple, list[int]] = {}
            for layer, layer_id in zip(layers, ids, strict=True):
                key = (layer.mask_kind, layer.grow, layer.feather, id(layer.mask))
                if layer.mask_kind:
                    masks.setdefault(key, []).append(layer_id)
            for (kind, grow, feather, _), targets in masks.items():
                sample = next(layer for layer, i in zip(layers, ids, strict=True) if i == targets[0])
                mask = self._mask_image(image, sample, size)
                if mask is None:
                    continue
                rgba = Image.new("RGBA", size, (255, 255, 255, 0))
                rgba.putalpha(mask)
                mask_doc, mask_layer = self._open(rgba, "mask")
                try:
                    for layer_id in targets:  # adding a mask uses the selection up, so load it for each
                        self._add_mask(scratch, layer_id, kind, grow, feather, mask_doc, mask_layer)
                finally:
                    self._close(mask_doc)
            for layer, layer_id in zip(layers, ids, strict=True):
                self.run_in(scratch, "layer.setProps", layer=layer_id, name=layer.name, visible=layer.visible)
            top = ids[0]
            if group_name:
                top = int((self.run_in(scratch, "layer.new.group", name=group_name) or {}).get("layer"))
                for layer_id in reversed(ids):  # "into" puts it at the top of the group
                    self.run_in(scratch, "layer.moveTo", layer=layer_id, target=top, position="into")
            return scratch, ids, top
        except BaseException:
            if scratch is not None:
                self._put_away(image, scratch)
            raise

    def _add_mask(
        self, scratch: int, layer_id: int, kind: str, grow: int, feather: float, mask_doc: int, mask_layer: int
    ) -> None:
        """Give ``layer_id`` (in the scratch document) the mask held by ``mask_layer``'s pixels.

        The mask travels through the scratch document's selection for a moment, because
        PhotoCraft adds a mask from a selection. The mask itself comes from the job's stored
        selection or mask, never the user's. A click in PhotoCraft at that moment (a deselect,
        say) can clear that selection under us ("no selection"), so the whole sequence is
        loaded again and tried a few times before giving up."""
        for attempt in range(MASK_ATTEMPTS):
            try:
                self.run_in(scratch, "select.loadSelection", channel="transparency", layer=mask_layer, document=mask_doc)
                if kind == "selection":
                    if grow > 0:
                        self.run_in(scratch, "select.modify.expand", radius=int(grow), applyAtCanvasBounds=False)
                    if feather > 0:
                        self.run_in(scratch, "select.modify.feather", radius=float(feather), applyAtCanvasBounds=False)
                self.run_in(scratch, "layer.layerMask.revealSelection", layer=layer_id)
                return
            except ControlError:
                if attempt == MASK_ATTEMPTS - 1:
                    raise
                time.sleep(0.2)

    def _copy_in(self, image: PCImage, scratch: int, layer_id: int) -> int:
        """Copy ``layer_id`` from the scratch document into ``image``, above its active layer:
        one step in the document's history. The copy's id."""
        copied = self._told("layer.copyToDocument", document=image, source=scratch, layers=[layer_id])
        ids = (copied or {}).get("layers") or []
        if not ids:
            raise BridgeError("PhotoCraft did not report the copied layer")
        return int(ids[0])

    def _told(self, name: str, /, **tabs):
        """An engine command that names its tabs, whatever is in front: each by the number it has in the same moment."""

        def params(view: dict) -> dict:
            given = {key: self._number(value, view) if isinstance(value, (Tab, PCImage)) else value for key, value in tabs.items()}
            return {"command": name, "params": given}

        return self._in(None, RUN, params)

    def commit(self, image: PCImage) -> None:
        """Put the pending results into the document in one step, on top of the stack."""
        landed = getattr(image, "landed", None)
        if landed is not None:  # copied by an earlier try that was refused after the copy: only the ids are left
            self._take_ids(image, *landed)
            image.landed = None
            return
        layers, group_name = image.pending, image.pending_group
        if not layers:
            return
        # The results stay pending until they are in the document, so a failure before that can be
        # tried again and never loses them. Once copied they are pending no more, so another try
        # (``finish``) never copies them a second time; only reading them back is tried once more.
        self.confirm(image)  # never into another picture that came into its tab (PictureGone)
        scratch, _ids, top = self._build(image, layers, group_name)
        copied = None
        try:
            copied = self._copy_in_place(image, scratch, top)
            image.pending, image.pending_group, image._snapshot = [], "", None
            image.steps += 1  # the copy is one History state
            image.landed = (layers, group_name, copied)
        finally:
            self._put_away(image, scratch)
        try:
            self._take_ids(image, layers, group_name, copied)
        except ControlError as err:  # a click or a lost reply just after the copy
            if self.modal(err):
                raise  # a dialog: the service waits for it and tries again, which only takes the ids
            self._take_ids(image, layers, group_name, copied)
        image.landed = None

    def _copy_on_top(self, image: PCImage, scratch: int, top: int) -> int:
        rows = self._flat_layers(image)
        self._note_choice(image, rows)
        top_layer = self._top_layer(image, rows)
        reopen = None
        try:
            if top_layer is not None:
                reopen = self._shut(image, rows, top_layer)
                image.picked = top_layer, image.pending
                self.run_in(image, "layer.select", layer=top_layer)  # not a history step
            return self._copy_in(image, scratch, top)
        finally:
            if reopen is not None:
                try:
                    self.run_in(image, "layer.setExpanded", layer=reopen, expanded=True)
                except (BridgeError, ControlError):
                    pass  # it stays closed, with the result above it

    def _copy_in_place(self, image: PCImage, scratch: int, top: int) -> int:
        """Copy ``top`` into ``image`` where its job works: on top of the stack in "Whole picture" (``place`` None,
        ``_copy_on_top`` exactly as before), else directly above the chosen layer (``LayerPlace``) and the results of
        Roodini's on it, which count as part of it. PhotoCraft puts a copy directly above the active layer, in its
        folder, and clips it when the layer above that is clipped; above the topmost layer of a clip it is clipped
        afterwards. Anything unexpected is said in a notice and the result is never lost: a chosen layer that is gone,
        or a copy PhotoCraft refuses there, puts the result on top of all layers."""
        place = getattr(image, "place", None)
        if place is None:
            return self._copy_on_top(image, scratch, top)
        rows = self._flat_layers(image)
        self._note_choice(image, rows)
        ids = {row.get("id") for row in rows}
        target = place.target if place.target in ids else self._refind(rows, place)
        if target is None:
            self.notify(layer_scope.MOVED_TO_TOP.format(name=place.name))
            place.anchor = None
            return self._copy_on_top(image, scratch, top)
        place.target = target
        # As the layers lie now: the artist may have moved an earlier result, or clipped a layer to it, during the job.
        tree = self._tree(image)
        scope = layer_scope.resolve(tree, target, self.result_groups(image.name))
        if scope is not None:
            place.below, place.clip, place.base = scope.below, scope.clip, scope.base
        # The set's earlier result, when it is still there, so the next one lands above it.
        anchor = next((i for i in (place.anchor, place.below) if i in ids), target)
        joins = layer_scope.joins_clip(tree, anchor)
        reopen = self._shut(image, rows, anchor, nested=True) if self._folder(rows, anchor) is not None else None
        try:
            image.picked = anchor, image.pending
            self.run_in(image, "layer.select", layer=anchor)  # not a history step
            copied = self._copy_in(image, scratch, top)
        except ControlError as err:
            if self.modal(err) or len(self._flat_layers(image)) != len(rows):
                raise  # a dialog (the service waits and tries again), or a copy that may have gone in
            self.notify(layer_scope.NOT_ABOVE_TOP.format(name=place.name))
            place.anchor = None
            return self._copy_on_top(image, scratch, top)
        finally:
            if reopen is not None:
                try:
                    self.run_in(image, "layer.setExpanded", layer=reopen, expanded=True)
                except (BridgeError, ControlError):
                    pass  # it stays closed, with the result above it
        place.anchor = copied
        if place.clip and not joins:
            self._clip(image, copied, place)
        try:
            after = self._flat_layers(image)
        except (BridgeError, ControlError):
            return copied  # the result is in; only the check is skipped
        if not self._directly_above(after, copied, anchor):
            self.notify(layer_scope.NOT_DIRECTLY_ABOVE.format(name=place.name))
        return copied

    def _clip(self, image: PCImage, layer: int, place: LayerPlace) -> None:
        """Clip ``layer`` to the clip base under it, as a layer added there in PhotoCraft is: one History state more
        (``PCImage.steps``; the job's steps are made one). A host that refuses leaves it unclipped and says so."""
        try:
            self.run_in(image, "layer.createClippingMask", layer=layer)
        except ControlError as err:
            if self.modal(err):
                self.notify(layer_scope.NOT_CLIPPED.format(base=place.base or place.name))
                return
            try:  # a host whose command takes no layer: the selected one
                self.run_in(image, "layer.select", layer=layer)
                self.run_in(image, "layer.createClippingMask")
            except ControlError:
                self.notify(layer_scope.NOT_CLIPPED.format(base=place.base or place.name))
                return
        image.steps += 1

    @staticmethod
    def _refind(rows: list[dict], place: LayerPlace) -> int | None:
        """The chosen layer when its id is gone: the one layer of its name in the same folders, else None."""
        by_id = {row.get("id"): row for row in rows}

        def path(row):
            names, seen, parent = [], set(), row.get("parent")
            while parent is not None and parent in by_id and parent not in seen:
                seen.add(parent)
                names.insert(0, str(by_id[parent].get("name") or ""))
                parent = by_id[parent].get("parent")
            return tuple(names)

        found = [row for row in rows if layer_scope.short(row.get("name")) == place.name
                 and path(row) == tuple(place.path) and type(row.get("id")) is int]
        return int(found[0]["id"]) if len(found) == 1 else None

    @staticmethod
    def _directly_above(rows: list[dict], copied: int, below: int | None) -> bool:
        """Whether ``copied`` is the item directly above ``below`` in flat ``layer.list`` rows (top first): the same
        folder, and ``below`` the next item in it after the copy (and what the copy holds)."""
        row = next((r for r in rows if r.get("id") == copied), None)
        if row is None or below is None:
            return False
        siblings = [r.get("id") for r in rows if r.get("parent") == row.get("parent")]
        k = siblings.index(copied)
        return k + 1 < len(siblings) and siblings[k + 1] == below

    def _shut(self, image: PCImage, rows: list[dict], layer: int, nested: bool = False) -> int | None:
        """Close ``layer``, the top of the stack, when it is a folder that may be open. A copy goes first inside the
        active layer when that is an open folder, under the folder's eye, opacity and mask, so a hidden folder hides
        the result; a closed folder takes the copy above it. Opening and closing a folder is view state, not a history
        step, and a host without the command changes nothing. ``layer`` when it was open, to be opened again."""
        folder = self._folder(rows, layer)
        if folder is None:
            return None
        # Open or closed: in the list on newer hosts, else in document.inspect, else not known.
        expanded = folder["expanded"] if "expanded" in folder else self._expanded(image, layer, nested)
        if expanded is False:
            return None
        try:
            self.run_in(image, "layer.setExpanded", layer=layer, expanded=False)
        except ControlError:
            return None
        return layer if expanded is True else None

    def _expanded(self, image: PCImage, layer: int, nested: bool = False) -> bool | None:
        """Whether ``layer``, a folder at the top level of ``image`` (with ``nested``, at any depth), is
        open as ``document.inspect`` reports it; None when that is not known."""
        try:
            tree = (image._inspect() or {}).get("layers") or []
        except ControlError:
            return None
        rows = flat_tree(tree) if nested else tree
        value = next((row.get("expanded") for row in rows if row.get("id") == layer), None)
        return value if isinstance(value, bool) else None

    def _take_ids(self, image: PCImage, layers: list[PCLayer], group_name: str, copied: int) -> None:
        """Note the ids the copied ``layers`` have in the document; the first is selected."""
        if group_name:
            rows = [row for row in self._flat_layers(image) if row.get("parent") == copied]
            if len(rows) != len(layers):
                raise BridgeError("the copied group does not hold the variations")
            for layer, row in zip(layers, rows, strict=True):
                layer.id, layer.group, layer.parent = int(row["id"]), copied, copied
            made = self.__dict__.setdefault("_made_groups", {})
            made.setdefault(image.name, set()).add(copied)  # a layer chosen inside it counts as the folder
        else:
            layers[0].id = copied
            if getattr(image, "place", None) is not None:  # it may have gone into the chosen layer's folder
                row = next((r for r in self._flat_layers(image) if r.get("id") == copied), None)
                layers[0].parent = row.get("parent") if row is not None else None
        image.anchors.update(layer.id for layer in layers if layer.id is not None)
        self._remember_target(image, layers)
        visible = next((layer for layer in layers if layer.visible), None)
        if visible is not None:
            self.run_in(image, "layer.select", layer=visible.id)

    def _top_layer(self, image: PCImage, rows: list[dict] | None = None) -> int | None:
        """The topmost layer outside any group, so a result lands on top of the stack (``rows``: ``layer.list`` rows
        already read for ``image``)."""
        for row in self._flat_layers(image) if rows is None else rows:
            if not row.get("depth"):
                return int(row["id"]) if row.get("id") is not None else None
        return None

    @staticmethod
    def _folder(rows: list[dict], layer: int) -> dict | None:
        """``layer``'s row in flat ``layer.list`` rows when it is a folder (by its kind or, in a reply without kinds,
        by the rows inside it), else None. An artboard is left alone."""
        row = next((r for r in rows if r.get("id") == layer), None)
        if row is None or row.get("artboard"):
            return None
        kind = str(row.get("kind") or "").lower()
        return row if "group" in kind or (not kind and any(r.get("parent") == layer for r in rows)) else None

    def _remember_target(self, image: PCImage, layers: list[PCLayer]) -> None:
        """Keep just the document address and colour space, with no layers or canvas."""
        if layers:
            target = PCImage(self, image.name, image.index, shift=image.shift, rgb_profile=image.rgb_profile,
                             path=image.path, anchors=set(image.anchors), place=getattr(image, "place", None))
            for layer in layers:
                layer._target = target

    def _image_of(self, layer: PCLayer) -> PCImage:
        for image in self._known_images:
            if layer in image.layers:
                return image
        if layer._target is not None and layer._target.bridge is self:
            return layer._target
        raise BridgeError("layer of an unknown document")

    def track(self, image: PCImage) -> PCImage:
        """Remember ``image`` so its layers can be found again (``set_layer_rgba``), the layers it holds now, which tell
        it from any other picture (``_find``), and the one the artist has chosen (``PCImage.home``): for + More, which
        starts on one of the first run's results, that run's. A failed read leaves it found by its tab, as before."""
        earlier = set(image.excluded_layers)
        first = next((known for known in self._known_images if known is not image
                      and any(layer.id in earlier for layer in known.layers)), None) if earlier else None
        self._known_images.add(image)
        if not image.anchors and image.index is not None:
            try:
                doc = self.client.run("document.inspect", document=int(image.index))
            except ControlError:
                doc = None
            if isinstance(doc, dict) and doc.get("name") == image.name:
                image.anchors.update(layer_ids(doc.get("layers")))
                if type(doc.get("activeLayer")) is int:
                    image.home = doc["activeLayer"]
        if first is not None:
            image.home = first.home
        return image

    # the artist's chosen layer -------------------------------------------------------------------------------------

    @staticmethod
    def _note_choice(image: PCImage, rows: Iterable[dict], active: object = None,
                     results: Sequence[PCLayer] = ()) -> bool:
        """Remember the chosen layer as the artist's own (``PCImage.home``) before Roodini chooses one itself. ``rows``:
        the picture's layers, flat; ``active``: the chosen one, by default the row that says so. It is not the artist's
        when it is a result of this job or batch (``results``), a folder that holds nothing else, or the layer Roodini
        chose for a copy PhotoCraft refused. Whether it is."""
        rows = list(rows)
        if active is None:
            active = next((row.get("id") for row in rows if row.get("active") is True), None)
        picked, waiting = getattr(image, "picked", None) or (None, None)
        if type(active) is not int or (active == picked and waiting is image.pending):
            return False
        own = {layer.id for layer in (*image.layers, *results)} | set(getattr(image, "excluded_layers", ()))
        inside: dict[object, set] = {}
        for row in rows:
            inside.setdefault(row.get("parent"), set()).add(row.get("id"))
        own |= {folder for folder, held in inside.items() if folder is not None and held <= own}
        if active in own:
            return False
        image.home = active
        return True

    def note_choice(self, image: PCImage, results: Sequence[PCLayer]) -> bool:
        """Before a Keep or Discard: whether the artist chose a layer of their own while ``results`` waited. That one
        stays chosen (``choose_again``). Read without bringing the picture forward. Never raises."""
        try:
            doc = self.client.run("document.inspect", document=int(self._find(image)["index"]))
            return self._note_choice(image, flat_tree(doc.get("layers")), doc.get("activeLayer"), results)
        except Exception:  # noqa: BLE001 - PhotoCraft refused, or an odd reply: a Keep never fails over this
            return False

    def choose_again(self, image: PCImage, results: Sequence[PCLayer]) -> bool:
        """After Keep, Keep all and Discard: the artist's own layer (``PCImage.home``) is the chosen one again, so
        PhotoCraft's Object Selection and its other tools see the photo and not the patch (``layer_scope.again``).
        ``results``: those that stay in the picture. One of them that covers all of it stays chosen, as nothing shows of
        the layers under it, and counts as the photo from then on (``result_groups``). Choosing a layer is no History
        step, and a picture behind another one stays behind it. Whether the artist's layer is chosen now. Never raises:
        the Keep itself worked."""
        try:
            home, place = getattr(image, "home", None), getattr(image, "place", None)
            doc = self.client.run("document.inspect", document=int(self._find(image)["index"])) if home else None
            if not isinstance(doc, dict):
                return False
            size = int(doc["width"]), int(doc["height"])
            rows = {row.get("id"): row for row in flat_tree(doc.get("layers"))}
            covering = {layer.id for layer in results if self._covers(layer, rows, size)}
            if covering:
                self.__dict__.setdefault("_made_groups", {}).setdefault(image.name, set()).update(covering)
                return False
            choice = layer_scope.again(
                doc.get("layers"), home, any(layer.id in rows for layer in results), size,
                self.result_groups(image.name), left_out=place is not None and bool(place.hide))
            if choice is None:
                return False
            if doc.get("activeLayer") != choice:
                front = self.behind(image)
                self.run_in(image, "layer.select", layer=choice)
                self.put_back(front)
        except Exception:  # noqa: BLE001 - PhotoCraft refused, or an odd reply: the choice stays as it is
            return False
        return True

    @staticmethod
    def _covers(layer: PCLayer, rows: dict, size: tuple[int, int]) -> bool:
        """Whether nothing of the picture shows under the result ``layer``: it and the folders it is in are switched on
        (``rows``: the picture's layers by id), and its pixels and its mask are solid over the whole canvas."""
        row, passed = rows.get(layer.id), set()
        if row is None:
            return False
        while row is not None and row.get("id") not in passed:
            if row.get("visible") is False:
                return False
            passed.add(row.get("id"))
            row = rows.get(row.get("parent"))
        spot = layer.origin
        if spot.x > 0 or spot.y > 0 or spot.right < size[0] or spot.bottom < size[1]:
            return False
        mask = {"pixels": layer.mask, "selection": layer.selection}.get(layer.mask_kind)
        if mask is not None and Image.frombuffer("L", (len(mask), 1), mask, "raw", "L", 0, 1).getextrema()[0] < 255:
            return False
        picture = Image.frombuffer("RGBA", (spot.width, spot.height), layer.rgba, "raw", "RGBA", 0, 1)
        return picture.getchannel("A").getextrema()[0] == 255

    def _flat_layers(self, image: PCImage) -> list[dict]:
        return self._layer_rows(image)

    def _layer_rows(self, where: PCImage | Tab | None = None) -> list[dict]:
        """The layers of ``where``, top first; of the picture in front without it."""
        reply = (self.client.run("layer.list", flat=True) if where is None else self.run_in(where, "layer.list", flat=True)) or {}
        return list(reply.get("layers") or [] if isinstance(reply, dict) else reply)

    def _tree(self, image: PCImage) -> object:
        """The layer tree of ``image`` as ``document.inspect`` has it, which also says what is clipped."""
        doc = image._inspect()
        return doc.get("layers") if isinstance(doc, dict) else None

    def reorder_variations(
        self, image: PCImage, layers: list[PCLayer], order: list[int], base_name: str
    ) -> list[PCLayer]:
        """Best first: the first in ``order`` becomes the top, visible, selected layer."""
        if len(layers) < 2 or order == list(range(len(layers))):
            return layers
        ordered = [layers[i] for i in order]
        for position, layer in enumerate(ordered):
            layer.name, layer.visible = f"{base_name} ({position + 1})", position == 0
        if all(layer.id is None for layer in ordered):
            image.pending = [layer for layer in ordered if layer in image.pending] or image.pending
            return ordered
        if getattr(image, "place", None) is not None and any(layer.group is None for layer in ordered):
            # Bring to Front would lift a result above the layers that stay on top of it: keep the order instead.
            raise BridgeError("the results stay where they are, directly above the chosen layer")
        for layer in reversed(ordered):
            if layer.group is not None:
                self.run_in(image, "layer.moveTo", layer=layer.id, target=int(layer.group), position="into")
            else:
                self.run_in(image, "layer.arrange.bringToFront", layer=layer.id)
            image.steps += 1
        for layer in ordered:
            self.run_in(image, "layer.setProps", layer=layer.id, name=layer.name, visible=layer.visible)
            image.steps += 1
        self.run_in(image, "layer.select", layer=ordered[0].id)
        return ordered

    def history(self, image: PCImage) -> list[str]:
        """The document's history (its step labels, oldest first)."""
        return list((image._inspect() or {}).get("history") or [])

    def rewind(self, image: PCImage, state: int) -> None:
        """Take the document back to before history step ``state`` (it and every later step go). Not even an Undo brings them back."""
        all_steps(self.client)
        self.run_in(image, "history.deleteState", state=int(state))
        image._snapshot = None

    def collapse(self, image: PCImage, since: int, name: str) -> None:
        """Make history steps ``since``.. one step named ``name``: a snapshot of the document as
        it is, the steps taken back, and the snapshot selected (PhotoCraft adds that as one
        step). The snapshot itself is deleted afterwards (the document does not change).

        Where PhotoCraft can take single steps out from the middle (``layer_steps.single_steps``), the snapshot is selected first:
        then the picture is never seen without what the steps have made, and its view stays where it is."""
        all_steps(self.client)  # an option that is still to be put back
        snap = (self.run_in(image, "history.newSnapshot", name=name, **{"from": "fullDocument"}) or {})["snapshot"]
        with single_steps(self.client) as single:
            if single:
                many = len(self.history(image)) - int(since)
                self.run_in(image, "history.selectSnapshot", snapshot=snap)
                end = len(self.history(image)) - 1  # a full History has dropped its oldest state for it
                with contextlib.suppress(ControlError):  # refused halfway: a step more in the History, and the picture is right
                    for state in range(end - 1, max(0, end - many - 1), -1):
                        self.run_in(image, "history.deleteState", state=state)
        if single:
            self.run_in(image, "history.deleteSnapshot", snapshot=snap)
            image._snapshot = None
            return
        self.run_in(image, "history.deleteState", state=int(since))
        try:
            self.run_in(image, "history.selectSnapshot", snapshot=snap)
        except ControlError:
            # Once more; if that fails too the snapshot stays in the History panel, so the
            # result can still be brought back by hand.
            self.run_in(image, "history.selectSnapshot", snapshot=snap)
        self.run_in(image, "history.deleteSnapshot", snapshot=snap)
        image._snapshot = None

    def tidy(self, image: PCImage, layers: list[PCLayer], keep: PCLayer | None = None, name: str = "") -> int:
        """Take Roodini's results out of the picture as one History step, whatever was done in it since: every one of
        ``layers`` but ``keep``, and each of Roodini's folders that holds nothing else, go with one layer.delete of the
        selected layers, so one Undo brings them all back. A folder that holds a layer of the artist's stays, and so
        does a switched-off folder the kept result is in. ``keep``
        stays where it is; when its folder goes it is moved out above it first, and its " (N)" is dropped (``name``)
        while it still has Roodini's name. Several steps are made one ("Keep result") only when the History shows
        exactly those steps, so no step of the artist's is folded in. Returns the History states it left."""
        before = self.history(image)
        rows = {row["id"]: row for row in self._flat_layers(image) if type(row.get("id")) is int}
        kept = keep.id if keep is not None and keep.id in rows else None
        doomed = {layer.id for layer in layers if layer.id in rows and layer.id != kept}
        groups = {layer.group for layer in layers if layer.group in rows}
        made, gone = 0, set()
        for group in groups:
            inside = [row["id"] for row in rows.values() if row.get("parent") == group]
            if kept in inside and rows[group].get("visible") is False:
                continue  # the artist switched the folder off: the kept result stays hidden in it
            if all(child in doomed or child == kept for child in inside):
                if kept in inside:
                    self.run_in(image, "layer.moveTo", layer=kept, target=group, position="above")
                    made += 1 + self._clip_as(image, kept, group)
                gone.add(group)

        if kept is not None and name and keep.name != name and rows[kept].get("name") == keep.name:
            self.run_in(image, "layer.setProps", layer=kept, name=name)
            keep.name = name
            made += 1
        # A folder goes selected together with every layer in it: PhotoCraft deletes a folder alone only after asking
        # (its Delete Group dialog), but a folder and all its layers go at once, in one step.
        targets = sorted(doomed - gone) + sorted(gone)
        if targets:
            if self._delete_together(image, targets):
                made += 1
            else:  # one deletion per layer, made one step below
                for layer_id in targets:  # the layers first, so each folder is empty when it goes
                    self.run_in(image, "layer.delete", layer=layer_id)
                made += len(targets)
        if made > 1:
            after = self.history(image)
            dropped = history_added(after, before, made)
            if dropped is not None and len(before) - dropped >= 1:
                self.collapse(image, len(before) - dropped, "Keep result" if keep is not None else "Discard results")
                made = 1
        if kept is not None:
            if keep.group in gone:
                keep.group = None
            self.run_in(image, "layer.select", layer=kept)
        image._snapshot = None
        return made

    def _delete_together(self, image: PCImage, targets: list[int]) -> bool:
        """Select exactly ``targets`` in ``image``, which is no History step, and delete what is selected: one step. That command names no
        layer. So PhotoCraft is asked in the same moment whether these are the selected ones still: a click in the Layers panel, or on
        another tab, may have chosen others. False where nothing was deleted: a PhotoCraft without that selection, or one click after
        the other."""
        for _turn in range(READS):
            try:
                self.run_in(image, "layer.select", layers=targets)
            except ControlError:
                return False
            sent = False

            def decide(view: dict) -> tuple[str, dict] | None:
                nonlocal sent
                chosen = (view.get("document") or {}).get("selectedLayers")
                sent = (self._number(image, view) == (view.get("session") or {}).get("active")
                        and (not isinstance(chosen, list) or sorted(chosen) == sorted(targets)))
                return command("layer.delete") if sent else None

            self._at_once(decide)
            if sent:
                return True
        return False

    def _clip_as(self, image: PCImage, layer: int, folder: int) -> int:
        """``layer`` was moved out of ``folder``, to above it: clip it when the folder is. PhotoCraft does so itself
        between two layers of a clip, but above the topmost it leaves the layer free, and a kept result would show
        outside the layer it was made for. The History steps that took (0 or 1). A refusal is said and stops nothing."""
        tree = self._tree(image)
        clipped = {row.get("id"): row.get("clipped") for row in flat_tree(tree)}
        if clipped.get(folder) is not True or clipped.get(layer) is not False:
            return 0
        try:
            self.run_in(image, "layer.createClippingMask", layer=layer)
        except ControlError:
            self.notify(layer_scope.NOT_CLIPPED.format(base=layer_scope.resolve(tree, folder).base))
            return 0
        return 1

    def keep_one(self, image: PCImage, since: int, layers: list[PCLayer], chosen: PCLayer, name: str) -> None:
        """Keep: the job's result step (history step ``since``) becomes ``chosen`` alone, still
        one step. The kept layer is built first, from the job's stored pixels and selection (the
        live selection does not matter), and only then is the job's step taken back, so a
        failure while building leaves the variations as they were. Should the copy fail after
        that, the variations are put back (one step again) before the error is raised.

        Meanwhile the photo is seen as it was: "for one moment the red balloon came back". So where PhotoCraft can do without
        (``collapse``), the others are taken out beside the chosen one, which stays where it is, and nothing is built."""
        if knows_single(self.client):
            before = self.history(image)
            self.note_choice(image, layers)
            made = self.tidy(image, layers, chosen, name)
            after = self.history(image)
            since = max(1, since - (history_added(after, before, made) or 0))  # a full History lost its oldest
            if len(after) - since > 1:
                with contextlib.suppress(BridgeError, ControlError):  # two steps; the result is kept all the same
                    self.collapse(image, since, name)
            chosen.group, chosen.visible = None, True
            return
        kept = PCLayer(
            None,
            name,
            chosen.origin,
            chosen.rgba,
            None,
            True,
            chosen.mask_kind,
            chosen.grow,
            chosen.feather,
            chosen.mask,
            chosen.selection,
        )
        scratch, _ids, top = self._build(image, [kept], "")
        place = getattr(image, "place", None)
        clipped_before = image.steps
        self.note_choice(image, layers)  # a layer clicked since Keep was pressed: the rewind takes that back
        home = getattr(image, "home", None)
        try:
            self.rewind(image, since)
            if place is not None:
                place.anchor = None  # the rewind took every result back: the kept one goes where the first one went
            try:
                copied = self._copy_in_place(image, scratch, top)
            except BaseException:
                if place is not None:
                    place.anchor = None
                self._restore(image, layers)
                raise
        finally:
            image.home = home  # the rewind chose the layer the job's copy went above, not the artist
            self._put_away(image, scratch)
        if image.steps > clipped_before:  # the copy was clipped as well: still one step for the kept result
            try:
                self.collapse(image, since, name)
            except (BridgeError, ControlError):
                pass  # two steps; the result is kept all the same
        chosen.id, chosen.group, chosen.visible, chosen.name = copied, None, True, name
        self.run_in(image, "layer.select", layer=copied)
        image._snapshot = None

    def _restore(self, image: PCImage, layers: list[PCLayer]) -> None:
        """Put variations that were taken back into the document again (one step)."""
        saved = [(layer.id, layer.group, layer.visible) for layer in layers]
        try:
            for layer in layers:
                layer.id, layer.group = None, None
            group = re.sub(r" \(\d+\)$", "", layers[0].name) if len(layers) > 1 else ""
            image.pending, image.pending_group = list(layers), group
            self.commit(image)
        except BaseException:
            image.pending, image.pending_group = [], ""
            for layer, (layer_id, group_id, visible) in zip(layers, saved, strict=True):
                layer.id, layer.group, layer.visible = layer_id, group_id, visible
            raise

    def show_variation(self, image: PCImage, layers: list[PCLayer], index: int) -> None:
        """The variations picker: only ``layers[index]`` visible, from the eyes as the document has them, so a result
        the artist switched on in PhotoCraft's Layers panel goes off too (no History step: ``layer_steps.keep_out``)."""
        self.commit(image)
        eyes = {row.get("id"): row.get("visible") for row in self._flat_layers(image)}
        keep_out(self.client)
        try:
            for i, layer in enumerate(layers):
                if layer.id is None:
                    continue
                want, eye = i == index, eyes.get(layer.id)
                if (eye if isinstance(eye, bool) else layer.visible) != want:  # a reply without eyes: as Roodini left it
                    self.run_in(image, "layer.setProps", layer=layer.id, visible=want)
                layer.visible = want
        finally:
            let_in(self.client)
        if layers[index].id is not None:
            self.run_in(image, "layer.select", layer=layers[index].id)

    def resize_canvas(self, image: PCImage, new_w: int, new_h: int, off_x: int, off_y: int) -> None:
        """Grow or crop the canvas; ``off_x``/``off_y`` is where the old (0, 0) lands."""
        self.commit(image)
        if not image.steps:  # what the job's own steps will lie on, with all the artist did until now
            image.below = self.history(image)
        self.run_in(image, "image.crop", x=-int(off_x), y=-int(off_y), width=int(new_w), height=int(new_h))
        image.steps += 1
        image.canvas = int(new_w), int(new_h)
        image.shift = (image.shift[0] + int(off_x), image.shift[1] + int(off_y))
        for layer in image.layers:  # an Expand in several rounds: PhotoCraft moved the earlier rounds' layers too
            layer.origin = layer.origin.translate(int(off_x), int(off_y))
        image._snapshot = None
        image.selection = None  # the job's selection was for the old canvas

    def clip_layers_to_canvas(self, image: PCImage) -> None:
        """PhotoCraft's crop already cuts the layers (deleteCroppedPixels)."""

    def new_image_from_pngs(
        self, images: list[bytes], base_name: str, temp_dir: Path | None, size: tuple[int, int] | None = None
    ) -> PCImage:
        """A new document from the first image; further variations become hidden layers. With ``size`` the
        document is that size whatever size the model drew at (Generate's picked size)."""
        transfer = getattr(self, "on_transfer", None)
        if transfer:
            transfer("Preparing images for PhotoCraft…")
        if size is not None:
            images = [self._sized_png(data, size) for data in images]
        with Image.open(_io.BytesIO(images[0])) as im:
            first = im.convert("RGBA")
        # The document takes the file's name: make it the prompt's, not a temporary one, and one no open tab has, so a
        # second try of the same prompt is "... 2.png" (the Recent pictures find their document by its name).
        stem = re.sub(r"[^A-Za-z0-9 ,._-]+", "", base_name).strip()[:60] or "Text to Image"
        with _NAMING:
            rel = self._free_name(stem, NEW_IMAGE_NAMES) or f"{stem} {next(self._names)}.png"
            try:
                first.save(self.exchange / rel, compress_level=1)
                # The new document itself is the commit. A cancel during resizing
                # must still prevent the open and clean up its temporary PNG.
                if self.before_open is not None:
                    self.before_open()
                if transfer:
                    transfer("Opening in PhotoCraft…", 1, len(images))
                opened = self.client.call("app.open", path=self._open_path(rel)) or {}
            finally:
                self._forget(rel)
            index = self._opened(opened, rel)  # its own tab, also when a click took the artist to theirs
        image = self.track(PCImage(self, str(opened.get("name") or rel), index))
        base = (self.client.run("document.inspect", document=index) or {}).get("activeLayer")
        layer_ids = [base]
        base_name = self.__dict__.get("sign", str)(base_name)  # the tab is called after the words alone
        first_name = base_name if len(images) == 1 else f"{base_name} (1)"
        if base is not None:
            self.run_in(image, "layer.setProps", layer=base, name=first_name)
        # The pictures as layers of the new picture, with their pixels, for Generate's results card (round 3 #26).
        made = [PCLayer(base, first_name, Rect(0, 0, first.width, first.height), first.tobytes())]
        for number, data in enumerate(images[1:], start=2):
            if transfer:
                transfer("Adding layers to PhotoCraft…", number, len(images))
            with Image.open(_io.BytesIO(data)) as im:
                rgba = im.convert("RGBA")
            extra = PCLayer(
                None, f"{base_name} ({number})", Rect(0, 0, rgba.width, rgba.height), rgba.tobytes(), visible=False
            )
            scratch, _ids, top = self._build(image, [extra], "")
            try:
                layer_ids.append(self._copy_in(image, scratch, top))
            finally:
                self._put_away(image, scratch)
            extra.id = layer_ids[-1]
            made.append(extra)
        image.layers = made
        image.anchors.update(layer for layer in layer_ids if type(layer) is int)
        if transfer:
            transfer("Finishing in PhotoCraft…")
        if base is not None:
            self.run_in(image, "layer.select", layer=base)
        on_image = getattr(self, "on_canvas_image", None)
        if on_image:
            on_image(images, image, tuple(layer_ids))
        return image

    @staticmethod
    def _sized_png(data: bytes, size: tuple[int, int]) -> bytes:
        """``data`` as a PNG of ``size`` (unchanged when it already is)."""
        with Image.open(_io.BytesIO(data)) as im:
            if im.size == tuple(size):
                return data
            out = _io.BytesIO()
            _fitted(im.convert("RGBA"), tuple(size)).save(out, "PNG", compress_level=1)
            return out.getvalue()

    def finish(self, image: PCImage) -> None:
        """End of a job: the results go into the document (a failed job leaves it untouched). A refusal because a
        dialog is open is raised at once, for the service to wait for the dialog (``Service._commit_when_free``); any
        other refusal is tried once more. The job's selection and canvas are let go only once the results are in, so
        another try, or a new picture made from the job's copy, still has them."""
        try:
            self.commit(image)
        except ControlError as err:
            if self.modal(err):
                raise
            time.sleep(0.2)
            self.commit(image)  # still pending, or copied and only the ids left: once more (a click got in the way)
        image.selection = None
        image._snapshot = None
        image.widened = None

    def close_picture(self, image: PCImage) -> None:
        """Close a picture Generate made, without saving (Discard on its results card). It is found again by its tab
        and a layer it is known to hold (``confirm``), and closed only while that tab is as it was then (``close_tab``),
        so no other picture is ever closed."""
        for _turn in range(READS):
            if self.close_tab(self.confirm(image)):
                return
        raise BridgeError(KEPT_LEAVING)

    def select_all(self, image: PCImage) -> None:
        """Select the whole of ``image`` (Change this one: the kept picture goes to Edit with all of it selected)."""
        self.run_in(image, "select.all")
        image._snapshot = None

    def select_mask(self, image: PCImage, layer: PCLayer) -> None:
        """Select what the mask of ``layer`` shows (Change this one on a picture made inside a selection)."""
        self.run_in(image, "select.loadSelection", channel="mask", layer=layer.id)
        image._snapshot = None

    def discard(self, image: PCImage) -> None:
        """Release staging after any job, including a successful one."""
        image.pending, image.pending_group = [], ""
        # Automatic holds earlier candidates outside pending while the next runs.
        # Keep committed rounds for layer callbacks, even if a later round failed.
        image.layers = [layer for layer in image.layers if layer.id is not None]
        self._remember_target(image, image.layers)
        image.selection = None
        image._snapshot = None
        image.widened = image.line = None
        image.painted = None
        image.landed, image.pinned, image.facts = None, False, {}
        image.source = image.chosen = image.below = image.read = image.lay = None
        image.given = False
        image.look = None  # it holds the image: a job that failed has put nothing in order


def default_profile() -> Path:
    """Where the companion keeps settings, logs and the exchange folder: ROODINI_PHOTOCRAFT_PROFILE (or the older
    OPENFILL_PHOTOCRAFT_PROFILE), else Roodini's own folder (``profiles``). Creates and copies nothing: the launcher
    copies OpenFill's folder over first (``profiles.prepare``)."""
    return profiles.default_profile()
