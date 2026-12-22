import os
import shutil
import tempfile
import unittest
from types import SimpleNamespace

from mood import descriptors, emotion, report as report_mod, sections
from mood.audio_features import extract
from mood.audio_mood import analyze_audio, scores
from tools.dev.synth import chord_track, write_wav

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HAPPY = os.path.join(ROOT, "data", "sample_audio", "happy_fast.wav")


def features(**overrides):
    """构造一份"所有维度都在中间档"的音频特征，再按需覆盖成极端值。"""
    base = dict(
        centroid_hz=635.0, zcr=800.0, low_ratio=0.25, tempo_strength=0.30,
        tempo_bpm=100.0, mode_strength=0.5, dynamic_db=11.0, frame_dynamic_db=11.0, rms_db=-16.0,
        flux=0.2, onset_rate=2.0, key_label="C 大调", is_silent=False,
        windows=8, tempo_source="detected", flatness=0.14, harmonicity=0.42, attack_ms=40.0,
        decay_s=0.4,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


class TieTest(unittest.TestCase):
    """两强并列必须是结论本身，而不是在标签字段里偷偷选一个。"""

    def test_near_tie_becomes_compound_dominant(self):
        mixture = [("喜悦", 0.3435), ("激昂", 0.3433), ("平静", 0.17), ("温柔", 0.1432)]
        dominant, tied, state = emotion.leading(mixture)
        self.assertEqual(dominant, "喜悦 / 激昂")
        self.assertEqual(tied, ["喜悦", "激昂"])
        self.assertEqual(state, "mixed")
        self.assertIn("难以区分", emotion.describe(mixture))

    def test_clear_winner_stays_single(self):
        mixture = [("伤感", 0.62), ("孤独", 0.20), ("平静", 0.18)]
        dominant, tied, state = emotion.leading(mixture)
        self.assertEqual(dominant, "伤感")
        self.assertEqual(tied, [])
        self.assertEqual(state, "decided")

    def test_three_way_tie_lists_every_name(self):
        mixture = [("激昂", 0.36), ("平静", 0.33), ("恐惧", 0.31)]
        dominant, tied, _state = emotion.leading(mixture)
        self.assertEqual(tied, ["激昂", "平静", "恐惧"])
        self.assertEqual(dominant, "激昂 / 平静 / 恐惧")
        self.assertEqual(emotion.describe(mixture), "激昂 / 平静 / 恐惧（难以区分）")

    def test_empty_mixture(self):
        self.assertEqual(emotion.leading([]), ("未判定", [], "undecided"))
        self.assertEqual(emotion.describe([]), "未判定")


class TextureTest(unittest.TestCase):
    """细分标签只从描述层已有的取值里挑，不新增语义、不改情绪得分。"""

    def test_all_middle_bands_give_no_signature(self):
        texture = descriptors.texture(features())
        self.assertEqual(texture["signature"], "")
        self.assertEqual(texture["summary"], "音色没有突出特征。")
        self.assertEqual(set(texture["axes"]), set(descriptors.TIMBRE_AXES))

    def test_extreme_values_become_qualifiers(self):
        texture = descriptors.texture(features(
            centroid_hz=300.0, zcr=1300.0, tempo_bpm=60.0, tempo_strength=0.08,
            dynamic_db=25.0, rms_db=-28.0, flux=0.40, onset_rate=5.0,
        ))
        self.assertTrue(texture["qualifiers"])
        self.assertLessEqual(len(texture["qualifiers"]), 3)
        self.assertIn("颗粒明显", texture["qualifiers"])
        self.assertEqual(texture["signature"], " · ".join(texture["qualifiers"]))

    def test_silent_audio_has_no_texture(self):
        self.assertEqual(
            descriptors.texture(features(is_silent=True, windows=0)),
            {"signature": "", "qualifiers": [], "axes": {}, "summary": ""},
        )

    def test_tension_is_a_descriptor_but_not_a_score(self):
        before = descriptors.audio_descriptors(features())
        after = descriptors.audio_descriptors(features())
        self.assertEqual(before, after)
        tension = [item for item in before if item["name"] == "紧张度"]
        self.assertEqual(len(tension), 1)
        self.assertTrue(0.0 <= tension[0]["strength"] <= 1.0)
        self.assertNotIn("valence", tension[0])
        self.assertNotIn("arousal", tension[0])



def build_pair(tmp):
    """前 5 秒安静小调、后 5 秒明亮大调。"""
    calm = chord_track(
        duration=5.0, notes=(220.00, 261.63, 329.63), bass=110.00,
        bpm=58.0, amplitude=0.2, decay=2.2, partials=(1.0, 0.3), peak=0.25,
    )
    loud = chord_track(
        duration=5.0, notes=(523.25, 659.25, 783.99), bass=130.81,
        bpm=144.0, amplitude=0.42, decay=5.0, partials=(1.0, 0.55, 0.3, 0.15), peak=0.9,
    )
    path = os.path.join(tmp, "pair.wav")
    write_wav(path, calm + loud)
    return path


class DistributionTest(unittest.TestCase):
    """整曲标签要按时长占比判定，而不是由平均坐标反推一个词。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-granular-")
        cls.audio = build_pair(cls.tmp)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _final(self, text="主歌=0:00-0:05\n副歌=0:05-0:10\n"):
        document = sections.analyze_sections(self.audio, sections.parse_sections(text))
        return document["finalReport"]

    def test_dominant_comes_from_section_shares(self):
        final = self._final()
        distribution = final["label_distribution"]
        self.assertTrue(distribution)
        self.assertEqual(final["dominant_source"], "sections")
        self.assertAlmostEqual(sum(item["share"] for item in distribution), 1.0, places=3)
        self.assertEqual(final["dominant"].split(" / ")[0], distribution[0]["label"])

    def test_seconds_are_seconds_not_shares(self):
        final = self._final()
        for item in final["label_distribution"]:
            self.assertAlmostEqual(item["seconds"], item["share"] * 10.0, places=2)
        self.assertAlmostEqual(
            sum(item["seconds"] for item in final["label_distribution"]), 10.0, places=1)

    def test_summary_states_the_share(self):
        # 5 秒安静 + 5 秒明亮正好打平：summary 要写出占比，而不是只给一个名字
        final = self._final()
        self.assertIn("%", final["summary"])
        self.assertIn("伤感 50%", final["summary"])
        self.assertIn("难以区分", final["summary"])

    def test_ties_are_split_between_the_tied_labels(self):
        entries = [
            {"report": SimpleNamespace(tied=["喜悦", "激昂"], dominant="喜悦 / 激昂")},
            {"report": SimpleNamespace(tied=[], dominant="平静")},
        ]
        distribution = {
            item["label"]: item["share"]
            for item in sections._label_distribution(entries, [0.5, 0.5], 10.0)
        }
        self.assertAlmostEqual(distribution["喜悦"], 0.25, places=4)
        self.assertAlmostEqual(distribution["激昂"], 0.25, places=4)
        self.assertAlmostEqual(distribution["平静"], 0.5, places=4)

    def test_tie_split_follows_the_mixture_when_available(self):
        report = SimpleNamespace(
            tied=["激昂", "喜悦"], dominant="激昂 / 喜悦",
            mixture=[("激昂", 0.45), ("喜悦", 0.15)],
        )
        distribution = {
            item["label"]: item["share"]
            for item in sections._label_distribution([{"report": report}], [1.0], 8.0)
        }
        self.assertAlmostEqual(distribution["激昂"], 0.75, places=4)
        self.assertAlmostEqual(distribution["喜悦"], 0.25, places=4)

    def test_texture_is_aggregated_by_time(self):
        final = self._final()
        self.assertIsNotNone(final["texture"])
        self.assertTrue(final["texture"]["signature"])
        self.assertTrue(0.0 < final["texture"]["share"] <= 1.0)


class AcousticNamingTest(unittest.TestCase):
    """纯音频不给"恐惧"：它需要威胁情境，音频只能给邻域的听感名字"紧张"。"""

    def test_audio_excludes_semantic_only_prototypes(self):
        self.assertEqual(tuple(emotion.SEMANTIC_ONLY), ())
        names = {proto.name for proto in emotion.PROTOTYPES}
        for name in ("孤独", "怀旧", "恐惧"):
            self.assertNotIn(name, names)

    def test_audio_at_fear_coordinates_says_tension(self):
        mixture = emotion.compose(-0.45, 0.58, exclude=emotion.SEMANTIC_ONLY, sigma=0.22)
        names = [name for name, _share in mixture]
        self.assertIn("紧张", names)
        self.assertNotIn("恐惧", names)
        self.assertEqual(emotion.leading(mixture)[0], "紧张")

    def test_audio_never_emits_fear_anywhere_in_the_plane(self):
        for valence in (-0.9, -0.6, -0.3):
            for arousal in (0.3, 0.6, 0.9):
                mixture = emotion.compose(
                    valence, arousal, exclude=emotion.SEMANTIC_ONLY, sigma=0.22
                )
                self.assertNotIn("恐惧", [name for name, _share in mixture],
                                 (valence, arousal, mixture))


    def test_tension_carries_its_own_tags(self):
        mixture = emotion.compose(-0.45, 0.58, exclude=emotion.SEMANTIC_ONLY, sigma=0.22)
        tags = emotion.tags_for(-0.45, 0.58, 0.6, mixture, min_intensity=0.0)
        self.assertIn("紧张", tags)
        self.assertNotIn("恐惧", tags)


class TimbreFeatureTest(unittest.TestCase):
    """音色三件套（谐波性 / 起音 / 低频）只描述声学属性，不改情绪得分。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-timbre-")
        cls.tone = os.path.join(cls.tmp, "tone.wav")
        write_wav(cls.tone, _sine(32000), rate=8000)
        cls.noise = os.path.join(cls.tmp, "noise.wav")
        write_wav(cls.noise, _noise(32000), rate=8000)
        cls.percussive = os.path.join(cls.tmp, "perc.wav")
        write_wav(cls.percussive, chord_track(duration=4.0, bpm=150.0, decay=8.0), rate=8000)
        cls.sustained = os.path.join(cls.tmp, "sustain.wav")
        write_wav(cls.sustained, _sine(32000, amplitude=0.4), rate=8000)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_flatness_separates_noise_from_tone(self):
        tone = extract(self.tone)
        noise = extract(self.noise)
        self.assertLess(tone.flatness, 0.05)
        self.assertGreater(noise.flatness, 0.3)
        self.assertGreater(descriptors.timbre_axes(tone)["谐波性"],
                           descriptors.timbre_axes(noise)["谐波性"])

    def test_attack_is_measured_for_percussive_only(self):
        percussive = extract(self.percussive)
        sustained = extract(self.sustained)
        self.assertGreater(percussive.attack_ms, 0.0)
        self.assertLess(percussive.attack_ms, 80.0)
        self.assertEqual(sustained.attack_ms, 0.0)
        self.assertEqual(
            [item["value"] for item in descriptors.audio_descriptors(sustained)
             if item["name"] == "起音"],
            ["无明显起音"])

    def test_axes_are_bounded(self):
        axes = descriptors.timbre_axes(extract(self.percussive))
        self.assertEqual(set(axes), set(descriptors.TIMBRE_AXES))
        for value in axes.values():
            self.assertGreaterEqual(value, 0.0)
            self.assertLessEqual(value, 1.0)

    def test_summary_is_short_and_never_names_instruments(self):
        forbidden = ("钢琴", "吉他", "鼓", "贝斯", "合成器", "pad", "bass", "lead")
        for path in (HAPPY, self.percussive, self.sustained):
            summary = analyze_audio(path).texture["summary"]
            self.assertTrue(summary.endswith("。"))
            self.assertLessEqual(summary.count("，"), 2, summary)
            for word in forbidden:
                self.assertNotIn(word, summary.lower(), summary)

    def test_timbre_does_not_change_scores(self):
        features = extract(HAPPY)
        before = scores(features)
        descriptors.texture(features)
        descriptors.timbre_axes(features)
        self.assertEqual(before, scores(features))


def _sine(samples, freq=220.0, rate=8000, amplitude=0.5):
    import math

    return [amplitude * math.sin(2 * math.pi * freq * i / float(rate)) for i in range(samples)]


def _noise(samples, seed=12345):
    values = []
    state = seed
    for _ in range(samples):
        state = (1103515245 * state + 12345) % (2 ** 31)
        values.append((state / float(2 ** 31) - 0.5) * 0.6)
    return values


class DynamicBandTest(unittest.TestCase):
    """整曲与段内两套词、两套阈值：整曲用 1 秒 RMS，段内用帧级。"""

    def test_track_bands(self):
        for value, expected in ((5.0, "动态窄"), (11.0, "动态中等"), (18.0, "动态宽")):
            items = descriptors.audio_descriptors(features(dynamic_db=value))
            item = [item for item in items if item["name"] == "起伏"][0]
            self.assertEqual(item["value"], expected, value)
            self.assertIn("整曲动态", item["detail"])

    def test_section_bands(self):
        for value, expected in ((4.0, "段内窄"), (10.0, "段内中等"), (16.0, "段内宽")):
            items = descriptors.audio_descriptors(
                features(dynamic_db=11.0, frame_dynamic_db=value), scope="section")
            item = [item for item in items if item["name"] == "起伏"][0]
            self.assertEqual(item["value"], expected, value)
            self.assertIn("段内电平跨度", item["detail"])


class ReportFieldTest(unittest.TestCase):
    def test_audio_report_serializes_new_fields(self):
        data = report_mod.to_dict(analyze_audio(HAPPY), HAPPY)
        for key in ("tied", "texture", "label_distribution", "dominant_source"):
            self.assertIn(key, data)
        self.assertEqual(data["dominant_source"], "mixture")
        self.assertTrue(data["texture"]["signature"])

    def test_text_rendering_shows_texture_line(self):
        text = report_mod.render_text(analyze_audio(HAPPY))
        self.assertIn("音色速写", text)
        self.assertIn("质地标签", text)

    def test_markdown_rendering_shows_texture_row(self):
        markdown = report_mod.render_markdown(analyze_audio(HAPPY))
        self.assertIn("音色速写", markdown)
        self.assertIn("质地标签", markdown)


if __name__ == "__main__":
    unittest.main()
