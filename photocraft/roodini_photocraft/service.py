# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The companion's engine: one Roodini job at a time against the active PhotoCraft document.

``JobState`` is what the web page polls; ``WebRunner`` is ``App.runner_cls`` (the GTK
progress window's stand-in); ``Service`` runs fill, expand and text to image in a
worker thread and keeps the variations of the last job for the picker.
"""

from __future__ import annotations

import contextlib
import gc
import itertools
import json
import re
import threading
import time
import traceback
from dataclasses import dataclass, field, replace
from typing import Any

from roodini import engine_files, engine_removal, png, setup_plan
from roodini.app import App, NothingSelected
from roodini.backend import BackendError, BackendUnavailable, GenerationCancelled, describe_error
from roodini.comfy_api import ComfyApiError, ComfyClient
from roodini.config import model_visible, validate_generation_settings
from roodini.job_inputs import reuse_inputs
from roodini.progress import parse_preview_frame
from roodini.remote_models import H3_IMAGE_ID
from roodini.server import EngineDidNotStart
from roodini.setup_plan import PART_OF, PARTS
from roodini.supervisor import process_name
from roodini.workflow import SELECTION_EDIT_TEMPLATES, generate_reference_limit, model_display_name

from . import (
    brand,
    cast,
    edit_plan,
    engine_link,
    generate,
    generate_size,
    keep_order,
    layer_scope,
    layer_steps,
    outcome,
    outpaint,
    quick_mask,
    removal_plan,
    selection_advice,
    setup_words,
    sharpness,
    spot,
    try_out,
)
from . import names as vocabulary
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
from .gimp_side import gimp_comfy_dirs
from .lent_tool import LentTool
from .menu import ENTRIES as MENU_ENTRIES
from .menu import facts_of
from .references import ReferenceImages
from .removal_advice import H3_TIP, TEXTURE_REMOVAL, recommend
from .removal_plan import AUTO_REMOVAL
from .selection import (
    DRAW_FIRST,
    MASK_ONLY_EDITS,
    NOTHING_TO,
    OTHER_PICTURE,
    SELECT_AND_MASK,
    STALE,
    Outcome,
    Parts,
    Refused,
    Selection,
    key_for,
    lit_in,
    selection_only,
)
from .selection_advice import SelectionSampler, live_selection_key, picture_key, selection_key, tab_file
from .selection_cache import Cut, alike
from .setup_run import Setup
from .setup_view import HARD, SOFT
from .staged_preview import offer as offer_preview
from .tips import NO_PICTURE
from .uncover import Uncover
from .updates import CLOSES, Updates

NO_SELECTION = "Select an area first: Marquee, Lasso or Object Selection. Select > All works on the whole image."
TEXTURE_LABEL = "Local background repair"  # the saved key of the patch without AI (names.RESULTS shows its name)
# Round 4's words where the results are told (names.RESULTS for their labels): a patch, not a repair; no "Local".
PATCHED = "Background patched."
STOPS_SOON = "The AI engine stops in a moment."
LETTERING_NOTE = "Lettering without AI fits the new word across the spaces between the original letters."
REMOVE_SELECTION = "Select the object and its shadow, leaving some background outside the selection."
# How long a job's check waits once for the menu watcher (menu.Watcher.interval 0.4 s) to take out the step a pick of
# Roodini's entry left, before it calls a changed revision a change.
PICK_SETTLE = 0.6

# The setup on the page in the browser (Service.setup_progress): the screens that ask, those that say how far it is or what is in its
# way, and the buttons that need neither a card of their own nor Windows' folder window.
ASKING = ("look", "plan", "plan_way", "no_room", "sac_first", "comfy_app", "intel_mac")
UNDER_WAY = ("run", "paused", "part", "fault", "elsewhere", *SOFT.values(), *HARD.values())
ON_THE_PAGE = ("start", "pause", "go_on", "now", "again", "retest", "redo", "other_build", "no_card", "without", "runtime", "nvidia", "sac",
               "browser", "storage", "release", "comfy_page", "open_folder")


def _plural(n: int, one: str, many: str) -> str:
    return one if n == 1 else many


# Finished results are never thrown away without the artist's word (Service._place, Service._ask). While a dialog is
# open in PhotoCraft, Roodini waits for it; when the picture really changed, was closed or changed size, it asks.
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
    "alike": lambda n: ("Roodini cannot tell your picture from another open one. "
                        f"Open the {_plural(n, 'result', 'results')} as a new picture?"),
    "blocked": lambda n: (f"PhotoCraft did not take the {_plural(n, 'result', 'results')}. "
                          "Close any open dialog and try again."),
    "dialog": READY_WAIT,
    "elsewhere": lambda n: (f"Your {_plural(n, 'result is', 'results are')} ready. "
                            f"{_plural(n, 'It goes', 'They go')} in as soon as you are back in the picture."),
    "drawing": lambda n: (f"Your {_plural(n, 'result is', 'results are')} ready. "
                          f"{_plural(n, 'It goes', 'They go')} in as soon as your hand rests."),
}
# The answers each question offers (the waiting card's and the browser's buttons): Add (or Try again), New picture,
# Discard. While a dialog is open only Discard.
CHOICES = {"dialog": ("discard",), "elsewhere": ("add", "discard"), "drawing": ("add", "discard"),
           "changed": ("add", "discard"), "resized": ("new", "discard"),
           "closed": ("new", "discard"), "alike": ("new", "discard"), "blocked": ("add", "new", "discard")}
NEW_PICTURE = {
    "closed": lambda n: f"Your picture was closed, so the {_plural(n, 'result', 'results')} opened as a new picture.",
    "resized": lambda n: (f"Your picture changed size, so the {_plural(n, 'result', 'results')} "
                          "opened as a new picture."),
    "alike": lambda n: (f"Roodini could not tell your picture from another, so the {_plural(n, 'result', 'results')} "
                        "opened as a new picture."),
}
DISCARDED = "Discarded. Nothing was changed."
FRAME_LEFT = ("Discarded. The canvas grew, but the results were not added. Check the layers and History, and use Undo "
              "to take the new size back.")
DIALOG_FIRST = "Close the PhotoCraft dialog first, then try again."
HELD_FIRST = "Add or discard the waiting results first."
RUNNING = "A job is already running."
RESULTS_FIRST = "Keep or discard the results before changing the selection."
NOTHING_WAITING = "Nothing is waiting for that answer."
# While finished results go in, PhotoCraft shows helper tabs for two to four seconds: a stroke or a lasso under way is
# cut off, and the next one is drawn in a helper tab. So nothing goes in while a mouse button is down or was in the last
# HAND_PAUSE. Where one was, the artist draws: the waiting card says that the results are there, and they go in once the
# hand has rested for HAND_RESTS. After a run of less than SHORT_RUN it still lies on Roodini's button: no pause then.
HAND_PAUSE, HAND_RESTS, SHORT_RUN = 0.5, 1.5, 5.0
PICK_LIMIT, LASSO_ENDS = 20.0, 0.25  # s a pick waits for a lasso that is being drawn; until PhotoCraft has closed that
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


# History steps that change only the selection, and the step a pick of Roodini's menu entry leaves: done during a job,
# they are no change to the picture its results go into (``Service._what_changed``).
MENU_LABELS = frozenset(label for _action, label in MENU_ENTRIES) | frozenset(brand.LEGACY_MENU_LABELS)
BENIGN_STEPS = frozenset(MASK_ONLY_EDITS) | MENU_LABELS
# Automatic Remove's note when the method that failed or left the object was the last one it had for the selection.
LAST_METHOD = "No other method suits a selection this size."
# The Computer card's Delete them while a job runs, and a job asked for while the old pictures are being deleted.
PICTURES_BUSY = "Finish the current job first."
PICTURES_DELETING = "Wait for the old pictures to be deleted."
BUSY = "A computer change or connection check is already running."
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
TWO_ALIKE = "Two open pictures look the same, so Roodini changed neither. Close one of them and try again."
TWO_ALIKE_JOB = "Two open pictures look the same, so Roodini added the results to neither."
CANVAS_STAYS = "The canvas keeps its new size, because the picture changed after Expand."
# An Expand on Roodini's own engine that stopped partway, when its new canvas could not be taken back
# (Service._take_back): what is left, and how to go back.
EXPAND_LEFT = ("The canvas of {name} has already changed. "
               "To go back, use Undo in PhotoCraft until the old canvas returns.")
EXPAND_LEFT_CLOSED = "If you saved {name} before closing it, the file already has the new canvas."
# + More after an Expand is greyed with this where it cannot add to the results (Service.expand_more).
EXPAND_ONE = "This Expand cannot make more results. To try again, press Discard, then Expand."
LAYERS_CHANGED = "The result layers changed. Check the Layers panel in PhotoCraft."
# Generate's results card for a new picture it made (round 3 #26): Discard closes that picture without saving, unless
# it changed since; a picture PhotoCraft would not delete stays as a hidden layer.
MADE_CLOSED = "Discarded. The new picture was closed without saving."
MADE_STAYS = ("The new picture changed after it was made, so it stays open. "
              "Close it in PhotoCraft if you do not want it.")
MADE_HIDDEN = "Kept. PhotoCraft would not delete the other pictures, so they stay as hidden layers."
# Change this one: Keep the picture, select all of it, then Edit. When the Select All did not happen.
CHANGE_SELECT = "Kept. Choose Select All in PhotoCraft, then describe the change."
CHANGE_NONE = "There is no generated picture to change."
# An Edit with a model picked by hand that gave the selection back as it was (edit_check.unchanged).
EDIT_UNCHANGED = "{name} changed almost nothing here. Try {other}."
NOTE_LEVELS = ("warn", "done", "info")
TOOLS = ("generate", "fill", "select", "remove", "expand")
# Results that Discard or Keep took out stay in Roodini's memory until the next run starts, for Bring back
# (Service.bring_back): the last set only, and only while its pixels, masks and selection come to at most this many
# bytes. The set was already in memory while its card was open, and it goes when the next run starts, before that run
# reads the picture, so keeping it never raises the companion's peak. 512 MiB holds the largest batch Roodini makes of
# a 24-megapixel photo (five whole-picture results of 96 MB each and their 24 MB selection); a larger set is let go.
# Nothing is kept on ComfyUI, which deletes a job's discarded results on this computer when the job ends.
SET_ASIDE_LIMIT = 512 * 1024 * 1024
# A run that let go of this many bytes of results, or made as many, asks for one garbage collection on the Tk thread at
# the next quiet moment (Service._mark_collect): a whole-picture result of a 12-megapixel photo is 48 MiB.
COLLECT_AFTER = 64 * 1024 * 1024
NOTHING_TO_BRING = "There is nothing to bring back. Results are kept only until you run again."
BRING_CLOSED = "The picture these results were made in is closed, so they cannot come back."
BRING_RESIZED = "The picture changed size since these results were made, so they cannot come back."
BRING_MOVED = "The canvas changed since these results were made, so they cannot come back."
BRING_FIRST = "Keep or discard the current results first."
BRING_WAIT = "Wait for the current job to finish."
# Stop and use this one: Automatic stops the candidates it has not finished and offers the ones it has.
NOTHING_FINISHED = "No result is finished yet. Cancel stops the job."


def STOPPED_EARLY(n):  # noqa: N802 - a sentence, as the constants around it
    return ("You stopped Automatic early. " + _plural(n, "This is the result it had finished.",
                                                      "These are the results it had finished."))


def LOST_LATER(name, n, planned):  # noqa: N802 - a sentence
    """The computer stopped answering when some of the results were finished: those are kept."""
    return f"{name} stopped answering after {n} of {planned} results."


def ASIDE_WORDS(how, n):  # noqa: N802 - a sentence
    """The line a Discard or a Keep leaves when the results it took out can come back (Bring back). "closed": a new
    picture of Generate's that Discard closed, whose own note (MADE_CLOSED) comes before it."""
    head = {"kept": _plural(n, "The other result was taken out.", "The other results were taken out."),
            "held": DISCARDED, "closed": ""}.get(how, _plural(n, "Result discarded.", "Results discarded."))
    return f"{head} You can bring {_plural(n, 'it', 'them')} back until you run again.".strip()


class Light(tuple):
    """(the source picture, its objects), as ``Service.things`` gives them."""

    picture: tuple | None = None  # selection_advice.picture_key of the picture they are of
    # The parts of those objects, for the slider of Select's bar (wevisone.steps). They come list after list
    # (``Service.deepen``) and one by one (``Service.deepen_at``); ``every``: all the lists have been asked for.
    listed: tuple[Cut, ...] = ()
    single: tuple[Cut, ...] = ()
    every: bool = False

    @property
    def parts(self) -> tuple[Cut, ...]:
        return self.listed + self.single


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
    # How many of an Automatic job's candidates are finished while it works on more, and whether the artist asked to
    # stop there and use them (Service.use_finished, the progress card's Stop and use this one).
    candidates_done: int = 0
    use_finished: bool = False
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
    told: str = ""  # what the last finished step said (WebRunner.done), for the end of the job
    stage_word: str = "Result"  # what one of those results is called in the progress line
    shown: int = 0
    removal_summary: str = ""
    variation_set: int = 0
    notices: list[str] = field(default_factory=list)
    # Why the last results card ended by itself (Service._end_review), told once per seq; where its picture is when
    # another one is in front ("" in front); why + More cannot add to it now ("" when it can).
    review_note: str = ""
    review_note_seq: int = 0
    # How the results of the last run ended (Service._clear_choices): kept, kept_all, discarded, undone, gone or closed.
    # "" from the start of a run until then.
    ended: str = ""
    review_where: str = ""
    more_blocked: str = ""
    # A Discard left Generate's new picture open because it changed (MADE_STAYS): true until that picture is closed,
    # so the tool's line that says so goes with it (Service._look_made_left).
    made_stays: bool = False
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
    # What an Expand that stopped partway left in the picture (Service._take_back, also in ``message``), "" for nothing.
    left: str = ""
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
                "candidatesDone": self.candidates_done,
                "usingFinished": self.use_finished,
                "engineLost": self.engine_lost,
                "finished": self.finished,
                "ended": self.ended,
                "reviewNote": {"seq": self.review_note_seq, "text": self.review_note},
                "reviewWhere": self.review_where,
                "moreBlocked": self.more_blocked,
                "madeStays": self.made_stays,
                "ready": self.ready,
                "held": self.held,
                "heldCount": self.held_count,
                "heldName": self.held_name,
                "heldChoices": list(self.held_choices) if self.held else [],
                "serial": self.serial,
                "tool": self.tool,
                "detail": self.detail,
                "left": self.left,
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
        self.name, self.sent = model_name, 0.0  # the model, and when its last picture was asked for
        with self.state.lock:
            self.state.title, self.state.model = title, model_name
            if self.state.state != "running":
                self.state.state, self.state.started, self.state.fraction = "running", time.time(), 0.0

    def _progress(self, fraction: float, text: str) -> None:
        if "Submitting" in text:  # the engine is asked now (ComfyBackend)
            self.sent = time.monotonic()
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
        # Stop and use this one stops the candidate being made the way Cancel does; the finished ones are kept.
        return self.state.cancel_requested or getattr(self.state, "use_finished", False)

    def next_round(self) -> None:
        pass

    def run(self, job: Any) -> object:
        self.drawn = False  # a removal's guide was drawn by the same runner: its model loads now, nothing is finished
        result = job(self._progress, self._preview, self._cancelled)
        if self.state.cancel_requested:
            raise GenerationCancelled("cancelled by the user after the result arrived")
        worked = getattr(self.app, "model_worked", None)  # only the app of this computer's own engine has it (Service)
        if self.sent and callable(worked):
            worked(self.name, time.monotonic() - self.sent, result)
        return result

    def done(self, message: str = "Done", close_after_ms: int = 1000) -> None:
        with self.state.lock:
            self.state.told = message  # said when the job ends: "Added layer" is not true yet, more results may follow

    def fail(self, error: BaseException) -> None:
        pass  # Service records the outcome


class Service:
    """Owns the PhotoCraft connection, Roodini's App and the one running job."""

    engine = ""  # how the last start of the AI engine went (``__init__`` says more)
    setup: Setup | None = None  # the setup of the AI on this computer, one for the whole companion
    tester: try_out.Tester | None = None  # tries what it has put there (``warm_up`` begins it)
    renewing = False  # ``_warm`` stops the engine before it starts it: a pick waits for that too
    _front: dict | None = None  # the picture the artist has in front while Roodini works in another one (``_front_again``)
    _beginning = threading.Lock()  # held for the moment in which a job begins, or that stop: whichever comes second sees the other
    parts_came: Any = None  # the toolbars' next look at the models comes at once (bar.Refresher)
    show_setup: Any = None  # opens the setup's card (bar.Bar)
    hardware: Any = None  # what this computer's graphics card is, once the toolbars have looked (bar.Refresher)
    hand_down: Any = None  # tells whether a mouse button is down now (tether.Tether.down); set by the bar
    hands_on: float = float("-inf")  # when the person has last pressed or typed something on Roodini's own windows (bar.Bar)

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
        self.app.model_worked = self._model_worked
        self.routes = EngineRoutes(self.app, bridge.profile)
        self.cloud = CloudSettings(bridge.profile)
        self._cloud_active = False
        if not self.routes.app_for("edit").settings.remote_fibo:
            try:
                self._find_comfy()
            except BackendError as err:  # a full drive: the folder is used all the same, and stored with the next change
                self.app.log.warning("the ComfyUI folder was not stored: %s", err)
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
        self._unwanted = threading.Event()  # nobody wants the engine any more that is starting (``stop_engine``)
        self.image: PCImage | None = None
        self.layers: list[PCLayer] = []
        self._choice_kind = ""
        # The document's history before the last job, and as the job and the picker left it:
        # while it is still that, Keep and Discard can take the result back and leave one
        # clean step (Keep) or none (Discard) instead of piling deletes on top.
        self._job_base: list[str] = []
        self._expected_history: list[str] = []
        self._expected_revision: int | None = None
        self._collapsed = False  # the job's several steps were made into one (an expand)
        # The picture's History as Roodini last left it with the waiting results: + More compares with it, as a job does
        # (_same_picture). Kept also when Keep and Discard can no longer take the batch's own steps back.
        self._history_left: list[str] = []
        # What the waiting batch was made from (_job), for + More, Bring back and Redo: "selection", the one its first
        # run read (PIL "L"; None with "whole", an Edit of the whole picture), and "grown", how an Expand changed the
        # canvas (_grown).
        self._batch: dict[str, Any] = {}
        # The results card's picture as the watcher follows it (follow_results): looks in a row that saw the results
        # missing, the History length while they were there, and the batch an Undo took away, for Redo to bring back.
        self._suspect = 0
        self._review_len: int | None = None
        self._last_batch: dict[str, Any] | None = None
        self._redo_looks = 0
        # + More's results an Undo took off the card while the first ones stayed, newest last, for Redo to bring back
        # (_drop_results, _look_for_part_redo), and the looks in a row that saw the newest back.
        self._undone_parts: list[dict[str, Any]] = []
        self._part_looks = 0
        # Generate's new picture a Discard left open (MADE_STAYS), until the watcher sees it closed (_look_made_left).
        self._made_left: PCImage | None = None
        self._made_looks = 0
        # Runs ``fn`` on the Tk thread (Bar.call_soon), set by the launcher; None without Roodini's windows. A run that
        # let go of a large batch asks for one garbage collection there at a quiet moment (_collect_when_quiet).
        self.ui_call = None
        self._collect_due = False
        # The waiting batch's changed spot and its original, from memory (spot.Review): thumbnails, Compare and Hold.
        self.review = None
        # The selection outline Roodini hides while results wait, and puts back (uncover.Uncover).
        self.uncover = Uncover(client, getattr(bridge, "profile", None), busy=self.busy,
                               log=getattr(self.app, "log", None))
        # PhotoCraft's tool while Pick or the brush has it, and the artist's own to give back (lent_tool.LentTool).
        self.lent = LentTool(client, getattr(bridge, "profile", None), busy=self.busy,
                             log=getattr(self.app, "log", None))
        # The launcher starts it and ends it.
        self.setup = Setup(self.app, getattr(bridge, "profile", None) or self.app.paths.base)
        # A newer Roodini. The launcher says where this one is installed: any other copy is never changed.
        self.updates = Updates(getattr(bridge, "profile", None) or self.app.paths.base)
        self.tester = try_out.Tester(self)

    def _find_comfy(self) -> None:
        """First start: use the ComfyUI the GIMP plug-in uses (as Roodini or OpenFill). Any other one on this computer is only
        named by the setup, never used by itself."""
        from pathlib import Path

        from roodini import setup_state
        from roodini.config import comfy_layout

        if self.app.settings.remote_fibo:
            return
        if comfy_layout(self.app.settings.comfy_dir) is not None:
            return
        wish = setup_state.Wish.load(self.app.paths.base)
        if wish is not None and wish.made:  # the setup was answered: it says which ComfyUI the tools work with, or that there is none
            folder = setup_state.engine_folder(wish)
            if folder is not None and Path(self.app.settings.comfy_dir) != folder:  # config.json was lost, or damaged by a power cut
                self.app.expect_engine(folder.parent)
            return
        for folder in gimp_comfy_dirs():
            if comfy_layout(folder) is not None:
                self.app.use_comfy_dir(folder)
                self.app.log.info("using the ComfyUI the GIMP plug-in uses: %s", folder)
                self.rescan_models()
                return

    def rescan_models(self) -> None:
        """The catalog plus the user's own model files in the (new) ComfyUI folder."""
        from roodini import catalog as cat
        from roodini import local_models

        app = self.app
        if app.settings.remote_fibo:
            app.refresh_remote_models(force=True)
            return
        try:
            entries, root, found = cat.load_merged(plugin_dir=app.plugin_dir, base=app.paths.base), None, []
            while root != app.models_root:  # another folder may have been chosen while this one was read
                root = app.models_root
                found, _skipped = local_models.scan(root, entries, app.paths.base)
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

    @property
    def beginner(self) -> bool:
        """The first removal is being shown, or parts of the AI are still on their way to this computer: a note about missing methods
        and engines would only confuse (``_first_notes``)."""
        setup = getattr(self, "setup", None)
        return isinstance(setup, Setup) and setup.beginner()

    @staticmethod
    def _on_the_sample(image) -> bool:
        """Whether ``image`` is the picture the first removal is shown on. Nothing that is done there is a choice of the artist's."""
        from .first_lesson import is_sample  # it stands on the bars, and they on this module

        return image is not None and is_sample({"name": getattr(image, "name", ""), "path": getattr(image, "path", None)})

    def _first_notes(self, image, how: str, app) -> None:
        """What somebody who is new to this reads under a removal in place of the notes about methods and engines: nothing at all
        under a step of the first one, whose card says what there is to say, and else two things, each once."""
        from .first_lesson import led

        wish, kept = self.setup.wish, getattr(image, "_snapshot", None)
        box = kept[2].getbbox() if isinstance(kept, tuple) and len(kept) == 3 and kept[2] is not None else None
        if self._on_the_sample(image) and led(wish.lesson, box and (box[0], box[1], box[2] - box[0], box[3] - box[1])):
            with self.state.lock:
                self.state.notices.clear()
                self.state.notes.clear()
            return
        waits = wish.made and wish.way in ("here", "theirs") and not app.installed_models("remove")
        if how == TEXTURE_REMOVAL and waits and self.setup.once("without_ai"):
            self._noted(setup_words.WITHOUT_AI.format(soon=self.setup.until("small")), "info")
        if self._cast_missed and self.setup.once("shadow"):
            self._noted(setup_words.SHADOW, "info")

    def warm_up(self, anew: bool = False) -> None:
        """Start ComfyUI in the background so the first Generate does not wait for it (only
        when it is set up and a model is there to use). ``anew``: one that still runs belongs to the version before an update,
        and is just ending."""
        if self.tester is not None:
            self.tester.begin()
        app = self.app_for("edit")
        if self.starts_engine(app) and (app.has_model_for("fill") or app.has_model_for("remove")):
            self.start_engine(app, anew=anew)

    def starts_engine(self, app: App | None = None) -> bool:
        """There is an AI engine on this computer, and Roodini starts it when it is needed."""
        from roodini.config import comfy_layout

        settings = (app or self.app).settings
        return not settings.remote_fibo and comfy_layout(settings.comfy_dir) is not None and bool(settings.autostart)

    def start_engine(self, app: App | None = None, *, anew: bool = False) -> bool:
        """Start the engine beside everything else, unless that is under way. ``anew``: one that runs is stopped first. False: not
        now, for a job of the person's own needs the one that runs."""
        with self._beginning:
            if anew and self.busy():
                return False
            if self._warm is None or not self._warm.is_alive():
                self._unwanted.clear()
                self.renewing, self.engine = anew, "starting"
                self._warm = threading.Thread(target=self._start_engine, args=(app or self.app, anew), name="roodini-warm-up",
                                              daemon=True)
                self._warm.start()
        return True

    def _start_engine(self, app: App, anew: bool) -> None:
        said = ""
        try:
            if anew and app.server.request_stop():
                end = time.monotonic() + 40
                while app.server.read_state() and time.monotonic() < end:
                    time.sleep(0.2)
            app.server.ensure_running(None, self._unwanted.is_set)
            health = app.check_backend()
            said = "ready" if health.ok else (health.detail or "not running")
        except EngineDidNotStart as err:
            app.log.warning("the AI engine did not start (%s)", err.reason)
            # From here on the setup says where the engine stands. A failure kept here would still be shown when it works again.
            said = "" if self._setup_looks_into_it() else describe_error(err)
        except GenerationCancelled:  # ``stop_engine``. The program that looks after the engine may only just have come, and not know
            end = time.monotonic() + 10
            while not self.busy() and not app.server.request_stop() and time.monotonic() < end:
                time.sleep(0.2)
        except Exception as err:  # noqa: BLE001 - shown on the bar; a job tries again
            said = describe_error(err)
        finally:
            self.engine, self.renewing = said, False
        app.log.info("warm-up: %s", said or "the AI engine did not start")

    def stop_engine(self) -> str:
        """"Stop the AI engine" was pressed: it stays stopped until a job of the person's own needs it (try_out.Tester.rest)."""
        if self.tester is not None:
            self.tester.rest()
        self._unwanted.set()  # whoever waits for one that is still starting would start it once more when it ends
        soon = self.engine == "starting" and not self.app.server.read_state()  # nobody can be asked yet, see ``_start_engine``
        said, self.engine = STOPS_SOON if soon else self.app.stop_backend(), ""
        return said

    def engine_has_work(self) -> bool:
        """The ComfyUI that Roodini has started, and that ends with it, is at work: on something the person does in its own page in
        the browser, for example. A test of Roodini's own (try_out) does not count: it is done again."""
        if not self.app.server.read_state() or (self.tester is not None and self.tester.at_work()):
            return False
        client = ComfyClient(self.app.server.url(), timeout=1.0)
        if not client._loopback_port_open():
            return False  # it has ended
        try:
            queue = client.queue()
        except ComfyApiError:
            return client.last_failure == "timeout"  # one that reads a large model answers late
        return bool(queue.get("queue_running") or queue.get("queue_pending"))

    def engine_works(self) -> None:
        """Roodini's own engine answers: whatever was said of its last start is over."""
        if getattr(self, "engine", "") != "starting":
            self.engine = "ready"

    def _setup_looks_into_it(self) -> bool:
        """The AI engine did not start. Where the setup has put it there, it tests it once more, and its card says what is in the
        way and what helps. False: there is no setup that could."""
        return isinstance(self.setup, Setup) and self.setup.engine_failed()

    def something_came(self) -> None:
        """A part of the setup has arrived (try_out.Tester, which starts the engine for its test): whatever needs it works from now
        on, without a restart."""
        self.rescan_models()
        if self.parts_came is not None:
            self.parts_came()

    def _model_worked(self, name: str, seconds: float, result: Any) -> None:
        """A job of the person's own got a picture from a model on this computer (WebRunner.run): the engine runs, whatever was said of
        its last start, and that model needs no test any more. ``name``: as the job's card shows it."""
        if self.app.settings.remote_fibo:
            return  # this profile works on another computer as a whole
        self.engine_works()
        setup = self.setup
        wish = setup.wish if isinstance(setup, Setup) else None
        model = next((e.id for e in self.app.catalog if e.id in PART_OF and model_display_name(e.name) == name), "")
        if wish is None or model not in wish.models or (wish.proven.get(model) or {}).get("ok"):
            return
        try:
            seconds = try_out.worth(result, seconds, slow=try_out.on_the_processor(self.app, wish))
        except Exception as err:  # noqa: BLE001 - never worth failing a finished job: the test says it later
            self.app.log.info("could not tell whether %s worked: %s", model, err)
            return
        if seconds:
            setup.worked(model, seconds)

    def _select_worked(self, seconds: float) -> None:
        """The same for a pick of the person's own."""
        self.engine_works()
        setup = self.setup
        wish = setup.wish if isinstance(setup, Setup) and not self.app.settings.remote_fibo else None
        for model in (m for m in PARTS["select"] if wish is not None and m in wish.models):
            setup.worked(model, seconds)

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
                "tip": "Choose a Method to compare another result, or keep or discard the current result.",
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
                raise RuntimeError("Finish the current job and keep or discard its results before selecting.")
            return self.selection.capture(key, show_mask=show_mask, read=read)

    # the new Select, all off the Tk thread ------------------------------------------------

    _light = None  # (the picture the objects were found in, its objects): for the light (``things``)
    _reading = False  # that picture is being read in PhotoCraft now: a pick waits for it
    read_took = 0.0  # s, the last read of a picture there
    _pick_error: BaseException | None = None  # why the last select job failed (``_job``)

    def pick(self, params: dict, *, wait: float = 10.0) -> Outcome:
        """One pick, from the click to PhotoCraft's selection. ``params``: action, operation, picture; point or box or
        query; lit and source. ``wait``: how long another read of PhotoCraft may take first. Raises what the job
        raised, and Refused where it cannot be made as things are.

        Its line (pick_queue.PickQueue) also gives ``stopped()``, True once Esc stopped it, and ``numbers``, the set in
        which its job's number stands before anybody can see that job, so that no card takes it for another one."""
        params = dict(params)
        stopped, numbers = params.pop("stopped", lambda: False), params.pop("numbers", set())
        picture, action = params.pop("picture", ()), params.get("action")
        operation = params.get("operation", "replace")
        self._my_turn(wait, stopped)
        try:
            if self.layers or self.busy():
                raise Refused(RESULTS_FIRST if self.layers else RUNNING)
            for again in range(3):
                key, seen = self._can_pick(picture, action, operation)
                try:
                    key = self.selection.look(key, mask=action == "exact", seen=seen)
                    if stopped():
                        raise GenerationCancelled("stopped before the object was looked for")
                    number = self.state.serial + 1
                    numbers.add(number)
                    try:
                        self._start("select", {**params, "key": key, "whole": False, "_seen": self.selection.seen})
                    finally:
                        if self.state.serial != number:  # refused: the next job that has this number is another one
                            numbers.discard(number)
                    break
                except ValueError as err:
                    # The artist chose a layer or selected something in that very moment: look once more.
                    if str(err) != STALE or again == 2:
                        raise
            job = self._thread
        finally:
            self._operation_lock.release()
        job.join()
        error, self._pick_error = self._pick_error, None
        if error is not None:
            raise error
        return self.selection.outcome

    @property
    def reading(self) -> bool:
        """Whether the picture is being read for the light now: with layers a copy of it is in front for a moment."""
        return self._reading

    def _my_turn(self, wait: float, stopped) -> None:
        """Take the operation lock for a pick, once a Grow or a pick that was stopped is over. The first look at the
        picture for the light may take as long as it does; anything else that reads PhotoCraft ``wait`` seconds."""
        since = time.monotonic()
        while True:
            if self._operation_lock.acquire(timeout=0.05):
                if not self.busy() or self.state.kind != "select":
                    return
                self._operation_lock.release()
                time.sleep(0.05)
            if stopped():
                raise GenerationCancelled("stopped before its turn came")
            if self._reading:
                since = time.monotonic()
            elif time.monotonic() - since > wait:
                raise Busy(BUSY)

    def _can_pick(self, picture, action, operation) -> tuple[str, tuple[int, dict]]:
        """(the key of the picture in front, its tab and document), where this pick can be made in it now; else
        Refused."""
        ui = self.client.call("ui.inspect")
        front, doc = (ui.get("session") or {}).get("active"), ui.get("document") or {}
        if not doc:
            raise Refused(NO_PICTURE)
        if ui.get("dialogs"):
            raise Refused(DIALOG_FIRST)
        if facts_of(ui)["quickMask"]:
            raise Refused(quick_mask.WORDS)
        if picture and self._name_of(ui) != picture:
            raise Refused(OTHER_PICTURE)
        if not doc.get("hasSelection"):
            if action == "exact":
                raise Refused(DRAW_FIRST)
            if operation in NOTHING_TO and action != "parts":
                raise Refused(NOTHING_TO[operation])
        return key_for(front, doc), (front, doc)

    @staticmethod
    def _name_of(ui):
        """The picture_key of the picture in front, as the watcher's snapshot gives it (menu.DocInfo): the line of picks
        and the light take it from there."""
        return picture_key({"document": {**ui["document"], "path": tab_file(ui),
                                         "index": (ui.get("session") or {}).get("active")}})

    def things(self, cancel) -> tuple[object, list[Cut]]:
        """(the source picture, its objects), for the light. EngineNotRunning where no engine runs: none is started for
        it, and nothing is read. What was found in a picture is remembered as long as that one is."""
        light, _read = self.glance(cancel)
        if light is not None:
            return light
        app, model = self.app_for("select"), self.selection.model
        model.ready(app, cancel)
        self.hands_on = time.monotonic()  # somebody points at the picture, and waits for it to light up
        if self.tester is not None:
            self.tester.give_way()
        source, picture = self._picture(cancel, read=True)
        light = self._light
        if light is None or light[0] is not source:
            self._light = None  # so that two large pictures are not kept for longer than needed
            light = self._light = Light((source, model.objects(app, source, cancel)))
            light.picture = picture
        return light

    def _light_up(self) -> None:
        """What a pick has just found where nothing lit up lights up from now on: the model's list of a picture's objects
        leaves some out, and those it was asked for one by one are as sure as the others. The next click on it is at once."""
        from PIL import Image

        from .wevisone import model_frame

        light, told = self._light, self.selection.outcome
        found = told.matte if told is not None else None
        if light is None or found is None or light[0] is not self.selection.source:
            return
        cuts = light[1]
        if cuts and found.size != cuts[0].size:
            found = found.resize(cuts[0].size, Image.Resampling.BILINEAR)
        cut = Cut(found if cuts else model_frame(found))
        if told.part:  # never among the objects: a click that means the whole thing would take it from then on
            if cut.getextrema()[1] and not any(alike(cut, one) for one in light.parts):
                light.single += (cut,)
        elif cut.getextrema()[1] and not any(alike(cut, one) for one in cuts):
            cuts.append(cut)  # the list that is kept for this picture too (WeVisOne.objects)

    def deepen(self, cancel) -> None:
        """One more list of the parts of the picture the light is of (``Light.parts``). No engine is started for it, and
        nothing is read in PhotoCraft."""
        light = self._light
        if light is None or light.every:
            return
        cuts, every = self.selection.model.deeper(self.app_for("select"), light[0], cancel)
        light.listed, light.every = tuple(cuts), every

    def deepen_at(self, point, cancel) -> bool:
        """Whether a part lies at ``point`` that no list has: it lights up from then on."""
        light = self._light
        if light is None:
            return False
        cut = self.selection.model.part_at(self.app_for("select"), light[0], point, cancel)
        if cut is None or any(alike(cut, one) for one in (*light[1], *light.parts)):
            return False
        light.single += (cut,)
        return True

    def glance(self, cancel) -> tuple[tuple[object, list[Cut]] | None, bool]:
        """What is known of the picture in front without reading it: (what ``things`` gives for it, or None; whether it
        has been read)."""
        (source, _picture), light = self._picture(cancel, read=False), self._light
        return light if light is not None and source is light[0] else None, source is not None

    def _picture(self, cancel, *, read: bool) -> tuple[object, tuple | None]:
        """(the picture in front as Select reads it, its picture_key), under the operation lock and never beside a job.
        With ``read`` False the first is None where it would have to be read first."""
        while True:
            if self._operation_lock.acquire(timeout=0.05):
                if not self.busy():
                    break
                self._operation_lock.release()
                time.sleep(0.05)
            if cancel():
                raise GenerationCancelled("the light is not wanted any more")
        try:
            self._reading, before, since = read, self.selection.source, time.monotonic()
            ui = self.client.call("ui.inspect")
            front, doc = (ui.get("session") or {}).get("active"), ui.get("document") or {}
            if not doc:
                raise ValueError(NO_PICTURE)
            picture = self._name_of(ui)
            try:
                self.selection.look(key_for(front, doc), read=read)
            except ValueError as err:
                if read or str(err) != STALE:
                    raise
                return None, picture
            if self.selection.source is not before:
                self.read_took = time.monotonic() - since
            return self.selection.source, picture
        finally:
            self._reading = False
            self._operation_lock.release()

    def parts(self, outcome: Outcome, cancel) -> Parts | None:
        """What hangs on the object just picked, or None. It is asked of an engine that runs already, for twenty seconds
        at most (whole.SECONDS), and nothing is read in PhotoCraft."""
        from PIL import ImageChops

        from .wevisone import SURE

        matte, source = outcome.matte, self.selection.source
        if matte is None or source is None or source.size != matte.size:
            return None
        try:
            whole = self.selection.model.whole(self.app_for("select"), source, matte, outcome.words, cancel)
        except GenerationCancelled:
            return None
        extra = ImageChops.subtract(whole, matte)
        return Parts(Cut(extra), Cut(whole)) if extra.getextrema()[1] >= SURE else None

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
            raise RuntimeError("Roodini is reading the canvas or checking a computer. Try again in a moment.")
        try:
            if self.busy():
                raise RuntimeError("Wait for the current job to finish before changing its computers.")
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

    def remove_server(self, source_id):
        if not self._operation_lock.acquire(blocking=False):
            raise RuntimeError("Roodini is reading the canvas or checking a computer. Try again in a moment.")
        try:
            if self.busy():
                raise RuntimeError("Wait for the current job to finish before removing a computer.")
            return self.routes.remove_server(source_id).label
        finally:
            self._operation_lock.release()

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
                raise RuntimeError("Wait for the current job to finish before changing its computer.")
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
                raise RuntimeError("Wait for the current job to finish before checking its computer.")
            self._switching = True
            app = self.app_for(mode)
            link = engine_link.for_app(app)
            self._connecting = link.label if link is not None else ""
            started = link.begin_attempt() if link is not None else 0.0
            health, answers = None, False
            try:
                if mode_for(mode) == "select":
                    from roodini.backend import HealthStatus

                    from .wevisone import encoder

                    try:
                        client = self.selection.model._client(app, lambda *_: None, lambda: False)
                        answers = True  # ComfyUI does, also where only Select's model is missing
                        health = HealthStatus(True, f"WeVisOne-VL is available: {encoder(client)}")
                    except Exception as err:
                        health = HealthStatus(False, str(err))
                    return health
                health = app.check_backend()
                return health
            finally:
                if link is not None:
                    link.end_attempt(started, bool(getattr(health, "ok", False)))
                elif (answers or getattr(health, "ok", False)) and getattr(app, "selection_helper", False) is not True:
                    self.engine = "ready"  # Roodini's own engine answers now: an earlier start that failed is over
        finally:
            self._switching = False
            self._connecting = ""
            self._operation_lock.release()

    def start(self, kind: str, params: dict[str, Any]) -> None:
        if not self._operation_lock.acquire(blocking=False):
            if getattr(self, "_deleting", False):
                raise RuntimeError(PICTURES_DELETING)
            if self._switching:
                raise RuntimeError("Wait for the connection check to finish.")
            raise RuntimeError("Roodini is reading the canvas. Try again in a moment.")
        try:
            self._start(kind, brand.method_ids(params))  # OpenFill's Automatic ids, from older settings, are Roodini's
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
        if getattr(getattr(self, "updates", None), "leaving", "") in ("update", "back"):  # it would be cut off, and may cost money
            raise RuntimeError(CLOSES)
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
            raise ValueError("The computer changed. Check the tool and try again.")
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
                raise RuntimeError("Choose Generate, Select, Edit, or Remove for this computer.")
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
            raise RuntimeError(RUNNING)
        seen = params.pop("_seen", None)  # a pick has just looked, and refused what is refused here (_can_pick)
        if seen is None and self._dialog_open():  # no job, and no helper tab, while PhotoCraft refuses commands
            raise RuntimeError(DIALOG_FIRST)
        # In Quick Mask PhotoCraft tells of no selection and throws one away that is loaded. An Edit of the whole
        # picture and Expand need none.
        margins = getattr(params.get("_canvas_request"), "margins", None)
        needs = kind == "select" or (kind == "fill" and params.get("wholePicture") is not True and not margins)
        if seen is None and needs and self._quick_mask():
            raise ValueError(quick_mask.WORDS)
        self._sweep()
        if kind == "select":
            if self.layers:
                raise RuntimeError(RESULTS_FIRST)
            self.selection.validate(params, *([seen] if seen else []))
            params = {
                k: params[k] for k in ("action", "key", "pixels", "query", "point", "box", "operation", "whole", "lit",
                                       "source", "depth", "noPart") if k in params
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
        from . import cloud_jobs

        if manual:
            cloud_jobs.check_references(self, kind, params)  # a cloud model takes them only up to its limit
        else:
            cloud_jobs.check_whole(self, kind, params, manual=False)  # Edit's whole picture: Automatic's cloud only
        local_removal = removing and params.get("removal") == TEXTURE_REMOVAL
        needs_engine = kind != "select" or (params.get("action") != "grow" and lit_in(self.selection, params) is None)
        if not manual and not local_removal and needs_engine:
            # A computer that has just failed to answer gets no job: say why at once instead of waiting on it.
            link = engine_link.for_app(app)
            if (link is not None and link.state() == engine_link.NOT_ANSWERING
                    and link.failed_lately(REFUSE_WITHIN)):
                raise outcome.Said(link.sentence(engine_link.NOT_ANSWERING), actions=("computer", "again"))
        if removing and (local_removal or app.settings.remote_fibo):
            params.pop("generation_settings", None)
        if removing and not 1 <= int(params.get("variations", 1)) <= 5:
            raise ValueError("Choose between one and five results.")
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
            self.state.stage, self.state.stage_word = (0, 1), "Result"
            self.state.local_removal = local_removal
            self.state.engine_lost = False
            self._cloud_active = manual  # Cancel must not interrupt an unrelated ComfyUI job.
            self.state.fraction, self.state.started, self.state.finished = 0.0, time.time(), 0.0
            self.state.cancel_requested = False
            self.state.candidates_done, self.state.use_finished = 0, False
            self.state.committing = False
            self.state.transfer = None
            self.state.ready, self.state.held, self.state.held_count, self.state.held_name = False, "", 0, ""
            # A new run: its line starts empty, and the tool card's line of the last run goes (canvas_say).
            self.state.serial = getattr(self.state, "serial", 0) + 1
            self.state.tool, self.state.ended = tool, ""
            self.state.detail, self.state.actions, self.state.notes, self.state.document = "", [], [], ""
            self.state.left = self.state.told = ""
            count = params.get("variations", 1)
            self.state.batch = count if kind == generate.KIND and type(count) is int else 1
            self.state.clear_preview_locked()
        self._job_app = app  # immutable destination for this job, including any cancellation
        self._run(kind, params)

    def _run(self, kind: str, params: dict[str, Any]) -> None:
        with self._beginning:
            self._thread = threading.Thread(target=self._job, args=(kind, params), name="roodini-job", daemon=True)
            self._thread.start()
        if self.tester is not None:
            self.tester.give_way()  # after ``busy`` says so: a test that begins right now sees it

    def cancel(self) -> None:
        """Stop the running job without ever waiting on its computer: the flag at once, and the computer is told in
        the background (``_stop``), so one that hangs never freezes the toolbars. Only this job's own prompt is
        stopped, on Roodini's own engine too: never another person's job, never a model download. Finished results
        are never thrown away here: once they are ready, only Discard on the waiting card does that (``decide``)."""
        with self.state.lock:
            if self.state.ready or getattr(self.state, "use_finished", False):
                return  # finished, or Stop and use this one: the finished candidates are kept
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
        self._stopping = threading.Thread(target=self._stop, args=(backend,), name="roodini-cancel", daemon=True)
        self._stopping.start()

    def use_finished(self) -> None:
        """Stop and use this one: while Automatic still works on more candidates, stop the ones it has not finished and
        offer the finished ones on the usual results card. The candidate being made is stopped on its computer as
        Cancel stops it (the job's own wait sees ``WebRunner._cancelled``; the computer is told in the background), and
        the finished candidates go in as if Automatic had planned no more (``_remove_auto``, ``_edit_auto``)."""
        with self.state.lock:
            if self.state.state != "running" or self.state.ready or self.state.committing:
                return
            if self.state.cancel_requested or self.state.use_finished:
                return
            if getattr(self.state, "candidates_done", 0) < 1:
                raise RuntimeError(NOTHING_FINISHED)
            self.state.use_finished = True
            self.state.clear_preview_locked()
        if getattr(self.state, "local_removal", False) or getattr(self, "_cloud_active", False):
            return
        backend = getattr(getattr(self, "_job_app", self.app), "_active_backend", None)
        job = getattr(self, "_thread", None)
        if backend is not None and job is not None and job.is_alive():
            threading.Thread(target=self._stop, args=(backend,), name="roodini-use-finished", daemon=True).start()

    def _using_finished(self) -> bool:
        """The artist pressed Stop and use this one (``use_finished``), and no Cancel since."""
        state = self.state
        return bool(getattr(state, "use_finished", False)) and not state.cancel_requested

    def _candidates(self, count: int) -> None:
        """How many of an Automatic job's candidates are finished: from one on, Stop and use this one is offered."""
        with self.state.lock:
            self.state.candidates_done = int(count)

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
        layers = previous = None  # read by the held Discard below (_set_aside) once the results were finished
        base = canvas = new_frame = None  # the History before the job, an Expand's canvas before it, and its frame
        delivered = False  # the results are in the picture: from then on nothing is taken back (_take_back)
        if kind == "select":
            self._pick_error = None
        else:  # a pick is no run: what those before it left can still be brought back after it
            let_go = self._held_bytes((getattr(self, "_aside", None) or {}).get("layers") or [])
            self._aside = None  # the next run: results Discard or Keep took out can no longer be brought back
            self._made_left = None  # a run clears the tool's line that said Generate's new picture stays open
            with self.state.lock:
                self.state.made_stays = False
            let_go += self._held_bytes((getattr(self, "_last_batch", None) or {}).get("layers") or [])
            self._last_batch = None  # a run in PhotoCraft: Redo of results an Undo took away no longer brings them back
            self._undone_parts = []  # nor + More's results an Undo took off the card
            self._order_kind = ""  # the kind of edit an Automatic run of this job orders its results by (keep_order)
        app = getattr(self, "_job_app", self.app)
        use_document = not new_image and (kind != "txt2img" or p.get("target") == "layer")
        warming = (
            app is self.app
            and (kind != "select" or self.renewing)  # a pick waits for a start by itself, but it could meet an engine that stops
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

                threading.Thread(target=wait_for_start, name="roodini-warm-wait", daemon=True).start()
                while not started.wait(0.25):
                    if self.state.cancel_requested:
                        raise GenerationCancelled("cancelled while the AI engine was starting")
            if kind == "select":

                where = outcome.computer_name(app)

                def progress(fraction, message):
                    line = outcome.progress_line(message, computer=where)[1]
                    with self.state.lock:
                        self.state.fraction, self.state.text = fraction, line

                lit = lit_in(self.selection, p)
                asks = app is self.app and p.get("action") != "grow" and lit is None  # the engine, now
                began = time.monotonic()
                message = self.selection.run(app, p, progress, lambda: self.state.cancel_requested,
                                             self._before_select_commit)
                if asks:
                    self._select_worked(time.monotonic() - began)
                if lit is None and p.get("action") in ("click", "box"):
                    self._light_up()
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
            generated_in = None  # the picture Generate's pictures went into: their results card's (round 3 #26)
            if kind == generate.KIND:
                from . import canvas_recents

                def transfer(label, current=0, count=0):
                    with self.state.lock:
                        self.state.transfer = label, current, count

                def created(images, document=None, layer_ids=()):
                    # Recent keeps the batch's thumbnails. They switch pictures again only after Keep all
                    # (_link_recent): until then the results card switches them, and Keep may delete some.
                    nonlocal generated_count, generated_in
                    generated_count = len(images)
                    generated_in = document
                    if request:
                        try:
                            canvas_recents.record(self, images, p["prompt"])
                        except Exception:  # The document was delivered even if a preview failed.
                            self.app.log.debug("Could not attach recent generation previews.", exc_info=True)

                self.bridge.on_transfer = transfer
                self.bridge.on_canvas_image = created
            image = self.bridge.active_image() if use_document else None
            first_image = image
            if kind == generate.KIND and image is not None and p.get("wholePicture") is True:
                image.whole = True  # "Whole picture" with a selection: the layer fills the canvas, unmasked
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
            # + More after an Expand on a shared computer: more results of the frame the first run drew, on top of
            # them in the grown canvas (expand_more).
            frame = getattr(self, "_expand_frame", None) if previous and expanding else None
            if previous and expanding and (self.expand_more() or tuple(request.margins) != frame["margins"]):
                raise RuntimeError("Keep or discard the results before expanding.")
            if previous:
                if kind != "fill" or self._choice_kind != ("expand" if frame else "fill") or image is None:
                    raise RuntimeError("Keep or discard the results before starting a different tool.")
                if (image.index, image.name) != (self.image.index, self.image.name):
                    raise RuntimeError("Keep or discard the results before generating on another picture.")
                image.excluded_layers = tuple(layer.id for layer in previous if layer.id is not None)
                if "selection" in self._batch_of():  # whatever is selected now, or nothing
                    image.chosen, image.given = self._batch["selection"], True
            if image is not None and kind in ("fill", "expand", generate.KIND):
                # "This layer and what is below it": fixed here, before any engine time. + More goes on with the first
                # run's layer (the same place, so its results stack above the earlier ones); the panel's is ignored.
                if previous:
                    image.place = getattr(self.image, "place", None)
                elif p.get("scope") == layer_scope.LAYER and hasattr(self.bridge, "layer_place"):
                    image.place = self.bridge.layer_place(image, p.get("layer"), p.get("layerName"))
            if image is not None:
                self.bridge.track(image)
                base = self.bridge.history(image)
                if (kind == "expand" or expanding) and not previous:
                    canvas = self._canvas_now(image)
            # What the job found, compared once its results are ready (_place): nothing stops it on the way, so a
            # layer click, a new selection or another tab in front never costs finished work. An expand is left out:
            # it changes the canvas itself, round by round.
            revision = self._revision_now(image) if image is not None and kind != "expand" else None
            start = self._picture_now(image, revision, base) if revision is not None else None
            if p.get("adviceKey") and live_selection_key(self.client) != p["adviceKey"]:
                raise RuntimeError("The selection changed before removal started. Review the updated suggestion.")
            if previous and not self._same_picture(base):
                raise RuntimeError(PICTURE_CHANGED)
            # Something done since that is no change of the picture (a Deselect, a click on another layer) stays the
            # artist's: Keep and Discard then work by layer instead of taking the batch's steps back.
            intact = bool(previous) and self._batch_intact(base, revision)
            seed = int(p.get("seed", -1))
            variations = int(p.get("variations", 1))
            model = str(p.get("model") or "active")
            expanded = None
            if expanding:
                draft = canvas_work.render(self, image, app, p, seed, variations, model, request, frame=frame,
                                           first=len(previous))
                expanded = list(draft.pending)
                if frame is not None:
                    # The canvas grew with the first results: these go into the picture as it is, above them.
                    image.layers.extend(draft.pending)
                    image.pending, image.pending_group = draft.pending, draft.pending_group
                    image.rgb_profile = draft.rgb_profile or getattr(image, "rgb_profile", None)
                    source = frame.get("source")
                    if isinstance(source, tuple) and len(source) == 2 and getattr(image, "source", None) is None:
                        # The first run's read of the picture, which now lies at the margins in this grown canvas:
                        # the card's thumbnails and Compare then show every result of the batch (_make_review).
                        picture, at = source
                        shift = tuple(getattr(image, "shift", (0, 0)) or (0, 0))
                        image.source = (picture, (at[0] + shift[0] - frame["margins"][0],
                                                  at[1] + shift[1] - frame["margins"][1]))
                    draft = None
                elif not manual:
                    read = draft._snapshot
                    new_frame = {"full": read[1], "chosen": read[2], "margins": tuple(request.margins),
                                 "profile": draft.rgb_profile, "picture": (image.index, image.name),
                                 "source": getattr(image, "source", None)}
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
            if expanded is not None:
                layers = expanded
            elif cloud_generated:
                layers = []
            elif cloud_layers is not None:
                layers = cloud_layers
                with self.state.lock:
                    self.state.removal_summary = _joined([layer.label for layer in layers])
            elif kind == "fill" and p.get("remove"):
                layers = self._remove(image, p, seed, variations, more=more)
                self._better_part(image, app, layers)
                if p.get("removal") == AUTO_REMOVAL and not getattr(self, "_removal_older", ""):
                    with self.state.lock:
                        self.state.removal_summary = _joined([layer.label for layer in layers])
                elif 0 < len(layers) < variations:
                    label = "result" if len(layers) == 1 else "results"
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
                    self.state.removal_summary = _joined([layer.label for layer in layers])
            elif kind == "fill":
                layers = self._edit_by_hand(image, app, p, seed, variations, model)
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
                    shown = [e.id for e in self._shown(app, generate.CAPABILITY, generate.KIND)
                             if not references or generate_reference_limit(e) >= len(references)]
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
            done_text = getattr(self.state, "told", "") or self.state.text or "Done"
            if image is not None:
                # From here the results are finished: Cancel and Esc no longer drop them (a Cancel pressed before is
                # still honoured), and they go where the artist says (_deliver).
                self._mark_ready()
                adding = transfer if kind == generate.KIND else None
                job_image = image
                image, base, previous, note, opened = self._deliver(
                    kind, image, draft, start, base, previous, layers, request.margins if draft is not None else None,
                    adding)
                delivered = True
                if image is not job_image:
                    made = image
                    if note:
                        done_text = note
                        self._notice(note)
                if not opened:
                    if layers and not previous and kind in ("fill", "expand") and self._front is None:
                        # First, so that the History and revision Keep and + More compare already include it.
                        self._hide_outline(image)
                    original_base = self._job_base if intact and previous else []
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
                    self._front = None  # and that one is to be seen
                self._front_again()
            reviewed = []
            if kind == generate.KIND and not previous:
                # Generate's pictures go to the same results card as Edit's and Remove's (round 3 #26): the new layers
                # in the picture, or the pictures of a new one, each kept or discarded there.
                picture = image if image is not None else generated_in
                reviewed = self._generated_layers(picture, generated_count)
                self._made_picture = self._made_revision = None
                if reviewed:
                    if image is None:
                        job_image = picture
                    image, layers = picture, reviewed
                    self._made_picture = picture if picture is not first_image else None
                    self._made_revision = self._revision_or_none(picture) if self._made_picture is not None else None
            if kind == generate.KIND and variations > 1 and generated_count:
                done_text = (f"{generated_count} pictures made." if generated_count == variations
                             else f"{generated_count} of {variations} pictures made.")
                if generated_count > 1 and not reviewed:
                    done_text += " Switch layers in PhotoCraft to see them."
                self._notice(done_text)
            if previous and image is not None and self.image is not None and self.image is not image:
                image.anchors |= getattr(self.image, "anchors", set())  # the batch's earlier results tell it apart too
            self.image = image
            self.layers = previous + list(layers or [])
            self._suspect = 0
            if image is not None and self.layers:
                if not previous:
                    self._batch = self._made_from(job_image, p) if kind == "fill" and not expanding else {}
                    if canvas is not None and made is None:
                        self._batch["grown"] = self._grown(image, canvas, self.layers)
                self._make_review(image, job_image, previous, made is not None and expanding)
            elif not self.layers:
                self.review = None
            choice_kind = "expand" if draft is not None or (frame is not None and made is None) else kind
            self._choice_kind = choice_kind if self.layers else ""
            if not previous:
                self._expand_frame = new_frame if self._choice_kind == "expand" and draft is not None else None
            if kind == "fill" and p.get("remove") and not previous:
                # Repairs Automatic left to the older advice's method (_remove_auto) are not Automatic's in this log.
                self._choice_info = {"automatic": p.get("removal") == AUTO_REMOVAL and not getattr(self, "_removal_older", ""),
                                     "share": getattr(self, "_removal_share", None), "cast": getattr(self, "_cast_words", "")}
            elif kind == "fill" and not previous:
                self._choice_info = {"edit": True, "automatic": model == AUTO_EDIT,
                                     "share": getattr(self, "_edit_share", None) if model == AUTO_EDIT else None}
            elif kind == "expand" and not previous:
                self._choice_info = {"edit": True, "automatic": False, "share": None}   # this computer's own Expand
            elif kind == "fill" and p.get("remove") and p.get("removal") != AUTO_REMOVAL:
                # A repair added with a method the artist picked (+ More): the log must not credit it to Automatic.
                info = getattr(self, "_choice_info", None)
                if isinstance(info, dict):
                    info.setdefault("by_hand", []).extend(range(len(previous), len(self.layers)))
            info = getattr(self, "_choice_info", None)
            if not previous and getattr(self, "_order_kind", "") and isinstance(info, dict):
                info["kind"] = self._order_kind   # what keep_order reads back for this kind of edit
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
            # The setup's card then says why the engine did not start, and what helps: no lines of a log here.
            looked_into = (isinstance(err, EngineDidNotStart) and app is self.app and not cancelled
                           and self._setup_looks_into_it())
            if kind == "select":
                self._pick_error = outcome.Said(outcome.ENGINE_STOPS) if looked_into else err
            self.app.log.warning("job %s failed: %s\n%s", kind, err, traceback.format_exc())
            lost = not cancelled and not manual and not self.state.local_removal and self._engine_lost(app, err)
            told, left, committing = None, "", self.state.committing
            if kind == "expand" and not delivered:
                left = self._take_back(image, base, canvas)
                committing = committing and bool(left)  # taken back: nothing of it is in the picture any more
            if not cancelled:
                try:
                    told = (outcome.Told(outcome.ENGINE_STOPS) if looked_into else
                            outcome.explain(err, tool=getattr(self.state, "tool", ""), app=app, committing=committing))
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
                self.state.left = left
                if left:  # none of the sentences above may say that nothing was changed
                    self.state.message = outcome.but_left(self.state.message, left)
            if looked_into and self.show_setup is not None and not getattr(self, "layers", None):  # not over results that wait
                self.show_setup()
            if (isinstance(err, ResultsDiscarded) and kind == "fill" and not previous
                    and (draft is None or canvas is not None)  # an Expand's canvas, where it is known
                    and image is not None and isinstance(layers, list) and getattr(image, "landed", None) is None
                    and all(getattr(layer, "id", 0) is None for layer in layers)):
                # Discard on the waiting card: results that never went in can be brought back, as an Add.
                self._set_aside_held(image, layers, p, draft=draft, canvas=canvas, frame=new_frame)
        finally:
            self._cloud_active = False
            self._ready_at = None
            if kind == generate.KIND:
                self.bridge.on_canvas_image = None
                self.bridge.on_transfer = None
            for picture in {id(p): p for p in (image, made) if p is not None}.values():
                self.bridge.discard(picture)  # whatever did not reach the document is dropped
            self._sweep()  # helper tabs a refused close left open
            self._front_again()  # after a job that stopped on the way in
            with self.state.lock:
                self.state.finished = time.time()
                self.state.committing = False
                self.state.transfer = None
                self.state.ready, self.state.held, self.state.held_count = False, "", 0
                self.state.held_name, self.state.held_choices = "", ()
            engine_files.end(files_token)
            self._clean_engine_files(job_files)
            if kind != "select":
                self._undone_parts = []  # a + More that ran after an Undo: Redo has nothing to bring back
                # The run's own reads of the picture went with it, and the set it let go of at its start.
                self._mark_collect(let_go + self._held_bytes(getattr(self, "layers", None) or []))

    # Memory after a large run (round 3, mind 9) ---------------------------------------------------------------------

    def _mark_collect(self, size: int) -> None:
        """A run ended that let go of ``size`` bytes of results, or made that many: when that is COLLECT_AFTER or more,
        one garbage collection is due at the next quiet moment (``_collect_when_quiet``). The batch's own buffers go
        by reference counting; this is for what a library or a stored exception may still hold in a reference cycle."""
        if size >= COLLECT_AFTER:
            self._collect_due = True

    def _collect_when_quiet(self) -> None:
        """On the watcher's thread after a look: with a collection due, no job running and no Keep, Discard or switch
        under way, ask the Tk thread to run it (``_collect_now``). Never here: an object of Tk freed off its own
        thread ends the companion (Tcl_AsyncDelete)."""
        call = getattr(self, "ui_call", None)
        if not getattr(self, "_collect_due", False) or call is None or self.busy() or self._operation_lock.locked():
            return
        self._collect_due = False
        try:
            call(self._collect_now)
        except Exception:  # noqa: BLE001 - the windows are closing: nothing to collect for
            pass

    def _collect_now(self) -> None:
        """On the Tk thread (``Bar.call_soon``): one full collection, unless a job or a Keep started meanwhile; then
        it waits for the next quiet look."""
        if self.busy() or self._operation_lock.locked():
            self._collect_due = True
            return
        found = gc.collect()
        log = getattr(getattr(self, "app", None), "log", None)
        if log is not None:  # how much a cycle still held after the run: the live check reads it
            log.info("after a large run: %d unreachable objects collected on %s", found,
                     threading.current_thread().name)

    def _clean_engine_files(self, job: engine_files.Job) -> None:
        """Delete what the job left in ComfyUI's folders on this computer (``engine_files.clean_up``): its uploads in
        temp/roodini and its results in output/roodini. It runs in the job's thread before ``busy()`` turns false,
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

    # what Roodini keeps on the computers ---------------------------------------------------------------------

    def old_pictures(self) -> dict[str, Any]:
        """What Roodini keeps in ComfyUI's folders on this computer, and where else it sent pictures
        (``engine_pictures.report``). Read-only apart from a tiny probe picture."""
        from . import engine_pictures

        return engine_pictures.report(self)

    def delete_old_pictures(self) -> dict[str, Any]:
        """Delete the old pictures in ComfyUI's roodini and openfill folders on this computer, never during a job, and
        start no job meanwhile (``engine_pictures.delete``)."""
        from . import engine_pictures

        if not self._operation_lock.acquire(blocking=False):
            raise RuntimeError("Roodini is reading the canvas or checking a computer. Try again in a moment.")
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

        threading.Thread(target=run, name="roodini-pictures", daemon=True).start()

    @staticmethod
    def _engine_lost(app, err: BaseException) -> bool:
        """Whether a job failed because its computer stopped answering, not because of the picture or the model: the
        computer's link says it does not answer, or a request there has just failed without an answer and a quick look
        gets none either. Roodini's own engine, the picture and refused workflows never count."""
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

    @staticmethod
    def _shown(app, capability: str, mode: str) -> list:
        """The models a job on ``app``'s computer may choose from, without the ones hidden in its tool. A list that is
        empty because the computer could not be asked says nothing about its models: it is asked again, its tunnel
        opened first, and one that does not answer ends the job (``_engine_lost``). It is never taken for a computer
        without models, for which Automatic has the patch without AI."""
        def shown() -> list:
            return [e for e in app.installed_models(capability) if model_visible(app.settings, e.id, mode)]

        found = shown()
        error = getattr(getattr(app, "remote_models", None), "error", "")
        if not found and isinstance(error, str) and error and app.settings.remote_fibo:
            app.server.ensure_running()
            app.refresh_remote_models(force=True)
            found = shown()
        return found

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

    def _quick_mask(self) -> bool:
        """Whether the picture in front is in Quick Mask now. A PhotoCraft that does not say: no."""
        try:
            return facts_of(self.client.call("ui.inspect"))["quickMask"] is True
        except Exception:  # noqa: BLE001 - not proof of one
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

    def _elsewhere(self, image: PCImage) -> bool:
        """Whether the artist is in another picture than ``image``. One that is closed, or cannot be told from another,
        and a read that failed count as no: what comes next finds that out."""
        if getattr(type(getattr(self, "bridge", None)), "in_front", None) is None:
            return False
        try:
            return self.bridge.in_front(image) is False
        except (BridgeError, ControlError):
            return False

    def _wait_while_elsewhere(self, image: PCImage, n: int) -> bool:
        """The artist has gone on in another picture. Adding the results would pull them out of it, with whatever they
        draw there: they wait until the artist is back in the job's picture, or presses Add. Discard drops them. Whether
        Add was pressed: that is a wish to see them, so their picture stays in front."""
        return self._elsewhere(image) and self._hold_while(
            "elsewhere", n, str(getattr(image, "name", "") or ""), lambda: self._elsewhere(image), 0.2)

    def _wait_while_drawing(self, n: int) -> None:
        """Not while the artist draws (HAND_PAUSE), in whichever picture."""
        down = getattr(self, "hand_down", None)
        if down is None:
            return
        pause = HAND_PAUSE if time.time() - self.state.started >= SHORT_RUN else 0.0
        since = time.monotonic()
        while down() is not True:
            if time.monotonic() - since >= pause:
                return
            time.sleep(0.02)
        last = [time.monotonic()]

        def draws():
            if down() is True:
                last[0] = time.monotonic()
            return time.monotonic() - last[0] < HAND_RESTS

        with self.state.lock:
            name = self.state.held_name
        self._hold_while("drawing", n, name, draws, 0.02)

    def _hold_while(self, reason: str, n: int, name: str, still, every: float) -> bool:
        """Hold the finished results as long as ``still()``, or until the artist presses Add (True); Discard drops
        them."""
        with self.state.lock:
            before = self.state.text
        event = self._hold_results(reason, n, name, CHOICES[reason], QUESTIONS[reason](n))
        try:
            while still():
                if event.wait(every):
                    if self._choice == "discard":
                        raise ResultsDiscarded(f"discarded while they waited ({reason})")
                    return True
            return False
        finally:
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
        self._wait_while_drawing(getattr(self, "_ready_n", 1))
        self._begin_commit()

    def _before_select_commit(self) -> None:
        """Select's commit (``Selection.run``): the pick is ready; wait while a dialog is open, then load it. Nor does
        it go in while the artist transforms something: PhotoCraft would drop that."""
        self._mark_ready()
        self._wait_while_dialog(SELECTION_WAIT)
        while getattr(getattr(self, "lent", None), "transforming", ""):
            time.sleep(0.1)
        self._wait_for_the_lasso()
        self._begin_commit()

    def _wait_for_the_lasso(self) -> None:
        """A pick shows a helper tab for a moment: a lasso, a marquee or a stroke under way then would be gone. So it
        waits until that is done, and what was selected with it stands (``selection.newer``). While Pick is on nothing
        is drawn in PhotoCraft."""
        down, since = getattr(self, "hand_down", None), time.monotonic()
        if down is None or getattr(getattr(self, "lent", None), "use", "") == "pick":
            return
        drawn = False
        while down() is True and time.monotonic() - since < PICK_LIMIT:
            drawn = True
            time.sleep(0.02)
        if drawn:
            time.sleep(LASSO_ENDS)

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
        "resized", "changed" (a step outside the selection tools and Roodini's own pick, or an Undo), or "". A layer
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
            # A pick of Roodini's entry the watcher has not taken out yet: wait for it once, so the results do not go
            # in above the pick's step, where the watcher can no longer take it out.
            time.sleep(PICK_SETTLE)
            try:
                now = self.bridge.picture_state(image)
            except ControlError:
                return ""
            added = history_steps(start.get("history") or [], now.get("history") or [])
        if added is None or not selection_only(added, now, BENIGN_STEPS):
            return "changed"
        if added or now.get("active") != start.get("active"):
            return ""
        # No step, the same active layer, yet the revision moved: an Undo followed by a step of the same name. A pick
        # of Roodini's entry that the watcher has not taken out yet is waited for once.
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
        shows = self._wait_while_elsewhere(image, n)
        self._wait_while_drawing(n)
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
                self._commit_when_free(target, draft, margins, n, shows=shows)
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

    def _commit_when_free(self, target, draft, margins, n: int, *, shows: bool = False) -> None:
        """The results into ``target`` (``draft``: an Expand's frame), waiting while PhotoCraft shows a dialog and
        trying again a few times when it refuses the copy because of one it does not list. A try again never copies a
        result twice: results stay pending until they are in, and a copy refused afterwards only takes the ids
        (``PCImage.landed``). Raises _NotTaken when PhotoCraft still did not take them."""
        from . import canvas_work

        if self._front is None and not shows:  # the artist may be in another picture by now: it comes back (_front_again)
            self._front = self._in_front_of(target)
        for attempt in range(COMMIT_TRIES):
            try:
                self._wait_while_dialog(READY_WAIT(n))
            except ResultsDiscarded:
                if getattr(draft, "framed", False):
                    raise RuntimeError(FRAME_LEFT) from None  # the canvas has grown: not "nothing was changed"
                raise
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
                if isinstance(err.__cause__, ResultsDiscarded):  # pressed while a helper tab waited (_dialog_gate)
                    raise RuntimeError(FRAME_LEFT) from None
                if not PhotoCraftBridge.modal(err.__cause__) or attempt == COMMIT_TRIES - 1:
                    raise _NotTaken(str(err), framed=True) from err
            except (ControlError, BridgeError) as err:
                if not PhotoCraftBridge.modal(err) or attempt == COMMIT_TRIES - 1:
                    self.app.log.warning("PhotoCraft did not take the results: %s", err)
                    raise _NotTaken(str(err), framed=bool(getattr(draft, "framed", False))) from err
            time.sleep(0.5)

    def _in_front_of(self, image: PCImage | None) -> dict | None:
        """The other picture in front of ``image`` (``PhotoCraftBridge.behind``), None for a bridge without the look."""
        look = getattr(type(self.bridge), "behind", None)
        return self.bridge.behind(image) if look is not None and image is not None else None

    def _front_again(self) -> None:
        """The results are in: the picture the artist went on working in comes to the front again."""
        front, self._front = self._front, None
        if front is not None:
            self.bridge.put_back(front)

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
        """The document's revision less how far picks of Roodini's menu entry moved it (the step a pick leaves and its
        deletion, ``menu.Watcher.own_revisions``): what the artist and Roodini's jobs did to it. Every revision a job,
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

    def _better_part(self, image: PCImage, app: App, layers: list) -> None:
        """Once, under what LaMa alone made of a person or another large thing: one more part of the setup does better. For an artist
        who came before the setup, with a graphics card that can use it; whoever has used the setup sees it there."""
        try:
            lama = {removal_plan.SHORT[model] for model in PARTS["small"]}
            if not layers or any(layer.label not in lama for layer in layers) or not self._could_do_better(app):
                return
            mask, installed = image._snapshot[2], {*PARTS["small"], *(e.id for e in app.installed_models("remove"))}
            share = sum(level * n for level, n in enumerate(mask.histogram())) / 255 / (mask.width * mask.height)
            with self.state.lock:
                first = not any(level in ("fail", "warn") for _text, level in self.state.notes)  # one of those is read first
            if first and not removal_plan.rated(share, installed) and self.setup.once("better"):
                self._noted(setup_words.BETTER[0].format(size=self.setup.size("people")), "done")
                with self.state.lock:  # before what was removed too: only the first line of a card shows its button
                    self.state.notes.insert(0, self.state.notes.pop())
        except Exception as err:  # noqa: BLE001 - a note is never worth failing a finished removal
            self.app.log.info("could not tell whether one more part does better: %s", err)

    def _could_do_better(self, app: App) -> bool:
        """The part for people and large things suits this computer, is not here, and nobody has decided about it yet."""
        setup, hw = self.setup, self.hardware
        if (app is not self.app or hw is None or not isinstance(setup, Setup) or not setup.offered or (setup.wish is not None and setup.wish.made)
                or any(e.id in PARTS["people"] for e in app.installed_models("remove"))):
            return False
        facts = setup_plan.Facts(vendor=hw.gpu_vendor, card=hw.gpu_name or "", vram=hw.vram_gb, ram=hw.ram_gb)
        build = "cpu" if "--cpu" in (app.settings.extra_server_args or "").split() else setup_plan.THEIRS  # an engine is there, whichever it is
        part = next((m for m in setup_plan.models_for(facts, build, app.catalog)[0] if PART_OF[m] == "people"), "")
        size, room = next((e.total_size for e in app.catalog if e.id == part), 0), hw.disk_free_bytes
        return bool(part) and (room is None or room >= size + setup_plan.KEEP_WINDOWS)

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
                raise RuntimeError("The selected cloud model did not produce a result.")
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
        # The setup is about this computer alone; the first removal is led wherever it is made.
        beginner = not manual and getattr(self, "beginner", False) and (app is self.app or self._on_the_sample(image))
        if self._cast_missed and not beginner:
            # Grey when the computer cannot run Select at all: every removal says so, as one quiet line.
            self._noted(cast.missed(self._cast_missed, self._cast_computer),
                        "info" if self._cast_missed == "model" else "warn")
        if self._cast_words:
            self._noted(cast.notice(self._cast_words), "done")
        elif p.get("cast", True) and not manual and not self._cast_missed and self._cast_looked in ("none", "unnamed"):
            # Asked, and nothing taken along: the shadow, if there is one, stays. Already selected or most of the
            # picture: nothing to say.
            self._noted(cast.NOT_FOUND, "warn")
        if beginner:
            self._first_notes(image, how, app)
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
                runner.done(PATCHED)
        else:
            if how.startswith("refine:") or how == "default":
                how = "active"
            how = self.OLD_REMOVALS.get(how, how)
            label = removal_plan.SHORT.get(how) or self._method_name(app, how) or how
            seen = sum(getattr(layer, "label", "") == label for layer in getattr(self, "layers", None) or ())
            # + More with a method that has no chance in it (LaMa) goes on from there: it had the same picture again.
            with _choices(app, **({"views_seen": seen} if seen else {})):  # noqa: SIM117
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
        """Automatic Remove (``_remove_candidates``). A method that failed is kept for its reason in ``failures``, and
        its traceback holds the frames of the job with the picture and the repairs: the list is emptied on the way out,
        so they go when the job lets go of them, not at a garbage collection (round 3, memory after a large run)."""
        failures: list[BaseException] = []
        try:
            return self._remove_candidates(image, app, seed, variations, failures)
        finally:
            failures.clear()

    def _remove_candidates(self, image: PCImage, app, seed: int, variations: int, failures: list) -> list:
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
        names = {e.id: e.name for e in self._shown(app, "remove", "remove")}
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
                    f"{vocabulary.result(removal_plan.short_label(how, names.get(how, '')))}")
            if not plan:
                layers = self._remove_with(image, app, how, seed, variations)
                if app is not self.app or not self.beginner:
                    self._notice(told + ".")
                return layers
            # An extra method is installed for a selection this size: its repair is shown beside that method's, and
            # one that kept the guide's grey is dropped as anywhere else, with the older method's repair still there.
            beside = " and ".join(removal_plan.short_label(method, names.get(method, "")) for method, _count in plan)
            told = "" if app is self.app and self.beginner else f"{told}, with {beside} beside it."
            plan = [(how, variations), *plan]
            wanted = sum(count for _method, count in plan)
        discarded: list[PCLayer] = []   # repairs that kept the guide's grey: never shown, not even as a last resort
        # What the progress line counts, and the Remove bar said before: no more repairs than the methods installed for
        # this size can make.
        planned = removal_plan.planned(share, available, variations)
        kept: list[PCLayer] = []
        kept_methods: list[str] = []
        doubtful: list[PCLayer] = []
        notes: list[str] = []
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
        self._candidates(len(smooth))
        for position, (method, count) in enumerate(plan):
            if len(kept) >= wanted or self._using_finished():
                break
            self._check_document()
            label = removal_plan.short_label(method, names.get(method, ""))
            said = vocabulary.result(label)  # the notes' words for it; the log keeps the label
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
                if self._using_finished():
                    break  # Stop and use this one: the repairs already made are the result
                raise
            except Exception as err:  # the next method still gets its turn
                if self._using_finished():
                    break
                if self.state.cancel_requested:
                    raise
                if self._engine_lost(app, err):
                    if not kept:
                        raise  # a computer that stopped answering stops the job: no Local-only hand-back
                    notes.append(LOST_LATER(app.source_label(), len(kept), planned))
                    break  # what it had finished is here already
                staged = []
                failures.append(err)
                app.log.info("auto remove: %s failed: %s", label, err)
                notes.append(f"{said} could not make a result ({outcome.reason(err, app)}). "
                             + (LAST_METHOD if last else "Automatic went on to the next method."))
            image.pending, image.pending_group = [], ""  # held here until every repair is ready
            # A partially unchanged object can also contain the flat guide. Never put
            # such a repair in the last-resort set offered if all methods fail.
            grey = [layer for layer in staged if removal_plan.greyed(method) and checks.guide_left(layer)]
            left = [layer for layer in staged if layer not in grey and checks.object_remains(layer)]
            if left:
                notes.append(f"{said} left the object in place. {LAST_METHOD}" if last
                             else f"{said} left the object in place, so Automatic went on to the next method.")
            if grey:
                notes.append(f"{said} left the selection grey. {LAST_METHOD}" if last
                             else f"{said} left the selection grey, so Automatic went on to the next method.")
            discarded.extend(grey)
            doubtful.extend(left)
            accepted = [layer for layer in staged if layer not in left and layer not in grey]
            kept.extend(accepted)
            kept_methods.extend([method] * len(accepted))
            self._candidates(len(kept) + len(smooth))
            if accepted and not last and len(kept) < wanted:
                offer_preview(self.state, visible, selection, accepted[0])
        stopped = self._using_finished()
        image.pending, image.pending_group = [], ""  # a stopped method may have left nothing, or something, staged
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
                    notes.append("Automatic skipped a result that appeared to add an object.")
                else:
                    kept.extend(extra)
                    notes.append("The last result may contain a replacement object.")
        if not kept and doubtful and not smooth:
            kept = doubtful[:wanted]
            notes.append("Every method left part of the object. Try a wider selection, or pick a Method.")
        if matched:
            kept = smooth + kept
        else:
            kept.extend(smooth)
        if not kept:
            # Nothing to show: the first method's own reason (no selection, no background left) says why.
            raise failures[0] if failures else RuntimeError(
                "No removal method made a result. Choose a Method and try again.")
        if stopped:
            notes.append(STOPPED_EARLY(len(kept)))
        for note in [told, *notes] if told else notes:
            self._noted(note, _note_level(note))
        if not older:
            # The artist's own record of what they kept for a selection this size outranks the order above.
            kept = self._kept_first(kept, keep_order.removal_kind(share))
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

    def _outpaint(self, image: PCImage, app, p: dict[str, Any], seed: int, variations: int, model: str, *,
                  both: bool = False, first: int = 0) -> list | None:
        """An edit of empty canvas (the area beside the picture after the canvas was grown): the picture carried on
        into it, as many results as were asked for, each band painted with the picture beside it at the picture's own
        resolution and in parts where it is long (``outpaint``). FIBO's results alternate between a wide view of the
        picture, drawn as a draft and redrawn at full resolution, and a close one. None when the edit is not one of
        empty canvas, has reference images or no model for it is shown here: it then runs as any other edit.

        ``both``: the Expand tool's run, which makes one result with each view where the model gives both (at least
        ``variations``). ``first``: how many results the batch has already (+ More after an Expand), so the views and
        seeds go on from there. An Automatic run is shown in the order of the artist's record (``_kept_first``)."""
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
        if both:
            variations = max(variations, 2 if two else 1)
        views = outpaint.views(how, variations, first) if two else [outpaint.CLOSE] * variations
        drafts = outpaint.plan(found, megapixel, draft=True, sized=sized) if two else []
        self.app.log.info("outpaint: %d band(s) %s with %s, views %s; %d part(s), crops %s; draft in %d part(s), crops %s",
                          len(found.bands), [(band.side, band.depth) for band in found.bands], how, views, len(parts),
                          [part.context for part in parts], len(drafts), [part.context for part in drafts])
        total = sum(len(parts) + (len(drafts) if view == outpaint.WIDE else 0) for view in views)
        done = 0
        with self.state.lock:
            self.state.stage_word = "Part" if total > variations else "Result"

        def paint(todo: list, canvas, fresh: bool, settings: dict, number: int, draft=None) -> tuple:
            """Paint the parts ``todo`` in order for result ``number``, each carrying on from the canvas with the
            parts before it (``fresh``: ``canvas`` is the document as it is, so the first part reads the document;
            ``draft``: the canvas they are redrawn from, ``outpaint.ground``).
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
                under = canvas if draft is None else outpaint.ground(canvas, draft, chosen, made, part.context)
                image.widened, image.painted = chosen, None if fresh and not made else under
                with _choices(app, **settings, context_rect=part.context):
                    # A negative seed is the panel's "random": each result then draws its own.
                    staged = app.generative_fill(image, words, negative, 1, strength,
                                                 seed + first + number if seed >= 0 else seed, how, remove=False)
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
                            _, made = paint(parts, drafted, False, outpaint.REDRAW, number, drafted)
                    if made is None:
                        _, made = paint(parts, visible, True, outpaint.SETTINGS, number)
                except (GenerationCancelled, NothingSelected):
                    raise
                except Exception as err:  # the results already whole are still shown
                    if self.state.cancel_requested or not kept:
                        raise
                    app.log.info("outpaint: %s failed: %s", label, err)
                    notes.append(f"{label} could not make result {first + number + 1} ({outcome.reason(err, app)}), "
                                 "so the job stopped there.")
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
        if model == AUTO_EDIT and two and not first:
            # The artist's own record of the view they kept outranks the order above (Wide first).
            kept = self._kept_first(kept, keep_order.EXPAND)
        for index, layer in enumerate(kept):
            layer.name = name if len(kept) == 1 else f"{name} ({index + 1})"
            layer.visible = index == 0
        image.layers.extend(kept)
        image.pending, image.pending_group = kept, name if len(kept) > 1 else ""
        with self.state.lock:
            self.state.stage = (0, 1)
        return kept

    def _edit_by_hand(self, image: PCImage, app, p: dict[str, Any], seed: int, variations: int, model: str) -> list:
        """An Edit with the model the artist picked, in the settings they saved, but for FIBO's mode where they ask for
        a new object (``edit_plan.by_hand``). One that changed nothing says so: nobody should have to look for it."""
        prompt, references = str(p.get("prompt", "")), p.get("_reference_images", ())
        strength = None if app.settings.remote_fibo and p.get("strength") is None else float(p.get("strength", 1.0))
        settings, percent = {}, 0.0
        entry = next((e for e in app.installed_models("fill") if e.id == model), None)
        if getattr(entry, "template", "") in SELECTION_EDIT_TEMPLATES and app.option("auto_feather"):
            percent = float(app.option("auto_feather_percent"))  # these edits fade in over the selection's own rim...
        if percent or model in edit_plan.FAMILIES["fibo"]:
            _visible, chosen = self.bridge._snapshot(image)
            if chosen is not None and percent and not edit_plan.drawn_box(chosen):
                # ...so one that follows an object is grown first, as Automatic does: else the old look stays as a line
                # round the object. A box is the place the artist gave: grown, it only covered 11 px more on each side.
                image.widened = edit_plan.roomy(chosen, "look", percent)[0]
            if chosen is not None and chosen.getbbox() is not None:
                share = sum(level * count for level, count in enumerate(chosen.histogram())) / 255 / (
                    chosen.width * chosen.height)
                settings = edit_plan.by_hand(model, prompt, share, chosen, references)
        with _choices(app, **settings):
            layers = app.generative_fill(
                image,
                prompt,
                str(p.get("negative", "")),
                variations,
                strength,
                seed,
                model,
                remove=bool(p.get("remove")),
                **({"reference_images": references} if references else {}),
            )
        read = getattr(image, "_snapshot", None)  # the picture and the selection as this job read them
        if isinstance(read, tuple) and len(read) == 3 and read[2] is not None and strength in (None, 1.0):
            from . import edit_check

            try:
                if edit_check.unchanged(read[1], read[2], layers):
                    shown = {e.id: e.name for e in app.installed_models("fill") if model_visible(app.settings, e.id, "edit")}
                    name = vocabulary.model(shown.get(model, ""), model, "fill").partition(" · ")[0] or "This model"
                    other = "Automatic or another model" if edit_plan.offered(shown) else "other words or another model"
                    self._noted(EDIT_UNCHANGED.format(name=name, other=other), "warn")
            except Exception as err:  # noqa: BLE001 - a note is never worth failing a finished edit
                app.log.info("could not tell whether the edit changed anything: %s", err)
        return layers

    @reuse_inputs()
    def _edit_auto(self, image: PCImage, app, prompt: str, negative: str, strength, seed: int, variations: int,
                   *, local_alternative: bool = True) -> list:
        """Automatic Edit (``_edit_candidates``). A model that failed is kept for its reason in ``failures``, and its
        traceback holds the frames of the job with the picture and the edits: the list is emptied on the way out, so
        they go when the job lets go of them, not at a garbage collection (round 3, memory after a large run)."""
        failures: list[BaseException] = []
        try:
            return self._edit_candidates(image, app, prompt, negative, strength, seed, variations, failures,
                                         local_alternative=local_alternative)
        finally:
            failures.clear()

    def _edit_candidates(self, image: PCImage, app, prompt: str, negative: str, strength, seed: int, variations: int,
                         failures: list, *, local_alternative: bool = True) -> list:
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
        names = {e.id: e.name for e in self._shown(app, "fill", "edit")}
        plan = edit_plan.plan(prompt, work_share, set(names), working)
        if not plan:
            raise RuntimeError("None of Automatic's edit models is installed on this computer. Choose a Model and try "
                               "again.")
        wanted = max(len(plan), variations) if len(plan) > 1 else variations
        kept: list[PCLayer] = []
        notes: list[str] = []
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
                if local_first and working is selection:
                    # The old word was found in the ink: these are letters, whether or not the prompt says "word".
                    line = word_line.space_for_letters(visible, selection, f'Change the word "{words[0]}" to "{words[1]}"')
                    if line is not None:
                        work_share = sum(i * n for i, n in enumerate(line.histogram())) / (255 * line.width * line.height)
                        working = line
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
                notes.append(LETTERING_NOTE)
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
        self._candidates(1 if local is not None else 0)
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
            if count < 1 or self._using_finished():
                break
            label = step.label or edit_plan.short_label(step.model, names.get(step.model, ""))
            self._check_document()
            with self.state.lock:  # counted with the one made without AI, which is there already
                self.state.stage = (len(kept) + (local is not None), wanted + (local is not None))
            try:
                with _choices(app, **step.settings):
                    # A step may word the instruction for its model (Qwen told where a drawn box is) and run another seed.
                    # A negative seed is the panel's "random": each edit then draws its own, as every result did, so the
                    # second FIBO Replace is not -1 + OTHER_SEED, the same picture on every run.
                    offset = step.seed + (1 if position == len(plan) else 0)
                    staged = app.generative_fill(image, step.prompt or prompt, negative, count, strength,
                                                 seed + offset if seed >= 0 else seed, step.model, remove=False)
            except GenerationCancelled:
                if self._using_finished():
                    break  # Stop and use this one: the edits already made are the result
                raise
            except NothingSelected:
                raise
            except Exception as err:  # the next model still gets its turn
                if self._using_finished():
                    break
                if self.state.cancel_requested:
                    raise
                if self._engine_lost(app, err):
                    if not kept:
                        raise  # a computer that stopped answering stops the job
                    failures.append(err)
                    notes.append(LOST_LATER(app.source_label(), len(kept), wanted))
                    break  # what it had finished is here already
                staged = []
                failures.append(err)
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
            self._candidates(len(kept) + (local is not None))
            if staged and position + 1 < len(order) and len(kept) < wanted:
                offer_preview(self.state, visible, selection, staged[0])
        image.pending, image.pending_group = [], ""  # a stopped model may have left nothing staged
        if not kept and local is None:
            raise failures[0] if failures else RuntimeError(
                "No edit model made a result. Choose a Model and try again.")
        if self._using_finished():
            notes.append(STOPPED_EARLY(len(kept) + (local is not None)))
        kept = [layer for _, layer in sorted(zip(ranks, kept, strict=True), key=lambda pair: pair[0])]
        if (found == "swap" and local_alternative and not negative.strip() and variations == 1
                and local is None and not failures and strength in (None, 1.0) and share < 0.50):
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
            if (kept and not failures and not words and variations == 1 and strength in (None, 1.0)
                    and (color_preview or recolor.request(prompt))):
                try:
                    local_first = recolor.corrects_mapping(prompt, visible, local, kept[0], selection=selection)
                except Exception as err:  # noqa: BLE001 - preserve model order if the check cannot run
                    app.log.info("auto edit: skipped color comparison (%s)", err)
            image.layers.append(local)
            kept.insert(0 if local_first else len(kept), local)
        for note in notes:
            self._noted(note, _note_level(note))
        # The artist's own record of what they kept for this kind of edit outranks the order above.
        kept = self._kept_first(kept, keep_order.edit_kind(prompt, work_share))
        base = re.sub(r" \(\d+\)$", "", kept[0].name)
        for index, layer in enumerate(kept):
            layer.name = base if len(kept) == 1 else f"{base} ({index + 1})"
            layer.visible = index == 0
        image.pending, image.pending_group = kept, base if len(kept) > 1 else ""
        with self.state.lock:
            self.state.stage = (0, 1)
        return kept

    # the setup, for the page in the browser (web.py) ------------------------------------------------------------------

    def setup_progress(self) -> dict[str, Any] | None:
        """What the page says of the AI on this computer: the question, how far the setup is, or what is in its way, with the one
        button that helps (``setup_comfy``). None: there is nothing to say. Without toolbars the page is the setup's own window."""
        from roodini.config import comfy_layout

        setup = self.setup
        if not isinstance(setup, Setup) or not setup.offered:
            return None
        line, state = setup.bar_line(), engine_link.setting_up(setup)
        if line and self.show_setup is None and not setup.opened:
            setup.open()
        view = setup.view()
        if view is not None and (view.key in ASKING or view.key in UNDER_WAY):
            press = next((b for b in (view.main, *view.more) if b and b[0] in ON_THE_PAGE), None)
            told = {"title": view.title, "button": press, "part": view.part, "guide": any(b[0] == "guide" for b in view.links),
                    "lines": [[text, tone] for text, tone in itertools.zip_longest(view.lines, view.tones, fillvalue="") if text]}
        elif line or comfy_layout(self.app.settings.comfy_dir) is None:  # its card is closed, or shows a lesson
            said = engine_link.SETTING_UP[state] if line else engine_link.OWN_SENTENCES[engine_link.NOT_INSTALLED]
            told = {"title": setup_words.HOME, "button": ("open", setup_words.MENU), "part": "", "guide": False, "lines": [[said, ""]]}
        else:
            return None
        share = re.search(r"(\d+)%", line)
        return {**told, "asks": not line, "percent": int(share[1]) if share else None, "amber": state == "needs"}

    def comfy_preflight(self) -> dict[str, Any]:
        """What "Set it up" would load and where to, before it was pressed: the question itself. Empty: nothing is asked."""
        told = self.setup_progress()
        return told if told and told["asks"] else {}

    def setup_comfy(self, action: str = "start", part: str = "") -> None:
        """The setup's button on the page was pressed."""
        self.app._require_local_management()
        if action == "open":
            (self.show_setup or self.setup.open)()  # the card beside the toolbars, else the page itself
        elif action in ON_THE_PAGE:
            self.setup.act(action, part)
        else:
            raise ValueError("This button has no use here.")

    # models -----------------------------------------------------------------------------

    def download(self, model_id: str) -> list[str]:
        """Get one model, and the add-ons it needs in ComfyUI: one press for one wish. A part of the setup is loaded by the setup, in
        its order and with its patience."""
        if self.setup is not None and self.setup.want(model_id) is True:
            return [model_id]
        app, add_ons = self.app, None
        tasks = app.queue_download(model_id)
        try:  # OpenCV, which they can do without, only into Roodini's own engine: in another one it could bring a newer NumPy along
            add_ons = app.queue_node_install(model_id, opencv=engine_removal.ours(app.settings.comfy_dir))
        except BackendError as err:  # ComfyUI itself is still on its way, say. The list offers them when the model is here
            app.log.info("the add-ons for %s were not asked for: %s", model_id, err)
        return [*tasks, add_ons] if add_ons else tasks

    def _leave_out(self, model_id: str, removal: float = 0.0) -> None:
        """Stop or Remove was pressed: the setup would go on with a part of its own, or bring it back. ``removal``: when its
        removal was asked for."""
        wish = getattr(self.setup, "wish", None)
        if wish is not None and model_id in wish.models:
            self.setup.leave_out(model_id, removal)

    def uninstall(self, model_id: str, named=None) -> str:
        """Delete one installed model's files (a task for the download worker). What another
        installed model or another program needs stays (``App.uninstall_plan`` says it); companion entries
        (the Fooocus patch) are their own entries and stay too. ``named``: what goes by the
        plan the question has shown. The model set active by hand falls back to the automatic choice."""
        app, now = self.app, time.time()  # before the worker can have an answer
        task = app.remove_model(model_id, named)
        self._leave_out(model_id, now)
        if app.settings.active_model == model_id:
            app.settings.active_model = ""
            app.settings.save(app.paths.config)
        return task

    def stop_download(self, model_id: str) -> list[str]:
        """Stop downloading one model: drop its queued tasks and cancel it when it is the one
        running. Its parts (the Fooocus patch) stop too, unless another queued model needs
        them. What was downloaded stays on disk, so Download resumes it. A model whose removal
        waits for its turn has the same button, and stays. Returns the ids stopped."""
        from roodini import catalog as cat

        if self._stop_removal(model_id):
            return [model_id]
        self._leave_out(model_id)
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
                    if task.get("type") in ("download", "install_nodes") and task.get("model_id") in stop:
                        path.unlink()
                except (OSError, ValueError):
                    pass
        current = server.task_status().get("current") or {}
        if current.get("type") == "download" and current.get("model_id") in stop:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "cancel").write_text(str(time.time()), encoding="utf-8")
        return sorted(stop)

    def _stop_removal(self, model_id: str) -> bool:
        """Take the removal of this model out of the queue. False: none waits there."""
        stopped = False
        for path in self.app.server.tasks_dir.glob("*-remove.json"):
            try:
                if json.loads(path.read_text(encoding="utf-8")).get("model_id") == model_id:
                    path.unlink()
                    stopped = True
            except (OSError, ValueError):
                pass  # the worker has just taken it
        if stopped and self.setup is not None:
            self.setup.keep(model_id)  # uninstall() had taken it out of the setup
        return stopped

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
        same = self._same_picture(before)  # nothing but the selection or the chosen layer changed: + More stays on
        # A partial switch must never authorize Keep or Discard to rewind the document.
        self._expected_history, self._expected_revision = [], None
        desired = {layer: layer == ids[index] for layer in ids}
        changed = [layer for layer in ids if visible[layer] != desired[layer]]
        each = 1 if steps.counted else 0  # the History states an eye makes: none while PhotoCraft leaves them out
        # Show the new result first so a failed second write leaves artwork visible.
        for step, layer in enumerate(sorted(changed, key=desired.__getitem__, reverse=True), 1):
            view = steps.change("layer.setProps", layer=layer, visible=desired[layer])
            visible[layer] = desired[layer]
            current, _, actual, history, now = self._result_view(image, ids, view)
            if (current != identity or actual != visible or now > revision + step
                    or len(history) > len(before) + step):
                raise RuntimeError("The image changed while switching results.")
            # Unfamiliar step labels cannot authorize a rewind; the oldest states falling off a full History can.
            unchanged = unchanged and _visibility_steps(history, before, step * each)
        view = steps.change("layer.select", layer=ids[index])
        current, active, visible, after, final = self._result_view(image, ids, view)
        if current != identity or active != ids[index] or visible != desired:
            raise RuntimeError("The image changed while switching results.")
        for layer in self.layers:
            layer.visible = visible[layer.id]
        added = len(changed) * each
        if same and _visibility_steps(after, before, added):
            self._history_left = after
        # Visibility changes move the revision, and add a history step each where PhotoCraft counts them. Selecting the
        # layer may advance the revision without adding another history step.
        if (unchanged and _visibility_steps(after, before, added)
                and len(changed) <= final - revision <= len(changed) + 1):
            fell += history_added(after, before, added)
            if self._trim(fell):
                self._expected_history, self._expected_revision = after, final

    def show_variation(self, index: int) -> None:
        with self._operation_lock:
            if self.busy():
                raise RuntimeError("Wait for the job to finish before picking a result.")
            if not self.image or not (0 <= index < len(self.layers)):
                raise RuntimeError("No results to pick from.")
            if self._dialog_open():  # a switch refused halfway would leave the eyes mixed
                raise RuntimeError(DIALOG_FIRST)
            try:
                if (self._choice_kind == "fill" and isinstance(self.bridge, PhotoCraftBridge)
                        and not self.image.pending and hasattr(self.client, "sequence")):
                    with self.client.sequence(), layer_steps.LayerSteps(self.client) as steps:
                        self._switch_result(self.image, index, steps)
                else:
                    unchanged = self._unchanged_since_job()
                    same = self._choice_kind == "expand" and self._same_picture(self.bridge.history(self.image))
                    made = getattr(self, "_made_picture", None) is self.image
                    # A new picture Generate made, as it was made: Roodini's own switch leaves it so for Discard.
                    untouched = made and self._revision_or_none(self.image) == self._made_revision
                    self.bridge.show_variation(self.image, self.layers, index)
                    if untouched:
                        self._made_revision = self._revision_or_none(self.image)
                    if unchanged:
                        self._remember_history()
                    else:
                        self._expected_history = []
                        self._expected_revision = None
                    if same:  # + More after an Expand
                        self._history_left = self._expected_history or self.bridge.history(self.image)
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
        the same area. Left out (the results are then shown alone): an Expand opened as a new picture."""
        built = None
        try:
            if not skip:
                built = self._review_from(getattr(image, "source", None) or getattr(job_image, "source", None),
                                          getattr(image, "shift", None), getattr(job_image, "place", None), self.layers)
        except Exception:  # noqa: BLE001 - never fails a finished job
            built = None
        self.review = built or (getattr(self, "review", None) if previous else None)

    @staticmethod
    def _review_from(source, shift, place, layers):
        """A spot.Review of ``layers`` on ``source``, a job's first read of its picture (``PCImage.source``), which lies
        at ``shift`` by now; None without one. In "This layer and what is below it" that read lacks the layers above
        the chosen one, and so do the pictures: the review names that layer (``above``), and Compare and Hold say so."""
        if not isinstance(source, tuple) or len(source) != 2:
            return None
        picture, at = source
        shift = tuple(shift or (0, 0))
        built = spot.Review.build(picture, (shift[0] - at[0], shift[1] - at[1]), layers)
        if built is not None and place is not None and tuple(getattr(place, "hide", ()) or ()):
            built = replace(built, above=str(getattr(place, "name", "") or "") or layer_scope.UNNAMED)
        return built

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
        """Put back what Roodini hid while results waited: after Keep, Discard, the card ending and at exit."""
        uncover = getattr(self, "uncover", None)
        if uncover is None:
            return
        try:
            uncover.restore()
        except Exception:  # noqa: BLE001 - the eye button still shows it
            pass

    def follow_view(self, ui: dict) -> None:
        """On the watcher's thread, every look but those of Roodini's own tabs (``menu.Watcher.on_ui``): what Roodini
        has hidden or borrowed in PhotoCraft gives way to what the artist does there. One that fails never keeps the
        look from the other."""
        for keeper in (getattr(self, "uncover", None), getattr(self, "lent", None)):
            if keeper is None:
                continue
            try:
                keeper.watch(ui)
            except Exception as err:  # noqa: BLE001 - never stop watching
                self.app.log.debug("%s did not follow PhotoCraft: %s", type(keeper).__name__, err)

    def leave_view(self) -> None:
        """Roodini closes: the selection outline comes back, and the artist's own tool. A test that runs ends. Never raises."""
        if self.tester is not None:
            self.tester.end()
        self.restore_view()
        lent = getattr(self, "lent", None)
        if lent is None:
            return
        try:
            lent.end()
        except Exception:  # noqa: BLE001 - its file mends it at the next start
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
        the result went in is never folded into Roodini's step or taken back by Discard: the History then is not the
        job's alone, nothing is recorded, and Keep and Discard work by layer (``PhotoCraftBridge.tidy``)."""
        try:
            after = self._history_left = self.bridge.history(image)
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
                self.bridge.collapse(image, len(base), self.state.title or brand.RESULT_STEP)
                self._collapsed = True
                after = self._history_left = self.bridge.history(image)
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
                raise RuntimeError("Wait for the job to finish before keeping or discarding results.")
            if self.layers and self._dialog_open():  # Keep takes the results back before it copies the kept one
                raise RuntimeError(DIALOG_FIRST)
            self._front = self._in_front_of(self.image)  # the card works from another picture too: stay in that one
            try:
                return self._keep(which)
            finally:
                self._front_again()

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
                "made": (getattr(self, "_made_picture", None), getattr(self, "_made_revision", None)),
                "expand_frame": getattr(self, "_expand_frame", None),
                "batch": self._batch_of(), "left": list(getattr(self, "_history_left", None) or []),
                "parts": list(getattr(self, "_undone_parts", [])),  # + More's results an earlier Undo took off
            }
            self._redo_looks = 0
        with self.state.lock:
            self.state.ended = ended
        self._undone_parts, self._part_looks = [], 0
        self.review = None
        self._made_picture = self._made_revision = None
        self.layers, self.image, self._choice_kind = [], None, ""
        self._expand_frame = None
        self._job_base, self._expected_history, self._collapsed = [], [], False
        self._expected_revision = None
        self._history_left, self._batch = [], {}
        self._suspect = 0
        with self.state.lock:
            self.state.variations = []
            self.state.variation_labels = []
            self.state.variation_figures = []
            self.state.shown = 0
            self.state.variation_set += 1
            self.state.review_where = self.state.more_blocked = ""
            self.state.spot = None
        self.restore_view()  # the selection outline (and tool) Roodini hid while the results waited

    def _end_review(self, reason: str, *, tell: bool = True) -> str:
        """End the results card because its results left the picture (``ENDED``: undone, gone, closed). With ``tell``
        the cards and the page say why once (``JobState.review_note``); Keep says it itself. Not a choice: nothing
        goes to the choice log."""
        text = ENDED[reason]
        if reason == "undone":  # back where Roodini had chosen the top layer for them: the artist's own again
            self._choose_again(())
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
        self._drop_results(missing, undone=self._why_gone(history) == "undone", history=history)
        return ""

    def _drop_results(self, missing: set, *, undone: bool = False, history: list | None = None) -> None:
        """Results the artist deleted by hand leave the card; the others stay in review, the shown one still shown.
        ``undone``: an Undo took them (the History got shorter), as it takes + More's step alone: the card remembers
        them as they were, so Redo brings them back to it (``_look_for_part_redo``). ``history``: the picture's now."""
        old = list(self.layers)
        with self.state.lock:
            shown = self.state.shown
            labels, figures = list(self.state.variation_labels), list(self.state.variation_figures)
        current = old[shown] if 0 <= shown < len(old) else None
        info = getattr(self, "_choice_info", None)
        if undone:
            self._undone_parts = [*getattr(self, "_undone_parts", []), {
                "image": self.image, "layers": old, "missing": set(missing), "labels": labels, "figures": figures,
                "by_hand": list(info["by_hand"]) if isinstance(info, dict) and "by_hand" in info else None,
                "expected": list(getattr(self, "_expected_history", [])),
                "revision": getattr(self, "_expected_revision", None),
                "left": list(getattr(self, "_history_left", None) or [])}]
            if history and self._undone_parts[-1]["left"][:len(history)] == history:
                self._history_left = list(history)  # as it was before + More: it can add to the first results again
        else:
            self._undone_parts = []  # deleted by hand: the card's results are no longer what an Undo left
        self._part_looks = 0
        self.layers = [layer for layer in old if layer.id not in missing]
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
        # Read before anything below chooses a layer: one the artist chose while the results waited stays chosen.
        note_choice = getattr(type(self.bridge), "note_choice", None)
        theirs = note_choice is not None and self.bridge.note_choice(self.image, self.layers)
        if which == "all":
            self._log_choice(which)
            ids = tuple(layer.id for layer in self.layers)
            batch = (self.image, ids, self.state.shown) if self._choice_kind == generate.KIND else None
            if batch is None:
                self._choose_again(() if theirs else self.layers)
            self._kept_now(self.layers)
            self._clear_choices("kept_all")
            if batch is not None:
                self._link_recent(*batch)
            return ""
        if self._choice_kind == generate.KIND and getattr(self, "_made_picture", None) is self.image:
            return self._keep_made(which)
        shown, note = self.state.shown, ""
        # Unchanged since the job: the document is as Roodini's own confirmed switch left it, so the result on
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
            elif self._choice_kind != "expand" and (
                    not self._collapsed or self._choice_kind in ("fill", generate.KIND)):
                chosen = self.layers[shown]
                try:
                    self.bridge.keep_one(image, len(base), self.layers, chosen, re.sub(r" \(\d+\)$", "", chosen.name))
                except BaseException:
                    self._remember_history()
                    raise
            else:  # an expand: its canvas stays; the other results and their folder go, still one step
                chosen, before = self.layers[shown], self.bridge.history(image)
                made = self.bridge.tidy(image, self.layers, chosen, re.sub(r" \(\d+\)$", "", chosen.name))
                fell = history_added(self.bridge.history(image), before, made) or 0  # a full History lost its oldest
                self.bridge.collapse(image, max(1, len(base) - fell), self.state.title or brand.RESULT_STEP)
        elif which == "none" and self._choice_kind == "expand" and (began := self._expand_began()) is not None:
            self.bridge.rewind(self.image, began)  # its canvas too; a selection made on that canvas goes with it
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
                raise RuntimeError("The selected result is no longer in the picture.")
            if self._tidy_here():  # one History step, whatever was done since, and no empty folder left behind
                chosen = self.layers[shown] if which == "selected" else None
                self.bridge.tidy(self.image, self.layers, chosen,
                                 re.sub(r" \(\d+\)$", "", chosen.name) if chosen is not None else "")
            else:
                for i, layer in enumerate(self.layers):
                    if layer.id in live and (which == "none" or i != shown):
                        self.client.run("layer.delete", layer=layer.id)
            if which == "none" and self._choice_kind == "expand" and self._batch_of().get("grew", True):
                note = CANVAS_STAYS
        if which == "none" or theirs:
            self._choose_again(())
        elif self._choice_kind != generate.KIND:  # a layer from Generate stays chosen: it was made to be worked on
            self._choose_again((self.layers[shown],))
        self._log_choice(which)
        # What this Discard or Keep took out stays in memory until the next run, for Bring back. Never fails a Keep.
        taken = [i for i in range(len(self.layers)) if which == "none" or i != shown]
        self._set_aside(taken, "discarded" if which == "none" else "kept", shown if which == "none" else 0)
        self._kept_now([] if which == "none" else [self.layers[shown]])
        self._clear_choices("kept" if which == "selected" else "discarded")
        return note

    def _choose_again(self, kept: Any) -> None:
        """The artist's own layer chosen again (``PhotoCraftBridge.choose_again``) after a Keep that left the results
        ``kept`` in the picture, or a Discard. A bridge without it leaves the choice as it is."""
        if getattr(type(self.bridge), "choose_again", None) is not None:
            self.bridge.choose_again(self.image, kept)

    # Generate's pictures on the results card (round 3 #26) ----------------------------------------------------------

    @staticmethod
    def _generated_layers(picture, count: int) -> list:
        """The pictures one Generate run put into ``picture`` (``PCImage.layers``: the new layers in the open picture,
        or the layers of the new picture), for its results card: only when each is one of Roodini's layers with its
        own id in PhotoCraft, one per picture made. Else [] and the pictures simply stay, as before."""
        found = [layer for layer in getattr(picture, "layers", None) or () if isinstance(layer, PCLayer)]
        ids = [layer.id for layer in found]
        if not found or len(found) != count or any(type(i) is not int for i in ids) or len(set(ids)) != len(ids):
            return []
        return found

    def _revision_or_none(self, image) -> int | None:
        try:
            return self._revision_now(image)
        except Exception:  # noqa: BLE001 - not known: a Discard then leaves the new picture open
            return None

    def _keep_made(self, which: str) -> str:
        """Keep or Discard for the pictures of a new picture Generate made. Discard closes it without saving while it
        is as Generate (and the card's own switches) left it; once it changed it stays open and the card ends. Keep
        deletes the other pictures' layers; one PhotoCraft will not delete (the first may be a background) stays,
        hidden."""
        image = self.image
        if which == "none":
            unchanged = getattr(self, "_made_revision", None) is not None and (
                self._revision_or_none(image) == self._made_revision)
            note = MADE_STAYS
            if unchanged and getattr(type(self.bridge), "close_picture", None) is not None:
                self.bridge.close_picture(image)
                note = MADE_CLOSED
                self._set_aside(list(range(len(self.layers))), "closed", self.state.shown)
            self._clear_choices("discarded")
            if note == MADE_STAYS:  # the line says so until the artist closes it (_look_made_left)
                self._made_left, self._made_looks = image, 0
                with self.state.lock:
                    self.state.made_stays = True
            return note
        live = {layer["id"]: layer for layer in self.bridge._flat_layers(image)}
        if not {layer.id for layer in self.layers} & set(live):
            return self._end_review(self._why_gone(self.bridge.history(image)), tell=False)
        shown, note = self._visible_result(live, self.state.shown)
        chosen = self.layers[shown]
        if chosen.id not in live:
            raise RuntimeError("The selected result is no longer in the picture.")
        if len(self.layers) > 1:
            try:
                self.bridge.tidy(image, self.layers, chosen, re.sub(r" \(\d+\)$", "", chosen.name))
                self._set_aside([i for i in range(len(self.layers)) if i != shown], "kept", 0)
            except ControlError as err:
                self.app.log.info("Generate's other pictures stay hidden: %s", err)
                self.bridge.show_variation(image, self.layers, shown)
                note = MADE_HIDDEN
        self._clear_choices("kept")
        return note

    def _link_recent(self, image, ids: tuple, shown: int | None = None) -> None:
        """After Keep all of Generate's pictures: Recent's thumbnails switch between them again (canvas_recents)."""
        if image is None or not 2 <= len(ids) <= 5:
            return
        if shown is not None and 0 <= shown < len(ids):
            # Recent links only while the shown picture is PhotoCraft's active layer (canvas_batch._read); after the
            # card the active layer can be the results' folder (live, round 3). Selecting a layer is no History step.
            try:
                self.client.run("layer.select", layer=ids[shown])
            except Exception as err:  # noqa: BLE001 - the link below then says whether it holds
                log = getattr(getattr(self, "app", None), "log", None)
                if log is not None:
                    log.debug("Recent: the shown picture was not selected: %s", err)
        try:
            from . import canvas_recents

            canvas_recents.bind_batch(self, image, ids)
        except Exception as err:  # noqa: BLE001 - Recent then only offers the prompts
            log = getattr(getattr(self, "app", None), "log", None)
            if log is not None:
                log.debug("Recent does not switch these pictures: %s", err)

    def change_this_one(self) -> tuple[str, bool]:
        """Change this one: Keep the generated picture the card shows, then select all of its picture, for Edit: what its
        mask shows where it was made inside a selection, so the next Edit does not repaint the photo around it. Returns
        what Keep had to say and whether it was selected."""
        with self._operation_lock:
            if self.busy():
                raise RuntimeError("Wait for the job to finish before keeping or discarding results.")
            if self._choice_kind != generate.KIND or not self.layers or self.image is None:
                raise RuntimeError(CHANGE_NONE)
            if self._dialog_open():
                raise RuntimeError(DIALOG_FIRST)
            image, made = self.image, list(self.layers)
            note = self._keep("selected")
            self._aside = None  # Edit opens now, without the line that offers Bring back
            if self.layers or getattr(type(self.bridge), "select_all", None) is None:
                return note, False
            try:
                left = {row.get("id") for row in self.bridge._flat_layers(image)}
                inside = next((layer for layer in made if layer.id in left and layer.mask_kind), None)
                if inside is None:
                    self.bridge.select_all(image)
                else:
                    self.bridge.select_mask(image, inside)
            except Exception as err:  # noqa: BLE001 - kept all the same; the artist selects by hand
                self.app.log.info("Change this one: no Select All: %s", err)
                return note, False
            return note, True

    # Bring back: the last results Discard or Keep took out, from Roodini's memory --------------------------------

    @staticmethod
    def _held_bytes(layers: list) -> int:
        """What ``layers`` hold in memory: their pixels and masks, and each selection they share once."""
        total, seen = 0, set()
        for layer in layers:
            total += len(getattr(layer, "rgba", b"") or b"") + len(getattr(layer, "mask", b"") or b"")
            selection = getattr(layer, "selection", None)
            if selection is not None and id(selection) not in seen:
                seen.add(id(selection))
                total += len(selection)
        return total

    @staticmethod
    def _picture_bytes(*pictures) -> int:
        """What PIL ``pictures`` hold in memory (None entries count nothing)."""
        return sum(p.width * p.height * len(p.getbands()) for p in pictures if p is not None)

    def _keep_aside(self, image, layers: list, how: str, shown: int, labels: list, figures: list, info, review, *,
                    kind: str = "fill", batch: dict | None = None, frame: dict | None = None) -> None:
        """Remember ``layers`` (copies, so nothing that follows changes them) as the one set Bring back puts back;
        any earlier set goes. Only results with their pixels, and only within SET_ASIDE_LIMIT. ``kind``: _choice_kind.
        ``batch``: what they were made from (_batch); an Expand's needs the canvas it enlarged ("grown"), with the
        layers of its earlier rounds. ``frame``: _expand_frame, let go first when all of it is over the limit."""
        self._aside = None
        batch = dict(batch or {})
        grown = batch.get("grown")
        every = [*(grown["under"] if grown else ()), *layers]
        if image is None or not layers or not all(isinstance(layer, PCLayer) and layer.rgba for layer in every):
            return
        if kind == "expand" and not grown:
            return
        size = self._held_bytes(every) + self._picture_bytes(batch.get("selection"))
        if size > SET_ASIDE_LIMIT:
            log = getattr(getattr(self, "app", None), "log", None)
            if log is not None:
                log.info("results not kept for Bring back: %d MB is over the limit", size // (1024 * 1024))
            return
        if frame is not None and size + self._picture_bytes(
                frame["full"], frame["chosen"], (frame.get("source") or (None,))[0]) > SET_ASIDE_LIMIT:
            frame = None  # + More then says that this Expand cannot make more
        if grown:
            canvas = grown["to"]
            batch["grown"] = {**grown, "under": [replace(layer) for layer in grown["under"]]}
            if grown["from"] == grown["to"]:  # its size will not tell which canvas the picture has: its History will
                history = self.bridge.history(image)
                batch["grown"].update(history=history, back=history == getattr(self, "_job_base", None))
        else:
            canvas = self._canvas_now(image)
            if canvas is None and isinstance(review, spot.Review):
                canvas = review.canvas
        self._aside = {"image": image, "layers": [replace(layer) for layer in layers], "how": how,
                       "shown": shown if 0 <= shown < len(layers) else 0, "labels": list(labels),
                       "figures": list(figures), "info": info, "review": review, "canvas": canvas,
                       "kind": kind, "batch": batch, "frame": frame}

    def _grown(self, image: PCImage, before: tuple, layers: list) -> dict | None:
        """How an Expand that found the canvas at the size ``before`` changed it, for Bring back: its size before and
        now (the same when the frame was only moved), where the old corner lies now, and the layers of this computer's
        earlier rounds, under ``layers``. None when that is not known."""
        now = self._canvas_now(image)
        if now is None:
            return None
        under = [layer for layer in getattr(image, "layers", None) or () if layer not in layers]
        return {"from": before, "to": now, "at": tuple(image.shift), "under": under}

    def _canvas_now(self, image) -> tuple[int, int] | None:
        """The size of ``image``'s canvas from its tab (one read), or None when it is not known."""
        if getattr(type(self.bridge), "_find", None) is None:
            return None
        try:
            row = self.bridge._find(image)
        except Exception:  # noqa: BLE001 - not known: Bring back then checks the selection alone
            return None
        width, height = row.get("width"), row.get("height")
        return (width, height) if type(width) is int and type(height) is int else None

    def _set_aside(self, taken: list[int], how: str, shown: int) -> None:
        """After a Discard (``how`` "discarded", or "closed" with Generate's new picture) or a Keep ("kept"): the
        results at positions ``taken``."""
        try:
            if self._choice_kind not in ("fill", "expand", generate.KIND) or not taken:
                self._aside = None
                return
            with self.state.lock:
                labels, figures = list(self.state.variation_labels), list(self.state.variation_figures)
            info = getattr(self, "_choice_info", None)
            if isinstance(info, dict):
                place = {old: new for new, old in enumerate(taken)}
                info = {**info, "by_hand": [place[i] for i in info.get("by_hand", []) if i in place]}
                if not info["by_hand"]:
                    del info["by_hand"]
            first = taken.index(shown) if shown in taken else 0
            self._keep_aside(self.image, [self.layers[i] for i in taken], how, first,
                             [labels[i] if i < len(labels) else "" for i in taken],
                             [figures[i] if i < len(figures) else "" for i in taken], info,
                             getattr(self, "review", None), kind=self._choice_kind,
                             batch=self._batch_of(), frame=getattr(self, "_expand_frame", None))
        except Exception as err:  # noqa: BLE001 - a Keep or Discard that worked never fails here
            self._aside = None
            log = getattr(getattr(self, "app", None), "log", None)
            if log is not None:
                log.warning("results not kept for Bring back: %s", err)

    def _set_aside_held(self, image: PCImage, layers: list, p: dict[str, Any], *, draft: PCImage | None = None,
                        canvas: tuple | None = None, frame: dict | None = None) -> None:
        """Discard on the waiting card (``ResultsDiscarded``): results that never went into the picture. An Expand's
        come with their ``draft`` (canvas_work.render), the size ``canvas`` it was drawn for and its ``frame``."""
        from . import canvas_work

        try:
            if p.get("remove"):
                info = {"automatic": p.get("removal") == AUTO_REMOVAL and not getattr(self, "_removal_older", ""),
                        "share": getattr(self, "_removal_share", None), "cast": getattr(self, "_cast_words", "")}
            else:
                automatic = str(p.get("model") or "") == AUTO_EDIT
                info = {"edit": True, "automatic": automatic,
                        "share": getattr(self, "_edit_share", None) if automatic else None}
            batch, shift = self._made_from(image, p), getattr(image, "shift", None)
            if draft is not None:
                left, top, right, bottom = canvas_work.get_request(p).margins
                shift = (left, top)
                batch = {"grown": {"from": canvas, "to": (canvas[0] + left + right, canvas[1] + top + bottom),
                                   "at": shift, "under": []}}
            review = self._review_from(getattr(image, "source", None), shift, getattr(image, "place", None), layers)
            self._keep_aside(image, list(layers), "held", 0, [layer.label for layer in layers],
                             [sharpness.figure(getattr(layer, "drawn", None)) for layer in layers], info, review,
                             kind="expand" if draft is not None else "fill", batch=batch, frame=frame)
        except Exception as err:  # noqa: BLE001 - the Discard itself worked
            self._aside = None
            self.app.log.warning("discarded results not kept for Bring back: %s", err)

    def aside_words(self) -> str:
        """The line under the tool after a Discard or a Keep that took results out, when they can come back (Bring
        back); "" when nothing is kept (none taken out, or too large)."""
        aside = getattr(self, "_aside", None)
        return ASIDE_WORDS(aside["how"], len(aside["layers"])) if aside else ""

    @staticmethod
    def _fits(layers: list, size: tuple, canvas) -> bool:
        """Whether results made for a canvas fit the picture as it is now (``size``): the canvas they were made on,
        where it is known, and the selection their masks are made from."""
        width, height = size
        if canvas is not None and tuple(canvas) != (width, height):
            return False
        return all(not (layer.mask_kind == "selection" and layer.selection is not None
                        and len(layer.selection) != width * height) for layer in layers)

    def bring_back(self) -> None:
        """Bring back: put the last set Discard or Keep took out (``_aside``) into its picture again, as layers with
        a results card that works as it did: Keep, Keep all, Discard, the thumbnails and + More. Results an Undo of
        the Discard already put back are taken as they are; the others are copied in from memory as one History
        step, so Discard is again one step. An Expand's Discard also took the larger canvas back, so it is enlarged
        again with them. A new picture of Generate's that Discard closed is opened again. Refused, with the reason,
        when the picture was closed or changed size."""
        with self._operation_lock:
            if self.busy():
                raise RuntimeError(BRING_WAIT)
            if self.layers:
                raise RuntimeError(BRING_FIRST)
            aside = getattr(self, "_aside", None)
            if not aside:
                raise RuntimeError(NOTHING_TO_BRING)
            if self._dialog_open():
                raise RuntimeError(DIALOG_FIRST)
            image, layers = aside["image"], list(aside["layers"])
            try:
                self._bring(image, layers, aside)
            except PictureGone:
                self._aside = None
                raise RuntimeError(BRING_CLOSED) from None
            except PicturesAlike:
                raise RuntimeError(TWO_ALIKE) from None
            except ControlError as err:
                if PhotoCraftBridge.modal(err):
                    raise RuntimeError(DIALOG_FIRST) from None
                raise

    def _bring(self, image: PCImage, layers: list, aside: dict) -> None:
        batch = dict(aside.get("batch") or {})
        kind, frame, shown = aside.get("kind", "fill"), aside.get("frame"), aside["shown"]
        stopped = aside.get("stopped")  # an Expand's: the History before a try that a dialog stopped halfway
        if aside["how"] == "closed":
            image, layers = self._open_again(layers, shown)
            back, missing, base = layers, [], None
        else:
            if stopped is not None and self._take_back(image, stopped, batch["grown"]["from"]) == "":
                # A fresh start; else the larger canvas stays, and Discard says so.
                stopped = aside["stopped"] = image.landed = None
            found = self.bridge.picture_state(image) if getattr(type(self.bridge), "picture_state", None) else None
            where = found.get("where") if isinstance(found, dict) else self._presence(image)
            if where == "gone":
                raise PictureGone("the picture of the results was closed")
            if where == "alike":
                raise PicturesAlike("two open pictures look the same")
            grown = batch.get("grown")
            size = (found.get("width"), found.get("height")) if isinstance(found, dict) else self._canvas_now(image)
            # An Expand's Discard, or an Undo of it, took its canvas back too: it is changed again, as Expand did.
            enlarge = bool(grown) and size == grown["from"]
            if enlarge and "history" in grown:
                if history_steps(grown["history"], self.bridge.history(image)) is None:
                    raise RuntimeError(BRING_MOVED)
                enlarge = grown["back"]
            if isinstance(found, dict) and not enlarge and not self._fits(layers, size, aside.get("canvas")):
                raise RuntimeError(BRING_RESIZED)
            if getattr(image, "landed", None) is not None:
                self.bridge.commit(image)  # copied by a try that failed after the copy: only the ids are left to take
            seen = self._rows_of(image)
            present = set(seen[0]) if seen else set()
            back = [layer for layer in layers if layer.id is not None and layer.id in present]
            missing = [layer for layer in layers if layer not in back]
            base = self.bridge.history(image)
            batch["grew"] = enlarge or stopped is not None
            # The layers of an Expand's earlier rounds, which its results lie on: only with the larger canvas.
            under = [layer for layer in grown["under"] if layer.id not in present] if batch["grew"] else []
            if missing:
                try:
                    self._put_back(image, layers, missing, shown, under, grown if enlarge else None)
                except BaseException:
                    if enlarge and self._take_back(image, base, grown["from"]) == "":
                        image.landed = None  # the copy whose ids were still to be taken went with it
                    elif enlarge:
                        aside["stopped"] = base
                    raise
        self._aside, self._last_batch, self._undone_parts = None, None, []
        self.image, self.layers, self._choice_kind, self._batch = image, layers, kind if layers else "", batch
        if isinstance(aside.get("info"), dict):
            self._choice_info = dict(aside["info"])
        self.review = aside.get("review")
        self._expand_frame = {**frame, "picture": (image.index, image.name)} if frame else None
        self._made_picture = image if aside["how"] == "closed" else None
        self._made_revision = self._revision_or_none(image) if self._made_picture is not None else None
        self._job_base, self._expected_history, self._collapsed = [], [], False
        self._expected_revision = None
        self._suspect = 0
        if missing:
            self._hide_outline(image)
        if missing and not back and stopped is None:
            self._one_step(image, base)  # the copy is the batch's one step: Discard takes it back, + More adds to it
        else:
            self._history_left = self.bridge.history(image)
            self._review_len = len(self._history_left)  # Keep and Discard work by layer
        labels = aside["labels"] if len(aside["labels"]) == len(layers) else [layer.label for layer in layers]
        figures = aside["figures"] if len(aside["figures"]) == len(layers) else [""] * len(layers)
        with self.state.lock:
            self.state.variations = [layer.name for layer in layers]
            self.state.variation_labels, self.state.variation_figures = list(labels), list(figures)
            self.state.shown = shown if 0 <= shown < len(layers) else 0
            self.state.variation_set += 1
            self.state.review_where = self.state.more_blocked = ""
            self.state.spot = self.review.spot if isinstance(self.review, spot.Review) else None
        log = getattr(getattr(self, "app", None), "log", None)
        if log is not None:
            log.info("results brought back: %d (%d were back already)", len(layers), len(back))

    def _put_back(self, image: PCImage, layers: list, missing: list, shown: int, under: list,
                  grown: dict | None) -> None:
        """The ``missing`` ones of ``layers`` into ``image`` from memory (``_bring``). ``grown``: an Expand's canvas is
        enlarged first, once however many rounds made it; ``under``: its earlier rounds' layers, which go in before."""
        whole = len(missing) == len(layers)
        label = re.sub(r" \(\d+\)$", "", missing[0].name)
        for i, layer in enumerate(layers):
            if layer in missing:
                layer.id, layer.group, layer.parent = None, None, None
                layer.visible = whole and i == shown
                if whole:
                    layer.name = label if len(layers) == 1 else f"{label} ({i + 1})"
        image.steps = 0
        try:
            if grown:
                image.shift, image.layers = (0, 0), []  # the layers here are placed in the larger canvas already
                self.bridge.resize_canvas(image, *grown["to"], *grown["at"])
            image.layers = [*under, *layers]
            for layer in under:
                layer.id, layer.group, layer.parent = None, None, None
                image.pending, image.pending_group = [layer], ""
                self.bridge.commit(image)
            image.pending, image.pending_group = list(missing), label if len(missing) > 1 else ""
            self.bridge.commit(image)
        except BaseException:
            image.pending, image.pending_group = [], ""
            raise

    def _open_again(self, layers: list, shown: int) -> tuple[PCImage, list]:
        """A new picture Generate made and Discard closed, opened again from memory as it was made
        (``PhotoCraftBridge.new_image_from_pngs``), with the picture the card showed in front: it and its layers."""
        name = layers[0].name if len(layers) == 1 else re.sub(r" \(\d+\)$", "", layers[0].name)
        pictures = [png.encode(layer.origin.width, layer.origin.height, layer.rgba, 4) for layer in layers]
        # before_open is a job's commit (_before_new_picture): none runs now, and Cancel has nothing to stop.
        gate, self.bridge.before_open = getattr(self.bridge, "before_open", None), None
        try:
            image = self.bridge.new_image_from_pngs(pictures, name, None)
        finally:
            self.bridge.before_open = gate
        made = self._generated_layers(image, len(layers))
        for new, old in zip(made, layers, strict=False):
            new.label, new.drawn = old.label, old.drawn
        if made and shown:
            self.bridge.show_variation(image, made, shown)
        return image, made

    def _take_back(self, image: PCImage | None, base: list | None, before: tuple | None) -> str:
        """An Expand that changes the canvas step by step (this computer's own engine) stopped partway: its steps are
        taken back in one go, as Discard on the results card does, but only where they are the last steps and all of
        them its own, so nothing the artist did meanwhile is ever touched. ``base``, ``before``: the picture's History
        and size when it began. What the artist did until its first step (``PCImage.below``) lies under it and stays.
        Returns "" when nothing of it is in the picture, else what is and how to go back."""
        steps, base = getattr(image, "steps", 0), getattr(image, "below", None) or base or []
        if type(steps) is not int or steps < 1:
            return ""
        try:
            rows, now = self._rows_of(image) or ({}, [])
            mine = {layer.id for layer in image.layers if layer.id is not None}
            # As many steps as it made, those up to its last read of the picture named as it saw them then, and every
            # layer it put in: a step the artist took back and one of their own in its place do not pass for them.
            seen, count = getattr(image, "read", None) or (base, 0)
            seen = seen if count else base  # read before its first step: what the artist did since lies under it too
            first, then = history_added(seen, base, count), history_added(now, seen, steps - count)
            dropped = first + then if first is not None and then is not None and mine <= set(rows) else len(base)
            if dropped < len(base):  # state 0 cannot be taken back
                self.bridge.rewind(image, len(base) - dropped)
                if self.bridge.history(image) == base[dropped:]:
                    return ""
            elif (base and now == base) or (not mine & set(rows) and before is not None
                                            and self._canvas_now(image) == before != getattr(image, "canvas", None)):
                return ""  # the artist had taken it back already
        except PictureGone:
            return EXPAND_LEFT_CLOSED.format(name=image.name)
        except Exception as err:  # noqa: BLE001 - a dialog is open, say; it never hides why the job stopped
            self.app.log.info("the Expand's steps could not be taken back: %s", err)
        return EXPAND_LEFT.format(name=image.name)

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
        self._collect_when_quiet()

    def _follow_look(self, view: dict) -> None:
        if self.busy() or not isinstance(view, dict):
            return
        if getattr(self.client, "eyes_owed", False) is True and self._operation_lock.acquire(blocking=False):
            try:  # PhotoCraft refused to count layers' eyes again after a look at another result (layer_steps.let_in)
                layer_steps.let_in(self.client)
            finally:
                self._operation_lock.release()
        self._look_made_left(view)
        if not self.layers or self.image is None:
            self._suspect = 0
            self._look_for_redo(view)
            self._look_for_keep_undone(view)
            return
        self._redo_looks = 0
        odd = self._look(view)
        if not odd:
            self._look_for_part_redo(view)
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
        """Why + More cannot add to these results now ("" when it can): the picture itself changed after them
        (``_same_picture``)."""
        if (self._choice_kind != "fill" and (self._choice_kind != "expand" or self.expand_more())) \
                or type(revision) is not int:
            return ""
        return "" if self._same_picture(history) else PICTURE_CHANGED

    def _expand_began(self) -> int | None:
        """Where the waiting Expand's first step stands in its picture's History, when the picture is still as it left it
        (``_same_picture``): a click on a layer, which only moves the revision, or a new selection is no reason to leave
        the larger, empty canvas behind at a Discard. None when the picture changed."""
        base, now = getattr(self, "_job_base", None) or [], self.bridge.history(self.image)
        if not self._same_picture(now):
            return None
        # A full History has dropped some of the oldest states since: as many of them as are still there.
        return next((there for there in range(len(base), 0, -1) if now[:there] == base[len(base) - there:]), None)

    def _same_picture(self, now: list) -> bool:
        """Whether the results' picture, whose History is ``now``, is still as Roodini last left it (``_history_left``),
        judged as during a job (``_what_changed``): steps that change only the selection, and the one a pick of
        Roodini's menu entry leaves, are no change of the picture; nor is it to take such steps back again, or Roodini's
        own switch to another result. The revision says nothing here: every click on a layer moves it. Select and Mask
        has one name whatever it puts out, so it counts only where it left a selection (``selection_only``)."""
        found = {"hasSelection": now[-1:] == [SELECT_AND_MASK] and self._something_selected()}
        left = getattr(self, "_history_left", None) or getattr(self, "_expected_history", [])
        for dropped in range(len(left)):  # a full History loses its oldest states
            old = left[dropped:]
            same = next((i for i, (was, step) in enumerate(zip(old, now, strict=False)) if was != step),
                        min(len(old), len(now)))
            undone, added = old[same:], now[same:]
            if same and selection_only(added, found, BENIGN_STEPS) and all(
                    step == "Layer Visibility" or (step in BENIGN_STEPS and step != SELECT_AND_MASK) for step in undone):
                return True
        return False

    def _something_selected(self) -> bool:
        try:
            doc = self.client.run("document.inspect", document=self.image.index) or {}
        except ControlError:
            return False
        return bool(doc.get("hasSelection"))

    @staticmethod
    def _made_from(image, p: dict[str, Any]) -> dict[str, Any]:
        """The selection a finished Edit or Remove was made with, for ``_batch``: the one its job read
        (``PCImage.chosen``), or the whole picture with a cloud model picked by hand. {} when it is not known, and for
        Automatic's edit of the whole picture, which + More never repeats (cloud_jobs.check_whole)."""
        chosen, whole = getattr(image, "chosen", None), p.get("wholePicture") is True
        known = str(p.get("model") or "").startswith("cloud:") if whole else chosen is not None
        return {"selection": chosen, "whole": whole} if known else {}

    def _batch_of(self) -> dict[str, Any]:
        """What the waiting batch was made from (``_batch``); {} when nothing is known."""
        return getattr(self, "_batch", None) or {}

    def made_on(self) -> tuple | None:
        """The selection the waiting results were made with, for + More (canvas_submit.as_made): a tuple of its bounds,
        [x, y, width, height] as PhotoCraft gives them, or of None for an Edit of the whole picture. None when it is
        not known; + More then takes what is selected now."""
        batch = self._batch_of()
        if not getattr(self, "layers", None) or "selection" not in batch:
            return None
        if "bounds" not in batch:  # read once per batch: the bars ask at every refresh
            box = batch["selection"].getbbox() if batch["selection"] is not None and not batch.get("whole") else None
            batch["bounds"] = [box[0], box[1], box[2] - box[0], box[3] - box[1]] if box else None
        return (batch["bounds"],)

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
            revision = doc.get("revision")
            if last["expected"] and doc.get("history") == last["expected"] and type(revision) is int:
                # Undo and Redo move PhotoCraft's revision but bring back the very History the batch left: nothing
                # else was done since, so the batch is whole again and + More, Keep and Discard work by its steps
                # (live, round 3: + More stayed dark after Redo). Read net of menu picks, as _revision_now does.
                watcher = getattr(self, "watcher", None)
                own = watcher.own_revisions(image.index, image.name) if watcher is not None else 0
                self._expected_revision = revision - own if own else revision
            self._review_len, self._suspect = last["review_len"], 0
            self._history_left, self._batch = list(last.get("left") or []), last.get("batch") or {}
            self.review = last.get("review")
            self._made_picture, self._made_revision = last.get("made", (None, None))
            self._expand_frame = last.get("expand_frame")
            self._undone_parts, self._part_looks = list(last.get("parts") or []), 0
            with self.state.lock:
                self.state.spot = self.review.spot if isinstance(self.review, spot.Review) else None
                self.state.variations = [layer.name for layer in self.layers]
                self.state.variation_labels, self.state.variation_figures = last["labels"], last["figures"]
                self.state.shown = last["shown"] if 0 <= last["shown"] < len(self.layers) else 0
                self.state.variation_set += 1
                if self.state.review_note == RESULTS_UNDONE:
                    # The card is back: the notice that it was undone no longer holds (live, round 3). An empty note
                    # with a new seq takes it off the toolbars (canvas_bar.Workspace._review_ended).
                    self.state.review_note_seq += 1
                    self.state.review_note = ""
        finally:
            self._operation_lock.release()

    def _kept_now(self, kept: list) -> None:
        """Remember, without their pixels, the results Keep leaves in the picture and its History without them, for
        ``_look_for_keep_undone``."""
        image, before = self.image, list(getattr(self, "_job_base", None) or [])
        self._kept_last = None
        if before and kept and isinstance(image, PCImage) and image.home is not None:
            known = PCImage(self.bridge, image.name, image.index, path=image.path, anchors=set(image.anchors),
                            place=image.place, home=image.home)
            self._kept_last = known, {layer.id for layer in kept}, before

    def _look_for_keep_undone(self, view: dict) -> None:
        """An Undo after Keep goes back to the moment before the results went in, when Roodini had chosen the top layer
        for them: the artist's own is chosen again, so their next stroke does not go onto the wrong one."""
        from .bridge import layer_ids

        kept = getattr(self, "_kept_last", None)
        doc = view.get("document")
        if kept is None or not isinstance(doc, dict) or not isinstance(doc.get("layers"), list):
            return
        image, ids, before = kept
        if ((view.get("session") or {}).get("active") != image.index or doc.get("name") != image.name
                or ids & layer_ids(doc["layers"]) or not self._operation_lock.acquire(blocking=False)):
            return
        try:
            if not self.busy() and not self.layers and self._kept_last is kept:
                self._kept_last = None
                if history_dropped(list(doc.get("history") or []), before) is not None:
                    self.bridge.choose_again(image, ())
        finally:
            self._operation_lock.release()

    def _look_for_part_redo(self, view: dict) -> None:
        """Redo brought back + More's results an Undo took off the card (``_drop_results``): the newest set's ids are
        in the picture in front again, with the card's results as that Undo left them, on two looks in a row. They
        come back on the card in their places, with their labels; when Redo also brought back the very History the
        batch had, + More, Keep and Discard work by its steps again, else by layer. Nothing is left orphaned."""
        from .bridge import layer_ids

        parts = getattr(self, "_undone_parts", None)
        part = parts[-1] if parts else None
        if part is None or part["image"] is not self.image:
            self._part_looks = 0
            return
        image = self.image
        session, doc = view.get("session") or {}, view.get("document")
        rest = [layer for layer in part["layers"] if layer.id not in part["missing"]]
        back = (session.get("active") == image.index and isinstance(doc, dict) and doc.get("name") == image.name
                and isinstance(doc.get("layers"), list) and part["missing"] <= layer_ids(doc["layers"])
                and len(rest) == len(self.layers) and all(a is b for a, b in zip(rest, self.layers, strict=True)))
        self._part_looks = getattr(self, "_part_looks", 0) + 1 if back else 0
        if self._part_looks < 2 or not self._operation_lock.acquire(blocking=False):
            return
        try:
            if self.busy() or self.image is not image or not self._undone_parts or self._undone_parts[-1] is not part:
                return
            self._undone_parts, self._part_looks = self._undone_parts[:-1], 0
            with self.state.lock:
                shown = self.state.shown
            current = self.layers[shown] if 0 <= shown < len(self.layers) else None
            self.layers = list(part["layers"])
            info = getattr(self, "_choice_info", None)
            if isinstance(info, dict):
                info.pop("by_hand", None)
                if part["by_hand"] is not None:
                    info["by_hand"] = list(part["by_hand"])
            self._expected_history, self._expected_revision = [], None
            self._history_left = list(part.get("left") or [])
            revision = doc.get("revision")
            if part["expected"] and doc.get("history") == part["expected"] and type(revision) is int:
                watcher = getattr(self, "watcher", None)
                own = watcher.own_revisions(image.index, image.name) if watcher is not None else 0
                self._expected_history, self._expected_revision = list(part["expected"]), revision - own
                self._review_len = len(part["expected"])
            with self.state.lock:
                self.state.variations = [layer.name for layer in self.layers]
                self.state.variation_labels, self.state.variation_figures = part["labels"], part["figures"]
                self.state.shown = self.layers.index(current) if current in self.layers else 0
                self.state.variation_set += 1
                self.state.more_blocked = ""
            log = getattr(getattr(self, "app", None), "log", None)
            if log is not None:
                log.info("results card: Redo brought back %d result(s)", len(part["missing"]))
        finally:
            self._operation_lock.release()

    def _look_made_left(self, view: dict) -> None:
        """The new picture a Discard left open because it changed (MADE_STAYS): once the artist closed it, seen on
        two looks in a row, the tool's line that says it stays open goes (``JobState.made_stays``)."""
        image = getattr(self, "_made_left", None)
        docs = (view.get("session") or {}).get("documents")
        if image is None or not isinstance(docs, list):
            self._made_looks = 0
            return
        # Closing another tab moves this one: found by its name and file, wherever it is now.
        gone = not any(d.get("name") == image.name and _same_file(image, d) for d in docs if isinstance(d, dict))
        self._made_looks = getattr(self, "_made_looks", 0) + 1 if gone else 0
        if self._made_looks >= 2 and self._made_left is image:
            self._made_left, self._made_looks = None, 0
            with self.state.lock:
                self.state.made_stays = False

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

    def expand_more(self) -> str:
        """Why + More cannot add to the Expand results waiting now, "" when it can: after an Expand on a shared
        computer, whose frame (the picture with its empty new area, as the first run drew it) is kept with its results.
        Not after this computer's own Expand, a cloud model's, or results opened as a new picture. Whether the picture
        changed since is ``_more_blocked``'s, as for an edit."""
        frame, image = getattr(self, "_expand_frame", None), getattr(self, "image", None)
        if (getattr(self, "_choice_kind", "") != "expand" or not getattr(self, "layers", None) or frame is None
                or image is None or frame.get("picture") != (image.index, image.name)):
            return EXPAND_ONE
        return ""

    def _kept_first(self, kept: list, kind: str) -> list:
        """An Automatic run's results ``kept`` in the order of the artist's record for this ``kind`` of edit
        (``keep_order``): their stars first, then what they kept most often. Only a fresh run is ordered; + More's
        results go after the earlier ones as before. Nothing is dropped, and the artist is told when the first result
        changed. Any trouble reading the record leaves Automatic's own order."""
        self._order_kind = kind
        if getattr(self, "layers", None) or len(kept) < 2:
            return kept
        try:
            offer = keep_order.offer([str(getattr(layer, "label", "") or "") for layer in kept],
                                     getattr(self.bridge, "profile", None), kind)
        except Exception as err:  # noqa: BLE001 - a hint about the order is never worth a finished run
            log = getattr(getattr(self, "app", None), "log", None)
            if log is not None:
                log.info("keep order: Automatic's own order kept (%s)", err)
            return kept
        if sorted(offer.order) != list(range(len(kept))):
            return kept
        if offer.note:
            self._noted(offer.note, "info")   # how the results got their order
        return [kept[index] for index in offer.order]

    def _log_choice(self, which: str) -> None:
        """One line per removal or automatic edit the artist kept or discarded: the methods offered and
        the one kept. It stays in this profile and holds no pixels or prompts; the ratings behind
        Automatic can grow from it."""
        labels = [layer.label for layer in self.layers]
        if self._choice_kind not in ("fill", "expand") or not any(labels) or self._on_the_sample(getattr(self, "image", None)):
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
        if isinstance(info.get("kind"), str) and info["kind"]:
            row["kind"] = info["kind"]  # the kind of edit keep_order orders the next Automatic run of by this line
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
            self._expected_history = self._history_left = self.bridge.history(self.image)
            self._expected_revision = self._revision_now(self.image)
        except ControlError:
            self._expected_history = []
            self._expected_revision = None

    def _dropped_since(self, now: list, revision) -> int | None:
        """How many of the batch's oldest History states PhotoCraft dropped since Roodini last confirmed its History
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
CAST_MISSED = {why: cast.missed(why, "the computer Select uses") for why in ("off", "busy", "model")}
# A find that adds less than this share of the selection beyond it was already selected (Service._take_cast_along).
COVERED = 0.01


def _solid_count(mask) -> int:
    return mask.point(lambda v: 255 if v >= 128 else 0).histogram()[255]


# Notes the artist should check before keeping a result (amber on the cards); the others say how it got there.
WARN_NOTES = (LAST_METHOD, "may contain a replacement object", "Every method left part",
              "Part of the object may remain", "stopped answering after")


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
    menu pick that Roodini's watcher takes out again. The revision, read net of those picks, tells real changes."""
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


def _joined(labels: list[str], noun: str = "results") -> str:
    """The panel's done line after an automatic removal or edit: which methods made the results, in the words the
    results card shows (names.result: "Patch without AI", never the logs' "Local")."""
    names = [vocabulary.result(label) for label in labels if label]
    if len(names) < 2:
        return ""
    count = {2: "Two", 3: "Three", 4: "Four", 5: "Five"}.get(len(names), str(len(names)))
    return f"{count} {noun}: {', '.join(names[:-1])} and {names[-1]}. Keep the {'better' if len(names) == 2 else 'best'} one."
