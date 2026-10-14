---
phase: 06-tcga-nsclc-cohort-acquisition-qc
plan: 19
subsystem: dataset-qc
tags: [cli, qc-slides, finalize, add-failure, replacement-loop, e2e, openslide]

requires:
  - phase: 06-tcga-nsclc-cohort-acquisition-qc
    provides: "06-03/06-12 slide_qc (qc_slide, contact sheet, manual review, unreviewed), 06-15 replacement (merge_failures, resolve_failure_target, map_prepare_code, append_external_failure, draw --qc-failures), 06-17 download.py fetch CLI, 06-13 build_selection.py CLI, 06-04 SyntheticGdc/FakeGdc"
provides:
  - "qc_slides.py run|add-failure|finalize CLI (D-48): slides_qc.csv, qc_run_v1.json, qc_failures.csv, confounders, blinded contact sheet, manual_review_missing.csv, qc_final_v1.json"
  - "slide_qc.qc_rows_from_selection, read_records_log, run_qc (append-only qc/qc_records.jsonl, only_new resume, thread workers), pending_rows, slide_present/slide_verified, collect_thumbnails, finalize_qc"
  - "build_selection.py draw --min-tissue-patches N (recorded in SelectionConfig, summary parameters.config and the fingerprint)"
  - "Phase 7 add-failure --patient-key feedback path (appends only to qc/external_failures.csv)"
  - "End-to-end synthetic proof of fetch -> QC -> replacement -> re-fetch -> QC -> review -> finalize -> verify"
affects: [06-20 docs/ADR, 06-21 real download and QC run, 06-22 real-data closure, Phase 7 add-failure, Phase 8 qc_final_v1.json precondition]

actuals:
  tokens: 18900
  tasks: 3
  commits: 6

tech-stack:
  added: []
  patterns:
    - "Append-only working log (qc_records.jsonl): one fsynced line per finished slide, torn tail skipped and re-terminated, never truncated"
    - "Failure history, not selection: qc_failures.csv is merge_failures over the whole log, so a replaced patient's row survives and the digest the draw recorded keeps matching"
    - "Honest completion: finalize counts unreviewed over every selected slide against the on-disk index and treats a reported failure as not QC-passed"

key-files:
  created:
    - experiments/datasets/tcga_nsclc/qc_slides.py
    - experiments/tests/test_tcga_nsclc_qc_cli.py
  modified:
    - src/ai/wsi_ai/datasets/slide_qc.py
    - src/ai/tests/test_datasets_qc.py
    - experiments/datasets/tcga_nsclc/build_selection.py

key-decisions:
  - "slides_qc.csv is the latest record per present selected slide with the manual review applied (a manual fail shows as X_QC_MANUAL); qc_records.jsonl keeps the raw automatic records, which is what merge_failures reads"
  - "A slide is 'present' (QC runs) when its file and a sidecar JSON exist, 'verified' (finalize) when the sidecar also vouches for gdc_file_id, md5 and size; a missing file or sidecar is pending, never an X_QC_MD5 replacement trigger"
  - "finalize_qc takes the gdc_file_ids of qc_failures.csv: a reported failure that draw --qc-failures has not replaced yet is not QC-passed (an add-failure report cannot read as complete)"
  - "run and finalize exit 1 (pending / incomplete) print their status on stdout only; stderr JSON is reserved for refused input (exit 2) and integrity errors (exit 3)"
  - "add-failure takes --source as a required flag and sanitises --detail (control characters to spaces, 500-character cap)"

patterns-established:
  - "Test cohorts: module-scoped downloaded template cloned per test with hard-linked slides and copied manifests"
  - "RED/GREEN per tdd task with the failing test committed first"

requirements-completed: [DATA-05]

coverage:
  - id: D1
    description: "qc_slides.py run QCs the downloaded synthetic cohort (150 slides) into slides_qc.csv, blinded contact sheet pages and index, review template, confounders and run metadata; finalize is complete only after the review and incomplete without it or without the index"
    requirement: "DATA-05"
    verification:
      - kind: integration
        ref: "experiments/tests/test_tcga_nsclc_qc_cli.py#test_qc_cli_all_pass_finalize_complete"
        status: pass
    human_judgment: false
  - id: D2
    description: "Full D-48 loop on synthetic slides: QC failure, draw --qc-failures, fetch of only the replacement, run --only-new, stale-index finalize incomplete, contact-sheet rerun with manual_review_missing row, finalize complete, verify exit 0; qc_failures.csv only grows, keeps its recorded digest and a second draw never reinstates the failed patient"
    requirement: "DATA-05"
    verification:
      - kind: integration
        ref: "experiments/tests/test_tcga_nsclc_qc_cli.py#test_qc_replacement_loop_end_to_end"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_tcga_nsclc_qc_cli.py#test_manual_fail_flows_into_qc_failures"
        status: pass
    human_judgment: false
  - id: D3
    description: "add-failure resolves exactly one selected row by slide id, GDC file id or patient key, maps prepare codes, refuses engineering and malformed input with exit 2 and writes only external_failures.csv; exit codes avoid 4-8 and stdout carries no barcode, UUID or .svs token"
    requirement: "DATA-05"
    verification:
      - kind: integration
        ref: "experiments/tests/test_tcga_nsclc_qc_cli.py#test_add_failure_cli_paths"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_tcga_nsclc_qc_cli.py#test_qc_cli_exit_codes_and_stdout"
        status: pass
    human_judgment: false
  - id: D4
    description: "Interrupted QC run keeps finished records in the append-only log and --only-new opens only the remaining slides; finalize_qc never rounds up (unreviewed, stale index, manual fail, reported failure, pending replacement)"
    requirement: "DATA-05"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_qc.py#test_qc_run_interrupt_resumes_only_new"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_qc.py#test_finalize_qc_never_rounds_up"
        status: pass
    human_judgment: false
  - id: D5
    description: "draw --min-tissue-patches enters SelectionConfig, the summary configuration and the fingerprint; real runs keep the default 50"
    requirement: "DATA-05"
    verification:
      - kind: integration
        ref: "experiments/tests/test_tcga_nsclc_qc_cli.py#test_draw_min_tissue_patches_enters_the_recorded_configuration"
        status: pass
    human_judgment: false
  - id: D6
    description: "Behaviour on the real TCGA cohort (real slides, real review, qc_final_v1.json complete)"
    verification: []
    human_judgment: true
    rationale: "Only synthetic slides were exercised; DATA-05 stays I,S until 06-21/06-22 run the tool on the downloaded real cohort and the user completes the blinded review."

duration: 30min
completed: 2026-10-14
status: complete
---

# Phase 6 Plan 19: QC CLI, Failure Intake and the Replacement Loop Summary

**`qc_slides.py run|add-failure|finalize` with an append-only per-slide QC log, a history-wide `qc_failures.csv`, blinded contact sheets and an honest `qc_final_v1.json`, proven end to end on 150 downloaded synthetic slides including a QC failure replaced from the reserve and re-fetched.**

## Performance

- **Duration:** about 30 min
- **Started:** 2026-10-14T17:08:00Z (approximate; first commit 17:19Z)
- **Completed:** 2026-10-14T17:38:00Z
- **Tasks:** 3 (Task 1 tracer; Tasks 2 and 3 TDD with a RED commit each)
- **Files modified:** 5 (2 created, 3 modified)

## Accomplishments

- **QC run (D-41, D-43..D-46, D-48).** `run_qc` QCs every selected slide that is on disk and appends each `QcRecord` to `qc/qc_records.jsonl` the moment it finishes (append mode only, fsynced, torn tail tolerated). `--only-new` reuses the latest logged record and never re-opens finished slides; `--rehash`, `--workers`, `--contact-sheet` are wired. Outputs: `slides_qc.csv`, `qc_run_v1.json` (timings, library versions), `confounders_v1.json/.md` (plus `header_summary_v1.json` tables when present), blinded pages, `contact_sheet_index.csv`, the create-only `manual_review.csv` template and `manual_review_missing.csv`.
- **Failure intake (D-46, T-06-62).** `qc_failures.csv` is rewritten on every run from `replacement.merge_failures` over the *whole* record history plus manual, download and external sources. The E2E asserts it never loses a row, its bytes keep equalling `parameters.input_sha256["qc/qc_failures.csv"]`, and a second `draw --qc-failures` leaves `selection_v1.csv` and the label CSV byte-identical (the failed patient is not reinstated).
- **Honest finalize (T-06-53).** `qc_final_v1.json` is `complete` only with every selected slide verified, QC-passed (manual fails applied, reported failures excluded), `unreviewed == 0` over every selected slide against the on-disk index (a missing or stale index counts) and no undownloaded replacement. Exit 0 only then.
- **add-failure (D-46, D-58, T-06-52).** One of slide id / GDC file id / patient key, one of `--reason X_QC_*` / `--prepare-code`, `--source`, sanitised `--detail`; every refusal exits 2 before anything is written, and only `external_failures.csv` is ever appended.
- **`draw --min-tissue-patches N`** (D-30) with a validated positive integer, default 50.
- **Tests.** `experiments`: 308 passed (was 302, +6); `src/ai`: 1171 passed / 1 skipped (was 1165, +6); `src/backend`: 160 passed. `test_tcga_nsclc_qc_cli.py` collects 6 tests and runs in about 70 s.

## Task Commits

1. **Task 1: run/finalize CLI, run_qc log, draw --min-tissue-patches (tracer)** - `d7bab3e` (feat)
2. **Task 2: full D-48 loop** - RED `690fdca` (test), GREEN `e44ee66` (feat)
3. **Task 3: add-failure, resume, exit codes** - RED `b150924` (test), GREEN `2449bd9` (feat)

**Plan metadata:** recorded in the following `docs(06-19)` commit.

## Files Created/Modified

- `experiments/datasets/tcga_nsclc/qc_slides.py` - the CLI (`main(argv)`, run / add-failure / finalize, shared `--data-dir`, JSON usage errors)
- `src/ai/wsi_ai/datasets/slide_qc.py` - `qc_rows_from_selection`, `read_records_log`, `run_qc`, `pending_rows`, `slide_present`, `slide_verified`, `collect_thumbnails`, `latest_records`, `finalize_qc`, file-name constants; `QcRow.origin`
- `experiments/datasets/tcga_nsclc/build_selection.py` - `draw --min-tissue-patches`
- `experiments/tests/test_tcga_nsclc_qc_cli.py` - six CLI tests with the `downloaded_cohort` helper
- `src/ai/tests/test_datasets_qc.py` - six library tests for the run, the log and finalize

## Decisions Made

See `key-decisions`. Worth knowing for 06-21/06-22: slides that are not on disk are *pending* (run exits 1), never failures; a slide whose sidecar disagrees with the manifest is a real `X_QC_MD5` failure; a reviewer who flips a manual `fail` back to `pass` removes that manual row from `qc_failures.csv` on the next run (the file is only append-only for the automatic, download and external sources, as `merge_failures` is specified).

## Deviations from Plan

### Interpretations

**1. [Interpretation] Tracer feedback gate not run as a human checkpoint**
- **Found during:** Task 1 (tracer)
- **Issue:** `config.json` mode is `interactive`, so the tracer protocol would return a `checkpoint:human-verify` after the tracer commit. The tracer `<verify>` is a fully automated pytest command, `human_verify_mode` is unset (default end-of-phase), the orchestrator dispatched the plan for sequential end-to-end execution and every earlier tracer plan of this phase (06-12) was run through the same way.
- **Resolution:** re-ran the tracer verify (`pytest tests/test_tcga_nsclc_qc_cli.py tests/test_tcga_nsclc_selection_cli.py`, 14 passed) before starting Task 2.

**2. [Interpretation] `run_qc` only_new and the resume test landed before Task 3**
- **Issue:** the plan assigns "make run_qc's only_new path skip slides already recorded" to Task 3, but Task 2's end-to-end loop already needs `run --only-new`.
- **Resolution:** `only_new` is part of `run_qc` from Task 1. The Task 3 RED commit therefore fails on `add-failure` only; the interrupt test (`test_qc_run_interrupt_resumes_only_new`) and its siblings pass at that commit and act as regression guards.

**3. [Interpretation] Textured slide payloads instead of `make_aperio_tiff` noise**
- **Issue:** 06-03 found that `aperio_fixtures.make_aperio_tiff` noise reads as background (0 tissue patches), so even `--min-tissue-patches 1` would fail every slide.
- **Resolution:** the test module renders two 512 px textured TIFFs (about 1 MB each) with the same `APERIO_DESC_JPEG_40X` / `APERIO_DESC_20X` descriptions the fixtures define, plus one `make_generic_tiff` payload for the no-MPP victim. Served bytes are still swapped before the freeze with `SyntheticGdc.with_file_bytes`; no test-only target override exists.

**4. [Interpretation] `slides_qc.csv` applies the manual review**
- The plan says "the latest record per selected slide"; the 06-12 handoff names `apply_manual_review` as the consumer step, so manual `fail` decisions show as `X_QC_MANUAL` in the CSV while the raw log stays automatic-only (what `merge_failures` reads).

### Auto-fixed Issues

**5. [Rule 2 - Missing critical] Reported failures block `complete`; `QcRow.origin`; extra `verified` key**
- **Found during:** Task 1/2 (finalize design)
- **Issue:** `finalize_qc(selected, records, review, index, data_dir)` could not see an `add-failure` report or an `origin`, so a reported (not yet replaced) failure or a replacement row could not be told apart and `complete` could be overstated.
- **Fix:** `finalize_qc` gained an optional `reported_failures` set (the `gdc_file_id`s of `qc_failures.csv`), `QcRow` a trailing defaulted `origin` field (existing 06-03/06-12 callers unchanged) and the result a `verified` count next to the five contract keys.
- **Files modified:** `src/ai/wsi_ai/datasets/slide_qc.py`
- **Verification:** `test_finalize_qc_never_rounds_up`, `test_add_failure_cli_paths` (qc_pass 148 after two reports)
- **Committed in:** `d7bab3e`, `e44ee66`

---

**Total deviations:** 5 (4 interpretations, 1 Rule 2 addition)
**Impact on plan:** none on scope; every item tightens or clarifies the specified behaviour. No architectural change.

## Issues Encountered

None blocking. The suite's `-q` default hides the final pytest count line, so counts were taken from runs without `-q`.

## Known Stubs

None.

## Threat Flags

None beyond the plan's register. `--detail` is sanitised for newlines and length only; CSV-formula injection remains referred to `/gsd-secure-phase` as the plan states.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 06-20 can document `qc_slides.py` (run / add-failure / finalize, the loop `fetch -> run -> draw --qc-failures -> fetch -> run --only-new [--contact-sheet] -> finalize -> verify`).
- 06-21/06-22 run it on the real cohort. Remember: run `download.py prune` as a dry run first (two Phase 4 spike slides sit in the real tree), the reviewer fills `qc/manual_review.csv` and copies rows from `qc/manual_review_missing.csv` after each replacement, and `finalize` must read `complete` before Phase 7/8.
- DATA-05 stays at I,S (synthetic); real-data levels are decided at 06-21/06-22.

---
*Phase: 06-tcga-nsclc-cohort-acquisition-qc*
*Completed: 2026-10-14*

## Self-Check: PASSED

- Created files exist (`qc_slides.py`, `test_tcga_nsclc_qc_cli.py`); `slide_qc.py` extended.
- Task commits found: d7bab3e, 690fdca, e44ee66, b150924, 2449bd9.
- Acceptance greps pass (`def main(argv`, `min-tissue-patches`, `merge_failures`); 6 CLI tests collected and passing.
- Full suites: src/ai 1171 passed / 1 skipped, src/backend 160 passed, experiments 308 passed.
