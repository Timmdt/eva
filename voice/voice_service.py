from __future__ import annotations

import base64
import json
import logging
import os
import queue
import subprocess
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .audio_player import AudioPlayer
from .config import VoiceConfig
from .metrics import VoiceMetrics, nvidia_memory_mb
from .text_chunker import SpeechChunker

logger = logging.getLogger(__name__)


class VoiceService:
    """Persistent TTS subprocess plus non-blocking text and audio queues."""

    def __init__(
        self,
        config: VoiceConfig | None = None,
        *,
        project_root: Path | None = None,
        audio_player: AudioPlayer | None = None,
    ) -> None:
        root = project_root or Path(__file__).resolve().parents[1]
        self.project_root = root
        self.config = (config or VoiceConfig.from_env()).resolved(root)
        self.metrics = VoiceMetrics()
        self.chunker = SpeechChunker(self.config)
        self.audio = audio_player or AudioPlayer(
            executable=self.config.audio_player,
            device=self.config.audio_device,
            volume=self.config.audio_volume,
            output_file=self.config.output_file,
            on_first_sound=lambda: self.metrics.mark("first_sound_at"),
        )
        if audio_player is not None and self.audio.on_first_sound is None:
            self.audio.on_first_sound = lambda: self.metrics.mark("first_sound_at")
        self._process: subprocess.Popen[str] | None = None
        self._reader: threading.Thread | None = None
        self._stderr_reader: threading.Thread | None = None
        self._ready_event = threading.Event()
        self._write_lock = threading.Lock()
        self._request_lock = threading.Lock()
        self._request_id = 0
        self._active_id: int | None = None
        self._ready = False
        self._unloading = False
        self._error = ""
        self._worker_status: dict[str, Any] = {}
        self._response_fragments: list[str] = []
        self._buffer_response = self.config.response_buffering
        self._pending_pause_ms = 0
        self._listeners: list[queue.Queue] = []
        self._listeners_lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return self.config.enabled and self.config.engine in {"xtts", "xtts_v2", "qwen3"}

    @property
    def ready(self) -> bool:
        return self.enabled and self._ready

    @property
    def active_request_id(self) -> int | None:
        return self._active_id

    def start(self, *, wait: bool = True) -> bool:
        """Startet den TTS-Unterprozess und wartet optional auf seine Bereitschaft."""
        if not self.enabled:
            return False
        if self._process is not None and self._process.poll() is None:
            return self._ready
        qwen = self.config.engine == "qwen3"
        python = (
            (
                self.config.qwen_ggml_python
                if self.config.qwen_backend == "ggml"
                else self.config.qwen_fast_python
                if self.config.qwen_backend == "faster"
                else self.config.qwen_python
            )
            if qwen
            else self.config.python
        )
        if not python.is_file():
            self._error = f"TTS-Python fehlt: {python}"
            logger.error(self._error)
            return False
        references = (
            (self.config.qwen_reference, self.config.qwen_reference_text)
            if qwen
            else self.config.references
        )
        missing = [path for path in references if not path.is_file()]
        if (qwen or not self.config.speaker) and (not references or missing):
            self._error = f"Voice-Referenz fehlt: {missing or 'nicht konfiguriert'}"
            logger.error(self._error)
            return False
        logger.info("Voice: loading")
        command = [
            str(self.config.python),
            "-m",
            "voice.xtts_worker",
            "--model",
            self.config.model,
            "--language",
            self.config.language,
            "--device",
            self.config.device,
            "--cache-dir",
            str(self.config.cache_dir),
            "--stream-chunk-size",
            str(self.config.stream_chunk_size),
            "--temperature",
            str(self.config.temperature),
            "--repetition-penalty",
            str(self.config.repetition_penalty),
            "--top-k",
            str(self.config.top_k),
            "--top-p",
            str(self.config.top_p),
            "--speed",
            str(self.config.speed),
            "--seed",
            str(self.config.seed),
            "--gpt-cond-len",
            str(self.config.gpt_cond_len),
            "--gpt-cond-chunk-len",
            str(self.config.gpt_cond_chunk_len),
        ]
        if self.config.speaker:
            command.extend(["--speaker", self.config.speaker])
        else:
            for reference in self.config.references:
                command.extend(["--reference", str(reference)])
        if not self.config.streaming:
            command.append("--no-streaming")
        if self.config.trim_trailing_artifacts:
            command.append("--trim-trailing-artifacts")
        if self.config.cache_speaker:
            command.append("--cache-speaker")
        if self.config.low_vram_mode:
            command.append("--low-vram")
        if qwen:
            # Qwen's own sampling defaults apply; no XTTS generation settings are forwarded.
            command = [
                str(python),
                "-m",
                "voice.xtts_worker",
                "--engine",
                "qwen3",
                "--model",
                self.config.qwen_model,
                "--revision",
                self.config.qwen_revision,
                "--reference",
                str(self.config.qwen_reference),
                "--reference-text",
                str(self.config.qwen_reference_text),
                "--language",
                self.config.language,
                "--device",
                self.config.device,
                "--seed",
                str(self.config.seed),
                "--threads",
                str(self.config.qwen_threads),
                "--backend",
                self.config.qwen_backend,
                "--qwen-chunk-size",
                str(self.config.qwen_stream_chunk_size),
                "--qwen-audio-mode",
                self.config.qwen_audio_mode,
                "--qwen-codec-device",
                self.config.qwen_codec_device,
            ]
            if self.config.qwen_denoise:
                command.append("--denoise")
            if self.config.qwen_backend == "ggml":
                command.extend(
                    [
                        "--qwen-ggml-model-dir",
                        str(self.config.qwen_ggml_model_dir),
                        "--qwen-ggml-reference-cache",
                        str(self.config.qwen_ggml_reference_cache),
                        "--qwen-ggml-variant",
                        self.config.qwen_ggml_variant,
                    ]
                )
        command.extend(
            [
                "--batch-max-chars",
                str(self.config.response_chunk_max_chars),
                "--batch-max-words",
                str(self.config.response_chunk_max_words),
            ]
        )
        if self.config.adaptive_batching:
            command.append("--adaptive-batching")
        environment = os.environ.copy()
        environment["PYTHONUNBUFFERED"] = "1"
        if qwen and self.config.qwen_backend == "ggml":
            runtime = self.config.qwen_fast_python.parent.parent
            libraries = list(runtime.glob("lib/python*/site-packages/nvidia/*/lib"))
            libraries += list(runtime.glob("lib/python*/site-packages/torch/lib"))
            environment["LD_LIBRARY_PATH"] = ":".join(
                [str(path) for path in libraries] + [environment.get("LD_LIBRARY_PATH", "")]
            )
            environment["GGML_BACKEND"] = "CUDA0"
        self._ready_event.clear()
        self._ready = False
        self._error = ""
        self._worker_status.clear()
        self._process = subprocess.Popen(
            command,
            cwd=self.project_root,
            env=environment,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        self._reader = threading.Thread(
            target=self._read_events, name="eva-voice-events", daemon=True
        )
        self._stderr_reader = threading.Thread(
            target=self._read_stderr, name="eva-voice-log", daemon=True
        )
        self._reader.start()
        self._stderr_reader.start()
        self.audio.start()
        if not wait:
            return True
        if not self._ready_event.wait(self.config.worker_timeout):
            self._error = "TTS-Start hat das Zeitlimit überschritten."
            logger.error(self._error)
            self.stop()
            return False
        return self._ready

    def _read_stderr(self) -> None:
        process = self._process
        if process is None or process.stderr is None:
            return
        for line in process.stderr:
            if line.strip():
                logger.info("[TTS] %s", line.rstrip())

    def _read_events(self) -> None:
        process = self._process
        if process is None or process.stdout is None:
            return
        for line in process.stdout:
            if self._unloading or process is not self._process:
                return
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                logger.warning("Ungültige TTS-Worker-Ausgabe: %s", line.rstrip())
                continue
            kind = event.get("event")
            if kind == "ready":
                self._worker_status.update(event)
                self.metrics.update_worker(event)
                self._ready = True
                self._error = ""
                logger.info("Voice: model ready")
                logger.info("Voice: speaker ready")
                if event.get("warmup_ms", 0) > 0:
                    logger.info("Voice: warmed up")
                logger.info("Voice: ready")
                self._ready_event.set()
            elif kind == "fatal":
                self._error = str(event.get("error", "TTS konnte nicht geladen werden."))
                self._ready = False
                self._ready_event.set()
                logger.error("Voice: %s", self._error)
            elif kind == "progress":
                if int(event.get("request_id", 0)) == self._active_id:
                    self._publish({"type": "audio_progress"})
            elif kind == "audio":
                request_id = int(event["request_id"])
                if request_id != self._active_id:
                    continue
                if event.get("first"):
                    if self._pending_pause_ms:
                        sample_rate = int(event.get("sample_rate", 24_000))
                        samples = round(sample_rate * self._pending_pause_ms / 1000.0)
                        self.audio.enqueue(request_id, b"\x00\x00" * samples, sample_rate)
                        self._publish(
                            {
                                "type": "audio",
                                "request_id": request_id,
                                "pcm": base64.b64encode(b"\x00\x00" * samples).decode("ascii"),
                                "sample_rate": sample_rate,
                                "volume": self.config.audio_volume,
                            }
                        )
                        self._pending_pause_ms = 0
                    self.metrics.mark("first_audio_at")
                self.audio.enqueue(
                    request_id,
                    base64.b64decode(event["pcm"]),
                    int(event.get("sample_rate", 24_000)),
                )
                self._publish(
                    {
                        "type": "audio",
                        "request_id": request_id,
                        "pcm": event["pcm"],
                        "sample_rate": int(event.get("sample_rate", 24_000)),
                        "volume": self.config.audio_volume,
                    }
                )
            elif kind in {"chunk_end", "response_end", "status"}:
                values = event.get("metrics", event)
                current = kind == "status" or int(event.get("request_id", 0)) == self._active_id
                if isinstance(values, dict) and current:
                    self._worker_status.update(values)
                    self.metrics.update_worker(values)
                if (
                    kind == "chunk_end"
                    and not event.get("canceled")
                    and int(event.get("request_id", 0)) == self._active_id
                ):
                    self._pending_pause_ms = int(event.get("pause_after_ms", 0))
                    self._publish({"type": "audio_segment_end"})
                if kind == "response_end" and int(event.get("request_id", 0)) == self._active_id:
                    self.metrics.mark("synthesis_finished_at")
                    self.audio.finish(self._active_id)
                    self._active_id = None
                    self._pending_pause_ms = 0
                    self._publish({"type": "audio_end", "metrics": self.metrics.snapshot()})
                    if self.config.performance_debug:
                        logger.info(
                            "EVA VOICE PERFORMANCE %s",
                            json.dumps(self.metrics.snapshot(), sort_keys=True),
                        )
            elif kind == "error":
                if int(event.get("request_id", 0)) not in {0, self._active_id}:
                    continue
                self._error = str(event.get("error", "TTS-Fehler"))
                logger.error("Voice: %s", self._error)
                self._publish({"type": "audio_error", "error": self._error})
        if process is self._process and not self._unloading and process.poll() is not None:
            self._ready = False
            if not self._error:
                self._error = f"TTS-Worker wurde mit Code {process.returncode} beendet."
            self.stop()
            self._publish({"type": "audio_error", "error": self._error})
            self._ready_event.set()

    def _send(self, command: str, **values: Any) -> bool:
        process = self._process
        if process is None or process.poll() is not None or process.stdin is None:
            return False
        line = json.dumps({"command": command, **values}, ensure_ascii=False)
        try:
            with self._write_lock:
                process.stdin.write(line + "\n")
                process.stdin.flush()
            return True
        except OSError:
            logger.exception("TTS-Worker ist nicht erreichbar.")
            return False

    def _publish(self, event: dict) -> None:
        with self._listeners_lock:
            for listener in list(self._listeners):
                try:
                    listener.put_nowait(event)
                except queue.Full:
                    # A disconnected/slow client must not stall synthesis or grow memory.
                    self._listeners.remove(listener)
                    while not listener.empty():
                        try:
                            listener.get_nowait()
                        except queue.Empty:
                            break
                    listener.put_nowait(
                        {"type": "audio_error", "error": "Audio-Client ist zu langsam."}
                    )

    @contextmanager
    def subscribe_audio(self) -> Iterator[queue.Queue]:
        listener: queue.Queue = queue.Queue(maxsize=512)
        with self._listeners_lock:
            self._listeners.append(listener)
        try:
            yield listener
        finally:
            with self._listeners_lock:
                if listener in self._listeners:
                    self._listeners.remove(listener)

    def start_response(self, *, buffer_response: bool | None = None) -> int | None:
        """Bricht alte Audioausgabe ab und öffnet einen neuen Sprachauftrag."""
        if not self.ready:
            return None
        self.stop()
        with self._request_lock:
            self._request_id += 1
            self._active_id = self._request_id
            request_id = self._request_id
        self.chunker.reset()
        self._response_fragments.clear()
        self._buffer_response = (
            self.config.response_buffering if buffer_response is None else buffer_response
        )
        self._error = ""
        self.metrics.begin()
        self.audio.begin(request_id)
        return request_id

    def feed_text(self, fragment: str) -> list[str]:
        """Nimmt weiteren Antworttext auf und sendet fertige Abschnitte an XTTS."""
        request_id = self._active_id
        if request_id is None:
            return []
        if self._buffer_response:
            self._response_fragments.append(fragment)
            return []
        try:
            chunks = self.chunker.feed(fragment)
        except ValueError as exc:
            self._error = str(exc)
            logger.error("Voice: %s", self._error)
            self.stop()
            return []
        for chunk in chunks:
            self._send_chunk(request_id, chunk)
        return chunks

    def _send_chunk(self, request_id: int, chunk: str) -> None:
        self.metrics.mark("first_text_chunk_at")
        self._send(
            "synthesize",
            request_id=request_id,
            text=chunk,
            pause_after_ms=self.chunker.pause_after(chunk),
        )

    def finish_response(self) -> list[str]:
        """Schließt die Antwort ab und startet die Synthese verbleibender Abschnitte."""
        request_id = self._active_id
        if request_id is None:
            return []
        try:
            if self._buffer_response:
                chunks = self.chunker.complete_response("".join(self._response_fragments))
                self._response_fragments.clear()
                self.chunker.reset()
            else:
                chunks = self.chunker.flush()
        except ValueError as exc:
            self._error = str(exc)
            logger.error("Voice: %s", self._error)
            self.stop()
            return []
        for chunk in chunks:
            self._send_chunk(request_id, chunk)
        self._send("finish", request_id=request_id)
        return chunks

    def speak(self, text: str) -> bool:
        """Spricht einen bereits vollständigen Text als einzelnen Auftrag."""
        if not self.ready and not self.start(wait=True):
            return False
        if self.start_response(buffer_response=True) is None:
            return False
        self.feed_text(text)
        self.finish_response()
        return not bool(self._error)

    def stop(self) -> None:
        """Bricht nur den aktuell laufenden Sprachauftrag ab."""
        request_id = self._active_id
        self.chunker.reset()
        self._response_fragments.clear()
        self._pending_pause_ms = 0
        if request_id is not None:
            self._send("stop", request_id=request_id)
            self.audio.stop(request_id)
            self._active_id = None

    def wait(self, timeout: float | None = None) -> bool:
        """Wartet, bis die aktuelle Audioausgabe beendet ist."""
        return self.audio.wait(timeout)

    def status(self) -> dict[str, Any]:
        """Liefert Bereitschaft, Gerät, Fehler und Laufzeitmesswerte."""
        gpu = nvidia_memory_mb()
        qwen = self.config.engine == "qwen3"
        return {
            "enabled": self.enabled,
            "ready": self.ready,
            "model": self.config.qwen_model
            if qwen
            else ("xtts_v2" if self.enabled else self.config.engine),
            "engine": self.config.engine,
            "backend": self._worker_status.get(
                "backend", self.config.qwen_backend if qwen else "xtts"
            ),
            "streaming": self._worker_status.get("streaming", False),
            "response_buffering": self.config.response_buffering,
            "sentence_group_min_words": self.config.sentence_group_min_words,
            "sentence_group_min_sentences": self.config.sentence_group_min_sentences,
            "sentence_group_max_sentences": self.config.sentence_group_max_sentences,
            "precision": self._worker_status.get("precision"),
            "native_backend": self._worker_status.get("native_backend"),
            "cuda_graphs": self._worker_status.get("cuda_graphs", False),
            "speaker": "smith" if qwen else (self.config.speaker or None),
            "speaker_source": "qwen_reference"
            if qwen
            else ("builtin" if self.config.speaker else "reference"),
            "device": self.config.device,
            "gpu": self._worker_status.get("gpu") or gpu.get("gpu"),
            "error": self._error or None,
            "active": self._active_id is not None,
            "metrics": self.metrics.snapshot(),
            "postprocess_config": self._worker_status.get("postprocess_config"),
            "noise_reduction": self._worker_status.get("noise_reduction"),
            "generation": {
                key: self._worker_status.get(key)
                for key in (
                    "generation_defaults",
                    "generation_overrides",
                    "reference_sha256",
                    "reference_text_sha256",
                )
            }
            if qwen
            else None,
        }

    def unload(self) -> None:
        """Beendet den TTS-Unterprozess und gibt dessen Modell und GPU-Speicher frei."""
        self.stop()
        self._ready = False
        process = self._process
        if process is None:
            return
        self._unloading = True
        try:
            if process.poll() is None:
                self._send("shutdown")
            try:
                process.wait(timeout=6.0)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2.0)
            for reader in (self._reader, self._stderr_reader):
                if reader is not None:
                    reader.join(timeout=1.0)
            self._process = None
            self._reader = None
            self._stderr_reader = None
            self._ready_event.clear()
        finally:
            self._unloading = False

    def shutdown(self) -> None:
        """Beendet den Worker und die Audioausgabe vollständig."""
        try:
            self.unload()
        finally:
            self.audio.shutdown()
