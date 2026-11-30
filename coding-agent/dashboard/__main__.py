import argparse
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import os
from pathlib import Path
import re
import sys
from threading import Event, Thread
import urllib.error
import urllib.parse

from orchestrator.process import Failure
from orchestrator.settings import ROOT, load

from .control import Dashboard, number, required_text

ASSETS = {"index.html": "text/html; charset=utf-8", "app.js": "text/javascript; charset=utf-8",
          "style.css": "text/css; charset=utf-8", "repositories.js": "text/javascript; charset=utf-8",
          "voice.js": "text/javascript; charset=utf-8", "ideas.js": "text/javascript; charset=utf-8",
          "learning.js": "text/javascript; charset=utf-8", "learning.css": "text/css; charset=utf-8"}
PUBLIC = Path(__file__).resolve().parent / "web"
COOKIE = "eva_dashboard"
JOB_URL = re.compile(r"/api/jobs/([1-9][0-9]{0,9})(?:/files/([a-zA-Z0-9.-]+))?")
MISSION_URL = re.compile(r"/api/learning/missions/([1-9][0-9]{0,9})")
CSP = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"


class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Handler(BaseHTTPRequestHandler):
    timeout = 20

    @property
    def app(self):
        return self.server.app

    def log_message(self, *_args):
        # Never put job text, chat history or access codes in the HTTP journal.
        pass

    def headers_for(self, status, content_type, *, length=None, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Connection", "close")
        if length is not None:
            self.send_header("Content-Length", str(length))
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.close_connection = True

    def respond(self, status, data, *, content_type="application/json; charset=utf-8", extra=None):
        if isinstance(data, bytes):
            body = data
        else:
            body = json.dumps(data, ensure_ascii=False).encode()
        self.headers_for(status, content_type, length=len(body), extra=extra)
        self.wfile.write(body)

    def session(self):
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
        except CookieError:
            return None
        return cookies[COOKIE].value[:150] if COOKIE in cookies else None

    def cookie(self, session, max_age):
        parts = [f"{COOKIE}={session}", "Path=/", "HttpOnly", "SameSite=Strict", f"Max-Age={max_age}"]
        if self.app.secure:
            parts.append("Secure")
        return {"Set-Cookie": "; ".join(parts)}

    def body(self):
        if self.headers.get("Transfer-Encoding") or self.headers.get_content_type() != "application/json":
            raise HttpError(415, "Erwartet wird eine JSON-Anfrage.")
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= 65_536:
            raise HttpError(413, "Die Anfrage ist leer oder zu groß.")
        data = json.loads(self.rfile.read(length))
        if not isinstance(data, dict):
            raise HttpError(400, "Erwartet wird ein JSON-Objekt.")
        return data

    def do_GET(self):
        self.dispatch(self.get)

    def do_POST(self):
        self.dispatch(self.post)

    def dispatch(self, action):
        try:
            if self.headers.get("Host", "").lower() != self.app.host.lower():
                raise HttpError(400, "Öffne das Dashboard unter seiner konfigurierten Adresse.")
            path = urllib.parse.urlsplit(self.path).path
            action(path)
        except HttpError as exc:
            self.respond(exc.status, {"error": str(exc)})
        except FileNotFoundError:
            self.respond(404, {"error": "Die Datei oder Adresse wurde nicht gefunden."})
        except (ValueError, KeyError, TypeError) as exc:
            self.respond(400, {"error": str(exc)})
        except Failure as exc:
            message = str(exc)
            if message == "A worker is already running.":
                message = "Ein Coding-Auftrag oder ein EVA-Chat läuft gerade."
            self.respond(409, {"error": message})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except (OSError, urllib.error.URLError):
            self.respond(502, {"error": "Der lokale Dienst ist gerade nicht erreichbar."})

    def require_auth(self):
        if not self.app.authenticated(self.session()):
            raise HttpError(401, "Melde dich mit deinem Dashboard-Zugangscode an.")

    def get(self, path):
        assets = {"/": "index.html", **{"/" + name: name for name in ASSETS if name != "index.html"}}
        if path in assets:
            name = assets[path]
            self.respond(200, (PUBLIC / name).read_bytes(), content_type=ASSETS[name])
            return
        if path == "/api/session":
            self.respond(200, {"authenticated": self.app.authenticated(self.session()), "instance": self.app.instance_id})
            return
        self.require_auth()
        if path == "/api/state":
            self.respond(200, self.app.status())
        elif path == "/api/chat":
            self.respond(200, {"messages": self.app.chat_history()})
        elif path == "/api/voice":
            self.respond(200, self.app.voice_status())
        elif path == "/api/repositories":
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            self.respond(200, self.app.repositories.listing(refresh=query.get("refresh") == ["1"]))
        elif path == "/api/ideas":
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query, max_num_fields=3)
            self.respond(200, self.app.ideas.state(
                query.get("repo", [None])[0], unassigned=query.get("unassigned") == ["1"],
            ))
        elif path == "/api/learning":
            self.respond(200, self.app.learning.state())
        elif path == "/api/learning/repositories":
            self.respond(200, self.app.learning.library())
        elif match := MISSION_URL.fullmatch(path):
            self.respond(200, self.app.learning.mission(int(match[1])))
        elif path == "/api/repository":
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query, max_num_fields=6)
            self.respond(200, self.app.repositories.view(query.get("repo", [""])[0],
                         query.get("branch", [""])[0], query.get("path", [""])[0]))
        elif path == "/api/journal":
            self.respond(200, {"log": self.app.journal()})
        elif path == "/api/estimate":
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            self.respond(200, self.app.estimate(query.get("effort", ["medium"])[0]))
        elif match := JOB_URL.fullmatch(path):
            job, name = match.groups()
            jobid = number(int(job))
            if name:
                self.respond(200, self.app.download(jobid, name), content_type="application/octet-stream",
                             extra={"Content-Disposition": f'attachment; filename="{name}"'})
            else:
                self.respond(200, self.app.job_details(jobid))
        else:
            raise FileNotFoundError

    def post(self, path):
        if self.headers.get("Origin") != self.app.origin:
            raise HttpError(403, "Die Anfrage stammt nicht vom Dashboard.")
        data = self.body()
        if path == "/api/login":
            session = self.app.login(data.get("code"))
            if not session:
                raise HttpError(401, "Der Zugangscode ist ungültig.")
            self.respond(200, {"authenticated": True}, extra=self.cookie(session, 43200))
            return
        self.require_auth()
        if path == "/api/logout":
            self.app.logout(self.session())
            self.respond(200, {"authenticated": False}, extra=self.cookie("", 0))
        elif path == "/api/jobs":
            self.respond(201, self.app.create_job(data))
        elif path == "/api/run":
            self.respond(202, self.app.start(data.get("job")))
        elif path == "/api/cancel":
            self.app.queue.cancel(number(data.get("job")))
            self.respond(200, {"ok": True})
        elif path == "/api/retry":
            self.app.queue.retry(number(data.get("job")))
            self.respond(200, {"ok": True})
        elif path == "/api/timer":
            self.respond(200, self.app.set_timer(data.get("enabled")))
        elif path == "/api/dashboard/restart":
            self.respond(202, self.app.restart())
        elif path == "/api/schedule":
            self.respond(200, self.app.set_schedule(data))
        elif path == "/api/projects":
            self.respond(200, self.app.add_project(data))
        elif path == "/api/repositories":
            self.respond(201, self.app.repositories.create(data))
        elif path == "/api/branches":
            self.respond(201, self.app.repositories.create_branch(data))
        elif path == "/api/github-token":
            self.respond(200, self.app.repositories.set_token(data))
        elif path == "/api/ideas":
            self.respond(201, self.app.ideas.add(data))
        elif path == "/api/ideas/update":
            self.respond(200, self.app.ideas.update(data))
        elif path == "/api/ideas/scan":
            self.respond(202, self.app.ideas.start())
        elif path == "/api/learning/goals":
            self.respond(200, self.app.learning.save_goals(data))
        elif path == "/api/learning/missions":
            self.respond(201, self.app.learning.start(data))
        elif path == "/api/learning/submit":
            self.respond(200, self.app.learning.submit(data))
        elif path == "/api/learning/mentor":
            self.respond(200, self.app.learning.mentor(data))
        elif path == "/api/learning/repositories":
            self.respond(200, self.app.learning.sources.toggle(data))
        elif path == "/api/learning/sync":
            self.respond(202, self.app.learning.sources.start())
        elif path == "/api/runtime":
            self.respond(200, self.app.set_runtime(data))
        elif path == "/api/chat":
            self.stream_chat(required_text(data.get("message"), 4000, "Nachricht"))
        elif path == "/api/chat/clear":
            self.app.clear_chat()
            self.respond(200, {"ok": True})
        else:
            raise FileNotFoundError

    def stream_event(self, item):
        self.wfile.write(json.dumps(item, ensure_ascii=False).encode() + b"\n")
        self.wfile.flush()

    def stream_chat(self, message):
        with self.app.model_lock("chat"):
            events = None
            try:
                events = self.app.chat(message)
                self.app.chat_add("user", message)
                self.headers_for(200, "application/x-ndjson; charset=utf-8")
                parts = []
                try:
                    for event in events:
                        kind = event.get("type")
                        if kind == "delta":
                            parts.append(event["text"])
                            self.stream_event(event)
                        elif kind == "audio":
                            self.stream_event({key: event[key] for key in
                                               ("type", "pcm", "sample_rate", "volume") if key in event})
                        elif kind in {"audio_end", "audio_error"}:
                            self.stream_event({"type": kind})
                        elif kind == "done":
                            reply = "".join(parts)
                            if not reply.strip():
                                raise ValueError("EVA returned an empty reply.")
                            self.app.chat_add("assistant", reply[:24_000])
                            self.stream_event(event)
                            return
                    raise RuntimeError("EVA disconnected.")
                except (OSError, ValueError, RuntimeError, urllib.error.URLError):
                    self.stream_event({"type": "error", "error": "EVA konnte die Antwort nicht abschließen."})
            finally:
                close = getattr(events, "close", None)
                if close:
                    close()


class Server(ThreadingHTTPServer):
    daemon_threads = True


def sync_learning_sources(sources, stop):
    while not stop.wait(3600):
        sources.start(periodic=True)


def main():
    parser = argparse.ArgumentParser(description="Private EVA Coding-Dashboard")
    parser.add_argument("--host", default=os.getenv("EVA_DASHBOARD_BIND", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=8784)
    parser.add_argument("--origin", default=os.getenv("EVA_DASHBOARD_ORIGIN", "http://127.0.0.1:8784"))
    parser.add_argument("--config")
    parser.add_argument("--state")
    parser.add_argument("--env-file", type=Path, default=ROOT.parent / ".env")
    args = parser.parse_args()
    address = ipaddress.ip_address(args.host)
    if address.version != 4 or not (address.is_loopback or address in ipaddress.ip_network("100.64.0.0/10")):
        parser.error("The dashboard must bind to loopback or the private Tailscale interface.")
    origin = urllib.parse.urlsplit(args.origin)
    if (origin.scheme not in {"http", "https"} or not origin.hostname or origin.username or origin.password
            or origin.path or origin.query or origin.fragment or origin.netloc != origin.netloc.lower()):
        parser.error("The origin must be a normalized HTTP(S) origin without a path.")
    if str(ROOT.parent) not in sys.path:
        sys.path.insert(0, str(ROOT.parent))
    from core.env_loader import load_env_file
    load_env_file(args.env_file)
    settings = load(args.config, args.state)
    with Server((args.host, args.port), Handler) as server:
        server.app = Dashboard(settings, args.origin)
        stop = Event()
        Thread(target=sync_learning_sources, args=(server.app.learning.sources, stop),
               name="eva-learning-schedule", daemon=True).start()
        print(f"EVA Dashboard bereit unter {args.origin}", flush=True)
        try:
            server.serve_forever()
        finally:
            stop.set()


if __name__ == "__main__":
    main()
