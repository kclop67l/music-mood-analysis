import unittest

from tools.dev import mtg_baseline


def track(path, energy=0.5, dynamic=10.0):
    return {
        "file": path, "title": path, "stratum": "S1", "energy": energy,
        "dynamic_db": dynamic, "trend_slope": 0.0, "rise": False,
        "tempo_bpm": 100.0, "centroid_hz": 600.0, "low_ratio": 0.3,
        "tension": 0.5, "valence": 0.0, "arousal": 0.5,
        "duration": 120.0, "analyzed_seconds": 60.0,
    }


class MtgBaselineTests(unittest.TestCase):
    def test_summaries_filters_old_60s_subset(self):
        old = [track("a"), track("b", energy=0.7, dynamic=18.0)]
        current = {
            "a": track("a", energy=0.52, dynamic=11.0),
            "b": track("b", energy=0.68, dynamic=17.0),
        }
        summaries = mtg_baseline._summaries(old, [old[0]], current, current)
        self.assertEqual(summaries["old_artifact_313"]["n"], 2)
        self.assertEqual(summaries["old_artifact_303_60s"]["n"], 1)
        self.assertEqual(summaries["reaudit_313_60s"]["n"], 2)
        self.assertEqual(summaries["old_vs_reaudit_full"]["n"], 2)
        self.assertGreater(summaries["old_vs_reaudit_full"]["energy_mean_abs"], 0.0)


if __name__ == "__main__":
    unittest.main()
