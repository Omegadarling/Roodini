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

from . import brand, layer_scope, profiles, qwen_guide
from .control import NOT_RUN_PATIENCE_S, ControlClient, ControlError
from .layer_steps import keep_out, let_in
from .local_removal import (
    SMOOTH_DIRECTIONS,
    grow_support,
    removal_mask,
    smooth_background,
    smooth_directions,
    texture_donors,
)
from .removal_blend import blend_reconstruction, match_h3_lighting
from .removal_structure import structured_background
from .removal_variations import distinct_repairs, render_views
from .selection_advice import remember_area

# How often a mask is tried before a job's result fails (see ``_add_mask``).
MASK_ATTEMPTS = 4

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
    "indexed": "This picture uses indexed colours. Choose Image > Mode > RGB Color, then try again.",
    "bitmap": "This picture is in Bitmap mode. Choose Image > Mode > Grayscale, then try again.",
    "multichannel": "This picture is in Multichannel mode. Change it to RGB Color under Image > Mode, then try again.",
}
# Roodini reads and makes RGB pictures. PhotoCraft converts the result into these modes; said once per picture.
CONVERTED = {
    "cmyk": "This picture uses CMYK colours. Roodini makes the result in RGB, and PhotoCraft converts it to CMYK.",
    "lab": "This picture uses Lab colours. Roodini makes the result in RGB, and PhotoCraft converts it to Lab.",
}


def helper_tab(name: object, stem: str | None = None) -> bool:
    """Whether ``name`` is the tab of a helper picture Roodini opened (``_write``), of kind ``stem`` when one is given:
    "Roodini mask.png", "Roodini mask 2.png" or a one-off "Roodini mask 4108-7.png"."""
    found = _HELPER_TAB.fullmatch(name) if isinstance(name, str) else None
    return found is not None and (stem is None or found.group(1) == stem)


def helper_name(name: object) -> bool:
    """Whether ``name`` is a tab Roodini opens for itself: a helper picture (``helper_tab``), or the copies it reads
    the canvas and the selection through ("Roodini export", "Roodini mask")."""
    return helper_tab(name) or name in brand.EXPORT_TABS or name in brand.MASK_TABS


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
    # The share of the picture's resolution it was drawn at, where known (App.generative_fill tells ``drawn_at``):
    # under 1 the model drew it smaller and it was enlarged to fit. The review card shows it (sharpness.figure).
    drawn: float | None = None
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
    # The canvas as this job first read it and ``shift`` then: what the results card shows as the original
    # (spot.Review). The very picture the read made, never copied; let go at the job's end (``discard``).
    source: tuple[Image.Image, tuple[int, int]] | None = None
    # The selection the job read with the picture, None when nothing was selected. The service keeps it with the
    # results and hands it to + More (``given``), which works on the selection its first results were made with,
    # whatever is selected in the picture by then.
    chosen: Image.Image | None = None
    given: bool = False
    # For an Expand that stopped partway (Service._take_back): the History its first new canvas went on, the History its
    # last read of the picture found with ``steps`` then, and the size it last gave the canvas (``resize_canvas``).
    below: list[str] | None = None
    read: tuple[list[str], int] | None = None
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
        self.bridge.activate(self)
        return self.bridge.client.run("document.inspect")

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
        # Called before Roodini opens a helper tab or copy (``_open``, ``_read_snapshot``, ``capture_selection``):
        # the service waits there while PhotoCraft shows a dialog, so no helper tab is opened that cannot be closed.
        self.before_helpers: Callable[[], None] | None = None
        # Helper tabs whose close PhotoCraft refused (a dialog was open): (index, name, revision), closed by ``sweep``.
        self._leftovers: list[tuple[int, str, int]] = []
        self._names = itertools.count(1)
        self._known_images: WeakSet[PCImage] = WeakSet()
        self._noted_modes: set[tuple[str, str]] = set()  # (picture, mode) whose conversion was said (check_mode)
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
        """Bring the picture ``behind`` found to the front again. One that was closed or renamed meanwhile is left."""
        if front is None:
            return
        with contextlib.suppress(ControlError):
            named = [d for d in self.documents() if d.get("name") == front.get("name") and _tab_path(d) == _tab_path(front)]
            tab = next((d for d in named if d.get("index") == front.get("index")), named[0] if len(named) == 1 else None)
            if tab is not None:
                self.client.run("document.activate", document=int(tab["index"]))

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

    def activate(self, image: PCImage) -> None:
        session = self.session()
        d = self._find(image, session)
        if d.get("index") != session.get("active"):
            self.client.run("document.activate", document=d["index"])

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
            return
        for room in self.exchange.glob(PHOTO_ROOM + "*"):
            if room.is_dir() and _left_behind(room):
                shutil.rmtree(room, ignore_errors=True)
        room = Path(tempfile.mkdtemp(prefix=PHOTO_ROOM, dir=self.exchange))
        try:
            shutil.copyfile(path, room / path.name)
            with lock:
                self.client.call("app.open", path=os.path.relpath(room / path.name, self.read_root).replace(os.sep, "/"))
        finally:
            end = time.monotonic() + HELD_S
            shutil.rmtree(room, ignore_errors=True)
            while room.exists() and time.monotonic() < end:
                time.sleep(0.1)
                shutil.rmtree(room, ignore_errors=True)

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
                opened = self.client.call("app.open", path=self._open_path(rel))
                if back is not None:
                    with contextlib.suppress(ControlError):  # the caller looks who is in front before it goes on
                        self.client.run("document.activate", document=back)
            finally:
                self._forget(rel)
            index = self._opened(opened, rel, show=back is None)
        try:
            layers = (self.client.run("layer.list", document=index) or {}).get("layers") or []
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
        session = self.session()
        tabs, front = session.get("documents") or [], session.get("active")
        if not tabs:
            return int(front)
        mine = [d for d in tabs if str(d.get("name") or "").casefold() in names]
        if len(mine) > 1:  # another tab of that name came up meanwhile: the one in front, if it is one of them
            mine = [d for d in mine if d.get("index") == front] or mine
        if not mine:
            raise BridgeError(f"the picture '{named or rel}' that Roodini opened is no longer open in PhotoCraft")
        if len(mine) > 1:
            raise BridgeError(f"more than one tab in PhotoCraft is named '{named or rel}'")
        index = int(mine[0]["index"])
        if show and index != front:
            self.client.run("document.activate", document=index)
        return index

    def _close(self, index: int) -> None:
        """Close a helper tab; never raises. A close PhotoCraft refuses (a dialog was open) is noted for ``sweep``, but
        only for a tab with one of Roodini's helper names, so no tab of the artist's is ever closed later."""
        try:
            self.client.run("file.close", document=index)
        except ControlError:
            self._remember_leftover(index)

    def _remember_leftover(self, index: int) -> None:
        try:
            row = next((d for d in self.documents() if d.get("index") == index), None)
        except Exception:  # noqa: BLE001 - nothing known about it: nothing is closed later
            return
        name = str(row.get("name") or "") if isinstance(row, dict) else ""
        if helper_name(name):
            leftovers = self.__dict__.setdefault("_leftovers", [])
            leftovers.append((int(index), name, int(row.get("revision") or 0)))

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
                self.client.run("file.close", document=int(row["index"]))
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
        doc = image._inspect()
        if pinned and isinstance(doc, dict):
            image.facts["doc"] = doc
        return doc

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
        self.activate(image)
        doc = self.client.run("document.inspect")
        image.read = list(doc.get("history") or []), image.steps
        given = getattr(image, "given", False) is True  # + More has its selection already (PCImage.chosen)
        has_selection = bool(doc.get("hasSelection")) and not given
        # Left out of what the job sees: + More's earlier results, and in "This layer and what is below it" the
        # layers above the chosen one (LayerPlace.hide). With none, the read is the merged copy it always was.
        place = getattr(image, "place", None)
        excluded = tuple(image.excluded_layers)
        hidden = tuple(dict.fromkeys(excluded + (tuple(place.hide) if place is not None else ())))
        original_layers = self._flat_layers(image) if hidden else []
        self.client.run("image.duplicate", name=brand.EXPORT_TAB, mergedOnly=not hidden)
        duplicate = int(self.session().get("active"))
        scratch = [duplicate]  # every document opened here, closed again on every path
        visible_rel = self._file("visible")
        mask_rel = None
        try:
            if hidden:
                copied_layers = self._layer_rows()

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
                    # Layer commands act on the tab in front: only ever the copy's (a click may bring another).
                    if self.session().get("active") != duplicate:
                        raise ReadChanged(layer_scope.READ_CHANGED)
                    self.client.run("layer.setProps", layer=copied_ids[layer_id], visible=False)
                # A PNG save of a layered document flattens it and PhotoCraft shows a notice over the artist's work
                # each time; a merged copy of the copy saves quietly. The layered copy stays open to host the selection.
                self.client.run("image.duplicate", name=brand.EXPORT_TAB, mergedOnly=True)
                scratch.append(int(self.session().get("active")))
            self.client.call("app.save", path=visible_rel)
            if has_selection:
                mask_rel = self._save_selection(image, duplicate, scratch)
        finally:
            try:
                self.activate(image)  # first: a closed tab in front would show the last open picture for a moment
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

    def _save_selection(self, image: PCImage, host: int, scratch: list[int]) -> str:
        """Save ``image``'s selection as a mask PNG (its exchange name; 16-bit from a 16-bit document, which ``_read``
        makes 8-bit) through ``host``, a same-size scratch document. The mask document is added to ``scratch`` for the
        caller to close."""
        self.activate(image)
        self.client.run("select.saveSelection", name=brand.SELECTION_CHANNEL, document=host)
        self.client.run("document.activate", document=host)
        self.client.run("channel.duplicate", channel=brand.SELECTION_CHANNEL, document="new", name=brand.MASK_TAB)
        scratch.append(int(self.session().get("active")))
        mask_rel = self._file("mask")
        self.client.call("app.save", path=mask_rel)
        return mask_rel

    def _close_scratch(self, scratch: list[int]) -> None:
        for index in sorted(scratch, reverse=True):  # the highest first: closing a tab moves the ones after it
            self._close(index)

    def capture_selection(self, image: PCImage) -> bool:
        """Keep the document's selection as ``image.selection`` (canvas-sized, 8-bit, 255 = selected) without saving
        or reading the picture: only the mask is written. False, and no selection kept, when nothing is selected."""
        self.commit(image)
        self._helpers_ok()
        self.activate(image)
        image.selection = None
        doc = self.client.run("document.inspect")
        if not doc.get("hasSelection"):
            return False
        # The merged copy only hosts the selection's channel (the same size as the canvas); it is never saved.
        self.client.run("image.duplicate", name=brand.EXPORT_TAB, mergedOnly=True)
        scratch = [int(self.session().get("active"))]
        try:
            mask_rel = self._save_selection(image, scratch[0], scratch)
        finally:
            try:
                self.activate(image)  # first: a closed tab in front would show the last open picture for a moment
            finally:
                self._close_scratch(scratch)
        mask = self._read(mask_rel).convert("L")
        remember_area(self, image.index, doc, mask)
        image.selection = mask.tobytes()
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
        alpha = removal_mask(selection.crop(box))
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

    def prepare_removal_mask(self, size, pixels: bytes) -> bytes:
        return removal_mask(Image.frombytes("L", size, pixels)).tobytes()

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
                rel = self._file("removal result")
                try:
                    options = {"sampling": "auto"}
                    if donor_doc is not None:
                        self.client.run(
                            "select.loadSelection", channel="transparency", layer=donor_layer, document=donor_doc
                        )
                        self.client.run("select.saveSelection", name=brand.SAMPLES_CHANNEL, document=scratch)
                        options = {"sampling": "custom", "channel": brand.SAMPLES_CHANNEL}
                    self.client.run("select.loadSelection", channel="transparency", layer=mask_layer, document=mask_doc)
                    self.client.run(
                        "edit.contentAwareFill",
                        layer=layer,
                        output="current",
                        seed=(first_seed + index) % (1 << 64),
                        **options,
                    )
                    self.client.call("app.save", path=rel)
                    results.append((self.exchange / rel).read_bytes())
                finally:
                    self._forget(rel)
                    self._close(scratch)
        finally:
            if donor_doc is not None:
                self._close(donor_doc)
            self._close(mask_doc)
            self.activate(image)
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
        return layers

    @staticmethod
    def drawn_at(layers: list, share: float) -> None:
        """What App.generative_fill tells an editor that shows it: the share of the picture's resolution ``layers``
        were drawn at (``PCLayer.drawn``). Anything that is not one of Roodini's layers is left alone."""
        for layer in layers:
            if isinstance(layer, PCLayer):
                layer.drawn = float(share)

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
            self.activate(image)
            joins = layer_scope.joins_clip(self._tree(), layer.id)
            self.client.run("layer.select", layer=layer.id)
            copied = self._copy_in(image, scratch, top)
        finally:
            self._close(scratch)
            self.activate(image)
        if place is not None and place.clip and not joins and layer.group is None:
            self._clip(image, copied, place)
        self.client.run("layer.delete", layer=layer.id)
        image.steps += 2  # the copy and the deletion
        if place is not None and place.anchor == layer.id:
            place.anchor = copied
        layer.id = copied
        image.anchors.add(copied)
        self.client.run("layer.select", layer=copied)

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
                        copied = self.client.run("layer.copyToDocument", document=scratch, source=index,
                                                 layers=[layer_id])
                    finally:
                        self._close(index)  # also when the copy was refused: no layer tab is left open
                    ids.insert(0, int((copied or {}).get("layers", [0])[0]))
            assert scratch is not None
            self.client.run("document.activate", document=scratch)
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
                    self.client.run("document.activate", document=scratch)
                    for layer_id in targets:  # adding a mask uses the selection up, so load it for each
                        self._add_mask(scratch, layer_id, kind, grow, feather, mask_doc, mask_layer)
                finally:
                    self._close(mask_doc)
                    self.client.run("document.activate", document=scratch)
            for layer, layer_id in zip(layers, ids, strict=True):
                self.client.run("layer.setProps", layer=layer_id, name=layer.name, visible=layer.visible)
            top = ids[0]
            if group_name:
                top = int((self.client.run("layer.new.group", name=group_name) or {}).get("layer"))
                for layer_id in reversed(ids):  # "into" puts it at the top of the group
                    self.client.run("layer.moveTo", layer=layer_id, target=top, position="into")
            return scratch, ids, top
        except BaseException:
            if scratch is not None:
                self._close(scratch)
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
                self.client.run("document.activate", document=scratch)
                self.client.run("select.loadSelection", channel="transparency", layer=mask_layer, document=mask_doc)
                if kind == "selection":
                    if grow > 0:
                        self.client.run("select.modify.expand", radius=int(grow), applyAtCanvasBounds=False)
                    if feather > 0:
                        self.client.run("select.modify.feather", radius=float(feather), applyAtCanvasBounds=False)
                self.client.run("layer.layerMask.revealSelection", layer=layer_id)
                return
            except ControlError:
                if attempt == MASK_ATTEMPTS - 1:
                    raise
                time.sleep(0.2)

    def _copy_in(self, image: PCImage, scratch: int, layer_id: int) -> int:
        """Copy ``layer_id`` from the scratch document into ``image``, above its active layer:
        one step in the document's history. The copy's id."""
        target = self._find(image)
        copied = self.client.run(
            "layer.copyToDocument", document=int(target["index"]), source=scratch, layers=[layer_id]
        )
        ids = (copied or {}).get("layers") or []
        if not ids:
            raise BridgeError("PhotoCraft did not report the copied layer")
        return int(ids[0])

    def commit(self, image: PCImage) -> None:
        """Put the pending results into the document in one step, on top of the stack."""
        landed = getattr(image, "landed", None)
        if landed is not None:  # copied by an earlier try that was refused after the copy: only the ids are left
            self.activate(image)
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
            self._close(scratch)
            if copied is None:
                self.activate(image)
        try:
            self.activate(image)
            self._take_ids(image, layers, group_name, copied)
        except ControlError as err:  # a click or a lost reply just after the copy
            if self.modal(err):
                raise  # a dialog: the service waits for it and tries again, which only takes the ids
            self.activate(image)
            self._take_ids(image, layers, group_name, copied)
        image.landed = None

    def _copy_on_top(self, image: PCImage, scratch: int, top: int) -> int:
        self.activate(image)
        rows = self._flat_layers(image)
        self._note_choice(image, rows)
        top_layer = self._top_layer(image, rows)
        reopen = None
        try:
            if top_layer is not None:
                reopen = self._shut(rows, top_layer)
                image.picked = top_layer, image.pending
                self.client.run("layer.select", layer=top_layer)  # not a history step
            return self._copy_in(image, scratch, top)
        finally:
            if reopen is not None:
                try:
                    self.activate(image)  # layer commands act on the document in front
                    self.client.run("layer.setExpanded", layer=reopen, expanded=True)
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
        tree = self._tree()
        scope = layer_scope.resolve(tree, target, self.result_groups(image.name))
        if scope is not None:
            place.below, place.clip, place.base = scope.below, scope.clip, scope.base
        # The set's earlier result, when it is still there, so the next one lands above it.
        anchor = next((i for i in (place.anchor, place.below) if i in ids), target)
        joins = layer_scope.joins_clip(tree, anchor)
        reopen = self._shut(rows, anchor, nested=True) if self._folder(rows, anchor) is not None else None
        try:
            image.picked = anchor, image.pending
            self.client.run("layer.select", layer=anchor)  # not a history step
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
                    self.activate(image)
                    self.client.run("layer.setExpanded", layer=reopen, expanded=True)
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
            self.client.run("layer.createClippingMask", layer=layer)
        except ControlError as err:
            if self.modal(err):
                self.notify(layer_scope.NOT_CLIPPED.format(base=place.base or place.name))
                return
            try:  # a host whose command takes no layer: the selected one
                self.client.run("layer.select", layer=layer)
                self.client.run("layer.createClippingMask")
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

    def _shut(self, rows: list[dict], layer: int, nested: bool = False) -> int | None:
        """Close ``layer``, the top of the stack, when it is a folder that may be open. A copy goes first inside the
        active layer when that is an open folder, under the folder's eye, opacity and mask, so a hidden folder hides
        the result; a closed folder takes the copy above it. Opening and closing a folder is view state, not a history
        step, and a host without the command changes nothing. ``layer`` when it was open, to be opened again."""
        folder = self._folder(rows, layer)
        if folder is None:
            return None
        # Open or closed: in the list on newer hosts, else in document.inspect, else not known.
        expanded = folder["expanded"] if "expanded" in folder else self._expanded(layer, nested)
        if expanded is False:
            return None
        try:
            self.client.run("layer.setExpanded", layer=layer, expanded=False)
        except ControlError:
            return None
        return layer if expanded is True else None

    def _expanded(self, layer: int, nested: bool = False) -> bool | None:
        """Whether ``layer``, a folder at the top level of the document in front (with ``nested``, at any depth), is
        open as ``document.inspect`` reports it; None when that is not known."""
        try:
            tree = (self.client.run("document.inspect") or {}).get("layers") or []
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
            self.client.run("layer.select", layer=visible.id)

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
                front = self.session().get("active")
                self.activate(image)
                self.client.run("layer.select", layer=choice)
                if type(front) is int and front != image.index:
                    self.client.run("document.activate", document=front)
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
        self.activate(image)
        return self._layer_rows()

    def _layer_rows(self) -> list[dict]:
        reply = self.client.run("layer.list", flat=True) or {}
        return list(reply.get("layers") or [] if isinstance(reply, dict) else reply)

    def _tree(self) -> object:
        """The layer tree of the document in front as ``document.inspect`` has it, which also says what is clipped."""
        doc = self.client.run("document.inspect")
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
        self.activate(image)
        for layer in reversed(ordered):
            if layer.group is not None:
                self.client.run("layer.moveTo", layer=layer.id, target=int(layer.group), position="into")
            else:
                self.client.run("layer.arrange.bringToFront", layer=layer.id)
            image.steps += 1
        for layer in ordered:
            self.client.run("layer.setProps", layer=layer.id, name=layer.name, visible=layer.visible)
            image.steps += 1
        self.client.run("layer.select", layer=ordered[0].id)
        return ordered

    def history(self, image: PCImage) -> list[str]:
        """The document's history (its step labels, oldest first)."""
        self.activate(image)
        return list((self.client.run("document.inspect") or {}).get("history") or [])

    def rewind(self, image: PCImage, state: int) -> None:
        """Take the document back to before history step ``state`` (it and every later step go)."""
        self.activate(image)
        self.client.run("history.deleteState", state=int(state))
        image._snapshot = None

    def collapse(self, image: PCImage, since: int, name: str) -> None:
        """Make history steps ``since``.. one step named ``name``: a snapshot of the document as
        it is, the steps taken back, and the snapshot selected (PhotoCraft adds that as one
        step). The snapshot itself is deleted afterwards (the document does not change)."""
        self.activate(image)
        snap = (self.client.run("history.newSnapshot", name=name, **{"from": "fullDocument"}) or {})["snapshot"]
        self.client.run("history.deleteState", state=int(since))
        try:
            self.client.run("history.selectSnapshot", snapshot=snap)
        except ControlError:
            # Once more; if that fails too the snapshot stays in the History panel, so the
            # result can still be brought back by hand.
            self.client.run("history.selectSnapshot", snapshot=snap)
        self.client.run("history.deleteSnapshot", snapshot=snap)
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
        rows = {row["id"]: row for row in self._layer_rows() if type(row.get("id")) is int}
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
                    self.client.run("layer.moveTo", layer=kept, target=group, position="above")
                    made += 1 + self._clip_as(kept, group)
                gone.add(group)

        if kept is not None and name and keep.name != name and rows[kept].get("name") == keep.name:
            self.client.run("layer.setProps", layer=kept, name=name)
            keep.name = name
            made += 1
        # A folder goes selected together with every layer in it: PhotoCraft deletes a folder alone only after asking
        # (its Delete Group dialog), but a folder and all its layers go at once, in one step.
        targets = sorted(doomed - gone) + sorted(gone)
        if targets:
            try:
                self.client.run("layer.select", layers=targets)  # exactly these selected: not a History step
            except ControlError:  # a host without the multi-select: one deletion per layer, made one step below
                for layer_id in targets:  # the layers first, so each folder is empty when it goes
                    self.client.run("layer.delete", layer=layer_id)
                made += len(targets)
            else:
                self.client.run("layer.delete")  # every selected layer, one step
                made += 1
        if made > 1:
            after = self.history(image)
            dropped = history_added(after, before, made)
            if dropped is not None and len(before) - dropped >= 1:
                self.collapse(image, len(before) - dropped, "Keep result" if keep is not None else "Discard results")
                made = 1
        if kept is not None:
            if keep.group in gone:
                keep.group = None
            self.client.run("layer.select", layer=kept)
        image._snapshot = None
        return made

    def _clip_as(self, layer: int, folder: int) -> int:
        """``layer`` was moved out of ``folder``, to above it: clip it when the folder is. PhotoCraft does so itself
        between two layers of a clip, but above the topmost it leaves the layer free, and a kept result would show
        outside the layer it was made for. The History steps that took (0 or 1). A refusal is said and stops nothing."""
        tree = self._tree()
        clipped = {row.get("id"): row.get("clipped") for row in flat_tree(tree)}
        if clipped.get(folder) is not True or clipped.get(layer) is not False:
            return 0
        try:
            self.client.run("layer.createClippingMask", layer=layer)
        except ControlError:
            self.notify(layer_scope.NOT_CLIPPED.format(base=layer_scope.resolve(tree, folder).base))
            return 0
        return 1

    def keep_one(self, image: PCImage, since: int, layers: list[PCLayer], chosen: PCLayer, name: str) -> None:
        """Keep: the job's result step (history step ``since``) becomes ``chosen`` alone, still
        one step. The kept layer is built first, from the job's stored pixels and selection (the
        live selection does not matter), and only then is the job's step taken back, so a
        failure while building leaves the variations as they were. Should the copy fail after
        that, the variations are put back (one step again) before the error is raised."""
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
            self._close(scratch)
            self.activate(image)
        if image.steps > clipped_before:  # the copy was clipped as well: still one step for the kept result
            try:
                self.collapse(image, since, name)
            except (BridgeError, ControlError):
                pass  # two steps; the result is kept all the same
        chosen.id, chosen.group, chosen.visible, chosen.name = copied, None, True, name
        self.client.run("layer.select", layer=copied)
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
        self.activate(image)
        eyes = {row.get("id"): row.get("visible") for row in self._layer_rows()}
        keep_out(self.client)
        try:
            for i, layer in enumerate(layers):
                if layer.id is None:
                    continue
                want, eye = i == index, eyes.get(layer.id)
                if (eye if isinstance(eye, bool) else layer.visible) != want:  # a reply without eyes: as Roodini left it
                    self.client.run("layer.setProps", layer=layer.id, visible=want)
                layer.visible = want
        finally:
            let_in(self.client)
        if layers[index].id is not None:
            self.client.run("layer.select", layer=layers[index].id)

    def resize_canvas(self, image: PCImage, new_w: int, new_h: int, off_x: int, off_y: int) -> None:
        """Grow or crop the canvas; ``off_x``/``off_y`` is where the old (0, 0) lands."""
        self.commit(image)
        self.activate(image)
        if not image.steps:  # what the job's own steps will lie on, with all the artist did until now
            image.below = self.history(image)
        self.client.run("image.crop", x=-int(off_x), y=-int(off_y), width=int(new_w), height=int(new_h))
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
        first_name = base_name if len(images) == 1 else f"{base_name} (1)"
        if base is not None:
            self.client.run("layer.setProps", layer=base, name=first_name)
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
                self.activate(image)
                layer_ids.append(self._copy_in(image, scratch, top))
            finally:
                self._close(scratch)
                self.activate(image)
            extra.id = layer_ids[-1]
            made.append(extra)
        image.layers = made
        image.anchors.update(layer for layer in layer_ids if type(layer) is int)
        if transfer:
            transfer("Finishing in PhotoCraft…")
        if base is not None:
            self.client.run("layer.select", layer=base)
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
        and a layer it is known to hold (``confirm``), so no other picture is ever closed."""
        d = self.confirm(image)
        self.client.run("file.close", document=int(d["index"]))

    def select_all(self, image: PCImage) -> None:
        """Select the whole of ``image`` (Change this one: the kept picture goes to Edit with all of it selected)."""
        self.activate(image)
        self.client.run("select.all")
        image._snapshot = None

    def select_mask(self, image: PCImage, layer: PCLayer) -> None:
        """Select what the mask of ``layer`` shows (Change this one on a picture made inside a selection)."""
        self.activate(image)
        self.client.run("select.loadSelection", channel="mask", layer=layer.id)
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
        image.widened = None
        image.painted = None
        image.landed, image.pinned, image.facts = None, False, {}
        image.source = image.chosen = image.below = image.read = None
        image.given = False


def default_profile() -> Path:
    """Where the companion keeps settings, logs and the exchange folder: ROODINI_PHOTOCRAFT_PROFILE (or the older
    OPENFILL_PHOTOCRAFT_PROFILE), else Roodini's own folder (``profiles``). Creates and copies nothing: the launcher
    copies OpenFill's folder over first (``profiles.prepare``)."""
    return profiles.default_profile()
