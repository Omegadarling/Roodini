# SPDX-License-Identifier: Apache-2.0
"""Whatever the engine's setup and the start doctor can answer has a screen in PhotoCraft: a reason never ends in silence."""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from roodini_photocraft import setup_view, setup_words  # noqa: E402

from roodini import comfy_setup, engine_doctor, engine_folder  # noqa: E402


class ReasonTests(unittest.TestCase):
    def reasons(self) -> set[str]:
        """Every word that stands in the code where a reason is given."""
        found = {name for name, _pattern in engine_doctor.RULES} | set(engine_doctor._ENDS.values()) | set(comfy_setup.SENTENCES)
        for module in (comfy_setup, engine_doctor, engine_folder):
            source = Path(module.__file__).read_text(encoding="utf-8")
            found |= set(re.findall(r'(?:StepError|DownloadError)\(\s*"(\w+)"', source))
            found |= set(re.findall(r'return "(\w+)", ', source)) | set(re.findall(r'_taken\(folder, "(\w+)"', source))
        # A library that does not load is settled first; Pause is no trouble; a taken port only leads to the next one.
        return found - {"library", "cancelled", "port"}

    def test_every_reason_has_a_screen(self):
        reasons = self.reasons()
        self.assertGreater(len(reasons), 15)
        screens = {**setup_view.SOFT, **setup_view.HARD}
        self.assertEqual(sorted(reasons - set(screens)), [])
        self.assertEqual(sorted({screens[why] for why in reasons} - set(setup_words.S)), [])

    def test_what_passes_by_itself_is_what_the_steps_wait_for(self):
        self.assertLessEqual({"held", "disk", "drive"}, set(setup_view.SOFT))
        self.assertTrue(set(engine_doctor.CARD).isdisjoint(setup_view.SOFT))


if __name__ == "__main__":
    unittest.main()
