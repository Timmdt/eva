# EVA-Zentrale

Die Startseite ist [EVA-Zentrale](http://eva.tailc5fdc.ts.net:8784). Öffne sie auf einem Gerät im selben Tailscale-Netz. Der Dienst lauscht auf der Tailscale-Adresse des Servers. Tailscale verschlüsselt die Verbindung. Der Browser verwendet HTTP innerhalb dieses Tunnels, da dem Dienstbenutzer der Zugriff auf Tailscale Serve für HTTPS fehlt.

Den persönlichen Zugangscode findest du auf dem Server in `coding-agent/state/dashboard-access`. Die Datei hat Modus `0600`. Nach der Anmeldung verwendet die Seite ein zeitlich begrenztes Sitzungscookie. Ein Neustart des Dashboard-Dienstes beendet offene Sitzungen.

## Aufträge

Schreib einen freien Auftrag, wähle ein Projekt, einen Basisbranch und den ungefähren Umfang. Mit **Sofort starten** arbeitet der Agent gleich daran. Ansonsten übernimmt ihn der Nachtbetrieb aus der Warteschlange. Das **Lokale Projekt** ist ein separater Git-Arbeitsbereich im Statusverzeichnis. Es startet mit einer kleinen README und hat eine unabhängige Python-Syntaxprüfung.

Unter einem Auftrag stehen Laufzeit, letzte Aktionen, Antwort des Agenten, Prüfergebnisse und Git-Commit. Bericht, Patch, PR-Entwurf und ein ZIP mit dem geprüften Quellstand sind herunterladbar. Mit **Auf diesem Stand weiterarbeiten** erstellst du einen Folgeauftrag vom fertigen Commit. Laufende Aufträge können gestoppt und anschließend neu eingereiht werden.

Die Zeitangabe ist ein Richtwert nach dem ausgewählten Umfang. Sobald mindestens zwei passende frühere Läufe im selben Projekt vorliegen, dient deren Median der Schätzung. Wartezeit in der Warteschlange und erneute Versuche können die gesamte Dauer verlängern.

## Repositories

Der Browser zeigt lokale Repositories und den letzten importierten GitHub-Bestand. Wähle ein Repository und einen Branch, um durch Ordner zu navigieren und Textdateien zu lesen. Über **Auftrag auf diesem Branch** öffnest du den Auftragsentwurf mit dem gewählten Projekt und Basisbranch. Für GitHub-Repositories legst du vorher die Prüfungen unter **Einstellungen → Projekte und Prüfungen** fest.

Unter **Neues Repository** wählst du zwischen lokalem Repository und GitHub. Lokale Repositories starten mit einer README auf dem von dir gewählten Branch und sind direkt für den Agenten verfügbar. Bei GitHub kannst du die Organisation, die Sichtbarkeit und die Initialisierung festlegen. Einen zusätzlichen Branch erstellst du vom ausgewählten Basisbranch. Der Agent bearbeitet Aufträge in einem separaten lokalen Ergebnisbranch. Den aktuellen Auftrag und Arbeitsbranch zeigt der Repository-Browser. Die Projektideen öffnen vorausgefüllte, frei bearbeitbare Aufträge.

Unter **Einstellungen → GitHub-Verbindung** kannst du Zugangstoken hinzufügen oder entfernen. Ein Lesetoken ermöglicht den Live-Bestand, die Vorschau privater Dateien und den lesenden Agent-Zugriff. Ein separates Schreibtoken wird nur für die manuell ausgelöste Repository- oder Branch-Erstellung verwendet. Wähle GitHub-Berechtigungen für die gewünschten Repositories und Operationen. Die Dateien `state/github-token` und `state/github-write-token` gehören dem Dienstbenutzer und haben Modus `0600`.

## Ideen und Fortschritt

Unter **Ideen → Repositories analysieren** startest du einen Hintergrundscan für lokale Repositories und GitHub. Der Scan sammelt aktuelle Commits des Basisbranches. Bei einem neuen Stand analysiert das lokale EVA-Modell Commit-Titel, geänderte Pfade, README und einen kurzen Auszug aus einer passenden Projektdatei. Unter **Git-Aktivität** verlinkt EVA auf die zugrunde liegenden GitHub-Commits. Die Repository-Analysen zeigen auch fehlende Zugriffsrechte an. Wenn der Coding-Agent oder Chat den Modellzugriff belegt, werden die erfassten Änderungen gespeichert und die ausstehenden KI-Analysen beim nächsten Scan nachgeholt.

Die Projektübersicht zeigt die Ideen und den Fortschritt pro Repository. Öffne eine Projektkarte für ihr eigenes Board, passende Startideen, Git-Aktivität und Coding-Aufträge. Unter **Ohne Projekt** findest du allgemeine Ideen. Eigene Karten kannst du beim Bearbeiten einem anderen Projekt zuordnen.

Das Board speichert eigene Ideen, KI-Vorschläge, Notizen und Status in der lokalen SQLite-Datenbank. Verschiebe Einträge zwischen **Ideen**, **In Arbeit** und **Fertig**. Der erste Abschluss einer Idee bringt 25 XP, 100 XP ergeben ein Level. Aus Ideen lassen sich Auftragsentwürfe öffnen.

## Lernen

Unter **Lernen** findest du die Tagesmission, den Editor, den Skill Tree und den GitHub Explorer. Lernziele, XP und Missionsverlauf werden gemeinsam in der EVA-Zentrale gespeichert. [Anleitung zum Learning Hub](LEARNING.md)

## EVA und Einstellungen

Der Chat verwendet dieselbe EVA-Bridge und Sprachausgabe wie die Voice Debug Page. Die Antwort erscheint fortlaufend als Text und wird über den Browser vorgelesen. In der Oberfläche lässt sich die Stimme stummschalten und in der Lautstärke regeln. Die Nachrichten bleiben in der lokalen SQLite-Datenbank. Eine gemeinsame Sperre hält EVA-Chat und Coding-Lauf zeitlich getrennt.

Unter **Einstellungen** kannst du den Nachttimer aktivieren, das Fenster samt Zeitzone ändern, ein installiertes Coding-Modell auswählen, Laufzeitlimits setzen und Projekte mit Basisbranch und Prüfungen verwalten. Änderungen werden für die nächsten Workerstarts in `state/dashboard-settings.json` übernommen. Ein aktueller Auftrag verwendet seine beim Start geladene Konfiguration.

Unter **Einstellungen → Dashboard** startet **Dashboard neu starten** die Zentrale neu. Sobald sie wieder erreichbar ist, zeigt der Browser die Anmeldung.

## Dienst

`coding-agent-dashboard.service` und der Nacht-Worker starten aus `~/opt/eva-main/coding-agent` auf `main`. Bei jedem Dashboard-Start lädt `scripts/update-dashboard-main` den aktuellen Stand von `origin/main` und übernimmt ihn per Fast-forward. Ist GitHub nicht erreichbar, enthält der Checkout lokale Änderungen oder divergieren die Branches, startet das Dashboard mit dem vorhandenen Stand. Das Systemprotokoll nennt den Grund.

Installiere die aktualisierte Dienstdatei einmal mit `scripts/enable-user-units.sh` aus `coding-agent`. Danach aktualisieren der Neustart-Button und der folgende Befehl denselben Dienst.

```sh
systemctl --user restart coding-agent-dashboard.service
```

Die Datenbank, Zugangsdaten, Downloads und Listener-Einstellungen liegen unter `~/opt/eva/coding-agent/state`. Die Zentrale lädt die EVA-Verbindung aus `~/opt/eva/.env`. Bind-Adresse und Browser-Origin stehen in `state/dashboard-listener.env`. Die Zentrale darf auf Loopback oder der privaten Tailscale-Schnittstelle lauschen. Die Dienstdatei liegt in `config/coding-agent-dashboard.service`.
