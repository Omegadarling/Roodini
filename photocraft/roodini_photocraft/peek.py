# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Hold for original, in the photo itself: while the button is held, the shown result is switched off in PhotoCraft, and
the old photo is there at the same place and size. Let go, and the result is back. Everything else that Roodini has changed in
this photo before goes and comes with it: people said that what they saw was "not my original, only the last step".

It used to open a card with a cut-out beside the photo. People had expected it in the photo, and on a small screen the
cut-out was too small to judge a scratch or an eye.

A look is no change of the picture. The eye goes off and on while PhotoCraft leaves eyes out of its History (layer_steps),
and the revision that Keep, Discard and + More compare moves along (Service._expected_revision). Whatever comes in between,
the result comes back: before a Keep (``back``), at a later look of the watcher where a dialog was in the way (``look``),
and when Roodini closes (``end``). A PhotoCraft that would count each eye as a step of its History, or that cannot switch it
now, says so (``want``'s ``cannot``), and the card shows the old picture as before."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from . import cut_out, layer_scope, layer_steps
from .bridge import flat_tree


class NotHere(RuntimeError):
    """The original cannot be shown in the photo now."""


def earlier(view: dict[str, Any], mine: set[int], bridge: Any) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """What Roodini has changed in this picture before the results ``mine``, that wait: (its layers that show, what a cut-out has
    hidden of the photo), as look_back.plan has it. ``view``: a look at PhotoCraft (``ui.inspect``)."""
    from .look_back import plan  # it stands on this module

    def others(level):
        found = []
        for row in level or ():
            if not isinstance(row, dict) or row.get("id") in mine:
                continue
            inside = row.get("children") or []
            if inside and layer_scope.is_result(row) and any(r.get("id") in mine for r in flat_tree(inside)):
                continue  # the folder they wait in
            found.append({**row, "children": others(inside)} if inside else row)
        return found

    doc = view.get("document") or {}
    return plan(others(doc.get("layers")), cut_out.switched_off(bridge))


class Peek:
    name = ""  # the picture that is looked at

    def __init__(self, service: Any) -> None:
        self.service = service
        self.hidden: dict[int, bool] | None = None  # what is switched for the look: {layer: whether it showed}
        self._earlier: tuple[int, ...] = ()  # those of them that are earlier steps of Roodini's
        self.wanted = False  # the button is held
        self._cannot: Callable[[], None] | None = None
        self._lock = threading.Lock()
        self._working = False

    def possible(self) -> bool:
        """Whether the picture itself can show it: results of Edit or Remove, in the picture in front. An Expand's original
        has another size, and Generate's pictures have none."""
        service = self.service
        return bool(getattr(service, "_choice_kind", "") == "fill" and service.layers and not service.state.review_where
                    and hasattr(service.client, "sequence"))

    def want(self, on: bool, cannot: Callable[[], None] | None = None) -> None:
        """The button is held (``on``) or let go. Never waits. ``cannot`` is called, on a thread of its own, where the photo
        cannot show it."""
        with self._lock:
            self.wanted = on
            if on:
                self._cannot = cannot
            if self._working or on == (self.hidden is not None):
                return
            self._working = True
        threading.Thread(target=self._work, name="Roodini original", daemon=True).start()

    def _work(self) -> None:
        """One change after the other until the picture is as wanted: the button may be let go before the first is done."""
        while True:
            with self._lock:
                on = self.wanted
                if on == (self.hidden is not None):
                    self._working = False
                    return
            try:
                with self.service._operation_lock:
                    self._switch(on)
            except Exception as err:  # noqa: BLE001 - a look is never worth more than a line in the log
                self._say(err)
                with self._lock:
                    self._working, cannot = False, self._cannot
                    if on:
                        self.wanted = False
                if on and cannot is not None:
                    cannot()
                return  # still switched off: the next look of the watcher tries again

    def _switch(self, on: bool) -> None:
        """Switch the shown result off (``on``: the look begins) or on again, with it the one an earlier Keep of the same run
        has left under it (Service.bring_back), and what Roodini has changed in earlier steps. Caller holds the service's
        operation lock."""
        service = self.service
        if not on and self.hidden is None:
            return  # a Keep has done it meanwhile
        if service.busy() or not (self.possible() if on else service.layers):
            raise NotHere("the results are busy")
        if service._dialog_open():
            raise NotHere("a dialog is open")
        image, ids = service.image, tuple(layer.id for layer in service.layers)
        with service.client.sequence(), layer_steps.LayerSteps(service.client) as steps:
            if steps.counted:
                raise NotHere("PhotoCraft would write it down in its History")
            view = steps.inspect()
            _, _, visible, before, revision = service._result_view(image, ids, view, follow=True)
            unchanged, eyes = service._dropped_since(before, revision) is not None, {**self._eyes(view), **visible}
            if on:
                shown = ids[service.state.shown]
                if eyes.get(shown) is not True:
                    raise NotHere("the result is switched off already")
                beneath = tuple(i for i in service._batch_of().get("beneath", ()) if eyes.get(i) is True)
                off, back = earlier(view, {*ids, *beneath}, service.bridge)
                changes = [(back, True), (off, False), *(((layer,), False) for layer in (*beneath, shown))]
                self._earlier, self.name = (*back, *off), image.name
            else:
                held = self.hidden or {}
                # The shown result first, so that nothing flashes up without it.
                changes = [*(((layer,), True) for layer in reversed(held) if layer not in self._earlier),
                           *((tuple(i for i in self._earlier if held.get(i) is was), was) for was in (True, False))]
            for layers, showing in changes:
                # Else the person has switched it themselves, or taken it out.
                switched = tuple(layer for layer in layers if eyes.get(layer) is not None and eyes[layer] is not showing)
                if on and layers:  # noted first: whatever stops this halfway, what may be switched is known, and comes back
                    self.hidden = {**(self.hidden or {}), **{layer: not showing for layer in layers}}
                if switched:
                    which = {"layer": switched[0]} if len(switched) == 1 else {"layers": list(switched)}
                    view = steps.change("layer.setProps", **which, visible=showing)
                    _, _, visible, after, revision = service._result_view(image, ids, view)
                    eyes = {**self._eyes(view), **visible}
                    if any(eyes.get(layer) is not showing for layer in switched):
                        raise NotHere("PhotoCraft did not switch the result")
                    unchanged = unchanged and after == before
                    if unchanged:
                        service._expected_revision = revision
                if not on:
                    self.hidden = {i: was for i, was in (self.hidden or {}).items() if i not in layers} or None

    @staticmethod
    def _eyes(view: dict[str, Any]) -> dict[int, Any]:
        """Every layer's eye in a look at PhotoCraft (``ui.inspect``)."""
        return {row.get("id"): row.get("visible") for row in flat_tree((view.get("document") or {}).get("layers"))}

    def back(self) -> None:
        """The result is there again before anything is done with it. Caller holds the service's operation lock."""
        with self._lock:
            self.wanted = False
        if self.hidden is not None:
            self._switch(False)

    def pending(self) -> bool:
        """Whether something still has to come back."""
        return self.hidden is not None

    def look(self) -> None:
        """At every look of the watcher: what could not come back at once, because of a dialog, comes back now."""
        if self.hidden is not None and not self.wanted:
            self.want(False)

    def forget(self) -> None:
        """The results are no longer waiting, for instance after an Undo while the button was held. What was switched off still has to
        come back, the result itself too: PhotoCraft's Redo brings it as it was at the Undo. look_back sees to that."""
        with self._lock:
            owed = dict(self.hidden or {})
            self.hidden, self.wanted, self._earlier = None, False, ()
        later = getattr(self.service, "look_back", None)
        if owed and later is not None:
            later.owe(self.name, owed)

    def end(self) -> None:
        """Roodini closes. Never raises, and never waits long."""
        if not self.pending() or not self.service._operation_lock.acquire(timeout=2.0):
            return
        try:
            self.back()
        except Exception as err:  # noqa: BLE001 - the eye in the Layers panel shows it
            self._say(err)
        finally:
            self.service._operation_lock.release()

    def _say(self, err: Exception) -> None:
        log = getattr(getattr(self.service, "app", None), "log", None)
        if log is not None:
            log.info("the original in the photo: %s", err)
