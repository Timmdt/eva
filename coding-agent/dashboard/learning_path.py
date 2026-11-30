"""Vetted lessons and competency prerequisites, independent of RPG XP."""

from collections import defaultdict
from itertools import product
from zoneinfo import ZoneInfo

from .learning_content import LANGUAGES, initial_code

DEFAULT_ZONE = "Europe/Berlin"
LEVELS = (
    ("Code entdecken", {"values": "Erste Variablen", "expressions": "Ausdrücke", "sequence": "Anweisungen in Reihenfolge"}),
    ("Grundlagen", {"numbers": "Zahlen und Operatoren", "text": "Textwerte", "io": "Eingaben und Ausgaben"}),
    ("Bedingungen", {"comparison": "Vergleiche", "branch": "if und else", "boolean": "Logische Operatoren"}),
    ("Schleifen", {"loop": "for und while", "loop_control": "break und continue"}),
    ("Funktionen", {"function": "Parameter und Rückgabe", "composition": "Funktionen und Gültigkeitsbereich"}),
    ("Datenstrukturen", {"list": "Listen und Arrays", "lookup": "Maps und Sets"}),
    ("Dateien und Module", {"files": "Dateien lesen und schreiben", "modules": "Module, JSON und Fehlerbehandlung"}),
    ("Objektorientierung", {"object": "Klassen und Objekte", "contract": "Vererbung und Schnittstellen"}),
    ("Fortgeschrittene Entwicklung", {"api": "HTTP und REST", "database": "Datenbanken", "async": "Asynchrone Verarbeitung",
                                       "testing": "Tests und Debugging"}),
    ("Eigene Anwendungen", {"application": "Anforderungen umsetzen", "components": "Mehrere Dateien verbinden"}),
    ("Softwarearchitektur", {"state": "Zustandsmaschinen", "boundary": "Komponenten, Sicherheit und Wartbarkeit"}),
)
UNIT_LEVEL = {unit: level for level, (_, units) in enumerate(LEVELS) for unit in units}
UNIT_LABELS = {unit: label for _, units in LEVELS for unit, label in units.items()}

# title, unit, prompt, parameters, working body, partial body, test cases, optional Java types/return
FOUNDATIONS = (
    ("variable", "values", "Eine Variable ändern", "Lege punkte mit dem Wert 2 an und gib punkte zurück.",
     (), ("let punkte = 2", "return punkte"), ("let punkte = 1", "return punkte"), (([], 2),)),
    ("variable-copy", "values", "Einen Wert übernehmen", "Speichere die Eingabe in ziel und gib ziel zurück.",
     ("value",), ("let ziel = value", "return ziel"), ("let ziel = 0", "return ziel"), (([4], 4), ([-3], -3))),
    ("variable-update", "values", "Einen Wert aktualisieren", "Ersetze den alten Wert durch den neuen Wert. Gib den aktualisierten Wert zurück.",
     ("old", "newValue"), ("let value = old", "value = newValue", "return value"), ("let value = old", "return value"),
     (([7, 3], 3), ([-2, 0], 0))),
    ("double", "expressions", "Einen Ausdruck auswerten", "Verdopple die Eingabe. Bei 4 soll 8 herauskommen.",
     ("value",), ("return value * 2",), ("return value",), (([4], 8), ([-3], -6), ([0], 0))),
    ("difference", "expressions", "Einen Ausdruck ändern", "Ziehe den zweiten Wert vom ersten ab.",
     ("left", "right"), ("return left - right",), ("return left + right",), (([8, 3], 5), ([-1, 7], -8))),
    ("sequence", "sequence", "Zwei Anweisungen verbinden", "Verdopple den Wert und erhöhe danach das Ergebnis um eins.",
     ("value",), ("let result = value * 2", "result = result + 1", "return result"), ("let result = value * 2", "return result"),
     (([3], 7), ([0], 1), ([-4], -7))),
    ("sequence-order", "sequence", "Die Reihenfolge ausprobieren", "Erhöhe zuerst value um eins und verdopple danach das Ergebnis.",
     ("value",), ("let result = value + 1", "result = result * 2", "return result"), ("let result = value + 1", "return result"),
     (([3], 8), ([0], 2), ([-4], -6))),
    ("hours", "numbers", "Minuten berechnen", "Wandle die übergebene Stundenzahl in Minuten um.",
     ("hours",), ("return hours * 60",), ("return hours",), (([2], 120), ([0], 0), ([12], 720))),
    ("remainder", "numbers", "Einen Rest berechnen", "Gib zurück, wie viele Minuten nach Abzug voller Stunden übrig bleiben. Die Eingabe ist nicht negativ.",
     ("minutes",), ("return minutes % 60",), ("return minutes",), (([125], 5), ([59], 59), ([60], 0), ([0], 0))),
    ("greeting", "text", "Text verbinden", 'Gib für den Namen den Text "Hallo " gefolgt vom Namen zurück.',
     ("name",), ('return "Hallo " + name',), ("return name",), ((["EVA"], "Hallo EVA"), (["Sam"], "Hallo Sam")), {"name": "String"}, "String"),
    ("message", "text", "Einen Text ergänzen", 'Füge dem Text am Ende das Zeichen "!" hinzu.',
     ("text",), ('return text + "!"',), ("return text",), ((["Start"], "Start!"), ([""], "!")), {"text": "String"}, "String"),
    ("input", "io", "Eine Eingabe weiterreichen", "Die Funktion bekommt einen eingegebenen Namen. Gib ihn unverändert für die Anzeige zurück.",
     ("name",), ("return name",), ('return ""',), ((["EVA"], "EVA"), (["Ada"], "Ada")), {"name": "String"}, "String"),
    ("output", "io", "Eine Ausgabe vorbereiten", 'Erzeuge aus dem eingegebenen Namen den Ausgabetext "Profil: " gefolgt vom Namen.',
     ("name",), ('return "Profil: " + name',), ("return name",), ((["EVA"], "Profil: EVA"), (["X"], "Profil: X")), {"name": "String"}, "String"),
    ("sum-input", "io", "Zwei Eingaben verarbeiten", "Addiere die zwei übergebenen Werte für die Ausgabe.",
     ("left", "right"), ("return left + right",), ("return left",), (([5, 5], 10), ([-2, 1], -1), ([0, 0], 0))),
    ("positive", "comparison", "Größer als null erkennen", "Gib true zurück, wenn value größer als null ist.",
     ("value",), ("return value > 0",), ("return value >= 0",), (([2], True), ([0], False), ([-1], False)), {}, "boolean"),
    ("limit", "comparison", "Eine Grenze einschließen", "Gib true zurück, wenn value mindestens limit erreicht.",
     ("value", "limit"), ("return value >= limit",), ("return value > limit",), (([4, 4], True), ([3, 4], False), ([5, 4], True)), {}, "boolean"),
    ("same", "comparison", "Gleiche Werte vergleichen", "Gib true zurück, wenn beide Zahlen gleich sind.",
     ("left", "right"), ("return left == right",), ("return left != right",), (([2, 2], True), ([2, 3], False)), {}, "boolean"),
    ("lower-bound", "branch", "Im if-Zweig korrigieren", "Gib den Wert zurück. Werte unter null sollen stattdessen null werden.",
     ("value",), ("if value < 0", "  return 0", "return value"), ("return value",), (([-2], 0), ([0], 0), ([4], 4))),
    ("ticket", "branch", "Zwei Zweige einsetzen", "Unter 18 kostet die Karte 5. Ab 18 kostet sie 10.",
     ("age",), ("if age < 18", "  return 5", "else", "  return 10"), ("return 10",), (([17], 5), ([18], 10), ([3], 5))),
    ("range", "boolean", "Zwei Bedingungen verbinden", "Gib true zurück, wenn value zwischen 1 und 10 liegt. Beide Grenzen zählen dazu.",
     ("value",), ("return value >= 1 and value <= 10",), ("return value >= 1",),
     (([1], True), ([10], True), ([0], False), ([11], False)), {}, "boolean"),
    ("commands", "boolean", "Einen von zwei Befehlen erkennen", "Gib true zurück, wenn code den Wert 1 oder 2 hat.",
     ("code",), ("return code == 1 or code == 2",), ("return code == 1",),
     (([1], True), ([2], True), ([0], False), ([3], False)), {}, "boolean"),
)

EXTENSIONS = (
    ("repeat", "loop", "Eine Schleife zählen lassen", "Zähle von 0 bis ausschließlich limit. Gib die Anzahl der Schritte zurück.",
     ("limit",), ("let index = 0", "while index < limit", "  index = index + 1", "return index"),
     ("return 0",), (([6], 6), ([0], 0), ([-2], 0))),
    ("sum", "loop", "Eine Sammlung aufsummieren", "Addiere alle Werte der Eingabe values.",
     ("values",), ("let total = 0", "for value in values", "  total = total + value", "return total"), ("return 0",),
     (([[5, -2, 1]], 4), ([[]], 0), ([[-2, -3]], -5))),
    ("stop", "loop_control", "Am ersten negativen Wert abbrechen", "Addiere Werte nur bis zum ersten negativen Wert.",
     ("values",), ("let total = 0", "for value in values", "  if value < 0", "    break", "  total = total + value", "return total"),
     ("let total = 0", "for value in values", "  total = total + value", "return total"), (([[2, 3, -1, 4]], 5), ([[-1, 3]], 0), ([[]], 0))),
    ("skip", "loop_control", "Ungültige Werte überspringen", "Überspringe negative Werte mit continue und addiere die übrigen Werte.",
     ("values",), ("let total = 0", "for value in values", "  if value < 0", "    continue", "  total = total + value", "return total"),
     ("let total = 0", "for value in values", "  total = total + value", "return total"), (([[2, -4, 5]], 7), ([[-1]], 0), ([[]], 0))),
    ("combine-values", "function", "Eine Funktion mit zwei Parametern", "Multipliziere preis mit anzahl und gib den Gesamtpreis zurück.",
     ("preis", "anzahl"), ("return preis * anzahl",), ("return preis",), (([3, 4], 12), ([7, 0], 0), ([4, 1], 4))),
    ("range-length", "function", "Eine Zeitspanne zurückgeben", "Ziehe start von ende ab und gib die Differenz zurück.",
     ("start", "ende"), ("return ende - start",), ("return ende",), (([2, 5], 3), ([3, 3], 0), ([4, 7], 3))),
    ("scope", "composition", "Zwischenergebnisse benennen", "Berechne den Nettobetrag aus basis und abzug in einer lokalen Variable. Verdopple anschließend den Nettobetrag.",
     ("basis", "abzug"), ("let netto = basis - abzug", "return netto * 2"), ("return basis * 2",), (([8, 3], 10), ([2, 2], 0), ([9, 1], 16))),
    ("scope-cost", "composition", "Eine Zwischensumme weiterverarbeiten", "Berechne zuerst den Gesamtpreis aus preis und anzahl. Rechne danach versand hinzu.",
     ("preis", "anzahl", "versand"), ("let subtotal = preis * anzahl", "return subtotal + versand"), ("return preis + versand",),
     (([3, 4, 2], 14), ([7, 0, 5], 5), ([4, 1, 0], 4))),
    ("count", "list", "Ein Array untersuchen", "Zähle die Werte, die echt größer als limit sind.",
     ("values", "limit"), ("let total = 0", "for value in values", "  if value > limit", "    total = total + 1", "return total"),
     ("return 0",), (([[1, 5, 4], 4], 1), ([[], 0], 0), ([[4, 4, 6], 4], 1))),
    ("minimum-count", "list", "Passende Elemente aus einem Array zählen", "Zähle alle Werte aus values, die höchstens limit sind.",
     ("values", "limit"), ("let result = 0", "for value in values", "  if value <= limit", "    result = result + 1", "return result"),
     ("return 0",), (([[2, 1, 3], 2], 2), ([[], 0], 0), ([[8, 7], 6], 0))),
    ("status", "api", "HTTP-Statuswerte unterscheiden", "Gib true für erfolgreiche HTTP-Antworten von 200 bis einschließlich 299 zurück.",
     ("statusCode",), ("return statusCode >= 200 and statusCode < 300",), ("return statusCode >= 200",),
     (([200], True), ([299], True), ([301], False), ([404], False)), {}, "boolean"),
    ("route", "api", "Einen Endpunkt auswählen", 'Gib "/health" zurück, wenn kind 0 ist, sonst "/tasks".',
     ("kind",), ('if kind == 0', '  return "/health"', 'return "/tasks"'), ('return "/tasks"',),
     (([0], "/health"), ([1], "/tasks"), ([9], "/tasks")), {}, "String"),
    ("query", "database", "Eine Datenbankabfrage vorbereiten", 'Gib die feste Abfrage SELECT name FROM users WHERE id = ? zurück. Die ID wird separat gebunden.',
     ("id",), ('return "SELECT name FROM users WHERE id = ?"',), ('return "SELECT name FROM users"',),
     (([1], "SELECT name FROM users WHERE id = ?"), ([42], "SELECT name FROM users WHERE id = ?")), {}, "String"),
    ("filter-query", "database", "Einen Filter als Parameter binden",
     "Gib SELECT id FROM messages WHERE status = ? zurück. status wird später separat gebunden.",
     ("statusCode",), ('return "SELECT id FROM messages WHERE status = ?"',), ('return "SELECT id FROM messages"',),
     (([0], "SELECT id FROM messages WHERE status = ?"), ([1], "SELECT id FROM messages WHERE status = ?")), {}, "String"),
    ("job-ready", "async", "Auf abgeschlossene Arbeit reagieren", "Liefere das Ergebnis nur, wenn der Job fertig ist. Liefere sonst null als Zahl 0.",
     ("ready", "result"), ("if ready", "  return result", "return 0"), ("return result",),
     (([True, 16], 16), ([False, 99], 0), ([True, 0], 0)), {"ready": "boolean"}),
    ("job-count", "async", "Ein fertiges Ergebnis zusammenführen", "Addiere das neue Ergebnis nur, wenn der Job fertig ist.",
     ("ready", "previous", "result"), ("if ready", "  return previous + result", "return previous"), ("return previous",),
     (([True, 2, 4], 6), ([False, 3, 9], 3)), {"ready": "boolean"}),
    ("bound", "testing", "Eine Randbedingung reparieren", "Gib true für Werte im geschlossenen Intervall 0 bis 100 zurück.",
     ("value",), ("return value >= 0 and value <= 100",), ("return value > 0 and value <= 100",),
     (([0], True), ([100], True), ([-1], False), ([101], False)), {}, "boolean"),
    ("discount-limit", "testing", "Einen Randfall bei einer Preisregel testen", "Gib 1 zurück, wenn preis mindestens 50 beträgt. Sonst gib 0 zurück.",
     ("preis",), ("if preis >= 50", "  return 1", "return 0"), ("if preis > 50", "  return 1", "return 0"),
     (([49], 0), ([50], 1), ([51], 1))),
    ("budget", "application", "Ein Budget prüfen", "Gib die verbleibende Geldmenge zurück. Zähle alle Ausgaben, und begrenze das Ergebnis mindestens auf null.",
     ("values", "budget"), ("let remaining = budget", "for cost in values", "  remaining = remaining - cost",
                            "if remaining < 0", "  return 0", "return remaining"), ("return budget",),
     (([[3, 2], 7], 2), ([[4, 5], 3], 0), ([[], 3], 3))),
    ("budget-overrun", "application", "Ein Budgetdefizit anzeigen", "Gib den Betrag zurück, um den die Ausgaben das Budget übersteigen. Liefere sonst null als Zahl 0.",
     ("values", "budget"), ("let spent = 0", "for cost in values", "  spent = spent + cost", "if spent > budget",
                            "  return spent - budget", "return 0"), ("return 0",),
     (([[4, 5], 7], 2), ([[1, 3], 4], 0), ([[], 3], 0))),
    ("transition", "state", "Einen Zustandswechsel absichern", "Zustand 0 wartet, 1 läuft und 2 ist fertig. Erhöhe den Zustand nur bei event 1 und solange der Zustand kleiner als 2 ist.",
     ("state", "event"), ("if event == 1 and state < 2", "  return state + 1", "return state"), ("return state + 1",),
     (([0, 1], 1), ([1, 1], 2), ([2, 1], 2), ([1, 0], 1))),
    ("cancel-state", "state", "Abbruch nur im laufenden Zustand zulassen", "Zustand 1 bedeutet läuft. Setze nur bei event 2 und Zustand 1 den Zustand auf 3.",
     ("state", "event"), ("if state == 1 and event == 2", "  return 3", "return state"), ("return state",),
     (([1, 2], 3), ([0, 2], 0), ([2, 2], 2), ([1, 0], 1))),
)


def local_date(value, zone=DEFAULT_ZONE):
    return value.astimezone(ZoneInfo(zone)).date()


def code_lessons():
    specs = FOUNDATIONS + EXTENSIONS
    siblings = defaultdict(list)
    for spec in specs:
        siblings[spec[1]].append(spec)
    lessons = []
    for language, spec in product(LANGUAGES, specs):
        key, unit, title, prompt, args, body, partial, cases, *typed = spec
        types = typed[0] if typed else {}
        returns = typed[1] if len(typed) > 1 else "int"
        level = UNIT_LEVEL[unit]
        base = f"path:{language}:{key}"
        alternatives = siblings[unit]
        alternate = alternatives[(alternatives.index(spec) + 1) % len(alternatives)][0]
        companion = next((item for item in alternatives if item != spec), spec)
        if companion == spec:
            neutral = {"String": '"Text"', "boolean": "False"}.get(returns, "0")
            sample = initial_code(language, "beispiel", (), (f"return {neutral}",), returns=returns)
        else:
            sample = initial_code(language, "beispiel", companion[4], companion[5],
                                  types=companion[8] if len(companion) > 8 else {},
                                  returns=companion[9] if len(companion) > 9 else "int")
        solution = initial_code(language, "solve", args, body, types=types, returns=returns)
        starter = initial_code(language, "solve", args, partial, types=types, returns=returns)
        default = {"String": '""', "boolean": "False"}.get(returns, "0")
        scaffold = initial_code(language, "solve", args, (f"return {default}",), types=types, returns=returns)
        if key == "variable":
            scaffold = initial_code(language, "solve", (), ("let punkte = 3", "return punkte"))
        detail = {
            "values": "Eine Variable gibt einem Wert einen Namen. Setze einen Wert in der Zuweisung und verfolge ihn bis zur Rückgabe.",
            "expressions": "Ein Ausdruck berechnet einen neuen Wert. Die Rückgabe liefert ihn an die Stelle, die die Funktion aufgerufen hat.",
            "sequence": "Anweisungen laufen der Reihe nach. Jede Zeile kann den Wert verändern, den die nächste bekommt.",
            "io": "Der Parameter steht hier für die Benutzereingabe. Der Rückgabewert wird im Test wie eine Ausgabe behandelt.",
            "branch": "Die Bedingung bestimmt den ausgeführten Zweig. Ein return beendet die Funktion mit dem ausgewählten Wert.",
            "boolean": "and verlangt zwei zutreffende Bedingungen. Bei or reicht eine zutreffende Bedingung.",
        }.get(unit, f"{UNIT_LABELS[unit]} wird hier an einer einzelnen Funktion geübt. Vergleiche einen normalen Eingabewert mit einem Grenzfall.")
        if key == "variable":
            sample = initial_code(language, "beispiel", (), ("let punkte = 1", "return punkte"))
        common = {"language": language, "topic": unit, "unit": unit, "level": level,
                  "difficulty": min(3, 1 + level // 4), "title": title, "function": "solve", "cases": cases,
                  "solution": solution, "partial": starter, "concept_example": sample, "explanation": detail,
                  "rubric": (UNIT_LABELS[unit], "Vorgegebene Rückgabewerte und Randfälle"),
                  "hints": (f"Bearbeite die Zeile, die den Rückgabewert beeinflusst. {prompt}",
                            detail, "Übernimm den Aufbau aus dem Beispiel und setze die Werte der Aufgabe ein."),
                  "followup": f"path:{language}:{alternate}:independent"}
        duration = 5 if level <= 2 else 10 if level <= 5 else 15 if level <= 8 else 20
        lessons.extend((
            {**common, "key": base + ":build", "mode": "build", "minutes": duration, "prompt": prompt,
             "starter": starter, "example": sample},
            {**common, "key": base + ":independent", "mode": "build", "minutes": duration,
             "title": title + " · selbstständig", "prompt": prompt, "starter": scaffold, "independent": True},
            {**common, "key": base + ":debug", "mode": "fix", "minutes": duration,
             "title": title + " · Debug", "prompt": prompt + " Korrigiere den fehlerhaften Abschnitt.", "starter": starter, "example": sample},
        ))
    return lessons


NATIVE = {
    "lookup": (
        "distinct", "Verschiedene Werte zählen", "Benutze ein Set, um doppelte Werte zu entfernen. Gib die Anzahl verschiedener Werte zurück.",
        (([[1, 1, 3]], 2), ([[]], 0), ([[-2, 0, -2, 5]], 3)),
        {
            "python": "def solve(values):\n    return len(set(values))\n",
            "javascript": "function solve(values) {\n    return new Set(values).size;\n}\n",
            "php": "<?php\nfunction solve($values) {\n    return count(array_unique($values));\n}\n",
            "java": "class Solution {\n    static int solve(int[] values) {\n        var seen = new java.util.HashSet<Integer>();\n        for (int value : values) seen.add(value);\n        return seen.size();\n    }\n}\n",
        },
        "Ein Set speichert jeden Wert einmal. Seine Größe entspricht der Zahl verschiedener Werte.",
    ),
    "files": (
        "read-count", "Einen gespeicherten Wert lesen", "Lies die Zahl aus werte.txt im Übungsverzeichnis. Gib sie erhöht um delta zurück.",
        (([2], 9), ([-3], 4), ([0], 7)),
        {
            "python": "from pathlib import Path\n\ndef solve(delta):\n    saved = int(Path('werte.txt').read_text())\n    return saved + delta\n",
            "javascript": "const fs = require('node:fs');\nfunction solve(delta) {\n    const saved = Number(fs.readFileSync('werte.txt', 'utf8'));\n    return saved + delta;\n}\n",
            "php": "<?php\nfunction solve($delta) {\n    $saved = (int) file_get_contents('werte.txt');\n    return $saved + $delta;\n}\n",
            "java": "class Solution {\n    static int solve(int delta) throws java.io.IOException {\n        int saved = Integer.parseInt(java.nio.file.Files.readString(java.nio.file.Path.of(\"werte.txt\")).trim());\n        return saved + delta;\n    }\n}\n",
        },
        "Eine Datei liefert Text. Wandle den gespeicherten Text in eine Zahl um, bevor du damit rechnest.",
    ),
    "modules": (
        "load-settings", "JSON-Konfiguration lesen", "Lies die Zahl offset aus lesson.json. Addiere sie zu value. Die Übungsdatei enthält ein gültiges JSON-Objekt.",
        (([1], 5), ([-2], 2), ([0], 4)),
        {
            "python": "import json\nfrom pathlib import Path\n\ndef solve(value):\n    config = json.loads(Path('lesson.json').read_text())\n    return value + config['offset']\n",
            "javascript": "const config = require('./lesson.json');\nfunction solve(value) {\n    return value + config.offset;\n}\n",
            "php": "<?php\nfunction solve($value) {\n    $config = json_decode(file_get_contents('lesson.json'), true, 512, JSON_THROW_ON_ERROR);\n    return $value + $config['offset'];\n}\n",
            "java": "class Solution {\n    static int solve(int value) throws java.io.IOException {\n        int offset = Integer.parseInt(java.nio.file.Files.readString(java.nio.file.Path.of(\"lesson.json\")).replaceAll(\"[^0-9]\", \"\"));\n        return value + offset;\n    }\n}\n",
        },
        "Die Übung trennt einen gespeicherten Parameter von der Berechnung. Für den einfachen Java-Übungsdatensatz ist der Wert eine einzelne positive Ganzzahl.",
    ),
    "object": (
        "counter", "Ein Objekt mit Anfangswert verwenden", "Erstelle einen Zähler mit start als Anfangswert. Erhöhe ihn einmal und gib seinen aktuellen Wert zurück.",
        (([2], 3), ([-3], -2), ([10], 11)),
        {
            "python": "class Counter:\n    def __init__(self, value):\n        self.value = value\n\n    def increment(self):\n        self.value += 1\n\ndef solve(start):\n    counter = Counter(start)\n    counter.increment()\n    return counter.value\n",
            "javascript": "class Counter {\n    constructor(value) { this.value = value; }\n    increment() { this.value++; }\n}\nfunction solve(start) {\n    const counter = new Counter(start);\n    counter.increment();\n    return counter.value;\n}\n",
            "php": "<?php\nclass Counter {\n    public function __construct(public int $value) {}\n    public function increment() { $this->value++; }\n}\nfunction solve($start) {\n    $counter = new Counter($start);\n    $counter->increment();\n    return $counter->value;\n}\n",
            "java": "class Solution {\n    static class Counter {\n        int value;\n        Counter(int value) { this.value = value; }\n        void increment() { value++; }\n    }\n    static int solve(int start) {\n        var counter = new Counter(start);\n        counter.increment();\n        return counter.value;\n    }\n}\n",
        },
        "Der Konstruktor speichert den Anfangswert. Die Methode ändert den Zustand dieses einen Objekts.",
    ),
    "contract": (
        "service", "Eine austauschbare Implementierung nutzen", "Verwende den bereitgestellten Vergünstigungsdienst. Gib den Preis nach Abzug der Vergünstigung zurück.",
        (([8], 6), ([5], 3), ([2], 0)),
        {
            "python": "class Rabatt:\n    def abzug(self):\n        raise NotImplementedError\n\nclass Fest(Rabatt):\n    def abzug(self):\n        return 2\n\ndef solve(price):\n    service = Fest()\n    return price - service.abzug()\n",
            "javascript": "class Rabatt { abzug() { throw new Error('Implementierung fehlt'); } }\nclass Fest extends Rabatt { abzug() { return 2; } }\nfunction solve(price) {\n    const service = new Fest();\n    return price - service.abzug();\n}\n",
            "php": "<?php\ninterface Rabatt { public function abzug(): int; }\nclass Fest implements Rabatt { public function abzug(): int { return 2; } }\nfunction solve($price) {\n    $service = new Fest();\n    return $price - $service->abzug();\n}\n",
            "java": "class Solution {\n    interface Rabatt { int abzug(); }\n    static class Fest implements Rabatt { public int abzug() { return 2; } }\n    static int solve(int price) {\n        Rabatt service = new Fest();\n        return price - service.abzug();\n    }\n}\n",
        },
        "Der Aufrufer verwendet nur die vereinbarte Methode. Eine andere Implementierung kann entscheiden, wie hoch der Abzug ausfällt.",
    ),
    "components": (
        "tasks-view", "Eine Ansicht mit einem zweiten Modul verbinden",
        "Nutze die bereitgestellte Funktion remaining für die Zahl offener Aufgaben. Gib die Zahl für die Anzeige zurück.",
        (([10, 4], 6), ([2, 9], 0), ([0, 0], 0)),
        {
            "python": "from lesson_support import remaining\n\ndef solve(total, done):\n    return remaining(total, done)\n",
            "javascript": "const {remaining} = require('./lesson_support');\nfunction solve(total, done) {\n    return remaining(total, done);\n}\n",
            "php": "<?php\nrequire __DIR__ . '/lesson_support.php';\nfunction solve($total, $done) {\n    return remaining($total, $done);\n}\n",
            "java": "class Solution {\n    static int solve(int total, int done) {\n        return LessonSupport.remaining(total, done);\n    }\n}\n",
        },
        "Das Hilfsmodul berechnet die offenen Aufgaben. Die Ansicht übergibt die Rohdaten und verwendet den Rückgabewert.",
    ),
}

SUPPORT = {
    "python": ("lesson_support.py", "def remaining(total, done):\n    return max(0, total - done)\n"),
    "javascript": ("lesson_support.js", "exports.remaining = (total, done) => Math.max(0, total - done);\n"),
    "php": ("lesson_support.php", "<?php\nfunction remaining($total, $done) { return max(0, $total - $done); }\n"),
    "java": ("LessonSupport.java", "class LessonSupport { static int remaining(int total, int done) { return Math.max(0, total - done); } }\n"),
}
SIGNATURES = {
    "lookup": ("values",), "files": ("delta",), "modules": ("value",), "object": ("start",),
    "contract": ("price",), "components": ("total", "done"),
}


def native_lessons():
    lessons = []
    for language, (unit, (key, title, prompt, cases, solutions, explain)) in product(LANGUAGES, NATIVE.items()):
        variables = SIGNATURES[unit]
        solution = solutions[language]
        scaffold = initial_code(language, "solve", variables, ("return 0",))
        lines = solution.splitlines(keepends=True)
        return_line = max(index for index, line in enumerate(lines) if line.lstrip().startswith("return "))
        suffix = "" if language == "python" else ";"
        lines[return_line] = " " * (len(lines[return_line]) - len(lines[return_line].lstrip())) + "return 0" + suffix + "\n"
        starter = "".join(lines)
        files = {
            "files": {"werte.txt": "7\n"}, "modules": {"lesson.json": '{"offset": 4}'},
            "components": dict([SUPPORT[language]]),
        }.get(unit, {})
        level = UNIT_LEVEL[unit]
        identifier = f"path:{language}:{key}"
        common = {"language": language, "topic": unit, "unit": unit, "level": level, "difficulty": min(3, 1 + level // 4),
                  "mode": "build", "minutes": 15 if level <= 8 else 25,
                  "title": title, "prompt": prompt, "function": "solve", "cases": cases, "files": files,
                  "solution": solution, "partial": starter, "concept_example": starter, "explanation": explain,
                  "rubric": (UNIT_LABELS[unit], "Richtiger Wert auch in Randfällen"),
                  "hints": ("Bearbeite die Rückgabe am Ende von solve.", explain, "Verfolge eine einzelne Eingabe bis zum Rückgabewert."),
                  "followup": identifier + ":independent"}
        variation_prompt, variation_cases, variation_solution = native_variation(unit, language, solution)
        lessons.extend((
            {**common, "key": identifier + ":build", "starter": starter, "example": starter},
            {**common, "key": identifier + ":independent", "starter": scaffold, "independent": True,
             "prompt": variation_prompt, "cases": variation_cases, "solution": variation_solution,
             "partial": starter, "followup": identifier + ":verify"},
            {**common, "key": identifier + ":verify", "starter": scaffold, "independent": True,
             "followup": identifier + ":independent"}
        ))
    return lessons


def native_variation(unit, language, solution):
    if unit == "lookup":
        expressions = {
            "python": ("len(set(values))", "len(values) - len(set(values))"),
            "javascript": ("new Set(values).size", "values.length - new Set(values).size"),
            "php": ("count(array_unique($values))", "count($values) - count(array_unique($values))"),
            "java": ("seen.size()", "values.length - seen.size()"),
        }
        old, new = expressions[language]
        return "Zähle, wie viele Wiederholungen entfernt werden müssen, damit jeder Wert nur einmal vorkommt.", (
            ([[1, 1, 3]], 1), ([[]], 0), ([[-2, 0, -2, 5]], 1), ([[4, 4, 4]], 2)), solution.replace(old, new)
    if unit == "files":
        return "Lies die gespeicherte Zahl und ziehe delta davon ab.", (([2], 5), ([-3], 10), ([0], 7)), solution.replace(" + ", " - ")
    if unit == "modules":
        return "Lies offset aus lesson.json und ziehe offset von value ab.", (([1], -3), ([-2], -6), ([4], 0)), solution.replace(" + ", " - ")
    if unit == "object":
        call = "$counter->increment();" if language == "php" else "counter.increment()" if language == "python" else "counter.increment();"
        line = next(line for line in solution.splitlines() if call in line)
        return "Erhöhe den Zähler zweimal über seine Methode.", (([2], 4), ([-3], -1), ([10], 12)), solution.replace(line, line + "\n" + line)
    if unit == "contract":
        return "Wende dieselbe Vergünstigung zweimal auf den Preis an. Verwende weiterhin die vereinbarte Methode.", (
            ([8], 4), ([5], 1), ([4], 0)), solution.replace(" - ", " - 2 * ")
    return "Berechne mit dem Hilfsmodul die offenen Aufgaben. Gib die dafür geplanten Minuten zurück, zwei je offener Aufgabe.", (
        ([10, 4], 12), ([2, 9], 0), ([1, 0], 2)), solution.replace("return remaining", "return 2 * remaining").replace(
            "return LessonSupport.remaining", "return 2 * LessonSupport.remaining")


WRITING = (
    ("name", "values", "Eine Variable lesen", "Beschreibe, welcher Wert gespeichert wird und wie er zur Rückgabe gelangt.",
     ("Die Variable punkte speichert 2", "return liefert den Wert 2 an den Aufrufer"),
     "Eine Anweisung speichert 2 unter dem Namen punkte. return gibt den aktuell gespeicherten Wert zurück."),
    ("username", "sequence", "Einen Namen speichern planen",
     "Eine kleine Anwendung soll einen eingegebenen Namen speichern und später anzeigen. Beschreibe Eingabe, Speicherung und Ausgabe.",
     ("Der Name ist ein Textwert", "Eine Variable oder ein Speicher hält den eingegebenen Wert", "Die Anzeige liest den gespeicherten Wert"),
     "Die Eingabe liefert den Namen als Text. Die Anwendung speichert diesen Text in einer Variable. Beim Anzeigen liest sie den Namen aus dieser Variable."),
    ("state", "state", "Einen Zustandswechsel erklären",
     "Erkläre die drei Zustände und warum ein Auftrag nach seiner Fertigstellung nicht wieder auf läuft gesetzt wird.",
     ("Wartet, läuft und fertig sind unterschiedliche Zustände", "Ein Ereignis löst einen Wechsel aus",
      "Ein fertiger Auftrag bleibt ohne ausdrücklich vorgesehenen Neustart fertig"),
     "Ein Auftrag wartet, läuft oder ist fertig. Ein Startereignis wechselt nur von wartet zu läuft. Ein fertiger Auftrag bleibt fertig, bis ein eigener Neustart vorgesehen ist."),
    ("boundary", "boundary", "Eine Nachricht in EVA einordnen",
     "Plane, wie EVA eine Nachricht annimmt, validiert und an die zuständige Komponente weiterleitet. Beschreibe auch einen Fehlerfall.",
     ("Eingabeannahme und Prüfung sind vom Verarbeiten getrennt", "Der Datenfluss führt von der validierten Nachricht zur zuständigen Komponente",
      "Ungültige Eingaben werden abgefangen, ohne Speicher oder Aktionen zu verändern"),
     "Ein Eingangsmodul liest die Nachricht, ein Prüfmodul prüft den Inhalt und ein Router leitet gültige Nachrichten weiter. Eine leere Nachricht führt zu einer Fehlermeldung. Speicher und Aktionen bleiben dabei unverändert."),
    ("privacy", "boundary", "Einen lesenden Repository-Zugriff planen",
     "Plane, wie EVA ein privates Repository als Lernquelle freigibt. Beschreibe Zustimmung, Leserechte und Datenfluss zur Übung.",
     ("Der Benutzer erteilt den Zugriff ausdrücklich", "Der Zugriff verwendet nur Leserechte",
      "Die Übung verarbeitet einen bereinigten Ausschnitt statt Zugangsdaten"),
     "Der Benutzer gibt das private Repository ausdrücklich frei. Danach liest die API einen Ausschnitt mit einem Token mit Leserechten. Der Lernansicht gibt sie den bereinigten Code ohne Zugangsdaten weiter."),
    ("routing", "boundary", "Benachrichtigungen in Komponenten aufteilen",
     "Eine App nimmt Benachrichtigungen an, sortiert sie nach Ziel und sendet sie an ein Ausgabemodul. Beschreibe je eine Verantwortung und den Umgang mit einem unbekannten Ziel.",
     ("Der Eingang nimmt Nachrichten entgegen", "Die Weiterleitung entscheidet anhand des Ziels",
      "Die Ausgabe sendet nur gültige Nachrichten oder meldet ein unbekanntes Ziel"),
     "Eine Eingabekomponente nimmt die Nachricht an. Die Weiterleitung bestimmt das Ziel und übergibt gültige Nachrichten an das passende Ausgabemodul. Bei einem unbekannten Ziel meldet sie einen Fehler und sendet nichts."),
)


def writing_lessons():
    for language, (name, unit, title, prompt, criteria, solution) in product(LANGUAGES, WRITING):
        arch = name == "username" or unit == "boundary"
        sample = initial_code(language, "beispiel", (), ("let punkte = 2", "return punkte")) if name == "name" else ""
        key = f"path:{language}:{name}:writing"
        yield {"key": key, "language": language, "topic": unit, "unit": unit, "mode": "architect" if arch else "explain",
               "level": UNIT_LEVEL[unit], "difficulty": 1 if UNIT_LEVEL[unit] < 3 else 3,
               "title": title, "prompt": prompt, "starter": sample,
               "minutes": 5 if UNIT_LEVEL[unit] < 3 else 30 if name == "privacy" else 20,
               "rubric": criteria, "solution": solution, "partial": criteria[0], "concept_example": sample,
               "hints": ("Geh die Aufgabe zuerst in einzelnen Schritten durch.", criteria[0],
                         "Beschreibe den Weg vom Start bis zum Ergebnis."),
               "independent": name in {"boundary", "privacy"},
               "followup": (f"path:{language}:{ {'values': 'variable-copy', 'sequence': 'sequence-order', 'state': 'transition'}[unit]}:independent"
                            if unit != "boundary" else f"path:{language}:{'privacy' if name == 'boundary' else 'boundary'}:writing")}


def refactor_lessons(lessons):
    for lesson in lessons:
        if lesson["key"].endswith(":sequence:build") or lesson["key"].endswith(":scope:build"):
            starter = lesson["solution"].replace("result", "x").replace("netto", "x")
            yield {**lesson, "key": lesson["key"].removesuffix(":build") + ":refactor", "mode": "refactor",
                   "title": "Bessere Namen wählen", "prompt": "Gib der Variable x einen aussagekräftigen Namen und behalte die Rückgabewerte bei.",
                   "starter": starter}


def debugging_lessons(lessons):
    for item in lessons:
        if item["key"].endswith(":variable:build"):
            yield {**item, "key": item["key"].removesuffix(":build") + ":syntax", "mode": "fix",
                   "title": "Die Funktionszeile reparieren", "starter": item["solution"].replace("solve()", "solve("),
                   "prompt": "Schließe die leere Parameterliste von solve. Die Funktion soll weiterhin punkte mit dem Wert 2 zurückgeben.",
                   "hints": ("Achte auf die erste Zeile.", "Zu einer geöffneten Klammer gehört eine geschlossene.",
                             "Ergänze die schließende runde Klammer am Ende der Parameterliste.")}
        elif item["key"].endswith(":read-count:build"):
            yield {**item, "key": item["key"].removesuffix(":build") + ":runtime", "mode": "fix",
                   "title": "Einen Dateifehler beheben", "starter": item["solution"].replace("werte.txt", "fehlend.txt"),
                   "prompt": "Repariere den Dateinamen. Liest die Funktion werte.txt, bleibt die Berechnung unverändert.",
                   "hints": ("Vergleiche den Dateinamen mit den Übungsdateien.", "Lesefunktionen brauchen genau den vorhandenen Namen.",
                             "Wähle werte.txt als Eingabedatei.")}


def extended_lessons():
    console = {
        "python": 'name = input("Name: ")\nprint("Hallo " + name)\n',
        "javascript": 'const fs = require("node:fs");\nconst name = fs.readFileSync(0, "utf8").trim();\nconsole.log("Hallo " + name);\n',
        "php": '<?php\n$name = trim(fgets(STDIN));\necho "Hallo " . $name . PHP_EOL;\n',
        "java": 'import java.util.Scanner;\nclass Main {\n    public static void main(String[] args) {\n        String name = new Scanner(System.in).nextLine();\n        System.out.println("Hallo " + name);\n    }\n}\n',
    }
    writing = {
        "python": "from pathlib import Path\n\ndef solve(value):\n    Path('result.txt').write_text(str(value))\n    return value\n",
        "javascript": "const fs = require('node:fs');\nfunction solve(value) {\n    fs.writeFileSync('result.txt', String(value));\n    return value;\n}\n",
        "php": "<?php\nfunction solve($value) {\n    file_put_contents('result.txt', strval($value));\n    return $value;\n}\n",
        "java": "class Solution {\n    static int solve(int value) throws java.io.IOException {\n        java.nio.file.Files.writeString(java.nio.file.Path.of(\"result.txt\"), String.valueOf(value));\n        return value;\n    }\n}\n",
    }
    async_code = {
        "python": "import asyncio\n\nasync def load(value):\n    await asyncio.sleep(0)\n    return value\n\nasync def solve(value):\n    result = await load(value)\n    return result + 1\n",
        "javascript": "async function load(value) { return value; }\nasync function solve(value) {\n    const result = await load(value);\n    return result + 1;\n}\n",
        "php": "<?php\nfunction solve($value) {\n    $work = new Fiber(fn () => $value);\n    $work->start();\n    return $work->getReturn() + 1;\n}\n",
        "java": "class Solution {\n    static int solve(int value) {\n        return java.util.concurrent.CompletableFuture.completedFuture(value)\n            .thenApply(result -> result + 1).join();\n    }\n}\n",
    }
    maps = {
        "python": "def solve(values, target):\n    counts = {}\n    for value in values:\n        counts[value] = counts.get(value, 0) + 1\n    return counts.get(target, 0)\n",
        "javascript": "function solve(values, target) {\n    const counts = new Map();\n    for (const value of values) counts.set(value, (counts.get(value) ?? 0) + 1);\n    return counts.get(target) ?? 0;\n}\n",
        "php": "<?php\nfunction solve($values, $target) {\n    $counts = [];\n    foreach ($values as $value) $counts[$value] = ($counts[$value] ?? 0) + 1;\n    return $counts[$target] ?? 0;\n}\n",
        "java": "class Solution {\n    static int solve(int[] values, int target) {\n        var counts = new java.util.HashMap<Integer, Integer>();\n        for (int value : values) counts.merge(value, 1, Integer::sum);\n        return counts.getOrDefault(target, 0);\n    }\n}\n",
    }
    for language in LANGUAGES:
        yield {"key": f"path:{language}:console:example", "mode": "example", "language": language, "topic": "io",
               "level": 1, "difficulty": 1, "title": "Eingabe und Ausgabe im Terminal", "minutes": 5,
               "starter": console[language], "prompt": "Lies zuerst einen Namen und gib dann eine Begrüßung aus.",
               "explanation": "Die Eingabe liefert Text. Die Ausgabe verwendet denselben Wert in einer Begrüßung.",
               "practice_key": f"path:{language}:output:build"}
        specs = (
            ("write-value", "files", "Einen Wert in eine Datei schreiben", "Schreibe value als Text in result.txt und gib value zurück.",
             ("value",), (([3], 3), ([-6], -6), ([11], 11)), writing[language],
             "Eine Datei speichert den Text über die Rückgabe hinaus. Die Prüfung kontrolliert die Datei nach dem Aufruf.", "read-count:independent"),
            ("future-result", "async", "Ein verzögertes Ergebnis verarbeiten",
             "Hole den Wert aus der vorbereiteten asynchronen Arbeit und gib ihn erhöht um eins zurück.",
             ("value",), (([3], 4), ([-6], -5), ([0], 1)), async_code[language],
             "Das Ergebnis wird erst nach der asynchronen Arbeit verarbeitet. Dann wird die Rückgabe berechnet.", "job-count:independent"),
            ("value-map", "lookup", "Häufigkeiten in einer Map speichern", "Gib zurück, wie oft target in values vorkommt.",
             ("values", "target"), (([[2, 2, 5], 2], 2), ([[1, 3], 2], 0), ([[], 4], 0)), maps[language],
             "Eine Map speichert je Wert einen Zähler. Ein fehlender Schlüssel zählt als null.", "distinct:independent"),
        )
        for key, unit, title, prompt, args, cases, solution, detail, followup in specs:
            example = initial_code(language, "beispiel", ("value",), ("return value",))
            yield {"key": f"path:{language}:{key}:build", "mode": "build", "language": language, "topic": unit, "unit": unit,
                   "level": UNIT_LEVEL[unit], "difficulty": 2, "title": title, "minutes": 15, "prompt": prompt,
                   "starter": initial_code(language, "solve", args, ("return 0",)), "function": "solve", "cases": cases,
                   "example": example, "solution": solution, "concept_example": example, "explanation": detail,
                   "hints": ("Beginne mit einer Eingabe aus der Aufgabe.", detail, "Prüfe zuerst den kleinsten Testfall."),
                   "rubric": (UNIT_LABELS[unit], "Wert oder Seiteneffekt stimmt"),
                   "followup": f"path:{language}:{followup}", **({"writes": "result.txt"} if key == "write-value" else {})}


_CODE = code_lessons() + native_lessons()
PATH_CURRICULUM = (*_CODE, *writing_lessons(), *refactor_lessons(_CODE), *debugging_lessons(_CODE), *extended_lessons())


def competency(rows):
    evidenced = defaultdict(set)
    for row in rows:
        evidenced[row["language"]].add(row["unit"])
    paths = {}
    for language in LANGUAGES:
        known = evidenced[language]
        current = next((index for index, (_, units) in enumerate(LEVELS) if not units.keys() <= known), len(LEVELS))
        paths[language] = {
            "level": min(current, len(LEVELS) - 1), "complete": current == len(LEVELS),
            "stages": [
                {"level": level, "title": title, "locked": level > current,
                 "units": [{"id": unit, "label": label, "verified": unit in known} for unit, label in units.items()]}
                for level, (title, units) in enumerate(LEVELS)
            ],
        }
    return paths
