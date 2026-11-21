"""Generate one native Qwen precision variant without changing EVA's active voice."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

from tools.cosyvoice_samples import SAMPLES, STREAM_SENTENCES
from voice.ggml_qwen_engine import GGMLQwenEngine


def main():
    root = Path(__file__).resolve().parents[1]
    if os.environ.get("EVA_GGML_RUNTIME_READY") != "1":
        site = root / ".venv-qwen-fast/lib/python3.12/site-packages"
        paths = [str(path) for path in site.glob("nvidia/*/lib")] + [str(site / "torch/lib")]
        environment = os.environ.copy()
        environment.update(
            {
                "GGML_BACKEND": "CUDA0",
                "LD_LIBRARY_PATH": ":".join(paths),
                "EVA_GGML_RUNTIME_READY": "1",
            }
        )
        os.execve(
            sys.executable,
            [sys.executable, "-m", "tools.qwen_quantized_samples", *sys.argv[1:]],
            environment,
        )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=("bf16", "q8", "q4"), required=True)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    import soundfile as sf

    output = root / "data/benchmarks/qwen-quantized" / args.variant
    output.mkdir(parents=True, exist_ok=True)
    engine = GGMLQwenEngine(
        model_dir=root / "data/models/qwen-gguf",
        reference=root / "data/voices/atlas_smith_reference_long_clean.wav",
        transcript=root / "data/voices/atlas_smith_reference_long.txt",
        cache_dir=root / "data/benchmarks/qwen-quantized/reference",
        variant=args.variant,
    )
    try:
        loaded = engine.load()
        print("loaded", json.dumps(loaded, ensure_ascii=False), flush=True)
        started = time.perf_counter()
        engine.synthesize("Die Verbindung steht. Wir können anfangen.")
        loaded["warmup_seconds"] = time.perf_counter() - started
        manifest = {"engine": loaded, "samples": {}}
        selected = (
            list(SAMPLES.items())[:1]
            if args.smoke
            else [*SAMPLES.items(), ("06-durchgehend", " ".join(STREAM_SENTENCES))]
        )
        for name, text in selected:
            audio, rate = engine.synthesize(text)
            file = output / (name + ".wav")
            sf.write(output / (name + "-raw.wav"), engine.raw_audio, rate, subtype="FLOAT")
            pcm = (audio * 32767).astype("<i2")
            import wave

            with wave.open(str(file), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(rate)
                wav.writeframes(pcm.tobytes())
            info = {
                "text": text,
                "duration": len(audio) / rate,
                "sha256": hashlib.sha256(file.read_bytes()).hexdigest(),
                "metrics": engine.last_metrics.copy(),
            }
            manifest["samples"][name] = info
            temp = output / "samples.json.tmp"
            temp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
            temp.replace(output / "samples.json")
            print(args.variant, name, json.dumps(info, ensure_ascii=False), flush=True)
    finally:
        engine.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
