# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 4 merge: the Select models the engine group added get plain words like every catalog download."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-openfill"), str(ROOT / "photocraft" / "tests")]

from openfill_photocraft import names  # noqa: E402

CATALOG = ROOT / "models" / "catalog.json"


class SelectModelsHavePlainWords(unittest.TestCase):
    def test_the_select_models_have_their_plain_words(self):
        ids = [m["id"] for m in json.loads(CATALOG.read_text("utf-8"))["models"] if m["id"].startswith("wevisone")]
        self.assertEqual(sorted(ids), ["wevisone-vl-2b-bf16", "wevisone-vl-2b-int8"])
        self.assertEqual([i for i in ids if i not in names.CATALOG], [])

    def test_the_select_model_words_carry_no_codes(self):
        for key in ("wevisone-vl-2b-int8", "wevisone-vl-2b-bf16"):
            self.assertNotIn("INT8", names.CATALOG[key])
            self.assertNotIn("BF16", names.CATALOG[key])


if __name__ == "__main__":
    unittest.main()
