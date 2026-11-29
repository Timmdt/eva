# Validierung auf dem Zielserver

Stand 29. November 2026, UTC.

## Dienste und Isolation

- Rootless Docker 29.10.1 ist über systemd mit cgroup v2 gestartet. Das gepinnte OpenHands-Image blieb beim Dienstneustart verfügbar.
- Die Prüfung im Worker-Container bestätigte die unprivilegierte UID, keine wirksamen Capabilities, Seccomp, `no-new-privileges`, schreibgeschützte Root-FS, ausschließlich Loopback sowie Limits für CPU, Arbeitsspeicher, Swap und Prozesse.
- Der systemd-Timer ist aktiviert und hat den Worker um 14:40 Uhr gestartet. Der Worker beendet Tagesläufe außerhalb des freigegebenen Nachtfensters regulär.
- Sechs automatisierte Orchestrator-Tests liefen erfolgreich. Sie prüfen unter anderem Statuspersistenz, Retry-Grenzen, den Git-Patch und den begrenzten Chat-Kanal.
- Die GitHub-REST-API lieferte ein offenes öffentliches Issue im Beispielrepository `octocat/hello-world`. Der Fetch seines Basisbranches lieferte den Commit `7fd1a60b01f91b314f59955a4e4d4e80d8edf11d`.

## Wiederanlauf

Ein tatsächlich laufender, dafür angelegter Docker-Container wurde beim Wiederöffnen einer zweiten Instanz der SQLite-Queue gefunden und entfernt. Der Auftrag wechselte von `running` zurück auf `pending`, und die Zahl der begonnenen Versuche blieb erhalten. Das Ergebnis liegt in `state/restart-check.json`.

## Frühzeitiger End-to-End-Test mit Qwen3 4B

Die ersten zwei Versuche der Aufgabe 1 wurden vom SDK wegen zu weniger Eingabetokens abgelehnt. Der Kontext wurde auf 24.576 Tokens erhöht. Die reguläre Mindestgrößenprüfung des SDK bleibt aktiv.

Aufgabe 2 lief anschließend in 174 Sekunden erfolgreich durch. OpenHands erstellte eine Aufgabenliste, korrigierte `calculator.py` und führte beide Qualitätsprüfungen selbst aus. Zwei frische Prüfcontainer bestätigten die Änderung mit Exit-Code 0. Der Commit `9a0f1e38bf5479ee22fbe4c543bfb533be8c7a5f` liegt auf `coding-agent/task-2`. Die einsehbaren Artefakte liegen in `state/workspaces/2/attempt-1/`.

## Hauptmodell Qwen3.6 35B

Die quantisierte Q4_K_M-Version lieferte über die lokale Ollama-API die erwartete Antwort `EVA_READY`. Der Lauf mit 24.576 Kontexttokens benötigte rund 32 Sekunden beim ersten Laden. Ollama meldete 21.514 MiB Modellbelegung, davon 519 MiB GPU-Speicher. Diese Werte stammen aus `state/preferred-model-inference.json`.

Aufgabe 3 lief mit Qwen3.6 35B als eigener systemd-Auftrag in 309 Sekunden erfolgreich durch. OpenHands plante die Änderung, korrigierte in `calculator.py` die Addition und führte beide Prüfbefehle aus. Zwei unabhängige Container bestätigten die Ergebnisse mit Exit-Code 0. Der Worker erzeugte den Commit `0253faf76148e891ee682fe333ebae943d333f58` auf `coding-agent/task-3`. Bericht, Agentenprotokoll, Testlogs, Patch und PR-Entwurf liegen in `state/workspaces/3/attempt-1/`.

## Host-Änderungen

Bei einer Vorprüfung hat der Ubuntu-Launcher für `lxc` den LXD-Snap nachinstalliert. Der eigens angelegte Testcontainer, sein Speicherpool und das Testimage wurden entfernt. Der Coding-Agent verwendet Rootless Docker. Der LXD-Snap befindet sich weiterhin auf dem Host.
