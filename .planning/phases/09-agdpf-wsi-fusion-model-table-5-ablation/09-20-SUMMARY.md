---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 20
subsystem: evaluation
tags: [ablation, analyze-stage, stats-compare, holm, corrected-t, paper-style, report, honesty]

# Dependency graph
requires:
  - phase: 09-19
    provides: "run_ablation --stage cv run layout (variants/<V> as ordinary Phase 7 cv_v0 runs, top-level run_manifest with overrides and deviations), --resume, v0_source import"
  - phase: 09-10
    provides: "wsi_ai.evaluation.wording.comparison_wording / detectable_delta_statement and BANNED_PHRASES"
  - phase: 09-12
    provides: "analyze_cv --skip-probes and the two-encoder probe features from the coverage registry"
provides:
  - "run_ablation.py --stage analyze --resume <RUN>: analyze_cv in process for every variant (probes only for the protocol's baseline V0 and deployed V4), stats/v0_reproducibility.json, then stats_compare"
  - "experiments/stats_compare.py --run-dir RUN [--render-report] [--allow-partial]: stats/comparisons.json (ablation-comparisons/1.0), stats/table5.json and REPORT.md generated from the JSON"
  - "H1-H3 (Holm over the family at the protocol alpha) plus descriptive X1/X2 with corrected CI, raw and Holm p, d_z, W/T/L, co-reported metrics and the labelled paper-style column"
  - "stats_compare.render_report(comparisons, table5, extras) as a pure function of the JSON documents (09-21 adds the sensitivity data it already renders)"
affects: [09-21, 09-22, 09-24, 09-25, 09-27, 09-28]

# Actuals (#2632) — chars/4 over the realized diff of experiments/
actuals:
  tokens: 19900
  tasks: 3
  commits: 4

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Aggregation CLI that only delegates: statistics from wsi_ai.evaluation.stats, per-unit metrics from cv_analysis.unit_metrics, sentences from wording; no scipy/torch-optim/trainer import (tested)"
    - "Per-unit AUROC recomputed from OOF rows (rows sorted per unit, so file order is irrelevant) and cross-checked against report.json at 1e-9 (exit 3)"
    - "Report text as a pure function of the JSON documents, fixed key order, banned-phrase scan inside the renderer"

key-files:
  created:
    - experiments/stats_compare.py
  modified:
    - experiments/run_ablation.py
    - experiments/tests/test_ablation.py

key-decisions:
  - "stats/comparisons.json estimate_label is the model-selection label for TRAINED-ON-REAL and the D-01 synthetic banner otherwise (never null): register_model refuses a comparisons file without a non-empty label, so a null would block the 09-22 synthetic registration path"
  - "complete means every enabled variant holds every unit of the frozen split and its analysis files; a synthetic run with all units is complete true (the tracer requires it) and register_model alone demands complete true for TRAINED-ON-REAL"
  - "The protocol sha of a run is read from the top manifest's inputs.eval_protocol (the sha run_ablation recorded), not from the eval_protocol core key, which write_run_manifest always sets from the repository's live protocol file"
  - "H2 comparator and tie fallback, tie tolerance, alpha, family and the descriptive pairs are all read from the frozen protocol copy of the run; the V1 fallback is stated in h2_comparator.rule"
  - "stats_compare writes only aggregates; analyze_cv private writers (_write_json, _atomic_write_text, _checked_report) are reused so one privacy gate and one atomic writer exist"

patterns-established:
  - "Tests that edit a run work on a copytree of the module-scoped analysed run, a direct child of the runs dir"
  - "Mutation sanity check of the new tests: Holm bypass, widened cross-check tolerance and a changed tie rule each turned the matching test red"

requirements-completed: [FUS-03]

coverage:
  - id: D1
    description: "--stage analyze runs analyze_cv in process for every variant (probes only for V0 and V4), writes stats/v0_reproducibility.json and calls stats_compare"
    requirement: FUS-03
    verification:
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_ablation_analyze_stage_writes_stats_and_report"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_ablation_analyze_stage_probes_only_v0_v4"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_analyze_stage_refuses_missing_resume_and_incomplete_runs"
        status: pass
    human_judgment: false
  - id: D2
    description: "stats_compare builds H1-H3 with the corrected repeated-CV t-test and Holm, X1/X2, co-reported metrics and the labelled paper-style column; AUROC cross-check exit 3; partial runs exit 2 or complete false"
    requirement: FUS-03
    verification:
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_stats_compare_required_fields_and_holm"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_stats_compare_tie_tolerance_from_protocol"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_h2_tie_uses_v1_labelled_fallback"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_stats_compare_partial_exit_2_or_allow_partial"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_stats_compare_auroc_crosscheck_mismatch_exit_3"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_stats_compare_pairs_on_repeat_fold_keys"
        status: pass
    human_judgment: false
  - id: D3
    description: "REPORT.md generated from the JSON with the honesty rules: synthetic banner and no paper table, TRAINED-ON-REAL label and every D-34 section, no banned phrase, shortcut section only above the trigger"
    requirement: FUS-03
    verification:
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_report_synthetic_banner_and_no_paper_comparison"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_report_trained_labels_and_sections"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_ablation.py#test_report_text_has_no_banned_phrases"
        status: pass
    human_judgment: false
  - id: D4
    description: "Wording of the generated report reads as appropriately cautious small-n language to a human reviewer"
    requirement: FUS-03
    verification: []
    human_judgment: true
    rationale: "Whether the sentences and limitations read as honest and clear is a judgment no test asserts; the tests only pin the codes, labels and banned phrases"

# Metrics
duration: 37min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 20: Ablation analyze stage and stats_compare Summary

**`run_ablation.py --stage analyze` plus a new delegating `stats_compare.py` turn a finished ablation run into corrected repeated-CV H1-H3 (Holm), descriptive X1/X2, a labelled paper-style column, `table5.json` and a REPORT.md generated from the JSON, with small-n wording enforced and synthetic runs never worded as an estimate.**

## Performance

- **Duration:** 37 min
- **Started:** 2026-10-18T11:37:00Z (approximate: the plan began right after the 09-02 close-out commit)
- **Completed:** 2026-10-18T12:14:26Z
- **Tasks:** 3 (1 tracer, 2 tdd)
- **Files modified:** 3 (1 created, 2 modified)

## Accomplishments

- `--stage analyze --resume <RUN>`: runs the preflight, then `analyze_cv.main` in process for V0..V5 (`--skip-probes` for every variant but the protocol's baseline and deployed variant, `--n-boot` defaulting to the protocol `bootstrap.B`), writes `stats/v0_reproducibility.json` (re-run V0 against the Phase 7 reference run per (repeat, fold) unit; 0.02 threshold with the 1e-12 float guard; flag, not gate), calls `stats_compare`, re-scans the run directory and re-checks the held-out lock (count 0).
- `stats_compare.py`: per-unit AUROC recomputed from OOF rows and cross-checked against `report.json`; ratio from `cv_analysis.cv_test_train_ratio`; H1 = V4 vs V3, H2 = V3 vs the better of V1/V2 (V1 labelled fallback on an exact tie), H3 = V4 vs V0 (R-24 confound in the wording), X1/X2 descriptive; Holm over H1-H3 at the protocol alpha; co-reported balanced accuracy, accuracy and Brier; paper-style Welch/d column on repeat-0 fold scores with its own Holm over three p-values; D-32 field names mapped from the `stats` return keys.
- `table5.json` rows per variant (architecture, encoders, licences, parameter count built from a unit contract, mean/SD/corrected CI for five metrics, pooled OOF AUROC per repeat, T, median best epoch, median unit seconds) plus the labelled paper reference; `--allow-partial` writes `complete: false` and a PARTIAL banner.
- `render_report`: Table-5, H1-H3 with the stored wording, paper-style column, reproducibility, calibration (T, Brier and ECE before and cross-fitted after), sensitivity section when `sensitivity/site_effect.json` exists, detectable-delta statement with the observed H1 half-width, licences, deviations P1-P6 and R-24, limitations incl. the retained noisy best-epoch rule, "test accessed 0 times", shortcut section only above the trigger. The renderer raises on a banned phrase.
- Full experiments suite green: 579 passed (567 baseline + 12 new), 12 min 22 s; real files under `data/` and `experiments/runs/` byte-identical (size and mtime listing before and after, 2226 files).

## Task Commits

1. **Task 1: --stage analyze -> stats_compare -> comparisons.json, table5.json, REPORT.md (tracer)** - `bdfcb18` (feat)
2. **Task 2: field-level statistics tests** - `392e226` (test)
3. **Task 3: REPORT.md honesty rules, probes only V0/V4, source guard** - `2d15946` (test, with the small renderer fixes the tests exposed)
4. **Follow-up: synthetic estimate_label is the banner** - `073252c` (fix)

**Tracer gate auto-approved (user policy: auto-approve if green):** the tracer `<verify>` (`-k "analyze_stage or cv_stage"`) was re-run after `bdfcb18` and passed (2 passed), so the expansion tasks started.

**Plan metadata:** committed with this summary (docs: complete plan).

## Files Created/Modified

- `experiments/stats_compare.py` - aggregation CLI, comparisons/table5 builders, `render_report`, constants for deviations and limitations
- `experiments/run_ablation.py` - `--stage analyze`, `_call_cli`, `_write_v0_reproducibility`, `--qc-csv`, hidden `--n-boot` / `--probe-permutations`
- `experiments/tests/test_ablation.py` - 12 new tests (analysed-run fixture, 6 statistics tests, 4 report/probe tests, 1 refusal test) and the extended source guard

## Decisions Made

See `key-decisions` above. Additionally: `--stage analyze` refuses `--variants` (it analyses every enabled variant, so `stats_compare` always sees a coherent run) and requires the top manifest status `completed`.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Cross-plan consistency] estimate_label of a synthetic run is the banner, not absent**
- **Found during:** Task 2 follow-up review of the 09-17/09-22 hand-off
- **Issue:** The plan text says `estimate_label` is "absent for synthetic". `register_model._ablation_block` (09-17) refuses a comparisons file whose `estimate_label` is not a non-empty string for any honesty level, and 09-22's `test_refit_register_freeze_from_protocol` registers synthetic variants with `--ablation-run` against the generated file, so a null label would block it.
- **Fix:** `estimate_label` is `cv_analysis.MODEL_SELECTION_LABEL` for TRAINED-ON-REAL and the D-01 banner otherwise (the Phase 7 `summary.label` convention). A synthetic run is still never labelled a model-selection estimate (asserted), and the file builds the card block through `register_model` without a problem (asserted).
- **Files modified:** `experiments/stats_compare.py`, `experiments/tests/test_ablation.py`
- **Verification:** `test_stats_compare_required_fields_and_holm`, `test_report_synthetic_banner_and_no_paper_comparison`
- **Committed in:** `073252c`

**2. [Rule 1 - Bug] Protocol sha check read the wrong manifest key**
- **Found during:** Task 1 (first tracer run, exit 3 protocol_sha_mismatch)
- **Issue:** The top manifest's `eval_protocol` core key is always filled from the repository's live protocol file by `write_run_manifest` (07-19), which differs from the run's own protocol in a synthetic world.
- **Fix:** compare the run's `eval_protocol.yaml` copy with `run_manifest.inputs.eval_protocol.sha256`, the sha `run_ablation` recorded for the protocol it ran under.
- **Files modified:** `experiments/stats_compare.py`
- **Verification:** tracer and `test_stats_compare_required_fields_and_holm`
- **Committed in:** `bdfcb18`

**3. [Rule 1 - Bug] Report depended on dict order of co_reported**
- **Found during:** Task 3 (purity assertion: report from files differed from report from memory)
- **Issue:** the JSON files are written with sorted keys, so the co-reported rows changed order between the in-memory and the file-loaded document.
- **Fix:** the renderer iterates `CO_REPORTED` in a fixed order; the report is now a pure function of the JSON (asserted).
- **Committed in:** `2d15946`

### Interpretations (not deviations)

- `complete: true` is written whenever every enabled variant holds all units and analysis files (the plan's tracer requires it on the synthetic run). The hand-off wording "complete true only for a complete TRAINED-ON-REAL run" is honoured where it matters: `register_model` demands `complete` for TRAINED-ON-REAL, and a partial run is always `complete: false`.
- The V0 reproducibility logic is re-implemented in `run_ablation.py` (same pairing, threshold and float guard as `run_cv.reproducibility_payload`) because the source guard forbids importing `run_cv` there.
- `comparisons.json` and `table5.json` carry extra keys beyond D-32 (`schema`, `tie_tolerance`, `family`, `n_dev_slides`, `n_patients`, `problems`, `detectable_delta_note`; `schema`, `run_id`, `honesty_level`, `complete`, `banner` for the table); the required keys are all present.

---

**Total deviations:** 3 auto-fixed (1 cross-plan consistency, 2 bugs)
**Impact on plan:** All three were necessary for correctness or for the downstream consumers; no scope creep.

## TDD Gate Compliance

Tasks 2 and 3 are `tdd="true"` but the behaviour they test was built by the tracer (Task 1), so the RED-before-GREEN order did not apply: the new tests passed on first run. To show they discriminate, the Task 2 tests were mutation-checked (Holm bypass, cross-check tolerance widened to 1e9, tie rule changed): three tests turned red, then the source was restored. The only gaps the tests exposed (report row order, wrong manifest key) are listed above.

## Issues Encountered

- A first background full-suite run was killed by an overbroad `pkill` while the estimate_label follow-up was being applied; the suite was restarted on the final commit and passed (579).

## Known Stubs

None. The sensitivity section renders `sensitivity/site_effect.json` generically (flattened numeric fields, no p-value) because 09-21 has not frozen its layout; it is covered by a hand-written fixture in `test_report_trained_labels_and_sections`, and 09-21 should tighten it against its real schema.

## Threat Flags

None. Every output goes through the registry privacy profile (`_write_json`, `_checked_report`) and the run directory is re-scanned for test ids and identifiers after the stage; no new network or file-access surface.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 09-21 adds `--stage sensitivity` and `sensitivity/site_effect.json`; `render_report` already renders that file when present (extend `_sensitivity_lines` to its schema).
- 09-22 can register synthetic variants with `--ablation-run`: the generated `stats/comparisons.json` has `run_id` equal to the run directory name, the live protocol sha, H1-H3, a non-empty `estimate_label`, `detectable_delta_note` and `complete`.
- 09-24 runs the real analysis: `--stage analyze` defaults `--n-boot` to the protocol `bootstrap.B` (10000) and needs `--qc-csv` or the default `slides_qc.csv`.
- Stages `sensitivity`, `refit`, `freeze`, `all` still exit 2.

## Self-Check: PASSED

- Files found: `experiments/stats_compare.py`, `experiments/run_ablation.py`, `experiments/tests/test_ablation.py`
- Commits found: `bdfcb18`, `392e226`, `2d15946`, `073252c`
- All 11 tests named in the plan exist and pass; acceptance greps in `stats_compare.py` print 1 for `ablation-comparisons/1.0`, 1 for `comparison_wording(`, 1 for `corrected_repeated_cv_ttest(` and 1 for the synthetic banner string
- `tests/test_ablation.py` 45 passed; full experiments suite 579 passed

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*
