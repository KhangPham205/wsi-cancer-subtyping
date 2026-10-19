---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 20
subsystem: docs
tags: [docs, runbook, exit-codes, adr, xr-12, d-36, wave-6]

requires:
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-05 download.py output keys, 07-09 / 07-13 / 07-15 / 07-17 / 07-18 CLIs and exit codes, 07-12 P-2 wording reconciliation, 07-16 divergence exit 1, 07-19 in-place protocol freeze with the template fixture, 07-01 / 07-02 / 07-14 real preparation, freeze and pilot facts"
provides:
  - "experiments/README.md: 'TCGA-NSCLC V0 runbook (Phase 7)' with the commands in execution order (prepare preflight, pilot, worker trial, full prepare, protocol v1, split freeze, sha pin, check, pilot G, record v2, CV, analyze, refit, register, real app check), the three user commits, the WSI_*/repo-root path rule and the no-predictions-on-test-institution-slides-until-Phase-16 rule; the Phase 3 blocker banner is gone"
  - "docs/DEV_GUIDE.md: the D-05 exit-code table, rows 0-8, titled the one shared convention for Phases 5-9 and 16 (XR-12), with 5 and 6 never falling back to CPU, plus the D-04 dev-slide rule"
  - "docs/ARCHITECTURE.md: 'Phase 7: baseline MIL on real data' (modules, CLIs, data flow, artifact table, model_confidence / format_confidence_percent contract with the shared case file, API fields)"
  - "docs/DECISIONS.md: ADR-36 (site-preserved 5x3 CV runner) and ADR-37 (pooled-OOF temperature, optional result fields, model-card/1.0, D-34 wording reconciliation P-2); ADR-25 untouched"
  - "docs/dataset-tcga-nsclc.md at the final Phase 6 state (150/150 verified, QC complete), download.py output keys (planned_slide_ids, prune counts), cohort id referenced by the task YAML instead of copied"
affects: [07-21, 07-22, 07-23, phase-08, phase-09, phase-10, phase-16]

actuals:
  tokens: 17200
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Docs copy exit codes, CLI flags and output keys from the code and the plan summaries, not from the plans"
    - "A document that a replacement can change (cohort id) points at its source file instead of copying the value"

key-files:
  created: []
  modified:
    - experiments/README.md
    - docs/DEV_GUIDE.md
    - docs/ARCHITECTURE.md
    - docs/DECISIONS.md
    - docs/dataset-tcga-nsclc.md
    - src/ai/tests/test_datasets_docs.py

key-decisions:
  - "ADR numbers are ADR-36 (CV runner, pre-registration, pilot G) and ADR-37 (calibration, confidence contract, model card); ADR-25 stays reserved for Phase 14 and was not taken"
  - "The runbook does not copy the cohort id: it names dataset.cohort_id in the committed task YAML, because a post-QC replacement already changed the id once (06-REVIEW WR-07)"
  - "The worker-trial command in the runbook omits --report (07-14: the CLI exits 2 with it)"
  - "Exit 1 is documented as 'at least one batch item failed' (a prepare slide or a diverged training unit), matching run_cv.py, refit_model.py, train_mil.py and prepare_features.py"

patterns-established:
  - "Phase 7 runbook structure: A prepare, B pre-register (three user commits), C pilot G and amendment v2, D CV, analysis, refit, registration, real app check"

requirements-completed: [BAS-02, BAS-04]

coverage:
  - id: D1
    description: "experiments/README.md carries the Phase 7 TCGA runbook in execution order with the user commits and the test-institution rule, and no blocker banner"
    requirement: BAS-02
    verification:
      - kind: other
        ref: "grep -q test-institution experiments/README.md; grep -n BLOCKED experiments/README.md prints nothing; src/ai/tests/test_datasets_docs.py (9 passed, identifier scan over the README)"
        status: pass
    human_judgment: true
    rationale: "The commands were checked against each CLI's argparse and the plan summaries but not executed from the README; a reader following it on the real data (07-21, 07-22) is the proof"
  - id: D2
    description: "docs/DEV_GUIDE.md shows the exit-code table rows 0-8 as the shared convention for Phases 5-9 and 16"
    requirement: BAS-02
    verification:
      - kind: other
        ref: "grep -cE '^\\| *[0-8] *\\|' docs/DEV_GUIDE.md prints 9; grep -q gpu_busy docs/DEV_GUIDE.md"
        status: pass
    human_judgment: false
  - id: D3
    description: "docs/ARCHITECTURE.md describes the Phase 7 modules, CLIs, artifacts and the confidence contract with the shared case file"
    requirement: BAS-04
    verification:
      - kind: other
        ref: "grep -q cohort_batch docs/ARCHITECTURE.md; grep -q format_confidence_percent docs/ARCHITECTURE.md"
        status: pass
    human_judgment: false
  - id: D4
    description: "docs/DECISIONS.md holds ADR-36 and ADR-37 with the required titles and content; ADR-25 is not taken"
    requirement: BAS-04
    verification:
      - kind: other
        ref: "grep 'Site-preserved 5×3 CV runner' and 'Pooled-OOF temperature scaling' in docs/DECISIONS.md; grep -c '^## ADR-25' prints 0; test_datasets_docs.py#test_phase6_adr_is_numbered_one_above_the_previous_and_never_adr_25"
        status: pass
    human_judgment: false
  - id: D5
    description: "docs/dataset-tcga-nsclc.md reflects the final Phase 6 state and the 07-05 download.py output keys"
    requirement: BAS-02
    verification:
      - kind: other
        ref: "grep -q planned_slide_ids docs/dataset-tcga-nsclc.md; grep -n 'pending' docs/dataset-tcga-nsclc.md shows only the pending_replacements field name; test_datasets_docs.py 9 passed"
        status: pass
    human_judgment: false
  - id: D6
    description: "No doc describes the CV estimate as a test result or the model as diagnostic"
    requirement: BAS-04
    verification: []
    human_judgment: true
    rationale: "Honest-reporting prohibition is a wording judgment; the docs call the figure a model-selection estimate on the development set and the model an engineering baseline, and a reviewer should confirm that reading"

duration: 25 min
completed: 2026-10-16
status: complete
---

# Phase 7 Plan 20: Phase 7 runbook, shared exit-code table, architecture and two ADRs Summary

**The Phase 7 machinery is documented before any real result exists: a runnable TCGA V0 runbook in `experiments/README.md`, the shared exit-code table 0-8 in `docs/DEV_GUIDE.md`, the architecture of the new modules, CLIs and artifacts, ADR-36 and ADR-37, and the Phase 6 runbook brought to its final state with the 07-05 output keys.**

## Performance

- **Duration:** 25 min (about 8 min of it the three full suites)
- **Started:** 2026-10-15T18:36:00Z (approximate; taken from the previous plan's close-out commit)
- **Completed:** 2026-10-15T19:01:00Z
- **Tasks:** 2 (Task 1 tracer, Task 2 auto)
- **Files modified:** 6 (5 docs plus one test)

## Accomplishments

- **Runbook.** `experiments/README.md` replaces the Phase 3 "BLOCKED" banner and the stale "slides not downloaded" banner with an honest status note, and gains "TCGA-NSCLC V0 runbook (Phase 7)": shell variables, ground rules (main checkout, one GPU job, paths from `WSI_*` or the repo root, held-out set locked, honest labels), then A prepare (preflight, pilot, worker trial without `--report`, full run with `--extractions-out`), B pre-registration (`write_frozen_v1`, split freeze and `--verify`, sha pin, `--check-protocol`, `--preflight --pilot-g`, the first two user commits), C pilot G and `--record-pilot-g` (third user commit, both files together), D CV, `analyze_cv.py`, `refit_model.py`, `register_model.py` and the real app test. The rule "no predictions on test-institution slides until Phase 16 (D-04, D-36)" is stated twice. The layout table lists the new scripts and configs, and the `train_mil.py` exit table gained exit 1 (divergence) and the D-03(d) note.
- **Exit codes.** `docs/DEV_GUIDE.md` now shows rows 0-8 (`grep -cE '^\| *[0-8] *\|'` = 9), titled as the one table shared by Phases 5-9 and 16, with 1 = a failed batch item (prepare slide or diverged unit), 5 and 6 never falling back to CPU and distinct in every CLI, 7 and 8 register-only, plus the dev-slide rule. The GPU CLI list and the `--min-free-vram-gib` defaults now include `run_cv.py` and `refit_model.py`.
- **Architecture.** `docs/ARCHITECTURE.md` gets the new rows in the module tables, a "Phase 7: baseline MIL on real data" section (torch-free and torch modules, a CLI table with reads, writes and notes, the data-flow chain, a committed-vs-ignored artifact table, the `model_confidence` / `format_confidence_percent` contract with the shared case file, the `ModelInfo` and `InferenceResult` fields) and the new artifact paths.
- **ADRs.** ADR-36 and ADR-37 follow ADR-35; ADR-36 records the frozen split, per-slide pins, locked test policy, in-place freeze with the template fixture (C-02), lock key `test_set_sha256` (R-41), pilot G as amendment v2 and divergence as exit 1; ADR-37 records pooled-OOF temperature through `run_training(calibration=...)` (C-04), optional result fields without a version bump, `model_confidence()`, the D-37 formatter, `model-card/1.0` bound to the weights sha (exits 7 and 8) and the P-2 wording reconciliation. `grep -c '^## ADR-25'` is 0.
- **Phase 6 runbook.** The overview table and the "final state" paragraph replace every "pending" line (150/150 verified, QC complete, Phase 7 preparation 150 ok); the draw paragraph tells the one reserve replacement and drops the pre-replacement cohort id; step 7 and step 12 describe `planned` / `planned_slide_ids` / `planned_bytes` and the prune counts; the stale "spike slides currently sit in slides/" note is corrected; the measured full-download rates (06-21) are added.

## Task Commits

1. **Task 1 (tracer): runbook, dev-slide rule, exit-code table, Phase 6 runbook lines** - `0438e0d` (docs). Tracer gate in auto mode: the `<verify>` greps, `test_datasets_docs.py` (9 passed) and the benchmark hygiene test (4 passed) were re-run green before Task 2 ("Tracer verified end-to-end — expanding").
2. **Task 2: ARCHITECTURE and ADR-36 / ADR-37** - `cff17d6` (docs; includes the one-line test adaptation below)

**Plan metadata:** the docs(07-20) commits that carry this file, STATE.md and ROADMAP.md.

## Files Created/Modified

- `experiments/README.md` - status note, layout rows, TCGA V0 runbook, `train_mil.py` exit table rows
- `docs/DEV_GUIDE.md` - exit-code table 0-8, dev-slide rule, GPU CLI list, experiments pointer
- `docs/ARCHITECTURE.md` - Phase 7 section, module / API / frontend rows, artifact paths
- `docs/DECISIONS.md` - ADR-36 and ADR-37
- `docs/dataset-tcga-nsclc.md` - final state, draw paragraph, output keys, prune and spike-slide notes, full-download measurement
- `src/ai/tests/test_datasets_docs.py` - see deviation 1

## Decisions Made

- **ADR numbers: ADR-36 and ADR-37** (next two free numbers after ADR-35; ADR-25 not taken).
- The cohort id is not retyped in any doc; the Phase 6 runbook says to read `dataset.cohort_id` from the committed task YAML.
- Worker-trial command documented without `--report` (07-14 note).
- Status lines are written as of this plan (pilot, full prepare, protocol v1 and the split freeze are done in this checkout by 07-14, 07-01 and 07-02; pilot G, CV, refit and registration are 07-21 and 07-22); no measured CV, calibration or probe figure appears in any doc, so the result slots stay for 07-23.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] `test_phase6_adr_is_numbered_one_above_the_previous_and_never_adr_25` required the Phase 6 ADR to be the highest-numbered ADR**
- **Found during:** Task 2 (the plan's own verification runs this file; it failed with `35 == 37` after ADR-36 and ADR-37 were added)
- **Issue:** the assertion `adr_number == max(numbers)` encodes "highest at landing", which any later ADR (the plan requires two) necessarily breaks. `src/ai/tests/test_datasets_docs.py` is not in the plan's `files_modified`.
- **Fix:** replaced by `adr_number <= max(numbers)` with a comment; the checks that the ADR is one above the previous number, is never ADR-25 and is unique are unchanged.
- **Files modified:** `src/ai/tests/test_datasets_docs.py`
- **Verification:** `test_datasets_docs.py` 9 passed
- **Committed in:** `cff17d6`

**2. [Rule 3 - Scope note] Small additions around the planned edits**
- The `train_mil.py` exit table in `experiments/README.md` and the GPU CLI list and flag defaults in `docs/DEV_GUIDE.md` were updated so they do not contradict the new shared table (07-16 added exit 1 to `train_mil.py`; `run_cv.py` and `refit_model.py` are GPU consumers with a 1.0 GiB headroom default). The layout table of `experiments/README.md` lists the new scripts and configs.

**3. [Plan note] WR-07 suggested a doc test that the runbook cohort id equals the YAML's**
- Not added: the runbook no longer contains a cohort id, so there is nothing to compare; the plan lists no test file for it.

---

**Total deviations:** 1 auto-fixed (Rule 1) plus 2 notes
**Impact on plan:** none on scope; the test edit only removes an assumption the planned ADRs invalidate.

## Issues Encountered

- `ADR-35` (Phase 6) still says the download, QC and review "are pending (06-21, 06-22)". It is a dated decision record and `test_datasets_docs.py` pins its content, so it was left as written; the runbook, not the ADR, carries the final state.
- `docs/TODO.md`, `AGENTS.md` (status line, test counts), `docs/phase7-report.md`, the research Key numbers and the REQUIREMENTS traceability are 07-23's and were not touched. `AGENTS.md` still says real-data training is blocked.

## Verification

- Plan `<verification>`: `cd src/ai && pytest -q tests/test_datasets_docs.py` - 9 passed.
- Task 1 and Task 2 `<automated>` greps all pass (`test-institution`, `gpu_busy`, `planned_slide_ids`, `cohort_batch`, `format_confidence_percent`, both ADR titles); acceptance: exit-code rows = 9, no "BLOCKED" in `experiments/README.md`, `^## ADR-25` count 0.
- Identifier check over all five docs with `wsi_ai.privacy` patterns: no TCGA barcode, no GDC UUID, no `.svs` file name except the two documented non-TCGA examples.
- Full suites after the last edit: `src/ai` 1357 passed, 1 skipped (`test_filelock.py:133`, /proc); `experiments` 390 passed; `src/backend/tests/test_repo_hygiene.py` 29 passed. Counts equal the 07-18 baseline (no code change).

## Known Stubs

None. The docs contain no placeholder values; result slots (CV figures, model card, pilot G) are deliberately absent until 07-21 to 07-23.

## Threat Flags

None. T-07-72 (identifiers in public docs) mitigated: no cohort id copied, identifier-free scan and the Phase 6 docs test green. T-07-73 (exit-code drift) mitigated: the table was written from `cv_common` / `register_model` constants and the 07-13, 07-16, 07-18 summaries.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 07-21 (real pilot G and CV) and 07-22 (refit, registration, real app test) can follow the README runbook; the real-data cells in the runbook are unfilled on purpose.
- 07-23 must update `docs/TODO.md`, `AGENTS.md` (status, counts), `docs/phase7-report.md`, the Key numbers and the traceability, and record the numbers and results the two ADRs defer to it.
- The wording rule of the AnalysisPanel (ADR-37, coverage item D4 of 07-12) still needs a human read.

## Self-Check: PASSED

- Files modified exist and carry the changes: `experiments/README.md`, `docs/DEV_GUIDE.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`, `docs/dataset-tcga-nsclc.md`, `src/ai/tests/test_datasets_docs.py`.
- Commits `0438e0d` and `cff17d6` exist on `planning/v1-clinicgraphrag`.
- Acceptance greps and the suites above pass; no background process left running by this plan.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-16*
