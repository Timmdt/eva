# Q8: Satzgruppen während der Texterzeugung

Der aktive Live-Versuch beginnt mit zusammenhängenden Satzgruppen, während
Ollama die restliche Antwort schreibt. Dies gilt für `/api/chat`, `/desktop/chat`
und andere Nutzer des konfigurierten VoiceService. Der Vorlesemodus `/api/tts`
und `VoiceService.speak()` behalten bereits vollständige Texte zusammen.

## Einstellungen

```env
EVA_TTS_RESPONSE_BUFFERING=false
EVA_TTS_SENTENCE_CHUNKS_ONLY=true
EVA_TTS_SENTENCE_GROUP_MIN_WORDS=20
EVA_TTS_SENTENCE_GROUP_MIN_SENTENCES=2
EVA_TTS_SENTENCE_GROUP_MAX_SENTENCES=3
EVA_TTS_SENTENCE_LOOKAHEAD=true
EVA_TTS_ADAPTIVE_BATCHING=true
```

Dies sind Optionen der EVA-Textaufbereitung, keine neuen Modellparameter.
Q8, Smith-Referenz, Seed, BF16-Codec, Rauschminderung und vollständiges Decodieren
pro Abschnitt bleiben unverändert. Die Grenzen von 480 Zeichen und 90 Wörtern
bleiben aktiv; sehr lange Satzgruppen können deshalb weiter geteilt werden.

Eine Gruppe benötigt mindestens zwei bestätigte Satzenden und mindestens
20 Wörter. Bei drei vollständigen Sätzen wird auch eine kürzere Gruppe
freigegeben. Ein einzelner langer Satz startet nicht allein wegen seiner
Wortzahl. Folgender Text bestätigt die Satzgrenze, damit Punkte an Token-Grenzen
nicht versehentlich Dezimalzahlen oder Abkürzungen trennen. Am Textende werden
alle verbleibenden Wörter ausgegeben, auch komplette kurze Antworten.

Bereits wartende Gruppen dürfen innerhalb der bisherigen Größenlimits
zusammengefasst werden. Die Queue wartet dafür nicht zusätzlich. Code, Quellen,
Emojis, Abkürzungen und Rechenzeichen verwenden die bisherige Aufbereitung.
Der Browser spielt die Gruppen in Reihenfolge ab. Der geteilte Audiokontext,
stille Primer und einmalige 500-ms-Bluetooth-Startschutz gelten pro Antwort.
WAV-Downloads enthalten alle Sprachsamples ohne zusätzlichen Wiedergabepuffer.

## Vergleich mit vollständigem Antwortpuffer

Reale `/api/chat`-Aufrufe ließen Ollama denselben 353-Zeichen-Text exakt
wiedergeben. Die Textantworten waren wortgleich.

| Messung | Vollständiger Antwortpuffer | Satzgruppen mit Q8 |
| --- | ---: | ---: |
| Erstes Textstück | 0,36 s | 0,22 s |
| Letztes Textstück | 11,07 s | 14,27 s |
| Erstes PCM beim HTTP-Client | 15,11 s | 6,18 s |
| Generierung und Übertragung beendet | 15,30 s | 15,52 s |
| Audioabschnitte | 1 | 3 |
| Gesamte Audiodauer | 17,04 s | 18,40 s |

Die drei Gruppen lagen nach 6,30 / 12,64 / 15,51 Sekunden vollständig vor und
enthielten 6,40 / 8,24 / 3,76 Sekunden Audio. Reine TTS-Zeit insgesamt:
4,74 statt 3,92 Sekunden. Beide Modelle teilen sich die GPU; der frühere
Sprechbeginn verkürzt hier nicht die gesamte Rechenzeit. Einzelmessungen,
keine physische Lautsprechermessung. Der Browser ergänzt seinen Startschutz.

Getrennte Gruppen können weiterhin in Stimmfarbe und Prosodie abweichen.
Gruppieren verringert die Zahl der Neustarts gegenüber einzelnen Sätzen,
garantiert aber keine nahtlose Stimme. Bei langsamer Texterzeugung sind Pausen
möglich. Kurze Antworten erreichen ihre Gruppengrenze oft erst am Textende.

## Prüfung und Nachweise

Sieben neue Regressionstests prüfen Satzanzahl, Freigabe nach drei kurzen
Sätzen, abschließende Wörter, große Token-Pakete, zeichenweise gestreamte
Abkürzungen/Einheiten/Code/Quellen, Worker-Befehle vor dem Textende und
Konfiguration. Fünf Python-Suites mit 87 Tests erfolgreich, darunter zwei
übersprungene optionale Audiotests. JavaScript-Syntax und vier Player-Tests
bestanden.

Der reale Chromium-Test bestätigte die erste Audiogruppe bei 133 von 353
fertigen Antwortzeichen, drei Audiogruppen und keine zusätzliche Lücke in
deren Wiedergabeplanung. Sämtliche PCM-Samples wurden in Reihenfolge und
vollständig übernommen; nur die erste Gruppe erhielt den 500-ms-Startschutz.
Ein gemeinsamer Audiokontext, manuelle Wiedergabe, WAV-Download, Abbruch
während des Chats und anschließendes neues Vorlesen funktionierten. Keine
JavaScript-Seitenfehler und bei 390 px kein horizontaler Überlauf.
`browser.json`, `browser.wav`, `browser.png` und `mobile.png` dokumentieren dies.

Auch der reale Desktop-Endpunkt lieferte drei Gruppen vor Abschluss der
Textantwort: erstes Audio nach 5,49 Sekunden, letztes Textstück nach
14,42 Sekunden, insgesamt 18,40 Sekunden Audio. Antworttext und alle PCM-Samples
waren bytegleich zum Satzgruppen-Aufruf über die Web-API. Nachweis:
`desktop.json`, `desktop.wav` und die drei einzelnen Desktop-Gruppen.

Zusätzliche echte kurze und mathematische Chatantworten wurden erfolgreich
erzeugt. Die direkte Begrüßung über `/api/tts` blieb bytegleich zur vorherigen
Q8-Probe. Eine kurze Antwort mit nur einem Satz wartet weiterhin bis zum
Textende; bei der Rechenantwort lieferte das Textmodell vier Zeilen mit Werten
ohne Satzschlusszeichen. Auch diese Antwort wird erst am Textende freigegeben.
Ein früherer Sprechbeginn ist deshalb nicht für jede Anfrage zu erwarten.

Whisper-base auf CPU erkannte beide vollständigen Vergleichsaufnahmen und alle
drei neuen Einzelgruppen einschließlich ihrer Schlusswörter. Die vollständigen
Transkriptionen waren nach Zahlennormalisierung wortgleich zum vorgegebenen
Text. Das belegt Verständlichkeit und Vollständigkeit, nicht gleichbleibende
Stimmfarbe; die Gruppenübergänge müssen gehört werden. Nachweis: `asr.json`.

Live-Aufnahmen, einzelne Gruppen und Eventzeiten liegen unter
`data/benchmarks/qwen-q8-groups/{before,after}.json` und den zugehörigen WAVs.
`settings-before.json` enthält ausschließlich die zuvor geltenden Werte der
geänderten Gruppierungsoptionen, keine Zugangsdaten.

## Rückwechsel zum vollständigen Antwortpuffer

In `.env` setzen:

```env
EVA_TTS_RESPONSE_BUFFERING=true
EVA_TTS_ADAPTIVE_BATCHING=false
```

Danach `systemctl --user restart eva-companion.service` ausführen. Q8 bleibt
aktiv, und die gesamte Textantwort wird wieder vor dem Sprechen gesammelt.
Die genaue vorherige Konfiguration ist im Backup gespeichert. Ein Rückwechsel
von Q8 zu FP16 ist davon unabhängig:
[QWEN_QUANTIZATION.md](QWEN_QUANTIZATION.md).
