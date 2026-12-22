import unittest

from tools.dev import mtg_stage4


class MtgStage4Tests(unittest.TestCase):
    def test_epic_conditions_requires_four_of_five(self):
        features = {
            "rise_seconds": 10.0,
            "rise_gain_db": 8.0,
            "dynamic_db": 16.0,
            "duration": 300.0,
            "low_ratio": 0.4,
            "tempo_bpm": 90.0,
        }
        conditions, count = mtg_stage4.epic_conditions(features)
        self.assertEqual(count, 5)
        self.assertTrue(all(conditions.values()))

        features["tempo_bpm"] = 150.0
        features["low_ratio"] = 0.1
        conditions, count = mtg_stage4.epic_conditions(features)
        self.assertEqual(count, 3)

    def test_precision_at_recall_stops_at_first_valid_threshold(self):
        records = [
            {"conditions": 4, "positive": True, "negative": False},
            {"conditions": 3, "positive": True, "negative": False},
            {"conditions": 2, "positive": True, "negative": False},
            {"conditions": 1, "positive": True, "negative": False},
            {"conditions": 1, "positive": False, "negative": True},
            {"conditions": 0, "positive": False, "negative": True},
        ]
        result = mtg_stage4._precision_at_recall(
            records, lambda row: row["positive"], lambda row: row["negative"])
        self.assertEqual(result["threshold_conditions"], 3)
        self.assertEqual(result["tp"], 2)
        self.assertEqual(result["fp"], 0)


if __name__ == "__main__":
    unittest.main()
