# Third-party data and software

## MatrAIx Persona-1M

The files `data/personas.parquet` and `data/persona_codes.schema.json` are
derived from or copied from the public
[MatrAIx Persona-1M dataset](https://huggingface.co/datasets/MatrAIx2026/MatrAIx_Persona_1M),
revision `74f1edf9c9d024e6d3e412c3fda0efccfb2029c7`.

They are excluded from this project's MIT License. The official MatrAIx dataset
card does not declare a repository-wide license and states that source licenses
and terms continue to apply to its underlying data. This repository does not
grant any additional rights to those files. See `data/README.md` and
`data/sampling_report.json` for provenance and checksums.

## Qwen2.5-0.5B-Instruct

The optional local model is downloaded from
[Qwen/Qwen2.5-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct)
at runtime. Model weights are not included in this repository and remain
subject to their own license and terms.

## Python and JavaScript dependencies

Third-party libraries installed through `requirements.txt` remain subject to
their respective licenses. They are not redistributed in this repository.
