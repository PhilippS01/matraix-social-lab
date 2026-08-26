# Bundled persona sample

This directory contains the two runtime data files used by the local app and a
report describing how the sample was selected.

| File | Contents | SHA-256 |
| --- | --- | --- |
| `personas.parquet` | Deterministically stratified sample of 50,000 personas assigned to Western or Eastern Europe | `a36d8aaf477fb770d079bce8ff2b9ea3097d5fa1801bdf009317d0d331290db5` |
| `persona_codes.schema.json` | Official schema for the 1,290 persona attributes | `a02221ff32c2bc135c5e4290e1383081188712ee88f5c341f5fdb56d3d7b1c5c` |
| `sampling_report.json` | Selection method, quotas, checksums, source composition, and limitations | See the report's `files` field |

Source: [MatrAIx Persona-1M on Hugging Face](https://huggingface.co/datasets/MatrAIx2026/MatrAIx_Persona_1M),
revision `74f1edf9c9d024e6d3e412c3fda0efccfb2029c7`.

The sample was selected deterministically from human-grounded MatrAIx records
assigned to Western or Eastern Europe and stratified by age, gender, and
urbanicity. It is an experimental model population, **not a representative
European survey**. See `sampling_report.json` for the exact method and known
limitations.

The application reads these files without modifying them. They are excluded
from the project's MIT License. The MatrAIx dataset card does not declare a
repository-wide license and states that the licenses and terms of the
underlying sources continue to apply. This repository does not grant any
additional rights to these data files.
