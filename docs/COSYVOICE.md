# CosyVoice 3: archivierter Hörvergleich

Der Versuch wurde nach dem Hörtest wegen des unpassenden Klangs verworfen.
Die lokale CosyVoice-Installation mit Engine, Probenerzeuger, Modellen und
Python-Umgebung wurde bei der Bereinigung am 21. November 2026 entfernt.
Aktiv bleibt Qwen-TTS Q8 mit der bisherigen Smith-Referenz.

Die vorbereiteten Aufnahmen und Messwerte unter `data/benchmarks/cosyvoice3/`
bleiben erhalten. Sechs Proben sind weiterhin auf
[Vergleich](http://192.168.2.15:8766/vergleich) verfügbar. Die Seite benötigt
hierfür nur WAV-Dateien und keinen installierten CosyVoice-Adapter.

## Herkunft des Versuchs

- Repository: <https://github.com/QwenAudio/CosyVoice>, Commit
  `074ca6dc9e80a2f424f1f74b48bdd7d3fea531cc`.
- Modell: `FunAudioLLM/Fun-CosyVoice3-0.5B-2512`, Revision
  `29e01c4e8d000f4bcd70751be16fa94bf3d85a18`.
- Vollständige bereinigte Smith-Referenz, ohne zusätzliche Tonhöhenänderung.
- Versionen, Prüfsummen und Testdaten: `setup.json`, `runtime-freeze.txt`
  und `samples.json` im oben genannten Benchmarkordner.

## Historische Ergebnisse auf der RTX 2070

| Test | Erstes Audio | Gesamte Erzeugung | Audiodauer |
| --- | ---: | ---: | ---: |
| Begrüßung | 1,51 s | 2,46 s | 2,92 s |
| Pip | 1,51 s | 6,48 s | 8,44 s |
| Längere Antwort, vollständiger Text | 1,55 s | 13,18 s | 17,44 s |
| Gleicher Text, nachgereichte Sätze | 7,31 s | 21,67 s | 17,80 s |

Der Streamingversuch wartete deutlich länger auf Textkontext. Abbruch verwarf
Audio, ließ aber die native Berechnung auslaufen. Erfolgreiche Synthese und
Transkription belegten keine bessere Stimmfarbe oder Wärme. Die Aufnahmen
bleiben für den eigenen Hörvergleich erhalten.

Der frühere Adapter und seine Installationsdateien sind im Git-Commit
`6f1529b` erhalten. Die lokalen Herstellerquellen einschließlich Git-Ständen
sind zusätzlich unter `data/benchmarks/cleanup-20261121/vendor-source-before.tar.gz`
gesichert. Eine erneute Installation wäre ein eigenständiger Versuch.
