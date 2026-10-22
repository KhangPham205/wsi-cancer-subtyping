---
phase: 06-tcga-nsclc-cohort-acquisition-qc
plan: 12
subsystem: dataset-qc
tags: [contact-sheet, blinded-review, manual-review, confounders, pillow, png]

requires:
  - phase: 06-tcga-nsclc-cohort-acquisition-qc
    provides: "06-03 slide_qc (QcRecord, SLIDES_QC_COLUMNS), 06-07 cohort_io (csv_bytes, canonical_json_bytes), tcga_nsclc.Reason"
provides:
  - "render_contact_sheets: blinded 6x5 PNG pages (30 tiles, slide_id order, captions p{NN}-{tile:02d} · {slide_id[6:14]}), byte-deterministic"
  - "contact_sheet_index_bytes and create-only ensure_manual_review_template (human-owned qc/manual_review.csv)"
  - "read_manual_review / read_contact_sheet_index / apply_manual_review (fail -> X_QC_MANUAL, detail manual_review)"
  - "manual_review_missing_bytes (tool-owned qc/manual_review_missing.csv) and unreviewed() over every selected slide (D-48)"
  - "confounder_tables / confounders_json_bytes / confounders_markdown with the class_exclusive_level warning (D-45)"
affects: [06-19 qc_slides CLI (run --contact-sheet, finalize), 06-20 and later verify/finalize plans, Phase 7 label-CSV consumers]

actuals:
  tokens: 9155
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "Blinding by construction: the renderer receives only slide_id -> pixels, so class, site, barcode and patient order cannot reach captions or tile order"
    - "Human-owned file contract: exclusive-create template (O_EXCL), tools read it but never write it; new rows go to a separate tool-owned file"
    - "Count honesty: unreviewed() iterates the selected slides, never the index"

key-files:
  created: []
  modified:
    - src/ai/wsi_ai/datasets/slide_qc.py
    - src/ai/tests/test_datasets_qc.py

key-decisions:
  - "Page and tile numbers are 1-based (p01-01 is the first tile); pages are always the full 6x5 canvas so page sizes are identical"
  - "ensure_manual_review_template uses an exclusive create (O_EXCL), not check-then-atomic-replace, so two racing runs can never overwrite the reviewer's file"
  - "read_manual_review: missing file -> {}; case-insensitive pass/fail; a slide decided twice is a line-numbered ValueError (ambiguous human decision); errors never echo file content"
  - "sheet_thumbnail raises ValueError when the level read_thumbnail would decode exceeds 64 M pixels, instead of cropping (a crop would mislead the reviewer)"
  - "dev partition = split != test (matches selection.py per_partition); class-exclusive warnings are computed on the all partition only"
  - "confounder_tables adds a top-level qc_outcome table (pass/fail by class) so QC losses by class are visible; the per-partition keys stay exactly CONFOUNDER_ATTRIBUTES"

patterns-established:
  - "Blinded-review pattern: pure function of (slide_id, pixels) -> PNG, with permutation tests on patient id and class"
  - "Tool-owned companion file (manual_review_missing.csv) next to a human-owned file"

requirements-completed: [DATA-05]

coverage:
  - id: D1
    description: "Blinded, deterministic contact sheets: 30 tiles per page, slide_id order, captions without class/barcode/site, PNG only, byte-identical across runs and invariant under patient/class permutation"
    requirement: "DATA-05"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_qc.py#test_contact_sheet_pages_and_blinded_captions"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_qc.py#test_contact_sheet_png_deterministic"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_qc.py#test_contact_sheet_order_independent_of_patient_and_class"
        status: pass
    human_judgment: false
  - id: D2
    description: "Contact-sheet index CSV and create-only manual-review template that tools never overwrite; empty input gives header-only outputs"
    requirement: "DATA-05"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_qc.py#test_manual_review_template_not_overwritten"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_qc.py#test_empty_inputs_produce_header_only_outputs"
        status: pass
    human_judgment: false
  - id: D3
    description: "Manual decisions read with line-numbered errors; a manual fail becomes X_QC_MANUAL; replacement slides listed in manual_review_missing.csv without touching manual_review.csv"
    requirement: "DATA-05"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_qc.py#test_read_manual_review_validates_decisions"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_qc.py#test_apply_manual_review_fail_sets_X_QC_MANUAL"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_qc.py#test_manual_review_missing_rows_for_new_slides"
        status: pass
    human_judgment: false
  - id: D4
    description: "unreviewed() counts over all selected slides; a missing or stale contact-sheet index never lowers the count"
    requirement: "DATA-05"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_qc.py#test_unreviewed_counts_all_selected_slides"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_qc.py#test_unreviewed_missing_or_stale_index"
        status: pass
    human_judgment: false
  - id: D5
    description: "Descriptive confounder tables (class x scanner/magnification/compression/year/vendor/flags) for all/dev/test with class_exclusive_level warning, canonical JSON and markdown"
    requirement: "DATA-05"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_qc.py#test_confounder_tables_and_class_exclusive_warning"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_qc.py#test_confounders_markdown_and_json"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_qc.py#test_confounders_are_empty_for_no_records"
        status: pass
    human_judgment: false
  - id: D6
    description: "Contact sheet readability for a real reviewer (tile size, caption legibility on real H&E thumbnails)"
    verification: []
    human_judgment: true
    rationale: "Only synthetic noise thumbnails exist so far; whether 256 px tiles with 10 px captions are adequate for judging real slides needs a reviewer on the real cohort (06-19/real QC run)."

duration: 12min
completed: 2026-10-14
status: complete
---

# Phase 6 Plan 12: Contact Sheet, Manual Review and Confounders Summary

**Blinded 6x5 PNG contact sheets with slide_id-ordered captions, a create-only human-owned manual-review file with X_QC_MANUAL intake and a never-undercounting `unreviewed()`, plus descriptive class x batch confounder tables with a class-exclusive warning, all added to `wsi_ai.datasets.slide_qc`.**

## Performance

- **Duration:** 12 min
- **Started:** 2026-10-14T10:03:41Z
- **Completed:** 2026-10-14T10:15:44Z
- **Tasks:** 3 (Task 1 tracer; Tasks 2 and 3 TDD, RED then GREEN)
- **Files modified:** 2 (`slide_qc.py` +455/-5, `test_datasets_qc.py` +309)

## Accomplishments

- **Blinded contact sheet (D-44).** `render_contact_sheets(thumbnails)` takes only `slide_id -> RGB array`, so nothing about class, site, barcode or patient can enter a caption or the tile order. Pages are 30 tiles (6x5), tiles letter-boxed to at most 256 px, captions `p{NN}-{tile:02d} · {slide_id[6:14]}`, saved as metadata-free PNG so reruns and reversed/permuted inputs give identical bytes. `sheet_thumbnail` reuses `read_thumbnail` behind a 64 M pixel guard.
- **Human-owned manual review (D-44, D-46, D-48).** The template is created with an exclusive open and never rewritten. `read_manual_review` is strict (line-numbered errors, no content echoed). `apply_manual_review` turns a manual fail into `X_QC_MANUAL` / `manual_review` without disturbing earlier automatic failures. Reserve replacements get rows in the tool-owned `manual_review_missing.csv`, which never counts as a decision. `unreviewed()` iterates the selected slides, so a missing index (`read_contact_sheet_index` returns `{}`) or a stale one yields the true count.
- **Confounders (D-45).** `confounder_tables` counts class x {scanner_id, mag_class, compression, scan_year, vendor, appmag_mpp_mismatch, mirax_converted} for all/dev/test over passing and failing records, with `class_exclusive_level` warnings at n >= 5; `confounders_json_bytes` is canonical and `confounders_markdown` renders the same tables plus optional D-18 header-summary tables, with no inferential statistics.
- **Tests.** `test_datasets_qc.py` collects 34 tests (was 20; criterion was >= 26). Full suites: `src/ai` 1115 passed / 1 skipped (was 1100 / 1), backend 157, experiments 277.
- **Synthetic contact-sheet page (test-run output):** `/tmp/claude-1000/-media-Data-MyDocuments-D-Lecture-SE374-ComputerVisionInMedical-02--project-wsi-cancer-subtyping/2df25153-0738-403b-a852-a9cb8b4c0921/scratchpad/contact_sheet_p01.png` (31 seeded noise thumbnails of random size, page 1 of 2; this is a software-behaviour artifact, not cohort data).

## Task Commits

1. **Task 1: records -> blinded contact-sheet pages -> index CSV -> manual-review template (tracer)** - `83decf8` (feat)
2. **Task 2: manual decisions, X_QC_MANUAL, replacement review, unreviewed** - RED `531a26c` (test), GREEN `ecf725b` (feat)
3. **Task 3: confounder tables with class-exclusive warning** - RED `53a305d` (test), GREEN `bc69fe7` (feat)

**Plan metadata:** recorded in the following `docs(06-12)` commit.

## Files Created/Modified

- `src/ai/wsi_ai/datasets/slide_qc.py` - contact-sheet rendering and index, manual-review template/reader/applier/missing-rows/unreviewed, confounder tables, JSON and markdown; module docstring now documents the human-owned file contract
- `src/ai/tests/test_datasets_qc.py` - 14 new tests (blinding, determinism, order independence, no-overwrite, empty inputs, thumbnail guard, review reader, X_QC_MANUAL, missing rows, unreviewed, confounders); the 20 06-03 tests are unchanged and green

## Decisions Made

See `key-decisions` above. The ones a later plan must know: pages/tiles are 1-based; `read_manual_review` of a missing file is `{}`; a duplicate slide row in `manual_review.csv` is an error; `dev` means `split != "test"`; class-exclusive warnings come from the `all` partition; `qc_outcome` is an extra top-level key next to `warnings`.

## Deviations from Plan

### Interpretations

**1. [Interpretation] Tracer feedback gate not run as a human checkpoint**
- **Found during:** Task 1 (tracer)
- **Issue:** `config.json` mode is `interactive`, so the tracer protocol asks for a `checkpoint:human-verify` after the tracer commit. The tracer `<verify>` is a fully automated pytest command, `workflow.human_verify_mode` is unset (default end-of-phase, no mid-flight halts), the orchestrator dispatched this plan for sequential end-to-end execution, and every earlier tracer plan of this phase ran through without a halt.
- **Resolution:** re-ran the tracer verify (`pytest tests/test_datasets_qc.py tests/test_datasets_torch_free.py`, 44 passed) and rendered/inspected a synthetic page image before starting Tasks 2 and 3. The sheet is flagged for human judgment in coverage D6.

**2. [Interpretation] `qc_outcome` table added to `confounder_tables`**
- **Found during:** Task 3
- **Issue:** the plan says to use "qc records (passing and failing slides alike, flagged by qc_status) so QC losses by class are visible", but the specified table shape has no place where the flag is visible.
- **Fix:** a separate top-level `qc_outcome: {partition: {class: {pass, fail}}}` (rendered in the markdown); the partition dicts keep exactly the seven `CONFOUNDER_ATTRIBUTES` keys.
- **Files modified:** `src/ai/wsi_ai/datasets/slide_qc.py`, `src/ai/tests/test_datasets_qc.py`
- **Committed in:** `bc69fe7`, `53a305d`

### Auto-fixed Issues

**3. [Rule 2 - Missing critical] Duplicate slide rows and unreadable bytes rejected in `read_manual_review`**
- **Found during:** Task 2
- **Issue:** the plan validates decision values and slide ids only; a slide decided twice (e.g. pass and fail) would silently let the last row win, which is an unaccountable manual exclusion.
- **Fix:** a repeated slide id raises `ValueError("line N: ...")`; a non-UTF-8 file raises a line-1 `ValueError`. No error text echoes file content (D-57).
- **Verification:** `test_read_manual_review_validates_decisions`
- **Committed in:** `ecf725b`

---

**Total deviations:** 3 (2 interpretations, 1 Rule 2 addition)
**Impact on plan:** none on scope; all three tighten the specified behaviour. No architectural change.

## Issues Encountered

None. Ruff reported one import-order issue in the test file after Task 1 (fixed before the commit).

## Known Stubs

None.

## Threat Flags

None. T-06-33 (manual_review.csv tampering) is mitigated by the exclusive-create template, the separate tool-owned missing-rows file and the strict line-numbered reader; T-06-34 (caption/order disclosure) by the slide_id-only renderer with the blinded-caption and permutation tests.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 06-19 (`qc_slides.py run|add-failure|finalize`): it can write `contact_sheet_p{NN}.png`, `contact_sheet_index_bytes`, the create-only template, `manual_review_missing.csv`, `confounders_v1.json/.md` and the `unreviewed` count for `qc_final_v1.json`.
- Caller contract to keep: pass `unreviewed()` the full selected slide-id list and the index read from disk (it returns `{}` when `--contact-sheet` was not run), and write `manual_review_missing.csv` from the same inputs.
- Real-cohort readability of the sheet is untested (synthetic only); see coverage D6.

---
*Phase: 06-tcga-nsclc-cohort-acquisition-qc*
*Completed: 2026-10-14*

## Self-Check: PASSED

- `src/ai/wsi_ai/datasets/slide_qc.py` and `src/ai/tests/test_datasets_qc.py` exist; commits `83decf8`, `531a26c`, `ecf725b`, `53a305d`, `bc69fe7` found in git history.
- Acceptance greps: 5 contact-sheet/template defs, `X_QC_MANUAL` present, 3 review defs; `test_datasets_qc.py` collects 34 tests, all pass.
- Plan verification: `tests/test_datasets_qc.py` green; `src/ai` full suite 1115 passed / 1 skipped; backend 157 passed; experiments 277 passed; ruff clean on both touched files.
