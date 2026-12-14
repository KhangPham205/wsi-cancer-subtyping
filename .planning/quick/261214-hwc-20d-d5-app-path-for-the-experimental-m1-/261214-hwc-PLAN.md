---
phase: 20D-05
plan: 261214-hwc
type: execute
mode: quick
tasks: 3
requirements: [20D-D5]
---

# 261214-hwc — 20D-D5 app path for the experimental M1 model

## Objective

Wire the already-registered experimental M1 path (D4: `experimental` card status,
`inference_overrides` applied by `ModelRegistry`/`MILPredictor`) through to the
existing UI flow, fixing only what is actually broken: Phikon-v2 extraction in the
worker, grid coords from the manifest stride, M1 inference with the recorded
reference-scan override, heatmap + top-k gallery + Screening on the M1 result,
and the Analysis panel listing M1 as experimental and requesting `phikon_v2`.

Purpose: once M1 is registered and a real slide plus the Phikon-v2 licence exist,
the unchanged UI flow works end to end for M1 (select → extract → predict → heatmap
→ Screening), with honest experimental wording and no per-class layer UI (20C-03
out of scope).

Output: notebook prototype, worker/fixture diffs, UI diffs, targeted tests green.

## Context

- `.planning/STATE.md`, `AGENTS.md` (Critical conventions; v1.0 rules)
- `.planning/phases/20-transmil-vs-mambamil/20D-DEMO-PLAN.md` (D5 + honesty rules)
- `.planning/quick/261213-v6g-20d-d4-register-m1-as-an-experimental-co/261213-v6g-SUMMARY.md`
  (D4: what already works)
- Code: `src/ai/wsi_ai/workers/analysis_worker.py`, `src/ai/wsi_ai/features/`
  (`encoder.py` transformers branch, `hf_dinov2.py`, `encoder_specs.py` phikon_v2 —
  FROZEN, do not edit), `src/ai/wsi_ai/inference/pipeline.py` (requires_coords path),
  `predictor.py`, `results.py` (FROZEN; accepts attention 1.2),
  `src/ai/wsi_ai/models/coords.py`, `src/backend/app/services/{analysis,explainability,
  screening}_service.py`, `src/backend/app/api/routes/`,
  `src/frontend/src/features/analysis/AnalysisPanel.tsx`,
  `src/frontend/src/features/screening/`, `src/frontend/src/services/api.ts`,
  `src/frontend/src/i18n/en.ts` and `vi.ts`
- Existing synthetic E2E: `src/backend/scripts/seed_e2e_fixture.py`,
  `src/ai/wsi_ai/inference/synthetic_fixture.py`, Playwright projects in
  `src/frontend/tests/browser/`

## Link audit (audit first, change only what is missing)

| # | Link | Status | Evidence |
|---|------|--------|----------|
| 1 | Phikon-v2 extraction in the worker (transformers branch, offline) | WORKS (code) — MISSING (guard parity + proof) | `encoder.py:221-226` lazy transformers branch; `hf_dinov2.py:22-25` forces `HF_HUB_OFFLINE=1` before any transformers import; `encoder_specs.py:239-280` phikon_v2 spec (FROZEN). GAP: `analysis_worker.py:196` auto-device CUDA refusal only checks `library == "timm"` — a `transformers` encoder on `auto` without CUDA silently falls back to CPU (R-26 spirit). No test ever drives the worker path with a transformers-library encoder. |
| 2 | Grid coords from the manifest stride | WORKS | `pipeline.py:236-246` requires_coords path via `coords_for_cache`; `coords.py:171-188` reads top-level `stride {x,y}` of the source patch manifest (never `extraction_config`). Missing only the end-to-end proof (Task 1 → Task 2 test). |
| 3 | M1 inference with the recorded override | WORKS | D4: `model_registry.py:101-115` applies the allow-listed `mixer_config.scan_backend=reference` fail-closed; `predictor.py:166` exposes `last_backend`; `context_mil.py:77,87` `supports_class_contribution=True`, `requires_coords` from mixer. Pipeline needs no change. Missing only the pipeline-level proof with a context_mil+mamba stand-in. |
| 4 | attention.h5 + heatmap / top-k / Screening on the M1 result | WORKS | Writer stamps `ATTENTION_SCHEMA_VERSION="1.1"` (`results.py:34`), validator accepts `("1.1","1.2")` (`results.py:37`); `heatmap.py:168-209` reader is generic over `class_contribution` presence; `explainability_service.py:192-208` contribution layers already gate on `class_contribution is None`. M1 writes contributions, no `class_attention` (that 1.2 writer is TV3's 19-S2b) — so no per-class layer UI is offered, which is exactly the 20C-03 exclusion. No change. |
| 5 | Analysis panel lists M1 as experimental, requests `phikon_v2` | HALF-WORKS — UI part MISSING | Backend WORKS: `ModelInfo.experimental` + `inference_override_note` (`schemas/analysis.py:117-119`); panel already derives required encoders from `encoder_ids` (`AnalysisPanel.tsx:142-146`) and keeps the V4 deployed default (`:136-137`). MISSING: `api.ts` `ModelInfo` has no `experimental` / `inference_override_note` fields (`api.ts:305-338`); no experimental badge, no override note, no "not selected under ADR-75" wording; no `experimental` key in `i18n/en.ts` or `vi.ts`. |
| 6 | Synthetic E2E fixture covering an M1-shaped path | MISSING | `synthetic_fixture.py:213-247` builds only `architecture="abmil"` format-1.1 contracts; `seed_e2e_fixture.py:68-70` seeds only abmil/dense/nocard/badcard synthetic models. Nothing exercises select → predict → heatmap for a `context_mil` + `requires_coords` + override model through the API. |
| 7 | API stays torch-/transformers-free | WORKS (by construction) | transformers imported only inside `load_encoder`'s branch and `hf_dinov2` (worker-only). Re-run `test_import_guard.py` to confirm; no change expected. |

Out of scope (do not touch): per-class attention layer UI (20C-03), new ADRs
(76–78 stay reserved; the M1 decision goes into ADR 78 later), release-freeze
files, VI wording beyond keys marked UNVERIFIED, `encoder_specs.py` and every
other `wsi_ai.release.DEFAULT_FROZEN_PATTERNS` file (a needed change there is a
BLOCKER, not a diff), `.env*`, `docs/DECISIONS.md`, real `data/`.

Preconditions (assert before running): M1 stand-in only — a tiny synthetic
`context_mil`+mamba checkpoint built in-test with `scan_backend: kernel` plus
the allow-listed override, or a fold checkpoint copied (never moved) to tmp;
never the real `data/models`. No real Phikon-v2 weights needed (mock/skip with
reason exactly as existing encoder tests do); licence stays unaccepted (D6).
Real TCGA slides are not on this host; the real-slide run is D8, not this task.
Known pre-existing failures to ignore: `src/ai`
`test_installed_metadata_reports_release_version`; backend
`test_docs_consistency.py::test_adr_references_resolve` (reserved ADRs 76–78).

## Tasks

### Task 1 — Notebook prototype of the M1 app path (worker/pipeline half)

Files: `experiments/notebooks/phase20/20D-05_m1_app_path.ipynb` (generated by
`~/.cache/wsi-gen/make_nb20d_05.py`, executed with
`~/.local/share/uv/tools/jupyterlab/bin/jupyter-nbconvert --to notebook --execute
--inplace --ExecutePreprocessor.kernel_name=wsi-repo`).

Action: notebook-first per the phase rule. On synthetic data and a tmp registry
only (counts/hashes only, no diagnostic meaning): build a tiny synthetic
`context_mil`+mamba checkpoint (scan_backend kernel) plus the allow-listed
`mixer_config.scan_backend=reference` override; prove (a) the kernel refusal is
caught and the reference override applies (`last_backend == "reference"`),
(b) `coords_for_cache` grid cells from a synthetic manifest stride,
(c) `run_slide_inference` end-to-end with coords on a synthetic 1024-d bag
reusing the D4 registry/predictor path, (d) `verify_inference_artifacts` ok on
the written `attention.h5` 1.1 + `result.json` (contribution residual, attention
sums to 1). Also probe the worker auto-device gap: `transformers`-library
encoder, `device=auto`, CUDA unavailable → record whether it silently falls back
to CPU (expected: yes, motivating the Task 2 guard). Keep every assertion to
counts, shapes and hashes, exactly as the 20D-04 notebook did.

Verify: `NOTEBOOK_OUTPUTS_OK` (all cells execute, outputs show the four proofs
above); no real `data/` path touched (`git status --porcelain data/` empty).

Done: the notebook runs green in one pass and names precisely which Task 2
diffs it justifies (guard, fixture shape, UI fields).

### Task 2 — Worker guard parity + M1-shaped synthetic fixture and backend proof

Files: `src/ai/wsi_ai/workers/analysis_worker.py`,
`src/ai/wsi_ai/inference/synthetic_fixture.py`,
`src/backend/scripts/seed_e2e_fixture.py`, `src/ai/tests/test_analysis_worker_phikon.py`
(or the closest existing worker/fixtures test file — extend it, do not create a
near-duplicate), `src/backend/tests/test_seed_e2e_fixture_m1.py` (only if no
existing seed-fixture test file covers it — check first).

Action: smallest diffs for the missing links only. (a) Extend the
`analysis_worker.py:196` auto-device refusal from `library == "timm"` to
`timm` or `transformers`, keeping the exact existing error-code contract
(`device_unavailable`, explicit `device=cpu` still allowed) — transformers
ViT-L on CPU is a perf cliff that must never be silent, same rationale as
timm. (b) Extend `synthetic_fixture.py` with a `context_mil` variant (format
1.2, `requires_coords`, single `phikon_v2` encoder entry, contributions written,
schema 1.1 stamped — mirroring what the real M1 writer will produce, NOT TV3's
1.2 `class_attention` writer), labelled synthetic exactly like the existing
fixtures and visible only under `allow_synthetic_models`. (c) Wire one such
model through `seed_e2e_fixture.py` (new model id, ids only in fixture.json).
(d) Committed tests: worker guard refusal for a transformers encoder on
auto-without-CUDA (mock `torch.cuda.is_available`), plus a pipeline-level
`run_slide_inference` test with the in-test M1 stand-in proving coords use,
override application and artifact verification — reuse the Task 1 shapes, never
real weights (mock/skip with reason as existing encoder tests do). Do NOT touch
`encoder_specs.py` or any frozen file; if a spec change looks necessary, stop
and record a BLOCKER instead.

Verify: `$(pwd)/src/backend/.venv/bin/python -m pytest` on the touched/new test
files from their own directories (`src/ai`, `src/backend`) with
`TMPDIR=$HOME/.cache/wsi-pytest-tmp`, foreground only; plus
`src/backend/tests/test_import_guard.py` and `test_docs_consistency.py`
(expect only the two known pre-existing failures). Never the 82-minute
`experiments` suite.

Done: `device=auto` without CUDA refuses for transformers exactly as for timm;
a seeded M1-shaped synthetic model flows select → predict → verified artifacts;
import guard and docs consistency show no new failure.

### Task 3 — Analysis panel shows M1 as experimental, UI tests

Files: `src/frontend/src/services/api.ts`, `src/frontend/src/features/analysis/AnalysisPanel.tsx`
(and its test file), `src/frontend/src/i18n/en.ts`, `src/frontend/src/i18n/vi.ts`,
`src/frontend/tests/browser/` spec only if a spec is added/changed.

Action: (a) Add optional `experimental?: boolean` and
`inference_override_note?: string | null` to `api.ts` `ModelInfo` (optional so
older backends keep working, same pattern as the Phase 9/16 fields). (b) In the
panel: mark the M1 option as experimental in the model select (badge/text, not
colour alone), keep V4 as the deployed default, and render the backend-owned
`inference_override_note` plus the "not selected under ADR-75 / model-selection
estimate only, no held-out number" wording as plain text nodes from the typed
i18n catalogue — never hard-code safety/claim wording in the component, never
`dangerouslySetInnerHTML`. (c) Add `analysis.model.experimental*` keys to
`en.ts` with real wording and to `vi.ts` marked UNVERIFIED (export via the
existing `scripts/export-i18n.ts` packet flow if that is the catalogue's rule —
check, do not invent a second flow). Heatmap and Screening need no change
(audit row 4); assert that in the task's regression run, do not refactor them.

Verify: `cd src/frontend && npx vitest run <touched files> && npx tsc --noEmit`;
backend `test_import_guard.py` + `test_docs_consistency.py` again after any
backend-adjacent edit. Playwright ONLY if a spec is added/changed: then
`npx vite build` first (Node 24) and run the single seeded spec file
(`npx playwright test --project=seeded <file>`); otherwise state that no spec
changed and Playwright was correctly skipped.

Done: M1 is selectable, visibly experimental with its CV-estimate wording and
override note; `phikon_v2` is the requested encoder; no held-out number is
shown or implied for M1; suites green; VI keys present and UNVERIFIED.

## Verification (whole plan)

- Task 1 notebook green; Task 2 targeted `src/ai` + `src/backend` files green;
  Task 3 vitest + `tsc --noEmit` green; import guard + docs consistency show at
  most the two known pre-existing failures.
- Honesty: nothing synthetic described as performance; M1 shows CV estimate
  wording + "not selected under ADR-75", no held-out block, Owkin notice comes
  from the card; demo slides (D7/D8) still out of scope.
- Frozen files untouched; `.env*`, `docs/DECISIONS.md`, real `data/`, and the
  user's unrelated uncommitted files untouched; explicit-path commits only.

## BLOCKERs

- None known at plan time. If execution finds that `encoder_specs.py`
  (FROZEN) or any `wsi_ai.release.DEFAULT_FROZEN_PATTERNS` file must change,
  or that the pipeline writer must stamp attention 1.2 for M1, the executor
  must stop that diff and return it as a BLOCKER.
