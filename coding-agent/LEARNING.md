# EVA Learning Hub

Öffne in der EVA-Zentrale **Lernen**. Die **Daily Challenge** steht pro UTC-Kalendertag einmal bereit. Zusätzliche Missionen kannst du aus der Bibliothek oder dem GitHub Explorer öffnen. Python, JavaScript, PHP und Java teilen sich einen Fortschritt mit XP, Level, Quests und Achievements. Die Skill Trees zeigen den Stand pro Sprache und Thema. Nach einem Fehlversuch wird das Thema früher eingeplant. Nach mehreren Erfolgen wächst das Wiederholungsintervall.

Unter **Meine Lernziele** legst du 5, 10, 15 oder 30 Minuten, bevorzugte Themen und Lernmodi fest. Die Sprachgewichte müssen zusammen 100 % ergeben. Ein Gewicht von null schließt die Sprache aus der automatischen Auswahl aus. Die Bibliothek bleibt frei nutzbar. Die adaptive Stufe berücksichtigt bisherigen Fortschritt, fällige Wiederholungen und jüngere Missionen. Die Tagesdauer begrenzt die geschätzte Missionsdauer der Planung.

## Lernmodi

- **Explain** und **Architect** bewerten deine Erklärung anhand von Kriterien. Der Mentor verwendet Qwen 4B auf dem lokalen Coding-Ollama mit deaktivierter Cloud-Anbindung. Bewertete Erklärungen benötigen mindestens 75 von 100 Punkten.
- **Fix**, **Build**, **Refactoring** und **Bosskampf** prüfen das Verhalten im Lerncontainer. Beim Refactoring gehören eine Änderung am Code und eine kurze Begründung zur Aufgabe.
- Hinweise gibt es in drei Stufen. Für weitere Fragen erhält der Mentor den bereinigten Ausschnitt und auf Wunsch den aktuellen Entwurf. Antworten und Fortschritt sind getrennt. In SQLite landen Bewertung, Feedback und Lernfortschritt. Der Editor hält laufende Entwürfe im geöffneten Browser-Tab.
- XP und Fertigkeitsfortschritt werden für eine bestandene Übung höchstens einmal am selben Tag verbucht.

## GitHub Explorer

Das öffentliche EVA-Repository steht als Quelle zur Auswahl. Unter **Einstellungen** kannst du den vorhandenen GitHub-Lesezugriff verbinden. Verwende für weitere Quellen einen auf die ausgewählten Repositories beschränkten GitHub-Token mit **Contents: Read** und **Metadata: Read**. Private Quellen erfordern zusätzlich die ausdrückliche Aktivierung im Explorer. Beim Wechsel des Lesetokens ist eine erneute Freigabe erforderlich.

Die Synchronisierung erkennt Kontorepositories, liest Metadaten und untersucht aktive Quellen regelmäßig. **Synchronisieren** startet einen manuellen Lauf. Projektstruktur, Technologien und Themen werden aus Dateinamen und Verzeichnissen abgeleitet. Aufgaben verlinken auf den konkreten Commit und die ursprüngliche Datei. Für große Repositories wird eine begrenzte Stichprobe kleiner Dateien verwendet. [GitHub-Dokumentation zu Repository-Zugriff und Leserechten](https://docs.github.com/en/rest/repos/repos#list-repositories-for-the-authenticated-user) · [GitHub-Dokumentation zu Git-Bäumen](https://docs.github.com/en/rest/git/trees)

Aus einfachen überprüfbaren Funktionen können Explain-, Fix-, Build-, Refactoring- und Bossmissionen entstehen. Umfangreichere bereinigte Ausschnitte eignen sich für Explain und Architect. Der Extraktor ersetzt Freitextliterale und Bezeichner in strukturellen Ausschnitten und lässt sensible Dateien aus. Geprüft wird mit eigens erstellten Übungen und Testfällen. Die GitHub-Quellen werden lesend geöffnet. Für Projekte ohne geeignete Ausschnitte steht die lokale Übungsbibliothek zur Verfügung.

## Lokale Codeausführung

Die Zentrale verwendet die vorhandene Anmeldung, dieselbe SQLite-Datenbank und den Rootless-Docker-Worker. Der Lerncontainer enthält nur Übungscode und Testdateien. Er läuft unter UID 65532 mit schreibgeschütztem Root-Dateisystem, temporärem Arbeitsbereich, einem CPU-Kern, 512 MiB RAM, 48 Prozessen, 18 Sekunden Laufzeit und dem Docker-Netzwerkmodus `none`. [Docker-Dokumentation zum Netzwerkmodus `none`](https://docs.docker.com/engine/network/drivers/none/)

Baue das zusätzliche Lern-Image nach der Einrichtung des Coding-Workers aus dem Verzeichnis `coding-agent`.

```sh
state="$HOME/opt/eva/coding-agent/state"
"$state/docker-bin/docker" --host "unix:///run/user/$(id -u)/coding-agent-docker.sock" \
  build --pull=false --file docker/learning.Dockerfile --tag eva-learning-worker:1 docker
OLLAMA_HOST=127.0.0.1:11435 ollama pull qwen3:4b-instruct-2507-q4_K_M
```

Fehlt das Lern-Image, kann Python den vorhandenen isolierten Coding-Worker verwenden. Bei fehlender Isolation meldet der Hub die Code-Prüfung als nicht verfügbar.
