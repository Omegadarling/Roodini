# SPDX-License-Identifier: Apache-2.0
"""Offer first what the artist usually keeps: an Automatic run's results in the order of the artist's own record.

Three records in the profile feed it, none with pixels or prompts:

* ``edit-choices.jsonl``: a line for every Automatic edit and Expand the artist kept or discarded
  (``Service._log_choice``): the labels offered and the one kept.
* ``removal-choices.jsonl``: the same for Automatic removals.
* ``canvas-reviews/*.json``: the stars the artist gave results on the review card (``canvas_results._Review``).

Only lines and ratings for the same kind of edit count (``edit_kind``, ``removal_kind``, ``EXPAND``). A line written
before the kind was recorded counts when it offered the same results (an edit or an Expand) or was a removal of a
selection the same size. The artist's stars come first: a result they rated higher is shown before one rated lower, and
one they never rated counts as ``NEUTRAL``. Then the results kept more often come first. A short record is only a hint:
with fewer than ``LEAST`` keeps (or ratings) for that kind the order Automatic chose stays. Nothing is hidden or
dropped; only the order changes, and the artist is told when the first result is another one than Automatic's.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from . import brand, edit_plan, removal_table

LEAST = 3          # keeps (or ratings) of this kind of edit before the record changes the order
NEUTRAL = 3.0      # what a result the artist never rated counts as among rated ones: the middle of five stars
RATINGS = 500      # the newest review files read; older ones are left
EXPAND = "expand"
CHOICES = {"edit": "edit-choices.jsonl", "remove": "removal-choices.jsonl"}
# The review card's tool (its ``operation``) for each kind of edit, for ratings saved before the kind was.
OPERATION = {"edit": "fill", "remove": "remove", EXPAND: "expand"}


def edit_kind(prompt: str, share: float) -> str:
    """An Automatic edit's kind: what Automatic picks its models by (``edit_plan.kind``). Something taken out of the whole
    photo is a kind of its own: Qwen makes both edits then, and a keep of one says nothing about Qwen or H3 for a night."""
    kind = edit_plan.kind(prompt, share)
    return "edit:away" if kind == "whole" and edit_plan.takes_away(prompt) else "edit:" + kind


def removal_kind(share: float) -> str:
    """An Automatic removal's kind: the size of selection Automatic picks its methods by (``removal_table.SIZES``)."""
    band = next((index for index, (below, _order) in enumerate(removal_table.SIZES) if share < below),
                len(removal_table.SIZES) - 1)
    return f"remove:{band}"


# A removal of only the thin line under a wide brush (``scratch``): what is best for things says nothing about it, so it has
# a record of its own.
LINE = "remove:line"


# One that takes after another result (``relatives``) says nothing about which model makes such an edit best.
RELATIVE = "edit:relative"


def kind_of(layer, kind: str, painted: float | None = None) -> str:
    """The kind one result ``layer`` of a run of ``kind`` counts for: a run may hold both, a removal of the thin line alone
    and one of all that was painted, ``painted`` of the picture."""
    if getattr(layer, "relative", False) is True:
        return RELATIVE
    if _tool(kind) != "remove":
        return kind
    if getattr(layer, "line", False) is True:
        return LINE
    return removal_kind(painted) if kind == LINE and isinstance(painted, float) else kind


def _tool(kind: str) -> str:
    return kind.split(":", 1)[0]


def filed_as(method: str) -> str:
    """The method a rating is filed under. Round 1 added who was paid to the card's title ("Made by fal.ai · paid");
    ratings keep the earlier names ("fal.ai cloud"), so ratings from before and after group together."""
    if method.startswith("Made by ") and method.endswith(" · paid"):
        return method[len("Made by "):-len(" · paid")] + " cloud"
    return method[:-len(" · paid")] if method.endswith(" · paid") else method


@dataclass(frozen=True)
class Offer:
    """The order to show the results in (their positions in Automatic's order) and what the artist is told."""

    order: list[int]
    note: str = ""


def _same_kind(row, kind: str, labels: list[str]) -> bool:
    """Whether a line of the choice log is an Automatic run of ``kind``."""
    if not isinstance(row, dict) or row.get("automatic") is not True:
        return False
    if isinstance(row.get("kind"), str):
        return row["kind"] == kind
    if _tool(kind) == "remove":
        share = row.get("share")
        return isinstance(share, (int, float)) and not isinstance(share, bool) and removal_kind(share) == kind
    offered = row.get("offered")
    return isinstance(offered, list) and sorted({str(label) for label in offered}) == sorted(set(labels))


def keeps(rows, kind: str, labels: list[str]) -> dict[str, int]:
    """How often each of ``labels`` was kept in an Automatic run of ``kind``."""
    counts: dict[str, int] = {}
    for row in rows:
        kept = row.get("kept") if isinstance(row, dict) else None
        if isinstance(kept, str) and kept in labels and _same_kind(row, kind, labels):
            counts[kept] = counts.get(kept, 0) + 1
    return counts


def stars(ratings, kind: str, labels: list[str]) -> dict[str, list[int]]:
    """The artist's stars for each of ``labels`` (as filed, ``filed_as``) on results of ``kind``."""
    filed = {filed_as(label) for label in labels}
    found: dict[str, list[int]] = {}
    for item in ratings:
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("kind"), str):
            if item["kind"] != kind:
                continue
        elif kind == LINE or item.get("operation") != OPERATION.get(_tool(kind)):
            continue
        method, rating = item.get("method"), item.get("rating")
        if method in filed and type(rating) is int and 1 <= rating <= 5:
            found.setdefault(method, []).append(rating)
    return found


def arrange(labels: list[str], rows, ratings, kind: str) -> Offer:
    """The order of an Automatic run's results ``labels`` (Automatic's order) by the artist's record of ``kind``: the
    lines of the choice log ``rows`` and the review card's ``ratings`` (dicts of kind or operation, method, rating)."""
    today = list(range(len(labels)))
    if len(labels) < 2 or len(set(labels)) < 2:
        return Offer(today)
    kept = keeps(rows, kind, labels)
    rated = stars(ratings, kind, labels)
    by_stars = sum(len(values) for values in rated.values()) >= LEAST
    by_keeps = sum(kept.values()) >= LEAST
    if not by_stars and not by_keeps:
        return Offer(today)
    mean = {method: sum(values) / len(values) for method, values in rated.items()}

    def score(index: int) -> float:
        return mean.get(filed_as(labels[index]), NEUTRAL) if by_stars else 0.0

    def count(index: int) -> int:
        return kept.get(labels[index], 0) if by_keeps else 0

    order = sorted(today, key=lambda index: (-score(index), -count(index), index))
    if order[0] == 0:
        return Offer(order)
    first = labels[order[0]]
    what = "a thin line" if kind == LINE else "a selection this size" if _tool(kind) == "remove" else "this kind of edit"
    if by_stars and score(order[0]) > score(0):
        note = f"{first} is shown first: you gave it the most stars for {what}."
    else:
        note = f"{first} is shown first: you kept it {count(order[0])} of {sum(kept.values())} times for {what}."
    return Offer(order, note)


def _rows(path: Path) -> list:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    rows = []
    for line in text.splitlines():
        try:
            rows.append(brand.method_ids(json.loads(line)))
        except ValueError:
            continue   # a line cut short by a crash is no reason to drop the others
    return rows


def _ratings(folder: Path) -> list[dict]:
    try:
        files = sorted(folder.glob("*.json"), key=lambda path: path.stat().st_mtime, reverse=True)[:RATINGS]
    except OSError:
        return []
    found = []
    for path in files:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        if not isinstance(record, dict) or not isinstance(record.get("results"), dict):
            continue
        for item in record["results"].values():
            item = brand.method_ids(item)
            if isinstance(item, dict):
                found.append({"kind": item.get("kind", record.get("kind")), "operation": record.get("operation"),
                              "method": item.get("method"), "rating": item.get("rating")})
    return found


def offer(labels: list[str], profile, kind: str) -> Offer:
    """``arrange`` with the records in ``profile`` (the companion's folder); Automatic's order without one."""
    if profile is None or not kind:
        return Offer(list(range(len(labels))))
    folder = Path(profile)
    log = CHOICES["remove" if _tool(kind) == "remove" else "edit"]
    return arrange(labels, _rows(folder / log), _ratings(folder / "canvas-reviews"), kind)
