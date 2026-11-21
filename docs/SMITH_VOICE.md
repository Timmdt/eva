# Smith-Stimme und Gesprächsart für EVA

Smith aus *Atlas* ist das einzige Stilvorbild. EVA bleibt EVA; Klang und Dialog
orientieren sich an einer warmen, geduldigen und zugewandten Begleitung mit ruhiger
Entschlossenheit und freundlichem trockenem Humor. Die deutsche Fassung ist die
sprachliche Orientierung. Aktiv ist die vom Nutzer bereitgestellte Referenz
`atlas_smith_reference.wav`; die Entstehung und frühere VoiceDesign-Versuche
sind unten dokumentiert. Die bestätigte Referenz bleibt unverändert.

Aktueller Betrieb: [beschleunigtes Qwen mit CUDA und Live-Audio](VOICE_PERFORMANCE.md).
Nach der Rückmeldung zum helleren Stimmstart ist die bereinigte vollständige
12,46-s-Aufnahme `atlas_smith_reference_long_clean.wav` mit
`atlas_smith_reference_long.txt` aktiv. Die frühere Referenz nutzte nur die ersten
sechs Sekunden. Originalaufnahme, Sechssekunden-Referenzen und Grundstimme bleiben
gesichert. Details und Grenzen des Vergleichs stehen in `VOICE_PERFORMANCE.md`.
Emojis werden vor TTS entfernt und kurze Sätze zusammengefasst.
Die folgenden CPU-Anleitungen und Messungen dokumentieren den früheren Betrieb.

## Gesprächsart

`voice/persona.py` enthält die zentrale Gesprächsvorgabe für Hauptchat und
Startnachricht sowie die akustische VoiceDesign-Beschreibung. Der unabhängige
Desktop-Chat hat dieselbe Ausrichtung in `desktop_agent/companion_protocol.py`.
Die frühere Mischung aus anderen Figuren ist entfernt. Taktvoller Widerspruch,
Zuhören bei Anspannung, konkrete nächste Schritte und verständliche ruhige
Hinweise haben Vorrang vor Witzen. Der Name EVA und die bisherigen Fähigkeiten
bleiben erhalten. Das ältere Modul `module.jarvis_module` stellt nur Uhrzeit und
Status bereit; sein Dateiname ist keine Persönlichkeitsvorgabe.

## Frühere Stimme aus VoiceDesign

1. Qwen3-TTS 1.7B VoiceDesign erzeugt die männliche Stimme einmal aus der
   Beschreibung in `voice/persona.py` und den drei bekannten Testtexten.
2. Die Aufnahme wird als `data/voices/smith-reference.wav`, ihr Text als
   `data/voices/smith-reference.txt` gespeichert.
3. Qwen3-TTS 1.7B Base erstellt daraus beim Start einen Voice-Clone-Prompt und
   verwendet diesen für alle Antworten wieder. Die Stimme wird also nicht bei
   jeder Antwort neu entworfen. Die Klangähnlichkeit ist modellbedingt nicht
   mathematisch identisch garantiert.

Dies folgt dem vom Hersteller beschriebenen Ablauf
[Voice Design then Clone](https://github.com/QwenLM/Qwen3-TTS#voice-design-then-clone).
Qwen Base hat in dieser Schnittstelle keinen separaten Stilinstruktionsparameter:
Es verwendet Referenz, Transkript und Antworttext. Die mitgelieferten Qwen-
Samplingvorgaben gelten; XTTS-Parameter werden nicht an Qwen weitergereicht.
Tonhöhe und Tempo werden nicht verschoben. Eine später ergänzte optionale
Rauschminderung bearbeitet ausschließlich die erzeugte Ausgabe; sie verändert
weder die Referenz noch den Voice-Clone-Prompt. Bei möglichem PCM-Clipping wird
zusätzlich der Pegel abgesenkt.

Die ursprüngliche EVA-Grundstimme und ihre gesicherte Kopie unter
`data/voices/eva-original/` bleiben erhalten. Die neuen Dateien überschreiben sie
nicht. Der frühere allgemeine weiblich/männlich-Vergleich wurde entfernt.

## Früherer CPU-Betrieb und Rückfalloption

`VoiceService` unterstützt jetzt `EVA_TTS_ENGINE=qwen3`. Das Protokoll und die
Audio-Queue bleiben dieselben; `voice.xtts_worker` dient aus Kompatibilitätsgründen
weiter als gemeinsamer Worker-Einstieg und wählt intern den richtigen Engine.

Lokale Konfiguration für den nächsten EVA-Start:

```env
EVA_TTS_ENABLED=true
EVA_TTS_ENGINE=qwen3
EVA_TTS_DEVICE=cpu
EVA_TTS_QWEN_BACKEND=standard
EVA_TTS_QWEN_PYTHON=.venv-qwen-tts/bin/python
EVA_TTS_QWEN_MODEL=Qwen/Qwen3-TTS-12Hz-1.7B-Base
EVA_TTS_QWEN_REVISION=fd4b254389122332181a7c3db7f27e918eec64e3
EVA_TTS_QWEN_REFERENCE=data/voices/atlas_smith_reference.wav
EVA_TTS_QWEN_REFERENCE_TEXT=data/voices/atlas_smith_reference.txt
EVA_TTS_QWEN_THREADS=4
EVA_TTS_QWEN_DENOISE=true
EVA_TTS_RESPONSE_BUFFERING=true
EVA_TTS_OUTPUT_FILE=data/tts/eva-smith.mp3
```

Das laufende EVA-Programm muss die geänderte Konfiguration beim Neustart laden;
ein bereits laufender Prozess wird durch das Ändern von `.env` nicht umgestellt.
Die modellierten Sprachabschnitte laufen weiterhin durch EVAs Textaufbereitung,
Segmentierung und Pausensteuerung. Die Ausgabe als Datei ist für die bestehende
Browser-/Desktop-Anbindung geeignet.

CPU/FP32 wurde ursprünglich wegen der GPU-Belegung verwendet. Die Qwen-Modelle
werden in einer getrennten Umgebung geladen, die alte XTTS-Umgebung bleibt nutzbar.
Modelle werden vom vorhandenen lokalen Cache mit festgelegter Revision geladen;
beim normalen Start erfolgt kein Download.

## Erzeugen und prüfen

```bash
# Neue Referenz entwerfen (nur absichtlich erneut ausführen, da sie ersetzt wird):
OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 \
  .venv-qwen-tts/bin/python -m tools.qwen_voice_samples --profile smith --offline --device cpu

# Referenzdateien prüfen:
.venv/bin/python -m voice.prepare_voice --validate-only

# Drei getrennte Hörproben durch den echten VoiceService mit derselben Referenz:
OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 \
  .venv/bin/python -m tools.voice_samples --output-dir data/tts/smith/assistant
```

Die Entwurfsaufnahme liegt in `data/tts/smith/smith.wav`; die anschließenden
Assistentenproben in `data/tts/smith/assistant/`. JSON-Manifeste dokumentieren die
verwendeten Modelle und Eingabetexte. Eine subjektive Hörprüfung oder automatische
Transkriptprüfung wurde nicht vorgenommen.

Auf CPU ist die vollständige Synthese langsam. Stop verwirft die Audioausgabe
sofort; eine laufende Qwen-Generierung rechnet noch bis zum Ende, bevor der nächste
Auftrag startet. Es gibt in dieser Einbindung kein Audio während der laufenden
Modellgenerierung. Eine wiederverwendete Referenz bietet Stimmkontinuität, aber
kein Echtzeitversprechen.

Durchgeführter Test am 15.11.2026: Entwurfsaufnahme 16,88 s. Der echte
VoiceService erzeugte die drei getrennten Proben mit derselben Qwen-Referenz:
4,32 / 5,84 / 6,32 s Audio bei ca. 95,8 / 89,6 / 96,2 s Synthesezeit auf CPU.
Alle WAV-Dateien sind Mono, 24 kHz, 16 Bit PCM und ohne Clipping. Die 103 gezielten
Tests für Stimme, Hauptchat, Konfiguration und Desktop-Chat bestanden; Ruff und
Formatprüfung bestanden ebenfalls. Details stehen in den JSON-Manifesten und
`data/tts/smith/assistant/validation.json`.

## Test mit bereitgestellter Filmreferenz

Die später bereitgestellte Datei `data/voices/atlas_smith_voice.m4a` enthält
12,464 s AAC-Audio (Stereo, 48 kHz). Sie wurde unverändert erhalten und zusätzlich
als Mono-WAV mit 24 kHz dekodiert. Eine Pegelprüfung zeigte kein Clipping. Daraus
wurde für einen ersten Test ausschließlich der Abschnitt 0–6 s unter
`data/voices/atlas_smith_reference.wav` gespeichert. Es gab keine Rauschfilter,
Tonhöhenänderung oder Zeitstreckung.

Der zugehörige Referenztext in `atlas_smith_reference.txt` stammt aus zwei
übereinstimmenden lokalen Whisper-base-Durchläufen für diese drei Sätze. Im
hinteren Teil der Originalaufnahme war die automatische Transkription unsicher;
dieser Teil wird für den Test nicht verwendet. ASR-Übereinstimmung ersetzt keine
menschliche Prüfung des Transkripts oder der Sprecherreinheit. Angaben und
Wortausrichtung stehen in `atlas_smith_reference.json`.

```bash
EVA_TTS_QWEN_REFERENCE=data/voices/atlas_smith_reference.wav \
EVA_TTS_QWEN_REFERENCE_TEXT=data/voices/atlas_smith_reference.txt \
OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 \
  .venv/bin/python -m tools.voice_samples --output-dir data/tts/atlas-smith-test --device cpu
```

Die Referenzwahl gilt nur für diesen Testprozess. `.env`, die ursprüngliche
EVA-Grundstimme und die bisherige entworfene Smith-Referenz werden nicht ersetzt.
Die neuen Hörproben und Nachweise liegen separat in `data/tts/atlas-smith-test/`.
Die Manifeste enthalten die tatsächlichen Qwen-Samplingvorgaben und Prüfsummen
von Referenzaufnahme und Referenztext; XTTS-Werte werden dort nicht als
Qwen-Einstellungen ausgegeben.

Ergebnis dieses Referenztests am 15.11.2026: Alle drei Proben wurden mit Qwen Base
über den echten VoiceService erzeugt. Dauer 2,72 / 4,08 / 4,72 s, Synthese auf CPU
38,7 / 54,4 / 61,3 s. Kein Clipping. Die lokale Whisper-base-Prüfung erkannte in
allen drei Ausgaben exakt die vorgegebenen Wörter (ohne Beachtung von Großschreibung
und Satzzeichen). Das bestätigt verständlichen Text, nicht die subjektive
Stimmähnlichkeit, Wärme oder Freiheit von Hintergrundgeräuschen.

`hoerprobe.wav` enthält alle drei erzeugten Sätze mit je 700 ms Stille dazwischen
(12,92 s). `vergleich-referenz-begruessung.wav` enthält zuerst den verwendeten
Referenzausschnitt und danach die erzeugte Begrüßung (9,52 s). Beide Dateien
verwenden die unveränderten PCM-Daten der jeweiligen Einzeldateien.
`validation.json` dokumentiert die Textprüfung, `reference.json` die Herkunft.
Prüfsummen bestätigen, dass Originalaufnahme, ursprüngliche EVA-Stimme und `.env`
während dieses Tests unverändert geblieben sind. 39 gezielte Voice-Tests sowie
Ruff- und Formatprüfung bestanden nach der Erweiterung der Manifest-Metadaten.

## Rauschminderung nach Bestätigung der Stimme

Nach der Bestätigung des Referenztests wurde diese tatsächliche Smith-Referenz
für EVA ausgewählt. Die Dateien selbst bleiben unverändert. Die Ausgangsproben
unter `data/tts/atlas-smith-test/` sind ebenfalls erhalten.

`EVA_TTS_QWEN_DENOISE=true` schaltet eine konservative Nachbearbeitung in
`voice/noise_reduction.py` ein. Dies ist eine Anwendungseinstellung, kein
Modellparameter. Verwendet wird `noisereduce 3.0.3` mit stationärem Spectral Gating,
Stärke 0,7, FFT 512, Hop 128 sowie geglätteter Zeit-/Frequenzmaske. Die Bibliothek
ist in `requirements-qwen-tts.txt` festgelegt. Die Verfahren sind im
[Hersteller-Repository](https://github.com/timsainb/noisereduce) beschrieben.

Als Rauschprofil wird ein 160-ms-Abschnitt mit möglichst niedriger Energie im
Inneren der jeweiligen Sprachausgabe verwendet. Der Abschnitt ist eine Schätzung,
keine manuell bestätigte reine Rauschaufnahme. Bereits sehr leises Audio oder
Audio ohne ausreichend deutlichen Pegelunterschied wird nicht bearbeitet.
Es gibt keine Normalisierung, Tempo-/Tonhöhenänderung oder künstlichen Hall.
Leise Sprachdetails können durch Rauschminderung beeinflusst werden; deshalb ist
die Reduktion begrenzt. Vollständige Rauschfreiheit wird nicht versprochen.

Die bestätigten drei Aufnahmen wurden ohne erneute TTS-Synthese bereinigt und
unter `data/tts/atlas-smith-clean/` gespeichert. Bei identischer Abtastrate und
Samplezahl wurden in den ausgewählten leisen Abschnitten 9,08 / 4,93 / 9,86 dB
weniger Pegel gemessen. Die Änderung in kräftigeren Sprachstellen beträgt
−0,13 / −0,42 / −0,14 dB. Diese Messung belegt die Pegeländerung, nicht eine
subjektiv unveränderte Klangfarbe.

`hoerprobe.wav` enthält alle drei bereinigten Proben. `vorher-nachher.wav`
enthält die Fehleranalyse zuerst unbearbeitet, danach bereinigt. Alle Einzeldaten,
Prüfungen und Messwerte stehen in `noise-reduction.json` und `validation.json`.
Der Worker wendet dieselbe Nachbearbeitung vor der PCM-Ausgabe auf künftige
Qwen-Antworten an. `live-check.wav` und `live-check.json` dokumentieren einen
zusätzlichen Test über den vollständigen VoiceService.
