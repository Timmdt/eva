from __future__ import annotations

import importlib.util
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from voice.ggml_qwen_engine import GGMLQwenEngine


@unittest.skipUnless(importlib.util.find_spec("numpy"), "Needs an audio environment")
class QuantizedQwenTest(unittest.TestCase):
    def engine(self, audio):
        import numpy as np

        engine = GGMLQwenEngine(
            model_dir=Path("model"),
            reference=Path("ref.wav"),
            transcript=Path("ref.txt"),
            cache_dir=Path("cache"),
            variant="q8",
        )
        engine.runtime = Mock()
        engine.runtime.synthesize.return_value = audio, 24000
        engine.runtime.last_synthesize_profile = {}
        engine.spk = np.zeros(1024, dtype="float32")
        engine.codes = np.zeros((16, 100), dtype="int32")
        engine.ref_text = "Mein Name ist Smith."
        return engine

    def test_native_generation_uses_shared_reference_and_documented_sampling(self):
        import numpy as np

        original = np.full(5000, 0.2, dtype="float32")
        engine = self.engine(original)
        with patch(
            "voice.noise_reduction.reduce_speech_noise",
            side_effect=lambda a, r: (a.copy(), {"applied": False}),
        ):
            audio, rate = engine.synthesize("20°C. 5+2=7. 😊")
        self.assertEqual(rate, 24000)
        self.assertEqual(audio.size, original.size)
        np.testing.assert_array_equal(engine.raw_audio, original)
        options = engine.runtime.synthesize.call_args.kwargs
        self.assertEqual(options["text"], "20 Grad Celsius. 5 plus 2 gleich 7.")
        self.assertIs(options["ref_spk_emb"], engine.spk)
        self.assertIs(options["ref_codes"], engine.codes)
        self.assertEqual(options["seed"], 42)
        self.assertEqual(options["subtalker_temperature"], 0.9)
        self.assertEqual(options["max_new_tokens"], 768)

    def test_invalid_and_token_limited_audio_is_rejected(self):
        import numpy as np

        for audio in (
            np.array([]),
            np.array([float("nan")]),
            np.zeros(1000),
            np.ones(768 * 1920, dtype="float32"),
        ):
            with self.subTest(samples=len(audio)):
                engine = self.engine(audio)
                with self.assertRaises(RuntimeError):
                    engine.synthesize("Alles bereit.")

    def test_close_releases_native_context(self):
        engine = self.engine([0.1])
        runtime = engine.runtime
        engine.close()
        engine.close()
        runtime.close.assert_called_once()

    @unittest.skipUnless(importlib.util.find_spec("qwentts_cpp"), "Needs the native wrapper")
    def test_native_cancel_callback_releases_audio_and_discards_canceled_result(self):
        from qwentts_cpp._binding import QtTTSParams, QwenStatus

        engine = self.engine([0.1])
        engine.runtime._lock = threading.Lock()
        engine.runtime._make_tts_params.return_value = (QtTTSParams(), [])
        cancel = threading.Event()

        def generate(context, params, audio):
            cancel.set()
            self.assertTrue(params._obj.cancel(None))
            return QwenStatus.CANCELLED

        engine.runtime.library._lib.qt_synthesize.side_effect = generate
        self.assertIsNone(engine._native_cancellable({}, cancel))
        engine.runtime.library._lib.qt_audio_free.assert_called_once()

    @unittest.skipUnless(importlib.util.find_spec("qwentts_cpp"), "Needs the native wrapper")
    def test_buffered_native_call_copies_every_sample_before_freeing_audio(self):
        import ctypes
        import numpy as np
        from qwentts_cpp._binding import QtTTSParams, QwenStatus

        engine = self.engine([0.1])
        engine.runtime._lock = threading.Lock()
        engine.runtime._make_tts_params.return_value = (QtTTSParams(), [])
        samples = (ctypes.c_float * 4)(0.1, -0.2, 0.3, -0.4)

        def generate(context, params, audio):
            self.assertFalse(params._obj.cancel(None))
            audio._obj.samples = ctypes.cast(samples, ctypes.POINTER(ctypes.c_float))
            audio._obj.n_samples = 4
            audio._obj.sample_rate = 24000
            return QwenStatus.OK

        engine.runtime.library._lib.qt_synthesize.side_effect = generate
        audio, rate = engine._native_cancellable({}, threading.Event())
        np.testing.assert_allclose(audio, [0.1, -0.2, 0.3, -0.4])
        self.assertEqual(rate, 24000)
        engine.runtime.library._lib.qt_audio_free.assert_called_once()
