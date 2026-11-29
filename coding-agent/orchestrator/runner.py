from contextlib import ExitStack
import json
import os
import shutil
from time import monotonic

from .broker import broker, ollama_json
from .docker import CleanupFailure, Docker
from .night_gpu import night_gpu
from .process import Failure, JobCancelled
from .queue import timestamp
from .repository import Repository


def write_json(path, data, mode=0o600):
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    tmp.chmod(mode)
    tmp.replace(path)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def prefix(job):
    return f"coding-agent-{job['id']}-{job['attempts']}"


def attempt_dir(settings, job):
    return settings.state / "workspaces" / str(job["id"]) / f"attempt-{job['attempts']}"


def remaining(deadline, limit):
    seconds = min(limit, deadline - monotonic())
    if seconds <= 0:
        raise Failure("The attempt time budget is exhausted.")
    return seconds


def model_metadata(settings):
    catalog = ollama_json(settings, "/api/tags")
    for item in catalog["models"]:
        if item["name"] == settings.model["name"]:
            digest = settings.model.get("digest")
            if digest and item["digest"].removeprefix("sha256:") != digest:
                raise Failure(f"Manifest digest mismatch for {item['name']}.")
            return item
    raise Failure(f"Download {settings.model['name']} into the configured Ollama service.")


def model_resources(settings):
    try:
        return ollama_json(settings, "/api/ps").get("models", [])
    except (OSError, ValueError, Failure):
        return []


def prepare_report(settings, job):
    return {
        "job": job["id"], "attempt": job["attempts"], "repo": job["repo"], "issue": job["issue"],
        "title": job["title"], "started": timestamp(), "checks": [], "agent": {"samples": []},
        "verdict": "running", "model": settings.model["name"],
        "limits": {"model": settings.model, "worker": settings.worker},
    }


def previous_failure(queue, job):
    assessment = queue.get(job["id"])["assessment"] or {}
    return assessment.get("failure", "")[:1500]


def recover(settings, queue, docker, running):
    for job in running:
        folder = attempt_dir(settings, job)
        docker.cleanup(prefix(job))
        repository = Repository(settings, job, folder)
        path = folder / "report.json"
        report = json.loads(path.read_text()) if path.is_file() else prepare_report(settings, job)
        if report.get("verdict") == "ready" and report.get("commit") == repository.branch_commit():
            shutil.rmtree(folder / "input", ignore_errors=True)
            (folder / "index").unlink(missing_ok=True)
            queue.finish(job["id"], "ready", report)
            continue
        if report.get("verdict") == "ready":
            report.pop("commit", None)
        cancelled = job.get("cancel_requested", False)
        report.update(verdict="cancelled" if cancelled else "interrupted", finished=timestamp(),
                      failure="Der Auftrag wurde gestoppt." if cancelled else "The worker stopped during this attempt.")
        folder.mkdir(parents=True, exist_ok=True)
        shutil.rmtree(folder / "input", ignore_errors=True)
        (folder / "index").unlink(missing_ok=True)
        write_json(path, report)
        allowed = queue.attempt_limit(job["id"], settings.worker["attempts"])
        queue.finish(job["id"], "cancelled" if cancelled else (
            "pending" if job["attempts"] < allowed else "blocked"
        ), report)


def run_job(settings, queue, docker, job, model, seconds):
    started = monotonic()
    deadline = started + seconds
    folder = attempt_dir(settings, job)
    folder.mkdir(parents=True)
    inputs = folder / "input"
    inputs.mkdir(mode=0o755)
    inputs.chmod(0o755)
    repo = Repository(settings, job, folder)
    report = prepare_report(settings, job)
    report.update(model_manifest=model, image=docker.image, branch=repo.branch,
                  artifact_directory=str(folder))
    write_json(folder / "report.json", report)
    next_cancel_check = started

    def check_cancel():
        nonlocal next_cancel_check
        now = monotonic()
        if now >= next_cancel_check:
            queue.check_cancelled(job["id"])
            next_cancel_check = now + 1

    try:
        queue.check_cancelled(job["id"])
        report["ollama_version"] = ollama_json(settings, "/api/version")["version"]
        checks = settings.checks(job["repo"])
        base = repo.fetch(remaining(deadline, 180))
        queue.check_cancelled(job["id"])
        report.update(base=base, base_branch=repo.base_name)
        repo.snapshot(base, inputs / "source.tar")
        write_json(inputs / "job.json", {
            "title": job["title"], "instructions": job["instructions"], "checks": checks,
            "model": settings.model["name"], "context_tokens": settings.model["context_tokens"],
            "output_tokens": settings.model["output_tokens"],
            "request_timeout": settings.model["timeout_seconds"],
            "max_iterations": settings.worker["max_iterations"],
            "previous_failure": previous_failure(queue, job),
        }, 0o644)
        with broker(settings, inputs / "llm.sock", deadline) as server:
            try:
                patch = docker.run(f"{prefix(job)}-agent", "agent", inputs,
                                   seconds=remaining(deadline, seconds), log=folder / "agent.log",
                                   execution=report["agent"], tick=check_cancel)
            finally:
                report["model_usage"] = server.usage.copy()
                report["model_calls"] = server.calls
                report["model_resources"] = model_resources(settings)
        queue.check_cancelled(job["id"])
        if not patch:
            raise Failure("The agent produced no Git patch.")
        patch_path = folder / "changes.patch"
        patch_path.write_bytes(patch)
        tree, files = repo.run_patch(patch_path)
        report["files"] = files
        (inputs / "job.json").unlink()
        repo.snapshot(tree, inputs / "source.tar")
        for idx, argv in enumerate(checks, start=1):
            item = {"argv": argv, "log": f"check-{idx}.log", "samples": [], "passed": False}
            report["checks"].append(item)
            write_json(inputs / "check.json", argv, 0o644)
            try:
                docker.run(f"{prefix(job)}-check{idx}", "check", inputs,
                           seconds=remaining(deadline, settings.worker["test_seconds"]),
                           log=folder / item["log"], execution=item, tick=check_cancel)
            except (CleanupFailure, JobCancelled):
                raise
            except Failure as exc:
                item["failure"] = str(exc)
            else:
                item["passed"] = True
        if not all(item["passed"] for item in report["checks"]):
            failures = "\n".join(item["failure"] for item in report["checks"] if not item["passed"])
            raise Failure(f"Configured checks failed.\n{failures}")
        queue.check_cancelled(job["id"])
        report.update(verdict="ready", commit=repo.create_commit(tree, base))
        write_draft(job, report, folder)
        report.update(finished=timestamp(), seconds=round(monotonic() - started, 2))
        write_json(folder / "report.json", report)
        repo.save_branch(report["commit"])
    except CleanupFailure as exc:
        report.update(verdict="cleanup_pending", failure=str(exc)[:3500])
        write_json(folder / "report.json", report)
        raise
    except JobCancelled as exc:
        report.update(verdict="cancelled", finished=timestamp(), failure=str(exc),
                      seconds=round(monotonic() - started, 2))
        write_json(folder / "report.json", report)
    except (Failure, OSError, ValueError, KeyError) as exc:
        report.pop("commit", None)
        (folder / "pull-request.md").unlink(missing_ok=True)
        report.update(verdict="failed", finished=timestamp(), failure=str(exc)[:3500],
                      seconds=round(monotonic() - started, 2))
        write_json(folder / "report.json", report)
    finally:
        shutil.rmtree(inputs)
        (folder / "index").unlink(missing_ok=True)

    allowed = queue.attempt_limit(job["id"], settings.worker["attempts"])
    result = report["verdict"] if report["verdict"] in {"ready", "cancelled"} else (
        "pending" if job["attempts"] < allowed else "blocked"
    )
    queue.finish(job["id"], result, report)
    print(f"Task {job['id']} attempt {job['attempts']}: {result} ({folder / 'report.json'})", flush=True)


def write_draft(job, report, folder):
    title = job["title"].splitlines() or [f"Coding task {job['id']}"]
    issue = []
    if job["issue"]:
        issue = [f"[GitHub issue #{job['issue']}](https://github.com/{job['repo']}/issues/{job['issue']})", ""]
    lines = [
        f"# {title[0]}",
        "",
        *issue,
        f"The task starts from `{report['base_branch']}` at `{report['base']}`.",
        f"The tested changes are on `{report['branch']}` at `{report['commit']}`.",
        "",
        "## Changed files",
        "",
        *[f"- `{file}`" for file in report["files"]],
        "",
        "## Checks",
        "",
        *[f"- `{json.dumps(item['argv'], ensure_ascii=False)}` passed." for item in report["checks"]],
        "",
        "Review changes.patch and agent.log alongside the check logs before publishing.",
    ]
    (folder / "pull-request.md").write_text("\n".join(lines) + "\n")


def run(settings, queue, *, anytime=False, target=None):
    run_budget = settings.window_seconds()
    if not anytime and not run_budget:
        return
    until = monotonic() + (run_budget if not anytime else settings.worker["attempt_seconds"])
    with queue.worker_lock(), ExitStack() as stack:
        jobs = queue.list(summary=True)
        running = [job for job in jobs if job["state"] == "running"]
        pending = [job for job in jobs if job["state"] == "pending" and (target is None or job["id"] == target)]
        if not running and not pending:
            if target is not None:
                raise Failure(f"Task {target} is not pending.")
            return
        docker = Docker(settings)
        recover(settings, queue, docker, running)
        model = model_metadata(settings)
        unique = set()
        gpu_prepared = False
        for _ in range(settings.worker["jobs_per_run"] * settings.worker["attempts"]):
            pending = [item for item in queue.list(summary=True)
                       if item["state"] == "pending" and (target is None or item["id"] == target)]
            if not pending:
                break
            job_id = pending[0]["id"]
            if job_id not in unique and len(unique) >= settings.worker["jobs_per_run"]:
                break
            budget = min(settings.worker["attempt_seconds"], until - monotonic())
            if budget < min(60, settings.worker["attempt_seconds"] / 2):
                break
            if shutil.disk_usage(settings.state).free < settings.worker["min_free_gib"] * (1024 ** 3):
                raise Failure("Insufficient disk space to start another attempt.")
            if not anytime and not gpu_prepared:
                stack.enter_context(night_gpu(settings, until))
                gpu_prepared = True
                budget = min(settings.worker["attempt_seconds"], until - monotonic())
                if budget < min(60, settings.worker["attempt_seconds"] / 2):
                    break
            unique.add(job_id)
            job = queue.claim(job_id)
            run_job(settings, queue, docker, job, model, budget)
