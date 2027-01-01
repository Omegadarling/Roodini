# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What happened, in the companion's own plain words.

``roodini.backend.describe_error`` is the GIMP plug-in's: it names GIMP's menus and puts the error's type in front.
The PhotoCraft companion says what a failed job means here instead (``explain``): one or two short sentences, the
buttons that help (``ACTIONS``), and the technical text kept apart for Details and the log. The words of other
parts are reused, not reworded: a computer that stops answering says what ``engine_link`` says, and a cancel what
round 1's notices say (``CANCELLED``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from roodini.backend import (
    BackendError,
    BackendUnavailable,
    GenerationCancelled,
    GenerationTimeout,
    ModelMissing,
    OutOfMemory,
    UnsupportedGpu,
    WorkflowRejected,
)

from . import engine_link
from .setup_words import BETTER

CANCELLED = "Cancelled. Nothing was changed."
THIS = "this computer"
# The buttons a line may offer, most useful first in each Told; the cards map each key to what it does
# (canvas_say.Line).
ACTIONS = {
    "save": "Save a picture…",  # after a Keep (canvas_save)
    "soft": "Soft shadow",  # under what was cut out onto a plain color (soft_shadow)
    "folder": "Show in folder",  # the file that was saved
    "next": "Next photo…",  # and on to the next one (next_photo)
    "hold": "Hold for original",  # the photo without Roodini's changes, while it is held (canvas_hold)
    "start": "Start it",  # Roodini's own engine, for now (canvas_start.start_engine)
    "computer": "Choose another computer",
    "setup": "Computer settings",
    "models": "Manage models",
    "model": "Choose model",
    "cloud": "Cloud services",
    "box": "Draw a box",
    "rect": "Take the whole box",  # where a box held nothing, for something new that has to go there (cut_out)
    "log": "View logs",
    "again": "Try again",
    "bring": "Bring back",  # the results a Discard took out (canvas_results.bring_back)
    "other": "Bring back the other one",  # and the ones a Keep took out
    "others": "Bring back the others",
    "shadow": "Keep its shadow",  # one more result, with what was taken along left in the photo (cast.keeps)
    "reflection": "Keep its reflection",
    "both": "Keep shadow and reflection",
    "better": BETTER[1],  # one more part of the AI, for something this large (canvas_start.get_better)
    "mark": "Mark them",  # what stands behind what was removed, where every result has something new in it (point_at.add_more)
    "outline": "Show it",  # PhotoCraft's outline around selections (canvas_bar.NO_OUTLINE, uncover.Uncover.show)
    "undo": "Undo",  # the last pick of the new Select, on its own bar
    "beside": "Both",  # what it has taken the place of comes back beside it, there too
    "parts": "Add it",  # what hangs on the picked object, there too
    "unmask": "Leave Quick Mask",  # quick_mask.leave
    "cancel": "Cancel",  # a pick that takes long, there too: Esc reaches it only with the pointer on the picture
    "plain": "Plain white",  # after Edit's The background: behind the thing, without AI (point_at)
    "person": "The whole person",  # after Edit's "Point at it" (point_at): what else the click may have meant
    "all": "All of it",
    "else": "Something else",  # and once more from the start
    "point": "Point at it",  # under the results of an edit of the whole photo (changed_place)
    "strip": "Hide it",  # PhotoCraft's own strip over the photo (gray_strip)
    "tour": "Show me the other tools",  # once, after the first result that was kept in a photo of one's own (guide_card.tour)
}
# Under a removal's results when each has something new in it, a car where the container stood (``newcomer``), with "mark".
SOMETHING_NEW = "Something new stands there. Mark the things behind it as well and try again."
# The same where nobody could tell for sure that the result that is left has something new in it.
MAYBE_NEW = "If something new stands there, mark the things behind it as well and try again."
# Sentences of the shared core that point at GIMP's menus or files: never shown, and dropped from Details too.
GIMP_WORDS = ("Filters > Roodini", "Filters > OpenFill", "Engine > Check", "GIMP profile", "Generative Fill Settings",
              "roodini.log", "openfill.log", "Check backend")
STOPPED = "stopped while it was generating"  # backends/comfy.py CONNECTION_LOST
SOMETHING = "Something went wrong, and your picture was not changed."
ENGINE_STOPS = "The AI engine did not start, so your picture was not changed. Roodini is finding out why."
ENGINE_COMES = "The AI engine is still being put in place, so nothing was changed. The line below “This computer” shows how far it is."
COMMITTING = ("Something went wrong while the result was being added. Check the Layers panel: Undo in PhotoCraft "
              "takes it back.")

# What the sentences of a failed or cancelled job say about a picture nothing went into (``but_left``).
UNTOUCHED = (" - the image was left unchanged", ", so your picture was not changed",
             ", and your picture was not changed", ", so nothing was added", " Nothing was changed.")


class Said(RuntimeError):
    """One of the companion's own sentences, shown as written, with the technical ``detail`` and the ``actions``
    (keys of ACTIONS) that help."""

    def __init__(self, text: str, *, detail: str = "", actions: tuple = ()) -> None:
        super().__init__(text)
        self.detail = detail
        self.actions = tuple(actions)


@dataclass(frozen=True)
class Told:
    """What a line on a card says: ``text`` in plain words, ``detail`` for Details, ``actions`` (keys of ACTIONS)
    and ``level``: fail, warn, done or info."""

    text: str
    detail: str = ""
    actions: tuple = ()
    level: str = "fail"


def computer_name(app) -> str:
    """The name of the computer ``app`` runs on, as the toolbars give it, or "this computer" for Roodini's own
    engine. Tolerant of test doubles."""
    settings = getattr(app, "settings", None)
    if getattr(settings, "remote_fibo", False) is not True:
        return THIS
    try:
        name = app.source_label()
    except Exception:  # noqa: BLE001 - a double without sources
        return "The computer"
    return name if isinstance(name, str) and name else "The computer"


def _upper(name: str) -> str:
    return name[:1].upper() + name[1:]


def _local(name: str) -> bool:
    return name == THIS


def _engine(name: str) -> str:
    """The subject of a sentence about the computer: "The AI engine on this computer" or its name."""
    return "The AI engine on this computer" if _local(name) else _upper(name)


def _sentences(text: str) -> list[str]:
    return [part for part in re.split(r"(?<=[.!?])\s+", text.strip()) if part]


def clean(text: str) -> str:
    """``text`` without the sentences that name GIMP's menus, files or buttons."""
    return " ".join(part for part in _sentences(text) if not any(word in part for word in GIMP_WORDS))


def _chain(err: BaseException):
    seen = set()
    while err is not None and id(err) not in seen:
        seen.add(id(err))
        yield err
        err = err.__cause__ or (None if err.__suppress_context__ else err.__context__)


def detail(err: BaseException) -> str:
    """The technical text for Details and a bug report: "Type: message" for the error and what it came from,
    without GIMP's sentences. Long engine logs are cut."""
    lines = []
    for item in _chain(err):
        text = "\n".join(clean(line) if any(word in line for word in GIMP_WORDS) else line
                         for line in str(item).strip().splitlines())
        text = text.strip()
        if len(text) > 900:
            text = text[:897].rstrip() + "..."
        lines.append(f"{type(item).__name__}: {text}" if text else type(item).__name__)
    return "\n".join(lines)


def _sentence(text: str) -> bool:
    """Shaped like one of the app's sentences: a capital first, an end mark last, one line."""
    return bool(text) and text[0].isupper() and text[-1] in ".!?" and "\n" not in text and len(text) <= 400


def _own(err: BaseException) -> bool:
    """Whether ``err`` was raised by the companion itself: its type is the companion's, or it is a plain
    RuntimeError or ValueError raised in one of its frames."""
    module = type(err).__module__ or ""
    if module.startswith("roodini_photocraft"):
        return True
    if type(err) not in (RuntimeError, ValueError):
        return False
    trace, last = err.__traceback__, None
    while trace is not None:
        last, trace = trace, trace.tb_next
    return last is not None and "roodini_photocraft" in last.tb_frame.f_code.co_filename.replace("\\", "/")


def _refused(err: BaseException) -> bool:
    try:
        from roodini.comfy_api import ComfyApiError

        from .wevisone import refused
    except Exception:  # noqa: BLE001
        return False
    return isinstance(err, ComfyApiError) and not getattr(err, "status", None) and refused(err)


def _not_answering(err: BaseException, low: str) -> bool:
    if low.startswith("photocraft"):
        return False  # PhotoCraft itself (tips.NOT_ANSWERING): a sentence of the companion's own
    if "is not answering" in low or "cannot connect to" in low or "not running at" in low:
        return isinstance(err, (BackendUnavailable, RuntimeError))
    if isinstance(err, BackendUnavailable) and ("refused" in low or "connection failed" in low):
        return True  # an upload or request the computer refused: nothing listens there
    return _refused(err)


def _minutes(text: str) -> str:
    found = re.search(r"after (\d+(?:\.\d+)?) ?s\b", text)
    if not found:
        return "a long time"
    minutes = max(1, round(float(found[1]) / 60))
    return f"{minutes} minute" + ("" if minutes == 1 else "s")


def _closed(text: str) -> str:
    found = re.search(r"'([^']+)'", text)
    return found[1] if found else ""


def _answering(name: str, app, tool: str) -> Told:
    """A computer that does not answer, in engine_link's words (the reconnect card's and the Computer bar's)."""
    link = engine_link.for_app(app) if app is not None else None
    if _local(name) and link is None:
        return Told(engine_link.OWN_SENTENCES[engine_link.NOT_ANSWERING], actions=("setup", "again"))
    if link is not None:
        text = link.sentence(engine_link.NOT_ANSWERING)
    else:
        text = engine_link.SENTENCES["comfyui-off"].format(name=_upper(name))
    if tool == "select":
        text += " Nothing was selected."
    return Told(text, actions=("computer", "again"))


# A computer that cannot run Select (wevisone.SelectModelMissing), by what it lacks and where it is.
SELECT_NO_MODEL = engine_link.OWN_NO_SELECT_MODEL  # the Computer bar's words for the same
SELECT_TOO_OLD = ("The AI engine on this computer is too old for Select: it needs ComfyUI {version} or newer. To "
                  "update it, close Roodini, run update_comfyui_stable.bat in the update folder of ComfyUI, then "
                  "start Roodini again. Or choose another computer for Select.")
SELECT_RENEW = ("The AI engine on this computer is too old for Select. Open Settings, Set up Roodini, "
                "Repair or remove, and click Repair the AI engine. Your parts stay.")
SELECT_TOO_OLD_THERE = ("{name} cannot run Select: its ComfyUI is too old. Update it there to version {version} or "
                        "newer, or choose another computer for Select.")
SELECT_NO_MODEL_THERE = ("{name} cannot run Select: its model for Select is missing. Add it on {name}, or choose "
                         "another computer for Select.")
SELECT_CANNOT = ("{name} cannot run Select: its ComfyUI is too old or Select's model is missing. Choose another "
                 "computer for Select.")


def _no_select(err: BaseException, name: str, app) -> tuple:
    """What a computer that cannot run Select says, and the button that helps: on Roodini's own engine, where to get
    the model or how to update the engine; on another computer, what to do there."""
    from roodini import engine_removal

    from .wevisone import ENGINE, FIRST_VERSION, MODEL_FILE

    need = getattr(err, "need", "")
    helper = getattr(app, "selection_helper", False) is True  # the local selection engine: managed by its installer
    if _local(name) and not helper:
        if need == MODEL_FILE:
            return SELECT_NO_MODEL, "models"
        if need == ENGINE:
            if engine_removal.ours(getattr(getattr(app, "settings", None), "comfy_dir", "") or ""):
                return SELECT_RENEW, "computer"
            return SELECT_TOO_OLD.format(version=FIRST_VERSION), "computer"
    who = "The local selection engine" if helper else _upper(name)
    if need == ENGINE:
        return SELECT_TOO_OLD_THERE.format(name=who, version=FIRST_VERSION), "computer"
    if need == MODEL_FILE:
        return SELECT_NO_MODEL_THERE.format(name=who), "computer"
    return SELECT_CANNOT.format(name=who), "computer"


def explain(err: BaseException, *, tool: str = "", app=None, committing: bool = False) -> Told:
    """A failed job in plain words. ``tool`` is the Canvas tool (generate, fill, select, remove, expand), ``app`` the
    job's App (its computer), ``committing``: the result was already being added to the picture."""
    from PIL import Image

    name = computer_name(app)
    local = _local(name)
    text = str(err).strip()
    low = text.lower()
    tech = detail(err)
    generate = tool == "generate"

    def told(sentence, *actions, level="fail"):
        return Told(sentence, tech, tuple(actions), level)

    if isinstance(err, Said):
        return Told(text, err.detail or "", err.actions)
    if isinstance(err, GenerationCancelled):
        return Told(CANCELLED, level="info")
    if STOPPED in low:
        if local:
            return told("The AI engine on this computer stopped during the job, so your picture was not changed.",
                        "log", "again")
        # The computer group's words (Service._job's engine_lost, the reconnect card).
        return told(f"{_upper(name)} stopped answering. Nothing was changed.", "computer", "again")
    if local and "is still being put in place" in low:
        return told(ENGINE_COMES)
    if local and ("was not found at" in low or "no comfyui folder" in low):
        return told("Roodini needs an AI engine on this computer. Set it up, or choose its folder, in Computer "
                    "settings.", "setup")
    if local and "is used by another program" in low:
        return told("Another program is using the AI engine's port on this computer. Close it, or choose another port "
                    "in Computer settings.", "setup")
    if local and "did not start at" in low:
        return told("The AI engine on this computer did not start. Try again. If it fails again, the log says why.",
                    "log", "again")
    if local and "is not running at" in low and engine_link.startable(app):
        return told(engine_link.OWN_OFF, "start", "again")
    if local and "is not running at" in low:
        return told("The AI engine on this computer is not running. Start ComfyUI, or let Roodini start it in "
                    "Computer settings.", "setup", "again")
    if "upload failed" in low and ("413" in low or "too large" in low):
        return told(f"This picture is too large to send to {name}. Select a smaller area, or make the picture "
                    "smaller.")
    if _not_answering(err, low):
        found = _answering(name, app, tool)
        return Told(found.text, tech, found.actions)
    if isinstance(err, OutOfMemory):
        if generate:
            return told(f"The graphics card on {name} ran out of memory. Make fewer pictures at once, or lower the "
                        "megapixels.", "again")
        return told(f"The graphics card on {name} ran out of memory. Try a smaller selection or fewer results.",
                    "again")
    if isinstance(err, GenerationTimeout):
        hint = "Try fewer pictures or fewer megapixels." if generate else "Try a smaller selection or fewer results."
        return told(f"{_engine(name)} gave no result after {_minutes(text)}, so the job was stopped. {hint}", "again")
    if isinstance(err, ModelMissing):
        return told(f"{_engine(name)} is missing a file this model needs. Choose another model, or add the file in "
                    "Manage models.", "models")
    if isinstance(err, UnsupportedGpu):
        return told(f"ComfyUI on {name} cannot use its graphics card. Details say which version it needs.")
    if isinstance(err, WorkflowRejected):
        if "without producing an image" in low:
            return told(f"{_engine(name)} finished without a result. Try again, or choose another model.", "again")
        return told(f"{_engine(name)} could not run this model. Choose another model, or try again.", "model", "again")
    if isinstance(err, Image.DecompressionBombError):
        return told("This picture is too large for Roodini to read.")
    try:
        from .bridge import BridgeError
        from .control import TOO_OLD, ControlError, unknown
    except Exception:  # noqa: BLE001
        BridgeError = ControlError = ()  # noqa: N806
    if BridgeError and isinstance(err, BridgeError) and "no longer open" in low:
        picture = _closed(text)
        return told(f"“{picture}” was closed while this ran, so nothing was added." if picture
                    else "The picture was closed while this ran, so nothing was added.")
    if ControlError and isinstance(err, ControlError) and (unknown(err) or text == TOO_OLD):
        return told(TOO_OLD)
    if ControlError and isinstance(err, ControlError):
        return told("PhotoCraft did not answer, so nothing was added. Try again.", "again")
    from .wevisone import NothingFound, SelectModelMissing

    if isinstance(err, SelectModelMissing):
        return told(*_no_select(err, name, app))
    if isinstance(err, NothingFound) and _sentence(text):
        return told(text, *(() if "box" in low else ("box",)), level="warn")
    if _own(err) and _sentence(text):
        return told(text)
    if isinstance(err, BackendError):
        plain = clean(text)  # the core's own sentence, without GIMP's menus
        if _sentence(plain):
            return told(plain)
    if committing:
        return told(COMMITTING)
    return told(SOMETHING, "log", "again")


def but_left(text: str, left: str) -> str:
    """``text``, what a job that stopped says, for an Expand that had already changed the canvas: without the words that
    nothing was changed, and with ``left``, what is left of it and how to go back (Service._take_back)."""
    for words in UNTOUCHED:
        text = text.replace(words, "")
    return f"{text} {left}"


def reason(err: BaseException, app=None) -> str:
    """The short clause for a note about one method or model that failed: "{Method} could not make a repair
    ({reason}), so …"."""
    name = computer_name(app)
    low = str(err).lower()
    if STOPPED in low:
        return f"{name} stopped during the job"
    if "upload failed" in low and ("413" in low or "too large" in low):
        return "the picture is too large to send"
    if _not_answering(err, low):
        return f"{name} is not answering"
    if isinstance(err, OutOfMemory):
        return "the graphics card ran out of memory"
    if isinstance(err, GenerationTimeout):
        return "it took too long"
    if isinstance(err, ModelMissing):
        return "a file it needs is missing"
    if isinstance(err, WorkflowRejected):
        return "it gave no result" if "without producing an image" in low else f"it could not run on {name}"
    return "something went wrong"


def refusal(err: BaseException, app=None) -> str:
    """A run refused before it started (``Service.start``, a card's own check): its own sentence as written, as
    the service words every refusal; anything else, such as the shared core's text, as ``explain`` words it."""
    text = str(err).strip()
    if not isinstance(err, BackendError) and _sentence(text) and not any(word in text for word in GIMP_WORDS):
        return text
    return explain(err, app=app).text


# What a cloud provider's failure means (cloud_http.CloudError's texts hold no reply, key or link).
_CLOUD = (
    ("http 401", "{p} did not accept your key. Replace it in Cloud services.", ("cloud",)),
    ("http 402", "Your {p} account needs credit.", ("cloud",)),
    ("http 403", "{p} refused this request. The key may not have access, or the account may need credit.", ("cloud",)),
    ("http 429", "{p} is limiting requests, or the account's credit or quota is used up. Wait a minute, or check "
                 "your account.", ()),
    ("http 400", "{p} refused this request, often because of the words or the picture.", ()),
    ("http 422", "{p} refused this request, often because of the words or the picture.", ()),
    ("http 5", "{p} had a problem of its own. Try again later.", ()),
    ("connection failed", "Could not reach {p}. Check the internet connection.", ()),
    ("connection ended", "Could not reach {p}. Check the internet connection.", ()),
    ("timed out", "{p} gave no result in time.", ()),
)
# Runware names its errors (cloud_http.RUNWARE_CODES); these come before the HTTP statuses above.
_CODES = (
    ("(invalidapikey)", "{p} did not accept your key. Replace it in Cloud services.", ("cloud",)),
    ("(insufficientcredits)", "Your {p} account needs credit.", ("cloud",)),
    ("(rejectedcontent)", "{p} refused the words or the picture. Change the prompt or the selection and try again.",
     ()),
    ("(rejectedrequest)", "{p} refused this request. Change the prompt or the selection and try again.", ()),
    ("(serviceoverloaded)", "{p} is too busy right now. Try again in a minute.", ()),
    ("(inferenceratelimitexceeded)", "{p} is limiting how many pictures this account asks for. Wait a minute and "
                                     "try again.", ()),
    ("(failedgeneration)", "{p} could not make the picture this time. Try again; it does not charge for failed "
                           "pictures.", ()),
    ("(unavailableprovider)", "{p} could not make the picture this time. Try again; it does not charge for failed "
                              "pictures.", ()),
    ("(timedouttask)", "{p} could not make the picture this time. Try again; it does not charge for failed "
                       "pictures.", ()),
    ("as sensitive", "{p} refused the prompt as sensitive. Change the words and try again.", ()),
)
# Where one provider's status means something else than the general line says.
_PROVIDER = {
    "Runware": (("http 403", "{p} did not let this key make pictures. Make a key that may run image tasks and "
                             "replace it in Cloud services.", ("cloud",)),),
    # Banana API's front end (Cloudflare) answers 403 before the key is read, e.g. through a VPN or from some
    # networks (live check 2026-12-20); a key it does not accept comes back as 401.
    "Banana API": (("http 400", "{p} could not take this request. Try other words or another size.", ()),
                   ("http 403", "{p} refused the connection before it read your key. This can happen through a VPN "
                                "or on some networks: turn the VPN off or try another network.", ())),
}
NO_OTHER = "No other model was run."


def cloud(provider: str, model: str, why: str = "") -> Said:
    """A hand-picked cloud model failed. ``why``: the CloudError text, or only the error's type name."""
    low = why.lower().replace("returned code ", "returned http ")  # Banana API's code in a reply, as a status
    rows = (*_PROVIDER.get(provider, ()), *_CODES, *_CLOUD)
    found = next(((words, actions) for sign, words, actions in rows if sign in low), None)
    if found is not None:
        text, actions = found[0].format(p=provider), found[1]
    elif why.startswith("Provider said: "):  # a short, plain message of the reply's own (cloud_banana.said)
        message = why[len("Provider said: "):]
        text = f'{provider} answered: "{message}"' + ("" if message.endswith((".", "!", "?")) else ".")
        actions = ("cloud",)
    else:
        text, actions = f"{provider} could not return a usable picture with {model}.", ()
    return Said(f"{text} {NO_OTHER}", detail=" · ".join(part for part in (provider, model, why) if part),
                actions=actions)


# Progress lines --------------------------------------------------------------------------------------------------

_STAGE = re.compile(r"^(Repair|Edit|Result|Part|Picture) (\d+)/(\d+): ", re.IGNORECASE)
_STEP = re.compile(r"step \d+/\d+", re.IGNORECASE)
_SECONDS = re.compile(r"(\d+) s\b")


def _lower_first(text: str) -> str:
    return text[:1].lower() + text[1:] if text[:2] != text[:2].upper() else text


def progress_line(raw: object, *, index: int = 0, count: int = 1, word: str = "", computer: str = THIS,
                  local: bool | None = None, batch: int = 1, drawn: bool = False,
                  generate: bool = False) -> tuple[str, str]:
    """An engine's progress text as a plain line: (phase, text). ``index`` and ``count``: which of several results
    (``word`` "Part" for the parts of one result); ``batch``: pictures Generate draws at once; ``drawn``: drawing
    has begun, so a node running now is finishing, not loading."""
    text = " ".join(str(raw or "").split())
    local = _local(computer) if local is None else local
    found = _STAGE.match(text)
    if found:
        text = text[found.end():]
        if count <= 1:
            index, count = int(found[2]) - 1, int(found[3])
    text = text.replace("...", "…").replace(" with WeVisOne-VL", "")
    low = text.lower()
    part = word.lower() == "part"
    if low.startswith("running node"):
        phase, line = ("finishing", "Finishing…") if drawn else ("loading", "Getting ready…")
    elif _STEP.search(text) or low.startswith(("generating", "sampling")):
        phase = "drawing"
        if count > 1:
            line = f"Drawing {'part' if part else 'result'} {index + 1} of {count}…"
        elif batch > 1:
            line = f"Drawing {batch} pictures…"
        else:
            line = "Drawing the picture…" if generate else "Drawing the result…"
        return phase, line
    elif "earlier jobs" in low or "other work" in low or "queue" in low:
        phase, line = "waiting", f"Waiting for other work on {computer} to finish…"
    elif low.startswith("waiting for the ai") or low.startswith("waiting for the backend"):
        phase, line = "waiting", ("Waiting for the AI engine…" if local else f"Waiting for {computer}…")
    elif low.startswith("uploading"):
        phase, line = "sending", ("Preparing…" if local else f"Sending the picture to {computer}…")
    elif low.startswith("submitting"):
        phase, line = "preparing", "Preparing…"
    elif low.startswith("downloading"):
        # On this computer nothing goes over a network, and the word made somebody look for one.
        phase, line = ("finishing", "Finishing…") if local else ("receiving", "Receiving the result…")
    elif low.startswith(("freeing", "unloading")):
        phase, line = "freeing", f"Freeing memory on {computer}…"
    elif low.startswith(("starting the ai backend", "starting the ai engine")):
        seconds = _SECONDS.search(text)
        phase = "starting"
        line = "Starting the AI engine on this computer…" + (f" {seconds[1]} s" if seconds else "")
    else:
        phase, line = "other", text or "Working…"
    if count > 1:
        line = f"{'Part' if part else 'Result'} {index + 1} of {count}: {_lower_first(line)}"
    return phase, line
