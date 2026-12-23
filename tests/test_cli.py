import io
import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout

from mood.cli import main

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUDIO_SAMPLE = os.path.join(ROOT, "data", "sample_audio", "sad_slow.wav")


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class CliTest(unittest.TestCase):
    def test_json_output(self):
        code, out, _ = run([AUDIO_SAMPLE, "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertIn("mixture", data)
        self.assertIn("labels", data)
        self.assertNotIn("lines", data)
        self.assertEqual(data["version"], "3.4.0")

    def test_markdown_output(self):
        code, out, _ = run([AUDIO_SAMPLE, "-m"])
        self.assertEqual(code, 0)
        self.assertIn("# 情绪分析", out)
        self.assertIn("| 效价 |", out)

    def test_missing_file(self):
        code, _, err = run(["definitely_missing.txt"])
        self.assertEqual(code, 2)
        self.assertIn("找不到输入文件", err)

    def test_no_arguments_shows_help(self):
        code, out, _ = run([])
        self.assertEqual(code, 1)
        self.assertIn("usage", out.lower())

    def test_audio_file(self):
        code, out, _ = run([AUDIO_SAMPLE])
        self.assertEqual(code, 0)
        self.assertIn("音频特征", out)
        self.assertIn("调式", out)

    def test_audio_json(self):
        code, out, _ = run([AUDIO_SAMPLE, "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["source_kind"], "audio")
        self.assertIn("tempo_bpm", data["audio"])

    def test_audio_seconds_limit(self):
        code, out, _ = run([AUDIO_SAMPLE, "--json", "--seconds", "2"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertLessEqual(data["audio"]["analyzed_seconds"], 2.1)

    def test_broken_mp3_reports_error(self):
        path = os.path.join(ROOT, "data", "sample_audio", "fake.mp3")
        if os.path.exists(path):
            os.remove(path)
        with open(path, "wb") as handle:
            handle.write(b"ID3")
        try:
            code, _, err = run([path])
            self.assertEqual(code, 2)
            self.assertTrue("ffmpeg" in err or "解码" in err, err)
        finally:
            os.remove(path)

    def test_directory_skips_unreadable_file(self):
        import tempfile

        from tools.dev.synth import chord_track, write_wav

        with tempfile.TemporaryDirectory() as tmp:
            write_wav(os.path.join(tmp, "good.wav"), chord_track(duration=2.0, bpm=120.0))
            with open(os.path.join(tmp, "bad.pcm"), "wb") as handle:
                handle.write(b"\x00" * 64)  # 裸 PCM 没给格式，肯定读不了
            code, out, err = run([tmp])
            self.assertEqual(code, 0)
            self.assertIn("情绪分析", out)
            self.assertIn("跳过", err)

    def test_raw_pcm_needs_format(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "x.pcm")
            with open(path, "wb") as handle:
                handle.write(b"\x00\x01" * 4000)
            code, _, err = run([path])
            self.assertEqual(code, 2)
            self.assertIn("--raw-format", err)

            code, out, _ = run([path, "--raw-format", "s16le", "--raw-rate", "8000"])
            self.assertEqual(code, 0)
            self.assertIn("音频特征", out)

    def test_manual_bpm(self):
        code, out, _ = run([AUDIO_SAMPLE, "--bpm", "120"])
        self.assertEqual(code, 0)
        self.assertIn("手动指定", out)
        self.assertIn("120 BPM", out)

    def test_manual_bpm_json(self):
        code, out, _ = run([AUDIO_SAMPLE, "--json", "--bpm", "120"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["audio"]["tempo_bpm"], 120.0)
        self.assertEqual(data["audio"]["tempo_source"], "manual")

    def test_manual_bpm_changes_arousal(self):
        _, slow, _ = run([AUDIO_SAMPLE, "--json", "--bpm", "60"])
        _, fast, _ = run([AUDIO_SAMPLE, "--json", "--bpm", "170"])
        self.assertLess(json.loads(slow)["arousal"], json.loads(fast)["arousal"])

    def test_manual_bpm_out_of_range(self):
        code, _, err = run([AUDIO_SAMPLE, "--bpm", "5"])
        self.assertEqual(code, 2)
        self.assertIn("20", err)

    def test_manual_key(self):
        code, out, _ = run([AUDIO_SAMPLE, "--key", "Am"])
        self.assertEqual(code, 0)
        self.assertIn("手动指定", out)
        self.assertIn("A 小调", out)

    def test_manual_key_json(self):
        code, out, _ = run([AUDIO_SAMPLE, "--json", "--key", "Bb"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["audio"]["key"], "Bb 大调")
        self.assertEqual(data["audio"]["key_source"], "manual")
        self.assertTrue(data["audio"]["key_detected"])

    def test_manual_key_changes_valence(self):
        _, major, _ = run([AUDIO_SAMPLE, "--json", "--key", "C"])
        _, minor, _ = run([AUDIO_SAMPLE, "--json", "--key", "Cm"])
        self.assertGreater(json.loads(major)["valence"], json.loads(minor)["valence"])

    def test_manual_key_invalid(self):
        code, _, err = run([AUDIO_SAMPLE, "--key", "H"])
        self.assertEqual(code, 2)
        self.assertIn("调性", err)

    def test_time_range_flags(self):
        code, out, _ = run([AUDIO_SAMPLE, "--json", "--start", "1", "--end", "4"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertAlmostEqual(data["audio"]["segment_start"], 1.0, places=2)
        self.assertAlmostEqual(data["audio"]["segment_end"], 4.0, places=2)
        self.assertAlmostEqual(data["audio"]["analyzed_seconds"], 3.0, delta=0.1)

    def test_time_range_in_text_report(self):
        code, out, _ = run([AUDIO_SAMPLE, "--start", "2", "--end", "5"])
        self.assertEqual(code, 0)
        self.assertIn("分析 2.0~5.0 秒", out)

    def test_invalid_time_range(self):
        code, _, err = run([AUDIO_SAMPLE, "--start", "20"])
        self.assertEqual(code, 2)
        self.assertIn("超出音频时长", err)

    def test_segments_flag(self):
        code, out, _ = run([AUDIO_SAMPLE, "--json", "--segments", "3"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(len(data["segments"]), 3)
        self.assertEqual(data["dominant_source"], "sections")
        self.assertTrue(data["label_distribution"])
        self.assertEqual(data["tag_scope"], "track")

    def test_invalid_segments(self):
        code, _, err = run([AUDIO_SAMPLE, "--segments", "0"])
        self.assertEqual(code, 2)
        self.assertIn("--segments", err)

    def test_full_flag(self):
        import tempfile

        from tools.dev.synth import chord_track, write_wav

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "long.wav")
            write_wav(path, chord_track(duration=2.0, bpm=120.0) * 35)  # 70 秒
            code, out, _ = run([path, "--json"])
            self.assertEqual(code, 0)
            self.assertAlmostEqual(json.loads(out)["audio"]["analyzed_seconds"], 60.0, delta=0.2)

            code, out, _ = run([path, "--json", "--full"])
            self.assertEqual(code, 0)
            self.assertAlmostEqual(json.loads(out)["audio"]["analyzed_seconds"], 70.0, delta=0.2)


class StructCliTest(unittest.TestCase):
    AUDIO = os.path.join(ROOT, "data", "sample_sections", "段落对比.wav")
    TEXT = os.path.join(ROOT, "data", "sample_sections", "段落对比.sections.txt")

    def test_writes_json_document(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            out_path = os.path.join(tmp, "result.json")
            code, out, err = run([self.AUDIO, "--struct", self.TEXT, "--out", out_path])
            self.assertEqual(code, 0, err)
            self.assertIn("分段分析", out)
            self.assertTrue(os.path.isfile(out_path))
            with open(out_path, encoding="utf-8") as handle:
                data = json.load(handle)
        self.assertEqual(list(data.keys()),
                         ["source", "version", "section_count", "analysis", "finalReport"])
        self.assertEqual(data["version"], "3.4.0")
        self.assertEqual(data["section_count"], 2)
        self.assertEqual(data["analysis"]["0"]["title"], "主歌")
        self.assertEqual(data["analysis"]["1"]["range"], "5-10")
        self.assertIn("report", data["analysis"]["0"])
        self.assertIn("valence", data["analysis"]["0"]["report"])
        final = data["finalReport"]
        self.assertIn("highlights", final)
        self.assertIn("contrast", final)
        self.assertEqual(final["highlights"]["most_positive"]["title"], "副歌")

    def test_default_output_name(self):
        import tempfile

        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                code, out, _ = run([self.AUDIO, "--struct", self.TEXT])
                created = os.listdir(tmp)
            finally:
                os.chdir(cwd)
        self.assertEqual(code, 0)
        self.assertIn("段落对比.sections.json", created)

    def test_struct_from_stdin(self):
        import tempfile
        from unittest import mock

        text = io.open(self.TEXT, encoding="utf-8").read()
        with tempfile.TemporaryDirectory() as tmp:
            out_path = os.path.join(tmp, "stdin.json")
            with mock.patch("sys.stdin", io.StringIO(text)):
                code, out, err = run([self.AUDIO, "--struct", "-", "--out", out_path])
            self.assertEqual(code, 0, err)
            with open(out_path, encoding="utf-8") as handle:
                data = json.load(handle)
        self.assertEqual(data["section_count"], 2)
        self.assertEqual(data["analysis"]["0"]["title"], "主歌")

    def test_struct_json_to_stdout(self):
        from unittest import mock

        text = io.open(self.TEXT, encoding="utf-8").read()
        with mock.patch("sys.stdin", io.StringIO(text)):
            code, out, err = run([self.AUDIO, "--struct", "-", "--out", "-"])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["section_count"], 2)
        self.assertEqual(data["version"], "3.4.0")
        # 人类可读摘要在 stderr；stdout 只有 JSON，且没有「已写入」字样
        self.assertIn("分段分析", err)
        self.assertNotIn("已写入", err)
        self.assertNotIn("分段分析 ·", out)

    def test_rejects_start_end(self):
        code, _, err = run([self.AUDIO, "--struct", self.TEXT, "--start", "1"])
        self.assertEqual(code, 2)
        self.assertIn("--start", err)

    def test_requires_exactly_one_audio(self):
        code, _, err = run(["data/sample_audio", "--struct", self.TEXT])
        self.assertEqual(code, 2)
        self.assertIn("一个音频", err)

    def test_bad_text_reports_line(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bad.txt")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("intro 0:00-0:10\n")
            code, _, err = run([self.AUDIO, "--struct", path])
        self.assertEqual(code, 2)
        self.assertIn("第 1 行", err)

    def test_overlap_warns_and_keeps_covered_duration(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            text = os.path.join(tmp, "overlap.txt")
            with open(text, "w", encoding="utf-8") as handle:
                handle.write("a=0:00-0:06\nb=0:04-0:10\n")
            out_path = os.path.join(tmp, "o.json")
            code, _, err = run([self.AUDIO, "--struct", text, "--out", out_path])
            self.assertEqual(code, 0)
            self.assertIn("警告", err)
            self.assertIn("重叠", err)
            with open(out_path, encoding="utf-8") as handle:
                data = json.load(handle)
        coverage = data["finalReport"]["coverage"]
        self.assertAlmostEqual(data["finalReport"]["total_duration"], 10.0, places=2)
        self.assertAlmostEqual(coverage["sum_duration"], 12.0, places=2)
        self.assertEqual(len(coverage["overlaps"]), 1)

    def test_strict_sections_rejects_overlap(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            text = os.path.join(tmp, "overlap.txt")
            with open(text, "w", encoding="utf-8") as handle:
                handle.write("a=0:00-0:06\nb=0:04-0:10\n")
            code, _, err = run([self.AUDIO, "--struct", text, "--strict-sections"])
        self.assertEqual(code, 2)
        self.assertIn("重叠", err)

    def test_section_bpm_in_text(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            text = os.path.join(tmp, "bpm.txt")
            with open(text, "w", encoding="utf-8") as handle:
                handle.write("慢=0:00-0:05, bpm=100\n快=0:05-0:10\n")
            out_path = os.path.join(tmp, "b.json")
            code, _, err = run([self.AUDIO, "--struct", text, "--bpm", "160", "--out", out_path])
            self.assertEqual(code, 0, err)
            with open(out_path, encoding="utf-8") as handle:
                data = json.load(handle)
        self.assertEqual(data["analysis"]["0"]["report"]["audio"]["tempo_bpm"], 100.0)
        self.assertEqual(data["analysis"]["1"]["report"]["audio"]["tempo_bpm"], 160.0)


class HelpTopicTest(unittest.TestCase):
    def test_list_help_topics(self):
        code, out, _ = run(["--list-help-topics"])
        self.assertEqual(code, 0)
        self.assertIn("overview", out)
        self.assertIn("auto_sections", out)
        self.assertIn("valence", out)

    def test_help_topic(self):
        code, out, err = run(["--help-topic", "valence"])
        self.assertEqual(code, 0, err)
        self.assertIn("0.62", out)
        self.assertIn("mode_strength", out)

    def test_unknown_help_topic(self):
        code, _, err = run(["--help-topic", "missing-topic"])
        self.assertEqual(code, 2)
        self.assertIn("未知帮助主题", err)


if __name__ == "__main__":
    unittest.main()
