import unittest

from instruments import inference
from tools.dev import instrument_gating_sweep


class InstrumentStabilityTests(unittest.TestCase):
    def test_select_stable_marks_low_support_as_uncertain(self):
        candidates = [
            {"name": "piano", "confidence": 0.9, "window_support": 0.8},
            {"name": "violin", "confidence": 0.8, "window_support": 0.2},
        ]
        selected, uncertain, suppressed = inference._select_stable(
            candidates, {"whitelist": [], "blacklist": []}, 0.5, 5)
        self.assertEqual([item["name"] for item in selected], ["piano"])
        self.assertEqual(uncertain[0]["name"], "violin")
        self.assertEqual(uncertain[0]["reason"], "window_support")
        self.assertEqual(suppressed, [])

    def test_policy_precedes_support_and_status(self):
        candidates = [
            {"name": "voice", "confidence": 0.9, "window_support": 0.2},
            {"name": "piano", "confidence": 0.8, "window_support": 0.8},
        ]
        selected, uncertain, suppressed = inference._select_stable(
            candidates, {"whitelist": ["piano", "voice"], "blacklist": ["voice"]}, 0.5, 5)
        self.assertEqual([item["name"] for item in selected], ["piano"])
        self.assertEqual(suppressed[0]["name"], "voice")
        self.assertEqual(inference._status(selected, uncertain, suppressed), "ok")
        self.assertEqual(inference._status([], [{"name": "violin"}], []), "uncertain")
        self.assertEqual(inference._status([], [], suppressed), "filtered")
        self.assertEqual(inference._status([], [], []), "no_strong_match")

    def test_predictions_apply_support_and_union(self):
        probabilities = [[0.9, 0.2], [0.9, 0.2], [0.2, 0.8]]
        selected, union = instrument_gating_sweep._predictions(
            probabilities, [0.5, 0.5], 0.5, 0.5)
        self.assertEqual(selected, {0})
        self.assertEqual(union, {0, 1})


if __name__ == "__main__":
    unittest.main()
