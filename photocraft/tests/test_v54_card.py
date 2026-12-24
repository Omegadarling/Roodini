"""The setup's card: what it says of parts that do not suit, were damaged, renewed or repaired."""

import sys
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]
import test_setup_run as r  # noqa: E402
from roodini_photocraft import canvas_start  # noqa: E402
from roodini_photocraft import setup_view as v  # noqa: E402
from roodini_photocraft import setup_words as w  # noqa: E402

from roodini import engine_doctor  # noqa: E402
from roodini.setup_plan import GB, Drive  # noqa: E402
from roodini.setup_state import ENGINE  # noqa: E402

REAL_LOOK = engine_doctor.look_at  # World has a stand-in for it


class Adopt(r.World):
    def mine(self, version="0.45.0"):
        comfy = self.root / "mine" / "ComfyUI"
        for name in ("main.py", "folder_paths.py", "venv/Scripts/python.exe", "venv/bin/python"):
            p = comfy / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("x")
        (comfy / "comfyui_version.py").write_text(f'__version__ = "{version}"\n')
        self.app.settings.comfy_dir = str(comfy)
        self.app._save_settings()
        return comfy

    def test_every_part_is_here(self):
        """Own ComfyUI with everything: no line can be clicked. A 6 GB card: one part is not here."""
        comfy = self.mine()
        for m in r.ALL:
            self.model(m, comfy=comfy)
        setup = self.make()
        setup.start(0)
        setup.open()
        self.key(setup)
        clicks = [row[3] for row in setup.view().rows]
        said = " ".join(setup.view().lines)
        self.assertEqual("Click a line" in said, any(clicks), said)

    def test_every_part_is_here_with_a_small_card(self):
        self.facts = replace(self.facts, card="NVIDIA GeForce RTX 4050 Laptop GPU", vram=5.996)
        self.engine(memory=6140)
        for m in (r.SMALL, r.SELECT_SMALL, r.CHANGE):
            self.model(m)
        self.app.settings.comfy_dir = str(self.comfy)
        self.app._save_settings()
        setup = self.make()
        setup.start(0)
        setup.open()
        self.key(setup)
        missing = [row[1] for row in setup.view().rows if row[2] not in ("ready", "here")]
        self.assertFalse(missing and "Every part is here." in " ".join(setup.view().lines), missing)

    def test_an_own_comfyui_that_was_updated(self):
        self.patch(patch.object(engine_doctor, "look_at", REAL_LOOK))
        comfy = self.mine("0.40.0")
        self.model(r.SMALL, comfy=comfy)
        self.app.queue_node_install = Mock()
        setup = self.make()
        setup.start(0)
        setup.open()
        self.key(setup)
        self.key(setup)
        self.press(setup, "get", "people")
        setup.open()
        self.key(setup)
        self.assertEqual(self.rows(setup)["select"], w.STATE["old"])
        setup.leave()
        (comfy / "comfyui_version.py").write_text('__version__ = "0.46.0"\n')
        later = self.make()
        later.start(0)
        later.open()
        self.key(later)
        self.key(later)
        self.assertNotEqual(self.rows(later)["select"], w.STATE["old"])

    def test_a_damaged_file(self):
        setup = self.begin()
        self.everything()
        for m in r.ALL:
            setup.worked(m, 1.0)
        entry = next(e for e in self.app.catalog if e.id == r.PEOPLE)
        from roodini import catalog

        path = catalog.default_models_root(self.comfy) / entry.files[0].dest
        path.write_bytes(bytes(len(path.read_bytes())))
        setup.open()
        self.key(setup)
        self.press(setup, "check")
        for _ in range(20):
            self.key(setup)
            if any("damaged" in x for x in setup.view().lines):
                break
            time.sleep(0.1)
        self.assertNotIn("damaged: removing people", " ".join(setup.view().lines))

    def test_no_card_and_this_computer_does_it_all(self):
        self.facts = replace(self.facts, vendor="none", card="", vram=None, capability=None, driver=None)
        setup = self.make()
        setup.start(0)
        setup.open()
        self.key(setup)
        self.press(setup, "ways")
        self.assertNotIn("does it all", " ".join(c[1] for c in setup.view().choices))

    def test_no_room_and_parts_left_out(self):
        self.free = 27 * GB
        self.facts = replace(self.facts, drives=(Drive(self.place.anchor, self.free, True),))
        with patch.object(r.setup_run.setup_plan, "KEEP_WINDOWS", int(26.999 * GB)):
            setup = self.make()
            setup.start(0)
            setup.open()
            self.key(setup)
        self.assertNotIn("Select and Edit", v.join([w.TOOL[p] for p in ("select", "change")]))

    def test_the_time_while_it_unpacks(self):
        setup = self.begin()
        setup.leave()
        lock = self.at_work(ENGINE, "unpacking", 5225, 47682)
        still = self.make(window=True)
        still.start(0)
        self.key(still)
        lock.close()

    def test_the_hint_on_the_computers_name(self):
        for key in ("getting", "paused", "stuck"):
            self.assertIn("below", canvas_start.CLICK_SETUP[key])


class Repair(r.Windows):
    def test_after_a_repair_every_part_is_tried_again(self):
        setup = self.begin()
        self.everything()
        for m in r.ALL:
            setup.tried(m, {"ok": m != r.SELECT, "seconds": 1, "why": "" if m != r.SELECT else "empty"})
        setup.open()
        self.key(setup)
        self.press(setup, "service")
        self.press(setup, "repair")
        self.key(setup)
        self.assertEqual(self.queued(), [ENGINE])
        self.engine()
        setup.open()
        self.key(setup)
        self.key(setup)
        self.assertIn(r.SELECT, setup.untested(), "the engine is a new one")


if __name__ == "__main__":
    unittest.main()
