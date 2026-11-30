from itertools import product
import re


LANGUAGES = {"python": "Python", "javascript": "JavaScript", "php": "PHP", "java": "Java"}
TOPICS = {"functions": "Funktionen", "conditions": "Bedingungen", "loops": "Schleifen",
          "collections": "Datenstrukturen", "testing": "Testing und Debugging", "architecture": "Architektur"}
MODES = {"build": "Code erweitern", "fix": "Debug", "explain": "Explain", "architect": "Architect",
         "refactor": "Refactor", "example": "Codebeispiel", "boss": "Bosskampf"}
DIFFICULTIES = {1: "Anfänger", 2: "Fortgeschritten", 3: "Experte"}
DURATIONS = (5, 10, 15, 20, 30)
EXECUTABLE = {"fix", "build", "refactor", "boss"}
WRITTEN = {"explain", "architect"}
PRACTICE = EXECUTABLE | WRITTEN

# Each case checks the public function contract. Standalone examples illustrate the same concepts.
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
    ("open_tasks", "architecture", 2, "Offene Aufgaben für die Anzeige berechnen",
     "Gib die Anzahl offener Aufgaben aus total und done zurück. Wenn mehr Aufgaben erledigt als vorhanden sind, gib 0 zurück.",
     ("total", "done"), ("if done > total", "  return 0", "return total - done"),
     ("return total - done",), (([8, 3], 5), ([5, 5], 0), ([4, 9], 0), ([0, 0], 0)),
     ("Gesamtzahl abzüglich erledigter Aufgaben", "Eine Anzeige bekommt keine negativen Werte", "Der Sonderfall total = done")),
    ("capped", "collections", 3, "Bosskampf · Begrenzte Summe",
     "Addiere ausschließlich positive Elemente in values. Gib höchstens cap zurück. cap ist nichtnegativ.",
     ("values", "cap"), ("let total = 0", "for item in values", "  if item > 0", "    total = total + item",
                         "if total > cap", "  return cap", "return total"),
     ("let total = 0", "for item in values", "  total = total + item", "if total > cap", "  return cap", "return total"),
     (([[], 8], 0), ([[3, -5, 10, 0], 8], 8), ([[1, 2, -10], 8], 3), ([[1, 2], 0], 0)),
     ("Filtern vor dem Addieren", "Unabhängige Begrenzung", "Leere Liste und Grenze null")),
)

# The worked example solves a neighboring problem. The starter already does part of the actual work.
GUIDES = {
    "increment": (
        "double", ("value",), ("return value * 2",),
        "Die Funktion bekommt einen Wert, berechnet daraus einen neuen und gibt ihn mit return zurück. Bei 3 kommt 6 heraus.",
        ("return value",), "Der Editor gibt value bereits zurück. Erweitere den Ausdruck in der return-Zeile.",
    ),
    "larger": (
        "at_least_zero", ("value",), ("if value < 0", "  return 0", "return value"),
        "Wenn die Bedingung zutrifft, endet die Funktion im ersten Zweig. Sonst läuft sie bis zum letzten return.",
        ("return left",), "Die Funktion gibt bereits left zurück. Ergänze davor den Fall, in dem right größer ist.",
    ),
    "triangular": (
        "count_steps", ("n",), ("let count = 0", "let index = 1", "while index <= n",
                               "  count = count + 1", "  index = index + 1", "return count"),
        "Die Schleife läuft mit index von 1 bis n. Das Beispiel addiert pro Schritt eins zum Zähler count.",
        ("let total = 0", "let index = 1", "while index <= n", "  index = index + 1", "return total"),
        "Die Schleife zählt index schon hoch. Ergänze im Schleifenkörper die Aktualisierung von total.",
    ),
    "clamp": (
        "cap_at_ten", ("value",), ("if value > 10", "  return 10", "return value"),
        "Der erste Zweig begrenzt zu große Werte. Für 8 bleibt der Wert erhalten, für 12 kommt 10 zurück.",
        ("if value < low", "  return low", "return value"),
        "Die untere Grenze ist bereits umgesetzt. Füge vor dem letzten return einen Zweig für die obere Grenze hinzu.",
    ),
    "positives": (
        "count_zeroes", ("values",), ("let total = 0", "for item in values", "  if item == 0",
                                    "    total = total + 1", "return total"),
        "Die Schleife geht durch alle Elemente. Der Zähler steigt nur, wenn das aktuelle Element zur Bedingung passt.",
        ("let total = 0", "for item in values", "  total = total + 1", "return total"),
        "Die Schleife zählt schon alle Elemente. Setze das Erhöhen von total hinter eine passende Bedingung.",
    ),
    "open_tasks": (
        "remaining_stock", ("stock", "sold"), ("if sold > stock", "  return 0", "return stock - sold"),
        "Die Funktion berechnet einen Wert für die Anzeige. Eine Bedingung schützt die Anzeige davor, negative Mengen darzustellen.",
        ("return total - done",), "Die Berechnung steht schon. Ergänze einen Schutz, damit der Rückgabewert bei fehlenden Aufgaben nie negativ wird.",
    ),
    "capped": (
        "sum_negative", ("values",), ("let total = 0", "for item in values", "  if item < 0",
                                     "    total = total + item", "return total"),
        "Die Bedingung steht innerhalb der Schleife. Dadurch gehen nur passende Elemente in die Summe ein.",
        ("let total = 0", "for item in values", "  total = total + item",
         "if total > cap", "  return cap", "return total"),
        "Die obere Grenze steht schon. Ergänze in der Schleife die Auswahl der Werte, die addiert werden sollen.",
    ),
}


def current_exercise(exercise):
    """Keep earlier missions readable without reopening a written assessment."""
    mode = exercise["mode"]
    if mode in WRITTEN and not exercise.get("rubric"):
        return {**exercise, "mode": "example",
                "prompt": ("Dieser Ausschnitt zeigt Code aus einer früheren Mission." if mode == "explain"
                           else "Diese Übersicht zeigt Komponenten aus einer früheren Mission."),
                "practice_key": exercise["key"].removesuffix(":explain") + ":build"
                if mode == "explain" and exercise["key"].startswith("local:") else ""}
    if "example" not in exercise and exercise["key"] in CURRICULUM_BY_KEY:
        return CURRICULUM_BY_KEY[exercise["key"]]
    if mode == "refactor":
        prompt = exercise["prompt"].replace(" Erkläre anschließend kurz, warum der Code klarer ist.", "")
        prompt = prompt.replace(" und begründe die Änderung.", ".").replace(" Beschreibe, was dadurch lesbarer wird.", "")
        return {**exercise, "prompt": prompt}
    return exercise


def initial_code(language, name, parameters, body, *, types=None, returns="int"):
    types = types or {}

    def variable(match):
        name = match[0]
        reserved = {"if", "return", "while", "for", "in", "foreach", "as", "let", "break", "continue", "true", "false", "null"}
        return "$" + name if name.isidentifier() and name not in reserved else name

    def translate(statement):
        lexical = r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[A-Za-z_]\w*'
        logical = {"and": "&&", "or": "||", "not": "!", "True": "true", "False": "false"}
        statement = re.sub(lexical, lambda token: logical.get(token[0], token[0]), statement)
        if language == "php":
            if returns == "String":
                statement = statement.replace(" + ", " . ")
            statement = re.sub(lexical, variable, statement)
        return statement

    if language == "python":
        lines = []
        for line in body:
            statement = line.strip().removeprefix("let ")
            indent = "    " * (1 + (len(line) - len(line.lstrip())) // 2)
            lines.append(indent + statement + (":" if statement == "else" or statement.startswith(("if ", "while ", "for ")) else ""))
        return f"def {name}({', '.join(parameters)}):\n" + "\n".join(lines) + "\n"
    arguments = ", ".join("$" + arg if language == "php" else
                          types.get(arg, "int[]" if arg == "values" else "int") + " " + arg if language == "java" else arg
                          for arg in parameters)
    header = (f"static {returns} " if language == "java" else "function ") + f"{name}({arguments}) {{"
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
            lines.append(indent + f"{word} ({translate(condition)}) {{")
            depth += 1
        elif statement == "else":
            lines.append(indent + "else {")
            depth += 1
        else:
            if language == "java" and statement.startswith("let "):
                declaration = statement.removeprefix("let ")
                statement = types.get(declaration.split()[0], "int") + " " + declaration
            elif language == "php":
                statement = statement.removeprefix("let ")
            lines.append(indent + translate(statement) + ";")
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
        name, example_args, example_body, explanation, starter, instruction = GUIDES[key]
        example = initial_code(language, name, example_args, example_body)
        modes = ("example", "build", "boss") if difficulty == 3 else ("example", "fix", "build", "refactor")
        for mode in modes:
            body = {"build": starter, "fix": broken, "boss": broken}.get(mode, correct)
            prompt = {
                "example": "",
                "fix": "Finde den Fehler und korrigiere die Funktion.",
                "build": instruction,
                "refactor": "Gib lokalen Variablen deutlichere Namen oder vereinfache den Kontrollfluss. Behalte die Rückgabewerte bei.",
                "boss": instruction,
            }[mode]
            pool.append({"key": f"local:{language}:{key}:{mode}", "language": language, "topic": topic,
                         "difficulty": difficulty, "mode": mode, "title": title, "prompt": f"{contract}\n\n{prompt}",
                         "minutes": 15 if mode == "boss" else 5 if difficulty == 1 else 10,
                         "starter": initial_code(language, "solve", parameters, body), "function": "solve",
                         "example": example if mode != "example" else "", "explanation": explanation,
                         "solution": initial_code(language, "solve", parameters, correct),
                         "partial": initial_code(language, "solve", parameters, starter),
                         "practice_key": f"local:{language}:{key}:build" if mode == "example" else "",
                         "cases": cases, "rubric": rubric,
                         "hints": (instruction, rubric[-1],
                                   "Vergleiche deine Lösung an einem Grenzwert und einem gewöhnlichen Beispiel.")})
    return pool


CURRICULUM = curriculum()
CURRICULUM_BY_KEY = {exercise["key"]: exercise for exercise in CURRICULUM}
