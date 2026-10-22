---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 12
subsystem: evaluation
tags: [phase7-extension, nested-run-refs, skip-probes, multi-encoder-probes, dr-03, dr-08]

requires:
  - phase: 07-baseline-mil-cv
    provides: analyze_cv.py, refit_model.py, cv_common.resolve_run_ref, bias probes
  - phase: 08-feature-encoders
    provides: cohort_features_v1.json coverage registry (cohort-features/1.0)
provides:
  - analyze_cv.py and refit_model.py resolve a CV run nested inside the runs dir (variants/<V>)
  - analyze_cv.py --skip-probes (strata and confounder baselines only; analysis.probes "skipped")
  - bias.mean_pooled_features sequence form (pool each part, concatenate in order)
  - cohort_batch.COHORT_FEATURES_FILE and load_cohort_features (schema + sidecar verified)
  - analyze_cv._feature_ids reads encoder-ordered feature ids from the coverage registry for 2+ encoder runs
affects: [09-17, 09-19, 09-20, 09-21, 09-24, run_ablation, register_model]

actuals:
  tokens: 6548
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "A skipped analysis step is recorded in the manifest and its stale outputs are removed, so the run directory never contradicts the manifest"
    - "Registry-driven feature ids per encoder, never hard-coded; held-out rows are skipped on slide_id before any field is read"

key-files:
  created: []
  modified:
    - experiments/analyze_cv.py
    - experiments/refit_model.py
    - experiments/tests/test_analyze_cv.py
    - experiments/tests/test_refit_register.py
    - src/ai/wsi_ai/evaluation/bias.py
    - src/ai/wsi_ai/datasets/cohort_batch.py
    - src/ai/wsi_ai/evaluation/cv_analysis.py
    - src/ai/tests/test_bias_checks.py
    - src/ai/tests/test_cohort_batch.py
    - src/ai/tests/test_cv_analysis.py

key-decisions:
  - "analysis.probes is recorded only when probes were skipped ('skipped'); a full analysis keeps the Phase 7 manifest analysis block byte-identical (existing test pins it)"
  - "--skip-probes removes probe files left by an earlier full analysis of the same run directory so the directory agrees with the manifest"
  - "A missing coverage registry exits 2 (run the verify step first); an unreadable, sidecar-mismatched or wrong-schema one exits 3; a dev slide not ok on its pinned extraction exits 6"

patterns-established:
  - "Report renderer states 'probes not run' from null probe entries; the CLI carries no free-form report text"

requirements-completed: [FUS-03, FUS-04]

coverage:
  - id: D1
    description: "analyze_cv --run and refit_model --cv-run accept a nested <runs>/<ablation_run>/variants/<V> run; a path outside the runs dir still exits 2"
    requirement: "FUS-03"
    verification:
      - kind: unit
        ref: "experiments/tests/test_analyze_cv.py#test_analyze_accepts_nested_variant_run"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_analyze_cv.py#test_analyze_refuses_run_outside_runs_dir"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_refit_register.py#test_refit_accepts_nested_cv_run"
        status: pass
    human_judgment: false
  - id: D2
    description: "analyze_cv --skip-probes writes strata and confounder baselines only, records analysis.probes skipped, and the report states the probes were not run; default run unchanged"
    requirement: "FUS-03"
    verification:
      - kind: unit
        ref: "experiments/tests/test_analyze_cv.py#test_analyze_skip_probes_writes_strata_only"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_analyze_cv.py#test_analyze_without_skip_probes_unchanged"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_analysis.py#test_report_md_states_skipped_probes"
        status: pass
    human_judgment: false
  - id: D3
    description: "mean_pooled_features pools an ordered sequence of feature ids per slide (concatenation), unchanged for a single id"
    requirement: "FUS-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_bias_checks.py#test_mean_pooled_features_concatenates_parts"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_bias_checks.py#test_mean_pooled_single_id_unchanged"
        status: pass
    human_judgment: false
  - id: D4
    description: "load_cohort_features verifies schema and sidecar; analyze_cv takes two-encoder probe ids from the coverage registry (sha cross-check exit 3, not-ok dev slide exit 6, held-out rows never read)"
    requirement: "FUS-04"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_load_cohort_features_checks_schema_and_sidecar"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_analyze_cv.py#test_multi_encoder_probe_ids_from_registry"
        status: pass
    human_judgment: false

duration: 17 min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 12: Nested run refs, --skip-probes and two-encoder probe features Summary

**Phase 7 analysis and refit CLIs now accept `variants/<V>` run directories, can skip the site/scanner probes with a manifest-recorded `--skip-probes`, and pool two-encoder probe features from the Phase 8 coverage registry (`bias.mean_pooled_features` sequence form + `cohort_batch.load_cohort_features`).**

## Performance

- **Duration:** 17 min (wall clock, dominated by the slow synthetic-CV test files)
- **Started:** 2026-10-18T03:17:27Z
- **Completed:** 2026-10-18T03:34:49Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 10

## Accomplishments

- `cv_common.resolve_run_ref` replaces the direct-child resolver in `analyze_cv._run` and `refit_model._run` (DR-03); nested variant runs work, paths outside `experiments_runs_dir()` still exit 2 (T-09-40).
- `--skip-probes`: no probe computed (also no mean pooling), no `site_probe.json`/`scanner_probe.json`, strata and confounder baselines still written, `run_manifest.analysis.probes == "skipped"`, REPORT.md says the probes were not run (T-09-43).
- `bias.mean_pooled_features` takes a string id (unchanged result) or an ordered sequence (each part mean-pooled, then concatenated).
- `cohort_batch.COHORT_FEATURES_FILE` and `load_cohort_features(path) -> (registry, sha256)`.
- `analyze_cv._feature_ids` for a config with two or more encoders: reads `splits_dir()/<task_id>/cohort_features_v1.json`, cross-checks `cohort_extractions_sha256` against the run's pinned registry (exit 3), requires status ok and `extraction_id == pin` for every development slide (exit 6), maps ids in encoder order; held-out rows are never inspected (T-09-41, T-09-42).

## Task Commits

1. **Task 1 (tracer): nested variants/V0 run is analysed and accepted by refit** - `15d0cd5` (feat)
2. **Task 2: --skip-probes** - `fd70e1a` (test, RED), `d7ff936` (feat, GREEN)
3. **Task 3: two-encoder probe features from the coverage registry** - `ad6394f` (test, RED), `2026ca0` (feat, GREEN)

**Tracer gate auto-approved (user policy: auto-approve if green).** The tracer `<verify>` (`tests/test_analyze_cv.py tests/test_refit_register.py`) ran green (45 passed, baseline 42 + 3 new) on the exact tree that was committed as `15d0cd5` (no edits between the run and the commit); expansion tasks then started.

**Plan metadata:** docs commit (SUMMARY, STATE, ROADMAP, REQUIREMENTS) follows this file.

## Files Created/Modified

- `experiments/analyze_cv.py` - nested run ref, `--skip-probes`, `_feature_ids` multi-encoder branch via `_multi_encoder_feature_ids`
- `experiments/refit_model.py` - `--cv-run` resolved with `resolve_run_ref`
- `src/ai/wsi_ai/evaluation/bias.py` - `mean_pooled_features` sequence form
- `src/ai/wsi_ai/datasets/cohort_batch.py` - `COHORT_FEATURES_FILE`, `load_cohort_features`
- `src/ai/wsi_ai/evaluation/cv_analysis.py` - report renderer states skipped probes (null probe entries)
- tests: `experiments/tests/test_analyze_cv.py` (+6), `experiments/tests/test_refit_register.py` (+1), `src/ai/tests/test_bias_checks.py` (+2), `src/ai/tests/test_cohort_batch.py` (+2), `src/ai/tests/test_cv_analysis.py` (+1)

## Decisions Made

- `analysis.probes` is written only for a skip (`"skipped"`). The plan text lists `"skipped" | "run"`, but the existing Phase 7 test pins `manifest["analysis"] == {n_boot, bootstrap_seed, probe_permutations}` and the plan's own truth says default outputs stay byte-identical. 09-17 only tests `== "skipped"`, so absence means the probes ran.
- `--skip-probes` unlinks stale probe files of an earlier full analysis in the same run directory; otherwise the directory would hold probe files while the manifest says skipped (T-09-43). A later full analysis rewrites the `analysis` block without `probes`.
- Missing coverage registry exits 2, integrity problems exit 3, coverage problems exit 6 (the plan fixed only 3 and 6).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Report renderer could not render null probe entries**
- **Found during:** Task 2
- **Issue:** `cv_analysis._bias_lines` and `_shortcut_lines` index `bias["site_probe"]`/`["scanner_probe"]` directly, so `--skip-probes` would crash at the report step; the plan forbids free-form report text in the CLI and says the line comes from the renderer, but `cv_analysis.py` is not in `files_modified`.
- **Fix:** Renderer states "The site and scanner probes were not run for this variant." / "Probes: not run for this variant." when an entry is None; added `test_report_md_states_skipped_probes`.
- **Files modified:** `src/ai/wsi_ai/evaluation/cv_analysis.py`, `src/ai/tests/test_cv_analysis.py`
- **Verification:** `tests/test_cv_analysis.py` 22 passed + new test; analyze tests pass.
- **Committed in:** `d7ff936`

**2. [Plan conflict, resolved] `analysis.probes: "run"` not recorded**
- **Found during:** Task 2
- **Issue:** Recording `"run"` would change the Phase 7 manifest block and break the existing exact-dict assertion (`test_analyze_cv_writes_bias_files`).
- **Fix:** Record `probes` only when skipped (see Decisions).
- **Files modified:** `experiments/analyze_cv.py`
- **Committed in:** `d7ff936`

**3. [Minor] `test_load_cohort_features_checks_schema_and_sidecar` placed in `src/ai/tests/test_cohort_batch.py`**
- The plan's `files_modified` lists only `test_bias_checks.py` for src/ai tests, but the plan's verify command runs `test_cohort_batch.py` and that is the module's own test file.

---

**Total deviations:** 1 auto-fixed (Rule 3), 1 plan conflict resolved, 1 placement note
**Impact on plan:** No scope creep; the renderer edit is required for `--skip-probes` to complete.

## Issues Encountered

- The two experiments test files take about 3.5 min per run (synthetic CV chain), so each verify run was backgrounded.
- Ruff reports 9 pre-existing findings (I001 import order in `analyze_cv.py` and `refit_model.py`, ISC004/TRY004 in `cv_analysis.py`); none is in new lines and they were left alone (scope boundary).

## Known Stubs

None.

## Threat Flags

None. The new filesystem read (`splits_dir()/<task_id>/cohort_features_v1.json`) is the T-09-41 surface already in the plan's threat model and is mitigated by the sidecar, schema and extraction-sha checks.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 09-17 can accept a `--skip-probes` run (manifest `analysis.probes == "skipped"`, probe files absent) and nested `--cv-run` references; 09-20 can call `analyze_cv.main([... "--skip-probes" ...])` for V1-V3/V5 and rely on the registry-driven V4 probe ids.
- The real V4 probe path (`cohort_features_v1.json` on disk, N/N from 08-03) is unit-tested with a synthetic registry only; it is first exercised on real data in the Phase 9 real-data plans.
- Full suites were not run here (the plan defers them to the wave merge); the plan-level verify commands pass: experiments `test_analyze_cv.py` + `test_refit_register.py` 48 passed, src/ai `test_bias_checks.py` + `test_cohort_batch.py` + `test_cv_analysis.py` 72 passed.

## Self-Check: PASSED

- All 10 modified files exist on disk.
- Commits `15d0cd5`, `fd70e1a`, `d7ff936`, `ad6394f`, `2026ca0` found in `git log`.
- Acceptance greps: `resolve_run_ref(args.run)` 1, `resolve_run_ref(args.cv_run)` 1, `"--skip-probes"` 1, `def load_cohort_features` 1, `COHORT_FEATURES_FILE = "cohort_features_v1.json"` 1.
- TDD gate sequence present for Tasks 2 and 3 (`test(...)` commit before `feat(...)` commit).

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*
