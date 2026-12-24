# SPDX-License-Identifier: Apache-2.0
"""The names the setup's card, the first removal and the tools' tests agree on, and the card's place in the toolbars."""

import inspect
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT.parent / "gimp-roodini")]

from PIL import Image  # noqa: E402
from roodini_photocraft import bridge, canvas_card, canvas_layout, first_lesson, guide_card, service, setup_run, try_out  # noqa: E402
from roodini_photocraft.scale import px  # noqa: E402

NAMES = {
    guide_card: {"setup_of": "ws", "offer": "ws calm", "open_card": "ws page", "build": "card", "close": "card"},
    first_lesson: {
        "step": "pc job run mode", "view_for": "canvas bars box size card", "Lesson.open": "self task",
        "Lesson.show_me": "self step", "Lesson.skip": "self", "Lesson.own_photo": "self"},
    try_out: {"next_part": "setup service", "run": "model app cancel"},
    bridge: {"PhotoCraftBridge.open_sample": "self picture name"},
    canvas_layout: {"corner": "bounds size key pins sizes points area avoid spot"},
    canvas_card: {"Card.put_away": "self"},
    setup_run: {f"Setup.{name}": args for name, args in {
        "next_card": "self", "engine_failed": "self", "beginner": "self", "untested": "self", "notice": "self", "want": "self model_id",
        "leave_out": "self model_id", "size": "self part"}.items()},
}
WINDOW = (0, 0, 1920, 1040)
CANVAS = (80, 124, 1570, 984)


class Contract(unittest.TestCase):
    def test_the_names_and_their_arguments(self):
        for module, names in NAMES.items():
            for name, args in names.items():
                with self.subTest(f"{module.__name__}.{name}"):
                    found = module
                    for part in name.split("."):
                        found = getattr(found, part)
                    given = list(inspect.signature(found).parameters.values())
                    self.assertEqual([p.name for p in given][:len(args.split())], args.split())
                    self.assertTrue(all(p.default is not p.empty for p in given[len(args.split()):]), "a new argument needs a default")

    def test_a_run_says_how_its_results_ended(self):
        state = service.JobState()
        self.assertEqual(state.snapshot()["ended"], "")
        state.ended = "kept"
        self.assertEqual(state.snapshot()["ended"], "kept")

    def test_the_sample_and_its_tasks(self):
        told = json.loads((first_lesson.SAMPLES / "beach-walk.json").read_text(encoding="utf-8"))
        with Image.open(first_lesson.SAMPLES / told["file"]) as picture:
            self.assertEqual(list(picture.size), told["size"])
        self.assertEqual([(t["key"], t["needs"]) for t in told["tasks"]], [("sky", ""), ("person", "small")])
        for task in told["tasks"]:
            left, top, width, height = task["box"]
            self.assertTrue(0 <= left < left + width <= told["size"][0] and 0 <= top < top + height <= told["size"][1], task["key"])
            self.assertTrue(task["strokes"])


class ItsPlace(unittest.TestCase):
    """``canvas_layout.corner``: the top left of the canvas, off everything else, or nowhere."""

    def at(self, size=(320, 236), sizes=None, points=None, pins=None, **more):
        return canvas_layout.corner(WINDOW, px(size), "panel:guide", pins or {}, sizes or {}, points or {}, **{"area": CANVAS, **more})

    def test_the_top_left_of_the_canvas(self):
        gap = px(canvas_layout.GAP)
        self.assertEqual(self.at(), (CANVAS[0] + gap, CANVAS[1] + gap))

    def test_off_what_lies_there(self):
        bar = {"operations": px((666, 54))}
        point = self.at(sizes=bar, points={"operations": (90, 134)})
        self.assertTrue(point[1] >= 134 + bar["operations"][1] or point[0] >= 90 + bar["operations"][0], point)
        spot = (100, 140, 400, 400)
        left, top = self.at(spot=spot)
        self.assertTrue(left >= spot[2] or top >= spot[3], (left, top))

    def test_where_it_was_dragged(self):
        self.assertEqual(self.at(pins={"panel:guide": [1.0, 0.0]}), (WINDOW[2] - px(320), 0))

    def test_nowhere_without_room(self):
        self.assertIsNone(self.at(area=(80, 124, 300, 300)))
        everything = {"results": (CANVAS[2] - CANVAS[0], CANVAS[3] - CANVAS[1])}
        self.assertIsNone(self.at(sizes=everything, points={"results": CANVAS[:2]}))


if __name__ == "__main__":
    unittest.main()
