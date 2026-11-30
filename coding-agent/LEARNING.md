# EVA Learning Hub 2.0

Öffne in der EVA-Zentrale **Lernen**. Ein neuer Lernpfad beginnt mit Python auf Kompetenzstufe 0. Die erste Mission zeigt, wie eine Variable einen Wert speichert. Danach änderst du eine Zeile, prüfst sie und löst eine ähnliche Aufgabe selbst. Unter **Lernpfade** siehst du die jeweils eigene Stufe für Python, JavaScript, PHP und Java. RPG-Level, XP, Quests und Achievements erfassen den gemeinsamen spielerischen Fortschritt. Bereits gespeicherte Missionen, Bewertungen und XP bleiben erhalten.

Unter **Lernziele** wählst du 5, 10, 15, 20 oder 30 Minuten, bevorzugte Themen und Modi, eine oder mehrere Lernquellen und die Zeitzone. Eine Tagesmission wird pro Datum in der gewählten Zeitzone vergeben. Standard ist `Europe/Berlin`. Die Sprachgewichte müssen zusammen 100 % ergeben. Ein Gewicht von null schließt die Sprache aus der automatischen Auswahl aus. Manuell kannst du jede Sprache üben.

Kompetenzstufen gehen von 0 bis 10. Eine Stufe wird durch selbstständig bestandene Aufgaben zu den erforderlichen Konzepten abgeschlossen. Eine Teillösung oder Musterlösung macht den aktuellen Versuch zu einer geführten Übung. Für den Nachweis steht anschließend eine ähnliche Aufgabe bereit. Ein bereits aufgedeckter Lösungsweg zählt auch beim Neuanlegen derselben Übung als geführt. XP werden auch für geführte Erfolge vergeben. Nach einem Fehlversuch wird das Thema früher eingeplant. Nach mehreren Erfolgen wächst das Wiederholungsintervall.

## Lernmodi

- **Code erweitern**, **Debug**, **Refactor** und **Bosskampf** werden im Lerncontainer anhand von Testfällen geprüft. Die Ausgabe unterscheidet Syntaxfehler, falsche Rückgabewerte und Laufzeitfehler. Der Editor zeigt die Änderungen zur Vorlage und kann eine markierte Codezeile an den Mentor übergeben.
- **Explain** und **Architect** erwarten eine kurze Erklärung. Die Kriterien stehen vor dem Eingabefeld. Der lokale Mentor muss zu erfüllten Kriterien Text aus deiner Erklärung belegen. Unsicherheit führt zu Rückmeldung und einer gezielten Frage. Standardmäßig bevorzugt die Tagesmission praktische Codeübungen.
- Die Hilfestufen reichen von der reinen Aufgabe über einen Hinweis, ein anderes Beispiel und eine Teillösung bis zur Musterlösung. **Hinweis zu meinem Code** nutzt Qwen 4B auf dem lokalen Coding-Ollama mit deaktivierter Cloud-Anbindung. In SQLite landen Testergebnis, Feedback und Lernfortschritt. Der Editor hält laufende Entwürfe im geöffneten Browser-Tab.
- XP und Fertigkeitsfortschritt werden für eine bestandene Übung höchstens einmal am selben Tag verbucht.

## GitHub Explorer

Das öffentliche EVA-Repository steht als Quelle zur Auswahl. Unter **Einstellungen** kannst du den vorhandenen GitHub-Lesezugriff verbinden. Verwende für weitere Quellen einen auf die ausgewählten Repositories beschränkten GitHub-Token mit **Contents: Read** und **Metadata: Read**. Private Quellen erfordern zusätzlich die ausdrückliche Aktivierung im Explorer. Beim Wechsel des Lesetokens ist eine erneute Freigabe erforderlich.

Die Synchronisierung erkennt Kontorepositories, liest Metadaten und untersucht aktive Quellen regelmäßig. **Synchronisieren** startet einen manuellen Lauf. Projektstruktur, Technologien und Themen werden aus Dateinamen und Verzeichnissen abgeleitet. Aufgaben verlinken auf den konkreten Commit und die ursprüngliche Datei. Für große Repositories wird eine begrenzte Stichprobe kleiner Dateien verwendet. [GitHub-Dokumentation zu Repository-Zugriff und Leserechten](https://docs.github.com/en/rest/repos/repos#list-repositories-for-the-authenticated-user) · [GitHub-Dokumentation zu Git-Bäumen](https://docs.github.com/en/rest/git/trees)

Aus geeigneten überprüfbaren Funktionen entstehen Codebeispiele und kleine Änderungen. Die EVA-Übung auf Stufe 0 schützt das Systemtest-Modul vor einem fehlenden Eingabewert. Spätere Aufgaben ergänzen einen Befehl, erklären seinen Datenfluss oder planen die Verantwortlichkeiten von Komponenten. Der Extraktor ersetzt Freitextliterale und Bezeichner in strukturellen Ausschnitten und lässt sensible Dateien aus. Die GitHub-Quellen werden lesend geöffnet. Die Komponentenstufe ist eine Schätzung anhand der sichtbaren Struktur. Für Projekte ohne geeignete Ausschnitte steht der lokale Lernpfad zur Verfügung.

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

## Umfang der Übungen

Die Starter, Kriterien und Tests sind lokal gepflegt. Fortgeschrittene Übungen zu HTTP und Datenbanken verwenden kleine Modelle von Schnittstellen und parametrisierte Abfragen. Datei- und Mehrmodulaufgaben arbeiten mit künstlichen Übungsdateien. Ein interaktiver Step-Debugger und die automatische Ausführung beliebiger Repository-Teile gehören zu den offenen Erweiterungen. Freitextbewertungen sind Mentorrückmeldungen. Programmierlösungen werden anhand der Testfälle im Container bewertet.
