# EVA-Weboberfläche

## Aktuelle Testseite für die Stimme

Die laufende Desktop-Bridge stellt das Stimmstudio unter dieser Adresse bereit:

**http://192.168.2.15:8766/**

**Aktuell ist Q8 im Live-Test aktiv.** Die Stimmenkarte zeigt
**Qwen 1.7B · Q8 (Testbetrieb)**. Sowohl **Text vorlesen** mit eigenen Eingaben
als auch **Mit EVA sprechen** mit tatsächlich erzeugten Antworten verwenden
diesen persistenten Worker; der Desktop verwendet denselben Dienst. Nach dem
Update einmal **Strg+F5** drücken. Die bisherige FP16-Konfiguration ist für
einen Rückwechsel erhalten: [QWEN_QUANTIZATION.md](QWEN_QUANTIZATION.md).

Im Modus **Mit EVA sprechen** ist jetzt der Satzgruppen-Versuch aktiv. EVA
beginnt nach einer zusammenhängenden Gruppe, während die restliche Antwort
entsteht. Der Modushinweis zeigt dies an. **Text vorlesen** bleibt unverändert.
Details: [QWEN_GROUPED_SPEECH.md](QWEN_GROUPED_SPEECH.md).

Unter jeder fertigen Hörprobe stehen Audiodauer, **Erzeugung** und **Bis zum
ersten Audio**. Erzeugung summiert die tatsächlichen TTS-Zeiten aller Abschnitte;
die Wartezeit bis zum ersten Audio enthält im Gespräch auch die Texterzeugung.
Das ist keine Messung des ersten Tons am Bluetooth-Lautsprecher. Die fertige
WAV-Datei kann unabhängig von der automatischen Wiedergabe erneut gehört und
gespeichert werden.

Der Link **Vergleich** im Kopfbereich öffnet die separate Seite
**http://192.168.2.15:8766/vergleich**. Dort lassen sich sechs identische Texte
mit **F5-TTS German**, der bisherigen **Qwen3-TTS-Smith-Stimme** und
**CosyVoice 3** vergleichen. Insgesamt stehen 18 vorbereitete Aufnahmen bereit.
Die Seite verwendet denselben gespeicherten Web-Zugangscode wie das Stimmstudio.

Die Modellkarten stehen am Desktop nebeneinander und auf dem Handy untereinander.
Eine Stimme kann einzeln oder alle drei mit **Alle nacheinander** abgespielt
werden. Ein Textwechsel und Stopp beenden die laufende Folge. Die gemeinsame
Lautstärke und der optionale **Pegel angleichen**-Schalter gelten nur für die
Wiedergabe; WAV-Downloads bleiben unverändert. EVAs aktive Stimme wird durch
die Vergleichsseite nicht umgeschaltet. Details:
[VOICE_COMPARISON.md](VOICE_COMPARISON.md).

Unter **http://192.168.2.15:8766/quantisierung** beziehungsweise im Reiter
**Quantisierung** gibt es zusätzlich den Qwen-Vergleich. Standardmäßig stehen
**Ohne Quantisierung** (bisheriges FP16) und **Mit Quantisierung · Q8** gegenüber,
jeweils für eine **kurze** und eine **lange Antwort**. Eine Übersicht zeigt die
gemessenen Erzeugungszeiten beider Textlängen; die Audiokarten unterscheiden
Erzeugungszeit und Audiodauer. Es sind gespeicherte Messwerte der vorbereiteten
Aufnahmen. Der neue Bereich auf der Startseite verlinkt beide Fälle direkt.
**Erweiterter Vergleich** zeigt zusätzlich BF16, Q4 und weitere Texte. Details:
[QWEN_QUANTIZATION.md](QWEN_QUANTIZATION.md).

Anmeldung mit dem vorhandenen `EVA_WEB_TOKEN` aus `.env`. Der Desktop-Token
ist ein anderer Zugangscode. Die Testseite und der Desktop teilen sich exakt
denselben VoiceService; es wird keine zweite TTS-Modellkopie geladen.

- **Text vorlesen:** eigenen Text eingeben und „Vorlesen“ drücken. Dieser Modus
  ruft kein Sprachmodell für Antworten auf, sondern spricht den eingegebenen Text.
- **Mit EVA sprechen:** Text und Sprachausgabe überlappen jetzt testweise mit
  zusammenhängenden Satzgruppen. Die frühere Ausgabe jedes einzelnen kurzen
  Satzes hatte im Hörtest Stimmwechsel und Pausen verursacht.
- Drei Beispielsätze für Begrüßung, Fehleranalyse und trockenen Humor.
- Stopp beendet laufende Wiedergabe und bricht den Browser-Request ab.
- Lautstärke ist während der laufenden Ausgabe regelbar.
- Fertige Aufnahmen können erneut abgespielt und als WAV gespeichert werden.
- Bis zu sechs Hörproben bleiben im aktuellen Browser-Tab erhalten. Beim Neuladen
  verschwinden sie. „Leeren“ entfernt außerdem den Gesprächskontext dieser Seite.

Der Versuch mit **CosyVoice 3** wurde nach dem Hörtest wegen des unpassenden
Klangs verworfen. Im Stimmstudio bleibt dessen eigener Bereich ausgeblendet;
auf der separaten Vergleichsseite sind die CosyVoice-Aufnahmen wieder zum
direkten Gegenhören verfügbar. Eigene Texteingaben verwenden weiterhin Qwen.
Details und Messwerte: [COSYVOICE.md](COSYVOICE.md). Nach dem Update die Seite
einmal mit **Strg+F5** neu laden.

Aktuell gibt es den Bereich **F5-TTS German · Hörvergleich** mit vorbereiteten
Smith-Proben und einer erneut erzeugten Begrüßung zum Vergleich der Stimme.
Wiedergabe, Stopp, Lautstärke und WAV-Download verwenden die vorhandenen
Bedienelemente. Eigene Texte und Chat verwenden weiterhin Qwen. Details:
[F5_TTS.md](F5_TTS.md).

Aktiv ist ausschließlich die bestätigte Smith-Referenz. Die ursprüngliche EVA-
Grundstimme bleibt gesichert; sie wird auf dieser Seite nicht als zusätzliche
aktive Stimme dargestellt. Aktuell läuft die bereinigte vollständige
12,46-s-Referenz `atlas_smith_reference_long_clean.wav`, um den helleren
Stimmstart der bisherigen Sechssekunden-Referenz zu verringern. Sie läuft mit
Emoji-Filter und ausgeschriebenen Abkürzungen wie „z. B.“. Im Vorlesemodus werden
kurze Texte gemeinsam erzeugt. Auch Gespräche puffern wieder die vollständige
Antwort und teilen erst lange Texte in begrenzte Abschnitte. Jeder Abschnitt
wird in einem Browser-Audiopuffer abgespielt.
Der Decoder erhält vier abschließende Stille-Frames (320 ms), damit der letzte
Laut ausklingt; dies geschieht vor der Rauschminderung und dem WAV-Export.
Mit der früheren Sechssekunden-Referenz begann das Audio beim Pip-Text nach
etwa 3,3 s und bei der kurzen Begrüßung nach etwa 1,2 s. Aktuelle Messungen liegen
unter `data/benchmarks/voice-onset/live/`. Der Chat nutzt zwölf GPU-Schichten für mehr Decoder-Speicher.
Details: [VOICE_PERFORMANCE.md](VOICE_PERFORMANCE.md).

Die Website-API (`/api/status`, `/api/tts`, `/api/chat`) ist mit dem Web-Token
geschützt. Laufende Desktop- und Browser-Anfragen teilen sich denselben Lock;
bei gleichzeitiger Nutzung erscheint eine verständliche Meldung. Statische
Dateien werden ohne Zugangscode ausgeliefert und enthalten keine Zugangsdaten.
Es gibt keinen Cloud-Upload und keine neue Router-Portfreigabe.

Voraussetzungen: `EVA_WEB_ENABLED=true`, gesetzter `EVA_WEB_TOKEN` und ein bereiter
VoiceService im `eva-companion.service`. Änderungen am Backend benötigen einen
Neustart dieses Dienstes. Die Dateien in `interfaces/voice_web/` werden direkt
ausgeliefert und sind unabhängig vom früheren Hauptchat-Frontend.

## Automatischer Wiedergabestart über Bluetooth

Wenn die erste automatische Ausgabe am Anfang fehlt, die gespeicherte WAV beim
manuellen Abspielen aber vollständig ist, liegt die Kürzung im Wiedergabeweg.
Ein aufwachender Bluetooth-Ausgang ist eine mögliche Ursache, keine auf diesem
Server nachgewiesene Hardwarediagnose.

Das Stimmstudio verwendet jetzt einen gemeinsamen AudioContext mit
`latencyHint: "playback"` statt eines neuen Kontextes pro Anfrage. Nach Freigabe
durch den Browser läuft während der Erzeugung eine stille Audioquelle. Vor den
ersten Sprachsamples werden einmalig 500 ms Stille eingeplant. Alle Sprachsamples
werden erhalten und spätere Abschnitte ohne erneuten Startpuffer angeschlossen.
Die automatische Ausgabe beginnt dadurch rund eine halbe Sekunde später.
Der WAV-Download enthält weiterhin die vollständige Originalausgabe des TTS.

Stopp beendet sowohl Sprache als auch stille Quelle. Nach normalem Abschluss
wird die stille Quelle erst nach dem letzten abgespielten Sample freigegeben.
Der gemeinsame Audiokontext wird beim Verlassen der Seite geschlossen. Nach
dem Update einmal **Strg+F5** drücken und eine neue Hörprobe erzeugen.

`°C`, `° C` und `℃` werden vor der Synthese zu „Grad Celsius“ ausgeschrieben,
auch direkt hinter Zahlen. Negative Vorzeichen werden als „minus“ gesprochen.
Entsprechend werden `°F` und `℉` als „Grad Fahrenheit“ aufbereitet.

Prüfung: `node --test tests/test_voice_web_player.cjs` prüft verlustfreien
Sampletransport, einmaligen Startpuffer, vollständigen Ausklang, Stopp und
Kontext-Wiederverwendung. Der reale Browsertest und die Temperatur-Hörprobe
liegen unter `data/benchmarks/bluetooth-start/`. Eine tatsächliche Bluetooth-
Verbindung zum Kopfhörer des Nutzers kann der Servertest nicht prüfen.

## Prüfung der Testseite

Im später verworfenen Satz-Pipeline-Versuch startete die erste Sprachvorbereitung während der
Textantwort. Im aktuellen realen Browsertest waren beim ersten Audiopuffer
25 von 353 Antwortzeichen vorhanden; Puffer nach 1,34 s plus einmaliger
Bluetooth-Vorlauf. Sieben Sprachabschnitte wurden samplegenau und in Reihenfolge
mit dem WAV-Download verglichen. Ein gemeinsamer Audiokontext, manueller Replay,
Abbruch während der Texterzeugung und eine unmittelbar folgende neue Vorlese-
Anfrage wurden ebenfalls geprüft. Nachweise: `data/benchmarks/speech-pipeline/`
mit `browser.json`, `browser.wav` und Screenshot. Die folgende Prüfung beschreibt
den früheren Stand vor dieser Umstellung.

75 betroffene Backend-Tests und elf separate Audio-/Engine-Tests bestanden. Die echte Browserprüfung mit Chromium
auf der LAN-Adresse bestätigte Anmeldung, AudioContext im Zustand `running`,
Vorlesen, Chat, Lautstärkeänderung, Abbruch mit sofortiger neuer Anfrage sowie
WAV-Download (Mono, 24 kHz, PCM16). Im letzten Lauf kam das erste Audiostück
nach 1,29 s mit dem früheren Streaming-Profil. Bei 390 px Breite gab es keinen horizontalen Überlauf; keine
JavaScript-Seitenfehler wurden gemeldet. Die tatsächliche Lautsprecherausgabe
am Windows-PC wird vom Nutzer geprüft.

Nachweise unter `data/benchmarks/web-voice-playground/`: `browser-check.json`,
`browser-hoerprobe.wav`, `desktop.png` und `mobile.png`.

Der aktuelle HTTP-Test unter `data/benchmarks/voice-endings/live.json` prüft
Pip, drei kurze Hörproben, Abkürzungen, einen längeren Text, identische Wiederholung
und Abbruch vor dem ersten Audio. Die neue Pip-Datei hat 7,60 statt 7,28 s.
Der zusätzliche Decoder-Auslauf enthält zunächst noch etwa 60 ms Signal und
anschließend Stille. Die frühere Browserprüfung unter `voice-boundaries/`
bestätigt einen Audiopuffer pro Pip-Absatz und identische Browser-/Server-PCM-Daten.

## Früherer Hauptchat auf Port 8765

Die folgende Beschreibung gilt für den separat gestarteten EVA-Hauptdienst.
Er läuft derzeit nicht zusätzlich zur Desktop-Bridge, da sonst eine zweite
TTS-Modellkopie auf der GPU entstehen könnte.

Die Weboberfläche läuft im vorhandenen EVA-HTTP-Server und verwendet dieselbe
EVA-Instanz wie das Terminal. Antworten werden live angezeigt. Sobald die
lokale Spracherzeugung fertig ist, lädt der Browser die zugehörige Audiodatei
und spielt sie ab. Dafür ist weder ein Cloud-Dienst noch ein Lautsprecher an
der EVA-VM nötig.

## Start

1. EVA nach einer Konfigurationsänderung neu starten.
2. Auf einem Rechner im selben Netzwerk diese Adresse öffnen:

   ```text
   http://192.168.2.15:8765/
   ```

3. Den Web-Token anzeigen und in den Anmeldedialog kopieren:

   ```bash
   cd ~/opt/eva
   grep '^EVA_WEB_TOKEN=' .env
   ```

Der Token wird nur lokal im Browser gespeichert. Er ist unabhängig vom
Presence- und Shutdown-Token und sollte nicht weitergegeben werden.

## Sprechen im Browser

`EVA_TTS_ENABLED=true` aktiviert EVAs Stimme. Für Browser-Audio muss
`EVA_TTS_OUTPUT_FILE` auf eine MP3- oder WAV-Datei zeigen, zum Beispiel:

```dotenv
EVA_TTS_OUTPUT_FILE=data/tts/eva-xtts.mp3
```

Mit dem Schalter **Stimme automatisch abspielen** kann die automatische
Wiedergabe deaktiviert werden. Falls der Browser Autoplay blockiert, erscheint
unter EVAs Antwort ein Play-Knopf.

## Einstellungen

| Variable | Bedeutung |
| --- | --- |
| `EVA_WEB_ENABLED` | Schaltet Oberfläche und Web-API ein. |
| `EVA_WEB_TOKEN` | Geheimer Zugriffstoken für Chat, Verlauf und Audio. |
| `EVA_WEB_MAX_MESSAGE_CHARS` | Maximale Länge einer Nachricht. |
| `EVA_WEB_HISTORY_MESSAGES` | Anzahl geladener Verlaufseinträge. |
| `EVA_WEB_AUDIO_DIR` | Temporärer Ordner für Browser-Audio. |
| `EVA_WEB_AUDIO_RETENTION` | Anzahl der behaltenen Audiodateien. |
| `EVA_WEB_VOICE_TIMEOUT` | Maximale Wartezeit auf die lokale TTS-Ausgabe. |

## Sicherheit

Port 8765 sollte in der Firewall ausschließlich für vertrauenswürdige Geräte
im lokalen Netz freigegeben sein. Die HTML-Oberfläche ist öffentlich abrufbar,
aber Status, Verlauf, Chat und Audio funktionieren nur mit dem Web-Token.
Nachrichten und Audiodateien bleiben zwischen deinem EVA-Server und deinem
Browser; sie werden an keinen Cloud-Dienst gesendet.
