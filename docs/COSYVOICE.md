# CosyVoice 3: lokaler Hörvergleich

Status: Nach dem Hörtest vom Nutzer wegen des unpassenden Klangs verworfen.
CosyVoice wird nicht als aktive Stimme geladen. Auf ausdrücklichen Wunsch
stehen die vorbereiteten Aufnahmen jetzt zusammen mit F5 und Qwen auf der
[Vergleichsseite](http://192.168.2.15:8766/vergleich) zum Gegenhören bereit.

Installiert ist `FunAudioLLM/Fun-CosyVoice3-0.5B-2512` in einer eigenen
Umgebung `.venv-cosyvoice`. Die bestehenden Qwen-Umgebungen und die gesicherte
weibliche EVA-Grundstimme bleiben erhalten. Die sieben vorbereiteten WAV-Dateien
verwenden dieselbe vollständige bereinigte Smith-Referenz. Sechs davon sind auf
der Vergleichsseite verfügbar. Eigene Texte und Chat verwenden weiterhin Qwen;
CosyVoice ist nicht als laufender VoiceService aktiviert.

## Installation und reproduzierbarer Test

- Offizielles Repository: <https://github.com/QwenAudio/CosyVoice>, Commit
  `074ca6dc9e80a2f424f1f74b48bdd7d3fea531cc`, unter `vendor/cosyvoice`.
- Matcha-TTS-Untermodul: `dd9105b34bf2be2230f4aa1e4769fb586a3c824e`.
- Modell: <https://huggingface.co/FunAudioLLM/Fun-CosyVoice3-0.5B-2512>, Revision
  `29e01c4e8d000f4bcd70751be16fa94bf3d85a18`, unter `data/models/cosyvoice3`.
- Python 3.12.3, Torch/Torchaudio 2.6.0 mit CUDA 12.4,
  Transformers 4.51.3, ONNX Runtime GPU 1.20.2. Die vorhandenen Torch-/CUDA-Dateien
  wurden als unabhängige Kopien in die neue Umgebung übernommen.
- Weitere Pakete stehen in [requirements-cosyvoice.txt](../requirements-cosyvoice.txt).
  Gegenüber den ursprünglichen Python-3.10-Anforderungen sind Matplotlib 3.9.4,
  Whisper 20250625, ONNX Runtime 1.20.2 und Setuptools 75.8.2 für diese Umgebung
  gewählt. Das ältere Whisper-Paket kollidierte mit Torch 2.6 bei Triton.
  Whisper liefert hier Audiomerkmale; es werden dafür keine ASR-Gewichte geladen.
- Installationsmanifest, Paketliste und Referenz-Prüfsummen:
  `data/benchmarks/cosyvoice3/setup.json` und `runtime-freeze.txt`.

Erneut messen, während der bisherige TTS-Dienst für den GPU-Speicher gestoppt ist:

```bash
systemctl --user stop eva-companion.service
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONPATH=. .venv-cosyvoice/bin/python -m tools.cosyvoice_samples
systemctl --user start eva-companion.service
```

Nach einem abgebrochenen Test den Dienst ebenfalls wieder starten. Das Werkzeug
stellt vor dem Import den Suchpfad der CUDA-/cuDNN-Bibliotheken dieser Umgebung
ein. TensorRT, vLLM und ein Training wurden nicht eingerichtet.

## Verarbeitung

`voice/cosyvoice_engine.py` nutzt die tatsächlich vorhandenen APIs `AutoModel`,
`add_zero_shot_spk` und `inference_zero_shot`. Referenz und Transkript werden
einmal vorbereitet und als Sprecherprofil wiederverwendet. Der nur dafür
benötigte ONNX-Sprachtokenizer wird anschließend freigegeben. Alle sieben Tests
verwenden Profil `eva-smith` und Seed 42. Der Seed garantiert keine identischen
Audiodateien über unterschiedliche Streaming-Abläufe hinweg.

Die vorhandene deutsche Textaufbereitung schreibt Rechenzeichen, Temperaturen
und Abkürzungen aus und entfernt Emojis. Die englische Textnormalisierung des
Modells ist mit `text_frontend=False` ausgeschaltet. Ein Generator liefert ganze
Textabschnitte an **einen** nativen Syntheseaufruf; der Sprachkontext wird dabei
über Satzgrenzen hinweg fortgesetzt. Eine Anbindung an den Live-LLM-Stream ist
noch nicht aktiviert. Es werden keine Wortfetzen unabhängig synthetisiert.

Der geprüfte Upstream-Code erhöht beim Streaming `token_hop_len` von 25 auf
maximal 100 und behält den Wert anschließend bei. Der Adapter setzt vor jeder
neuen Anfrage den beim Laden vorgefundenen Startwert wieder ein. Damit wächst
die Wartezeit späterer Anfragen nicht durch vorherige Ausgaben. Es handelt sich
um Modellzustand, nicht um einen erfundenen Stilparameter.

`fp16=True` aktiviert den vom Hersteller vorgesehenen Autocast; die geladenen
Torch-Gewichte sind damit nicht pauschal als FP16 gespeichert. Weder Tonhöhe noch
Tempo werden künstlich verändert. Die Proben enthalten das native Modell-Audio
ohne zusätzliche Rauschunterdrückung oder nachträgliche Satzschnitte.

## Gemessene Grenzen

Lokaler Lauf auf der RTX 2070 mit 8 GB, während Ollamas Textmodell noch geladen
war. Modellstart ungefähr 9,8 s, Referenzvorbereitung 0,49 s, einmaliger
Aufwärmlauf 3,7 s. Anschließend:

| Test | Erstes Audio | Gesamte Erzeugung | Audiodauer |
| --- | ---: | ---: | ---: |
| Begrüßung | 1,51 s | 2,46 s | 2,92 s |
| Fehleranalyse | 1,52 s | 4,46 s | 5,80 s |
| Trockener Humor | 1,55 s | 4,38 s | 5,56 s |
| Pip im Wald | 1,51 s | 6,48 s | 8,44 s |
| Rechenzeichen und Temperaturen | 1,55 s | 10,34 s | 14,52 s |
| Längere Antwort, Text vollständig vorhanden | 1,55 s | 13,18 s | 17,44 s |
| Gleicher Text mit nachgereichten Sätzen | 7,31 s | 21,67 s | 17,80 s |

Beim letzten Test kamen die Sätze mit sechs Wörtern pro Sekunde an. Das letzte
Textstück war nach 8,67 s verfügbar; das erste Audio entstand also vorher.
Trotzdem wartete das Modell erheblich länger auf Kontext als bei vollständigem
Text. Dieser Versuch belegt echtes Text-/Audio-Streaming, aber noch keinen
schnellen Gesprächsstart. Mit dieser Konfiguration kann während einer laufenden
Antwort ein Wiedergabepuffer nötig werden. Es gibt keine nachgewiesene
Qualitätsverbesserung allein durch die erfolgreiche technische Ausführung.

Torch meldete maximal etwa 5,1 GiB belegten Modellspeicher; der gesamte
GPU-Prozess belegt zusätzlich Bibliotheks-/Allocator-Speicher. Das Testmodell
wird nach der Probenerstellung beendet, bevor der normale EVA-Dienst startet.

Abbruch verwirft erzeugtes Audio, lässt den nativen Generator aber zur
Bereinigung seiner Threads und Caches auslaufen. Ein sofortiger Abbruch der
GPU-Berechnung ist deshalb noch nicht implementiert. Vor einer Live-Umschaltung
müssen Sprachklang, verbleibende Wartezeiten und Abbruchverhalten bewertet werden.

Die Dateien und Messwerte liegen unter `data/benchmarks/cosyvoice3/`.
`native-hop-before/` enthält den Vergleich vor der Rücksetzung der Audioblockgröße.
Automatische Transkription kann fehlende Wörter aufdecken, bewertet aber weder
Wärme noch Stimmähnlichkeit und ersetzt den Hörtest nicht.

Im CPU-Whisper-Test wurden die drei Standardsätze weitgehend erkannt; bei der
Fehleranalyse wurde zusätzlich „Na ab“ transkribiert. Beim Pip-Text ergaben sich
„Piplete“ und „Biluft, boch“. Das können Synthese- oder Erkennungsfehler sein.
Rechenoperationen und Grad Celsius wurden erkannt. Beide längeren Tests wurden
bis „noch einmal“ transkribiert. Alle Dateien sind endlich und ohne digitale
Übersteuerung. Die durchgehend erzeugte längere Probe hat allerdings noch
deutliches Signal in den letzten 100 ms; ihre Schlusskante sollte gezielt
angehört werden. Die übrigen sechs Dateien enden in Stille. Eine generell
fehlerfreie Aussprache oder vollständig behobene Satzenden sind damit nicht
nachgewiesen.

Der echte Chromium-Test bestätigte alle sieben Karten, Wiedergabe, Stopp,
erneutes Abspielen, Lautstärke und bytegleichen WAV-Download. Bei 390 px Breite
trat kein horizontaler Überlauf auf; Abmelden entfernt die geladenen Proben.
Keine JavaScript-Seitenfehler. Nachweise: `browser.json`, Desktop-/Mobil-Screenshots
und `browser-download.wav`. Drei Adaptertests, 14 API-/Transporttests und vier
Web-Audioplayer-Tests bestanden; Ruff und JavaScript-Syntaxprüfung ebenfalls.
