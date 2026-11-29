# Qwen3-TTS: neue deutsche Stimmen testen

Aktuelles Profil: [Smith-Stimme und Gesprächsart](SMITH_VOICE.md).
Der frühere Vergleich mit einer weiblichen und einer allgemeinen männlichen
Stimme ist historisch; aktiv ist ausschließlich das neue Smith-Profil.

## Auswahl

Recherche vom 15.11.2026 anhand der Herstellerquellen:

| Kandidat | Relevante Fähigkeiten | Entscheidung |
|---|---|---|
| [Qwen3-TTS 1.7B VoiceDesign](https://github.com/QwenLM/Qwen3-TTS#voice-design) | Deutsch, Stimme aus Beschreibung, Anweisungen zu Ausdruck und Sprechweise direkt am TTS-Modell | Erster Testkandidat; passende Modelldateien bereits lokal vorhanden |
| [Qwen3-TTS 1.7B CustomVoice](https://github.com/QwenLM/Qwen3-TTS#custom-voice-generate) | Feste Sprecher und direkte Stilanweisungen; keine der neun Standardstimmen ist als deutsch-muttersprachlich aufgeführt | VoiceDesign passt besser zur gewünschten eigenständigen deutschen Stimme |
| [Qwen3-TTS 0.6B](https://github.com/QwenLM/Qwen3-TTS#released-models-description-and-download) | Kleiner, Deutsch, Cloning oder feste Sprecher | Laut Hersteller-Tabelle keine Instruction Control; hier nicht der erste Qualitätsversuch |
| [Chatterbox Multilingual](https://github.com/resemble-ai/chatterbox) | Mehrsprachige Synthese einschließlich Deutsch und Voice Cloning | Alternative; Hersteller kennzeichnet das Projekt seit August 2026 als nicht mehr gepflegte Forschung |

Die Auswahl beruht auf passenden Fähigkeiten, nicht auf einer bereits bestätigten
subjektiven Überlegenheit. Hersteller-Benchmarks sind kein Nachweis für Wärme in
EVAs konkreten Hörproben. Es wurde kein Cloud-Sprachdienst verwendet.

## Original erhalten, alte Varianten entfernt

Die Grundstimme liegt weiterhin unter `data/voices/eva-qwen-reference.wav`.
Zusätzlich enthält `data/voices/eva-original/`:

- eine unveränderte Kopie dieser Aufnahme;
- `voice-config.json` mit den bisherigen Voice-Einstellungen und SHA-256;
- `cleanup.json` mit den ausdrücklich entfernten alten Testdateien.

SHA-256 der Grundstimme:
`3329070a5e1ffa2d9e9f2a68736c72c79a6688b7abc118d08e9adad5bc5d4c5f`

Entfernt wurden die alten XTTS-Hörproben, männlichen Hybridvarianten und alten
generierten Ausgaben aus `data/tts/`. Die Originalreferenz, ihr Speaker-Cache und
die bisherige XTTS-Laufzeit bleiben für die Grundstimme nutzbar.

## Installation

Eigene Python-3.12-Umgebung; die Bibliotheken von EVA und XTTS werden nicht geändert:

```bash
python3 -m venv .venv-qwen-tts
.venv-qwen-tts/bin/python -m pip install \
  torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu124
.venv-qwen-tts/bin/python -m pip install -r requirements-qwen-tts.txt
.venv-qwen-tts/bin/python -m pip check
```

Modell: `Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign`, festgelegte Revision
`5ecdb67327fd37bb2e042aab12ff7391903235d3`. Die vorhandene lokale Kopie enthält auch
den Audiotokenizer. Der Modellcache umfasst zusammen rund 4,5 GB an Gewichten.

Die RTX 2070 hat 8 GB VRAM, von denen während der Einrichtung ungefähr 6,6 GB durch
andere Modelle belegt waren. Das Testwerkzeug startet deshalb standardmäßig auf
CPU mit FP32. Für einen späteren CUDA-Test verwendet es FP16 und PyTorch-SDPA;
BF16 und FlashAttention 2 werden auf dieser Karte nicht vorausgesetzt.

## Hörproben

```bash
OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 \
  .venv-qwen-tts/bin/python -m tools.qwen_voice_samples --profile compare --offline --device cpu
```

Ohne `--offline` kann das Werkzeug die festgelegte Modellrevision herunterladen,
falls sie auf einem anderen Rechner noch nicht im Hugging-Face-Cache liegt.

Ausgabe unter `data/tts/qwen3-comparison/`:

- `female.wav`: neue weibliche Kandidatin;
- `male.wav`: neuer männlicher Kandidat;
- `vergleich.wav`: zuerst weiblich, dann 800 ms Stille, dann männlich;
- `manifest.json`: Texte, tatsächliche TTS-Anweisungen, Modellrevision,
  Paketversionen, Laufzeiten, Pegel und Prüfsummen.
- `environment.txt`: vollständige installierte Paketversionen;
- `validation.json`: technische Prüfung der entstandenen Dateien.

Jede Stimme spricht alle drei vom Benutzer vorgegebenen Sätze zusammenhängend in
einer Generierung. Dadurch entstehen innerhalb einer Probe keine Neustarts der
Stimmgestaltung. Die weibliche Stimme wird warm und zugewandt beschrieben; die
männliche warm, klar, ruhig, verlässlich und souverän, mit dezentem trockenem Humor.
Figurennamen werden nicht als Sprecheridentitäten verwendet.

Verwendete API: `generate_voice_design(text=..., language="German", instruct=...,
non_streaming_mode=True, max_new_tokens=768)`. Die übrigen Samplingwerte stammen
aus der Modellkonfiguration; XTTS-Parameter werden nicht übernommen. Keine
Tonhöhenänderung, Tempoänderung, Filter, Hall oder anschließende XTTS-Synthese.
Nur bei Bedarf wird der Gesamtpegel abgesenkt, damit PCM nicht übersteuert.

VoiceDesign allein garantiert über mehrere unabhängige Aufrufe keine feste
Sprecheridentität. Für die spätere Verwendung einer ausgewählten Stimme empfiehlt
der Hersteller den Ablauf VoiceDesign → gespeicherte Referenz mit Transkript →
Qwen3-TTS Base mit wiederverwendetem Voice-Clone-Prompt. Die normale EVA-Ausgabe
verwendet inzwischen den Qwen-Base-Pfad für die neue gespeicherte Smith-Referenz;
der historische Hörvergleich selbst ändert diese Auswahl nicht.

## Durchgeführter Test am 15.11.2026

Offline auf CPU, vier Rechenthreads, FP32, PyTorch-SDPA. Das Laden dauerte 59,66 s.

| Variante | Audiodauer | Synthesezeit | Rechenzeit / Audiodauer |
|---|---:|---:|---:|
| Weiblich | 12,88 s | 151,56 s | 11,77 |
| Männlich | 13,76 s | 144,93 s | 10,53 |

Beide Dateien: 24 kHz, Mono, 16 Bit PCM, kein Clipping, keine Pegelanpassung nötig.
Der Vergleich dauert 27,44 s. Jede Einzelaufnahme wurde mit denselben drei
Testtexten (sechs Sätzen) erzeugt; geprüft wurde der unveränderte Eingabetext, nicht per ASR, ob das
Modell jedes Wort korrekt ausgesprochen hat. Die Vergleichsdatei enthält exakt
die PCM-Daten beider Einzeldateien mit 800 ms Stille dazwischen.

`pip check`, Ruff-Prüfung und Formatprüfung sind erfolgreich. Die Grundstimme
stimmt an beiden Speicherorten weiterhin mit ihrer ursprünglichen SHA-256 überein;
21 alte Testdateien wurden entfernt. Die bestehende XTTS-Umgebung verwendet
weiterhin `coqui-tts 0.27.4`, `torch 2.6.0+cu124` und `transformers 4.57.6`.

Die subjektive Wärme, Natürlichkeit und Aussprache wurden nicht auditiv bewertet.
Der CPU-Test ist deutlich langsamer als Echtzeit; CUDA wurde hier nicht getestet.
