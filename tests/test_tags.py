import contextlib
import io
import json
import os
import tempfile
import unittest
from types import SimpleNamespace

import mood
from mood import emotion, sections
from mood.audio_mood import analyze_audio
from mood import report as report_mod
from tools.dev import tag_audit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HAPPY = os.path.join(ROOT, "data", "sample_audio", "happy_fast.wav")


class SceneTagTest(unittest.TestCase):
    def test_scene_table_is_consolidated(self):
        self.assertEqual(
            tuple(emotion.SCENE_TAGS),
            ("派对", "健身", "通勤", "散步", "专注", "助眠"),
        )
        # 聚会与派对重复、日光与散步/通勤重叠，都已合并；"运动"留给激昂的情绪标签
        for removed in ("聚会", "日光", "运动"):
            self.assertNotIn(removed, emotion.SCENE_TAGS)
        self.assertEqual(set(emotion.scene_scores(0.5, 0.5, 0.5)), set(emotion.SCENE_TAGS))

    def test_scene_slots_are_reserved(self):
        # 高唤醒正向：情绪标签占 3 个名额，场景仍保留 2 个
        tags = emotion.tags_for(0.7, 0.75, 0.8, min_intensity=0.0)
        groups = emotion.tag_groups(tags)
        self.assertEqual(len(groups["emotion"]), 3, tags)
        self.assertEqual(len(groups["scene"]), 2, tags)
        self.assertIn("派对", groups["scene"])
        self.assertEqual(len(tags), 5)

    def test_tag_groups_have_no_language_group(self):
        tags = emotion.tags_for(0.3, 0.35, 0.7, min_intensity=0.0)
        groups = emotion.tag_groups(tags)
        self.assertEqual(set(groups), {"emotion", "scene"})
        self.assertNotIn("中文", tags)
        self.assertNotIn("英文", tags)

    def test_section_scope_omits_scene_group(self):
        tags = emotion.tags_for(0.0, 0.1, 0.2, min_intensity=0.0, scope="section")
        groups = emotion.tag_groups(tags, scope="section")
        self.assertEqual(set(groups), {"emotion"})
        self.assertNotIn("scene", groups)

    def test_scene_floors_are_below_emotion(self):
        profile = emotion.tag_profile(0.7, 0.75, 0.8, min_intensity=0.0)
        weights = dict(profile)
        scene_weights = [weights[tag] for tag in emotion.SCENE_TAGS if tag in weights]
        self.assertTrue(scene_weights)
        self.assertTrue(all(weight <= emotion.SCENE_WEIGHT + 1e-9 for weight in scene_weights))
        self.assertAlmostEqual(profile[0][1], 1.0, places=6)

    def test_low_energy_track_gets_scene_tag(self):
        tags = emotion.tags_for(0.0, 0.1, 0.2, min_intensity=0.0)
        self.assertIn("专注", emotion.tag_groups(tags)["scene"])

    def test_scene_scores_are_bounded(self):
        for arousal in (0.0, 0.3, 0.6, 0.9):
            for valence in (-0.8, -0.2, 0.2, 0.8):
                scores = emotion.scene_scores(valence, arousal, 0.6)
                for name, value in scores.items():
                    self.assertGreaterEqual(value, 0.0, name)
                    self.assertLessEqual(value, 1.0, name)


class TagGroupTest(unittest.TestCase):
    def test_groups_split_by_source(self):
        groups = emotion.tag_groups(["燃", "通勤", "平静"])
        self.assertEqual(groups, {
            "emotion": ["燃", "平静"],
            "scene": ["通勤"],
        })
        self.assertNotIn("language", groups)

    def test_audio_report_carries_groups(self):
        report = analyze_audio(HAPPY)
        self.assertEqual(set(report.tag_groups), {"emotion", "scene"})
        self.assertEqual(
            sorted(report.tag_groups["emotion"] + report.tag_groups["scene"]),
            sorted(report.tags),
        )


    def test_text_rendering_splits_scene_line(self):
        text = report_mod.render_text(analyze_audio(HAPPY))
        self.assertIn("音乐标签", text)
        self.assertTrue("场景标签" in text or not analyze_audio(HAPPY).tag_groups["scene"])


class AuditTest(unittest.TestCase):
    def _report(self, **overrides):
        base = {
            "valence": 0.1, "arousal": 0.55, "intensity": 0.6,
            "tags": ["怀旧", "平静", "通勤"],
            "tag_groups": {"emotion": ["怀旧", "平静"], "scene": ["通勤"]},
        }
        base.update(overrides)
        return base

    def test_audit_counts_scene_usage(self):
        result = tag_audit.audit([self._report(), self._report(tags=[], tag_groups={})])
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["coverage"]["with_tags"], 1)
        self.assertEqual(result["coverage"]["without_tags"], 1)
        self.assertEqual(result["coverage"]["with_scene"], 1)
        commute = [item for item in result["scenes"] if item["tag"] == "通勤"][0]
        self.assertEqual(commute["tagged"], 1)
        # 两段坐标相同，隶属度都达标；段落层只有一段仍带着场景标签（旧数据）
        self.assertEqual(commute["active"], 2)
        self.assertGreater(commute["mean"], 0.0)

    def test_audit_reports_global_tags(self):
        final = self._report(tags=["伤感", "抒情", "通勤"],
                             tag_groups={"emotion": ["伤感", "抒情"], "scene": ["通勤"]})
        result = tag_audit.audit([self._report()], final)
        self.assertEqual(result["global"]["tags"], ["伤感", "抒情", "通勤"])
        self.assertEqual(result["global"]["scene"], ["通勤"])

    def test_load_sections_document(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "doc.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({
                    "version": mood.__version__,
                    "section_count": 1,
                    "analysis": {"0": {"report": self._report()}},
                    "finalReport": self._report(),
                }, handle, ensure_ascii=False)
            reports = tag_audit.load_reports(path)
        self.assertEqual(len(reports), 1)
        self.assertIn("tags", reports[0])

    def test_cli_prints_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "report.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(self._report(), handle, ensure_ascii=False)
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = tag_audit.main([path])
        self.assertEqual(code, 0)
        self.assertIn("场景隶属度", stdout.getvalue())
        self.assertIn("段落标签覆盖", stdout.getvalue())


class TagScopeTest(unittest.TestCase):
    """段落只给局部标签；场景是整曲断言，且要求覆盖足够长的时长。"""

    def test_section_reports_are_local(self):
        document = sections.analyze_sections(
            _pair_audio(), sections.parse_sections("主歌=0:00-0:05\n副歌=0:05-0:10\n")
        )
        for entry in document["analysis"].values():
            report = entry["report"]
            self.assertEqual(report["tag_scope"], "section")
            self.assertEqual(set(report["tag_groups"]), {"emotion"}, report["tags"])
        final = document["finalReport"]
        self.assertEqual(final["tag_scope"], "track")
        self.assertEqual(set(final["tag_groups"]), {"emotion", "scene"})

    def test_single_track_report_is_global(self):
        report = analyze_audio(HAPPY)
        self.assertEqual(report.tag_scope, "track")

    def test_track_scene_needs_enough_time_share(self):
        def entry(tag_weights, valence, arousal, intensity=0.6):
            return {"report": SimpleNamespace(
                label_state="decided",
                tag_weights=tag_weights,
                valence=valence,
                arousal=arousal,
                intensity=intensity,
            )}

        # 两段各占一半，都在通勤区间：时长占比 1.0 ≥ 0.40
        entries = [entry([], 0.1, 0.5), entry([], 0.2, 0.55)]
        tags, weights = sections._global_tags(entries, [0.5, 0.5])
        self.assertIn("通勤", tags)
        self.assertGreaterEqual(dict((w["tag"], w["weight"]) for w in weights)["通勤"], 0.99)

        # 五段里只有一段在通勤区间：0.2 < 0.40，不给整曲场景
        spread = [entry([], 0.1, 0.5)] + [entry([], 0.6, 0.9) for _ in range(4)]
        tags, _weights = sections._global_tags(spread, [0.2, 0.2, 0.2, 0.2, 0.2])
        self.assertNotIn("通勤", tags)

    def test_track_emotion_tags_are_time_weighted(self):
        first = {"report": SimpleNamespace(
            label_state="decided", tag_weights=[{"tag": "伤感", "weight": 1.0}],
            valence=-0.5, arousal=0.2, intensity=0.4,
        )}
        second = {"report": SimpleNamespace(
            label_state="decided", tag_weights=[{"tag": "燃", "weight": 1.0}],
            valence=0.5, arousal=0.7, intensity=0.7,
        )}
        tags, weights = sections._global_tags([first, second], [0.75, 0.25])
        self.assertEqual(tags[:2], ["伤感", "燃"])
        self.assertGreater(dict((w["tag"], w["weight"]) for w in weights)["伤感"],
                           dict((w["tag"], w["weight"]) for w in weights)["燃"])

    def test_undecided_sections_do_not_vote(self):
        silent = {"report": SimpleNamespace(
            label_state="undecided", tag_weights=[], valence=0.0,
            arousal=0.1, intensity=0.0,
        )}
        tags, _weights = sections._global_tags([silent], [1.0])
        self.assertEqual(tags, ["情绪信息不足"])


def _pair_audio():
    import tempfile
    from tools.dev.synth import chord_track, write_wav

    tmp = tempfile.mkdtemp(prefix="mood-tagscope-")
    calm = chord_track(duration=5.0, notes=(220.0, 261.63, 329.63), bass=110.0,
                       bpm=58.0, amplitude=0.2, decay=2.2, peak=0.25)
    loud = chord_track(duration=5.0, notes=(523.25, 659.25, 783.99), bass=130.81,
                       bpm=144.0, amplitude=0.42, decay=5.0, peak=0.9)
    path = os.path.join(tmp, "pair.wav")
    write_wav(path, calm + loud)
    return path


class VersionTest(unittest.TestCase):
    def test_version_is_initial_release(self):
        self.assertEqual(mood.__version__, "3.5.0")

    def test_report_json_carries_version(self):
        data = report_mod.to_dict(analyze_audio(HAPPY), HAPPY)
        self.assertEqual(data["version"], mood.__version__)

    def test_cli_version_flag(self):
        from mood import cli

        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            with self.assertRaises(SystemExit) as ctx:
                cli.main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("3.5.0", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
