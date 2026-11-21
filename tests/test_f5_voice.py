from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock

from voice.f5_engine import F5VoiceEngine


@unittest.skipUnless(importlib.util.find_spec("numpy"), "Needs an audio environment")
class F5VoiceTest(unittest.TestCase):
    def engine(self, waveform):
        engine = F5VoiceEngine(
            model_dir=Path("model"), reference=Path("smith.wav"), reference_text=Path("smith.txt")
        )
        engine.model = Mock()
        engine.model.infer.return_value = waveform, 24000, None
        engine.torch = MagicMock()
        engine.torch.cuda.max_memory_allocated.return_value = 100
        engine.transcript = "Mein Name ist Smith."
        return engine

    def test_reference_seed_and_whole_audio_tail_are_preserved(self):
        import numpy as np

        original = np.array([0.1, -0.2, 0.3, -0.15], dtype=np.float32)
        engine = self.engine(original)
        audio, rate = engine.synthesize("20°C. 5+2=7. 😊")
        np.testing.assert_array_equal(audio, original)
        self.assertEqual(rate, 24000)
        options = engine.model.infer.call_args.kwargs
        self.assertEqual(options["gen_text"], "20 Grad Celsius. 5 plus 2 gleich 7.")
        self.assertEqual(options["ref_text"], "Mein Name ist Smith.")
        self.assertEqual(options["seed"], 42)
        self.assertEqual(options["speed"], 1.0)
        self.assertEqual(options["nfe_step"], 32)
        self.assertFalse(options["remove_silence"])

    def test_nonfinite_silent_and_empty_outputs_are_rejected(self):
        import numpy as np

        for waveform in (None, np.array([]), np.array([float("nan")]), np.zeros(4000)):
            with self.subTest(waveform=waveform):
                engine = self.engine(waveform)
                with self.assertRaises(RuntimeError):
                    engine.synthesize("Alles bereit.")

    def test_export_gain_prevents_clipping_without_removing_samples(self):
        import numpy as np

        original = np.array([1.2, -1.4, 0.2], dtype=np.float32)
        engine = self.engine(original)
        audio, _rate = engine.synthesize("Alles bereit.")
        np.testing.assert_allclose(audio, original * (0.98 / 1.4), rtol=1e-6)
        self.assertEqual(audio.size, original.size)
