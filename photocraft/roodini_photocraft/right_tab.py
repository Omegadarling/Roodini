# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Every command goes into the picture it is meant for, whatever tab somebody clicks meanwhile.

PhotoCraft runs most commands in the tab in front, and closes a tab by its number, which moves when somebody closes one before it. So
before such a command Roodini looks which tab is in front and where its own are, and sends the command in the same frame of
PhotoCraft's window (``ControlClient.at_once``): no click comes in between. A tab that Roodini has opened for itself is known by its name
(``Tab``), and only such a tab is ever closed by it (``PhotoCraftBridge._close``)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

RUN = "engine.execute"
TURNS = 8  # so often the right tab is brought to the front again before Roodini gives up


class Tab(int):
    """A tab Roodini opened for itself: the number it had then, and its name, which no other open tab had. To whoever wants a number
    it is that number; ``PhotoCraftBridge`` finds the tab by its name again when it has moved."""

    name: str

    def __new__(cls, index: int, name: str) -> Tab:
        made = super().__new__(cls, index)
        made.name = str(name)
        return made


def at_once(client: Any, decide: Callable[[dict], tuple[str, dict] | None], look: Callable[[], dict] | None = None) -> Any:
    """``ControlClient.at_once``. Any other client is asked and then told, one after the other; ``look``: what it is asked with."""
    if getattr(type(client), "at_once", None) is not None:
        return client.at_once(decide)
    wanted = decide((look() if look is not None else client.call("ui.inspect")) or {})
    if wanted is None:
        return None
    method, params = wanted
    return client.run(params["command"], **params["params"]) if method == RUN else client.call(method, **params)


def command(name: str, /, **params: Any) -> tuple[str, dict]:
    """An engine command as ``at_once`` wants it from ``decide``."""
    return RUN, {"command": name, "params": params}


def in_front(view: dict) -> dict:
    """The row of the tab in front in a look at PhotoCraft (``ui.inspect``), {} where there is none."""
    session = view.get("session") or {}
    return next((tab for tab in session.get("documents") or [] if tab.get("index") == session.get("active")), {})


def run_if(client: Any, right: Callable[[dict], bool], name: str, /, **params: Any) -> tuple[bool, Any]:
    """An engine command for the picture in front, run only if ``right`` says yes to a look at PhotoCraft (``ui.inspect``) in the same
    moment: (whether it was, its answer). What ``right`` raises is raised."""
    ran = False

    def decide(view: dict) -> tuple[str, dict] | None:
        nonlocal ran
        ran = bool(right(view))
        return command(name, **params) if ran else None

    answer = at_once(client, decide)
    return ran, answer


def same_tab(row: Any, tabs: list[dict]) -> bool:
    """Whether the tab that ``row`` describes is still at its place among ``tabs``, and nothing was done in it since."""
    now = next((tab for tab in tabs if tab.get("index") == row.get("index")), None)
    return now is not None and all(now.get(key) == row.get(key) for key in ("name", "path", "width", "height", "revision"))
