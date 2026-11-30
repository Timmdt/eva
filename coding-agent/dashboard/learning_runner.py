from dataclasses import replace
import io
import json
from pathlib import Path
import re
import tarfile
from tempfile import TemporaryDirectory
from threading import Lock
from uuid import uuid4

from orchestrator.docker import CleanupFailure, Docker
from orchestrator.process import Failure

LEARNING_IMAGE = "eva-learning-worker:1"
FILES = {"python": "solution.py", "javascript": "solution.js", "php": "solution.php", "java": "Solution.java"}
FIXTURES = {"werte.txt", "lesson.json", "lesson_support.py", "lesson_support.js", "lesson_support.php", "LessonSupport.java"}


class LearningRunner:
    def __init__(self, app):
        self.app = app
        self.lock = Lock()

    def check(self, exercise, answer):
        if not self.lock.acquire(blocking=False):
            raise Failure("Eine Lernprüfung läuft bereits. Versuche es gleich erneut.")
        try:
            return self.run(exercise, answer)
        finally:
            self.lock.release()

    def run(self, exercise, answer):
        language = exercise["language"]
        settings = self.app.settings()
        limits = {**settings.worker, "image": LEARNING_IMAGE, "cpus": 1, "memory_mib": 512,
                  "workspace_mib": 64, "pids": 48}
        try:
            docker = Docker(replace(settings, worker=limits))
        except (Failure, OSError):
            if language != "python":
                raise Failure("Die isolierte Laufzeit für diese Sprache ist noch nicht eingerichtet.") from None
            try:
                docker = Docker(replace(settings, worker={**limits, "image": settings.worker["image"]}))
            except (Failure, OSError):
                raise Failure("Die isolierte Code-Prüfung ist gerade nicht verfügbar.") from None
        with TemporaryDirectory(prefix="eva-learning-") as directory:
            root = Path(directory)
            inputs = root / "input"
            inputs.mkdir()
            inputs.chmod(0o755)
            if language == "php" and not answer.lstrip().startswith("<?php"):
                answer = "<?php\n" + answer
            data = {key: exercise[key] for key in ("language", "cases", "function")}
            if exercise.get("writes") == "result.txt":
                data["writes"] = "result.txt"
            files = {FILES[language]: answer.encode(), "cases.json": json.dumps(data).encode(),
                     "judge.py": Path(__file__).with_name("learning_judge.py").read_bytes()}
            for name, body in exercise.get("files", {}).items():
                if name not in FIXTURES or not isinstance(body, str) or len(body) > 4000:
                    raise ValueError("Ungültige Übungsdatei.")
                files[name] = body.encode()
            archive = inputs / "source.tar"
            with tarfile.open(archive, "w") as source:
                for name, body in files.items():
                    info = tarfile.TarInfo(name)
                    info.size = len(body)
                    source.addfile(info, io.BytesIO(body))
            archive.chmod(0o644)
            argv = inputs / "check.json"
            argv.write_text('["python", "-I", "-B", "judge.py"]')
            argv.chmod(0o644)
            log = root / "check.log"
            count = len(exercise["cases"])
            execution = {"samples": []}
            try:
                docker.run(f"eva-learning-{uuid4().hex}-check", "check", inputs, seconds=18, log=log, execution=execution)
            except CleanupFailure:
                raise Failure("Die Lernumgebung konnte nicht zuverlässig aufgeräumt werden.") from None
            except Failure as exc:
                if not log.exists():
                    raise Failure("Die isolierte Code-Prüfung konnte nicht gestartet werden.") from None
                output = log.read_text(errors="replace")[-3500:]
                if not output and "Timeout" in str(exc):
                    output = "Zeitlimit erreicht. Prüfe insbesondere Schleifen und Abbruchbedingungen."
                diagnostics = re.findall(r"(?im)^.*(?:testfall|syntaxerror|parse error|assertionerror|error:|zeitlimit)[^\n]*$", output)
                diagnostic = diagnostics[-1] if diagnostics else ""
                failed_case = re.search(r"Testfall (\d+) liefert", diagnostic)
                passed_tests = min(count - 1, max(0, int(failed_case[1]) - 1)) if failed_case else 0
                warning = re.search(r"(?im)^PHP Warning:[^\n]*", output)
                if re.search(r"SyntaxError|Parse error|(?:\.java:\d+: error:)", output, re.I):
                    kind = "syntax"
                elif warning:
                    kind = "runtime"
                    diagnostic = warning[0]
                elif failed_case:
                    kind = "logic"
                else:
                    kind = "runtime"
                feedback = {"syntax": "Der Code hat einen Syntaxfehler.",
                            "logic": "Der Code läuft. Ein Rückgabewert stimmt noch nicht.",
                            "runtime": "Beim Ausführen ist ein Fehler aufgetreten."}[kind]
                return {"passed": False, "total": count, "passed_tests": passed_tests,
                        "feedback": " ".join((feedback, diagnostic[:260])).strip(),
                        "output": output, "failure_kind": kind}
            output = log.read_text(errors="replace")[-3500:]
            marker = f"EVA_LEARNING_PASS {count}"
            if not output.rstrip().endswith(marker):
                return {"passed": False, "total": count, "passed_tests": 0,
                        "feedback": "Die Funktion muss alle Testfälle bis zum Ende ausführen.", "output": output}
            return {"passed": True, "total": count, "passed_tests": count,
                    "feedback": f"Alle {count} Testfälle sind bestanden.", "output": output.replace(marker, "").strip()}
