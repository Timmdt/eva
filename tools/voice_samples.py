"""Render the three voice-profile audition lines through EVA's real audio pipeline."""

from __future__ import annotations

import argparse
import json
import re
import wave
from dataclasses import replace
from pathlib import Path

from core.env_loader import load_env_file
from voice.config import VoiceConfig
from voice.prepare_voice import inspect_wav
from voice.voice_service import VoiceService

SAMPLES = (
    ("01-begruessung", "Da bist du ja. Was nehmen wir uns heute vor?"),
    (
        "02-fehleranalyse",
        "Ich habe den Fehler gefunden. Die Verbindung bricht beim Laden der Konfiguration ab.",
    ),
    (
        "03-trockener-humor",
        "Das könnte funktionieren. Ein kleines Detail sollten wir vorher allerdings noch klären.",
    ),
)
MALE_SPEAKER = "Damjan Chapman"


def render_samples(config: VoiceConfig, output: Path, *, root: Path) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    # Preview also works with live TTS disabled, without changing .env or playing sound.
    config = replace(
        config,
        enabled=True,
        output_file=output / (SAMPLES[0][0] + ".wav"),
    )
    service = VoiceService(config, project_root=root)
    results = []
    try:
        if not service.start(wait=True):
            raise RuntimeError(service.status()["error"] or "TTS ist nicht verfügbar.")
        for name, text in SAMPLES:
            destination = output / (name + ".wav")
            destination.unlink(missing_ok=True)
            service.audio.output_file = destination
            if not service.speak(text) or not service.wait(config.worker_timeout):
                raise RuntimeError(f"Hörprobe nicht abgeschlossen: {name}")
            if service.status()["error"]:
                raise RuntimeError(service.status()["error"])
            info = inspect_wav(destination)
            with wave.open(str(destination), "rb") as source:
                if not any(source.readframes(source.getnframes())):
                    raise RuntimeError(f"Hörprobe enthält nur Stille: {name}")
            result = {
                "text": text,
                "chunks": service.chunker.complete_response(text),
                "audio": info,
                "metrics": service.metrics.snapshot(),
                "noise_reduction": service.status().get("noise_reduction"),
            }
            results.append(result)
            print(f"{destination}: {info['duration_seconds']} s", flush=True)
        manifest = {
            "engine": config.engine,
            "model": config.qwen_model if config.engine == "qwen3" else config.model,
            "device": config.device,
            "language": config.language,
            "speaker": service.status()["speaker"],
            "speaker_source": service.status()["speaker_source"],
            "references": [str(config.qwen_reference)]
            if config.engine == "qwen3"
            else ([] if config.speaker else [str(path) for path in config.references]),
            "seed": config.seed,
            "response_buffering": config.response_buffering,
            "sentence_pause_ms": config.sentence_pause_ms,
            "audio_volume": config.audio_volume,
            "samples": results,
        }
        if config.engine == "qwen3":
            manifest.update(
                {
                    "model_revision": config.qwen_revision,
                    "reference_text": str(config.qwen_reference_text),
                    "generation": service.status()["generation"],
                    "postprocess_config": service.status()["postprocess_config"],
                    "streaming": False,
                }
            )
        else:
            manifest.update(
                {
                    "speed": config.speed,
                    "streaming": config.streaming,
                    "temperature": config.temperature,
                    "top_k": config.top_k,
                    "top_p": config.top_p,
                    "repetition_penalty": config.repetition_penalty,
                    "trim_trailing_artifacts": config.trim_trailing_artifacts,
                }
            )
        (output / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    finally:
        service.shutdown()
    return manifest


def write_comparison(output: Path) -> Path:
    """Alternate unchanged female/male clips, with 750 ms silence between clips."""
    destination = output / "vergleich.wav"
    order = []
    with wave.open(str(destination), "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(24000)
        for name, text in SAMPLES:
            for variant in ("female", "male"):
                path = output / variant / (name + ".wav")
                with wave.open(str(path), "rb") as source:
                    if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (
                        1,
                        2,
                        24000,
                    ):
                        raise ValueError(f"Abweichendes Audioformat: {path}")
                    if order:
                        target.writeframes(b"\x00\x00" * 18000)
                    target.writeframes(source.readframes(source.getnframes()))
                order.append({"variant": variant, "text": text, "file": str(path)})
    (output / "comparison.json").write_text(
        json.dumps({"audio": str(destination), "order": order}, indent=2, ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--device", choices=("cpu", "cuda", "auto"))
    parser.add_argument("--speaker", help="Exact XTTS built-in speaker name; overrides reference.")
    parser.add_argument(
        "--compare",
        action="store_true",
        help="Compare configured female reference with a male preset (default: Damjan Chapman).",
    )
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    load_env_file(root / ".env")
    config = VoiceConfig.from_env().resolved(root)
    config = replace(config, device=args.device or config.device)
    if config.engine == "qwen3" and (args.compare or args.speaker):
        parser.error(
            "--compare/--speaker gehört zum früheren XTTS-Vergleich; Qwen nutzt die gespeicherte Stimme."
        )
    if args.compare:
        directory = Path("data/tts/voice-comparison")
    elif args.speaker or config.speaker:
        slug = re.sub(r"[^a-z0-9]+", "-", (args.speaker or config.speaker).lower()).strip("-")
        directory = Path("data/tts") / ("voice-" + slug)
    else:
        directory = Path("data/tts/voice-profile")
    output = args.output_dir or directory
    output = output if output.is_absolute() else root / output
    if args.compare:
        render_samples(replace(config, speaker=""), output / "female", root=root)
        render_samples(
            replace(config, speaker=args.speaker or MALE_SPEAKER, references=()),
            output / "male",
            root=root,
        )
        print(f"Vergleich (je Satz weiblich, dann männlich): {write_comparison(output)}")
    else:
        if args.speaker is not None:
            config = replace(config, speaker=args.speaker)
        render_samples(config, output, root=root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
