# Gebündelte Persona-Stichprobe

Dieser Ordner enthält die zwei Laufzeitdateien der App sowie den Bericht zur
reproduzierbaren Auswahl.

| Datei | Inhalt | SHA-256 |
| --- | --- | --- |
| `personas.parquet` | Deterministisch geschichtete europäische Stichprobe mit 50.000 Personas | `a36d8aaf477fb770d079bce8ff2b9ea3097d5fa1801bdf009317d0d331290db5` |
| `persona_codes.schema.json` | Offizielles Schema der 1.290 Persona-Attribute | `a02221ff32c2bc135c5e4290e1383081188712ee88f5c341f5fdb56d3d7b1c5c` |
| `sampling_report.json` | Auswahlmethode, Quoten, Prüfsummen und Limitationen | siehe Feld `files` im Bericht |

Quelle: [MatrAIx Persona-1M auf Hugging Face](https://huggingface.co/datasets/MatrAIx2026/MatrAIx_Persona_1M)

Die Stichprobe ist deterministisch aus menschlich fundierten Datensätzen der
MatrAIx-Regionen West- und Osteuropa gezogen und nach Alter, Geschlecht und
Urbanität geschichtet. Sie ist ausdrücklich keine repräsentative europäische
Befragung; die genauen Einschränkungen stehen in `sampling_report.json`.

Die Dateien werden von der App nur gelesen. Die Bedingungen und Lizenzen der
zugrunde liegenden Quellen gelten weiterhin; sie werden durch dieses Projekt
nicht in eine andere Lizenz überführt.
