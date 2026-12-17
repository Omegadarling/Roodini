# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""While results wait, nothing of OpenFill's or PhotoCraft's covers the changed spot: the selection outline is hidden,
and put back after Keep or Discard.

Show Selection Edges is a global PhotoCraft setting (``view.show.selectionEdges`` toggles it). OpenFill hides it only
for the results' picture in front, checks that the flag really flipped, and records what it hid in ``uncover.json``
so a crash is mended at the next start. The artist's own choice always wins: showing the outline again, a new
selection or another picture in front ends OpenFill's part in it.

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

    def hidden(self) -> bool:
        return "edges" in self.record

    # hiding and showing ---------------------------------------------------------------------------------------

    def hide(self, image) -> bool:
        """Results have just arrived in ``image``: hide the selection outline (and, with ``switch_tool``, a covering
        tool) when that picture is in front. True when something was hidden. Never raises."""
        with self._lock:
            try:
                ui = self.client.call("ui.inspect") or {}
                if _front(ui) != (getattr(image, "index", None), getattr(image, "name", None)):
                    return False
                view = ui.get("view") or {}
                bounds = _bounds(ui)
                if bounds and view.get("extras") is not False and _edges(ui) is True and "edges" not in self.record:
                    self.client.run(EDGES)
                    after = self.client.call("ui.inspect") or {}
                    if _edges(after) is False:  # a reply alone proves nothing: the flag must really have turned
                        self.record["edges"] = {"bounds": bounds, "document": list(_front(ui))}
                    elif _edges(after) is True:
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
        """Each look of the watcher (not OpenFill's own tabs): the artist's changes end OpenFill's part. A file left by
        an earlier session is mended at the first look."""
        if not isinstance(ui, dict):
            return
        if not self._started:
            self._started = True
            with self._lock:
                if not self.record:
                    self._load()
            if self.record:
                self.restore()
                return
        if not self.record or self.busy():
            return
        with self._lock:
            edges = self.record.get("edges")
            shown = _edges(ui)
            if edges is not None:
                if shown is True:
                    self.record.pop("edges")  # the artist showed it again
                elif shown is False and (list(_front(ui)) != list(edges.get("document") or [])
                                         or _bounds(ui) != edges.get("bounds")):
                    # Another picture in front, or a new selection: the setting is global, so show it at once.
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

    def user_toggled(self) -> None:
        """The artist pressed OpenFill's eye: the outline is theirs again for this batch."""
        with self._lock:
            if self.record.pop("edges", None) is not None:
                self._save()

    def restore(self) -> None:
        """Keep, Discard, the card ending, or OpenFill closing: put back what is still hidden by OpenFill. Never
        raises."""
        with self._lock:
            if not self.record:
                return
            try:
                ui = self.client.call("ui.inspect") or {}
                if "edges" in self.record and _edges(ui) is False:
                    self.client.run(EDGES)
                tool = self.record.get("tool")
                if tool and ui.get("tool") == NEUTRAL_NAME and tool.get("command"):
                    self.client.run(tool["command"])
            except ControlError as err:
                self._say("could not put the selection outline back: %s", err)
            self.record = {}
            self._save()


def outline_hidden(service) -> bool:
    """Whether OpenFill hid the selection outline now (the eye button's tip says so)."""
    uncover = getattr(service, "uncover", None)
    return isinstance(uncover, Uncover) and uncover.hidden()
