# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Which open picture is which, and what Roodini knows of each.

The name of its tab does not tell: IMG_0001.JPG is open from two folders, Ctrl+S makes Lake.psd of Lake.jpg, and a photo that
was closed and opened again is a new one. So everything that is remembered of a picture hangs on a ``Picture``: the file it
came from, whether that still shows it as it was, and what was kept and saved in it (after_keep). The lines beside the bar,
the card Save a picture, Before and after, the camera's data and the note about AI go by that.

PhotoCraft gives every picture and every layer a number no other one gets as long as it runs. The number of the picture is
told since 0.25. Without it a picture is known by its layers, and where all of them have become one with a new number, by
its tab and its History, which goes on. ``look`` follows the looks at PhotoCraft that are made anyway and asks nothing."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .bridge import _tab_path, flat_tree, helper_name, history_steps, layer_ids
from .made_with import read
from .save_picture import LAYERED, stamp


@dataclass(eq=False)
class Picture:
    """One picture of the person's. One without ``layers`` was never looked at: all that is known of it is its tab."""

    name: str = ""  # its tab's, as it is now
    path: str = ""  # its tab's file, "" where PhotoCraft names none
    index: int | None = None
    number: str = ""  # PhotoCraft's own for it, "" where it tells none
    layers: set[int] = field(default_factory=set, repr=False)  # all that were ever seen in it
    history: list[str] = field(default_factory=list, repr=False)  # at the last look
    photo: Path | None = None  # the file it came from; None where nobody knows
    layered: bool = False  # that file held layers of Roodini's already: it does not show how the photo was
    file_was: tuple[int, int] | None = None  # that file before the first change of Roodini's that was kept (save_picture.stamp)
    keeps: list[Any] = field(default_factory=list, repr=False)  # what was kept in it (after_keep.Kept), the newest last
    save: Any = field(default=None, repr=False)  # the last file Save a picture… has written of it (after_keep.Saved)
    soft_told: bool = False  # what helps with a soft spot was said once (after_keep.Kept.soft)

    def same(self, other: Picture | None) -> bool:
        """Whether both are one picture. Where one of them was never looked at, its name and file must do."""
        if other is None or self is other or (self.layers and other.layers):
            return self is other
        return self.name == other.name and (not self.path or not other.path or _plain(self.path) == _plain(other.path))

    @property
    def keep(self) -> Any:
        """What was kept in it last, or cut out, and still stands; the last one where all of it is undone, None where nothing was."""
        return next((keep for keep in reversed(self.keeps) if not keep.undone), self.keeps[-1] if self.keeps else None)

    @property
    def way(self) -> str:
        """The method of the removal that was kept in it last and still stands: Automatic begins with it the next time. "" for none."""
        return next((keep.way for keep in reversed(self.keeps) if keep.way and not keep.undone), "")

    def works(self, was: tuple[int, int] | None = None) -> None:
        """A change of Roodini's is kept in it: from now on its file no longer shows how it was once somebody writes it. ``was``:
        that file as the run had found it."""
        if self.file_was is None:
            self.file_was = was or stamp(self.photo)

    def as_it_was(self) -> bool:
        """Whether its file still shows it as it was before Roodini's changes, however many there were."""
        return self.photo is not None and not self.layered and self.file_was in (None, stamp(self.photo))

    def touched(self, rows: list[dict]) -> bool:
        """Whether AI has changed what is seen in it: something it made was kept, was not undone, and shows or has become one with
        the photo. ``rows``: the layers it has now."""
        eyes = {row.get("id"): row.get("visible") is not False for row in rows}
        return any(keep.by_ai and not keep.undone and (keep.results.isdisjoint(eyes) or any(eyes.get(i) for i in keep.results))
                   for keep in self.keeps)


def _plain(path: str) -> str:
    return path.replace("\\", "/").casefold()


def _place(tab: dict) -> tuple:
    return tab.get("index"), str(tab.get("name") or ""), _plain(_tab_path(tab) or "")


class Pictures:
    """``Service.pictures``. ``photo_of``: the file a picture came from as it is opened (PhotoCraftBridge.photo_file)."""

    def __init__(self, photo_of: Callable[[dict, dict], Path | None]) -> None:
        self._photo_of, self._lock = photo_of, threading.Lock()
        self.all: list[Picture] = []
        self._at: dict[tuple, Picture] = {}  # the one that was in front last at (its tab's place, its name, its file)

    def look(self, view: Any) -> Picture | None:
        """The picture in front in ``view``, a ``ui.inspect`` reply; None where there is none, or a tab of Roodini's own."""
        session, doc = (view.get("session") or {}, view.get("document")) if isinstance(view, dict) else ({}, None)
        tab = next((tab for tab in session.get("documents") or () if isinstance(tab, dict)
                    and tab.get("index") == session.get("active")), None)
        if tab is None or not isinstance(doc, dict) or tab.get("name") != doc.get("name") or helper_name(tab.get("name")):
            return None
        return self.see(tab, doc)

    def see(self, tab: dict, doc: dict) -> Picture:
        """The picture of the open ``tab``, whose ``document.inspect`` is ``doc``."""
        ids, history = layer_ids(doc.get("layers")), [str(step) for step in doc.get("history") or ()]
        number = str((doc.get("historySelection") or {}).get("documentId") or "")
        with self._lock:
            found = self._known(tab, number, ids, history)
            if found is None:
                found = Picture(photo=self._file(tab, doc))
                found.layered = (found.photo is not None and found.photo.suffix.lower() in LAYERED
                                 and any(read(row.get("name")) is not None for row in flat_tree(doc.get("layers"))))
                self.all.append(found)
            elif found.photo is None:  # Roodini has opened it, and says so a moment after the first look
                found.photo = self._file({}, doc)
            found.name, found.path, found.index = str(tab.get("name") or ""), _tab_path(tab) or "", tab.get("index")
            found.number, found.history = number or found.number, history
            found.layers |= ids
            self._at[_place(tab)] = found
        return found

    def of(self, tab: dict) -> Picture | None:
        """The picture that was in front last in ``tab``, a row of PhotoCraft's tabs or the document of a look (its place, name
        and file); None where none was seen there."""
        with self._lock:
            return self._at.get(_place(tab))

    def find(self, image: Any) -> Picture | None:
        """The picture a job works on (bridge.PCImage), by the layers it is known to hold."""
        mine = getattr(image, "anchors", None) or ()
        with self._lock:
            found = next((one for one in reversed(self.all) if not one.layers.isdisjoint(mine)), None)
        return found or self.of({"index": getattr(image, "index", None), "name": getattr(image, "name", ""),
                                 "path": getattr(image, "path", None)})

    def _known(self, tab: dict, number: str, ids: set[int], history: list[str]) -> Picture | None:
        for one in reversed(self.all):
            if number and one.number:
                if number == one.number:
                    return one
            elif not one.layers.isdisjoint(ids):
                return one
        last = self._at.get(_place(tab))
        if last is None or (number and last.number):
            return None
        return last if history_steps(last.history, history) else None  # none of its layers is left, and something was done since

    def _file(self, tab: dict, doc: dict) -> Path | None:
        try:
            found = self._photo_of(tab, doc)
        except (AttributeError, KeyError, TypeError):  # a bridge without it
            return None
        return found if isinstance(found, Path) else None
