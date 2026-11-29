# Fehlerdiagnose

```sh
scripts/coding-agent doctor
scripts/coding-agent status
scripts/coding-agent show <ID>
journalctl --user -u coding-agent-ollama.service -u coding-agent-worker.service -u coding-agent-docker.service
systemctl --user list-timers coding-agent-worker.timer
```

- **Ollama-Modell fehlt**. Prüfe `OLLAMA_HOST=127.0.0.1:11435 ollama list`, freien Speicher und `state/model-pull.log`, sofern der Pull in diese Datei umgeleitet wurde. Der Worker lässt bei fehlender Infrastruktur die Queue offen.
- **Ollama läuft langsam oder nutzt wenig VRAM**. Prüfe `OLLAMA_HOST=127.0.0.1:11435 ollama ps`, `nvidia-smi` und `systemctl --user show coding-agent-ollama -p MemoryCurrent -p MemoryPeak`. EVA teilt sich die GPU mit der neuen Instanz. Passe Kontext und Ollama-Unit gemeinsam an, wenn die Messungen eine Anpassung nahelegen.
- **Docker meldet fehlende Ressourcenlimits**. Prüfe den Docker-Dienst, `loginctl show-user "$(id -un)" -p Linger` und die delegierten Controller unter `/sys/fs/cgroup/user.slice/user-<UID>.slice/user@<UID>.service/`. `scripts/coding-agent verify-isolation` validiert die Einstellungen innerhalb eines echten Containers.
- **Worker-Image fehlt**. Führe `scripts/build-worker.sh` aus. Builds benötigen Zugriff auf die Paketregistries. Zur Laufzeit sind die Agent- und Prüfcontainer offline.
- **Aufgabe blockiert**. `show <ID>` zeigt Versuch, Ursache und Artefaktpfad. Prüfe `agent.log`, `check-*.log` und `changes.patch`. `scripts/coding-agent retry <ID>` gibt weitere begrenzte Versuche frei.
- **Unterbrochener Lauf**. Ein wieder gestarteter Worker entfernt Container des unterbrochenen Versuchs und führt den Auftrag entsprechend dem Versuchslimit fort. Bereits dauerhaft veröffentlichte lokale Branches werden aus dem Bericht rekonstruiert.
- **Speicherreserve unterschritten**. Prüfe `du -sh state/*`. Entferne gezielt abgeschlossene Artefakte erst nach Sicherung. Die Warteschlange liegt in `state/queue.sqlite3`.

Die erste Agentdiagnose steht im Bericht jedes Versuchs unter `failure`. Das Journal zeigt zusätzlich Start-, Stop- und systemd-Fehler.
