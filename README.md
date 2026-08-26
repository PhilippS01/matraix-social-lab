# MatrAIx Social Lab

Lokale, vergängliche Social-Media-Simulation mit 50.000 Personas. Die App
bildet beim ersten Start eine zweidimensionale UMAP-Karte, startet standardmäßig
mit vier Gruppen und lässt sich auf zwei bis sechzehn Gruppen umstellen.

## Start auf macOS

`Start App.command` doppelklicken.

Beim ersten Start erstellt das Skript automatisch eine Python-Umgebung im
Ordner `.venv` und installiert die benötigten Pakete. Für lokal generierte
Beiträge lädt die App außerdem beim ersten Einsatz
`Qwen/Qwen2.5-0.5B-Instruct` nach `models/`. Dafür wird einmalig eine
Internetverbindung benötigt. Das Terminalfenster muss geöffnet bleiben; mit
`Ctrl+C` wird die App beendet.

Danach ist die Oberfläche unter <http://127.0.0.1:8765> erreichbar.

## Eigenständiger Ordner

Alle zur App gehörenden Quell- und Persona-Daten liegen in diesem Ordner:

- `data/personas.parquet`: Stichprobe mit 50.000 Personas
- `data/persona_codes.schema.json`: Schema der 1.290 Attribute
- `data/sampling_report.json`: reproduzierbare Auswahlmethode und Limitationen
- `persona_clustering.py`: Merkmalsauswahl, Clustering und UMAP
- `social_simulation.py`: flüchtiger Social Feed und lokale Textgenerierung
- `app_server.py`: lokaler Webserver
- `index.html`, `styles.css`, `app.js`: Benutzeroberfläche

Der gesamte Ordner kann an einen anderen Ort kopiert werden. `.venv`, `cache`
und `models` sind nur lokale Laufzeitdateien und dürfen beim Kopieren oder auf
GitHub weggelassen werden; sie werden bei Bedarf neu erstellt.

## Daten und Laufzeitverhalten

Die deterministisch geschichtete Stichprobe wurde aus dem öffentlichen
[MatrAIx Persona-1M-Datensatz](https://huggingface.co/datasets/MatrAIx2026/MatrAIx_Persona_1M)
erzeugt. Sie ist eine experimentelle Modellpopulation und keine repräsentative
europäische Befragung. Hinweise zur Herkunft und Auswahl stehen in
`data/README.md` und `data/sampling_report.json`. Die Bedingungen der jeweiligen
Ursprungsdaten gelten weiterhin.

Posts, Antworten und Meinungszustände werden ausschließlich im Arbeitsspeicher
gehalten und beim Beenden oder Neuladen verworfen. Die berechnete UMAP-Karte
wird für schnellere spätere Starts in `cache/` gespeichert. Aktuelle deutsche
Google-Trends werden öffentlich per RSS abgerufen; ohne Verbindung verwendet
die App eingebaute Simulationsthemen.
