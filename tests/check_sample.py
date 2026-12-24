# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Check of the picture for the guided first removal (not a unit test), by hand before each release and whenever something in
photocraft/roodini_photocraft/samples has changed: whoever paints roughly where the card says gets a good first result.

    python tests/check_sample.py

Twenty shaky hands paint over each thing, and Roodini's own rules say what the card and Automatic do then. It needs neither
PhotoCraft nor an engine, so it cannot say how clean the results are. Look at both in PhotoCraft: the first thing removed
without AI, the second one by LaMa alone, which is all that most laptops have."""

from __future__ import annotations

import math
import random
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini")]

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat  # noqa: E402
from roodini_photocraft import first_lesson, removal_plan, service  # noqa: E402
from roodini_photocraft.removal_advice import TEXTURE_REMOVAL  # noqa: E402

HANDS = 20
SKY, GRAIN = 500, 2.0  # pixels of clear sky around the first thing, and how much one of them may differ from those around it
OWN_ENGINE = SimpleNamespace(settings=SimpleNamespace(remote_fibo=False))


def painted(size: tuple[int, int], strokes: list, brush: float) -> Image.Image:
    """The selection PhotoCraft's Selection Brush leaves."""
    out, half = Image.new("L", size), brush / 2
    pen = ImageDraw.Draw(out)
    for stroke in strokes:
        pen.line([tuple(p) for p in stroke], fill=255, width=round(brush), joint="curve")
        for x, y in stroke:
            pen.ellipse((x - half, y - half, x + half, y + half), fill=255)
    return out


def hands(task: dict[str, Any], size: tuple[int, int], count: int = HANDS) -> list[Image.Image]:
    """What ``count`` people select who paint over the thing: beside the line, in a wobble, with a brush of about that size."""
    rnd, out, off = random.Random(1), [], task["brush"] / 8
    for _ in range(count):
        wave, strokes = rnd.uniform(0, math.tau), []
        for stroke in task["strokes"]:
            aside, down = rnd.uniform(-off, off), rnd.uniform(-off, off)
            line = first_lesson._growing(stroke, 12)[-1]
            strokes.append([(x + aside + off * math.sin(wave + i), y + down + off * math.cos(wave + 1.7 * i)) for i, (x, y) in enumerate(line)])
        out.append(painted(size, strokes, task["brush"] * rnd.uniform(0.9, 1.1)))
    return out


def automatic(picture: Image.Image, selection: Image.Image, *available: str) -> str:
    """The method Automatic takes first for this selection where ``available`` is installed."""
    share = ImageStat.Stat(selection).mean[0] / 255
    rated = removal_plan.rated(share, set(available))
    return rated[0] if rated else service._older_method(OWN_ENGINE, set(available), picture, selection)


def said(task: dict[str, Any], selection: Image.Image) -> str:
    """The card's step when somebody has painted this."""
    left, top, right, bottom = selection.getbbox()
    front = {"index": 0, "name": f"{first_lesson.sample().name}.png", "path": "", "width": selection.width, "height": selection.height}
    look = {"connected": True, "document": front, "tabs": (front,), "selection": [left, top, right - left, bottom - top]}
    return first_lesson.step(look, {"serial": 0, "state": "idle"}, first_lesson.Run(task))


def grain(picture: Image.Image, task: dict[str, Any]) -> float:
    """How restless the sky around the thing is."""
    x, y, wide, high = task["box"]
    left, top = max(0, round(x + (wide - SKY) / 2)), max(0, round(y + (high - SKY) / 2))
    box = left, top, min(picture.width, left + SKY), min(picture.height, top + SKY)
    near, mask = picture.crop(box), Image.new("L", picture.size, 255)
    ImageDraw.Draw(mask).rectangle((x - 20, y - 20, x + wide + 20, y + high + 20), fill=0)
    return max(ImageStat.Stat(ImageChops.difference(near, near.filter(ImageFilter.GaussianBlur(3))), mask.crop(box)).rms)


def main() -> int:
    wrong = []

    def check(good: Any, words: str) -> None:
        print("ok   " if good else "WRONG", words)
        if not good:
            wrong.append(words)

    sample = first_lesson.sample()
    if sample is None:
        check(False, "the picture or its data is missing")
        return 1
    with Image.open(sample.picture) as opened:
        picture = opened.convert("RGB")
    check(picture.size == sample.size, f"{sample.picture.name} is {picture.width} x {picture.height}, as its data says")
    check(sample.picture.stat().st_size < 600_000, f"{sample.picture.stat().st_size / 1000:.0f} KB")
    for task in sample.tasks:
        key, (x, y, wide, high) = task["key"], task["box"]
        check(x >= 0 and y >= 0 and x + wide <= picture.width and y + high < picture.height * 0.95, f"{key}: in the picture, and not at its lower edge")
        selections = hands(task, picture.size)
        steps = sorted({said(task, s) for s in selections})
        check(steps == ["press"], f"{key}: {HANDS} hands are told {steps}")
        if task["needs"]:
            methods = sorted({automatic(picture, s, "lama-big") for s in selections})
            check(methods == ["lama-big"], f"{key}: with the smallest part alone Automatic takes {methods}")
        else:
            methods = sorted({automatic(picture, s) for s in selections})
            check(methods == [TEXTURE_REMOVAL], f"{key}: without AI Automatic takes {methods}")
            check(grain(picture, task) <= GRAIN, f"{key}: clear sky around it, with a grain of {grain(picture, task):.1f}")
    print(f"{len(wrong)} wrong" if wrong else "all right")
    return len(wrong)


if __name__ == "__main__":
    sys.exit(main())
