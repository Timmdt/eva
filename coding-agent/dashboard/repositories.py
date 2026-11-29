import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import tempfile
from time import monotonic
from urllib import error, parse, request

from orchestrator.process import Failure, capture
from orchestrator.repository import DenyRedirect, GIT, GIT_ENV, git, local_project_path, make_local_project, safe_path, token_file
from orchestrator.settings import LOCAL_CHECKS, LOCAL_NAME, LOCAL_REPO, REPO_NAME

GITHUB = "https://api.github.com"
REPO_COMPONENT = re.compile(r"[A-Za-z0-9_.-]{1,100}")
OWNER = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?")
BRANCH = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./-]{0,149}")
PREVIEW_BYTES = 128 * 1024
LIST_LIMIT = 1000


class GitHubFailure(Failure):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def branch_name(name):
    if not isinstance(name, str) or not BRANCH.fullmatch(name):
        raise ValueError("Gib einen gültigen Git-Branch mit höchstens 150 Zeichen an.")
    status, _, _ = capture([*GIT, "check-ref-format", "refs/heads/" + name], 5, env=GIT_ENV)
    if status:
        raise ValueError("Der Branchname ist ungültig.")
    return name


def repository_name(value):
    if not isinstance(value, str) or len(value) > 150 or not REPO_NAME.fullmatch(value):
        raise ValueError("Wähle ein Repository im Format owner/repository.")
    owner, name = value.split("/")
    if name in {".", ".."} or (owner.lower() != "local" and not OWNER.fullmatch(owner)):
        raise ValueError("Der Repositoryname ist ungültig.")
    return value.lower()


def repo_record(row):
    return {
        "name": row["full_name"],
        "base": row.get("default_branch") or "main",
        "private": bool(row.get("private")),
        "description": (row.get("description") or "")[:350],
        "archived": bool(row.get("archived")),
    }


def write_private(path, text):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as handle:
        temporary = path.parent / handle.name
        try:
            handle.write(text)
            handle.flush()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


class Repositories:
    def __init__(self, app):
        self.app = app
        self.state = app.state
        self.snapshot = app.state / "dashboard-github.json"
        self.cached = None
        self.remote_branches = {}
        self.opener = request.build_opener(request.ProxyHandler({}), DenyRedirect())

    def token(self, write=False):
        path = token_file(self.state, write=write)
        return path.read_text().strip() if path else None

    def github(self, path, *, token=None, data=None):
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2026-03-10"}
        if token:
            headers["Authorization"] = "Bearer " + token
        if data is not None:
            headers["Content-Type"] = "application/json"
        query = request.Request(GITHUB + path, headers=headers,
                                data=json.dumps(data).encode() if data is not None else None)
        try:
            with self.opener.open(query, timeout=10) as response:
                result = response.read(4 * 1024 * 1024 + 1)
        except error.HTTPError as exc:
            messages = {401: "Das GitHub-Token ist ungültig oder abgelaufen.",
                        403: "GitHub hat den Zugriff abgelehnt. Prüfe Tokenrechte und API-Limit.",
                        404: "GitHub kennt die Adresse nicht oder das Token hat keinen Zugriff.",
                        409: "Das GitHub-Repository hat noch keinen Commit oder meldet einen Konflikt.",
                        422: "GitHub konnte den Namen oder Branch nicht anlegen. Prüfe, ob er schon existiert.",
                        429: "Das GitHub-API-Limit ist erreicht."}
            raise GitHubFailure(exc.code, messages.get(exc.code, f"GitHub meldet HTTP {exc.code}.")) from None
        except (OSError, ValueError):
            detail = " Prüfe vor einem erneuten Versuch, ob GitHub die Aktion gespeichert hat." if data is not None else ""
            raise Failure("GitHub ist gerade nicht erreichbar." + detail) from None
        if len(result) > 4 * 1024 * 1024:
            raise Failure("Die GitHub-Antwort ist zu groß.")
        return json.loads(result)

    def page(self, path, token):
        rows = []
        for page in range(1, LIST_LIMIT // 100 + 1):
            separator = "&" if "?" in path else "?"
            batch = self.github(f"{path}{separator}per_page=100&page={page}", token=token)
            rows.extend(batch)
            if len(batch) < 100:
                break
        return rows

    def set_token(self, data):
        mode = data.get("mode")
        token = data.get("token")
        if mode not in {"read", "write"} or not isinstance(token, str):
            raise ValueError("Wähle Lesen oder Schreiben und gib ein GitHub-Token ein.")
        token = token.strip()
        if token and not re.fullmatch(r"[A-Za-z0-9_]{20,255}", token):
            raise ValueError("Das GitHub-Token hat ein ungültiges Format.")
        with self.app.config_lock:
            old = token_file(self.state, write=mode == "write")
            login = self.github("/user", token=token)["login"] if token else None
            if token:
                write_private(self.state / ("github-write-token" if mode == "write" else "github-token"), token + "\n")
            elif old:
                old.unlink()
            self.cached = None
            self.remote_branches.clear()
        return {"login": login}

    def listing(self, refresh=False):
        settings = self.app.settings()
        locals_ = [{"name": LOCAL_REPO, "base": "main", "description": "Lokaler Arbeitsbereich"}]
        locals_.extend({"name": name, "base": rules["base"], "description": rules.get("description", "")}
                       for name, rules in sorted(settings.local_repos.items()))
        read, write = self.token(), self.token(write=True)
        snapshot = self.saved_catalog()
        remote = snapshot.get("repositories", [])
        login = snapshot.get("login")
        source = "snapshot" if snapshot else "manual"
        warning = ""
        cached = self.cached
        if read:
            try:
                if not refresh and cached and cached[0] > monotonic() and cached[1] == read:
                    _, _, login, remote = cached
                else:
                    login = self.github("/user", token=read)["login"]
                    remote = [repo_record(row) for row in self.page(
                        "/user/repos?affiliation=owner,collaborator,organization_member&sort=updated", read)]
                    self.cached = (monotonic() + 90, read, login, remote)
                source = "live"
            except Failure as exc:
                warning = str(exc)
        projects = {row["name"].lower(): row for row in remote}
        for name, rules in settings.repos.items():
            projects.setdefault(name, {"name": name, "base": rules["base"], "description": ""})
        return {"repositories": locals_ + list(projects.values()), "login": login, "source": source,
                "updated": snapshot.get("updated"), "warning": warning,
                "read_connected": bool(read), "write_connected": bool(write)}

    def saved_catalog(self):
        return json.loads(self.snapshot.read_text()) if self.snapshot.is_file() else {}

    def local(self, name):
        if name == LOCAL_REPO:
            with self.app.config_lock:
                return make_local_project(self.state), "main"
        rules = self.app.settings().local_repos.get(name)
        if rules is None:
            raise ValueError("Das lokale Repository wurde nicht gefunden.")
        return local_project_path(self.state, name), rules["base"]

    def create(self, data):
        target = data.get("target")
        name = data.get("name")
        description = data.get("description", "")
        if not isinstance(description, str) or len(description) > 350:
            raise ValueError("Die Beschreibung darf bis zu 350 Zeichen lang sein.")
        if target == "local":
            return self.create_local(name, branch_name(data.get("base", "main")), description)
        if target != "github" or not isinstance(name, str) or not REPO_COMPONENT.fullmatch(name) or name in {".", ".."}:
            raise ValueError("Gib einen gültigen Namen für das GitHub-Repository ein.")
        owner = data.get("owner", "")
        private = data.get("private", True)
        initial = data.get("initialize", True)
        if not isinstance(owner, str) or (owner and not OWNER.fullmatch(owner)):
            raise ValueError("Gib einen gültigen GitHub-Organisationsnamen an.")
        if type(private) is not bool or type(initial) is not bool:
            raise ValueError("Wähle Sichtbarkeit und Initialisierung.")
        token = self.token(write=True)
        if not token:
            raise Failure("Hinterlege zuerst ein GitHub-Schreibtoken.")
        path = f"/orgs/{owner}/repos" if owner else "/user/repos"
        record = repo_record(self.github(path, token=token, data={
            "name": name, "description": description, "private": private, "auto_init": initial,
        }))
        self.remember(record)
        self.cached = None
        return record

    def remember(self, record):
        with self.app.config_lock:
            saved = json.loads(self.snapshot.read_text()) if self.snapshot.exists() else {}
            entries = [row for row in saved.get("repositories", []) if row["name"].lower() != record["name"].lower()]
            entries.insert(0, record)
            saved["repositories"] = entries
            saved["updated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            write_private(self.snapshot, json.dumps(saved, ensure_ascii=False) + "\n")

    def create_local(self, name, base, description):
        if not isinstance(name, str) or not LOCAL_NAME.fullmatch("local/" + name):
            raise ValueError("Verwende Kleinbuchstaben, Zahlen und Bindestriche für den lokalen Namen.")
        repo = "local/" + name
        path = local_project_path(self.state, repo)
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.app.config_lock:
            if repo == LOCAL_REPO or path.exists() or repo in self.app.settings().local_repos:
                raise Failure("Dieses lokale Repository gibt es bereits.")
            with tempfile.TemporaryDirectory(dir=path.parent) as temporary:
                project = Path(temporary) / "repository"
                project.mkdir()
                git(project, "init", "-b", base)
                (project / "README.md").write_text(f"# {name}\n\n{description or 'Lokales Git-Repository.'}\n")
                git(project, "add", "--", "README.md")
                git(project, "commit", "-m", "Initialize local repository")
                config = self.app.dashboard_config()
                config.setdefault("local_repositories", {})[repo] = {
                    "base": base, "checks": LOCAL_CHECKS, "description": description,
                }
                self.app.validate_config(config)
                project.rename(path)
                try:
                    self.app.write_config(config)
                except OSError:
                    path.rename(project)
                    raise
        return {"name": repo, "base": base}

    def create_branch(self, data):
        repo = repository_name(data.get("repo"))
        base, branch = branch_name(data.get("base")), branch_name(data.get("branch"))
        if repo.startswith("local/"):
            path, _ = self.local(repo)
            sha = git(path, "rev-parse", "--verify", f"refs/heads/{base}^{{commit}}").decode().strip()
            git(path, "update-ref", f"refs/heads/{branch}", sha, "0" * 40)
        else:
            token = self.token(write=True)
            if not token:
                raise Failure("Hinterlege zuerst ein GitHub-Schreibtoken.")
            reference = self.github(f"/repos/{repo}/git/ref/heads/{parse.quote(base)}", token=token)
            sha = reference["object"]["sha"]
            if reference.get("ref") != f"refs/heads/{base}" or not re.fullmatch(r"[a-f0-9]{40}", sha):
                raise Failure("GitHub konnte den Basisbranch nicht eindeutig auflösen.")
            self.github(f"/repos/{repo}/git/refs", token=token, data={"ref": f"refs/heads/{branch}", "sha": sha})
            self.remote_branches.pop(repo, None)
        return {"branch": branch}

    def github_branches(self, repo, token):
        cached = self.remote_branches.get(repo)
        if cached and cached[0] > monotonic() and cached[1] == token:
            return cached[2:]
        meta = self.github(f"/repos/{repo}", token=token)
        default = meta.get("default_branch") or "main"
        branches = [row["name"] for row in self.page(f"/repos/{repo}/branches", token)]
        if len(self.remote_branches) >= 100:
            self.remote_branches.clear()
        self.remote_branches[repo] = (monotonic() + 60, token, default, branches)
        return default, branches

    def view(self, name, branch, path):
        repo = repository_name(name)
        if path:
            if len(path) > 2048:
                raise ValueError("Der Dateipfad ist zu lang.")
            path = safe_path(path.encode())
        if branch:
            branch_name(branch)
        if repo.startswith("local/"):
            local, default = self.local(repo)
            branch = branch or default
            branches = git(local, "for-each-ref", "--format=%(refname:short)", "refs/heads").decode().splitlines()
            if branch not in branches:
                raise ValueError("Der Branch wurde nicht gefunden.")
            content = self.local_content(local, branch, path)
        else:
            token = self.token()
            default, branches = self.github_branches(repo, token)
            branch = branch or default
            content = (self.remote_content(repo, branch, path, token) if branches
                       else {"entries": [], "empty": True})
        return {"branch": branch, "branches": branches, "path": path, **content}

    def local_content(self, local, branch, path):
        rev = "refs/heads/" + branch + (":" + path if path else "")
        if path and git(local, "cat-file", "-t", rev).strip() == b"blob":
            size = int(git(local, "cat-file", "-s", rev))
            if size > PREVIEW_BYTES:
                return {"file": {"text": None}}
            return preview(git(local, "cat-file", "blob", rev))
        entries = []
        for row in git(local, "ls-tree", "-z", rev).split(b"\0"):
            if row:
                meta, name = row.split(b"\t", 1)
                if b" commit " not in meta:
                    entries.append((b" tree " in meta, name.decode(errors="replace")))
        return {"entries": directory(path, entries)}

    def remote_content(self, repo, branch, path, token):
        target = f"/{parse.quote(path)}" if path else ""
        data = self.github(f"/repos/{repo}/contents{target}?{parse.urlencode({'ref': branch})}", token=token)
        if isinstance(data, list):
            return {"entries": directory(path, [(row["type"] == "dir", row["name"])
                                                for row in data if row["type"] in {"file", "dir"}])}
        if data.get("type") == "file" and data.get("encoding") == "base64" and data.get("size", 0) <= PREVIEW_BYTES:
            return preview(base64.b64decode(data["content"]))
        return {"file": {"text": None}}


def preview(data):
    try:
        text = data.decode("utf-8") if b"\0" not in data and len(data) <= PREVIEW_BYTES else None
    except UnicodeDecodeError:
        text = None
    return {"file": {"text": text}}


def directory(parent, entries):
    result = []
    for is_dir, name in sorted(entries, key=lambda item: (not item[0], item[1].casefold()))[:LIST_LIMIT]:
        path = (parent + "/" if parent else "") + name
        try:
            safe_path(path.encode())
        except Failure:
            continue
        result.append({"name": name, "type": "dir" if is_dir else "file", "path": path})
    return result
