from __future__ import annotations

import argparse
import base64
import contextlib
import json
import sys
import threading
import traceback
from pathlib import Path
from typing import Any

from .synthesis_queue import SynthesisQueue
from .xtts_engine import XTTSEngine


class Protocol:
    def __init__(self) -> None:
        self.stdout = sys.stdout
        self.lock = threading.Lock()

    def emit(self, event: str, **values: Any) -> None:
        payload = json.dumps({"event": event, **values}, ensure_ascii=False)
        with self.lock:
            self.stdout.write(payload + "\n")
            self.stdout.flush()


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", choices=("xtts_v2", "qwen3"), default="xtts_v2")
    parser.add_argument("--backend", choices=("standard", "faster", "ggml"), default="standard")
    parser.add_argument("--qwen-ggml-model-dir", type=Path, default=Path("data/models/qwen-gguf"))
    parser.add_argument(
        "--qwen-ggml-reference-cache", type=Path, default=Path("voice/cache/qwen-ggml")
    )
    parser.add_argument("--qwen-ggml-variant", choices=("q8", "q4"), default="q8")
    parser.add_argument("--qwen-chunk-size", type=int, default=8)
    parser.add_argument("--qwen-audio-mode", choices=("complete", "stream"), default="complete")
    parser.add_argument("--qwen-codec-device", choices=("cpu", "cuda"), default="cuda")
    parser.add_argument("--adaptive-batching", action="store_true")
    parser.add_argument("--batch-max-chars", type=int, default=240)
    parser.add_argument("--batch-max-words", type=int, default=55)
    parser.add_argument("--model", required=True)
    parser.add_argument("--revision", default="")
    parser.add_argument("--reference-text", type=Path)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--denoise", action="store_true")
    parser.add_argument("--language", default="de")
    parser.add_argument("--device", default="cuda")
    voice = parser.add_mutually_exclusive_group(required=True)
    voice.add_argument("--reference", action="append", type=Path)
    voice.add_argument("--speaker", default="")
    parser.add_argument("--cache-dir", type=Path, default=Path("voice/cache"))
    parser.add_argument("--cache-speaker", action="store_true")
    parser.add_argument("--low-vram", action="store_true")
    parser.add_argument("--stream-chunk-size", type=int, default=20)
    parser.add_argument("--no-streaming", action="store_true")
    parser.add_argument("--temperature", type=float, default=0.62)
    parser.add_argument("--repetition-penalty", type=float, default=5.0)
    parser.add_argument("--top-k", type=int, default=40)
    parser.add_argument("--top-p", type=float, default=0.78)
    parser.add_argument("--speed", type=float, default=1.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--trim-trailing-artifacts", action="store_true")
    parser.add_argument("--gpt-cond-len", type=int, default=12)
    parser.add_argument("--gpt-cond-chunk-len", type=int, default=4)
    return parser.parse_args()


def _create_engine(args):
    if args.engine == "qwen3":
        if not args.reference or len(args.reference) != 1 or args.reference_text is None:
            raise ValueError("Qwen-TTS benötigt eine Referenzaufnahme und ihr Transkript.")
        if getattr(args, "backend", "standard") == "ggml":
            from .ggml_qwen_engine import GGMLQwenEngine

            if args.device != "cuda" or getattr(args, "qwen_audio_mode", "complete") != "complete":
                raise ValueError(
                    "Der GGML-Qwen-Test verwendet CUDA und vollständige Audioabschnitte."
                )
            return GGMLQwenEngine(
                model_dir=args.qwen_ggml_model_dir,
                reference=args.reference[0],
                transcript=args.reference_text,
                cache_dir=args.qwen_ggml_reference_cache,
                variant=args.qwen_ggml_variant,
                seed=args.seed,
                language=args.language,
                denoise=getattr(args, "denoise", False),
                log_level="warning",
            )
        from .qwen_engine import QwenEngine

        engine_class = QwenEngine
        extra = {}
        if getattr(args, "backend", "standard") == "faster":
            from .fast_qwen_engine import FastQwenEngine

            engine_class = FastQwenEngine
            extra = {
                "chunk_size": args.qwen_chunk_size,
                "audio_mode": getattr(args, "qwen_audio_mode", "complete"),
                "codec_device": getattr(args, "qwen_codec_device", "cuda"),
            }

        return engine_class(
            model_name=args.model,
            revision=args.revision,
            reference=args.reference[0],
            reference_text=args.reference_text,
            language=args.language,
            device=args.device,
            seed=args.seed,
            threads=args.threads,
            denoise=getattr(args, "denoise", False),
            **extra,
        )
    return XTTSEngine(
        model_name=args.model,
        references=args.reference or [],
        speaker=args.speaker,
        language=args.language,
        device=args.device,
        cache_dir=args.cache_dir,
        cache_speaker=args.cache_speaker,
        low_vram_mode=args.low_vram,
        streaming=not args.no_streaming,
        stream_chunk_size=args.stream_chunk_size,
        temperature=args.temperature,
        repetition_penalty=args.repetition_penalty,
        top_k=args.top_k,
        top_p=args.top_p,
        trim_trailing_artifacts=args.trim_trailing_artifacts,
        speed=args.speed,
        seed=args.seed,
        gpt_cond_len=args.gpt_cond_len,
        gpt_cond_chunk_len=args.gpt_cond_chunk_len,
    )


def _synthesize_tasks(engine, protocol: Protocol, tasks: SynthesisQueue) -> None:
    while (work := tasks.get()) is not None:
        task, cancel = work
        request_id = int(task["request_id"])
        if task["kind"] == "finish":
            if not tasks.canceled(request_id):
                protocol.emit("response_end", request_id=request_id, metrics=engine.status())
            continue
        try:
            protocol.emit(
                "chunk_start",
                request_id=request_id,
                batched_chunks=task["batched_chunks"],
                text_chars=len(task["text"]),
            )
            first = True
            engine.on_progress = lambda: protocol.emit("progress", request_id=request_id)
            with contextlib.redirect_stdout(sys.stderr):
                for pcm in engine.stream_pcm(str(task["text"]), cancel):
                    if cancel.is_set():
                        break
                    protocol.emit(
                        "audio",
                        request_id=request_id,
                        sample_rate=engine.sample_rate,
                        first=first,
                        pcm=base64.b64encode(pcm).decode("ascii"),
                    )
                    first = False
            protocol.emit(
                "chunk_end",
                request_id=request_id,
                canceled=cancel.is_set(),
                pause_after_ms=task.get("pause_after_ms", 0),
                metrics={
                    **getattr(engine, "last_metrics", {}),
                    "batched_chunks": task["batched_chunks"],
                },
            )
        except Exception as exc:
            traceback.print_exc(file=sys.stderr)
            protocol.emit("error", request_id=request_id, error=str(exc))
        finally:
            tasks.complete(request_id, cancel)


def main() -> int:
    args = _arguments()
    protocol = Protocol()
    try:
        with contextlib.redirect_stdout(sys.stderr):
            engine = _create_engine(args)
            info = engine.load()
            info["warmup_ms"] = engine.warmup()
        protocol.emit("ready", **info, adaptive_batching=args.adaptive_batching)
    except Exception as exc:
        traceback.print_exc(file=sys.stderr)
        protocol.emit("fatal", error=str(exc))
        return 1

    tasks = SynthesisQueue(
        adaptive=args.adaptive_batching,
        max_chars=args.batch_max_chars,
        max_words=args.batch_max_words,
    )

    thread = threading.Thread(
        target=_synthesize_tasks, args=(engine, protocol, tasks), name="xtts-synthesis", daemon=True
    )
    thread.start()
    for line in sys.stdin:
        try:
            command = json.loads(line)
            action = command.get("command")
            request_id = int(command.get("request_id", 0))
            if action == "synthesize":
                tasks.put(
                    {
                        "kind": "synthesize",
                        "request_id": request_id,
                        "text": command["text"],
                        "pause_after_ms": command.get("pause_after_ms", 0),
                    }
                )
            elif action == "finish":
                tasks.put({"kind": "finish", "request_id": request_id})
            elif action == "stop":
                tasks.cancel(request_id)
                protocol.emit("stopped", request_id=request_id)
            elif action == "status":
                protocol.emit("status", **engine.status())
            elif action == "shutdown":
                tasks.close()
                thread.join(timeout=5.0)
                if not thread.is_alive() and callable(getattr(engine, "close", None)):
                    engine.close()
                return 0
        except Exception as exc:
            protocol.emit("error", request_id=0, error=f"Ungültiger Worker-Befehl: {exc}")
    tasks.close()
    thread.join(timeout=5.0)
    if not thread.is_alive() and callable(getattr(engine, "close", None)):
        engine.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
