import ast
import base64
from datetime import datetime, timedelta, timezone
import hashlib
from itertools import islice
import json
import operator
from pathlib import PurePosixPath
import re
from threading import Lock, Thread
from urllib.parse import quote

from orchestrator.process import Failure
from orchestrator.queue import timestamp
from orchestrator.repository import safe_path

from .learning_content import LANGUAGES, current_exercise, initial_code
from .repositories import repository_name

PUBLIC_EVA = "timmdt/eva"
EVA_EXAMPLE = "module/systemtest_module.py"
EXTENSIONS = {".py": "python", ".js": "javascript", ".mjs": "javascript", ".ts": "typescript",
              ".php": "php", ".java": "java", ".go": "go", ".rs": "rust", ".rb": "ruby", ".cs": "csharp",
              ".html": "html", ".css": "css", ".sql": "sql", ".sh": "shell"}
MANIFESTS = {
    "pyproject.toml": "Python-Projekt", "requirements.txt": "pip", "package.json": "Node.js",
    "composer.json": "Composer", "pom.xml": "Maven", "build.gradle": "Gradle",
    "build.gradle.kts": "Gradle", "Dockerfile": "Docker", "Cargo.toml": "Cargo", "go.mod": "Go Modules",
}
TOPIC_PATHS = {
    "architecture": ("service", "core", "controller", "component", "deployment"),
    "testing": ("test", "spec", "debug"), "frontend": ("web", "src/ui", "react", "frontend", "styles"),
    "backend": ("server", "backend", "handlers", "routes"), "api": ("api", "endpoint", "client"),
    "database": ("db", "models", "sqlite", "postgres", "migration", "storage", ".sql"),
    "ai": ("model", "ollama", "rag", "inference", "learning"), "automation": ("script", "workflow", "ci/"),
    "desktop": ("desktop", "companion", "qt"), "security": ("auth", "permission", "security"),
    "collections": ("collection", "algorithm", "sort", "search"), "oop": ("class", "object", "model"),
}
PRIVATE_PATH = re.compile(
    r"(?i)(?:^|[/_.-])(?:secret[s]?|credentials?|tokens?|password[s]?|private|personal|user[_-]?data|"
    r"customer[s]?|contacts?|settings|config|fixture[s]?|example[_-]?data|logs?|uploads?|backups?|"
    r"node_modules|vendor|dist)(?:[/_.-]|$)"
)
SENSITIVE = re.compile(
    r"(?i)(?:gh[pousr]_[a-z0-9_]{15,}|github_pat_|(?:sk|xox[baprs])-[a-z0-9_.-]{12,}|"
    r"-----BEGIN|[\w.-]+@[\w.-]+\.[a-z]{2,}|(?:[a-f0-9]{32,})|(?:token|secret|password|apikey)\s*[:=])"
)
IDENTIFIER = re.compile(r"[a-zA-Z][a-zA-Z_0-9]{0,30}")
SHA = re.compile(r"[a-f0-9]{40}")
NATIVE_FUNCTION = re.compile(
    r"(?:\bfunction\s+|\bstatic\s+int\s+)(?P<name>[A-Za-z]\w*)\("
    r"(?P<args>[a-zA-Z0-9_, $]+)\)\s*(?::\s*int\s*)?\{\s*return\s+(?P<expression>[^;\n]{1,80});\s*\}"
)
OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul}


def safe_learning_path(value):
    if not isinstance(value, str) or len(value) > 170 or SENSITIVE.search(value) or PRIVATE_PATH.search(value):
        return False
    if not re.fullmatch(r"[a-zA-Z0-9_. /-]+", value) or any(part.startswith(".") for part in value.split("/")):
        return False
    try:
        return str(safe_path(value.encode())) == value
    except Failure:
        return False


def functions(source, language):
    if SENSITIVE.search(source):
        return
    if language == "python":
        try:
            tree = ast.parse(source)
        except (SyntaxError, ValueError, RecursionError):
            return
        for node in tree.body:
            if (isinstance(node, ast.FunctionDef) and not node.decorator_list and len(node.body) == 1
                    and isinstance(node.body[0], ast.Return) and not node.args.posonlyargs
                    and not node.args.kwonlyargs and not node.args.defaults and not node.args.vararg and not node.args.kwarg):
                yield node.name, [arg.arg for arg in node.args.args], node.body[0].value
    else:
        for match in NATIVE_FUNCTION.finditer(source):
            name, args, expression = match.groups()
            parameters = [arg.strip().split()[-1].removeprefix("$") for arg in args.split(",") if arg.strip()]
            try:
                yield name, parameters, ast.parse(expression.replace("$", "").strip(), mode="eval").body
            except (SyntaxError, ValueError, RecursionError):
                continue


def scalar_expression(node, names, depth=0):
    if depth > 3:
        raise ValueError("complex expression")
    if isinstance(node, ast.Name) and node.id in names:
        return names[node.id], lambda values: values[node.id]
    if isinstance(node, ast.Constant) and type(node.value) is int and abs(node.value) <= 100:
        return str(node.value), lambda values: node.value
    if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
        left, lhs = scalar_expression(node.left, names, depth + 1)
        right, rhs = scalar_expression(node.right, names, depth + 1)
        symbol = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*"}[type(node.op)]
        apply = OPERATORS[type(node.op)]
        return f"({left} {symbol} {right})", lambda values: apply(lhs(values), rhs(values))
    raise ValueError("unsupported expression")


def eva_systemtest_exercises(repo, head, path, source, private):
    # The installed EVA source is data. Verify the specific public function before using this built-in recipe.
    if repo != PUBLIC_EVA or path != EVA_EXAMPLE or private or SENSITIVE.search(source):
        return []
    try:
        tree = ast.parse(source)
    except (ValueError, SyntaxError, RecursionError):
        return []
    expected = "return 'systemtest' in message.lower() or 'modultest' in message.lower()"
    if not any(isinstance(node, ast.FunctionDef) and node.name == "can_handle" and
               len(node.body) == 1 and ast.unparse(node.body[0]) == expected for node in ast.walk(tree)):
        return []
    base = {"language": "python", "topic": "conditions", "difficulty": 1, "title": "EVA erkennt einen Systemtest",
            "minutes": 5, "function": "solve", "source": {"repo": repo, "commit": head, "path": path},
            "rubric": ("Umwandlung in Kleinbuchstaben", "Teilstrings und Oder-Bedingung", "Ein positives und ein negatives Beispiel"),
            "hints": ("Teste zuerst mit einem einzelnen Suchbegriff.", "Vergleiche Groß- und Kleinschreibung.",
                      "Prüfe, ob die beiden Begriffe einzeln oder gemeinsam vorkommen müssen."),
            "cases": [(["Bitte Systemtest starten"], True), (["modultest"], True), (["ModulTEST"], True),
                      (["nur ein Test"], False), ([""], False)]}
    variants = (
        ("example", expected, "EVA vereinheitlicht die Groß- und Kleinschreibung und prüft auf zwei Begriffe. Ein Treffer genügt."),
        ("fix", expected.replace(" or ", " and "),
         "Die Kopie akzeptiert zu wenige Nachrichten. Ein einzelner Treffer für systemtest oder modultest soll ausreichen."),
        ("build", expected, "Erweitere die vorhandene Prüfung um diagnose. Die bisherigen beiden Begriffe sollen weiterhin erkannt werden."),
        ("refactor", expected, "Speichere die in Kleinbuchstaben umgewandelte Nachricht in einer Variablen und verwende diese für beide Vergleiche."),
    )
    lessons = [{**base, "key": f"github:{head}:eva-systemtest:{mode}", "mode": mode, "prompt": prompt,
                "starter": initial_code("python", "solve", ("message",), (body,)), "level": 2, "unit": "boolean"}
               for mode, body, prompt in variants]
    lessons[0]["practice_key"] = f"github:{head}:eva-systemtest:build"
    for lesson in lessons[1:]:
        lesson.update(example=initial_code("python", "is_ready", ("message",),
                                            ("return 'bereit' in message.lower()",)),
                      explanation="lower() behandelt Groß- und Kleinschreibung gleich. in prüft, ob der Suchbegriff im Text vorkommt.")
        if lesson["mode"] == "build":
            lesson["cases"] = [*base["cases"], (["DIAGNOSE starten"], True), (["Fehlerdiagnose"], True)]
            lesson["hints"] = ("Behalte die beiden vorhandenen Prüfungen bei.",
                               "Füge neben den bestehenden or-Bedingungen eine dritte hinzu.",
                               "Teste die neue Bedingung mit einer Nachricht, die nur diagnose enthält.")
            lesson["solution"] = initial_code("python", "solve", ("message",), (expected + " or 'diagnose' in message.lower()",))
        else:
            lesson["solution"] = initial_code("python", "solve", ("message",),
                                              ("let text = message.lower()", expected.replace("message.lower()", "text"))
                                              if lesson["mode"] == "refactor" else (expected,))
    guard = initial_code("python", "solve", ("message",), ("if message is None", "  return True", expected))
    safeguard = initial_code("python", "solve", ("message",), ("if message is None", "  return False", expected))
    lessons.append({**base, "key": f"github:{head}:eva-systemtest:guard", "mode": "build",
                    "title": "EVA vor fehlenden Nachrichten schützen", "level": 0, "unit": "sequence",
                    "prompt": "Ändere im ersten Zweig das Ergebnis für eine fehlende Nachricht. Für None soll False zurückkommen. "
                              "Bei echten Nachrichten bleibt die bisherige Erkennung erhalten.",
                    "starter": guard, "partial": guard, "solution": safeguard, "cases": [*base["cases"], ([None], False)],
                    "example": "def vorhanden(nachricht):\n    if nachricht is None:\n        return False\n    return True\n",
                    "explanation": "Die neue Prüfung läuft vor der Textsuche. Bei None beendet return die Funktion sofort.",
                    "hints": ("Ändere nur den ersten Rückgabewert.", "Bei None ist keine Nachricht vorhanden.",
                              "Die letzte Zeile bleibt für echte Texte erhalten.")})
    lessons.append({**base, "key": f"github:{head}:eva-systemtest:explain", "mode": "explain", "level": 2, "unit": "boolean",
                    "starter": initial_code("python", "solve", ("message",), (expected,)),
                    "prompt": "Erkläre anhand einer Beispielnachricht, wie EVA entscheidet, ob das Systemtest-Modul sie übernimmt.",
                    "solution": "EVA wandelt die Nachricht in Kleinbuchstaben um. Enthält sie systemtest oder modultest, ergibt die Prüfung True."})
    lessons.append({**base, "key": f"github:{head}:eva-systemtest:boss", "mode": "boss",
                    "title": "Bosskampf · EVA-Nachrichten filtern", "topic": "collections", "difficulty": 2, "minutes": 15, "level": 3,
                    "prompt": "Kombiniere die EVA-Textprüfung mit einer Zählschleife. Gib die Anzahl der Nachrichten zurück, "
                              "in denen systemtest oder modultest vorkommt. Zähle jede Nachricht höchstens einmal. "
                              "Groß- und Kleinschreibung spielt keine Rolle.",
                    "starter": initial_code("python", "solve", ("messages",), ("return 0",)),
                    "cases": [([[]], 0), ([["Systemtest und Modultest", "andere Nachricht"]], 1),
                              ([["einen MODULTEST bitte", "systemtest", ""]], 2), ([["Test"]], 0)]})
    return lessons


class TeachingExcerpt(ast.NodeTransformer):
    """Preserve structure while replacing source identifiers and all free-form literals."""

    PUBLIC_OPERATIONS = {"len", "range", "min", "max", "sum", "bool", "abs", "sorted", "enumerate",
                         "str", "int", "lower", "upper", "strip", "startswith", "endswith", "append", "get"}

    def __init__(self):
        self.names = {}

    def name(self, value):
        if value in self.PUBLIC_OPERATIONS:
            return value
        return self.names.setdefault(value, f"wert{len(self.names) + 1}")

    def visit_arg(self, node):
        node.arg, node.annotation = self.name(node.arg), None
        return node

    def visit_Name(self, node):
        node.id = self.name(node.id)
        return node

    def visit_Attribute(self, node):
        node.attr = self.name(node.attr)
        return self.generic_visit(node)

    def visit_Constant(self, node):
        if isinstance(node.value, str):
            node.value = "Text"
        elif isinstance(node.value, bytes):
            node.value = b""
        elif type(node.value) not in {int, bool, type(None)}:
            node.value = 0
        elif type(node.value) is int and abs(node.value) > 100:
            node.value = 0
        return node


def python_explanation(repo, head, path, source):
    if SENSITIVE.search(source):
        return None
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return None
    allowed = (
        ast.FunctionDef, ast.arguments, ast.arg, ast.Name, ast.Attribute, ast.Constant, ast.Load, ast.Store,
        ast.Return, ast.Call, ast.Assign, ast.AugAssign, ast.If, ast.For, ast.While, ast.BoolOp, ast.And, ast.Or,
        ast.UnaryOp, ast.Not, ast.USub, ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.FloorDiv,
        ast.Compare, ast.Eq, ast.NotEq, ast.Gt, ast.Lt, ast.GtE, ast.LtE, ast.In, ast.NotIn,
        ast.List, ast.Tuple, ast.Dict, ast.Subscript, ast.Slice, ast.IfExp, ast.Expr,
    )
    for function in islice((node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)), 20):
        if not 2 <= len(function.body) <= 7:
            continue
        function.decorator_list = []
        function.returns = function.type_comment = None
        for arg in (*function.args.posonlyargs, *function.args.args, *function.args.kwonlyargs):
            arg.annotation = arg.type_comment = None
        nodes = list(ast.walk(function))
        if len(nodes) > 100 or sum(isinstance(item, ast.FunctionDef) for item in nodes) != 1:
            continue
        if any(not isinstance(item, allowed) for item in nodes) or not any(isinstance(item, ast.Return) for item in nodes):
            continue
        if ast.get_docstring(function):
            function.body.pop(0)
        original = function.name
        function.name = "beispiel"
        excerpt = ast.unparse(TeachingExcerpt().visit(function))
        key = hashlib.sha256(f"{repo}\0{head}\0{path}\0{original}".encode()).hexdigest()[:24]
        topic = "loops" if any(isinstance(item, (ast.For, ast.While)) for item in nodes) else "conditions"
        return {"key": f"github:{key}:structure", "language": "python", "topic": topic, "difficulty": 2,
                "title": "Kontrollfluss in einer Repository-Funktion", "minutes": 10, "mode": "example",
                "prompt": "Der bereinigte Ausschnitt zeigt, wie Bedingungen oder Schleifen den Rückgabewert beeinflussen.",
                "starter": excerpt, "source": {"repo": repo, "commit": head, "path": path},
                "rubric": ("Richtige Beschreibung der Verzweigung oder Iteration", "Datenfluss und Rückgabewert",
                           "Plausibles Beispiel mit dem gegebenen Ausschnitt"),
                "hints": ("Beginne bei der ersten Zeile im Funktionskörper.", "Markiere Bedingungen und Schleifen.",
                          "Verfolge, welche Zeilen den Rückgabewert beeinflussen.")}
    return None


def source_exercises(repo, head, path, language, source, private):
    exercises = eva_systemtest_exercises(repo, head, path, source, private) if language == "python" else []
    for name, args, node in islice(functions(source, language), 12):
        if not IDENTIFIER.fullmatch(name) or not 1 <= len(args) <= 3 or not all(IDENTIFIER.fullmatch(arg) for arg in args):
            continue
        parameters = [f"wert{index + 1}" for index in range(len(args))]
        try:
            expression, evaluate = scalar_expression(node, dict(zip(args, parameters)))
        except ValueError:
            continue
        if not isinstance(node, ast.BinOp):
            continue
        cases = []
        for inputs in ([0, 0, 0], [2, 7, 1], [-3, 8, 2], [9, -4, 5], [4, 4, -2]):
            inputs = inputs[:len(args)]
            cases.append((inputs, evaluate(dict(zip(args, inputs)))))
        key = hashlib.sha256(f"{repo}\0{head}\0{path}\0{name}".encode()).hexdigest()[:24]
        title = "Eine Repository-Funktion" if private else f"Funktion {name}"
        base = {"language": language, "topic": "functions", "difficulty": 1, "title": title,
                "minutes": 5, "function": "solve",
                "source": {"repo": repo, "commit": head, "path": path},
                "rubric": ("Eingaben und Rückgabewert", "Rechenoperationen in der richtigen Reihenfolge", "Ein konkreter Grenzfall"),
                "hints": ("Markiere zuerst die Eingabeparameter.", "Berechne einen Testfall von Hand.",
                          "Beachte die Klammern und Operatorrangfolge.")}
        original = ("return " + expression,)
        variants = (
            ("example", original, cases, "Diese Funktion fasst die Berechnung in einem Rückgabewert zusammen. "
             "Die Klammern halten fest, welche Rechenschritte zuerst ausgeführt werden."),
            ("fix", ("return " + expression + " + 1",), cases,
             "In der Übungskopie wurde der Rückgabewert verändert. Stelle das ursprüngliche Verhalten wieder her."),
            ("build", original, [(args, max(0, expected)) for args, expected in cases],
             "Sichere die Weiterverarbeitung ab. Gib null für negative Ergebnisse zurück und behalte die übrigen Ergebnisse bei."),
            ("refactor", original, cases,
             "Speichere ein Zwischenergebnis in einer verständlich benannten Variable. Behalte den Rückgabewert bei."),
            ("boss", ("return " + expression,), [(args, max(0, expected)) for args, expected in cases],
             "Erhalte die ursprüngliche Berechnung. Prüfe zusätzlich, dass das Ergebnis nie negativ ist."),
        )
        for mode, body, tests, prompt in variants:
            if mode in {"build", "boss"} and tests == cases:
                continue
            contract = f" Die ursprüngliche Funktion berechnet {expression}." if mode == "fix" else ""
            topic = {"fix": "testing", "refactor": "functions", "boss": "conditions"}.get(mode, "functions")
            example = initial_code(language, "double", ("value",), ("return value * 2",)) if mode == "build" else ""
            solution = original
            if mode in {"build", "boss"}:
                solution = ("let result = " + expression, "if result < 0", "  return 0", "return result")
            elif mode == "refactor":
                solution = ("let result = " + expression, "return result")
            exercises.append({**base, "key": f"github:{key}:{mode}", "mode": mode, "topic": topic, "prompt": prompt + contract,
                              "level": 0 if mode == "fix" else 2 if mode in {"boss", "build"} else 4,
                              "minutes": 15 if mode == "boss" else 5, "difficulty": 2 if mode == "boss" else 1,
                              "starter": initial_code(language, "solve", parameters, body), "cases": tests,
                              "example": example,
                              "practice_key": f"github:{key}:fix" if mode == "example" else "",
                              "solution": initial_code(language, "solve", parameters, solution),
                              "explanation": "return gibt den Wert des Ausdrucks an den Aufrufer zurück." if example else ""})
        if len(exercises) >= 10:
            break
    return exercises


class LearningSources:
    def __init__(self, app):
        self.app = app
        self.queue = app.queue
        self.github = app.repositories
        self.lock = Lock()
        self.last_sync = None
        self.status = None
        with self.queue.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS learning_sources (
                    repo TEXT PRIMARY KEY COLLATE NOCASE, enabled INTEGER NOT NULL,
                    authorization TEXT, synced TEXT, snapshot TEXT, error TEXT
                )
            """)

    def authorization(self):
        token = self.github.token()
        return hashlib.sha256(token.encode()).hexdigest() if token else None

    def catalog(self, refresh=False):
        listing = self.github.listing(refresh=refresh)
        entries = [entry for entry in listing["repositories"] if not entry["name"].lower().startswith("local/")
                   and (not entry.get("private") or listing.get("source") == "live")]
        entries_by_name = {entry["name"].lower(): entry for entry in entries}
        entries_by_name.setdefault(PUBLIC_EVA, {"name": "Timmdt/eva", "base": "main", "description": "EVA-Zentrale", "private": False})
        return listing["read_connected"], listing["warning"], entries_by_name

    def allowed(self, row, auth):
        return row and row["enabled"] and (not row["authorization"] or row["authorization"] == auth)

    def source_allowed(self, repo):
        with self.queue.connect() as db:
            row = db.execute("SELECT * FROM learning_sources WHERE repo=?", (repo,)).fetchone()
            return self.allowed(row, self.authorization())

    def state(self):
        connected, warning, catalog = self.catalog()
        auth = self.authorization()
        with self.queue.connect() as db:
            sources = {row["repo"]: row for row in db.execute("SELECT * FROM learning_sources")}
        entries = []
        for name in sorted(set(catalog) | set(sources)):
            row = sources.get(name)
            entry = catalog.get(name)
            if entry is None and not self.allowed(row, auth):
                continue
            entry = entry or {"name": name, "private": bool(row and row["authorization"])}
            enabled = bool(self.allowed(row, auth))
            snapshot = json.loads(row["snapshot"]) if enabled and row["snapshot"] else {}
            snapshot.pop("exercises", None)
            entries.append({"repo": name, "name": entry["name"], "description": SENSITIVE.sub("[entfernt]", entry.get("description", "")),
                            "private": bool(entry.get("private") or (row and row["authorization"])),
                            "enabled": enabled, "synced": row["synced"] if enabled else None,
                            "error": row["error"] if enabled else None, **snapshot})
        return {"repositories": entries, "connected": connected, "warning": warning, "sync": self.status}

    def exercises(self):
        auth = self.authorization()
        with self.queue.connect() as db:
            rows = db.execute("SELECT * FROM learning_sources WHERE enabled AND snapshot IS NOT NULL").fetchall()
        return [current_exercise(exercise) for row in rows if self.allowed(row, auth)
                for exercise in json.loads(row["snapshot"])["exercises"]
                if "drei zusätzliche Einheiten" not in exercise["prompt"]]

    def toggle(self, data):
        repo = repository_name(data.get("repo"))
        enabled = data.get("enabled")
        if type(enabled) is not bool:
            raise ValueError("Wähle, ob die Lernquelle aktiv sein soll.")
        auth = None
        if enabled:
            token = self.github.token() if data.get("authorize_private") is True else None
            meta = self.github.github(f"/repos/{repo}", token=token)
            if meta.get("private"):
                if not token:
                    raise ValueError("Bestätige ausdrücklich den Zugriff auf diese private Lernquelle.")
                auth = hashlib.sha256(token.encode()).hexdigest()
        with self.queue.connect() as db:
            db.execute("""
                INSERT INTO learning_sources(repo,enabled,authorization) VALUES(?,?,?)
                ON CONFLICT(repo) DO UPDATE SET enabled=excluded.enabled, authorization=excluded.authorization,
                                               snapshot=NULL, synced=NULL, error=NULL
            """, (repo, int(enabled), auth))
        if enabled:
            self.start()
        return {"enabled": enabled}

    def start(self, *, periodic=False):
        if not self.lock.acquire(blocking=False):
            return {"running": True}
        now = datetime.now(timezone.utc)
        if periodic and self.last_sync and now - self.last_sync < timedelta(hours=6):
            self.lock.release()
            return {"running": False}
        self.last_sync = now
        self.status = {"running": True, "finished": None}
        Thread(target=self.sync, daemon=True, name="eva-learning-sync").start()
        return self.status

    def sync(self):
        try:
            warning = ""
            try:
                self.catalog(refresh=True)
            except (Failure, OSError, ValueError, KeyError, TypeError) as error:
                warning = str(error)[:250]
            token = self.github.token()
            auth = hashlib.sha256(token.encode()).hexdigest() if token else None
            with self.queue.connect() as db:
                rows = db.execute("SELECT * FROM learning_sources WHERE enabled ORDER BY synced, repo").fetchall()
            for row in rows:
                if not self.allowed(row, auth):
                    continue
                try:
                    snapshot = self.scan(row, token if row["authorization"] else None)
                    payload = json.dumps(snapshot, ensure_ascii=False)
                    error = None
                except (Failure, OSError, ValueError, KeyError, TypeError) as exc:
                    payload, error = None, str(exc)[:250]
                with self.queue.connect() as db:
                    db.execute("""
                        UPDATE learning_sources SET synced=?, snapshot=?, error=?
                        WHERE repo=? AND enabled AND authorization IS ?
                    """, (timestamp(), payload, error, row["repo"], row["authorization"]))
            self.status = {"running": False, "finished": timestamp(), "warning": warning}
        except (Failure, OSError, ValueError, KeyError, TypeError) as error:
            self.status = {"running": False, "finished": timestamp(), "warning": str(error)[:250]}
        finally:
            self.lock.release()

    def scan(self, row, token):
        repo = row["repo"]
        root = f"/repos/{repo}"
        meta = self.github.github(root, token=token)
        if meta.get("private") and not token:
            raise Failure("Die Lernquelle braucht eine ausdrückliche private Freigabe.")
        branch = quote(meta.get("default_branch") or "main", safe="")
        commit = self.github.github(f"{root}/commits/{branch}", token=token)
        head, tree_id = commit["sha"], commit["commit"]["tree"]["sha"]
        if not SHA.fullmatch(head) or not SHA.fullmatch(tree_id):
            raise Failure("GitHub hat keinen eindeutigen Commit geliefert.")
        tree = self.github.github(f"{root}/git/trees/{tree_id}?recursive=1", token=token)
        eligible = [entry for entry in tree["tree"] if entry.get("type") == "blob"
                    and entry.get("mode") in {"100644", "100755"} and safe_learning_path(entry.get("path"))]
        paths = [entry["path"] for entry in eligible]
        languages = sorted({EXTENSIONS[PurePosixPath(path).suffix.lower()] for path in paths
                            if PurePosixPath(path).suffix.lower() in EXTENSIONS})
        topics = ["functions", *(topic for topic, words in TOPIC_PATHS.items()
                                if any(word in path.lower() for word in words for path in paths))]
        components = sorted({path.split("/", 1)[0] for path in paths})[:24]
        component_details = []
        for component in components:
            count = sum(path == component or path.startswith(component + "/") for path in paths)
            component_details.append({"name": component, "files": count,
                                      "difficulty": 3 if count > 40 else 2 if count > 8 else 1})
        technologies = sorted({MANIFESTS[PurePosixPath(path).name] for path in paths if PurePosixPath(path).name in MANIFESTS})
        exercises = []
        for language in LANGUAGES:
            samples = [entry for entry in eligible if EXTENSIONS.get(PurePosixPath(entry["path"]).suffix.lower()) == language
                       and type(entry.get("size")) is int and 0 < entry["size"] <= 16000
                       and SHA.fullmatch(entry.get("sha", ""))]
            # Prefer concise existing files without considering their contents or README instructions.
            samples.sort(key=lambda entry: (not (repo == PUBLIC_EVA and entry["path"] == EVA_EXAMPLE),
                                            entry["size"] < 90, entry["size"], entry["path"]))
            explanation = None
            for entry in samples[:6]:
                try:
                    data = self.github.github(f"{root}/git/blobs/{entry['sha']}", token=token)
                    if data.get("encoding") != "base64":
                        continue
                    source = base64.b64decode(data["content"]).decode("utf-8")
                except (Failure, OSError, ValueError, KeyError, UnicodeError):
                    continue
                found = source_exercises(repo, head, entry["path"], language, source, bool(token))
                if found:
                    exercises.extend(found)
                    break
                if language == "python" and explanation is None:
                    explanation = python_explanation(repo, head, entry["path"], source)
            if explanation:
                exercises.append(explanation)
            first = samples[0]["path"] if samples else None
            if first and len(components) > 1:
                exercises.append({
                    "key": f"github:{repo}:{head}:{language}:architecture", "language": language,
                    "topic": "architecture", "difficulty": 2, "title": "Komponenten und Datenfluss",
                    "mode": "example", "minutes": 15, "starter": "\n".join(components),
                    "prompt": "Die Ordnerübersicht zeigt, wo sich die Komponenten des Projekts befinden. "
                              "Über die Quelldatei kannst du von der Struktur in den konkreten Code wechseln.",
                    "rubric": ("Plausible Zuständigkeiten", "Nachvollziehbarer Datenfluss", "Belegte Aussagen und gekennzeichnete Annahmen"),
                    "hints": ("Suche einen Einstiegspunkt.", "Verfolge Daten vom Einstieg über Verarbeitung bis zur Ausgabe.", "Trenne beobachtete Struktur von Vermutungen."),
                    "source": {"repo": repo, "commit": head, "path": first},
                })
                exercises.append({
                    "key": f"github:{repo}:{head}:{language}:component-plan", "language": language,
                    "topic": "architecture", "level": 10, "unit": "boundary", "difficulty": 3,
                    "title": "Eine Komponente im Repository planen", "mode": "architect", "minutes": 20,
                    "starter": "\n".join(components),
                    "prompt": "Plane, wie eine neue Eingabe geprüft und verarbeitet wird. Ordne die Schritte passenden Ordnern zu "
                              "und beschreibe den Datenfluss sowie den Umgang mit ungültigen Eingaben.",
                    "rubric": ("Konkrete Zuordnung von mindestens zwei Verantwortlichkeiten",
                               "Nachvollziehbarer Datenfluss von Eingabe bis Ausgabe",
                               "Fehlerbehandlung vor der Verarbeitung"),
                    "hints": ("Beginne bei der Eingabe.", "Benutze die sichtbaren Komponenten als Orientierung.",
                              "Trenne Prüfung, Verarbeitung und Ausgabe."),
                    "source": {"repo": repo, "commit": head, "path": first},
                })
        return {"updated": meta.get("pushed_at"), "languages": languages, "topics": topics,
                "difficulty": 3 if len(paths) > 400 else 2 if len(paths) > 40 else 1,
                "components": components, "component_details": component_details, "technologies": technologies, "paths": paths[:80],
                "commit": head, "truncated": bool(tree.get("truncated")),
                "exercises": exercises}
