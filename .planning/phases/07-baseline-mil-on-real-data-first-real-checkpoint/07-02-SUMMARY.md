---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 02
subsystem: pre-registration
tags: [real-data, pre-registration, protocol-v1, split-freeze, xr-01, xr-02, main-checkout, one-way]

requires:
  - phase: 05-evaluation-protocol-and-cv-splits
    provides: write_frozen_v1, load_protocol, make_cv_split, SITE_CV_5X3, write_cv_split, TestLock keyed by test_set_sha256
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-01 cohort_extractions_v1.json (150/150 ok), 07-08 freeze_cv_split.py, 07-13 run_cv.py --check-protocol / --preflight, 07-19 template fixture decoupling"
provides:
  - "Committed frozen experiments/configs/eval_protocol.yaml (v1, sha prefix c28c1686ec1e), approved by the user at a blocking checkpoint"
  - "Git-ignored data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json + .sha256 (sha prefix f3f3b5dd45e0, REAL-VERIFIED freeze run manifest), --verify exit 0"
  - "experiments/configs/tcga_nsclc_v0_cv.yaml with cv.split_sha256 pinned and committed"
  - "Pilot-G preflight passing on the real cohort: test lock named by test.slide_ids_sha256 (prefix 809bb4c70f2f), access_count=0"
affects: [07-14, 07-17, 07-21, 07-22, phase-08, phase-09, phase-16]

actuals:
  tokens: 2900
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "One-way pre-registration: v1 committed and git-clean before the split freeze; the split sha is pinned in a committed config, the held-out lock key stays test.slide_ids_sha256"
    - "Live-file-reading tests are replaced by byte-copy fixtures once the live file is frozen (extends 07-19)"

key-files:
  created: []
  modified:
    - experiments/configs/eval_protocol.yaml
    - experiments/configs/tcga_nsclc_v0_cv.yaml
    - experiments/tests/test_run_cv.py

key-decisions:
  - "User approved the freeze with the verbatim reply approve-executor-commits; v1 is frozen exactly as drafted (no amendment)"
  - "cv.split_sha256 pins the split FILE sha (provenance); the held-out identity and lock key is test.slide_ids_sha256"
  - "Pilot G (10 GPU fits) is not run here; it belongs to 07-17 / 07-21 after 07-14 projections"

requirements-completed: [BAS-02]

coverage:
  - id: D1
    description: "Protocol v1 frozen in place from the template with status frozen, task_id, cohort_id and label_csv_sha256 equal to the task yaml, training_defaults_sha256, repeat_index_base 0, shared_hparams.learning_rate null and the cv block unchanged (equals SITE_CV_5X3)"
    requirement: BAS-02
    verification:
      - kind: other
        ref: "plan Task 1 automated verify (v1 ok) + run_cv.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --check-protocol (exit 0, 5 PASS lines)"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_protocol_template.py + test_run_manifest.py (24 passed, fixture copy)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Frozen CV split on the real cohort written by freeze_cv_split.py from one make_cv_split call: 15 outer folds, 150 pins, one refit split, one test hash; --verify exits 0; split file git-ignored"
    requirement: BAS-02
    verification:
      - kind: other
        ref: "freeze_cv_split.py ... --verify (exit 0, verified true) and the Task 3 acceptance python one-liner (ok)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Split sha pinned in the committed V0 config and pilot-G preflight passes on the real cohort with the lock file named by test.slide_ids_sha256 and access_count=0 (XR-01, XR-02 real)"
    requirement: BAS-02
    verification:
      - kind: other
        ref: "run_cv.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --preflight --pilot-g (exit 0, 10 PASS lines)"
        status: pass
    human_judgment: false
  - id: D4
    description: "The pre-registration decision itself (one-way scientific commitment) was a user decision"
    requirement: BAS-02
    verification: []
    human_judgment: true
    rationale: "Recorded as the user's verbatim reply at the blocking-human checkpoint; whether the registered values are scientifically right is the user's judgment, not a test."

duration: 24min
completed: 2026-10-15
status: complete
---

# Phase 7 Plan 02: Pre-registration (protocol v1, split freeze, sha pin) Summary

**Frozen eval protocol v1 (sha c28c1686ec1e) committed with the user's approval, the 150-slide site-preserved 5x3 CV split frozen and byte-verified (split sha f3f3b5dd45e0, test hash 809bb4c70f2f), and the split sha pinned in the committed V0 config with the pilot-G preflight passing on real data.**

## Performance

- **Duration:** about 24 min across the two executor runs (draft + checkpoint, then continuation)
- **Started:** 2026-10-15T17:17:48Z (continuation; the draft run preceded it)
- **Completed:** 2026-10-15T17:39:00Z
- **Tasks:** 3 (1 tracer, 1 decision checkpoint, 1 auto)
- **Files modified:** 3 (eval_protocol.yaml, tcga_nsclc_v0_cv.yaml, experiments/tests/test_run_cv.py)

## Accomplishments

- Protocol v1 frozen exactly as drafted: `status: frozen`, `task_id: tcga_nsclc_luad_lusc`, `cohort_id: coh_753356f030c51ef1`, `label_csv_sha256` 753356f030c5..., `training_defaults_sha256` 5197b5c6aef0..., top-level `repeat_index_base: 0`, `shared_hparams.learning_rate: null`, cv block unchanged (equals `SITE_CV_5X3`; sensitivity maps to `PATIENT_SENSITIVITY_CV_5X3`).
- Real split freeze: 150 slides = 120 development + 30 held-out, 3 repeats x 5 folds = 15 outer folds, 150 extraction pins, one refit split, `--verify` byte-identical (exit 0). Freeze run manifest `experiments/runs/tcga_nsclc_cv_split_v1/run_manifest.json`: kind `freeze_split`, honesty `REAL-VERIFIED`, status `completed` (git-ignored).
- Split sha pinned in `tcga_nsclc_v0_cv.yaml` (only that value changed) and committed; both pre-registration files are tracked and git-clean.
- `run_cv.py --check-protocol` now exits 0 (5 PASS lines, including "equals the frozen split config"); `--preflight --pilot-g` exits 0 with 10 PASS lines.

## Task 1 (tracer) - draft record, kept from the checkpoint run

The previous executor drafted v1 on a scratch copy (the in-place write was denied by the permission system before the user had approved; see Deviations). Semantic diff of template vs draft, exactly 6 changes plus a header comment:

| Key | Template | v1 |
|-----|----------|----|
| header comment | "Pre-registration template ..." | "Pre-registered evaluation protocol (07 D-11, D-12). Frozen: the only permitted change is the pilot-G amendment (protocol_version 2); anything else needs protocol_version 3 and a DECISIONS entry." |
| `status` | template | frozen |
| `task_id` | null | tcga_nsclc_luad_lusc |
| `cohort_id` | null | coh_753356f030c51ef1 |
| `label_csv_sha256` | null | 753356f0...a264 (equals the task yaml) |
| `repeat_index_base` (new, top level) | absent | 0 |
| `training_defaults_sha256` (new) | absent | 5197b5c6...04f4 |

Everything else is value-identical (remaining diff lines are YAML re-serialisation: flow to block style, `1.0e-4`/`5.0e-4` to `0.0001`/`0.0005`). Registered values: primary metric `cv_roc_auc` (co-reported balanced_accuracy, accuracy, macro_f1, brier); site-grouped 5 folds x 3 repeats, `fold_columns [fold, null, null]`, seed 1337; inner/refit splits 15 %; lr grid {1e-4, 5e-4} on V0 repeat 0 with tie tolerance 0.005 and tie break lower_lr; hypotheses H1-H3 with Holm, alpha 0.05, corrected repeated-CV t; bootstrap B 10000; temperature calibration on pooled OOF logits; test locked until Phase 16 (lock key `test_set_sha256`); shortcut review above CV ROC-AUC 0.95.

Continuation checks: the in-place `write_frozen_v1` returned sha prefix `c28c1686ec1e` and the file is byte-identical (`cmp`) to the scratch draft; `git diff --stat` before commit: `experiments/configs/eval_protocol.yaml | 138 +++++-----` (111 insertions, 27 deletions); the Task 1 automated verify printed `v1 ok`; Phase 5 template tests (`test_eval_protocol_template.py`, `test_run_manifest.py`) 24 passed.

## Task 2 - checkpoint reply (verbatim)

> approve-executor-commits

## Task 3 - freeze record (counts and 12-hex prefixes only; no ids)

- **Freeze:** `freeze_cv_split.py --task-config ... --protocol ... --extractions ... --out ...` exit 0, honesty REAL-VERIFIED; `--verify` exit 0 (`verified: true`). The `.sha256` sidecar equals `sha256sum` of the file.
- **Cohort:** 150 slides, 120 development, 30 held-out (15 LUAD / 15 LUSC; 30 patients; 5 sites, all aggregates). No test slide id or patient key printed anywhere.
- **Folds:** 15 outer folds (repeats 0-2, seeds 1337/1338/1339; fold source `column:fold` then `assigned`). Every fold identical in shape: train 82 (41 LUAD / 41 LUSC), inner-val 14 (7/7), validation 24 (12/12), 4 or 5 validation sites. Refit: train 102 (51/51), inner-val 18 (9/9), seed 1337. Matches the RESEARCH dry run (12+12 per val fold, inner 14, refit 102/18). `warnings: []`.
- **Hashes (prefixes):** protocol sha `c28c1686ec1e`, split file sha `f3f3b5dd45e0` (pinned), `test.slide_ids_sha256` / test_set_sha256 `809bb4c70f2f`, training defaults `5197b5c6aef0`.
- **Preflight (`--preflight --pilot-g`, exit 0):** all 10 lines PASS, including `split_pin: cv.split_sha256 matches the split file`, `legacy_lock: no lock file named after the split sha`, `test_lock: data/eval_locks/tcga_nsclc_luad_lusc/809bb4c70f2f....json key=test_set_sha256 access_count=0` (file named by the test hash, not the split-file sha; XR-01 real), `features: all 120 development slides resolve at their pinned extraction`, `gpu_holder: none`.
- **Verify chain:** plan Task 3 `<verify>` conditions all hold: freeze `--verify` exit 0, preflight exit 0, both configs tracked and git-clean, the split file git-ignored (`.gitignore:235 /data/*`). Task 3 acceptance python (15 folds, test hash recomputed from the sorted ids) prints `ok`.

## Task Commits

1. **Task 1 (tracer): draft v1, validate end to end** - no commit by design (draft validated on a scratch copy, then written in place at the start of Task 3).
2. **Task 2 (decision, blocking-human)** - no commit; reply recorded above.
3. **Task 3a: freeze eval_protocol v1** - `4d8aa67` (pre-register(07), message states the user's approval)
4. **Task 3b: pin cv_split_v1 sha in the V0 config** - `5ae1a86` (pre-register(07), message states the user's approval)
5. **Test decoupling (deviation, Rule 1)** - `b4a0ec1` (test(07-02))

**Plan metadata:** the docs(07-02) commit that follows this file.

## Files Created/Modified

- `experiments/configs/eval_protocol.yaml` - frozen v1 pre-registration (committed)
- `experiments/configs/tcga_nsclc_v0_cv.yaml` - `cv.split_sha256` pinned (one value)
- `experiments/tests/test_run_cv.py` - two live-file assumptions removed (see Deviations)
- Git-ignored, not committed: `data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` (+ `.sha256`), `experiments/runs/tcga_nsclc_cv_split_v1/run_manifest.json`

## Decisions Made

- The freeze is v1 exactly as drafted; any further change goes through the D-12 amendment (shared learning rate, protocol_version 2) or protocol_version 3 with a DECISIONS entry.
- Pilot G (10 GPU fits) is deliberately not run in this plan; preflight only.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Two experiments tests assumed the live protocol is a template / the pin is null**
- **Found during:** Task 3 (full suite run after the freeze, as required by the project notes)
- **Issue:** `test_check_protocol_v1_is_pending_and_template_exits_2` used the live `configs/eval_protocol.yaml` as its "template" input (07-19 decoupled only the Phase 5 template tests), and `test_v0_config_training_matches_paper_defaults` asserted `cv.split_sha256 is None`, which this plan exists to change.
- **Fix:** the first test now reads the existing byte-copy fixture `site_cohort_fixtures.TEMPLATE_PROTOCOL`; the second asserts a 64-hex pin (the split file is git-ignored, so the test cannot depend on it).
- **Files modified:** `experiments/tests/test_run_cv.py`
- **Verification:** experiments suite 370 passed; `src/ai` suite exit 0 (1 skip, `test_filelock.py:133`); `src/backend` suite green (1 skip, `test_phase7_real_tcga.py:104`, awaiting the 07-22 V0 model)
- **Committed in:** `b4a0ec1`

### Environment note (not a plan defect)

**2. [Permission denial] The previous executor's in-place draft write was denied before user approval**
- The command `write_frozen_v1("experiments/configs/eval_protocol.yaml", ...)` was denied by the permission system during Task 1, was not worked around, and the draft was validated on a scratch copy instead (nothing in the tracked tree changed). After the user's `approve-executor-commits`, the same call ran in place without denial and produced bytes identical (`cmp`) to the scratch draft and the same sha prefix `c28c1686ec1e`.

---

**Total deviations:** 1 auto-fixed (Rule 1) plus 1 environment note
**Impact on plan:** No scope creep; the test edits only remove assumptions that the planned freeze invalidates.

## Issues Encountered

- `--check-protocol` already exits 0 right after v1 is written (before the pin); it does not check the split pin. The pin is checked by `--preflight` (`split_pin`), which passed after the pin commit.
- The `.sha256` sidecar holds `<hex>  cv_split_v1.json`; the pin uses the first 64 hex characters.

## Known Stubs

None.

## Threat Flags

None. T-07-69 (no freeze without consent: blocking-human reply before any commit), T-07-70 (split substitution: `--verify` byte comparison, sha pinned in a committed config, git-clean preflight) and T-07-71 (test membership: counts and hash prefixes only) are mitigated; no new endpoints, auth paths or schema.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 07-14 / 07-17 / 07-21: protocol v1 committed, split frozen and pinned, `--preflight --pilot-g` passes (10 PASS lines), the held-out lock has `access_count=0`.
- Pilot G (10 GPU fits) and the real V0 cross-validation are not run; they are 07-17 / 07-21. The amendment (protocol_version 2) is still pending and is the only permitted change to the frozen protocol.

## Self-Check: PASSED

- Files: `experiments/configs/eval_protocol.yaml`, `experiments/configs/tcga_nsclc_v0_cv.yaml`, `experiments/tests/test_run_cv.py` FOUND; git-ignored split and sidecar FOUND.
- Commits in `git log`: `4d8aa67`, `5ae1a86`, `b4a0ec1` FOUND.
- Acceptance re-run: freeze `--verify` exit 0, preflight exit 0, `git status --porcelain` empty for both configs, tracked, split ignored, Task 3 python acceptance `ok`.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-15*
