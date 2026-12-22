import unittest

from mood.analyzer import MoodReport
from mood.fusion import fuse


def make_report(kind, valence, arousal, confidence, dominant, mixture):
    return MoodReport(
        title=kind,
        valence=valence,
        arousal=arousal,
        intensity=0.5,
        confidence=confidence,
        dominant=dominant,
        description=dominant,
        mixture=mixture,
        tags=["测试"],
        polarities={"positive": 0.5, "negative": 0.5, "neutral": 0.0},
        evidence=[{"word": "测试", "count": 1, "score": 1.0, "valence": 0.5, "context": ""}],
        lines=[],
        stats={"lines": 1},
        summary="",
        source_kind=kind,
    )


class FusionTest(unittest.TestCase):
    def test_agreement_blends_coordinates(self):
        text = make_report("lyrics", -0.6, 0.3, 0.5, "伤感", [("伤感", 0.7), ("孤独", 0.3)])
        audio = make_report("audio", -0.4, 0.2, 0.8, "伤感", [("伤感", 0.8), ("平静", 0.2)])
        report = fuse(text, audio)
        self.assertEqual(report.source_kind, "fused")
        self.assertTrue(-0.6 <= report.valence <= -0.4)
        self.assertEqual(report.dominant, "伤感")
        self.assertAlmostEqual(sum(item["weight"] for item in report.components), 1.0, places=3)

    def test_audio_weight_follows_confidence(self):
        text = make_report("lyrics", -0.8, 0.3, 0.2, "伤感", [("伤感", 1.0)])
        audio = make_report("audio", 0.0, 0.5, 0.9, "平静", [("平静", 1.0)])
        report = fuse(text, audio)
        self.assertAlmostEqual(report.valence, 0.0 - 0.8 * report.components[0]["weight"], places=2)
        self.assertLess(report.components[0]["weight"], report.components[1]["weight"])

    def test_conflict_lowers_confidence(self):
        agree_text = make_report("lyrics", 0.5, 0.5, 0.6, "喜悦", [("喜悦", 1.0)])
        agree_audio = make_report("audio", 0.5, 0.5, 0.6, "喜悦", [("喜悦", 1.0)])
        clash_text = make_report("lyrics", -0.8, 0.2, 0.6, "伤感", [("伤感", 1.0)])
        clash_audio = make_report("audio", 0.7, 0.8, 0.6, "激昂", [("激昂", 1.0)])

        agree = fuse(agree_text, agree_audio)
        clash = fuse(clash_text, clash_audio)
        self.assertGreater(agree.confidence, clash.confidence)
        self.assertIn("分歧", clash.summary)

    def test_mixture_is_merged_and_normalized(self):
        text = make_report("lyrics", -0.6, 0.3, 0.6, "伤感", [("伤感", 0.6), ("怀旧", 0.4)])
        audio = make_report("audio", 0.6, 0.7, 0.6, "激昂", [("激昂", 0.7), ("喜悦", 0.3)])
        report = fuse(text, audio)
        names = [name for name, _share in report.mixture]
        self.assertIn("激昂", names)
        self.assertIn("伤感", names)
        self.assertAlmostEqual(sum(share for _n, share in report.mixture), 1.0, places=3)

    def test_text_evidence_is_kept(self):
        text = make_report("lyrics", -0.6, 0.3, 0.6, "伤感", [("伤感", 1.0)])
        audio = make_report("audio", -0.5, 0.2, 0.6, "伤感", [("伤感", 1.0)])
        report = fuse(text, audio)
        self.assertEqual(len(report.evidence), 1)
        self.assertEqual(report.evidence[0]["word"], "测试")

    def test_summary_mentions_both_modes(self):
        text = make_report("lyrics", -0.6, 0.3, 0.6, "伤感", [("伤感", 1.0)])
        audio = make_report("audio", -0.5, 0.2, 0.6, "伤感", [("伤感", 1.0)])
        report = fuse(text, audio)
        self.assertIn("歌词", report.summary)
        self.assertIn("音频", report.summary)


if __name__ == "__main__":
    unittest.main()
