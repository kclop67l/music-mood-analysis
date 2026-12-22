import math
import os
import shutil
import tempfile
import unittest

from mood import descriptors, report as report_mod
from mood.audio_features import features_from_source
from mood.audio_mood import analyze_audio
from mood.audiofile import read_audio
from tools.dev.synth import silence, write_wav


def tone(seconds, amp, rate=8000, freq=220.0):
    return [amp * math.sin(2 * math.pi * freq * i / rate) for i in range(int(rate * seconds))]


class DynamicScopeTest(unittest.TestCase):
    """整曲与段内是两套刻度：安静前奏 + 高能主体不能被整曲判窄。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-dynamic-scope-")
        cls.intro_body = os.path.join(cls.tmp, "intro_body.wav")
        write_wav(cls.intro_body, tone(6.0, 0.02) + tone(8.0, 0.45))
        cls.silence_head = os.path.join(cls.tmp, "silence_head.wav")
        write_wav(cls.silence_head, silence(duration=4.0) + tone(6.0, 0.4))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _item(self, features, scope="track"):
        items = descriptors.audio_descriptors(features, scope=scope)
        return [item for item in items if item["name"] == "起伏"][0]

    def test_quiet_intro_plus_loud_body_is_not_narrow(self):
        report = analyze_audio(self.intro_body)
        self.assertGreaterEqual(report.audio["dynamic_db"], 15.0)
        item = [item for item in report.descriptors if item["name"] == "起伏"][0]
        self.assertIn(item["value"], ("动态中等", "动态宽"))
        self.assertIn("整曲动态", item["detail"])
        self.assertIn("整曲动态", report_mod.render_text(report))

    def test_section_label_is_stable_across_cut_lengths(self):
        src = read_audio(self.intro_body)
        labels = set()
        for start, end in ((5.0, 13.0), (4.5, 13.5)):
            features = features_from_source(src, start=start, end=end)
            item = self._item(features, scope="section")
            self.assertTrue(item["value"].startswith("段内"), item["value"])
            self.assertIn("段内电平跨度", item["detail"])
            labels.add(item["value"])
        self.assertEqual(len(labels), 1)

    def test_silence_floor_does_not_inflate_section_range(self):
        src = read_audio(self.silence_head)
        features = features_from_source(src, start=0.0, end=10.0)
        self.assertLess(features.frame_dynamic_db, 6.0)
        self.assertEqual(self._item(features, scope="section")["value"], "段内窄")


if __name__ == "__main__":
    unittest.main()
