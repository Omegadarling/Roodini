# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The words speak of the cat, and the skateboard is selected.

He had pointed at the skateboard, did not like what came of it, and wrote "gold chain on the cat". The skateboard was still selected: three
pictures without a chain, a minute later, and not a word. So where a run of Edit names a thing (``thing``) and the selection was made for
something else, that thing is looked for first (``holds``). Where the two hardly overlap the card asks, over Run: one button selects
what the words say, the other one keeps the selection, and the run goes on with either. What Roodini itself had selected for earlier
words gives way without a question, and a notice says so.

It is not asked of a selection drawn by hand, which nobody has given a name, nor of one that was picked just now for these words, nor
twice about the same thing. The thing is looked for once the words have rested for a moment, so that the answer is mostly there when the
button is pressed. A press that comes earlier waits for it, up to LIMIT seconds: on a shared computer the edit would wait behind the same
jobs. A second press runs at once. Where nothing is found, or the computer of Select does not answer, the run goes on as it always did."""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from PIL import Image, ImageChops

from . import canvas_start, edit_plan, marked, named_thing
from .howto import hint
from .pick_queue import Pick
from .selection_advice import all_selected, picture_key
from .selection_cache import Cut

LIMIT = 40.0  # seconds
QUIET = 1.2  # seconds after the last letter
LONG = 5.0  # seconds after which a waiting press is told how to go on without it
REST = 0.5  # seconds after the question has come in which a press is not meant for it
HARDLY = 0.1  # of the smaller of the two: a thing and a part of it, either way round, have all of that in common
SMALL = 512  # pixels of the longer side on which they are compared
# "gold chain on the cat": the new thing comes onto one that is there.
_ONTO = re.compile(r"\b(?:on|onto|to|around) (?=(?:the|this|that|my|our|his|her|their|its) )")
LOOKING, ASKS = "Looking for {thing}…", "You wrote {thing}, but something else is selected."
AGAIN = "Press Run edit again to go on without that."
SELECT, KEEP = "Select {thing}", "Keep this selection"
TAKEN = "{thing} {is_} selected now, as you wrote."


@dataclass
class Memory:
    """What is known of the selection there is now (``Workspace._meant``)."""

    same: tuple = ()  # which one it is (marked.Known.same)
    words: str = ""  # what stood in Edit's box as it was made, and what has run with it since
    own: bool = False  # Roodini has made it for those words
    serial: int = 0  # the last job then
    answers: dict = field(default_factory=dict)  # (the selection, a thing): its Cut where that is something else, None where all is well
    asking: tuple | None = None  # (the selection, the thing) that is looked for now
    goes_on: Callable[..., Any] | None = None  # the run that waits for the answer
    pressed: float = 0.0  # since when
    said: str = ""  # with these words
    typed: tuple = ("", 0.0)  # the words in the box, and since when
    awaits: bool = False  # a look at whether they rest is on its way
    chose: Pick | None = None  # the next selection is the one that this makes for the words (``_select``)


def _memory(ws: Any) -> Memory:
    found = getattr(ws, "_meant", None)
    if not isinstance(found, Memory):
        found = ws._meant = Memory()
    return found


def thing(words: str) -> str:
    """The thing of the photo that the run of ``words`` is about, "the cat", or "" where they leave it open."""
    said = " ".join(words.casefold().replace("’", "'").split())
    name = named_thing.name(said)
    if name is None:
        from .point_at import _THERE_ALREADY

        heads = edit_plan._WORD.findall(said)
        if len(said) > 400 or edit_plan._lettered(said) or named_thing.CHANGES.intersection(heads) or _THERE_ALREADY.search(said):
            return ""
        onto = list(_ONTO.finditer(said))
        if onto and named_thing.OWNER.intersection(edit_plan._WORD.findall(said[:onto[0].start()])):
            return ""  # "move the cat to the sofa", "the man on the bench should smile": that one is meant, and not where it is
        places = [named_thing._after(edit_plan._WORD.findall(said[at.end():])) for at in onto]
        places = [found[0] for found in places if found is not None]
        name = places[0] if len(places) == 1 and _head(places[0]) not in PLACES else None
    return "" if name is None or "background" in name else name


# Something new comes onto these beside whatever is selected, or they are no thing at all.
PLACES = {"floor", "ground", "table", "wall", "grass", "lawn", "meadow", "field", "sand", "beach", "street", "road", "path", "water", "lake",
          "sea", "river", "sky", "shelf", "desk", "counter", "roof", "hill", "left", "right", "side", "corner", "edge", "top", "bottom",
          "foreground", "scene", "photo", "picture", "image", "room", "horizon", "sidewalk", "pavement", "stage", "distance", "front", "back", "middle",
          "center", "centre"}


def _head(name: str) -> str:
    return name.split(" of ")[0].split()[-1]


def look(ws: Any, pc: dict) -> None:
    """At every look of the bars (canvas_select_bar.look): another selection is there."""
    known = marked.known(getattr(ws.bar.service, "bridge", None), pc)
    memory, same = _memory(ws), known.same if known is not None else ()
    if getattr(ws, "mode", "fill") != "fill":
        memory.goes_on = None  # a run that waited does not begin after they have been elsewhere
    told = ws.picks.told if memory.chose is not None else None
    if told is not None and told.pick is memory.chose and told.kind != "done":
        memory.chose = None  # it has selected nothing
    from .canvas_select_bar import seen

    done = seen(ws).done
    named = done is not None and bool(done.named) and done.key == pc.get("documentKey")
    if same == memory.same:
        memory.own = memory.own or named  # the pick says so a moment after the watcher has seen what it selected
        return
    drafts = getattr(ws, "drafts", None)
    words = drafts["fill"].get().strip() if isinstance(drafts, dict) and "fill" in drafts else ""
    memory.same, memory.words, memory.asking, memory.goes_on = same, words, None, None
    memory.own = same != () and (memory.chose is not None or named)
    if same:  # PhotoCraft has nothing selected for a moment while a pick goes in
        memory.chose = None
    memory.serial = ws.bar.service.state.snapshot().get("serial", 0)


def holds(ws: Any, pc: dict, words: str, goes_on: Callable[..., Any]) -> bool:
    """Run edit was pressed: whether the run of ``words`` waits until the thing they name was looked for, or for an answer.
    ``goes_on`` starts it again, with the words it is given, or with those that stand in the box then."""
    look(ws, pc)
    memory, name = _memory(ws), thing(words)
    about, now = (memory.same, name), time.monotonic()
    if about not in memory.answers and not _in_doubt(ws, pc, memory, name):
        memory.words = f"{memory.words}\n{words.strip()}"  # the selection has served for these, too
        return False
    if (found := memory.answers.get(about)) is not None:
        if memory.own:
            memory.answers[about] = None
            _select(ws, name, found, lambda: goes_on(words))
            ws._good_news(TAKEN.format(thing=name[:1].upper() + name[1:], is_="are" if named_thing.several(name) else "is"))
        return True  # else the question stands there
    if about in memory.answers:
        return False
    if memory.asking == about and memory.goes_on is not None:
        if now - memory.pressed < 1.0:
            return True  # many people double-click everything
        memory.answers[about], memory.asking, memory.goes_on = None, None, None
        return False
    memory.goes_on, memory.pressed, memory.said = goes_on, now, words
    if memory.asking != about:
        _look_for(ws, memory, about)
    ws.sync()
    return True


def _in_doubt(ws: Any, pc: dict, memory: Memory, name: str) -> bool:
    """Whether the selection may have been made for something else than ``name``: it has served for other words, or a job has run since,
    and that thing was not named then."""
    if not name or not memory.same or all_selected(getattr(ws.bar.service, "bridge", None), pc):
        return False
    later = ws.bar.service.state.snapshot().get("serial", 0) != memory.serial
    named = re.search(rf"\b{re.escape(_head(name))}\b", memory.words.casefold()) is not None
    return bool(memory.words or later) and not named and not canvas_start.select_lacks(ws)


def _look_for(ws: Any, memory: Memory, about: tuple) -> None:
    """Look for the thing off Tk's thread."""
    memory.asking = about
    began, picture = time.monotonic(), picture_key(ws.bar.watcher.snapshot())

    def gone() -> bool:
        return memory.asking != about or not ws.active or time.monotonic() - began > LIMIT

    def run() -> None:
        service, found = ws.bar.service, None
        try:
            found = service.look_for(about[1], picture, gone)
        except Exception as err:  # noqa: BLE001 - nothing was found, or the computer did not answer: the run goes on
            service.app.log.info("edit: what the words name was not looked for to the end: %s", err)
        ws.bar.call_soon(_looked, ws, about, found, time.monotonic() - began)

    threading.Thread(target=run, name="Roodini what the words mean", daemon=True).start()


def _looked(ws: Any, about: tuple, found: Cut | None, took: float) -> None:
    memory = _memory(ws)
    if memory.asking != about:
        return
    goes_on, memory.asking, memory.goes_on = memory.goes_on, None, None
    known = marked.known(ws.bar.service.bridge, ws.bar.watcher.snapshot())
    if known is None or known.same != about[0]:
        return
    share = None if found is None else common(known.cut, found)
    ws.bar.service.app.log.info("edit: looked for what the words name in %.1f s: %s", took, "nothing" if share is None else f"{share:.0%} in common with what is selected")
    memory.answers[about] = None if share is None or share >= HARDLY else found
    if goes_on is not None and ws.active and ws.mode == "fill" and thing(ws.drafts["fill"].get()) == about[1]:
        if memory.answers[about] is None or memory.own:
            goes_on(memory.said)  # what they write meanwhile is for the next run, as behind a pick
        else:
            memory.goes_on = goes_on  # it waits for the answer
    ws.sync()
    if memory.answers[about] is not None and not memory.own and ws.main is not None and ws.main.name == "fill":
        ws.main.settle(REST)  # Keep this selection stands where Run edit was: a press that was on its way there is no answer


def _select(ws: Any, name: str, found: Cut, goes_on: Callable[[], Any] | None) -> None:
    """Select what the words say. A run that has been pressed goes on once it is selected (Workspace._after_picks)."""
    from .canvas_select_bar import seen
    from .point_at import Taken

    pick = _memory(ws).chose = Pick("parts", lit=found, tool="fill")
    said = f"{name[:1].upper()}{name[1:]} {'are' if named_thing.several(name) else 'is'} selected."
    seen(ws).taken = Taken(ws.bar.watcher.snapshot().get("documentKey") or "", said, pick=pick)
    ws.picks.add(pick)
    if goes_on is not None:
        goes_on()
    ws.sync()


def line(ws: Any, words: str, pc: dict) -> canvas_start.Missing | None:
    """What stands over Run: that the thing is looked for, once Run was pressed, and the question. From every look of the card, and so it
    also sees when the words rest."""
    memory, name, now = _memory(ws), thing(words), time.monotonic()
    about = memory.same, name
    if memory.typed[0] != words:
        memory.typed = words, now
    if not name or not memory.same:
        return None
    if memory.asking == about:
        if memory.goes_on is None:
            return None
        looking = LOOKING.format(thing=name)
        return canvas_start.Missing(f"{looking} {AGAIN}" if now - memory.pressed > LONG else looking, calm=True)
    if (found := memory.answers.get(about)) is not None:
        known = marked.known(getattr(ws.bar.service, "bridge", None), pc)
        if memory.own or known is None or known.same != memory.same:
            return None  # what Roodini has selected itself gives way at the press

        def select() -> None:
            goes_on, memory.goes_on, memory.answers[about] = memory.goes_on, None, None
            _select(ws, name, found, goes_on)

        return canvas_start.Missing(ASKS.format(thing=name), SELECT.format(thing=name), select, hint("edit.select"), tone="go", anyway=KEEP)
    if about not in memory.answers and not ws.bar.service.busy() and not ws.bar.service.layers and _in_doubt(ws, pc, memory, name):
        if now - memory.typed[1] >= QUIET:
            if ws.keys._writes():  # else they are at the picture, and reading it could end a lasso: the press looks for it then
                _look_for(ws, memory, about)
        elif not memory.awaits:
            memory.awaits = True
            ws.bar.root.after(round(QUIET * 1000) + 50, _rested, ws)
    return None


def _rested(ws: Any) -> None:
    _memory(ws).awaits = False
    if ws.active:
        ws.sync()


def kept(ws: Any, words: str) -> None:
    """Keep this selection was pressed: it is not asked again."""
    memory = _memory(ws)
    memory.answers[memory.same, thing(words)] = None
    memory.goes_on = None


def common(one: Cut, other: Cut) -> float:
    """How much of the smaller one both have, as a share."""
    size = one.size
    scale = SMALL / max(size)
    size = max(1, round(size[0] * scale)), max(1, round(size[1] * scale))
    masks = [cut.image().resize(size, Image.Resampling.BILINEAR).point(lambda level: 255 if level >= 128 else 0) for cut in (one, other)]
    both = ImageChops.darker(*masks).histogram()[255]
    return both / max(1, min(mask.histogram()[255] for mask in masks))
