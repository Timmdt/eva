from itertools import product
import re


LANGUAGES = {"python": "Python", "javascript": "JavaScript", "php": "PHP", "java": "Java"}
TOPICS = {"functions": "Funktionen", "conditions": "Bedingungen", "loops": "Schleifen",
          "collections": "Datenstrukturen", "testing": "Testing und Debugging", "architecture": "Architektur"}
MODES = {"explain": "Explain", "fix": "Fix", "build": "Build", "architect": "Architect",
         "refactor": "Refactoring", "boss": "Bosskampf"}
DIFFICULTIES = {1: "Anfänger", 2: "Fortgeschritten", 3: "Experte"}
DURATIONS = (5, 10, 15, 30)
EXECUTABLE = {"fix", "build", "refactor", "boss"}

# Each case checks the public function contract. Solutions are never returned by the API.
EXERCISES = (
    ("increment", "functions", 1, "Einen Wert erhöhen", "Gib die Eingabe erhöht um eins zurück.",
     ("value",), ("return value + 1",), ("return value - 1",), (([0], 1), ([-4], -3), ([9], 10)),
     ("Eingabe und Rückgabewert", "Addition um eins", "Verhalten bei negativen Zahlen")),
    ("larger", "conditions", 1, "Die größere Zahl", "Gib die größere der beiden Zahlen zurück.",
     ("left", "right"), ("if left > right", "  return left", "return right"),
     ("if left < right", "  return left", "return right"),
     (([2, 1], 2), ([1, 4], 4), ([-2, -5], -2), ([0, 0], 0)),
     ("Vergleich der Eingaben", "Rückgabewert pro Zweig", "Gleiche und negative Zahlen")),
    ("triangular", "loops", 2, "Eine Folge aufsummieren",
     "Addiere die ganzen Zahlen von 1 bis einschließlich n. Für n kleiner als 1 gib 0 zurück.",
     ("n",), ("let total = 0", "let index = 1", "while index <= n", "  total = total + index",
              "  index = index + 1", "return total"),
     ("let total = 0", "let index = 1", "while index < n", "  total = total + index",
      "  index = index + 1", "return total"),
     (([0], 0), ([1], 1), ([5], 15), ([-3], 0), ([10], 55)),
     ("Schleifenstart und Schrittweite", "Akkumulator", "Inklusive obere Grenze und leere Folge")),
    ("clamp", "testing", 2, "Grenzwerte prüfen", "Begrenze value auf das geschlossene Intervall von low bis high. low ist kleiner oder gleich high.",
     ("value", "low", "high"), ("if value < low", "  return low", "if value > high", "  return high", "return value"),
     ("if value < low", "  return high", "if value > high", "  return high", "return value"),
     (([-5, 0, 8], 0), ([2, 0, 8], 2), ([11, 0, 8], 8), ([8, 0, 8], 8), ([3, 4, 4], 4)),
     ("Fälle unterhalb, innerhalb und oberhalb", "Geschlossenes Intervall", "Aussagekräftige Grenzwerttests")),
    ("positives", "collections", 2, "Positive Werte zählen", "Zähle die positiven Werte in values. Null zählt nicht.",
     ("values",), ("let total = 0", "for item in values", "  if item > 0", "    total = total + 1", "return total"),
     ("let total = 0", "for item in values", "  if item >= 0", "    total = total + 1", "return total"),
     (([[]], 0), ([[0, 2, -1, 4]], 2), ([[0, -5]], 0), ([[1, 10, 1]], 3)),
     ("Elementweise Iteration", "Filterkriterium strikt größer als null", "Leere Sammlung und Zähler")),
    ("capped", "collections", 3, "Bosskampf · Begrenzte Summe",
     "Addiere ausschließlich positive Elemente in values. Gib höchstens cap zurück. cap ist nichtnegativ.",
     ("values", "cap"), ("let total = 0", "for item in values", "  if item > 0", "    total = total + item",
                         "if total > cap", "  return cap", "return total"),
     ("let total = 0", "for item in values", "  total = total + item", "if total > cap", "  return cap", "return total"),
     (([[], 8], 0), ([[3, -5, 10, 0], 8], 8), ([[1, 2, -10], 8], 3), ([[1, 2], 0], 0)),
     ("Filtern vor dem Addieren", "Unabhängige Begrenzung", "Leere Liste und Grenze null")),
)


def initial_code(language, name, parameters, body):
    def variable(match):
        name = match[0]
        return "$" + name if name not in {"if", "return", "while", "for", "in", "foreach", "as", "let"} else name

    if language == "python":
        lines = []
        for line in body:
            statement = line.strip().removeprefix("let ")
            indent = "    " * (1 + (len(line) - len(line.lstrip())) // 2)
            lines.append(indent + statement + (":" if statement.startswith(("if ", "while ", "for ")) else ""))
        return f"def {name}({', '.join(parameters)}):\n" + "\n".join(lines) + "\n"
    arguments = ", ".join("$" + arg if language == "php" else
                          ("int[] " if arg == "values" else "int ") + arg if language == "java" else arg
                          for arg in parameters)
    header = ("static int " if language == "java" else "function ") + f"{name}({arguments}) {{"
    lines = [header]
    depth = 0
    for raw in body:
        level = (len(raw) - len(raw.lstrip())) // 2
        while depth > level:
            lines.append("    " * depth + "}")
            depth -= 1
        statement = raw.strip()
        indent = "    " * (level + 1)
        if statement.startswith("for "):
            _, item, _, values = statement.split()
            if language == "php":
                clause = f"foreach (${values} as ${item})"
            elif language == "java":
                clause = f"for (int {item} : {values})"
            else:
                clause = f"for (const {item} of {values})"
            lines.append(indent + clause + " {")
            depth += 1
        elif statement.startswith(("if ", "while ")):
            word, condition = statement.split(" ", 1)
            if language == "php":
                condition = re.sub(r"[A-Za-z_]\w*", variable, condition)
            lines.append(indent + f"{word} ({condition}) {{")
            depth += 1
        else:
            if language == "java":
                statement = statement.replace("let ", "int ")
            elif language == "php":
                statement = re.sub(r"[A-Za-z_]\w*", variable, statement.removeprefix("let "))
            lines.append(indent + statement + ";")
    while depth:
        lines.append("    " * depth + "}")
        depth -= 1
    lines.append("}")
    if language == "java":
        return "class Solution {\n" + "\n".join("    " + line for line in lines) + "\n}\n"
    return ("<?php\n" if language == "php" else "") + "\n".join(lines) + "\n"


def curriculum():
    pool = []
    for language, exercise in product(LANGUAGES, EXERCISES):
        key, topic, difficulty, title, contract, parameters, correct, broken, cases, rubric = exercise
        modes = ("boss", "explain") if difficulty == 3 else ("explain", "fix", "build", "refactor")
        for mode in modes:
            if mode == "build":
                # A valid starter makes the empty contract testable immediately.
                body = ("return 0",)
            elif mode in {"fix", "boss"}:
                body = broken
            else:
                body = correct
            prompt = {
                "explain": "Erkläre in eigenen Worten die Eingaben, die Schritte und einen Grenzfall.",
                "fix": "Finde den Fehler und korrigiere die Funktion.",
                "build": "Implementiere die Funktion mit der vorgegebenen Signatur.",
                "refactor": "Verbessere Namen oder Kontrollfluss, ohne beobachtbares Verhalten zu ändern. Erkläre anschließend kurz, warum der Code klarer ist.",
                "boss": "Kombiniere Filtern, Iteration und Grenzwertprüfung. Repariere die Funktion.",
            }[mode]
            pool.append({"key": f"local:{language}:{key}:{mode}", "language": language, "topic": topic,
                         "difficulty": difficulty, "mode": mode, "title": title, "prompt": f"{contract}\n\n{prompt}",
                         "minutes": 15 if mode == "boss" else 5 if difficulty == 1 else 10,
                         "starter": initial_code(language, "solve", parameters, body), "function": "solve",
                         "cases": cases, "rubric": rubric,
                         "hints": ("Formuliere zuerst Eingabe, Ausgabe und einen kleinen Testfall.", rubric[-1],
                                   "Vergleiche deine Lösung an einem Grenzwert und einem gewöhnlichen Beispiel.")})
    for language in LANGUAGES:
        for key, title, situation, rubric, difficulty in (
            ("tasks", "Eine Aufgabenliste entwerfen", "Eine App erfasst Aufgaben und zeigt offene und erledigte Aufgaben.",
             ("Komponenten und klare Zuständigkeiten", "Datenfluss vom Formular bis zum Speicher", "Validierung und Fehlermeldungen"), 1),
            ("review", "Einen Lernplaner entwerfen", "Ein Lernplaner bietet tägliche Missionen und bewertet Antworten.",
             ("Getrennte Planung, Bewertung und Persistenz", "Datenfluss bei der Abgabe", "Fehlerbehandlung und Wiederholbarkeit"), 2),
            ("offline", "Einen Offline-Synchronisierer entwerfen",
             "Eine Desktop-App speichert Entwürfe lokal. Beim Wiederverbinden synchronisiert sie Änderungen mit einem Server.",
             ("Ownership von lokalem Speicher, Warteschlange und API", "Datenfluss und Konflikte bei gleichzeitigen Änderungen",
              "Idempotente Wiederholung, Verschlüsselung und Fehlerfälle"), 3),
        ):
            pool.append({"key": f"local:{language}:{key}:architect", "language": language, "topic": "architecture",
                         "difficulty": difficulty, "mode": "architect", "title": title, "prompt": situation + " Beschreibe Komponenten, Zuständigkeiten und Datenflüsse.",
                         "minutes": {1: 10, 2: 15, 3: 30}[difficulty], "starter": "", "rubric": rubric,
                         "hints": ("Zeichne den Weg einer einzelnen Benutzeraktion nach.", rubric[1], rubric[2])})
    return pool


CURRICULUM = curriculum()
