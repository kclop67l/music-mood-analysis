import unittest

from mood import emotion


class ComposeTest(unittest.TestCase):
    def test_mixture_sums_to_one(self):
        mixture = emotion.compose(-0.4, 0.7, {"愤怒": 5.0, "紧张": 1.0})
        self.assertAlmostEqual(sum(share for _, share in mixture), 1.0, places=6)

    def test_positive_high_arousal_is_joyful_or_excited(self):
        name = emotion.compose(0.8, 0.65, {"喜悦": 5.0})[0][0]
        self.assertIn(name, ("喜悦", "激昂"))

    def test_sad_ballad(self):
        mixture = emotion.compose(-0.55, 0.30, {"伤感": 5.0, "平静": 2.0})
        self.assertEqual(mixture[0][0], "伤感")

    def test_hint_breaks_tie_between_anger_and_tension(self):
        weights = {"愤怒": 6.0, "紧张": 0.0}
        self.assertEqual(emotion.compose(-0.5, 0.78, weights)[0][0], "愤怒")
        weights = {"愤怒": 0.0, "紧张": 6.0}
        self.assertEqual(emotion.compose(-0.5, 0.78, weights)[0][0], "紧张")

    def test_without_hint_falls_back_to_geometry(self):
        self.assertEqual(emotion.compose(0.05, 0.28, {})[0][0], "平静")
        self.assertEqual(emotion.compose(0.9, 0.6, {})[0][0], "喜悦")

    def test_nearest_prototype(self):
        self.assertEqual(emotion.nearest(0.85, 0.62), "喜悦")
        self.assertEqual(emotion.nearest(-0.7, 0.88), "愤怒")

    def test_secondary_threshold(self):
        mixture = [("伤感", 0.6), ("平静", 0.3), ("温柔", 0.1)]
        self.assertEqual(emotion.secondary(mixture, 0.18), ["平静"])
        self.assertEqual(emotion.describe(mixture), "伤感（混入 平静）")


class LabelTest(unittest.TestCase):
    def test_polarity_label(self):
        self.assertEqual(emotion.polarity_label(0.5), "正向")
        self.assertEqual(emotion.polarity_label(-0.5), "负向")
        self.assertEqual(emotion.polarity_label(0.0), "中性")

    def test_arousal_label(self):
        self.assertEqual(emotion.arousal_label(0.9), "高")
        self.assertEqual(emotion.arousal_label(0.5), "中")
        self.assertEqual(emotion.arousal_label(0.1), "低")

    def test_quadrant(self):
        self.assertEqual(emotion.quadrant(-0.6, 0.9), "高唤醒 · 负向")
        self.assertEqual(emotion.quadrant(0.6, 0.1), "低唤醒 · 正向")

    def test_tags(self):
        # 高唤醒正向：标签来自主导情绪（激昂/喜悦），不再按 (v,a) 硬分档
        tags = emotion.tags_for(0.6, 0.8, 0.7)
        self.assertTrue({"燃", "运动", "爆发"} & set(tags))
        self.assertEqual(len(tags), 5)
        # 低唤醒负向
        tags = emotion.tags_for(-0.6, 0.15, 0.7)
        self.assertIn("伤感", tags)
        # 证据不足
        self.assertEqual(emotion.tags_for(0.0, 0.1, 0.05), ["情绪信息不足"])

    def test_tags_follow_dominant_emotion(self):
        """标签必须跟着主导情绪走：紧张不该被标成"愤怒"。"""
        for name, expected in (
            ("紧张", "紧张"),
            ("愤怒", "愤怒"),
            ("伤感", "伤感"),
            ("喜悦", "快乐"),
        ):
            proto = emotion.PROTOTYPE_BY_NAME[name]
            mixture = [(name, 1.0)]
            tags = emotion.tags_for(proto.valence, proto.arousal, 0.7, mixture=mixture,
                                    min_intensity=0.0)
            self.assertIn(expected, tags, (name, tags))

    def test_tag_profile_is_smooth(self):
        """坐标微调不应导致整组标签翻转。"""
        left = [tag for tag, _ in emotion.tag_profile(0.24, 0.4, 0.6, min_intensity=0.0)]
        right = [tag for tag, _ in emotion.tag_profile(0.26, 0.4, 0.6, min_intensity=0.0)]
        self.assertGreaterEqual(len(set(left) & set(right)), 4, (left, right))

        low = [tag for tag, _ in emotion.tag_profile(-0.5, 0.27, 0.6, min_intensity=0.0)]
        high = [tag for tag, _ in emotion.tag_profile(-0.5, 0.29, 0.6, min_intensity=0.0)]
        self.assertEqual(low, high)

    def test_tag_weights_normalized(self):
        profile = emotion.tag_profile(0.5, 0.5, 0.7, min_intensity=0.0)
        self.assertTrue(profile)
        self.assertAlmostEqual(profile[0][1], 1.0, places=6)
        for _tag, weight in profile:
            self.assertTrue(0.0 < weight <= 1.0)
        weights = [weight for _tag, weight in profile]
        self.assertEqual(weights, sorted(weights, reverse=True))

    def test_language_tag_not_produced(self):
        tags = emotion.tags_for(0.3, 0.35, 0.7, min_intensity=0.0)
        self.assertNotIn("中文", tags)
        self.assertNotIn("英文", tags)
        self.assertFalse(hasattr(emotion, "LANGUAGE_WEIGHT"))

    def test_tag_summary_pairs_names_and_weights(self):
        tags, weights = emotion.tag_summary(0.5, 0.5, 0.7, min_intensity=0.0)
        self.assertEqual(tags, [item["tag"] for item in weights])
        self.assertTrue(weights)


class PrototypeTableTest(unittest.TestCase):
    """原型表只留声学可证成的 7 个；恐惧/孤独/怀旧归构念层，不再挂死条目。"""

    def test_semantic_only_names_are_not_prototypes(self):
        self.assertEqual(
            {proto.name for proto in emotion.PROTOTYPES},
            {"喜悦", "激昂", "温柔", "平静", "伤感", "愤怒", "紧张"},
        )
        self.assertEqual(emotion.SEMANTIC_ONLY, ())
        for name in ("恐惧", "孤独", "怀旧"):
            self.assertNotIn(name, emotion.EMOTION_TAGS)


if __name__ == "__main__":
    unittest.main()
