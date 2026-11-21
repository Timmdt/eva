# Vergleich von F5, Qwen und CosyVoice

**http://192.168.2.15:8766/vergleich** ist eine eigenständige Seite im vorhandenen
Stimmstudio. Der Kopfbereich verlinkt Stimmstudio und Vergleich gegenseitig.
Die Seite verwendet das vorhandene EVA-Design und denselben Web-Token;
ein neues Konto, ein zusätzlicher Dienst und eine Portfreigabe sind nicht nötig.

Die Qwen-Karte ist eine archivierte FP16-Aufnahme. Aktuell läuft im Stimmstudio
und Desktop Q8 als Live-Test; Details und Rückwechsel stehen in
[QWEN_QUANTIZATION.md](QWEN_QUANTIZATION.md). Ein Besuch der Vergleichsseite
ändert das aktive Modell nicht.

Die verworfenen F5- und CosyVoice-Installationen wurden inzwischen entfernt.
Die Vergleichsseite verwendet weiterhin dieselben gespeicherten WAV-Dateien;
deren Wiedergabe erfordert keine dieser Engines oder Modellumgebungen.
Details: [PROJECT_CLEANUP.md](PROJECT_CLEANUP.md).

Sechs identische Texte stehen in jeweils drei Versionen bereit: Begrüßung,
Fehleranalyse, trockener Humor, Pip, Rechenzeichen/Temperaturen und die längere
Antwort. Die Karten sind eindeutig mit **F5-TTS German**, **Qwen3-TTS** und
**CosyVoice 3** beschriftet. Qwen ist als bisherige Smith-Stimme gekennzeichnet.

Einzelnes Abspielen pausiert die anderen Stimmen. **Alle nacheinander** spielt
F5, Qwen und CosyVoice mit jeweils 300 ms Abstand. Stopp, ein anderer Text,
manuelle Wiedergabe einer anderen Karte, Abmelden und Verlassen der Seite
beenden die Folge. Alle drei Aufnahmen des gewählten Textes werden beim
Auswählen vorab geladen; beim Abspielen ist keine Modellberechnung nötig.
Einzelne Ladefehler lassen sich pro Karte erneut versuchen.

Die Lautstärke gilt für alle Karten. **Pegel angleichen** verwendet den
mittleren quadratischen PCM-Pegel (RMS) und senkt lautere Versionen auf den
leisesten mittleren Wiedergabepegel der Gruppe ab. Dabei wird Qwens vorhandener
Transportpegel berücksichtigt. Es wird nichts über den ursprünglichen Pegel
angehoben. Das ist eine Annäherung der Lautstärke, keine LUFS-Messung oder
Garantie gleicher wahrgenommener Lautheit. Ein Ausschalten stellt die
ursprünglichen Wiedergabepegel her. Die WAV-Dateien und deren Downloads werden
dabei nicht verändert.

## Herkunft der Aufnahmen

`tools/voice_comparison_samples.py` kopiert sechs bestehende F5- und CosyVoice-
Hörproben ohne Änderung und erfasst dieselben Texte frisch über `/api/tts` mit
dem laufenden Qwen-VoiceService. Die Zusammenstellung prüft, dass F5 und Cosy
exakt denselben Text im Manifest haben. Ein fehlendes Abschlussereignis oder
ein Audiofehler bricht eine Qwen-Aufnahme ab. Beschäftigte EVA-Anfragen werden
abgewartet. Kein zusätzliches TTS-Modell wird geladen.

Alle drei Modelle verwenden die ursprüngliche Smith-Filmaufnahme; F5 hat wegen
seiner Referenzbegrenzung eine 10,30-s-Kopie, Qwen und CosyVoice die vollständige
bereinigte Referenz. Die Seite erklärt diesen Unterschied. Der Katalog enthält
die Testtexte im Original; die Engines haben ihre gemeinsame deutsche
Textaufbereitung verwendet. Natürlicher Klang und Stimmähnlichkeit müssen durch
Hören bewertet werden.

Die 18 PCM16-Mono-WAV-Dateien liegen unter
`data/benchmarks/voice-comparison/{f5,qwen,cosy}/`. `catalogue.json` enthält
Textgruppen, Laufzeiten, RMS, Wiedergabepegel, relative API-Adressen und
SHA-256-Prüfsummen. Referenzaufnahmen und Modellgewichte sind nicht Bestandteil
dieses Katalogs.

Bei laufender Desktop-Bridge neu zusammenstellen:

```bash
PYTHONPATH=. .venv/bin/python -m tools.voice_comparison_samples
```

Dies erfordert ausdrücklich den bisherigen Backend-Wert `faster`. Das Werkzeug
bricht beim aktiven Q8-Backend ab, damit die als bisherige Stimme bezeichneten
FP16-Dateien nicht versehentlich mit Q8 überschrieben werden. Für einen erneuten
FP16-Mitschnitt muss zuerst gezielt zurückgewechselt werden.

Das Werkzeug liest den Web-Token nur in den Prozessspeicher. Es werden weder
Zugangsdaten ausgegeben noch in den Katalog geschrieben. Die bisherigen
Modell-Hörproben bleiben erhalten. Der Katalog wird nach erfolgreicher
Zusammenstellung über eine temporäre Datei ersetzt.

## Auslieferung und Prüfung

`/vergleich`, `/comparison.js` und `/comparison.css` sind statische Dateien
unter `interfaces/voice_web/`. `/api/voice-comparison` liefert den Katalog;
`/api/voice-comparison/{model}/{sample}` liefert die zugehörige WAV-Datei.
Beide API-Routen benötigen den vorhandenen Web-Token. Modellnamen und
Dateikennungen werden gegen feste Listen geprüft. Unbekannte Kennungen,
fehlende Dateien und Pfadversuche liefern 404, ein fehlender Katalog 503.
Die Sicherheitsheader entsprechen denen des Stimmstudios.

17 API-/Transporttests bestanden. Der reale Chromium-Test prüfte alle
18 WAV-Dateien gegen die Prüfsummen, die sechs Textgruppen, Einzelwiedergabe,
Stoppen und Stimmenwechsel, die komplette Reihenfolge F5/Qwen/Cosy, Abbruch
der Folge beim Textwechsel, Lautstärke/Pegelabgleich, bytegleichen Download,
falschen und richtigen Zugangscode sowie Navigation zwischen beiden Seiten.
Beim Abmelden werden sämtliche erzeugten Blob-URLs freigegeben. Bei 390 px
Breite gab es keinen horizontalen Überlauf; keine JavaScript-Seitenfehler.
JavaScript-Syntaxprüfungen bestanden. Nachweise liegen im Vergleichsordner:
`browser.json`, `browser-desktop.png`, `browser-mobile.png` und
`browser-download.wav`.
