---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 15
subsystem: evaluation
tags: [analyze-cv, report-md, calibration, bias, honesty-labels, wording]

requires:
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-06 cv_analysis core, 07-07 bias module, 07-08 site-cohort fixtures, 07-13 run_cv.py and cv_common"
provides:
  - "experiments/analyze_cv.py --run DIR [--qc-csv PATH] [--summary-md PATH]: idempotent CPU-only analysis of a completed CV run dir"
  - "wsi_ai.evaluation.cv_analysis.render_report_md and SYNTHETIC_BANNER (labelled REPORT.md rendered from JSON only)"
  - "cv_common.resolve_recorded_path (recorded $WSI_<VAR>/... and repo-relative manifest paths) and load_cv_inputs(cfg_bytes=...)"
  - "Run-dir outputs: cv/summary.json, calibration/{temperature,oof_reliability}.json, bias/{site_probe,scanner_probe,confounder_baselines,strata}.json, REPORT.md"
affects: [07-17 run_cv end-of-run call, 07-18 refit_model and model card, phase-09 stats_compare, phase7-report]

actuals:
  tokens: 12500
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "analysis computes everything first and writes afterwards, so a refused input leaves no partial summary"
    - "wall-clock values are dropped from every JSON and printed on stdout only, so a rerun is byte-identical"
    - "the report states its own bootstrap size from manifest.analysis and flags a reduced size as a diagnostic run"

key-files:
  created:
    - experiments/analyze_cv.py
    - experiments/tests/test_analyze_cv.py
  modified:
    - experiments/cv_common.py
    - src/ai/wsi_ai/evaluation/cv_analysis.py
    - src/ai/tests/test_cv_analysis.py

key-decisions:
  - "load_cv_inputs gained an optional cfg_bytes so analyze_cv loads the run's config byte copy while file refs resolve against the recorded original config path; the config copy sha is checked against the manifest (exit 3)"
  - "The split and the registry are re-verified twice: the config-resolved file sha must equal run_manifest.inputs, and the file at the recorded path must too (exit 3)"
  - "Bootstrap size and seed and probe permutations are recorded in run_manifest.analysis (not in summary.json, whose D-20 key set is pinned by tests); the report prints B and labels any B other than 10000 a diagnostic run"
  - "strata.json carries class_counts per level next to rep_<r> and single_level; the shortcut-review tables (scanner and magnification x class) are rendered from it"
  - "site_probe.json gets n_sites as an alias of n_levels (the plan's test names n_sites; bias.py returns n_levels)"
  - "--n-boot and --probe-permutations are hidden speed-up flags with the pre-registered defaults (10000, 200); synthetic tests use small values"

patterns-established:
  - "Report wording is tested: synthetic reports start with the banner and never contain the model-selection phrase; no report contains 'better' or 'outperform'"
  - "A report may only be generated if registry-profile and internal-id scans of its text are empty (exit 4 otherwise)"

requirements-completed: [BAS-03]

coverage:
  - id: D1
    description: "analyze_cv turns a completed CV run into summary.json, temperature.json, oof_reliability.json, bias files and REPORT.md with one idempotent CPU command"
    requirement: BAS-03
    verification:
      - kind: integration
        ref: "experiments/tests/test_analyze_cv.py#test_analyze_cv_end_to_end_synthetic"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_analyze_cv.py#test_analyze_cv_rerun_is_byte_identical"
        status: pass
    human_judgment: false
  - id: D2
    description: "An incomplete run (failure record, failed or missing unit) is refused with exit 2 and nothing is written"
    requirement: BAS-03
    verification:
      - kind: integration
        ref: "experiments/tests/test_analyze_cv.py#test_analyze_cv_refuses_incomplete_run"
        status: pass
    human_judgment: false
  - id: D3
    description: "Site probe, scanner probe, confounder baselines and strata are written for the development slides with no patient id and no timing"
    requirement: BAS-03
    verification:
      - kind: integration
        ref: "experiments/tests/test_analyze_cv.py#test_analyze_cv_writes_bias_files"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_analyze_cv.py#test_analyze_cv_without_qc_csv_reports_missing_metadata"
        status: pass
    human_judgment: false
  - id: D4
    description: "REPORT.md labels: synthetic banner without the model-selection wording, model-selection label with counts, CI method, test-access line, calibration, probes, context, limitations, and no comparative language"
    requirement: BAS-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_analysis.py#test_summary_label_and_synthetic_banner"
        status: pass
    human_judgment: false
  - id: D5
    description: "Shortcut review section appears only when the mean CV ROC-AUC is strictly greater than 0.95"
    requirement: BAS-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_analysis.py#test_report_md_shortcut_section_strictly_above_095"
        status: pass
    human_judgment: false
  - id: D6
    description: "REPORT.md contains no path, barcode, GDC id, internal id or patient key; the seven analysis modules import without torch"
    requirement: BAS-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cv_analysis.py#test_report_md_has_no_paths_or_ids"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cv_analysis.py#test_modules_import_without_torch"
        status: pass
    human_judgment: false
  - id: D7
    description: "Wording quality of the real (TRAINED-ON-REAL) report on real CV numbers"
    requirement: BAS-03
    verification: []
    human_judgment: true
    rationale: "No real CV run exists yet (07-17); the real-report wording is verified only on synthetic numbers, so a human must read the first real REPORT.md"

# Metrics
duration: 25min
completed: 2026-10-15
status: complete
---

# Phase 7 Plan 15: analyze_cv and the labelled REPORT.md Summary

**Idempotent CPU-only `analyze_cv.py` that turns a completed CV run dir into a corrected-CI summary, cross-fitted temperature, site/scanner/confounder/strata bias files and a REPORT.md rendered from JSON only, with a tested synthetic banner versus model-selection label and a strict-above-0.95 shortcut review.**

## Performance

- **Duration:** 25 min
- **Started:** 2026-10-15T15:57:00Z
- **Completed:** 2026-10-15T16:20:00Z
- **Tasks:** 3
- **Files modified:** 5

## Accomplishments
- `experiments/analyze_cv.py --run DIR [--qc-csv] [--summary-md]` writes cv/summary.json, calibration/{temperature, oof_reliability}.json, bias/{site_probe, scanner_probe, confounder_baselines, strata}.json and REPORT.md; refuses an incomplete run (exit 2) before writing anything, verifies the config copy, split and registry shas (exit 3), checks every JSON against the registry privacy profile and the report against the internal-id scan, then rescans the run dir and updates `run_manifest.test_ids_absent` (exit 4 when not clean).
- Deterministic output: sorted-key JSON, non-finite values to `null`, wall-clock timings removed from the JSON and printed on stdout; a rerun is byte-identical (tested).
- Bias outputs for the development slides only: metadata from the label table and `slides_qc.csv`, mean-pooled pinned feature caches, site and scanner probes, confounder baselines on the frozen folds (a site leak exits 3), strata for every repeat plus per-level class counts.
- `render_report_md` with the full section list: banner or model-selection label, data line, corrected-CI headline table, pooled bootstrap table, calibration before/cross-fitted/in-sample with T, at_bound and the transfer note, bias with the D-24 interpretation printed as returned, context range 0.85–0.93 labelled E, optional lr line, shortcut review when the mean ROC-AUC is strictly above 0.95, limitations including the patient-grouped inner split and the best-epoch distribution.
- Torch-free import test over cv_analysis, bias, protocol, cv_freeze, cohort_batch, model_card and inference.results.

## Task Commits

1. **Task 1: analyze_cv tracer end to end (recorded inputs, OOF, summary, temperature, minimal report, scan)** - `5932bbd` (feat)
2. **Task 2: bias outputs wired into the analysis** - `bb7eba1` (feat)
3. **Task 3: REPORT.md sections, wording rules, shortcut trigger, torch-free import test** - `a9f813e` (feat)

**Plan metadata:** committed with this SUMMARY (docs: complete plan).

Tracer gate (auto mode): the tracer `<verify>` passed after Task 1 and was re-run with Tasks 2 and 3; the slice was verified end to end before expansion.

## Files Created/Modified
- `experiments/analyze_cv.py` - analysis CLI (`main`, `compute_bias`, `load_run_inputs`)
- `experiments/tests/test_analyze_cv.py` - five synthetic end-to-end tests on a trained reduced CV run
- `experiments/cv_common.py` - `resolve_recorded_path`, `load_cv_inputs(cfg_bytes=...)`
- `src/ai/wsi_ai/evaluation/cv_analysis.py` - `render_report_md`, `SYNTHETIC_BANNER` and the section helpers (no new statistics)
- `src/ai/tests/test_cv_analysis.py` - banner/label, shortcut threshold, no-ids and torch-free tests

## Decisions Made
See `key-decisions` in the frontmatter. In short: config byte copy plus recorded original path, double sha verification, bootstrap size recorded in the manifest rather than in the pinned D-20 summary shape, class counts inside strata.json, and hidden speed-up flags with pre-registered defaults.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] bias.stratified_metrics cannot take OOF rows as written by run_cv**
- **Found during:** Task 2 (strata)
- **Issue:** OOF rows carry `probabilities` as `{class: p}` (D-19), while `stratified_metrics` reads a list (`p.shape[0]`, `p[positive_index]`); its 07-07 tests used lists, so real rows would raise.
- **Fix:** `compute_bias` converts the rows to class-ordered lists before the call; bias.py is unchanged.
- **Files modified:** experiments/analyze_cv.py
- **Verification:** test_analyze_cv_writes_bias_files
- **Committed in:** bb7eba1

**2. [Rule 2 - Missing critical] class counts per scanner/magnification level for the shortcut review**
- **Found during:** Task 3
- **Issue:** the D-22 tables "scanner and magnification x class" need class counts that no existing JSON carries, and the report must be renderable from JSON only.
- **Fix:** `strata.json` gets `class_counts` per stratum (development slides, by class name) beside `rep_<r>` and `single_level`.
- **Files modified:** experiments/analyze_cv.py, src/ai/tests/test_cv_analysis.py
- **Committed in:** a9f813e

**3. [Rule 2 - Missing critical] bootstrap size stated honestly**
- **Found during:** Task 3
- **Issue:** the report must state B, but `summary.json`'s key set is pinned by existing tests and `--n-boot` can differ from the pre-registered 10000.
- **Fix:** `run_manifest.analysis = {n_boot, bootstrap_seed, probe_permutations}`; the report prints B and adds a "diagnostic run" line when B is not 10000.
- **Files modified:** experiments/analyze_cv.py, src/ai/wsi_ai/evaluation/cv_analysis.py
- **Committed in:** a9f813e

**4. [Plan wording] `n_sites` on the site probe**
- bias.site_probe returns `n_levels`; analyze_cv adds `n_sites` as an alias so the plan's test names hold. The scanner-probe test checks `n_levels`.

**5. [Plan wording] test names for "n patients"**
- The report prints counts ("24 patients, 24 slides"), so the test asserts the counted form rather than the literal letters "n patients".

---

**Total deviations:** 3 auto-fixed (1 bug, 2 missing critical) plus 2 wording clarifications
**Impact on plan:** No scope creep; all additions are additive keys or an input conversion. No file outside the plan's list was modified.

## Issues Encountered
- The first bias test run with the default 200 probe permutations exceeded two minutes; the synthetic tests now pass `--probe-permutations 10` and `--n-boot 100` (defaults unchanged for real runs).
- `requirements.ready-ids` reports BAS-03 not ready (sibling plans of this phase also declare it), so it is not marked complete here.

## Known Stubs
None.

## Threat Flags
None. Mitigations of the plan's threat model are implemented: T-07-55 (registry profile before every write, report internal-id scan, tested), T-07-56 (banner versus label and no "better", tested), T-07-57 (split and registry shas re-checked against run_manifest.inputs, exit 3).

## User Setup Required
None - no external service configuration required.

## Next Phase Readiness
- `run_cv.py` (07-17) can call `analyze_cv.main(["--run", run_id, ...])` at the end of a CV run; `refit_model.py` (07-18) reads `calibration/temperature.json`; the model card reads `cv/summary.json` and `bias/*.json`.
- No real CV run has been analysed. Open for the first real run: confirm `slides_qc.csv` has the acquisition columns (preflight checks it), expect the default probe (200 permutations, leave-one-patient-out) to take minutes, and read the first TRAINED-ON-REAL REPORT.md by eye (coverage item D7).
- Test totals after this plan: src/ai 1353 passed, 1 skipped; experiments 370 passed.

## Self-Check: PASSED

All created files exist, commits `5932bbd`, `bb7eba1` and `a9f813e` are in the log, `grep` acceptance criteria hold (`def resolve_recorded_path`, `def render_report_md`, the four bias calls in analyze_cv.py), and both suites are green.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-15*
