# Konfiguration

`config/settings.toml` enthält alle Worker-Einstellungen. Die Variablen von Ollama stehen als Referenz in `.env.example` und werden in der Ollama-Unit gesetzt. Änderungen an der Unit übernehmen `scripts/enable-user-units.sh` und `systemctl --user restart coding-agent-ollama.service`.

## Modell und Limits

| Einstellung | Standard |
| --- | --- |
| Bind-Adresse | `127.0.0.1:11435` |
| Modell | `qwen3.6:35b-a3b`, Manifest festgeschrieben |
| Kontext und Ausgabe | 24.576 Tokens pro Kontext, davon bis zu 2.304 Ausgabetokens pro Modellaufruf |
| Modellaufrufe und Iterationen | Bis zu 36 Aufrufe und 24 OpenHands-Iterationen pro Versuch |
| CPU, Speicher und Prozesse | 4 CPU-Kerne, 4 GiB RAM ohne Swap, 128 Prozesse pro Container |
| Schreibbarer Speicher | 768 MiB Workspace und 128 MiB temporäre Dateien |
| Zeitgrenzen | 40 Minuten je Versuch, 7 Minuten je Modellaufruf, 3 Minuten je unabhängiger Prüfung |
| Warteschlange | Zwei Versuche pro Freigabe und bis zu vier verschiedene Aufgaben je Timerlauf |
| Nachtfenster | 22:00 bis 06:00 UTC. Andere Zeitzonen per IANA-Name |
| Speicherreserve | 8 GiB freier Speicher vor dem Start eines Auftrags |

Bei einem Modellwechsel die Zeilen `name` und `digest` gemeinsam aktualisieren. `context_tokens` und `OLLAMA_CONTEXT_LENGTH` müssen denselben Wert haben. Nach Abzug des Ausgabe-Budgets braucht OpenHands mindestens 16.384 Eingabetokens. Ollama hält ein Modell gleichzeitig geladen und lagert bei knapper VRAM-Kapazität Gewichte in den Arbeitsspeicher aus. `MemoryHigh=30G` und `MemoryMax=36G` begrenzen den separaten Dienst.

## Repositories freigeben

```toml
[repositories."owner/projekt"]
base = "main"
checks = [
    ["python", "-m", "unittest", "discover", "-v"],
    ["python", "-m", "compileall", "-q", "src"],
]
```

Jede Prüfung ist eine Liste von Argumenten und läuft in einem frischen Container ohne Netzwerk. Stelle projektspezifische Interpreter, Compiler und Abhängigkeiten beim Image-Build bereit und setze `worker.image` auf das geprüfte lokale Image.

Ein Auftrag behält den beim ersten Fetch gespeicherten Basiskommit für seine Versuche. Der Workspace unterstützt höchstens 256 MiB getrackte Dateien. Der Git-Fetch ist auf 512 MiB pro Datei begrenzt. Submodule erfordern eine manuelle Bereitstellung.

Öffentliche Repositories können ohne Token freigegeben werden. Für private Repositories verwende einen auf das Repository begrenzten Fine-Grained Token mit **Issues read** und **Contents read**. Lege ihn ausschließlich in `state/github-token` mit Modus `0600` ab. [GitHub-Tokenberechtigungen](https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens)

```sh
scripts/coding-agent approve owner/projekt 42
scripts/coding-agent run --anytime --job 1
```

Ein regulärer Timerlauf hält das Nachtfenster ein. `--anytime` erlaubt einen sofortigen manuellen Lauf. Die Laufzeit eines manuellen Aufrufs ist auf das konfigurierte Versuchslimit begrenzt.

## GPU-Freigabe bei Nachtaufträgen

`[night_gpu]` nennt die bestehenden lokalen Ollama-Ports und den privaten Socket des EVA-Companions. Der Worker reserviert die GPU erst vor einer freigegebenen Aufgabe im Nachtfenster. Er pausiert die Sprachausgabe und entlädt die aktuell geladenen Modelle der eingetragenen Ollama-Instanzen. Während der Reservierung meldet der EVA-Companion bei Chat-Anfragen, dass er beschäftigt ist. Am Ende entlädt der Worker sein eigenes Arbeitsmodell und gibt den Companion samt Sprachfunktion wieder frei. EVA lädt sein Chatmodell bei der nächsten Anfrage.

Beim ersten Nachtlauf lädt der Worker den bereits laufenden Companion bei Bedarf einmal neu, damit dessen systemd-Drop-in den Kontrollsocket aktiviert. Bei einem belegten Companion oder einem Fehler beim Aufbau der Reservierung kann der Auftrag mit geteilter GPU weiterlaufen. Manuelle Aufrufe mit `--anytime` verwenden die gewöhnliche GPU-Belegung.
