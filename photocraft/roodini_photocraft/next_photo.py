# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Next photo…, on the line that says what was saved: whoever does ten photos an evening had to go to PhotoCraft's File menu for each.

Windows' own window for a file, in the folder the last photo came from, and PhotoCraft opens what was chosen. The photo before it stays
open in its tab, and the tool in use stays the one in use."""

from __future__ import annotations

import sys
import threading
from pathlib import Path
from typing import Any

from .canvas_select_bar import transforming
from .first_lesson import NOT_OPENED, PHOTOS, UNFINISHED

TITLE = "Open the next photo"


def folder_of(told: Any) -> Path | None:
    """Where the photos lie: beside the one the line ``told`` is about, else where its new file went."""
    found = told if isinstance(told, dict) else {}
    return next((Path(path).parent for path in (found.get("photo"), found.get("path")) if path and Path(path).parent.is_dir()), None)


def ask(ws: Any, told: Any, window: Any = None) -> None:
    """The button. ``told``: the line it stands on; ``window``: the card with it, which the file window hangs on."""
    from tkinter import filedialog

    bar, pc = ws.bar, ws.bar.watcher.snapshot()
    why = ws.not_now() or (UNFINISHED if transforming(ws, pc) or pc.get("menuOpen") else "")
    if why:
        ws.notice(why)
        return
    folder = folder_of(told)
    photos = PHOTOS if sys.platform == "win32" else (*PHOTOS, *(kind.upper() for kind in PHOTOS))
    chosen = filedialog.askopenfilename(title=TITLE, filetypes=(("Photos", " ".join(photos)), ("All files", "*.*")),
                                        **({"parent": window} if window is not None else {}),
                                        **({"initialdir": str(folder)} if folder is not None else {}))
    if not chosen:
        return
    path, service = Path(chosen), bar.service

    def work() -> None:
        try:
            service.bridge.open_photo(path, service._operation_lock)
        except Exception as err:  # noqa: BLE001 - every press ends in something one can see
            service.app.log.info("the next photo was not opened: %s", err)
            bar.call_soon(ws.notice, NOT_OPENED.format(name=path.name))
        bar.watcher.look_soon()

    threading.Thread(target=work, name="Roodini next photo", daemon=True).start()
