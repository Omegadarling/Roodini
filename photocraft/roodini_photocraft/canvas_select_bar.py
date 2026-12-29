# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The slim bar of the new Select: Pick, the four modes and the words in one row; under them one line that always says
what happened, or what to do next, with the buttons that go with it.

``say`` decides what the line says, from what the queue of picks (``pick_queue.PickQueue``) and Pick on the picture
(``canvas_live.LivePick``) tell. ``look`` keeps what has to be remembered from one look at PhotoCraft to the next
(``Seen``). ``line`` is for the other tools: what Quick Mask, a run that waits behind the picks, and a Make exact asked
for there have to say on theirs (``Workspace.told_here``)."""

from __future__ import annotations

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
    engine_link,
    exact,
    outcome,
    quick_mask,
    ui,
)
from . import canvas_widgets as cw
from .canvas_strip import COMPACT_REMOVE, SIZES
from .canvas_tools import _wrap_label
from .howto import hint
from .live_rules import IDLE, tool_words
from .pick_queue import Pick, only_picks
from .scale import px
from .selection_advice import picture_key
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
DONE = {"replace": "", "add": "Added. ", "subtract": "Taken away. ", "intersect": "Kept the overlap. "}
EMPTY = "Nothing is left selected."
REACHES = "Selected the whole object. It reaches outside your selection."
ATTACHED = "It has more attached to it."
LARGE = "For a part, move the slider right."
NOW_THE_PART = "Now click the part you want."  # the slider was moved after that pick
STILL_PARTING = "Looking for the parts…"  # after what a pick did there is no room for PARTING
NO_PART = "No part there. Drag a box around it."
MISSED = {"click": "Nothing found there. Drag a box around it, or type what it is.",
          "box": "Nothing found in that box. Draw it around all of what you want, or type what it is.",
          "describe": "“{words}” was not found. Try other words, or click it.",
          "exact": exact.NOTHING_INSIDE}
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


class Say(NamedTuple):
    """What the line says now. ``tone``: "" for what to do, "done" for what went well, "warn" (amber) for what did not.
    ``buttons``: keys of outcome.ACTIONS, "undo", "parts" and "unmask", in their order."""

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
    return memory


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


def _running(ws, pick, now) -> str:
    """What is looked for, and after a while what the job itself says: that the engine starts, that others wait."""
    picks = ws.picks
    text = {"describe": FINDING_WORDS.format(words=_short(pick.words)), "exact": exact.LOOKING,
            "parts": ADDING}.get(pick.action, FINDING)
    if picks.running is pick and now - picks.since >= OWN:
        state = ws.bar.service.state.snapshot()
        if state.get("state") == "running" and picks.mine(state) is True:
            quiet = canvas_results._quiet_computer(ws.bar.service)
            text = AWAY.format(name=quiet.label) if quiet else text if state.get("text") in PLAIN else state["text"]
    more = len(picks.waiting) - (picks.running is None)
    return text if more < 1 else f"{text} {WAITS if more == 1 else WAIT.format(n=more)}"


def _done(ws, pc, found, parts) -> Say:
    """What a pick that went in has made of the selection."""
    if found.empty:
        return Say(EMPTY, "done")
    if found.action == "exact":
        text = REACHES if found.reaches else _selected(ws, pc)
    elif found.operation in DONE and not _measured(ws, pc):
        text = DONE[found.operation].strip() or _selected(ws, pc)
    else:
        text = DONE.get(found.operation, "") + _selected(ws, pc)
    if parts:
        return Say(f"{text} {ATTACHED}", "done", ("parts",))
    return Say(f"{text} {more}" if (more := _deeper(ws, found)) else text, "done")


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
        return Say(MISSED.get(action, MISSED["click"]).format(words=words), "warn")
    if told.kind == "failed":  # the tool's own line may say it, with its buttons, or has said it until it was closed
        return None if memory.left is not None else Say(told.text or outcome.SOMETHING, "warn")
    return Say({"undone": UNDONE, "stopped": STOPPED}[told.kind]) if told.kind in ("undone", "stopped") else None


def _resting(ws, memory) -> Say | None:
    """Who has the picture while Pick is off or rests."""
    if memory.holder == "pick":
        return None
    if memory.holder == "brush":
        return Say(PAINTING)
    if getattr(ws.live, "picking", False) and getattr(getattr(ws.bar.service, "lent", None), "transforming", ""):
        return Say(TRANSFORMING)
    if getattr(ws.live, "picking", False):
        return Say(PAUSED)
    if memory.holder in ("", "never"):
        return Say(OFF if memory.holder == "" else NEVER)
    return Say(TOOL.format(tool=memory.holder))


def say(ws, pc, now) -> Say:
    """What the line says now, and its buttons: the first of these that is true. Reads only; ``look`` comes first."""
    memory, picks, live = seen(ws), ws.picks, getattr(ws, "live", None)
    why = blocked(ws, pc)
    if why:
        return Say(why)
    undo = ("undo",) if memory.done is not None and not (memory.undoing or picks.busy) and pc.get(
        "documentKey") == memory.done.key else ()
    if memory.lacks:
        return Say("", "", undo)
    if quick_mask.on(pc):
        return Say(quick_mask.WORDS, "warn", ("unmask",))
    told = picks.told
    if told is not None and told.kind in REFUSALS and now - told.at < REFUSED:
        return Say(FULL if told.kind == "full" else told.text, "warn", undo)
    if picks.busy:
        return Say(_running(ws, picks.running or picks.waiting[0], now))
    # Of the last pick and of Pick going off or on since, the newer one: a search by words works with Pick off too. Once
    # Pick is on again, of an older pick only what it selected still counts, not that it missed or was stopped.
    last, resting = _last(ws, pc, memory, now), _resting(ws, memory)
    if last is not None and memory.told.at < memory.since and (resting is not None or memory.told.kind != "done"):
        last = None
    found = last or resting or Say(DARK if live.dark else LOOKING if live.looking else
                                   PARTING if getattr(live, "parting", False) is True else
                                   UNLIT if getattr(live, "unlit", False) is True else
                                   KEYS if pc.get("selection") else READY)
    return found._replace(buttons=undo + found.buttons)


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
    slim = mode == "select" and ws.slim()  # the slim bar says all of it itself
    if quick_mask.on(pc) and not memory.unmasked and not slim and _needs_selection(ws, pc):
        return _told(quick_mask.WORDS, "warn", mode, lambda: setattr(memory, "unmasked", True), ("unmask",))
    behind = getattr(ws, "_behind", None)
    if behind is not None and behind[0] == mode and memory.closed is not behind:
        return _told(REMOVES if mode == "remove" else STARTS, "info", mode, lambda: setattr(memory, "closed", behind))
    return None if slim else _exact_here(ws, pc, memory, now)


def _needs_selection(ws, pc):
    """Whether the tool in use works inside a selection: Select, Remove, and an Edit of less than the whole picture."""
    return ws.mode in ("select", "remove") or (ws.mode == "fill" and not canvas_cloud.whole_edit(
        ws.bar, pc, prompt=ws.drafts["fill"].get()))


def _told(text, level, mode, close, actions=()):
    return {**canvas_say.told(text, level=level, tool=mode, actions=actions), "close": close}


def _exact_here(ws, pc, memory, now):
    """How a Make exact asked for on this tool goes, and why the run behind the picks was dropped. What was selected the
    bar says itself, in "Selected: …"."""
    picks, mode = ws.picks, ws.mode

    def mine(pick):
        return pick is not None and pick.action == "exact" and pick.tool == mode

    told, what, found, actions = picks.told, None, None, ()
    dropped = memory.dropped is not None and memory.dropped[0] == mode and memory.dropped[1] is told
    if mine(picks.running):
        what, found, actions = picks.running, Say(_running(ws, picks.running, now)), (CANCEL,)
        if mode == "remove" and found.text.startswith(exact.LOOKING):
            return None  # its wand is lit and its count says so: only what the job itself says takes this line
    elif told is not None and told.kind in REFUSALS and (dropped or mine(told.pick)) and now - told.at < REFUSED:
        what, found = told, Say(FULL if told.kind == "full" else told.text, "warn")
    elif not picks.busy and memory.told is not None and mine(memory.told.pick):
        what, found = memory.told, _last(ws, pc, memory, now)
        if found is not None and (found.text in (_selected(ws, pc), exact.LOOKING)
                                  or (what.kind == "stopped" and now - what.at >= REFUSED)):
            return None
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
    view = bar.select_view_panel
    small = ws.width < px(800)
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

    canvas_select.takes(card, area, moved, small=small, pady=(7, 0))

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
        memory.undoing = time.monotonic()
        ws._editor("undo", bar.watcher.snapshot().get("documentKey"))

    def parts():
        found = ws.picks.parts
        if found is not None:
            ws.picks.add(Pick("parts", "add", lit=found.whole))
        ws.sync()

    def paint():
        less = mode() == "subtract" and bar.watcher.snapshot().get("selection")
        use, lent = "subtract" if less else "add", getattr(bar.service, "lent", None)
        if memory.holder == "brush" and lent.use == use and time.monotonic() - memory.since >= canvas_bar.TWICE:
            lent.want("")  # it is lit: pressed again it goes out, as Pick does, and the artist has their own tool
        else:
            canvas_select._brush(card, use)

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
        ("undo", undo, "select.undo"), ("parts", parts, "select.parts"),
        ("unmask", lambda: quick_mask.leave(ws), "do.unmask"))}
    for button in (*more.values(), tools["exact"], tools["brush"], tools["edges"]):
        button.lift()  # Tab goes from left to right, though they are packed from the right
    for button in more.values():
        button.pack_forget()
    if small:
        end = cw.frame(row, side="left")  # packed after the buttons, as the line is on the full bar
    else:
        text = end = words_row(row)  # last, so the buttons always have their room
    row.configure(height=max(0 if small else height, tools["edges"].winfo_reqheight()))
    row.pack_propagate(False)
    tip = [""]  # the whole sentence where it is cut
    ui.tip(text, lambda _event: tip[0])

    offer = canvas_start.select_offer(card, area, small=small, pady=(8, 0))

    def lacks(**how):
        memory.lacks = offer(**how)
        return memory.lacks

    # What a job left to say (canvas_say), such as a computer that does not answer, with its buttons.
    said = canvas_say.Line(area, ws, local={"again": lambda: try_again(ws)}, pack={"fill": "x", "pady": (8, 0)},
                           wrap=inner - px(60))
    shown = {"buttons": None, "text": None, "told": None}

    def show(now):
        if now.buttons != shown["buttons"]:
            shown["buttons"] = now.buttons
            for button in more.values():
                button.pack_forget()
            for name in reversed(now.buttons):  # packed from the right: the first of them ends at the left
                more[name].pack(side="right", padx=px(1), before=end)
        room = inner - px(6 if small else 12)
        if not small:
            room -= sum(b.winfo_reqwidth() + 2 * px(1) for b in (*tools.values(), *(more[n] for n in now.buttons)))
        color = {"": cw.DIM, "done": cw.TEXT, "warn": cw.WARN}[now.tone]
        if (now.text, room, color) != shown["text"]:
            shown["text"] = now.text, room, color
            words = fit(now.text, font, room)
            text.configure(text=words, fg=color)
            tip[0] = now.text if words.endswith("...") and not now.text.endswith("...") else ""

    def found_words():
        """After a search that found something the field gives up the cursor: PhotoCraft's keys work again."""
        told = memory.told
        if told is shown["told"]:
            return
        shown["told"] = told
        if told is not None and told.kind == "done" and memory.found and entry.get().strip() == memory.found:
            try:
                focused = entry.focus_get() is entry
            except KeyError:  # a window Tk itself made has it
                focused = False
            if focused:
                card.window.focus_set()

    def refresh():
        pc, now = bar.watcher.snapshot(), time.monotonic()
        if canvas_select._say(said, lacks, canvas_say.here(ws)):
            ws.told = None  # over: what a pick lacked is there now
        look(ws, pc, now)
        found_words()
        show(say(ws, pc, now))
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

    card.field = None  # the cursor stays out of the field until the artist puts it there: PhotoCraft keeps the keys
    card.numeric_fields = [entry]  # what is typed there outlives a resize and the change between the two cards
    refresh()
    return refresh
