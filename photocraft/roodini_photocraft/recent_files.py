# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The list of recent files on PhotoCraft's start page.

PhotoCraft puts every file it opens there, also the helper pictures a run hands over, which are gone a moment later:
somebody came back to three gray, empty things called Roodini mask, Roodini layer and Roodini layer 2, and the picture she
had just saved was not there. So Roodini takes its own out again after a run, and puts what Save a picture… has written at
the head of the list.

It is a courtesy. PhotoCraft 0.24 and 0.25 keep the list among their preferences; one that does not know them there, or refuses,
is left alone, and nothing else changes. An older one is not even asked: it would say in orange that it does not know them."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from .menu import brushless

FILES, OPENED, MANY = "fileHandling.recentFiles", "fileHandling.recentOpened", "fileHandling.recentFileCount"


def _plain(path: object) -> str:
    return str(path).replace("\\", "/").casefold()


def tidied(files: list[str], opened: dict[str, Any], own: Path, saved: Path | None = None, many: int = 0) -> tuple[list[str], dict[str, Any]]:
    """The list and when each was opened, without what lies in the folder ``own`` and with ``saved`` at the head. ``many``: how many
    files the list holds at most, 0 where nobody knows."""
    folders = tuple(f"{_plain(folder).rstrip('/')}/" for folder in {own, own.resolve()})
    first = _plain(saved) if saved is not None else ""
    files = [file for file in files if not _plain(file).startswith(folders) and _plain(file) != first]
    opened = {file: when for file, when in opened.items() if not _plain(file).startswith(folders) and _plain(file) != first}
    if saved is not None:
        files, opened = [str(saved), *files], {**opened, str(saved): int(time.time())}
        files = files[:many] if many > 0 else files
    return files, opened


class RecentFiles:
    """``Service.recent``. ``bridge.listed`` tells that PhotoCraft has opened a file of Roodini's own."""

    def __init__(self, client: Any, bridge: Any) -> None:
        self.client, self.bridge = client, bridge
        self.due = True  # once at the start: a run before may have ended together with PhotoCraft
        self._saved: Path | None = None
        self.strange = False  # this PhotoCraft does not know the list: it is not asked again

    def saved(self, path: Path) -> None:
        """Save a picture… has written ``path``."""
        self._saved, self.due = Path(path), True

    def look(self, view: dict[str, Any]) -> None:
        """On the watcher's thread while nothing runs, with a look at PhotoCraft (``ui.inspect``). Never raises."""
        if not (self.due or getattr(self.bridge, "listed", False) is True) or view.get("dialogs") or self.strange or brushless(view):
            return
        self.due = self.bridge.listed = False
        saved, self._saved = self._saved, None
        try:
            with self.client.sequence():
                files, opened, many = ((self.client.run("prefs.get", path=path) or {}) for path in (FILES, OPENED, MANY))
                files, opened, many = (found.get("value") if isinstance(found, dict) and "value" in found else found
                                       for found in (files, opened, many))
                if not isinstance(files, list) or not all(isinstance(file, str) for file in files):
                    return
                opened = opened if isinstance(opened, dict) else {}
                now = tidied(files, opened, Path(self.bridge.exchange), saved, many if type(many) is int else 0)
                if now != (files, opened):
                    self.client.run("prefs.set", values={FILES: now[0], OPENED: now[1]})
        except Exception as err:  # noqa: BLE001 - see above: a courtesy
            self.strange = "unknown" in str(err)
