import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from mood import fingerprint, report as report_mod, sections
from mood.audio_features import extract
from mood.audio_mood import analyze_audio, scores
from mood.cli import main
from tools.dev.synth import chord_track, silence, write_wav

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HAPPY = os.path.join(ROOT, "data", "sample_audio", "happy_fast.wav")
SAD = os.path.join(ROOT, "data", "sample_audio", "sad_slow.wav")


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class FingerprintVectorTest(unittest.TestCase):
    """指纹是固定顺序的七维向量：六条音色坐标 + 走向，全部 0~1。"""

    def test_dimensions_are_fixed_and_bounded(self):
        vector = fingerprint.fingerprint(extract(HAPPY))
        self.assertEqual(list(vector), list(fingerprint.DIMENSIONS))
        self.assertEqual(len(fingerprint.DIMENSIONS), 7)
        for name, value in vector.items():
            self.assertGreaterEqual(value, 0.0, name)
            self.assertLessEqual(value, 1.0, name)

    def test_includes_energy_and_trend(self):
        vector = fingerprint.fingerprint(extract(HAPPY))
        self.assertIn("能量", vector)
        self.assertIn("走向", vector)

    def test_silent_audio_has_no_fingerprint(self):
        tmp = tempfile.mkdtemp(prefix="mood-fp-")
        try:
            path = os.path.join(tmp, "q.wav")
            write_wav(path, silence(duration=2.0))
            self.assertEqual(fingerprint.fingerprint(extract(path)), {})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_fingerprint_never_feeds_scores(self):
        features = extract(HAPPY)
        before = scores(features)
        fingerprint.fingerprint(features)
        self.assertEqual(before, scores(features))

    def test_report_carries_fingerprint(self):
        report = analyze_audio(HAPPY)
        self.assertEqual(list(report.fingerprint), list(fingerprint.DIMENSIONS))
        data = report_mod.to_dict(report, HAPPY)
        self.assertEqual(data["fingerprint"], report.fingerprint)

    def test_of_accepts_report_and_dict(self):
        report = analyze_audio(HAPPY)
        self.assertEqual(fingerprint.of(report), report.fingerprint)
        self.assertEqual(fingerprint.of(report_mod.to_dict(report, HAPPY)), report.fingerprint)

    def test_of_falls_back_to_texture_axes_for_old_reports(self):
        # 2.3.0 及更早的报告没有 fingerprint 字段，退回 texture.axes（六维）
        old = {"fingerprint": {}, "texture": {"axes": {"明亮度": 0.4, "能量": 0.5}}}
        self.assertEqual(fingerprint.of(old), {"明亮度": 0.4, "能量": 0.5})


class SimilarityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.happy = fingerprint.fingerprint(extract(HAPPY))
        cls.sad = fingerprint.fingerprint(extract(SAD))

    def test_identical_vectors_score_one(self):
        self.assertEqual(fingerprint.similarity(self.happy, self.happy), 1.0)

    def test_bounds_and_symmetry(self):
        forward = fingerprint.similarity(self.happy, self.sad)
        backward = fingerprint.similarity(self.sad, self.happy)
        self.assertEqual(forward, backward)
        self.assertGreaterEqual(forward, 0.0)
        self.assertLessEqual(forward, 1.0)
        self.assertLess(forward, 1.0)

    def test_no_shared_dimensions_is_none(self):
        self.assertIsNone(fingerprint.similarity({}, self.happy))

    def test_missing_dimensions_are_ignored(self):
        # 旧报告只有六维：只比较公共维度，不因缺"走向"而报错
        legacy = {name: value for name, value in self.happy.items() if name != "走向"}
        score = fingerprint.similarity(self.happy, legacy)
        self.assertIsNotNone(score)
        self.assertGreater(score, 0.9)

    def test_differences_are_sorted_and_limited(self):
        items = fingerprint.differences(self.happy, self.sad)
        deltas = [item["delta"] for item in items]
        self.assertEqual(deltas, sorted(deltas, reverse=True))
        self.assertEqual(len(fingerprint.differences(self.happy, self.sad, limit=2)), 2)

    def test_rank_orders_by_score(self):
        ranked = fingerprint.rank(self.happy, [("sad", self.sad), ("self", self.happy)])
        self.assertEqual([label for label, _score in ranked], ["self", "sad"])
        self.assertEqual(ranked[0][1], 1.0)

    def test_rank_skips_incomparable_candidates(self):
        ranked = fingerprint.rank(self.happy, [("empty", {}), ("sad", self.sad)])
        self.assertEqual([label for label, _score in ranked], ["sad"])


class AggregateFingerprintTest(unittest.TestCase):
    """分段文档的整曲指纹是各段的时长加权结果。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-fp-agg-")
        calm = chord_track(duration=5.0, bpm=58.0, peak=0.25, amplitude=0.2)
        loud = chord_track(duration=5.0, bpm=144.0, peak=0.9, amplitude=0.42)
        cls.audio = os.path.join(cls.tmp, "pair.wav")
        write_wav(cls.audio, calm + loud)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_track_fingerprint_is_weighted_average(self):
        document = sections.analyze_sections(
            self.audio, sections.parse_sections("a=0:00-0:05\nb=0:05-0:10")
        )
        final = document["finalReport"]["fingerprint"]
        first = document["analysis"]["0"]["report"]["fingerprint"]
        second = document["analysis"]["1"]["report"]["fingerprint"]
        self.assertEqual(list(final), list(fingerprint.DIMENSIONS))
        for name in fingerprint.DIMENSIONS:
            low, high = sorted((first[name], second[name]))
            self.assertGreaterEqual(final[name], low - 1e-6, name)
            self.assertLessEqual(final[name], high + 1e-6, name)

    def test_segments_flag_carries_fingerprint(self):
        report = analyze_audio(HAPPY, segments=3)
        self.assertEqual(list(report.fingerprint), list(fingerprint.DIMENSIONS))
        for segment in report.segments:
            self.assertEqual(list(segment["fingerprint"]), list(fingerprint.DIMENSIONS))

    def test_section_entries_carry_fingerprint(self):
        document = sections.analyze_sections(
            self.audio, sections.parse_sections("a=0:00-0:05\nb=0:05-0:10")
        )
        for item in document["finalReport"]["sections"]:
            self.assertEqual(list(item["fingerprint"]), list(fingerprint.DIMENSIONS))


class CliSimilarTest(unittest.TestCase):
    def test_requires_two_files(self):
        code, _out, err = run([HAPPY, "--similar"])
        self.assertEqual(code, 2)
        self.assertIn("--similar", err)

    def test_text_table_lists_neighbours(self):
        code, out, _err = run([HAPPY, SAD, "--similar"])
        self.assertEqual(code, 0)
        self.assertIn("音色指纹相似度", out)
        self.assertIn("happy_fast", out)
        self.assertIn("sad_slow", out)
        self.assertIn("相似度", out)

    def test_json_document_shape(self):
        code, out, _err = run([HAPPY, SAD, "--similar", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["kind"], "similarity")
        self.assertEqual(data["by"], "timbre")
        self.assertEqual(data["dimensions"], list(fingerprint.DIMENSIONS))
        self.assertEqual(len(data["files"]), 2)
        self.assertEqual(list(data["files"][0]["vector"]), list(fingerprint.DIMENSIONS))
        nearest = data["files"][0]["nearest"]
        self.assertEqual(len(nearest), 1)
        self.assertTrue(0.0 <= nearest[0]["similarity"] <= 1.0)
        self.assertEqual(len(nearest[0]["differences"]), 2)

    def test_directory_input(self):
        code, out, _err = run([os.path.join(ROOT, "data", "sample_audio"), "--similar"])
        self.assertEqual(code, 0)
        self.assertIn("2 个文件", out)


if __name__ == "__main__":
    unittest.main()
