# F5-TTS German: lokaler Hörtest

Dieser Versuch verwendet die vorhandene Smith-Filmreferenz mit dem deutschen
F5-TTS-Modell des Hasso-Plattner-Instituts. Die aktive Qwen-Stimme und die
ursprüngliche EVA-Grundstimme bleiben erhalten. Es wird kein Cloud-TTS verwendet.

## Installierte Komponenten

- Offizieller Code: <https://github.com/SWivid/F5-TTS>, Commit
  `600e5fdfbf319f84735557aca80a7aaf60d487e6`, Version 1.1.22, unter
  `vendor/f5-tts`.
- Deutsches Modell: <https://huggingface.co/aihpi/F5-TTS-German>, Revision
  `d96c7273045065048afd78df341a2f4a6589bb53`, Checkpoint
  `F5TTS_Base/model_420000.safetensors` mit zugehöriger `vocab.txt`.
- Vocos: <https://huggingface.co/charactr/vocos-mel-24khz>, Revision
  `0feb3fdd929bcd6649e0e7c5a688cf7dd012ef21`.
- Separate Umgebung `.venv-f5-tts`, Python 3.12, Torch/Torchaudio 2.6.0 mit
  CUDA 12.4. Die bestehenden Torch-/CUDA-Dateien wurden unabhängig kopiert;
  die Pakete der bisherigen Stimme werden dadurch nicht verändert.
- Lokale Kompatibilitätskorrektur:
  [f5-tts-torch26-device.patch](../patches/f5-tts-torch26-device.patch).
  Der geprüfte Hersteller-Code übergibt `check_available=True` an eine
  Torch-2.6-Funktion, die dieses Argument noch nicht kennt. Die Korrektur nutzt
  dort die vorhandene Prüfung `is_available()` und den Aufruf ohne Argument.
  Beim Neuaufsetzen nach dem Checkout den Patch mit `git -C vendor/f5-tts apply
  ../../patches/f5-tts-torch26-device.patch` anwenden, dann das Paket installieren.
- Anforderungen: [requirements-f5-tts.txt](../requirements-f5-tts.txt).
  Datasets 3.6.0 und PyArrow 18.1.0 sind für NumPy 1.26.4 festgelegt;
  das zunächst aufgelöste PyArrow 26 ließ sich mit NumPy 1.x nicht importieren.
  Das vollständige F5-Paket bringt auch UI-/Trainingsabhängigkeiten mit;
  für diesen Versuch werden weder Training noch Gradio gestartet.
- Manifest, Modelldateien und Paketliste:
  `data/benchmarks/f5-tts-german/`.

## Referenz und Text

Die Hersteller-Vorverarbeitung kürzt Referenzen über zwölf Sekunden und lässt
bei vorgegebenem Transkript dessen Text stehen. Die bisherige 12,4635-s-Referenz
würde dadurch unvollständig zum Transkript passen. Deshalb liegt unter
`data/voices/f5-smith/` eine separate Kopie der ersten 10,30 Sekunden. Sie endet
nach dem zweiten „Atlas“ und vor „Das funktioniert …“. Das gekürzte Transkript
enthält genau diesen Abschnitt. Die Wortgrenze basiert auf Whisper-Zeitstempeln;
Eigennamen und Anrede behalten die bisherige Normalisierung. Die Aufnahme wurde
nicht manuell abgehört. Originalaufnahme und andere Referenzen bleiben erhalten.

Die Kopie übernimmt die vorhandene Rauschminderung. Es gibt keine weitere
Filterung, Tonhöhenänderung oder Beschleunigung. Die automatische F5-Vorbereitung
entfernt Stille an den Referenzrändern und fügt 50 ms Referenzstille an.
Das ist unabhängig von den neu erzeugten Hörproben.

`voice/f5_engine.py` verwendet die tatsächlich unterstützte `F5TTS`-API:
`model="F5TTS_Base"`, lokalen Checkpoint, deutsches Vokabular und lokalen Vocos.
Die Erzeugung verwendet den Herstellerstandard mit 32 Sampling-Schritten,
`speed=1.0`, Seed 42 und `remove_silence=False`. Es wird kein Satzende abgeschnitten
und keine nachträgliche Stille-Entfernung angewendet. Falls nötig verhindert
eine reine Pegelabsenkung Übersteuerung beim PCM16-Export.

Die gemeinsame deutsche Textaufbereitung entfernt Emojis und schreibt
Abkürzungen, Rechenoperatoren und Grad Celsius aus. Die Anzeige behält den
eingegebenen Text. Modellinterne Textsegmentierung und Übergänge bleiben beim
Herstellerstandard; kurze Tests werden nicht von EVA in Einzelsätze zerlegt.

## Hörvergleich und erneute Erzeugung

Auf **http://192.168.2.15:8766/** steht unter **F5-TTS German · Hörvergleich**
eine Auswahl vorbereiteter Proben zur Verfügung: die drei bisherigen
Standardsätze, Pip, Rechenzeichen/Temperaturen, ein längerer Text und die erneut
erzeugte Begrüßung. Die letzte Probe prüft die Wiederholbarkeit mit demselben
Profil. Eigene Texte und Chat oben verwenden weiterhin Qwen.

Die vorbereiteten Proben werden über `/api/f5-samples` und
`/api/f5-samples/{id}` mit dem vorhandenen Web-Token ausgeliefert. Nur fest
zugelassene Testdateien sind erreichbar; Referenzaufnahme, Gewichte und beliebige
Dateipfade werden nicht über diese Route ausgeliefert. Der verworfene
CosyVoice-Bereich wird nicht angezeigt.

Erneuter vollständiger Test, damit nicht zwei TTS-Modelle GPU-Speicher belegen:

```bash
systemctl --user stop eva-companion.service
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONPATH=. .venv-f5-tts/bin/python -m tools.f5_voice_samples
systemctl --user start eva-companion.service
```

Den Dienst auch nach einem abgebrochenen Test wieder starten. `--smoke` erzeugt
nur die Begrüßung. `--steps 16 --output data/benchmarks/f5-tts-german-16` erlaubt
einen getrennten Vergleich mit 16 statt 32 tatsächlich unterstützten Schritten.
Weniger Schritte sind keine garantierte Qualitätsverbesserung.

## Konkrete Streaming-Grenze

Der geprüfte `infer_batch_process(..., streaming=True)`-Pfad erzeugt zunächst
einen vollständigen Textabschnitt einschließlich Vocoder-Ausgabe und teilt erst
anschließend dessen Wellenform in Audiopakete. Das ist keine fortlaufende
Text-Eingabe mit sofortiger Audioausgabe. Dieser Adapter kennzeichnet deshalb
sowohl `streaming` als auch `text_streaming` als `False`.

Bei längeren Texten startet das Modell seine Synthese pro internem Abschnitt
neu. Derselbe Referenzclip und Seed garantieren dabei noch keine gleichmäßige
Stimme über alle Abschnittsgrenzen hinweg. Der Versuch bewertet zuerst den
Klang; eine Umschaltung von EVAs Live-Ausgabe erfolgt nicht automatisch.

## Ergebnisse auf dieser RTX 2070

Modellstart: 2,55 s, einmaliger Aufwärmlauf: 3,32 s. Ollama blieb während des
Tests mit seinen zwölf GPU-Schichten geladen. Torch meldete maximal 1990 MiB
belegten Speicher; zusätzlicher CUDA-/Allocator-Speicher ist darin nicht
vollständig enthalten. Nach dem Test wurde der F5-Prozess beendet und der
normale EVA-Dienst automatisch wieder gestartet.

| Probe | Erzeugung | Audiodauer |
| --- | ---: | ---: |
| Begrüßung | 3,18 s | 2,98 s |
| Fehleranalyse | 2,60 s | 5,71 s |
| Trockener Humor | 2,72 s | 6,04 s |
| Pip im Wald | 3,41 s | 9,65 s |
| Rechenzeichen und Temperaturen | 5,38 s | 12,40 s |
| Längere Antwort | 9,22 s | 23,82 s |
| Begrüßung erneut | 2,09 s | 2,98 s |

Die erste und erneut erzeugte Begrüßung sind bytegleich. Das belegt
Wiederholbarkeit für denselben kurzen Text, keine garantierte Stimmkonstanz bei
anderen Texten. Der Pip-Text wurde in einem Abschnitt erzeugt; Rechenprobe und
längere Antwort enthalten zwei beziehungsweise drei herstellerseitige Abschnitte.

Whisper-base auf CPU erkannte die drei kurzen Sätze, den Pip-Text und die erneut
erzeugte Begrüßung vollständig. Rechenoperationen und Temperaturen wurden
inhaltlich erkannt; die Transkription schrieb teilweise „Cellsius“. Im längeren
Text steht zusätzlich „wir wir“. Ob das jeweils ein Synthese- oder
Erkennungsfehler ist, muss der Hörtest klären. Alle sieben Dateien enthalten
endliche Samples ohne digitale Übersteuerung. Ihre Schlusswörter wurden
transkribiert. Das bewertet weder Wärme noch Stimmähnlichkeit und garantiert
keine fehlerfreien Satzübergänge.

Der reale Chromium-Test bestätigt sieben Karten, Wiedergabe, Stopp, erneutes
Abspielen, Lautstärke und bytegleichen WAV-Download. Bei 390 px Breite gibt es
keinen horizontalen Überlauf; beim Abmelden werden die geladenen Dateien
freigegeben. Keine JavaScript-Seitenfehler. Drei Engine-Tests, 15 API-/
Transporttests und vier Web-Audioplayer-Tests bestanden. Ruff und
JavaScript-Syntaxprüfung bestanden ebenfalls.

Nachweise unter `data/benchmarks/f5-tts-german/`: `samples.json`, `asr.json`,
`validation.json`, `browser.json`, Screenshots und sieben WAV-Proben.
