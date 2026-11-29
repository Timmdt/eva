# Lokaler Coding-Agent

Ein Headless-Dienst für freigegebene GitHub-Issues. OpenHands bearbeitet den Code in Rootless Docker. Qwen3.6 läuft lokal in einer separaten Ollama-Instanz. Die CLI verwaltet die Warteschlange und zeigt die Ergebnisse über den vorhandenen SSH-Zugang.

```sh
cd ~/opt/eva/coding-agent
scripts/coding-agent doctor
scripts/coding-agent status
scripts/coding-agent show 1
```

Trage ein Repository und seine Prüfbefehle in `config/settings.toml` ein. Gib anschließend ein konkretes offenes Issue mit `scripts/coding-agent approve owner/repo 42` frei. Die Freigabe übernimmt Titel und Beschreibung zum Zeitpunkt des Befehls. Der Nachttimer prüft die SQLite-Warteschlange alle zehn Minuten im konfigurierten Fenster.

Ein erfolgreicher Auftrag liefert einen lokalen Git-Branch, eine Commit-ID, einen Patch und einen PR-Entwurf. `show <ID>` enthält den Pfad des Berichts, die geänderten Dateien, die Prüfergebnisse und die Ressourcenmessungen. Mit `retry <ID>` kann der Betreiber einen blockierten Auftrag erneut freigeben. Veröffentlichungen und Deployments erfolgen durch Menschen.

- [EVA-Zentrale im Browser](DASHBOARD.md)
- [Installation](INSTALL.md)
- [Konfiguration](CONFIGURATION.md)
- [Sicherheitsgrenzen](SECURITY.md)
- [Fehlerdiagnose](TROUBLESHOOTING.md)
- [Systemanalyse und Architektur](docs/ARCHITEKTUR.md)
- [Validierung auf diesem Server](docs/VALIDIERUNG.md)
