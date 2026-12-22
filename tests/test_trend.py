import json
import math
import os
import tempfile
import unittest

from mood.audio_features import extract
from mood import descriptors, report as report_mod
from mood.audio_mood import analyze_audio
from tools.dev.synth import write_wav


class TrendTest(unittest.TestCase):
    """动态走向：响度持续上升 / 持续下降 / 平稳 要分得开。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-trend-")
        cls.ramp = os.path.join(cls.tmp, "ramp.wav")
        write_wav(cls.ramp, _ramp())
        cls.gentle = os.path.join(cls.tmp, "gentle.wav")
        write_wav(cls.gentle, _gentle_ramp())
        cls.decay = os.path.join(cls.tmp, "decay.wav")
        write_wav(cls.decay, _fade_out())
        cls.steady = os.path.join(cls.tmp, "steady.wav")
        write_wav(cls.steady, _ramp(start=0.4, end=0.4, hold=0.0))

    @classmethod
    def tearDownClass(cls):
        import shutil

        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_rise_is_detected(self):
        features = extract(self.ramp)
        self.assertGreater(features.rise_seconds, 8.0)
        self.assertGreater(features.rise_gain_db, 6.0)
        self.assertGreater(features.trend_slope, 0.3)
        item = [d for d in descriptors.audio_descriptors(features) if d["name"] == "走向"][0]
        self.assertEqual(item["value"], "响度持续上升")
        self.assertIn("响度最长连续上升", item["detail"])

    def test_gentle_rise_is_not_called_a_build(self):
        # 约 5 dB 的缓爬升（语料校准后门槛是 8 秒 / 6 dB）不该被写成"响度持续上升"：
        # 303 首语料里 3 dB/4 秒的旧门槛会命中 78%~91%，等于没说。
        features = extract(self.gentle)
        self.assertLess(features.rise_gain_db, 6.0)
        item = [d for d in descriptors.audio_descriptors(features) if d["name"] == "走向"][0]
        self.assertNotEqual(item["value"], "响度持续上升")

    def test_fade_out_is_falling(self):
        features = extract(self.decay)
        self.assertLess(features.trend_slope, -0.2)
        item = [d for d in descriptors.audio_descriptors(features) if d["name"] == "走向"][0]
        self.assertEqual(item["value"], "响度持续下降")

    def test_steady_is_flat(self):
        features = extract(self.steady)
        self.assertAlmostEqual(features.trend_slope, 0.0, delta=0.15)
        item = [d for d in descriptors.audio_descriptors(features) if d["name"] == "走向"][0]
        self.assertEqual(item["value"], "平稳")

    def test_trend_fields_are_serialized(self):
        data = extract(self.ramp).to_dict()
        for key in ("trend_slope", "rise_seconds", "rise_gain_db", "rise_start", "rise_strength"):
            self.assertIn(key, data)

    def test_serialized_report_carries_no_build_token(self):
        """整份 JSON 里也不该出现 build：键名同样会被下游读者当成"段落角色"。"""
        payload = json.dumps(report_mod.to_dict(analyze_audio(self.ramp), "x.wav"),
                             ensure_ascii=False)
        self.assertNotIn("build", payload.lower())

    def test_report_wording_never_implies_song_structure(self):
        """报告只说"响度在怎么变"，不说"这是什么段落"。

        "渐强 / build" 会被下游读者（尤其语言模型）当成"有 EDM 的 build 段落"，
        而纯音频只能证成响度包络的走向，证不成段落角色。
        """
        text = report_mod.render_text(analyze_audio(self.ramp))
        self.assertIn("响度持续上升", text)
        lowered = text.lower()
        for word in ("渐强", "渐弱", "build", "drop", "riser", "段落角色"):
            self.assertNotIn(word, lowered)

    def test_trend_labels_stay_within_the_loudness_vocabulary(self):
        allowed = {"响度持续上升", "响度持续下降", "平稳", "起伏"}
        for path in (self.ramp, self.decay, self.steady):
            value = [d for d in descriptors.audio_descriptors(extract(path))
                     if d["name"] == "走向"][0]["value"]
            self.assertIn(value, allowed)


def _ramp(seconds=18.0, rate=8000, freq=220.0, start=0.02, end=0.5, hold=4.0):
    total = int(rate * seconds)
    hold_samples = int(rate * hold)
    ramp_samples = max(1, total - hold_samples)
    out = []
    for i in range(total):
        amp = start + (end - start) * min(1.0, i / float(ramp_samples))
        out.append(amp * math.sin(2 * math.pi * freq * i / float(rate)))
    return out


def _gentle_ramp(seconds=18.0, rate=8000, freq=220.0, start=0.10, end=0.18, hold=4.0):
    """约 +5 dB 的缓爬升：够得着旧门槛（3 dB/4 秒），够不着校准后的 6 dB/8 秒。"""
    return _ramp(seconds=seconds, rate=rate, freq=freq, start=start, end=end, hold=hold)


def _fade_out(seconds=18.0, rate=8000, freq=220.0):
    total = int(rate * seconds)
    return [
        0.5 * (1.0 - i / float(total)) * math.sin(2 * math.pi * freq * i / float(rate))
        for i in range(total)
    ]


if __name__ == "__main__":
    unittest.main()
