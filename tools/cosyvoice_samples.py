"""Audition isolated CosyVoice 3 and its real text-input/audio-output streaming."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import sys
import threading
import time
import wave
from pathlib import Path

from voice.cosyvoice_engine import CosyVoiceEngine

SAMPLES = {
    "01-begruessung": "Da bist du ja. Was nehmen wir uns heute vor?",
    "02-fehleranalyse": "Ich habe den Fehler gefunden. Die Verbindung bricht beim Laden der Konfiguration ab.",
    "03-trockener-humor": "Das könnte funktionieren. Ein kleines Detail sollten wir vorher allerdings noch klären.",
    "04-pip": "Pip lebte in einem alten, dunklen Wald, wo die Bäume so dicht standen, dass man kaum Sonne sah. Die Luft roch nach Regen und alten Blättern.",
    "05-rechnen": "Die Temperatur liegt bei 20°C. Draußen sind es -5°C. 25 % Rabatt. 5+2=7. 8-3=5. 4 x 3=12. 12/4=3.",
}
STREAM_SENTENCES = [
    "Die Verbindung steht.",
    "Ich habe die Konfiguration geprüft und den Fehler gefunden.",
    "Beim Start fehlt eine wichtige Einstellung.",
    "Wir korrigieren sie gemeinsam und prüfen danach jeden Schritt.",
    "Die Temperatur liegt bei zwanzig Grad Celsius.",
    "Fünf plus zwei gleich sieben.",
    "Zum Schluss testen wir den nächsten Start und kontrollieren die Verbindung noch einmal.",
]


def main():
    # The CUDA provider is loaded dynamically by ONNX Runtime. Make this isolated
    # environment's cuDNN/CUDA libraries discoverable before importing Torch/ORT.
    if os.environ.get("EVA_COSY_RUNTIME_READY") != "1":
        site = (
            Path(sys.prefix)
            / f"lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages"
        )
        libraries = list(site.glob("nvidia/*/lib")) + [site / "cusparselt/lib", site / "torch/lib"]
        paths = [str(path) for path in libraries if path.is_dir()]
        environment = os.environ.copy()
        environment["LD_LIBRARY_PATH"] = ":".join(paths + [environment.get("LD_LIBRARY_PATH", "")])
        environment["EVA_COSY_RUNTIME_READY"] = "1"
        os.execve(
            sys.executable,
            [sys.executable, "-m", "tools.cosyvoice_samples", *sys.argv[1:]],
            environment,
        )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=Path("data/models/cosyvoice3"))
    parser.add_argument(
        "--reference", type=Path, default=Path("data/voices/atlas_smith_reference_long_clean.wav")
    )
    parser.add_argument(
        "--reference-text", type=Path, default=Path("data/voices/atlas_smith_reference_long.txt")
    )
    parser.add_argument("--output", type=Path, default=Path("data/benchmarks/cosyvoice3"))
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]

    def absolute(path):
        return path if path.is_absolute() else root / path

    output = absolute(args.output)
    output.mkdir(parents=True, exist_ok=True)
    engine = CosyVoiceEngine(
        repository=root / "vendor/cosyvoice",
        model_dir=absolute(args.model_dir),
        reference=absolute(args.reference),
        reference_text=absolute(args.reference_text),
    )
    loaded = engine.load()
    loaded["warmup_ms"] = engine.warmup()
    manifest = {
        "engine": loaded,
        "versions": {
            name: importlib.metadata.version(name)
            for name in ("torch", "torchaudio", "transformers", "onnxruntime-gpu")
        },
        "samples": {},
    }

    def render(name, text, expected, timeline=None):
        started = time.perf_counter()
        first = None
        chunks = []
        for pcm in engine.stream_pcm(text, threading.Event()):
            if first is None:
                first = time.perf_counter() - started
            chunks.append(pcm)
        audio = b"".join(chunks)
        with wave.open(str(output / (name + ".wav")), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(engine.sample_rate)
            wav.writeframes(audio)
        info = {
            "text": expected,
            "first_audio_seconds": first,
            "elapsed": time.perf_counter() - started,
            "duration": len(audio) / 2 / engine.sample_rate,
            "pcm_sha256": hashlib.sha256(audio).hexdigest(),
            "metrics": engine.last_metrics.copy(),
        }
        if timeline is not None:
            info["text_input_seconds"] = timeline
        manifest["samples"][name] = info
        (output / "samples.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
        )
        print(name, json.dumps(info, ensure_ascii=False), flush=True)

    selected = list(SAMPLES.items())[:1] if args.smoke else SAMPLES.items()
    for name, text in selected:
        render(name, text, text)
    if not args.smoke:
        combined = " ".join(STREAM_SENTENCES)
        render("06-durchgehend", combined, combined)
        timeline = []
        started = time.perf_counter()

        def text_stream():
            words = 0
            for sentence in STREAM_SENTENCES:
                words += len(sentence.split())
                deadline = started + words / 6
                while time.perf_counter() < deadline:
                    time.sleep(max(0, min(0.05, deadline - time.perf_counter())))
                timeline.append(time.perf_counter() - started)
                yield sentence

        render("07-textstream", text_stream(), combined, timeline)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
