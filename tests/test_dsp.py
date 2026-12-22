import math
import unittest

from mood import dsp


def naive_dft(values):
    n = len(values)
    out = []
    for k in range(n // 2):
        acc = 0j
        for t in range(n):
            acc += values[t] * complex(math.cos(-2 * math.pi * k * t / n),
                                       math.sin(-2 * math.pi * k * t / n))
        out.append(abs(acc))
    return out


class FftTest(unittest.TestCase):
    def test_matches_naive_dft(self):
        signal = [math.sin(0.7 * i) + 0.5 * math.cos(0.2 * i) for i in range(16)]
        expected = naive_dft(signal)
        window = [1.0] * 16
        got = dsp.magnitude_spectrum(signal, window, 16)
        self.assertEqual(len(got), 8)
        for index in range(8):
            self.assertAlmostEqual(got[index], expected[index], places=6)

    def test_rejects_non_power_of_two(self):
        with self.assertRaises(ValueError):
            dsp.fft([0j] * 6)

    def test_hann_window_shape(self):
        window = dsp.hann_window(8)
        self.assertAlmostEqual(window[0], 0.0, places=6)
        self.assertAlmostEqual(window[-1], 0.0, places=6)
        self.assertGreater(window[4], 0.9)

    def test_spectral_centroid_of_pure_tone(self):
        size = 512
        rate = 8000.0
        freq = 1000.0
        signal = [math.sin(2 * math.pi * freq * i / rate) for i in range(size)]
        window = dsp.hann_window(size)
        magnitudes = dsp.magnitude_spectrum(signal, window, size)
        freqs = [i * rate / size for i in range(size // 2)]
        centroid = dsp.spectral_centroid(magnitudes, freqs)
        self.assertLess(abs(centroid - freq), 60.0)


class PitchTest(unittest.TestCase):
    def test_pitch_class(self):
        self.assertEqual(dsp.pitch_class(440.0), 9)      # A
        self.assertEqual(dsp.pitch_class(261.63), 0)     # C
        self.assertEqual(dsp.pitch_class(329.63), 4)     # E

    def test_major_key_detection(self):
        chroma = [0.0] * 12
        for index in (0, 4, 7):      # C E G
            chroma[index] = 1.0
        root, mode, corr, strength = dsp.estimate_key(chroma)
        self.assertEqual((root, mode), ("C", "major"))
        self.assertGreater(corr, 0.3)
        # 只有三个音时调式本就不算明确，明确度必须偏低
        self.assertLess(strength, 0.4)

    def test_relative_keys_are_ambiguous(self):
        # C 大调和 A 小调音集完全相同，等权重时无法区分，明确度必须很低
        scale = [1.0 if index in (0, 2, 4, 5, 7, 9, 11) else 0.0 for index in range(12)]
        _root, _mode, _corr, strength = dsp.estimate_key(scale)
        self.assertLess(strength, 0.25)

    def test_minor_key_detection(self):
        chroma = [0.0] * 12
        for index in (9, 0, 4):      # A C E
            chroma[index] = 1.0
        root, mode, _corr, strength = dsp.estimate_key(chroma)
        self.assertEqual((root, mode), ("A", "minor"))
        self.assertGreater(strength, 0.4)

    def test_flat_chroma_is_ambiguous(self):
        root, mode, _corr, strength = dsp.estimate_key([1.0] * 12)
        self.assertIn(mode, ("major", "minor"))
        self.assertLessEqual(strength, 0.5)


class TempoTest(unittest.TestCase):
    @staticmethod
    def pulse_envelope(bpm, seconds, fps=64.0):
        beat = 60.0 / bpm
        length = int(seconds * fps)
        env = [0.0] * length
        t = 0.0
        while t < seconds:
            index = int(t * fps)
            if index < length:
                env[index] = 1.0
            t += beat
        return env

    def test_detects_common_tempo(self):
        for bpm in (90.0, 120.0, 144.0):
            env = self.pulse_envelope(bpm, 8.0)
            got, strength = dsp.estimate_tempo(env, 64.0)
            self.assertLess(abs(got - bpm), 4.0, (bpm, got))
            self.assertGreater(strength, 0.3)

    def test_detects_slow_tempo(self):
        env = self.pulse_envelope(58.0, 12.0)
        got, _ = dsp.estimate_tempo(env, 64.0)
        self.assertLess(abs(got - 58.0), 4.0)

    def test_silent_envelope_gives_nothing(self):
        self.assertEqual(dsp.estimate_tempo([0.0] * 200, 64.0), (0.0, 0.0))

    def test_autocorrelation_is_normalized(self):
        scores = dsp.autocorrelation([1.0, 0.0, 1.0, 0.0] * 20, 2, 4)
        for _lag, value in scores:
            self.assertLessEqual(value, 1.0000001)


if __name__ == "__main__":
    unittest.main()
