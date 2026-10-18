---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 21
subsystem: experiments
tags: [sensitivity, patient-grouped, site-effect, descriptive, fus-05, ablation, report]

requires:
  - phase: 09-13
    provides: cv_split_patient_v1.json (purpose sensitivity, primary_split_sha256)
  - phase: 09-15
    provides: role-aware check_preregistration / verify_cv_mapping, relaxed site baseline for a sensitivity split
  - phase: 09-19
    provides: the --stage cv unit loop, lease rule, resume, manifests and the D-40 overrides
  - phase: 09-20
    provides: the analyze path (analyze_cv per variant) and stats_compare.render_report
provides:
  - "run_ablation --stage sensitivity: V0 and V4 on the patient-grouped split through the same unit loop as --stage cv"
  - "sensitivity/<V>/ (the layout of variants/<V>) analysed through analyze_cv"
  - "sensitivity/site_effect.json (schema site-effect/1.0): per variant and scheme unit AUROC mean/SD, pooled-OOF AUROC per repeat with patient-cluster bootstrap CIs, gap, interpretation_code, both split shas, descriptive label"
  - "REPORT.md sensitivity section rendered from site_effect.json only (descriptive, no p-value)"
affects: [09-22 refit/freeze/all stages, 09-23 real freeze, 09-26 real ablation run, Phase 16 reporting]

actuals:
  tokens: 16700
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "one _run_units loop parameterised by scheme (primary | sensitivity) instead of a second copy"
    - "stage-specific record added to the top-level manifest with update_run_manifest (no full rewrite, cv-stage record kept)"
    - "descriptive classifier with a 1e-12 float guard at the boundary"

key-files:
  created: []
  modified:
    - experiments/run_ablation.py
    - experiments/stats_compare.py
    - experiments/tests/test_ablation.py
    - .planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/deferred-items.md

key-decisions:
  - "interpretation_code classifies the UNIT-MEAN gap (patient_grouped minus site_preserved); the pooled gaps per repeat are reported next to it, not classified (D-39 leaves the basis open; the unit mean is the protocol's primary-metric basis). The basis is written into the file (interpretation_rule.basis)."
  - "--stage sensitivity requires --resume of an analysed, completed cv run and takes no --variants (the comparison needs the site-preserved summary.json of each sensitivity variant); it re-renders REPORT.md itself so the section appears without a second command."
  - "The top-level run manifest keeps its cv-stage record: the stage adds a `sensitivity` block with update_run_manifest; the manifest status only changes (to refused_test_lock) when the lock count moves, a diverged sensitivity unit is recorded in the block and in sensitivity/<V>/run_manifest.json."
  - "A missing AUROC field in a summary.json is an incomplete_run (exit 2) rather than a recompute with cluster_bootstrap: analyze_cv always writes the fields, so the optional recompute path would be dead code."

patterns-established:
  - "Sensitivity variants live in the same run directory as the primary ones, in sensitivity/<V>, with the variants/<V> layout, so analyze_cv, final_scan and the manifests need no special case."
  - "The report section is a pure function of site_effect.json (an unknown schema renders no numbers)."

requirements-completed: [FUS-05]

duration: 30min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 21: FUS-05 patient-grouped sensitivity stage Summary

**`run_ablation.py --stage sensitivity` trains V0 and V4 on the patient-grouped split through the shared unit loop, analyses both through Phase 7 `analyze_cv` and writes a descriptive `sensitivity/site_effect.json` (site-effect/1.0) and a REPORT section with no p-value.**

## Performance

- **Duration:** about 30 min (full experiments suite 12 min 40 s of it)
- **Started:** 2026-10-18T12:35:40Z
- **Completed:** 2026-10-18T13:05:00Z
- **Tasks:** 2 (1 tracer, 1 tdd)
- **Files modified:** 3 source/test files (+ deferred-items.md)

## Accomplishments

- **One loop for both schemes.** `run_cv_stage` was split: `_run_units(scheme, ...)` (pre-lease checks, one GPU session, resume, per-variant manifests) now serves `--stage cv` (`variants/<V>`) and `--stage sensitivity` (`sensitivity/<V>`). `_VariantRun.directory()`, `_build_variants(scheme=, repeats=)` and `unit_plan(repeats=)` carry the scheme; no second training loop and no run_cv import (source guard test still green). The D-30 byte-equality of the `training` blocks is asserted over the primary and the sensitivity configs together.
- **Sensitivity configs are role-aware.** Each materialised sensitivity config has `cv {split_file, split_sha256, role: sensitivity, primary_split_sha256}` and no `refit_model_id`; the preflight (j) applies the 09-15 role rules and the exit-3 `sensitivity_variants_mismatch` check against the protocol's `cv.sensitivity.variants`.
- **Same test lock.** Both splits resolve to one TestLock key (`test_set_sha256`); the per-variant manifests record the same `test_set_sha256` / `lock_file_rel` as the primary, count 0 before and after, and a count of 1 exits 4 in the preflight before any unit or sensitivity directory exists.
- **`site_effect.json`.** `write_site_effect(run_dir, protocol)` reads only the per-variant `cv/summary.json` (+ manifest) of both schemes: unit AUROC mean/SD, pooled-OOF AUROC per repeat with the patient-cluster bootstrap CI (`cluster_key patient_key`, B and seed as `analyze_cv` recorded them, protocol B kept as `protocol_bootstrap_B`), `gap` (unit mean and pooled per common repeat), `interpretation_code` (`classify_gap`: |gap| <= 0.02 no_material_gap with a 1e-12 float guard, > 0.02 patient_grouped_higher, < -0.02 patient_grouped_lower, `undefined` for a missing AUROC), both split shas (cross-checked against the run manifest, exit 3) and the label `descriptive sensitivity analysis; partitions differ; no paired test`. No test statistic or p-value is in the file.
- **D-40 override honoured.** `overrides.sensitivity_repeats` from the run manifest limits the stage to repeat 0 units; the per-variant manifests count 3 planned units, the file records the override and `n_units`/`n_repeats` per scheme, the report states it; a second invocation resumes without retraining.
- **REPORT section.** `stats_compare._sensitivity_lines` is tightened to the pinned layout (scheme table with units, unit AUROC mean/SD and pooled AUROC per repeat with CI; gap line; a `Descriptive only:` reading per interpretation code; the D-40 override note). The stage re-renders `REPORT.md` through `stats_compare` after writing the file. Wording avoids p-values, better/worse and the banned phrases; an unknown schema renders no numbers.
- **Tests:** 8 new tests in `experiments/tests/test_ablation.py`: the six named in the plan plus `test_sensitivity_stage_refuses_unusable_runs` and `test_sensitivity_diverged_unit_is_recorded_and_blocks_the_site_effect`. test_ablation.py 53 passed; the whole experiments suite 587 passed (baseline 579 + 8) in 12 min 40 s.

## Tracer gate

Tracer gate auto-approved (user policy: auto-approve if green). After the Task 1 commit the tracer `<verify>` (`pytest tests/test_ablation.py -k "sensitivity or cv_stage"`) was re-run green (2 passed) and the full test_ablation.py file passed (46 at that point); expansion tasks followed.

## Task Commits

1. **Task 1 (tracer): --stage sensitivity trains and analyses V0/V4 on the patient split and writes site_effect.json** - `3bec9fe` (feat)
2. **Task 2 (tdd): sensitivity refusals, interpretation boundaries and the REPORT section**
   - RED/tests: `080b762` (test) - the REPORT test failed against the generic renderer first (confirmed by running it against the pre-change `stats_compare.py`); the refusal, lock-key, boundary and repeats tests exercise behaviour whose implementation landed in the Task 1 tracer, so they were green on first run
   - GREEN: `78e6ec2` (feat) - tightened `_sensitivity_lines`, REPORT re-render in the stage

**Plan metadata:** see the final docs commit (SUMMARY, STATE, ROADMAP).

## Files Created/Modified

- `experiments/run_ablation.py` - `_run_units`, `_UnitsOutcome`, `run_sensitivity_stage`, `write_site_effect`, `classify_gap`, `_analyze_directory`/`_analysis_n_boot` (shared with `--stage analyze`), scheme-aware `_VariantRun`/`_build_variants`/`unit_plan`, CLI dispatch.
- `experiments/stats_compare.py` - `_sensitivity_lines` against the site-effect/1.0 layout (replaces the generic `_flatten` rendering).
- `experiments/tests/test_ablation.py` - the sensitivity tests, the full-layout `site_effect_fixture`.
- `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/deferred-items.md` - the check_protocol note and pre-existing ruff findings.

## Decisions Made

See `key-decisions` above. The interpretation basis (unit-mean gap) is the one judgement the plan left open; it is recorded inside `site_effect.json`.

## Orchestrator carry-over

1. **`cv_common.check_protocol` (09-15 item): not touched, recorded.** Nothing in the 09-21 path goes through it. `--stage sensitivity`, its preflight (j) and the analysis use the role-aware `check_preregistration` and `verify_cv_mapping(split_role=)`; `check_protocol` is reachable only through `run_cv.py --check-protocol`. It remains non-role-aware (it would FAIL its `cv_config` and `amendment` lines for a `cv.role: sensitivity` config) and is logged in `deferred-items.md` for whoever wants `--check-protocol` on a sensitivity config.
2. **`_sensitivity_lines` (09-20 item): done.** Once the schema was fixed (Task 1) the renderer was tightened to it (table per variant, gap line, descriptive reading per code, override note), keeping the descriptive-only wording from the 09-10 wording module (`DESCRIPTIVE_PREFIX`; no p-value, no better/worse). A test proves the section is a pure function of the JSON and that no banned phrase or p-value appears for any interpretation code.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical functionality] REPORT.md is re-rendered by the sensitivity stage itself**
- **Found during:** Task 2
- **Issue:** the plan adds the section to `render_report`, but the stage order is cv -> analyze -> sensitivity, so the REPORT written by `--stage analyze` never contains the section unless something renders again after `site_effect.json` exists.
- **Fix:** `run_sensitivity_stage` calls `stats_compare --render-report` after writing `site_effect.json` (inside the final scan window).
- **Files modified:** experiments/run_ablation.py
- **Verification:** `test_report_sensitivity_section_descriptive_label` (REPORT of a sensitivity run holds the section and equals a re-render of the JSON).
- **Committed in:** 78e6ec2

**2. [Rule 2 - Missing critical functionality] The top-level manifest is updated, not rewritten**
- **Found during:** Task 1
- **Issue:** `write_run_manifest` is a full rewrite and would have dropped the `analysis` block `--stage analyze` adds (and the cv `variants`/`units` records).
- **Fix:** the stage uses `update_run_manifest(sensitivity=...)`; the cv-stage record and `analysis` survive (asserted in the tracer test).
- **Files modified:** experiments/run_ablation.py
- **Committed in:** 3bec9fe

**3. [Rule 2 - Missing critical functionality] Pre-checks the plan did not spell out**
- **Found during:** Task 1
- **Issue:** a sensitivity stage on an unanalysed or incomplete run would train 12 units and only then fail to compute the site-preserved side.
- **Fix:** exit 2 `incomplete_run` before the lease for a run whose manifest is not `completed` or whose `variants/<V>/cv/summary.json` is missing; `--variants` and a missing `--resume` are refused (exit 2); `write_site_effect` cross-checks the split shas of every variant manifest against the run manifest (exit 3).
- **Files modified:** experiments/run_ablation.py
- **Verification:** `test_sensitivity_stage_refuses_unusable_runs`, `test_site_effect_interpretation_boundaries`.
- **Committed in:** 3bec9fe

---

**Total deviations:** 3 auto-fixed (3 missing critical, all Rule 2). **Impact on plan:** all necessary for correctness; no scope creep. The only plan item not implemented literally is the optional `cluster_bootstrap` recompute "if a field is missing" (a missing field is refused as `incomplete_run` instead; see key-decisions).

## Issues Encountered

None. The tracer and every expansion test were green on first run except the intended RED of the REPORT test.

## Known Stubs

None. (`overrides`, `n_boot` and the like are real values read from the run; the synthetic AUROCs in tests are fixture numbers and are never reported as performance.)

## Threat Flags

None beyond the plan's register: T-09-79 (same lock key, count read before and after, role checks) is covered by `test_sensitivity_uses_same_test_lock_key`, T-09-80 (descriptive label, no p-value) by the tracer test and the report test, T-09-81 (variants chosen post hoc) by `test_sensitivity_variants_must_equal_protocol`. No new endpoint, auth path or file access outside the run directory.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- `_run_units(scheme=...)`, `_analyze_directory` and `write_site_effect` are ready for 09-22 (`--stage refit/freeze/all`); `all` = cv -> analyze -> sensitivity -> refit can call `run_sensitivity_stage` on the same run directory.
- Real data untouched: no file under `data/` or `experiments/runs` was modified (mtime check after the full suite); the GPU lease was free; the suite ran on CPU synthetic worlds only.
- Open item for later (not blocking): `cv_common.check_protocol` role-awareness (deferred-items.md).

## Self-Check: PASSED

Files found: experiments/run_ablation.py, experiments/stats_compare.py, experiments/tests/test_ablation.py, deferred-items.md. Commits found: 3bec9fe, 080b762, 78e6ec2. Acceptance greps: `site-effect/1.0` 1, label 1, `def _run_units` 1. Plan verification `pytest tests/test_ablation.py` 53 passed; full experiments suite 587 passed.

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*
