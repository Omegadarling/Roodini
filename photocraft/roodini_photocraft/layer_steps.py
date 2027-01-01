# SPDX-License-Identifier: Apache-2.0
"""Pair one layer command with its inspection in the same PhotoCraft frame."""

from __future__ import annotations

import contextlib
import time

from .control import ControlClient, ControlError


def _stamp(view):
    doc = view.get("document") or {}
    return (view.get("session") or {}).get("active"), doc.get("name"), doc.get("revision"), doc.get("activeLayer")


# History Options, "Make Layer Visibility Changes Undoable" (on by default): each eye is then a History state.
OPTION = "makeLayerVisibilityChangesUndoable"


def keep_out(client) -> bool | None:
    """Keep the eyes that show another result out of PhotoCraft's History: it holds 50 states, and once it is full each
    of them costs the artist one of their own for good. None where PhotoCraft does not say, True where the artist's own
    option was on and ``let_in`` has to put it back, False where eyes were no states anyway."""
    try:
        counted = (client.run("history.options") or {}).get(OPTION)
        if counted is True:
            client.eyes_owed = True
            client.run("history.options", **{OPTION: False})
        return counted if isinstance(counted, bool) else None
    except (AttributeError, ControlError, TypeError):
        return None


def let_in(client) -> None:
    """The artist's own option again. Refused (a dialog opened meanwhile): ``eyes_owed`` stays, and the watcher's next
    look tries again (``Service._follow_look``)."""
    if getattr(client, "eyes_owed", False) is True:
        with contextlib.suppress(ControlError):
            client.run("history.options", **{OPTION: True})
            client.eyes_owed = False


# History Options, "Allow Non-Linear History" (off by default): a state is taken out alone, and the later ones stay.
SINGLE = "allowNonLinearHistory"


def knows_single(client) -> bool:
    """Whether this PhotoCraft can take one state out of the middle of its History (``single_steps``)."""
    try:
        return isinstance((client.run("history.options") or {}).get(SINGLE), bool)
    except (AttributeError, ControlError, TypeError):
        return False


def may_branch(client) -> bool:
    """Whether a new state may have come from another one than the one that stands before it. With that option on, whatever is done
    after an Undo comes behind the steps that were undone, with the next number (tried with 0.25)."""
    try:
        return (client.run("history.options") or {}).get(SINGLE) is not False
    except (AttributeError, ControlError, TypeError):
        return True


@contextlib.contextmanager
def single_steps(client):
    """While it lasts ``history.deleteState`` takes out one state from the middle of the History and leaves the later ones. Yields
    False where this PhotoCraft does not know that. The artist's own option is there again afterwards: a later delete that was meant
    for all the states from one on must not take out that one alone."""
    on = False
    try:
        on = (client.run("history.options") or {}).get(SINGLE)
        if on is False:
            client.single_owed = True
            on = (client.run("history.options", **{SINGLE: True}) or {}).get(SINGLE)
    except (AttributeError, ControlError, TypeError):
        pass
    try:
        yield on is True
    finally:
        with contextlib.suppress(ControlError):  # refused: a dialog has opened. The watcher's next look tries again
            all_steps(client)


def all_steps(client) -> None:
    """The artist's own option again after ``single_steps``, before states are deleted that belong together."""
    if getattr(client, "single_owed", False) is True:
        client.run("history.options", **{SINGLE: False})
        client.single_owed = False


class LayerSteps:
    """Caller holds the main sequence lock and validates each view before the next write.

    PhotoCraft drains multiple connections per frame. Use an independent
    authenticated stream for writes, with at most ONE in flight. Even a lost
    reply must not cause an automatic replay in a potentially different tab.
    """

    def __init__(self, client):
        self.client = client
        self.writer = None
        self.stamp = None
        self.counted = True  # whether a layer's eye is a History state now (``keep_out``)

    def __enter__(self):
        if type(self.client) is ControlClient and self.client.host == "127.0.0.1":
            writer = ControlClient(self.client.port, self.client.token_file, timeout=min(self.client.timeout, 1.5))
            try:
                writer._connect()
                writer.timeout = self.client.timeout
                if writer._sock is not None:
                    writer._sock.settimeout(writer.timeout)
            except (ControlError, OSError, ValueError):
                writer.close()  # Busy or single-connection host. Keep serial inspection.
            else:
                self.writer = writer
        self.counted = keep_out(self.client) is None
        return self

    def __exit__(self, *_):
        let_in(self.client)
        if self.writer is not None:
            self.writer.close()

    def inspect(self):
        view = self.client.call("ui.inspect")
        self.stamp = _stamp(view)
        return view

    def change(self, command, **params):
        if self.stamp is None or command not in ("layer.setProps", "layer.select"):
            raise ValueError("A layer switch requires a live document.")
        if type(self.client) is not ControlClient:
            self.client.run(command, **params)
            return self.inspect()
        # On a single stream consume the acknowledgement first. Do not
        # use call() for either write path, since it reconnects and retries.
        writer = self.writer or self.client
        writer._next_id += 1
        request = {"id": writer._next_id, "method": "engine.execute",
                   "params": {"command": command, "params": params}}
        before = self.stamp
        self.stamp = None
        try:
            writer._send(request)
            if self.writer is not None:
                # Give the write a head start. Correctness never depends on queue order.
                time.sleep(0.003)
                view = self.client.call("ui.inspect")
            reply = writer._receive()
        except (OSError, ValueError) as err:
            writer.close()
            raise ControlError("PhotoCraft lost the layer switch. Check the Layers panel.") from err
        if not isinstance(reply, dict) or reply.get("id") != request["id"] or not reply.get("ok"):
            writer.close()
            raise ControlError("PhotoCraft could not confirm the layer switch. Check the Layers panel.")
        if self.writer is None:
            return self.inspect()
        self.stamp = _stamp(view)
        # The inspection can win the race. Only repeat a read, never a write.
        if before == self.stamp:
            return self.inspect()
        return view
