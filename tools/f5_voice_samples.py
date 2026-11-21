"""Create comparable German F5-TTS samples without changing EVA's active engine."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import time
from pathlib import Path

from tools.cosyvoice_samples import SAMPLES, STREAM_SENTENCES
from voice.f5_engine import F5VoiceEngine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("data/benchmarks/f5-tts-german"))
    parser.add_argument("--steps", type=int, choices=(16, 32), default=32)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    import soundfile as sf

    root = Path(__file__).resolve().parents[1]
    output = args.output if args.output.is_absolute() else root / args.output
    output.mkdir(parents=True, exist_ok=True)
    engine = F5VoiceEngine(
        model_dir=root / "data/models/f5-tts-german",
        reference=root / "data/voices/f5-smith/reference.wav",
        reference_text=root / "data/voices/f5-smith/reference.txt",
        steps=args.steps,
    )
    loaded = engine.load()
    print("loaded", json.dumps(loaded, ensure_ascii=False), flush=True)
    started = time.perf_counter()
    engine.synthesize("Die Verbindung steht. Wir können anfangen.")
    loaded["warmup_seconds"] = time.perf_counter() - started
    manifest = {
        "engine": loaded,
        "versions": {
            name: importlib.metadata.version(name)
            for name in ("f5-tts", "torch", "torchaudio", "transformers", "vocos")
        },
        "samples": {},
    }
    selected = (
        list(SAMPLES.items())[:1]
        if args.smoke
        else [
            *SAMPLES.items(),
            ("06-durchgehend", " ".join(STREAM_SENTENCES)),
            ("08-wiederholung", SAMPLES["01-begruessung"]),
        ]
    )
    for name, text in selected:
        audio, rate = engine.synthesize(text)
        path = output / (name + ".wav")
        sf.write(path, audio, rate, subtype="PCM_16")
        info = {
            "text": text,
            "duration": audio.size / rate,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "metrics": engine.last_metrics.copy(),
        }
        manifest["samples"][name] = info
        temp = output / "samples.json.tmp"
        temp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        temp.replace(output / "samples.json")
        print(name, json.dumps(info, ensure_ascii=False), flush=True)
    if not args.smoke:
        same = (
            manifest["samples"]["01-begruessung"]["sha256"]
            == manifest["samples"]["08-wiederholung"]["sha256"]
        )
        print("repeated_greeting_identical", same, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
