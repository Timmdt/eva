"""Train a separate LoRA adapter from a reviewed web_learning export."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def validate_dataset(path):
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    for name in ("train.jsonl", "eval.jsonl"):
        content = (path / name).read_bytes()
        if hashlib.sha256(content).hexdigest() != manifest["sha256"][name]:
            raise ValueError(f"{name}: Prüfsumme stimmt nicht; Datensatz erneut exportieren.")
        if not content.strip():
            raise ValueError(f"{name} ist leer.")
    return manifest


def lora_targets(model):
    """Gemma 4: adapt only decoder projections, never modality towers/embeddings."""
    if getattr(model.config, "model_type", "") != "gemma4":
        return "all-linear"
    projections = {"q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"}
    targets = [
        name
        for name, _ in model.named_modules()
        if name.startswith("model.language_model.") and name.rsplit(".", 1)[-1] in projections
    ]
    if not targets:
        raise ValueError("Keine Gemma-4-Decoderprojektionen gefunden; Training abgebrochen.")
    return targets


def train(args):
    manifest = validate_dataset(args.dataset)
    if args.output.exists():
        raise ValueError("Ausgabeverzeichnis existiert bereits; bitte neuen Laufnamen verwenden.")
    if args.max_steps < 1 or args.max_length < 64:
        raise ValueError("max-steps muss positiv und max-length mindestens 64 sein.")
    # Heavy training dependencies are optional and never imported by EVA itself.
    import torch
    from datasets import load_dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from trl import SFTConfig, SFTTrainer

    device = getattr(args, "device", "auto")
    if device not in {"auto", "cpu", "cuda"}:
        raise ValueError("Unbekanntes Trainingsgerät.")
    if device == "cuda" and not torch.cuda.is_available():
        raise ValueError("CUDA ist nicht verfügbar.")
    use_bf16 = device != "cpu" and torch.cuda.is_available() and torch.cuda.is_bf16_supported()
    tokenizer = AutoTokenizer.from_pretrained(args.base_model, trust_remote_code=False)
    if not tokenizer.chat_template:
        raise ValueError("Das Basismodell benötigt ein Chat-Template.")
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    model = AutoModelForCausalLM.from_pretrained(
        args.base_model,
        trust_remote_code=False,
        dtype=torch.bfloat16 if use_bf16 else torch.float32,
        attn_implementation="sdpa",
    )
    model.config.use_cache = False
    dataset = load_dataset(
        "json",
        data_files={
            "train": str(args.dataset / "train.jsonl"),
            "eval": str(args.dataset / "eval.jsonl"),
        },
    )
    trainer = SFTTrainer(
        model=model,
        processing_class=tokenizer,
        train_dataset=dataset["train"],
        eval_dataset=dataset["eval"],
        peft_config=LoraConfig(
            r=8,
            lora_alpha=16,
            lora_dropout=0.05,
            target_modules=lora_targets(model),
            task_type="CAUSAL_LM",
        ),
        args=SFTConfig(
            output_dir=str(args.output),
            max_steps=args.max_steps,
            max_length=args.max_length,
            per_device_train_batch_size=1,
            per_device_eval_batch_size=1,
            gradient_accumulation_steps=4,
            gradient_checkpointing=True,
            gradient_checkpointing_kwargs={"use_reentrant": False},
            learning_rate=2e-4,
            logging_steps=1,
            save_strategy="no",
            report_to="none",
            seed=42,
            bf16=use_bf16,
            use_cpu=device == "cpu",
            completion_only_loss=True,
        ),
    )
    baseline = trainer.evaluate()
    trainer.train()
    trained = trainer.evaluate()
    adapter = args.output / "adapter"
    trainer.save_model(str(adapter))
    tokenizer.save_pretrained(str(adapter))
    report = {
        "base_model": args.base_model,
        "dataset_sha256": manifest["sha256"],
        "device": device,
        "max_steps": args.max_steps,
        "max_length": args.max_length,
        "baseline": baseline,
        "trained": trained,
        "activated": False,
    }
    (args.output / "evaluation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument(
        "--base-model",
        required=True,
        help="Hugging-Face-Modell-ID oder lokaler HF-Ordner, kein Ollama-Tag",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", choices=["auto", "cpu", "cuda"], default="auto")
    parser.add_argument("--max-steps", type=int, default=50)
    parser.add_argument("--max-length", type=int, default=512)
    train(parser.parse_args())


if __name__ == "__main__":
    main()
