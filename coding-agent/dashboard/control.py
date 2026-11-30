from collections import deque
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import socket
import stat
from statistics import median
import sys
from threading import Lock
from time import monotonic
import urllib.parse

from orchestrator.broker import ollama_request
from orchestrator.process import Failure, capture, command
from orchestrator.queue import Queue, timestamp
from orchestrator.repository import GIT, GIT_ENV, load_issue
from orchestrator.runner import write_json
from orchestrator.settings import LOCAL_REPO, ROOT, SMOKE_REPO, load
from .ideas import Ideas
from .learning import Learning
from .repositories import Repositories, branch_name, repository_name

SYSTEMCTL = ["/usr/bin/systemctl", "--user", "--no-pager"]
DASHBOARD_UNIT = "coding-agent-dashboard.service"
TIMER = "coding-agent-worker.timer"
MANUAL_UNIT = "coding-agent-dashboard-run.service"
ESTIMATES = {"small": (5, 15), "medium": (15, 45), "large": (40, 90)}
DOWNLOADS = re.compile(r"report\.json|agent\.log|changes\.patch|pull-request\.md|check-[1-9][0-9]*\.log|source\.zip")


def number(value, label="Auftrag"):
    if type(value) is not int or not 1 <= value <= 2_147_483_647:
        raise ValueError(f"{label} muss eine positive Zahl sein.")
    return value


def required_text(value, limit, label):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{label} muss zwischen 1 und {limit} Zeichen lang sein.")
    return value.strip()


def time_utc(value):
    return datetime.fromisoformat(value).astimezone(timezone.utc)


def access_code(state):
    file = state / "dashboard-access"
    try:
        fd = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(fd, "w") as writer:
            # URL-safe so the same code can be copied in the browser or terminal.
            writer.write(secrets.token_urlsafe(24) + "\n")
    with os.fdopen(os.open(file, os.O_RDONLY | os.O_NOFOLLOW)) as reader:
        info = os.fstat(reader.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise Failure("Die Datei dashboard-access muss privat sein und dem Dienstbenutzer gehören.")
        code = reader.readline(200).strip()
        if len(code) < 32:
            raise Failure("Der Dashboard-Zugangscode ist unvollständig.")
        return code.encode()


class Dashboard:
    def __init__(self, settings, origin, *, eva_events=None):
        self.base = settings
        self.state = settings.state
        self.origin = origin
        self.host = urllib.parse.urlsplit(origin).netloc
        self.secure = origin.startswith("https://")
        self.queue = Queue(self.state)
        self.code = access_code(self.state)
        self.instance_id = secrets.token_hex(8)
        self.sessions = {}
        self.login_attempts = deque()
        self.auth_lock = Lock()
        self.config_lock = Lock()
        self.model_activity = None
        self.eva_events = eva_events
        self.overlay_file = self.state / "dashboard-settings.json"
        self.repositories = Repositories(self)
        self.ideas = Ideas(self)
        self.learning = Learning(self)
        with self.queue.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS dashboard_chat (
                    id INTEGER PRIMARY KEY, role TEXT NOT NULL, content TEXT NOT NULL, created TEXT NOT NULL
                )
            """)

    def settings(self):
        return load(self.base.path, self.state)

    def login(self, code):
        now = monotonic()
        with self.auth_lock:
            while self.login_attempts and self.login_attempts[0] < now - 60:
                self.login_attempts.popleft()
            if len(self.login_attempts) >= 10:
                raise Failure("Zu viele Anmeldeversuche. Warte eine Minute.")
            if not isinstance(code, str) or not hmac.compare_digest(self.code, code.encode()):
                self.login_attempts.append(now)
                return None
            self.login_attempts.clear()
            self.sessions = {k: v for k, v in self.sessions.items() if v > now}
            while len(self.sessions) >= 64:
                self.sessions.pop(next(iter(self.sessions)))
            session = secrets.token_urlsafe(32)
            self.sessions[self.session_key(session)] = now + 12 * 3600
            return session

    @staticmethod
    def session_key(session):
        return hashlib.sha256(session.encode()).digest()

    def authenticated(self, session):
        with self.auth_lock:
            return bool(session and self.sessions.get(self.session_key(session), 0) > monotonic())

    def logout(self, session):
        if session:
            with self.auth_lock:
                self.sessions.pop(self.session_key(session), None)

    def timer_active(self):
        status, _, _ = capture([*SYSTEMCTL, "is-active", "--quiet", TIMER], 4)
        return status == 0

    def worker_active(self):
        try:
            with self.queue.worker_lock():
                return False
        except Failure:
            return self.model_activity is None

    @contextmanager
    def model_lock(self, owner):
        with self.queue.worker_lock():
            self.model_activity = owner
            try:
                yield
            finally:
                self.model_activity = None

    def set_timer(self, enabled):
        if type(enabled) is not bool:
            raise ValueError("Der Nachtbetrieb erwartet einen Ein/Aus-Wert.")
        command([*SYSTEMCTL, "enable" if enabled else "disable", "--now", TIMER], seconds=15)
        return {"enabled": self.timer_active()}

    def restart(self):
        # A separate timer lets this service send the response before systemd stops it.
        try:
            command([
                "/usr/bin/systemd-run", "--user", "--quiet", "--collect",
                f"--unit={DASHBOARD_UNIT.removesuffix('.service')}-restart", "--on-active=2s",
                "--timer-property=AccuracySec=100ms", "--timer-property=RemainAfterElapse=no",
                *SYSTEMCTL, "--no-block", "restart", DASHBOARD_UNIT,
            ], seconds=5)
        except Failure as exc:
            raise Failure("Der Neustart konnte nicht eingeplant werden. Prüfe, ob er bereits läuft.") from exc
        return {"instance": self.instance_id}

    def save_settings(self, changes):
        with self.config_lock:
            config = self.dashboard_config()
            for section, content in changes.items():
                config.setdefault(section, {}).update(content)
            self.validate_config(config)
            self.write_config(config)

    def dashboard_config(self):
        return json.loads(self.overlay_file.read_text()) if self.overlay_file.exists() else {}

    def validate_config(self, config):
        load(self.base.path, self.state, override=config)

    def write_config(self, config):
        write_json(self.overlay_file, config)

    def set_schedule(self, data):
        fields = {}
        for key in ("start", "end"):
            value = data.get(key)
            if not isinstance(value, str) or not re.fullmatch(r"\d{2}:\d{2}", value):
                raise ValueError("Start und Ende brauchen das Format HH:MM.")
            fields[key] = value
        fields["timezone"] = required_text(data.get("timezone"), 70, "Zeitzone")
        self.save_settings({"schedule": fields})
        return self.settings().schedule

    def add_project(self, data):
        repo = repository_name(data.get("repo"))
        base = branch_name(data.get("base"))
        checks = data.get("checks")
        if not isinstance(checks, list) or not 1 <= len(checks) <= 10 or any(
            not isinstance(argv, list) or not 1 <= len(argv) <= 30 or any(
                not isinstance(part, str) or not part or len(part) > 2000 for part in argv
            ) for argv in checks
        ):
            raise ValueError("Prüfbefehle müssen eine Liste nicht leerer Argumentlisten sein.")
        if repo.startswith("local/"):
            local = self.settings().local_repos.get(repo)
            if local is None:
                raise ValueError("Wähle ein selbst angelegtes lokales Repository.")
            self.save_settings({"local_repositories": {repo: {**local, "base": base, "checks": checks}}})
        elif repo != SMOKE_REPO:
            self.save_settings({"repositories": {repo: {"base": base, "checks": checks}}})
        else:
            raise ValueError("Dieses Repository ist für interne Tests reserviert.")
        return {"repo": repo}

    def installed_models(self, port):
        return [model for model in ollama_request(port, "/api/tags", timeout=3).get("models", [])
                if isinstance(model.get("name"), str)
                and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]+", model["name"])
                and not model["name"].lower().endswith((":cloud", "-cloud"))]

    def set_runtime(self, data):
        settings = self.settings()
        name = required_text(data.get("model"), 160, "Modell")
        selected = next((item for item in self.installed_models(settings.model["port"])
                         if item["name"] == name), None)
        if selected is None:
            raise ValueError("Wähle ein lokal installiertes Modell.")
        attempts = number(data.get("attempts"), "Versuche")
        attempt_minutes = number(data.get("attempt_minutes"), "Laufzeit")
        request_minutes = number(data.get("request_minutes"), "Modellaufruf")
        if not 5 <= attempt_minutes <= 90 or not 1 <= request_minutes <= min(25, attempt_minutes) or attempts > 5:
            raise ValueError("Erlaubt sind 5–90 Minuten je Versuch, 1–25 Minuten je Modellaufruf und bis zu 5 Versuche.")
        self.save_settings({
            "model": {"name": name, "digest": selected["digest"].removeprefix("sha256:"),
                      "timeout_seconds": request_minutes * 60},
            "worker": {"attempt_seconds": attempt_minutes * 60, "attempts": attempts},
        })
        return {"ok": True}

    def create_job(self, data):
        settings = self.settings()
        repo = required_text(data.get("repo"), 150, "Projekt")
        if repo != LOCAL_REPO and repo not in settings.repos and repo not in settings.local_repos:
            raise ValueError("Das ausgewählte Projekt ist nicht freigegeben.")
        effort = data.get("effort", "medium")
        if effort not in ESTIMATES:
            raise ValueError("Wähle einen gültigen Auftragsumfang.")
        parent = data.get("parent")
        requested_base = data.get("base")
        if requested_base is not None and parent is not None:
            raise ValueError("Eine Weiterarbeit übernimmt den Branch des vorherigen Auftrags.")
        if parent is not None:
            previous = self.queue.get(number(parent))
            if previous["state"] != "ready" or previous["repo"] != repo:
                raise ValueError("Wähle eine fertige Version desselben Projekts.")
        issue = data.get("issue")
        if issue is not None:
            if parent is not None or repo not in settings.repos:
                raise ValueError("GitHub-Issues gehören zu einem freigegebenen GitHub-Projekt.")
            number(issue, "Issue")
            title, instructions = load_issue(settings, repo, issue)
        else:
            instructions = required_text(data.get("instructions"), 24000, "Auftrag")
            custom_title = data.get("title", "")
            if custom_title:
                title = required_text(custom_title, 120, "Titel")
            else:
                title = instructions.splitlines()[0][:100]
        projects = {LOCAL_REPO: {"base": "main"}, **settings.local_repos, **settings.repos}
        base = None
        if parent is None:
            base = branch_name(projects[repo]["base"] if requested_base is None else requested_base)
        if base and repo.startswith("local/"):
            path, _ = self.repositories.local(repo)
            status, _, _ = capture([*GIT, "-C", str(path), "show-ref", "--verify", "--quiet",
                                    f"refs/heads/{base}"], 5, env=GIT_ENV)
            if status:
                raise ValueError("Der gewählte Basisbranch existiert im lokalen Repository nicht.")
        job = self.queue.add(repo, issue, title, instructions, parent_job=parent, effort=effort, base_branch=base)
        return {"id": job}

    def start(self, job=None):
        if job is not None:
            number(job)
            if self.queue.get(job)["state"] != "pending":
                raise Failure("Nur wartende Aufträge können gestartet werden.")
        elif not any(item["state"] == "pending" for item in self.queue.list(summary=True)):
            raise Failure("Lege zuerst einen Auftrag an.")
        with self.queue.worker_lock():
            pass
        args = ["/usr/bin/systemd-run", "--user", f"--unit={MANUAL_UNIT}", "--collect",
                f"--working-directory={ROOT}", "--property=RuntimeMaxSec=2h",
                "--property=MemoryMax=1G", "--property=NoNewPrivileges=yes",
                "/usr/bin/python3", "-m", "orchestrator",
                "--config", str(self.base.path), "--state", str(self.state), "run", "--anytime"]
        if job:
            args.extend(["--job", str(job)])
        command(args, seconds=15)
        return {"started": True}

    def estimate(self, effort, job=None):
        if effort not in ESTIMATES:
            raise ValueError("Wähle einen gültigen Auftragsumfang.")
        low, high = ESTIMATES[effort]
        if not job:
            return {"minutes": [low, high], "basis": "Richtwert nach Umfang"}
        with self.queue.connect() as db:
            rows = db.execute("""
                SELECT assessment FROM jobs WHERE repo=? AND effort=? AND state='ready'
                AND assessment IS NOT NULL AND id<>? ORDER BY id DESC LIMIT 12
            """, (job["repo"], effort, job["id"])).fetchall()
        durations = [json.loads(row[0]).get("seconds") for row in rows]
        useful = [value for value in durations if isinstance(value, (int, float)) and value > 0]
        if len(useful) >= 2:
            typical = median(useful) / 60
            return {"minutes": [max(1, round(typical * .65)), max(2, round(typical * 1.7))],
                    "basis": f"Aus {len(useful)} früheren Läufen im Projekt"}
        return {"minutes": [low, high], "basis": "Richtwert nach Umfang"}

    def agent_activity(self, job, limit=30_000):
        if not job["attempts"]:
            return "", ""
        path = self.state / "workspaces" / str(job["id"]) / f"attempt-{job['attempts']}" / "agent.log"
        if not path.is_file():
            return "", ""
        events = []
        reply = ""
        with path.open("rb") as log:
            log.seek(max(0, path.stat().st_size - limit))
            for line in log.read(limit).decode(errors="replace").splitlines():
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(event, dict):
                    continue
                if event.get("kind") == "ActionEvent":
                    action = event.get("action") or {}
                    target = action.get("path") or action.get("command") or ""
                    events.append(f"{event.get('tool_name', 'Werkzeug')}  {str(target).splitlines()[0][:190]}" if target
                                  else str(event.get("tool_name", "Werkzeug")))
                elif event.get("kind") == "AgentErrorEvent":
                    events.append("Der Agent hat einen Fehler gemeldet.")
                elif event.get("source") == "agent":
                    message = event.get("llm_message") or {}
                    if message.get("role") == "assistant":
                        text = "\n".join(str(item.get("text", "")) for item in message.get("content", [])
                                         if isinstance(item, dict) and item.get("type") == "text").strip()
                        if text:
                            reply = text[:8000]
        return "\n".join(events[-14:]), reply

    def job_details(self, jobid):
        job = self.queue.get(jobid)
        report = job.pop("assessment")
        public = {key: report[key] for key in (
            "verdict", "seconds", "finished", "started", "branch", "commit", "files", "failure", "checks",
            "model_calls", "model",
        ) if report and key in report}
        if job["state"] == "running":
            public["elapsed"] = max(0, round((datetime.now(timezone.utc) - time_utc(job["updated"])).total_seconds()))
        job["result"] = public
        job["estimate"] = self.estimate(job["effort"], job)
        job["recent"], job["summary"] = self.agent_activity(job)
        parent = self.state / "workspaces" / str(jobid) / f"attempt-{job['attempts']}"
        job["downloads"] = sorted(f.name for f in parent.iterdir()
                                  if DOWNLOADS.fullmatch(f.name) and f.is_file()) if parent.is_dir() else []
        if job["state"] == "ready" and public.get("commit"):
            job["downloads"].insert(0, "source.zip")
        return job

    def download(self, jobid, name):
        if not DOWNLOADS.fullmatch(name):
            raise FileNotFoundError
        job = self.queue.get(jobid)
        if name == "source.zip":
            commit = (job["assessment"] or {}).get("commit", "")
            if job["state"] != "ready" or not re.fullmatch(r"[a-f0-9]{40}", commit):
                raise FileNotFoundError
            repository = self.state / "workspaces" / str(jobid) / "repo.git"
            result, data, _ = capture([*GIT, "-C", str(repository), "archive", "--format=zip", commit],
                                      30, env=GIT_ENV, output_limit=16 * 1024 * 1024)
            if result:
                raise Failure("Der geprüfte Quellstand konnte nicht als ZIP erstellt werden.")
            return data
        path = self.state / "workspaces" / str(jobid) / f"attempt-{job['attempts']}" / name
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as source:
            data = source.read(5 * 1024 * 1024 + 1)
        if len(data) > 5 * 1024 * 1024:
            raise Failure("Die Datei ist zu groß für den Download.")
        return data

    def status(self):
        settings = self.settings()
        jobs = self.queue.list(summary=True)
        items = [{"id": LOCAL_REPO, "label": "Lokales Projekt", "base": "main", "checks": settings.checks(LOCAL_REPO)}]
        items.extend({"id": repo, "label": repo, **rules}
                     for repo, rules in sorted({**settings.repos, **settings.local_repos}.items()))
        models = []
        for label, port in (("Coding", settings.model["port"]), ("EVA", 11434)):
            try:
                for model in ollama_request(port, "/api/ps", timeout=2).get("models", []):
                    models.append({"owner": label, "name": model["name"], "vram": model.get("size_vram", 0)})
            except (Failure, OSError, ValueError, KeyError):
                pass
        try:
            available = [item["name"] for item in self.installed_models(settings.model["port"])]
        except (Failure, OSError, ValueError, KeyError):
            available = []
        return {"jobs": jobs, "projects": items, "schedule": settings.schedule, "timer": self.timer_active(),
                "coding": self.worker_active(), "eva_busy": self.model_activity is not None,
                "ideas_busy": self.model_activity == "ideas", "models": models,
                "coding_model": settings.model["name"], "available_models": available,
                "runtime": {"attempt_minutes": settings.worker["attempt_seconds"] // 60,
                            "request_minutes": settings.model["timeout_seconds"] // 60,
                            "attempts": settings.worker["attempts"]}}

    def chat_history(self):
        with self.queue.connect() as db:
            return [dict(row) for row in reversed(db.execute(
                "SELECT role, content, created FROM dashboard_chat ORDER BY id DESC LIMIT 80"
            ).fetchall())]

    def chat_add(self, role, content):
        with self.queue.connect() as db:
            db.execute("INSERT INTO dashboard_chat(role, content, created) VALUES (?, ?, ?)",
                       (role, content, timestamp()))
            db.execute("DELETE FROM dashboard_chat WHERE id NOT IN (SELECT id FROM dashboard_chat ORDER BY id DESC LIMIT 160)")

    def clear_chat(self):
        with self.queue.worker_lock(), self.queue.connect() as db:
            db.execute("DELETE FROM dashboard_chat")

    def voice_client(self):
        if str(ROOT.parent) not in sys.path:
            sys.path.insert(0, str(ROOT.parent))
        from desktop_agent.companion_client import CompanionClient
        host = os.getenv("EVA_COMPANION_HOST", "127.0.0.1")
        if host in {"0.0.0.0", "localhost"}:
            host = "127.0.0.1"
        try:
            socket.inet_pton(socket.AF_INET, host)
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as local:
                local.bind((host, 0))
        except OSError:
            raise Failure("Der EVA-Sprachdienst braucht eine Adresse auf demselben Server.") from None
        token = os.getenv("EVA_COMPANION_TOKEN")
        if not token:
            raise Failure("Der EVA-Sprachdienst ist noch nicht eingerichtet.")
        return CompanionClient(f"http://{host}:{int(os.getenv('EVA_COMPANION_PORT', '8766'))}", token)

    def voice_status(self):
        try:
            info = self.voice_client().status()
            return {"available": bool(info.get("audio_streaming")), "connected": True}
        except (Failure, OSError, ValueError, RuntimeError):
            return {"available": False, "connected": False}

    def chat(self, message):
        recent = self.chat_history()[-12:]
        history = [{"role": row["role"], "content": row["content"][:1600]} for row in recent]
        if self.eva_events is None:
            return self.voice_client().stream_events(message, history, None)
        if str(ROOT.parent) not in sys.path:
            sys.path.insert(0, str(ROOT.parent))
        from desktop_agent.companion_protocol import DEFAULT_MODEL, prepare_turn, validate_payload
        payload = prepare_turn(validate_payload({"mode": "chat", "message": message, "history": history}))
        model = os.getenv("EVA_COMPANION_CHAT_MODEL", os.getenv("EVA_MODEL", DEFAULT_MODEL))
        return self.eva_events("http://127.0.0.1:11434", model, payload)

    def journal(self):
        return command(["/usr/bin/journalctl", "--user", "-u", "coding-agent-worker.service",
                        "-u", MANUAL_UNIT, "-n", "50", "--no-pager", "-o", "short-iso"], seconds=7).decode(errors="replace")
