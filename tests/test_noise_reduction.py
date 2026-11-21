from __future__ import annotations

import importlib.util
import unittest

from voice.noise_reduction import StreamingNoiseReducer, reduce_speech_noise


@unittest.skipUnless(
    importlib.util.find_spec("numpy") and importlib.util.find_spec("noisereduce"),
    "Run in .venv-qwen-tts for noise reduction tests",
)
class NoiseReductionTest(unittest.TestCase):
    def test_reduces_noise_while_preserving_tone_frequency_timing_and_level(self):
        import numpy as np

        rate = 24000
        time = np.arange(rate * 3) / rate
        active = ((time > 0.4) & (time < 1.2)) | ((time > 1.8) & (time < 2.6))
        rng = np.random.default_rng(4)
        audio = (
            0.18 * np.sin(2 * np.pi * 180 * time) * active
            + 0.04 * np.sin(2 * np.pi * 360 * time) * active
            + rng.normal(0, 0.005, time.size)
        ).astype(np.float32)
        cleaned, metrics = reduce_speech_noise(audio, rate)
        self.assertEqual(cleaned.shape, audio.shape)
        self.assertTrue(np.isfinite(cleaned).all())
        self.assertTrue(metrics["applied"])
        quiet = (time > 1.35) & (time < 1.65)
        reduction = 10 * np.log10(np.mean(cleaned[quiet] ** 2) / np.mean(audio[quiet] ** 2))
        self.assertLess(reduction, -5)
        self.assertGreater(metrics["active_speech_change_db"], -1)
        segment = cleaned[round(0.55 * rate) : round(1.05 * rate)]
        frequencies = np.fft.rfftfreq(segment.size, 1 / rate)
        peak = frequencies[np.argmax(np.abs(np.fft.rfft(segment)))]
        self.assertAlmostEqual(peak, 180, delta=2)
        lag = np.argmax(np.correlate(audio[:2000], cleaned[:2000], mode="full")) - 1999
        self.assertEqual(lag, 0)

    def test_disabled_silent_short_and_steady_audio_are_preserved(self):
        import numpy as np

        examples = [
            (np.zeros(24000, dtype=np.float32), 0.7),
            (np.full(24000, 0.03, dtype=np.float32), 0.7),
            (np.arange(100, dtype=np.float32) / 1000, 0.7),
            (np.random.default_rng(1).normal(0, 0.05, 24000).astype(np.float32), 0),
        ]
        for audio, strength in examples:
            with self.subTest(strength=strength, length=audio.size):
                cleaned, metrics = reduce_speech_noise(audio, 24000, strength=strength)
                np.testing.assert_array_equal(cleaned, audio)
                self.assertFalse(metrics["applied"])

    def test_rejects_invalid_input(self):
        import numpy as np

        for audio, rate, strength in [
            ([float("nan")], 24000, 0.7),
            (np.zeros((2, 24000)), 24000, 0.7),
            ([0, 1], 0, 0.7),
            ([0, 1], 24000, 1.1),
        ]:
            with self.assertRaises(ValueError):
                reduce_speech_noise(audio, rate, strength=strength)

    def test_streaming_preserves_every_sample_across_tiny_and_large_chunks(self):
        import numpy as np

        processor = StreamingNoiseReducer(24000)
        chunks = [np.full(n, 0.03, dtype=np.float32) for n in (1, 200, 18000, 2, 24000, 1)]
        emitted = [processor.feed(chunk) for chunk in chunks]
        emitted.append(processor.flush())
        actual, expected = np.concatenate(emitted), np.concatenate(chunks)
        self.assertEqual(actual.size, expected.size)
        np.testing.assert_allclose(actual[120:-120], expected[120:-120], atol=1e-8)
        self.assertEqual(actual[0], 0)
        self.assertEqual(actual[-1], 0)
        self.assertEqual(processor.flush().size, 0)
        self.assertGreater(emitted[4].size, 0)  # Audio starts before the last chunk arrives.

    def test_one_profile_reduces_noise_through_all_later_stream_chunks(self):
        import numpy as np

        rate = 24000
        time = np.arange(rate * 4) / rate
        active = ((time > 0.4) & (time < 1.5)) | ((time > 2.0) & (time < 3.4))
        audio = (
            0.18 * np.sin(2 * np.pi * 180 * time) * active
            + np.random.default_rng(3).normal(0, 0.005, time.size)
        ).astype(np.float32)
        processor = StreamingNoiseReducer(rate)
        result, fingerprints = [], []
        for offset in range(0, audio.size, 12000):
            result.append(processor.feed(audio[offset : offset + 12000]))
            if processor.noise is not None:
                fingerprints.append(processor.noise.tobytes())
        result.append(processor.flush())
        cleaned = np.concatenate(result)
        self.assertEqual(cleaned.size, audio.size)
        self.assertTrue(processor.metrics["profile_locked"])
        self.assertTrue(processor.metrics["applied"])
        self.assertGreater(len(fingerprints), 2)
        self.assertEqual(len(set(fingerprints)), 1)
        quiet = (time > 1.65) & (time < 1.85)
        self.assertLess(
            10 * np.log10(np.mean(cleaned[quiet] ** 2) / np.mean(audio[quiet] ** 2)), -5
        )
        self.assertGreater(
            10 * np.log10(np.mean(cleaned[active] ** 2) / np.mean(audio[active] ** 2)), -1
        )


if __name__ == "__main__":
    unittest.main()
