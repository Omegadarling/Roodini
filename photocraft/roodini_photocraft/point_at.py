# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Edit's "Point at it", for somebody who has written what they want and then learns that something has to be selected:
Select opens with Pick on, they click the thing in the picture (on macOS and Linux in the card's small preview), and Edit
is there again with their words. Remove's "or click on it" does the same: the thing they click is marked when they are back
there.

Where these words name a thing and the click lies on it, that thing is taken: "make the red leather jacket green" and a
click on the sleeve mean the jacket, not the woman who wears it (``named_thing``, ``wevisone.named_at``). For a moment the
picture shows what was taken, then Edit comes back and its line says so (``line``), with a button for what else the click
may have meant, and one to point at something else.

Meanwhile the tool that has asked stays lit, and its card shows only what this needs (``Workspace.serving``, canvas_click): it
is no visit to Select for the person. It is over with the first thing they have picked. It also ends without that, and their tool
is there again as it was: when they take another tool of PhotoCraft's, press Esc, or go to another picture. In Remove Shift adds
one thing after the other. Whoever does that in Edit, or presses Select in the row above, has Select as it always is."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

from PIL import Image

from . import canvas_say, edit_plan, named_thing, plain_background, quick_mask, whats_next
from .canvas_actions import BRUSHES
from .pick_queue import Pick, Told, only_picks
from .selection_advice import picture_key
from .selection_description import surroundings

# "Put a hat on the man": the box is around him. "Put a vase on the table" names a place like any other.
_ONTO = re.compile(r"\b(?:to|on|onto|over|around) (?:the|his|her|its|their|my|our|this|that) (?!(?:[\w-]+ )?(?:floor|ground|table|wall|grass|lawn|meadow|field|sand|beach|street|road|path|"
                   r"water|lake|sea|river|sky|shelf|desk|counter|roof|hill|left|right|side|corner|edge|top|bottom|foreground|background|scene|photo|picture|image|room)\b)\w", re.IGNORECASE)
# "Put him in a suit", "place the mug on a wooden table": who is there already is looked for in the box.
_THERE_ALREADY = re.compile(r"\b(?:put|place|set) (?:him|her|them|me|us|it|the|this|that|these|those|his|its|their|my|our)\b", re.IGNORECASE)
WORDS = "Click what you want to change, or drag a box around it. Edit then goes on."
GOES = "Click what should go, or drag a box around it. Remove then goes on."
GO, MORE = "Click what should go, or drag a box around it.", "Click what else should go, or press Remove it."
CLICKED, WHOLE = "It is selected.", {"person": "The whole person is selected.", "all": "All of it is selected."}
AROUND, ALL_BUT = "the background", "Everything but {thing} is selected."  # what Select is asked for, and what Edit says then
MOMENT = 1.2  # seconds what was taken is there to be seen, before Edit's card stands beside it again
LATE = 1.5  # seconds PhotoCraft's new selection may take to show in the watcher's look
PATIENCE = 6.0  # seconds a Discard may take before the results are gone and one can point at something


@dataclass
class Taken:
    """What "Point at it" has taken, for Edit's line."""

    key: str  # the document key as long as it is selected
    text: str
    other: tuple | None = None  # selection.Outcome.other
    pick: Pick | None = None  # the other one was pressed: that is on its way
    there: Image.Image | None = None  # where the thing lies that was taken by its name (selection.Outcome.there)
    around: bool = False  # all around a thing is selected, and not the thing


def named(ws, at=None, depth: int = 0) -> str:
    """What a click ``at`` a place of the picture (shares of its size) means by the words that wait in Edit, while somebody
    points at it for them, or "". With the slider on a part (``depth``) the part that is lit is meant, whatever the words
    say; and on a thing that was taken by its name, and was not what they wanted, the click means what a click means."""
    from .canvas_select_bar import seen

    memory = seen(ws)
    if memory.pointing is None or _for(ws) != "fill" or depth or (at is not None and _lies_at(memory.taken_before, at)):
        return ""
    words = named_thing.name(ws.drafts["fill"].get()) or ""
    return "" if "background" in words or surroundings(words) is not None else words


def _lies_at(thing, at) -> bool:
    if thing is None:
        return False
    return thing.getpixel(tuple(max(0, min(side - 1, int(share * side))) for share, side in zip(at, thing.size, strict=True))) >= 128


def selected(outcome) -> str:
    """What was taken by the name it has in Edit's words, as a sentence."""
    return f"{outcome.named[:1].upper()}{outcome.named[1:]} {'are' if named_thing.several(outcome.named) else 'is'} selected."


def _for(ws) -> str:
    """The tool they point at something for: "fill" or "remove"."""
    return getattr(ws, "_pointing_for", "") or "fill"


def _more(ws) -> bool:
    return getattr(ws, "_pointing_more", False) is True


def words(ws) -> str:
    """What Select's line says meanwhile."""
    if getattr(ws, "serving", "") == "remove":
        return MORE if _more(ws) and ws.bar.watcher.snapshot().get("selection") else GO
    return GOES if _for(ws) == "remove" else WORDS


def picture(ws):
    """The picture in front."""
    return picture_key(ws.bar.watcher.snapshot())


def changes(ws, mode) -> None:
    """Another tool opens, or this one anew (Workspace.navigate). Select has been asked for by ``_serve`` alone; whoever presses it
    in the row has all of it, and points at nothing for another tool."""
    from .canvas_select_bar import gone_on, seen

    gone_on(ws)
    if (getattr(ws, "serving", "") or seen(ws).pointing is not None) and _more(ws):
        ws.bar.select_view_panel.operation = "replace"  # what somebody picks in Select next is a new thing again
    ws.serving, ws._serve = getattr(ws, "_serve", "") if mode == "select" else "", ""
    seen(ws).pointing, ws._pointing_over, ws._pointing_lacks, ws._pointing_on = None, False, False, False


def whole_select(ws) -> None:
    """They go on in Select, with all that belongs to it."""
    if getattr(ws, "serving", ""):
        ws.serving, ws.last_layout = "", None
        ws.bar.call_soon(ws.sync)


def points_in(ws, picture) -> bool:
    """Whether one points at something in this very picture now."""
    pointing = getattr(getattr(ws, "_select_seen", None), "pointing", None)
    return pointing is not None and pointing[0] == picture


def _back(ws, tool) -> None:
    """Nothing was picked: the tool that has asked is there again. After Esc as if they had opened it; a tool of PhotoCraft's they
    have taken stays in their hand. While something else is under way no tool can be opened: then with one of the next looks."""
    service = ws.bar.service
    if not (ws.active and ws.mode == "select" and ws.serving == tool and getattr(ws, "_pointing_over", False)):
        return
    if ws.pending or service.layers or (service.busy() and not only_picks(ws)):
        return
    by_esc = getattr(getattr(ws, "live", None), "why", "") == "" and ws.bar.watcher.snapshot().get("document")
    (ws.open_tool if by_esc else ws.navigate)(tool)


def _lacks(ws, live) -> bool:
    """Whether Pick is off because Select lacks something, and not because they have ended it: the card's own line says what, with the
    button that gets it. Once it is there the picture answers by itself, for this card has no Pick."""
    from .canvas_start import select_lacks

    if not getattr(ws, "serving", "") or getattr(ws, "_pointing_on", False):
        return False
    if select_lacks(ws):
        ws._pointing_lacks = True
    elif getattr(ws, "_pointing_lacks", False):
        ws.bar.call_soon(_has_come, ws)
    return getattr(ws, "_pointing_lacks", False)


def _has_come(ws) -> None:
    if getattr(ws, "_pointing_lacks", False) and ws.active and ws.mode == "select" and ws.serving:
        ws._pointing_lacks = False
        ws.live.begin()
        ws.sync()


def background(ws) -> None:
    """Edit's button The background: Select looks for all that is around the main thing, as for these words typed there, and Edit goes
    on. A click behind the cat takes the piece of wall that it hits. Where Select lacks a part its own line says so."""
    begin(ws, around=True)


def begin(ws, tool="fill", before_this=None, more=False, around=False) -> bool:
    """``tool``: what goes on with it, "fill" or "remove". ``before_this``: the thing that was taken by its name, where they want
    something else (``Taken.there``). ``more``: it comes to what is marked already. ``around``: Select looks for the background at once.
    False: Select could not be opened."""
    from . import part_wait  # as below
    from .canvas_select_bar import seen  # the bar calls ``follow``: imported here, not at the top
    from .canvas_start import select_lacks

    if part_wait.hold(ws, "select", tool, lambda _how: begin(ws, tool, before_this, more, around), needs_them=not around):
        ws.sync()  # their words stay in sight, and the line says when it goes on
        return False
    pc = ws.bar.watcher.snapshot()
    before = picture_key(pc), pc.get("selection"), ws.picks.told
    seen(ws).taken, seen(ws).taken_before = None, before_this
    ws._pointing_after, ws._gathers = _made(ws), False
    # Remove's brush goes back to PhotoCraft a moment after Select has opened: that is not the brush they take instead.
    ws._pointing_brush = getattr(getattr(ws.bar.service, "lent", None), "use", "") in BRUSHES
    ws._serve = tool if ws.slim() else ""  # elsewhere the older card is there, with its preview
    opened = ws.open_tool("select")
    ws._serve = ""
    if opened:
        seen(ws).pointing, ws._pointing_for, ws._pointing_more = before, tool, more
        ws.bar.select_view_panel.operation = "add" if more else "replace"  # one thing is meant, whatever PhotoCraft's own tool is set to
        ws.sync()
        if around:
            if not select_lacks(ws) or part_wait.came(ws, "select"):
                ws.picks.add(Pick("describe", words=AROUND))
                ws.sync()
        elif not ws.slim():  # macOS, Linux: nothing lights up on the picture, and the thing is clicked in a small preview
            ws._pick_tool = "click"
            ws.panel("refine")
    return bool(opened)


def _made(ws):
    """What became of the last thing that was selected, also from the small preview, whose pick is a job of its own and none of the
    line of picks (selection.Outcome)."""
    return getattr(getattr(ws.bar.service, "selection", None), "outcome", None)


def as_drawn(ws, kind, target) -> bool:
    """Whether a box is the very place that was meant, and not drawn around something: Edit has sent them here, and what they wrote
    adds something new. On an empty floor there is nothing to find, and looking for it took nine seconds. "Put the mug on black" and
    "add sunglasses to the man" are said of a thing that is there: that is looked for, with Use the box itself beside it."""
    from .canvas_select_bar import seen

    if kind != "box" or not target or seen(ws).pointing is None:
        return False
    left, top, right, bottom = target
    words = ws.drafts["fill"].get()
    if _for(ws) != "fill" or plain_background.wish(words) is not None or _ONTO.search(words) or _THERE_ALREADY.search(words):
        return False
    return edit_plan._intent(words, abs((right - left) * (bottom - top))) == "add"


def add_more(ws, behind, picture) -> None:
    """What is marked stays, ``behind`` (a ``Cut``, or None) goes along in ``picture`` and in no other, and Remove is there again with
    all of it. Where nothing is known to stand there they click it. For a removal whose results have something new in them, because more
    of the kind stands there (canvas_results, Mark them; ``Service.mark_behind``)."""
    if not begin(ws, "remove", more=True):
        return
    if behind is not None:  # as Select adds what hangs on a thing: no model is asked, and Undo takes it back
        ws.picks.add(Pick("parts", "add", lit=behind, picture=picture))
    ws.sync()


def follow(ws, memory, pc) -> None:
    """From every look of the bar (canvas_select_bar.look)."""
    if memory.pointing is None:
        if getattr(ws, "_pointing_over", False):
            ws.bar.call_soon(_back, ws, ws.serving)
        return
    picture, before, told = memory.pointing
    if memory.holder != "brush":
        ws._pointing_brush = False
    elif getattr(ws, "_pointing_brush", False) and ws.mode == "select":
        return
    live, last = getattr(ws, "live", None), ws.picks.told
    if live is not None and (live.on or getattr(live, "picking", False)):
        ws._pointing_on = True
    if (ws.mode != "select" or picture_key(pc) != picture or memory.holder == "brush"
            or (live is not None and not live.on and not getattr(live, "picking", False) and not _lacks(ws, live))):
        memory.pointing = None
        if ws.mode == "select" and getattr(ws, "serving", ""):
            ws._pointing_over = True
            ws.bar.call_soon(_back, ws, ws.serving)
        return
    if ws.picks.busy or ws.bar.service.busy():
        return
    if last is not None and last is not told and last.kind != "done" and getattr(last.pick, "words", "") == AROUND:
        memory.pointing = None  # Select's line says how to go on now, and a click on the thing itself is not what Edit waits for
        whole_select(ws)
        if last.kind == "nothing" and not ws.slim():
            ws.bar.call_soon(_show_preview, ws)  # that line speaks of it
        return
    if not pc.get("selection"):
        return
    picked = last is not None and last is not told and last.kind == "done"
    made = _made(ws)
    if not picked and made is not None and made is not getattr(ws, "_pointing_after", None) and made.key == pc.get("documentKey"):
        last, picked = Told("done", None, made), True  # in the small preview
    several = picked and (last.pick or last.outcome).operation != ("add" if _more(ws) else "replace")
    if getattr(ws, "serving", "") == "remove" and (several or ws._gathers or (picked and last.pick is not None and last.pick.held)):
        # With Shift one after the other, or Alt, as many as they like: Remove it stands right there, and they say when it is enough.
        if picked and last.outcome.key == pc.get("documentKey"):
            memory.pointing, ws._pointing_after = (picture, pc["selection"], last), made
            ws._pointing_more = ws._gathers = True
            ws.bar.select_view_panel.operation = "add"
            ws.clicked = picture
        return
    if several:
        memory.pointing = None  # they are putting several things together
        whole_select(ws)
    elif pc["selection"] != before or (picked and last.outcome.key == pc.get("documentKey")):
        memory.pointing = None
        # After this look: opening Edit takes the bar away that is looking.
        ws.bar.call_soon(_show, ws, picture, last if picked else None)


def _show_preview(ws) -> None:
    """The older card's small preview, with its arrow in the hand: what is clicked there is selected."""
    if ws.active and ws.mode == "select" and not ws.slim() and ws.side is None:
        ws._pick_tool = "click"
        ws.panel("refine")


def _show(ws, picture, told) -> None:
    """What was taken is seen for a moment, and then Edit is there again. In Remove it is seen in pink anyway."""
    if MOMENT and told is not None and told.pick is not None and _for(ws) == "fill":
        ws.bar.root.after(round(MOMENT * 1000), go_on, ws, picture, told)
    else:
        go_on(ws, picture, told)


def go_on(ws, picture, told=None) -> None:
    """Edit again, with the cursor behind the words, or Remove, unless they have gone elsewhere in that moment."""
    from .canvas_select_bar import seen

    if not ws.active or ws.mode != "select" or picture_key(ws.bar.watcher.snapshot()) != picture:
        return
    memory, last = seen(ws), ws.picks.told
    if told is not None and told.pick is not None and (ws.picks.busy or last is not told):
        if ws.picks.busy or (last is not None and last.kind != "done"):  # another click, for it was the wrong thing
            memory.pointing = picture, ws.bar.watcher.snapshot().get("selection"), told
        elif last.pick is None or last.pick.operation == ("add" if _more(ws) else "replace"):
            _show(ws, picture, last)
        return
    tool = _for(ws)
    found = told.outcome if told is not None else None
    if tool == "fill" and found is not None:
        text = selected(found) if found.named else ALL_BUT.format(thing=found.around) if found.around else CLICKED
        memory.taken = Taken(found.key, text, found.other, there=found.there, around=bool(found.around and not found.named))
    if _more(ws):
        ws.bar.select_view_panel.operation = "replace"  # what somebody picks in Select next is a new thing again
    if tool == "remove":
        ws.clicked = picture  # Remove's row has a button for the next thing (next_step.ONE_MORE)
    if ws.open_tool(tool) and tool == "remove":
        from .next_step import take_brush, wanted  # it calls ``begin``: imported here, not at the top

        if wanted(ws, ws.bar.watcher.snapshot()):
            take_brush(ws)  # with it PhotoCraft shows in pink what is marked, and they can add what the click has missed


def line(ws, memory, pc):
    """What Edit's line says of what was taken, as long as that is selected, or None (canvas_select_bar.line). Where results
    went for this (``instead``) the line that offers Bring back stands in Select until something is clicked, and then its
    button here: whoever regrets it finds the way back at every step."""
    aside = ws.told if ws.told is not None and ws.told is memory.went else None
    if ws.mode == "select" and memory.pointing is not None and aside is not None:
        return {**aside, "close": lambda: setattr(ws, "told", None)}
    taken = memory.taken
    if taken is None or ws.mode != "fill":
        return None
    told = ws.picks.told
    if taken.pick is not None and told is not None and told.pick is taken.pick:
        taken.pick = None
        if told.kind == "done":
            taken.key, taken.text, taken.other = told.outcome.key, WHOLE[taken.other[0]] if taken.other else taken.text, None
    if ws.picks.busy or taken.pick is not None:
        return None
    if taken.key != pc.get("documentKey"):
        if told is None or told.outcome is None or told.outcome.key != taken.key or time.monotonic() - told.at > LATE:
            memory.taken = None  # they have selected something else, or changed the picture
        return None
    actions = (*(("plain",) if taken.around else ()), *((taken.other[0],) if taken.other else ()), "else", *(("bring",) if aside is not None else ()))

    def close():
        memory.taken = None
        if aside is not None and ws.told is aside:
            ws.told = None  # they have read of both, or the results are back

    return {**canvas_say.told(taken.text, tool="fill", actions=actions), "close": close}


def act(ws, key) -> None:
    """One of the buttons: "person" or "all" takes that instead, "else" points once more, "plain" makes all that is selected white."""
    from .canvas_select_bar import blocked, seen

    memory = seen(ws)
    if key == "plain":  # as Put it on white does (canvas_start.on_plain)
        pc = ws.bar.watcher.snapshot()
        why = blocked(ws, pc) or quick_mask.reason(pc) or (whats_next.WAIT if ws.picks.busy else "")
        if why:
            ws.notice(why)
            return
        ws.picks.add(Pick("blank", tool="fill", colour=(plain_background.WHITE, "white")))
        ws.sync()
        return
    if key in ("person", "all"):
        if memory.taken is not None and memory.taken.other is not None:
            memory.taken.pick = Pick("parts", lit=memory.taken.other[1], tool="fill")
            ws.picks.add(memory.taken.pick)
            ws.sync()
    else:
        there = memory.taken.there if memory.taken is not None else None
        begin(ws, before_this=memory.taken_before if there is None else there)


def instead(results) -> None:
    """Point at it, under the ``results`` (canvas_results) of an edit of the whole photo: they go, and can be brought back as
    after any Discard, and one points at the thing for the same words."""
    results.act("none")
    if results.pending:
        _after_results(results, time.monotonic() + PATIENCE)


def _after_results(results, until) -> None:
    """Once the Discard has said how it went: until then Edit is in use, and the line with Bring back belongs to it."""
    ws = results.card.ws
    if not results.pending and not ws.bar.service.layers and not ws.bar.service.busy():
        from .canvas_select_bar import seen

        seen(ws).went = ws.told if ws.told is not None and "bring" in ws.told["actions"] else None
        begin(ws)
    elif time.monotonic() < until:
        ws.bar.root.after(100, _after_results, results, until)
