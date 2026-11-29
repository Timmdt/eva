"""Scheduled research/training with verified backups and adapter rollback (Linux)."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import math
import os
import shutil
import sqlite3
import subprocess
import sys
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from tools.web_learning import collect, connect, export_dataset


def stamp():
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, ensure_ascii=False, allow_nan=False)
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


@contextmanager
def locked(root):
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".automation.lock").open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Ein Lernlauf oder eine Wiederherstellung läuft bereits.") from exc
        yield


def hashes(folder):
    result = {}
    for path in sorted(folder.rglob("*")):
        if path.is_symlink():
            raise ValueError("Backups dürfen keine symbolischen Links enthalten.")
        if path.is_file() and path != folder / "checksums.json":
            with path.open("rb") as handle:
                result[str(path.relative_to(folder))] = hashlib.file_digest(
                    handle, "sha256"
                ).hexdigest()
    return result


def verify(folder):
    expected = read(folder / "checksums.json")
    if not expected or hashes(folder) != expected:
        raise ValueError("Backup-Prüfsummen stimmen nicht überein.")


def backup(root, db):
    folder = root / "backups" / stamp()
    folder.mkdir(parents=True)
    with sqlite3.connect(folder / "examples.sqlite3") as destination:
        db.backup(destination)
    current = root / "current.json"
    if current.exists():
        state = read(current)
        source = Path(state["run"]).resolve()
        if not source.is_relative_to((root / "runs").resolve()):
            raise ValueError("Aktueller Lauf liegt außerhalb des Lernverzeichnisses.")
        shutil.copytree(source, folder / "model")
        shutil.copy2(current, folder / "current.json")
    write(folder / "metadata.json", {"created": datetime.now(UTC).isoformat()})
    write(folder / "checksums.json", hashes(folder))
    verify(folder)
    return folder


def quality(report, min_improvement):
    values = [report.get(section, {}).get("eval_loss") for section in ("baseline", "trained")]
    if any(
        isinstance(v, bool) or not isinstance(v, (float, int)) or not math.isfinite(v) or v <= 0
        for v in values
    ):
        return False
    return values[1] <= values[0] * (1 - min_improvement)


def run_cycle(config):
    root = Path(config["root"]).resolve()
    with locked(root):
        db = connect(root / "examples.sqlite3")
        record = {"id": stamp(), "status": "running"}
        history = root / "history"
        history.mkdir(exist_ok=True)
        status_file = history / (record["id"] + ".json")
        try:
            record["backup"] = str(backup(root, db))
            write(status_file, record)
            record["research"] = []
            for topic in config.get("topics", []):
                try:
                    result = collect(
                        db, topic, config["teacher_model"], 5, config.get("domains", [])
                    )
                except Exception as exc:
                    result = {"error": str(exc)}
                record["research"].append({"topic": topic, "result": result})
            approved = [
                dict(row)
                for row in db.execute("SELECT * FROM examples WHERE status='approved' ORDER BY id")
            ]
            fingerprint = hashlib.sha256(json.dumps(approved, sort_keys=True).encode()).hexdigest()
            current = read(root / "current.json") if (root / "current.json").exists() else {}
            if len(approved) < config.get("min_examples", 20):
                record["status"] = "waiting_for_review"
            elif (
                current.get("fingerprint") == fingerprint
                and current.get("base_model") == config["base_model"]
            ):
                record["status"] = "unchanged"
            else:
                improvement = config.get("min_improvement", 0.02)
                if not isinstance(improvement, (float, int)) or not 0 <= improvement < 1:
                    raise ValueError("min_improvement muss zwischen 0 und 1 liegen.")
                dataset = root / "datasets" / record["id"]
                export_dataset(db, dataset)
                output = root / "runs" / record["id"]
                output.parent.mkdir(exist_ok=True)
                command = [
                    config.get("python", sys.executable),
                    "-m",
                    "tools.train_web_adapter",
                    "--dataset",
                    str(dataset),
                    "--base-model",
                    config["base_model"],
                    "--output",
                    str(output),
                    "--max-steps",
                    str(config.get("max_steps", 50)),
                    "--max-length",
                    str(config.get("max_length", 512)),
                ]
                command.extend(["--device", config.get("device", "auto")])
                with (history / (record["id"] + ".log")).open("w") as log:
                    subprocess.run(
                        command,
                        check=True,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        cwd=Path(__file__).resolve().parents[1],
                        timeout=config.get("training_timeout_seconds", 7200),
                    )
                report = read(output / "evaluation.json")
                manifest = read(dataset / "manifest.json")
                if (
                    report.get("base_model") != config["base_model"]
                    or report.get("dataset_sha256") != manifest["sha256"]
                ):
                    raise ValueError("Trainingsbericht passt nicht zum Auftrag.")
                adapter = output / "adapter"
                if not (adapter / "adapter_config.json").is_file() or not any(
                    adapter.glob("*.safetensors")
                ):
                    raise ValueError("Trainingslauf enthält keinen vollständigen Adapter.")
                record["run"] = str(output)
                if quality(report, improvement):
                    # Selection is only for the training registry, never EVA's live Ollama model.
                    write(
                        root / "current.json",
                        {
                            "run": str(output),
                            "fingerprint": fingerprint,
                            "base_model": config["base_model"],
                        },
                    )
                    record["status"] = "accepted"
                else:
                    record["status"] = "rejected_quality"
            write(status_file, record)
            return record
        except Exception as exc:
            record.update(status="failed", error=str(exc))
            write(status_file, record)
            raise
        finally:
            db.close()


def rollback(root, folder):
    root = root.resolve()
    with locked(root):
        verify(folder)
        state = read(folder / "current.json") if (folder / "current.json").exists() else None
        # Save the current model before restoring; do not discard subsequent reviews.
        db = connect(root / "examples.sqlite3")
        try:
            safety = backup(root, db)
        finally:
            db.close()
        if state:
            destination = root / "runs" / ("restored-" + stamp())
            destination.parent.mkdir(exist_ok=True)
            shutil.copytree(folder / "model", destination)
            state["run"] = str(destination)
            write(root / "current.json", state)
        else:
            (root / "current.json").unlink(missing_ok=True)
        return {"restored": str(folder), "safety_backup": str(safety), "current": state}


def main():
    from core.env_loader import load_env_file

    load_env_file(Path(__file__).resolve().parents[1] / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("deployment/learning.json"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run")
    commands.add_parser("status")
    restore = commands.add_parser("rollback")
    restore.add_argument("backup", type=Path)
    args = parser.parse_args()
    config = read(args.config)
    root = Path(config["root"]).resolve()
    if args.command == "run":
        result = run_cycle(config)
    elif args.command == "rollback":
        result = rollback(root, args.backup.resolve())
    else:
        result = {
            "current": read(root / "current.json") if (root / "current.json").exists() else None,
            "history": [read(p) for p in sorted((root / "history").glob("*.json"))[-10:]],
            "backups": [str(p) for p in sorted((root / "backups").glob("*"))],
        }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
