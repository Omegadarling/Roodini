# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What somebody has asked for while the part of the AI that it needs is still on its way to this computer. It waits for that
part and then goes on by itself, whatever else they do meanwhile.

- What needs Select's part: Put it on white, The background, Point at it, words to find, Make exact. The line of the tool says what
  Select's own bar says, when it will be here, with the button that has it loaded next (``hold``).
- A removal of something large, for which only a patch without AI or the part for small things is here: Remove it asks first
  (``asks``). Half a table went with a cable, and the good way was four minutes off. What was marked is kept, so that whoever waits
  can go on with something else in the photo: it is selected again before it is removed.

Nothing starts in the middle of something: not while a job runs, results wait, a mouse button is down or somebody writes, and never
in another picture than the one it was asked for in. ``pump`` looks at that with every ``Workspace.sync`` and asks PhotoCraft
nothing."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from roodini.setup_plan import PARTS

from . import canvas_cloud, canvas_say, canvas_start, cut_out, engine_link, guide_card, marked, sharpness
from . import setup_words as w
from .first_lesson import is_sample
from .next_step import STROKE
from .pick_queue import Pick
from .pictures import Picture
from .removal_advice import AUTO
from .selection_advice import area_label, picture_key
from .selection_cache import Cut
from .service import selection_share

ASK = "This comes out much better in {soon}, when one more part of the AI is here."
WAIT, ROUGHLY, STOP, GO_ON = "Wait, then remove it", "Do it now, roughly", "Stop waiting", "Go on"
BUTTONS = (WAIT, ROUGHLY, STOP, GO_ON, w.LATER[1], w.S["paused"].main[1], w.MENU)  # an action of a line (canvas_say), and its own words
REMOVES = "Roodini removes it in {soon}, when the part for this is here. You can do something else meanwhile."
THEN = "Then it goes on by itself."
HERE = "The part it waited for is here."
BEFORE = "Roodini can now remove what you marked before."  # while something else is marked: Go on does not mean that
ELSEWHERE = "The part you waited for is here. It goes on when you go back to {name}."
LOST = "What you marked is gone. Mark it again to remove it."
CALM = 1.0  # seconds nothing may have gone on before it starts: PhotoCraft shows by then what a Keep has left
WRITING = 5.0  # seconds after the last letter in which somebody still writes
TWICE = 0.8  # seconds between two presses that are one
GONE = 3.0  # seconds a picture may be missing among the tabs, as while Save As gives it another name


@dataclass(eq=False)
class Waiting:
    """One thing that waits."""

    part: str  # of the setup (setup_plan.PARTS)
    tool: str  # it was asked for there, and its line stands there
    who: Picture
    marking: tuple  # what was selected then (``_marking``)
    go: Callable[[str], None]  # does it. It is told how the marking was found (``_marked_as``)
    needs_them: bool = False  # they have to click something then: it is over once they leave that tool
    of_it: bool = False  # it does something with that marking, and is over once nothing is marked
    tried: bool = False  # results made with that very marking wait: once they are kept it is done
    agreed: tuple | None = None  # what was marked when Go on was pressed
    ran: Any = None  # the last run then (Workspace._ran)
    cut: Cut | None = None  # that marking itself
    reads: bool = False  # it is being read
    told: bool = False  # that it can go on in another picture has been said
    missing: float | None = None  # since when its picture is not among the tabs
    at: float = field(default_factory=time.monotonic)


def _all(ws) -> list[Waiting]:
    found = getattr(ws, "_part_waits", None)
    if not isinstance(found, list):
        found = ws._part_waits = []
    return found


def waits(ws) -> bool:
    """Whether something would be lost if Roodini closed now."""
    return bool(_all(ws))


def _front(ws) -> Picture | None:
    from .canvas_save import _here  # it stands on the cards, whose lines ask this module

    return _here(ws)


def _marking(pc) -> tuple:
    """What is selected, () for nothing: it stays the same as long as the selection does, whatever else is done."""
    return (tuple(pc["selection"]), tuple(pc.get("selectedBy") or ())) if pc.get("selection") else ()


def lacking(ws, part) -> canvas_start.Missing | None:
    """The ``part`` of the setup, as the cards speak of it, while it is on its way and nothing on this computer does its work. None:
    it is here, nobody has asked for it, or the tool works on another computer."""
    return None if _there(ws, part) else canvas_start.awaited(ws, part)


def _there(ws, part) -> bool:
    """The tool that needs ``part`` works on another computer, or the toolbars have seen the part here. They look at the computer of the
    tool in use: what Edit's has, where that is another one, says nothing of Remove's. True too where nothing is known."""
    bar = getattr(ws, "bar", None)
    facts = bar.refresher.get() if getattr(bar, "refresher", None) is not None else None
    if not isinstance(facts, dict) or bar.service.app_for("select" if part == "select" else "remove") is not bar.service.app:
        return True
    if part == "select":
        return facts.get("select_model") is True
    return canvas_start._own_engine(bar) and bool({i for i, _name in (facts.get("models") or {}).get("remove", ())}.intersection(PARTS[part]))


def came(ws, part) -> bool:
    """The setup has put it here. The toolbars may not know it yet: their last look at Select's computer can be from before."""
    wish = getattr(canvas_start.setup_here(ws), "wish", None)
    return wish is not None and any(model in wish.got and model in wish.items() for model in PARTS[part])


def _given_up(ws, part) -> bool:
    """They have taken it out of the setup since, and it is not here."""
    wish = getattr(canvas_start.setup_here(ws), "wish", None)
    return wish is not None and bool(wish.made) and not any(model in wish.items() for model in PARTS[part]) and not _there(ws, part)


def _comes(ws) -> bool:
    """The setup is at work, so somebody can say when a part will be here."""
    return engine_link.setting_up(canvas_start.setup_here(ws)) not in ("paused", "stuck", "needs")


# What needs Select's part ---------------------------------------------------------------------------------------------


def hold(ws, part, tool, go, needs_them=False, of_it=False) -> bool:
    """``go`` waits for ``part``. False: that is here, or does not come, and the caller does it now. Of what needs Select the newest press
    in a picture counts."""
    if lacking(ws, part) is None or (who := _front(ws)) is None:
        return False
    _add(ws, Waiting(part, tool, who, _marking(ws.bar.watcher.snapshot()), go, needs_them, of_it, ran=getattr(ws, "_ran", None)))
    return True


def _add(ws, one: Waiting) -> None:
    """Two large things that are to go both wait. The same one with a little more of it takes the place of what waited."""
    def over(old):
        return old.part == one.part and old.who.same(one.who) and (one.part == "select" or _grown(old.marking, one.marking))

    ws._part_waits = [*(old for old in _all(ws) if not over(old)), one]
    ws.last_layout = None


def _grown(was: tuple, now: tuple) -> bool:
    """Whether ``now`` is the marking ``was`` with nothing but strokes of the brush since, which add to it or take from it. A pick in
    Select or a marquee can be one more step in that row too, and takes its place."""
    return now == was or (bool(was and now) and now[1][:len(was[1])] == was[1] and set(now[1][len(was[1]):]) == {STROKE})


def _drop(ws, one: Waiting) -> None:
    ws._part_waits = [old for old in _all(ws) if old is not one]
    ws.last_layout = None


def hold_pick(ws, pick) -> bool:
    """A pick that asks Select's model waits here, not in the line of picks: that one keeps every other tool from running."""
    if pick.lit is not None or pick.action in cut_out.ACTIONS:
        return False

    def go(_how):
        pick.picture = ()  # its tab may have moved by now
        ws.picks.add(pick)
        ws.sync()

    return hold(ws, "select", pick.tool, go, of_it=pick.action == "exact" or pick.operation in ("subtract", "intersect"))


def along(ws, missing):
    """What Select's own bar says of its part (``missing``), with what happens then, where something waits for it."""
    if missing is None or not missing.calm or not _comes(ws) or not any(one.part == "select" for one in _all(ws)):
        return missing
    return replace(missing, words=f"{missing.words} {THEN}")


# A large removal -------------------------------------------------------------------------------------------------------


def share(bar, pc, in_bounds) -> float | None:
    """How much of the picture is marked: as it was measured, else what its bounds hold (``in_bounds``, service.selection_share). Of
    something round or slanted those hold more, and a sticker of less than a hundredth was taken for something large."""
    label = area_label(getattr(bar.service, "bridge", None), pc) if in_bounds is not None else ""
    return sharpness.share_of(label, pc["selection"], (1, 1)) if label else in_bounds


def _better_in(ws, pc) -> str:
    """When the part comes that does what is marked much better, "about 4 minutes"; "" where nobody has to wait: it is small or
    lies in a plain place, the part is here, or does not come by itself. As the Remove bar says it (canvas_bar.describe). Whoever has
    chosen a method by hand has answered already: the part that comes would not be used."""
    bar = ws.bar
    if ws.mode != "remove" or not pc.get("selection") or canvas_start.setup_here(ws) is None or guide_card.leads(ws) or is_sample(pc.get("document")):
        return ""
    if bar.remove_scene != AUTO or lacking(ws, "people") is None or not _comes(ws):
        return ""
    facts = bar.refresher.get()
    own = {i for i, _name in (facts.get("models") or {}).get("remove", ())}
    if canvas_start.better_soon(ws, share(bar, pc, selection_share(pc)), own) is None or canvas_cloud.paid_line(bar, "remove", pc):
        return ""
    return canvas_start.setup_here(ws).until("people")


def _this(pc) -> tuple:
    return picture_key(pc), _marking(pc)


def asks(ws) -> bool:
    """Remove it was pressed. True: the line asks whether it shall wait for the part that does this well. Not a second time for the same
    marking once they have said that it shall be done now."""
    service, pc = ws.bar.service, ws.bar.watcher.snapshot()
    if getattr(ws, "_part_roughly", None) == _this(pc) or service.layers or service.busy() or not _better_in(ws, pc):
        return False
    ws._part_question, ws.last_layout = _this(pc), None
    ws.sync()
    return True


def _wait_and_remove(ws) -> None:
    pc, who = ws.bar.watcher.snapshot(), _front(ws)
    if who is None or not pc.get("selection"):
        return
    one = Waiting("people", "remove", who, _marking(pc), lambda how: _remove(ws, one, how), ran=getattr(ws, "_ran", None))
    one.cut = marked.now(ws.bar.service.bridge, pc)  # Select has made it
    _add(ws, one)
    if one.cut is None:
        one.reads = True
        threading.Thread(target=_read, args=(ws, one, pc), name="Roodini marking", daemon=True).start()


def _read(ws, one: Waiting, pc) -> None:
    """What is marked, as a picture. Without it the removal still waits, as long as the marking stays there."""
    service, cut = ws.bar.service, None
    try:
        if service._operation_lock.acquire(timeout=5.0):
            try:
                if not service.busy():
                    service.selection.look(pc.get("documentKey") or "", mask=True)
                    mask = service.selection.matte
                    cut = Cut(mask) if mask is not None else None
            finally:
                service._operation_lock.release()
    except Exception as err:  # noqa: BLE001 - see above
        service.app.log.info("the marking of a removal that waits could not be read: %s", err)

    def done():
        one.cut, one.reads, ws.last_layout = cut, False, None
        ws.sync()

    ws.bar.call_soon(done)


def _remove(ws, one: Waiting, how: str) -> None:
    if ws.mode != "remove" and not ws.navigate("remove"):
        return
    if ws.bar.remove_scene != AUTO:
        ws._method(AUTO)  # as it was then. One that was chosen for something else since would not use the part this waited for
    if how == "back" and _fits(one, ws.bar.watcher.snapshot()):
        ws.picks.add(Pick("parts", "replace", lit=one.cut, tool="remove"))
        ws._after_picks("remove", lambda: ws._remove_picked(free=True))
    else:
        ws._remove_picked(free=True)


# What the line says ----------------------------------------------------------------------------------------------------


def line(ws) -> dict[str, Any] | None:
    """The question, or what waits here, for the line of the tool in use; None where there is nothing to say. As ``canvas_say.told``
    gives it, with ``close``, which its cross calls."""
    question = getattr(ws, "_part_question", None)
    if question is None and not _all(ws):
        return None
    pc = ws.bar.watcher.snapshot()
    if question is not None:
        soon = _better_in(ws, pc) if question == _this(pc) else ""
        if soon:
            return dict(canvas_say.told(ASK.format(soon=soon), level="which", tool=ws.mode, actions=(WAIT, ROUGHLY)), close=lambda: _answered(ws))
    one = _mine(ws)
    if one is None:
        return None
    words, actions = _says(ws, one, pc)
    if actions != (GO_ON,) and (ws.mode == "select" or (getattr(ws, "about", None) or {}).get("said_at", 0.0) > one.at):
        return None  # Select's own bar says it; and what was kept since is the news. Not while only they can say how it goes on
    return dict(canvas_say.told(words, tool=ws.mode, actions=(*actions, STOP)), close=lambda: _drop(ws, one))


def _mine(ws) -> Waiting | None:
    """What waits in the picture in front, for the tool in use: the newest."""
    who = _front(ws)
    return next((one for one in reversed(_all(ws)) if one.tool == ws.mode and one.who.same(who)), None) if who is not None else None


def _says(ws, one: Waiting, pc) -> tuple[str, tuple[str, ...]]:
    if one.reads:
        from .canvas_results import HELPER_TAB  # its card shows the lines that ask this module

        return HELPER_TAB, ()
    part = lacking(ws, one.part)
    if part is None:
        return (HERE, ()) if _marked_as(ws, one, pc) else (BEFORE if one.part == "people" else HERE, (GO_ON,))
    button = (part.button,) if part.button else ()
    if not _comes(ws):
        return part.words, button
    if one.part == "people":
        return REMOVES.format(soon=canvas_start.setup_here(ws).until("people")), button
    return f"{part.words} {THEN}", button


def _answered(ws) -> None:
    ws._part_question = ws.last_layout = None


def act(ws, key) -> None:
    """One of BUTTONS was pressed, on that line."""
    one, pc, now = _mine(ws), ws.bar.watcher.snapshot(), time.monotonic()
    if now - getattr(ws, "_part_pressed", float("-inf")) < TWICE:
        return  # the second half of a double click: Stop waiting lies where Wait was
    ws._part_pressed = now
    if key == WAIT:
        _answered(ws)
        _wait_and_remove(ws)
    elif key == ROUGHLY:
        _answered(ws)
        ws._part_roughly = _this(pc)
        for old in _all(ws):
            if old.part == "people" and old.who.same(_front(ws)) and _grown(old.marking, _marking(pc)):
                _drop(ws, old)  # this very thing. What else waits goes on waiting
        ws.invoke("go", None, None)
    elif one is not None and key == STOP:
        _drop(ws, one)
    elif one is not None:
        part = lacking(ws, one.part)
        if part is not None and part.press is not None and key == part.button:
            part.press()
        elif part is None:
            one.agreed = _marking(pc)
            if _free(ws, pc):
                pump(ws, at_once=True)  # else as soon as what is in the way is over
    ws.sync()


# Going on --------------------------------------------------------------------------------------------------------------


def pump(ws, at_once=False) -> None:
    """With every ``Workspace.sync``: what waits here goes on once its part has come and nothing is in the way. ``at_once``: they have
    just said so."""
    _select_came(ws)
    if not _all(ws):
        return
    pc, who, now = ws.bar.watcher.snapshot(), _front(ws), time.monotonic()
    if not pc.get("connected"):
        return
    free = _free(ws, pc)
    if not free:
        ws._part_busy = now
    calm = free and (at_once or now - getattr(ws, "_part_busy", now - CALM) >= CALM)
    for one in list(_all(ws)):
        here = one.who.same(who)
        if here and ws.bar.service.layers and one.part == "people":
            one.tried = _grown(one.marking, _marking(pc))  # they did not want to wait after all
        how = _marked_as(ws, one, pc) if here and calm and not one.reads else ""
        if how == "same":
            one.tried = False  # thrown away: the marking is still there
        if _closed(one, pc, now) or how in ("gone", "done") or (one.needs_them and here and ws.mode != one.tool):
            _drop(ws, one)
            if how == "gone" and one.part == "people":
                ws.notice(LOST)
        elif one.part == "people" and _given_up(ws, one.part):
            _drop(ws, one)
        elif calm and not one.reads and lacking(ws, one.part) is None:
            if how:
                _drop(ws, one)
                one.go(how)
                return
            if not here and not one.told:
                one.told = True
                ws.notice(ELSEWHERE.format(name=one.who.name), tone="ok")


def _closed(one: Waiting, pc, now) -> bool:
    tabs = [Picture(str(tab.get("name") or ""), tab.get("path") or "") for tab in pc.get("tabs") or ()]
    one.missing = None if any(one.who.same(tab) for tab in tabs) else one.missing or now
    return one.missing is not None and now - one.missing > GONE


def _marked_as(ws, one: Waiting, pc) -> str:
    """How what was selected then is found now: "same", or nothing has to be selected for it; "back", it is not selected any more, as
    after a result that was kept since, and has to be again; "done", the result that was kept was of this very thing; "gone", and nobody
    knows what it was; "" where something else is selected, and nobody but they can say what shall become of that."""
    now = _marking(pc)
    if now == one.marking:
        return "same"
    agreed = one.agreed is not None and now == one.agreed
    if one.part == "select":
        return "gone" if one.of_it and not now else "same" if agreed or not now else ""
    if one.tried and not _grown(one.marking, now):
        return "done"
    if now and getattr(ws, "_ran", None) == one.ran and _grown(one.marking, now):
        return "same"  # they have painted a little more of it
    return "gone" if not _fits(one, pc) else "back" if agreed or not now else ""


def _fits(one: Waiting, pc) -> bool:
    """Whether the marking is known and the picture is as large as it was: after a crop or an Expand it would come to lie elsewhere."""
    doc = pc.get("document") or {}
    return one.cut is not None and one.cut.size == (doc.get("width"), doc.get("height"))


def _free(ws, pc) -> bool:
    service = ws.bar.service
    chrome = pc.get("chrome") or {}
    return not (service.busy() or service.layers or ws.pending or ws.picks.busy or (ws.side is not None and not ws.side.pinned) or pc.get("waiting") or pc.get("unfinished")
                or pc.get("menuOpen") or pc.get("quickMask") or chrome.get("dialog") or ws.bar.tether.down(1, 2) is True  # Windows' codes of the mouse buttons
                or service._operation_lock.locked() or guide_card.leads(ws) or _writes(ws))


def _writes(ws) -> bool:
    """Whether somebody has written into a box of the tools just now."""
    words, now = tuple(draft.get() for draft in ws.drafts.values()), time.monotonic()
    before, since = getattr(ws, "_part_words", None) or (words, float("-inf"))
    if words != before:
        since = now
    ws._part_words = words, since
    return now - since < WRITING


def _select_came(ws) -> None:
    """Select's part has come: Pick goes on by itself in a Select that was opened without it, and what was said of a missing model is
    over on every tool."""
    told = getattr(ws, "_own_line", None)
    if told is not None and told.get("text") == engine_link.OWN_NO_SELECT_MODEL and lacking(ws, "select") is None and _has_select(ws):
        ws.told = ws.last_layout = None
    lacked, ws._select_lacked = getattr(ws, "_select_lacked", False), ws.mode == "select" and bool(canvas_start.select_lacks(ws))
    live = getattr(ws, "live", None)
    if lacked and not ws._select_lacked and ws.mode == "select" and live is not None and not live.on and live.why == "never":
        live.begin()


def _has_select(ws) -> bool:
    facts, setup = ws.bar.refresher.get(), canvas_start.setup_here(ws)
    if isinstance(facts, dict) and "select_model" in facts:
        return facts["select_model"] is True
    return setup is not None and setup.wish is not None and any(model in setup.wish.got for model in PARTS["select"])
