"""Prepare identical texts from F5, current live Qwen and the existing CosyVoice trial."""

from __future__ import annotations

import array
import base64
import hashlib
import json
import math
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

from core.env_loader import load_env_file

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data/benchmarks/voice-comparison"
SAMPLES = {
    "01-begruessung": "Begrüßung",
    "02-fehleranalyse": "Fehleranalyse",
    "03-trockener-humor": "Trockener Humor",
    "04-pip": "Pip im Wald",
    "05-rechnen": "Rechnen und Temperaturen",
    "06-durchgehend": "Längere Antwort",
}
MODELS = [
    {"id": "f5", "name": "F5-TTS German", "description": "Deutsches Testmodell"},
    {"id": "qwen", "name": "Qwen3-TTS", "description": "Deine bisherige Smith-Stimme"},
    {"id": "cosy", "name": "CosyVoice 3", "description": "Die zuvor getestete Alternative"},
]


def capture_qwen(base, token, text, destination):
    deadline = time.monotonic() + 180
    while True:
        request = urllib.request.Request(
            base + "/api/tts",
            data=json.dumps({"message": text}).encode(),
            headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        )
        try:
            response = urllib.request.urlopen(request, timeout=180)
            break
        except urllib.error.HTTPError as error:
            if error.code != 409 or time.monotonic() >= deadline:
                raise RuntimeError(f"Qwen-Aufnahme nicht möglich: HTTP {error.code}") from None
            time.sleep(0.5)
    frames, rate, level = [], None, 1.0
    ended = completed = False
    started = time.perf_counter()
    with response:
        for raw in response:
            event = json.loads(raw)
            kind = event.get("type")
            if kind in {"error", "audio_error"}:
                raise RuntimeError(event.get("error", "Qwen-Ausgabe fehlgeschlagen."))
            if kind == "audio":
                current_rate = int(event["sample_rate"])
                if rate is not None and rate != current_rate:
                    raise RuntimeError("Die Abtastrate hat sich während der Ausgabe geändert.")
                rate, level = current_rate, float(event.get("volume", 1))
                frames.append(base64.b64decode(event["pcm"], validate=True))
            ended |= kind == "audio_end"
            completed |= kind == "done"
    if not ended or not completed or not frames:
        raise RuntimeError("Die Qwen-Aufnahme ist unvollständig.")
    with wave.open(str(destination), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(b"".join(frames))
    return {"volume": level, "capture_seconds": time.perf_counter() - started}


def audio_info(path, level):
    with wave.open(str(path)) as audio:
        if audio.getsampwidth() != 2 or audio.getnchannels() != 1:
            raise ValueError(f"PCM16 mono erforderlich: {path.name}")
        rate, count = audio.getframerate(), audio.getnframes()
        pcm = array.array("h", audio.readframes(count))
        if sys.byteorder != "little":
            pcm.byteswap()
    rms = math.sqrt(sum(float(value) ** 2 for value in pcm) / len(pcm)) / 32768
    if rms < 1e-5:
        raise ValueError(f"Stumme Hörprobe: {path.name}")
    return {
        "duration": count / rate,
        "rms": rms,
        "gain_original": min(1.0, max(0.0, level)),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def main():
    load_env_file(ROOT / ".env")
    if os.environ.get("EVA_TTS_QWEN_BACKEND") != "faster":
        raise RuntimeError("Der archivierte Originalvergleich benötigt Backend=faster. Der aktive Q8-Test darf nicht als FP16-Original gespeichert werden.")
    base = (
        "http://"
        + os.environ["EVA_COMPANION_HOST"]
        + ":"
        + os.environ.get("EVA_COMPANION_PORT", "8766")
    )
    token = os.environ["EVA_WEB_TOKEN"]
    f5 = ROOT / "data/benchmarks/f5-tts-german"
    cosy = ROOT / "data/benchmarks/cosyvoice3"
    manifests = {
        name: json.loads((folder / "samples.json").read_text())
        for name, folder in (("f5", f5), ("cosy", cosy))
    }
    for model in MODELS:
        (OUTPUT / model["id"]).mkdir(parents=True, exist_ok=True)
    catalogue = {
        "models": MODELS,
        "reference_note": "Alle drei Modelle nutzen deine Smith-Aufnahme. Für F5 wurde ein Ausschnitt von 10,3 Sekunden verwendet.",
        "samples": [],
    }
    for name, label in SAMPLES.items():
        text = manifests["f5"]["samples"][name]["text"]
        if text != manifests["cosy"]["samples"][name]["text"]:
            raise ValueError(f"Unterschiedliche Testtexte: {name}")
        for model, folder in (("f5", f5), ("cosy", cosy)):
            shutil.copy2(folder / (name + ".wav"), OUTPUT / model / (name + ".wav"))
        capture = capture_qwen(base, token, text, OUTPUT / "qwen" / (name + ".wav"))
        variants = {
            model["id"]: audio_info(
                OUTPUT / model["id"] / (name + ".wav"),
                capture["volume"] if model["id"] == "qwen" else 1.0,
            )
            for model in MODELS
        }
        target = min(value["rms"] * value["gain_original"] for value in variants.values())
        for model, info in variants.items():
            info["gain_matched"] = min(info["gain_original"], target / info["rms"])
            info["url"] = f"/api/voice-comparison/{model}/{name}"
        catalogue["samples"].append(
            {"id": name, "label": label, "text": text, "variants": variants}
        )
        print(name, "F5 / Qwen / Cosy bereit", flush=True)
    temp = OUTPUT / "catalogue.json.tmp"
    temp.write_text(json.dumps(catalogue, ensure_ascii=False, indent=2) + "\n")
    temp.replace(OUTPUT / "catalogue.json")
    print("Vergleich mit sechs identischen Texten gespeichert.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
