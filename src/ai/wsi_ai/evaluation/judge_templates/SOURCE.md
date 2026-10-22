# Vendored Selene judge templates: source record

Phase 17, plan 17-15 (D-30, F-13). These are the **official** Atla Selene-1-Mini prompt templates, vendored
**unmodified** (byte-for-byte). `judge.py` (17-18) builds the prompt text from the parsed YAML field
`user_template`; nothing in the files may be edited. `test_judge_templates_match_source_sha256` re-hashes them.

## Upstream

- Repository: https://github.com/atla-ai/selene-mini (default branch `main`, GitHub licence: Apache-2.0)
- Pinned commit: `418c5ce2d8c4d89c5bd971ce60c7589eb8f9d8de` (committed 2025-04-14T11:14:01Z, "FIxed punctuation"), resolved
  on 2026-10-22 from `https://api.github.com/repos/atla-ai/selene-mini/commits?per_page=1`
- Fetched on 2026-10-22 (about 11:19 UTC) from
  `https://raw.githubusercontent.com/atla-ai/selene-mini/418c5ce2d8c4d89c5bd971ce60c7589eb8f9d8de/prompt-templates/<file>`
- The git blob ids of both fetched files equal the ids the GitHub contents API reports at that commit
  (`classification.yaml` `2a79e36ec140ce0efb851e6f2942d3fd2efb61b5`, `absolute-scoring.yaml`
  `b76c3b6d13b3d2396d7413635e5d906273d307e7`), recomputed from the downloaded bytes.

## Vendored files

| Vendored file | Upstream path | sha256 (of the vendored bytes) |
|---|---|---|
| `selene_classification.v1.yaml` | `prompt-templates/classification.yaml` | `d36d65d26b93c2c9e36d21626cbceb2e3e5845b98511dfe4c186afcaf1f354c5` |
| `selene_absolute.v1.yaml` | `prompt-templates/absolute-scoring.yaml` | `7567c76a212dd780f3c36f9500a9df578599f09e030c65c2210f5f4eb8b6b1ce` |

Official templates, unmodified. The files have no trailing newline, exactly as upstream.

Template variables (the single YAML key is `user_template`):

- classification (Yes/No): `{user_input}`, `{assistant_response}`, `{rubric_objective}`, `{rubric_yes_description}`,
  `{rubric_no_description}`
- absolute (1 to 5): `{user_input}`, `{assistant_response}`, `{rubric_objective}`, `{rubric_score_1_description}` to
  `{rubric_score_5_description}`

Both templates instruct the model to reply `**Reasoning:** <feedback>` followed by `**Result:** <Yes or No | integer 1-5>`.
That is what the template text asks for; the parser regex is still proven against a real Selene reply in the `-m ollama`
test, not against this file.

Upstream templates not vendored: `absolute-scoring-with-reference.yaml`, `classification-with-reference.yaml`,
`pairwise.yaml` (not used by the Phase 17 tasks).

## Departure from D-30

D-30 names the files `selene_{classification,absolute}.v1.txt`. Upstream ships YAML, so the vendored files keep the YAML
form (`.v1.yaml`) to stay byte-identical and hash-pinned; the D-30 intent (vendored, hash-pinned official templates) is
kept. A `.txt` form, if ever wanted, is a derived artefact and not the pinned source.

## Licence facts (reported, not resolved)

- The GitHub repository `atla-ai/selene-mini` is licensed Apache-2.0 (GitHub API `license.spdx_id`), which covers these
  templates.
- Hugging Face card metadata of the original model `AtlaAI/Selene-1-Mini-Llama-3.1-8B` (read 2026-10-22): licence
  `apache-2.0`, base model `meta-llama/Llama-3.1-8B-Instruct`.
- Hugging Face card metadata of the GGUF repository actually installed in Ollama
  (`AtlaAI/Selene-1-Mini-Llama-3.1-8B-Q4_K_M-GGUF`, read 2026-10-22): licence `llama3.1`, base model
  `AtlaAI/Selene-1-Mini-Llama-3.1-8B`.
- The base model `meta-llama/Llama-3.1-8B-Instruct` has its own licence that may still apply to the weights. The Phase 17
  report uses the judge for evaluation only and states both facts.
- Card languages: en, de, fr, it, pt, es. Vietnamese is not listed, so Selene's Vietnamese scores are reported with their
  per-language kappa (D-31), not assumed reliable.
