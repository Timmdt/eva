"""Persistent or isolated qwentts.cpp synthesis with a shared BF16 reference."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path

VARIANTS = {"bf16": "BF16", "q8": "Q8_0", "q4": "Q4_K_M"}


class GGMLQwenEngine:
    def __init__(
        self,
        *,
        model_dir: Path,
        reference: Path,
        transcript: Path,
        cache_dir: Path,
        variant: str,
        seed: int = 42,
        language: str = "de",
        denoise: bool = True,
        log_level: str = "info",
    ):
        if variant not in VARIANTS:
            raise ValueError("Unbekannte Quantisierung.")
        self.model_dir, self.reference, self.transcript = model_dir, reference, transcript
        self.cache_dir, self.variant = cache_dir, variant
        self.runtime = None
        self.last_metrics = {}
        self.seed, self.language, self.denoise = seed, language, denoise
        self.log_level = log_level
        self.sample_rate = 24000
        self.on_progress = None
        self.warmup_ms = 0.0
        self._load_info = {}

    def load(self):
        import numpy as np
        import soundfile as sf
        from qwentts_cpp import QwenTTS

        if os.environ.get("GGML_BACKEND") != "CUDA0":
            raise RuntimeError(
                "Qwen-GGML benötigt GGML_BACKEND=CUDA0; kein stiller CPU-Rückfall."
            )
        talker = self.model_dir / f"qwen-talker-1.7b-base-{VARIANTS[self.variant]}.gguf"
        codec = self.model_dir / "qwen-tokenizer-12hz-BF16.gguf"
        for file in (talker, codec, self.reference, self.transcript):
            if not file.is_file():
                raise FileNotFoundError(file)
        self.ref_text = self.transcript.read_text().strip()
        if not self.ref_text:
            raise ValueError("Das Referenztranskript ist leer.")
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.identity = {
            "reference_sha256": hashlib.sha256(self.reference.read_bytes()).hexdigest(),
            "transcript_sha256": hashlib.sha256(self.ref_text.encode()).hexdigest(),
            "codec_file": codec.name,
            "reference_encoder": "qwen-talker-1.7b-base-BF16.gguf",
            "native_revision": "6fae92914045cd83364d2845ceaa0f7969727319",
        }
        started = time.perf_counter()
        self.runtime = QwenTTS(
            talker, codec, use_fa=True, clamp_fp16=False, log_level=self.log_level
        )
        load_seconds = time.perf_counter() - started
        started = time.perf_counter()
        metadata = self.cache_dir / "reference.json"
        cached = self.cache_dir / "reference.npz"
        valid = False
        if metadata.is_file() and cached.is_file():
            valid = json.loads(metadata.read_text()) == self.identity
        if not valid:
            if self.variant != "bf16":
                raise RuntimeError(
                    "Zuerst BF16 ausführen, damit alle Varianten dieselbe Stimmreferenz verwenden."
                )
            audio, rate = sf.read(self.reference, dtype="float32")
            if rate != 24000 or audio.ndim != 1:
                raise ValueError("Die gespeicherte Referenz muss Mono mit 24 kHz sein.")
            ref = self.runtime.extract_voice_ref(audio)
            np.savez(cached, spk=ref.ref_spk_emb, codes=ref.ref_codes)
            metadata.write_text(json.dumps(self.identity, indent=2) + "\n")
        with np.load(cached, allow_pickle=False) as data:
            self.spk, self.codes = data["spk"].copy(), data["codes"].copy()
        self._load_info = {
            "backend": "qwentts.cpp",
            "variant": VARIANTS[self.variant],
            "talker": talker.name,
            "talker_bytes": talker.stat().st_size,
            "codec": codec.name,
            "native_version": self.runtime.library.version(),
            "load_seconds": load_seconds,
            "reference_seconds": (time.perf_counter() - started),
            "reference_identity": self.identity,
            "sampling": {
                "seed": self.seed,
                "temperature": 0.9,
                "top_k": 50,
                "top_p": 1.0,
                "repetition_penalty": 1.05,
            },
            "codec_chunk_sec": 24.0,
        }
        return self.status()

    def _native_cancellable(self, options, cancel):
        """Pinned ABI-v5 buffered call with its documented cancellation callback.

        qwentts-cpp-python 0.5.0 exposes cancellation on stream(), but its public
        buffered synthesize() omits it. Keep buffered decoding identical to the
        audition; attach only QtTTSParams.cancel to the same native call.
        """
        import ctypes
        import numpy as np
        from qwentts_cpp._binding import QT_CANCEL_CB, QtAudio, QwenStatus, QwenTTSError

        started = time.perf_counter()
        params, keepalive = self.runtime._make_tts_params(
            instruct=None, speaker=None, ref_audio_24k=None, dump_dir=None, **options
        )
        next_progress = started

        def cancelled(_user_data):
            nonlocal next_progress
            if cancel.is_set():
                return True
            now = time.perf_counter()
            if self.on_progress is not None and now >= next_progress:
                try:
                    self.on_progress()
                except (OSError, ValueError):
                    cancel.set()
                    return True
                next_progress = now + 0.25
            return False

        callback = QT_CANCEL_CB(cancelled)
        params.cancel = callback
        keepalive.append(callback)
        audio = QtAudio()
        try:
            with self.runtime._lock:
                if cancel.is_set():
                    return None
                code = self.runtime.library._lib.qt_synthesize(
                    self.runtime._require_ctx(), ctypes.byref(params), ctypes.byref(audio)
                )
            if cancel.is_set() or code == QwenStatus.CANCELLED:
                return None
            if code != QwenStatus.OK:
                raise QwenTTSError(
                    self.runtime.library.last_error() or f"qt_synthesize failed with status {code}"
                )
            if not audio.samples or audio.n_samples <= 0:
                raise RuntimeError("Die native Laufzeit hat kein Audio erzeugt.")
            samples = np.ctypeslib.as_array(audio.samples, shape=(audio.n_samples,)).copy()
            self.runtime.last_synthesize_profile = {
                "mode": "buffered_cancellable",
                "total_ms": (time.perf_counter() - started) * 1000,
                "n_samples": int(audio.n_samples),
                "sample_rate": int(audio.sample_rate),
            }
            return samples, int(audio.sample_rate)
        finally:
            self.runtime.library._lib.qt_audio_free(ctypes.byref(audio))

    def synthesize(self, text, cancel: threading.Event | None = None):
        import numpy as np
        from voice.noise_reduction import reduce_speech_noise
        from voice.text_chunker import sanitize_for_speech

        if self.runtime is None:
            raise RuntimeError("Die quantisierte Laufzeit ist nicht geladen.")
        prepared = sanitize_for_speech(text)
        if not prepared:
            raise ValueError("Kein sprechbarer Text vorhanden.")
        started = time.perf_counter()
        if cancel is not None and cancel.is_set():
            return None
        options = dict(
            text=prepared,
            lang={"de": "german", "de-de": "german"}.get(
                self.language.lower(), self.language.lower()
            ),
            ref_spk_emb=self.spk,
            ref_codes=self.codes,
            ref_text=self.ref_text,
            seed=self.seed,
            max_new_tokens=768,
            do_sample=True,
            temperature=0.9,
            top_k=50,
            top_p=1.0,
            repetition_penalty=1.05,
            subtalker_do_sample=True,
            subtalker_temperature=0.9,
            subtalker_top_k=50,
            subtalker_top_p=1.0,
        )
        result = (
            self.runtime.synthesize(**options)
            if cancel is None
            else self._native_cancellable(options, cancel)
        )
        if result is None or (cancel is not None and cancel.is_set()):
            self.last_metrics = {
                "canceled": True,
                "audio_seconds": 0.0,
                "synthesis_seconds": time.perf_counter() - started,
            }
            return None
        audio, rate = result
        native_seconds = time.perf_counter() - started
        audio = np.asarray(audio, dtype=np.float32).reshape(-1)
        if rate != 24000 or not audio.size or not np.isfinite(audio).all():
            raise RuntimeError("Die native Laufzeit hat ungültiges Audio erzeugt.")
        if audio.size / rate >= 768 * 1920 / 24000:
            raise RuntimeError("Token-Grenze erreicht; diese Probe könnte unvollständig sein.")
        if float(np.sqrt(np.mean(audio**2))) < 1e-5:
            raise RuntimeError("Die native Laufzeit hat eine stumme Ausgabe erzeugt.")
        self.raw_audio = audio.copy()
        audio, noise = (
            reduce_speech_noise(audio, rate) if self.denoise else (audio, {"applied": False})
        )
        edge = min(round(rate * 0.005), audio.size // 2)
        if edge:
            fade = np.linspace(0, 1, edge, dtype=np.float32)
            audio[:edge] *= fade
            audio[-edge:] *= fade[::-1]
        self.last_metrics = {
            "prepared_text": prepared,
            "native_seconds": native_seconds,
            "synthesis_seconds": time.perf_counter() - started,
            "audio_seconds": audio.size / rate,
            "real_time_factor": (time.perf_counter() - started) / (audio.size / rate),
            "native_profile": self.runtime.last_synthesize_profile,
            "noise_reduction": noise,
            "peak": float(np.max(np.abs(audio))),
        }
        # Match the active engine's PCM conversion, keeping all samples and tails.
        return np.clip(audio, -1, 1), rate

    def stream_pcm(self, text, cancel: threading.Event):
        started = time.perf_counter()
        result = self.synthesize(text, cancel)
        if result is None or cancel.is_set():
            return
        audio, _rate = result
        pcm = (audio * 32767).astype("<i2").tobytes()
        self.last_metrics["first_stream_audio_ms"] = (time.perf_counter() - started) * 1000
        for offset in range(0, len(pcm), 4800):
            if cancel.is_set():
                return
            yield pcm[offset : offset + 4800]

    def warmup(self):
        started = time.perf_counter()
        for _pcm in self.stream_pcm(
            "Die Verbindung steht. Wir können anfangen.", threading.Event()
        ):
            pass
        self.warmup_ms = (time.perf_counter() - started) * 1000
        return self.warmup_ms

    def status(self):
        return {
            **self._load_info,
            "loaded": self.runtime is not None,
            "backend": "ggml",
            "native_backend": "qwentts.cpp",
            "precision": VARIANTS[self.variant],
            "model": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
            "sample_rate": self.sample_rate,
            "audio_mode": "complete",
            "streaming": False,
            "decoder": "whole_phrase",
            "speaker": "smith",
            "load_ms": self._load_info.get("load_seconds", 0) * 1000,
            "conditioning_ms": self._load_info.get("reference_seconds", 0) * 1000,
            "warmup_ms": self.warmup_ms,
            "seed": self.seed,
            "reference_sha256": getattr(self, "identity", {}).get("reference_sha256"),
            "reference_text_sha256": getattr(self, "identity", {}).get("transcript_sha256"),
            "postprocess_config": {"noise_reduction_enabled": self.denoise},
            "noise_reduction": self.last_metrics.get("noise_reduction"),
        }

    def close(self):
        if self.runtime is not None:
            self.runtime.close()
            self.runtime = None
