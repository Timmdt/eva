"""Compare partial Ollama GPU offload while the existing TTS worker stays resident."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

from core.env_loader import load_env_file
from desktop_agent.companion_protocol import model_messages
from desktop_agent.companion_server import NoRedirect

ROOT = Path(__file__).resolve().parents[1]
PROMPT = (
    "Erkläre auf Deutsch in sechs kurzen Sätzen, wie du einen Verbindungsfehler "
    "Schritt für Schritt untersuchst. Schreibe einen flüssigen Absatz ohne Überschrift."
)


class GpuMemory:
    def __enter__(self):
        self.values = []
        self.free_values = []
        self.process = subprocess.Popen(
            [
                "nvidia-smi",
                "--query-gpu=memory.used,memory.free",
                "--format=csv,noheader,nounits",
                "-lms",
                "200",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )

        def read():
            for line in self.process.stdout:
                try:
                    used, free = (int(value.strip()) for value in line.split(","))
                    self.values.append(used)
                    self.free_values.append(free)
                except ValueError:
                    pass

        self.thread = threading.Thread(target=read, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *_args):
        self.process.terminate()
        self.process.wait(timeout=5)
        self.thread.join(timeout=2)
        self.process.stdout.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--layers", type=int, nargs="+", default=[0, 12, 20, 24])
    parser.add_argument(
        "--output", type=Path, default=ROOT / "data/benchmarks/gpu-sharing/profiles.json"
    )
    args = parser.parse_args()
    load_env_file(ROOT / ".env")
    url = os.getenv("EVA_COMPANION_OLLAMA_URL", "http://127.0.0.1:11434")
    model = os.environ["EVA_COMPANION_CHAT_MODEL"]
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(path, payload=None):
        return opener.open(
            urllib.request.Request(
                url + "/api/" + path,
                data=json.dumps(payload).encode() if payload is not None else None,
                headers={"Content-Type": "application/json"},
            ),
            timeout=180,
        )

    results = []
    restore_layers = int(
        os.getenv("EVA_COMPANION_CHAT_NUM_GPU", os.getenv("EVA_COMPANION_NUM_GPU", "0"))
    )
    try:
        for layers in args.layers:
            if layers < 0:
                raise ValueError("Explicit nonnegative layer limits are required.")
            options = {
                "num_ctx": 2048,
                "num_gpu": layers,
                "num_predict": 160,
                "temperature": 0,
                "seed": 42,
            }
            with request(
                "generate",
                {
                    "model": model,
                    "prompt": "",
                    "stream": False,
                    "keep_alive": -1,
                    "options": options,
                },
            ) as response:
                warmup = json.load(response)
            if warmup.get("error"):
                raise RuntimeError(warmup["error"])
            with request("ps") as response:
                loaded = [m for m in json.load(response)["models"] if m["name"] == model]
            started = time.perf_counter()
            first = None
            text = ""
            final = None
            with (
                GpuMemory() as gpu,
                request(
                    "chat",
                    {
                        "model": model,
                        "stream": True,
                        "keep_alive": -1,
                        "options": options,
                        "messages": model_messages(
                            {"message": PROMPT, "history": [], "image": None, "mode": "chat"}
                        ),
                    },
                ) as response,
            ):
                for line in response:
                    event = json.loads(line)
                    if event.get("error"):
                        raise RuntimeError(event["error"])
                    delta = event.get("message", {}).get("content", "")
                    if delta:
                        first = first if first is not None else time.perf_counter() - started
                        text += delta
                    if event.get("done"):
                        final = event
            if final is None:
                raise RuntimeError("Ollama stream ended without final metrics.")
            duration = final.get("eval_duration", 0) / 1e9
            record = {
                "requested_gpu_layers": layers,
                "model": model,
                "ollama_memory": loaded,
                "first_text_seconds": first,
                "wall_seconds": time.perf_counter() - started,
                "eval_count": final.get("eval_count"),
                "eval_seconds": duration,
                "tokens_per_second": final.get("eval_count", 0) / duration if duration else 0,
                "peak_gpu_memory_mib": max(gpu.values, default=None),
                "minimum_free_gpu_memory_mib": min(gpu.free_values, default=None),
                "tts_resident": True,
                "text": text,
            }
            results.append(record)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n")
            print(
                json.dumps({k: v for k, v in record.items() if k not in {"text", "ollama_memory"}}),
                flush=True,
            )
    finally:
        # Restore the bridge's configured placement even if a measurement fails.
        with request(
            "generate",
            {
                "model": model,
                "prompt": "",
                "stream": False,
                "keep_alive": -1,
                "options": {"num_ctx": 2048, "num_gpu": restore_layers},
            },
        ) as response:
            response.read()


if __name__ == "__main__":
    main()
