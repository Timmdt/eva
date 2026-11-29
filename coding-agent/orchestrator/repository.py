import fnmatch
import io
import json
import os
from pathlib import Path, PurePosixPath
import stat
import subprocess
import tarfile
import tempfile
import urllib.error
import urllib.request

from .process import Failure, capture, command
from .settings import LOCAL_NAME, LOCAL_REPO, ROOT, SMOKE_REPO

GIT_ENV = {
    "PATH": "/usr/local/bin:/usr/bin:/bin",
    "LANG": "C.UTF-8",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_NO_REPLACE_OBJECTS": "1",
    "GIT_AUTHOR_NAME": "Local Coding Agent",
    "GIT_AUTHOR_EMAIL": "coding-agent@localhost",
    "GIT_COMMITTER_NAME": "Local Coding Agent",
    "GIT_COMMITTER_EMAIL": "coding-agent@localhost",
}
GIT = [
    "/usr/bin/git",
    "-c", "core.hooksPath=/dev/null",
    "-c", "init.templateDir=",
    "-c", "protocol.allow=never",
    "-c", "http.followRedirects=false",
]
BASE_REF = "refs/coding-agent/base"


def token_file(state, *, write=False):
    path = state / ("github-write-token" if write else "github-token")
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise Failure("GitHub-Anmeldedateien müssen dem Dienstbenutzer gehören und privat sein.")
    return path


class DenyRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise Failure("Unexpected redirect from GitHub.")


def load_issue(settings, repo, number):
    if repo not in settings.repos:
        raise Failure("Configure the GitHub repository and its checks before approving an issue.")
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2026-03-10",
    }
    token = token_file(settings.state)
    if token is not None:
        headers["Authorization"] = f"Bearer {token.read_text().strip()}"
    request = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/issues/{number}", headers=headers,
    )
    try:
        with urllib.request.build_opener(DenyRedirect()).open(request, timeout=20) as response:
            issue = json.loads(response.read(512 * 1024))
    except urllib.error.HTTPError as exc:
        raise Failure(f"GitHub returned HTTP {exc.code} while reading issue {number}.") from None
    if issue["state"] != "open" or "pull_request" in issue:
        raise Failure("Select an open GitHub issue.")
    return issue["title"][:500], (issue.get("body") or "")[:24000]


def git(path, *args, env=None, seconds=30):
    return command([*GIT, "-C", str(path), *args], env=GIT_ENV if env is None else env, seconds=seconds)


def make_fixture(state):
    fixture = state / "fixtures" / "smoke"
    fixture.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (fixture / ".git").exists():
        git(fixture, "rev-parse", "--verify", "refs/heads/main")
        return fixture
    git(fixture, "init", "-b", "main")
    (fixture / "calculator.py").write_text("def add(a, b):\n    return a - b\n")
    (fixture / "test_calculator.py").write_text(
        "import unittest\n\nfrom calculator import add\n\n\n"
        "class CalculatorTests(unittest.TestCase):\n"
        "    def test_add(self):\n"
        "        self.assertEqual(add(2, 3), 5)\n"
    )
    git(fixture, "add", "--", "calculator.py", "test_calculator.py")
    git(fixture, "commit", "-m", "Initialize calculator smoke fixture")
    return fixture


def make_local_project(state):
    project = state / "fixtures" / "project"
    project.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not (project / ".git").exists():
        git(project, "init", "-b", "main")
    status, _, _ = capture([*GIT, "-C", str(project), "rev-parse", "--verify", "HEAD"], 15, env=GIT_ENV)
    if status:
        (project / "README.md").write_text("# Lokales Projekt\n\nArbeitsbereich für den Coding-Agenten.\n")
        git(project, "add", "--", "README.md")
        git(project, "commit", "-m", "Initialize local coding project")
    return project


def local_project_path(state, repo):
    if repo == LOCAL_REPO:
        return state / "fixtures" / "project"
    if not LOCAL_NAME.fullmatch(repo):
        raise ValueError("Ungültiges lokales Projekt.")
    return state / "fixtures" / "projects" / repo.split("/")[1]


class Repository:
    def __init__(self, settings, job, attempt):
        self.settings = settings
        self.job = job
        self.path = settings.state / "workspaces" / str(job["id"]) / "repo.git"
        self.index = {**GIT_ENV, "GIT_INDEX_FILE": str(attempt / "index")}
        self.branch = f"coding-agent/task-{job['id']}"
        self.base_name = "main"

    def fetch(self, seconds):
        repo = self.job["repo"]
        self.path.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not (self.path / "config").is_file():
            git(self.path, "init", "--bare", "--object-format=sha1")
        parent = self.job.get("parent_job")
        if parent is not None:
            url = str(self.settings.state / "workspaces" / str(parent) / "repo.git")
            protocol, env = "file", GIT_ENV
            self.base_name = f"coding-agent/task-{parent}"
        elif repo == LOCAL_REPO or repo in self.settings.local_repos:
            url = str(make_local_project(self.settings.state) if repo == LOCAL_REPO
                      else local_project_path(self.settings.state, repo))
            if repo != LOCAL_REPO:
                self.base_name = self.settings.local_repos[repo]["base"]
            protocol, env = "file", GIT_ENV
        elif repo == SMOKE_REPO:
            url = str(self.settings.state / "fixtures" / "smoke")
            protocol, env = "file", GIT_ENV
        else:
            if repo not in self.settings.repos:
                raise Failure("This repository has been removed from the allowlist.")
            self.base_name = self.settings.repos[repo]["base"]
            url = f"https://github.com/{repo}.git"
            protocol, env = "https", GIT_ENV.copy()
            token = token_file(self.settings.state)
            if token is not None:
                env["GIT_ASKPASS"] = str(ROOT / "scripts/git-askpass.sh")
                env["CODING_AGENT_TOKEN_FILE"] = str(token)
        if parent is None and self.job.get("base_branch"):
            self.base_name = self.job["base_branch"]
        remote_ref = f"refs/heads/{self.base_name}"
        git(self.path, "check-ref-format", remote_ref)
        status, out, _ = capture(
            [*GIT, "-C", str(self.path), "rev-parse", "--verify", f"{BASE_REF}^{{commit}}"],
            15, env=GIT_ENV,
        )
        if status == 0:
            base = out.decode().strip()
        else:
            command([
                "/usr/bin/prlimit", "--fsize=536870912", "--as=2147483648", "--",
                *GIT, "-C", str(self.path), "-c", f"protocol.{protocol}.allow=always",
                "fetch", "--depth=1", "--no-tags", "--no-recurse-submodules", url, remote_ref,
            ], env=env, seconds=seconds)
            base = git(self.path, "rev-parse", "FETCH_HEAD^{commit}").decode().strip()
            git(self.path, "update-ref", BASE_REF, base, "0" * 40)
        git(self.path, "read-tree", base, env=self.index)
        return base

    def run_patch(self, patch):
        git(self.path, "apply", "--cached", "--binary", "--whitespace=error", str(patch), env=self.index)
        raw = git(self.path, "diff", "--cached", "--name-only", "-z", "--no-renames", BASE_REF,
                  env=self.index)
        files = [safe_path(part) for part in raw.split(b"\0") if part]
        if not files:
            raise Failure("The agent produced no changes.")
        for path in files:
            if path.lower().startswith((".github/", ".gitlab/", ".circleci/")) or path == ".gitmodules":
                raise Failure(f"Changes to automation or submodule definitions require manual work: {path}")
        tree = git(self.path, "write-tree", env=self.index).decode().strip()
        return tree, files

    def create_commit(self, tree, parent):
        issue = self.job["issue"]
        subject = f"Complete approved coding task {self.job['id']}"
        if issue is not None:
            subject += f" for issue #{issue}"
        return git(self.path, "commit-tree", tree, "-p", parent, "-m", subject).decode().strip()

    def branch_commit(self):
        if not self.path.is_dir():
            return None
        status, out, _ = capture(
            [*GIT, "-C", str(self.path), "rev-parse", "--verify", f"refs/heads/{self.branch}"],
            15, env=GIT_ENV,
        )
        return out.decode().strip() if status == 0 else None

    def save_branch(self, commit):
        expected = self.branch_commit() or "0" * 40
        git(self.path, "update-ref", f"refs/heads/{self.branch}", commit, expected)

    def snapshot(self, tree, destination):
        listing = git(self.path, "ls-tree", "-r", "-l", "-z", tree)
        paths, total = [], 0
        for entry in filter(None, listing.split(b"\0")):
            raw_info, raw_path = entry.split(b"\t", 1)
            mode, kind, oid, length = raw_info.decode().split()
            name = safe_path(raw_path)
            if kind != "blob" or mode not in {"100644", "100755", "120000"}:
                raise Failure(f"Unsupported repository entry: {name}")
            size = int(length)
            total += size
            if len(paths) >= 10000 or total > min(
                256, self.settings.worker["workspace_mib"] // 3
            ) * 1024 * 1024:
                raise Failure("The source snapshot exceeds the workspace limit.")
            paths.append((name, mode, oid, size))

        with tempfile.TemporaryFile() as batch:
            batch.write("".join(oid + "\n" for _, _, oid, _ in paths).encode())
            batch.seek(0)
            with subprocess.Popen([*GIT, "-C", str(self.path), "cat-file", "--batch"],
                                  env=GIT_ENV, stdin=batch, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL) as proc, tarfile.open(destination, "w") as tar:
                try:
                    for name, mode, oid, size in paths:
                        expected = f"{oid} blob {size}\n".encode()
                        if proc.stdout.readline() != expected:
                            raise Failure(f"Could not read Git blob for {name}.")
                        contents = proc.stdout.read(size)
                        if len(contents) != size or proc.stdout.read(1) != b"\n":
                            raise Failure(f"Truncated Git blob for {name}.")
                        header = tarfile.TarInfo(name)
                        header.mode = 0o755 if mode == "100755" else 0o644
                        if mode == "120000":
                            header.type = tarfile.SYMTYPE
                            header.linkname = contents.decode()
                            tar.addfile(header)
                        else:
                            header.size = size
                            tar.addfile(header, io.BytesIO(contents))
                    if proc.wait(timeout=10):
                        raise Failure("Git could not complete the snapshot.")
                finally:
                    if proc.poll() is None:
                        proc.kill()
        destination.chmod(0o644)


def safe_path(raw):
    path = raw.decode()
    name = PurePosixPath(path)
    denied = {".git", ".", "..", ""}
    if (name.is_absolute() or any(p.lower() in denied for p in path.split("/"))
            or any(ord(c) < 32 for c in path) or "\\" in path):
        raise Failure("Unsupported path in Git tree.")
    lower = name.name.lower()
    if (
        fnmatch.fnmatch(lower, ".env*") and lower not in {".env.example", ".env.sample", ".env.template"}
        or fnmatch.fnmatch(lower, "*.key") or fnmatch.fnmatch(lower, "*.pem")
        or lower in {"id_ed25519", "id_rsa", ".npmrc", ".pypirc", ".netrc"}
    ):
        raise Failure(f"Potential credential file in Git tree: {path}")
    return path
