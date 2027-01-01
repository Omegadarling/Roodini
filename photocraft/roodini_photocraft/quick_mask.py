# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""PhotoCraft's Quick Mask. While it is on PhotoCraft reports no selection, although the artist sees one in red on the
picture, and throws away what is selected meanwhile. So Roodini says that it is on instead of that nothing is selected,
with a button that leaves it."""

from __future__ import annotations

import threading

from . import later

WORDS = "Quick Mask is on. Press Q in PhotoCraft to go back."
COMMAND = "select.editInQuickMaskMode"
# PhotoCraft did not take the command, as while one of its dialogs is open.
NOT_LEFT = "PhotoCraft did not leave Quick Mask. Press Q there."
BUSY = "Roodini is using the canvas. Try again in a moment."  # as canvas_actions.run_editor says it
PATIENCE = later.SECONDS  # for a read of the picture to end: meanwhile a copy of it may be in front


def on(pc) -> bool:
    """Whether the picture in front is in Quick Mask, from the watcher's snapshot."""
    return isinstance(pc, dict) and pc.get("quickMask") is True


def reason(pc) -> str:
    """Why nothing can be selected now, or "" while Quick Mask is off."""
    return WORDS if on(pc) else ""


def leave(ws) -> None:
    """The button: PhotoCraft's own command, off the Tk thread. What was painted becomes the selection. A refusal is a
    notice."""
    bar = ws.bar
    gone_on = later.in_photocraft(getattr(bar, "tether", None))

    def work():
        lock = bar.service._operation_lock
        try:
            if not later.take(lock, PATIENCE, gone_on):
                bar.call_soon(ws.notice, BUSY)
                return
        except later.GoneOn:
            return
        try:
            bar.service.client.run(COMMAND, on=False)
        except Exception:  # noqa: BLE001 - whatever the reason, the key still does it
            bar.call_soon(ws.notice, NOT_LEFT)
        finally:
            lock.release()
        bar.watcher.look_soon()  # the line goes with the next look, not up to 0.4 s later

    threading.Thread(target=work, daemon=True, name="Roodini Quick Mask").start()
