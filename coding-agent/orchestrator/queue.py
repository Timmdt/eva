from contextlib import closing, contextmanager
from datetime import datetime, timezone
import fcntl
import json
import sqlite3

from .process import Failure, JobCancelled


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Queue:
    def __init__(self, state):
        self.state = state
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode = WAL;
                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY,
                    repo TEXT NOT NULL,
                    issue INTEGER,
                    title TEXT NOT NULL,
                    instructions TEXT NOT NULL,
                    state TEXT NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    created TEXT NOT NULL,
                    updated TEXT NOT NULL,
                    assessment TEXT
                );
                CREATE UNIQUE INDEX IF NOT EXISTS jobs_issue ON jobs(repo, issue) WHERE issue IS NOT NULL;
                CREATE TABLE IF NOT EXISTS events (
                    job INTEGER NOT NULL,
                    at TEXT NOT NULL,
                    event TEXT NOT NULL
                );
            """)
            db.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(jobs)")}
            for field, definition in (
                ("parent_job", "INTEGER"),
                ("effort", "TEXT NOT NULL DEFAULT 'medium'"),
                ("cancel_requested", "INTEGER NOT NULL DEFAULT 0"),
                ("base_branch", "TEXT"),
            ):
                if field not in columns:
                    db.execute(f"ALTER TABLE jobs ADD COLUMN {field} {definition}")

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.state / "queue.sqlite3", timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            yield db

    @contextmanager
    def worker_lock(self):
        with (self.state / "worker.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise Failure("A worker is already running.") from exc
            yield

    @staticmethod
    def note(db, job, event):
        db.execute("INSERT INTO events VALUES (?, ?, ?)", (job, timestamp(), event))

    def add(self, repo, issue, title, instructions, *, parent_job=None, effort="medium", base_branch=None):
        with self.connect() as db:
            try:
                result = db.execute(
                    """INSERT INTO jobs(repo, issue, title, instructions, created, updated, parent_job, effort, base_branch)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (repo, issue, title, instructions, timestamp(), timestamp(), parent_job, effort, base_branch),
                )
            except sqlite3.IntegrityError as exc:
                raise Failure("That GitHub issue already exists in the queue.") from exc
            self.note(db, result.lastrowid, "Approved locally")
            return result.lastrowid

    def list(self, summary=False):
        cols = ("id, repo, issue, title, state, attempts, created, updated, parent_job, effort,"
                " cancel_requested, base_branch") if summary else "*"
        with self.connect() as db:
            return [dict(row) for row in db.execute(f"SELECT {cols} FROM jobs ORDER BY id")]

    def get(self, job):
        with self.connect() as db:
            row = db.execute("SELECT * FROM jobs WHERE id = ?", (job,)).fetchone()
            if row is None:
                raise Failure(f"Unknown task {job}.")
            data = dict(row)
            data["events"] = [dict(row) for row in db.execute(
                "SELECT at, event FROM events WHERE job = ? ORDER BY rowid", (job,)
            )]
            if data["assessment"]:
                data["assessment"] = json.loads(data["assessment"])
            return data

    def claim(self, job):
        with self.connect() as db:
            row = db.execute("""
                UPDATE jobs SET state='running', attempts=attempts + 1, updated=?
                WHERE id=? AND state='pending'
                RETURNING *
            """, (timestamp(), job)).fetchone()
            if row is None:
                raise Failure(f"Task {job} is no longer pending.")
            self.note(db, job, f"Started attempt {row['attempts']}")
            return dict(row)

    def finish(self, job, state, report):
        with self.connect() as db:
            result = db.execute("""
                UPDATE jobs SET state=?, updated=?, assessment=?, cancel_requested=0 WHERE id=? AND state='running'
            """, (state, timestamp(), json.dumps(report, ensure_ascii=False), job))
            if result.rowcount != 1:
                raise Failure(f"Task {job} is no longer running.")
            self.note(db, job, state)

    def retry(self, job):
        with self.connect() as db:
            result = db.execute(
                "UPDATE jobs SET state='pending', updated=?, cancel_requested=0 WHERE id=? AND state IN ('blocked', 'cancelled')",
                (timestamp(), job),
            )
            if result.rowcount != 1:
                raise Failure("Nur blockierte oder gestoppte Aufträge können erneut eingereiht werden.")
            self.note(db, job, "Reapproved by operator")

    def cancel(self, job):
        with self.connect() as db:
            row = db.execute("""
                UPDATE jobs SET state=CASE state WHEN 'running' THEN 'running' ELSE 'cancelled' END,
                                cancel_requested=CASE state WHEN 'running' THEN 1 ELSE 0 END,
                                updated=CASE state WHEN 'running' THEN updated ELSE ? END
                WHERE id=? AND state IN ('running', 'pending') RETURNING state
            """, (timestamp(), job)).fetchone()
            if row is None:
                raise Failure("Dieser Auftrag läuft gerade nicht und wartet auch nicht.")
            self.note(db, job, "Stop requested" if row["state"] == "running" else "cancelled")

    def check_cancelled(self, job):
        with self.connect() as db:
            row = db.execute("SELECT cancel_requested FROM jobs WHERE id=?", (job,)).fetchone()
        if row and row["cancel_requested"]:
            raise JobCancelled("Der Auftrag wurde gestoppt.")

    def attempt_limit(self, job, allowed):
        with self.connect() as db:
            approvals = db.execute(
                "SELECT count(*) FROM events WHERE job=? AND event='Reapproved by operator'", (job,)
            ).fetchone()[0]
        return allowed * (approvals + 1)
