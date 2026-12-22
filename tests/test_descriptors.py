import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace

from mood import descriptors, emotion, report as report_mod
from mood.model import MoodReport
from mood.audio_features import extract
from mood.audio_mood import analyze_audio, normalized, scores
from tools.dev.synth import chord_track, silence, write_wav

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HAPPY = os.path.join(ROOT, "data", "sample_audio", "happy_fast.wav")
SAD = os.path.join(ROOT, "data", "sample_audio", "sad_slow.wav")


def by_name(items, group, name):
    for item in items:
        if item["group"] == group and item["name"] == name:
            return item
    return None


class AudioDescriptorTest(unittest.TestCase):
    def test_bright_vs_dark(self):
        happy = descriptors.audio_descriptors(extract(HAPPY))
        sad = descriptors.audio_descriptors(extract(SAD))
        self.assertIn(by_name(sad, "音色", "亮度")["value"], ("暗淡", "偏暗"))
        self.assertIn(by_name(happy, "音色", "亮度")["value"], ("均衡", "偏亮", "明亮"))

    def test_tempo_band_and_groove(self):
        happy = descriptors.audio_descriptors(extract(HAPPY))
        sad = descriptors.audio_descriptors(extract(SAD))
        self.assertIn(by_name(happy, "节奏", "速度档")["value"], ("快", "很快"))
        self.assertEqual(by_name(sad, "节奏", "速度档")["value"], "极慢")
        self.assertEqual(by_name(happy, "节奏", "律动")["value"], "律动稳定")

    def test_key_descriptor_matches_features(self):
        features = extract(SAD)
        item = by_name(descriptors.audio_descriptors(features), "和声", "调性")
        self.assertIn(features.key_label, item["detail"])

    def test_manual_bpm_is_marked(self):
        features = extract(HAPPY, bpm=90)
        item = by_name(descriptors.audio_descriptors(features), "节奏", "速度档")
        self.assertIn("手动", item["detail"])

    def test_manual_key_is_marked(self):
        features = extract(HAPPY, key="Am")
        item = by_name(descriptors.audio_descriptors(features), "和声", "调性")
        self.assertIn("A 小调", item["detail"])
        self.assertIn("手动", item["detail"])

    def test_silent_audio_has_no_tonal_claims(self):
        tmp = tempfile.mkdtemp(prefix="mood-desc-")
        try:
            path = os.path.join(tmp, "q.wav")
            write_wav(path, silence(duration=2.0))
            items = descriptors.audio_descriptors(extract(path))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["group"], "信号")
        self.assertEqual(items[0]["value"], "接近静音")

    def test_descriptors_never_feed_scores(self):
        """描述层只读：算完之后，情绪得分必须一字不差。"""
        features = extract(HAPPY)
        before = scores(features)
        items = descriptors.audio_descriptors(features)
        after = scores(features)
        self.assertEqual(before, after)
        self.assertTrue(items)
        for item in items:
            self.assertNotIn("valence", item)
            self.assertNotIn("arousal", item)


class EnergyTest(unittest.TestCase):
    """能量 = 物理/感知强度（响度 + 起音密度 + 低频重量），只进描述层。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-energy-")
        cls.loud = os.path.join(cls.tmp, "loud.wav")
        write_wav(cls.loud, chord_track(duration=6.0, bpm=150.0, amplitude=0.5, peak=0.95))
        cls.quiet = os.path.join(cls.tmp, "quiet.wav")
        write_wav(cls.quiet, chord_track(duration=6.0, bpm=70.0, amplitude=0.1, peak=0.06))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_loud_dense_track_has_more_energy(self):
        loud = descriptors.energy(extract(self.loud))
        quiet = descriptors.energy(extract(self.quiet))
        self.assertGreater(loud, quiet)
        self.assertGreater(loud - quiet, 0.2)

    def test_energy_is_bounded_and_weighted(self):
        features = extract(self.loud)
        value = descriptors.energy(features)
        self.assertGreaterEqual(value, 0.0)
        self.assertLessEqual(value, 1.0)
        # 权重写在函数里：响度 0.40 + 起音 0.30 + 低频 0.30
        cue = normalized(features)
        expected = 0.40 * cue["loud"] + 0.30 * cue["onset"] + 0.30 * cue["low"]
        self.assertAlmostEqual(value, expected, places=3)

    def test_band_labels(self):
        labels = [descriptors.energy_label(value)
                  for value in (0.0, 0.3, 0.5, 0.7, 1.0)]
        self.assertEqual(labels, ["很低", "偏低", "中等", "偏高", "很高"])

    def test_descriptor_item_states_its_inputs(self):
        item = by_name(descriptors.audio_descriptors(extract(self.loud)), "能量", "能量")
        self.assertIsNotNone(item)
        self.assertIn("dBFS", item["detail"])
        self.assertIn("次/秒", item["detail"])
        self.assertIn("低频", item["detail"])
        self.assertTrue(0.0 <= item["strength"] <= 1.0)

    def test_quiet_track_reports_low_energy(self):
        item = by_name(descriptors.audio_descriptors(extract(self.quiet)), "能量", "能量")
        self.assertIn(item["value"], ("很低", "偏低"))

    def test_energy_is_the_sixth_timbre_axis(self):
        features = extract(self.loud)
        axes = descriptors.timbre_axes(features)
        self.assertEqual(len(descriptors.TIMBRE_AXES), 6)
        self.assertEqual(set(axes), set(descriptors.TIMBRE_AXES))
        self.assertAlmostEqual(axes["能量"], descriptors.energy(features), places=3)
        self.assertTrue(0.0 <= axes["能量"] <= 1.0)

    def test_middle_energy_is_neutral(self):
        # 中间档不产生限定语：这是"均衡"那一类词能留在描述层的唯一条件
        self.assertEqual(descriptors.energy_label(0.5), "中等")
        self.assertEqual(descriptors.TEXTURE_NEUTRAL[("能量", "能量")], "中等")

    def test_summary_can_speak_about_energy(self):
        axes = {name: 0.5 for name in descriptors.TIMBRE_AXES}
        axes["能量"] = 0.05
        self.assertIn("能量低", descriptors.timbre_summary(axes))
        axes["能量"] = 0.95
        self.assertIn("能量高", descriptors.timbre_summary(axes))

    def test_energy_never_feeds_scores(self):
        features = extract(self.loud)
        before = scores(features)
        descriptors.energy(features)
        descriptors.timbre_axes(features)
        descriptors.texture(features)
        descriptors.section_features(features)
        self.assertEqual(before, scores(features))

    def test_section_features_shape(self):
        features = descriptors.section_features(extract(self.loud))
        self.assertEqual(set(features), {"明亮度", "颗粒", "起音", "低频", "走向"})
        for value in features.values():
            self.assertGreaterEqual(value, 0.0)
            self.assertLessEqual(value, 1.0)
        self.assertEqual(
            descriptors.section_features(SimpleNamespace(is_silent=True, windows=0)), {}
        )


class BrightnessCalibrationTest(unittest.TestCase):
    def test_corpus_median_centroid_is_balanced(self):
        self.assertAlmostEqual(
            descriptors._axis(638.0, descriptors.AXIS_POINTS["明亮度"]), 0.5, delta=0.02)
        self.assertEqual(descriptors._pick(638.0, descriptors.BRIGHTNESS_BANDS), "均衡")

    def test_dark_tag_only_for_lower_tail(self):
        self.assertIn("音色偏暗", descriptors.timbre_summary({"明亮度": 0.3}))
        self.assertNotIn("音色偏暗", descriptors.timbre_summary({"明亮度": 0.5}))
        self.assertNotIn("音色偏暗", descriptors.timbre_summary({"明亮度": 0.8}))


class EnergyReportTest(unittest.TestCase):
    def test_report_carries_energy(self):
        report = analyze_audio(HAPPY)
        self.assertTrue(0.0 <= report.energy <= 1.0)
        data = report_mod.to_dict(report, "x.wav")
        self.assertEqual(data["energy"], report.energy)
        self.assertIn("能量", data["texture"]["axes"])

    def test_text_rendering_shows_energy_row(self):
        text = report_mod.render_text(analyze_audio(HAPPY))
        self.assertIn("能量", text)
        self.assertIn(descriptors.energy_label(analyze_audio(HAPPY).energy), text)

    def test_markdown_rendering_shows_energy_row(self):
        markdown = report_mod.render_markdown(analyze_audio(HAPPY))
        self.assertIn("| 能量 |", markdown)


class LabelStateTest(unittest.TestCase):
    def test_mixed_label_is_named(self):
        mixture = [("伤感", 0.50), ("孤独", 0.49)]
        description, state, margin = emotion.summarize(mixture)
        self.assertEqual(state, "mixed")
        self.assertIn("难以区分", description)
        self.assertAlmostEqual(margin, 0.01, places=6)

    def test_clear_label_is_decided(self):
        mixture = [("伤感", 0.70), ("孤独", 0.20), ("怀旧", 0.10)]
        description, state, margin = emotion.summarize(mixture)
        self.assertEqual(state, "decided")
        self.assertIn("混入", description)

    def test_single_label(self):
        description, state, margin = emotion.summarize([("平静", 1.0)])
        self.assertEqual((description, state, margin), ("平静", "decided", 1.0))

    def test_empty_is_undecided(self):
        self.assertEqual(emotion.label_state([]), "undecided")
        self.assertEqual(emotion.label_confidence([]), 0.0)

    def test_confidence_is_bounded(self):
        for margin in (0.0, 0.05, 0.2, 0.6):
            value = emotion.label_confidence([("a", 0.5 + margin / 2), ("b", 0.5 - margin / 2)])
            self.assertTrue(0.0 <= value <= 1.0)

    def test_reports_carry_state(self):
        audio_report = analyze_audio(SAD)
        self.assertEqual(audio_report.label_state, "decided")
        self.assertEqual(set(audio_report.dimension_confidence), {"valence", "arousal"})


class DimensionConfidenceTest(unittest.TestCase):
    def test_audio_dimensions_in_range(self):
        report = analyze_audio(HAPPY)
        for key in ("valence", "arousal"):
            value = report.dimension_confidence[key]
            self.assertTrue(0.0 <= value <= 1.0, key)


class SegmentTest(unittest.TestCase):
    def test_segments_cover_analyzed_range(self):
        report = analyze_audio(HAPPY, segments=5)
        self.assertEqual(len(report.segments), 5)
        self.assertAlmostEqual(report.segments[0]["start"], 0.0, places=2)
        self.assertAlmostEqual(report.segments[-1]["end"], 10.0, places=1)
        for left, right in zip(report.segments, report.segments[1:]):
            self.assertAlmostEqual(left["end"], right["start"], places=2)
        for segment in report.segments:
            self.assertIn(segment["dominant"], [proto.name for proto in emotion.PROTOTYPES])

    def test_segments_follow_start_end(self):
        report = analyze_audio(HAPPY, start=2.0, end=6.0, segments=2)
        self.assertAlmostEqual(report.segments[0]["start"], 2.0, places=2)
        self.assertAlmostEqual(report.segments[-1]["end"], 6.0, places=2)

    def test_single_segment_is_noop(self):
        self.assertEqual(analyze_audio(HAPPY, segments=1).segments, [])

    def test_segments_carry_energy_and_features(self):
        report = analyze_audio(HAPPY, segments=3)
        for segment in report.segments:
            self.assertTrue(0.0 <= segment["energy"] <= 1.0)
            self.assertEqual(set(segment["features"]),
                             {"明亮度", "颗粒", "起音", "低频", "走向"})
            self.assertTrue(all(0.0 <= value <= 1.0
                                for value in segment["features"].values()))
        values = [segment["energy"] for segment in report.segments]
        # 整曲能量是各段按时长加权，必然落在段值之间
        self.assertGreaterEqual(report.energy, min(values) - 1e-4)
        self.assertLessEqual(report.energy, max(values) + 1e-4)

    def test_segments_aggregate_like_struct(self):
        from mood import sections

        plain = analyze_audio(HAPPY)
        segmented = analyze_audio(HAPPY, segments=4)
        self.assertEqual(segmented.dominant_source, "sections")
        self.assertTrue(segmented.label_distribution)
        self.assertEqual(segmented.tag_scope, "track")
        # 坐标仍接近整首分析，但结论来自分段汇总
        self.assertAlmostEqual(plain.valence, segmented.valence, delta=0.1)

        document = sections.analyze_sections(
            HAPPY, sections.parse_sections("a=0:00-0:05\nb=0:05-0:10")
        )
        final = document["finalReport"]
        two = analyze_audio(HAPPY, segments=2)
        self.assertEqual(two.dominant, final["dominant"])
        self.assertEqual(two.description, final["description"])
        self.assertEqual(two.tags, final["tags"])
        self.assertEqual(
            [item["label"] for item in two.label_distribution],
            [item["label"] for item in final["label_distribution"]],
        )


class TimeRangeTest(unittest.TestCase):
    def test_start_end_trims_features(self):
        features = extract(HAPPY, start=2.0, end=6.0)
        self.assertAlmostEqual(features.analyzed_seconds, 4.0, delta=0.1)
        self.assertAlmostEqual(features.segment_start, 2.0, places=2)
        self.assertAlmostEqual(features.segment_end, 6.0, places=2)
        self.assertAlmostEqual(features.duration, 10.0, delta=0.1)

    def test_end_beyond_duration_is_clamped(self):
        features = extract(HAPPY, start=8.0, end=99.0)
        self.assertAlmostEqual(features.segment_end, 10.0, delta=0.1)

    def test_invalid_ranges(self):
        for kwargs in ({"start": -1}, {"start": 5, "end": 2}, {"start": 20}, {"end": 0}):
            with self.assertRaises(ValueError):
                extract(HAPPY, **kwargs)


class DescriptorGroupTest(unittest.TestCase):
    def test_group_by_source(self):
        items = [
            {"source": "audio", "group": "音色", "name": "亮度", "value": "暗淡", "detail": "", "strength": 0.2},
            {"source": "audio", "group": "音色", "name": "颗粒", "value": "干净", "detail": "", "strength": 0.1},
            {"source": "audio", "group": "节奏", "name": "速度档", "value": "极慢", "detail": "", "strength": 0.1},
        ]
        groups = descriptors.group_by_source(items)
        self.assertEqual([key for key, _items in groups],
                         [("audio", "音色"), ("audio", "节奏")])
        self.assertEqual(len(groups[0][1]), 2)


class ReportSerializationTest(unittest.TestCase):
    def test_new_fields_survive_asdict(self):
        from mood.report import to_dict

        data = to_dict(analyze_audio(HAPPY, segments=2), "x.wav")
        self.assertIn("descriptors", data)
        self.assertIn("label_state", data)
        self.assertIn("dimension_confidence", data)
        self.assertEqual(len(data["segments"]), 2)

    def test_mood_report_defaults(self):
        report = MoodReport(
            title="t", valence=0.0, arousal=0.0, intensity=0.0, confidence=0.0,
            dominant="平静", description="平静", mixture=[], tags=[], polarities={},
            summary="",
        )
        self.assertEqual(report.descriptors, [])
        self.assertEqual(report.segments, [])
        self.assertEqual(report.source_kind, "audio")


if __name__ == "__main__":
    unittest.main()
