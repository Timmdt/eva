"""Isolated CosyVoice 3 inference using one cached reference and native audio streaming."""

from __future__ import annotations

import gc
import hashlib
import sys
import threading
import time
from pathlib import Path


class CosyVoiceEngine:
    def __init__(
        self,
        *,
        repository: Path,
        model_dir: Path,
        reference: Path,
        reference_text: Path,
        seed: int = 42,
        threads: int = 4,
        fp16: bool = True,
    ):
        self.repository = repository
        self.model_dir = model_dir
        self.reference = reference
        self.reference_text = reference_text
        self.seed, self.threads, self.fp16 = seed, threads, fp16
        self.model = None
        self.sample_rate = 24000
        self.profile_id = "eva-smith"
        self.last_metrics = {}
        self.on_progress = None
        self.load_ms = self.conditioning_ms = 0.0
        self.warmup_ms = 0.0
        self.initial_hop_len = None
        self.reference_sha256 = ""

    def load(self):
        import torch

        if not self.reference.is_file() or not self.reference_text.is_file():
            raise FileNotFoundError(
                "CosyVoice benötigt die gespeicherte Referenz und ihr Transkript."
            )
        if not (self.model_dir / "cosyvoice3.yaml").is_file():
            raise FileNotFoundError(f"CosyVoice-3-Modell fehlt: {self.model_dir}")
        for folder in (self.repository, self.repository / "third_party/Matcha-TTS"):
            sys.path.insert(0, str(folder))
        from cosyvoice.cli.cosyvoice import AutoModel
        from cosyvoice.utils.common import set_all_random_seed

        torch.set_num_threads(self.threads)
        torch.set_num_interop_threads(1)
        if not torch.cuda.is_available():
            raise RuntimeError("Der CosyVoice-Vergleich benötigt hier eine verfügbare CUDA-GPU.")
        self.torch, self.set_seed = torch, set_all_random_seed
        started = time.perf_counter()
        self.model = AutoModel(
            model_dir=str(self.model_dir), fp16=self.fp16, load_trt=False, load_vllm=False
        )
        self.initial_hop_len = self.model.model.token_hop_len
        self.sample_rate = int(self.model.sample_rate)
        self.load_ms = (time.perf_counter() - started) * 1000
        started = time.perf_counter()
        self.set_seed(self.seed)
        transcript = self.reference_text.read_text(encoding="utf-8").strip()
        if not transcript:
            raise ValueError("Das Referenztranskript ist leer.")
        self.model.add_zero_shot_spk(
            "You are a helpful assistant.<|endofprompt|>" + transcript,
            str(self.reference),
            self.profile_id,
        )
        # This trial has one cached voice. The ONNX speech encoder is only used
        # while preparing that reference, not while synthesizing from the cache.
        self.model.frontend.speech_tokenizer_session = None
        gc.collect()
        torch.cuda.empty_cache()
        self.conditioning_ms = (time.perf_counter() - started) * 1000
        self.reference_sha256 = hashlib.sha256(self.reference.read_bytes()).hexdigest()
        return self.status()

    def warmup(self):
        started = time.perf_counter()
        for _pcm in self.stream_pcm(
            "Die Verbindung steht. Wir können anfangen.", threading.Event()
        ):
            pass
        self.warmup_ms = (time.perf_counter() - started) * 1000
        return self.warmup_ms

    def stream_pcm(self, text, cancel: threading.Event):
        """Accept complete text or a generator of normalized text spans in one call.

        Cancellation drains the native generator, allowing its worker thread and
        per-request vocoder caches to close normally. Canceled audio is discarded.
        """
        import numpy as np

        from .text_chunker import sanitize_for_speech

        if self.model is None:
            raise RuntimeError("CosyVoice ist nicht geladen.")
        if cancel.is_set():
            return
        if isinstance(text, str):
            source = sanitize_for_speech(text)
            if not source:
                return
        else:

            def spans():
                for fragment in text:
                    if cancel.is_set():
                        return
                    cleaned = sanitize_for_speech(fragment)
                    if cleaned:
                        yield cleaned + " "

            source = spans()
        self.set_seed(self.seed)
        if self.initial_hop_len is not None:
            # Upstream grows this attribute while streaming. Reset the original
            # trained starting hop for every new request, not just after loading.
            self.model.model.token_hop_len = self.initial_hop_len
        started = time.perf_counter()
        first_ms, samples, packets = None, 0, 0
        generator = self.model.inference_zero_shot(
            source,
            "",
            "",
            zero_shot_spk_id=self.profile_id,
            stream=True,
            text_frontend=False,
        )
        try:
            with self.torch.inference_mode():
                for event in generator:
                    if self.on_progress is not None:
                        self.on_progress()
                    if cancel.is_set():
                        continue
                    audio = event["tts_speech"].detach().float().cpu().numpy().reshape(-1)
                    if not np.isfinite(audio).all():
                        raise RuntimeError("CosyVoice hat ungültige Audiodaten erzeugt.")
                    if not audio.size:
                        continue
                    if first_ms is None:
                        first_ms = (time.perf_counter() - started) * 1000
                    packets += 1
                    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
                    for offset in range(0, len(pcm), 4800):
                        if cancel.is_set():
                            break
                        block = pcm[offset : offset + 4800]
                        samples += len(block) // 2
                        yield block
        finally:
            generator.close()
            elapsed = time.perf_counter() - started
            duration = samples / self.sample_rate
            self.last_metrics = {
                "audio_seconds": duration,
                "synthesis_seconds": elapsed,
                "first_stream_audio_ms": first_ms,
                "real_time_factor": elapsed / duration if duration else 0,
                "native_audio_chunks": packets,
                "peak_vram_mb": round(self.torch.cuda.max_memory_allocated() / 1024**2),
            }

    def status(self):
        return {
            "loaded": self.model is not None,
            "backend": "cosyvoice3",
            "model": str(self.model_dir),
            "sample_rate": self.sample_rate,
            "streaming": True,
            "text_streaming": True,
            "speaker": "smith",
            "load_ms": self.load_ms,
            "conditioning_ms": self.conditioning_ms,
            "warmup_ms": self.warmup_ms,
            "reference_sha256": self.reference_sha256,
            "fp16": self.fp16,
            "seed": self.seed,
        }
