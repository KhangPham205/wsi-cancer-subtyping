---
phase: 20D-04
plan: 261213-v6g
status: complete
tasks: 3
commits:
  - e4f4401
  - 3aefb3e
  - 945559e
---

# 20D-D4: register M1 as an experimental context_mil model — Summary

M1 (Phikon-v2 + context_mil + Mamba mixer) can now be registered NEXT TO V4 as
EXPERIMENTAL and never deployed, per Route 2 and D2 option (a). V4 keeps the deployed
claim; `experiments/configs/release_v1.yaml` untouched; deployed-id resolution unchanged.
No ADR (76–78 stay reserved). No registration into the real `data/models/checkpoints`
was performed — the real registration waits for the D3 Kaggle refit with one command.

## Task 1 — notebook prototype (e4f4401)

Generator `~/.cache/wsi-gen/make_nb20d_04.py` emits and executes
`experiments/notebooks/phase20/20D-04_register_m1.ipynb` (5 output cells, NOTEBOOK_OUTPUTS_OK).
The fold stand-in checkpoint is copied (never moved) to tmp, loaded read-only via
`ModelRegistry`/`MILPredictor` with the explicit in-code `kernel -> reference` override
(checkpoint sha `6087f1eabb01` unchanged at the end); the kernel refusal is caught and
printed, `last_backend == "reference"`; a synthetic 1024-d bag with grid coords predicts
end-to-end (counts/hashes only, `contribution_residual_max` ~8.5e-09, no diagnostic meaning);
the draft card shape carries every D2-option-(a) field (experimental status, the single
allow-listed override, K-03a parity note, Owkin notice from the encoder spec,
`encoder_ids: [phikon_v2]`, CV 0.8417 [0.7664, 0.9169], "not selected under ADR-75",
test access 0, no held-out block).

## Task 2 — card status + recorded override (3aefb3e)

- `model_card.py`: `DEPLOYMENT_EXPERIMENTAL` in `_DEPLOYMENT_STATUSES`; an experimental
  card REQUIRES the `inference_overrides` mapping with ONLY `mixer_config.scan_backend:
  reference` on a `mamba` mixer, REQUIRES `held_out_test` not-yet-evaluated with count 0,
  needs no `variant_id`/`selected_by`; `LICENSE_NOTICE_OWKIN_NC` read from
  `ENCODER_SPECS["phikon_v2"]` (never retyped) and required when the contract encoders are
  `[phikon_v2]` (schema stays `model-card/1.1`, no new version).
- `model_registry.py`: `ModelRegistry.load` applies the recorded override after
  `load_checkpoint`, fail-closed on any other mapping/path/value/mixer (`CheckpointError`,
  never silent); checkpoint bytes and `weights_sha256` untouched; torch stays function-local.
- `predictor.py`: `Prediction.scan_backend` exposes the effective backend; logits path unchanged.
- New `src/ai/tests/test_model_card_experimental_m1.py` (14 tests): validation, all
  non-allow-listed overrides refused, non-mamba and evaluated-held-out refused, registry
  applies the override (`last_backend == "reference"`, `scan_backend == "reference"` on a
  synthetic bag), ConvNeXtV2 notice never on the M1 card (forbidden string built by
  concatenation), Owkin notice equals the encoder spec string.

## Task 3 — register CLI + backend + one command (945559e)

- `register_model.py`: `--experimental` (requires repeatable `--inference-override`;
  only `mixer_config.scan_backend=reference`, else exit 2) plus a Phase-19/20 run adapter:
  reads `--cv-run` as the M1 CV layout (variant M1, signed protocol `7f6d4242…`, 15/15 units,
  `test_access_count` 0, per-unit report/oof best-epoch agreement incl. the summary
  distribution) and `--refit-run` as `refit_context_baselines.py` output (schemas
  `phase19-refit-source/1`, `phase19-calibration/1` with `at_bound is False`,
  `phase19-refit-result/1` completed with the canonical v3 guard passed); mirrors the cv_v0
  refusals (test access, failed/non-canonical guard, at-bound T, refit/checkpoint mismatch,
  protocol-v3 rule); same `--dry-run` JSON shape; runs-dir containment unchanged; `--help`
  epilog and module docstring carry the one-command registration.
- Backend: `ModelInfo.experimental: bool = False` and `inference_override_note`
  (`"Recorded inference override: {path} -> {value}. {parity_note}"`, from the validated
  card only); `_newest_deployed_claim` unchanged; new backend test pins an experimental M1
  (newer `created_at` than V4) beside a deployed V4 — exactly one deployed claim.
- New `experiments/tests/test_register_m1_experimental.py` (4 tests): fixture Phase-19
  runs + tiny `context_mil`/mamba checkpoint in tmp dirs; `--dry-run` passes with the full
  M1 card and writes nothing; second/missing override exits 2; CV test access refuses (exit 7).
- Staged (git-ignored, byte-identical): `data/kaggle-output-phase20b-m1-cv-v2/runs/M1/lr1e-4/`
  copied to `experiments/runs/phase20d_m1_cv_v2/`. The D3 refit has NOT landed, so
  `experiments/runs/phase20d_m1_refit/` does not exist yet and no real registration ran.
- Probe (throwaway, deleted afterwards): the adapter `--dry-run` against the REAL staged CV
  plus a probe refit dir and fixture checkpoint produced a valid card with the real estimate
  0.841666… [0.7664, 0.9169], Owkin notice, null variant, no held-out block.

## Verification results

- Task 1 notebook: NOTEBOOK_OUTPUTS_OK (5 cells, outputs shown above).
- New tests: `src/ai` experimental file 14/14; experiments fixture file 4/4.
- `src/backend` full `test_analysis_api.py` + import guard + docs consistency: 80 passed;
  only `test_adr_references_resolve` fails — pre-existing on this branch
  (`docs/DECISIONS.md` itself cites reserved 76/77/78; untouched by this task, DECISIONS.md
  must not be edited per constraints).
- Full `src/ai` suite (foreground, one at a time): 5687 passed, 18 skipped, 1 failed —
  only `test_installed_metadata_reports_release_version` (`wsi-ai` 0.2.0 vs 1.0.0), the known
  pre-existing host issue named in the task constraints (reported, not fixed).
- `experiments/tests/test_refit_register.py` subset (license-refactor blast radius): 6/6.
- Frozen files untouched; real `data/models/checkpoints` empty; unrelated user files unstaged.

## The one command for the real refit (after D3 lands)

```bash
python experiments/register_model.py --checkpoint <refit checkpoint dir> --cv-run phase20d_m1_cv_v2 --refit-run phase20d_m1_refit --experimental --inference-override mixer_config.scan_backend=reference [--dry-run]
```

## Deviations

1. **Pre-existing failures (not fixed, out of scope):** `test_adr_references_resolve`
   (reserved ADR-76/77/78 cited in DECISIONS.md) and the `wsi-ai` metadata version test
   (0.2.0 vs 1.0.0 host issue). Both pre-date this task; DECISIONS.md edits are forbidden.
2. **Rule 1 fix:** the license-notice rename broke two `build_*` call sites and one line in
   the existing `test_model_card.py` (renamed-helper tracking) — fixed, 128/128 card tests pass.
3. **Rule 2 hardening:** the registry re-checks the override against the raw card bytes
   (fail-closed even when the card is otherwise invalid), beyond the plan's validated-card path.
4. **Omissions by design (plan-blessed):** the experimental card has no `training_data`
   block (no task config in this run layout) and no `bias_checks` (no bias files in this
   layout); the parity note cites K-03a and names the 20D refit parity record as pending D3.
