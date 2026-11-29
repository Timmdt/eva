# Web-Recherche und lokales Fine-Tuning

EVA kann bereits im Chat das Internet durchsuchen. Der zusätzliche CLI-Ablauf
sammelt auf ausdrücklichen Aufruf Trainingsvorschläge und trainiert daraus einen
separaten LoRA-Adapter. Optional übernimmt ein wöchentlicher systemd-Timer den
Ablauf mit Backups. Es gibt keinen automatischen Wechsel des laufenden Ollama-Modells. Aktuelle Informationen bleiben weiterhin über die Websuche nutzbar.

## Recherche und Prüfung

Im Projektordner mit aktivierter EVA-Umgebung:

```bash
python -m tools.web_learning research "Python Generatoren" --model gemma4:e2b --domain docs.python.org
python -m tools.web_learning list
```

Das angegebene Ollama-Modell muss lokal verfügbar sein. Die vorhandene
DuckDuckGo-Suche liefert Titel, URL und Suchauszüge. Diese erste Version verarbeitet
**Suchauszüge, keine vollständigen Webseiten**. Suchanbieter können Anfragen begrenzen
oder blockieren; null Treffer sind kein erfolgreicher Wissenszuwachs. `new_pending`
und `errors` zeigen das Ergebnis. `--domain` ist wiederholbar und begrenzt die
verarbeiteten Ergebnisse, nicht die Suchanfrage selbst.

Das Lehrermodell erzeugt daraus Frage und Antwort. Die SQLite-Datenbank unter
`data/learning/examples.sqlite3` speichert Quelle, Originalauszug, Zeit und Status.
Webtexte gelten im Prompt als unvertrauenswürdige Daten. Das verhindert keine
Halluzinationen zuverlässig: Vor einer Freigabe Quelle, Antwort, Zeitbezug und
Berechtigung zur Trainingsnutzung prüfen. Der gespeicherte Lizenztext ist eine
Angabe des Prüfers, keine automatische Lizenzprüfung.

Die vollständige ID aus `list` einsetzen:

```bash
python -m tools.web_learning review BEISPIEL_ID --status approved --reviewer Kati --rights "Berechtigung/Lizenz der Quelle"
# Alternativ verwerfen:
python -m tools.web_learning review BEISPIEL_ID --status rejected --reviewer Kati
python -m tools.web_learning export --output data/learning/dataset-001
```

Nur freigegebene Beispiele werden exportiert. Mindestens zwei unterschiedliche
Quell-URLs mit unterschiedlichen Antworten sind nötig; das genügt für einen
technischen Test, nicht für ein gutes Modell. Gleiche Antworten werden dedupliziert,
gleiche Quell-URLs bleiben im selben Split. Ungefähr 20 % der Quellen dienen der
Evaluation. Inhaltlich ähnliche Seiten oder URL-Aliase können trotzdem Überschneidungen
verursachen. Das Manifest enthält Herkunft, Freigaben und Dateiprüfsummen.
Bestehende Exportordner werden nicht überschrieben.

## Training

Eine eigene Umgebung vermeidet Konflikte mit Sprach- und Serverabhängigkeiten:

```bash
python3 -m venv .venv-learning
. .venv-learning/bin/activate
# CUDA-12.4-Build für die vorhandene RTX 2070:
pip install torch==2.6.0 --index-url https://download.pytorch.org/whl/cu124
pip install -r requirements-learning.txt
python -m tools.train_web_adapter \
  --dataset data/learning/dataset-001 \
  --base-model /pfad/zum/huggingface-chatmodell \
  --output data/learning/run-001 \
  --max-steps 50 --max-length 512
```

`--base-model` ist ein lokaler Transformers-Modellordner oder eine Hugging-Face-ID,
kein Ollama-Tag oder GGUF. Bei einer HF-ID werden Gewichte heruntergeladen;
gegebenenfalls sind Modellzugriff und Lizenzannahme erforderlich. Unterstützt werden
Textmodelle, die `AutoModelForCausalLM` laden kann und deren Tokenizer ein Chat-Template
hat. EVAs Standardmodell ist damit nicht automatisch als Trainingsmodell validiert.

Der Trainer nutzt TRL 1.0 und Transformers 5.5, PEFT-LoRA, Batchgröße 1 und Gradient Accumulation.
Er lädt die Basisgewichte unquantisiert; ausreichend RAM/VRAM ist erforderlich.
CPU-Training ist möglich, aber langsam. Lange Beispiele werden auf `max-length`
begrenzt; für lange Antworten diesen Wert erhöhen. Ein gleichzeitig laufendes
Ollama-Modell kann GPU-Speicher belegen.

Die Ausgabe enthält `adapter/` und `evaluation.json` mit Loss/Metriken vor und nach
dem Training. Kleinere Loss allein beweist keine faktische Verbesserung: zusätzliche
Fragen sowie EVAs bisheriges Verhalten separat testen. Die Prüfungen der Pipeline
ersetzen keinen realen GPU-Trainingslauf. Das Trainingsmodul ersetzt EVAs Modell nicht.

Für EVA muss der Adapter mit genau seinem Basismodell geladen bzw. zusammengeführt
und anschließend in ein von Ollama unterstütztes Format importiert werden. Diese
modellabhängige Bereitstellung ist nicht Bestandteil dieses CLI-Ablaufs. Erst nach
Validierung den importierten Modellnamen als `EVA_MODEL` setzen.

API-Grundlagen: [TRL SFTTrainer](https://huggingface.co/docs/trl/sft_trainer),
[Ollama-Modellimport](https://docs.ollama.com/import).

## Tests

```bash
python -m unittest discover -s tests -p test_web_learning.py -v
```

Die Tests verwenden keine Internetverbindung, laden keine Gewichte herunter und
prüfen Freigaben, Dubletten, Datenexport, Manipulationserkennung und Recherchefilter.

## Automatisierung und Wiederherstellung

`deployment/learning.json` konfiguriert den automatischen Ablauf. Für die vorhandene
RTX 2070 (8 GB) ist auf Wunsch die Originalbasis von `gemma4:e2b`,
`google/gemma-4-E2B-it`, eingetragen. Das Training verwendet CPU/RAM in float32
(`device: cpu`), weil der unquantisierte Trainingsweg nicht in 8 GB VRAM passt.
Das benötigt viel RAM und ist deutlich langsamer als GPU-Training. Die lokal
vorhandenen rund 49 GiB RAM bieten dafür einen Ausgangspunkt; ein kompletter
Trainingslauf mit den Originalgewichten wurde noch nicht gemessen. Der erste Lauf
lädt die Originalgewichte herunter. Das Ollama-GGUF wird nicht direkt trainiert.
Ein speichersparender GPU-/QLoRA-Weg ist derzeit nicht eingerichtet.

Gemma-4-LoRA beschränkt sich auf die Attention- und MLP-Projektionen des
Textdecoders; Bild-/Audio-Türme und Embeddings bleiben eingefroren. Der
Trainingsweg ist mit einer verkleinerten Gemma-4-Testarchitektur geprüft, nicht
mit dem vollständigen E2B-Modell. Der automatische Wochenlauf sowie Backup und
Rollback bleiben bestehen. Der Timeout kann langsame CPU-Läufe abbrechen;
ein abgebrochener Lauf ersetzt keinen Adapter.

Quellen: [Gemma-4-E2B-it](https://huggingface.co/google/gemma-4-E2B-it),
[Gemma-4-Training](https://gemma.ai/tuning/best-practices/).

Als Startthemen sind Python-Generatoren und Fehlerbehandlung auf docs.python.org
hinterlegt. Themen und Domains lassen sich in der Konfiguration ändern.

```bash
python -m tools.learning_automation run
python -m tools.learning_automation status
python -m tools.learning_automation rollback data/learning/backups/BACKUP_ID
```

Der Ablauf sichert zuerst die SQLite-Datenbank konsistent sowie, falls vorhanden,
den bisher ausgewählten Adapterlauf. SHA-256-Prüfsummen werden direkt überprüft.
Scheitert das Backup, beginnt kein Training. Danach erfolgen Recherche und bei
mindestens 20 freigegebenen Beispielen Export und Training. Neue Webvorschläge
bleiben bis zur Prüfung `pending`. Ohne Freigaben wird der Lauf mit
`waiting_for_review` beendet. Ein unveränderter, bereits akzeptierter Datenstand
wird nicht erneut trainiert. Fehler und Logs stehen unter `data/learning/history/`.

Jeder Trainingslauf schreibt in einen eigenen Ordner. Ein Adapter wird nur im
lokalen Trainingsregister `current.json` ausgewählt, wenn sein Evaluations-Loss
mindestens 2 % unter dem Loss des Basismodells auf demselben Evaluationssatz liegt.
Fehlende, ungültige oder nicht endliche Messwerte führen zur Ablehnung. Abstürze,
Timeouts (standardmäßig zwei Stunden) und abgelehnte Kandidaten lassen die bisherige
Auswahl unverändert. Eine Dateisperre verhindert überlappende Automatikläufe und
Rollbacks. Die manuellen Trainingsbefehle verwenden diese Sperre nicht.

**Grenze der Prüfung:** Verglichen wird mit dem Basismodell dieses Laufs, nicht mit
dem vorherigen Adapter. Der Evaluationssatz kann mit neuen Daten wechseln.
Falschaussagen und Verlust allgemeiner Fähigkeiten werden durch Loss allein nicht
zuverlässig erkannt. Deshalb ist die Auswahl im Trainingsregister keine automatische
Freigabe für EVAs produktiven Chat; dessen Ollama-Modell bleibt unverändert.

Rollback überprüft das Backup, sichert den derzeitigen Zustand zusätzlich und
kopiert den alten Adapter in einen neuen Laufordner. Anschließend wird die
Registerauswahl atomar umgestellt. Datenbank und spätere Prüfentscheidungen bleiben
erhalten; die gesicherte SQLite-Datei steht für eine separate Datenrettung bereit.
Ein Backup ohne vorherigen Adapter setzt die Auswahl auf den ursprünglichen leeren
Stand zurück. Backups werden nicht automatisch gelöscht. Sie liegen auf derselben
Festplatte und schützen daher nicht vor einem Festplattenausfall.

Die mitgelieferten systemd-User-Units sind auf `/home/kati/opt/eva` eingestellt:

```bash
systemctl --user link "$PWD/deployment/eva-learning.service" "$PWD/deployment/eva-learning.timer"
systemctl --user daemon-reload
systemctl --user enable --now eva-learning.timer
systemctl --user list-timers eva-learning.timer
# Ausschalten:
systemctl --user disable --now eva-learning.timer
```

Der Timer läuft sonntags um 03:00 UTC; verpasste Termine werden beim nächsten Start
des User-Managers nachgeholt. Ohne aktivierten User-Manager läuft kein Timer. Der
Dienst endet spätestens nach drei Stunden. Trainingsabhängigkeiten gehören in
`.venv-learning`; für diese RTX 2070 wurde PyTorch 2.6 mit CUDA 12.4 gewählt.
Ein vollständiger Modell-Trainingslauf muss separat überprüft werden.

Automatisierungstests einschließlich Absturz, Qualitätsablehnung, Backup-Manipulation,
Sperre und Rollback:

```bash
python -m unittest discover -s tests -p 'test_*learning*.py' -v
```
