# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Hold for original after Keep: while the button is held the photo is seen as it was before Roodini's changes, all of them
at once.

After several changes there was no way to see old and new: one had to find Roodini's layers and switch each of them off by
hand, and one was forgotten. Here all layers of Roodini's that show go out of sight together, and come back exactly as they
were. What the person has hidden stays hidden. A cut-out has hidden the photo itself (cut_out.switched_off): that shows
meanwhile.

It works as the look at the original while results wait (peek.Peek): nothing of it is in PhotoCraft's History, and whatever
comes in between, the layers come back: at a later look of the watcher where a dialog was in the way, before a job, a pick or
Save a picture… reads the picture, and when Roodini closes. PhotoCraft switches layers only in the picture in front, and
nothing can be switched in a layer that an Undo has just taken out. What could not come back because of either is ``owed``
to its picture: it comes back as soon as it can, and until then it is in nobody's way."""

from __future__ import annotations

from typing import Any

from . import cut_out, layer_scope, layer_steps, made_with, soft_shadow
from .bridge import flat_tree, helper_name
from .peek import NotHere, Peek


class DialogOpen(NotHere):
    """A dialog of PhotoCraft's is in the way."""


def _hidden(row: dict) -> bool:
    return row.get("visible") is False


def _picture(row: dict) -> bool:
    return bool(row.get("children")) or str(row.get("kind") or "").casefold() in layer_scope.PICTURES


def plan(tree: Any, switched_off: dict | None = None) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """(the layers and folders of Roodini's that show, those a cut-out has hidden and that belong to the photo) in ``tree``, a
    ``document.inspect`` layer tree. Both are empty where Roodini has changed nothing that shows, or where nothing would be
    left to see: a picture that Generate has made has no original. ``switched_off``: what each cut-out has hidden, by its
    layer."""
    if not isinstance(tree, list):
        return (), ()
    known, rows = dict(switched_off or {}), {}

    def number(level):
        for row in level:
            if isinstance(row, dict):
                rows[row.get("id")] = row
                number(row.get("children") or [])

    number(tree)
    cut = any(row.get("name") == cut_out.LAYER for row in rows.values())

    def ours(row, made):
        if str(row.get("kind") or "").casefold() == "type":
            return False
        step, name = made_with.read(row.get("name")), row.get("name")
        return (layer_scope.is_result(row) or (cut and (name in (cut_out.LAYER, soft_shadow.LAYER) or cut_out.is_ground(name)))
                or (made and step is not None and step.does == made_with.MADE))

    for made in (True, False):  # a generated picture is a change of the photo it was put into, and else the picture itself
        off, stays = [], []

        def look(level, made=made, off=off, stays=stays):
            for row in level:
                if not isinstance(row, dict) or _hidden(row):
                    continue
                if ours(row, made):
                    off.append(row)
                elif row.get("children"):
                    look(row["children"])
                elif _picture(row):
                    stays.append(row)

        look(tree)
        back, chain, seen = [], [row["id"] for row in off if row.get("name") == cut_out.LAYER], set()
        cuts = bool(chain)
        while chain:
            for layer in known.get(chain.pop(), ()):
                if layer in rows and layer not in seen:
                    seen.add(layer)
                    chain.append(layer)  # a cut-out of a cut-out
                    if _hidden(rows[layer]) and not ours(rows[layer], made):
                        back.append(layer)
        if cuts and not back and not stays:  # made before Roodini was started: the lowest layer is the photo
            back = [row["id"] for row in tree if isinstance(row, dict) and _picture(row) and not ours(row, made)][-1:]
        if off and (back or stays):
            return tuple(row["id"] for row in off), tuple(back)
    return (), ()


def due(tree: Any, owed: dict, switched_off: dict | None = None) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """(the layers to switch on, those to switch off) in ``tree`` so that nothing is left of a look. ``owed`` is {layer: whether
    it showed}. Only what is still as the look has left it: anything else the person has switched meanwhile. A layer that
    showed for the look alone goes only where a cut-out is there to hide it: after an Undo of the cut-out it is the photo."""
    rows = {row.get("id"): row for row in flat_tree(tree)}
    on = tuple(i for i, showed in owed.items() if showed is not False and i in rows and _hidden(rows[i]))
    known, covered = switched_off or {}, set()
    for cut in [i for i, row in rows.items() if row.get("name") == cut_out.LAYER and (i in on or not _hidden(row))]:
        chain = [cut]
        while chain:
            layer = chain.pop()
            if layer == cut and cut not in known:
                covered.update(owed)  # made before Roodini was started (plan)
            for below in known.get(layer, ()):
                if below not in covered:
                    covered.add(below)
                    chain.append(below)
    return on, tuple(i for i, showed in owed.items() if showed is False and i in covered and i in rows and not _hidden(rows[i]))


class LookBack(Peek):
    """``Service.look_back``. ``hidden`` is {layer: whether it showed} of what is switched for the look."""

    there: str | None = None  # the name of the picture in front, where there is something to look back at

    def __init__(self, service: Any) -> None:
        super().__init__(service)
        # {picture: (as ``hidden``, those of them that an Undo has taken out)}. With none taken out another picture was in front.
        self.owed: dict[str, tuple[dict, frozenset]] = {}

    def possible(self) -> bool:
        """Whether the picture in front can show how it was: as the last look at PhotoCraft found it."""
        return self.hidden is not None or self.wanted or (self.there is not None and not self.service.layers)

    def pending(self) -> bool:
        """Whether something may still have to come back."""
        return self.hidden is not None or bool(self.owed)

    def _known(self) -> dict:
        return cut_out.switched_off(self.service.bridge)

    def _follow_name(self, view: dict) -> None:
        """Save As gives the picture in front another name: what has to come back in it goes along. Its layers tell which it is."""
        name, there = self._name(view), self._eyes(view)
        tabs = [tab.get("name") for tab in (view.get("session") or {}).get("documents") or () if isinstance(tab, dict)]
        if self.hidden and self.name not in tabs and not there.keys().isdisjoint(self.hidden):
            self.name = name
        with self._lock:
            for old in [old for old, (layers, _gone) in self.owed.items() if old not in tabs and not there.keys().isdisjoint(layers)]:
                self.owed[name] = self.owed.pop(old)

    def _switch(self, on: bool) -> None:
        service = self.service
        if on == (self.hidden is not None):
            return
        if on and (service.busy() or service.layers):
            raise NotHere("Roodini is busy")
        if service._dialog_open():
            raise DialogOpen("a dialog is open")
        with service.client.sequence(), layer_steps.LayerSteps(service.client) as steps:
            if on and steps.counted:
                raise NotHere("PhotoCraft would write it down in its History")
            view = steps.inspect()
            self._follow_name(view)
            name = self._name(view)
            if on:
                if self._come_back(view):  # let go in another picture, and held again here before the watcher has looked
                    view = self._restore(steps, view, name, self.owed[name][0])
                off, back = plan((view.get("document") or {}).get("layers"), self._known())
                if not off:
                    raise NotHere("nothing of Roodini's shows in this picture")
                eyes, self.name = self._eyes(view), name
                for layers, visible in ((back, True), (off, False)):
                    if layers:
                        # Noted first: whatever stops this halfway, what may be switched is known, and comes back.
                        self.hidden = {**(self.hidden or {}), **{layer: eyes.get(layer) for layer in layers}}
                        self._set(steps, layers, visible)
                return
            if name == self.name:
                self._restore(steps, view, name, self.hidden)
            else:  # another picture is in front
                self.owe(self.name, self.hidden)
            self.hidden = None

    @staticmethod
    def _name(view: dict) -> str:
        return str((view.get("document") or {}).get("name") or "")

    def _set(self, steps, layers, visible: bool) -> dict:
        view = steps.change("layer.setProps", layers=list(layers), visible=visible)
        now = self._eyes(view)
        if any(now.get(layer) is not visible for layer in layers):
            raise NotHere("PhotoCraft did not switch the layers")
        return view

    def _restore(self, steps, view: dict, name: str, owed: dict) -> dict:
        """What a look has switched in the picture in front is as it was. Where an Undo has taken some of it out, all stays owed:
        a Redo brings the picture back as it was at that Undo, with the look in it (tried with PhotoCraft 0.25). Returns
        PhotoCraft's view."""
        before = self.owed.get(name, ({}, ()))[0]
        if self._come_back(view):
            owed = {**before, **owed}
        for layers, visible in zip(due((view.get("document") or {}).get("layers"), owed, self._known()), (True, False), strict=True):
            if layers:
                view = self._set(steps, layers, visible)
        owed = {**before, **owed}
        gone = frozenset(owed) - frozenset(self._eyes(view))
        self._owe(name, owed if gone else {}, gone)
        return view

    def owe(self, name: str, layers: dict) -> None:
        """What a look has switched in the picture ``name`` comes back as soon as it can: {layer: whether it showed}."""
        self._owe(name, {**self.owed.get(name, ({}, ()))[0], **layers})

    def _owe(self, name: str, layers: dict, gone: frozenset = frozenset()) -> None:
        with self._lock:
            if layers:
                self.owed[name] = layers, gone
            else:
                self.owed.pop(name, None)

    def _come_back(self, view: dict) -> bool:
        """Whether what is owed to the picture in front is there again: the picture itself, or what an Undo had taken out."""
        layers, gone = self.owed.get(self._name(view), ({}, ()))
        there = self._eyes(view)
        return any(i in there for i in gone or layers)

    def _take_up(self, view: dict) -> bool:
        """Whether something that is owed to the picture in front can come back now; it is what ``_switch`` puts back then."""
        name = self._name(view)
        with self._lock:
            if self.hidden is not None or self.wanted or not self._come_back(view):
                return False
            self.hidden, self.name = self.owed.pop(name)[0], name
        return True

    def back(self) -> None:
        """The picture in front is as it was before it is read. Caller holds the service's operation lock."""
        super().back()
        if self.owed and (self._take_up(self.service.client.call("ui.inspect")) or self.hidden is not None):
            self._switch(False)

    def look(self, view: dict | None = None) -> None:
        """At every look of the watcher: what could not come back at once comes back now, and whether there is something to
        look back at in the picture in front."""
        view = view or {}
        doc, tabs = view.get("document") or {}, (view.get("session") or {}).get("documents")
        name = self._name(view)
        if helper_name(name):
            return  # a copy that Roodini reads the picture through is in front for a moment
        self._follow_name(view)
        open_ones = [tab.get("name") for tab in tabs or () if isinstance(tab, dict)]
        if tabs is not None:
            for closed in [picture for picture in tuple(self.owed) if picture not in open_ones]:
                self._owe(closed, {})
            if self.hidden is not None and not self.wanted and self.name not in open_ones:
                self.forget()
        if self.wanted:
            return
        if self.hidden is None:
            self.there = name if name and plan(doc.get("layers"), self._known())[0] else None
            if name not in self.owed:
                return
            if not self._take_up(view):
                if doc.get("canRedo") is False and self.hidden is None and open_ones.count(name) < 2:
                    self._owe(name, {})  # they never come again
                return
        self.want(False)
