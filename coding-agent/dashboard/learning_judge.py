"""Runs only inside the isolated coding container."""

import json
from pathlib import Path
import re
import resource
from secrets import token_hex
import subprocess


def java_literal(value):
    if isinstance(value, list):
        return "new int[]{" + ", ".join(map(str, value)) + "}"
    if isinstance(value, (str, bool)) or value is None:
        return json.dumps(value, ensure_ascii=True)
    return str(value)


def run(command):
    return subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=10)


def main(data, proof):
    resource.setrlimit(resource.RLIMIT_FSIZE, (131072, 131072))
    cases, function = data["cases"], data["function"]
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", function):
        raise ValueError("Ungültige Signatur.")
    language = data["language"]
    if language == "python":
        after = """
    if writes and open(writes).read().strip() != str(expected):
        raise ValueError(f"Testfall {i}: Der Rückgabewert steht nicht in der Übungsdatei.")
"""
        Path("check.py").write_text(f"""
import asyncio
import inspect
import json
fixture = json.load(open("cases.json"))
cases, writes = fixture["cases"], fixture.get("writes")
from solution import {function} as solve
for i, (args, expected) in enumerate(cases, 1):
    result = solve(*args)
    if inspect.isawaitable(result):
        result = asyncio.run(result)
    if type(result) is not type(expected) or result != expected:
        raise ValueError(f"Testfall {{i}} liefert einen anderen Rückgabewert als erwartet.")
{after if data.get("writes") else ""}
print({proof!r})
""")
        return run(["python", "-B", "check.py"])
    if language == "javascript":
        with Path("solution.js").open("a") as stream:
            stream.write(f"\nmodule.exports = {function};\n")
        Path("check.js").write_text("""
const {cases, writes} = require("./cases.json");
const {readFileSync} = require("node:fs");
const solve = require("./solution.js");
async function main() {
  for (const [index, [args, expected]] of cases.entries()) {
    if (await solve(...args) !== expected) {
      throw new Error("Testfall " + (index + 1) + " liefert einen anderen Rückgabewert als erwartet.");
    }
    if (writes && readFileSync(writes, "utf8").trim() !== String(expected)) {
      throw new Error("Testfall " + (index + 1) + ": Der Rückgabewert steht nicht in der Übungsdatei.");
    }
  }
  console.log(PROOF);
}
main().catch(error => { console.error(error); process.exitCode = 1; });
""".replace("PROOF", json.dumps(proof)))
        return run(["node", "--max-old-space-size=96", "check.js"])
    if language == "php":
        Path("check.php").write_text(f"""<?php
$fixture = json_decode(file_get_contents(__DIR__ . "/cases.json"), true, 512, JSON_THROW_ON_ERROR);
$cases = $fixture["cases"];
$writes = $fixture["writes"] ?? null;
require __DIR__ . "/solution.php";
foreach ($cases as $index => $case) {{
  if ({function}(...$case[0]) !== $case[1]) {{
    throw new RuntimeException("Testfall " . ($index + 1) . " liefert einen anderen Rückgabewert als erwartet.");
  }}
  if ($writes && trim(file_get_contents($writes)) !== strval($case[1])) {{
    throw new RuntimeException("Testfall " . ($index + 1) . ": Der Rückgabewert steht nicht in der Übungsdatei.");
  }}
}}
echo {json.dumps(proof)} . PHP_EOL;
""")
        return run(["php", "-d", "memory_limit=96M", "check.php"])
    if language == "java":
        assertions = []
        for index, (args, expected) in enumerate(cases, 1):
            args = ", ".join(map(java_literal, args))
            check = "java.util.Arrays.equals" if isinstance(expected, list) else "java.util.Objects.equals"
            assertions.append(f'if (!{check}(Solution.{function}({args}), {java_literal(expected)})) '
                              f'throw new AssertionError("Testfall {index} liefert einen anderen Rückgabewert als erwartet.");')
            if writes := data.get("writes"):
                assertions.append(f'if (!java.nio.file.Files.readString(java.nio.file.Path.of({java_literal(writes)})).trim()'
                                  f'.equals(String.valueOf({java_literal(expected)}))) throw new AssertionError('
                                  f'"Testfall {index}: Der Rückgabewert steht nicht in der Übungsdatei.");')
        Path("Check.java").write_text(
            "class Check { public static void main(String[] args) throws Exception {\n" + "\n".join(assertions)
            + f'\nSystem.out.println("{proof}");\n}}}}\n')
        support = ["LessonSupport.java"] if Path("LessonSupport.java").is_file() else []
        compiled = run(["javac", "-J-Xmx96m", "Solution.java", "Check.java", *support])
        return compiled if compiled.returncode else run(["java", "-Xmx96m", "Check"])
    raise ValueError("Unbekannte Übungssprache.")


if __name__ == "__main__":
    try:
        data = json.loads(Path("cases.json").read_text())
        proof = token_hex(16)
        result = main(data, proof)
        output = result.stdout.rstrip()
        if result.returncode or not output.endswith(proof):
            print(output.replace(proof, "")[-3500:])
            raise SystemExit(result.returncode or "Die Ausführung wurde vor Abschluss der Testfälle beendet.")
        print(output.removesuffix(proof)[-3500:])
        print("EVA_LEARNING_PASS", len(data["cases"]))
    except subprocess.TimeoutExpired:
        raise SystemExit("Zeitlimit im Test erreicht. Prüfe insbesondere Schleifen.") from None
