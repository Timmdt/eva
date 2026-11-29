"""Assemble the original Qwen, native BF16, Q8 and Q4 listening comparison."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from tools.voice_comparison_samples import SAMPLES, audio_info

ROOT = Path(__file__).resolve().parents[1]
MODELS = [
    {"id": "original", "name": "Qwen · Original", "description": "Deine bisherige Stimme · FP16"},
    {"id": "bf16", "name": "C++ · BF16", "description": "Kontrolle ohne Integer-Quantisierung"},
    {"id": "q8", "name": "Qwen · Q8", "description": "Komprimiert mit Q8_0"},
    {"id": "q4", "name": "Qwen · Q4", "description": "Stärker komprimiert mit Q4_K_M"},
]


def main():
    source = ROOT / "data/benchmarks/qwen-quantized"
    output = source / "comparison"
    manifests = {
        model["id"]: json.loads((source / model["id"] / "samples.json").read_text())
        for model in MODELS
    }
    for model in MODELS:
        (output / model["id"]).mkdir(parents=True, exist_ok=True)
    catalogue = {
        "models": MODELS,
        "reference_note": "Alle Varianten nutzen dieselbe vollständige Smith-Aufnahme. Die drei C++-Varianten teilen zusätzlich dieselben vorbereiteten Referenzdaten und denselben BF16-Audiodecoder. Die C++-Zeiten wurden nach dem Aufwärmen ohne geladenes Textmodell gemessen; beim Original ist der lokale API-Transport enthalten.",
        "samples": [],
    }
    for name, label in SAMPLES.items():
        text = manifests["original"]["samples"][name]["text"]
        variants = {}
        for model in MODELS:
            identifier = model["id"]
            data = manifests[identifier]["samples"][name]
            if data["text"] != text:
                raise ValueError(f"Die Vergleichstexte unterscheiden sich: {name}")
            destination = output / identifier / (name + ".wav")
            shutil.copy2(source / identifier / (name + ".wav"), destination)
            level = data["metrics"].get("volume", 1.0)
            info = audio_info(destination, level)
            info["url"] = f"/api/qwen-quantization/{identifier}/{name}"
            info["generation_seconds"] = data["metrics"].get(
                "capture_seconds", data["metrics"].get("synthesis_seconds")
            )
            variants[identifier] = info
        target = min(info["rms"] * info["gain_original"] for info in variants.values())
        for info in variants.values():
            info["gain_matched"] = min(info["gain_original"], target / info["rms"])
        catalogue["samples"].append(
            {"id": name, "label": label, "text": text, "variants": variants}
        )
    temp = output / "catalogue.json.tmp"
    temp.write_text(json.dumps(catalogue, indent=2, ensure_ascii=False) + "\n")
    temp.replace(output / "catalogue.json")
    print("Quantisierungsvergleich: sechs Texte, vier Varianten.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
