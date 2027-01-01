# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""How a layer of Roodini's was made, in its name: "Object Removal · RORem", "Generative Fill: a red door · Qwen".

While the results wait their card names the method. After Keep only the layer is left, so its name says it from then on:
in the Layers panel, in every file format that keeps layers, and for the note about AI that a saved picture can carry
(save_picture). ``sign`` writes the name, ``read`` reads it back. The beginning of the name is what it always was: that
is how Roodini finds its own layers (layer_scope.is_result), the ones made by earlier versions too."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from . import names

DOT = " · "
NUMBER = re.compile(r" \(\d+\)$")  # one of several results that wait
SERVICE = re.compile(r"(?:Edit|Remove|Outpaint|Generate) \(([^)]*)\)")  # a paid service's (cloud_jobs), which is named already
NO_WORDS = "outpaint"  # what a job is told where nobody typed what the new border should show (canvas_submit)
VIEWS = ("wide", "close")  # how much of the picture a model saw (outpaint): for the choice, and nothing once it is made
WITHOUT_AI = "without AI"  # names.RESULTS: the patch, the colours and the letters that no model makes
# The beginnings of the names, and what each tool does, for a sentence about the finished picture.
REMOVED, CHANGED, LARGER, MADE = "removed", "changed", "larger", "made"
TOOLS = {"Object Removal": REMOVED, "Remove": REMOVED, "Generative Fill": CHANGED, "Edit": CHANGED,
         "Generative Expand": LARGER, "Outpaint": LARGER, "Generate": MADE, "Text to Image": MADE}


def method(label: object, name: str = "", places: Iterable[str] = ()) -> str:
    """The method in ``label`` (``PCLayer.label``, or what the job said it ran with) as a layer's name says it: without
    its codes, without the computer it ran on (one of ``places``), and without the paid service that the layer's ``name``
    has already."""
    service = SERVICE.match(name)
    parts = [part.strip() for part in names.result(names.plain(str(label or ""), places)).split("·")]
    known = {"paid", *VIEWS, (service.group(1) if service else "").casefold()}
    said = [part for part in parts if part and part.casefold() not in known and not part.startswith("Made by ")]
    if service:
        said = [part for part in said if part.casefold() not in service.group(1).casefold()]
    return " ".join(said)


def sign(name: str, label: object, places: Iterable[str] = ()) -> str:
    """``name`` with the method that made the layer, before its number: "Object Removal · RORem (2)". As it is where the
    method is not known or stands there already."""
    said, number = method(label, name, places), NUMBER.search(name)
    base = NUMBER.sub("", name)
    if not said or base.endswith(DOT + said):
        return name
    return base + DOT + said + (number.group(0) if number else "")


def larger(name: str) -> str:
    """The name of an Expand's result that was made as an Edit of the new border, as another computer does it:
    "Generative Expand: a beach" for "Generative Fill: a beach", without the word that stands for no words."""
    if not name.startswith("Generative Fill"):
        return name
    rest = name.removeprefix("Generative Fill")
    return "Generative Expand" + re.sub(rf"^: {NO_WORDS}(?=$| \()", "", rest)


def unsigned(name: str) -> str:
    """``name`` without its method and its number: what the folder of several results, or a new picture, is called after."""
    base = NUMBER.sub("", name)
    return base.rpartition(DOT)[0] or base


@dataclass(frozen=True)
class Step:
    """What one layer of Roodini's did: ``does`` (REMOVED, CHANGED, LARGER or MADE), ``method`` ("" for a layer of an
    earlier version) and ``words``, what was asked for."""

    does: str
    method: str = ""
    words: str = ""

    @property
    def ai(self) -> bool:
        return WITHOUT_AI not in self.method


def read(name: object) -> Step | None:
    """What the layer called ``name`` did, or None where it is not one of Roodini's."""
    text = NUMBER.sub("", " ".join(str(name or "").split()))
    head = next((tool for tool in TOOLS if re.match(re.escape(tool) + r"(?=$|[ :(])", text)), "")
    if not head:
        return None
    rest, service = text[len(head):], SERVICE.match(text)
    if service:
        rest = text[service.end():]
    elif head in ("Edit", "Remove", "Outpaint"):
        return None  # those are only ever a service's: "Edit 2" is a layer of the person's
    words, _, by = rest.rpartition(DOT) if DOT in rest else (rest, "", "")
    if service:
        by = service.group(1).replace("·", " ") + (f" {by}" if by else "")
    words, does = words.removeprefix(":").strip(), TOOLS[head]
    if words == NO_WORDS:  # an Expand on another computer, by an earlier version
        words, does = "", LARGER
    return Step(does, " ".join(by.split()), words)


def steps(rows: Iterable[dict]) -> list[Step]:
    """What the visible layers of a picture did, each once and in the order they were made (the lowest first). ``rows``:
    its layer tree as ``document.inspect`` gives it, the topmost first."""
    found: list[Step] = []

    def look(level):
        for row in reversed([row for row in level or () if isinstance(row, dict)]):
            if row.get("visible") is False:
                continue
            if row.get("children"):
                look(row["children"])
                continue
            step = read(row.get("name")) if str(row.get("kind") or "").casefold() != "type" else None
            if step is not None and step not in found:
                found.append(step)

    look(rows)
    return found
