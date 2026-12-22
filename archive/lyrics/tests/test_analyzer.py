import os
import unittest

from mood.analyzer import analyze_file, analyze_line, analyze_text

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES = os.path.join(ROOT, "data", "sample_lyrics")


def hit(analysis, word):
    for item in analysis.hits:
        if item.word == word:
            return item
    return None


class LineRuleTest(unittest.TestCase):
    def test_basic_positive_line(self):
        line = analyze_line("我很快乐")
        self.assertGreater(line.valence, 0.5)
        self.assertEqual(hit(line, "快乐").negated, False)

    def test_negation_flips_polarity(self):
        plain = analyze_line("我难过")
        negated = analyze_line("我不难过")
        self.assertLess(plain.valence, -0.4)
        self.assertGreater(negated.valence, 0.0)
        self.assertTrue(hit(negated, "难过").negated)
        # 否定后的强度应当弱于原句
        self.assertLess(negated.valence, abs(plain.valence))

    def test_negation_window_stops_at_previous_emotion_word(self):
        line = analyze_line("不难过 很开心")
        self.assertTrue(hit(line, "难过").negated)
        self.assertFalse(hit(line, "开心").negated)
        self.assertGreater(line.valence, 0.0)

    def test_negation_does_not_leak_past_content_word(self):
        # "别用谎言"是否定"用"，不是否定"谎言"
        line = analyze_line("别用谎言糊弄我")
        self.assertFalse(hit(line, "谎言").negated)
        self.assertLess(line.valence, 0.0)

    def test_double_negation_cancels(self):
        line = analyze_line("我不是不难过")
        self.assertFalse(hit(line, "难过").negated)
        self.assertLess(line.valence, 0.0)

    def test_intensifier_amplifies(self):
        plain = analyze_line("我难过").valence
        strong = analyze_line("我极其难过").valence
        self.assertGreater(abs(strong), abs(plain))

    def test_diminisher_weakens(self):
        plain = abs(analyze_line("我难过").valence)
        weak = abs(analyze_line("我有点难过").valence)
        self.assertLess(weak, plain)

    def test_negated_emotion_stays_mild(self):
        # "不太难过"不该被当成"非常难过"的反面极值
        line = analyze_line("我不太难过")
        self.assertGreater(line.valence, 0.0)
        self.assertLess(line.valence, 0.8)

    def test_repeated_word_inside_line_decays(self):
        once = analyze_line("难过")
        twice = analyze_line("难过 难过")
        self.assertAlmostEqual(twice.valence, once.valence, places=3)
        self.assertGreater(twice.salience, once.salience)
        self.assertLess(twice.salience, once.salience * 2)

    def test_image_words_do_not_dilute_valence(self):
        plain = analyze_line("难过")
        padded = analyze_line("天空 大海 难过")
        self.assertAlmostEqual(padded.valence, plain.valence, places=2)
        self.assertGreater(padded.salience, plain.salience)

    def test_ellipsis_lowers_arousal(self):
        plain = analyze_line("难过", "。")
        trailing = analyze_line("难过…", "")
        self.assertLess(trailing.arousal, plain.arousal)


class DocumentTest(unittest.TestCase):
    def test_positive_song(self):
        report = analyze_text("我很快乐\n阳光很暖\n笑声在风里")
        self.assertGreater(report.valence, 0.3)
        self.assertIn(report.dominant, ("喜悦", "温柔", "激昂"))
        self.assertGreater(report.confidence, 0.3)

    def test_sad_song(self):
        report = analyze_text("眼泪落在雨里\n我好难过\n房间空荡")
        self.assertLess(report.valence, -0.2)
        self.assertEqual(report.dominant, "伤感")

    def test_anger_song_is_high_arousal(self):
        report = analyze_text("别再骗我！\n我恨你的谎言！\n滚！")
        self.assertEqual(report.dominant, "愤怒")
        self.assertGreater(report.arousal, 0.6)

    def test_repeated_chorus_counted_once(self):
        text = "我很快乐\n副歌在这里\n我很快乐\n副歌在这里"
        report = analyze_text(text)
        self.assertEqual(len(report.lines), 2)
        self.assertEqual(report.lines[0].repeats, 2)
        self.assertEqual(report.stats["repeated_lines"], 2)

    def test_chorus_repeat_weight_is_capped(self):
        # 副歌重复最多按 2 倍权重计入，再多也不继续放大
        twice = analyze_text("我很快乐\n阳光很暖\n我很快乐")
        thrice = analyze_text("我很快乐\n阳光很暖\n我很快乐\n我很快乐")
        self.assertEqual(len(thrice.lines), 2)
        self.assertEqual(thrice.lines[0].repeats, 3)
        self.assertAlmostEqual(twice.valence, thrice.valence, places=3)
        self.assertGreater(thrice.valence, analyze_text("我很快乐\n阳光很暖").valence)

    def test_empty_text(self):
        report = analyze_text("")
        self.assertEqual(report.dominant, "未判定")
        self.assertLessEqual(report.confidence, 0.1)
        self.assertEqual(report.tags, ["情绪信息不足"])
        self.assertEqual(report.evidence, [])

    def test_text_without_emotion_words(self):
        report = analyze_text("第一段 第二小节\n节拍器在走")
        self.assertEqual(report.dominant, "未判定")
        self.assertEqual(report.mixture, [])

    def test_confidence_and_polarity_bounds(self):
        report = analyze_text("我很快乐\n我很难过\n眼泪")
        self.assertTrue(0.0 <= report.confidence <= 1.0)
        self.assertAlmostEqual(
            sum(report.polarities.values()), 1.0, places=3
        )
        self.assertTrue(0.0 <= report.stats["coverage"] <= 1.0)

    def test_low_evidence_gets_low_confidence(self):
        sparse = analyze_text("勇气\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n\n")
        self.assertLess(sparse.confidence, 0.4)

    def test_evidence_points_at_real_words(self):
        text = "眼泪落在雨里\n我很难过"
        report = analyze_text(text)
        self.assertTrue(report.evidence)
        for item in report.evidence:
            self.assertIn(item["word"], text)
            self.assertGreater(item["count"], 0)

    def test_english_lyrics(self):
        report = analyze_text("I am so happy tonight\nwe dance in the light")
        self.assertEqual(report.dominant, "喜悦")
        self.assertGreater(report.valence, 0.3)

    def test_deterministic(self):
        text = "眼泪落在雨里\n我很难过"
        first, second = analyze_text(text), analyze_text(text)
        self.assertEqual(first.valence, second.valence)
        self.assertEqual(first.mixture, second.mixture)

    def test_summary_is_filled(self):
        report = analyze_text("我很快乐")
        self.assertTrue(report.summary.endswith("。"))


class SampleFileTest(unittest.TestCase):
    def test_all_samples_analyzed(self):
        names = sorted(os.listdir(SAMPLES))
        self.assertGreaterEqual(len(names), 4)
        for name in names:
            report = analyze_file(os.path.join(SAMPLES, name))
            self.assertTrue(-1.0 <= report.valence <= 1.0)
            self.assertTrue(0.0 <= report.arousal <= 1.0)
            self.assertTrue(0.0 <= report.confidence <= 1.0)
            self.assertTrue(report.lines)

    def test_expected_sample_moods(self):
        expectations = {
            "深夜独白.txt": "伤感",
            "盛夏狂奔.txt": None,  # 喜悦/激昂 均可
            "无名风暴.txt": "愤怒",
            "老屋来信.txt": "怀旧",
            "summer_run.txt": "激昂",
        }
        for name, expected in expectations.items():
            report = analyze_file(os.path.join(SAMPLES, name))
            if expected is not None:
                self.assertEqual(report.dominant, expected, name)
            else:
                self.assertIn(report.dominant, ("喜悦", "激昂"), name)


if __name__ == "__main__":
    unittest.main()
