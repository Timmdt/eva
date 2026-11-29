# EVA

Neu im Projekt? Beginne mit dem [EVA-Entwicklerleitfaden](docs/ENTWICKLERLEITFADEN.md). Er zeigt den Anfragefluss, die wichtigsten Dateien und die zentralen Funktionen in kurzer Form.

Lokale XTTS-v2-Sprachausgabe und Streaming: [docs/VOICE.md](docs/VOICE.md)

Lokaler Browser-Chat mit Sprachausgabe: [docs/WEB_UI.md](docs/WEB_UI.md)

EVA Desktop Agent für deinen separaten Windows-PC: [Gothic-Anime-Figur an der Taskleiste, Chat, Hauptmenü und optionale Bildschirmansicht](docs/DESKTOP_COMPANION.md). Windows-Paket bauen: `python3 -m tools.package_desktop`.

EVA ist ein modularer, lokal betriebener Python-Assistent mit Ollama, semantischem Intent-Routing, Memory, Websuche und PostgreSQL/pgvector-RAG. Antworten werden im Terminal oder Browser gestreamt und danach vollständig in History/Memory gespeichert.

Der Sentry-PC ist bewusst ein getrenntes Projekt und nicht Bestandteil dieses Repositories. EVA stellt dafür ausschließlich die lokalen, token-geschützten Gegenstellen `/health`, `/presence` und `/shutdown` bereit. Ein kopierfertiger Implementierungsauftrag liegt in `docs/SENTRY_PC_PROMPT.md`. Der optionale Desktop-Agent ergänzt Schreibtisch-Präsenz; Gesichtserkennung ist ausdrücklich kein Authentifizierungsfaktor für kritische Aktionen.

Web-Recherche mit geprüften Trainingsdaten und lokalem LoRA-Fine-Tuning: [Anleitung](docs/WEB_LEARNING.md).

## Schnellstart

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
ollama pull gemma4:e2b
# Optional für EVAs Desktop-Chat mit Bildschirmansicht:
ollama pull qwen3-vl:2b-instruct-q4_K_M
ollama pull qwen3:4b-instruct-2507-q4_K_M
ollama pull nomic-embed-text
python3 main.py
```

PostgreSQL/pgvector muss vorher lokal eingerichtet und `EVA_DATABASE_URL` gesetzt sein. Die Tabelle und ein HNSW-Cosine-Index werden beim ersten erfolgreichen RAG-Start idempotent erstellt.

Auf einem lokalen Ubuntu-System kann `./tools/setup_postgres.sh` Rolle, Datenbank und pgvector per Peer-Authentifizierung vorbereiten. Das Skript benötigt einmalig sudo; EVA selbst läuft danach ohne Root-Rechte.

Wichtige Befehle:

```bash
python3 -m tools.rag_ingest ./docs --recursive --source eva-docs
python3 -m tools.rag_ingest ./example.md --dry-run
python3 -m tools.rag_benchmark "EVA Architektur"
python3 -m tools.eva_benchmark "Fasse das EVA-Handbuch zusammen"
python3 -m desktop_agent.main
python3 -m unittest discover -s tests -v
```

Weitere Details: [Entwicklerleitfaden](docs/ENTWICKLERLEITFADEN.md), [Architektur](docs/ARCHITECTURE.md), [Weboberfläche](docs/WEB_UI.md), [Voice](docs/VOICE.md), [LLM-/TTS-Benchmark](docs/LLM_TTS_BENCHMARK.md), [RAG](docs/RAG.md), [Sentry-PC-Prompt](docs/SENTRY_PC_PROMPT.md), [Visual Cortex](docs/VISUAL_CORTEX.md), [Präsenz-Automation](docs/PRESENCE_AUTOMATION.md), [Installation](docs/INSTALL.md).

## Code prüfen

Für Entwicklung und vollständige Tests einschließlich Qt und Bildwerkzeugen:

```bash
pip install -r requirements-dev.txt
ruff check .
ruff format --check .
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests -v
```

Die zusätzlichen Entwicklungsabhängigkeiten werden für den normalen EVA-Serverbetrieb
nicht benötigt. Details zur Bereinigung und zur Sicherung entfernter Dateien:
[PROJECT_CLEANUP.md](docs/PROJECT_CLEANUP.md).
