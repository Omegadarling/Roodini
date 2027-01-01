# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""While results wait, nothing of Roodini's or PhotoCraft's covers the changed spot: the selection outline is hidden,
and put back after Keep or Discard.

Show Selection Edges (``view.show.selectionEdges`` toggles it) was one setting for all pictures in an older PhotoCraft.
Today each picture has its own, so what was hidden in one is put back when that one is in front (``_away``). Roodini hides it only
for the results' picture in front, checks that the flag really flipped, and records what it hid in ``uncover.json``
so a crash, or a PhotoCraft closed while results wait, is mended at the next start. The artist's own choice always
wins: showing the outline again, a new selection or another picture in front ends Roodini's part in it.

Up to 0.51 that record was lost with PhotoCraft, and the outline stayed off for good. ``watch`` therefore also says when
a selection has no outline that Roodini did not hide (``no_outline``), and ``show`` switches it on (canvas_bar).

The fields read from ``ui.inspect`` (``view.show.selection_edges``, ``view.extras``, ``tool``) come from an older
PhotoCraft; where one is missing, nothing is done. Switching an active Selection Brush or Object Selection to the Zoom
tool (so its colour leaves the picture) is built behind ``SWITCH_TOOL``, off until a live check shows that hiding the
outline alone leaves the colour."""

from __future__ import annotations

import json
import threading
from pathlib import Path

from .control import ControlError

EDGES = "view.show.selectionEdges"
FILE = "uncover.json"
# The tools whose colour stays on the picture, by the name ui.inspect gives as ``tool``, and the one switched to.
SWITCH_TOOL = False
COVERING = {"SelectionBrush": "tools.select.selectionBrush", "ObjectSelection": "tools.select.objectSelection"}
NEUTRAL, NEUTRAL_NAME = "tools.select.zoom", "Zoom"
# Looks of the watcher in a row before a missing outline counts: one may have been read just before Roodini showed it.
LOOKS = 3
# The artist clicked Show it, and PhotoCraft did nothing.
NOT_SHOWN = "PhotoCraft did not show the outline. Tick View > Show > Selection Edges there."


def _edges(ui: dict) -> bool | None:
    show = ((ui.get("view") or {}).get("show") or {}) if isinstance(ui, dict) else {}
    value = show.get("selection_edges") if isinstance(show, dict) else None
    return value if isinstance(value, bool) else None


def _front(ui: dict) -> tuple[int | None, str | None]:
    session, doc = ui.get("session") or {}, ui.get("document") or {}
    return session.get("active"), doc.get("name")


def _bounds(ui: dict):
    doc = ui.get("document") or {}
    return list(doc.get("selectionBounds") or []) if doc.get("hasSelection") else None


class Uncover:
    def __init__(self, client, profile=None, busy=lambda: False, log=None, switch_tool=None):
        self.client = client
        self.busy = busy
        self.log = log
        self.switch_tool = SWITCH_TOOL if switch_tool is None else bool(switch_tool)
        self.path = Path(profile) / FILE if isinstance(profile, (str, Path)) else None
        self._lock = threading.Lock()
        self.record: dict = {}  # {"edges": {"bounds", "document"}, "tool": {"name", "command"}}
        self._started = False
        self._due = False  # ``restore`` did not get through: the next look tries again
        # At the last look: whether PhotoCraft draws outlines around selections, None where it does not say; and for
        # how many looks a selection has been without one that Roodini did not hide.
        self.shown: bool | None = None
        self._bare = 0
        self.theirs = False  # the artist switched the outline with Roodini's menu, and it was not seen on since

    # what was hidden -----------------------------------------------------------------------------------------

    def _save(self) -> None:
        if self.path is None:
            return
        try:
            if self.record:
                self.path.write_text(json.dumps(self.record), encoding="utf-8")
            else:
                self.path.unlink(missing_ok=True)
        except OSError:
            pass  # a crash then leaves the outline hidden; the artist's eye button still shows it

    def _load(self) -> None:
        if self.path is None or not self.path.is_file():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
        self.record = data if isinstance(data, dict) else {}
        if not self.record:
            self._save()

    def _say(self, text, *args) -> None:
        if self.log is not None:
            self.log.info(text, *args)

    def _away(self, ui: dict) -> bool:
        """Whether the picture whose outline Roodini hid is open behind another one, whose own outline says nothing of it."""
        name = ((self.record.get("edges") or {}).get("document") or [None, None])[1]
        tabs = (ui.get("session") or {}).get("documents") or []
        return name is not None and _front(ui)[1] != name and any(tab.get("name") == name for tab in tabs)

    def hidden(self) -> bool:
        return "edges" in self.record

    def no_outline(self) -> bool:
        """Whether the selection there is now has no outline in PhotoCraft, and not because Roodini hid it."""
        return self._bare >= LOOKS

    # hiding and showing ---------------------------------------------------------------------------------------

    def hide(self, image) -> bool:
        """Results have just arrived in ``image``: hide the selection outline (and, with ``switch_tool``, a covering
        tool) when that picture is in front. True when something was hidden. Never raises."""
        with self._lock:
            try:
                ui = self.client.call("ui.inspect") or {}
                if _front(ui) != (getattr(image, "index", None), getattr(image, "name", None)):
                    return False
                self._due = self._due and self._away(ui)
                view = ui.get("view") or {}
                bounds = _bounds(ui)
                if bounds and view.get("extras") is not False and _edges(ui) is True and "edges" not in self.record:
                    # On record before it is hidden, so that losing PhotoCraft in between leaves something to mend.
                    self.record["edges"] = {"bounds": bounds, "document": list(_front(ui))}
                    self._save()
                    self.client.run(EDGES)
                    after = self.client.call("ui.inspect") or {}
                    if _edges(after) is not False:  # a reply alone proves nothing: the flag must really have turned
                        self.record.pop("edges")
                        self._say("the selection outline did not hide")
                tool = ui.get("tool")
                if self.switch_tool and isinstance(tool, str) and tool in COVERING and "tool" not in self.record:
                    self.client.run(NEUTRAL)
                    after = self.client.call("ui.inspect") or {}
                    if after.get("tool") == NEUTRAL_NAME:
                        self.record["tool"] = {"name": tool, "command": COVERING[tool]}
            except ControlError as err:
                self._say("could not hide the selection outline: %s", err)
            self._save()
            return bool(self.record)

    def watch(self, ui: dict) -> None:
        """Each look of the watcher (not Roodini's own tabs): the artist's changes end Roodini's part. A file left by
        an earlier session is mended at the first look, and what ``restore`` could not put back at a later one."""
        if not isinstance(ui, dict):
            return
        # Roodini is switching the outline at this moment (Bring back does so while no job runs): this look may be from
        # just before, and an outline still on in it would pass for the artist's own choice. The next look tells.
        if not self._lock.acquire(blocking=False):
            return
        try:
            due = self._follow(ui)
        finally:
            self._lock.release()
        if due:
            self.restore()

    def _follow(self, ui: dict) -> bool:
        """``watch``, under the lock. True where what Roodini hid is to be put back now."""
        if not self._started:
            self._started = True
            if not self.record:
                self._load()
            if self.record:
                return True
        shown = self.shown = _edges(ui)
        self.theirs = self.theirs and shown is not True
        bare = (shown is False and not self.record and _bounds(ui) is not None
                and ui["view"].get("extras") is not False)  # View > Extras off hides everything: the artist's own
        self._bare = self._bare + 1 if bare else 0
        if not self.record or self.busy():
            return False
        edges = self.record.get("edges")
        possible = shown is True or _bounds(ui) is not None  # without a selection PhotoCraft refuses the command
        if shown is True and self._away(ui):
            return False  # the other picture's own
        if self._due:
            return not ui.get("dialogs") and (edges is None or possible)  # it refuses every one while a dialog is open
        if edges is not None:
            if shown is True:
                self.record.pop("edges")  # the artist showed it again
            elif shown is False and possible and (list(_front(ui)) != list(edges.get("document") or [])
                                                  or _bounds(ui) != edges.get("bounds")):
                # Another picture in front, or a new selection: where the setting is one for all, show it at once.
                try:
                    self.client.run(EDGES)
                except ControlError as err:
                    self._say("could not show the selection outline: %s", err)
                else:
                    self.record.pop("edges")
        tool = self.record.get("tool")
        if tool is not None and isinstance(ui.get("tool"), str) and ui.get("tool") != NEUTRAL_NAME:
            self.record.pop("tool")  # the artist picked another tool
        self._save()
        return False

    def user_toggled(self) -> None:
        """The artist pressed Roodini's eye: the outline is theirs again for this batch."""
        with self._lock:
            self.theirs = True
            if self.record.pop("edges", None) is not None:
                self._save()

    def show(self) -> None:
        """The artist asked for the outline (Show it, on the line under a tool): on, and never off again by a click that
        came late. Raises where PhotoCraft does not do it."""
        with self._lock:
            if _edges(self.client.call("ui.inspect") or {}) is False:
                self.client.run(EDGES)
                if _edges(self.client.call("ui.inspect") or {}) is False:
                    raise ControlError(NOT_SHOWN)
            self.shown, self._bare = True, 0
            self.record.pop("edges", None)
            self._save()

    def restore(self) -> None:
        """Keep, Discard, the card ending, or Roodini closing: put back what is still hidden by Roodini. Where
        PhotoCraft was closed first, or refuses because one of its dialogs is open, the record stays: a later look puts
        it back, in this session or the next (``watch``). Never raises."""
        with self._lock:
            if not self.record:
                return
            try:
                ui = self.client.call("ui.inspect") or {}
                if _edges(ui) is True and self._away(ui):
                    self._due = True  # when its picture is in front again
                    self._save()
                    return
                if "edges" in self.record and _edges(ui) is False:
                    self.client.run(EDGES)
                self.record.pop("edges", None)  # shown again, by Roodini or by the artist: never toggled twice
                tool = self.record.get("tool")
                if tool and ui.get("tool") == NEUTRAL_NAME and tool.get("command"):
                    self.client.run(tool["command"])
                self.record, self._due = {}, False
            except ControlError as err:
                if not self._due:  # said once, not at every look
                    self._say("could not put the selection outline back yet: %s", err)
                self._due = True
            self._save()


def outline_hidden(service) -> bool:
    """Whether Roodini hid the selection outline now (the eye button's tip says so)."""
    uncover = getattr(service, "uncover", None)
    return isinstance(uncover, Uncover) and uncover.hidden()
