import array
import os
import shutil
import struct
import tempfile
import unittest

from mood.audio_features import MANUAL_KEY_STRENGTH, extract, validate_key
from mood.audio_mood import analyze_audio, scores
from mood.media import collect, describe
from mood.wavfile import WavFormatError, parse_wav
from tools.dev.synth import chord_track, silence, write_wav


def _pack_header(fmt):
    return b"fmt " + struct.pack("<I", len(fmt)) + fmt


def build_wav(frames, audio_format=1, channels=1, rate=8000, bits=16):
    import array as _array

    fmt = struct.pack("<HHIIHH", audio_format, channels, rate,
                      rate * channels * bits // 8, channels * bits // 8, bits)
    payload = _pack_header(fmt) + b"data" + struct.pack("<I", len(frames)) + frames
    return b"RIFF" + struct.pack("<I", 4 + len(payload)) + b"WAVE" + payload


class WavReaderTest(unittest.TestCase):
    def test_16bit_mono(self):
        data = build_wav(array.array("h", [0, 1000, -1000]).tobytes())
        src = parse_wav(data)
        self.assertEqual((src.rate, src.bits, len(src.channels)), (8000, 16, 1))
        self.assertEqual(list(src.channels[0]), [0, 1000, -1000])
        self.assertAlmostEqual(src.scale, 1.0 / 32768.0)

    def test_16bit_stereo_keeps_channels(self):
        interleaved = array.array("h", [10, 20, 30, 40]).tobytes()
        src = parse_wav(build_wav(interleaved, channels=2))
        self.assertEqual(len(src.channels), 2)
        self.assertEqual(list(src.channels[0]), [10, 30])
        self.assertEqual(list(src.channels[1]), [20, 40])

    def test_8bit_unsigned(self):
        data = build_wav(bytes([0, 128, 255]), bits=8)
        src = parse_wav(data)
        self.assertEqual(list(src.channels[0]), [0, 128, 255])
        self.assertAlmostEqual(src.offset, -1.0)

    def test_float32(self):
        samples = array.array("f", [0.0, 0.5, -0.5])
        src = parse_wav(build_wav(samples.tobytes(), audio_format=3, bits=32))
        self.assertEqual(src.format_tag, 3)
        self.assertAlmostEqual(src.scale, 1.0)

    def test_24bit_signed(self):
        payload = b"".join(
            int(value).to_bytes(3, "little", signed=True) for value in (0, 8388607, -8388608)
        )
        src = parse_wav(build_wav(payload, bits=24))
        self.assertEqual(list(src.channels[0]), [0, 8388607, -8388608])

    def test_rejects_non_wav(self):
        with self.assertRaises(WavFormatError):
            parse_wav(b"not a wav file at all, definitely not")

    def test_rejects_unsupported_codec(self):
        # format 2 = ADPCM，标准库解不了，需要外部转码
        data = build_wav(array.array("h", [0, 1000]).tobytes(), audio_format=2, bits=4)
        with self.assertRaises(WavFormatError) as ctx:
            parse_wav(data)
        self.assertIn("ffmpeg", str(ctx.exception))


class AudioFeatureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-audio-")
        cls.happy = os.path.join(cls.tmp, "happy.wav")
        cls.sad = os.path.join(cls.tmp, "sad.wav")
        cls.quiet = os.path.join(cls.tmp, "silence.wav")
        write_wav(cls.happy, chord_track(
            duration=8.0, notes=(523.25, 659.25, 783.99), bass=130.81,
            bpm=144.0, amplitude=0.42, decay=5.0, partials=(1.0, 0.55, 0.3, 0.15), peak=0.9,
        ))
        write_wav(cls.sad, chord_track(
            duration=8.0, notes=(220.00, 261.63, 329.63), bass=110.00,
            bpm=58.0, amplitude=0.2, decay=2.2, partials=(1.0, 0.3), peak=0.22,
        ))
        write_wav(cls.quiet, silence(duration=2.0))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_happy_features(self):
        features = extract(self.happy)
        self.assertTrue(110.0 <= features.tempo_bpm <= 170.0)
        self.assertGreater(features.rms_db, -20.0)
        self.assertGreater(features.centroid_hz, 500.0)
        self.assertGreater(features.onset_rate, 1.0)
        self.assertEqual(features.key_label, "C 大调")

    def test_sad_features(self):
        features = extract(self.sad)
        self.assertTrue(50.0 <= features.tempo_bpm <= 75.0)
        self.assertLess(features.rms_db, -20.0)
        self.assertLess(features.centroid_hz, 600.0)
        self.assertEqual(features.key_label, "A 小调")

    def test_loudness_and_brightness_order(self):
        happy = extract(self.happy)
        sad = extract(self.sad)
        self.assertGreater(happy.rms_db, sad.rms_db)
        self.assertGreater(happy.centroid_hz, sad.centroid_hz)
        self.assertGreater(happy.tempo_bpm, sad.tempo_bpm)

    def test_max_seconds_truncates(self):
        features = extract(self.happy, max_seconds=3.0)
        self.assertAlmostEqual(features.analyzed_seconds, 3.0, delta=0.1)
        self.assertAlmostEqual(features.duration, 8.0, delta=0.1)


class AudioMoodTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-mood-")
        cls.happy = os.path.join(cls.tmp, "happy.wav")
        cls.sad = os.path.join(cls.tmp, "sad.wav")
        cls.quiet = os.path.join(cls.tmp, "silence.wav")
        write_wav(cls.happy, chord_track(
            duration=8.0, notes=(523.25, 659.25, 783.99), bass=130.81,
            bpm=144.0, amplitude=0.42, decay=5.0, partials=(1.0, 0.55, 0.3, 0.15), peak=0.9,
        ))
        write_wav(cls.sad, chord_track(
            duration=8.0, notes=(220.00, 261.63, 329.63), bass=110.00,
            bpm=58.0, amplitude=0.2, decay=2.2, partials=(1.0, 0.3), peak=0.22,
        ))
        write_wav(cls.quiet, silence(duration=2.0))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_happy_track_is_positive_and_energetic(self):
        report = analyze_audio(self.happy)
        self.assertEqual(report.source_kind, "audio")
        self.assertGreater(report.valence, 0.15)
        self.assertGreater(report.arousal, 0.45)
        self.assertIn(report.dominant, ("激昂", "喜悦"))
        self.assertNotEqual(report.tags, ["情绪信息不足"])
        self.assertTrue(report.audio["cues"])

    def test_sad_track_is_negative_and_calm(self):
        report = analyze_audio(self.sad)
        self.assertLess(report.valence, -0.25)
        self.assertLess(report.arousal, 0.35)
        self.assertEqual(report.dominant, "伤感")

    def test_audio_never_reports_loneliness(self):
        # "孤独"需要语义证据，纯音频不应给出
        for path in (self.happy, self.sad):
            report = analyze_audio(path)
            self.assertNotIn(report.dominant, ("孤独",))

    def test_silence_is_undecided(self):
        report = analyze_audio(self.quiet)
        self.assertEqual(report.dominant, "未判定")
        self.assertLessEqual(report.confidence, 0.1)
        self.assertEqual(report.tags, ["情绪信息不足"])
        self.assertEqual(report.mixture, [])

    def test_too_short_clip_is_undecided(self):
        path = os.path.join(self.tmp, "blip.wav")
        write_wav(path, chord_track(duration=0.2, bpm=120.0))
        report = analyze_audio(path)
        self.assertEqual(report.dominant, "未判定")
        self.assertTrue(report.audio["analyzed"] is False)

    def test_scores_are_bounded(self):
        features = extract(self.happy)
        valence, arousal, intensity, confidence = scores(features)
        self.assertTrue(-1.0 <= valence <= 1.0)
        self.assertTrue(0.0 <= arousal <= 1.0)
        self.assertTrue(0.0 <= intensity <= 1.0)
        self.assertTrue(0.0 <= confidence <= 1.0)

    def test_report_serializable(self):
        from mood.report import to_dict

        data = to_dict(analyze_audio(self.sad), "sad.wav")
        self.assertEqual(data["source_kind"], "audio")
        self.assertIn("key", data["audio"])
        self.assertNotIn("lines", data)
        self.assertNotIn("evidence", data)
        self.assertNotIn("stats", data)
        self.assertNotIn("language", data["tag_groups"])


class ManualBpmTest(unittest.TestCase):
    """手动指定 BPM：覆盖自动检测，并驱动速度线索。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-bpm-")
        cls.path = os.path.join(cls.tmp, "happy.wav")
        write_wav(cls.path, chord_track(
            duration=8.0, notes=(523.25, 659.25, 783.99), bass=130.81,
            bpm=144.0, amplitude=0.42, decay=5.0, partials=(1.0, 0.55, 0.3, 0.15), peak=0.9,
        ))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_override_replaces_detected_value(self):
        auto = extract(self.path)
        manual = extract(self.path, bpm=96)
        self.assertEqual(manual.tempo_source, "manual")
        self.assertAlmostEqual(manual.tempo_bpm, 96.0)
        # 自动检测值仍然保留，方便对照
        self.assertAlmostEqual(manual.tempo_detected, auto.tempo_bpm, delta=0.1)
        self.assertEqual(auto.tempo_source, "detected")

    def test_arousal_follows_manual_bpm(self):
        slow = analyze_audio(self.path, bpm=60)
        fast = analyze_audio(self.path, bpm=160)
        self.assertLess(slow.arousal, fast.arousal)
        # 速度只影响唤醒度与少量效价，不该把极性翻过来
        self.assertGreater(slow.valence, 0.0)
        self.assertGreater(fast.valence, 0.0)

    def test_manual_tempo_never_lowers_confidence(self):
        auto = analyze_audio(self.path)
        manual = analyze_audio(self.path, bpm=auto.audio["tempo_detected"])
        self.assertGreaterEqual(manual.confidence, auto.confidence)

    def test_manual_floor_helps_weak_periodicity(self):
        # 自由节奏的曲子检测不出稳定周期，此时手动指定确实提高确定性
        features = extract(self.path)
        features.tempo_strength = 0.10
        _v, _a, _i, conf_auto = scores(features)
        features.tempo_source = "manual"
        features.tempo_bpm = 120.0
        _v, _a, _i, conf_manual = scores(features)
        self.assertGreater(conf_manual, conf_auto)

    def test_report_marks_source(self):
        report = analyze_audio(self.path, bpm=120)
        self.assertEqual(report.audio["tempo_source"], "manual")
        self.assertIn("手动指定", report.summary)

    def test_invalid_bpm_is_rejected(self):
        for bad in (0, -10, 5, 1000, float("nan")):
            with self.assertRaises(ValueError):
                extract(self.path, bpm=bad)

    def test_bpm_ignored_when_absent(self):
        self.assertEqual(extract(self.path).tempo_source, "detected")


class ValidateKeyTest(unittest.TestCase):
    """--key 的写法：根音 + 可选的大/小调后缀。"""

    def test_note_and_mode_forms(self):
        for text, expected in (
            ("C", ("C", "major")),
            ("c", ("C", "major")),
            ("Am", ("A", "minor")),
            ("a minor", ("A", "minor")),
            ("F#m", ("F#", "minor")),
            ("Bb", ("Bb", "major")),
            ("Bbm", ("Bb", "minor")),
            ("Db 大调", ("Db", "major")),
            ("G小调", ("G", "minor")),
            ("C#min", ("C#", "minor")),
        ):
            self.assertEqual(validate_key(text), expected, text)

    def test_absent_key_is_none(self):
        self.assertIsNone(validate_key(None))

    def test_invalid_forms_are_rejected(self):
        for bad in ("H", "Cx", "C dorian", "Cmm", "", "  "):
            with self.assertRaises(ValueError):
                validate_key(bad)


class ManualKeyTest(unittest.TestCase):
    """手动指定调性：覆盖自动判定，并驱动调式这条效价线索。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-key-")
        cls.path = os.path.join(cls.tmp, "happy.wav")
        write_wav(cls.path, chord_track(
            duration=8.0, notes=(523.25, 659.25, 783.99), bass=130.81,
            bpm=144.0, amplitude=0.42, decay=5.0, partials=(1.0, 0.55, 0.3, 0.15), peak=0.9,
        ))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_override_replaces_detected_value(self):
        auto = extract(self.path)
        manual = extract(self.path, key="Am")
        self.assertEqual(manual.key_source, "manual")
        self.assertEqual(manual.key_label, "A 小调")
        # 自动判定值仍然保留，方便对照
        self.assertEqual(manual.key_detected, auto.key_label)
        self.assertAlmostEqual(manual.mode_strength_detected, auto.mode_strength, places=3)
        self.assertEqual(auto.key_source, "detected")
        self.assertEqual(auto.key_detected, "")

    def test_mode_drives_valence(self):
        major = analyze_audio(self.path, key="C")
        minor = analyze_audio(self.path, key="Cm")
        self.assertGreater(major.valence, minor.valence)
        self.assertEqual(major.audio["key"], "C 大调")
        self.assertEqual(minor.audio["key"], "C 小调")

    def test_manual_key_floors_mode_strength(self):
        auto = extract(self.path)
        manual = extract(self.path, key="Am")
        self.assertAlmostEqual(
            manual.mode_strength, max(auto.mode_strength, MANUAL_KEY_STRENGTH), places=6
        )

    def test_report_marks_source(self):
        report = analyze_audio(self.path, key="Am")
        self.assertEqual(report.audio["key_source"], "manual")
        self.assertEqual(report.audio["key"], "A 小调")
        self.assertIn("手动指定", report.summary)

    def test_invalid_key_is_rejected(self):
        for bad in ("H", "Cx", "C dorian", ""):
            with self.assertRaises(ValueError):
                extract(self.path, key=bad)

    def test_key_ignored_when_absent(self):
        self.assertEqual(extract(self.path).key_source, "detected")


class DurationWindowTest(unittest.TestCase):
    """默认 60 秒只是默认值，不是上限：--full 与显式区间都能突破。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-window-")
        cls.path = os.path.join(cls.tmp, "long.wav")
        one = chord_track(duration=2.0, bpm=120.0, notes=(392.00, 493.88, 587.33))
        write_wav(cls.path, one * 35)  # 70 秒

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_default_is_sixty_seconds(self):
        features = extract(self.path)
        self.assertAlmostEqual(features.analyzed_seconds, 60.0, delta=0.2)
        self.assertAlmostEqual(features.segment_end, 60.0, delta=0.2)

    def test_full_analyzes_whole_file(self):
        features = extract(self.path, full=True)
        self.assertAlmostEqual(features.analyzed_seconds, 70.0, delta=0.2)
        self.assertAlmostEqual(features.segment_end, 70.0, delta=0.2)

    def test_explicit_range_is_not_capped(self):
        features = extract(self.path, start=30.0, end=68.0)
        self.assertAlmostEqual(features.analyzed_seconds, 38.0, delta=0.2)

    def test_start_alone_runs_to_end(self):
        features = extract(self.path, start=55.0)
        self.assertAlmostEqual(features.analyzed_seconds, 15.0, delta=0.2)

    def test_seconds_zero_means_full(self):
        self.assertAlmostEqual(extract(self.path, max_seconds=0).analyzed_seconds, 70.0, delta=0.2)

    def test_seconds_caps_when_given(self):
        self.assertAlmostEqual(extract(self.path, max_seconds=20).analyzed_seconds, 20.0, delta=0.2)


class AudioMediaTest(unittest.TestCase):
    """2.0.0 起只接受音频：歌词文件既不被配对，也不会被当成任务。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-media-")
        write_wav(os.path.join(cls.tmp, "song.wav"), chord_track(duration=4.0, bpm=120.0))
        with open(os.path.join(cls.tmp, "song.txt"), "w", encoding="utf-8") as handle:
            handle.write("我很快乐\n阳光很暖\n")
        write_wav(os.path.join(cls.tmp, "only.wav"), chord_track(duration=4.0, bpm=90.0))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_lyrics_file_is_ignored_when_scanning_directory(self):
        jobs = collect([self.tmp])
        self.assertEqual([job["label"] for job in jobs], ["only", "song"])
        for job in jobs:
            self.assertIn("audio", job)
            self.assertNotIn("lyrics", job)

    def test_lyrics_file_is_rejected_explicitly(self):
        from mood.media import MediaError

        with self.assertRaises(MediaError):
            collect([os.path.join(self.tmp, "song.txt")])

    def test_mp3_is_treated_as_audio(self):
        path = os.path.join(self.tmp, "song.mp3")
        with open(path, "wb") as handle:
            handle.write(b"ID3fake")
        try:
            jobs = collect([path])
        finally:
            os.remove(path)
        self.assertEqual(jobs[0]["audio"], path)
        self.assertEqual(describe(jobs[0]), path.replace(os.sep, "/"))

    def test_same_stem_audio_formats_stay_separate(self):
        extra = os.path.join(self.tmp, "song.flac")
        with open(extra, "wb") as handle:
            handle.write(b"fLaC")
        try:
            jobs = collect([os.path.join(self.tmp, "song.wav"), extra])
        finally:
            os.remove(extra)
        self.assertEqual(len(jobs), 2)
        self.assertEqual({job["label"] for job in jobs}, {"song"})
        self.assertTrue(jobs[0]["audio"].endswith("song.wav"))
        self.assertTrue(jobs[1]["audio"].endswith("song.flac"))


if __name__ == "__main__":
    unittest.main()
