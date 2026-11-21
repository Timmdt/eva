from __future__ import annotations

import importlib.util
import os
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from core.eva import EVA, EVA_CORE_PROMPT
from voice.config import VoiceConfig
from voice.persona import SMITH_DIALOGUE_STYLE
from voice.qwen_engine import QwenEngine
from voice.voice_service import VoiceService
from voice.xtts_worker import _create_engine


class SmithIntegrationTest(unittest.TestCase):
    def test_ggml_worker_uses_its_own_environment_cached_voice_and_cuda_libraries(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("python", "smith.wav", "smith.txt"):
                (root / name).touch()
            service = VoiceService(
                VoiceConfig(
                    enabled=True,
                    engine="qwen3",
                    qwen_backend="ggml",
                    qwen_ggml_python=root / "python",
                    qwen_reference=root / "smith.wav",
                    qwen_reference_text=root / "smith.txt",
                    qwen_ggml_model_dir=root / "models",
                    qwen_ggml_reference_cache=root / "cache",
                ),
                audio_player=Mock(),
            )
            with (
                patch("voice.voice_service.subprocess.Popen") as spawn,
                patch("voice.voice_service.threading.Thread"),
            ):
                self.assertTrue(service.start(wait=False))
            args = spawn.call_args.args[0]
            self.assertEqual(args[0], str(root / "python"))
            self.assertEqual(args[args.index("--backend") + 1], "ggml")
            self.assertEqual(args[args.index("--qwen-ggml-variant") + 1], "q8")
            self.assertEqual(
                args[args.index("--qwen-ggml-reference-cache") + 1], str(root / "cache")
            )
            self.assertEqual(spawn.call_args.kwargs["env"]["GGML_BACKEND"], "CUDA0")

    def test_worker_factory_selects_quantized_qwen_with_shared_reference(self):
        from voice.ggml_qwen_engine import GGMLQwenEngine

        args = SimpleNamespace(
            engine="qwen3",
            backend="ggml",
            device="cuda",
            qwen_audio_mode="complete",
            reference=[Path("ref.wav")],
            reference_text=Path("ref.txt"),
            qwen_ggml_model_dir=Path("models"),
            qwen_ggml_reference_cache=Path("cache"),
            qwen_ggml_variant="q8",
            seed=42,
            language="de",
            denoise=True,
        )
        engine = _create_engine(args)
        self.assertIsInstance(engine, GGMLQwenEngine)
        self.assertEqual(engine.variant, "q8")
        self.assertTrue(engine.denoise)

    def test_same_persona_is_used_for_chat_and_startup(self):
        self.assertIn(SMITH_DIALOGUE_STYLE, EVA_CORE_PROMPT)
        self.assertIn(SMITH_DIALOGUE_STYLE, EVA._build_startup_prompt(Mock(), {}))

    def test_qwen_paths_survive_environment_and_root_resolution(self):
        with patch.dict(os.environ, {"EVA_TTS_ENGINE": "qwen3"}, clear=True):
            config = VoiceConfig.from_env().resolved(Path("/tmp/eva"))
        self.assertEqual(config.qwen_python, Path("/tmp/eva/.venv-qwen-tts/bin/python"))
        self.assertEqual(config.qwen_reference, Path("/tmp/eva/data/voices/smith-reference.wav"))

    def test_qwen_worker_uses_smith_reference_and_no_xtts_sampling(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("python", "smith.wav", "smith.txt"):
                (root / name).touch()
            service = VoiceService(
                VoiceConfig(
                    enabled=True,
                    engine="qwen3",
                    device="cpu",
                    qwen_python=root / "python",
                    qwen_reference=root / "smith.wav",
                    qwen_reference_text=root / "smith.txt",
                    qwen_denoise=True,
                    adaptive_batching=True,
                    response_chunk_max_chars=480,
                    response_chunk_max_words=90,
                    references=(root / "missing-female.wav",),
                    speaker="Damjan Chapman",
                ),
                audio_player=Mock(),
            )
            with (
                patch("voice.voice_service.subprocess.Popen") as spawn,
                patch("voice.voice_service.threading.Thread"),
            ):
                self.assertTrue(service.start(wait=False))
            command = spawn.call_args.args[0]
            self.assertEqual(command[0], str(root / "python"))
            self.assertEqual(command[command.index("--engine") + 1], "qwen3")
            self.assertEqual(command[command.index("--reference") + 1], str(root / "smith.wav"))
            self.assertIn("--denoise", command)
            self.assertIn("--adaptive-batching", command)
            self.assertEqual(command[command.index("--batch-max-chars") + 1], "480")
            self.assertEqual(command[command.index("--batch-max-words") + 1], "90")
            for option in ("--speaker", "--temperature", "--speed", "--top-p"):
                self.assertNotIn(option, command)
            self.assertEqual(service.status()["speaker"], "smith")

    def test_worker_factory_selects_qwen(self):
        args = SimpleNamespace(
            engine="qwen3",
            model="Qwen/Base",
            revision="rev",
            reference=[Path("smith.wav")],
            reference_text=Path("smith.txt"),
            language="de",
            device="cpu",
            seed=42,
            threads=4,
            denoise=True,
        )
        engine = _create_engine(args)
        self.assertIsInstance(engine, QwenEngine)
        self.assertTrue(engine.denoise)
        self.assertEqual(engine.language, "German")
        args.reference_text = None
        with self.assertRaisesRegex(ValueError, "Transkript"):
            _create_engine(args)


@unittest.skipUnless(importlib.util.find_spec("numpy"), "Use .venv-qwen-tts for audio tests")
class QwenEngineTest(unittest.TestCase):
    def engine(self):
        engine = QwenEngine(
            model_name="Qwen/Base",
            revision="rev",
            reference=Path("smith.wav"),
            reference_text=Path("smith.txt"),
            language="de",
            device="cpu",
            seed=42,
            threads=4,
        )
        engine.torch = Mock()
        engine.torch.inference_mode.return_value.__enter__ = Mock()
        engine.torch.inference_mode.return_value.__exit__ = Mock(return_value=False)
        engine.model = Mock()
        engine.prompt = object()
        return engine

    def test_reuses_same_voice_prompt_and_emits_valid_pcm(self):
        import numpy as np

        engine = self.engine()
        engine.model.generate_voice_clone.return_value = ([np.array([0.2, -0.2] * 3000)], 24000)
        for text in ("Hallo.", "Alles bereit."):
            pcm = b"".join(engine.stream_pcm(text, threading.Event()))
            self.assertEqual(len(pcm), 12000)
        for call in engine.model.generate_voice_clone.call_args_list:
            self.assertIs(call.kwargs["voice_clone_prompt"], engine.prompt)
            self.assertEqual(call.kwargs["language"], "German")
            self.assertNotIn("instruct", call.kwargs)

    def test_canceled_synthesis_emits_no_audio(self):
        import numpy as np

        engine = self.engine()
        cancel = threading.Event()

        def generate(**kwargs):
            cancel.set()
            return [np.array([0.2, -0.2])], 24000

        engine.model.generate_voice_clone.side_effect = generate
        self.assertEqual(list(engine.stream_pcm("Hallo.", cancel)), [])

    def test_optional_noise_reduction_runs_after_synthesis_and_records_metrics(self):
        import numpy as np

        engine = self.engine()
        engine.denoise = True
        samples = np.array([0.2, -0.2] * 3000, dtype=np.float32)
        engine.model.generate_voice_clone.return_value = ([samples], 24000)
        with patch("voice.noise_reduction.reduce_speech_noise") as denoise:
            denoise.return_value = (samples * 0.9, {"applied": True, "quiet_change_db": -8})
            pcm = b"".join(engine.stream_pcm("Hallo.", threading.Event()))
        denoise.assert_called_once()
        self.assertEqual(denoise.call_args.args[1], 24000)
        self.assertEqual(len(pcm), samples.size * 2)
        self.assertEqual(engine.last_metrics["noise_reduction"]["quiet_change_db"], -8)

    def test_silence_and_nonfinite_output_fail(self):
        import numpy as np

        engine = self.engine()
        for values in ([], [0, 0], [np.nan], [np.inf]):
            with self.subTest(values=values):
                engine.model.generate_voice_clone.return_value = ([np.array(values)], 24000)
                with self.assertRaises(RuntimeError):
                    list(engine.stream_pcm("Hallo.", threading.Event()))

    def test_fast_engine_yields_before_generation_completes_and_cancels_generator(self):
        import numpy as np

        from voice.fast_qwen_engine import FastQwenEngine

        engine = self.engine()
        engine.__class__ = FastQwenEngine
        engine.fast, engine.chunk_size, engine.parity_mode = Mock(), 8, False
        completed = []

        def generate(**kwargs):
            try:
                yield np.array([0.2, -0.2] * 100), 24000, {}
                completed.append(True)
                yield np.zeros(20), 24000, {}
            finally:
                completed.append("closed")

        engine.fast.generate_voice_clone_streaming.side_effect = generate
        engine.torch.cuda.max_memory_allocated.return_value = 1000
        stream = engine.stream_pcm("Hallo.", threading.Event())
        self.assertEqual(len(next(stream)), 400)
        self.assertEqual(completed, [])
        stream.close()
        self.assertEqual(completed, ["closed"])
        options = engine.fast.generate_voice_clone_streaming.call_args.kwargs
        self.assertIs(options["voice_clone_prompt"], engine.prompt)
        self.assertTrue(options["non_streaming_mode"])
        self.assertFalse(options["append_silence"])

    def test_fast_engine_never_generates_speech_for_emoji_only_input(self):
        from voice.fast_qwen_engine import FastQwenEngine

        engine = self.engine()
        engine.__class__ = FastQwenEngine
        engine.fast = Mock()
        self.assertEqual(list(engine.stream_pcm("😊👨‍👩‍👧‍👦 !!!", threading.Event())), [])
        engine.fast.generate_voice_clone_streaming.assert_not_called()

    def test_complete_mode_decodes_one_phrase_then_sends_all_pcm_without_packet_fades(self):
        import numpy as np

        from voice.fast_qwen_engine import FastQwenEngine

        engine = self.engine()
        engine.__class__ = FastQwenEngine
        engine.fast, engine.audio_mode = Mock(), "complete"
        engine._complete_audio = Mock(return_value=(np.full(6000, 0.2, dtype=np.float32), 24000))
        engine.torch.cuda.max_memory_allocated.return_value = 1000
        pcm = b"".join(engine.stream_pcm("Alles bereit. Weiter geht es.", threading.Event()))
        values = np.frombuffer(pcm, dtype="<i2")
        self.assertEqual(values.size, 6000)
        self.assertEqual(values[0], 0)
        self.assertEqual(values[-1], 0)
        self.assertEqual(values[2399], values[2400])
        engine._complete_audio.assert_called_once()
        engine.fast.generate_voice_clone_streaming.assert_not_called()
        self.assertEqual(engine.last_metrics["decoder"], "whole_phrase")

    def test_complete_mode_cancellation_closes_codec_generator_before_decoding(self):
        if not importlib.util.find_spec("faster_qwen3_tts"):
            self.skipTest("Use .venv-qwen-fast for codec generation tests")
        import torch

        from voice.fast_qwen_engine import FastQwenEngine

        engine = self.engine()
        engine.__class__ = FastQwenEngine
        engine.fast, engine.torch = Mock(), torch
        engine.chunk_size, engine.max_seq_len = 12, 1024
        tokenizer = Mock()
        engine.fast._prepare_generation.return_value = (
            SimpleNamespace(speech_tokenizer=tokenizer),
            Mock(),
            Mock(),
            torch.zeros(1, 10, 4),
            None,
            None,
            None,
            torch.zeros(2, 16, dtype=torch.long),
        )
        cancel, closed = threading.Event(), []
        engine.on_progress = cancel.set

        def source(**kwargs):
            try:
                yield torch.zeros(2, 16, dtype=torch.long), {}
                yield torch.zeros(2, 16, dtype=torch.long), {}
            finally:
                closed.append(True)

        with patch("faster_qwen3_tts.streaming.fast_generate_streaming", side_effect=source):
            self.assertIsNone(engine._complete_audio("Alles bereit.", cancel))
        tokenizer.decode.assert_not_called()
        self.assertTrue(closed)

    def test_complete_mode_flushes_codec_and_preserves_final_phoneme_after_reference(self):
        if not importlib.util.find_spec("faster_qwen3_tts"):
            self.skipTest("Use .venv-qwen-fast for codec generation tests")
        import numpy as np
        import torch

        from voice.fast_qwen_engine import FastQwenEngine

        engine = self.engine()
        engine.__class__ = FastQwenEngine
        engine.fast, engine.torch = Mock(), torch
        engine.chunk_size, engine.max_seq_len = 12, 1024
        engine.on_progress = None
        engine._codec_tail = torch.full((4, 16), 7, dtype=torch.long)
        tokenizer = Mock()
        tokenizer.model.decode_upsample_rate = 1920
        reference = torch.ones(2, 16, dtype=torch.long)
        spoken_codes = torch.full((3, 16), 2, dtype=torch.long)
        engine.fast._prepare_generation.return_value = (
            SimpleNamespace(speech_tokenizer=tokenizer),
            Mock(),
            Mock(),
            torch.zeros(1, 10, 4),
            None,
            None,
            None,
            reference,
        )
        # The decoder releases speech beyond the last generated frame. Its flush
        # must reach the caller, rather than being discarded as presumed padding.
        decoded = np.zeros(9 * 1920, dtype=np.float32)
        decoded[5 * 1920 : 5 * 1920 + 1000] = 0.2
        tokenizer.decode.return_value = ([decoded], 24000)
        with patch(
            "faster_qwen3_tts.streaming.fast_generate_streaming",
            return_value=((chunk, {}) for chunk in [spoken_codes]),
        ):
            audio, rate = engine._complete_audio(
                "Das letzte Wort bleibt vollständig.", threading.Event()
            )
        actual_codes = tokenizer.decode.call_args.args[0]["audio_codes"][0]
        self.assertTrue(
            torch.equal(actual_codes, torch.cat([reference, spoken_codes, engine._codec_tail]))
        )
        self.assertEqual(rate, 24000)
        np.testing.assert_array_equal(audio, decoded[2 * 1920 :])
        self.assertGreater(float(np.max(audio[3 * 1920 :])), 0.1)


if __name__ == "__main__":
    unittest.main()
