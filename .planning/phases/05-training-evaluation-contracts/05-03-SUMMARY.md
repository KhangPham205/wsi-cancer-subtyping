---
phase: 05-training-evaluation-contracts
plan: 03
subsystem: experiments-cli
tags: [train-mil-cli, test-gate, run-manifest, exit-codes, gpu-lease, xr-12, xr-01]
status: complete

requires:
  - phase: 05-training-evaluation-contracts
    provides: "05-08 run_training seam + paper defaults, 05-10 gpu_session, 05-11 lease CLIs, 05-14 run manifest + protocol sha, 05-15 TestLock, 05-04 run-dir paths, 05-01/05-05 splits + public_task_dict"
provides:
  - "experiments/train_mil.py: thin CLI over run_training with D-43 test gate, run_manifest.json, shared exit codes 0/2/3/4/5/6, GPU lease flags + lease config block"
  - "Config keys training_defaults, architecture, features.encoders, lease; flags --new-test-access, --reason, --confirm-test-access"
  - "report.json schema train-report/1.1 (test_access, encoders, feature_selection.selectors, class_weights_note, public_task_dict task)"
affects: [05-17, phase-07, phase-16]

requirements-completed: [TRN-01, EVL-02, EVL-03, CV-02, RUN-01]

actuals:
  tokens: 13000
  tasks: 3
  commits: 6
plan_head_before: ed028853bda0890c22b950def4390e4cdacef499
plan_head_after: 1806721aa97347f8a773fcef90bfc8d16baf2b25

key-files:
  created:
    - experiments/tests/test_train_mil_contracts.py
  modified:
    - experiments/train_mil.py
    - experiments/configs/train_abmil.yaml

key-decisions:
  - "All tabled failures go through one CliError(code, message, payload) caught in main(); no bare SystemExit remains"
  - "Missing feature caches are detected in a preflight (resolve_bags over train/val/test) BEFORE the GPU lease is taken, so exit 6 never waits on or holds the lease"
  - "Legacy features.encoder_id becomes a single encoder entry with role 'primary'; features.encoders roles are passed to TrainingContext.encoder_roles; mixing both styles is exit 2"
  - "training_defaults, architecture and feature-style validation run before the run directory is created and before any CUDA call"

duration: ~20 min (Task 3 + summary, this executor); Tasks 1-2 by an earlier executor
completed: 2026-10-11
---

# Phase 5 Plan 03: train_mil on the Phase 5 contracts Summary

`experiments/train_mil.py` is now a thin CLI over `run_training`. It gates the held-out test set through the content-keyed `TestLock`, writes `report.json` (`train-report/1.1`) and `run_manifest.json` (with the protocol sha and the access count) for every completed run, and uses the shared exit-code table with machine-readable stderr for GPU contention (5) and missing features (6). It also accepts the paper-default recipe, other architectures and multi-encoder configs. `test_experiment_scripts.py` passes without being changed.

## Accomplishments

- **Task 1 (tracer, `4313042` RED / `dbbd9d7` GREEN):** follows the D-31 order: validate, load task/dataset, `assert_run_dir_allowed`, split, selectors, `gpu_session` around `run_training(eval_sets={"train", "val"})`, the test gate, `evaluate_ids` on test, report, manifest, then a stdout summary with `resolved_paths_summary`. The test gate gives `granted`, `refused` (exit 4) or `locked_not_evaluated` (exit 0 with a NOTE). Every run prints `access_count_line`.
- **Task 2 (`5610099` RED / `300fe53` GREEN):** exit 2 covers config, lease off with a CUDA device, run dir outside runs, and `--new-test-access` without `--reason`. Exit 3 covers a run dir that already exists and mixed feature identities. Exit 4 is a refused test access, exit 5 is `gpu_busy` and exit 6 is `missing_features`. Lease flags override the config `lease:` block, which in turn overrides the defaults (auto, 1800 s, no Ollama host, 1.0 GiB).
- **Task 3 (`939f334` RED / `1806721` GREEN):** `training_defaults` is merged with `merge_training_config` (a missing `learning_rate` gives exit 2). `architecture` is checked against `supported_architectures()` (an unknown one gives exit 2). `features.encoders` builds one selector per role and passes the roles to `encoder_roles` (using both feature styles gives exit 2). The `train_abmil.yaml` change adds comments only (the parsed YAML values are identical before and after).

## Example stderr JSON (captured from the real CLI on the synthetic fixture)

Exit 5, GPU lease held by another holder, `--gpu-lease on --lease-wait-s 0.3`:

```json
{"error": "gpu_busy", "reason": "lease_timeout", "message": "GPU busy: held by cli 'test' (pid 38910) since 2026-10-11T16:12:30.862358Z; waited 0 s."}
```

Exit 6, patch signature that matches no cache (count only, no slide ids or paths):

```json
{"error": "missing_features", "n_missing": 38, "message": "38 slide(s) have no compatible feature cache (run experiments/prepare_features.py, or set missing_features: skip)"}
```

## Tests

Run with `PYTHONPATH=<worktree>/src/ai`. Without it, `wsi_ai` resolves to the main checkout. With it set, `wsi_ai.__file__` was confirmed to be inside the worktree.

- `test_train_mil_contracts.py`: 16 collected, 16 pass. That is the 14 required by the plan plus `test_both_feature_styles_exit_2` and `test_unknown_architecture_exit_2`.
- experiments suite (`pytest tests`): 27 passed, 3 skipped. The skips are encoder weights and real data not being installed. `test_experiment_scripts.py` is unmodified (`git diff ed02885 -- experiments/tests/test_experiment_scripts.py` is empty).
- XR-12 selection (`test_train_mil_contracts.py test_gpu_lease_cli.py -k exit`): 13 passed, 13 deselected.
- src/ai: 513 passed, 14 skipped. src/backend: 97 passed, 17 skipped. No failures.
- Acceptance greps: `raise SystemExit("` gives 0, `def train_mil|evaluate_bags(` gives 0, the two stderr-JSON lines are present, and the four contract call sites are present.

## TDD note

The Task 3 RED commit (`939f334`) had 4 of its 7 new tests failing: paper defaults, two-encoder, both styles and unknown architecture. The other three new tests (real-provenance confirmation, new access counts two, sanitised task block) already passed at RED. The gate flags, `public_task_dict` and the key-only dataset summary all landed in Tasks 1-2, so these tests now act as end-to-end regression tests rather than RED evidence.

## Deviations from Plan

**1. [Behavioural - missing-features preflight before the lease] (Task 2, `300fe53`).** `_preflight_features` resolves bags for train, val and test before `gpu_session` is entered. A missing cache therefore exits 6 without waiting on or taking the GPU lease. If the lease is busy and caches are also missing, the result is 6, not 5. The plan only specified mapping `MissingFeaturesError` raised from `run_training`; that mapping is still in place for `skip`-mode edge cases and for `evaluate_ids`.

**2. [Behavioural - extra test-access status and exit-4 stderr JSON] (Task 1/2).** A split with no test partition writes `test_access.status = "no_test_set"` (count 0). This is a fourth status beyond the plan's three. Exit 4 also prints a stderr JSON line `{"error": "test_access_refused", "reason": <reason_code>, "message": ...}`, which the plan did not ask for.

**3. [Behavioural - selector errors after the run dir exists].** Encoder-weights-unavailable and unknown-encoder (real provenance) errors are raised while the selectors are built, which happens after the run directory is created. That leaves a run dir holding `config.yaml` and `split.json` on exit 2. This is the same as the Phase 3 behaviour. The new Task 3 validations (training_defaults, architecture, feature style) run before the run dir is created.

**4. [Rule 2 - extra tests]** `test_both_feature_styles_exit_2` and `test_unknown_architecture_exit_2` cover exit-2 rows of the table that had no named test.

**5. [Process] Interrupted executor.** Task 3's RED tests were written by an earlier executor that was interrupted and left them uncommitted. They were checked against the plan's Task 3 behaviours, kept as they were, and committed as `939f334`.

**6. [Process] Plan commit ledger file not present.** `plan_head_before` is the parent of the first 05-03 commit (`ed02885`). `commits: 6` counts the 05-03 commits only. `git rev-list --count ed02885..HEAD` gives 15 because the branch also contains merged 05-11 and phase05 commits.

**Lint note (out of scope, not fixed):** ruff reports F811 (fixture re-import pattern) and PLW1510 in `test_train_mil_contracts.py`. These come from the Task 1 test layout and follow the established fixture-import pattern. `train_mil.py` is ruff-clean.

## Known Stubs

None.

## Threat Flags

None. T-05-06..09 mitigations are implemented and tested as planned (test gate, sanitised outputs, run-dir guard, lease without CPU fallback).

## Self-Check: PASSED

- FOUND: experiments/train_mil.py, experiments/tests/test_train_mil_contracts.py, experiments/configs/train_abmil.yaml
- FOUND commits: 4313042, dbbd9d7, 5610099, 300fe53, 939f334, 1806721 (all ancestors of HEAD)
