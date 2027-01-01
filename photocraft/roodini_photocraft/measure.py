# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""How much of the picture is selected, measured by itself a moment after the last stroke or change.

Until 0.56 the bar said the share of the rectangle around a selection until something of Roodini's had read the selection:
"up to 60%" for a few thin lines. Reading it takes helper tabs. PhotoCraft can count it itself, for its Measurement Log
(Image, Analysis, Record Measurements): nothing in the picture, its History or its selection changes, and the rows it
writes are taken out again at once.

Only while no mouse button is down and nothing runs, and later for a large selection, whose pixels PhotoCraft counts for
as long as a second. Where Roodini cannot ask for the mouse (macOS, Linux) the pause is longer. Its reply has a row for
every separate piece, so a selection that can lie in thousands of crumbs is not measured this way. Nor is any while an
Action is being recorded in PhotoCraft, which would write both commands down among the person's own steps. The line then
says "Selected" alone, until something of Roodini's reads the selection or the recording is over."""

from __future__ import annotations

import threading
import time
from typing import Any

from .control import ControlError
from .selection import key_for
from .selection_advice import let_go, measured, note_area, selected_by

CALM, CALM_ELSEWHERE = 0.5, 1.5  # seconds a selection has to stay as it is; where nobody can tell of the mouse
MANY, LONGER = 4_000_000, 0.5  # pixels in its bounds up to which that is enough, and what every further so many add
LONGEST = 3.0
# Steps of PhotoCraft's History that leave a selection in crumbs.
LOADED = "Load Selection"  # so does Roodini's Select, whose selections are whole and were measured as they were made
CRUMBS = frozenset({"Magic Wand", "Color Range", "Similar", "Grow", "Focus Area", LOADED})
PIECES = 400  # rows of a reply after which that selection is left alone, whatever is added to it: they are megabytes
RECORD, FORGET = "image.analysis.recordMeasurements", "measurementLog.delete"
ACTIONS = "actions.list"  # tells of a recording; itself it is not written down


class Measure:
    """``Workspace.measure``. Lives on Tk's thread; what it asks of PhotoCraft is asked on a thread of its own."""

    def __init__(self, ws: Any) -> None:
        self.ws = ws
        self.able = True  # False: this PhotoCraft knows no such command
        self._key, self._since = "", 0.0  # the picture and selection of the last look, and since when they are so
        self._asked = ""  # the last one that was measured or given up
        self._known: set[tuple] = set()  # the pictures whose selection was measured: what it is made of is known there
        self._crumbled: tuple = ()  # the picture and the steps of a selection that has more than PIECES
        self._working = False

    def look(self, pc: dict, calm: bool) -> None:
        """At every ``sync``. ``calm``: nothing runs, waits or is being asked."""
        key, now, bounds = pc.get("documentKey") or "", time.monotonic(), pc.get("selection")
        if calm:  # a run may select something else for a moment, and brings it back
            let_go(self.ws.bar.service.bridge, pc)
        if not bounds and self._crumbled[:1] == (_picture(pc),):
            self._crumbled = ()
        if not self.able or not bounds or not key:
            self._key = ""
            return
        if self.ws.bar.tether.down(1, 2) is True or key != self._key:  # Windows' codes of the mouse buttons
            self._key, self._since = key, now
            return
        if measured(self.ws.bar.service.bridge, pc):
            self._known.add(_picture(pc))
            return
        if (key == self._asked or self._working or not calm or self._in_crumbs(pc)
                or self.ws.bar.service._operation_lock.locked()):
            return
        first = CALM if self.ws.bar.tether.available is True else CALM_ELSEWHERE
        if now - self._since < min(LONGEST, first + LONGER * (bounds[2] * bounds[3] // MANY)):
            return
        self._asked, self._working = key, True
        threading.Thread(target=self._run, args=(pc, key), name="Roodini measures", daemon=True).start()

    def _in_crumbs(self, pc: dict) -> bool:
        """Whether this is the selection that had more than PIECES, or that one and more. Another is measured again."""
        if not self._crumbled:
            return False
        picture, steps = self._crumbled
        return picture == _picture(pc) and steps == tuple(pc.get("selectedBy") or ())[:len(steps)]

    def _run(self, pc: dict, key: str) -> None:
        again = False
        try:
            again = self._measure(pc, key)
        except ControlError as err:
            self.able = "unknown command" not in str(err).casefold()
            again = self.able  # a dialog of PhotoCraft's is open, say
        except Exception:  # noqa: BLE001 - a figure less on the bar
            pass
        self.ws.bar.call_soon(self._over, key if again else "")

    def _over(self, again: str) -> None:
        self._working = False
        if again and again == self._asked:
            self._asked, self._since = "", time.monotonic() + 1.0
        self.ws.sync()

    def _measure(self, pc: dict, key: str) -> bool:
        """Whether it has to be tried again."""
        service = self.ws.bar.service
        if service._operation_lock.locked():
            return True  # never held here: a run that is started now must not be refused for a figure on the bar
        client = service.client
        ui = client.call("ui.inspect")
        doc = ui.get("document") or {}
        if key_for((ui.get("session") or {}).get("active"), doc) != key:
            return False  # it has changed: the next look sees the new one
        if ui.get("dialogs"):
            return True
        crumbs = CRUMBS.intersection(selected_by(doc.get("history")))
        if crumbs and not (crumbs == {LOADED} and _picture(pc) in self._known):
            return False
        if _recording(client):
            return True
        rows = (client.run(RECORD, source="selection") or {}).get("rows") or []
        try:
            values = rows[0].get("values") or {} if rows else {}
            if values.get("document") != doc.get("name"):
                return False  # another tab came to the front in that moment
            histogram = values.get("histogram")
            # What PhotoCraft calls the area follows the picture's measurement scale. Its histogram counts the pixels.
            pixels = sum(histogram[0]) if histogram and histogram[0] else float(values.get("area") or 0)
            if len(rows) > PIECES:
                self._crumbled = _picture(pc), tuple(pc.get("selectedBy") or ())
            if pixels > 0:
                note_area(service.bridge, pc, pixels / (doc["width"] * doc["height"]))
        finally:
            numbers = [row["id"] for row in rows if isinstance(row, dict) and "id" in row]
            if numbers:
                client.run(FORGET, rows=numbers)
        return False


def _picture(pc: dict) -> tuple:
    doc = pc.get("document") or {}
    return doc.get("index"), doc.get("name")


def _recording(client: Any) -> bool:
    """Whether PhotoCraft is recording an Action."""
    try:
        return bool((client.run(ACTIONS) or {}).get("recording"))
    except ControlError:
        return False  # one that knows no Actions
