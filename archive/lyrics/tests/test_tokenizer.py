import unittest

from mood.lexicon import EMOTION, FILLER, INTENSIFIER, NEGATOR, PRONOUN
from mood.tokenizer import repeat_key, split_segments, tokenize


def words(text):
    return [token.text for token in tokenize(text)]


def kinds(text):
    return [token.entry.kind if token.entry else None for token in tokenize(text)]


class TokenizeTest(unittest.TestCase):
    def test_chinese_max_match(self):
        self.assertEqual(words("我不难过了"), ["我", "不", "难过", "了"])
        self.assertEqual(kinds("我不难过了"), [PRONOUN, NEGATOR, EMOTION, FILLER])

    def test_longest_word_wins(self):
        # "心花怒放" 必须整体命中，而不是拆成"心"+"花"
        tokens = tokenize("心花怒放")
        self.assertEqual(len(tokens), 1)
        self.assertEqual(tokens[0].entry.kind, EMOTION)
        self.assertAlmostEqual(tokens[0].entry.valence, 0.9)

    def test_filler_blocks_single_char_negation(self):
        tokens = tokenize("不同")
        self.assertEqual(len(tokens), 1)
        self.assertEqual(tokens[0].entry.kind, FILLER)
        self.assertNotIn(NEGATOR, kinds("不同"))

    def test_whitespace_ignored(self):
        self.assertEqual(words("我  很 难过"), ["我", "很", "难过"])

    def test_english_lowercased_and_matched(self):
        tokens = tokenize("I am NOT happy")
        self.assertEqual([t.text for t in tokens], ["I", "am", "NOT", "happy"])
        self.assertEqual(tokens[2].entry.kind, NEGATOR)
        self.assertEqual(tokens[3].entry.kind, EMOTION)

    def test_english_contraction(self):
        tokens = tokenize("don't cry")
        self.assertEqual(tokens[0].text, "don't")
        self.assertEqual(tokens[0].entry.kind, NEGATOR)

    def test_intensifier_lookup(self):
        tokens = tokenize("非常难过")
        self.assertEqual(tokens[0].entry.kind, INTENSIFIER)
        self.assertAlmostEqual(tokens[0].entry.salience, 1.5)

    def test_unknown_chars_are_kept_as_tokens(self):
        tokens = tokenize("唉")
        self.assertEqual(len(tokens), 1)
        self.assertIsNone(tokens[0].entry)


class SplitTest(unittest.TestCase):
    def test_split_on_punctuation_and_newline(self):
        segments = split_segments("难过。我很快乐！\n晚安")
        self.assertEqual(
            segments,
            [("难过", "。"), ("我很快乐", "！"), ("晚安", "")],
        )

    def test_repeated_terminators_collected(self):
        segments = split_segments("我恨你！！！")
        self.assertEqual(segments, [("我恨你", "！！！")])

    def test_blank_lines_skipped(self):
        self.assertEqual(split_segments("\n\n  \n"), [])

    def test_repeat_key_ignores_punctuation_and_space(self):
        self.assertEqual(repeat_key("我 很难过！"), repeat_key("我很难过"))
        self.assertNotEqual(repeat_key("我很难过"), repeat_key("我很快乐"))


if __name__ == "__main__":
    unittest.main()
