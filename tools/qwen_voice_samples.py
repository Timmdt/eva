"""Create the Smith-inspired reference, or audition explicit alternative profiles."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import time
from pathlib import Path

from tools.voice_samples import SAMPLES
from voice.persona import SMITH_VOICE_DESCRIPTION

MODEL = "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"
REVISION = "5ecdb67327fd37bb2e042aab12ff7391903235d3"
TEXT = " ".join(text for _, text in SAMPLES)
PROFILES = {
    "smith": SMITH_VOICE_DESCRIPTION,
    "female": (
        "An adult woman speaking native standard German. A warm, clear, gently resonant "
        "midrange voice with a relaxed natural texture. She sounds like a familiar, attentive "
        "person talking to you, with a subtle smile and soft vocal onsets. Lively but restrained "
        "intonation, natural conversational rhythm, normal pace and short meaningful pauses. "
        "Friendly in the greeting, focused during the technical explanation, with subtle dry "
        "understatement in the last sentence. Clean close-microphone speech in a quiet dry room."
    ),
    "male": (
        "An adult man speaking native standard German. A warm, clear medium-low baritone, "
        "gently resonant, with clear consonants and a relaxed natural texture. Calm, dependable "
        "and quietly confident, attentive and intelligent, speaking to an equal. A subtle smile "
        "and soft vocal onsets make him sound approachable. Natural changes of pitch, stress "
        "and rhythm at a normal conversational pace, with short meaningful pauses. Friendly "
        "in the greeting, focused during the technical explanation, with subtle dry understatement "
        "in the last sentence. Clean close-microphone speech in a quiet dry room."
    ),
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument(
        "--profile", choices=("smith", "female", "male", "compare"), default="smith"
    )
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.threads < 1:
        parser.error("--threads must be positive")

    import numpy as np
    import soundfile as sf
    import torch
    from huggingface_hub import snapshot_download
    from qwen_tts import Qwen3TTSModel

    torch.set_num_threads(args.threads)
    torch.set_num_interop_threads(1)
    if args.device == "cuda":
        if not torch.cuda.is_available():
            raise RuntimeError("CUDA ist nicht verfügbar; --device cpu verwenden.")
        free, _ = torch.cuda.mem_get_info()
        if free < 6 * 1024**3:
            raise RuntimeError("Für diesen CUDA-Test sind mindestens 6 GiB freies VRAM nötig.")
    # RTX 2070 has no native BF16/FlashAttention 2 support. CPU uses full FP32.
    dtype = torch.float32 if args.device == "cpu" else torch.float16
    directory = snapshot_download(MODEL, revision=REVISION, local_files_only=args.offline)
    print(f"Loading {MODEL} ({REVISION}) on {args.device}, {dtype}", flush=True)
    started = time.perf_counter()
    model = Qwen3TTSModel.from_pretrained(
        directory,
        device_map=args.device,
        dtype=dtype,
        attn_implementation="sdpa",
    )
    load_seconds = time.perf_counter() - started
    if "german" not in {str(value).lower() for value in model.get_supported_languages()}:
        raise RuntimeError("Das geladene Modell unterstützt Deutsch nicht.")

    root = Path(__file__).resolve().parents[1]
    selected = ("female", "male") if args.profile == "compare" else (args.profile,)
    destination = args.output_dir or Path("data/tts") / (
        "qwen3-comparison" if args.profile == "compare" else args.profile
    )
    output = destination if destination.is_absolute() else root / destination
    output.mkdir(parents=True, exist_ok=True)
    manifest = {
        "model": MODEL,
        "revision": REVISION,
        "device": args.device,
        "dtype": str(dtype),
        "attention": "sdpa",
        "threads": args.threads,
        "seed": args.seed,
        "language": "German",
        "text": TEXT,
        "load_seconds": round(load_seconds, 2),
        "generation_defaults": model.generate_defaults,
        "generation_overrides": {"non_streaming_mode": True, "max_new_tokens": 768},
        "versions": {
            name: importlib.metadata.version(name)
            for name in ("qwen-tts", "torch", "transformers", "accelerate")
        },
        "samples": [],
    }
    clips = []
    sample_rate = None
    for variant in selected:
        instruction = PROFILES[variant]
        torch.manual_seed(args.seed)
        if args.device == "cuda":
            torch.cuda.manual_seed_all(args.seed)
        started = time.perf_counter()
        print(f"Generating {variant} voice", flush=True)
        with torch.inference_mode():
            wavs, rate = model.generate_voice_design(
                text=TEXT,
                language="German",
                instruct=instruction,
                non_streaming_mode=True,
                max_new_tokens=768,
            )
        elapsed = time.perf_counter() - started
        samples = np.asarray(wavs[0], dtype=np.float32).reshape(-1)
        if samples.size == 0 or not np.isfinite(samples).all():
            raise RuntimeError(f"Ungültiges Audio: {variant}")
        rms = float(np.sqrt(np.mean(samples**2)))
        if rms < 1e-5:
            raise RuntimeError(f"Stumme Ausgabe: {variant}")
        if sample_rate is not None and rate != sample_rate:
            raise RuntimeError("Die Ausgaben haben unterschiedliche Abtastraten.")
        sample_rate = rate
        peak = float(np.max(np.abs(samples)))
        # Gain only, if necessary to avoid PCM clipping; no pitch, rate or timbre processing.
        gain = min(1.0, 0.95 / peak)
        samples = samples * gain
        path = output / f"{variant}.wav"
        sf.write(path, samples, rate, subtype="PCM_16")
        duration = samples.size / rate
        manifest["samples"].append(
            {
                "variant": variant,
                "instruction": instruction,
                "file": str(path),
                "seconds": round(duration, 3),
                "synthesis_seconds": round(elapsed, 2),
                "real_time_factor": round(elapsed / duration, 3),
                "sample_rate": rate,
                "peak_before_gain": peak,
                "gain": gain,
                "rms_dbfs": round(20 * np.log10(rms * gain), 2),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        )
        clips.append(samples)
        (output / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False, default=str) + "\n",
            encoding="utf-8",
        )
        print(f"{path}: {duration:.2f} s audio, {elapsed:.1f} s synthesis", flush=True)
    if len(clips) == 2:
        silence = np.zeros(round(sample_rate * 0.8), dtype=np.float32)
        comparison = np.concatenate((clips[0], silence, clips[1]))
        sf.write(output / "vergleich.wav", comparison, sample_rate, subtype="PCM_16")
        print(f"Comparison: {output / 'vergleich.wav'} (female, then male)", flush=True)
    if args.profile == "smith":
        import shutil

        reference = root / "data/voices/smith-reference.wav"
        reference.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(output / "smith.wav", reference)
        reference.with_suffix(".txt").write_text(TEXT + "\n", encoding="utf-8")
        print(f"Stable voice reference saved: {reference}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
