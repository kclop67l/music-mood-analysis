import math
import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace

from mood import descriptors
from mood.audio_features import extract
from tools.dev.synth import chord_track, silence, write_wav


def fake(**overrides):
    base = dict(
        centroid_hz=900.0, zcr=800.0, low_ratio=0.25, tempo_strength=0.30,
        tempo_bpm=100.0, mode_strength=0.5, dynamic_db=11.0, frame_dynamic_db=6.0,
        rms_db=-16.0, flux=0.2, onset_rate=2.0, key_label="C 大调", is_silent=False,
        windows=8, tempo_source="detected", attack_ms=40.0, decay_s=0.4,
        flatness=0.14, harmonicity=0.42, key_corr=0.85, peak_count=8.0, floor_flatness=0.02,
        chroma_entropy=0.50, clipping_ratio=0.0, peak_dbfs=-12.0, dc_offset=0.0,
        silence_ratio=0.0, channels=2, trend_slope=0.0, rise_seconds=0.0,
        rise_gain_db=0.0, rise_start=0.0, key_source="detected", key_detected="",
        tempo_detected=0.0,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def by_name(items, group, name):
    for item in items:
        if item["group"] == group and item["name"] == name:
            return item["value"]
    raise AssertionError("missing descriptor %s/%s" % (group, name))


def lcg_noise(duration, rate=8000, seed=7):
    out, state = [], seed
    for _ in range(int(rate * duration)):
        state = (1103515245 * state + 12345) & 0x7FFFFFFF
        out.append(state / float(0x7FFFFFFF) * 2.0 - 1.0)
    return out


class PhysicalBandsTest(unittest.TestCase):
    def test_noise_word_is_gone(self):
        self.assertFalse(hasattr(descriptors, "noise_form"))
        for limit, label in descriptors.HARMONIC_BANDS + descriptors.FLATNESS_BANDS:
            self.assertNotIn("噪", label)

    def test_flatness_bands_belong_to_spectral_descriptor(self):
        self.assertEqual(
            by_name(descriptors.audio_descriptors(fake(flatness=0.02)), "频谱", "频谱平坦度"), "频谱集中")
        self.assertEqual(
            by_name(descriptors.audio_descriptors(fake(flatness=0.14)), "频谱", "频谱平坦度"), "频谱较集中")
        self.assertEqual(
            by_name(descriptors.audio_descriptors(fake(flatness=0.30)), "频谱", "频谱平坦度"), "频谱偏平")
        self.assertEqual(
            by_name(descriptors.audio_descriptors(fake(flatness=0.42)), "频谱", "频谱平坦度"), "频谱平坦")
        self.assertEqual(
            by_name(descriptors.audio_descriptors(fake(flatness=0.60)), "频谱", "频谱平坦度"), "频谱很平")

    def test_harmonicity_bands_come_from_peak_power_share(self):
        for value, label in ((0.20, "谐波稀疏"), (0.36, "谐波偏少"), (0.42, "谐波适中"),
                             (0.48, "谐波清晰"), (0.55, "谐波丰富")):
            self.assertEqual(
                by_name(descriptors.audio_descriptors(fake(harmonicity=value)), "音色", "谐波性"), label)

    def test_peak_density_bands(self):
        for value, label in ((10.0, "谱峰稀疏"), (40.0, "谱峰中等"), (80.0, "谱峰较密"), (150.0, "谱峰密集")):
            self.assertEqual(
                by_name(descriptors.audio_descriptors(fake(peak_count=value)), "频谱", "谱峰密度"), label)

    def test_chroma_spread_bands(self):
        for value, label in ((0.5, "音级集中"), (0.94, "音级较集中"), (0.98, "音级较分散"), (0.995, "音级分散")):
            self.assertEqual(
                by_name(descriptors.audio_descriptors(fake(chroma_entropy=value)), "频谱", "音级分散"), label)

    def test_quiet_flatness_bands(self):
        for value, label in ((0.1, "安静处干净"), (0.4, "安静处偏平"), (0.6, "安静处平坦")):
            self.assertEqual(
                by_name(descriptors.audio_descriptors(fake(floor_flatness=value)), "频谱", "安静帧平坦度"),
                label)

    def test_signal_bands(self):
        self.assertEqual(by_name(descriptors.audio_descriptors(fake(clipping_ratio=0.0)), "信号", "削波"), "无削波")
        self.assertEqual(by_name(descriptors.audio_descriptors(fake(clipping_ratio=0.0002)), "信号", "削波"), "轻微削波")
        self.assertEqual(by_name(descriptors.audio_descriptors(fake(clipping_ratio=0.001)), "信号", "削波"), "明显削波")
        self.assertEqual(by_name(descriptors.audio_descriptors(fake(peak_dbfs=-12.0)), "信号", "峰值"), "余量充足")
        self.assertEqual(by_name(descriptors.audio_descriptors(fake(peak_dbfs=-1.0)), "信号", "峰值"), "接近满幅")
        self.assertEqual(by_name(descriptors.audio_descriptors(fake(peak_dbfs=0.0)), "信号", "峰值"), "贴顶")
        self.assertEqual(by_name(descriptors.audio_descriptors(fake(dc_offset=0.0)), "信号", "直流偏移"), "正常")
        self.assertEqual(by_name(descriptors.audio_descriptors(fake(dc_offset=0.01)), "信号", "直流偏移"), "有偏移")
        self.assertEqual(by_name(descriptors.audio_descriptors(fake(dc_offset=-0.05)), "信号", "直流偏移"), "偏移明显")
        self.assertEqual(by_name(descriptors.audio_descriptors(fake(silence_ratio=0.0)), "信号", "静音比例"), "几乎无静音")
        self.assertEqual(by_name(descriptors.audio_descriptors(fake(silence_ratio=0.15)), "信号", "静音比例"), "有静音段")
        self.assertEqual(by_name(descriptors.audio_descriptors(fake(silence_ratio=0.5)), "信号", "静音比例"), "静音段较多")
        self.assertEqual(by_name(descriptors.audio_descriptors(fake(channels=1)), "信号", "声道"), "单声道")
        self.assertEqual(by_name(descriptors.audio_descriptors(fake(channels=2)), "信号", "声道"), "立体声")

    def test_summary_uses_spectral_words_without_noise(self):
        axes = descriptors.timbre_axes(fake(harmonicity=0.10))  # 谐波性轴 = 0
        self.assertIn("谐波结构弱", descriptors.timbre_summary(axes))
        self.assertNotIn("噪声", descriptors.timbre_summary(axes))

    def test_descriptor_values_never_say_noise(self):
        features = fake(flatness=0.6, peak_count=120.0, chroma_entropy=0.99,
                        floor_flatness=0.8, key_corr=0.25)
        for item in descriptors.audio_descriptors(features):
            self.assertNotIn("噪声", item["value"], item)
            self.assertNotIn("噪声", item["detail"], item)

    def test_texture_ignores_signal_and_spectral_groups(self):
        result = descriptors.texture(fake(
            flatness=0.50, peak_count=120.0, chroma_entropy=0.99, floor_flatness=0.80,
            clipping_ratio=0.05, dc_offset=0.1, silence_ratio=0.5,
        ))
        for word in ("削波", "偏移", "静音", "频谱", "谱峰", "音级", "安静处", "声道"):
            self.assertNotIn(word, result["signature"], result)


class PhysicalFeaturesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-physical-")
        cls.noise = os.path.join(cls.tmp, "noise.wav")
        write_wav(cls.noise, lcg_noise(6.0))
        cls.tone = os.path.join(cls.tmp, "tone.wav")
        write_wav(cls.tone, chord_track(duration=4.0, bpm=120.0))
        cls.clipped = os.path.join(cls.tmp, "clipped.wav")
        write_wav(cls.clipped, [1.8 * math.sin(2.0 * math.pi * 220.0 * i / 8000.0)
                                for i in range(int(8000 * 3))])
        cls.dc = os.path.join(cls.tmp, "dc.wav")
        write_wav(cls.dc, [0.1 + 0.4 * math.sin(2.0 * math.pi * 220.0 * i / 8000.0)
                           for i in range(int(8000 * 3))])
        cls.padded = os.path.join(cls.tmp, "padded.wav")
        write_wav(cls.padded, chord_track(duration=2.0, bpm=120.0) + silence(duration=6.0))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_new_fields_exist_in_features_and_dict(self):
        features = extract(self.tone)
        data = features.to_dict()
        for name in ("clipping_ratio", "peak_dbfs", "dc_offset", "silence_ratio", "harmonicity"):
            self.assertTrue(hasattr(features, name), name)
            self.assertIn(name, data)
        self.assertEqual(features.clipping_ratio, 0.0)
        self.assertEqual(features.silence_ratio, 0.0)
        self.assertGreater(features.harmonicity, 0.30)

    def test_harmonicity_is_high_for_tone_low_for_noise(self):
        tone = extract(self.tone)
        noise = extract(self.noise)
        self.assertGreater(tone.harmonicity, 0.40)
        self.assertLess(noise.harmonicity, 0.20)
        self.assertGreater(tone.harmonicity, noise.harmonicity)

    def test_clipping_is_detected(self):
        features = extract(self.clipped)
        self.assertGreater(features.clipping_ratio, 0.01)
        self.assertGreater(features.peak_dbfs, -0.5)
        values = descriptors.audio_descriptors(features)
        self.assertEqual(by_name(values, "信号", "削波"), "明显削波")

    def test_dc_offset_is_detected(self):
        features = extract(self.dc)
        self.assertGreater(abs(features.dc_offset), 0.05)
        values = descriptors.audio_descriptors(features)
        self.assertEqual(by_name(values, "信号", "直流偏移"), "偏移明显")

    def test_silence_ratio_is_detected(self):
        features = extract(self.padded)
        self.assertGreater(features.silence_ratio, 0.5)
        values = descriptors.audio_descriptors(features)
        self.assertEqual(by_name(values, "信号", "静音比例"), "静音段较多")

    def test_noise_track_reads_as_multiple_physical_descriptors(self):
        features = extract(self.noise)
        values = descriptors.audio_descriptors(features)
        self.assertEqual(by_name(values, "音色", "谐波性"), "谐波稀疏")
        self.assertEqual(by_name(values, "频谱", "频谱平坦度"), "频谱很平")
        self.assertEqual(by_name(values, "频谱", "谱峰密度"), "谱峰密集")
        self.assertEqual(by_name(values, "频谱", "音级分散"), "音级分散")
        self.assertEqual(by_name(values, "频谱", "安静帧平坦度"), "安静处平坦")
        for item in values:
            self.assertNotIn("噪声", item["value"])
        summary = descriptors.texture(features)["summary"]
        self.assertIn("谐波结构弱", summary)
        self.assertNotIn("噪声", summary)

    def test_tone_track_has_high_harmonicity(self):
        features = extract(self.tone)
        self.assertLess(features.flatness, 0.20)
        values = descriptors.audio_descriptors(features)
        self.assertIn(by_name(values, "音色", "谐波性"), ("谐波清晰", "谐波丰富"))


if __name__ == "__main__":
    unittest.main()
