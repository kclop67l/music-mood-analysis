import unittest

from mood import fingerprint
from tools.dev import mtg_stage2


def vector(value):
    return {name: value for name in fingerprint.DIMENSIONS}


class MtgStage2Tests(unittest.TestCase):
    def test_auc_perfect_and_ties(self):
        self.assertEqual(mtg_stage2._auc([(0.9, True), (0.2, False)]), 1.0)
        self.assertEqual(mtg_stage2._auc([(0.5, True), (0.5, False)]), 0.5)

    def test_pair_auc_separates_groups(self):
        records = [
            {"group": "a", "vectors": {"timbre": vector(0.0)}},
            {"group": "a", "vectors": {"timbre": vector(0.0)}},
            {"group": "b", "vectors": {"timbre": vector(1.0)}},
            {"group": "b", "vectors": {"timbre": vector(1.0)}},
        ]
        result = mtg_stage2.pair_auc(records, "timbre", seed=1, max_between=10)
        self.assertEqual(result["equal_weight_auc"], 1.0)
        self.assertEqual(result["within_pairs"], 2)
        self.assertEqual(result["between_pairs"], 4)

    def test_jaccard(self):
        self.assertEqual(mtg_stage2._jaccard({"a"}, {"a"}), 1.0)
        self.assertEqual(mtg_stage2._jaccard({"a"}, {"b"}), 0.0)


if __name__ == "__main__":
    unittest.main()
