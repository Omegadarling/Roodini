"""Round 1 follow-ups made while merging: the paid wording on + More and on the Expand card."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from roodini_photocraft import canvas_cloud, canvas_results  # noqa: E402

CLOUD = "cloud:openai:gpt-image-2.5-flare"


def results_with(model):
    return SimpleNamespace(card=SimpleNamespace(bar=SimpleNamespace(_model=lambda: model)))


class MoreHint(unittest.TestCase):
    def test_a_cloud_model_picked_by_hand_says_more_is_another_paid_request(self):
        # In the words of the card's paid line before the first run (round 1 review: one wording for the cost).
        text = canvas_results._Results._more_tip(results_with(CLOUD))
        self.assertEqual(text, "Makes more to compare, with the same settings. "
                               "This uses OpenAI (paid) again and sends the whole picture.")

    def test_local_models_and_automatic_keep_the_plain_hint(self):
        for model in ("auto", "flux3-klein", "", None):
            self.assertEqual(canvas_results._Results._more_tip(results_with(model)),
                             "Makes more to compare, with the same settings.")


class ExpandLine(unittest.TestCase):
    def test_a_cloud_model_picked_by_hand_for_expand_says_the_picture_is_sent(self):
        bar = SimpleNamespace(_model=lambda: CLOUD)
        self.assertEqual(canvas_cloud.paid_line(bar, "expand", {}),
                         "This uses OpenAI (paid) and sends the whole picture.")


if __name__ == "__main__":
    unittest.main()
