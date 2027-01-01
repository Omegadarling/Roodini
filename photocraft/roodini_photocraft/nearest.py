# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Where the keyboard goes on a card: what an arrow key points at, and what is nearest to a control that has gone.

Boxes are (left, top, right, bottom). The order of Tab is the card's own matter (``Card.controls``)."""

from __future__ import annotations

from collections.abc import Sequence

Box = tuple[int, int, int, int]


def box_of(widget) -> Box | None:
    """Where ``widget`` lies on the screen, None while nobody knows: it has just come, or its window is not there."""
    wide, high = widget.winfo_width(), widget.winfo_height()
    if wide <= 1 or high <= 1:
        return None
    left, top = widget.winfo_rootx(), widget.winfo_rooty()
    return left, top, left + wide, top + high


def _gap(a0: int, a1: int, b0: int, b1: int) -> int:
    return max(0, b0 - a1, a0 - b1)


def same_row(a: Box, b: Box) -> bool:
    return min(a[3], b[3]) - max(a[1], b[1]) > min(a[3] - a[1], b[3] - b[1]) / 2


def towards(here: Box, others: Sequence[Box], key: str) -> int | None:
    """Which of ``others`` the arrow key ``key`` points at from ``here``: in its own row for Left and Right, in the next row for Up and
    Down, there the one that lies straight above or below, else the one nearest to that. None where there is nothing."""
    if key in ("Left", "Right"):
        side = 1 if key == "Right" else -1
        row = [i for i, box in enumerate(others) if same_row(here, box) and side * (box[0] + box[2] - here[0] - here[2]) > 0]
        return min(row, key=lambda i: _gap(here[0], here[2], others[i][0], others[i][2]), default=None)
    down = key == "Down"
    beyond = [i for i, box in enumerate(others) if not same_row(here, box) and ((box[1] + box[3] > here[1] + here[3]) is down)]
    if not beyond:
        return None
    first = others[min(beyond, key=lambda i: _gap(here[1], here[3], others[i][1], others[i][3]))]
    row = [i for i in beyond if same_row(first, others[i])]
    middle = here[0] + here[2]
    return min(row, key=lambda i: (_gap(here[0], here[2], others[i][0], others[i][2]), abs(others[i][0] + others[i][2] - middle)))


def nearest(here: Box, others: Sequence[Box]) -> int | None:
    """Which of ``others`` lies nearest to ``here``, where a control was."""
    def far(i: int) -> tuple[int, int]:
        box = others[i]
        wide, high = _gap(here[0], here[2], box[0], box[2]), _gap(here[1], here[3], box[1], box[3])
        middles = abs(box[0] + box[2] - here[0] - here[2]) + abs(box[1] + box[3] - here[1] - here[3])
        return wide * wide + high * high, middles

    return min(range(len(others)), key=far, default=None)
