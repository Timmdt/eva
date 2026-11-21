from __future__ import annotations

import importlib.util
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock

from voice.cosyvoice_engine import CosyVoiceEngine


@unittest.skipUnless(importlib.util.find_spec("numpy"), "Needs an audio environment")
class CosyVoiceEngineTest(unittest.TestCase):
    def engine(self):
        engine = CosyVoiceEngine(
            repository=Path("vendor/cosyvoice"),
            model_dir=Path("model"),
            reference=Path("smith.wav"),
            reference_text=Path("smith.txt"),
        )
        engine.model, engine.torch, engine.set_seed = Mock(), MagicMock(), Mock()
        engine.torch.cuda.max_memory_allocated.return_value = 100
        return engine

    def tensor(self):
        import numpy as np

        tensor = Mock()
        tensor.detach.return_value.float.return_value.cpu.return_value.numpy.return_value = (
            np.array([0.2, -0.2] * 3000, dtype=np.float32)
        )
        return tensor

    def test_generator_uses_one_native_request_with_cached_voice_and_german_normalization(self):
        engine = self.engine()
        received = []

        def generate(source, *_args, **kwargs):
            received.extend(source)
            yield {"tts_speech": self.tensor()}

        engine.model.inference_zero_shot.side_effect = generate
        text = (piece for piece in ["Die Temperatur beträgt 20°C.", "5+2=7. 😊"])
        pcm = b"".join(engine.stream_pcm(text, threading.Event()))
        self.assertEqual(len(pcm), 12000)
        self.assertEqual(
            received, ["Die Temperatur beträgt 20 Grad Celsius. ", "5 plus 2 gleich 7. "]
        )
        engine.model.inference_zero_shot.assert_called_once()
        options = engine.model.inference_zero_shot.call_args.kwargs
        self.assertEqual(options["zero_shot_spk_id"], "eva-smith")
        self.assertTrue(options["stream"])
        self.assertFalse(options["text_frontend"])

    def test_cancel_discards_audio_but_drains_native_request_for_cache_cleanup(self):
        engine = self.engine()
        cancel = threading.Event()
        cleaned = []

        def generate(*_args, **_kwargs):
            try:
                yield {"tts_speech": self.tensor()}
                cancel.set()
                yield {"tts_speech": self.tensor()}
            finally:
                cleaned.append(True)

        engine.model.inference_zero_shot.side_effect = generate
        pcm = b"".join(engine.stream_pcm("Alles bereit.", cancel))
        self.assertEqual(len(pcm), 12000)
        self.assertEqual(cleaned, [True])
        cancel.set()
        self.assertEqual(list(engine.stream_pcm("Alles bereit.", cancel)), [])

    def test_each_request_resets_the_native_starting_hop_after_previous_growth(self):
        engine = self.engine()
        engine.initial_hop_len = 25
        observed = []

        def generate(*_args, **_kwargs):
            observed.append(engine.model.model.token_hop_len)
            engine.model.model.token_hop_len = 100
            yield {"tts_speech": self.tensor()}

        engine.model.inference_zero_shot.side_effect = generate
        for _ in range(2):
            list(engine.stream_pcm("Alles bereit.", threading.Event()))
        self.assertEqual(observed, [25, 25])
