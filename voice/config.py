from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, minimum: int = 0) -> int:
    try:
        return max(minimum, int(os.getenv(name, str(default))))
    except ValueError:
        return default


def _env_float(name: str, default: float, minimum: float = 0.0) -> float:
    try:
        return max(minimum, float(os.getenv(name, str(default))))
    except ValueError:
        return default


def _references() -> tuple[Path, ...]:
    raw = (
        os.getenv("EVA_VOICE_REFERENCES", "").strip()
        or os.getenv("EVA_VOICE_REFERENCE", "").strip()
        or os.getenv("EVA_TTS_REFERENCE_AUDIO", "").strip()
    )
    if not raw:
        return ()
    return tuple(Path(item.strip()).expanduser() for item in raw.split(",") if item.strip())


@dataclass(frozen=True)
class VoiceConfig:
    enabled: bool = False
    engine: str = "xtts_v2"
    language: str = "de"
    references: tuple[Path, ...] = ()
    speaker: str = ""
    python: Path = Path(".venv-xtts/bin/python")
    qwen_python: Path = Path(".venv-qwen-tts/bin/python")
    qwen_fast_python: Path = Path(".venv-qwen-fast/bin/python")
    qwen_ggml_python: Path = Path(".venv-qwen-ggml/bin/python")
    qwen_ggml_model_dir: Path = Path("data/models/qwen-gguf")
    qwen_ggml_reference_cache: Path = Path("voice/cache/qwen-ggml")
    qwen_ggml_variant: str = "q8"
    qwen_backend: str = "standard"
    qwen_stream_chunk_size: int = 8
    qwen_audio_mode: str = "complete"
    qwen_codec_device: str = "cuda"
    qwen_model: str = "Qwen/Qwen3-TTS-12Hz-1.7B-Base"
    qwen_revision: str = "fd4b254389122332181a7c3db7f27e918eec64e3"
    qwen_reference: Path = Path("data/voices/smith-reference.wav")
    qwen_reference_text: Path = Path("data/voices/smith-reference.txt")
    qwen_threads: int = 4
    qwen_denoise: bool = False
    model: str = "tts_models/multilingual/multi-dataset/xtts_v2"
    device: str = "cuda"
    low_vram_mode: bool = True
    streaming: bool = False
    cache_speaker: bool = True
    cache_dir: Path = Path("voice/cache")
    worker_timeout: float = 900.0
    stream_chunk_size: int = 20
    temperature: float = 0.62
    repetition_penalty: float = 5.0
    top_k: int = 40
    top_p: float = 0.78
    speed: float = 1.0
    seed: int = 42
    trim_trailing_artifacts: bool = False
    sentence_pause_ms: int = 100
    gpt_cond_len: int = 12
    gpt_cond_chunk_len: int = 4
    audio_device: str = ""
    audio_volume: float = 1.0
    audio_player: str = "aplay"
    output_file: Path | None = None
    read_code: bool = False
    read_urls: bool = False
    pronunciation_rules: Path = Path("voice/pronunciation_rules.json")
    first_chunk_min_words: int = 5
    first_chunk_target_words: int = 8
    chunk_min_words: int = 10
    chunk_target_words: int = 18
    chunk_max_words: int = 30
    max_chunk_wait_ms: int = 350
    sentence_chunks_only: bool = True
    sentence_group_min_words: int = 0
    sentence_group_min_sentences: int = 1
    sentence_group_max_sentences: int = 0
    sentence_lookahead: bool = False
    adaptive_batching: bool = False
    response_buffering: bool = True
    response_chunk_max_words: int = 55
    response_chunk_max_chars: int = 240
    performance_debug: bool = False

    @classmethod
    def from_env(cls) -> VoiceConfig:
        """Liest alle aktiven Voice-Werte aus den Umgebungsvariablen."""
        output = os.getenv("EVA_TTS_OUTPUT_FILE", "").strip()
        return cls(
            enabled=_env_bool("EVA_TTS_ENABLED", False),
            engine=os.getenv("EVA_TTS_ENGINE", "xtts_v2").strip().lower(),
            language=(
                os.getenv("EVA_VOICE_LANGUAGE", "").strip()
                or os.getenv("EVA_TTS_LANGUAGE", "de").strip()
                or "de"
            ),
            references=_references(),
            speaker=os.getenv("EVA_TTS_SPEAKER", "").strip(),
            python=Path(os.getenv("EVA_TTS_XTTS_PYTHON", ".venv-xtts/bin/python")),
            qwen_python=Path(os.getenv("EVA_TTS_QWEN_PYTHON", ".venv-qwen-tts/bin/python")),
            qwen_fast_python=Path(
                os.getenv("EVA_TTS_QWEN_FAST_PYTHON", ".venv-qwen-fast/bin/python")
            ),
            qwen_ggml_python=Path(
                os.getenv("EVA_TTS_QWEN_GGML_PYTHON", ".venv-qwen-ggml/bin/python")
            ),
            qwen_ggml_model_dir=Path(
                os.getenv("EVA_TTS_QWEN_GGML_MODEL_DIR", "data/models/qwen-gguf")
            ),
            qwen_ggml_reference_cache=Path(
                os.getenv("EVA_TTS_QWEN_GGML_REFERENCE_CACHE", "voice/cache/qwen-ggml")
            ),
            qwen_ggml_variant=os.getenv("EVA_TTS_QWEN_GGML_VARIANT", "q8").strip().lower(),
            qwen_backend=os.getenv("EVA_TTS_QWEN_BACKEND", "standard").strip().lower(),
            qwen_stream_chunk_size=_env_int("EVA_TTS_QWEN_STREAM_CHUNK_SIZE", 8, 2),
            qwen_audio_mode=os.getenv("EVA_TTS_QWEN_AUDIO_MODE", "complete").strip().lower(),
            qwen_codec_device=os.getenv("EVA_TTS_QWEN_CODEC_DEVICE", "cuda").strip().lower(),
            qwen_model=os.getenv("EVA_TTS_QWEN_MODEL", "Qwen/Qwen3-TTS-12Hz-1.7B-Base"),
            qwen_revision=os.getenv(
                "EVA_TTS_QWEN_REVISION", "fd4b254389122332181a7c3db7f27e918eec64e3"
            ),
            qwen_reference=Path(
                os.getenv("EVA_TTS_QWEN_REFERENCE", "data/voices/smith-reference.wav")
            ),
            qwen_reference_text=Path(
                os.getenv("EVA_TTS_QWEN_REFERENCE_TEXT", "data/voices/smith-reference.txt")
            ),
            qwen_threads=_env_int("EVA_TTS_QWEN_THREADS", 4, 1),
            qwen_denoise=_env_bool("EVA_TTS_QWEN_DENOISE", False),
            model=(
                os.getenv(
                    "EVA_TTS_XTTS_MODEL",
                    "tts_models/multilingual/multi-dataset/xtts_v2",
                ).strip()
                or "tts_models/multilingual/multi-dataset/xtts_v2"
            ),
            device=(os.getenv("EVA_TTS_DEVICE", "cuda").strip() or "cuda"),
            low_vram_mode=_env_bool("EVA_TTS_LOW_VRAM_MODE", True),
            streaming=_env_bool("EVA_TTS_STREAMING", False),
            cache_speaker=_env_bool("EVA_TTS_CACHE_SPEAKER", True),
            cache_dir=Path(os.getenv("EVA_TTS_CACHE_DIR", "voice/cache")),
            worker_timeout=_env_float("EVA_TTS_XTTS_TIMEOUT", 900.0, 30.0),
            stream_chunk_size=_env_int("EVA_TTS_STREAM_CHUNK_SIZE", 20, 4),
            temperature=_env_float("EVA_TTS_TEMPERATURE", 0.62, 0.01),
            repetition_penalty=_env_float("EVA_TTS_REPETITION_PENALTY", 5.0, 1.0),
            top_k=_env_int("EVA_TTS_TOP_K", 40, 1),
            top_p=_env_float("EVA_TTS_TOP_P", 0.78, 0.01),
            trim_trailing_artifacts=_env_bool("EVA_TTS_TRIM_TRAILING_ARTIFACTS", False),
            speed=_env_float("EVA_TTS_SPEED", 1.0, 0.5),
            seed=_env_int("EVA_TTS_SEED", 42, 0),
            sentence_pause_ms=_env_int("EVA_TTS_SENTENCE_PAUSE_MS", 100, 0),
            gpt_cond_len=_env_int("EVA_TTS_GPT_COND_LEN", 12, 2),
            gpt_cond_chunk_len=_env_int("EVA_TTS_GPT_COND_CHUNK_LEN", 4, 2),
            audio_device=os.getenv("EVA_AUDIO_DEVICE", "").strip(),
            audio_volume=_env_float("EVA_AUDIO_VOLUME", 1.0, 0.0),
            audio_player=os.getenv("EVA_TTS_AUDIO_PLAYER", "aplay").strip() or "aplay",
            output_file=Path(output).expanduser() if output else None,
            read_code=_env_bool("EVA_TTS_READ_CODE", False),
            read_urls=_env_bool("EVA_TTS_READ_URLS", False),
            pronunciation_rules=Path(
                os.getenv("EVA_TTS_PRONUNCIATION_RULES", "voice/pronunciation_rules.json")
            ),
            first_chunk_min_words=_env_int("EVA_TTS_FIRST_CHUNK_MIN_WORDS", 5, 1),
            first_chunk_target_words=_env_int("EVA_TTS_FIRST_CHUNK_TARGET_WORDS", 8, 1),
            chunk_min_words=_env_int("EVA_TTS_CHUNK_MIN_WORDS", 10, 1),
            chunk_target_words=_env_int("EVA_TTS_CHUNK_TARGET_WORDS", 18, 1),
            chunk_max_words=_env_int("EVA_TTS_CHUNK_MAX_WORDS", 30, 2),
            max_chunk_wait_ms=_env_int("EVA_TTS_MAX_CHUNK_WAIT_MS", 350, 50),
            sentence_chunks_only=_env_bool("EVA_TTS_SENTENCE_CHUNKS_ONLY", True),
            sentence_group_min_words=_env_int("EVA_TTS_SENTENCE_GROUP_MIN_WORDS", 0, 0),
            sentence_group_min_sentences=_env_int("EVA_TTS_SENTENCE_GROUP_MIN_SENTENCES", 1, 1),
            sentence_group_max_sentences=_env_int("EVA_TTS_SENTENCE_GROUP_MAX_SENTENCES", 0, 0),
            sentence_lookahead=_env_bool("EVA_TTS_SENTENCE_LOOKAHEAD", False),
            adaptive_batching=_env_bool("EVA_TTS_ADAPTIVE_BATCHING", False),
            response_buffering=_env_bool("EVA_TTS_RESPONSE_BUFFERING", True),
            response_chunk_max_words=_env_int("EVA_TTS_RESPONSE_CHUNK_MAX_WORDS", 55, 15),
            response_chunk_max_chars=_env_int("EVA_TTS_RESPONSE_CHUNK_MAX_CHARS", 240, 80),
            performance_debug=_env_bool(
                "EVA_PERFORMANCE_DEBUG",
                _env_bool("EVA_PERFORMANCE_LOGGING", False),
            ),
        )

    def resolved(self, project_root: Path) -> VoiceConfig:
        """Löst relative Voice-Pfade gegen das Projektverzeichnis auf."""

        def local(path: Path) -> Path:
            return path if path.is_absolute() else project_root / path

        return VoiceConfig(
            **{
                **self.__dict__,
                "references": tuple(local(path) for path in self.references),
                "python": local(self.python),
                "qwen_python": local(self.qwen_python),
                "qwen_fast_python": local(self.qwen_fast_python),
                "qwen_ggml_python": local(self.qwen_ggml_python),
                "qwen_ggml_model_dir": local(self.qwen_ggml_model_dir),
                "qwen_ggml_reference_cache": local(self.qwen_ggml_reference_cache),
                "qwen_reference": local(self.qwen_reference),
                "qwen_reference_text": local(self.qwen_reference_text),
                "cache_dir": local(self.cache_dir),
                "pronunciation_rules": local(self.pronunciation_rules),
                "output_file": local(self.output_file) if self.output_file else None,
            }
        )
