# Qwen 1.7B: Q8 im Live-Test

Q8 ist auf ausdrücklichen Wunsch als aktive EVA-Sprachausgabe eingeschaltet.
Eigene Texte, echte Chatantworten und der Desktop verwenden denselben dauerhaft
geladenen Qwen3-TTS 12Hz 1.7B Base mit Q8-Talker, BF16-Codec und unveränderter
Smith-Referenz. Die ursprüngliche EVA-Grundstimme und die bisherige
Torch-/FP16-Umgebung bleiben erhalten. Die Vergleichsseiten spielen weiterhin
gespeicherte Aufnahmen ab und schalten keine Modelle um.

## Aktive Konfiguration und Rückkehr

```env
EVA_TTS_ENGINE=qwen3
EVA_TTS_QWEN_BACKEND=ggml
EVA_TTS_QWEN_GGML_PYTHON=.venv-qwen-ggml/bin/python
EVA_TTS_QWEN_GGML_MODEL_DIR=data/models/qwen-gguf
EVA_TTS_QWEN_GGML_REFERENCE_CACHE=voice/cache/qwen-ggml
EVA_TTS_QWEN_GGML_VARIANT=q8
EVA_TTS_QWEN_AUDIO_MODE=complete
EVA_TTS_RESPONSE_BUFFERING=true
```

Zum Rückwechsel in `.env` lediglich `EVA_TTS_QWEN_BACKEND=faster` setzen und
`systemctl --user restart eva-companion.service` ausführen. Die bisherigen
Faster-Qwen-Einstellungen sind erhalten; die GGML-Variablen werden dort
ignoriert. Die zuvor geltenden Werte der geänderten Backend-Schlüssel stehen
ohne Zugangsdaten in `data/benchmarks/qwen-q8-live/settings-before.json`.

Der Live-Referenzcache liegt unabhängig von den Testaufnahmen unter
`voice/cache/qwen-ggml`. Sprechervektor und Referenzcodes wurden unverändert aus
der BF16-Extraktion des Vergleichs übernommen. Beim Start werden Referenz- und
Transkripthash geprüft; Q8 lädt kein zweites BF16-TTS-Modell nach. Die Text-KI
bleibt während des Live-Betriebs im Grafikspeicher.

Nach dem ersten Q8-Live-Test ist nun ein neuer Versuch mit zusammenhängenden
Satzgruppen aktiv: mindestens zwei Sätze und ungefähr 20 Wörter, spätestens
nach drei bestätigten Sätzen. Chat kann so sprechen, während weiterer Text
entsteht. Das direkte Vorlesen bleibt zusammenhängend. Nachbearbeitung,
Textnormalisierung und Bluetooth-Startpuffer bleiben erhalten. Einstellungen,
Messungen und Rückwechsel: [QWEN_GROUPED_SPEECH.md](QWEN_GROUPED_SPEECH.md).

## Prüfung des ersten Live-Betriebs mit vollständigem Antwortpuffer

Reale HTTP-Aufträge über `/api/tts`, `/api/chat` und `/desktop/chat` prüften
neue Texte, Wiederholungen, Abkürzungen, Rechenzeichen, Temperaturen, Emojis und
lange Antworten. Ollama blieb dabei geladen. Ein Text mit zwei Abschnitten
erzeugte 36,56 Sekunden vollständiges Audio in 9,21 Sekunden; erstmals lagen
Audiodaten nach 5,37 Sekunden vor. Die Aufteilung ist weiterhin hörbar zu prüfen,
denn getrennt erzeugte Abschnitte garantieren keine identische Stimmfarbe.

| Live-Auftrag | Erstes Audio beim HTTP-Client | Gesamte Audiodauer |
| --- | ---: | ---: |
| Neue kurze Eingabe | 0,72 s | 2,40 s |
| Rechenzeichen und Temperatur | 1,43 s | 6,08 s |
| Pip-Text | 1,83 s | 7,68 s |
| Längerer Text, ein Abschnitt | 3,88 s | 17,04 s |

Eine echte kurze Chatantwort benötigte 5,95 Sekunden bis zum ersten Audio,
davon 0,82 Sekunden für TTS. Die technische Chatantwort benötigte 12,88 Sekunden
bis zum ersten Audio und insgesamt 3,60 Sekunden TTS für mehrere Abschnitte.
Die Werte sind einzelne Messungen, keine garantierten Latenzen. Die Oberfläche
zeigt **Erzeugung** als Summe der TTS-Zeiten und **Bis zum ersten Audio** als
Wartezeit einschließlich Texterzeugung. Der Bluetooth-Startpuffer kommt bei der
hörbaren Ausgabe hinzu.

Die Begrüßung war bytegleich zur vorbereiteten Q8-Probe und bei Wiederholung
nach anderen Texten erneut bytegleich. Ein Abbruch während nativer Synthese
gab den Server nach 0,53 Sekunden frei; der unmittelbar folgende Auftrag
funktionierte ohne alte Audiodaten. Beobachtete GPU-Belegung nach langem Text:
rund 5000 MiB für Q8 und 1236 MiB für das vorhandene Ollama-Textmodell.

Whisper-base auf CPU erkannte die neun reinen Vorlesetests einschließlich
Schlusswörtern. Darunter wurden „Grad Celsius“, „Prozent“, „plus“, „gleich“,
„zum Beispiel“ und „Das heißt“ erkannt; kein gesprochenes „enjoy“ für das Emoji.
Diese Prüfung bewertet Verständlichkeit und Vollständigkeit, nicht Wärme oder
Stimmähnlichkeit. WAV-Dateien und Messungen: `data/benchmarks/qwen-q8-live/`.

Auch die vier tatsächlich erzeugten Chat-/Desktop-Antworten wurden mit ihren
Schlusswörtern erkannt. Im kurzen Chat steht in der Transkription „aufpassen“
statt „aufpassend“; eine automatische Erkennung ersetzt keinen Hörtest.

Der reale Chromium-Test prüfte Modellkennzeichnung, zwei eigene Texte,
WAV-Download, Lautstärke, manuelle Wiedergabe, Stopp während der Generierung und
eine anschließende echte Chatantwort. Alle PCM-Samples erreichten den
Audiokontext vollständig und unverändert bis auf den vorgesehenen Pegel.
Ein geteilter Audiokontext, stiller Primer und genau ein 500-ms-Startschutz
pro gesprochener Antwort bleiben erhalten. Bei 390 px kein horizontaler
Überlauf; keine JavaScript-Seitenfehler. Browserbericht, Downloads und
Screenshots liegen in `data/benchmarks/qwen-q8-live/browser/`.

Die Python-Suites für Worker, Konfiguration, Transport, Web-API und Textpipeline
bestanden; zwei optionale Audiotests wurden übersprungen. Ein zusätzlicher
Regressionstest bestätigt, dass TTS-Zeiten über alle aktuellen Abschnitte
summiert werden und verspätete Ereignisse abgebrochener Aufträge weder Zeiten
noch Audiolänge verfälschen. Fünf Tests in der
nativen Umgebung prüfen zusätzlich den GGML-Adapter einschließlich Abbruch
und Freigabe nativer Audiodaten; vier Browser-Player-Tests bestanden.

## Vorbereiteter Variantenvergleich

Die Seite **http://192.168.2.15:8766/quantisierung** verwendet denselben Aufbau
und Web-Token wie der bisherige Vergleich. Standardmäßig stehen **Ohne
Quantisierung (FP16)** und **Mit Quantisierung (Q8)** gegenüber. Die Schaltflächen
**Kurze Antwort** und **Lange Antwort** wählen Fehleranalyse beziehungsweise den
längeren durchgehenden Text. Eine Tabelle zeigt beide Erzeugungszeiten zugleich;
in den Audiokarten stehen Erzeugungszeit und Audiodauer getrennt.

Die Startseite verlinkt direkt auf `/quantisierung?text=kurz` und
`/quantisierung?text=lang`. Die Zeiten stammen aus dem gespeicherten
Testdurchlauf, nicht aus dem aktuellen Laden oder Abspielen der Dateien. Es
werden beim Seitenaufruf keine neuen Modelle geladen oder Synthesen gestartet.

Mit **Erweiterter Vergleich** bleiben alle vier Varianten und sechs Texte
verfügbar:

- **Qwen · Original:** Aufnahme über den damals aktiven Torch-/CUDA-Graph-
  VoiceService mit FP16.
- **C++ · BF16:** Kontrollausgabe der neuen Laufzeit ohne Integer-Quantisierung.
- **Qwen · Q8:** Talker und Code-Predictor als `Q8_0`.
- **Qwen · Q4:** dieselben Komponenten als `Q4_K_M`.

Die direkte Kurz-/Lang-Übersicht zeigt für den bisherigen Testdurchlauf:

| Antwort | Ohne Quantisierung | Mit Q8 |
| --- | ---: | ---: |
| Kurz: Fehleranalyse | 2,04 s | 1,00 s |
| Lang: durchgehender Text | 7,24 s | 3,86 s |

Alle drei nativen Varianten verwenden denselben **BF16-Codec**, nicht die
quantisierten Codec-Dateien des Modell-Repositories. Die Stimmreferenz wird
einmal mit BF16 extrahiert und als gemeinsame Sprecher- und RVQ-Daten für alle
drei Varianten gespeichert. So werden Änderungen der Referenzextraktion und
des Audiodecoders aus dem Quantisierungsvergleich herausgehalten.

Die ursprüngliche 12,4635-s-Smith-Aufnahme wird ohne zusätzliche Referenzpause
verwendet. Originalaufnahme, EVA-Grundstimme und bisherige Referenzen bleiben
unverändert. Die gemeinsame deutsche Textaufbereitung, spektrale Rauschminderung
und äußere 5-ms-Blenden entsprechen dem aktiven Qwen-Pfad. Es wird keine
Tonhöhen- oder Tempoänderung und kein Abschneiden von Audiosamples angewendet.
Zusätzlich bleiben native Float-WAVs vor der Rauschminderung archiviert.

## Laufzeit und Dateien

- Eigene Umgebung `.venv-qwen-ggml` mit
  [requirements-qwen-ggml.txt](../requirements-qwen-ggml.txt); kein zusätzlicher
  Torch-Download oder Eingriff in die bisherige Qwen-Umgebung.
- Wrapper `qwentts-cpp-python==0.5.0+cu124`, ABI v5, nativer Code
  `6fae92914045cd83364d2845ceaa0f7969727319`.
- Gepinntes CUDA-12.4-Wheel aus
  `andito/qwentts-cpp-python-wheels`, Revision
  `c7d8345b0ec4773a64976f322bcd0947d81a205a`.
- Modell-Konvertierungen aus
  <https://huggingface.co/Serveurperso/Qwen3-TTS-GGUF>, Revision
  `b7ee2e8c7459c3bea99da23e3d178125a7d1713c`, unter `data/models/qwen-gguf`.
  Grundlage laut Modellkarte: `Qwen/Qwen3-TTS-12Hz-1.7B-Base`.
  Es handelt sich um vorliegende Community-Konvertierungen, keine selbst
  bitweise gegen den bisherigen Safetensors-Snapshot geprüfte Konvertierung.
- Talker-Dateigrößen: BF16 3.876.199.616 Byte, Q8 2.079.448.256 Byte,
  Q4 1.219.245.248 Byte. Gemeinsamer BF16-Codec: 358.980.384 Byte.
  Dateigrößen sind keine vollständige VRAM-Messung.
- Bibliothekspfade der vorhandenen CUDA-12.4-Laufzeit werden beim Start des
  Testprozesses über `LD_LIBRARY_PATH` eingebunden. `GGML_BACKEND=CUDA0`
  erzwingt die GPU; ein stiller CPU-Rückfall wird nicht akzeptiert.

Manifest, Wheel-Prüfsumme, Paketliste und Modellmetadaten liegen unter
`data/benchmarks/qwen-quantized/{setup,model-files}.json` und
`runtime-freeze.txt`.

## Tatsächlich verwendete Schnittstelle

`voice/ggml_qwen_engine.py` verwendet direkt `QwenTTS`, `extract_voice_ref`
und `synthesize` aus dem geprüften Wrapper. Im Live-Worker wird dieselbe
gepufferte C-Funktion `qt_synthesize` mit dem dokumentierten ABI-v5-Feld
`QtTTSParams.cancel` aufgerufen. Der öffentliche Python-Aufruf `synthesize`
bietet in Version 0.5.0 keinen Abbruchparameter; der Adapter ergänzt daher
gezielt den nativen Callback über die gepinnte interne Bindung. Dadurch bleiben
Decoder und PCM-Ausgabe gegenüber der Hörprobe gleich, während Stopp die
laufende GPU-Synthese beenden kann. Der Callback meldet auch Fortschritt an den
Server; native Audiodaten werden bei Erfolg, Abbruch und Fehler freigegeben.
Ein Wrapper-Upgrade muss wegen dieser internen Bindung erneut geprüft werden.

Der höherliegende Faster-Qwen-
Adapter reicht in der installierten Version nicht alle benötigten Optionen
weiter, insbesondere nicht den Seed. Die native API bietet diese Optionen.

Beibehaltene Samplingwerte des aktiven schnellen Torch-Pfads: Seed 42,
Temperatur 0,9, Top-k 50, Top-p 1,0 und Wiederholungsstrafe 1,05. Der
Subtalker verwendet ebenfalls Sampling mit 0,9 / 50 / 1,0. Diese Werte sind
die tatsächlich im schnellen Qwen-Pfad verwendeten Werte; die älteren
XTTS-Umgebungsvariablen steuern diesen Pfad nicht.

Der native Modellstart verwendet `use_fa=True`, `clamp_fp16=False` und den
Herstellerstandard `codec_chunk_sec=24.0`. Die GGML-Flash-Kernel sind nicht
das PyTorch-Paket FlashAttention 2. Pro Ausgabe sind maximal 768 Tokens
zugelassen. Leeres, nicht endliches oder stummes Audio sowie Ausgaben an der
Längengrenze werden als Fehler behandelt.

Identische Seeds sind zwischen Torch und C++ keine Garantie für identische
Zufallsfolgen oder Audiodateien. Auch die Prompt-Anordnung und der Decoder-
Abschluss unterscheiden sich zwischen den Laufzeiten. Deshalb ist BF16
als eigene C++-Kontrolle neben dem bisherigen Original enthalten. Subjektive
Klangunterschiede dürfen nicht pauschal der Quantisierung zugeschrieben werden.

## Erzeugung und Bereitstellung

Bei gestopptem EVA-Dienst nacheinander, damit nicht mehrere TTS-Modelle um
denselben GPU-Speicher konkurrieren:

```bash
HF_HUB_OFFLINE=1 PYTHONPATH=. .venv-qwen-ggml/bin/python -m tools.qwen_quantized_samples --variant bf16
HF_HUB_OFFLINE=1 PYTHONPATH=. .venv-qwen-ggml/bin/python -m tools.qwen_quantized_samples --variant q8
HF_HUB_OFFLINE=1 PYTHONPATH=. .venv-qwen-ggml/bin/python -m tools.qwen_quantized_samples --variant q4
```

`--smoke` erzeugt nur die Begrüßung nach einem Aufwärmlauf. BF16 muss zuerst
ausgeführt werden, damit die gemeinsame Referenz unter `reference/` bereitliegt.
Jede Variante läuft in einem eigenen Prozess; der Kontext wird auch bei einem
Python-Fehler geschlossen. Der für diesen Versuch verwendete Steuerprozess
startet `eva-companion.service` in einem `finally`-Block wieder.

Nach erfolgreichen Aufnahmen erstellt dieses Werkzeug den Vergleichskatalog:

```bash
PYTHONPATH=. .venv/bin/python -m tools.qwen_quantization_catalogue
```

`/api/qwen-quantization` und `/api/qwen-quantization/{model}/{sample}` benötigen
den Web-Token. Nur die vier festen Modellkennungen und sechs zugelassenen
Testtexte sind erreichbar; Referenzdaten und rohe Diagnoseausgaben werden
nicht ausgeliefert. Die bisherige Vergleichsseite bleibt erhalten.

Die Seite zeigt Erzeugungszeiten nach dem Aufwärmen und die jeweilige
Audiodauer. Beim Original ist die Übertragung über die lokale API enthalten,
bei den C++-Varianten wird Synthese einschließlich gleicher Nachbearbeitung
gemessen. Die Zeiten sind deshalb keine isolierte Kernel-Messung und keine
Bluetooth-Lautsprechermessung. Jeder Text wird einmal pro Variante gemessen;
der Versuch ist kein statistisch abgesicherter Leistungstest.

Herstellerquellen:
[Wrapper](https://github.com/andimarafioti/qwentts-cpp-python),
[GGML-Backend](https://github.com/andimarafioti/faster-qwen3-tts/blob/main/docs/ggml-backend.md),
[native Laufzeit](https://github.com/ServeurpersoCom/qwentts.cpp).

## Ergebnisse des vorherigen isolierten Vergleichs

Die native Laufzeit erkannte die RTX 2070 mit Compute Capability 7.5 und nutzte
`CUDA0`. Im ersten BF16-Durchlauf mit geladenem Ollama-Textmodell gelangen die
drei kurzen Proben. Beim Pip-Text scheiterte eine zusätzliche Decoder-Allokation
von rund 1318 MiB am freien GPU-Speicher. Dieser Lauf wurde unter
`bf16-with-text-model/` archiviert. Für den vollständigen Vergleich wurde das
Textmodell vorübergehend über Ollamas `keep_alive=0` entladen. Alle nativen
Varianten wurden danach unter derselben isolierten Bedingung getestet.

Nach diesem Vergleich wurde der normale EVA-Dienst mit der bisherigen Qwen-Stimme
gestartet; dessen Textmodell wurde wieder vorgeladen. Die 24 Hörproben sind
statische Dateien und laden beim Anhören keine zusätzlichen Modelle. Erst der
oben dokumentierte nächste Schritt aktiviert Q8 für Live-Texte.

| Text | Bisheriges FP16 | C++ BF16 | C++ Q8 | C++ Q4 |
| --- | ---: | ---: | ---: | ---: |
| Begrüßung | 1,96 s | 1,52 s | 0,63 s | 0,64 s |
| Fehleranalyse | 2,04 s | 1,64 s | 1,00 s | 0,97 s |
| Trockener Humor | 1,96 s | 1,44 s | 1,10 s | 0,98 s |
| Pip | 3,42 s | 2,78 s | 1,80 s | 1,68 s |
| Rechnen und Temperaturen | 5,76 s | 4,51 s | 3,02 s | 2,92 s |
| Längere Antwort | 7,24 s | 6,12 s | 3,86 s | 3,13 s |

Die Tabelle zeigt Erzeugungszeiten einschließlich der beschriebenen
Nachbearbeitung. Die erzeugte Audiodauer ist unterschiedlich: beim längeren Text
16,16 / 18,24 / 17,04 / 16,80 Sekunden. Entsprechend liegen die Verhältnisse
Erzeugungszeit zu Audiodauer dort bei ungefähr 0,448 / 0,335 / 0,226 / 0,186.
Die Zeitersparnis gegenüber dem Original enthält auch den Laufzeitwechsel;
der Vergleich BF16 zu Q8/Q4 innerhalb von C++ grenzt diesen Einfluss ein.
Das sind Messungen eines einzelnen Laufs pro Text, keine garantierten
Latenzen einer zukünftigen Live-Integration mit gleichzeitig arbeitender Text-KI.

Whisper-base auf CPU transkribierte alle 24 Dateien bis zu den vorgesehenen
Schlusswörtern. Bei Q4 steht beim Pip-Text „Alken“ statt „alten“; „25 Prozent“
wurde als „5 und 20%“ transkribiert. Letzteres kann auch die Schreibweise der
deutschen Zahl durch ASR widerspiegeln. Beim Original steht einmal „droch“
statt „roch“, bei BF16 wurde „Luftroch“ zusammengeschrieben. Die drei kurzen
Standardsätze wurden bei allen Varianten vollständig erkannt. Das ist eine
Prüfung auf Verständlichkeit, kein Nachweis unveränderter Stimmfarbe oder Wärme.
Alle Dateien haben endliche Samples und keine digitale Übersteuerung.

Der reale Chromium-Test bestätigte alle 24 Dateien bytegleich zu ihren
Prüfsummen, vier Modellkarten und sechs Textgruppen, die Abspielfolge
Original/BF16/Q8/Q4, Einzelwiedergabe, Stopp, Abbruch beim Textwechsel,
Lautstärke/Pegelabgleich, WAV-Download, Anmeldung und Navigation zwischen
Stimmstudio, Modellvergleich und Quantisierung. Alle erzeugten Blob-URLs wurden
beim Abmelden freigegeben. Bei 390 px Breite kein horizontaler Überlauf;
keine JavaScript-Seitenfehler. Drei native Adaptertests und 18 API-/
Transporttests bestanden; JavaScript-Syntaxprüfung bestanden.

Nachweise unter `data/benchmarks/qwen-quantized/`: `validation.json`, `asr.json`,
die einzelnen Varianten mit `samples.json` und WAV-Dateien sowie unter
`comparison/` Katalog, Browserbericht, Desktop-/Mobil-Screenshots und Download.

Die vereinfachte Ansicht wurde zusätzlich in Chromium geprüft: Direktlinks von
der Startseite für kurze und lange Antworten, korrekte Messwerte in Tabelle
und Audiokarten, Abspielfolge der beiden Varianten, Stopp, bytegleicher
Q8-Download, Wechsel zum erweiterten Vergleich und Rückkehr zum bisherigen
Dreimodell-Vergleich. Bei 390 px Breite sind Tabellenköpfe und Seite ohne
Überlauf. Keine JavaScript-Seitenfehler. Nachweise:
`data/benchmarks/qwen-quantized/simple-comparison/{browser.json,desktop.png,mobile.png}`.
