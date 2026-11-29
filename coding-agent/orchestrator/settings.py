from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
import json
import os
from pathlib import Path
import re
import tomllib
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
REPO_NAME = re.compile(r"[a-zA-Z0-9_-]+/[a-zA-Z0-9_.-]+\Z")
SMOKE_REPO = "fixture/smoke"
LOCAL_REPO = "local/project"
LOCAL_NAME = re.compile(r"local/[a-z0-9][a-z0-9-]{0,62}\Z")
LOCAL_CHECKS = [["python", "-I", "-m", "compileall", "-q", "."]]
SMOKE_CHECKS = [
    ["python", "-m", "unittest", "discover", "-v"],
    ["python", "-I", "-c",
     "import runpy; f=runpy.run_path('calculator.py')['add']; "
     "assert (f(2,3),f(-5,2),f(0,0),f(8,-8)) == (5,-3,0,0)"],
]


@dataclass(frozen=True)
class Settings:
    path: Path
    state: Path
    model: dict
    worker: dict
    schedule: dict
    repos: dict
    night_gpu: dict = field(default_factory=dict)
    local_repos: dict = field(default_factory=dict)

    @property
    def ollama(self):
        return f"http://127.0.0.1:{self.model['port']}"

    def window_seconds(self):
        zone = ZoneInfo(self.schedule["timezone"])
        now = datetime.now(zone)
        start, end = (time.fromisoformat(self.schedule[key]) for key in ("start", "end"))
        if start < end:
            inside = start <= now.time() < end
        else:
            inside = now.time() >= start or now.time() < end
        if not inside:
            return 0
        day = now.date() + timedelta(days=now.time() >= end)
        close = datetime.combine(day, end, zone)
        return max(0, (close.astimezone(timezone.utc) - now.astimezone(timezone.utc)).total_seconds())

    def checks(self, repo):
        if repo == SMOKE_REPO:
            return SMOKE_CHECKS
        if repo == LOCAL_REPO:
            return LOCAL_CHECKS
        return (self.local_repos if repo in self.local_repos else self.repos)[repo]["checks"]


def load(path=None, state=None, *, override=None):
    path = Path(path or ROOT / "config/settings.toml").expanduser().resolve()
    state = Path(state or ROOT / "state").expanduser().resolve()
    data = tomllib.loads(path.read_text())
    runtime = state / "dashboard-settings.json"
    local_repos = {}
    if override is not None or runtime.is_file():
        saved = override if override is not None else json.loads(runtime.read_text())
        data["schedule"].update(saved.get("schedule", {}))
        data.setdefault("repositories", {}).update(saved.get("repositories", {}))
        local_repos = saved.get("local_repositories", {})
        for section, keys in (
            ("model", ("name", "digest", "timeout_seconds")),
            ("worker", ("attempt_seconds", "attempts")),
        ):
            options = saved.get(section, {})
            data[section].update({key: options[key] for key in keys if key in options})
    model, worker, schedule = (data[key] for key in ("model", "worker", "schedule"))
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]+", model["name"]) or model["name"].lower().endswith((":cloud", "-cloud")):
        raise ValueError("Select a local Ollama model.")
    if not 1 <= model["port"] <= 65535:
        raise ValueError("Invalid loopback port.")
    if model.get("digest") and not re.fullmatch(r"[0-9a-f]{64}", model["digest"]):
        raise ValueError("The Ollama manifest digest must contain 64 hexadecimal digits.")
    if not 512 <= model["output_tokens"] < model["context_tokens"] <= 262144:
        raise ValueError("Invalid context or output token limit.")
    if model["context_tokens"] - model["output_tokens"] < 16384:
        raise ValueError("OpenHands requires at least 16384 input tokens after reserving output tokens.")
    for table, keys in (
        (model, ("timeout_seconds", "max_calls")),
        (worker, ("cpus", "memory_mib", "workspace_mib", "pids", "max_iterations",
                  "attempt_seconds", "test_seconds", "attempts", "jobs_per_run", "min_free_gib")),
    ):
        if any(type(table[key]) is not int or table[key] <= 0 for key in keys):
            raise ValueError("All limits must be positive integers.")
    if worker["workspace_mib"] * 2 >= worker["memory_mib"]:
        raise ValueError("Workspace must consume less than half the container memory allowance.")
    if not Path(worker["docker_socket"]).is_absolute():
        raise ValueError("Use an absolute path to a local Docker socket.")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9./_:@-]+", worker["image"]):
        raise ValueError("Invalid image name.")
    ZoneInfo(schedule["timezone"])
    start, end = [time.fromisoformat(schedule[key]) for key in ("start", "end")]
    if start == end or start.tzinfo or end.tzinfo:
        raise ValueError("Specify two distinct local schedule times.")

    repos = data.get("repositories", {})
    for repo, rules in repos.items():
        if not REPO_NAME.fullmatch(repo) or repo == SMOKE_REPO or repo.startswith("local/") or repo != repo.lower():
            raise ValueError(f"Invalid lowercase GitHub repository: {repo}")
    for repo in local_repos:
        if not LOCAL_NAME.fullmatch(repo) or repo == LOCAL_REPO:
            raise ValueError(f"Invalid local repository: {repo}")
    for repo, rules in {**repos, **local_repos}.items():
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.\/-]{0,149}", rules["base"]):
            raise ValueError(f"Invalid base branch: {repo}")
        checks = rules["checks"]
        if not isinstance(checks, list) or not checks or not all(
            isinstance(check, list) and bool(check) and all(
                isinstance(arg, str) and arg and "\0" not in arg for arg in check
            ) for check in checks
        ):
            raise ValueError(f"Configure at least one check argv for {repo}.")

    night_gpu = data.get("night_gpu", {})
    ports = night_gpu.get("ollama_ports", [])
    if not isinstance(ports, list) or any(
        type(port) is not int or not 1 <= port <= 65535 or port == model["port"] for port in ports
    ):
        raise ValueError("Night GPU release requires distinct local Ollama ports outside the coding instance.")
    if len(set(ports)) != len(ports):
        raise ValueError("Night GPU release ports must be unique.")
    voice_socket = night_gpu.get("voice_socket")
    if voice_socket and (not isinstance(voice_socket, str) or not Path(voice_socket).is_absolute()):
        raise ValueError("Night GPU release uses an absolute local voice socket path.")
    companion_unit = night_gpu.get("companion_unit")
    if companion_unit and (
        not voice_socket or not isinstance(companion_unit, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.@-]+\.service", companion_unit)
    ):
        raise ValueError("Specify a systemd user service for the configured voice socket.")

    os.umask(0o077)
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    if state.stat().st_uid != os.getuid() or state.stat().st_mode & 0o077:
        raise ValueError("The state directory must belong to the worker and have mode 0700.")
    return Settings(path, state, model, worker, schedule, repos, night_gpu, local_repos)
