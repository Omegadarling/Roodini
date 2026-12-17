# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The companion's engine: one OpenFill job at a time against the active PhotoCraft document.

``JobState`` is what the web page polls; ``WebRunner`` is ``App.runner_cls`` (the GTK
progress window's stand-in); ``Service`` runs fill, expand and text to image in a
worker thread and keeps the variations of the last job for the picker.
"""

from __future__ import annotations

import contextlib
import json
import re
import threading
import time
import traceback
from dataclasses import dataclass, field
from typing import Any

from openfill import engine_files, png
from openfill.app import App, NothingSelected
from openfill.backend import BackendUnavailable, GenerationCancelled, describe_error
from openfill.comfy_api import ComfyApiError
from openfill.config import model_visible, validate_generation_settings
from openfill.job_inputs import reuse_inputs
from openfill.progress import parse_preview_frame
from openfill.remote_models import H3_IMAGE_ID
from openfill.supervisor import process_name
from openfill.workflow import generate_reference_limit

from . import (
    cast,
    edit_plan,
    engine_link,
    generate,
    generate_size,
    layer_scope,
    outcome,
    outpaint,
    removal_plan,
    selection_advice,
    sharpness,
    spot,
)
from .bridge import (
    BridgeError,
    PCImage,
    PCLayer,
    PhotoCraftBridge,
    PictureGone,
    PicturesAlike,
    _same_file,
    history_added,
    history_dropped,
    history_steps,
)
from .cloud_settings import CloudSettings
from .control import ControlClient, ControlError
from .edit_plan import AUTO_EDIT
from .engine_routes import EngineRoutes, mode_for
from .menu import ENTRIES as MENU_ENTRIES
from .references import ReferenceImages
from .removal_advice import H3_TIP, TEXTURE_REMOVAL, recommend
from .removal_plan import AUTO_REMOVAL
from .selection import MASK_ONLY_EDITS, Selection, key_for
from .selection_advice import SelectionSampler, live_selection_key, selection_key
from .staged_preview import offer as offer_preview
from .tips import NO_PICTURE
from .uncover import Uncover

NO_SELECTION = "Select an area first: Marquee, Lasso or Object Selection. Select > All works on the whole image."
TEXTURE_LABEL = "Local background repair"
REMOVE_SELECTION = "Select the object and its shadow, leaving some background outside the selection."
# How long a job's check waits once for the menu watcher (menu.Watcher.interval 0.4 s) to take out the step a pick of
# OpenFill's entry left, before it calls a changed revision a change.
PICK_SETTLE = 0.6


def _plural(n: int, one: str, many: str) -> str:
    return one if n == 1 else many


# Finished results are never thrown away without the artist's word (Service._place, Service._ask). While a dialog is
# open in PhotoCraft, OpenFill waits for it; when the picture really changed, was closed or changed size, it asks.
def READY_WAIT(n):  # noqa: N802 - a sentence, as the constants around it
    return (f"Your {_plural(n, 'result is', 'results are')} ready. "
            f"Close the dialog to add {_plural(n, 'it', 'them')}.")


SELECTION_WAIT = "The selection is ready. Close the dialog to use it."
GOING_ON_WAIT = "PhotoCraft has a dialog open. Close it to go on."
QUESTIONS = {
    "changed": lambda n: f"Your picture changed while this ran. Add the {_plural(n, 'result', 'results')} anyway?",
    "resized": lambda n: ("Your picture changed size while this ran. "
                          f"Open the {_plural(n, 'result', 'results')} as a new picture?"),
    "closed": lambda n: f"Your picture was closed while this ran. Open the {_plural(n, 'result', 'results')} "
                        "as a new picture?",
    "alike": lambda n: ("OpenFill cannot tell your picture from another open one. "
                        f"Open the {_plural(n, 'result', 'results')} as a new picture?"),
    "blocked": lambda n: (f"PhotoCraft did not take the {_plural(n, 'result', 'results')}. "
                          "Close any open dialog and try again."),
    "dialog": READY_WAIT,
}
# The answers each question offers (the waiting card's and the browser's buttons): Add (or Try again), New picture,
# Discard. While a dialog is open only Discard.
CHOICES = {"dialog": ("discard",), "changed": ("add", "discard"), "resized": ("new", "discard"),
           "closed": ("new", "discard"), "alike": ("new", "discard"), "blocked": ("add", "new", "discard")}
NEW_PICTURE = {
    "closed": lambda n: f"Your picture was closed, so the {_plural(n, 'result', 'results')} opened as a new picture.",
    "resized": lambda n: (f"Your picture changed size, so the {_plural(n, 'result', 'results')} "
                          "opened as a new picture."),
    "alike": lambda n: (f"OpenFill could not tell your picture from another, so the {_plural(n, 'result', 'results')} "
                        "opened as a new picture."),
}
DISCARDED = "Discarded. Nothing was changed."
FRAME_LEFT = ("Discarded. The canvas grew, but the results were not added. Check the layers and History, and use Undo "
              "to take the new size back.")
DIALOG_FIRST = "Close the PhotoCraft dialog first, then try again."
HELD_FIRST = "Add or discard the waiting results first."
NOTHING_WAITING = "Nothing is waiting for that answer."
# Tries of the final copy while PhotoCraft refuses it because of a dialog it does not list (Service._commit_when_free).
COMMIT_TRIES = 4


class ResultsDiscarded(GenerationCancelled):
    """The artist pressed Discard on finished results that were waiting (``Service.decide``)."""


class _NotTaken(RuntimeError):
    """PhotoCraft did not take the finished results (``Service._commit_when_free``); ``framed``: an Expand's canvas
    has already grown."""

    def __init__(self, text: str, *, framed: bool = False) -> None:
        super().__init__(text)
        self.framed = framed


# History steps that change only the selection, and the step a pick of OpenFill's menu entry leaves: done during a job,
# they are no change to the picture its results go into (``Service._what_changed``).
MENU_LABELS = frozenset(label for _action, label in MENU_ENTRIES)
BENIGN_STEPS = frozenset(MASK_ONLY_EDITS) | MENU_LABELS
# Automatic Remove's note when the method that failed or left the object was the last one it had for the selection.
LAST_METHOD = "No other method suits a selection this size."
# The Computer card's Delete them while a job runs, and a job asked for while the old pictures are being deleted.
PICTURES_BUSY = "Finish the current job first."
PICTURES_DELETING = "Wait for the old pictures to be deleted."
BUSY = "A source change or connection check is already running."
# A job is refused on a computer that has not answered within this many seconds of trying (the toolbars look every 4 s).
REFUSE_WITHIN = 15.0
# The results card ends by itself when its results leave the picture (Service.follow_results, Service._end_review).
RESULTS_UNDONE = "The results were undone in PhotoCraft. Redo brings them back here."
RESULTS_GONE = "The result layers are no longer in the picture."
PICTURE_CLOSED = "The picture with the results was closed."
ENDED = {"undone": RESULTS_UNDONE, "gone": RESULTS_GONE, "closed": PICTURE_CLOSED}
CLOSED_DURING_JOB = "The picture was closed before the results were ready, so nothing was added."
# + More refused, and the reason on a dark + More (JobState.more_blocked).
PICTURE_CHANGED = "The picture changed after these results. Keep or discard them, then run again."
MORE_ELSEWHERE = "Go back to {name} to add more results."
TWO_ALIKE = "Two open pictures look the same, so OpenFill changed neither. Close one of them and try again."
TWO_ALIKE_JOB = "Two open pictures look the same, so OpenFill added the results to neither."
CANVAS_STAYS = "The canvas keeps its new size, because the picture changed after Expand."
LAYERS_CHANGED = "The result layers changed. Check the Layers panel in PhotoCraft."
NOTE_LEVELS = ("warn", "done", "info")
TOOLS = ("generate", "fill", "select", "remove", "expand")


class Busy(RuntimeError):
    """Another source change or connection check holds the service, or a canvas read did not end in time."""


@dataclass
class JobState:
    """Everything the page shows about the current or last job."""

    state: str = "idle"  # idle | running | done | error | cancelled
    kind: str = ""
    title: str = ""
    model: str = ""
    fraction: float = 0.0
    text: str = ""
    message: str = ""
    started: float = 0.0
    finished: float = 0.0
    preview: bytes = b""
    preview_mime: str = ""
    preview_seq: int = 0
    preview_rect: tuple[int, int, int, int] | None = None  # the region a preview frame shows (job's first canvas)
    candidate_at: float | None = None  # hold the first finished candidate while alternatives render
    cancel_requested: bool = False
    local_removal: bool = False
    engine_lost: bool = False  # the job ended because its computer stopped answering
    committing: bool = False  # the final PhotoCraft history operation cannot be cancelled halfway
    transfer: tuple[str, int, int] | None = None  # label, current layer and count. Zero means a single batch step.
    variations: list[str] = field(default_factory=list)  # names, best first
    variation_labels: list[str] = field(default_factory=list)  # the method or model behind each, or ""
    # How sharp each is where that shows: "58%" for one drawn at 58% of the picture's resolution (sharpness.figure)
    variation_figures: list[str] = field(default_factory=list)
    stage: tuple[int, int] = (0, 1)  # which of several results an automatic removal or edit is making
    stage_word: str = "Repair"  # what one of those results is called in the progress line
    shown: int = 0
    removal_summary: str = ""
    variation_set: int = 0
    notices: list[str] = field(default_factory=list)
    # Why the last results card ended by itself (Service._end_review), told once per seq; where its picture is when
    # another one is in front ("" in front); why + More cannot add to it now ("" when it can).
    review_note: str = ""
    review_note_seq: int = 0
    review_where: str = ""
    more_blocked: str = ""
    # The results are finished (``Service._mark_ready``): from then on Cancel and Esc never throw them away, only a
    # Discard does. ``held``: what the waiting card asks or waits for (a key of CHOICES, "" while nothing is held),
    # about ``held_count`` results in the picture ``held_name``.
    ready: bool = False
    held: str = ""
    held_count: int = 0
    held_name: str = ""
    held_choices: tuple = ()  # the answers the waiting card offers now (CHOICES, less New picture without a copy)
    # What the job's line on its tool's card says (outcome, canvas_say): which run (``serial``, one more per run), of
    # which Canvas tool, the technical text and buttons of a failure, every note with its level (info, done, warn),
    # how many pictures Generate draws at once and the picture the job worked on.
    serial: int = 0
    tool: str = ""
    detail: str = ""
    actions: list[str] = field(default_factory=list)
    notes: list[tuple[str, str]] = field(default_factory=list)
    batch: int = 1
    document: str = ""
    # Where the waiting results change the picture (spot.Review.spot: left, top, right, bottom in canvas pixels).
    spot: tuple[int, int, int, int] | None = None
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def clear_preview_locked(self) -> None:
        """Forget both draft and finished frames. Caller holds the job state lock."""
        self.preview, self.preview_mime = b"", ""
        self.preview_rect = self.candidate_at = None
        self.preview_seq += 1

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            # Keep the engine's final message intact. A transfer reports the editor's
            # current operation, independently of the last sampler progress event.
            transfer = self.transfer if self.state == "running" else None
            text, current, count = transfer or (self.text, 0, 0)
            fraction = (current - 1) / count if count else 0.0
            return {
                "state": self.state,
                "kind": self.kind,
                "title": self.title,
                "model": self.model,
                "fraction": round(fraction if transfer else self.fraction, 4),
                "text": text,
                "transfer": (current, count) if transfer else None,
                "message": self.message,
                "elapsed": round((self.finished or time.time()) - self.started, 1) if self.started else 0,
                "previewSeq": self.preview_seq,
                "previewRect": self.preview_rect,
                "variations": list(self.variations),
                "variationLabels": list(self.variation_labels),
                "variationFigures": list(self.variation_figures),
                "shown": self.shown,
                "variationSet": self.variation_set,
                "removalSummary": self.removal_summary,
                "notices": list(self.notices[-5:]),
                "committing": self.committing,
                "engineLost": self.engine_lost,
                "finished": self.finished,
                "reviewNote": {"seq": self.review_note_seq, "text": self.review_note},
                "reviewWhere": self.review_where,
                "moreBlocked": self.more_blocked,
                "ready": self.ready,
                "held": self.held,
                "heldCount": self.held_count,
                "heldName": self.held_name,
                "heldChoices": list(self.held_choices) if self.held else [],
                "serial": self.serial,
                "tool": self.tool,
                "detail": self.detail,
                "actions": list(self.actions),
                "notes": [{"text": text, "level": level} for text, level in self.notes],
                "document": self.document,
                "spot": list(self.spot) if self.spot else None,
            }


class WebRunner:
    """``App.runner_cls``: the job runs in the service's worker thread; progress, preview
    frames and Cancel go through ``JobState`` instead of a GTK window."""

    def __init__(self, app: App, title: str, model_name: str, interactive: bool = True) -> None:
        self.app = app
        self.state: JobState = app.job_state  # set by Service
        # The progress line names the computer the job runs on, and once drawing has begun a running node is the
        # result being finished, not the model loading (outcome.progress_line).
        self.computer = outcome.computer_name(app)
        self.drawn = False
        with self.state.lock:
            self.state.title, self.state.model = title, model_name
            if self.state.state != "running":
                self.state.state, self.state.started, self.state.fraction = "running", time.time(), 0.0

    def _progress(self, fraction: float, text: str) -> None:
        with self.state.lock:
            index, count = self.state.stage
            fraction = max(0.0, min(1.0, float(fraction)))
            if count > 1:
                fraction = (index + fraction) / count
            phase, line = outcome.progress_line(
                text, index=index, count=count, word=self.state.stage_word, computer=self.computer,
                batch=getattr(self.state, "batch", 1), drawn=getattr(self, "drawn", False),
                generate=getattr(self.state, "tool", "") == "generate")
            if phase == "drawing":
                self.drawn = True
            self.state.fraction, self.state.text = fraction, line

    def _preview(self, payload: bytes) -> None:
        frame = parse_preview_frame(payload)
        if frame is None:
            return
        with self.state.lock:
            if self.state.state != "running" or self.state.cancel_requested or self.state.candidate_at is not None:
                return
            self.state.preview, self.state.preview_mime = frame.data, frame.mime
            self.state.preview_seq += 1

    def _cancelled(self) -> bool:
        return self.state.cancel_requested

    def next_round(self) -> None:
        pass

    def run(self, job: Any) -> object:
        result = job(self._progress, self._preview, self._cancelled)
        if self.state.cancel_requested:
            raise GenerationCancelled("cancelled by the user after the result arrived")
        return result

    def done(self, message: str = "Done", close_after_ms: int = 1000) -> None:
        with self.state.lock:
            self.state.text = message

    def fail(self, error: BaseException) -> None:
        pass  # Service records the outcome


class Service:
    """Owns the PhotoCraft connection, OpenFill's App and the one running job."""

    def __init__(self, client: ControlClient, bridge: PhotoCraftBridge) -> None:
        self.client = client
        self.bridge = bridge
        self.state = JobState()
        bridge.notify = self._notice
        bridge.on_region = self._region
        bridge.before_open = self._before_new_picture
        bridge.before_helpers = self._dialog_gate
        self._answer = threading.Event()  # set by decide(): the artist answered the waiting card
        self._choice = ""
        self.app = App(interactive=True, io=bridge, runner_cls=WebRunner)
        self.app.job_state = self.state
        self.routes = EngineRoutes(self.app, bridge.profile)
        self.cloud = CloudSettings(bridge.profile)
        self._cloud_active = False
        if not self.routes.app_for("edit").settings.remote_fibo:
            self._find_comfy()
        # ComfyUI stops when this companion ends (it is what the backend serves).
        import os

        self.app.server.watch_pid = os.getpid()
        self.app.server.watch_name = process_name(os.getpid()) or "python"
        self._thread: threading.Thread | None = None
        self._operation_lock = threading.Lock()
        self._discovery_lock = threading.Lock()
        self.references = ReferenceImages()
        self.generate_references = ReferenceImages()
        self.advice_sampler = SelectionSampler(client)
        self.selection = Selection(bridge)
        self._job_app = self.app
        self._switching = False
        self._deleting = False  # the Computer card's Delete them is running (delete_old_pictures)
        self.watcher = None  # menu.Watcher, set by the launcher: keeps the document's facts current
        self.engine = ""  # "" not started by us, "starting", "ready", or why it failed
        self._warm: threading.Thread | None = None
        self.image: PCImage | None = None
        self.layers: list[PCLayer] = []
        self._choice_kind = ""
        self.setup_task = ""  # the ComfyUI download this companion queued
        # The document's history before the last job, and as the job and the picker left it:
        # while it is still that, Keep and Discard can take the result back and leave one
        # clean step (Keep) or none (Discard) instead of piling deletes on top.
        self._job_base: list[str] = []
        self._expected_history: list[str] = []
        self._expected_revision: int | None = None
        self._collapsed = False  # the job's several steps were made into one (an expand)
        # The results card's picture as the watcher follows it (follow_results): looks in a row that saw the results
        # missing, the History length while they were there, and the batch an Undo took away, for Redo to bring back.
        self._suspect = 0
        self._review_len: int | None = None
        self._last_batch: dict[str, Any] | None = None
        self._redo_looks = 0
        # The waiting batch's changed spot and its original, from memory (spot.Review): thumbnails, Compare and Hold.
        self.review = None
        # The selection outline OpenFill hides while results wait, and puts back (uncover.Uncover).
        self.uncover = Uncover(client, getattr(bridge, "profile", None), busy=self.busy,
                               log=getattr(self.app, "log", None))

    def _find_comfy(self) -> None:
        """First start: use the ComfyUI OpenFill for GIMP uses, or one already on this computer."""
        from openfill.comfy_setup import detect_comfy
        from openfill.config import comfy_layout

        if self.app.settings.remote_fibo:
            return
        if comfy_layout(self.app.settings.comfy_dir) is not None:
            return
        for folder in gimp_comfy_dirs():
            if comfy_layout(folder) is not None:
                self.app.use_comfy_dir(folder)
                self.app.log.info("using the ComfyUI OpenFill for GIMP uses: %s", folder)
                self.rescan_models()
                return
        found = detect_comfy()
        if found:
            self.app.use_comfy_dir(str(found[0].path))
            self.app.log.info("using the ComfyUI found at %s (%s)", found[0].path, found[0].source)
            self.rescan_models()

    def rescan_models(self) -> None:
        """The catalog plus the user's own model files in the (new) ComfyUI folder."""
        from openfill import catalog as cat
        from openfill import local_models

        app = self.app
        if app.settings.remote_fibo:
            app.refresh_remote_models(force=True)
            return
        try:
            entries = cat.load_merged(plugin_dir=app.plugin_dir, base=app.paths.base)
            found, _skipped = local_models.scan(app.models_root, entries, app.paths.base)
            app.catalog = cat.merge_entries(entries, found)
        except Exception as err:  # noqa: BLE001 - the catalog stays as it was
            app.log.warning("models not rescanned: %s", err)

    def _region(self, rect: tuple[int, int, int, int]) -> None:
        with self.state.lock:
            if self.state.state == "running" and not self.state.cancel_requested and self.state.candidate_at is None:
                self.state.preview_rect = rect

    def _notice(self, text: str, level: str = "info") -> None:
        """A note about this job's result. ``level``: "warn", check this before you keep a result; "done", what was
        done to the picture beyond the selection; "info", how the result got there (canvas_say orders them)."""
        level = level if level in NOTE_LEVELS else "info"
        with self.state.lock:
            self.state.notices.append(text)
            notes = getattr(self.state, "notes", None)
            if isinstance(notes, list):
                notes.append((text, level))
        if hasattr(self, "app"):
            self.app.log.info("notice (%s): %s", level, text)

    def _noted(self, text: str, level: str) -> None:
        """``_notice`` with a level, also where a stand-in takes the text alone (test doubles, older callers)."""
        if getattr(self._notice, "__func__", None) is Service._notice:
            self._notice(text, level)
        else:
            self._notice(text)

    def warm_up(self) -> None:
        """Start ComfyUI in the background so the first Generate does not wait for it (only
        when it is set up and a model is there to use)."""
        from openfill.config import comfy_layout

        app = self.app_for("edit")
        if app.settings.remote_fibo or comfy_layout(app.settings.comfy_dir) is None or not app.settings.autostart:
            return
        if not (app.has_model_for("fill") or app.has_model_for("remove")):
            return

        def run() -> None:
            self.engine = "starting"
            try:
                health = app.check_backend()
                self.engine = "ready" if health.ok else (health.detail or "not running")
            except Exception as err:  # noqa: BLE001 - shown on the bar; a job tries again
                self.engine = describe_error(err)
            app.log.info("warm-up: %s", self.engine)

        self._warm = threading.Thread(target=run, name="openfill-warm-up", daemon=True)
        self._warm.start()

    # status -------------------------------------------------------------------------

    def photocraft(self) -> dict[str, Any]:
        """The active document and its selection, or why there is none."""
        if self.watcher is not None:
            return self.watcher.snapshot()
        try:
            ui = self.client.call("ui.inspect")
            session = ui.get("session") or {}
            d = ui.get("document") or {}
            if not d:
                return {"connected": True, "document": None}
            sel = d.get("selectionBounds") if d.get("hasSelection") else None
            return {
                "connected": True,
                "document": {
                    "name": d.get("name"),
                    "width": d.get("width"),
                    "height": d.get("height"),
                    "mode": d.get("mode"),
                },
                "selection": sel,
                "documentKey": key_for(session.get("active"), d),
                "selectionKey": selection_key(
                    session.get("active"),
                    d.get("name"),
                    d.get("revision"),
                    d.get("width"),
                    d.get("height"),
                    sel,
                    d.get("activeLayer"),
                ),
            }
        except ControlError as err:
            return {"connected": False, "error": str(err)}

    def removal_advice(self, available):
        """Read pixels locally and resolve the result against this panel's visible remover inventory. Automatic where
        this engine has a rated method for the selection that was made (``_automatic``), saying how many repairs it
        makes for a selection of each size (``removal_plan.tip``)."""
        if self.busy() or self.layers:
            return {
                "status": "paused",
                "tip": "Choose a Method to compare another repair, or keep or discard the current result.",
            }
        snapshot = self.photocraft()
        app = self.app_for("remove")
        available = [mid for mid in available if model_visible(app.settings, mid, "remove")]
        first, share = self._automatic(set(available), snapshot)
        if first is not None:
            key = snapshot.get("selectionKey") or ""
            existing = app.settings.remote_fibo
            managed = None if existing else next((i for i in ("lama-big", "mat-places512") if i in available), None)
            tip = (removal_plan.TIP + removal_plan.extra_note(set(available)) if share is None
                   else removal_plan.tip(set(available), _older_name(app, available)))
            if share is not None and not removal_plan.rated(share, set(available)) and _older_name(app, available):
                first = H3_IMAGE_ID   # the older advice's method leads there; the extra method's repair is beside it
            return {
                "status": "ready" if key else "empty",
                "key": key,
                "method": AUTO_REMOVAL,
                "displayMethod": "default" if first == managed else first,
                "source": app.settings.fibo_source if existing else "",
                "tip": tip if key else "Select the object and any shadow you want removed.",
            }
        if app.settings.remote_fibo and H3_IMAGE_ID in available and model_visible(app.settings, H3_IMAGE_ID, "remove"):
            key = snapshot.get("selectionKey") or ""
            return {
                "status": "ready" if key else "empty",
                "key": key,
                "method": H3_IMAGE_ID,
                "displayMethod": H3_IMAGE_ID,
                "source": app.settings.fibo_source,
                "tip": H3_TIP if key else "Select the object and any shadow you want removed.",
            }
        result = self.advice_sampler.request(snapshot)
        if result["status"] == "ready":
            existing = app.settings.remote_fibo
            result.update(recommend(result.pop("features"), available, existing))
            result["source"] = app.settings.fibo_source if existing else ""
        return result

    def _automatic(self, available, snapshot: dict[str, Any] | None = None) -> tuple[str | None, float | None]:
        """(the method Automatic starts with on this engine, the share of the picture it was planned for), or (None, ...)
        where the older advice applies. Where the rated methods installed here make the rated plan for every size of
        selection, the share is None, as in 0.27.0. Elsewhere the selection that was made decides, by its bounds until
        the removal reads the selection itself (``_remove_auto``)."""
        first = removal_plan.first_method(available)
        if first is not None:
            return first, None
        share = selection_share(self.photocraft() if snapshot is None else snapshot)
        return (None if share is None else removal_plan.first_method(available, share)), share

    def selection_preview(self, key, *, show_mask=False, read=True):
        """Select's preview of ``key``. With ``read`` False nothing is read in PhotoCraft (``Selection.capture``)."""
        with self._operation_lock:
            if self.busy() or self.layers:
                raise RuntimeError("Finish the current job and keep or discard its choices before selecting.")
            return self.selection.capture(key, show_mask=show_mask, read=read)

    # jobs -------------------------------------------------------------------------------

    def busy(self) -> bool:
        return getattr(self, "_switching", False) or (self._thread is not None and self._thread.is_alive())

    def app_for(self, mode):
        return self.routes.app_for(mode) if hasattr(self, "routes") else self.app

    def cloud_status(self):
        return self.cloud.status()

    def configure_cloud(self, payload):
        with self._operation_lock:
            if self.busy() and payload != {"enabled": False}:
                raise RuntimeError("Wait for the current job to finish before changing cloud providers.")
            return self.cloud.configure(payload)

    def configure_engines(self, enabled, routes):
        if not self._operation_lock.acquire(blocking=False):
            raise RuntimeError("OpenFill is reading the canvas or checking an engine. Try again in a moment.")
        try:
            if self.busy():
                raise RuntimeError("Wait for the current job to finish before changing its engines.")
            return self.routes.save(enabled, routes)
        finally:
            self._operation_lock.release()

    def add_server(self, name, address):
        with self._operation_lock:
            source = self.routes.add_server(name, address)
        return {"id": source.id, "name": source.label, "address": source.address}

    def find_servers(self):
        from .server_discovery import discover

        if not self._discovery_lock.acquire(blocking=False):
            raise RuntimeError("A server search is already running.")
        try:
            return discover(tuple(self.routes.sources.values()))
        finally:
            self._discovery_lock.release()

    def _hold(self, wait: float) -> None:
        """Take the operation lock for a check: at once, or within ``wait`` seconds (a canvas read ends meanwhile)."""
        lock = self._operation_lock
        if not (lock.acquire(timeout=wait) if wait > 0 else lock.acquire(blocking=False)):
            raise Busy(BUSY)

    def connecting(self) -> str:
        """The computer a connection check is connecting to while only that runs (no job), else ""."""
        if not getattr(self, "_switching", False) or (self._thread is not None and self._thread.is_alive()):
            return ""
        return getattr(self, "_connecting", "") or "the computer"

    def select_source(self, source_id: str, *, wait: float = 0.0) -> dict[str, Any]:
        """Change destinations only between edits, including the connection check. ``wait``: how long to wait for a
        canvas read or another check to end first."""
        self._hold(wait)
        try:
            if self.busy():
                raise RuntimeError("Wait for the current edit to finish before changing its source.")
            self._switching = True
            routes = getattr(self, "routes", None)
            if self.app.settings.remote_fibo:
                found = routes.sources.get(source_id) if routes is not None else None
                self._connecting = getattr(found, "label", "") or ""
                before = engine_link.for_app(self.app)
                old = (self.app.settings.fibo_source, before.label) if before is not None else None
                was_ready = before is not None and before.state() == engine_link.READY
                source = self.app.select_source(source_id)
                target, name, link = self.app, source.label, engine_link.for_app(self.app)
            else:
                target = self.routes.select_shared(source_id)
                name = self.routes.describe()["shared"]
                old, was_ready, link = None, False, None
            self.engine = ""
            self._connecting = name
            started = link.begin_attempt() if link is not None else 0.0
            health = None
            try:
                health = target.check_backend()
            finally:
                if link is not None:
                    link.end_attempt(started, bool(getattr(health, "ok", False)))
            if health.ok:
                self.previous_source = None
            elif old and was_ready and old[0] != source_id:
                self.previous_source = old  # "Back to ..." on the reconnect card
            return {
                "source": source_id,
                "name": name,
                "ok": health.ok,
                "detail": health.detail,
                "device": getattr(health, "device", ""),
            }
        finally:
            self._switching = False
            self._connecting = ""
            self._operation_lock.release()

    def check_backend(self, mode="edit", *, wait: float = 0.0):
        self._hold(wait)
        try:
            if self.busy():
                raise RuntimeError("Wait for the current edit to finish before checking its source.")
            self._switching = True
            app = self.app_for(mode)
            link = engine_link.for_app(app)
            self._connecting = link.label if link is not None else ""
            started = link.begin_attempt() if link is not None else 0.0
            health = None
            try:
                if mode_for(mode) == "select":
                    from openfill.backend import HealthStatus

                    from .wevisone import encoder

                    try:
                        client = self.selection.model._client(app, lambda *_: None, lambda: False)
                        health = HealthStatus(True, f"WeVisOne-VL is available: {encoder(client)}")
                    except Exception as err:
                        health = HealthStatus(False, str(err))
                    return health
                health = app.check_backend()
                return health
            finally:
                if link is not None:
                    link.end_attempt(started, bool(getattr(health, "ok", False)))
        finally:
            self._switching = False
            self._connecting = ""
            self._operation_lock.release()

    def start(self, kind: str, params: dict[str, Any]) -> None:
        if not self._operation_lock.acquire(blocking=False):
            if getattr(self, "_deleting", False):
                raise RuntimeError(PICTURES_DELETING)
            if self._switching:
                raise RuntimeError("Wait for the source connection check to finish.")
            raise RuntimeError("OpenFill is reading the canvas. Try again in a moment.")
        try:
            self._start(kind, params)
        finally:
            self._operation_lock.release()

    def _references_for(self, mode):
        if mode == generate.KIND:
            return self.generate_references
        if mode in ("edit", "fill"):
            return self.references
        raise ValueError("Choose Edit or Generate for reference images.")

    def reference_rows(self, mode="fill"):
        return self._references_for(mode).rows()

    def add_reference_files(self, paths, mode="fill"):
        return self._references_for(mode).add_files(paths)

    def _start(self, kind: str, params: dict[str, Any]) -> None:
        if getattr(getattr(self, "state", None), "held", ""):  # before the busy check, which would only say a job runs
            raise RuntimeError(HELD_FIRST)
        params = dict(params)
        tool = _tool_of(kind, params)
        manual = any(str(params.get(key, "")).startswith("cloud:") for key in ("model", "removal"))
        if manual:
            from . import cloud_jobs

            kind = cloud_jobs.prepare_manual(self, kind, params)
        removing = kind == "fill" and bool(params.get("remove"))
        app = self.app_for(mode_for(kind, removing))
        expected = params.pop("engineSource", None)
        if expected is not None and expected != (app.settings.fibo_source if app.settings.remote_fibo else ""):
            raise ValueError("The engine changed. Review the current mode and try again.")
        if kind == generate.KIND and not str(params.get("prompt", "")).strip():
            raise RuntimeError(generate.PROMPT_NEEDED)
        if kind == generate.KIND:
            count = params.get("variations", 1)
            if type(count) is not int or not 1 <= count <= 5:
                raise ValueError("Choose between one and five pictures.")
            if "ratio" in params or "megapixels" in params:
                generate_size.parse(params.get("ratio"), params.get("megapixels"))
        if not manual and app.settings.remote_fibo and kind not in ("select", generate.KIND):
            if kind != "fill":
                raise RuntimeError("Choose Generate, Select, Edit, or Remove for this ComfyUI source.")
            if removing and params.get("removal", "default") in ("", "default", None):
                shown = {e.id for e in app.installed_models("remove") if model_visible(app.settings, e.id, "remove")}
                params["removal"] = TEXTURE_REMOVAL
                if self._automatic(shown)[0] is not None:
                    params["removal"] = AUTO_REMOVAL  # the rated plan, as the panels' Automatic uses it
                elif H3_IMAGE_ID in shown:
                    params["removal"] = H3_IMAGE_ID
            if not removing and not str(params.get("prompt", "")).strip():
                raise RuntimeError("Describe the desired edit or selected content.")
        _check_scope(params)
        if self.busy():
            raise RuntimeError("A job is already running.")
        if self._dialog_open():  # no job, and no helper tab, while PhotoCraft refuses commands
            raise RuntimeError(DIALOG_FIRST)
        self._sweep()
        if kind == "select":
            if self.layers:
                raise RuntimeError("Keep or discard the current choices before changing the selection.")
            self.selection.validate(params)
            params = {
                k: params[k] for k in ("action", "key", "pixels", "query", "point", "box", "operation", "whole") if k in params
            }
        if removing and "adviceKey" in params:
            key = params["adviceKey"]
            if not key or live_selection_key(self.client) != key:
                raise RuntimeError("The selection changed. Wait for the updated suggestion and press Remove again.")
            visible = []
            if params.get("removal") != TEXTURE_REMOVAL:
                visible = [e.id for e in app.installed_models("remove") if model_visible(app.settings, e.id, "remove")]
            fresh = self.removal_advice(visible)
            if (fresh.get("key"), fresh.get("method"), fresh.get("source")) != (
                key,
                params.get("removal"),
                params.get("adviceSource"),
            ):
                raise RuntimeError("The removal suggestion changed. Review the current Method and press Remove again.")
        use_references = params.get("useReferences", False)
        if not isinstance(use_references, bool):
            raise ValueError("Reference use must be on or off.")
        if use_references and (kind not in ("fill", generate.KIND) or params.get("remove")):
            raise ValueError("Reference images are available for prompted edits and Generate.")
        # Never forward client-supplied bytes. Freeze the correct mode's ordered attachments now.
        params["_reference_images"] = self._references_for(kind).snapshot() if use_references else ()
        if kind == generate.KIND and use_references and not params["_reference_images"]:
            raise ValueError("The Generate references changed. Add a reference or refresh the list.")
        local_removal = removing and params.get("removal") == TEXTURE_REMOVAL
        if not manual and not local_removal and not (kind == "select" and params.get("action") == "grow"):
            # A computer that has just failed to answer gets no job: say why at once instead of waiting on it.
            link = engine_link.for_app(app)
            if (link is not None and link.state() == engine_link.NOT_ANSWERING
                    and link.failed_lately(REFUSE_WITHIN)):
                raise RuntimeError(link.sentence(engine_link.NOT_ANSWERING))
        if removing and (local_removal or app.settings.remote_fibo):
            params.pop("generation_settings", None)
        if removing and not 1 <= int(params.get("variations", 1)) <= 5:
            raise ValueError("Choose between one and five removal variations.")
        if "generation_settings" in params:
            values = validate_generation_settings(params.pop("generation_settings"))
            settings = self.app.settings
            previous = {key: getattr(settings, key) for key in values if getattr(settings, key) != values[key]}
            if previous:
                for key in previous:
                    setattr(settings, key, values[key])
                try:
                    settings.save(self.app.paths.config)
                except OSError:
                    for key, value in previous.items():
                        setattr(settings, key, value)
                    raise
        with self.state.lock:
            self.state.state, self.state.kind, self.state.message, self.state.text = "running", kind, "", "Starting..."
            self.state.title = {
                "select": "Grow selection" if params.get("action") == "grow" else "Object selection",
                "fill": "Object Removal" if params.get("remove") else "Generative Fill",
                "expand": "Generative Expand",
                "txt2img": "Text to Image",
                generate.KIND: generate.TITLE,
            }.get(kind, kind)
            self.state.model = "WeVisOne-VL" if kind == "select" and params.get("action") != "grow" else ""
            self.state.removal_summary = ""
            self.state.notices = []  # a note about one job says nothing about the next
            self.state.stage, self.state.stage_word = (0, 1), "Repair"
            self.state.local_removal = local_removal
            self.state.engine_lost = False
            self._cloud_active = manual  # Cancel must not interrupt an unrelated ComfyUI job.
            self.state.fraction, self.state.started, self.state.finished = 0.0, time.time(), 0.0
            self.state.cancel_requested = False
            self.state.committing = False
            self.state.transfer = None
            self.state.ready, self.state.held, self.state.held_count, self.state.held_name = False, "", 0, ""
            # A new run: its line starts empty, and the tool card's line of the last run goes (canvas_say).
            self.state.serial = getattr(self.state, "serial", 0) + 1
            self.state.tool = tool
            self.state.detail, self.state.actions, self.state.notes, self.state.document = "", [], [], ""
            count = params.get("variations", 1)
            self.state.batch = count if kind == generate.KIND and type(count) is int else 1
            self.state.clear_preview_locked()
        self._job_app = app  # immutable destination for this job, including any cancellation
        self._thread = threading.Thread(target=self._job, args=(kind, params), name="openfill-job", daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        """Stop the running job without ever waiting on its computer: the flag at once, and the computer is told in
        the background (``_stop``), so one that hangs never freezes the toolbars. Only this job's own prompt is
        stopped, on OpenFill's own engine too: never another person's job, never a model download. Finished results
        are never thrown away here: once they are ready, only Discard on the waiting card does that (``decide``)."""
        with self.state.lock:
            if self.state.ready:
                return
            committing = self.state.committing
            local_removal = self.state.local_removal
            selecting = self.state.kind == "select"
            if not committing:
                self.state.cancel_requested = True
                self.state.clear_preview_locked()
        if committing:
            self._notice("The result is being added to PhotoCraft. Use Undo when it finishes to remove the edit.")
            return
        if local_removal or selecting or getattr(self, "_cloud_active", False):
            return  # The scratch fill checks cancellation before the result reaches the document.
        app = getattr(self, "_job_app", self.app)
        backend = getattr(app, "_active_backend", None)
        job = getattr(self, "_thread", None)
        if backend is None or job is None or not job.is_alive():
            return  # nothing was sent to a computer, or the job has already ended
        self._stopping = threading.Thread(target=self._stop, args=(backend,), name="openfill-cancel", daemon=True)
        self._stopping.start()

    @staticmethod
    def _stop(backend) -> None:
        """Remove this job's prompt from its computer's queue and, where the computer can, stop it if it runs."""
        try:
            backend.cancel(stop_running=True)
        except TypeError:  # a backend without the keyword
            try:
                backend.cancel()
            except Exception:  # noqa: BLE001
                pass
        except Exception:  # noqa: BLE001 - the job's own wait also deletes it, and discards a late result
            pass

    def _job(self, kind: str, p: dict[str, Any]) -> None:
        from . import canvas_work, engine_pictures

        request = canvas_work.get_request(p)
        manual = any(str(p.get(key, "")).startswith("cloud:") for key in ("model", "removal"))
        self._cloud_active = manual
        new_image = bool(request and kind == generate.KIND and request.new_image)
        expanding = bool(request and kind == "fill" and request.margins)
        draft = None
        image = None
        made = None  # a new picture the results opened in (_as_new_picture)
        if kind != "select":
            self._last_batch = None  # a run in PhotoCraft: Redo of results an Undo took away no longer brings them back
        app = getattr(self, "_job_app", self.app)
        use_document = not new_image and (kind != "txt2img" or p.get("target") == "layer")
        warming = (
            app is self.app
            and kind != "select"
            and not manual
            and not self.state.local_removal
            and self._warm is not None
            and self._warm.is_alive()
        )
        # The files this job leaves in ComfyUI's folders, deleted at its end where they are on this computer.
        known = engine_pictures.known_sources(self)  # saved servers with an ssh_alias lead to another computer
        job_files, files_token = engine_files.begin(here=lambda url: engine_pictures.on_this_computer(url, known))
        try:
            if warming:
                # A picture that cannot take a new layer is refused now, not once the engine has started (check_mode).
                check = getattr(self.bridge, "check_mode", None)
                shown = self.bridge.active_image() if use_document and check is not None else None
                if shown is not None:
                    check(shown)
                with self.state.lock:
                    self.state.text = "Starting the AI engine (the first time takes about a minute)..."
                # One start of ComfyUI, not two. A helper waits for the start; Cancel ends this wait, not the start.
                warm, started = self._warm, threading.Event()

                def wait_for_start():
                    try:
                        warm.join()
                    finally:
                        started.set()

                threading.Thread(target=wait_for_start, name="openfill-warm-wait", daemon=True).start()
                while not started.wait(0.25):
                    if self.state.cancel_requested:
                        raise GenerationCancelled("cancelled while the AI engine was starting")
            if kind == "select":

                where = outcome.computer_name(app)

                def progress(fraction, message):
                    line = outcome.progress_line(message, computer=where)[1]
                    with self.state.lock:
                        self.state.fraction, self.state.text = fraction, line

                message = self.selection.run(app, p, progress, lambda: self.state.cancel_requested,
                                             self._before_select_commit)
                with self.state.lock:
                    self.state.state, self.state.fraction = "done", 1.0
                    self.state.text = self.state.message = message
                return
            if p.get("adviceKey") and live_selection_key(self.client) != p["adviceKey"]:
                raise RuntimeError("The selection changed before removal started. Review the updated suggestion.")
            if request and request.document and not new_image:
                from .selection import active
                active(self.client, request.document)
            generated_count = 0
            batch_bound = False
            if kind == generate.KIND:
                from . import canvas_recents

                def transfer(label, current=0, count=0):
                    with self.state.lock:
                        self.state.transfer = label, current, count

                def created(images, document=None, layer_ids=()):
                    nonlocal generated_count, batch_bound
                    generated_count = len(images)
                    if request:
                        try:
                            complete = canvas_recents.record(self, images, p["prompt"])
                            if (complete and document is not None and generated_count == len(layer_ids) > 1
                                    and all(type(key) is int for key in layer_ids)
                                    and len(set(layer_ids)) == generated_count):
                                batch_bound = canvas_recents.bind_batch(self, document, layer_ids)
                        except Exception:  # The document was delivered even if a preview failed.
                            self.app.log.debug("Could not attach recent generation previews.", exc_info=True)

                self.bridge.on_transfer = transfer
                self.bridge.on_canvas_image = created
            image = self.bridge.active_image() if use_document else None
            if kind not in ("txt2img", generate.KIND) and image is None:
                raise RuntimeError(NO_PICTURE)
            if image is not None and isinstance(getattr(image, "name", None), str):
                with self.state.lock:
                    self.state.document = image.name  # "In {picture}: …" when another one is in front
            if image is not None and kind != "expand":
                # The job reads its picture, selection and size once and keeps them (PCImage.pinned): what the artist
                # does meanwhile changes nothing it sees, and it is compared with them once, when its results are ready.
                image.pinned = True
            check_mode = getattr(self.bridge, "check_mode", None)  # a bridge without the check reads nothing here
            if image is not None and check_mode is not None:
                check_mode(image)  # a picture that cannot take a new layer stops here, before any work
            # + More: results were waiting. Automatic then stays on this computer, as the card's line says
            # (canvas_cloud.automatic_route), also when their picture was closed and they are forgotten below.
            more = bool(getattr(self, "layers", []))
            # Their picture closed, or the results undone or deleted: the card ends here and the run starts afresh; a
            # result deleted by hand leaves the others. Two pictures that look alike: neither is written to.
            if more and self._follow_now() == "alike":
                raise RuntimeError(TWO_ALIKE)
            previous = list(getattr(self, "layers", []))
            if previous and expanding:
                raise RuntimeError("Keep or discard the current choices before expanding.")
            if previous:
                if kind != "fill" or self._choice_kind != "fill" or image is None:
                    raise RuntimeError("Keep or discard the current choices before starting a different tool.")
                if (image.index, image.name) != (self.image.index, self.image.name):
                    raise RuntimeError("Keep or discard the current choices before generating on another document.")
                image.excluded_layers = tuple(layer.id for layer in previous if layer.id is not None)
            if image is not None and kind in ("fill", "expand", generate.KIND):
                # "This layer and what is below it": fixed here, before any engine time. + More goes on with the first
                # run's layer (the same place, so its results stack above the earlier ones); the panel's is ignored.
                if previous:
                    image.place = getattr(self.image, "place", None)
                elif p.get("scope") == layer_scope.LAYER and hasattr(self.bridge, "layer_place"):
                    image.place = self.bridge.layer_place(image, p.get("layer"), p.get("layerName"))
            base: list[str] | None = None
            if image is not None:
                self.bridge.track(image)
                base = self.bridge.history(image)
            # What the job found, compared once its results are ready (_place): nothing stops it on the way, so a
            # layer click, a new selection or another tab in front never costs finished work. An expand is left out:
            # it changes the canvas itself, round by round.
            revision = self._revision_now(image) if image is not None and kind != "expand" else None
            start = self._picture_now(image, revision, base) if revision is not None else None
            if p.get("adviceKey") and live_selection_key(self.client) != p["adviceKey"]:
                raise RuntimeError("The selection changed before removal started. Review the updated suggestion.")
            if previous and not self._batch_intact(base, revision):
                raise RuntimeError(PICTURE_CHANGED)
            seed = int(p.get("seed", -1))
            variations = int(p.get("variations", 1))
            model = str(p.get("model") or "active")
            if expanding:
                draft = canvas_work.render(self, image, app, p, seed, variations, model, request)
            cloud_generated = False
            cloud_layers = None
            if kind == generate.KIND and (manual or (model == generate.AUTO and not p.get("_reference_images"))):
                from . import cloud_jobs

                cloud_generated, model = cloud_jobs.generation(self, app, image, p, seed, variations)
                if manual and not cloud_generated:
                    raise RuntimeError("The selected cloud model did not produce an image.")
            elif (kind == "fill" and not expanding and not p.get("remove")
                  and (manual or (model == AUTO_EDIT and not more))):
                from . import cloud_jobs

                cloud_layers = cloud_jobs.fill(self, app, image, p, seed, variations)
                if manual and not cloud_layers:
                    raise RuntimeError("The selected cloud model did not produce an edit.")
            if draft is not None:
                layers = draft.pending
            elif cloud_generated:
                layers = []
            elif cloud_layers is not None:
                layers = cloud_layers
                with self.state.lock:
                    self.state.removal_summary = _joined([layer.label for layer in layers], "edits")
            elif kind == "fill" and p.get("remove"):
                layers = self._remove(image, p, seed, variations, more=more)
                if p.get("removal") == AUTO_REMOVAL and not getattr(self, "_removal_older", ""):
                    with self.state.lock:
                        self.state.removal_summary = _joined([layer.label for layer in layers])
                elif 0 < len(layers) < variations:
                    label = "repair" if len(layers) == 1 else "repairs"
                    with self.state.lock:
                        self.state.removal_summary = (
                            f"{variations} requested; {len(layers)} distinct {label} for this selection."
                        )
            elif kind == "fill" and (outpainted := self._outpaint(image, app, p, seed, variations, model)) is not None:
                layers = outpainted
            elif kind == "fill" and model == AUTO_EDIT:
                layers = self._edit_auto(
                    image,
                    app,
                    str(p.get("prompt", "")),
                    str(p.get("negative", "")),
                    None if app.settings.remote_fibo and p.get("strength") is None else float(p.get("strength", 1.0)),
                    seed,
                    variations,
                    local_alternative=not previous and not p.get("_reference_images"),
                )
                with self.state.lock:
                    self.state.removal_summary = _joined([layer.label for layer in layers], "edits")
            elif kind == "fill":
                references = p.get("_reference_images", ())
                layers = app.generative_fill(
                    image,
                    str(p.get("prompt", "")),
                    str(p.get("negative", "")),
                    variations,
                    None if app.settings.remote_fibo and p.get("strength") is None else float(p.get("strength", 1.0)),
                    seed,
                    model,
                    remove=bool(p.get("remove")),
                    **({"reference_images": references} if references else {}),
                )
            elif kind == "expand":
                layers = app.generative_expand(
                    image,
                    str(p.get("prompt", "")),
                    str(p.get("negative", "")),
                    int(p.get("left", 0)),
                    int(p.get("top", 0)),
                    int(p.get("right", 0)),
                    int(p.get("bottom", 0)),
                    variations,
                    seed,
                    model,
                )
            elif kind == "txt2img":
                app.text_to_image(
                    image,
                    str(p.get("prompt", "")),
                    str(p.get("negative", "")),
                    int(p.get("width", 0)),
                    int(p.get("height", 0)),
                    variations,
                    seed,
                    model,
                    str(p.get("target", "image")),
                )
                layers = []
            elif kind == generate.KIND:
                references = p.get("_reference_images", ())
                if model in ("active", generate.AUTO):
                    shown = [e.id for e in app.installed_models(generate.CAPABILITY)
                             if model_visible(app.settings, e.id, generate.KIND)
                             and (not references or generate_reference_limit(e) >= len(references))]
                    if references and not shown:
                        raise RuntimeError("No visible generator supports this many references. "
                                           "Remove a reference or show another model in Generate.")
                    if model == generate.AUTO:
                        model = generate.choose(shown, str(p.get("prompt", "")))
                        if not model:
                            raise RuntimeError("No visible generator for Automatic. Pick a model in Generate.")
                        app.log.info("auto generate: %s", model)
                    else:
                        model = generate.default_model(shown) or model
                # Automatic can choose a different local model after cloud advice or an inventory change.
                # Older width/height-only clients keep their exact requested document dimensions.
                if image is None and "ratio" in p:
                    size = generate_size.resolve(app, model, p["ratio"], p["megapixels"])
                    p.update(width=size["width"], height=size["height"])
                app.text_to_image(
                    image,
                    str(p.get("prompt", "")),
                    str(p.get("negative", "")),
                    int(p.get("width", 0)),
                    int(p.get("height", 0)),
                    variations,
                    seed,
                    model,
                    generate.KIND,
                    **({"reference_images": references} if references else {}),
                )
                layers = []
            else:
                raise RuntimeError(f"unknown job {kind}")
            done_text = self.state.text or "Done"
            if image is not None:
                # From here the results are finished: Cancel and Esc no longer drop them (a Cancel pressed before is
                # still honoured), and they go where the artist says (_deliver).
                self._mark_ready()
                adding = transfer if kind == generate.KIND else None
                job_image = image
                image, base, previous, note, opened = self._deliver(
                    kind, image, draft, start, base, previous, layers, request.margins if draft is not None else None,
                    adding)
                if image is not job_image:
                    made = image
                    if note:
                        done_text = note
                        self._notice(note)
                if not opened:
                    if layers and not previous and kind in ("fill", "expand"):
                        # First, so that the History and revision Keep and + More compare already include it.
                        self._hide_outline(image)
                    original_base = self._job_base if previous else []
                    self._job_base, self._expected_history, self._collapsed = [], [], False
                    self._expected_revision = None
                    dropped = self._one_step(image, base)
                    if previous and self._expected_history:
                        if dropped is None or len(original_base) - dropped < 1:  # the batch's first state fell off
                            self._job_base, self._expected_history, self._expected_revision = [], [], None
                        else:
                            self._job_base = original_base[dropped:]
                    if kind == generate.KIND:
                        results = getattr(image, "layers", ())
                        created(results, image, tuple(getattr(layer, "id", None) for layer in results))
                if made is not None:
                    draft = None  # the results went into a picture of their own: no expand of the closed one
            if kind == generate.KIND and variations > 1 and generated_count:
                done_text = (f"{generated_count} pictures made." if generated_count == variations
                             else f"{generated_count} of {variations} pictures made.")
                if batch_bound:
                    done_text += " Choose a thumbnail in Recent, or switch layers in PhotoCraft."
                elif generated_count > 1:
                    done_text += " Switch layers in PhotoCraft to see them."
                self._notice(done_text)
            if previous and image is not None and self.image is not None and self.image is not image:
                image.anchors |= getattr(self.image, "anchors", set())  # the batch's earlier results tell it apart too
            self.image = image
            self.layers = previous + list(layers or [])
            self._suspect = 0
            if image is not None and self.layers:
                self._make_review(image, job_image, previous, made is not None and expanding)
            elif not self.layers:
                self.review = None
            choice_kind = "expand" if draft is not None else kind
            self._choice_kind = choice_kind if self.layers else ""
            if kind == "fill" and p.get("remove") and not previous:
                # Repairs Automatic left to the older advice's method (_remove_auto) are not Automatic's in this log.
                self._choice_info = {"automatic": p.get("removal") == AUTO_REMOVAL and not getattr(self, "_removal_older", ""),
                                     "share": getattr(self, "_removal_share", None), "cast": getattr(self, "_cast_words", "")}
            elif kind == "fill" and not previous:
                self._choice_info = {"edit": True, "automatic": model == AUTO_EDIT,
                                     "share": getattr(self, "_edit_share", None) if model == AUTO_EDIT else None}
            elif kind == "fill" and p.get("remove") and p.get("removal") != AUTO_REMOVAL:
                # A repair added with a method the artist picked (+ More): the log must not credit it to Automatic.
                info = getattr(self, "_choice_info", None)
                if isinstance(info, dict):
                    info.setdefault("by_hand", []).extend(range(len(previous), len(self.layers)))
            if kind == "fill" and not previous and self._choice_info.get("automatic") and self.state.started:
                # Keep only aggregate timings for this batch. Never store preview bytes or the request.
                # Measured when the results were finished: the time the artist took to answer a question is not in it.
                ready_at = getattr(self, "_ready_at", None) or time.time()
                self._choice_info["ready_ms"] = max(0, round((ready_at - self.state.started) * 1000))
                if self.state.candidate_at is not None:
                    first = self.state.candidate_at - self.state.started
                    self._choice_info["preview_ms"] = max(0, round(first * 1000))
            with self.state.lock:
                self.state.state = "done"
                self.state.fraction = 1.0
                self.state.text = self.state.message = done_text
                self.state.variations = [layer.name for layer in self.layers]
                self.state.variation_labels = [layer.label for layer in self.layers]
                self.state.variation_figures = [sharpness.figure(getattr(item, "drawn", None)) for item in self.layers]
                review = getattr(self, "review", None)
                self.state.spot = review.spot if isinstance(review, spot.Review) and self.layers else None
                if not previous:
                    self.state.variation_set += 1
                    self.state.shown = 0
        except BaseException as err:  # noqa: BLE001 - reported on the page
            cancelled = isinstance(err, GenerationCancelled) or self.state.cancel_requested
            self.app.log.warning("job %s failed: %s\n%s", kind, err, traceback.format_exc())
            lost = not cancelled and not manual and not self.state.local_removal and self._engine_lost(app, err)
            told = None
            if not cancelled:
                try:
                    told = outcome.explain(err, tool=getattr(self.state, "tool", ""), app=app,
                                           committing=self.state.committing)
                    self.app.log.info("told %r", told.text)
                except Exception:  # noqa: BLE001 - the words must never hide the failure itself
                    self.app.log.warning("could not explain the failure", exc_info=True)
            with self.state.lock:
                self.state.state = "cancelled" if cancelled else "error"
                self.state.clear_preview_locked()
                self.state.detail = told.detail if told is not None else ""
                self.state.actions = list(told.actions) if told is not None else []
                if isinstance(err, ResultsDiscarded):
                    self.state.message = DISCARDED
                elif cancelled:
                    self.state.message = "Cancelled - the image was left unchanged."
                elif lost:
                    self.state.message = f"{app.source_label()} stopped answering. Nothing was changed."
                    self.state.engine_lost = True
                    self.state.actions = ["computer", "again"]
                elif isinstance(err, NothingSelected):  # the core's message names GIMP's tools
                    self.state.message = REMOVE_SELECTION if p.get("remove") else NO_SELECTION
                elif kind == "select" and isinstance(err, ValueError) and not _cannot_select(err):
                    self.state.message = str(err)
                elif isinstance(err, PictureGone):  # nothing went into any picture
                    self.state.message = CLOSED_DURING_JOB
                elif isinstance(err, PicturesAlike):
                    self.state.message = TWO_ALIKE_JOB
                elif isinstance(err, layer_scope.LayerRefused):  # the layer choice: its own sentence, nothing changed
                    self.state.message = str(err)
                elif told is not None:
                    self.state.message = told.text
                else:
                    self.state.message = describe_error(err)
        finally:
            self._cloud_active = False
            self._ready_at = None
            if kind == generate.KIND:
                self.bridge.on_canvas_image = None
                self.bridge.on_transfer = None
            for picture in {id(p): p for p in (image, made) if p is not None}.values():
                self.bridge.discard(picture)  # whatever did not reach the document is dropped
            self._sweep()  # helper tabs a refused close left open
            with self.state.lock:
                self.state.finished = time.time()
                self.state.committing = False
                self.state.transfer = None
                self.state.ready, self.state.held, self.state.held_count = False, "", 0
                self.state.held_name, self.state.held_choices = "", ()
            engine_files.end(files_token)
            self._clean_engine_files(job_files)

    def _clean_engine_files(self, job: engine_files.Job) -> None:
        """Delete what the job left in ComfyUI's folders on this computer (``engine_files.clean_up``): its uploads in
        temp/openfill and its results in output/openfill. It runs in the job's thread before ``busy()`` turns false,
        so the next job's identical upload is never deleted. With Debug on, the files stay for inspection."""
        if not job.entries:
            return
        log = getattr(self.app, "log", None)
        try:
            if not getattr(self.app.settings, "debug", False):
                engine_files.clean_up(job, log=log)
        except Exception as err:  # noqa: BLE001 - what stays goes when ComfyUI starts again, or with Delete them
            if log is not None:  # the kind of error only: its text may name a file
                log.warning("could not delete the job's files in ComfyUI's folders: %s", type(err).__name__)

    # what OpenFill keeps on the computers ---------------------------------------------------------------------

    def old_pictures(self) -> dict[str, Any]:
        """What OpenFill keeps in ComfyUI's folders on this computer, and where else it sent pictures
        (``engine_pictures.report``). Read-only apart from a tiny probe picture."""
        from . import engine_pictures

        return engine_pictures.report(self)

    def delete_old_pictures(self) -> dict[str, Any]:
        """Delete the old pictures in ComfyUI's openfill folders on this computer, never during a job, and start no
        job meanwhile (``engine_pictures.delete``)."""
        from . import engine_pictures

        if not self._operation_lock.acquire(blocking=False):
            raise RuntimeError("OpenFill is reading the canvas or checking an engine. Try again in a moment.")
        try:
            if self.busy():
                raise RuntimeError(PICTURES_BUSY)
            self._switching = self._deleting = True
            return engine_pictures.delete(self)
        finally:
            self._switching = self._deleting = False
            self._operation_lock.release()

    def pictures_soon(self, done, *, delete: bool = False) -> None:
        """``old_pictures``, or with ``delete`` ``delete_old_pictures``, in a thread of its own, as the Computer card
        must not wait for the engines. ``done`` gets the answer, or the exception, in that thread."""
        def run() -> None:
            try:
                answer = self.delete_old_pictures() if delete else self.old_pictures()
            except Exception as err:  # noqa: BLE001 - the card says what it means
                answer = err
            done(answer)

        threading.Thread(target=run, name="openfill-pictures", daemon=True).start()

    @staticmethod
    def _engine_lost(app, err: BaseException) -> bool:
        """Whether a job failed because its computer stopped answering, not because of the picture or the model: the
        computer's link says it does not answer, or a request there has just failed without an answer and a quick look
        gets none either. OpenFill's own engine, the picture and refused workflows never count."""
        if not isinstance(err, (BackendUnavailable, ComfyApiError, OSError)):
            return False
        link = engine_link.for_app(app)
        if link is None:
            return False
        if link.state() == engine_link.NOT_ANSWERING:
            return True
        if not link.failing():
            return False  # every request there was answered: the job's own error
        cause: BaseException | None = err
        for _ in range(4):
            if cause is None:
                break
            if isinstance(cause, ComfyApiError):
                if cause.status:
                    return False  # the computer answered, with an error of its own
                break
            cause = cause.__cause__
        return not link.probe()

    def _begin_commit(self) -> None:
        """Atomically accept a late cancel or enter the indivisible history commit."""
        with self.state.lock:
            if self.state.cancel_requested:
                raise GenerationCancelled("cancelled before the result was added to PhotoCraft")
            self.state.committing = True

    # finished results: never thrown away without the artist's word -------------------------------------------------

    def _answer_event(self) -> threading.Event:
        event = self.__dict__.get("_answer")
        if event is None:
            event = self._answer = threading.Event()
        return event

    def _mark_ready(self) -> None:
        """The results are finished: honour a Cancel pressed before this, else from now on only Discard drops them."""
        with self.state.lock:
            if self.state.cancel_requested:
                raise GenerationCancelled("cancelled before the result was added to PhotoCraft")
            if not self.state.ready:
                self.state.ready = True
                self._ready_at = time.time()

    def _dialog_open(self) -> bool:
        """Whether PhotoCraft shows a dialog now (``PhotoCraftBridge.dialog_open``); a bridge without the look: no."""
        if getattr(type(getattr(self, "bridge", None)), "dialog_open", None) is None:
            return False
        try:
            return self.bridge.dialog_open() is True
        except Exception:  # noqa: BLE001 - not proof of a dialog
            return False

    def _sweep(self) -> None:
        """Close the helper tabs a refused close left open (``PhotoCraftBridge.sweep``), as a best effort."""
        if getattr(type(getattr(self, "bridge", None)), "sweep", None) is None:
            return
        try:
            self.bridge.sweep()
        except Exception as err:  # noqa: BLE001 - tried again after the next job
            log = getattr(getattr(self, "app", None), "log", None)
            if log is not None:
                log.debug("could not close the helper tabs left open: %s", err)

    def _hold_results(self, reason: str, n: int, name: str, choices: tuple, text: str) -> threading.Event:
        event = self._answer_event()
        with self.state.lock:
            event.clear()
            self._choice = ""
            self.state.held, self.state.held_count, self.state.held_name = reason, n, name
            self.state.held_choices, self.state.text = tuple(choices), text
            self.state.transfer, self.state.committing = None, False
        return event

    def _release(self) -> None:
        with self.state.lock:
            self.state.held, self.state.held_choices = "", ()

    def _wait_while_dialog(self, text: str, *, held: bool = True) -> None:
        """While PhotoCraft shows a dialog it refuses commands: wait, saying ``text``. ``held`` (the results are
        finished): the waiting card offers Discard. Before that, Cancel still stops the job."""
        if not self._dialog_open():
            return
        with self.state.lock:
            before = self.state.text
            n, name = self.state.held_count or getattr(self, "_ready_n", 1), self.state.held_name
        event = None
        if held:
            event = self._hold_results("dialog", n, name, ("discard",), text)
        else:
            with self.state.lock:
                self.state.text = text
        try:
            while self._dialog_open():
                if event is None:
                    time.sleep(0.5)
                elif event.wait(0.5) and self._choice == "discard":
                    raise ResultsDiscarded("discarded while a dialog was open")
                if not self.state.ready and self.state.cancel_requested:
                    raise GenerationCancelled("cancelled while a dialog was open")
        finally:
            if held:
                self._release()
            with self.state.lock:
                self.state.text = before

    def _dialog_gate(self) -> None:
        """``PhotoCraftBridge.before_helpers``: in the job's own thread, wait while a dialog is open before a helper tab
        is opened, so none is left that PhotoCraft will not close. Other threads (the cards' previews) go on."""
        if threading.current_thread() is not getattr(self, "_thread", None):
            return
        if self.state.ready:
            self._wait_while_dialog(READY_WAIT(getattr(self, "_ready_n", 1)))
        else:
            self._wait_while_dialog(GOING_ON_WAIT, held=False)

    def _before_new_picture(self) -> None:
        """``PhotoCraftBridge.before_open``: a new picture is the commit of Generate's New image and of results that
        open in a picture of their own. They are finished: wait while a dialog is open, then go in."""
        self._mark_ready()
        self._wait_while_dialog(READY_WAIT(getattr(self, "_ready_n", 1)))
        self._begin_commit()

    def _before_select_commit(self) -> None:
        """Select's commit (``Selection.run``): the pick is ready; wait while a dialog is open, then load it."""
        self._mark_ready()
        self._wait_while_dialog(SELECTION_WAIT)
        self._begin_commit()

    def _ask(self, reason: str, n: int, name: str, choices: tuple | None = None) -> str:
        """Hold the finished results and ask the artist (``QUESTIONS``) until ``decide`` answers. The job's thread
        waits, so every tool stays locked (``busy``). Returns "add", "new" or "discard"."""
        choices = tuple(choices or CHOICES[reason])
        event = self._hold_results(reason, n, name, choices, QUESTIONS[reason](n))
        log = getattr(getattr(self, "app", None), "log", None)
        if log is not None:
            log.info("results held: %s (%d)", reason, n)
        try:
            event.wait(getattr(self, "ASK_TIMEOUT", None))
            with self.state.lock:
                return self._choice or "discard"
        finally:
            self._release()

    def decide(self, choice: str) -> None:
        """The artist's answer on the waiting card or the browser page. The first answer counts."""
        with self.state.lock:
            if not self.state.held or choice not in self.state.held_choices:
                raise RuntimeError(NOTHING_WAITING)
            event = self._answer_event()
            if event.is_set():
                return
            self._choice = choice
            event.set()

    def _picture_now(self, image: PCImage, revision: int, base: list | None) -> dict | None:
        """What a job found in its picture (``PhotoCraftBridge.picture_state``), to compare with when its results are
        ready (``_what_changed``). None for a bridge without the read, or when it fails: then nothing is compared."""
        if getattr(type(self.bridge), "picture_state", None) is None:
            return None
        try:
            found = self.bridge.picture_state(image)
        except Exception:  # noqa: BLE001 - nothing known: nothing is compared, the commit checks the picture itself
            return None
        if not isinstance(found, dict) or found.get("where") != "here":
            return None
        found["revision"] = revision
        if isinstance(base, list):
            found["history"] = list(base)
        return found

    def _what_changed(self, image: PCImage, start: dict | None) -> str:
        """How the job's picture differs from what it found: "closed", "alike" (it cannot be told from another),
        "resized", "changed" (a step outside the selection tools and OpenFill's own pick, or an Undo), or "". A layer
        click, a new selection, a Deselect and another tab in front are no change. A failed read is not one either:
        the commit checks the picture again."""
        if start is None:
            return ""
        try:
            now = self.bridge.picture_state(image)
        except Exception:  # noqa: BLE001 - a failed read is not proof of a change
            return ""
        if not isinstance(now, dict):
            return ""
        where = now.get("where")
        if where in ("gone", "alike"):
            return "closed" if where == "gone" else "alike"
        if (now.get("width"), now.get("height")) != (start.get("width"), start.get("height")):
            return "resized"
        added = history_steps(start.get("history") or [], now.get("history") or [])
        if added and any(step in MENU_LABELS for step in added) and getattr(self, "watcher", None) is not None:
            # A pick of OpenFill's entry the watcher has not taken out yet: wait for it once, so the results do not go
            # in above the pick's step, where the watcher can no longer take it out.
            time.sleep(PICK_SETTLE)
            try:
                now = self.bridge.picture_state(image)
            except ControlError:
                return ""
            added = history_steps(start.get("history") or [], now.get("history") or [])
        if added is None or any(step not in BENIGN_STEPS for step in added):
            return "changed"
        if added or now.get("active") != start.get("active"):
            return ""
        # No step, the same active layer, yet the revision moved: an Undo followed by a step of the same name. A pick
        # of OpenFill's entry that the watcher has not taken out yet is waited for once.
        if self._revision_now(image) != start.get("revision"):
            if getattr(self, "watcher", None) is None:
                return "changed"
            time.sleep(PICK_SETTLE)
            if self._revision_now(image) != start.get("revision"):
                return "changed"
        return ""

    def _deliver(self, kind, image, draft, start, base, previous, layers, margins, transfer):
        """Put the finished results where the artist wants them. Returns (picture, its History before, the earlier
        results still in review, a note, whether Generate's results opened a picture of their own).

        Nothing changed that matters: into the job's picture, as before. The picture really changed: asked whether to
        add them anyway. It was closed, changed size or cannot be told from another: asked whether to open them as a
        new picture, the picture as the job found it with the results on it; Generate, which takes nothing from the
        picture, opens one without asking, and goes on top of a picture that only changed. A refused copy: asked to try
        again. The question waits in the job's thread, and only Discard drops the results."""
        source = draft if draft is not None else image
        pending = getattr(source, "pending", None)
        n = (len(pending) if isinstance(pending, list) else 0) or (len(layers) if isinstance(layers, list) else 0) or 1
        self._ready_n = n
        with self.state.lock:
            self.state.held_count, self.state.held_name = n, str(getattr(image, "name", "") or "")
        generated = kind in (generate.KIND, "txt2img")
        self._wait_while_dialog(READY_WAIT(n))
        reason = self._what_changed(image, start)
        target, framed, renamed = image, False, False
        while True:
            if reason and generated and target is image:
                if reason == "changed":
                    reason = ""  # on top, with the selection it copied at the start
                elif reason in NEW_PICTURE:
                    return self._generated_as_new_picture(image, reason), None, [], NEW_PICTURE[reason](n), True
            if reason:
                choices = CHOICES[reason]
                if reason == "blocked" and framed:
                    choices = ("add", "discard")  # the canvas has grown: try again, or let the results go
                if not self._can_open(source):
                    choices = tuple(c for c in choices if c != "new") or ("discard",)
                choice = self._ask(reason, n, getattr(image, "name", ""), choices)
                if choice == "discard" and framed:
                    raise RuntimeError(FRAME_LEFT)  # the canvas has grown: not "nothing was changed"
                if choice == "discard":
                    raise ResultsDiscarded(f"discarded by the artist ({reason})")
                if choice == "new":
                    target, previous, draft = self._as_new_picture(image, source), [], None
                    source, base = target, self.bridge.history(target)
                    if renamed:  # numbered and hidden to follow earlier results that went with the closed picture
                        for number, layer in enumerate(layers or ()):
                            layer.visible = number == 0
                elif reason == "changed":
                    again = self._what_changed(image, start)
                    if again in ("closed", "alike", "resized"):
                        reason = again  # closed or resized while the question waited: asked again
                        continue
            reason = ""
            self._begin_commit()
            if previous and not renamed:
                renamed = True
                for number, layer in enumerate(layers or (), start=len(previous) + 1):
                    label = re.sub(r" \(\d+\)$", "", layer.name)
                    layer.name = f"{label} ({number})"
                    layer.visible = False
            with self.state.lock:
                self.state.text = "Adding the result to PhotoCraft..."
            if transfer is not None:
                count = len(getattr(target, "layers", ()))
                transfer(f"Adding {count} layers to PhotoCraft…" if count > 1 else "Adding layer to PhotoCraft…")
            try:
                self._commit_when_free(target, draft, margins, n)
            except (PictureGone, PicturesAlike) as err:
                if target is not image:
                    raise
                reason = "alike" if isinstance(err, PicturesAlike) else "closed"
                continue
            except _NotTaken as err:
                framed = framed or err.framed
                reason = "blocked"
                continue
            if transfer is not None:
                transfer("Finishing in PhotoCraft…")
            return target, base, previous, "", False

    def _commit_when_free(self, target, draft, margins, n: int) -> None:
        """The results into ``target`` (``draft``: an Expand's frame), waiting while PhotoCraft shows a dialog and
        trying again a few times when it refuses the copy because of one it does not list. A try again never copies a
        result twice: results stay pending until they are in, and a copy refused afterwards only takes the ids
        (``PCImage.landed``). Raises _NotTaken when PhotoCraft still did not take them."""
        from . import canvas_work

        for attempt in range(COMMIT_TRIES):
            self._wait_while_dialog(READY_WAIT(n))
            self._sweep()
            try:
                if draft is not None:
                    canvas_work.commit_frame(self.bridge, target, draft, margins)
                else:
                    self.bridge.finish(target)  # the results reach the document here, in one step
                return
            except (PictureGone, PicturesAlike):
                raise
            except canvas_work.FrameNotFinished as err:
                if not PhotoCraftBridge.modal(err.__cause__) or attempt == COMMIT_TRIES - 1:
                    raise _NotTaken(str(err), framed=True) from err
            except (ControlError, BridgeError) as err:
                if not PhotoCraftBridge.modal(err) or attempt == COMMIT_TRIES - 1:
                    self.app.log.warning("PhotoCraft did not take the results: %s", err)
                    raise _NotTaken(str(err), framed=bool(getattr(draft, "framed", False))) from err
            time.sleep(0.5)

    @staticmethod
    def _can_open(source) -> bool:
        """Whether the job kept a copy of its picture to open the results on (``PhotoCraftBridge.open_as_picture``)."""
        kept = getattr(source, "_snapshot", None)
        return isinstance(kept, tuple) and len(kept) == 3 and kept[1] is not None

    def _as_new_picture(self, image: PCImage, source: PCImage) -> PCImage:
        """Open the picture as the job found it (``source``'s kept copy: an Expand's frame) as a new picture, and move
        the finished results to it. Earlier results (+ More) went with the closed picture."""
        stem = re.sub(r"\.[A-Za-z0-9]{1,8}$", "", str(getattr(image, "name", "") or "Picture"))
        made = self.bridge.open_as_picture(source, f"{stem} with results")
        moved = list(source.pending)
        made.pending, made.pending_group = moved, source.pending_group
        made.layers = list(moved)
        made.rgb_profile = getattr(source, "rgb_profile", None) or made.rgb_profile
        source.pending, source.pending_group = [], ""
        for picture in {id(p): p for p in (image, source)}.values():
            picture.layers = [layer for layer in picture.layers if layer not in moved]
        return made

    def _generated_as_new_picture(self, image: PCImage, reason: str) -> PCImage:
        """Generate's results, whose picture was closed or changed size, as a new picture: each result as it was drawn,
        the first visible (``PhotoCraftBridge.new_image_from_pngs``, which records them in Recent as well)."""
        pending = list(image.pending)
        if not pending:
            raise RuntimeError(CLOSED_DURING_JOB)
        pictures = [png.encode(layer.origin.width, layer.origin.height, layer.rgba, 4) for layer in pending]
        name = image.pending_group or re.sub(r" \(\d+\)$", "", pending[0].name)
        image.pending, image.pending_group = [], ""
        image.layers = [layer for layer in image.layers if layer not in pending]
        self.app.log.info("generated results opened as a new picture: %s", reason)
        return self.bridge.new_image_from_pngs(pictures, name, None)

    def _revision_now(self, image: PCImage) -> int:
        """The document's revision less how far picks of OpenFill's menu entry moved it (the step a pick leaves and its
        deletion, ``menu.Watcher.own_revisions``): what the artist and OpenFill's jobs did to it. Every revision a job,
        Keep or More compares is read this way, so a pick made to bring the panel forward changes none of them."""
        revision = self.bridge._revision(image)   # first: finding the document again updates its tab index
        watcher = getattr(self, "watcher", None)
        own = watcher.own_revisions(image.index, image.name) if watcher is not None else 0
        return revision - own if own else revision

    def _check_document(self) -> None:
        """Between the steps of a job (after the shadow look-up, before each method or model of an automatic one): stop
        it when Cancel was pressed. What the artist does in the picture meanwhile never stops it: the job works on its
        own copy of the picture (``PCImage.pinned``), every model of an Automatic job runs, and the picture is compared
        once, when the results are ready (``_deliver``). So no finished or paid result is dropped on the way."""
        if self.state.cancel_requested:
            raise GenerationCancelled("cancelled between the steps of the job")

    # Remove values of older menus (saved in the panel's settings): LaMa or MAT alone, and the
    # two-pass "LaMa + a generation model", which LaMa at full resolution replaced.
    OLD_REMOVALS = {"lama": "lama-big", "mat": "mat-places512"}

    def _remove(self, image: PCImage, p: dict[str, Any], seed: int, variations: int, *,
                more: bool | None = None) -> list:
        """Stage texture or model-based removal through the usual variation and commit path. ``more``: results were
        waiting when the job started (+ More), so Automatic stays on this computer. By default, while results wait."""
        if more is None:
            more = bool(getattr(self, "layers", []))
        app = getattr(self, "_job_app", self.app)
        how = str(p.get("removal") or "default")
        self._removal_share, self._removal_older = None, ""
        self._cast_words, self._cast_missed = "", ""
        self._cast_looked, self._cast_computer = "", outcome.THIS
        manual = how.startswith("cloud:")
        if p.get("cast", True):
            if manual:
                self._noted(cast.CLOUD_NO_SHADOW, "warn")
            else:
                self._take_cast_along(image, app, how)
            if how == AUTO_REMOVAL:
                self._take_rim_along(image, automatic=True)
            else:
                self._take_rim_along(image)
            self._check_document()  # the look-up can take a while, an engine start more
        if manual:
            from . import cloud_jobs

            layers = cloud_jobs.fill(self, app, image, p, seed, variations, removing=True)
            if not layers:
                raise RuntimeError("The selected cloud model did not produce a repair.")
        elif how == AUTO_REMOVAL:
            from . import cloud_jobs

            layers = None
            if not more:
                layers = cloud_jobs.fill(self, app, image, p, seed, variations, removing=True)
            if layers is None:
                layers = self._remove_auto(image, app, seed, variations)
        else:
            layers = self._remove_with(image, app, how, seed, variations)
        # Both when the look-up was skipped and the rim step still took the object's edge: the rim's words then say
        # only what it took (RIM_ONLY_WORDS), and the shadow the look-up would have found stays.
        if self._cast_missed:
            # Grey when the computer cannot run Select at all: every removal says so, as one quiet line.
            self._noted(cast.missed(self._cast_missed, self._cast_computer),
                        "info" if self._cast_missed == "model" else "warn")
        if self._cast_words:
            self._noted(cast.notice(self._cast_words), "done")
        elif p.get("cast", True) and not manual and not self._cast_missed and self._cast_looked in ("none", "unnamed"):
            # Asked, and nothing taken along: the shadow, if there is one, stays. Already selected or most of the
            # picture: nothing to say.
            self._noted(cast.NOT_FOUND, "warn")
        return layers

    def _take_cast_along(self, image: PCImage, app, how: str) -> None:
        """Add the selected object's own shadow and reflection to this removal's selection (see
        ``cast``). The selection model answers on the engine Select uses. This is a courtesy: whatever
        goes wrong, the removal goes ahead with the selection as the artist made it. ``app`` and ``how``
        are the removal's engine and method: the look-up may start the engine only for a removal that
        starts it anyway (``_may_start``)."""
        from PIL import Image, ImageChops

        looking = "Looking for the object's shadow and reflection..."
        try:
            visible, selection = self.bridge._snapshot(image)
            if selection is None or selection.getbbox() is None or selection.getextrema()[0] > 0:
                return
            with self.state.lock:
                self.state.text = looking

            def cancelled() -> bool:
                return self.state.cancel_requested

            def starting(_fraction, text) -> None:
                with self.state.lock:
                    self.state.text = str(text)

            select_app = self.app_for("select")
            self._cast_computer = outcome.computer_name(select_app)
            start = self._may_start(select_app, app, how, selection, visible)
            # Asked as before unless it may start the engine, so a look-up that may not is the courtesy it always was.
            options = {"start": True, "progress": starting} if start else {}
            ask, segment = self.selection.model.questions(select_app, cancelled, cast.SECONDS, **options)
            if start:
                with self.state.lock:
                    self.state.text = looking   # after the engine's own start messages
            source = Image.new("RGB", visible.size, (112, 112, 112))
            source.paste(visible, mask=visible.getchannel("A"))
            notes: list = []
            found = cast.find(source, selection, ask, segment, cancelled, answers=notes,
                              automatic=how == AUTO_REMOVAL)
            for note in notes:
                if note.get("failed"):   # a later question failed; what was found before it stands
                    self.app.log.info("cast: %s failed (%s)", note.get("question", "a question"), note["failed"])
            if how == AUTO_REMOVAL and found.mask is None and image.widened is None and not cancelled():
                from .contact_shadow import projected

                shadow = projected(visible, selection, notes)
                if shadow is not None:
                    found = cast.Cast(shadow, "shadow", found.name, "found")
        except GenerationCancelled:
            raise
        except Exception as err:  # noqa: BLE001 - never worth failing a removal
            if self.state.cancel_requested:
                raise
            # The shadow stays, so the artist is told why when the engine was off or too busy to be asked. An engine that
            # answered with an error of its own, or cannot answer such questions at all, is not their concern.
            self._cast_missed = _missed(err)
            self.app.log.info("cast: skipped (%s)", err)
            return
        self._cast_looked = getattr(found, "looked", "")
        if found.mask is None:
            self.app.log.info("cast: nothing to add for %r (%s)", found.name, self._cast_looked or "not looked")
            return
        image.widened = ImageChops.lighter(selection, found.mask)
        before = _solid_count(selection)
        if _solid_count(image.widened) - before < COVERED * max(1, before):
            # What it found is already in the selection (a loose oval round the object and its shadow): taken, but
            # nothing beyond the selection went, so nothing is said.
            self._cast_looked = "covered"
            self.app.log.info("cast: the %s of %r is already selected", found.words, found.name)
            return
        self._cast_words = found.words
        if getattr(found, "outline", None) is not None:
            self.app.log.info("cast: added the %s of %r (the object inside a loose selection)", found.words, found.name)
        else:
            self.app.log.info("cast: added the %s of %r", found.words, found.name)

    @staticmethod
    def _may_start(select_app, app, how: str, selection, visible=None) -> bool:
        """Whether the shadow look-up may start the selection engine: only when it is the engine this removal runs
        on (Select not routed elsewhere: ``app_for`` gives the same app for both) and the removal needs it, so it
        starts moments later anyway. Never before Local, which needs no engine, nor for an engine only the look-up
        would use. Whether the engine is one that can be started at all is the look-up's business (``wevisone``)."""
        if select_app is not app or how == TEXTURE_REMOVAL:
            return False
        if how != AUTO_REMOVAL:
            return True
        # Automatic needs the engine when a method it tries for a selection this size is installed there, besides Local;
        # where none is, when the method the older advice gives it runs there (``_older_method``, which needs the canvas).
        try:
            share = sum(level * count for level, count in enumerate(selection.histogram())) / 255 / (selection.width * selection.height)
            available = {e.id for e in app.installed_models("remove") if model_visible(app.settings, e.id, "remove")}
            tried = [method for method, _count in removal_plan.steps(share, available)]
            if not removal_plan.rated(share, available) and visible is not None:
                tried.append(_older_method(app, available, visible, selection))   # an extra method may run beside it
        except Exception:  # noqa: BLE001 - cannot tell: never start an engine for the look-up alone
            return False
        return any(method != TEXTURE_REMOVAL for method in tried)

    def _take_rim_along(self, image: PCImage, *, automatic: bool = False) -> None:
        """Add what is left of the object just outside the selection: its shaded edge and contact shadow, which the
        selection model's matte stops short of and which every method otherwise leaves as a dark line (``rim``). Runs
        after the shadow step, on its wider selection, and needs no engine. A courtesy like that step."""
        from . import rim

        try:
            visible, selection = self.bridge._snapshot(image)
            if selection is None or selection.getbbox() is None or selection.getextrema()[0] > 0:
                return
            wider = rim.widen(visible, selection)
            if automatic and not self._cast_words:
                from PIL import ImageChops

                from .contact_shadow import footprint

                shadow = footprint(visible, selection)
                if shadow is not None:
                    wider = ImageChops.lighter(wider, shadow) if wider is not None else shadow
        except Exception as err:  # noqa: BLE001 - never worth failing a removal
            self.app.log.info("rim: skipped (%s)", err)
            return
        if wider is None:
            return
        image.widened = wider
        before = selection.point(lambda v: 255 if v >= 128 else 0).histogram()[255]
        added = (wider.point(lambda v: 255 if v >= 128 else 0).histogram()[255] - before) / max(1, before)
        # A sliver (a texture line running into the selection) is taken silently: it changes nothing the artist sees.
        if added >= RIM_TOLD and not self._cast_words:
            self._cast_words = RIM_ONLY_WORDS if self._cast_missed else RIM_WORDS
        self.app.log.info("rim: added %.1f%% of the selection (the object's edge and contact shadow)", added * 100)

    def _remove_with(self, image: PCImage, app, how: str, seed: int, variations: int, *, smooth_only: bool = False) -> list:
        """One method's repairs, staged and labelled with the method for the picker. ``smooth_only``
        (Local): only where the surroundings are smooth enough to interpolate, else no repair."""
        if how == TEXTURE_REMOVAL:
            runner = WebRunner(app, "Object Removal", TEXTURE_LABEL)
            layers = runner.run(
                lambda progress, _preview, cancel: self.bridge.remove_with_texture(
                    image, variations, seed, progress, cancel, **({"smooth_only": True} if smooth_only else {})
                )
            )
            if layers or not smooth_only:
                runner.done("Background repaired.")
        else:
            if how.startswith("refine:") or how == "default":
                how = "active"
            how = self.OLD_REMOVALS.get(how, how)
            with _choices(app, **removal_plan.SETTINGS):
                layers = app.generative_fill(image, "", "", variations, 1.0, seed, how, remove=True, as_picked=how != "active")
            for index, layer in enumerate(layers):
                layer.name = "Object Removal" if len(layers) == 1 else f"Object Removal ({index + 1})"
            if image.pending_group:
                image.pending_group = "Object Removal"
        label = removal_plan.SHORT.get(how) or self._method_name(app, how) or how
        for layer in layers:
            layer.label = label
        return layers

    @staticmethod
    def _method_name(app, how: str) -> str:
        try:
            return next((entry.name for entry in app.installed_models("remove") if entry.id == how), "")
        except Exception:  # noqa: BLE001 - a label is never worth failing a finished repair
            return ""

    @reuse_inputs()
    def _remove_auto(self, image: PCImage, app, seed: int, variations: int) -> list:
        """Two repairs from the methods that rated best for a selection this size, or as many as the ones installed
        here make, and one more from an extra method tried for it (``removal_plan.EXTRAS``). A repair that leaves the
        object in place or kept the grey it was shown the selection in, or a method that fails, gives way to the next one. Nothing
        reaches the document until every repair is staged, so each method sees the original picture."""
        from .removal_check import RemovalChecks

        visible, selection = self.bridge._snapshot(image)
        if selection is None or selection.getbbox() is None:
            raise RuntimeError(REMOVE_SELECTION)
        # The bridge already cached the document mask before widening it.
        # Reuse its shape for ranking without a second PhotoCraft export.
        snapshot = getattr(image, "_snapshot", None)
        original_selection = snapshot[2] if snapshot and getattr(image, "widened", None) is selection else None
        area = sum(level * count for level, count in enumerate(selection.histogram())) / 255
        share = area / (selection.width * selection.height)
        self._removal_share = round(share, 5)
        names = {e.id: e.name for e in app.installed_models("remove") if model_visible(app.settings, e.id, "remove")}
        available = set(names)
        plan = removal_plan.steps(share, available, variations)
        told = removal_plan.size_notice(share, available)   # fewer repairs than a selection of another size gets
        wanted = max(removal_plan.results(share, available), variations)
        older = not removal_plan.rated(share, available)
        if older:
            # The advice planned by the selection's bounds; read here, it is a size none of the rated methods installed
            # on this engine is for. The older advice applies to it, as it did before Automatic planned per selection.
            how = self._removal_older = _older_method(app, available, visible, selection)
            told = (f"This selection covers {removal_plan.percent(share)} of the picture, and none of the methods that "
                    "rated best for one that size is installed here, so Automatic used "
                    f"{removal_plan.short_label(how, names.get(how, ''))}")
            if not plan:
                layers = self._remove_with(image, app, how, seed, variations)
                self._notice(told + ".")
                return layers
            # An extra method is installed for a selection this size: its repair is shown beside that method's, and
            # one that kept the guide's grey is dropped as anywhere else, with the older method's repair still there.
            beside = " and ".join(removal_plan.short_label(method, names.get(method, "")) for method, _count in plan)
            told += f", with {beside} beside it."
            plan = [(how, variations), *plan]
            wanted = sum(count for _method, count in plan)
        discarded: list[PCLayer] = []   # repairs that kept the guide's grey: never shown, not even as a last resort
        # What the progress line counts: no more repairs than the methods installed for this size can make.
        planned = min(wanted, sum(count for _method, count in plan))
        kept: list[PCLayer] = []
        kept_methods: list[str] = []
        doubtful: list[PCLayer] = []
        notes: list[str] = []
        failure: BaseException | None = None
        # Where the surroundings are smooth (a studio backdrop, a wall, a clear sky) Local can interpolate them,
        # and that repair is shown beside the rated ones: there they tend to leave a ghost or a blob.
        smooth: list[PCLayer] = []
        matched = False
        try:
            if not older:
                if 0.08 <= share <= 0.55:
                    from . import backdrop

                    smooth = backdrop.stage(self.bridge, image, visible, selection)
                    for layer in smooth:
                        layer.label = removal_plan.SHORT[TEXTURE_REMOVAL]
                    matched = bool(smooth)
                if not matched:
                    smooth = self._remove_with(image, app, TEXTURE_REMOVAL, seed, 1, smooth_only=True)
        except GenerationCancelled:
            raise
        except Exception as err:  # noqa: BLE001 - an extra; the rated methods still run
            if self.state.cancel_requested:
                raise
            self.app.log.info("auto remove: no smooth repair (%s)", err)
        image.pending, image.pending_group = [], ""
        checks = RemovalChecks(visible, selection)
        rejected = [layer for layer in smooth if checks.object_remains(layer)]
        smooth = [layer for layer in smooth if layer not in rejected]
        image.layers = [layer for layer in image.layers if layer not in rejected]
        if matched and smooth:
            offer_preview(self.state, visible, selection, smooth[0])
        for position, (method, count) in enumerate(plan):
            if len(kept) >= wanted:
                break
            self._check_document()
            label = removal_plan.short_label(method, names.get(method, ""))
            last = position == len(plan) - 1   # its note then promises no next method
            with self.state.lock:
                self.state.stage = (len(kept), planned)
            try:
                # A deferred second RORem result must use its next seed. A negative
                # seed still asks the engine to choose one at random.
                use_seed = seed + 1 if position and method == plan[0][0] and seed >= 0 else seed
                staged = self._remove_with(image, app, method, use_seed, min(count, wanted - len(kept)))
                if (position == 0 and staged and not older and share < 0.01 and count == 1
                        and method in removal_plan.FAMILIES["rorem"] and len(plan) > 1
                        and plan[1][0] in removal_plan.FAMILIES["lama"]):
                    # Only fall back to the second RORem seed when one of the
                    # two different methods failed to produce an accepted repair.
                    plan.insert(2, plan[0])
            except GenerationCancelled:
                raise
            except Exception as err:  # the next method still gets its turn
                if self.state.cancel_requested or self._engine_lost(app, err):
                    raise  # a computer that stopped answering stops the job: no Local-only hand-back
                staged, failure = [], failure or err
                app.log.info("auto remove: %s failed: %s", label, err)
                notes.append(f"{label} could not make a repair ({outcome.reason(err, app)}). "
                             + (LAST_METHOD if last else "Automatic went on to the next method."))
            image.pending, image.pending_group = [], ""  # held here until every repair is ready
            # A partially unchanged object can also contain the flat guide. Never put
            # such a repair in the last-resort set offered if all methods fail.
            grey = [layer for layer in staged if removal_plan.greyed(method) and checks.guide_left(layer)]
            left = [layer for layer in staged if layer not in grey and checks.object_remains(layer)]
            if left:
                notes.append(f"{label} left the object in place. {LAST_METHOD}" if last
                             else f"{label} left the object in place, so Automatic went on to the next method.")
            if grey:
                notes.append(f"{label} left the selection grey. {LAST_METHOD}" if last
                             else f"{label} left the selection grey, so Automatic went on to the next method.")
            discarded.extend(grey)
            doubtful.extend(left)
            accepted = [layer for layer in staged if layer not in left and layer not in grey]
            kept.extend(accepted)
            kept_methods.extend([method] * len(accepted))
            if accepted and not last and len(kept) < wanted:
                offer_preview(self.state, visible, selection, accepted[0])
        if not older and share >= 0.01:
            kept = checks.preferred_order(kept, kept_methods, original_selection=original_selection)
            # Use the ranked order for indices. Only method independence is
            # relevant here, so kept_methods need not be reordered.
            suspect = checks.replacements(kept, kept_methods)
            if suspect:
                extra = [layer for i, layer in enumerate(kept) if i in suspect]
                kept = [layer for i, layer in enumerate(kept) if i not in suspect]
                if len(kept) >= max(2, variations):
                    discarded.extend(extra)
                    notes.append("Automatic skipped a repair that appeared to add an object.")
                else:
                    kept.extend(extra)
                    notes.append("The last repair may contain a replacement object.")
        if not kept and doubtful and not smooth:
            kept = doubtful[:wanted]
            notes.append("Every method left part of the object. Try a wider selection, or pick a Method.")
        if matched:
            kept = smooth + kept
        else:
            kept.extend(smooth)
        if not kept:
            # Nothing to show: the first method's own reason (no selection, no background left) says why.
            raise failure or RuntimeError("No removal method made a repair. Choose a Method and try again.")
        for note in [told, *notes] if told else notes:
            self._noted(note, _note_level(note))
        image.layers = [layer for layer in image.layers
                        if layer in kept or (layer not in doubtful and layer not in discarded)]
        for index, layer in enumerate(kept):
            layer.name = "Object Removal" if len(kept) == 1 else f"Object Removal ({index + 1})"
            layer.visible = index == 0
        image.pending, image.pending_group = kept, "Object Removal" if len(kept) > 1 else ""
        with self.state.lock:
            self.state.stage = (0, 1)
        return kept

    def _outpaint_model(self, app, model: str) -> str | None:
        """The model an edit of empty canvas runs with: for Automatic the first of ``outpaint.MODELS`` this engine
        shows, for a model the artist picked that model when it is one of them. None: the edit runs as any other."""
        if not app.settings.remote_fibo:
            return None
        try:
            shown = [e.id for e in app.installed_models("fill") if model_visible(app.settings, e.id, "edit")]
            if model == AUTO_EDIT:
                return next((known for known in outpaint.MODELS if known in shown), None)
            picked = app.active_model_id() if model in ("", "active") else model
        except Exception:  # noqa: BLE001 - cannot tell: the edit runs as any other and reports its own trouble
            return None
        return picked if picked in outpaint.MODELS and picked in shown else None

    def _outpaint(self, image: PCImage, app, p: dict[str, Any], seed: int, variations: int, model: str) -> list | None:
        """An edit of empty canvas (the area beside the picture after the canvas was grown): the picture carried on
        into it, as many results as were asked for, each band painted with the picture beside it at the picture's own
        resolution and in parts where it is long (``outpaint``). FIBO's results alternate between a wide view of the
        picture, drawn as a draft and redrawn at full resolution, and a close one. None when the edit is not one of
        empty canvas, has reference images or no model for it is shown here: it then runs as any other edit."""
        if p.get("remove") or p.get("_reference_images"):
            return None
        how = self._outpaint_model(app, model)
        if how is None:
            return None
        visible, selection = self.bridge._snapshot(image)
        megapixel, sized = outpaint.megapixels(how), outpaint.working(how)
        try:
            found = outpaint.find(visible, selection)
            parts = outpaint.plan(found, megapixel, sized=sized) if found is not None else []
            # Both views only where the wide one shows the model more than the close one does (not on a small picture).
            two = bool(parts) and how in outpaint.TWO_VIEWS and outpaint.two_views(found, megapixel, sized)
        except Exception as err:  # noqa: BLE001 - telling an outpaint apart must never stop an edit
            self.app.log.warning("outpaint: could not tell whether the selection is empty canvas (%s)", err)
            return None
        if not parts:
            return None
        prompt, negative = str(p.get("prompt", "")), str(p.get("negative", ""))
        strength = None if p.get("strength") is None else float(p.get("strength", 1.0))
        words = outpaint.instruction(prompt)
        named = self._method_name(app, how)
        label = outpaint.short_label(how, named)
        name = "Generative Fill: " + (" ".join(prompt.split())[:48].strip() or "outpaint")
        chosen = selection.point(lambda value: 255 if value >= 128 else 0)
        selected = chosen.histogram()[255]
        if model == AUTO_EDIT:
            self._edit_share = round(selected / (chosen.width * chosen.height), 5)
        views = outpaint.views(how, variations) if two else [outpaint.CLOSE] * variations
        drafts = outpaint.plan(found, megapixel, draft=True, sized=sized) if two else []
        self.app.log.info("outpaint: %d band(s) %s with %s, views %s; %d part(s), crops %s; draft in %d part(s), crops %s",
                          len(found.bands), [(band.side, band.depth) for band in found.bands], how, views, len(parts),
                          [part.context for part in parts], len(drafts), [part.context for part in drafts])
        total = sum(len(parts) + (len(drafts) if view == outpaint.WIDE else 0) for view in views)
        done = 0
        with self.state.lock:
            self.state.stage_word = "Part" if total > variations else "Result"

        def paint(todo: list, canvas, fresh: bool, settings: dict, number: int) -> tuple:
            """Paint the parts ``todo`` in order for result ``number``, each carrying on from the canvas with the
            parts before it (``fresh``: ``canvas`` is the document as it is, so the first part reads the document).
            The canvas with the parts on it, and each part's selection with its result."""
            nonlocal done
            made = []
            for part in todo:
                if self.state.cancel_requested:   # a deep band has many parts: after Cancel no other one starts
                    raise GenerationCancelled("cancelled between the parts of an outpaint")
                self._check_document()
                with self.state.lock:
                    self.state.stage = (done, total)
                chosen = outpaint.mask(found.size, part)
                image.widened, image.painted = chosen, None if fresh and not made else canvas
                with _choices(app, **settings, context_rect=part.context):
                    # A negative seed is the panel's "random": each result then draws its own.
                    staged = app.generative_fill(image, words, negative, 1, strength,
                                                 seed + number if seed >= 0 else seed, how, remove=False)
                image.pending, image.pending_group = [], ""   # held here until every result is whole
                image.layers = [layer for layer in image.layers if layer not in staged]
                canvas = outpaint.painted(canvas, staged[0], chosen)
                made.append((chosen, staged[0]))
                done += 1
            return canvas, made

        kept: list[PCLayer] = []
        notes: list[str] = []
        try:
            for number, view in enumerate(views):
                try:
                    made = None
                    if view == outpaint.WIDE:
                        # A draft with much of the picture in view, then the band redrawn over it at the picture's
                        # resolution. A draft that drew nothing is no ground for a redraw: the close view instead.
                        drafted, _ = paint(drafts, visible, True, outpaint.SETTINGS, number)
                        if outpaint.left_empty(drafted, found):
                            view = outpaint.CLOSE
                            self.app.log.info("outpaint: the draft of result %d left a band empty; the close view instead", number + 1)
                        else:
                            _, made = paint(parts, drafted, False, outpaint.REDRAW, number)
                    if made is None:
                        _, made = paint(parts, visible, True, outpaint.SETTINGS, number)
                except (GenerationCancelled, NothingSelected):
                    raise
                except Exception as err:  # the results already whole are still shown
                    if self.state.cancel_requested or not kept:
                        raise
                    app.log.info("outpaint: %s failed: %s", label, err)
                    notes.append(f"{label} could not make result {number + 1} ({outcome.reason(err, app)}), so the job "
                                 "stopped there.")
                    break
                result = outpaint.merged(made, name, outpaint.view_label(how, view, named) if two else label)
                # As sharp as its coarsest part, as the engine drew it (a wide result's redraw is the close plan's
                # parts); the plan's own figure where the engine did not say.
                drawn = [sharpness.known(getattr(layer, "drawn", None)) for _chosen, layer in made]
                result.drawn = min(drawn) if None not in drawn else min(part.scale for part in parts)
                kept.append(result)
        finally:
            image.widened, image.painted = None, None
        told = f"The selection is empty canvas, so {label} carried the picture on into it."
        if two:
            told += " " + outpaint.VIEWS
        if not outpaint.described(prompt):
            told += " " + outpaint.STEER
        if found.spare >= outpaint.SPARE * selected:
            notes.insert(0, outpaint.SPARE_NOTE)
        # Under SOFT the note says how soft and what helps; above it each result's figure says it (sharpness.figure).
        low = min((layer.drawn for layer in kept), default=1.0)
        if low < sharpness.SOFT:
            told += " " + sharpness.expand_notice(low)
        for note in [told, *notes]:
            self._noted(note, _note_level(note))
        for index, layer in enumerate(kept):
            layer.name = name if len(kept) == 1 else f"{name} ({index + 1})"
            layer.visible = index == 0
        image.layers.extend(kept)
        image.pending, image.pending_group = kept, name if len(kept) > 1 else ""
        with self.state.lock:
            self.state.stage = (0, 1)
        return kept

    @reuse_inputs()
    def _edit_auto(self, image: PCImage, app, prompt: str, negative: str, strength, seed: int, variations: int,
                   *, local_alternative: bool = True) -> list:
        """Edits from the models that rated best together for this kind of edit, the likelier one first, and FIBO in
        both its modes, each with the settings it was rated with (``edit_plan.plan``). A model that fails gives way
        to the next. Nothing reaches the document until every edit is staged, so each model sees the original picture."""
        visible, selection = self.bridge._snapshot(image)
        share = 0.0
        if selection is not None and selection.getbbox() is not None:
            share = sum(level * count for level, count in enumerate(selection.histogram())) / 255 / (selection.width * selection.height)
        self._edit_share = round(share, 5)
        working, work_share = selection, share
        if local_alternative and not negative.strip() and selection is not None and 0 < share < edit_plan.WHOLE:
            from . import word_line

            try:
                line = word_line.space_for_letters(visible, selection, prompt)
                if line is not None:
                    work_share = sum(i * n for i, n in enumerate(line.histogram())) / (255 * line.width * line.height)
                    working = line
            except Exception as err:  # noqa: BLE001 - keep the exact artist mask on an uncertain line
                app.log.info("auto edit: left text selection unchanged (%s)", err)
        names = {e.id: e.name for e in app.installed_models("fill") if model_visible(app.settings, e.id, "edit")}
        plan = edit_plan.plan(prompt, work_share, set(names), working)
        if not plan:
            raise RuntimeError("None of Automatic's edit models is installed on this engine. Choose a Model and try again.")
        wanted = max(len(plan), variations) if len(plan) > 1 else variations
        kept: list[PCLayer] = []
        notes: list[str] = []
        failure: BaseException | None = None
        local = None
        local_first = False
        color_preview = False
        if local_alternative and not negative.strip() and selection is not None and 0 < share < edit_plan.WHOLE:
            from . import local_text, recolor

            # Work only on the original selection. If a known old word matched the
            # ink, fitting the new word can give a legible preview before the GPU.
            words = None
            try:
                words = local_text.request(prompt)
                method = local_text if words else recolor
                local = method.make_layer(visible, selection, prompt)
                local_first = local is not None and bool(words and words[0])
                if local is not None and not words and variations == 1 and strength in (None, 1.0):
                    # The preview stays independent of all generated alternatives.
                    color_preview = recolor.prefer_first(prompt, local, selection)
            except Exception as err:  # noqa: BLE001 - a bonus must not cost the rendered edits
                app.log.info("auto edit: skipped local alternative (%s)", err)
            if local_first or color_preview:
                offer_preview(self.state, visible, selection, local)
            if working is not selection:
                notes.append(word_line.NOTICE)
            elif words and local is not None:
                notes.append("Local text fits the new word across the spaces between the original letters.")
        found = ""
        if selection is not None and share > 0:
            # Room for the edit: the feather off the object's own rim, and a hull for a different object.
            feather = float(edit_plan.SETTINGS["auto_feather_percent"]) if edit_plan.SETTINGS["auto_feather"] else 0.0
            # A box drawn for something new is already the room it gets: only the feather moves outside it.
            found = edit_plan.shape(prompt, work_share, working)
            fitted, room = edit_plan.roomy(working, "look" if found == "spot" else found, feather)
            if fitted is not None:
                image.widened = fitted
            elif working is not selection:
                image.widened = working
            if room:
                notes.append(edit_plan.ROOM_NOTICE)
        with self.state.lock:
            self.state.stage_word = "Edit"
        # Render adjacent passes with the same weights together on a standard three-choice run.
        # Rank and seeds still belong to the original steps. Explicit extra batches retain their allocation.
        order = list(range(len(plan)))
        ranks = []
        # The loop can grow by one recovery pass if the deferred model fails.
        for position in range(len(plan) + 1):
            if position >= len(order):
                break
            if (position == 1 and len(plan) == wanted == 3 and kept
                    and plan[0].model == plan[2].model != plan[1].model):
                order[1], order[2] = 2, 1
            step = plan[order[position]]
            # The results are shared out in order: three wanted from two steps is two and one.
            left = len(order) - position
            count = (wanted - len(kept) + left - 1) // left
            if count < 1:
                break
            label = step.label or edit_plan.short_label(step.model, names.get(step.model, ""))
            self._check_document()
            with self.state.lock:
                self.state.stage = (len(kept), wanted)
            try:
                with _choices(app, **step.settings):
                    # A step may word the instruction for its model (Qwen told where a drawn box is) and run another seed.
                    # A negative seed is the panel's "random": each edit then draws its own, as every result did, so the
                    # second FIBO Replace is not -1 + OTHER_SEED, the same picture on every run.
                    offset = step.seed + (1 if position == len(plan) else 0)
                    staged = app.generative_fill(image, step.prompt or prompt, negative, count, strength,
                                                 seed + offset if seed >= 0 else seed, step.model, remove=False)
            except (GenerationCancelled, NothingSelected):
                raise
            except Exception as err:  # the next model still gets its turn
                if self.state.cancel_requested or self._engine_lost(app, err):
                    raise  # a computer that stopped answering stops the job
                staged, failure = [], failure or err
                if position == 2 and order == [0, 2, 1] and ranks == [0, 2]:
                    # In the ranked order the last step would have received two seeds.
                    order.append(2)
                more = " Automatic tried another edit." if position + 1 < len(order) else ""
                app.log.info("auto edit: %s failed: %s", label, err)
                notes.append(f"{label} could not make an edit ({outcome.reason(err, app)})." + more)
            image.pending, image.pending_group = [], ""  # held here until every edit is ready
            for layer in staged:
                layer.label = label
                ranks.append(order[position])
            kept.extend(staged)
            if staged and position + 1 < len(order) and len(kept) < wanted:
                offer_preview(self.state, visible, selection, staged[0])
        if not kept and local is None:
            raise failure or RuntimeError("No edit model made a result. Choose a Model and try again.")
        kept = [layer for _, layer in sorted(zip(ranks, kept, strict=True), key=lambda pair: pair[0])]
        if (found == "swap" and local_alternative and not negative.strip() and variations == 1
                and local is None and failure is None and strength in (None, 1.0) and share < 0.50):
            from . import edit_check

            try:
                if edit_check.prefer_second(visible, selection, plan, kept, share=share):
                    preserve = False
                    try:
                        preserve = edit_check.prefer_preserve(prompt, visible, selection, plan, kept)
                    except Exception as err:  # noqa: BLE001 - retain the leading pair's decision
                        app.log.info("auto edit: skipped material comparison (%s)", err)
                    kept[0], kept[1] = kept[1], kept[0]
                    if preserve:
                        kept.insert(0, kept.pop(2))
            except Exception as err:  # noqa: BLE001 - a failed check must never cost a rendered edit
                app.log.info("auto edit: kept planned swap order (%s)", err)
        if local is not None:
            if (kept and failure is None and not words and variations == 1 and strength in (None, 1.0)
                    and (color_preview or recolor.request(prompt))):
                try:
                    local_first = recolor.corrects_mapping(prompt, visible, local, kept[0], selection=selection)
                except Exception as err:  # noqa: BLE001 - preserve model order if the check cannot run
                    app.log.info("auto edit: skipped color comparison (%s)", err)
            image.layers.append(local)
            kept.insert(0 if local_first else len(kept), local)
        for note in notes:
            self._noted(note, _note_level(note))
        base = re.sub(r" \(\d+\)$", "", kept[0].name)
        for index, layer in enumerate(kept):
            layer.name = base if len(kept) == 1 else f"{base} ({index + 1})"
            layer.visible = index == 0
        image.pending, image.pending_group = kept, base if len(kept) > 1 else ""
        with self.state.lock:
            self.state.stage = (0, 1)
        return kept

    # ComfyUI ----------------------------------------------------------------------------

    def comfy_preflight(self) -> dict[str, Any]:
        """What a ComfyUI download would be (Windows): its size, where it goes, and the checks
        (disk space, graphics card). ``blocked`` when it cannot run."""
        from openfill import comfy_setup

        install_dir = comfy_setup.default_install_dir()
        manifest, pre = self.app.setup_preflight(install_dir)
        chosen = manifest.chosen(pre.older_gpu, getattr(pre, "amd_build", False))
        size = comfy_setup.download_notice(chosen)
        return {
            "folder": str(install_dir),
            "size": size,
            "url": chosen.archive_url,
            "bytes": chosen.archive_size,
            "blocked": pre.blocked,
            "cpu": pre.needs_cpu_choice,
            "older_gpu": pre.older_gpu,
            "amd": bool(getattr(pre, "amd_build", False)),
            "gpu": getattr(pre, "gpu", ""),
            "text": pre.text(),
        }

    def setup_comfy(self) -> str:
        self.app._require_local_management()
        """Download and install ComfyUI's portable build (the version OpenFill for GIMP
        installs, checked against its SHA-256) as a background task. The supervisor saves the
        folder in the settings when it is done (see ``setup_progress``)."""
        from openfill import comfy_setup

        pre = self.comfy_preflight()
        if pre["blocked"]:
            raise RuntimeError(pre["text"] or "ComfyUI cannot be installed here.")
        self.setup_task = self.app.queue_comfy_setup(
            comfy_setup.default_install_dir(), bool(pre["cpu"]), bool(pre["older_gpu"]), bool(pre["amd"])
        )
        return self.setup_task

    def setup_progress(self) -> dict[str, Any] | None:
        """The ComfyUI download while it runs ({fraction, text}), its error when it failed, or
        None. When it has finished, the new folder is taken into use here."""
        from openfill import comfy_setup

        status = self.app.task_status()
        current = status.get("current") or {}
        if current.get("type") == "setup_comfy":
            state = str(current.get("state") or "")
            done, total = int(current.get("done") or 0), int(current.get("total") or 0)
            fraction = float(current.get("fraction") or comfy_setup.overall_fraction(state, done, total))
            return {"fraction": fraction, "text": setup_step_text(state, done, total)}
        task = getattr(self, "setup_task", "")
        if not task:
            return None
        last = next((h for h in status.get("history") or [] if h.get("task_id") == task), None)
        if last is None:
            return {"fraction": 0.0, "text": "Getting ready..."}
        self.setup_task = ""
        if last.get("state") != "done":
            return {"error": str(last.get("message") or last.get("state") or "the download stopped")}
        self.app.reload_settings()
        self.rescan_models()
        self.warm_up()
        return None

    # models -----------------------------------------------------------------------------

    def uninstall(self, model_id: str) -> str:
        """Delete one installed model's files (a task for the download worker). Files another
        installed model also uses stay; companion entries (the Fooocus patch) are their own
        entries and stay too. The model set active by hand falls back to the automatic choice."""
        app = self.app
        task = app.remove_model(model_id)
        if app.settings.active_model == model_id:
            app.settings.active_model = ""
            app.settings.save(app.paths.config)
        return task

    def stop_download(self, model_id: str) -> list[str]:
        """Stop downloading one model: drop its queued tasks and cancel it when it is the one
        running. Its parts (the Fooocus patch) stop too, unless another queued model needs
        them. What was downloaded stays on disk, so Download resumes it. Returns the ids
        stopped."""
        from openfill import catalog as cat

        server = self.app.server
        queued = [t for t in server.pending_tasks() if t.get("type") == "download"]
        try:
            needs = set(cat.by_id(self.app.catalog, model_id).requires_models)
        except cat.CatalogError:
            needs = set()
        others = {t.get("model_id") for t in queued} - {model_id} - needs
        for other in others:
            try:
                needs -= set(cat.by_id(self.app.catalog, other).requires_models)
            except cat.CatalogError:
                pass
        stop = {model_id} | needs
        folder = server.tasks_dir
        if folder.is_dir():
            for path in folder.glob("*.json"):
                if path.name.endswith(".running.json"):
                    continue
                try:
                    task = json.loads(path.read_text(encoding="utf-8"))
                    if task.get("type") == "download" and task.get("model_id") in stop:
                        path.unlink()
                except (OSError, ValueError):
                    pass
        current = server.task_status().get("current") or {}
        if current.get("type") == "download" and current.get("model_id") in stop:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "cancel").write_text(str(time.time()), encoding="utf-8")
        return sorted(stop)

    def _result_view(self, image: PCImage, ids: tuple, view, *, follow=False):
        """Read tab identity, picker layers and undo state from the same editor frame."""
        from . import canvas_batch

        session = view.get("session") or {}
        inactive = "Return to the document with your results before switching pictures."
        slot = session.get("active")
        if slot != image.index and (not follow or not any(
                tab.get("index") == slot and tab.get("name") == image.name
                for tab in session.get("documents") or [])):
            raise RuntimeError(inactive)
        doc = view.get("document") or {}
        if not all(doc.get(k) is not None for k in ("history", "revision", "activeLayer", "layers", "name")):
            # Older hosts may return a reduced UI snapshot. Read the active
            # document without activating a tab, then check the session again.
            doc = self.client.run("document.inspect")
            view = self.client.call("ui.inspect")
            current = view.get("document") or {}
            if any(current.get(k, doc.get(k)) != doc.get(k) for k in ("name", "revision", "activeLayer")):
                raise RuntimeError(inactive)
            view = {**view, "document": doc}
        if slot != image.index:
            canvas_batch._active(self.client, view)  # followed to another tab only under a name no other tab has
        # The tab in front is the results' own: its place, name and file. Another open picture of the same name does
        # not matter here, as the result layers (ids no other picture has) are checked below.
        tab = next((t for t in (view.get("session") or {}).get("documents") or [] if t.get("index") == slot), None)
        doc = view.get("document") or {}
        if (tab is None or tab.get("name") != doc.get("name") or not _same_file(image, tab)
                or doc.get("revision") is None or doc.get("activeLayer") is None):
            raise RuntimeError(inactive)
        identity = (slot, doc.get("name"), tab.get("path"), doc.get("width"), doc.get("height"))
        active = doc["activeLayer"]
        if identity[:2] != (slot, image.name):
            raise RuntimeError(inactive)
        rows = [r for r in canvas_batch._tree_rows(doc.get("layers") or []) if r.get("id") in ids]
        visible = {r["id"]: r.get("visible") for r in rows}
        if (len(rows) != len(ids) or len(visible) != len(ids)
                or not all(isinstance(v, bool) for v in visible.values())):
            raise RuntimeError(LAYERS_CHANGED)
        watcher = getattr(self, "watcher", None)
        own = watcher.own_revisions(slot, image.name) if watcher is not None else 0
        history, revision = list(doc.get("history") or []), int(doc["revision"]) - own
        if slot != image.index:
            # Closing an earlier tab renumbers this one. Follow it only before
            # the first write, with a unique name (_active), all the original
            # result IDs and their group IDs, and the exact undo boundary.
            anchors = {r["id"]: (r.get("name"), r.get("parent"), r["visible"]) for r in rows}
            # A result that went into the chosen layer's folder has that folder as its parent (PCLayer.parent).
            expected = {r.id: (r.name, r.group if getattr(r, "parent", None) is None else r.parent, r.visible)
                        for r in self.layers}
            if (not history or history != self._expected_history or revision != self._expected_revision
                    or anchors != expected or active != ids[self.state.shown]):
                raise RuntimeError(inactive)
            image.index = slot
        return identity, active, visible, history, revision

    def _switch_result(self, image: PCImage, index: int, steps) -> None:
        """Switch committed edits or repairs. Caller holds the client sequence lock."""
        ids = tuple(layer.id for layer in self.layers)
        if None in ids or len(set(ids)) != len(ids):
            raise RuntimeError("The result layers are unavailable.")
        identity, _, visible, before, revision = self._result_view(image, ids, steps.inspect(), follow=True)
        # Unchanged since the job, also when PhotoCraft dropped its oldest History states meanwhile (a full History).
        fell = self._dropped_since(before, revision) if before else None
        unchanged = fell is not None
        # A partial switch must never authorize Keep or Discard to rewind the document.
        self._expected_history, self._expected_revision = [], None
        desired = {layer: layer == ids[index] for layer in ids}
        changed = [layer for layer in ids if visible[layer] != desired[layer]]
        expected = before.copy()
        # Show the new result first so a failed second write leaves artwork visible.
        for step, layer in enumerate(sorted(changed, key=desired.__getitem__, reverse=True), 1):
            view = steps.change("layer.setProps", layer=layer, visible=desired[layer])
            visible[layer] = desired[layer]
            expected.append("Layer Visibility")
            current, _, actual, history, now = self._result_view(image, ids, view)
            if (current != identity or actual != visible or now > revision + step
                    or len(history) > len(before) + step):
                raise RuntimeError("The image changed while switching results.")
            # Unfamiliar step labels cannot authorize a rewind; the oldest states falling off a full History can.
            unchanged = unchanged and _visibility_steps(history, before, step)
        view = steps.change("layer.select", layer=ids[index])
        current, active, visible, after, final = self._result_view(image, ids, view)
        if current != identity or active != ids[index] or visible != desired:
            raise RuntimeError("The image changed while switching results.")
        for layer in self.layers:
            layer.visible = visible[layer.id]
        # Visibility changes add one history step each. Selecting the layer
        # may advance the revision without adding another history step.
        if (unchanged and _visibility_steps(after, before, len(changed))
                and len(changed) <= final - revision <= len(changed) + 1):
            fell += history_added(after, before, len(changed))
            if self._trim(fell):
                self._expected_history, self._expected_revision = after, final

    def show_variation(self, index: int) -> None:
        with self._operation_lock:
            if self.busy():
                raise RuntimeError("Wait for generation to finish before picking a choice.")
            if not self.image or not (0 <= index < len(self.layers)):
                raise RuntimeError("No variations to pick from.")
            if self._dialog_open():  # a switch refused halfway would leave the eyes mixed
                raise RuntimeError(DIALOG_FIRST)
            try:
                if (self._choice_kind == "fill" and isinstance(self.bridge, PhotoCraftBridge)
                        and not self.image.pending and hasattr(self.client, "sequence")):
                    from .layer_steps import LayerSteps

                    with self.client.sequence(), LayerSteps(self.client) as steps:
                        self._switch_result(self.image, index, steps)
                else:
                    unchanged = self._unchanged_since_job()
                    self.bridge.show_variation(self.image, self.layers, index)
                    if unchanged:
                        self._remember_history()
                    else:
                        self._expected_history = []
                        self._expected_revision = None
            except RuntimeError as err:
                # Results undone, deleted or closed in PhotoCraft: the card ends with the reason (or follows a result
                # deleted by hand) instead of refusing every thumbnail. A failed look changes nothing.
                if str(err) != LAYERS_CHANGED:
                    raise
                try:
                    ended = self._follow_now() == "ended"
                except Exception:  # noqa: BLE001 - the artist sees the first reason
                    ended = False
                if ended:
                    return
                raise
            with self.state.lock:
                self.state.shown = index

    def _make_review(self, image: PCImage, job_image: PCImage, previous: list, skip: bool = False) -> None:
        """The batch's changed spot and its original, from the canvas the job read first (``PCImage.source``), for the
        thumbnails, Compare and Hold (spot.Review). + More builds it again with every result, so all thumbnails show
        the same area. Left out (the results are then shown alone): "This layer and what is below it" with layers
        above it, whose read lacks them, and an Expand opened as a new picture."""
        built = None
        try:
            place = getattr(job_image, "place", None)
            if not skip and not (place is not None and tuple(getattr(place, "hide", ()) or ())):
                source = getattr(image, "source", None) or getattr(job_image, "source", None)
                if isinstance(source, tuple) and len(source) == 2:
                    picture, at = source
                    shift = tuple(getattr(image, "shift", (0, 0)) or (0, 0))
                    built = spot.Review.build(picture, (shift[0] - at[0], shift[1] - at[1]), self.layers)
        except Exception:  # noqa: BLE001 - never fails a finished job
            built = None
        self.review = built or (getattr(self, "review", None) if previous else None)

    def _hide_outline(self, image: PCImage) -> None:
        """Results have just arrived: the selection outline and a covering tool off the picture (uncover.Uncover)."""
        uncover = getattr(self, "uncover", None)
        if uncover is None:
            return
        try:
            uncover.hide(image)
        except Exception as err:  # noqa: BLE001 - never fails a finished job
            self.app.log.warning("the selection outline was not hidden: %s", err)

    def restore_view(self) -> None:
        """Put back what OpenFill hid while results waited: after Keep, Discard, the card ending and at exit."""
        uncover = getattr(self, "uncover", None)
        if uncover is None:
            return
        try:
            uncover.restore()
        except Exception:  # noqa: BLE001 - the eye button still shows it
            pass

    def quiet_view(self, command: str) -> None:
        """A view command (Fit, zoom, the eye, screen mode) while results wait, run under the operation lock: when it
        moved the picture's revision but left its History as the batch left it, the batch's bookkeeping moves along,
        so Keep and + More do not take it for a change in the picture."""
        image = self.image
        watching = bool(self.layers) and image is not None and bool(getattr(self, "_expected_history", None))
        before = None
        if watching:
            try:
                before = self._revision_now(image)
            except ControlError:
                watching = False
        self.client.run(command)
        if not watching or before != getattr(self, "_expected_revision", None):
            return
        try:
            after = self._revision_now(image)
            if after != before and self.bridge.history(image) == self._expected_history:
                self._expected_revision = after
        except ControlError:
            pass

    def _one_step(self, image: PCImage, base: list[str] | None) -> int | None:
        """After a job: when it left several history steps (an expand crops the canvas, then adds
        its layers, once per round), make them one step named after the job, so one Undo takes
        it all back. Remembers the history for Keep and Discard, and returns how many of ``base``'s oldest states
        PhotoCraft dropped meanwhile (a full History), or None when the job's steps cannot be told apart.

        The steps are the ones the bridge counted for this job (``PCImage.steps``), so a stroke the artist made while
        the result went in is never folded into OpenFill's step or taken back by Discard: the History then is not the
        job's alone, nothing is recorded, and Keep and Discard work by layer (``PhotoCraftBridge.tidy``)."""
        try:
            after = self.bridge.history(image)
            self._review_len = len(after)
            if base is None:
                return None
            counted = getattr(image, "steps", 0)
            # Some hosts show a crop and the layers' copy as one entry: fewer states than counted, never more.
            tries = range(counted, 0, -1) if type(counted) is int and counted > 0 else [len(after) - len(base)]
            steps, dropped = 0, None
            for steps in tries:
                dropped = history_added(after, base, steps) if steps > 0 else None
                if dropped is not None:
                    break
            if dropped is None or len(base) - dropped < 1:  # state 0 cannot be taken back
                self.app.log.info("the job's History steps are not its own alone: Keep and Discard work by layer")
                return None
            base = base[dropped:]
            if steps > 1:
                self.bridge.collapse(image, len(base), self.state.title or "OpenFill result")
                self._collapsed = True
                after = self.bridge.history(image)
                more = history_added(after, base, 1)
                if more is None or len(base) - more < 1:
                    self.app.log.info("the job's steps were made one, but the History is not as expected")
                    return None
                base, dropped = base[more:], dropped + more
                self._review_len = len(after)
            self._expected_revision = self._revision_now(image)
            self._job_base, self._expected_history = base, after
            return dropped
        except ControlError as err:
            self.app.log.warning("the job's steps were not made one: %s", err)
            return None

    # Keep after the artist turned on several results with the eyes in PhotoCraft's Layers panel: nothing is deleted.
    SEVERAL_VISIBLE = "More than one result is visible. Hide the ones you do not want, or press Keep all."

    def keep(self, which: str) -> str:
        """'selected': delete the hidden variations; 'all': keep them (hidden); 'none': delete all. Returns what the
        artist should be told about the result Keep kept (``_visible_result``), or why there was nothing to keep
        (``_end_review``), else ""."""
        with self._operation_lock:
            if self.busy():
                raise RuntimeError("Wait for generation to finish before keeping or discarding choices.")
            if self.layers and self._dialog_open():  # Keep takes the results back before it copies the kept one
                raise RuntimeError(DIALOG_FIRST)
            return self._keep(which)

    def _clear_choices(self, ended: str = "") -> None:
        """The one place a batch of results ends: kept, discarded, or ``ended`` by itself ("undone", "gone",
        "closed", ``_end_review``). Results an Undo took away are remembered, so Redo brings the card back
        (``_look_for_redo``)."""
        if ended == "undone" and self.image is not None and self.layers:
            with self.state.lock:
                shown = self.state.shown
                labels, figures = list(self.state.variation_labels), list(self.state.variation_figures)
            self._last_batch = {
                "image": self.image, "layers": list(self.layers), "kind": self._choice_kind,
                "info": getattr(self, "_choice_info", None), "labels": labels, "figures": figures, "shown": shown,
                "base": list(getattr(self, "_job_base", [])), "expected": list(getattr(self, "_expected_history", [])),
                "revision": getattr(self, "_expected_revision", None), "collapsed": getattr(self, "_collapsed", False),
                "review_len": getattr(self, "_review_len", None), "review": getattr(self, "review", None),
            }
            self._redo_looks = 0
        self.review = None
        self.layers, self.image, self._choice_kind = [], None, ""
        self._job_base, self._expected_history, self._collapsed = [], [], False
        self._expected_revision = None
        self._suspect = 0
        with self.state.lock:
            self.state.variations = []
            self.state.variation_labels = []
            self.state.variation_figures = []
            self.state.shown = 0
            self.state.variation_set += 1
            self.state.review_where = self.state.more_blocked = ""
            self.state.spot = None
        self.restore_view()  # the selection outline (and tool) OpenFill hid while the results waited

    def _end_review(self, reason: str, *, tell: bool = True) -> str:
        """End the results card because its results left the picture (``ENDED``: undone, gone, closed). With ``tell``
        the cards and the page say why once (``JobState.review_note``); Keep says it itself. Not a choice: nothing
        goes to the choice log."""
        text = ENDED[reason]
        self._clear_choices(reason)
        if tell:
            with self.state.lock:
                self.state.review_note_seq += 1
                self.state.review_note = text
        log = getattr(getattr(self, "app", None), "log", None)
        if log is not None:
            log.info("results card ended: %s", reason)
        return text

    def _presence(self, image: PCImage) -> str:
        """"here", "gone" or "alike" for the results' picture (``PhotoCraftBridge.presence``); a bridge without it says
        only whether the picture is open."""
        if getattr(type(self.bridge), "presence", None) is not None:
            return self.bridge.presence(image)
        return "here" if self.bridge.has_image(image) else "gone"

    def _rows_of(self, image: PCImage) -> tuple[dict[int, dict], list[str]] | None:
        """The results' picture's layers by id and its History, or None when they are not known."""
        if getattr(type(self.bridge), "layer_rows", None) is not None:
            return self.bridge.layer_rows(image)
        rows = self.bridge._flat_layers(image)  # a bridge without layer_rows
        if not isinstance(rows, list):
            return None
        history = self.bridge.history(image)
        return {row["id"]: row for row in rows if "id" in row}, list(history) if isinstance(history, list) else []

    def _why_gone(self, history: list | None) -> str:
        """"undone" when the History got shorter than it was while the results were there (Ctrl+Z, a click in the
        History panel), else "gone" (deleted, merged, flattened)."""
        known = getattr(self, "_review_len", None)
        return "undone" if known is not None and history is not None and len(history) < known else "gone"

    def _follow_now(self) -> str:
        """Check the results against their picture with fresh reads: "ended" when the card ended (picture closed,
        results undone or deleted), "alike" when two pictures cannot be told apart, else "". A result deleted by hand
        leaves the others in review (``_drop_results``). A failed read raises: it is not proof of anything."""
        image = self.image
        if image is None or not self.layers:
            return ""
        how = self._presence(image)
        if how == "alike":
            return "alike"
        if how == "gone":
            self._end_review("closed")
            return "ended"
        seen = self._rows_of(image)
        if seen is None:
            return ""
        rows, history = seen
        ids = {layer.id for layer in self.layers if layer.id is not None}
        missing = ids - set(rows)
        if not missing:
            self._review_len = len(history)
            return ""
        if missing == ids:
            self._end_review(self._why_gone(history))
            return "ended"
        self._drop_results(missing)
        return ""

    def _drop_results(self, missing: set) -> None:
        """Results the artist deleted by hand leave the card; the others stay in review, the shown one still shown."""
        old = list(self.layers)
        with self.state.lock:
            shown = self.state.shown
        current = old[shown] if 0 <= shown < len(old) else None
        self.layers = [layer for layer in old if layer.id not in missing]
        info = getattr(self, "_choice_info", None)
        if isinstance(info, dict) and info.get("by_hand"):
            place = {old.index(layer): i for i, layer in enumerate(self.layers)}
            info["by_hand"] = [place[i] for i in info["by_hand"] if i in place]
        self._expected_history, self._expected_revision = [], None  # the picture changed: Keep works by layer
        with self.state.lock:
            kept = [i for i, layer in enumerate(old) if layer.id not in missing]
            self.state.variations = [layer.name for layer in self.layers]
            self.state.variation_labels = [self.state.variation_labels[i] for i in kept
                                           if i < len(self.state.variation_labels)]
            self.state.variation_figures = [self.state.variation_figures[i] for i in kept
                                            if i < len(self.state.variation_figures)]
            self.state.shown = self.layers.index(current) if current in self.layers else 0
            self.state.variation_set += 1

    def _tidy_here(self) -> bool:
        return getattr(type(self.bridge), "tidy", None) is not None

    def _keep(self, which: str) -> str:
        if which not in ("selected", "all", "none"):
            raise ValueError("Choose Keep, Keep all, or Discard.")
        if not self.image or not self.layers:
            return ""
        how = self._presence(self.image)
        if how == "gone":  # nothing is sent to any other picture
            return self._end_review("closed", tell=False)
        if how == "alike":
            raise RuntimeError(TWO_ALIKE)
        if which == "all":
            self._log_choice(which)
            self._clear_choices("kept_all")
            return ""
        shown, note = self.state.shown, ""
        # Unchanged since the job: the document is as OpenFill's own confirmed switch left it, so the result on
        # screen is the selected one. A result switched in the Layers panel moves the revision: the branch below.
        if self._unchanged_since_job():
            # Everything here works from the job's stored layers (pixels, mask, selection), not
            # from PhotoCraft's live selection, and the job is only forgotten once it worked: a
            # failure leaves the variations in the document and in the picker.
            image, base = self.image, self._job_base
            if which == "none" and self._choice_kind != "expand" and self._tidy_here():
                self.bridge.tidy(image, self.layers)  # one step that one Undo takes back, all results at once
            elif which == "none":
                self.bridge.rewind(image, len(base))  # an expand: as if it had not run, its canvas too
            elif self._choice_kind != "expand" and (not self._collapsed or self._choice_kind == "fill"):
                chosen = self.layers[shown]
                try:
                    self.bridge.keep_one(image, len(base), self.layers, chosen, re.sub(r" \(\d+\)$", "", chosen.name))
                except BaseException:
                    self._remember_history()
                    raise
            else:  # an expand: its canvas stays; the hidden variations go, still one step
                for i, layer in enumerate(self.layers):
                    if i != shown and layer.id is not None:
                        self.client.run("layer.delete", layer=layer.id)
                self.bridge.collapse(image, len(base), self.state.title or "OpenFill result")
        else:
            # Other document history belongs to the user. Remove only existing
            # result layers by ID, even if they were moved out of their group.
            live = {layer["id"]: layer for layer in self.bridge._flat_layers(self.image)}
            ids = {layer.id for layer in self.layers if layer.id is not None}
            if ids and not ids & set(live):  # undone or deleted in PhotoCraft: nothing to keep or discard
                return self._end_review(self._why_gone(self.bridge.history(self.image)), tell=False)
            if which == "selected":
                shown, note = self._visible_result(live, shown)
            if which == "selected" and self.layers[shown].id not in live:
                raise RuntimeError("The selected variation is no longer in the document.")
            if self._tidy_here():  # one History step, whatever was done since, and no empty folder left behind
                chosen = self.layers[shown] if which == "selected" else None
                self.bridge.tidy(self.image, self.layers, chosen,
                                 re.sub(r" \(\d+\)$", "", chosen.name) if chosen is not None else "")
            else:
                for i, layer in enumerate(self.layers):
                    if layer.id in live and (which == "none" or i != shown):
                        self.client.run("layer.delete", layer=layer.id)
            if which == "none" and self._choice_kind == "expand":
                note = CANVAS_STAYS
        self._log_choice(which)
        self._clear_choices("kept" if which == "selected" else "discarded")
        return note

    # The results card follows its picture (menu.Watcher.on_view) ---------------------------------------------------

    def follow_results(self, view: dict) -> None:
        """On the watcher's thread after each look at PhotoCraft (``menu.Watcher.on_view``): while results wait, say
        where their picture is and whether + More can add to it, follow the result whose eye the artist turned on, and
        end the card when its results or its picture are gone. With no results waiting, bring back the results an Undo
        took away once Redo brings them back. Never while a job runs; never waits for Keep or a thumbnail."""
        try:
            self._follow_look(view)
        except Exception as err:  # noqa: BLE001 - the next look tries again
            log = getattr(getattr(self, "app", None), "log", None)
            if log is not None:
                log.debug("results card: look skipped: %s", err)

    def _follow_look(self, view: dict) -> None:
        if self.busy() or not isinstance(view, dict):
            return
        if not self.layers or self.image is None:
            self._suspect = 0
            self._look_for_redo(view)
            return
        self._redo_looks = 0
        odd = self._look(view)
        self._suspect = getattr(self, "_suspect", 0) + 1 if odd else 0
        # Gone or closed must be seen on two looks in a row (about 0.4 s apart), then checked with fresh reads.
        if self._suspect < 2 or not self._operation_lock.acquire(blocking=False):
            return
        try:
            if not self.busy() and self.layers:
                self._suspect = 0
                self._follow_now()
        finally:
            self._operation_lock.release()

    def _look(self, view: dict) -> bool:
        """The cheap part, no PhotoCraft call: whether this look saw something that needs a fresh check (the picture's
        tab or a result layer missing)."""
        image = self.image
        session = view.get("session") or {}
        docs = session.get("documents")
        if image is None or not isinstance(docs, list):
            return False  # nothing known: no conclusion
        tab = next((d for d in docs if d.get("index") == image.index and d.get("name") == image.name
                    and _same_file(image, d)), None)
        if tab is None:
            return True  # closed, moved or renamed: _find tells
        front = session.get("active") == image.index
        where = "" if front else self._display_name(image, docs)
        blocked = MORE_ELSEWHERE.format(name=where) if where else ""
        odd = False
        doc = view.get("document") if front else None
        if isinstance(doc, dict) and doc.get("name") == image.name and isinstance(doc.get("layers"), list):
            from .bridge import flat_tree

            rows = {row["id"]: row for row in flat_tree(doc["layers"]) if type(row.get("id")) is int}
            if any(layer.id not in rows for layer in self.layers):
                odd = True
            else:
                history = doc.get("history")
                if isinstance(history, list):
                    self._review_len = len(history)
                    blocked = self._more_blocked(image, history, doc.get("revision"))
                self._mark_shown(rows)
        with self.state.lock:
            if self.image is image:  # not a batch Keep ended meanwhile
                self.state.review_where, self.state.more_blocked = where, blocked
        return odd

    @staticmethod
    def _display_name(image: PCImage, docs: list) -> str:
        """The results' picture as the card names it: its name, with its folder when another open tab has that name."""
        if image.path and any(d.get("name") == image.name and d.get("index") != image.index for d in docs):
            parts = image.path.replace("\\", "/").rstrip("/").split("/")
            if len(parts) > 1 and parts[-2]:
                return f"{image.name} ({parts[-2]})"
        return image.name

    def _more_blocked(self, image: PCImage, history: list, revision) -> str:
        """Why + More cannot add to these results now ("" when it can): the picture changed after them. A step a
        pick of OpenFill's menu entry left, which the watcher takes out, does not count."""
        if self._choice_kind != "fill" or type(revision) is not int:
            return ""
        from .menu import LABEL_ACTION

        watcher = getattr(self, "watcher", None)
        net = revision - (watcher.own_revisions(image.index, image.name) if watcher is not None else 0)
        if history and history[-1] in LABEL_ACTION:
            history, net = history[:-1], net - 1
        fell = self._dropped_since(history, net)
        if fell is None or (fell and len(getattr(self, "_job_base", [])) - fell < 1):
            return PICTURE_CHANGED
        return ""

    def _mark_shown(self, rows: dict[int, dict]) -> None:
        """The result whose eye the artist turned on in PhotoCraft's Layers panel, when one alone shows, becomes the
        card's shown one (Keep keeps it, as round 1's ``_visible_result`` decides)."""
        on = [i for i, layer in enumerate(self.layers)
              if rows[layer.id].get("visible") is True and self._seen(rows, layer.id)]
        if len(on) != 1 or on[0] == self.state.shown or not self._operation_lock.acquire(blocking=False):
            return
        try:
            if not self.busy() and len(self.layers) > on[0]:
                with self.state.lock:
                    self.state.shown = on[0]
        finally:
            self._operation_lock.release()

    def _look_for_redo(self, view: dict) -> None:
        """Redo brought back the results an Undo took away (``_clear_choices``): their ids are all in the picture in
        front again, on two looks in a row. The card comes back as it was; Keep and Discard then work by layer."""
        from .bridge import layer_ids

        last = getattr(self, "_last_batch", None)
        if last is None:
            self._redo_looks = 0
            return
        image = last["image"]
        session, doc = view.get("session") or {}, view.get("document")
        back = (session.get("active") == image.index and isinstance(doc, dict) and doc.get("name") == image.name
                and isinstance(doc.get("layers"), list)
                and {layer.id for layer in last["layers"]} <= layer_ids(doc["layers"]))
        self._redo_looks = getattr(self, "_redo_looks", 0) + 1 if back else 0
        if self._redo_looks < 2 or not self._operation_lock.acquire(blocking=False):
            return
        try:
            if self.busy() or self.layers or self._last_batch is not last:
                return
            self._last_batch, self._redo_looks = None, 0
            self.image, self.layers, self._choice_kind = image, list(last["layers"]), last["kind"]
            if last["info"] is not None:
                self._choice_info = last["info"]
            self._job_base, self._expected_history = last["base"], last["expected"]
            self._expected_revision, self._collapsed = last["revision"], last["collapsed"]
            self._review_len, self._suspect = last["review_len"], 0
            self.review = last.get("review")
            with self.state.lock:
                self.state.spot = self.review.spot if isinstance(self.review, spot.Review) else None
                self.state.variations = [layer.name for layer in self.layers]
                self.state.variation_labels, self.state.variation_figures = last["labels"], last["figures"]
                self.state.shown = last["shown"] if 0 <= last["shown"] < len(self.layers) else 0
                self.state.variation_set += 1
        finally:
            self._operation_lock.release()

    def _visible_result(self, live: dict[int, dict], shown: int) -> tuple[int, str]:
        """Which result Keep keeps once the document changed, read from the live flat ``layer.list`` rows ``live`` (by
        id): the one result the picture shows (its eye on and the eye of every folder it is in, ``_seen``), also when
        the artist switched results in PhotoCraft's Layers panel (the picker then follows it, and so does the choice
        log). With several showing nothing is deleted; a result whose eye is on inside a switched-off folder does not
        count (after + More each batch has a folder of its own). With none showing, the one result whose eye is on,
        else the selected one, as the Keep button names it. Unknown eyes (an older reply) change nothing. The note names
        the result kept when it was not the selected one, or says that it is hidden: its eye or a folder's is off."""
        eyes = [live[layer.id].get("visible") if layer.id in live else None for layer in self.layers]
        on = [i for i, eye in enumerate(eyes) if eye is True]
        shows = [i for i in on if self._seen(live, self.layers[i].id)]
        if len(shows) > 1:
            raise RuntimeError(self.SEVERAL_VISIBLE)
        kept = shows[0] if shows else on[0] if len(on) == 1 else shown
        if kept != shown:
            with self.state.lock:
                self.state.shown = kept
        if eyes[kept] is not None and not self._seen(live, self.layers[kept].id):
            named = f"result {kept + 1}" if len(self.layers) > 1 else "the result"
            return kept, f"Kept {named}. It is hidden in PhotoCraft's Layers panel."
        return kept, (f"Kept result {kept + 1}, the one visible in PhotoCraft." if kept != shown else "")

    @staticmethod
    def _seen(rows: dict[int, dict], layer_id: int | None) -> bool:
        """Whether the layer shows in the picture: its eye and the eye of every folder it is in are on (``rows``: flat
        ``layer.list`` rows by id, with their ``parent``)."""
        row, passed = rows.get(layer_id), set()
        while row is not None and row.get("id") not in passed:
            if row.get("visible") is False:
                return False
            passed.add(row.get("id"))
            row = rows.get(row.get("parent"))
        return True

    def _log_choice(self, which: str) -> None:
        """One line per removal or automatic edit the artist kept or discarded: the methods offered and
        the one kept. It stays in this profile and holds no pixels or prompts; the ratings behind
        Automatic can grow from it."""
        labels = [layer.label for layer in self.layers]
        if self._choice_kind != "fill" or not any(labels):
            return
        info = getattr(self, "_choice_info", None) or {}
        shown = self.state.shown
        kept = labels[shown] if which == "selected" and 0 <= shown < len(labels) else which
        row = {"t": round(time.time()), "kept": kept, "offered": labels, "automatic": bool(info.get("automatic")),
               "share": info.get("share")}
        if len(set(labels)) < len(labels) and which == "selected" and 0 <= shown < len(labels):
            row["kept_index"] = shown  # zero-based position also distinguishes two repairs with the same label
        for key in ("preview_ms", "ready_ms"):
            if key in info:
                row[key] = info[key]
        if info.get("cast"):
            row["cast"] = info["cast"]  # the shadow or reflection Remove took along with the object
        drawn = [sharpness.known(getattr(layer, "drawn", None)) for layer in self.layers]
        if any(value is not None for value in drawn):
            # The share of the picture's resolution each was drawn at: whether a soft result was passed over.
            row["drawn"] = [None if value is None else round(value, 3) for value in drawn]
        if info.get("by_hand"):
            row["by_hand"] = list(info["by_hand"])  # zero-based: the repairs + More added with a method picked by hand
        name = "edit-choices.jsonl" if info.get("edit") else "removal-choices.jsonl"
        try:
            with (self.bridge.profile / name).open("a", encoding="utf-8") as log:
                log.write(json.dumps(row) + "\n")
        except (OSError, AttributeError, TypeError):
            pass  # a note for later tuning; never worth failing a Keep

    def _remember_history(self) -> None:
        """After a Keep that failed: the document's history as it is now, so Keep can be tried
        again when the variations are still (or again) the job's last step."""
        try:
            self._expected_history = self.bridge.history(self.image)
            self._expected_revision = self._revision_now(self.image)
        except ControlError:
            self._expected_history = []
            self._expected_revision = None

    def _dropped_since(self, now: list, revision) -> int | None:
        """How many of the batch's oldest History states PhotoCraft dropped since OpenFill last confirmed its History
        (a full History drops the oldest state at every step), when nothing else changed: ``now`` is that History less
        those states and ``revision``, read net of menu picks, is the same. None when the picture changed."""
        expected = getattr(self, "_expected_history", [])
        if not expected or revision != getattr(self, "_expected_revision", None):
            return None
        return history_dropped(now, expected)

    def _trim(self, dropped: int) -> bool:
        """Forget the ``dropped`` oldest states in the batch's bookkeeping, so the index of its first state stays
        right. False, and nothing forgotten, when that first state fell off too: Keep and Discard then work by layer."""
        if not dropped:
            return True
        base = getattr(self, "_job_base", [])
        if len(base) - dropped < 1:
            return False
        self._job_base, self._expected_history = base[dropped:], self._expected_history[dropped:]
        return True

    def _batch_intact(self, now: list, revision) -> bool:
        """Whether nothing was done in the picture since the batch (``_dropped_since``), its bookkeeping trimmed to
        PhotoCraft's dropped states; then Keep and Discard can take its steps back and + More can add to it."""
        fell = self._dropped_since(now, revision)
        return fell is not None and self._trim(fell)

    def _unchanged_since_job(self) -> bool:
        """True when the document's history is still as the last job and the picker left it (nothing else was done
        since, its oldest states may have fallen off a full History), so the job's step can be taken back."""
        if not self._expected_history or self.image is None:
            return False
        try:
            return self._batch_intact(self.bridge.history(self.image), self._revision_now(self.image))
        except ControlError:
            return False


# What the artist is told when only the object's own edge and contact shadow beside the selection went too.
RIM_WORDS = "edge and shadow"
# The same when the shadow look-up did not run (its CAST_MISSED notice is shown too): only what the rim step took,
# so the notice does not read as if the object's shadow had been looked for and removed.
RIM_ONLY_WORDS = "edge and contact shadow"
RIM_TOLD = 0.03   # the share of the selection the rim step adds before the artist is told; under it, a texture line or two
# Why a removal went ahead without looking for the object's shadow and reflection, when the artist should know. The
# notes name the computer Select uses (cast.missed); these are the same words for an unnamed engine.
CAST_MISSED = {why: cast.missed(why, "the selection engine") for why in ("off", "busy", "model")}
# A find that adds less than this share of the selection beyond it was already selected (Service._take_cast_along).
COVERED = 0.01


def _solid_count(mask) -> int:
    return mask.point(lambda v: 255 if v >= 128 else 0).histogram()[255]


# Notes the artist should check before keeping a result (amber on the cards); the others say how it got there.
WARN_NOTES = (LAST_METHOD, "may contain a replacement object", "Every method left part", "Part of the object may remain")


def _note_level(text: str) -> str:
    return "warn" if any(sign in text for sign in WARN_NOTES) else "info"


def _cannot_select(err: BaseException) -> bool:
    """Whether the computer cannot run Select at all (no Detect node, encoder or PreviewAny): outcome words it."""
    from .wevisone import SelectModelMissing

    return isinstance(err, SelectModelMissing)


def _tool_of(kind: str, params: dict[str, Any]) -> str:
    """The Canvas tool a job belongs to, whose card shows its line (canvas_say): the panel's own "tool" when it sends
    a known one, else worked out from the job. Grow is the Remove bar's; an Edit with margins is Expand's."""
    given = params.pop("tool", None)
    if given in TOOLS:
        return given
    if (kind == "fill" and params.get("remove")) or (kind == "select" and params.get("action") == "grow"):
        return "remove"
    if kind == "expand" or (kind == "fill" and getattr(params.get("_canvas_request"), "margins", None)):
        return "expand"
    return kind


def _check_scope(params: dict[str, Any]) -> None:
    """The layer choice a panel sent (``layer_scope.View.params``): "scope" is "picture" (also when it is left out, as
    scripts and older panels do) or "layer", with an optional layer id and name. Anything else is refused at once."""
    scope = params.get("scope", layer_scope.PICTURE)
    layer, name = params.get("layer"), params.get("layerName")
    if (scope not in (layer_scope.PICTURE, layer_scope.LAYER) or (layer is not None and type(layer) is not int)
            or (name is not None and not isinstance(name, str))):
        raise ValueError(layer_scope.BAD_SCOPE)


def _missed(err: BaseException) -> str:
    """"off", "busy", "model" or "" for an error that stopped the shadow look-up (see CAST_MISSED)."""
    from .wevisone import EngineBusy, EngineNotRunning, SelectModelMissing, refused

    if isinstance(err, SelectModelMissing):
        return "model"  # this computer cannot run Select at all: said quietly, on every removal
    if isinstance(err, EngineNotRunning):
        return "off"
    if isinstance(err, (EngineBusy, BackendUnavailable)):
        return "busy"
    if type(err) is ComfyApiError and not err.status:
        # Not reached. Refused: the engine stopped between its health check and the questions. Otherwise a wait
        # that ran out or was interrupted: busy.
        return "off" if refused(err) else "busy"
    return ""


def _choices(app, **options):
    """The app's own choices in place of saved settings while a job runs (``App.choosing``). An app
    without it, such as a test double, runs with what it has."""
    if getattr(type(app), "choosing", None) is None:
        return contextlib.nullcontext()
    return app.choosing(**options)


def _history_holds(now: list[str], base: list[str]) -> bool:
    """Whether the history ``now`` is ``base`` as a job found it, or that with its oldest states dropped: PhotoCraft
    keeps a limited number of states (50 by default) and drops the oldest when a step is added, also the step of a
    menu pick that OpenFill's watcher takes out again. The revision, read net of those picks, tells real changes."""
    return history_dropped(now, base) is not None


def _visibility_steps(history: list[str], before: list[str], steps: int) -> bool:
    """Whether ``history`` is ``before`` with ``steps`` "Layer Visibility" states added (a thumbnail switch), its
    oldest states possibly dropped by a full History."""
    return (history_added(history, before, steps) is not None
            and history[len(history) - steps:] == ["Layer Visibility"] * steps)


def selection_share(snapshot: dict[str, Any]) -> float | None:
    """The share of the picture inside the selection's bounds, from what the panels know of the document (``photocraft``):
    the most the selection can cover, known without reading it. None without a selection."""
    try:
        document, bounds = snapshot.get("document") or {}, snapshot.get("selection")
        width, height, area = int(bounds[2]), int(bounds[3]), int(document["width"]) * int(document["height"])
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    if width <= 0 or height <= 0 or area <= 0:
        return None
    return min(1.0, width * height / area)


def _older_name(app, available) -> str:
    """The short name of the method ``_older_method`` gives, where it is known before the canvas is read (H3), for the
    advice to name; else "" (the colours and edges around the selection decide it)."""
    shown = H3_IMAGE_ID in available and model_visible(app.settings, H3_IMAGE_ID, "remove")
    return removal_plan.short_label(H3_IMAGE_ID) if app.settings.remote_fibo and shown else ""


def _older_method(app, available, visible, selection) -> str:
    """The method the older advice gives a selection where none of the rated methods is installed for one its size:
    H3 on an engine that shows it, else the one the colours and edges around the selection suggest (``recommend``,
    measured here on the job's own copy of the canvas instead of the panel's samples)."""
    if app.settings.remote_fibo and H3_IMAGE_ID in available:
        return H3_IMAGE_ID
    try:
        left, top, right, bottom = selection.getbbox()
        rgba = visible if visible.mode == "RGBA" else visible.convert("RGBA")   # no copy of the whole canvas for ~150 pixels

        def pixel(x, y):
            return tuple(value / 255 for value in rgba.getpixel((x, y)))

        features = selection_advice.inspect_pixels(rgba.size, (left, top, right - left, bottom - top), pixel)
    except Exception:  # noqa: BLE001 - nothing to measure: Local needs no engine and always has a repair
        return TEXTURE_REMOVAL
    return recommend(features, available, app.settings.remote_fibo)["method"]


def _joined(labels: list[str], noun: str = "repairs") -> str:
    """The panel's done line after an automatic removal or edit: which methods made the results."""
    names = [label for label in labels if label]
    if len(names) < 2:
        return ""
    count = {2: "Two", 3: "Three", 4: "Four", 5: "Five"}.get(len(names), str(len(names)))
    return f"{count} {noun}: {', '.join(names[:-1])} and {names[-1]}. Keep the {'better' if len(names) == 2 else 'best'} one."


SETUP_STEPS = {
    "verifying": "Checking the download...",
    "unpacking": "Unpacking ComfyUI (a few minutes)...",
    "nodes": "Installing the inpaint nodes...",
    "packages": "Installing packages...",
}


def setup_step_text(state: str, done: int, total: int) -> str:
    """What the ComfyUI download is doing, for the panel."""
    from openfill import catalog as cat

    if state == "downloading":
        return f"Downloading ComfyUI: {cat.human_size(done)} of {cat.human_size(total)}"
    if state == "unpacking" and total:
        return f"Unpacking ComfyUI: {cat.human_size(done)} of about {cat.human_size(total)}"
    return SETUP_STEPS.get(state, "Getting ready...")


def gimp_comfy_dirs() -> list[str]:
    """ComfyUI folders set in OpenFill for GIMP's settings (newest GIMP first)."""
    import json
    import os
    import sys
    from pathlib import Path

    home = Path.home()
    if sys.platform == "win32":
        bases = [Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming") / "GIMP"]
    elif sys.platform == "darwin":
        bases = [home / "Library" / "Application Support" / "GIMP"]
    else:
        config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
        bases = [config / "GIMP", home / ".var" / "app" / "org.gimp.GIMP" / "config" / "GIMP"]
    found = []
    for base in bases:
        for cfg in sorted(base.glob("*/openfill/config.json"), reverse=True):
            try:
                folder = json.loads(cfg.read_text(encoding="utf-8")).get("comfy_dir")
            except (OSError, ValueError):
                continue
            if isinstance(folder, str) and folder and folder not in found:
                found.append(folder)
    return found
