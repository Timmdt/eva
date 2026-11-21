"""Isolated German F5-TTS audition; complete audio, no text-input streaming."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path


class F5VoiceEngine:
    def __init__(
        self,
        *,
        model_dir: Path,
        reference: Path,
        reference_text: Path,
        seed: int = 42,
        steps: int = 32,
        threads: int = 4,
    ):
        self.model_dir = model_dir
        self.reference = reference
        self.reference_text = reference_text
        self.seed, self.steps, self.threads = seed, steps, threads
        self.model = None
        self.last_metrics = {}

    def load(self):
        import soundfile as sf
        import torch
        from f5_tts.api import F5TTS

        if not torch.cuda.is_available():
            raise RuntimeError("Dieser F5-TTS-Vergleich benötigt CUDA.")
        for path in (
            self.model_dir / "F5TTS_Base/model_420000.safetensors",
            self.model_dir / "vocab.txt",
            self.reference,
            self.reference_text,
        ):
            if not path.is_file():
                raise FileNotFoundError(path)
        self.transcript = self.reference_text.read_text(encoding="utf-8").strip()
        if not self.transcript:
            raise ValueError("Das Referenztranskript ist leer.")
        info = sf.info(self.reference)
        if info.duration > 12:
            raise ValueError(
                "F5 kürzt Referenzen über zwölf Sekunden; eine passende Kopie verwenden."
            )
        torch.set_num_threads(self.threads)
        torch.set_num_interop_threads(1)
        self.torch = torch
        started = time.perf_counter()
        self.model = F5TTS(
            model="F5TTS_Base",
            ckpt_file=str(self.model_dir / "F5TTS_Base/model_420000.safetensors"),
            vocab_file=str(self.model_dir / "vocab.txt"),
            vocoder_local_path=str(self.model_dir / "vocos"),
            device="cuda",
        )
        return {
            "backend": "f5-tts-german",
            "model": "aihpi/F5-TTS-German",
            "checkpoint": "F5TTS_Base/model_420000.safetensors",
            "sample_rate": int(self.model.target_sample_rate),
            "load_seconds": time.perf_counter() - started,
            "reference_seconds": info.duration,
            "reference_sha256": hashlib.sha256(self.reference.read_bytes()).hexdigest(),
            "reference_text": self.transcript,
            "seed": self.seed,
            "nfe_step": self.steps,
            "speed": 1.0,
            "streaming": False,
            "text_streaming": False,
        }

    def synthesize(self, text):
        import numpy as np

        from .text_chunker import sanitize_for_speech

        if self.model is None:
            raise RuntimeError("F5-TTS ist nicht geladen.")
        prepared = sanitize_for_speech(text)
        if not prepared:
            raise ValueError("Kein sprechbarer Text vorhanden.")
        started = time.perf_counter()
        with self.torch.inference_mode():
            audio, rate, _spec = self.model.infer(
                ref_file=str(self.reference),
                ref_text=self.transcript,
                gen_text=prepared,
                nfe_step=self.steps,
                speed=1.0,
                remove_silence=False,
                seed=self.seed,
                show_info=lambda message: None,
                progress=None,
            )
        if audio is None:
            raise RuntimeError("F5-TTS hat kein Audio erzeugt.")
        audio = np.asarray(audio, dtype=np.float32).reshape(-1)
        if not audio.size or not np.isfinite(audio).all():
            raise RuntimeError("F5-TTS hat ungültiges Audio erzeugt.")
        if rate != 24000:
            raise RuntimeError(f"Unerwartete Abtastrate: {rate}")
        peak = float(np.max(np.abs(audio)))
        if peak < 1e-5:
            raise RuntimeError("F5-TTS hat eine stumme Ausgabe erzeugt.")
        # Only protect PCM export from clipping. Preserve all samples and tails.
        gain = min(1.0, 0.98 / peak)
        audio = audio * gain
        elapsed = time.perf_counter() - started
        self.last_metrics = {
            "prepared_text": prepared,
            "synthesis_seconds": elapsed,
            "audio_seconds": audio.size / rate,
            "real_time_factor": elapsed / (audio.size / rate),
            "peak_before_gain": peak,
            "gain": gain,
            "last_100ms_rms": float(np.sqrt(np.mean(audio[-rate // 10 :] ** 2))),
            "peak_vram_mb": round(self.torch.cuda.max_memory_allocated() / 1024**2),
        }
        return audio, rate
