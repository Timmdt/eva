from contextlib import contextmanager
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import socket
import tarfile
import tempfile
from threading import Thread
from time import monotonic
import unittest
from unittest.mock import patch

from orchestrator.broker import broker
from orchestrator.night_gpu import unload_models
from orchestrator.process import Failure, capture
from orchestrator.queue import Queue
from orchestrator.repository import Repository, make_fixture, safe_path
from orchestrator.runner import recover, run, write_json
from orchestrator.settings import SMOKE_REPO, load


class TempState(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="coding-agent-test-")
        self.addCleanup(temp.cleanup)
        self.settings = load(state=temp.name)
        self.queue = Queue(self.settings.state)

    def task(self):
        job = self.queue.add(SMOKE_REPO, None, "Fixture", "Fix the behavior")
        return self.queue.claim(job)

    def test_queue_restarts_and_limits_attempts(self):
        class Cleanup:
            cleaned = []

            def cleanup(self, name):
                self.cleaned.append(name)

        job = self.task()
        docker = Cleanup()
        recover(self.settings, Queue(self.settings.state), docker, [job])
        task = self.queue.get(job["id"])
        self.assertEqual(task["state"], "pending")
        self.assertEqual(task["assessment"]["verdict"], "interrupted")
        self.assertEqual(docker.cleaned, ["coding-agent-1-1"])

        job = self.queue.claim(job["id"])
        recover(self.settings, self.queue, docker, [job])
        self.assertEqual(self.queue.get(job["id"])["state"], "blocked")
        self.queue.retry(job["id"])
        self.assertEqual(self.queue.get(job["id"])["state"], "pending")
        self.assertEqual(self.queue.attempt_limit(job["id"], 2), 4)

    def test_prepared_commit_recovers_without_rerunning(self):
        class Cleanup:
            def cleanup(self, name):
                self.cleaned = name

        job = self.task()
        make_fixture(self.settings.state)
        attempt = self.settings.state / "workspaces/1/attempt-1"
        attempt.mkdir(parents=True)
        repo = Repository(self.settings, job, attempt)
        base = repo.fetch(10)
        repo.save_branch(base)
        write_json(attempt / "report.json", {"verdict": "ready", "commit": base})
        recover(self.settings, self.queue, Cleanup(), [job])
        self.assertEqual(self.queue.get(job["id"])["state"], "ready")

    def test_source_snapshot_and_patch_never_checkout_on_host(self):
        job = self.task()
        make_fixture(self.settings.state)
        attempt = self.settings.state / "workspaces/1/attempt-1"
        attempt.mkdir(parents=True)
        repo = Repository(self.settings, job, attempt)
        base = repo.fetch(10)
        patchfile = attempt / "test.patch"
        patchfile.write_text(
            "diff --git a/calculator.py b/calculator.py\n"
            "--- a/calculator.py\n+++ b/calculator.py\n"
            "@@ -1,2 +1,2 @@\n def add(a, b):\n-    return a - b\n+    return a + b\n"
        )
        tree, files = repo.run_patch(patchfile)
        self.assertEqual(files, ["calculator.py"])
        snapshot = attempt / "source.tar"
        repo.snapshot(tree, snapshot)
        with tarfile.open(snapshot) as tar:
            self.assertEqual(tar.getnames(), ["calculator.py", "test_calculator.py"])
            self.assertIn(b"return a + b", tar.extractfile("calculator.py").read())
        self.assertFalse((repo.path / "calculator.py").exists())
        commit = repo.create_commit(tree, base)
        repo.save_branch(commit)
        self.assertEqual(repo.branch_commit(), commit)

    def test_repo_allowlist_and_sensitive_tree_entries(self):
        for filename in (b"/abs.txt", b"a/../file", b"a/.git/config", b".env", b"key.pem"):
            with self.subTest(filename=filename), self.assertRaises(Failure):
                safe_path(filename)
        self.assertEqual(safe_path(b"docs/.env.example"), "docs/.env.example")

    def test_capture_raises_on_excess_output(self):
        with self.assertRaisesRegex(Failure, "output limit"):
            capture(["/usr/bin/python3", "-c", "print('x' * 1000)"], 10, output_limit=5)

    def test_ollama_only_unloads_selected_running_models(self):
        models = {"eva:4b", "coding:35b"}
        observed = []

        def endpoint(port, path, *, payload=None, timeout):
            self.assertEqual(port, 11434)
            self.assertGreater(timeout, 0)
            if path == "/api/ps":
                return {"models": [{"name": name} for name in models]}
            self.assertEqual(path, "/api/generate")
            observed.append(payload)
            models.remove(payload["model"])
            return {"done": True, "done_reason": "unload"}

        with patch("orchestrator.night_gpu.ollama_request", side_effect=endpoint):
            self.assertEqual(unload_models(11434, monotonic() + 5, only={"coding:35b", "absent"}), {"coding:35b"})
        self.assertEqual(models, {"eva:4b"})
        self.assertEqual(observed, [{"model": "coding:35b", "keep_alive": 0, "stream": False}])

    def test_gpu_reservation_wraps_scheduled_tasks_only(self):
        events = []

        @contextmanager
        def reservation(settings, deadline):
            events.append("pause")
            try:
                yield
            finally:
                events.append("resume")

        def finish_task(settings, queue, docker, job, model, seconds):
            events.append("job")
            queue.finish(job["id"], "ready", {})

        with (
            patch("orchestrator.runner.Docker"),
            patch("orchestrator.runner.model_metadata", return_value={}),
            patch("orchestrator.runner.night_gpu", side_effect=reservation),
            patch("orchestrator.runner.run_job", side_effect=finish_task),
            patch.object(type(self.settings), "window_seconds", return_value=0) as schedule,
        ):
            run(self.settings, self.queue)
            self.queue.add(SMOKE_REPO, None, "Scheduled task", "Fixture")
            run(self.settings, self.queue)
            self.assertEqual(events, [])
            schedule.return_value = 3600
            run(self.settings, self.queue)
            self.assertEqual(events, ["pause", "job", "resume"])
            run(self.settings, self.queue)
            self.queue.add(SMOKE_REPO, None, "Manual task", "Fixture")
            run(self.settings, self.queue, anytime=True)
            self.assertEqual(events, ["pause", "job", "resume", "job"])

    def test_broker_only_forwards_bounded_local_completion(self):
        observed = []

        class MockOllama(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                observed.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                data = b'{"usage":{"prompt_tokens":10,"completion_tokens":3}}'
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        class Client(http.client.HTTPConnection):
            def connect(self):
                self.sock = socket.socket(socket.AF_UNIX)
                self.sock.connect(str(path))

        settings = self.settings
        path = settings.state / "test.sock"
        with HTTPServer(("127.0.0.1", 0), MockOllama) as upstream:
            thread = Thread(target=upstream.serve_forever)
            thread.start()
            try:
                overrides = {"port": upstream.server_port, "max_calls": 1}
                with patch.dict(settings.model, overrides), broker(settings, path, monotonic() + 10):
                    for endpoint, messages, status in (
                        ("/api/pull", [], 404),
                        ("/v1/chat/completions", [{"role": "user", "content": [
                            {"type": "image_url", "image_url": {"url": "http://127.0.0.1/"}},
                        ]}], 400),
                        ("/v1/chat/completions", [{"role": "user", "content": "Test"}], 200),
                        ("/v1/chat/completions", [], 429),
                    ):
                        client = Client("localhost", timeout=3)
                        try:
                            body = json.dumps({
                                "model": "external", "messages": messages, "max_tokens": 99999,
                                "options": {"num_ctx": 99999999},
                            })
                            client.request("POST", endpoint, body)
                            response = client.getresponse()
                            self.assertEqual(response.status, status)
                            response.read()
                        finally:
                            client.close()
            finally:
                upstream.shutdown()
                thread.join()
        self.assertEqual(len(observed), 1)
        self.assertEqual(observed[0]["model"], settings.model["name"])
        self.assertEqual(observed[0]["max_tokens"], settings.model["output_tokens"])
        self.assertNotIn("options", observed[0])


if __name__ == "__main__":
    unittest.main()
