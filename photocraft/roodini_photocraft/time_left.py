# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""How long the rest of a job in parts takes: "Part 5 of 14" says nothing to somebody who wants to know whether there is time for
a coffee. The parts of one Expand are about equally much work, so the ones that are done tell it. The first one also waited for the
model, and that is not counted."""

from __future__ import annotations

import time
from statistics import median_low

LAST = 5  # parts by which the ones to come are reckoned


class Parts:
    """The parts of one job. The service says when it goes on to the next one, the card asks how long the rest takes."""

    def __init__(self, total: int, clock=time.monotonic) -> None:
        self.total, self.clock = total, clock
        self.ends = [clock()]  # when it began to draw, then the end of each part
        self._draws = False

    def drawing(self) -> None:
        """The engine draws. The first time that is when the model has come."""
        if not self._draws:
            self._draws = True
            if len(self.ends) == 1:
                self.ends[0] = self.clock()

    def done(self) -> None:
        self.ends.append(self.clock())

    def left(self) -> float | None:
        """Seconds until the last part is done, or None before the first one is, and when there is no other."""
        made = len(self.ends) - 1
        if not made or made >= self.total:
            return None
        took = [end - begun for begun, end in zip(self.ends, self.ends[1:], strict=False)]
        # From the second one on without the first at all: those are whole ones. The middle one of the last few: somebody else's job on
        # a shared computer holds up one part, and none of those that are still to come.
        each = median_low((took[1:] or took)[-LAST:])
        spent = self.clock() - self.ends[-1]
        return max(each * (self.total - made) - min(spent, each), 0.0)


def words(seconds: float | None) -> str:
    """"about 4 minutes left", or "" where nobody knows."""
    if seconds is None:
        return ""
    if seconds < 45:
        return "less than a minute left"
    minutes = max(1, round(seconds / 60))
    return "about a minute left" if minutes == 1 else f"about {minutes} minutes left"
