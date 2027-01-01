# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What becomes of a Keep: whether it still stands, and whether PhotoCraft has saved the picture since.

The line after a Keep says that the photo's file is as it was and that the new version is not saved yet (canvas_save). It
stands there for as long as somebody goes on working, and in that time both can stop being true: an Undo takes the result
back, Ctrl+S writes it into the very file. ``Kept.look`` follows the looks at PhotoCraft that are made anyway, on the
watcher's thread, and asks PhotoCraft nothing. Every picture has its own (pictures.Picture), and all of them are followed:
the line about each waits until that picture is in front again."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .bridge import _tab_path, flat_tree, history_steps, layer_ids
from .pictures import Picture
from .save_picture import stamp
from .selection import PICK_STEPS, SELECT_AND_MASK, selection_only

BENIGN = frozenset(PICK_STEPS)  # steps that leave the picture as it is, also the one of Roodini's menu entry, which goes at once


@dataclass
class Kept:
    """A Keep, or a cut-out, which is a step like it (``Service.last_keep``)."""

    name: str  # its picture's tab
    results: frozenset[int] = frozenset()  # the layers that were kept
    others: frozenset[int] = frozenset()  # the results that were taken out: they are there again once the Keep is undone
    history: tuple[str, ...] = ()  # its picture's History then
    path: str = ""  # its file as PhotoCraft names it, "" where it names none
    stamp: tuple[int, int] | None = None  # that file, then
    untouched: bool = True  # the photo's own file was still as the run had found it, and no Save has replaced it since
    undone: bool = False  # an Undo has taken the Keep back
    saved: str = ""  # the name of the file PhotoCraft has saved the picture in since
    before: Kept | None = None  # of a cut-out: the Keep it was made after, which counts again once the cut-out is undone
    by_ai: bool = True  # AI has made what was kept: not so a cut-out, or a patch
    soft: bool = False  # a removal drawn smaller than the photo, or one that looks blurry: its line says once what helps (canvas_save)
    way: str = ""  # the method of the one removal that was kept (pictures.Picture.way)
    picture: Picture | None = field(default=None, repr=False)
    joined: bool = field(default=False, repr=False)  # the kept layers have become one with the photo (Flatten Image)

    @property
    def kept(self) -> frozenset[int]:
        """The layers of the results that were kept last: a cut-out is none."""
        return self.before.kept if self.before is not None else self.results

    def look(self, view: dict[str, Any], front: Picture | None) -> None:
        """``view``: a ``ui.inspect`` reply; ``front``: the picture in front in it (pictures.Pictures.look)."""
        if self.picture is None:
            return
        self.name = self.picture.name  # Save As has given it another one
        session, there = view.get("session") or {}, None  # whether the kept layers are in the picture, where that can be seen
        tabs = [tab for tab in session.get("documents") or [] if isinstance(tab, dict)]
        if self.picture is front:
            tab, ids = next(tab for tab in tabs if tab.get("index") == session.get("active")), layer_ids(view["document"].get("layers"))
            there = bool(self.results & ids)
            self._follow(view["document"].get("history"), there, ids)
        else:
            tabs = [tab for tab in tabs if self.picture.same(Picture(str(tab.get("name") or ""), _tab_path(tab) or ""))]
            tab = tabs[0] if len(tabs) == 1 else None
        path = _tab_path(tab) if tab is not None else None
        if path and tab.get("dirty") is False and not self.undone and not self.saved:
            now = stamp(path)
            if now is not None and (path.casefold(), now) != (self.path.casefold(), self.stamp):
                self.saved = Path(path).name
            elif there is False:  # as its file is, and the file is as it was: Revert
                self.undone = True

    def _follow(self, now: Any, there: bool, ids: set[int]) -> None:
        """``now``: the picture's History; ``ids``: the layers it has."""
        if not isinstance(now, list) or not self.history:
            return
        if history_steps(list(self.history), now) is not None:
            if there:
                self.undone = self.joined = False  # as it was, with something done since, or after a Redo
            else:
                self.joined = not self.undone  # they have become one with the photo, and the Keep stands as it did
        elif self.joined:  # undone together with that; or so much was done since that the Keep has left the History, a full one
            self.undone = self.undone or any(now == list(self.history[at:at + len(now)]) for at in range(len(self.history)))
        else:  # the layers tell, however short the History is by now
            self.undone = not there or not self.others.isdisjoint(ids)


def _states(doc: dict[str, Any]) -> tuple[list[tuple[int, str]], int] | None:
    """(the states of a picture's History, each with PhotoCraft's own number and the name of the step that led to it, which of them
    the picture is in now), those an Undo has left for a Redo with them. None where PhotoCraft gives them no numbers (before 0.25).

    Tried with 0.25: no number comes twice. A Redo leads to the number that was there, the same step made anew to another one. A
    full History loses its oldest. A click on a layer, and an eye that is no step, leave it as it is."""
    told = doc.get("historySelection")
    rows = [row for row in (told.get("rows") if isinstance(told, dict) else None) or () if isinstance(row, dict)]
    at = next((i for i, row in enumerate(rows) if row.get("current") is True), None)
    try:
        return None if at is None else ([(int(row["stateId"]), str(row.get("label"))) for row in rows], at)
    except (KeyError, TypeError, ValueError):
        return None


def _alike(rows: list[tuple[int, str]], at: int, doc: dict[str, Any], known: set[int], gaps: bool = False) -> set[int]:
    """``known`` and the states of ``rows`` that show the same picture, as nothing but selections lies between them. ``gaps``: also where
    states between two of them are missing. They were undone, as a rule, but one can be taken out of the middle as well."""
    found, last = set(known), len(rows) - 1

    def only_selects(i):
        (number, label), before = rows[i], rows[i - 1][0]
        if label == SELECT_AND_MASK and not (i == at and doc.get("hasSelection")):  # as in selection_only
            return False
        return label in BENIGN and (gaps or number - before == 1)

    for i in (*range(1, last + 1), *range(last, 0, -1)):
        if (rows[i][0] in found or rows[i - 1][0] in found) and only_selects(i):
            found |= {rows[i][0], rows[i - 1][0]}
    return found


def _eyes(doc: dict[str, Any]) -> frozenset:
    """The layers that are switched on. PhotoCraft can be told to leave that out of its History."""
    return frozenset(row.get("id") for row in flat_tree(doc.get("layers")) if row.get("visible") is not False)


@dataclass(frozen=True)
class Moment:
    """How a picture stood when it was read for its file."""

    states: frozenset[int] = frozenset()  # the states that show it as it was then; none where PhotoCraft gives no numbers
    revision: Any = None
    steps: int = 0  # in its History
    eyes: frozenset = frozenset()
    line: bool = True  # each state of its History was made from the one before it (layer_steps.may_branch)

    @classmethod
    def of(cls, doc: dict[str, Any], line: bool = True) -> Moment:
        """``doc``: its ``document.inspect``."""
        found = _states(doc)
        now = {found[0][found[1]][0]} if found else set()
        states = _alike(*found, doc, now) if found and line else now
        return cls(frozenset(states), doc.get("revision"), len(doc.get("history") or ()), _eyes(doc), line)


@dataclass
class Saved:
    """A file Save a picture… has written (``Service.last_save``): its line holds as long as the picture is still the one in that
    file.

    The names of the steps alone do not tell that: a removal that was undone and another one are called the same, and in a full
    History so is every stroke. PhotoCraft's numbers of the states do (``_states``). Where there are none, only a picture whose
    revision has moved by one for each step since is surely the same."""

    name: str  # its picture's tab
    history: tuple[str, ...] = ()  # its History as it was read for the file
    changed: bool = False  # something was done to the picture since; False again once that is undone
    picture: Picture | None = field(default=None, repr=False)
    path: Path | None = None  # that file, where it is a new one beside the photo's own and shows the picture as it is (leaving)
    pair: bool = False  # it shows before and after, side by side
    again: list[tuple[str, ...]] = field(default_factory=list, repr=False)  # as it was after results were discarded (``discarded``)
    # It is certain that the file shows all of the picture, so PhotoCraft's question at closing can be answered (leaving, canvas_save).
    # Neither this nor ``changed``: nobody can tell.
    sure: bool = False
    moment: Moment | None = field(default=None, repr=False)  # the picture as it was read for the file
    states: set[int] = field(default_factory=set, repr=False)  # all that were seen to show it as it is in the file
    seen: Any = field(default=None, repr=False)  # its revision at the last look
    written: Path | None = None  # that file, whatever is in it

    def __post_init__(self) -> None:
        if self.seen is None and self.moment is not None:  # another tab may be in front before the first look
            self.seen = self.moment.revision

    def look(self, view: dict[str, Any], front: Picture | None) -> None:
        """As ``Kept.look``."""
        doc = view.get("document")
        if not isinstance(doc, dict) or not self.history or not isinstance(doc.get("history"), list):
            return
        if front is self.picture if self.picture is not None else doc.get("name") == self.name:
            shows, certain = self._shows_now(doc)
            self.changed, self.seen = not shows, doc.get("revision")
            self.sure = shows and certain and self.moment is not None and _eyes(doc) == self.moment.eyes
        elif self.sure and self.picture is not None and self.seen is not None:
            # Something was done just before another tab came to the front, and no look has seen it.
            tabs = [tab for tab in (view.get("session") or {}).get("documents") or () if isinstance(tab, dict)]
            tab = next((tab for tab in tabs if (tab.get("index"), tab.get("name")) == (self.picture.index, self.picture.name)), None)
            self.sure = tab is None or tab.get("revision", self.seen) == self.seen

    def _shows_now(self, doc: dict[str, Any]) -> tuple[bool, bool]:
        """(whether the picture ``doc`` may still be the one in the file, whether that is certain)."""
        found, moment = _states(doc), self.moment
        if found is None or not (self.states or (moment is not None and moment.states)):
            now = doc["history"]
            return self.shows(now, doc), (moment is not None and type(moment.revision) is int and type(doc.get("revision")) is int
                                          and doc["revision"] - moment.revision == len(now) - moment.steps)
        (rows, at), known = found, self.states | moment.states if moment is not None else self.states
        # Into the set that is there: a Discard may put one in at the same time, on its own thread.
        self.states |= _alike(rows, at, doc, known) if moment is None or moment.line else known
        certain = rows[at][0] in self.states
        return certain or rows[at][0] in _alike(rows, at, doc, self.states, gaps=True), certain

    def shows(self, now: list, doc: dict[str, Any]) -> bool:
        """Whether the picture with the History ``now`` is the one in the file, by the names of the steps."""
        ways = (history_steps(list(then), now) for then in (self.history, *self.again))
        return any(since is not None and selection_only(since, doc, BENIGN) for since in ways)

    def showed(self, now: list, doc: dict[str, Any], back: int) -> bool:
        """Whether the picture was the one in the file ``back`` steps before ``doc``, when its History was ``now``."""
        found = _states(doc)
        if found is None or not (self.states or (self.moment is not None and self.moment.states)):
            return self.shows(now, {"hasSelection": True})
        (rows, at), known = found, self.states | (self.moment.states if self.moment is not None else set())
        return at >= back and rows[at - back][0] in (_alike(rows, at, doc, known) if self.moment is None or self.moment.line else known)

    def discarded(self, doc: dict[str, Any], before: dict[str, Any]) -> None:
        """Results were taken out that had come into the picture of the file: as ``doc`` it is that one again. An Undo of this
        goes back to a state, or a shorter History, that is not among those kept here, and brings the results back. ``before``: as
        it was with them. Where more than that one step lies between the two, somebody has painted meanwhile."""
        found, then = _states(doc), _states(before)
        if found is not None and then is not None:
            (rows, at), (old, last) = found, then
            if at and rows[at - 1][0] == old[last][0]:
                self.states.add(rows[at][0])
            self.changed = not self._shows_now(doc)[0]
            return
        if self.moment is not None:  # how far the revision has moved by that is not known
            self.moment = Moment(eyes=self.moment.eyes)
        self.again = [*self.again[-9:], tuple(doc.get("history") or ())]
        self.changed = False

    def replaced(self) -> None:
        """Another picture was written over the file: from now on this one is in none."""
        self.changed, self.sure, self.history = True, False, ()
