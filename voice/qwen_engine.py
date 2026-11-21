"""Persistent Qwen Base synthesis using the saved Smith-inspired reference."""

from __future__ import annotations

import hashlib
import threading
import time
from collections.abc import Iterator
from pathlib import Path


class QwenEngine:
    def __init__(
        self,
        *,
        model_name: str,
        revision: str,
        reference: Path,
        reference_text: Path,
        language: str,
        device: str,
        seed: int,
        threads: int,
        denoise: bool = False,
    ) -> None:
        self.model_name = model_name
        self.revision = revision
        self.reference = reference
        self.reference_text = reference_text
        self.language = {"de": "German", "de-de": "German", "german": "German"}.get(
            language.lower(), language
        )
        self.device = device
        self.seed = seed
        self.threads = threads
        self.denoise = denoise
        self.model = None
        self.prompt = None
        self.torch = None
        self.sample_rate = 24000
        self.load_ms = 0.0
        self.conditioning_ms = 0.0
        self.last_metrics = {}
        self.reference_sha256 = ""
        self.reference_text_sha256 = ""

    def load(self) -> dict:
        import torch
        from huggingface_hub import snapshot_download
        from qwen_tts import Qwen3TTSModel

        if not self.reference.is_file():
            raise FileNotFoundError(f"Qwen-Stimmreferenz fehlt: {self.reference}")
        transcript = self.reference_text.read_text(encoding="utf-8").strip()
        if not transcript:
            raise ValueError("Das Qwen-Referenztranskript ist leer.")
        self.reference_sha256 = hashlib.sha256(self.reference.read_bytes()).hexdigest()
        self.reference_text_sha256 = hashlib.sha256(transcript.encode("utf-8")).hexdigest()
        self.torch = torch
        torch.set_num_threads(self.threads)
        torch.set_num_interop_threads(1)
        if self.device == "auto":
            self.device = "cuda" if torch.cuda.is_available() else "cpu"
        if self.device.startswith("cuda") and not torch.cuda.is_available():
            raise RuntimeError("Qwen-TTS ist für CUDA konfiguriert, aber CUDA ist nicht verfügbar.")
        started = time.perf_counter()
        directory = snapshot_download(
            self.model_name,
            revision=self.revision,
            local_files_only=True,
        )
        self.model = Qwen3TTSModel.from_pretrained(
            directory,
            device_map=self.device,
            dtype=torch.float32 if self.device == "cpu" else torch.float16,
            attn_implementation="sdpa",
        )
        if self.language.lower() not in {
            str(value).lower() for value in self.model.get_supported_languages()
        }:
            raise ValueError(f"Qwen-TTS unterstützt die Sprache nicht: {self.language}")
        self.load_ms = (time.perf_counter() - started) * 1000
        started = time.perf_counter()
        self.prompt = self.model.create_voice_clone_prompt(
            ref_audio=str(self.reference),
            ref_text=transcript,
            x_vector_only_mode=False,
        )
        self.conditioning_ms = (time.perf_counter() - started) * 1000
        return self.status()

    def warmup(self) -> float:
        # CPU synthesis takes minutes. Loading the reusable prompt is sufficient at startup.
        return 0.0

    def stream_pcm(self, text: str, cancel: threading.Event) -> Iterator[bytes]:
        """Generate a whole phrase, then emit it only while its request remains active."""
        if self.model is None or self.torch is None or self.prompt is None:
            raise RuntimeError("Qwen-TTS ist noch nicht geladen.")
        if cancel.is_set():
            return
        import numpy as np

        torch = self.torch
        torch.manual_seed(self.seed)
        if self.device.startswith("cuda"):
            torch.cuda.manual_seed_all(self.seed)
        started = time.perf_counter()
        with torch.inference_mode():
            wavs, rate = self.model.generate_voice_clone(
                text=text,
                language=self.language,
                voice_clone_prompt=self.prompt,
                non_streaming_mode=True,
                max_new_tokens=768,
            )
        audio = np.asarray(wavs[0], dtype=np.float32).reshape(-1)
        if not audio.size or not np.isfinite(audio).all():
            raise RuntimeError("Qwen-TTS hat ungültiges Audio erzeugt.")
        if float(np.sqrt(np.mean(audio**2))) < 1e-5:
            raise RuntimeError("Qwen-TTS hat nur Stille erzeugt.")
        self.sample_rate = int(rate)
        noise_metrics = {"applied": False, "reason": "disabled"}
        if self.denoise:
            from .noise_reduction import reduce_speech_noise

            audio, noise_metrics = reduce_speech_noise(audio, self.sample_rate)
        duration = audio.size / rate
        elapsed = time.perf_counter() - started
        self.last_metrics = {
            "audio_seconds": duration,
            "synthesis_seconds": elapsed,
            "real_time_factor": elapsed / duration,
            "noise_reduction": noise_metrics,
        }
        if cancel.is_set():
            return
        peak = float(np.max(np.abs(audio)))
        gain = min(1.0, 0.99 / peak)
        pcm = (audio * gain * 32767).astype("<i2").tobytes()
        # Chunk delivery keeps cancellation responsive after the full generation has finished.
        for start in range(0, len(pcm), 4800):
            if cancel.is_set():
                break
            yield pcm[start : start + 4800]

    def status(self) -> dict:
        return {
            "loaded": self.model is not None,
            "model": self.model_name,
            "device": self.device,
            "sample_rate": self.sample_rate,
            "load_ms": self.load_ms,
            "conditioning_ms": self.conditioning_ms,
            "speaker": "smith",
            "speaker_source": "qwen_reference",
            "seed": self.seed,
            "streaming": False,
            "reference_sha256": self.reference_sha256,
            "reference_text_sha256": self.reference_text_sha256,
            "generation_defaults": self.model.generate_defaults if self.model is not None else None,
            "generation_overrides": {"non_streaming_mode": True, "max_new_tokens": 768},
            "postprocess_config": {"noise_reduction_enabled": self.denoise},
            "noise_reduction": self.last_metrics.get("noise_reduction"),
            "gpu": self.torch.cuda.get_device_name(0)
            if self.torch is not None and self.device.startswith("cuda")
            else None,
        }
