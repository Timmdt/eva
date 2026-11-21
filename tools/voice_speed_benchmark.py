"""Measure warm streaming performance on the same text as the accepted CPU test."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import replace
from pathlib import Path

from core.env_loader import load_env_file
from voice.config import VoiceConfig
from voice.prepare_voice import inspect_wav
from voice.voice_service import VoiceService


def main():
    root = Path(__file__).resolve().parents[1]
    load_env_file(root / ".env")
    output = root / "data/benchmarks/smith-fast"
    output.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=output / "worker.log", level=logging.INFO)
    original = json.loads((root / "data/tts/atlas-smith-20s/manifest.json").read_text())
    config = replace(
        VoiceConfig.from_env(),
        enabled=True,
        device="cuda",
        qwen_backend="faster",
        qwen_denoise=True,
        response_buffering=True,
        response_chunk_max_chars=800,
        response_chunk_max_words=100,
        output_file=output / "hoerprobe.wav",
    )
    service = VoiceService(config, project_root=root)
    started = time.perf_counter()
    try:
        if not service.start(wait=True):
            raise RuntimeError(service.status()["error"])
        startup = time.perf_counter() - started
        print(f"GPU model ready in {startup:.2f}s", flush=True)
        with service.subscribe_audio() as events:
            started = time.perf_counter()
            if not service.speak(original["text"]) or not service.wait(900):
                raise RuntimeError(service.status()["error"] or "TTS timed out")
            elapsed = time.perf_counter() - started
            if service.status()["error"]:
                raise RuntimeError(service.status()["error"])
            count = 0
            while not events.empty():
                count += events.get()["type"] == "audio"
        state = service.status()
        record = {
            "startup_seconds": startup,
            "elapsed_seconds": elapsed,
            "audio": inspect_wav(config.output_file),
            "audio_events": count,
            "status": state,
            "text": original["text"],
            "cpu_baseline_seconds": original["metrics"]["voice_total_ms"] / 1000,
            "speedup": (original["metrics"]["voice_total_ms"] / 1000) / elapsed,
        }
        (output / "benchmark.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n"
        )
        print(json.dumps(record, ensure_ascii=False), flush=True)
    finally:
        service.shutdown()


if __name__ == "__main__":
    main()
