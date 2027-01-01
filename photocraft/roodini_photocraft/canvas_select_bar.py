# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The slim bar of the new Select: Pick, the four modes and the words in one row; under them one line that always says
what happened, or what to do next, with the buttons that go with it.

``say`` decides what the line says, from what the queue of picks (``pick_queue.PickQueue``) and Pick on the picture
(``canvas_live.LivePick``) tell. ``look`` keeps what has to be remembered from one look at PhotoCraft to the next
(``Seen``). ``line`` is for the other tools: what Quick Mask, a run that waits behind the picks, and a Make exact asked
for there have to say on theirs (``Workspace.told_here``)."""

from __future__ import annotations

import re
import time
from types import SimpleNamespace
from typing import NamedTuple

from . import (
    canvas_actions,
    canvas_bar,
    canvas_cloud,
    canvas_results,
    canvas_say,
    canvas_select,
    canvas_start,
    cut_out,
    engine_link,
    exact,
    marked,
    meant,
    outcome,
    part_wait,
    plain_background,
    point_at,
    quick_mask,
    sides,
    ui,
    whats_next,
)
from . import canvas_widgets as cw
from .bridge import NO_LAYERS, _colour_mode
from .canvas_strip import COMPACT_REMOVE, SIZES
from .canvas_tools import _wrap_label
from .howto import hint
from .live_rules import IDLE, tool_words
from .pick_queue import Pick, only_picks
from .scale import px
from .selection_advice import picture_key
from .selection_description import surroundings
from .tips import NO_SELECTION
from .wevisone import DEEPEST

# Design pixels. As wide as the row of tools above it, and as the small Remove bar under a window of 800.
WIDTH, SMALL = SIZES["operations"][0], COMPACT_REMOVE[0]
EDGE, BORDER = 10, 1  # inside a card (its border: screen pixels)
ROWS = 2  # of text the line has room for, always, so the bar never changes its height
MODES = (("replace", "canvas-mode-new"), ("add", "canvas-mode-add"), ("subtract", "canvas-mode-less"),
         ("intersect", "canvas-mode-overlap"))
for _name, _path in {"new": "M5.5 5.5H18.5V18.5H5.5Z", "add": "M12 5V19 M5 12H19", "less": "M5 12H19",
                     "overlap": "M6.5 6.5L17.5 17.5 M17.5 6.5L6.5 17.5"}.items():
    ui.ICONS.setdefault("canvas-mode-" + _name, [("path", _path)])
EXAMPLES = ("or type it, such as: the red cup", "or type it: the red cup", "or type it: a cup", "or type it")

# What the line says ---------------------------------------------------------------------------------------------------

READY = "Click an object, or drag a box around it. Esc gives the picture back to PhotoCraft."
KEYS = "Shift adds, Alt takes away, both together keep the overlap."
LOOKING = "Looking at the picture. You can click already."
UNLIT = "Nothing lights up here, but a click looks closer. That takes a few seconds."
PARTING = "Looking for the parts. Those that are found light up already."
DARK = "Nothing lights up until the AI engine runs. The first click starts it."
OFF = "The picture is PhotoCraft's again. Press Pick to go on."
NEVER = "Press Pick, then click an object in the picture."
TOOL = "PhotoCraft's {tool} is on. Press Pick to pick objects again."
PAINTING = "Paint on the picture to add, hold Alt to take away. [ and ] change the brush's size."
FULL = "Three picks are waiting. Click again when one is done."
AWAY = "{name} is not answering. Esc stops waiting."  # the computer went away during a pick
FINDING, FINDING_WORDS, ADDING = "Finding it…", "Looking for “{words}”…", "Adding it…"
WAITS, WAIT = "1 more waits.", "{n} more wait."
# After a while the line counts, so that nobody thinks the click was lost; the first one also loads the model.
SLOW = 8.0  # seconds
# Said at once, on a row of its own: somebody had drawn a box round a date and waited two minutes, "What is there to find?".
FIRST = "The first time takes one to two minutes, because the AI is being loaded. After that it takes seconds."
AGAIN = "The AI is being loaded again."  # another job had taken its place in the computer's memory
BOX_NOW = "Need no exact outline? “Take the whole box” does not wait for it."
INSTEAD = "You need not wait: press “Paint” and paint over it yourself."
AT_ONCE = 1.0  # seconds: a model that is there already has answered by then
QUEUE, LOADING = "queue", "loading"  # what a pick waits for (``waits_for``)
# What a job says while others are first (comfy_api, outcome.progress_line), and once the engine is at it.
QUEUED = re.compile(r"^(?:(\d+ jobs? ahead) of yours|Waiting for (?:other work|your cancelled run)\b)")
PREPARES, AT_WORK = "Getting ready…", frozenset({"Getting ready…", "Drawing the result…"})
SURE = 10.0  # seconds: by then a job on a shared computer has said whether others are first
# The computer's box meanwhile, in place of "ready": its word and its sentence.
GETTING_READY = "getting ready…", "The AI is being loaded. The first time that takes one to two minutes."
LOADED_AGAIN = "getting ready…", "The AI is being loaded."  # another job had taken its place in the computer's memory
STILL_LOADING = "getting ready…", "The AI is being loaded. That takes longer than usual."
BUSY, BUSY_SENTENCE = "busy…", "{name} does other work first. Yours begins by itself after it."
WORKING = "slow now…"  # while a pick takes longer than usual: "ready" beside it was not to be believed
THE_BOX = "Take the box"  # what that button says on a small bar
BOX_WAITS = 3.0  # seconds after which the box itself is offered while something is still looked for in it
TOO_LONG = 120.0  # seconds after which "one to two minutes" is not true any more
# A pick that has taken so many times as long as the last ones did, and at least so many seconds, takes longer than usual: "Finding it…
# 1 min 24 s" stood beside "ready", and nothing said that this was not right.
TIMES, AT_LEAST = 6, 20.0
LONGER = "It takes longer than usual."
DONE = {"replace": "", "add": "Added. ", "subtract": "Taken away. ", "intersect": "Kept the overlap. "}
EMPTY = "Nothing is left selected."
REACHES = "Selected the whole object. It reaches outside your selection."
ATTACHED, NAMED = "It has more attached to it.", "Attached to it: {name}."
LARGE = "For a part, move the slider right."
# What became of a pick that asked no model (cut_out), and what is said while it goes on. "white" gives way to the color that was asked
# for in Edit.
TURNED_BACK = "The thing itself is selected now."  # turned around where the background was selected
MADE = {"rest": "Everything else is selected now.",
        "cut": "Cut out, on a layer of its own. The rest is hidden, nothing is lost.",
        "white": "Cut out, on white. The rest is hidden, nothing is lost.",
        "bare": "The background is gone. It is only hidden, nothing is lost.",
        "blank": "The background is white now. The old one is hidden, not lost.",
        "shadow": "A soft shadow lies under it, on a layer of its own."}
# The same where a thing was selected, or nobody knows what (sides.background).
TAKEN = {"bare": "What was selected is gone. It is only hidden, nothing is lost.",
         "blank": "What was selected is white now. It is hidden, not lost."}
AROUND = "Everything but {thing} is selected. Alt-click what should stay too."  # after "the background"
AROUND_OFF = "Everything but {thing} is selected. Press Pick, then Alt-click what should stay too."  # while Pick is off
ONE = "Only this one, not both."  # it has taken the place of what was picked before: the button Both stands beside it
BOXED = "Press Remove, or write in Edit what should be there."  # after a box that is selected as it was drawn
MAKING = {"rest": "Turning it around…", "rect": "Selecting the box…",
          **dict.fromkeys(("cut", "white", "bare", "blank"), "Cutting it out…"), "shadow": "Drawing the shadow…"}
NOW_THE_PART = "Now click the part you want."  # the slider was moved after that pick
STILL_PARTING = "Looking for the parts…"  # after what a pick did there is no room for PARTING
NO_PART = "No part there. Drag a box around it."
MISSED = {"click": "Nothing found there. Drag a box around it, or type what it is.",
          "box": "Not found. Type what it is, or lasso it and press Make exact.",
          "describe": "“{words}” was not found. Try other words, or click it.",
          "around": "It is not clear what stands in front. Click it, then choose What now?, everything else.",
          "exact": exact.NOTHING_INSIDE}
# The same on the older card, where a thing is clicked in the small preview. That is open beside it then (point_at.follow).
MISSED_THERE = {"describe": "“{words}” was not found. Try other words.",
                "around": "It is not clear what stands in front. Click the thing in the preview, then press What now? here."}
NOT_CLEAR = "It is not clear what stands in front. Press Point at it and click the thing. Then press {button}."
NO_SUCH = "“{thing}” was not found. Press Point at it and click the thing. Then press {button}."
NOT_THERE = "Nothing found there. Paint over all of it instead."  # after Take the whole thing on the Remove bar
UNDONE, STOPPED = "The last pick is taken back.", "Stopped."
EXACT_ALREADY = "This is the exact object already."
# On the line of the tool whose run was pressed while picks run (Workspace._after_picks).
REMOVES, STARTS = "Removes it as soon as it is selected.", "Starts as soon as the object is selected."
NOT_STARTED = "The object was not found, so the run did not start. Open Select and pick it again."
# What a job says that tells no more than the line's own words.
# The last two are said of every question to the engine, and a pick asks several.
PLAIN = frozenset({"", "Starting...", "Starting…", "Working…", "Finding the object…", exact.LOOKING,
                   "Drawing the result…", "Done"})
WORDS = 36  # letters of the artist's own words the line repeats

REFUSED = 3.0  # seconds a refusal stands there
OWN = 2.0  # seconds after which the line says what the job itself says
LATE = 1.5  # seconds PhotoCraft's new selection may take to show in the watcher's look
REFUSALS = ("refused", "full")
CANCEL = "Cancel"  # on the older card, which has no Pick that gives Esc to Roodini: an action, and its own words
BRUSH_TOOL = "SelectionBrush"
PAUSED = "Pick is paused: a menu or panel may still be open. Click the picture to go on."
TRANSFORMING = "Finish or cancel the transform or the crop in PhotoCraft. Then Pick goes on."


COUNTS = re.compile(r"\d+ s$")


class Say(NamedTuple):
    """What the line says now. ``tone``: "" for what to do, "done" for what went well, "warn" (amber) for what did not.
    ``buttons``: keys of outcome.ACTIONS, "undo", "beside", "parts", "rect", "cancel" and "unmask", in their order."""

    text: str = ""
    tone: str = ""
    buttons: tuple[str, ...] = ()


class Seen:
    """What the line remembers of a workspace from one look to the next (``look``)."""

    def __init__(self):
        self.told = None  # pick_queue.Told: what became of the last pick (a refusal is none)
        self.key = ""  # the document key it goes with: the picture as the pick left it, or as it was then
        self.before = ""  # the document key right before that
        self.now = ""  # the document key at the last look
        self.done = None  # selection.Outcome of the last pick that went in, for its Undo
        self.undoing = 0.0  # when Undo was pressed, until PhotoCraft shows it
        self.pressed = None  # (the picture as it was then, that moment): the second click of a double click is no second Undo
        self.stood = None  # (its History, what is selected in it, its tab) at the last look
        self.holder = None  # who has the picture: Pick, one of PhotoCraft's tools or its brush (``_holder``)
        self.since = float("-inf")  # when that changed last: Pick went off, on again, a tool was chosen
        self.lacks = ""  # what Select still lacks here: its own line stands under this one (canvas_start.select_offer)
        self.found = ""  # the words of the last search, once they found something
        # What stands on a tool's own line (Workspace.told) because of a pick: why it failed, with the buttons that
        # help; and that the run behind it did not start. After a refusal its reason stands there for a moment instead:
        # (the tool, the Told).
        self.left, self.unstarted, self.dropped = None, None, None
        # On the line of another tool (``line``): the pick or Told whose sentence the artist closed, and whether they
        # closed the one about Quick Mask, which then waits until that was off once.
        self.closed, self.unmasked = None, False
        # Edit's "Point at it" (point_at): (the picture, what was selected, the last Told) as it began, else None.
        self.pointing = None
        self.taken = None  # what that has taken, for Edit's line (point_at.Taken), until the selection is another one
        self.went = None  # the line (Workspace.told) of the results that went for it, with Bring back (point_at.instead)
        self.taken_before = None  # and "Something else" was pressed for: where that lies (point_at.named)


def seen(ws) -> Seen:
    found = getattr(ws, "_select_seen", None)
    if found is None:
        found = ws._select_seen = Seen()
    return found


def blocked(ws, pc) -> str:
    """Why nothing can be selected now (``cw.blocked``), or "". Neither a pick, a Grow nor a look at a computer stands
    in the way: the next pick waits its turn behind them."""
    service = ws.bar.service
    if service.busy() and (only_picks(ws) or getattr(ws, "growing", False) or engine_link.connecting(service)):
        service = SimpleNamespace(busy=lambda: False, layers=service.layers)
    return cw.blocked(service, pc)


def transforming(ws, pc) -> bool:
    """Whether something is being transformed or cropped in PhotoCraft: whatever Roodini did there now would end it. A picture that
    takes no layers looks unfinished all the time (menu.unfinished_of)."""
    tool = getattr(getattr(ws.bar.service, "lent", None), "transforming", "")
    return (isinstance(tool, str) and bool(tool)) or (
        pc.get("unfinished") is True and _colour_mode(pc.get("document")) not in NO_LAYERS)


def why_not_exact(ws, pc) -> str:
    """Why Make exact is off now, on this bar, the Select card and the Remove bar, or ""."""
    return (blocked(ws, pc) or quick_mask.reason(pc) or ("" if pc.get("selection") else canvas_select.NO_ROUGH)
            or (EXACT_ALREADY if ws.picks.exact_now(pc) is True else ""))


def exacting(ws, tool="remove") -> bool:
    """Whether a Make exact asked for on the bar of ``tool`` runs or waits: its button is lit meanwhile."""
    picks = getattr(ws, "picks", None)
    return any(pick is not None and pick.action == "exact" and pick.tool == tool
               for pick in (getattr(picks, "running", None), *(getattr(picks, "waiting", None) or ())))


def _asked(ws, pc, mode, words) -> bool:
    """Whether the last pick in line is this very search already: Enter is held down, or pressed twice."""
    last = ws.picks.waiting[-1] if ws.picks.waiting else ws.picks.running
    return (last is not None and (last.action, last.operation, last.words) == ("describe", mode, words)
            and last.picture in ((), picture_key(pc)))


def _painting(ws, pc):
    """Whether PhotoCraft's Selection Brush is on because Paint was pressed here."""
    use = getattr(getattr(ws.bar.service, "lent", None), "use", "")
    return use in canvas_actions.BRUSHES and pc.get("tool") in (None, BRUSH_TOOL)


def _holder(ws, pc):
    live = getattr(ws, "live", None)
    if _painting(ws, pc):
        return "brush"
    if live is not None and live.on:
        return "pick"
    why, tool = getattr(live, "why", "never"), pc.get("tool")
    # The tool they have now, not the one that ended Pick: they may have chosen another one since.
    return tool_words(tool) if why not in ("", "never") and isinstance(tool, str) and tool != IDLE else why


def look(ws, pc, now) -> Seen:
    """Note what changed since the last look, at every ``Workspace.sync``."""
    memory, picks, key = seen(ws), ws.picks, pc.get("documentKey") or ""
    _only_eyes(pc, memory, picks, key)
    holder = _holder(ws, pc)
    if holder != memory.holder:
        if memory.holder is not None:
            memory.since = now
        memory.holder = holder
    if memory.undoing:
        if _news(memory, picks.told) and picks.told.kind == "done":
            memory.undoing = 0.0  # the pick made right after it is in already: that is said
        elif memory.done is None or (key and key != memory.done.key):
            memory.undoing, memory.done = 0.0, None
            picks.undo_done()  # PhotoCraft shows it
        elif now - memory.undoing > LATE:
            memory.undoing = 0.0  # it did not go: a notice has said why
    told = picks.told
    news = _news(memory, told)
    if news:
        memory.told, memory.before, memory.key = told, memory.now, key
        if told.outcome is not None:
            memory.done, memory.key = told.outcome, told.outcome.key
        if told.pick is not None and told.pick.action == "describe":
            memory.found = told.pick.words if told.kind == "done" else ""
    memory.now = key
    if not quick_mask.on(pc):
        memory.unmasked = False
    _follow_failure(ws, memory, told if news else None)
    _follow_run(ws, memory, told)
    point_at.follow(ws, memory, pc)
    meant.look(ws, pc)
    return memory


def _only_eyes(pc, memory, picks, key):
    """A look at the original (look_back) switches layers off and on: the document has another key then, and nothing was done to the
    picture. What is known of the last pick goes on from the new key, so its Undo stays."""
    doc = pc.get("document") or {}
    stands = tuple(pc.get("history") or ()), tuple(pc.get("selection") or ()), doc.get("name"), doc.get("index"), doc.get("width"), doc.get("height")
    if stands[0] and stands == memory.stood and key and key != memory.now:
        for outcome in {id(one): one for one in (memory.done, getattr(picks, "_last", None)) if one is not None}.values():
            if outcome.key and outcome.key == memory.now:
                outcome.key = key
        memory.key = key if memory.key == memory.now else memory.key
    memory.stood = stands


def _news(memory, told):
    """Whether ``told`` is new, and more than a refusal."""
    return told is not None and told.kind not in REFUSALS and told is not memory.told


def _follow_failure(ws, memory, news):
    """Why a pick failed stands on its tool's own line, with the buttons that help (PickQueue). It goes with the next
    pick, as it goes with a run. ``news``: what became of a pick just now, or None."""
    left = getattr(ws, "told", None)
    if news is not None or ws.picks.busy:
        if left is not None and left is memory.left:
            left = ws.told = None
        memory.left = None
    if news is None or news.kind != "failed" or (left or {}).get("text") != news.text:
        return
    if ws.picks.busy:
        ws.told = None  # the next in line runs already
        return
    memory.left = left


def background(ws, pc) -> bool | None:
    """Whether what is selected is the picture around something, not a thing: as the pick says that made it, else as
    ``sides`` does. None: nobody knows."""
    found = around(ws, pc)
    return sides.background(getattr(ws.bar.service, "bridge", None), pc) if found is None else bool(found)


def around(ws, pc) -> str | None:
    """What the picks have left out of what is selected, "the dog" after "everything except the dog"; "" where a thing is
    selected, None where no pick tells."""
    done = seen(ws).done
    if done is not None and done.key and done.key == pc.get("documentKey") and done.around is not None:
        return done.around
    return sides.around(getattr(ws.bar.service, "bridge", None), pc)


def searched(ws, pc) -> str:
    """The words that found what is selected now, "" where it was clicked or nobody knows."""
    done = seen(ws).done
    return done.words if done is not None and done.key and done.key == pc.get("documentKey") else ""


def not_found(ws, pc, words) -> str:
    """Why the plain background that ``words`` ask for in Edit was not made: the thing in front was not found, as long as nothing has
    changed since. "" where there is nothing to say."""
    memory = seen(ws)
    told, after = memory.told, getattr(getattr(memory.told, "pick", None), "after", None)
    if after is None or told.kind != "nothing" or ws.picks.busy or after.wish != words or memory.key != (pc.get("documentKey") or "") or picture_key(pc) != told.pick.picture:
        return ""
    wish = plain_background.wish(words)
    thing, button = (wish.thing, plain_background.button(wish)) if wish else ("", "the button here again")
    return (NO_SUCH if thing else NOT_CLEAR).format(thing=thing, button=button)


def take_back(ws) -> None:
    """Undo on a line: the last pick is taken back. Many people double-click everything: until PhotoCraft shows the first Undo, a
    second one would take back what was done before it, a result that was kept."""
    memory, pc, now = seen(ws), ws.bar.watcher.snapshot(), time.monotonic()
    stands = pc.get("documentKey"), tuple(pc.get("history") or ())
    if memory.pressed is not None and memory.pressed[0] == stands and now - memory.pressed[1] < LATE:
        return
    memory.undoing, memory.pressed = now, (stands, now)
    ws._editor("undo", pc.get("documentKey"))


def soft_shadow(ws, words="") -> None:
    """Soft shadow was pressed: under the thing that was cut out onto a plain color (``cut_out``). ``words``: what was written for it."""
    ws.picks.add(Pick("shadow", tool=ws.mode, wish=words))
    ws.sync()


def try_again(ws) -> bool:
    """Try again, on the line a pick that failed has left: the same pick once more. False when the line is not one's."""
    memory = seen(ws)
    if memory.left is None or ws.told is not memory.left:
        return False
    ws.picks.add(memory.told.pick)
    ws.sync()
    return True


def _follow_run(ws, memory, told):
    """A run that waited behind the picks and is gone without having started: the tool's line says why, unless the
    artist ended it (Esc, a newer run, a hidden Roodini). It says so until Select is opened, as it asks for. A refusal,
    such as another picture in front, is no miss: its own words stand there as briefly as on Select's bar (``line``)."""
    if memory.unstarted is not None and ws.mode == "select":
        if ws.told is memory.unstarted:
            ws.told = None
        memory.unstarted = None
    tool, at = getattr(ws, "_behind", None) or ("", 0.0)
    if not tool or ws.picks.next == tool:
        return
    ws._behind = None
    if told is None or told.at < at:
        return
    if told.kind == "refused":
        memory.dropped = tool, told
        if (ws.told or {}).get("text") == NOT_STARTED:
            ws.told = None
    elif told.kind in ("nothing", "failed"):
        memory.unstarted = ws.told = canvas_say.told(NOT_STARTED, level="warn", tool=tool)


# The line -------------------------------------------------------------------------------------------------------------


def _short(words):
    words = " ".join(words.split())
    return words if len(words) <= WORDS else words[:WORDS].rstrip() + "…"


def _time(seconds) -> str:
    """"24 s", "2 min 56 s"."""
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes} min {rest} s" if minutes else f"{rest} s"


def _job_says(ws) -> str | None:
    """What the job of the pick that runs says now; None before it has begun."""
    state = ws.bar.service.state.snapshot()
    return state["text"] if state.get("state") == "running" and ws.picks.mine(state) is True else None


def _running(ws, pick, now) -> str:
    """What is looked for, and after a while what the job itself says: that the engine starts, that others wait."""
    picks = ws.picks
    if pick.action in cut_out.ACTIONS and picks.running is pick and transforming(ws, ws.bar.watcher.snapshot()):
        return TRANSFORMING  # it waits for that (Service.pick)
    text = {"describe": FINDING_WORDS.format(words=_short(pick.words)), "exact": exact.LOOKING,
            "parts": ADDING, **MAKING}.get(pick.action, FINDING)
    if picks.running is pick and now - picks.since >= OWN:
        said, waited, quiet = _job_says(ws), now - picks.since, None
        if said is not None:
            quiet = canvas_results._quiet_computer(ws.bar.service)
            text = AWAY.format(name=quiet.label) if quiet else text if said in PLAIN else said
        if waited >= SLOW and not quiet and pick.action not in cut_out.ACTIONS:
            # A job that starts the engine counts by itself.
            text = text if COUNTS.search(text) else f"{text.rstrip(' .…')}… {_time(waited)}"
            why = LONGER if waited >= _patience(ws, now) else ""
            why = "" if _box_looked_in(ws, now) else why  # two buttons beside it: there is no room for more
            text = f"{text}. {why}" if why else text
    more = len(picks.waiting) - (picks.running is None)
    text += "." if more >= 1 and text[-1].isalnum() else ""  # after a figure
    return text if more < 1 else f"{text} {WAITS if more == 1 else WAIT.format(n=more)}"


def _first(ws) -> bool:
    """Whether the model has answered nothing yet since Roodini started, neither a pick nor the light."""
    return getattr(ws.picks, "worked", True) is False and getattr(getattr(ws, "live", None), "things", None) is None


def waits_for(ws, now, said=None) -> str:
    """What keeps the pick that runs, as its job tells it: QUEUE, other jobs on the computer it is made on; LOADING, the model, which
    the first pick waits for in any case; or "", neither, or nobody knows yet. ``said``: what the job says, where that is known."""
    picks = getattr(ws, "picks", None)
    pick = getattr(picks, "running", None)
    if pick is None or pick.lit is not None or pick.action in cut_out.ACTIONS or now - picks.since < AT_ONCE:
        return ""
    said = _job_says(ws) or "" if said is None else said
    if QUEUED.match(said):
        return QUEUE
    if said == PREPARES:
        return LOADING
    if not _first(ws):
        return ""
    if said not in AT_WORK and now - picks.since < SURE and outcome.computer_name(ws.bar.service.app_for("select")) != outcome.THIS:
        return ""  # it says after some seconds that others are first, and the model would have been the wrong reason
    return LOADING


def first_words(ws, now) -> str:
    """What stands under the line while the model is loaded, or while a pick takes too long for any reason: what they can do
    instead of waiting; or ""."""
    box, late = _box_looked_in(ws, now), too_long(ws, now)
    if not late and waits_for(ws, now) != LOADING:
        return ""
    if late and not box:
        return INSTEAD  # the line itself says that it takes long
    why = LONGER if late else FIRST if _first(ws) else AGAIN
    return f"{why} {BOX_NOW.replace(outcome.ACTIONS['rect'], THE_BOX) if _small(ws) else BOX_NOW}" if box else why


def _patience(ws, now) -> float:
    """Seconds after which the pick that runs takes longer than usual: by the last ones, while neither the model is loaded nor others
    are first."""
    took = getattr(ws.picks, "took", ())
    if not isinstance(took, tuple) or not took or _first(ws) or waits_for(ws, now):
        return TOO_LONG
    return min(TOO_LONG, max(AT_LEAST, TIMES * max(took)))


def too_long(ws, now) -> bool:
    """Whether the pick that runs asks a model and has done so for longer than anybody was told."""
    picks = getattr(ws, "picks", None)
    pick = getattr(picks, "running", None)
    return pick is not None and pick.lit is None and pick.action not in cut_out.ACTIONS and now - picks.since >= _patience(ws, now)


def _small(ws) -> bool:
    """Whether this bar is the small one."""
    return ws.width < px(800)


def not_ready(ws, name, now) -> tuple[str, str] | None:
    """(the word, the sentence) for the box of the computer ``name`` in place of "ready" while a pick waits there, or None."""
    said = _job_says(ws) or ""  # once: its turn can come between two looks
    why = waits_for(ws, now, said)
    if why == QUEUE:
        return QUEUED.match(said)[1] or BUSY, BUSY_SENTENCE.format(name=name)
    if not why:
        return (WORKING, f"{name}: {LONGER[:1].lower()}{LONGER[1:]}") if too_long(ws, now) else None
    return STILL_LOADING if now - ws.picks.since >= TOO_LONG else GETTING_READY if _first(ws) else LOADED_AGAIN


def _done(ws, pc, found, parts) -> Say:
    """What a pick that went in has made of the selection, or of the picture."""
    if found.action in MADE and not found.empty:
        if found.around == "" and found.action == "rest":
            return Say(TURNED_BACK, "done")
        return Say(cut_words(found, getattr(getattr(seen(ws).told, "pick", None), "colour", ())), "done")
    if found.around and found.operation == "replace" and not found.empty:
        on = getattr(getattr(ws, "live", None), "on", True)
        return Say((AROUND if on else AROUND_OFF).format(thing=_short(found.around)), "done")
    if found.empty:
        return Say(EMPTY, "done")
    if found.named:
        return Say(point_at.selected(found), "done")
    if found.action == "exact":
        text = REACHES if found.reaches else _selected(ws, pc)
    elif found.operation in DONE and not _measured(ws, pc):
        text = DONE[found.operation].strip() or _selected(ws, pc)
    else:
        text = DONE.get(found.operation, "") + _selected(ws, pc)
    if found.action == "rect":
        return Say(f"{text} {BOXED}", "done")
    if let_go(ws, pc) is not None:
        return Say(f"{text} {ONE}", "done", ("beside",))
    if parts:
        name = getattr(parts, "name", "")
        return Say(f"{text} {NAMED.format(name=_short(name)) if name else ATTACHED}", "done", ("parts",))
    return Say(f"{text} {more}" if (more := _deeper(ws, found)) else text, "done")


def cut_words(found, colour=()) -> str:
    """What a pick that asked no model has made of the picture. ``colour``: (the color, its name) it was to put under it."""
    text = MADE[found.action] if found.around else TAKEN.get(found.action, MADE[found.action])
    return text.replace("white", (colour or cut_out.PLAIN)[1])


def let_go(ws, pc):
    """What the last pick has taken the place of, where that was another thing and picked as well (marked), else None. Who
    clicks one photo after the other on a phone has all of them marked, and expects the same here."""
    told = seen(ws).told
    found, pick = (told.outcome, told.pick) if told is not None else (None, None)
    if (found is None or pick is None or pick.action not in ("click", "box", "describe") or pick.operation != "replace"
            or found.empty or found.around or not found.key or found.key != pc.get("documentKey")):
        return None
    return marked.let_go(getattr(ws.bar.service, "bridge", None), pc)


def _deeper(ws, found) -> str:
    """What comes next for somebody who wanted a part of what was picked, or ""."""
    pick, live = seen(ws).told.pick, getattr(ws, "live", None)
    if pick is None or pick.action != "click" or live is None:
        return ""
    if live.depth > pick.depth and not found.part:
        return STILL_PARTING if live.parting else NOW_THE_PART
    return NO_PART if found.no_part else LARGE if found.large and live.depth < DEEPEST else ""


def _measured(ws, pc):
    """Whether the share of the picture is known. Of a selection that was begun with PhotoCraft's own tools only the
    rectangle round it is, and round two things far apart that is many times as much."""
    return bool(canvas_bar.area_label(ws.bar.service.bridge, pc))


def _selected(ws, pc):
    """The Remove bar's own words for how much is selected, as a sentence, without a figure that is not known."""
    return ((canvas_bar.selection_words(ws.bar, pc)[0] if _measured(ws, pc) else "") or "Selected") + "."


def _last(ws, pc, memory, now) -> Say | None:
    """What became of the last pick, until the selection changes in PhotoCraft."""
    told, key = memory.told, pc.get("documentKey") or ""
    if told is None:
        return None
    if told.outcome is not None:
        if key == told.outcome.key:
            return _done(ws, pc, told.outcome, ws.picks.parts)
        # It is in, but the watcher has not seen it yet: never the old selection's figures for that moment.
        late = told.pick is not None and key == memory.before and now - told.at < LATE
        return Say(_running(ws, told.pick, told.at)) if late else None
    if key != memory.key and (memory.done is None or key != memory.done.key):
        return None  # the selection has changed, and not only by a pick right before it, which shows a little late
    if told.kind == "nothing":
        words = _short(told.pick.words) if told.pick is not None else ""
        action = told.pick.action if told.pick is not None else "click"
        if action == "describe" and surroundings(words) == "":
            action = "around"
        return Say(MISSED.get(action, MISSED["click"]).format(words=words), "warn", ("rect",) if action == "box" else ())
    if told.kind == "failed":  # the tool's own line may say it, with its buttons, or has said it until it was closed
        return None if memory.left is not None else Say(told.text or outcome.SOMETHING, "warn")
    return Say({"undone": UNDONE, "stopped": STOPPED}[told.kind]) if told.kind in ("undone", "stopped") else None


def _resting(ws, memory) -> Say | None:
    """Who has the picture while Pick is off or rests."""
    if memory.holder == "pick":
        return None
    if memory.holder == "brush":
        return Say(PAINTING)
    if getattr(ws.live, "picking", False) and transforming(ws, {}):
        return Say(TRANSFORMING)
    if getattr(ws.live, "picking", False):
        return Say(PAUSED)
    if memory.holder in ("", "never"):
        return Say(OFF if memory.holder == "" else NEVER)
    return Say(TOOL.format(tool=memory.holder))


def _box_looked_in(ws, now):
    """The box that is looked in for so long that whoever wants the box itself, for something new, need not wait. Somebody
    whom Edit has sent here often does ("two people there", on an empty floor), so they need not wait at all."""
    pick, waits = ws.picks.running, ws.picks.waiting
    patience = BOX_WAITS if seen(ws).pointing is None else 0.0
    return pick if pick is not None and pick.action == "box" and not waits and now - ws.picks.since >= patience else None


def say(ws, pc, now) -> Say:
    """What the line says now, and its buttons: the first of these that is true. Reads only; ``look`` comes first."""
    memory, picks, live = seen(ws), ws.picks, getattr(ws, "live", None)
    why = blocked(ws, pc)
    if why:
        return Say(why)
    undo = ("undo",) if memory.done is not None and not (memory.undoing or picks.busy) and pc.get(
        "documentKey") == memory.done.key else ()
    pick = (picks.running or picks.waiting[0]) if picks.busy else getattr(picks.told, "pick", None)
    if memory.lacks and (pick is None or pick.action not in cut_out.ACTIONS):
        return Say("", "", undo)  # what is missing stands under this line; a pick that asks no model lacks nothing
    if quick_mask.on(pc):
        return Say(quick_mask.WORDS, "warn", ("unmask",))
    told = picks.told
    if told is not None and told.kind in REFUSALS and now - told.at < REFUSED:
        return Say(FULL if told.kind == "full" else told.text, "warn", undo)
    if picks.busy:
        buttons = ("cancel",) if picks.running is not None and now - picks.since >= SLOW else ()
        buttons += ("rect",) if _box_looked_in(ws, now) else ()  # it keeps its place when Cancel comes
        return Say(_running(ws, picks.running or picks.waiting[0], now), "", buttons)
    # Of the last pick and of Pick going off or on since, the newer one: a search by words works with Pick off too. Once
    # Pick is on again, of an older pick only what it selected still counts, not that it missed or was stopped.
    last, resting = _last(ws, pc, memory, now), _resting(ws, memory)
    if last is not None and memory.told.at < memory.since and (resting is not None or memory.told.kind != "done"):
        last = None
    if memory.pointing is not None and memory.told is memory.pointing[2]:
        last = None  # it was before that
    if last is None and memory.lacks:
        return Say("", "", undo)
    found = last or resting or Say(DARK if live.dark else point_at.words(ws) if memory.pointing is not None else
                                   LOOKING if live.looking else
                                   PARTING if getattr(live, "parting", False) is True else
                                   UNLIT if getattr(live, "unlit", False) is True else
                                   KEYS if pc.get("selection") else READY)
    # Beside a box that held nothing Undo would take back the pick before it, which nobody means there.
    return found if "rect" in found.buttons else found._replace(buttons=undo + found.buttons)


# On the line of the other tools ---------------------------------------------------------------------------------------


def line(ws):
    """What the tool in use has to say on its own line besides what a job left there, or None: that Quick Mask is on,
    that its run waits for the picks, and how a Make exact asked for on it goes. As ``canvas_say.told`` gives it, with
    ``close``, which its cross calls (``Workspace.dismiss``)."""
    picks = getattr(ws, "picks", None)
    if picks is None:
        return None
    pc, now, mode = ws.bar.watcher.snapshot(), time.monotonic(), ws.mode
    memory = look(ws, pc, now)
    if (waits := part_wait.line(ws)) is not None:
        return waits
    slim = mode == "select" and ws.slim()  # the slim bar says all of it itself
    if quick_mask.on(pc) and not memory.unmasked and not slim and _needs_selection(ws, pc):
        return _told(quick_mask.WORDS, "warn", mode, lambda: setattr(memory, "unmasked", True), ("unmask",))
    behind = getattr(ws, "_behind", None)
    if behind is not None and behind[0] == mode and memory.closed is not behind:
        return _told(REMOVES if mode == "remove" else STARTS, "info", mode, lambda: setattr(memory, "closed", behind))
    return point_at.line(ws, memory, pc) if slim else _exact_here(ws, pc, memory, now) or point_at.line(ws, memory, pc)


def gone_on(ws) -> None:
    """Another tool is opened, or something else runs: that the last search for words missed (``_exact_here``) is no news any more. It
    lay over what the next one had to say, and was there again hours later, without the preview it speaks of."""
    told = getattr(getattr(ws, "picks", None), "told", None)
    pick = getattr(told, "pick", None)
    # Words that missed while they were in another tool are still answered when they come to Select.
    if pick is not None and (pick.action, pick.tool) == ("describe", "select") and (ws.mode == "select" or pick.words == point_at.AROUND):
        seen(ws).closed = told


def _needs_selection(ws, pc):
    """Whether the tool in use works inside a selection: Select, Remove, and an Edit of less than the whole picture."""
    return ws.mode in ("select", "remove") or (ws.mode == "fill" and not canvas_cloud.whole_edit(
        ws.bar, pc, prompt=ws.drafts["fill"].get()))


def _told(text, level, mode, close, actions=()):
    return {**canvas_say.told(text, level=level, tool=mode, actions=actions), "close": close}


def _exact_here(ws, pc, memory, now):
    """How a Make exact asked for on this tool goes, or a pick that asked no model (``cut_out``), and why the run behind
    the picks was dropped. What was selected the bar says itself, in "Selected: …". On Select's older card also how the search
    for words goes that came from elsewhere: Edit's The background, or words that waited for their part of the AI."""
    picks, mode = ws.picks, ws.mode

    def mine(pick):
        # Take the whole thing (next_step), and a search on the card (the slim bar says it itself: ``line``).
        whole = pick is not None and (pick.action, mode) in (("click", "remove"), ("describe", "select"))
        return (pick is not None and (whole or pick.action in ("exact", *cut_out.ACTIONS) or getattr(pick, "after", None) is not None)
                and pick.tool == mode)

    told, what, found, actions = picks.told, None, None, ()
    if mode == "fill" and memory.told is not None and memory.told.kind == "nothing" and getattr(memory.told.pick, "after", None) is not None and not picks.busy:
        return None  # said at the foot of the card, beside Point at it (not_found)
    dropped = memory.dropped is not None and memory.dropped[0] == mode and memory.dropped[1] is told
    if mine(picks.running):
        what, found, actions = picks.running, Say(_running(ws, picks.running, now)), (CANCEL,)
        if what.action == "describe" and waits_for(ws, now) == LOADING and not too_long(ws, now):
            words = found.text  # the slim bar has a row of its own for it (first_words)
            found = Say(f"{words}{'.' if words[-1].isalnum() else ''} {FIRST if _first(ws) else AGAIN}")
        if mode == "remove" and (found.text.startswith(exact.LOOKING) or found.text == FINDING):
            return None  # its wand is lit and its count says so: only what the job itself says takes this line
    elif told is not None and told.kind in REFUSALS and (dropped or mine(told.pick)) and now - told.at < REFUSED:
        what, found = told, Say(FULL if told.kind == "full" else told.text, "warn")
    elif not picks.busy and memory.told is not None and mine(memory.told.pick):
        what, found = memory.told, _last(ws, pc, memory, now)
        if found is not None and what.pick.action == "click":
            if what.kind == "done":
                return None  # the bar itself says how much is selected now
            found = found._replace(text=NOT_THERE) if what.kind == "nothing" else found
        elif found is not None and what.pick.action == "describe":
            if what.kind == "done":
                return None  # Edit goes on with it
            if what.kind == "nothing":
                words = _short(what.pick.words)
                found = found._replace(text=MISSED_THERE["around" if surroundings(words) == "" else "describe"].format(words=words))
        if found is not None and (found.text in (_selected(ws, pc), exact.LOOKING)
                                  or (what.kind == "stopped" and now - what.at >= REFUSED)):
            return None
        done = memory.done
        if (mode == "fill" and what.kind == "done" and what.pick.action in cut_out.ACTIONS and done is what.outcome and done.key
                and done.key == pc.get("documentKey") and not memory.undoing):
            actions = ("undo",)  # Ctrl+Z belongs to the box for the words, where the cursor is
    if found is None or what is memory.closed:
        return None
    return _told(found.text, "warn" if found.tone == "warn" else "info", mode, lambda: setattr(memory, "closed", what),
                 actions)


# The bar --------------------------------------------------------------------------------------------------------------


def _light(button, icon, on):
    """Draw a button lit or not. Its ``icon``, "" for none, lies on no ground of its own, so none shows around it."""
    if getattr(button, "lit", None) is on:
        return
    button.lit = on
    bg, fg = (cw.ACTIVE, cw.MINT) if on else (cw.FACE, cw.TEXT)
    pictures = (ui.icon(icon, fg, px(16), None), ui.icon(icon, cw.DISABLED, px(16), None)) if icon else None
    if isinstance(button, cw._AquaButton):  # on a Mac: a themed one, whose style has its other colors
        button.configure(bg=bg, fg=fg)
        if pictures:
            button.symbol, button.symbol_off = pictures
            button.configure(image=(pictures[0], "disabled", pictures[1]))
        return
    button.configure(bg=bg, fg=fg, activeforeground=fg)
    if pictures:
        button.icons = pictures
        button._paint()


class Places:
    """The buttons that come and go beside the line, packed from the right. None ever comes to lie where another one was pressed:
    Undo took the place of Add it under the pointer, and the second click of a hand that is not steady took back what the first had
    added. The place of a pressed button that has gone stays empty as long as the pointer rests there."""

    def __init__(self, row, buttons):
        self.row, self.buttons = row, buttons
        self.shown, self.order = None, []  # what was asked for last; the places from the right on, (name, its width where it is empty)
        self.held = None  # the button pressed last: (its name, which place it had, its box on the screen)
        self._empty = None
        for name, button in buttons.items():
            button.bind("<ButtonPress-1>", lambda _event, name=name: self._press(name), add="+")

    def _press(self, name):
        button, names = self.buttons[name], [other for other, _wide in self.order]
        if name in names:
            x, y = button.winfo_rootx(), button.winfo_rooty()
            self.held = name, names.index(name), (x, y, x + button.winfo_width(), y + button.winfo_height())

    def _rests(self):
        """Whether the pointer is still where it has pressed."""
        x, y = self.row.winfo_pointerxy()
        left, top, right, bottom = self.held[2]
        return left <= x < right and top <= y < bottom

    def show(self, names, before):
        """Show the buttons ``names``, from left to right, ahead of ``before``."""
        if names == self.shown:
            return
        order = [(name, 0) for name in reversed(names)]
        if self.held is not None and (self.held[0] in names or not self._rests()):
            self.held = None
        elif self.held is not None and len(order) > self.held[1] and names:
            order.insert(self.held[1], ("", self.held[2][2] - self.held[2][0]))
        self.shown, self.order = names, order
        for button in self.buttons.values():
            button.pack_forget()
        if self._empty is not None:
            self._empty.destroy()
            self._empty = None
        for name, wide in order:
            part = self.buttons.get(name)
            if part is None:
                part = self._empty = cw.tk.Frame(self.row, bg=cw.BG, bd=0, width=wide, height=1)
            part.pack(side="right", padx=px(1), before=before)

    def width(self):
        """Of all the places, in screen pixels."""
        return sum((wide or self.buttons[name].winfo_reqwidth()) + 2 * px(1) for name, wide in self.order)


def fit(text, font, width):
    """``text`` in one line of ``width`` pixels, or in two, broken after a sentence where that fits, else after a comma,
    else about in the middle. What does not fit in two (a job's own words) is cut with "..."."""
    lines = _wrap_label(text, font, width).split("\n")
    if len(lines) > ROWS:
        lines[ROWS - 1:] = [ui.ellipsize(" ".join(lines[ROWS - 1:]), font, width)]
    elif len(lines) == ROWS:
        words = text.split()
        halves = [(" ".join(words[:i]), " ".join(words[i:])) for i in range(1, len(words))]
        halves = [half for half in halves if max(map(font.measure, half)) <= width]
        for ends in ((".", "…"), (",",), ("",)):
            good = [half for half in halves if half[0].endswith(ends)]
            if good:
                lines = min(good, key=lambda half: max(map(font.measure, half)))
                break
    return "\n".join(lines)


def build(card):
    """The bar on ``card``, in the place of Select's card (``canvas_select.build``)."""
    bar, ws = card.bar, card.ws
    if getattr(ws, "serving", ""):
        from . import canvas_click  # it stands on this module

        return canvas_click.build(card)
    view = bar.select_view_panel
    small = _small(ws)
    memory = seen(ws)
    area = cw.frame(card.body, padx=EDGE, pady=EDGE)
    inner = px(SMALL if small else WIDTH) - 2 * (px(EDGE) + BORDER)
    cw.frame(area).configure(width=inner, height=1)  # as wide in every state

    def live():
        return getattr(ws, "live", None)

    def mode():
        return live().mode if live() is not None else view.operation

    row = cw.frame(area)
    cw.label(row, "⠿", color=cw.DIM)

    def toggle():
        if live() is None:
            ws.sync()  # made at the end of the first layout
        if live() is not None:
            live().toggle()
        ws.sync()

    pick = cw.button(row, "" if small else "Pick", toggle, icon="canvas-point", fill="y")
    ui.tip(pick, hint("select.pick"))
    modes = {}
    for name, icon in MODES:
        def choose(name=name):
            if live() is not None:
                live().set_mode(name)
            else:
                view.operation = name
            ws.sync()

        modes[name] = cw.button(row, "", choose, icon=icon, padx=1, fill="y")
        if small:
            modes[name].configure(width=px(25))
        ui.tip(modes[name], hint("select." + name))
    entry = cw.entry(row, view.query, width=10, expand=True, fill="both", placeholder=EXAMPLES)
    cw.prompt_tip(entry, hint("select.words"))
    cw.select_on_click(entry, lambda: bool(memory.found) and entry.get().strip() == memory.found)

    def find(_event=None):
        """Enter and Find: the whole picture is searched for the words, in the mode that is lit, with Pick on or off."""
        words = entry.get().strip()
        if _event is not None and not ui.enter_counts(entry):
            return "break"  # held down since the press that led here
        if str(go.cget("state")) == "disabled":  # Enter: as a click on the button says why
            ws.notice(go.why)
        elif not words:
            entry.focus_set()
        elif not _asked(ws, bar.watcher.snapshot(), mode(), words):
            ws.picks.add(Pick("describe", mode(), words=words))
            ws.sync()
        return "break"

    go = cw.button(row, "Find", find, tone="go", padx=(3, 1))  # it ends where the buttons under it do
    ui.tip(go, hint("select.find"))
    for key in ("<Return>", "<KP_Enter>"):
        entry.bind(key, find)

    def moved():
        """The slider was moved: the picture shows at the last click what one there takes now."""
        if getattr(live(), "picking", False):
            live().turned()
        ws.sync()

    takes = canvas_select.takes(card, area, moved, small=small, pady=(5, 0)).master
    # What can be done with what is selected: at the end of that row, where a small bar has no room for it.
    offers = None if small else whats_next.add(card, takes, side="right", padx=1)

    # The line, and beside it (on a small bar under it) what can be done. The three at the right always stand there.
    font = bar.fonts.body
    height = ROWS * font.metrics("linespace")

    def words_row(parent, **pack):
        label = cw.label(parent, "", color=cw.DIM, fill="both", expand=True, **pack)
        label.configure(justify="left")
        return label

    row = cw.frame(area, pady=(8, 0))
    if small:
        text = words_row(row)
        row.configure(height=height)
        row.pack_propagate(False)
        row = cw.frame(area, pady=(6, 0))

    def undo():
        take_back(ws)

    def parts():
        found = ws.picks.parts
        if found is not None:
            ws.picks.add(Pick("parts", "add", lit=found.whole))
        ws.sync()

    def both():
        """What was picked before comes back beside what is selected now."""
        earlier = let_go(ws, bar.watcher.snapshot())
        if earlier is not None:
            ws.picks.add(Pick("parts", "add", lit=earlier))  # a cut-out that is known goes in without a question to the model
        ws.sync()

    def paint():
        if too_long(ws, time.monotonic()):
            ws.picks.cancel()  # they paint instead
        less = mode() == "subtract" and bar.watcher.snapshot().get("selection")
        use, lent = "subtract" if less else "add", getattr(bar.service, "lent", None)
        if memory.holder == "brush" and lent.use == use and time.monotonic() - memory.since >= canvas_bar.TWICE:
            lent.want("")  # it is lit: pressed again it goes out, as Pick does, and the artist has their own tool
        else:
            canvas_select._brush(card, use)

    def box():
        """Use the box itself: the box nothing was found in is selected as it was drawn, in the mode it was drawn in."""
        pick = _box_looked_in(ws, time.monotonic())
        if pick is not None:
            ws.picks.cancel()  # nothing has to be found any more
        elif memory.told is not None and memory.told.kind == "nothing":
            pick = memory.told.pick
        if pick is not None and pick.action == "box":
            ws.picks.add(Pick("rect", pick.operation, pick.target, picture=pick.picture))
        ws.sync()

    def stop():
        ws.picks.cancel()
        ws.sync()

    def edges():
        ws._editor(canvas_actions.SELECT_AND_MASK, bar.watcher.snapshot().get("documentKey"))

    def tool(words, command, about, icon=""):
        b = cw.button(row, words, command, icon=icon, side="right", padx=1)
        b.configure(padx=px(9))  # a little closer than elsewhere: the line needs the room
        _light(b, icon, False)
        ui.tip(b, hint(about))
        return b

    tools = {name: tool(words, command, "select." + name, "" if small else icon) for name, words, icon, command in (
        ("edges", "Edges…", "canvas-sliders", edges), ("brush", "Paint", "canvas-brush", paint),
        ("exact", "Make exact", "canvas-wand", lambda: ws.invoke("exact", None, None)))}
    more = {name: tool(outcome.ACTIONS[name], command, about) for name, command, about in (
        ("undo", undo, "select.undo"), ("beside", both, "select.both"), ("parts", parts, "select.parts"), ("rect", box, "select.rect"),
        ("cancel", stop, "job.cancel"),
        ("unmask", lambda: quick_mask.leave(ws), "do.unmask"))}
    if small:
        more["rect"].configure(text=THE_BOX)  # so that Cancel has room beside it
    for button in (*more.values(), tools["exact"], tools["brush"], tools["edges"]):
        button.lift()  # Tab goes from left to right, though they are packed from the right
    for button in more.values():
        button.pack_forget()
    edges_place = tools["edges"].pack_info()
    places = card.places = Places(row, more)
    if small:
        offers = whats_next.add(card, row, side="left", padx=1)
        end = cw.frame(row, side="left")  # packed after the buttons, as the line is on the full bar
    else:
        text = end = words_row(row)  # last, so the buttons always have their room
    row.configure(height=max(0 if small else height, tools["edges"].winfo_reqheight()))
    row.pack_propagate(False)
    tip = [""]  # the whole sentence where it is cut
    ui.tip(text, lambda _event: tip[0])

    under = cw.frame(area, pady=(6, 0))
    first = cw.label(under, "", color=cw.TEXT)
    first.configure(justify="left", wraplength=inner - px(6))
    under.pack_forget()

    offer = canvas_start.select_offer(card, area, small=small, pady=(8, 0))

    def lacks(**how):
        memory.lacks = offer(**how)
        return memory.lacks

    # What a job left to say (canvas_say), such as a computer that does not answer, with its buttons.
    said = canvas_say.Line(area, ws, local={"again": lambda: try_again(ws)}, pack={"fill": "x", "pady": (8, 0)},
                           wrap=inner - px(60))
    shown = {"text": None, "told": None, "marked": None, "first": ""}

    def show(now):
        places.show(now.buttons, end)
        room = inner - px(6 if small else 12)
        if not small:
            room -= sum(b.winfo_reqwidth() + 2 * px(1) for b in tools.values()) + places.width()
        color = {"": cw.DIM, "done": cw.TEXT, "warn": cw.WARN}[now.tone]
        if (now.text, room, color) != shown["text"]:
            shown["text"] = now.text, room, color
            words = fit(now.text, font, room)
            text.configure(text=words, fg=color)
            tip[0] = now.text if words.endswith("...") and not now.text.endswith("...") else ""

    def show_first(words):
        if words == shown["first"]:
            return
        shown["first"] = words
        first.configure(text=words)
        if words:
            under.pack(fill="x", pady=px((6, 0)), after=row)
        else:
            under.pack_forget()

    def found_words():
        """After a search that found something its words are marked, and the next ones replace them. The field gives up the cursor once the
        pointer is off Roodini: then PhotoCraft's keys work again. Not before: whoever wrote the next words at once pressed PhotoCraft's
        tools with their letters, and Enter found nothing."""
        told = memory.told
        if told is shown["told"]:
            return
        try:
            waits = (told is not None and told.kind == "done" and bool(memory.found) and entry.get().strip() == memory.found
                     and entry.focus_get() is entry)
            here = waits and entry.winfo_containing(*entry.winfo_pointerxy()) is not None
        except KeyError:  # a window Tk itself made has the cursor, or lies under the pointer
            waits = here = False
        if waits and shown["marked"] is not told:
            shown["marked"] = told
            entry.selection_range(0, "end")
            entry.icursor("end")
        if not here:
            shown["told"] = told
            if waits and not ws.keys.walking:  # whoever works without a mouse is still here, and would see no frame any more
                card.window.focus_set()

    def refresh():
        pc, now = bar.watcher.snapshot(), time.monotonic()
        if canvas_select._say(said, lacks, canvas_say.here(ws)):
            ws.told = None  # over: what a pick lacked is there now
        look(ws, pc, now)
        found_words()
        what = say(ws, pc, now)
        show(what)
        show_first(first_words(ws, now))
        if small:  # it has no room for all of them: Edges… goes while another button stands beside Undo
            more = bool(pc.get("selection")) and not set(what.buttons) <= {"undo"} and not ws.picks.busy
            if more is bool(tools["edges"].winfo_manager()):
                tools["edges"].pack_forget() if more else tools["edges"].pack(before=tools["brush"], **edges_place)
        offers(pc, not small or not ws.picks.busy or set(what.buttons) <= {"undo"})
        _light(pick, "canvas-point", bool(live() is not None and live().on))
        for name, icon in MODES:
            _light(modes[name], icon, name == mode())
        _light(tools["brush"], "" if small else "canvas-brush", memory.holder == "brush")
        _light(tools["exact"], "" if small else "canvas-wand", exacting(ws, "select"))
        why = blocked(ws, pc)
        cw.enable(pick, not why, why, ws.notice)
        why = why or quick_mask.reason(pc)
        for button in (go, tools["brush"]):
            cw.enable(button, not why, why, ws.notice)
        why = why or ("" if pc.get("selection") else NO_SELECTION)
        cw.enable(tools["edges"], not why, why, ws.notice)
        why = why_not_exact(ws, pc)
        cw.enable(tools["exact"], not why, why, ws.notice)

    def offered():
        """What has come with what was found: what belongs to it and how to go on, the first of them first. Not Cancel: whoever pressed
        Tab and Enter for Add it while it was still being looked for ended the search."""
        names = [name for name in places.shown or () if name not in ("undo", "cancel")]
        now_what = [button] if (button := offers.button).winfo_manager() else []
        return [more[name] for name in names] + now_what

    def in_order(found):
        """Tab goes from the words to that first, and then on as it stands there. Add it was five presses away."""
        first = [part for part in offered() if part in found]
        rest = [part for part in found if part not in first]
        at = rest.index(entry) + 1 if entry in rest else 0
        return rest[:at] + first + rest[at:]

    card.order = in_order
    card.instead = lambda: next(iter(offered()), None)  # after Add it, What now?: never Undo, which has come to lie beside it
    card.field = None  # the cursor stays out of the field until the artist puts it there: PhotoCraft keeps the keys
    card.stop = more["cancel"]  # there while something is looked for
    card.wants = entry  # and there it is at once for somebody who comes with the keyboard (canvas_keys)
    card.numeric_fields = [entry]  # what is typed there outlives a resize and the change between the two cards
    refresh()
    return refresh
