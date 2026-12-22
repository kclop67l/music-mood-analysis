import unittest

from tools.dev import mtg_stage3


class MtgStage3Tests(unittest.TestCase):
    def test_select_sample_keeps_size_and_strata(self):
        rows = []
        for index in range(12):
            rows.append({
                "track_id": "short_%d" % index, "artist_id": "a", "title": "t",
                "artist": "a", "single_target": "mood/theme---tag%d" % (index % 4),
                "tags": ["mood/theme---tag%d" % (index % 4)], "duration": 30.0,
                "audio_path": "x", "sources": "single",
            })
        for index in range(12):
            rows.append({
                "track_id": "long_%d" % index, "artist_id": "b", "title": "t",
                "artist": "b", "single_target": "mood/theme---tag%d" % (index % 4),
                "tags": ["mood/theme---tag%d" % (index % 4)], "duration": 800.0,
                "audio_path": "x", "sources": "single",
            })
        for index in range(12):
            rows.append({
                "track_id": "multi_%d" % index, "artist_id": "c", "title": "t",
                "artist": "c", "single_target": "mood/theme---tag%d" % (index % 4),
                "tags": ["mood/theme---a", "mood/theme---b", "mood/theme---c"],
                "duration": 200.0, "audio_path": "x", "sources": "single|multi",
            })
        sample = mtg_stage3.select_sample(rows, size=20, seed=1)
        self.assertEqual(len(sample), 20)
        strata = [name for row in sample for name in row["strata"]]
        self.assertIn("short_lt_60", strata)
        self.assertIn("long_gt_600", strata)
        self.assertIn("multi_or_overlap", strata)

    def test_summarize_tolerance_pass(self):
        rows = [
            {"track_id": "a", "title": "a", "single_target": "x", "duration": 200.0,
             "strata": ["tag_stratified"]},
            {"track_id": "b", "title": "b", "single_target": "y", "duration": 200.0,
             "strata": ["tag_stratified"]},
        ]
        results = {
            "a": {"reconcile": {"delta": {"valence": 0.1, "arousal": 0.1, "energy": 0.05},
                                "agreement": {}}, "section_count": 2},
            "b": {"reconcile": {"delta": {"valence": 0.5, "arousal": 0.1, "energy": 0.05},
                                "agreement": {}}, "section_count": 2},
        }
        summary = mtg_stage3.summarize(rows, results, mtg_stage3.TOLERANCES)
        self.assertEqual(summary["pass_all"], 1)
        self.assertEqual(summary["pass_rate"], 0.5)
        self.assertEqual(summary["axis"]["valence"]["passed"], 1)
        self.assertEqual(summary["axis"]["energy"]["passed"], 2)


if __name__ == "__main__":
    unittest.main()
