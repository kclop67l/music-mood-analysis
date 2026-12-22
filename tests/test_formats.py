import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

from mood import pcm
from mood.audio_errors import AudioError, UnsupportedFormat
from mood.audio_features import extract
from mood.audio_mood import analyze_audio
from mood.audiofile import detect, parse_raw_spec, read_audio
from mood.transcode import Decoder, find_decoder, transcode_args
from mood.wavfile import WavFormatError, parse_wav
from tools.dev.synth import chord_track, write_wav


# --------------------------------------------------------------------------
# 构造各种容器的最小样本
# --------------------------------------------------------------------------
def int16(samples):
    return [int(round(max(-1.0, min(1.0, value)) * 32767)) for value in samples]


def extended(value):
    """把浮点数编码成 AIFF 的 80 bit 扩展精度。"""
    if value == 0:
        return b"\x00" * 10
    mantissa, exponent = math.frexp(value)
    return struct.pack(">H", 16383 + exponent - 1) + int(mantissa * 2 * (1 << 63)).to_bytes(8, "big")


def build_aiff(samples, rate=8000, channels=1, compression="NONE", endian="big"):
    code = ">" if endian == "big" else "<"
    frames = struct.pack("%s%dh" % (code, len(samples)), *samples)
    comm = struct.pack(">hIh", channels, len(samples) // channels, 16) + extended(rate)
    form_type = b"AIFF"
    if compression != "NONE":
        form_type = b"AIFC"
        comm += compression.encode("latin-1") + b"\x00\x00"
    payload = struct.pack(">II", 0, 0) + frames
    body = form_type
    body += b"COMM" + struct.pack(">I", len(comm)) + comm
    body += b"SSND" + struct.pack(">I", len(payload)) + payload
    return b"FORM" + struct.pack(">I", len(body)) + body


def build_au(payload, rate=8000, encoding=3, channels=1):
    header = struct.pack(">4sIIIII", b".snd", 24, len(payload), encoding, rate, channels)
    return header + payload


def build_wav_bytes(frames, audio_format=1, channels=1, rate=8000, bits=16, block_align=None):
    if block_align is None:
        block_align = channels * bits // 8
    fmt = struct.pack("<HHIIHH", audio_format, channels, rate,
                      rate * block_align, block_align, bits)
    payload = (b"fmt " + struct.pack("<I", len(fmt)) + fmt
               + b"data" + struct.pack("<I", len(frames)) + frames)
    return b"RIFF" + struct.pack("<I", 4 + len(payload)) + b"WAVE" + payload


class TempFiles(object):
    """把临时目录的生命周期包成上下文，测试里少写 finally。"""

    def __init__(self):
        self.dir = None

    def __enter__(self):
        self.dir = tempfile.mkdtemp(prefix="mood-fmt-")
        return self

    def __exit__(self, *_exc):
        shutil.rmtree(self.dir, ignore_errors=True)
        return False

    def write(self, name, data):
        path = os.path.join(self.dir, name)
        with open(path, "wb") as handle:
            handle.write(data)
        return path


# --------------------------------------------------------------------------
# 编解码表
# --------------------------------------------------------------------------
class PcmTableTest(unittest.TestCase):
    def test_ulaw_endpoints(self):
        self.assertEqual(pcm.decode_ulaw(b"\x00")[0], -32124)
        self.assertEqual(pcm.decode_ulaw(b"\x80")[0], 32124)
        self.assertEqual(pcm.decode_ulaw(b"\xff")[0], 0)

    def test_alaw_reference_values(self):
        self.assertEqual(pcm.decode_alaw(b"\x55")[0], -8)
        self.assertEqual(pcm.decode_alaw(b"\xd5")[0], 8)
        self.assertEqual(pcm.decode_alaw(b"\xaa")[0], 32256)
        self.assertEqual(pcm.decode_alaw(b"\x2a")[0], -32256)

    def test_every_code_in_range(self):
        for code in range(256):
            self.assertTrue(-32768 <= pcm.ULAW_TABLE[code] <= 32767)
            self.assertTrue(-32768 <= pcm.ALAW_TABLE[code] <= 32767)


class WavCodecTest(unittest.TestCase):
    def test_ulaw_wav(self):
        src = parse_wav(build_wav_bytes(b"\x00\x80\xff", audio_format=7, bits=8))
        self.assertEqual(src.codec, "µ-law 8 bit")
        self.assertEqual(list(src.channels[0]), [-32124, 32124, 0])

    def test_alaw_wav(self):
        src = parse_wav(build_wav_bytes(b"\x55\xd5", audio_format=6, bits=8))
        self.assertEqual(src.codec, "A-law 8 bit")
        self.assertEqual(list(src.channels[0]), [-8, 8])

    def test_unsupported_codec_points_to_ffmpeg(self):
        with self.assertRaises(WavFormatError) as ctx:
            parse_wav(build_wav_bytes(b"\x00" * 8, audio_format=2))  # ADPCM
        self.assertIn("ffmpeg", str(ctx.exception))


class AiffTest(unittest.TestCase):
    def test_pcm16_big_endian(self):
        samples = [0, 16384, -16384]
        with TempFiles() as tmp:
            src = read_audio(tmp.write("a.aiff", build_aiff(samples)))
        self.assertEqual(src.container, "AIFF")
        self.assertEqual((src.rate, src.bits), (8000, 16))
        self.assertEqual(list(src.channels[0]), samples)
        self.assertAlmostEqual(src.duration, 3 / 8000.0)

    def test_aifc_sowt_little_endian(self):
        samples = [100, -200, 300]
        data = build_aiff(samples, compression="sowt", endian="little")
        with TempFiles() as tmp:
            src = read_audio(tmp.write("a.aifc", data))
        self.assertEqual(src.container, "AIFC")
        self.assertEqual(list(src.channels[0]), samples)

    def test_unknown_compression_is_rejected(self):
        data = build_aiff([1, 2, 3], compression="ima4")
        with TempFiles() as tmp:
            with self.assertRaises(WavFormatError):
                read_audio(tmp.write("a.aifc", data))

    def test_stereo_is_split(self):
        samples = [10, 20, 30, 40]
        with TempFiles() as tmp:
            src = read_audio(tmp.write("a.aiff", build_aiff(samples, channels=2)))
        self.assertEqual([list(ch) for ch in src.channels], [[10, 30], [20, 40]])

    def test_matches_wav_features(self):
        samples = int16(chord_track(duration=6.0, bpm=140.0, notes=(523.25, 659.25, 783.99)))
        with TempFiles() as tmp:
            wav_path = tmp.write("a.wav", build_wav_bytes(
                struct.pack("<%dh" % len(samples), *samples)))
            aiff_path = tmp.write("a.aiff", build_aiff(samples))
            wav = extract(wav_path)
            aiff = extract(aiff_path)
        self.assertEqual(aiff.key_label, wav.key_label)
        self.assertAlmostEqual(aiff.tempo_bpm, wav.tempo_bpm, delta=3.0)
        self.assertLess(abs(aiff.centroid_hz - wav.centroid_hz), 80.0)
        self.assertLess(abs(aiff.rms_db - wav.rms_db), 0.5)
        self.assertLess(abs(aiff.onset_rate - wav.onset_rate), 0.3)


class AuTest(unittest.TestCase):
    def test_pcm16_big_endian(self):
        samples = [0, 1000, -1000]
        payload = struct.pack(">%dh" % len(samples), *samples)
        with TempFiles() as tmp:
            src = read_audio(tmp.write("a.au", build_au(payload)))
        self.assertEqual(src.container, "AU")
        self.assertEqual(list(src.channels[0]), samples)

    def test_mulaw_au(self):
        with TempFiles() as tmp:
            src = read_audio(tmp.write("a.au", build_au(bytes([0x00, 0x80]), encoding=1)))
        self.assertEqual(src.codec, "µ-law 8 bit")
        self.assertEqual(list(src.channels[0]), [-32124, 32124])


class RawTest(unittest.TestCase):
    def test_raw_s16le(self):
        samples = [0, 1000, -1000]
        with TempFiles() as tmp:
            path = tmp.write("a.pcm", struct.pack("<%dh" % len(samples), *samples))
            src = read_audio(path, raw=parse_raw_spec("s16le", rate=8000, channels=1))
        self.assertEqual(src.container, "RAW")
        self.assertEqual(list(src.channels[0]), samples)

    def test_raw_without_spec_is_rejected(self):
        with TempFiles() as tmp:
            path = tmp.write("a.pcm", b"\x00" * 64)
            with self.assertRaises(AudioError) as ctx:
                read_audio(path)
        self.assertIn("--raw-format", str(ctx.exception))

    def test_bad_spec(self):
        with self.assertRaises(AudioError):
            parse_raw_spec("nope")


class DetectTest(unittest.TestCase):
    def test_magic_detection(self):
        cases = (
            (b"RIFF\x00\x00\x00\x00WAVEfmt ", "WAV"),
            (b"FORM\x00\x00\x00\x00AIFFCOMM", "AIFF"),
            (b"FORM\x00\x00\x00\x00AIFCCOMM", "AIFF"),
            (b".snd\x00\x00\x00\x18\x00\x00\x00\x00", "AU"),
            (b"fLaC\x00\x00\x00\x22", "FLAC"),
            (b"OggS\x00\x02\x00\x00", "OGG"),
            (b"ID3\x04\x00\x00\x00\x00\x00\x00", "MP3"),
            (b"\xff\xfb\x90\x00", "MP3"),
            (b"\x00\x00\x00\x20ftypM4A ", "MP4"),
        )
        with TempFiles() as tmp:
            for index, (head, expected) in enumerate(cases):
                path = tmp.write("f%d.bin" % index, head + b"\x00" * 64)
                self.assertEqual(detect(path), expected, head)

    def test_unknown_returns_none(self):
        with TempFiles() as tmp:
            self.assertIsNone(detect(tmp.write("a.bin", b"hello world, not audio")))


class TranscodeBridgeTest(unittest.TestCase):
    def setUp(self):
        self.context = TempFiles()
        self.context.__enter__()
        self.tmp = self.context.dir

    def tearDown(self):
        self.context.__exit__(None, None, None)

    def _write(self, name, data):
        path = os.path.join(self.tmp, name)
        with open(path, "wb") as handle:
            handle.write(data)
        return path

    def test_args_are_absolute_and_shell_free(self):
        args = transcode_args(Decoder("ffmpeg", ["ffmpeg"]), "relative/song.mp3", "out.wav")
        self.assertEqual(args[:2], ["ffmpeg", "-nostdin"])
        self.assertIn(os.path.abspath("relative/song.mp3"), args)
        self.assertIn("-f", args)
        self.assertIn("wav", args)

    def test_stub_decoder_end_to_end(self):
        script = os.path.join(self.tmp, "stub_decode.py")
        with open(script, "w", encoding="utf-8") as handle:
            handle.write(
                "import array, sys, wave\n"
                "target = sys.argv[-1]\n"
                "handle = wave.open(target, 'wb')\n"
                "handle.setnchannels(1); handle.setsampwidth(2); handle.setframerate(8000)\n"
                "handle.writeframes(array.array('h', [0, 1000, -1000] * 200).tobytes())\n"
                "handle.close()\n"
            )
        bogus = self._write("song.xyz", b"pretend this is a compressed stream")
        decoder = Decoder("stub", [sys.executable, script])
        src = read_audio(bogus, decoder=decoder)
        self.assertEqual(src.container, "转码 WAV")
        self.assertIn("原格式", src.codec)
        self.assertEqual(len(src.channels[0]), 600)

    def test_no_transcode_flag(self):
        bogus = self._write("song.xyz", b"nope")
        with self.assertRaises(UnsupportedFormat):
            read_audio(bogus, allow_transcode=False)

    def test_missing_decoder_hint(self):
        if find_decoder() is not None:
            self.skipTest("本机装了 ffmpeg，无法测试缺解码器分支")
        bogus = self._write("song.xyz", b"nope")
        with self.assertRaises(UnsupportedFormat) as ctx:
            read_audio(bogus)
        self.assertIn("ffmpeg", str(ctx.exception))


FFMPEG = shutil.which("ffmpeg") or shutil.which("avconv")


@unittest.skipUnless(FFMPEG, "需要本机安装 ffmpeg")
class RealTranscodeTest(unittest.TestCase):
    """有 ffmpeg 时验证：同一首歌换容器，情绪结论必须一致。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mood-real-")
        cls.wav = os.path.join(cls.tmp, "happy.wav")
        write_wav(cls.wav, chord_track(
            duration=8.0, notes=(523.25, 659.25, 783.99), bass=130.81,
            bpm=144.0, amplitude=0.42, decay=5.0, partials=(1.0, 0.55, 0.3, 0.15), peak=0.9,
        ))
        cls.converted = {}
        for ext in ("mp3", "flac", "m4a", "ogg"):
            target = os.path.join(cls.tmp, "happy." + ext)
            subprocess.run(
                [FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error",
                 "-y", "-i", cls.wav, target],
                check=True,
            )
            cls.converted[ext] = target
        cls.reference = analyze_audio(cls.wav)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_same_mood_across_containers(self):
        for ext, path in sorted(self.converted.items()):
            report = analyze_audio(path)
            self.assertEqual(report.dominant, self.reference.dominant, ext)
            self.assertLess(abs(report.valence - self.reference.valence), 0.12, ext)
            self.assertLess(abs(report.arousal - self.reference.arousal), 0.10, ext)

    def test_transcoded_metadata_is_reported(self):
        report = analyze_audio(self.converted["mp3"])
        self.assertEqual(report.audio["container"], "转码 WAV")
        self.assertIn("MP3", report.audio["codec"])

    def test_broken_compressed_file_reports_cleanly(self):
        broken = os.path.join(self.tmp, "broken.mp3")
        with open(broken, "wb") as handle:
            handle.write(b"ID3" + b"\x00" * 64)
        with self.assertRaises(AudioError):
            analyze_audio(broken)


if __name__ == "__main__":
    unittest.main()
