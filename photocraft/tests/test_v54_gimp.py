"""The ComfyUI that Roodini in GIMP works with, on the page of the other ways."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]
import test_setup_run as world  # noqa: E402
from test_v54_start import Start  # noqa: E402

from roodini import engine_removal  # noqa: E402

PEOPLE = world.PEOPLE


class Named(Start):
    def test_on_the_page_of_the_other_ways(self):
        hers = self.gimps(PEOPLE)
        for window in (True, False):
            with self.subTest(window=window):
                setup = self.make(self.make_app(), window=window, hold=window)
                self.assertTrue(setup.start(0))
                self.assertEqual(self.key(setup), "plan")
                self.press(setup, "ways")
                self.key(setup)
                line = next(c[2] for c in setup.view().choices if c[0] == "theirs")
                self.assertEqual((setup.wish, self.queued()), (None, []), "named, not used")
                self.assertIn(str(hers), line)
                self.assertEqual(self.press(setup, "use", "theirs"), "theirs")
                setup.leave()

    def test_roodinis_own_engine_is_no_other_comfyui(self):
        """GIMP's Roodini works with the engine that Roodini itself has put there."""
        config = self.root / "roaming" / "GIMP" / "3.2" / "roodini" / "config.json"
        self.engine()
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(json.dumps({"comfy_dir": str(self.comfy)}), encoding="utf-8")
        self.assertTrue(engine_removal.ours(self.comfy))
        setup = self.make()
        self.assertIsNone(setup._find_theirs())


del Start


if __name__ == "__main__":
    unittest.main()
