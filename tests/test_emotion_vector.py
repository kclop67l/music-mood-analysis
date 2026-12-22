import io
import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout

from mood import emotion_vector, fingerprint
from mood.audio_mood import analyze_audio, scores
from mood.cli import main
from mood.audio_features import extract
from mood.version import __version__

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HAPPY = os.path.join(ROOT, "data", "sample_audio", "happy_fast.wav")
SAD = os.path.join(ROOT, "data", "sample_audio", "sad_slow.wav")


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class EmotionVectorTest(unittest.TestCase):
    """情绪向量只两维：效价归一化 + 唤醒，不含音色、不含 intensity。"""

    def test_valence_is_rescaled_to_unit_range(self):
        for valence, expected in ((-1.0, 0.0), (0.0, 0.5), (1.0, 1.0)):
            vector = emotion_vector.of({"valence": valence, "arousal": 0.5})
            self.assertAlmostEqual(vector["效价"], expected, places=4)
            self.assertAlmostEqual(vector["唤醒"], 0.5, places=4)

    def test_dimensions_are_two_and_ordered(self):
        vector = emotion_vector.of({"valence": 0.2, "arousal": 0.3})
        self.assertEqual(list(vector), list(emotion_vector.DIMENSIONS))
        self.assertEqual(len(emotion_vector.DIMENSIONS), 2)

    def test_of_accepts_report_and_dict(self):
        report = analyze_audio(HAPPY)
        self.assertEqual(emotion_vector.of(report), emotion_vector.of({
            "valence": report.valence, "arousal": report.arousal,
        }))

    def test_missing_fields_give_empty_vector(self):
        self.assertEqual(emotion_vector.of({}), {})
        self.assertEqual(emotion_vector.of({"valence": 0.1}), {})

    def test_identical_vectors_score_one(self):
        report = analyze_audio(HAPPY)
        vector = emotion_vector.of(report)
        self.assertEqual(emotion_vector.similarity(vector, vector), 1.0)

    def test_similarity_is_symmetric_and_bounded(self):
        happy = emotion_vector.of(analyze_audio(HAPPY))
        sad = emotion_vector.of(analyze_audio(SAD))
        forward = emotion_vector.similarity(happy, sad)
        self.assertEqual(forward, emotion_vector.similarity(sad, happy))
        self.assertGreaterEqual(forward, 0.0)
        self.assertLessEqual(forward, 1.0)
        self.assertLess(forward, 1.0)

    def test_no_shared_dimensions_is_none(self):
        self.assertIsNone(emotion_vector.similarity({}, emotion_vector.of(analyze_audio(HAPPY))))

    def test_differences_explain_the_gap(self):
        happy = emotion_vector.of(analyze_audio(HAPPY))
        sad = emotion_vector.of(analyze_audio(SAD))
        items = emotion_vector.differences(happy, sad)
        self.assertEqual({item["dim"] for item in items}, {"效价", "唤醒"})
        deltas = [item["delta"] for item in items]
        self.assertEqual(deltas, sorted(deltas, reverse=True))

    def test_rank_orders_and_skips_incomparable(self):
        happy = emotion_vector.of(analyze_audio(HAPPY))
        sad = emotion_vector.of(analyze_audio(SAD))
        ranked = emotion_vector.rank(happy, [("sad", sad), ("empty", {}), ("self", happy)])
        self.assertEqual([label for label, _score in ranked], ["self", "sad"])
        self.assertEqual(ranked[0][1], 1.0)

    def test_vector_never_feeds_scores(self):
        features = extract(HAPPY)
        before = scores(features)
        report = analyze_audio(HAPPY)
        emotion_vector.of(report)
        self.assertEqual(before, scores(features))

    def test_two_vectors_are_separate_spaces(self):
        # 音色指纹七维、情绪向量两维；同一对文件可以一边像一边不像
        happy = analyze_audio(HAPPY)
        sad = analyze_audio(SAD)
        self.assertEqual(len(fingerprint.of(happy)), 7)
        self.assertEqual(len(emotion_vector.of(happy)), 2)
        timbre = fingerprint.similarity(fingerprint.of(happy), fingerprint.of(sad))
        mood = emotion_vector.similarity(emotion_vector.of(happy), emotion_vector.of(sad))
        self.assertNotEqual(round(timbre, 2), round(mood, 2))


class CliMoodSimilarTest(unittest.TestCase):
    def test_text_mode(self):
        code, out, _err = run([HAPPY, SAD, "--similar", "--by", "mood"])
        self.assertEqual(code, 0)
        self.assertIn("情绪向量相似度", out)
        self.assertIn("效价", out)
        self.assertIn("唤醒", out)
        self.assertIn("happy_fast", out)
        self.assertIn("sad_slow", out)

    def test_json_document_shape(self):
        code, out, _err = run([HAPPY, SAD, "--similar", "--by", "mood", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["kind"], "similarity")
        self.assertEqual(data["by"], "mood")
        self.assertEqual(data["version"], __version__)
        self.assertEqual(data["dimensions"], list(emotion_vector.DIMENSIONS))
        self.assertEqual(len(data["files"]), 2)
        self.assertEqual(list(data["files"][0]["vector"]), list(emotion_vector.DIMENSIONS))
        self.assertTrue(0.0 <= data["files"][0]["nearest"][0]["similarity"] <= 1.0)

    def test_default_mode_is_timbre(self):
        code, out, _err = run([HAPPY, SAD, "--similar", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["by"], "timbre")
        self.assertEqual(data["dimensions"], list(fingerprint.DIMENSIONS))

    def test_unknown_space_is_rejected(self):
        with self.assertRaises(SystemExit):
            run([HAPPY, SAD, "--similar", "--by", "genre"])

    def test_mood_mode_needs_two_files(self):
        code, _out, err = run([HAPPY, "--similar", "--by", "mood"])
        self.assertEqual(code, 2)
        self.assertIn("--similar", err)


if __name__ == "__main__":
    unittest.main()
