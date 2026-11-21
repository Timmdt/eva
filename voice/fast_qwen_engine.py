"""CUDA-graph Qwen inference with complete phrase decoding and optional streaming."""

from __future__ import annotations

import hashlib
import threading
import time

from .qwen_engine import QwenEngine


class FastQwenEngine(QwenEngine):
    def __init__(
        self,
        *,
        chunk_size: int = 8,
        max_seq_len: int = 1024,
        audio_mode: str = "complete",
        codec_device: str = "cuda",
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.chunk_size = chunk_size
        self.max_seq_len = max_seq_len
        self.fast = None
        self.parity_mode = False
        self.warmup_ms = 0.0
        if audio_mode not in {"complete", "stream"}:
            raise ValueError("Unbekannter Qwen-Audiomodus.")
        self.audio_mode = audio_mode
        if codec_device not in {"cpu", "cuda"}:
            raise ValueError("Unbekanntes Codec-Gerät.")
        self.codec_device = codec_device
        self.on_progress = None
        self._codec_tail = None

    def load(self) -> dict:
        import torch
        from faster_qwen3_tts import FasterQwen3TTS
        from huggingface_hub import snapshot_download

        if not self.reference.is_file():
            raise FileNotFoundError(self.reference)
        transcript = self.reference_text.read_text(encoding="utf-8").strip()
        if not transcript:
            raise ValueError("Das Qwen-Referenztranskript ist leer.")
        self.reference_sha256 = hashlib.sha256(self.reference.read_bytes()).hexdigest()
        self.reference_text_sha256 = hashlib.sha256(transcript.encode()).hexdigest()
        self.torch = torch
        torch.set_num_threads(self.threads)
        torch.set_num_interop_threads(1)
        if self.device == "auto":
            self.device = "cuda"
        if not self.device.startswith("cuda") or not torch.cuda.is_available():
            raise RuntimeError("Die schnelle Qwen-Laufzeit benötigt eine verfügbare CUDA-GPU.")
        started = time.perf_counter()
        directory = snapshot_download(
            self.model_name, revision=self.revision, local_files_only=True
        )
        self.fast = FasterQwen3TTS.from_pretrained(
            directory,
            device=self.device,
            dtype=torch.float16,
            attn_implementation="sdpa",
            max_seq_len=self.max_seq_len,
            backend="torch",
            local_files_only=True,
        )
        self.model = self.fast.model
        self.load_ms = (time.perf_counter() - started) * 1000
        started = time.perf_counter()
        self.prompt = self.model.create_voice_clone_prompt(
            ref_audio=str(self.reference),
            ref_text=transcript,
            x_vector_only_mode=False,
        )
        self.conditioning_ms = (time.perf_counter() - started) * 1000
        if self.audio_mode == "complete":
            import numpy as np

            tokenizer = self.fast.model.model.speech_tokenizer
            # A causal decoder can still contain the final phoneme when generation
            # emits EOS. Flush it with real silence codes, not PCM zeros after decode.
            # Use the steady end of one second of silence, avoiding encoder startup.
            self._codec_tail = (
                tokenizer.encode(np.zeros(self.sample_rate, dtype=np.float32), sr=self.sample_rate)
                .audio_codes[0][-4:]
                .detach()
                .clone()
            )
            if self.codec_device == "cpu":
                tokenizer.model.to(device="cpu", dtype=torch.float32)
                tokenizer.device = torch.device("cpu")
            else:
                # Reference codes are cached. Encoding is never needed again until
                # the worker restarts with another profile; keep these weights in RAM.
                tokenizer.model.encoder.to(device="cpu", dtype=torch.float32)
            torch.cuda.empty_cache()
        return self.status()

    def warmup(self) -> float:
        started = time.perf_counter()
        self.fast.warmup(prefill_len=100)
        self.warmup_ms = (time.perf_counter() - started) * 1000
        return self.warmup_ms

    def stream_pcm(self, text: str, cancel: threading.Event):
        import numpy as np

        from .noise_reduction import StreamingNoiseReducer
        from .text_chunker import sanitize_for_speech

        if self.fast is None or self.prompt is None:
            raise RuntimeError("Die schnelle Qwen-Laufzeit ist nicht geladen.")
        if cancel.is_set():
            return
        text = sanitize_for_speech(text)
        if not text:
            return
        self.torch.manual_seed(self.seed)
        self.torch.cuda.manual_seed_all(self.seed)
        started = time.perf_counter()
        if getattr(self, "audio_mode", "stream") == "complete":
            yield from self._complete_pcm(text, cancel, started)
            return
        first_ms = None
        total_samples = 0
        processor = StreamingNoiseReducer(self.sample_rate) if self.denoise else None
        generator = self.fast.generate_voice_clone_streaming(
            text=text,
            language=self.language,
            voice_clone_prompt=self.prompt,
            non_streaming_mode=True,
            append_silence=False,
            max_new_tokens=768,
            chunk_size=self.chunk_size,
            parity_mode=self.parity_mode,
        )
        try:
            with self.torch.inference_mode():
                for samples, rate, _timing in generator:
                    if cancel.is_set():
                        break
                    if int(rate) != self.sample_rate:
                        raise RuntimeError("Qwen hat die Abtastrate während des Streams geändert.")
                    audio = np.asarray(samples, dtype=np.float32).reshape(-1)
                    if not np.isfinite(audio).all():
                        raise RuntimeError("Qwen hat ungültiges Audio erzeugt.")
                    if not audio.size:
                        continue
                    if processor is not None:
                        audio = processor.feed(audio)
                    if not audio.size:
                        continue
                    total_samples += audio.size
                    first_ms = (
                        first_ms if first_ms is not None else (time.perf_counter() - started) * 1000
                    )
                    yield (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
                if processor is not None and not cancel.is_set():
                    tail = processor.flush()
                    total_samples += tail.size
                    if tail.size:
                        first_ms = (
                            first_ms
                            if first_ms is not None
                            else (time.perf_counter() - started) * 1000
                        )
                        yield (np.clip(tail, -1, 1) * 32767).astype("<i2").tobytes()
        finally:
            generator.close()
            elapsed = time.perf_counter() - started
            duration = total_samples / self.sample_rate
            self.last_metrics = {
                "audio_seconds": duration,
                "synthesis_seconds": elapsed,
                "real_time_factor": elapsed / duration if duration else 0,
                "first_stream_audio_ms": first_ms,
                "noise_reduction": processor.metrics
                if processor is not None
                else {"applied": False},
                "peak_vram_mb": round(self.torch.cuda.max_memory_allocated() / 1024**2),
            }

    def status(self) -> dict:
        return {
            **super().status(),
            "backend": "faster",
            "streaming": self.audio_mode == "stream",
            "audio_mode": self.audio_mode,
            "decoder": "whole_phrase" if self.audio_mode == "complete" else "sliding_window",
            "codec_device": self.codec_device if self.audio_mode == "complete" else "cuda",
            "codec_tail_frames": 4 if self.audio_mode == "complete" else 0,
            "dtype": "float16",
            "cuda_graphs": not self.parity_mode,
            "stream_chunk_size": self.chunk_size,
            "max_seq_len": self.max_seq_len,
            "warmup_ms": self.warmup_ms,
        }

    def _complete_audio(self, text, cancel):
        """Keep cancellable CUDA-graph generation, decode the collected codes only once.

        The preparation/generation API is pinned by faster-qwen3-tts==0.5.4.
        No independent waveform windows are joined inside a phrase.
        """
        import numpy as np
        from faster_qwen3_tts.streaming import fast_generate_streaming

        with self.torch.inference_mode():
            m, talker, config, tie, tam, tth, tpe, ref = self.fast._prepare_generation(
                text=text,
                language=self.language,
                ref_audio=None,
                ref_text="",
                xvec_only=False,
                non_streaming_mode=True,
                append_silence=False,
                voice_clone_prompt=self.prompt,
                instruct=None,
            )
            if tie.shape[1] >= self.max_seq_len - 8:
                raise ValueError("TTS-Text überschreitet den Modellkontext.")
            source = fast_generate_streaming(
                talker=talker,
                talker_input_embeds=tie,
                attention_mask=tam,
                trailing_text_hiddens=tth,
                tts_pad_embed=tpe,
                config=config,
                predictor_graph=self.fast.predictor_graph,
                talker_graph=self.fast.talker_graph,
                max_new_tokens=768,
                chunk_size=self.chunk_size,
            )
            codes = []
            try:
                for chunk, _timing in source:
                    if cancel.is_set():
                        return None
                    codes.append(chunk)
                    if self.on_progress is not None:
                        self.on_progress()
            finally:
                source.close()
            if cancel.is_set():
                return None
            if not codes:
                raise RuntimeError("Qwen hat keine Sprachdaten erzeugt.")
            codec_ids = self.torch.cat(codes, dim=0)
            if (
                codec_ids.shape[0] >= 768
                or tie.shape[1] + codec_ids.shape[0] >= self.max_seq_len - 1
            ):
                raise ValueError("TTS-Modellgrenze erreicht. Bitte einen kürzeren Text verwenden.")
            ref_len = ref.shape[0] if ref is not None else 0
            combined = (
                self.torch.cat([ref.to(codec_ids.device), codec_ids], dim=0)
                if ref_len
                else codec_ids
            )
            tail = getattr(self, "_codec_tail", None)
            if tail is not None:
                combined = self.torch.cat([combined, tail.to(codec_ids.device)], dim=0)
            if getattr(self, "codec_device", "cuda") == "cpu":
                # The wrapper's decode() splits at 300 frames. Direct decoder forward
                # preserves all context and has room for the full waveform in system RAM.
                codec = m.speech_tokenizer.model
                audio = codec.decoder(combined.unsqueeze(0).transpose(1, 2).to("cpu"))[0, 0]
                rate = codec.get_output_sample_rate()
            else:
                audio_list, rate = m.speech_tokenizer.decode({"audio_codes": combined.unsqueeze(0)})
                audio = audio_list[0]
            audio = (
                audio.flatten().cpu().numpy()
                if hasattr(audio, "cpu")
                else np.asarray(audio).reshape(-1)
            )
            # The 12-Hz tokenizer has a fixed samples-per-code ratio. Preserve the
            # decoded tail and remove only the original reference frames.
            cut = ref_len * m.speech_tokenizer.model.decode_upsample_rate
            return audio[cut:].copy(), int(rate)

    def _complete_pcm(self, text, cancel, started):
        import numpy as np

        from .noise_reduction import reduce_speech_noise

        first_ms = None
        samples = 0
        noise = {"applied": False}
        try:
            result = self._complete_audio(text, cancel)
            if result is None or cancel.is_set():
                return
            audio, rate = result
            if rate != self.sample_rate or not audio.size or not np.isfinite(audio).all():
                raise RuntimeError("Qwen hat ungültiges Audio erzeugt.")
            if float(np.sqrt(np.mean(audio**2))) < 1e-5:
                raise RuntimeError("Qwen hat nur Stille erzeugt.")
            if self.denoise:
                audio, noise = reduce_speech_noise(audio, rate)
            # Smooth only the outside edges, never individual words or sentence pauses.
            edge = min(round(rate * 0.005), audio.size // 2)
            if edge:
                fade = np.linspace(0, 1, edge, dtype=np.float32)
                audio[:edge] *= fade
                audio[-edge:] *= fade[::-1]
            pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
            for offset in range(0, len(pcm), 4800):
                if cancel.is_set():
                    return
                first_ms = (
                    first_ms if first_ms is not None else (time.perf_counter() - started) * 1000
                )
                block = pcm[offset : offset + 4800]
                samples += len(block) // 2
                yield block
        finally:
            elapsed = time.perf_counter() - started
            duration = samples / self.sample_rate
            self.last_metrics = {
                "audio_seconds": duration,
                "synthesis_seconds": elapsed,
                "real_time_factor": elapsed / duration if duration else 0,
                "first_stream_audio_ms": first_ms,
                "noise_reduction": noise,
                "decoder": "whole_phrase",
                "codec_tail_frames": 4,
                "peak_vram_mb": round(self.torch.cuda.max_memory_allocated() / 1024**2),
            }
