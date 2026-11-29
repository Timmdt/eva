# Beschleunigte Smith-Stimme

Aktiv ist testweise Qwen3-TTS 12Hz 1.7B Base als Q8-GGUF mit qwentts.cpp,
BF16-Codec und derselben bereinigten vollständigen Aufnahme
`atlas_smith_reference_long_clean.wav` mit `atlas_smith_reference_long.txt`.
Der bisherige Torch-/CUDA-Graph-Pfad mit FP16 bleibt als Rückfall erhalten.
Die ursprüngliche EVA-Stimme in `data/voices/eva-original/`, die Originalaufnahme
und die bisherigen Hörproben bleiben erhalten.

## Aktueller Live-Test: Q8

`EVA_TTS_QWEN_BACKEND=ggml` und `EVA_TTS_QWEN_GGML_VARIANT=q8` aktivieren
denselben persistenten Worker für Browser, Chat und Desktop. Es läuft eine
TTS-Modellkopie. Ollamas Textmodell bleibt geladen. Eigene kurze Texte lieferten
Audio nach etwa 0,7 Sekunden, der längere einteilige Test nach 3,88 Sekunden
für 17,04 Sekunden Audio. Mehrteiliger Text mit 36,56 Sekunden Audio und Abbruch
mit sofortigem neuen Auftrag wurden ebenfalls über die reale API geprüft.

Nach dem ersten Live-Test ist nun die Ausgabe zusammenhängender Satzgruppen
aktiv: mindestens zwei Sätze, Ziel 20 Wörter, spätestens nach drei Sätzen.
Die restliche Textantwort und die Spracherzeugung können dadurch überlappen.
Rauschminderung, vollständiger Decoder und Bluetooth-Startschutz bleiben
erhalten. Beim identischen Text begann Q8 nach 6,18 statt 15,11 Sekunden.
Die Gesamtgenerierung blieb nahezu gleich. Der Vorlesemodus bleibt unverändert.
Aktuelle Details: [QWEN_GROUPED_SPEECH.md](QWEN_GROUPED_SPEECH.md).
Die Testseite weist die reine TTS-Erzeugungszeit getrennt aus.

Uhrzeiten und Eurobeträge werden nun ebenfalls vor der Synthese explizit
ausgeschrieben: `08:05 Uhr` als „acht Uhr fünf“ und `1.234,56 Euro` mit
ausgeschriebenem Euro- und Centbetrag. Zahlen bleiben in der Textansicht
unverändert; Q8 und der Satzgruppen-Modus bleiben aktiv. Regeln und Prüfung:
[SPOKEN_VALUES.md](SPOKEN_VALUES.md).
Modellherkunft, Messungen, Grenzen und Rückwechsel:
[QWEN_QUANTIZATION.md](QWEN_QUANTIZATION.md).

## Bisherige Optimierungen und Messungen des Torch-Pfads

Die folgenden Messwerte stammen aus der Zeit vor dem Q8-Live-Test. Die
beschriebenen Text- und Transportkorrekturen gelten weiter; Aussagen über
Torch-interne Decoder, CUDA-Graphen und damalige Zeiten beschreiben den
gesicherten Faster-Qwen-Pfad.

## Aktueller Stand: zusammenhängende Abschnitte mit vollständigem Ausklang

### Satz-Pipeline nach Hörtest deaktiviert

Der Nutzer meldete nach dem Test mehrere unterschiedlich klingende Stimmen und
erneute Wartezeit nach dem ersten kurzen Satz. Die schnellere erste Audioantwort
belegte keine durchgängig flüssige oder gleichbleibende Sprachausgabe. Deshalb
wurde die aktive Konfiguration auf den vorherigen Zustand zurückgestellt:
`EVA_TTS_RESPONSE_BUFFERING=true`, `EVA_TTS_SENTENCE_GROUP_MIN_WORDS=12`,
adaptive Queue-Bündelung und Satz-Lookahead deaktiviert. Die implementierte
Satz-Pipeline bleibt als nicht aktiviertes Experiment im Code vorhanden.
Die folgenden Messungen dokumentieren diesen verworfenen Versuch.

### Verworfener Versuch: früher Sprechbeginn während der Texterzeugung

Im Versuch verwendeten Gespräche eine Satz-Pipeline statt des vollständigen
Antwortpuffers. Der erste vollständige Satz wird an den Worker geschickt,
sobald ein folgendes Token die Satzgrenze bestätigt. Text-KI, Sprachsynthese und
Client-Wiedergabe können anschließend überlappen. Die Sprachsynthese selbst
decodiert weiterhin vollständige Abschnitte einschließlich Decoder-Ausklang und
Rauschminderung; die früher problematischen kleinen Audiofenster bleiben aus.

`voice/synthesis_queue.py` lässt den ersten Abschnitt einzeln starten. Danach
werden bereits wartende Abschnitte desselben Auftrags zusammengefasst, solange
480 Zeichen und 90 Wörter nicht überschritten werden. Die Queue wartet nicht
zusätzlich auf zukünftigen Text. Abbruch setzt atomar das aktuelle Stoppsignal
und verwirft wartende sowie verspätet eintreffende Befehle alter Request-IDs.
Ein Finish-Befehl bleibt hinter der zugehörigen Synthese; Aufträge werden nicht
miteinander vermischt.

```env
EVA_TTS_RESPONSE_BUFFERING=false
EVA_TTS_SENTENCE_CHUNKS_ONLY=true
EVA_TTS_SENTENCE_GROUP_MIN_WORDS=0
EVA_TTS_SENTENCE_LOOKAHEAD=true
EVA_TTS_ADAPTIVE_BATCHING=true
EVA_TTS_RESPONSE_CHUNK_MAX_CHARS=480
EVA_TTS_RESPONSE_CHUNK_MAX_WORDS=90
EVA_TTS_QWEN_AUDIO_MODE=complete
```

Dies sind Einstellungen der EVA-Textverarbeitung und Warteschlange, keine
zusätzlichen Modellparameter. `VoiceService.start_response(buffer_response=True)`
kann einen bereits vollständigen Text pro Auftrag weiterhin zusammenhalten.
Das nutzen der reine Vorlesemodus `/api/tts` und `VoiceService.speak()`;
Chat auf `/api/chat` und `/desktop/chat` nutzt die neue Pipeline. Schriftliche
Antworten werden nicht verändert. Abkürzungen, Dezimalpunkte, nummerierte Listen,
Codeblöcke und Quellenblöcke werden beim Aufteilen berücksichtigt.

HTTP-Vergleich auf diesem Rechner, identischer Prompt und wortgleiche Antwort:

| Messung | Vollständiger Antwortpuffer | Satz-Pipeline |
| --- | ---: | ---: |
| Erstes Textstück | 0,38 s | 0,19 s |
| Letztes Textstück beim Client | 11,59 s | 16,32 s |
| Erstes PCM beim Client | 18,76 s | 1,46 s |
| Generierung und Übertragung abgeschlossen | 18,92 s | 19,25 s |
| Erzeugte Audioabschnitte | 1 | 7 |

Die frühe Sprachausgabe ist der Gewinn; die gesamte Generierung wurde hier nicht
schneller. Die Texterzeugung benötigt bei gleichzeitig laufender TTS mehr Zeit
auf der gemeinsam genutzten Hardware. Der Browser plant zusätzlich seinen
einmaligen 500-ms-Bluetooth-Startpuffer ein. Die Messwerte sind keine physische
Lautsprechermessung. Kommt weiterer Text zu spät, sind Sprechpausen möglich.
Unabhängig erzeugte Abschnitte können trotz fester Referenz klanglich variieren.

Nachweise: `data/benchmarks/speech-pipeline/{before,after}.json` mit vollständigem
Eventverlauf, Antworttexten, WAVs und einzelnen Abschnitten. Der neue Queue- und
Textgrenzen-Test steht in `tests/test_speech_pipeline.py`. Der Browservergleich
liegt unter `browser.json`. `settings-before.json` enthält die vorherigen
Pipeline-Einstellungen zur Rückkehr zum vollständigen Antwortpuffer.

Der echte Chromium-Test bestätigt erstes Audio bei 25 von 353 Antwortzeichen,
alle sieben Audiopuffer vollständig und in Reihenfolge, nur einen Bluetooth-
Startpuffer, manuellen Replay und Abbruch mit anschließend erfolgreicher neuer
Anfrage. Whisper-base erkennt alle Wörter der beiden Vergleichsaufnahmen nach
Normalisierung ausgeschriebener Zahlen; keine übersteuerten Samples. Das belegt
Verständlichkeit und Transport, keine identische Stimmfarbe zwischen Abschnitten.

Die folgenden früheren Latenz- und Absatzmessungen dokumentieren den jeweils
angegebenen damaligen Zustand, nicht durchgehend die neue Gesprächs-Pipeline.

### Stabilerer Stimmstart mit der vollständigen Referenz

Nach der Rückmeldung zu einem helleren Stimmklang während der ersten Wörter
wurden drei identische Texte mit sieben Konfigurationen verglichen: bisherige
Referenz und vollständige oder schrittweise Textzuführung; 500 ms Referenzpause
mit beiden Textzuführungen; Sprechvorgabe; vollständige 12,46-s-Originalaufnahme;
deren ruhigerer Schlussabschnitt. Alle Einstellungen außer dem jeweiligen
Vergleichsfaktor blieben gleich. Kein Pitch-Shifting oder Zeitstrecken.

Die vollständige Originalaufnahme zeigte den deutlichsten konsistenten Effekt
auf die anfängliche Grundfrequenz. Die kurzen Vergleichsreferenzen konnten
dies nicht verlässlich erreichen. Deshalb verwendet die aktive Konfiguration
die neue vollständige, bereinigte Kopie und ihr längeres Transkript. Sampling,
Textzuführung und Decoder-Abschluss bleiben erhalten. Die ursprüngliche
Sprecheraufnahme und sämtliche bisher aktiven Referenzen werden nicht ersetzt.

| Text | Erste Sekunde, bisherige Referenz | Erste Sekunde, neue Live-Ausgabe |
| --- | ---: | ---: |
| Pip | 173 Hz | 125 Hz |
| Fehleranalyse | 168 Hz | 138 Hz |
| Längerer Text | 184 Hz | 134 Hz |

Messung: Median geschätzter Grundfrequenz stimmhafter Frames (pYIN, 16 kHz,
1024 Samples, Hop 160, 50–450 Hz, Mindestwahrscheinlichkeit 0,1). Beim Pip-Text
liegen die ersten 2,5 s mit der vollständigen Referenz bei 120 Hz, der folgende
Text bei 124 Hz; zuvor 131 und 121 Hz. Beim längeren Text: 130 und 124 Hz statt
171 und 125 Hz. Diese Werte beschreiben die Tonlage, nicht automatisch die
Klangfarbe oder subjektive Natürlichkeit. Die genannten 2,5-s-Werte stammen aus
dem Offline-Vergleich vor dem PCM16-Export der Referenz. Im anschließenden
Live-Test: Pip 108/135 Hz, Fehleranalyse 133/135 Hz und längerer Text 136/146 Hz.
Dateiexport und erneute Prompt-Erstellung können trotz identischem Seed andere
Codec-Entscheidungen und damit abweichende Ausgaben ergeben. Der native Sprecher-Encoder wurde
ebenfalls protokolliert; hohe Ähnlichkeitswerte schließen hörbare Abweichungen
nicht aus. Ein Hörvergleich bleibt erforderlich.

```env
EVA_TTS_QWEN_REFERENCE=data/voices/atlas_smith_reference_long_clean.wav
EVA_TTS_QWEN_REFERENCE_TEXT=data/voices/atlas_smith_reference_long.txt
```

Nachweise: `data/benchmarks/voice-onset/` mit `comparison.json`, `candidates.json`,
`candidate-pitch.json`, identischen Texten und Vergleichs-WAVs. `live/` enthält
den erneuten HTTP-Test der aktivierten Referenz. `settings-before.json` enthält
die beiden vorherigen Referenzpfade zur Rückkehr. Das Provenienzmanifest liegt
unter `data/voices/atlas_smith_reference_long_clean.json`.

Ein entsprechender Wechsel während der ersten Wörter ist auch im
[Qwen-Projekt gemeldet](https://github.com/QwenLM/Qwen3-TTS/issues/80).
Der lokale Vergleich belegt eine niedrigere Starttonlage bei diesen Texten;
er garantiert keine identische Stimmfarbe für beliebige künftige Eingaben.

Die aktivierte Referenz lieferte Pip nach 3,24–3,36 s (7,44 s Audio), Begrüßung
nach 1,14 s (2,56 s Audio) und den längeren Text nach 7,63 s (17,52 s Audio).
Wiederholte Pip-Aufträge waren bytegleich; Abbruch vor erstem Audio gab den Lock
nach 0,91 s frei. Alle sieben HTTP-Durchläufe endeten ohne Transportfehler.
Whisper-base meldete beim Pip-Text „droch“ statt „roch“, beim Abkürzungstest
„Gebenenfalls hilft einen Neustart“. Dies kann an Synthese oder Erkennung liegen;
die Dateien wurden nicht manuell gehört. Die Schlusswörter der übrigen sechs
Durchläufe wurden erkannt. Deshalb wird keine fehlerfreie Aussprache oder
vollständig behobene Klangschwankung behauptet.

### Gruppierung und Decoder-Abschluss (Messungen vor der Satz-Pipeline)

Rechenzeichen werden in `voice/math_text.py` vor der Synthese ausgeschrieben:
`25 %` → „25 Prozent“, `5+2=7` → „5 plus 2 gleich 7“, `8-3` → „8 minus 3“,
`4 x 3`, `4*3` oder `4×3` → „4 mal 3“, `12/4` → „12 geteilt durch 4“.
Temperatureinheiten werden ebenfalls ausgeschrieben: `20°C`, `20 ° C` oder
`20℃` → „20 Grad Celsius“, entsprechend `°F`/`℉` → „Grad Fahrenheit“.
Zwischen zwei Operanden bedeutet `%` dagegen „modulo“ (`5%2=1`). Ein `x` als
Variable wird in `x=3` erhalten. Die Routine rechnet keine Ergebnisse aus.
Datumsangaben mit Jahr, URLs und absolute/relative Dateipfade bleiben geschützt.
Bindestriche innerhalb von Wörtern und Modellnamen werden nicht zu „minus“.
Ziffernlose Symbolfolgen werden als Operatornamen gesprochen. Mathematische
Piktogramme werden vor dem Emoji-Filter normalisiert. Multiplikationssterne
werden vor der Markdown-Bereinigung erkannt. Die Textanzeige bleibt unverändert.

Die Regeln sind keine vollständige mathematische oder LaTeX-Sprachgrammatik.
Ein Datum ohne Jahr wie `1/2` ist nicht eindeutig von einer Division zu
unterscheiden und wird als Rechnung gelesen. Ein Bindestrich zwischen Zahlen
wird als Subtraktion gelesen, auch wenn im Kontext ein Zahlenbereich gemeint war.
Potenzen und komplexe mathematische Notation werden hier nicht zusätzlich behandelt.

Nachweise: `data/benchmarks/math-speech/`. Die Rechnung mit Symbolen und dieselbe
ausgeschriebene Rechnung lieferten bytegleiche PCM-Daten über die HTTP-API.
Die neue Rechen-Hörprobe dauert 8,96 s, erstes Audio nach ungefähr vier Sekunden;
die reine Zeichenfolge 2,96 s, erstes Audio nach 1,29 s. Regressionstests decken
u. a. negative Zahlen, Dezimalkommas, Variablen, Markdown, Streaming-Piktogramme
und geschützte technische Texte ab.

Diese Einstellungen ersetzten die weiter unten dokumentierten frühen
Streaming-Profile. Kurze Antworten wurden vollständig gepuffert, bis zu 480 Zeichen
und 90 Wörter pro Abschnitt. Längere Antworten werden an Satz- oder Teilsatzgrenzen
geteilt. Abkürzungen wie `z. B.`, `d. h.` und `ggf.` werden vor der Synthese
ausgeschrieben. Emoji-Filter und dieselbe gespeicherte Smith-Referenz bleiben aktiv.

Die CUDA-Graphen erzeugen weiterhin Codec-Frames mit Abbruchmöglichkeit. Der
Audio-Decoder verarbeitet einen ganzen Abschnitt; die Rauschminderung läuft einmal
auf dessen vollständiger Wellenform. Der Browser fasst die PCM-Pakete ebenfalls zu
einem Audiopuffer pro Abschnitt zusammen. Fortschrittsereignisse erlauben den
Abbruch während der Generierung, auch vor dem ersten Audio.

Der bisherige Abschluss direkt am letzten generierten Codec-Frame konnte den
Ausklang abschneiden. Beim Pip-Text wurden im Vergleich noch etwa 60 ms Signal
hinter dem alten Ende rekonstruiert. Der Decoder erhält jetzt vier zusätzliche
Frames aus dem stationären Ende einer Sekunde encodierter Stille (320 ms).
Dies sind echte Codec-Frames vor der Decodierung, keine nachträglich angehängten
PCM-Nullen und kein neuer Modellparameter. Referenz und Sprachcodes bleiben
erhalten; entfernt werden ausschließlich die Samples der Referenz. Die 5-ms-
Ausblendung liegt dadurch am Ende des Decoder-Auslaufs statt am letzten Laut.

```env
EVA_TTS_QWEN_AUDIO_MODE=complete
EVA_TTS_QWEN_CODEC_DEVICE=cuda
EVA_TTS_QWEN_STREAM_CHUNK_SIZE=12
EVA_TTS_RESPONSE_BUFFERING=true
EVA_TTS_RESPONSE_CHUNK_MAX_CHARS=480
EVA_TTS_RESPONSE_CHUNK_MAX_WORDS=90
EVA_TTS_SENTENCE_PAUSE_MS=0
EVA_COMPANION_CHAT_NUM_GPU=12
```

Decoder und Sprachgenerierung bleiben auf der GPU. Nur der nach Erstellung des
Stimm-Prompts ungenutzte Encoder liegt im RAM. Zwölf statt zwanzig Chat-Schichten
auf der GPU schaffen Platz für die Decodierung ganzer Abschnitte. Der optionale
CPU-Decoder ist erheblich langsamer und nicht aktiv. Das Chatmodell bleibt warm
und wird laut Ollama zu 59 % CPU / 41 % GPU gehalten (Speicheraufteilung).

Aktuelle HTTP-Messung: Pip 7,60 s Audio, erstes PCM nach 3,26–3,39 s; kurze
Begrüßung 2,88 s, erstes PCM nach 1,21 s. Ein längerer Text erzeugte 19,44 s Audio
in 8,58 s. Eine identische Pip-Anfrage nach anderen Texten erzeugte bytegleiche
PCM-Daten. Der Abbruch vor dem ersten Audio gab den gemeinsamen Request-Lock
nach 0,91 s frei. Nachweise: `data/benchmarks/voice-endings/` mit `live.json`,
`diagnosis.json`, `codec-tail.json`, Vorher-/Nachher-Dateien und ASR-Ergebnissen.
Die Originalreferenz und die EVA-Grundstimme bleiben unverändert gesichert.

Die Textzuführungen `non_streaming_mode=True` und `False` wurden verglichen.
Beide gaben im Test dieselben Wörter wieder; es gab keinen belastbaren Grund,
die aktive vollständige Textkonditionierung zu ändern. Spracherkennung prüft
Verständlichkeit, aber keine vollständigen Endkonsonanten und keine Stimmwärme.
Qwen kann unabhängig von Transport und Decoder Wörter auslassen oder Stimmfarbe
variieren; der Ausklang-Fix garantiert keine fehlerfreie Synthese aller Texte.

## Frühere Umsetzung mit laufend decodierten Audiofenstern

- Separate Umgebung `.venv-qwen-fast`, mit `faster-qwen3-tts==0.5.4` und
  `qwen-tts-hf==0.1.1.post1`; die ursprünglichen Umgebungen bleiben nutzbar.
- CUDA/FP16, SDPA und beim Start vorbereitete CUDA-Graphen. Modell und
  Voice-Clone-Prompt bleiben geladen. Auf der RTX 2070 wird kein FlashAttention 2
  benötigt. Kein Quantisieren, Pitch-Shifting oder Beschleunigen der Audiodatei.
- Das Textmodell wird beim Dienststart ohne Antworttext vorgeladen. Es bleibt
  mit 20 GPU-Schichten und dem übrigen Teil im RAM geladen. Sein Laden entfällt
  damit bei längeren Gesprächspausen.
- `generate_voice_clone_streaming` liefert mit `chunk_size=8` fortlaufend PCM.
  Der vom Modell unterstützte Parameter `non_streaming_mode=True` bedeutet hier
  vollständige Textkonditionierung pro Sprachabschnitt; Audio wird trotzdem
  gestreamt. Die Qwen-Samplingvorgaben bleiben erhalten.
- Textaufbereitung und sinnvolle Satzgrenzen bleiben aktiv. Passende kurze
  Sätze werden gemeinsam zur Synthese geschickt, ohne auf die ganze Antwort zu warten.
- Die Rauschminderung läuft mit 1,5 s Kontext, einem festgehaltenen Profil je
  Abschnitt und 40 ms Überblendung. Sie erhält Samplezahl, Tempo und Tonhöhe.
  Ohne geeignetes Rauschprofil wird kein stationärer Filter erzwungen.
- Browser und Desktop empfangen 24-kHz-Mono-PCM während der Erzeugung über den
  vorhandenen authentifizierten Chatstream. Browser-Audio nutzt Web Audio;
  der Desktop QtMultimedia. Abbrechen beendet die Audioausgabe. Langsame Clients
  erhalten einen Fehler, statt unbegrenzt Server-Speicher zu belegen.

Der bisherige Datei-Export bleibt als Aufnahme und im Browser zum erneuten
Abspielen verfügbar. Der Browser spielt die Aufnahme nach erfolgreichem
Live-Audio nicht nochmals automatisch ab.

## Frühere Streaming-Konfiguration (durch den aktuellen Stand ersetzt)

```env
EVA_TTS_ENABLED=true
EVA_TTS_ENGINE=qwen3
EVA_TTS_DEVICE=cuda
EVA_TTS_QWEN_BACKEND=faster
EVA_TTS_QWEN_FAST_PYTHON=.venv-qwen-fast/bin/python
EVA_TTS_QWEN_STREAM_CHUNK_SIZE=12
EVA_TTS_QWEN_REFERENCE=data/voices/atlas_smith_reference_clean.wav
EVA_TTS_QWEN_DENOISE=true
EVA_TTS_STREAMING=true
EVA_TTS_RESPONSE_BUFFERING=false
EVA_TTS_SENTENCE_CHUNKS_ONLY=true
EVA_TTS_SENTENCE_GROUP_MIN_WORDS=12
EVA_TTS_SENTENCE_PAUSE_MS=0
EVA_LLM_NUM_GPU=0
EVA_COMPANION_NUM_GPU=0
EVA_COMPANION_CHAT_NUM_GPU=20
EVA_COMPANION_VISION_NUM_GPU=0
EVA_COMPANION_NUM_CTX=2048
EVA_COMPANION_KEEP_ALIVE=-1m
EVA_COMPANION_WARMUP=true
EVA_OLLAMA_KEEP_ALIVE=-1m
```

Auf der RTX 2070 mit 8 GB bleiben Stimme und Chat gleichzeitig geladen. Der
Desktop-Chat verwendet 20 der 36 Transformer-Schichten auf der GPU; der übrige
Teil liegt im RAM und wird auf der CPU berechnet. Die Rolleinstellungen haben
Vorrang vor `EVA_COMPANION_NUM_GPU`. Vorladen und Chat verwenden dieselbe
Schichtenzahl, sodass sie keine unterschiedlichen Modellkopien anfordern.

Das Bildmodell der Desktop-Bridge bleibt mit `num_gpu=0` auf der CPU und wird
nach 30 Sekunden ohne Nutzung entladen. Die separate Haupt-EVA, deren Router,
Reflexion und Embeddings verwenden weiterhin die CPU; dieser Hauptdienst läuft
aktuell nicht. Andere Programme können weiterhin GPU-Speicher beanspruchen.

Die Modelle werden gemeinsam auf RAM und VRAM verteilt; es gibt keinen
vollständigen Modellwechsel vor jedem Satz. Das erhält die gleichzeitige
Text- und Spracherzeugung. Der Desktop-Kontext ist auf 2048 Tokens begrenzt;
lange Gespräche können dadurch früher Kontext verlieren. Bei höherem Bedarf
`EVA_COMPANION_NUM_CTX` wieder erhöhen und die Textlatenz neu messen.

Nur einen TTS-Worker auf dieser 8-GB-GPU betreiben. Der aktuell gestartete
`eva-companion.service` besitzt den Worker. Ein zusätzlicher Hauptchat-Prozess
mit eigenem VoiceService würde eine zweite Modellkopie laden.

## Gemeinsame Nutzung von RAM und VRAM

Messung mit Qwen3 4B Q4_K_M, Kontext 2048, 160 erzeugten Tokens pro Profil.
Die Stimme blieb während der Messung auf der GPU geladen; diese Tabelle misst
die reine Texterzeugung, noch ohne gleichzeitig laufende Sprachsynthese.

| GPU-Schichten des Textmodells | Tokens pro Sekunde | Gesamtdauer Texttest |
| --- | ---: | ---: |
| 0 (bisher nur CPU) | 6,68 | 25,28 s |
| 12 | 8,84 | 19,87 s |
| 20 (aktiv) | 14,49 | 11,89 s |
| 24 | 18,66 | 9,27 s |

20 Schichten beschleunigen die gemessene Token-Erzeugung um Faktor 2,17.
Die Textausgaben sind trotz gleicher Eingaben und Sampling-Vorgaben nicht
bitgleich. Die Profile dienen dem Geschwindigkeitsvergleich bei gleicher
Tokenanzahl, nicht einer Bewertung der Antwortqualität.

24 Schichten ließen im gleichzeitigen Text-/Audio-Test nur etwa 700 MiB frei.
Deshalb wurde der Anteil auf 20 reduziert. Modellgewichte, TTS-Referenz und
Rauschminderung bleiben unverändert. Die größere Reserve ist für temporäre
Puffer der Spracherzeugung vorgesehen.

Ein echter Desktop-HTTP-Test mit demselben längeren Text und gleichzeitig
laufender Sprache ergab mit 20 Schichten:

- Vollständige Erzeugung: 16,89 statt 36,47 s mit CPU-Textmodell.
- Erstes Textstück: 0,72 statt 12,94 s; erstes PCM: 1,64 statt 13,92 s.
- 42 Audio-Ereignisse, 18,2 s Aufnahme, keine Audio- oder Speicherfehler.
- Höchste gemessene GPU-Belegung: 6828 MiB; mindestens 959 MiB frei.
- Die erzeugten PCM-Daten sind bytegleich mit dem CPU-Textmodell-Vergleich.
  SHA256 beider WAV-Dateien:
  `36799774c9334b2bae1c1f39a497796e85b3465148906cbb016a63748b3e2408`.

Ollama meldet für das Textmodell 41 % CPU / 59 % GPU. Diese Angabe ist die
Speicheraufteilung laut Laufzeit, keine Messung des Anteils an der Rechenzeit.
Die Zeiten enthalten Modell-Prefill, Texterzeugung, TTS und Übertragung;
es sind Einzelmessungen ohne andere gleichzeitige Chat-Anfragen.

Die laufende Desktop-Bridge verwendet zwei dauerhaft geladene Hauptmodelle:

| Modell | Aufgabe | Speicher |
| --- | --- | --- |
| Qwen3 4B Instruct Q4_K_M | Chat | RAM und VRAM |
| Qwen3-TTS 12Hz 1.7B Base | Smith-Stimme | VRAM |
| Qwen3-VL 2B Instruct Q4_K_M | Bildschirmfragen | RAM, nur bei Bedarf |

Ohne Bildschirmfrage sind zwei Modelle geladen, mit Bildmodell vorübergehend
bis zu drei. Geladen bedeutet nicht, dass ständig gerechnet wird. Text und
Stimme können während einer Antwort gleichzeitig rechnen. Weitere auf der
Festplatte vorhandene Ollama-Modelle sind nicht automatisch aktiv.

Nachweise: `data/benchmarks/gpu-sharing/profiles.json`, `profile-20.json`,
`cpu-live.json`, `hybrid-live.json` (24 Schichten) und `hybrid-20-live.json`.
`tools/voice_gpu_sharing_benchmark.py` misst explizite Schichtenzahlen und stellt
anschließend die konfigurierte Aufteilung wieder her. Während dieses manuellen
Tests keine anderen Chat-Anfragen senden, da die Modellaufteilung geändert wird.
`/desktop/status` zeigt die konfigurierten Chat- und Vision-Schichtenzahlen an.
Die tatsächliche Speicheraufteilung lässt sich mit `ollama ps` kontrollieren.

## Qualitätskorrektur nach dem Streaming-Test

Der Nutzer meldete hörbares Rauschen, abrupte Satzübergänge, schwankenden Klang
und ein zusätzliches „Enjoy“ nach Emojis. Diese Probleme wurden nicht durch
die früheren Geschwindigkeits- und Textprüfungen ausgeschlossen.

- Emojis, ZWJ-Sequenzen, Hautfarben, Flaggen und Variationszeichen werden vor der
  Synthese entfernt. Keycap-Ziffern werden als Ziffern erhalten. Ein leerer oder
  rein dekorativer Rest startet keine zusätzliche Synthese. Die Textansicht
  behält Emojis. Reine Emoji-Eingaben im Vorlesemodus erhalten einen klaren Fehler.
- Kurze benachbarte Sätze werden bis zu mindestens zwölf Wörtern gemeinsam
  konditioniert. Ein kurzer abschließender Text wird trotzdem vollständig
  ausgegeben. Der bisherige künstliche 100-ms-Abstand zwischen Aufträgen ist
  abgeschaltet; Satzzeichen innerhalb eines Auftrags steuert das Modell selbst.
- Die originale 6-s-Referenz wurde in eine gesonderte Kopie mit identischer
  Samplezahl bereinigt: ausgewählter leiser Abschnitt −13,57 dB, kräftigere
  Sprachstellen −0,25 dB, Wellenformkorrelation 0,997313. Kein Pitch-Shifting,
  Zeitstrecken oder Überschreiben der Originalaufnahme.
- Die Ausgabe verwendet ein festes Rauschprofil pro Sprachabschnitt und 1,5 s
  Kontext statt eines neu geschätzten, teilweise übersprungenen Filters pro
  Audiopaket. Ein begrenzter Anfangspuffer sucht ein geeignetes Rauschprofil.
  Profil und Filter bleiben danach für den Abschnitt konstant. Fünf Millisekunden
  Ein-/Ausblendung vermeiden harte Wellenformkanten; keine Samples werden entfernt.
- Codec-Pakete wurden von acht auf zwölf Frames vergrößert. Die GPU-Laufzeit,
  Referenzsprache, Modellrevision und Samplingvorgaben bleiben gleich.

Vorher-/Nachher-Test mit identischem Text und einem Emoji am Ende: Die alte
Ausgabe enthielt laut Whisper-base zusätzlich „Enoy!“; die neue Ausgabe enthält
exakt die vorgesehenen Wörter. Der 10-%-Quantilpegel der 20-ms-Fenster sank von
−52,51 auf −66,86 dBFS. Dies ist eine Messung des leisen Pegelbereichs, keine
separate reine Rauschmessung. Beide Aufnahmen haben keine übersteuerten Samples.

Die drei ursprünglichen Testtexte wurden erneut erzeugt und jeweils wortgetreu
erkannt. Dauer 2,56 / 4,24 / 4,40 s. Zwei identische Begrüßungsanfragen ergaben
bytegleiche PCM-Daten. Das belegt Wiederholbarkeit dieses Tests, nicht identische
Klangfarbe über sämtliche möglichen Texte. Hörvergleich bleibt erforderlich.
Das erste Audiostück lag bei etwa 1,0–1,1 s; die vollständige Generierung dauerte
1,4 / 2,2 / 2,2 s. Die Qualitätspufferung erhöht die Startlatenz gegenüber dem
früheren 0,5-s-Profil.

Nachweise: `data/benchmarks/voice-quality-fix/`, einschließlich `before.wav`,
`after.wav`, `validation.json`, `samples.json`, `samples-validation.json` und
der neuen kombinierten `hoerprobe.wav`. Die bereinigte Referenz hat ein eigenes
Provenienzmanifest `data/voices/atlas_smith_reference_clean.json`.

EVA bleibt der Name des Gesamtsystems. Smith bezeichnet das aktive Stimmprofil,
keinen neuen Systemnamen. Diese Trennung steht auch in den Gesprächsvorgaben.

## Frühere Geschwindigkeitsmessung am 15.11.2026

RTX 2070, Ryzen 3600X, VM mit 10 logischen CPUs. Gleicher Text wie im bestätigten
20-Sekunden-CPU-Test, eine zusammenhängende Synthese inklusive Rauschminderung
und WAV-Export:

| Messung | CPU, bisher | CUDA mit Graphen |
| --- | ---: | ---: |
| Vollständige Erzeugung | 234,94 s | 9,26 s |
| Erstes PCM nach Übergabe des Texts | nach vollständiger Synthese | 0,49 s |
| Dauer der erzeugten Aufnahme | 20,88 s | 18,48 s |
| Audio-Ereignisse | gepuffert | 30 |
| Spitzenbelegung durch PyTorch | – | 4491 MiB |
| Kaltstart einschließlich Vorbereitung | – | 14,01 s |

Die gemessene Gesamtdauer sank um Faktor 25,38. Die tatsächliche Aufnahme ist
etwas kürzer: FP16 und der andere Generierungsablauf erzeugen trotz gleicher
Referenz und Samplingvorgaben keine bitgleiche Aussprache. Das ist keine
nachträgliche Zeitstreckung. Whisper-base erkennt 58 von 59 Wörtern exakt;
„erinnere“ wird als „erinner“ erkannt (WER 1,69 %). Kein Clipping. ASR bewertet
Verständlichkeit, nicht Wärme oder subjektive Stimmähnlichkeit.

Ein zusätzlicher echter HTTP-Test gegen die aktivierte Desktop-Bridge mit
„Die Verbindung steht. Wir können anfangen.“ ergab erstes Textstück nach
0,19 s, erstes PCM nach 1,49 s und Abschluss der Generierung nach 3,28 s.
Dabei kamen sieben Audio-Ereignisse an, ohne Audiofehler. Diese Werte enthalten
Texterzeugung und Netzwerkübertragung, aber keine Messung am Lautsprecher.
Vor der Ergänzung des Vorladens dauerte allein ein kaltes Laden des CPU-Textmodells
bei einem weiteren Test rund 14 s. Diese einmalige Arbeit erfolgt nun beim
Dienststart. Die 14,01 s in der Tabelle messen nur den TTS-Start.

Prüfungen: Gesamtsuite 161 Tests, davon acht ohne optionale Audio-Abhängigkeiten
übersprungen; zusätzlich neun Audio-/Engine-Tests in der schnellen TTS-Umgebung.
Nach Anpassungen an Transport und Vorladen wurden die betroffenen Tests erneut
ausgeführt. Qt-Puffer und frühe Übergabe an die Wiedergabe sind eingeschlossen;
Ruff sowie die JavaScript-Syntaxprüfung bestanden.

Nachweise und Hörproben:

- `data/benchmarks/smith-fast/benchmark.json` und `hoerprobe.wav`
- `data/benchmarks/smith-fast/validation.json`
- `data/benchmarks/smith-fast/bridge-test.json` und `bridge-test.wav`
- `data/benchmarks/smith-fast/settings-before.json`: frühere Werte der geänderten
  Performance-Einstellungen, ohne Zugangsdaten.

## Installation und Rückfalloption

Für diese Installation bereits ausgeführt:

```bash
python3 -m venv .venv-qwen-fast
.venv-qwen-fast/bin/python -m pip install torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu124
.venv-qwen-fast/bin/python -m pip install -r requirements-qwen-fast.txt
```

Der Modell-Snapshot muss wie bisher im lokalen Hugging-Face-Cache liegen.
Beim normalen Start erfolgen keine Modell-Downloads. Fehlendes CUDA oder eine
fehlende schnelle Umgebung werden ausdrücklich als Fehler gemeldet.

Für einen erneuten isolierten Geschwindigkeitstest zunächst die laufende Bridge
beenden, damit der Test nicht ein zweites Modell auf dieselbe GPU lädt:

```bash
systemctl --user stop eva-companion.service
.venv/bin/python -m tools.voice_speed_benchmark
systemctl --user start eva-companion.service
```

Rückkehr zur vorherigen CPU-Laufzeit: `EVA_TTS_QWEN_BACKEND=standard`,
`EVA_TTS_DEVICE=cpu`, `EVA_TTS_RESPONSE_BUFFERING=true` setzen und den Dienst
neu starten. Die Standardlaufzeit verwendet `.venv-qwen-tts`; sie liefert Audio
erst nach der vollständigen Synthese eines Textabschnitts.

Das neue Windows-Paket liegt in `dist/EVA-Windows.zip`. Auf dem Windows-PC
entpacken und die bisherige EVA-App beenden, bevor die aktualisierte App gestartet
wird. Die Einstellung „Stimme abspielen“ ist standardmäßig aktiv. Die Qt-Tests
prüfen Transport, Puffer und frühe Übergabe an die Wiedergabe unter Linux ohne
Bildschirm. Eine reale Windows-Soundkarte wurde hier nicht getestet.

Quellen zur verwendeten Schnittstelle:
[faster-qwen3-tts](https://github.com/andimarafioti/faster-qwen3-tts),
[Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS).
