---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 18
subsystem: ablation-tooling
tags: [ablation, config, preflight, exit-codes, xr-01, xr-02, dr-01, dr-02, materialisation, dry-run]

requires:
  - phase: 09-agdpf-wsi-fusion-model-table-5-ablation
    provides: "09-11 runner.variant_context / selector_dims and the explicit fusion_scope rule; 09-13 the patient-grouped sensitivity split (freeze_cv_split.py --grouping patient --purpose sensitivity); 09-14 the public cv_common unit-loop helpers; 09-15 cv.role sensitivity pre-registration; 09-12 cohort_features_v1.json consumers"
provides:
  - "experiments/configs/ablation_table5.yaml (schema ablation-config/1.0): D-26/D-27 keys with the frozen v3 protocol, shared-hparams and primary-split pins"
  - "run_ablation.py: load_ablation_config, materialise_variant_config, variant_bytes, preflight (D-02 a-j with D-45 reason codes), unit_plan and the --dry-run printer; all D-28 flags declared"
  - "site_cohort_fixtures.run_cv_world(encoders=, protocol_tweak=), run_ablation_world, write_ablation_config: the three-encoder sited world every later ablation plan builds on"
  - "experiments/tests/test_ablation.py: 20 tests (preflight PASS and refusal matrix, materialisation guards, dry-run plan, source guard)"
affects: [09-19 cv stage and estimate, 09-20 analyze and stats, 09-21 sensitivity, 09-22 refit/freeze, 09-23 patient-split pin, 09-24..09-26 real runs]

actuals:
  tokens: 26850
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "ablation-config/1.0 is materialised into run_kind cv dicts per variant; the Phase 7 loaders get cfg_path = the tracked ablation yaml and cfg_bytes = variant_bytes (device left out of the bytes)"
    - "preflight raises CliError on the first failing item with {error, reason, message, exit_code}; Phase 7 loader failures are re-labelled with D-45 reasons by message class, the exit number is kept"
    - "the lock is read only under test_set_sha256; a lock named after the split-file sha is refused as legacy_lock_key before any count is read"

key-files:
  created:
    - experiments/configs/ablation_table5.yaml
    - experiments/run_ablation.py
    - experiments/tests/test_ablation.py
  modified:
    - src/ai/tests/site_cohort_fixtures.py

key-decisions:
  - "variant_bytes drops training.device: the device is a run-level override (D-29), so it changes neither a variant's config sha nor the run id; the dict handed to the loaders still carries it"
  - "The real config keeps training.seed 1337 (the V0 config and train_paper_defaults key), not D-27's seed_base: seed_base would be a recipe violation (exit 2) and an unknown training key"
  - "Preflight coverage reads the registry AND the on-disk caches: absent cache or registry status missing is missing_features, status misaligned / a row or cache only on another extraction / disagreeing part identities is misaligned_features (both exit 6, counts only in the message)"
  - "An absent cohort_features_v1.json is exit 2 config_invalid (as in analyze_cv, 09-12), an unreadable or sidecar-mismatched one exit 3 pin_sha_mismatch"
  - "--stage all also needs INFERENCE_PIPELINE_VERSION 1.1.0 (D-02 (i) lists refit and freeze, but all includes refit and must not fail after hours of CV)"
  - "Reasons added beyond D-45 (same exit numbers): legacy_lock_key (3), encoder_unavailable (2), training_recipe_mismatch (2), reference_run_mismatch (3), sensitivity_variants_mismatch (3)"

patterns-established:
  - "Ablation fixture world: run_ablation_world(tmp) freezes the primary split, amends v2, runs a synthetic V0 CV run, amends v3, freezes the patient split under v3, writes cohort_features_v1.json, registers a synthetic V0 and writes ablation.yaml; write_ablation_config rewrites it with tweaks"
  - "Refusal tests edit a copy of the ablation yaml (edit_config) and assert exit code plus the stderr reason; mutation checks keep them honest"

requirements-completed: [FUS-03]

coverage:
  - id: D1
    description: "The tracked ablation config ablation_table5.yaml holds the D-26/D-27 keys, pins the frozen v3 protocol, shared hparams and primary split, and materialises V0-V5 to run_kind cv configs whose recipe equals the paper defaults"
    requirement: FUS-03
    verification:
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_real_ablation_config_is_pinned_and_materialises"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_ablation_materialised_variant_configs"
        status: pass
    human_judgment: false
  - id: D2
    description: "run_ablation.py --preflight passes on a synthetic three-encoder world through the Phase 7 loaders and prints one JSON checklist with absolute paths and a zero held-out lock count"
    requirement: FUS-03
    verification:
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_preflight_passes_on_synthetic_world"
        status: pass
    human_judgment: false
  - id: D3
    description: "Every D-02 failure maps to the shared exit code with a distinct D-45 reason (protocol, split, patient split, split config, lock key, git, features, pipeline version, pins, amendment, runs-dir containment); the lock is read only under test_set_sha256"
    requirement: FUS-03
    verification:
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_preflight_reads_lock_by_test_set_sha256"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_ablation_refuses_protocol_sha_mismatch"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_ablation_missing_branch_cache_exit_6"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_ablation_mixed_extraction_ids_rejected"
        status: pass
    human_judgment: false
  - id: D4
    description: "--dry-run lists the repeat > fold > variant unit plan with the identical seed 1337+100r+k per (r, k) and writes nothing; the source guard keeps run_ablation.py free of legacy CVConfig field names and of a second runner"
    requirement: FUS-03
    verification:
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_ablation_dry_run_plan"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_no_legacy_cvconfig_fields_or_second_runner"
        status: pass
    human_judgment: false

duration: 31 min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 18: Table-5 ablation config, materialisation, preflight and dry-run Summary

**Tracked ablation-config/1.0 file with a D-02 (a)-(j) preflight on the Phase 7 loaders, V0-V5 materialised to cv configs (device kept out of the config bytes), and a repeat > fold > variant dry-run plan with identical seeds, proven on a three-encoder synthetic world**

## Performance

- **Duration:** 31 min (wall clock; about 20 min of it was the three full-suite runs)
- **Started:** 2026-10-18T08:44:22Z
- **Completed:** 2026-10-18T09:15:30Z (before this summary; the full src/ai run ended after it)
- **Tasks:** 3
- **Files modified:** 4 (3 created, 1 modified)

## Accomplishments

- `experiments/configs/ablation_table5.yaml` pins the frozen v3 protocol sha (`bc859...ea17`), the shared-hparams sha (`7bdecf...f0`), the primary split (`f3f3b5...ec5`), the D-26 variant table (V6 disabled), the patient-split slot (`split_sha256: null` until 09-23), the Phase 7 V0 reference run and the registered V0 id. Its training and model blocks equal `train_paper_defaults.yaml`, so the Phase 7 recipe check passes for every variant (a test pins this and the sha pins against the committed files).
- `run_ablation.py` reuses `cv_common.load_cv_inputs`, `check_preregistration`, `check_no_legacy_lock`, `read_lock`, `verify_cv_mapping` with `cfg_path` = the tracked yaml and `cfg_bytes` = `variant_bytes(...)` (DR-01, DR-02). `--preflight` prints one JSON checklist (stdout) or fails on the first item with `{error, reason, message, exit_code}`; `--dry-run` runs the preflight and prints the unit plan; stages and `--estimate` exit 2 "not available in this build" until 09-19..09-22.
- The three-encoder sited world (`run_ablation_world`) builds everything a real preflight reads: frozen primary and patient splits, v2 and v3 protocols, a synthetic V0 CV reference run, the `cohort-features/1.0` registry, a registered synthetic V0 and a synthetic `ablation.yaml`.
- Tracer gate auto-approved (user policy: auto-approve if green): the tracer verify (`tests/test_ablation.py tests/test_run_cv.py`, 41 passed) was re-run after the commit and was green before any expansion task started.
- Verification: experiments suite 554 passed (534 + 20 new), src/ai 1726 passed and 1 skipped (baseline unchanged). Real files under `data/` and `experiments/runs` were compared by path, size and mtime before and after the suites and are identical. No real-data run, no GPU use (lease was free).

## Task Commits

Each task was committed atomically:

1. **Task 1: three-encoder world, materialised variant configs, --preflight PASS end to end (tracer)** - `444d012` (feat)
2. **Task 2: preflight refusal matrix** - `1416150` (test)
3. **Task 3: materialisation guards, dry-run plan, no-second-runner source guard** - `68a467a` (test)

**Plan metadata:** recorded by the docs commit that carries this summary (docs: complete plan).

_Note: Tasks 2 and 3 are `tdd="true"`. The preflight, `unit_plan` and the dry-run printer were implemented in full in Task 1 (the tracer is the production slice and the plan scopes the whole D-02 preflight there), so the Task 2 and Task 3 tests passed on first run. See TDD Gate Compliance._

## Files Created/Modified

- `experiments/configs/ablation_table5.yaml` - the tracked ablation config (pins, variants, sensitivity slot, reference runs, budget, lease)
- `experiments/run_ablation.py` - CLI, config loader, materialisation, preflight, unit plan, dry-run
- `experiments/tests/test_ablation.py` - 20 tests: tracer, real-config pins, bad configs, refusal matrix (13), materialisation, dry-run, stage refusal, source guard
- `src/ai/tests/site_cohort_fixtures.py` - `run_cv_world(encoders=, protocol_tweak=)`, `run_ablation_world`, `write_ablation_config`, `ABLATION_*` constants (default `run_cv_world` output unchanged: `test_run_cv.py` and `test_cv_freeze.py` pass unchanged)

## Decisions Made

- `variant_bytes` leaves `training.device` out, so the device override never moves the config sha or the run id (D-29); everything else in the variant dict is part of the bytes.
- `training.seed` (not `seed_base`) in the real config: it is the V0 config and defaults key; `seed_base` would be a recipe violation and an unknown training key.
- Coverage (e) checks registry rows and on-disk caches; held-out rows are never inspected.
- Absent coverage registry: exit 2 `config_invalid` (as `analyze_cv`), unusable registry: exit 3 `pin_sha_mismatch`.
- `--stage all` needs pipeline 1.1.0 too; extra reason codes are listed in the frontmatter decisions.
- Materialised variants carry `dual_path = {**dual_path_common, fusion, fusion_scope, branch_roles}`; `fusion_scope` is derived (`bag` only for late_channel_attention) so the 09-11 contract rule holds; `branch_dims`, `in_dim`, `num_classes` are never configured (09-19 derives them with `selector_dims` and `variant_context`).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Function-scoped world instead of a module-scoped one**
- **Found during:** Task 2
- **Issue:** The plan asks for a module-scoped world built once with `tmp_path_factory`. The experiments suite's autouse isolation fixture points every `WSI_*` directory at the function-scoped `tmp_path`, so a shared world would live under another test's environment and would need path rebasing.
- **Fix:** The `world` fixture builds the world per test (about 5-8 s each, so the 20 tests add about 2.5 min to the experiments suite, which now takes 11.5 min).
- **Files modified:** experiments/tests/test_ablation.py
- **Verification:** all 20 tests pass; each test mutates its own copy freely.
- **Committed in:** 444d012, 1416150

**2. [Rule 1 - Bug in plan text] `seed_base` replaced by `seed` in the real config**
- **Found during:** Task 1
- **Issue:** D-27 names `seed_base` in the training block; `merge_training_config` and `recipe_problems` know only `seed`, so `seed_base` would exit 2 for every real run.
- **Fix:** `training.seed: 1337` like `tcga_nsclc_v0_cv.yaml`; the block equals `train_paper_defaults.yaml`.
- **Files modified:** experiments/configs/ablation_table5.yaml
- **Verification:** `test_real_ablation_config_is_pinned_and_materialises` compares the block with the defaults file.
- **Committed in:** 444d012

**3. [Rule 2 - Missing critical] Reasons and checks beyond the plan text**
- **Found during:** Task 1 and Task 2
- **Issue:** Several refusals had no D-45 code: a lock keyed by the split-file sha (`legacy_lock_key`), unavailable weights, a training/model block that differs from the reference V0 run's config copy, a reference run for another split/protocol/lr, patient-split variants that differ from the protocol's `cv.sensitivity.variants`.
- **Fix:** distinct reasons `legacy_lock_key`, `encoder_unavailable`, `training_recipe_mismatch`, `reference_run_mismatch`, `sensitivity_variants_mismatch` under the same exit numbers; the reference-run check implements D-02 (d) and the Phase 7 reference claim of (g).
- **Files modified:** experiments/run_ablation.py
- **Verification:** `test_preflight_reads_lock_by_test_set_sha256`, `test_ablation_refuses_patient_split_sha_mismatch`, `test_preflight_paths_stay_inside_the_runs_dir`.
- **Committed in:** 444d012, 1416150

---

**Total deviations:** 3 (1 blocking test-structure, 1 plan-text bug, 1 added critical checks)
**Impact on plan:** None on scope. All three keep the preflight stricter or the tests isolated; no scope creep.

## TDD Gate Compliance

Plan type is `execute`; Tasks 2 and 3 carry `tdd="true"`. The production branches they test (full preflight, `unit_plan`, dry-run) were written in Task 1, so the tests were committed after the implementation and passed on first run (no failing RED commit exists). To show they test what they claim, each guard was mutated and the matching test failed: legacy-lock check removed, git check disabled, on-disk coverage loop removed, pipeline-version check disabled, split-config comparison dropped, device kept in `variant_bytes`, an extra `in_dim` key in `dual_path`, `import torch` added to `run_ablation.py`. One mutation (the seed rule in `unit_plan`) cannot change the output because the split already builds seeds by that rule; the dry-run test pins the values against the split and the literal formula instead.

## Issues Encountered

- A first scratch run in a directory whose path contains a UUID-shaped session id made the Phase 7 run-dir scan report five identifier hits (the GDC UUID pattern); the pytest worlds (under pytest's tmp dir) are unaffected. The scratch world was moved to a short path and removed afterwards.
- `ruff --fix` run from the repository root reorders the test imports differently from the `experiments/` directory; the same warning appears on the untouched `test_run_cv.py`, so the repository style was left as ruff in `experiments/` leaves it.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 09-19 can build the CV stage on `_run_preflight`'s inputs, `materialise_variant_config` / `variant_bytes`, `unit_plan` and the cv_common unit-loop helpers; `branch_dims` come from `runner.selector_dims`, contexts from `runner.variant_context`.
- Real runs need, in this order: `sensitivity.patient_grouped.split_sha256` filled and committed (09-23), the new config committed clean (a trained preflight checks protocol, shared hparams and `ablation_table5.yaml` with `git ls-files` / `git status`), each real CV run analysed with n_boot 10000 and refit contracts carrying `training.ablation.eval_protocol_sha256` equal to the live protocol sha (09-17 hand-off).
- The real preflight has not been run (no real-data run in this plan); the real config is covered by pin and recipe tests only.

## Known Stubs

None. `--estimate` and the `--stage` values exit 2 "not available in this build" by design until plans 09-19..09-22; that is a tested refusal, not a placeholder in output.

## Self-Check: PASSED

- FOUND: experiments/configs/ablation_table5.yaml, experiments/run_ablation.py, experiments/tests/test_ablation.py, src/ai/tests/site_cohort_fixtures.py
- FOUND commits: 444d012, 1416150, 68a467a (also in `git log --grep=09-18`)
- Acceptance greps: `ablation-config/1.0` 1, split pin 1, protocol pin 1 in the config; the yaml assertions exit 0; `split_config_mismatch` (4) and `test_lock_count_nonzero` (2) in `run_ablation.py`
- Plan verification: `tests/test_ablation.py tests/test_run_cv.py` green (41 at the tracer gate); full experiments suite 554 passed; src/ai 1726 passed, 1 skipped

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*
