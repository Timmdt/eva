# Systemanalyse und Architektur

## Ausgangslage am 29. November 2026

| Ressource | Messung vor Einrichtung |
| --- | --- |
| Betriebssystem | Ubuntu 24.04.5 LTS, Linux 6.8.0-149, x86_64, KVM |
| CPU | Ryzen 5 3600X als CPU-Modell, 10 sichtbare vCPUs, AVX2, FMA, BMI2 |
| RAM und Swap | 49 GiB für den Gast sichtbar, rund 45 GiB verfügbar, 4 GiB Swap |
| Datenträger | 195 GiB ext4, rund 47 GiB verfügbar |
| GPU | RTX 2070, 8 GiB VRAM, Compute Capability 7.5 |
| Treiber und CUDA | NVIDIA 595.91.07, Treiber meldet CUDA 13.2, installiertes `nvcc` 12.0 |
| GPU-Konkurrenz | Rund 5,5 von 8 GiB bereits durch EVA/TTS und vorhandenes Ollama belegt |
| Benutzer | UID 1000, `sudo -n` verlangt Passwort, systemd-Lingering aktiv |
| Vorhandene Dienste | Ollama, SSH, Tailscale, PostgreSQL, code-server und weitere Hostdienste |
| Relevante TCP-Ports | SSH 22, code-server 8080, PostgreSQL auf Loopback 5432, Ollama auf Loopback 11434. 11435 war frei. |
| Docker | Vor Einrichtung fehlten CLI, Daemon und lokaler Docker-Socket |

Ollama 0.35.0 und der NVIDIA-Treiber werden wiederverwendet. Der neue Ollama-Benutzerdienst nutzt 11435 auf Loopback und einen eigenen Modellordner. Beide Modelle können je nach Belegung GPU-Layer auslagern. [Ollama GPU-Unterstützung](https://docs.ollama.com/gpu), [Ollama FAQ](https://docs.ollama.com/faq)

## Modellentscheidung

`qwen3.6:35b-a3b` ist ein offiziell verfügbares MoE-Modell und die erste lokale Empfehlung von OpenHands. Die quantisierten Gewichte plus Projektor belegen rund 22,6 GB. Mit 49 GiB RAM ist die Auslagerung auf CPU/RAM plausibel. 24.576 Kontexttokens lassen nach der Ausgaberücklage 22.272 Eingabetokens übrig. Die GPU teilt sich die Last mit EVA, daher erlaubt Ollama einen Modellaufruf gleichzeitig. `qwen3-coder-next:q4_K_M` liegt bei rund 52 GB und würde zusammen mit laufenden Diensten zu wenig Reserve lassen. `qwen3-coder:30b` mit etwa 19 GB ist ein möglicher Ersatz. Ein kleines Qwen3-Instruct-Modell steht für separate Funktionstests zur Verfügung. [OpenHands für lokale LLMs](https://docs.openhands.dev/openhands/usage/llms/local-llms), [Qwen3.6](https://ollama.com/library/qwen3.6:35b-a3b), [Qwen3-Coder-Next](https://ollama.com/library/qwen3-coder-next), [Qwen3-Coder 30B](https://ollama.com/library/qwen3-coder:30b)

## Aufgabenverteilung

| Funktion | Umsetzung |
| --- | --- |
| Analyse, Plan, Dateioperationen, Terminal, Korrekturen | OpenHands Software Agent SDK mit Task Tracker, Datei- und Terminal-Tools |
| Konversationshistorie | OpenHands-Ereignisse als privates Laufprotokoll. Wiederanlauf auf Aufgabenebene durch den Orchestrator |
| Freigabe, Warteschlange und begrenzte Wiederholung | CLI und SQLite mit persistenten Auftrags- und Ereignistabellen |
| Git und Qualitätsprüfung | Orchestrator holt den freigegebenen Basisbranch, wendet den Agentenpatch auf einen eigenen Git-Index an, startet frische Prüfinstanzen und erstellt Commit und PR-Entwurf |
| Zeitplanung, Monitoring und Fernzugriff | systemd-Benutzertimer, Journal, private Artefakte und CLI über SSH |

Das SDK bietet native Conversation-Persistenz. Diese Einrichtung sichert Aktionen und Berichte fortlaufend und startet nach einem Abbruch mit einem frischen Versuch vom Basisbranch. Dadurch kann ein zurückgelassener Container die nächste Ausführung nicht beeinflussen. [OpenHands SDK](https://docs.openhands.dev/sdk/getting-started), [OpenHands Conversation-Persistenz](https://docs.openhands.dev/sdk/guides/convo-persistence)

## Laufdaten

```text
state/
  queue.sqlite3
  github-token         optional und privat
  models/
  docker-data/
  workspaces/<ID>/
    repo.git/
    attempt-<N>/
      report.json
      agent.log
      check-<N>.log
      changes.patch
      pull-request.md
```
