import unittest

from mood import analyze_text
from mood.zh_convert import (
    TRAD_TO_SIMP,
    count_traditional,
    is_traditional,
    to_simplified,
)


class TableTest(unittest.TestCase):
    def test_pairs_are_single_cjk_chars_and_differ(self):
        for traditional, simplified in TRAD_TO_SIMP.items():
            self.assertEqual(len(traditional), 1, traditional)
            self.assertEqual(len(simplified), 1, simplified)
            self.assertTrue("\u4e00" <= traditional <= "\u9fff", traditional)
            self.assertTrue("\u4e00" <= simplified <= "\u9fff", simplified)
            self.assertNotEqual(traditional, simplified)

    def test_table_is_reasonably_large(self):
        self.assertGreater(len(TRAD_TO_SIMP), 300)


class ConvertTest(unittest.TestCase):
    def test_basic_pairs(self):
        cases = {
            "很難過": "很难过",
            "眼淚": "眼泪",
            "孤獨": "孤独",
            "回憶": "回忆",
            "溫柔": "温柔",
            "離開": "离开",
            "我們還會再見嗎": "我们还会再见吗",
        }
        for traditional, simplified in cases.items():
            text, count = to_simplified(traditional)
            self.assertEqual(text, simplified)
            self.assertGreater(count, 0)

    def test_simplified_text_is_untouched(self):
        text, count = to_simplified("我很快乐")
        self.assertEqual(text, "我很快乐")
        self.assertEqual(count, 0)

    def test_mixed_script_only_converts_cjk(self):
        text, count = to_simplified("I love 妳")
        self.assertEqual(text, "I love 你")
        self.assertEqual(count, 1)

    def test_empty(self):
        self.assertEqual(to_simplified(""), ("", 0))

    def test_count_and_detect(self):
        self.assertEqual(count_traditional("很難過"), 2)
        self.assertTrue(is_traditional("我很難過，眼淚一直流"))
        self.assertFalse(is_traditional("我很难过，眼泪一直流"))

    def test_japanese_is_not_claimed(self):
        # 日文假名不在表里，不做任何转换，也不应被误判成繁体
        text, count = to_simplified("悲しい")
        self.assertEqual(count, 0)
        self.assertFalse(is_traditional("悲しい"))


class AnalyzerIntegrationTest(unittest.TestCase):
    def test_traditional_lyrics_match_simplified(self):
        traditional = analyze_text("我很難過\n眼淚一直流\n房間空蕩")
        simplified = analyze_text("我很难过\n眼泪一直流\n房间空荡")
        self.assertEqual(traditional.dominant, simplified.dominant)
        self.assertAlmostEqual(traditional.valence, simplified.valence, places=3)
        self.assertEqual(traditional.stats["emotion_words"], simplified.stats["emotion_words"])

    def test_converted_chars_are_reported(self):
        report = analyze_text("我很難過")
        self.assertEqual(report.stats["traditional_chars"], 2)

    def test_language_tag_present(self):
        self.assertIn("中文", analyze_text("我很快乐").tags)
        self.assertIn("英文", analyze_text("I am so happy").tags)


if __name__ == "__main__":
    unittest.main()
