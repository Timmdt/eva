# Deutsche Uhrzeiten und Eurobeträge

`voice/spoken_values.py` ergänzt die gemeinsame Sprachaufbereitung für Q8 und
die übrigen TTS-Engines. Der ursprüngliche Text in Chat und Stimmstudio bleibt
unverändert. Die Umsetzung benötigt weder ein weiteres Modell noch zusätzliche
Python-Pakete und verändert keine Stimmeinstellungen.

- `08:05 Uhr` → „acht Uhr fünf“.
- `01:01 Uhr` → „ein Uhr eins“.
- `08:00 Uhr` → „acht Uhr“.
- `08:05:01 Uhr` → „acht Uhr fünf und eine Sekunde“.
- `1.234,56 Euro` → „eintausendzweihundertvierunddreißig Euro und sechsundfünfzig Cent“.
- `1,01 €` → „ein Euro und ein Cent“.
- `EUR 12,50` → „zwölf Euro und fünfzig Cent“.
- `0,05 Euro` → „fünf Cent“.
- `25,00 Euro` → „fünfundzwanzig Euro“.

Uhrzeiten werden nur mit ausdrücklichem `Uhr` gelesen, bei gültigen Stunden
von 0 bis 23 und Minuten/Sekunden von 0 bis 59. So werden Verhältnisse und
andere Doppelpunkt-Schreibweisen nicht pauschal zu Uhrzeiten. Ein alleinstehendes
`08:05` bleibt unverändert.

Eurobeträge dürfen `Euro`, `EUR` oder `€` hinter dem Wert tragen; `EUR` und `€`
werden auch davor erkannt. Deutsche Tausenderpunkte, Leerzeichen und schmale
geschützte Leerzeichen sind möglich. Eine oder zwei Dezimalstellen werden
als Centbetrag gelesen: `2,5 Euro` ist „zwei Euro und fünfzig Cent“.
Vorzeichen werden erhalten. Beträge unter einem Euro werden direkt als Cent
gelesen. Ganze Eurobeträge werden ohne zusätzliche „null Cent“ gelesen.
Andere Währungen und unmarkierte Zahlen bleiben wie bisher.

Uneindeutige Formate werden nicht stillschweigend korrigiert. Beispielsweise
bleibt `1.1234,56 Euro` wörtlich erhalten. Der Nutzer bestätigte für seinen
Test ausdrücklich den gültigen Betrag `1.234,56 Euro`. Ebenfalls unverändert
bleiben ungültige Uhrzeiten und Werte außerhalb des unterstützten Bereichs
von maximal 15 Euro-Ziffern. URLs, Dateipfade und Datumsformen werden geschützt.

Die Umwandlung erfolgt in `sanitize_for_speech`, nachdem Markdown und
Code-/Quellenblöcke aufbereitet wurden. Sie ist idempotent, weil sowohl der
Text-Chunker als auch der TTS-Worker die gemeinsame Funktion verwenden.
Zeichenweise gestreamte Zahlen werden vor ihrer bestätigten Satzgrenze nicht
einzeln ausgesprochen. Der aktive Q8-Satzgruppen-Modus bleibt erhalten.

Sieben zusätzliche Tests decken Uhrzeiten, Beträge, Cent, Europräfixe,
Tausendergruppen, ungültige/uneindeutige Eingaben, geschützte Kontexte,
zeichenweise gestreamte Satzgruppen und begrenzte Abschnitte ab. Die sieben
betroffenen Python-Suites liefen mit 100 Tests erfolgreich, davon zwei
übersprungene optionale Audiotests.

Aufnahmen der echten Q8-Ausgabe vor und nach dem Update, weitere Uhrzeit- und
Preistests sowie eine echte Chatantwort liegen unter
`data/benchmarks/spoken-values/` mit ihren API-Zeiten und WAV-Dateien.

Whisper-base auf CPU erkannte die neue kombinierte Probe als „8 Uhr 5“ und
„1.234 Euro und 56 Cent“. Dasselbe wurde in einer tatsächlichen Chatantwort
erkannt, einschließlich des abschließenden Satzes. In der alten Kontrollprobe
standen dagegen „0,805 Uhr“ und „1,234,56 Uhr“. ASR normalisiert manche Zahlen
und Uhrzeiten wieder zu Ziffern; das allein ist kein Aussprachefehler.
Die abschließenden Cent-Proben wurden als „5 Cent“, „50 Cent“ und „minus
1 Cent“ erkannt, gemischte Beträge als „1 Euro und 1 Cent“, „12 Euro und
50 Cent“ und „minus 2 Euro und 10 Cent“. Die frühere Variante mit „null Euro
und fünf Cent“ war im ASR-Ergebnis uneindeutig; die aktive Aufbereitung
verwendet für Beträge unter einem Euro die kürzere eindeutige Cent-Lesart.
Die Proben und Transkriptionen dienen der technischen Prüfung und ersetzen
keinen eigenen Hörvergleich.
