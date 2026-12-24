"""The folder that Roodini chose by itself cannot be made: said on the page about the place, before anything is loaded."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path[:0] = [str(Path(__file__).parent)]
import test_setup_run as tsr  # noqa: E402

from roodini import computer  # noqa: E402

World = tsr.World
for name in [n for n, v in vars(tsr).items() if isinstance(v, type) and issubclass(v, unittest.TestCase)]:
    delattr(tsr, name)


class Place(World):
    def test_it_is_told_before_anything_is_loaded(self):
        setup = self.make()
        self.assertTrue(setup.start(0))
        self.assertEqual(self.key(setup), "plan")
        with patch.object(computer, "_can_write", return_value=False):
            self.assertEqual(self.press(setup, "start"), "place")
        self.assertIn("Windows does not let Roodini write there.", setup.view().lines)
        self.assertEqual((getattr(self.stored(), "made", 0), self.queued(), self.wakes), (0, [], 0))
        self.chosen = str(self.root / "another")
        self.assertEqual(self.press(setup, "folder"), "plan")
        self.press(setup, "start")
        self.assertTrue(self.stored().made)
        self.assertEqual(Path(self.stored().engine_dir), self.root / "another")


del World


if __name__ == "__main__":
    unittest.main()
