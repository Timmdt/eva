# EVA Voice: lokale Sprachausgabe

Aktueller Betrieb auf RTX 2070: [CUDA-Beschleunigung und Live-Audio](VOICE_PERFORMANCE.md).
Qwen läuft mit FP16 und CUDA-Graphen; Browser und Desktop empfangen PCM während
der Generierung. Die folgenden XTTS- und CPU-Messungen sind historische Vergleiche.

Aktives Stimm- und Gesprächsprofil: [Smith](SMITH_VOICE.md), mit Qwen3-TTS Base und
gespeicherter neuer Referenzstimme. Die folgende XTTS-Dokumentation beschreibt den
weiterhin verfügbaren früheren Engine-Pfad für die gesicherte EVA-Grundstimme.
Die alten XTTS-Hörproben wurden auf Wunsch gelöscht; die ursprüngliche
EVA-Referenz ist unter `data/voices/eva-original/` zusätzlich gesichert.

EVA kann XTTS v2 vollständig lokal verwenden. Das Hauptprogramm bleibt in `.venv`,
während `coqui-tts` und CUDA isoliert in `.venv-xtts` liegen. Ein persistenter
Worker lädt XTTS, Stimme und Speaker-Conditioning einmal und bleibt danach aktiv.
Es gibt keine Cloud-TTS-API und keinen extern erreichbaren Voice-Port.

## Architektur

```text
Ollama stream=True
  ├─ vollständiger Antwortpuffer → History / Memory
  └─ sichtbare Token → SpeechChunker → XTTS-Worker
                                      → PCM-Audiochunks
                                      → Audio-Queue → ALSA/aplay oder Datei
```

Das Standardprofil puffert die vollständige Antwort. Kurze Antworten werden
zusammenhängend synthetisiert, damit XTTS den Kontext über Satzgrenzen behält.
Längere Antworten werden bevorzugt an Satzenden, danach an Komma, Semikolon oder
Doppelpunkt geteilt. Erst wenn das nicht ausreicht, wird zwischen Wörtern getrennt.
URLs, Markdown-Tabellen und Codeblöcke werden vor der Synthese bereinigt.
`VoiceService.stop()` verwirft ausstehende Text- und Audiochunks und beendet die
aktuelle Wiedergabe. Optionales Token- und Audio-Streaming bleibt verfügbar.

## Gesprächsstil: Smith

Smith aus Atlas ist das einzige Stilvorbild: geduldig, persönlich, warm und
zugewandt, mit freundlichem trockenem Humor. Die gemeinsame Vorgabe in
`voice/persona.py` gilt für Hauptgespräch und Startnachricht; der separate
Desktop-Chat erhält dieselbe Ausrichtung. Details zur Stimme und Aktivierung
stehen in [SMITH_VOICE.md](SMITH_VOICE.md).

Ohne Sprecherwahl verwendet das Profil die konfigurierte Referenzstimme. Es fügt
keine Filter, Tonhöhenverschiebung, Hall oder Vocoder hinzu. `speed=1.0` vermeidet
die bisherige zeitliche Streckung. Sampling bleibt bei den vorhandenen Werten
`temperature=0.62`, `top_k=40`, `top_p=0.78`, `repetition_penalty=5.0`, `seed=42`;
das sind Samplingparameter, keine Regler für Wärme oder Persönlichkeit.
Der bisher optionale heuristische Beschnitt von Endgeräuschen ist im Profil aus,
damit kurze, leise Wortenden nicht versehentlich abgeschnitten werden.

Innerhalb eines Abschnitts erzeugt XTTS die Pausen anhand der Zeichensetzung.
Nur zwischen getrennt synthetisierten Abschnitten kommen 100 ms nach Satzenden
oder 50 ms nach Teilsatzgrenzen hinzu. Diese Werte sind zusätzliche Stille,
keine exakte Gesamtdauer der vom Modell erzeugten Pause. Es gibt keine zusätzliche
Schlusspause oder Pause bei einer rein längenbedingten Trennung. Überschriften,
Listen und Absätze erhalten bei Bedarf Satzzeichen; Abkürzungen wie „z. B.“,
Datumsangaben wie „3. Oktober“ und deutsche Schlussanführungszeichen werden bei
der Segmentierung berücksichtigt. Wiederholte Ausrufezeichen und künstliche
Auslassungspausen werden für die Ausgabe normalisiert.

### Konkrete Modellgrenzen

Geprüft mit installiertem `coqui-tts 0.27.4`, `torch 2.6.0+cu124` und
`transformers 4.57.6`: `inference`/`inference_stream` unterstützen die im Worker
übergebenen Sampling-, Geschwindigkeits- und Segmentierungsparameter. Die
[XTTS-Dokumentation](https://coqui-tts.readthedocs.io/en/latest/models/xtts.html#inference-parameters)
beschreibt diese Schnittstelle; maßgeblich ist der installierte Quellcode.

Diese Anbindung hat keinen Stilprompt, keine SSML-Auswertung und keine expliziten
Regler für Emotion, Tonhöhenverlauf oder Wortbetonung. Natürlichkeit, Timbre und
Akzent hängen wesentlich von Referenz und Modell ab. Eine warme neue Stimme lässt
sich daher nicht allein durch eine Figurenbeschreibung herstellen; dafür wäre
eine passende saubere deutsche Referenz oder ein Modell mit expliziter
Stilsteuerung nötig. Eine akzentfreie, durchgehend menschliche Wiedergabe ist mit
XTTS nicht garantiert.

### Weibliche und männliche Stimme vergleichen

Die bisherige weibliche Stimme kommt aus `data/voices/eva-qwen-reference.wav`.
Als männlicher Kandidat steht das mit XTTS ausgelieferte Profil **Damjan Chapman**
bereit. Der [Stimmkatalog von Ditto](https://ditto.audio/de/voices?language=en)
führt dieses Profil als männlich und tief. Die Auswahl ist ein Ausgangspunkt zum
Anhören, keine Garantie einer bestimmten Figurenähnlichkeit oder eines akzentfreien
Deutsch. Dieser historische Sprechervergleich ist nicht das aktive Smith-Profil.

Die installierte XTTS-Version unterstützt Sprecher aus
`model.speaker_manager.speakers` mit `gpt_cond_latent` und `speaker_embedding`.
EVA verwendet diese tatsächlich vorhandenen Merkmale direkt. Es gibt keinen
erfundenen Geschlechtsparameter, keine abgesenkte Frauenstimme und keinen Roboterfilter.
Eine unbekannte Sprecherbezeichnung wird ausdrücklich abgewiesen und fällt nicht
unbemerkt auf die weibliche Referenz zurück.

```bash
# Beide Stimmen durch dieselbe Text-/Audio-Pipeline rendern:
EVA_TTS_ENGINE=xtts_v2 .venv/bin/python -m tools.voice_samples --compare --device cpu

# Nur die männliche Variante:
EVA_TTS_ENGINE=xtts_v2 .venv/bin/python -m tools.voice_samples \
  --speaker "Damjan Chapman" --device cpu
```

Das Werkzeug kann den früheren XTTS-Vergleich unter `data/tts/voice-comparison/`
neu erzeugen (die bisherigen Dateien wurden gelöscht): je drei unveränderte Testsätze
in `female/` und `male/`, jeweils mit eigener `manifest.json`. `vergleich.wav`
enthält jeden Satz zuerst weiblich, dann männlich. Zwischen den sechs Clips liegen
je 750 ms Stille; Tonhöhe, Tempo und Audiodaten der Einzeldateien bleiben unverändert.
`comparison.json` dokumentiert die Reihenfolge. Beide Varianten verwenden dieselben
Samplingwerte, Tempo 1,0 und dieselbe Lautstärkeeinstellung. Die CPU-Auswahl betrifft
nur die Berechnung, nicht das Sprechtempo. `--compare` ändert die aktive Stimme nicht.

Für die spätere Auswahl in `.env` (anschließend EVA neu starten):

```env
# Männliche Variante; hat Vorrang vor EVA_VOICE_REFERENCE(S).
EVA_TTS_SPEAKER=Damjan Chapman

# Für die bisherige weibliche Referenz stattdessen leer lassen:
# EVA_TTS_SPEAKER=
```

Die Referenzdatei kann dabei konfiguriert bleiben. Die Quellen werden nicht gemischt;
das mitgelieferte Sprecherprofil verwendet keinen Cache der weiblichen Referenz.

Der installierte Tokenizer nennt für Deutsch 253 Zeichen als Richtwert; die
Inference prüft zusätzlich ein hartes Tokenlimit (`gpt_max_text_tokens=402`).
EVA begrenzt Abschnitte vorsorglich auf 240 Zeichen und 55 Wörter. Das Zeichenlimit
ist eine Einstellung der Textaufbereitung, kein erfundener XTTS-Parameter und
kein Ersatz für das modellinterne Tokenlimit. Ein einzelner überlanger Bezeichner
wird mit einem verständlichen Voice-Fehler abgewiesen, statt mitten im Wort
zerlegt zu werden.

Die Antwortpufferung und vollständige Synthese eines Abschnitts erhöhen die
Wartezeit bis zum ersten Ton. Mit `EVA_TTS_RESPONSE_BUFFERING=false` und
`EVA_TTS_STREAMING=true` lässt sich das frühere Streaming wieder einschalten.

## Installation

Voraussetzungen sind Python 3.10 bis 3.12, NVIDIA-Treiber, eine funktionierende
CUDA-PyTorch-Kombination und optional `alsa-utils` für echte Wiedergabe.

```bash
cd ~/opt/eva
python3 -m venv .venv-xtts
.venv-xtts/bin/pip install --no-cache-dir \
  --index-url https://download.pytorch.org/whl/cu124 \
  torch==2.6.0 torchaudio==2.6.0
.venv-xtts/bin/pip install --no-cache-dir -r requirements-xtts.txt
```

`transformers==4.57.6` ist absichtlich festgelegt. Transformers 5.x entfernt eine
von XTTS verwendete Funktion und ist mit `coqui-tts 0.27.4` nicht kompatibel.

## Referenzstimme vorbereiten

Nur ausdrücklich bereitgestellte und rechtmäßig verwendbare Aufnahmen einsetzen.
EVA nimmt niemals automatisch Stimmen auf.

```env
EVA_VOICE_REFERENCE=data/voices/eva-reference.wav
EVA_VOICE_LANGUAGE=de
```

Mehrere Referenzen werden kommagetrennt angegeben:

```env
EVA_VOICE_REFERENCES=voice/reference/eva-1.wav,voice/reference/eva-2.wav
```

Prüfen und Speaker-Conditioning berechnen:

```bash
python -m voice.prepare_voice --validate-only
python -m voice.prepare_voice
```

Der zweite Befehl lädt beim ersten Mal XTTS-v2 und zeigt die Coqui-Lizenzabfrage.
Die Zustimmung muss der Benutzer selbst erteilen. Das Conditioning wird unter
`voice/cache/` mit restriktiven Dateirechten gespeichert; Referenz und Cache sind
in `.gitignore` ausgeschlossen.

Empfohlen sind saubere muttersprachlich deutsche WAV-Aufnahmen ohne Musik,
Hall, Rauschen oder Clipping. Eine englische Referenz ist zum Vergleich möglich,
kann aber deutschen Akzent und Rhythmus verschlechtern.

## Konfiguration

```env
EVA_TTS_ENABLED=true
EVA_TTS_ENGINE=xtts_v2
EVA_TTS_SPEAKER=
EVA_VOICE_REFERENCE=data/voices/eva-reference.wav
EVA_VOICE_LANGUAGE=de
EVA_TTS_DEVICE=cuda
EVA_TTS_LOW_VRAM_MODE=true
EVA_TTS_STREAMING=false
EVA_TTS_CACHE_SPEAKER=true
EVA_TTS_CACHE_DIR=voice/cache
EVA_TTS_XTTS_PYTHON=.venv-xtts/bin/python
EVA_TTS_XTTS_MODEL=tts_models/multilingual/multi-dataset/xtts_v2
EVA_TTS_STREAM_CHUNK_SIZE=20
EVA_TTS_TEMPERATURE=0.62
EVA_TTS_REPETITION_PENALTY=5.0
EVA_TTS_TOP_K=40
EVA_TTS_TOP_P=0.78
EVA_TTS_SPEED=1.0
EVA_TTS_SEED=42
EVA_TTS_TRIM_TRAILING_ARTIFACTS=false
EVA_TTS_SENTENCE_PAUSE_MS=100
EVA_TTS_GPT_COND_LEN=12
EVA_TTS_GPT_COND_CHUNK_LEN=4

EVA_TTS_FIRST_CHUNK_MIN_WORDS=5
EVA_TTS_FIRST_CHUNK_TARGET_WORDS=8
EVA_TTS_CHUNK_MIN_WORDS=10
EVA_TTS_CHUNK_TARGET_WORDS=18
EVA_TTS_CHUNK_MAX_WORDS=30
EVA_TTS_MAX_CHUNK_WAIT_MS=350
EVA_TTS_SENTENCE_CHUNKS_ONLY=true
EVA_TTS_RESPONSE_BUFFERING=true
EVA_TTS_RESPONSE_CHUNK_MAX_WORDS=55
EVA_TTS_RESPONSE_CHUNK_MAX_CHARS=240

EVA_TTS_READ_CODE=false
EVA_TTS_READ_URLS=false
EVA_AUDIO_DEVICE=
EVA_AUDIO_VOLUME=0.90
EVA_LLM_NUM_CTX=2048
EVA_OLLAMA_KEEP_ALIVE=30m
EVA_PERFORMANCE_DEBUG=false
```

`EVA_AUDIO_DEVICE` bleibt für den ALSA-Standardausgang leer. Verfügbare Ausgänge:

```bash
python -m tools.audio_devices
```

Ohne angeschlossenen Lautsprecher kann eine Hörprobe gespeichert werden:

```env
EVA_TTS_OUTPUT_FILE=data/tts/eva-xtts.mp3
```

Für direkte Wiedergabe muss `EVA_TTS_OUTPUT_FILE` leer sein.

## Diagnose und Benchmarks

Die drei gewünschten Hörproben mit identischer Stimme und Konfiguration:

```bash
.venv/bin/python -m tools.voice_samples
# Bei belegter GPU: nur für diesen Probelauf auf CPU wechseln.
OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 .venv/bin/python -m tools.voice_samples --device cpu
```

Das Werkzeug nutzt den echten `VoiceService` einschließlich Textaufbereitung,
Worker und Audio-Queue. Es schreibt WAV-Dateien und `manifest.json` nach
`data/tts/voice-profile/` (mit `--output-dir` änderbar). Es aktiviert TTS nur für
den Probelauf, spielt keinen Ton über Lautsprecher ab und verändert `.env` nicht.

Historische Messwerte vom 15.11.2026 auf CPU, mit `data/voices/eva-qwen-reference.wav`.
Die zugehörigen alten Testdateien wurden auf Wunsch entfernt:

| Datei | Text | Dauer |
|---|---|---|
| `01-begruessung.wav` | Da bist du ja. Was nehmen wir uns heute vor? | 2,97 s |
| `02-fehleranalyse.wav` | Ich habe den Fehler gefunden. Die Verbindung bricht beim Laden der Konfiguration ab. | 5,43 s |
| `03-trockener-humor.wav` | Das könnte funktionieren. Ein kleines Detail sollten wir vorher allerdings noch klären. | 5,19 s |

Alle drei Dateien: Mono, 24 kHz, 16 Bit PCM, kein Clipping. Geprüft wurden
Dateiintegrität, Pegel, erfolgreiche Synthese und unveränderter Eingabetext;
eine subjektive Hörbewertung wurde nicht durchgeführt. CPU-Synthese benötigte
ca. 8,6 / 14,4 / 13,7 Sekunden pro Probe; das ist kein Echtzeitnachweis für CUDA.
Die vorhandene lokale `.env` deaktiviert Live-TTS weiterhin mit
`EVA_TTS_ENABLED=false`. Zur Nutzung im Assistenten diesen Wert auf `true` setzen
und EVA neu starten. Die Ausgabedatei bleibt für Browser-/Desktop-Audio konfiguriert.

```bash
python -m tools.voice_diagnostics
python -m tools.voice_benchmark
python -m tools.eva_voice_benchmark
python -m tools.eva_voice_benchmark --turns 10
```

Die Werkzeuge geben nur gemessene Werte aus: XTTS-Ladezeit, Conditioning-Zeit,
Time-to-first-audio, Time-to-first-sound, Real-Time-Factor und VRAM. Der letzte
Befehl ist der Zehn-Turn-Stresstest. Für den Vergleich des KV-Caches zuerst mit
`EVA_LLM_NUM_CTX=2048`, danach kontrolliert mit `4096` testen.

## RTX 2070 und Low-VRAM-Modus

Die RTX 2070 besitzt 8 GB VRAM. EVA lädt Gemma 3 4B Q4 mit `num_ctx=2048` und
danach XTTS. Hauptantwort, Router, Webantwort und Suchanfrage verwenden dasselbe
LLM; dadurch wird kein zweites Sprachmodell ein- und ausgelagert. Audiochunks
werden direkt auf die CPU übertragen und Speaker-Latents wiederverwendet.

Vollständiges GPU-Offloading ist trotz knapper Reserve schneller als teilweises
CPU-Offloading. Im Test sank Gemma mit 32 von 34 GPU-Schichten von 91 auf 22
Token/s und belastete die CPU vollständig. Darum bleibt das Modell ganz auf der
GPU und der Kontext bewusst bei 2048 Tokens.

### Aktuelle Messwerte auf diesem EVA-Rechner

Gemessen mit RTX 2070 8 GB, Gemma 3 4B Q4_K_M, XTTS v2, CUDA, Satz-Streaming und
Dateiausgabe. „Erster Ton“ bedeutet ohne Lautsprecher, dass der erste PCM-Block
die Audioausgabe erreicht hat.

| Test | Erster Textabschnitt | Erstes Audio | Erster Ton | VRAM-Spitze | TTS-RTF |
|---|---:|---:|---:|---:|---:|
| 4096 Kontext, 1 Antwort | 972 ms | 1418 ms | 1427 ms | 7660 MB | 0,307 |

Der Intent-Router benötigte dabei 1,7 ms. Ein 8192er Kontext erhöht den
LLM-VRAM-Verbrauch ohne messbaren Qualitätsgewinn und ist für den gemeinsamen
Betrieb mit XTTS daher nicht die Standardwahl.

Die vollständige Modellauswahl steht in [LLM_TTS_BENCHMARK.md](LLM_TTS_BENCHMARK.md).

## Health-Status

`GET /health` enthält zusätzlich:

```json
{
  "voice": {
    "enabled": true,
    "ready": true,
    "model": "xtts_v2",
    "device": "cuda",
    "gpu": "NVIDIA GeForce RTX 2070"
  }
}
```

## Troubleshooting

- `CUDA ist nicht verfügbar`: `python -m tools.voice_diagnostics` ausführen und
  NVIDIA-Treiber sowie Torch-Version prüfen.
- `XTTS-Python fehlt`: `.venv-xtts` nach der Installationsanleitung erstellen.
- `Voice-Referenz fehlt`: Pfad in `EVA_VOICE_REFERENCE` prüfen.
- Kein Ton: `python -m tools.audio_devices` ausführen oder zunächst eine
  Ausgabedatei konfigurieren.
- CUDA OOM: laufende fremde GPU-Prozesse prüfen, `EVA_LLM_NUM_CTX=2048` verwenden
  und keine weiteren TTS-/LLM-Modelle parallel laden.
- Cache neu erzeugen: EVA beenden und nur den passenden Inhalt von
  `voice/cache/` löschen; die Originalaufnahme bleibt davon unberührt.

Voice vollständig deaktivieren:

```env
EVA_TTS_ENABLED=false
```

Die normale Textausgabe, History, Memory, RAG und Websuche funktionieren dann
unverändert weiter.
