import argparse
import json
import shutil
import sys

from .broker import ollama_json
from .docker import Docker
from .process import Failure
from .queue import Queue
from .repository import load_issue, make_fixture
from .runner import model_metadata, run
from .settings import REPO_NAME, SMOKE_REPO, load


def main():
    parser = argparse.ArgumentParser(prog="coding-agent")
    parser.add_argument("--config")
    parser.add_argument("--state")
    sub = parser.add_subparsers(dest="action", required=True)

    issue = sub.add_parser("approve", help="add an open GitHub issue to the local queue")
    issue.add_argument("repo")
    issue.add_argument("issue", type=int)

    execute = sub.add_parser("run", help="process approved tasks in the configured window")
    execute.add_argument("--anytime", action="store_true")
    execute.add_argument("--job", type=int)

    smoke = sub.add_parser("smoke", help="use an isolated local calculator repository")
    smoke.add_argument("--run", action="store_true")

    sub.add_parser("status")
    sub.add_parser("doctor")
    sub.add_parser("verify-isolation")
    show = sub.add_parser("show")
    show.add_argument("job", type=int)
    retry = sub.add_parser("retry")
    retry.add_argument("job", type=int)
    args = parser.parse_args()

    try:
        settings = load(args.config, args.state)
        queue = Queue(settings.state)
        if args.action == "approve":
            repo = args.repo.lower()
            if not REPO_NAME.fullmatch(repo) or args.issue <= 0:
                raise Failure("Use owner/repository and a positive GitHub issue number.")
            title, body = load_issue(settings, repo, args.issue)
            print(queue.add(repo, args.issue, title, body))
        elif args.action == "smoke":
            make_fixture(settings.state)
            job = queue.add(
                SMOKE_REPO, None, "Fix calculator addition",
                "Correct the implementation of add(a, b) in calculator.py. "
                "Keep the test file as supplied and run the existing unittest tests.",
            )
            print(f"Approved smoke task {job}.", flush=True)
            if args.run:
                run(settings, queue, anytime=True, target=job)
                return 0 if queue.get(job)["state"] == "ready" else 1
        elif args.action == "run":
            run(settings, queue, anytime=args.anytime, target=args.job)
        elif args.action == "status":
            print(json.dumps(queue.list(summary=True), indent=2, ensure_ascii=False))
        elif args.action == "show":
            print(json.dumps(queue.get(args.job), indent=2, ensure_ascii=False))
        elif args.action == "retry":
            queue.retry(args.job)
        elif args.action == "doctor":
            return doctor(settings)
        elif args.action == "verify-isolation":
            docker = Docker(settings)
            log = settings.state / "isolation-check.log"
            with queue.worker_lock():
                docker.cleanup("coding-agent-verify")
                output = docker.run("coding-agent-verify-once", "verify", None, seconds=120, log=log,
                                    execution={"samples": []})
            print(output.decode().strip())
    except (Failure, OSError, ValueError, KeyError) as exc:
        print(f"coding-agent: {exc}", file=sys.stderr)
        return 1
    return 0


def doctor(settings):
    status = {
        "disk_free_gib": round(shutil.disk_usage(settings.state).free / 1024 ** 3, 1),
        "config": str(settings.path), "state": str(settings.state),
    }
    for name, check in (
        ("ollama", lambda: ollama_json(settings, "/api/version")),
        ("model", lambda: model_metadata(settings)),
        ("docker", lambda: {"image": Docker(settings).image}),
    ):
        try:
            status[name] = check()
        except (Failure, OSError, ValueError, KeyError) as exc:
            status[name] = {"error": str(exc)}
    print(json.dumps(status, indent=2))
    return int(any("error" in status[key] for key in ("ollama", "model", "docker")))


if __name__ == "__main__":
    sys.exit(main())
