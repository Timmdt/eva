import base64
from datetime import datetime, timezone
from http.client import HTTPConnection
from io import BytesIO
import json
from pathlib import Path
from stat import S_IMODE
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
from zipfile import ZipFile

from dashboard.__main__ import Handler, Server
from dashboard.control import Dashboard
from dashboard.learning import today
from dashboard.learning_path import LEVELS, PATH_CURRICULUM, local_date
from dashboard.learning_sources import python_explanation
from orchestrator.process import Failure, JobCancelled
from orchestrator.repository import Repository, git
from orchestrator.settings import LOCAL_REPO, load


class DashboardTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix="dashboard-test-")
        self.addCleanup(self.temp.cleanup)
        self.settings = load(state=self.temp.name)
        self.server = Server(("127.0.0.1", 0), Handler)
        self.origin = f"http://127.0.0.1:{self.server.server_port}"
        self.app = self.server.app = Dashboard(self.settings, self.origin, eva_events=self.eva_events)
        self.thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.1})
        self.thread.start()
        self.addCleanup(self.stop_server)
        self.session_cookie = ""

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    @staticmethod
    def eva_events(url, model, payload):
        yield {"type": "delta", "text": "EVA-Testantwort"}
        yield {"type": "audio", "pcm": "AAABAA==", "sample_rate": 24000, "volume": 0.8}
        yield {"type": "audio_end"}
        yield {"type": "done"}

    def request(self, path, data=None, origin=None):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        hdr = {"Cookie": self.session_cookie} if self.session_cookie else {}
        try:
            if data is None:
                conn.request("GET", path, headers=hdr)
            else:
                hdr.update({"Content-Type": "application/json", "Origin": origin or self.origin})
                conn.request("POST", path, body=json.dumps(data), headers=hdr)
            response = conn.getresponse()
            return response.status, response.headers, response.read()
        finally:
            conn.close()

    def login(self):
        code = (self.settings.state / "dashboard-access").read_text().strip()
        status, headers, _ = self.request("/api/login", {"code": code})
        self.assertEqual(status, 200)
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        self.assertIn("SameSite=Strict", headers["Set-Cookie"])
        self.session_cookie = headers["Set-Cookie"].split(";")[0]

    def test_login_csrf_tasks_settings_and_logout(self):
        self.assertEqual(self.request("/api/jobs/1")[0], 401)
        self.login()
        draft = {"repo": LOCAL_REPO, "title": "Dashboard-Test", "instructions": "Create a file.", "effort": "small"}
        self.assertEqual(self.request("/api/jobs", draft, "https://foreign.invalid")[0], 403)
        status, _, payload = self.request("/api/jobs", draft)
        self.assertEqual(status, 201)
        job = json.loads(payload)["id"]
        detail = json.loads(self.request(f"/api/jobs/{job}")[2])
        self.assertEqual((detail["state"], detail["estimate"]["minutes"]), ("pending", [5, 15]))
        self.assertEqual(self.request("/api/cancel", {"job": job})[0], 200)
        self.assertEqual(self.app.queue.get(job)["state"], "cancelled")
        self.assertEqual(self.request("/api/retry", {"job": job})[0], 200)
        self.assertEqual(self.app.queue.get(job)["state"], "pending")
        self.assertEqual(self.request("/api/schedule", {"start": "21:00", "end": "06:00", "timezone": "UTC"})[0], 200)
        self.assertEqual(load(state=self.temp.name).schedule["start"], "21:00")
        self.assertEqual(self.request("/api/logout", {})[0], 200)
        self.assertEqual(self.request(f"/api/jobs/{job}")[0], 401)

    def test_dashboard_restart_requires_session_and_restarts_only_the_dashboard(self):
        path = "/api/dashboard/restart"
        with patch("dashboard.control.command") as command:
            self.assertEqual(self.request(path, {})[0], 401)
            self.login()
            self.assertEqual(self.request(path, {}, "https://foreign.invalid")[0], 403)
            self.assertEqual(self.request(path)[0], 404)
            command.assert_not_called()
            status, _, body = self.request(path, {"unit": "coding-agent-worker.service"})
            self.assertEqual(status, 202)
            session = json.loads(self.request("/api/session")[2])
            self.assertTrue(session["authenticated"])
            self.assertEqual(json.loads(body), {"instance": session["instance"]})
            command.assert_called_once()
            self.assertEqual(command.call_args.args[0][-3:], ["--no-block", "restart", "coding-agent-dashboard.service"])
            command.side_effect = Failure("systemd unavailable")
            self.assertEqual(self.request(path, {})[0], 409)

    def test_chat_persistence_and_worker_lock(self):
        self.login()
        with self.app.queue.worker_lock():
            self.assertEqual(self.request("/api/chat", {"message": "Nicht parallel"})[0], 409)
        status, _, output = self.request("/api/chat", {"message": "Hallo, EVA"})
        self.assertEqual(status, 200)
        self.assertIn("EVA-Testantwort".encode(), output)
        events = [json.loads(line) for line in output.splitlines()]
        self.assertEqual([event["type"] for event in events], ["delta", "audio", "audio_end", "done"])
        self.assertEqual(events[1]["sample_rate"], 24000)
        messages = json.loads(self.request("/api/chat")[2])["messages"]
        self.assertEqual([row["role"] for row in messages], ["user", "assistant"])

    def test_local_repo_branch_preview_and_worker_fetch(self):
        self.assertEqual(self.request("/api/repositories")[0], 401)
        self.login()
        config = {"target": "local", "name": "new-project", "description": "Test", "base": "trunk"}
        self.assertEqual(self.request("/api/repositories", config, "https://foreign.invalid")[0], 403)
        self.assertEqual(self.request("/api/repositories", config)[0], 201)
        self.assertEqual(self.request("/api/repositories", config)[0], 409)
        branch = {"repo": "local/new-project", "base": "trunk", "branch": "feat/sample"}
        self.assertEqual(self.request("/api/branches", branch)[0], 201)
        self.assertEqual(self.request("/api/branches", branch)[0], 409)
        url = "/api/repository?" + urlencode({"repo": branch["repo"], "branch": branch["branch"], "path": "README.md"})
        status, _, output = self.request(url)
        self.assertEqual(status, 200)
        content = json.loads(output)
        self.assertEqual(content["branches"], ["feat/sample", "trunk"])
        self.assertIn("Test", content["file"]["text"])
        self.assertEqual(self.request(url + "/../../dashboard-access")[0], 409)
        self.assertEqual(self.request("/api/jobs", {"repo": branch["repo"], "base": "nonexistent", "instructions": "Test"})[0], 400)
        status, _, output = self.request("/api/jobs", {"repo": branch["repo"], "base": branch["branch"], "instructions": "Test"})
        self.assertEqual(status, 201)
        job = self.app.queue.claim(json.loads(output)["id"])
        folder = self.settings.state / "attempt"
        folder.mkdir()
        worker = Repository(load(state=self.temp.name), job, folder)
        self.assertEqual(len(worker.fetch(30)), 40)
        self.assertEqual(worker.base_name, "feat/sample")

    def test_github_writes_require_separate_token_and_use_verified_base(self):
        self.login()
        new = {"target": "github", "name": "demo", "owner": "Team", "private": True}
        self.assertEqual(self.request("/api/repositories", new)[0], 409)
        fake = "github_pat_example_token_for_test"
        with patch.object(self.app.repositories, "github") as github:
            github.return_value = {"login": "test"}
            self.assertEqual(self.request("/api/github-token", {"mode": "write", "token": fake})[0], 200)
            token = self.settings.state / "github-write-token"
            self.assertEqual(S_IMODE(token.stat().st_mode), 0o600)
            self.assertFalse((self.settings.state / "github-token").exists())
            self.assertNotIn(fake.encode(), self.request("/api/repositories")[2])
            github.return_value = {"full_name": "Team/demo", "default_branch": "main", "private": True}
            self.assertEqual(self.request("/api/repositories", new)[0], 201)
            self.assertEqual(github.call_args.args, ("/orgs/Team/repos",))
            self.assertTrue(github.call_args.kwargs["data"]["private"])
            branch = {"repo": "Team/demo", "base": "main", "branch": "feat/sample"}
            github.side_effect = [{"ref": "refs/heads/main", "object": {"sha": "1" * 40}}, {}]
            self.assertEqual(self.request("/api/branches", branch)[0], 201)
            self.assertEqual(github.call_args.args, ("/repos/team/demo/git/refs",))
            self.assertEqual(github.call_args.kwargs["data"], {"ref": "refs/heads/feat/sample", "sha": "1" * 40})
            github.reset_mock()
            self.assertEqual(self.request("/api/branches", {**branch, "branch": "feat/../oops"})[0], 400)
            github.assert_not_called()
        self.assertEqual(self.request("/api/github-token", {"mode": "write", "token": ""})[0], 200)
        self.assertFalse(token.exists())

    def test_idea_board_survives_new_session_and_awards_once(self):
        self.assertEqual(self.request("/api/ideas")[0], 401)
        self.login()
        idea = {"title": "Spiel um Speicherstände erweitern", "repo": LOCAL_REPO, "detail": "Disk testen"}
        self.assertEqual(self.request("/api/ideas", idea, "https://foreign.invalid")[0], 403)
        status, _, out = self.request("/api/ideas", idea)
        self.assertEqual(status, 201)
        item = json.loads(out)["id"]
        self.assertEqual(self.request("/api/ideas/update", {"id": item, "status": "doing", "notes": "Save-State"})[0], 200)
        for status, reward in [("done", 25), ("doing", 0), ("done", 0)]:
            self.assertEqual(json.loads(self.request("/api/ideas/update", {"id": item, "status": status})[2])["earned"], reward)
        reloaded = Dashboard(self.settings, self.origin, eva_events=self.eva_events).ideas.state(LOCAL_REPO)
        self.assertEqual(reloaded["entries"][0]["status"], "done")
        self.assertEqual(reloaded["entries"][0]["notes"], "Save-State")
        self.assertEqual(reloaded["progress"]["xp"], 25)
        self.assertEqual(self.app.ideas.state("local/other")["entries"], [])

    def test_scan_tracks_real_git_changes_and_only_reanalyzes_changed_head(self):
        self.login()

        def scan():
            self.assertEqual(self.request("/api/ideas/scan", {})[0], 202)
            end = monotonic() + 3
            while self.app.ideas.state()["scan"] and monotonic() < end:
                sleep(.02)
            result = self.app.ideas.state()
            self.assertIsNone(result["scan"])
            return result

        with patch("dashboard.ideas.model_answer", return_value=(
            "Projektzusammenfassung", [("Prototyp", "Schreibe einen Test")],
        )) as model:
            first = scan()
            self.assertEqual(first["last_scan"]["analyzed"], 1)
            self.assertEqual(first["entries"][0]["source"], "ai")
            self.assertFalse(first["commits"][0]["is_new"])
            self.assertEqual(scan()["last_scan"]["analyzed"], 0)
            local, _ = self.app.repositories.local(LOCAL_REPO)
            (local / "feature.py").write_text("feature = True\n")
            git(local, "add", "--", "feature.py")
            git(local, "commit", "-m", "Neue Funktion")
            updated = scan()
            self.assertEqual(updated["last_scan"]["analyzed"], 1)
            self.assertEqual(len(updated["entries"]), 1)
            self.assertEqual(model.call_count, 2)
        found = next(commit for commit in updated["commits"] if commit["subject"] == "Neue Funktion")
        self.assertTrue(found["is_new"])
        self.assertEqual(updated["repositories"][0]["files"], ["feature.py"])

    def test_idea_project_views_and_reassignment_preserve_progress(self):
        self.login()
        own = json.loads(self.request("/api/ideas", {"title": "Eigener Entwurf"})[2])["id"]
        other = json.loads(self.request("/api/ideas", {"title": "Andere Idee", "repo": "Demo/Other"})[2])["id"]
        self.assertEqual(self.request("/api/ideas/update", {"id": own, "status": "done", "notes": "Projekt-Notiz"})[0], 200)
        unassigned = json.loads(self.request("/api/ideas?unassigned=1")[2])
        self.assertEqual([item["id"] for item in unassigned["entries"]], [own])
        self.assertEqual(unassigned["jobs"], [])
        self.assertEqual(self.request("/api/ideas?repo=demo%2Fother&unassigned=1")[0], 400)
        self.assertEqual(self.request("/api/ideas/update", {"id": own, "repo": "Demo/First"})[0], 200)
        project = json.loads(self.request("/api/ideas?repo=Demo%2FFirst")[2])
        self.assertEqual([item["id"] for item in project["entries"]], [own])
        self.assertEqual(project["entries"][0]["status"], "done")
        self.assertEqual(project["entries"][0]["notes"], "Projekt-Notiz")
        self.assertEqual(project["progress"]["xp"], 25)
        self.assertEqual({(row["repo"], row["count"]) for row in project["projects"]}, {("demo/first", 1), ("demo/other", 1)})
        self.assertEqual(self.app.ideas.state("demo/other")["entries"][0]["id"], other)
        self.assertEqual(self.app.ideas.state(unassigned=True)["entries"], [])

    def test_followup_preserves_commit_and_zip_export(self):
        self.login()
        jobid = self.app.create_job({"repo": LOCAL_REPO, "instructions": "Test"})["id"]
        current = self.app.queue.claim(jobid)
        folder = self.settings.state / "first"
        folder.mkdir()
        repository = Repository(self.settings, current, folder)
        base = repository.fetch(30)
        tree = git(repository.path, "rev-parse", base + "^{tree}").decode().strip()
        commit = repository.create_commit(tree, base)
        repository.save_branch(commit)
        self.app.queue.finish(jobid, "ready", {"commit": commit})
        status, _, archive = self.request(f"/api/jobs/{jobid}/files/source.zip")
        self.assertEqual(status, 200)
        self.assertIn("README.md", ZipFile(BytesIO(archive)).namelist())
        self.assertEqual(self.request(f"/api/jobs/{jobid}/files/../../dashboard-access")[0], 404)
        follow = self.app.create_job({"repo": LOCAL_REPO, "instructions": "Follow-up", "parent": jobid})["id"]
        child = self.app.queue.claim(follow)
        folder2 = Path(self.temp.name) / "child"
        folder2.mkdir()
        self.assertEqual(Repository(self.settings, child, folder2).fetch(30), commit)
        self.app.queue.cancel(follow)
        with self.assertRaises(JobCancelled):
            self.app.queue.check_cancelled(follow)

    def test_start_passes_isolated_configuration_to_worker(self):
        job = self.app.create_job({"repo": LOCAL_REPO, "instructions": "Test"})["id"]
        with patch("dashboard.control.command") as run:
            self.app.start(job)
        args = run.call_args.args[0]
        self.assertEqual(args[-2:], ["--job", str(job)])
        self.assertEqual(args[args.index("--state") + 1], self.temp.name)

    def test_runtime_changes_use_installed_model_digest_and_keep_local_port(self):
        self.login()
        choice = {"model": "qwen3:4b", "attempts": 2, "attempt_minutes": 45, "request_minutes": 18}
        with patch.object(self.app, "installed_models", return_value=[{"name": "qwen3:4b", "digest": "a" * 64}]):
            self.assertEqual(self.request("/api/runtime", {**choice, "model": "model:cloud"})[0], 400)
            self.assertEqual(self.request("/api/runtime", choice)[0], 200)
        saved = load(state=self.temp.name)
        self.assertEqual(saved.model["name"], "qwen3:4b")
        self.assertEqual(saved.model["digest"], "a" * 64)
        self.assertEqual(saved.model["port"], self.settings.model["port"])
        self.assertEqual(saved.worker["attempt_seconds"], 45 * 60)

    def test_learning_uses_dashboard_auth_and_records_each_success_once(self):
        self.assertEqual(self.request("/api/learning")[0], 401)
        self.login()
        self.assertEqual(self.request("/api/learning/missions", {"kind": "daily"}, "https://foreign.invalid")[0], 403)
        overview = json.loads(self.request("/api/learning")[2])
        self.assertEqual(set(overview["languages"]), {"python", "javascript", "php", "java"})
        self.assertEqual(self.request("/api/learning/goals", {**overview["goals"], "weights": {"python": 99}})[0], 400)
        goals = {**overview["goals"], "weights": {"python": 100, "javascript": 0, "php": 0, "java": 0},
                 "duration": 5, "modes": ["fix"]}
        self.assertEqual(self.request("/api/learning/goals", goals)[0], 200)
        start = "/api/learning/missions"
        daily = json.loads(self.request(start, {"kind": "daily"})[2])["id"]
        self.assertEqual(json.loads(self.request(start, {"kind": "daily"})[2])["id"], daily)
        planned = json.loads(self.request(f"{start}/{daily}")[2])
        self.assertEqual(planned["mode"], "fix")
        self.assertTrue(planned["example"])
        key = "path:python:variable:debug"
        mission = json.loads(self.request(start, {"kind": "extra", "key": key})[2])["id"]
        lesson = json.loads(self.request(f"{start}/{mission}")[2])
        self.assertNotIn("cases", lesson)
        self.assertNotIn("rubric", lesson)
        self.assertIn("punkte = 1", lesson["starter"])
        fail = {"passed": False, "total": 3, "passed_tests": 0, "feedback": "Prüfe den Ausdruck.", "output": ""}
        good = {"passed": True, "total": 3, "passed_tests": 3, "feedback": "Alle Tests bestanden.", "output": ""}
        submit = "/api/learning/submit"
        answer = {"id": mission, "answer": "def solve():\n    punkte = 2\n    return punkte"}
        with patch.object(self.app.learning.runner, "check", side_effect=[fail, good]) as check:
            wrong = json.loads(self.request(submit, answer)[2])
            correct = json.loads(self.request(submit, answer)[2])
            repeat = json.loads(self.request(submit, answer)[2])
            self.assertEqual(check.call_count, 2)
        self.assertEqual((wrong["earned"], correct["earned"], repeat["earned"]), (0, 15, 0))
        read = json.loads(self.request(f"{start}/{mission}")[2])
        self.assertEqual(read["result"]["feedback"], ["Alle Tests bestanden."])
        again = json.loads(self.request(start, {"kind": "extra", "key": key})[2])["id"]
        with patch.object(self.app.learning.runner, "check", return_value=good):
            retake = json.loads(self.request(submit, {**answer, "id": again})[2])
        self.assertTrue(retake["passed"])
        self.assertEqual(retake["earned"], 0)
        reloaded = Dashboard(self.settings, self.origin, eva_events=self.eva_events).learning.state()
        self.assertEqual(reloaded["progress"]["xp"], 15)
        self.assertEqual(reloaded["progress"]["week"], 1)
        self.assertEqual(reloaded["skills"][0]["passed"], 1)

    def test_learning_mentor_bounds_feedback_and_never_sends_to_external_service(self):
        self.login()
        key = "path:python:variable:build"
        mission = json.loads(self.request("/api/learning/missions", {"key": key})[2])["id"]
        draft = "def solve(value):\n    return value"
        with patch("dashboard.learning.ollama_request", return_value={"message": {"content": json.dumps({
            "feedback": ["Eine Frage? Richtig. Gut. Klar. Konkret. Weiter. Zu viel."],
        })}}) as mentor:
            feedback = json.loads(self.request("/api/learning/mentor", {"id": mission, "adaptive": True, "draft": draft})[2])
        self.assertEqual(feedback["feedback"], ["Richtig.", "Gut.", "Klar.", "Konkret.", "Weiter."])
        self.assertEqual(mentor.call_args.args, (self.settings.model["port"], "/api/chat"))
        hint = json.loads(self.request("/api/learning/mentor", {"id": mission, "level": 2})[2])
        self.assertEqual(len(hint["feedback"]), 1)

    def test_learning_replaces_an_unfinished_written_daily_with_a_code_exercise(self):
        self.login()
        start = "/api/learning/missions"
        day = today().isoformat()
        old = {"key": "local:python:increment:explain", "mode": "explain", "title": "Alter Ablauf",
               "prompt": "Was macht diese Funktion?", "starter": "def solve(value):\n    return value + 1"}
        with self.app.queue.connect() as db:
            previous = db.execute("""
                INSERT INTO learning_missions(key,language,topic,title,mode,kind,day,definition,created)
                VALUES(?,?,?,?,?,'daily',?,?,?)
            """, (old["key"], "python", "functions", old["title"], old["mode"], day, json.dumps(old), day)).lastrowid
        existing = json.loads(self.request(f"{start}/{previous}")[2])
        self.assertEqual(existing["mode"], "example")
        self.assertNotIn("?", existing["prompt"])
        self.assertEqual(self.request("/api/learning/submit", {"id": previous, "answer": "Python"})[0], 400)
        fresh = json.loads(self.request(start, {"kind": "daily"})[2])["id"]
        self.assertNotEqual(fresh, previous)
        mission = json.loads(self.request(f"{start}/{fresh}")[2])
        self.assertEqual(mission["mode"], "build")
        self.assertEqual(mission["title"], "Eine Variable ändern")
        self.assertNotEqual(mission["starter"], mission["example"])
        self.assertEqual(json.loads(self.request(f"{start}/{previous}")[2])["kind"], "extra")

    def test_learning_path_requires_independent_evidence_and_preserves_xp(self):
        self.login()
        start = "/api/learning/missions"
        submit = "/api/learning/submit"
        mentor = "/api/learning/mentor"
        progress = lambda: json.loads(self.request("/api/learning")[2])
        self.assertEqual(progress()["goals"]["weights"]["python"], 100)
        self.assertEqual(progress()["goals"]["timezone"], "Europe/Berlin")
        self.assertEqual(self.request(start, {"key": "path:python:repeat:build"})[0], 409)

        def mission(key):
            return json.loads(self.request(start, {"key": "path:python:" + key})[2])["id"]

        good = {"passed": True, "total": 3, "passed_tests": 3, "feedback": "Bestanden", "output": ""}
        with patch.object(self.app.learning.runner, "check", return_value=good):
            initial = mission("variable:build")
            value = json.loads(self.request(submit, {"id": initial, "answer": "def solve(): return 2"})[2])
            self.assertEqual(value["followup"], "path:python:variable-copy:independent")
            independent = mission("variable-copy:independent")
            self.assertNotIn("solution", json.loads(self.request(f"{start}/{independent}")[2]))
            hint = json.loads(self.request(mentor, {"id": independent, "level": 4})[2])
            self.assertIn("def solve", hint["code"])
            assisted = json.loads(self.request(submit, {"id": independent, "answer": hint["code"]})[2])
            self.assertGreater(assisted["earned"], 0)
            self.assertTrue(assisted["assisted"])
            self.assertFalse(progress()["paths"]["python"]["stages"][0]["units"][0]["verified"])
            for key in ("variable-update", "difference", "sequence-order"):
                mid = mission(key + ":independent")
                self.assertEqual(self.request(submit, {"id": mid, "answer": "def solve(value): return value"})[0], 200)
        state = progress()
        self.assertEqual(state["paths"]["python"]["level"], 1)
        self.assertEqual(state["paths"]["java"]["level"], 0)
        self.assertGreater(state["progress"]["xp"], 0)
        self.assertEqual(self.request(start, {"key": "path:python:hours:build"})[0], 201)
        self.assertEqual(Dashboard(self.settings, self.origin).learning.state()["paths"]["python"]["level"], 1)

    def test_learning_written_modes_score_grounded_criteria_and_ask_about_a_gap(self):
        self.login()
        for key in ("name", "username"):
            start = "/api/learning/missions"
            mission = json.loads(self.request(start, {"key": f"path:python:{key}:writing"})[2])["id"]
            detail = json.loads(self.request(f"{start}/{mission}")[2])
            self.assertIn(detail["mode"], {"explain", "architect"})
            sentence = "Die Variable speichert den Namen als Text und gibt ihn an die Anzeige weiter."
            criteria = [{"met": True, "sentence": 1} for _ in detail["criteria"]]
            criteria[-1]["sentence"] = 2
            outcome = {"criteria": criteria, "confidence": "certain", "feedback": ["Der erste Teil passt."],
                       "question": "Wie gelangt der Wert zur Ausgabe?"}
            with patch.object(self.app.learning, "model_response", return_value=outcome):
                result = json.loads(self.request("/api/learning/submit", {"id": mission, "answer": sentence})[2])
                self.assertFalse(result["passed"])
                self.assertTrue(result["question"].endswith("?"))
                self.assertFalse(result["criteria"][-1]["met"])
                criteria[-1]["sentence"] = 1
                outcome["confidence"] = "uncertain"
                uncertain = json.loads(self.request("/api/learning/submit", {"id": mission, "answer": sentence})[2])
                self.assertFalse(uncertain["passed"])
                outcome["confidence"] = "certain"
                self.assertTrue(json.loads(self.request("/api/learning/submit", {"id": mission, "answer": sentence})[2])["passed"])

    def test_learning_path_progresses_to_architecture_in_sequence(self):
        practice = self.app.learning
        good = {"passed": True, "total": 2, "passed_tests": 2, "feedback": "Bestanden", "output": ""}
        reviewed = {"passed": True, "score": 100, "feedback": ["Alle Kriterien erfüllt."]}
        with (patch.object(practice.runner, "check", return_value=good),
              patch.object(practice, "evaluate_writing", return_value=reviewed)):
            for level, (_, units) in enumerate(LEVELS):
                self.assertEqual(practice.state()["paths"]["python"]["level"], level)
                for unit in units:
                    exercise = next(item for item in PATH_CURRICULUM
                                    if item["language"] == "python" and item["unit"] == unit and item.get("independent"))
                    mission = practice.start({"key": exercise["key"]})["id"]
                    result = practice.submit({"id": mission, "answer": "Hier steht eine nachweisbare Erklärung."})
                    self.assertTrue(result["passed"])
        self.assertTrue(practice.state()["paths"]["python"]["complete"])
        self.assertEqual(practice.state()["paths"]["javascript"]["level"], 0)

    def test_learning_day_uses_configured_local_timezone(self):
        utc = datetime(2026, 6, 7, 22, 30, tzinfo=timezone.utc)
        self.assertEqual(local_date(utc, "Europe/Berlin").isoformat(), "2026-06-08")
        self.assertEqual(local_date(utc, "UTC").isoformat(), "2026-06-07")

    def test_learning_repository_requires_private_authorization_and_pins_commit(self):
        self.login()
        repo = "owner/private"
        api = "/api/learning/repositories"
        directory = [{"name": "Owner/Private", "private": True, "description": "Privates Projekt", "base": "main"}]
        root = "/repos/" + repo
        head, tree, blob = ("a" * 40, "b" * 40, "c" * 40)
        visited = []

        def github(path, *, token=None):
            visited.append((path, token))
            if path == root:
                return {"private": True, "default_branch": "main", "pushed_at": "2026-01-01T00:00:00Z"}
            if path == root + "/commits/main":
                return {"sha": head, "commit": {"tree": {"sha": tree}}}
            if path == root + f"/git/trees/{tree}?recursive=1":
                return {"tree": [{"path": name, "type": "blob", "size": 80, "sha": blob, "mode": "100644"}
                                 for name in ("core/math.py", "service/api.py", "config/passwords.py")]}
            if path == root + f"/git/blobs/{blob}":
                return {"encoding": "base64", "content": base64.b64encode(b"def add(left, right):\n    return left + right").decode()}
            self.fail(f"Unexpected GitHub request {path}")

        with (
            patch.object(self.app.repositories, "token", return_value="test-read-token") as token,
            patch.object(self.app.repositories, "listing", return_value={
                "read_connected": True, "warning": "", "source": "live", "repositories": directory,
            }),
            patch.object(self.app.repositories, "github", side_effect=github),
            patch.object(self.app.learning.sources, "start"),
        ):
            self.assertEqual(self.request(api, {"repo": repo, "enabled": True})[0], 400)
            self.assertEqual(self.request(api, {"repo": repo, "enabled": True, "authorize_private": True})[0], 200)
            with self.app.queue.connect() as db:
                row = db.execute("SELECT * FROM learning_sources WHERE repo=?", (repo,)).fetchone()
                snapshot = self.app.learning.sources.scan(row, "test-read-token")
                db.execute("UPDATE learning_sources SET snapshot=? WHERE repo=?", (json.dumps(snapshot), repo))
            self.assertIn("core/math.py", snapshot["paths"])
            self.assertNotIn("config/passwords.py", snapshot["paths"])
            hub = json.loads(self.request(api)[2])
            exercise = next(item for item in hub["missions"] if item["mode"] == "fix")
            self.assertEqual(exercise["source"]["commit"], head)
            self.assertNotIn("starter", exercise)
            self.assertNotIn("test-read-token", json.dumps(hub))
            mission = json.loads(self.request("/api/learning/missions", {"key": exercise["key"]})[2])["id"]
            local = json.loads(self.request(f"/api/learning/missions/{mission}")[2])
            self.assertNotIn("left", local["starter"])
            token.return_value = "replacement-token"
            self.assertEqual(self.request(f"/api/learning/missions/{mission}")[0], 409)
            self.assertEqual(json.loads(self.request(api)[2])["missions"], [])
        self.assertIsNone(visited[0][1])
        self.assertTrue(all(entry[1] == "test-read-token" for entry in visited[1:]))

    def test_learning_source_explanation_replaces_free_text_and_source_identifiers(self):
        code = 'def private_function(customer):\n    greeting = "Internal customer note"\n    return greeting if customer else ""\n'
        exercise = python_explanation("owner/project", "a" * 40, "core/math.py", code)
        self.assertEqual(exercise["mode"], "example")
        for value in ("private_function", "customer", "greeting", "Internal customer note"):
            self.assertNotIn(value, exercise["starter"])
        self.assertIn("return", exercise["starter"])
