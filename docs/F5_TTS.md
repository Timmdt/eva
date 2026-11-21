# F5-TTS German: archivierter Hörvergleich

EVA verwendet weiterhin Qwen-TTS Q8. Die testweise F5-Installation mit Engine,
Probenerzeuger, Modellen und Python-Umgebung wurde bei der Bereinigung am
21. November 2026 entfernt. Die gespeicherten Smith-Proben, Messwerte und
Referenzkopien bleiben erhalten.

Die F5-Hörproben im Stimmstudio sowie auf der
[Vergleichsseite](http://192.168.2.15:8766/vergleich) sind gespeicherte WAVs.
Die Routen `/api/f5-samples` und `/api/voice-comparison` benötigen hierfür
keine installierte F5-Engine. Eigene Texte und Chat verwenden Q8.

## Herkunft des Versuchs

- Offizieller Code: <https://github.com/SWivid/F5-TTS>, Commit
  `600e5fdfbf319f84735557aca80a7aaf60d487e6`, Version 1.1.22.
- Deutsches Modell: `aihpi/F5-TTS-German`, Revision
  `d96c7273045065048afd78df341a2f4a6589bb53`.
- Vocos: `charactr/vocos-mel-24khz`, Revision
  `0feb3fdd929bcd6649e0e7c5a688cf7dd012ef21`.
- Separate Referenzkopie mit 10,30 Sekunden unter `data/voices/f5-smith/`,
  passend zur damaligen Referenzlängenbegrenzung.
- Aufnahmen, Modelldaten und Paketliste: `data/benchmarks/f5-tts-german/`.

## Historische Ergebnisse auf der RTX 2070

| Probe | Erzeugung | Audiodauer |
| --- | ---: | ---: |
| Begrüßung | 3,18 s | 2,98 s |
| Fehleranalyse | 2,60 s | 5,71 s |
| Pip | 3,41 s | 9,65 s |
| Längere Antwort | 9,22 s | 23,82 s |

Die wiederholte Begrüßung war bytegleich. Der geprüfte Streamingpfad erzeugte
zuerst vollständige Audioabschnitte und teilte sie danach in Pakete. Er bot
keine kontinuierliche Texteingabe mit sofortiger Sprachausgabe. Bei längeren
Texten wurden mehrere Abschnitte unabhängig erzeugt; gleichmäßige Stimmfarbe
war dadurch nicht garantiert. ASR erkannte die Schlusswörter, ersetzt aber
keinen Hörtest auf Wärme, Natürlichkeit oder Übergänge.

Adapter, Paketanforderungen und Torch-2.6-Kompatibilitätspatch sind im früheren
Git-Commit `6f1529b` erhalten. Die lokalen Herstellerquellen mit angewandter
Korrektur sind zusätzlich unter
`data/benchmarks/cleanup-20261121/vendor-source-before.tar.gz` gesichert.
Eine erneute Installation wäre ein eigenständiger Versuch.
