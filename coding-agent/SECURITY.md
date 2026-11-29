# Sicherheit

## Ausführung und Zugriff

- Rootless Docker lauscht ausschließlich auf einem privaten Unix-Socket unter `/run/user/<UID>/`. Der Orchestrator ist der einzige Teil des Systems, der diesen Socket verwendet.
- Agent und Tests laufen als UID 65532 in separaten Wegwerf-Containern. Netzwerk ist deaktiviert. Das Root-Dateisystem ist schreibgeschützt. Capabilities sind entfernt, Seccomp und `no-new-privileges` sind aktiv. Cgroup-Limits für CPU, RAM, Swap und Prozesse werden vor der Ausführung geprüft.
- Der Agent sieht einen schreibgeschützt eingebundenen Snapshot und ein begrenztes eigenes tmpfs. Ein Unix-Socket vermittelt ausschließlich textbasierte Chat-Completion-Aufrufe an das fest konfigurierte lokale Modell. Änderungs-, Pull-, Cloud- und Netzwerkfunktionen stehen über diesen Socket nicht zur Verfügung. Prüfläufe erhalten keinen Modellsocket.
- Das Arbeitsrepository und sein Git-Index liegen nur beim Orchestrator. Git-Hooks, System-/Benutzerkonfiguration, Submodule, Tags und unzulässige Remote-Protokolle sind deaktiviert. Der Host übernimmt einen begrenzten Patch in einen separaten Index und baut daraus den Snapshot für die unabhängigen Prüfungen. Repository-Skripte werden im Container ausgeführt.
- Der Orchestrator schreibt nur in Branches unter `coding-agent/task-*`. Automatisierungsdateien in den üblichen CI-Verzeichnissen und Submoduldefinitionen können nicht geändert werden. Der Workflow speichert den PR-Entwurf lokal.
- Bestehender SSH-Zugang dient der Bedienung. Der Agent öffnet keinen Webdienst, und die Ollama-API lauscht auf Loopback. Wer auf dem Host bereits Loopback-Zugriff hat, kann das lokale Ollama-API erreichen.
- Die nächtliche GPU-Reservierung verwendet einen Unix-Socket mit Modus `0600` im privaten systemd-Laufzeitverzeichnis des Benutzers. Der Worker hält eine Verbindung zum EVA-Companion bis zum Ende des Laufs. Der Socket liegt außerhalb der Mounts für den Agenten und die Prüfcontainer.

## GitHub und gespeicherte Daten

Der Agent erhält keine GitHub-Zugangsdaten. Ein optionaler Lesetoken befindet sich in einer privaten Datei außerhalb der Container-Mounts. Issue-Text und freigegebene Repository-Inhalte gelangen in den Modellkontext und können in privaten Agentenlogs erscheinen. Entferne deshalb echte Zugangsdaten und andere sensitive Inhalte vor der Freigabe aus den Quellen. Die Pfadprüfung stoppt bei verbreiteten Credential-Dateinamen. Geheimnisse in beliebigen Quelldateien oder Issue-Text müssen bei der Freigabe geprüft werden.

Container teilen den Host-Kernel. Freigaben sollten nur eigene bzw. vertrauenswürdige Projekte umfassen. Der Betreiber prüft Patch und PR-Entwurf vor Veröffentlichung. Repository-eigene Tests können vom Agenten geändert werden. Kritische Akzeptanzprüfungen gehören deshalb in unabhängig verifizierte Prüfbefehle oder in das vertrauenswürdige Worker-Image.
