# Installation auf Ubuntu 24.04 amd64

Die Zentrale und der zeitgesteuerte Worker laufen aus dem Branch `main` im Worktree `~/opt/eva-main`. Das Verzeichnis `~/opt/eva/coding-agent/state` enthält die Betriebsdaten. Die EVA-Umgebung kommt aus `~/opt/eva/.env`. Bei anderen Pfaden die Unit-Dateien und bei anderer UID den Socket-Pfad in `config/settings.toml` anpassen.

Auf diesem Server ist der Produktions-Worktree bereits angelegt. Für eine neue Einrichtung muss `main` für einen eigenen Worktree verfügbar sein.

```sh
git -C ~/opt/eva worktree add ~/opt/eva-main main
cd ~/opt/eva/coding-agent
```

## Host-Voraussetzungen

- Python 3.12 mit pip, Git, curl, cgroup v2 mit CPU-, Speicher- und PID-Controller
- NVIDIA-Treiber für die GPU und ein vorhandenes Ollama-Binary unter `/usr/local/bin/ollama`
- Subordinate UID/GID-Bereiche und das mit Ubuntu gelieferte AppArmor-Profil `rootlesskit`
- Aktiviertes systemd-Lingering für den Betreiber und mindestens 24 GB zusätzlicher Speicherplatz für Modell und Worker

```sh
sudo apt-get install uidmap slirp4netns
sudo loginctl enable-linger "$(id -un)"
```

Prüfe mit `loginctl show-user "$(id -un)" -p Linger`, ob das Lingering bereits aktiv ist. Der Binärinstaller verwendet die offiziellen Docker-Archive für 29.10.1 und prüft ihre hinterlegten SHA-256-Werte. Das vorhandene AppArmor-Profil wird gezielt für RootlessKit verwendet. [Docker Rootless](https://docs.docker.com/engine/security/rootless/), [Ubuntu-Hinweise zu Rootless Docker](https://docs.docker.com/engine/security/rootless/troubleshoot/)

## Dienste, Modell und Image

```sh
scripts/install-docker-binaries.sh
scripts/enable-user-units.sh
OLLAMA_HOST=127.0.0.1:11435 ollama pull qwen3.6:35b-a3b
scripts/build-worker.sh
scripts/coding-agent doctor
scripts/coding-agent verify-isolation
scripts/coding-agent smoke --run
scripts/enable-user-units.sh --schedule
systemctl --user enable --now coding-agent-dashboard.service
```

Der Worker verwendet das offizielle Python-Image mit festem Digest und die festgeschriebenen OpenHands-Abhängigkeiten. Die zugewiesene Image-ID und der volle Ollama-Manifest-Digest stehen im Auftragsbericht. Eine geänderte Modellkennung erfordert eine bewusste Aktualisierung unter `[model]`.

```sh
systemctl --user status coding-agent-ollama.service coding-agent-docker.service
systemctl --user list-timers coding-agent-worker.timer
python3 -m unittest discover -s tests -v
```
