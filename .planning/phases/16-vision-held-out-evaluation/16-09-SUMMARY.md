---
phase: 16-vision-held-out-evaluation
plan: 09
subsystem: evaluation
tags: [paper-values, tables-3-5, not-comparable, pdftotext, d-31]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: D-31 transcription spec and CONTEXT reference values (16-CONTEXT.md)
provides:
  - experiments/configs/paper_reference_values.yaml (schema paper-reference-values/1.0) with paper Table 3 (45 rows), Table 4 (4 rows), Table 5 (4 rows), per-class AUC (4) and AUPRC (4), every entry comparable false
  - experiments/tests/test_paper_reference_values.py (schema, pages, row count, best-row and value pins)
affects: [16-22 heldout_report section 8 (--paper-values default path), Phase 18 paper-values snapshot]

actuals:
  tokens: 8300
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Public paper numbers committed as a pinned YAML with a not-comparable label on every entry, read with yaml.safe_load only"

key-files:
  created:
    - experiments/configs/paper_reference_values.yaml
    - experiments/tests/test_paper_reference_values.py
  modified: []

key-decisions:
  - "Table 3 rows are transcribed as printed, including the rows whose test accuracy exceeds the train accuracy; nothing is corrected, rounded or filled in"
  - "Table 3 entries also carry the printed Epochs column (100) and Table 4 entries carry the proposed model's 98.74 +- 0.19, both additive to the plan's field list"

requirements-completed: [EVV-03]

coverage:
  - id: D1
    description: "Paper Tables 4 and 5 and per-class AUC/AUPRC committed as labelled not-comparable data (page, modality, protocol note, comparable false)"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "experiments/tests/test_paper_reference_values.py#test_paper_reference_values_schema_pages_and_row_count"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_paper_reference_values.py#test_paper_reference_best_rows_match_context"
        status: pass
    human_judgment: false
  - id: D2
    description: "All 45 Table 3 rows transcribed (5 models x 9 settings) with config_note, best row per model equal to the CONTEXT reference values"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "experiments/tests/test_paper_reference_values.py#test_paper_reference_best_table3_row_per_model"
        status: pass
      - kind: other
        ref: "independent regex cross-check of all 45 yaml rows against the pdftotext -f 16 -l 16 -layout lines (optimizer, lr, batch, train, test): cross-check ok"
        status: pass
    human_judgment: false

duration: 28min
completed: 2026-10-21
status: complete
---

# Phase 16 Plan 09: Paper Reference Values Summary

**The paper's Tables 3-5 and per-class AUC/AUPRC are committed as `paper_reference_values.yaml`, transcribed with pdftotext from the local PDF, every entry labelled `comparable: false` with its page, modality and protocol note.**

## Performance

- **Duration:** 28 min (14 min of it the experiments suite)
- **Completed:** 2026-10-21 (18:36 UTC)
- **Tasks:** 2 (a tracer and one TDD task)
- **Files modified:** 2 (both new)

## Accomplishments

- `experiments/configs/paper_reference_values.yaml`: schema `paper-reference-values/1.0`, source `docs/s44163-026-01492-w.pdf`, `verified_with: "pdftotext -f 15 -l 19 -layout"`, `verified_at: 2026-10-21`. Sections `table3` (45), `table4` (4), `table5` (4), `per_class_auc` (4), `per_class_auprc` (4).
- Every entry carries `page` (Table 3 = 16, Table 4 = 17, Table 5 = 19, AUC = 17, AUPRC = 18), `modality: "2-D CT, 4 classes"`, the P3 `protocol_note` and `comparable: false`; Table 3 and Table 4 entries add the D-31 `config_note`. `grep -c "comparable: true"` prints 0.
- The best Table 3 row per model equals the CONTEXT reference values (AGDPF-Net 98.99 / 98.67, Swin 98.57 / 98.38, ConvNeXt-Tiny bs 32 98.17 / 97.82, ResNet50 + MobileNetV2 bs 32 95.80 / 95.43, ResNet50 lr 1e-5 95.38 / 95.02); Table 4, Table 5, AUC and AUPRC values equal the CONTEXT values.
- A second, independent check (a throwaway regex script, not committed) compared all 45 YAML rows with the `pdftotext -f 16 -l 16 -layout` lines (optimiser, lr, batch, train, test accuracy): all matched.

## Task Commits

1. **Task 1 (tracer): Tables 4 and 5, per-class AUC/AUPRC, schema and its test** - `5cdf6b8` (feat)
2. **Task 2 (TDD): all 45 Table 3 rows and the best-row checks**
   - RED: `0acad46` (test) - 6 of 7 tests failed with `KeyError: 'table3'`; the value-pin test for Table 4/5/AUC/AUPRC passed because Task 1 already held those values
   - GREEN: `b5ab906` (feat) - 7 passed

**Plan metadata:** the docs commit following this file.

Tracer gate: the Task 1 `<verify>` passed on commit and was re-run as part of the Task 2 cycles before any expansion; it stayed green.

## Files Created/Modified

- `experiments/configs/paper_reference_values.yaml` - the pinned, labelled paper values.
- `experiments/tests/test_paper_reference_values.py` - `test_paper_reference_values_schema_pages_and_row_count`, `test_paper_reference_best_rows_match_context` and a parametrised `test_paper_reference_best_table3_row_per_model` (5 cases).

## Transcription record (T-16-20)

- Command: `pdftotext -f 15 -l 19 -layout docs/s44163-026-01492-w.pdf -` (Table 3 alone with `-f 16 -l 16`). The PDF was found at `docs/s44163-026-01492-w.pdf` and read in full on those pages.
- Garbled lines: none. The `-layout` output for Table 3 was a clean one-row-per-line table with all 45 rows; Table 4 wraps each 95 % CI over two lines (`[0.10,` / `0.74]`), read as one interval; Tables 4 and 5 print p-values with a Unicode minus (`2.836e−05`), stored as `2.836e-05`. The per-class AUC and AUPRC values come from the running text on pp. 17 and 18 (Figs. 5 and 6 are images); the plan's pages are kept (AUC 17, AUPRC 18).
- Rows as printed that look odd and were NOT corrected (D-31, never "fill in"): ResNet50 + MobileNetV2 AdamW 1e-4 bs 16 (train 95.68, test 94.21), ResNet50 + MobileNetV2 AdamW 1e-3 bs 32 (train 94.10, test 94.73), ResNet50 SGD 1e-4 bs 32 (train 93.12, test 93.73); in these test is below or above train by an unusual margin, and the paper's SGD rows each use only one batch size per learning rate. They are recorded as printed.
- Table 5 prints "ConvNeXtV2" for the single CNN while Table 3/4 name "ConvNeXt-Tiny"; both are kept under their printed labels.

## Decisions Made

None beyond the two additive-field choices in the frontmatter; the plan was followed as specified.

## Deviations from Plan

None - plan executed exactly as written. (Two additive fields beyond the plan's list, `epochs` on Table 3 rows and the proposed model's mean and SD on Table 4 rows, are values printed in the tables; they change no required field.)

## Verification

- `cd experiments && ../src/backend/.venv/bin/python -m pytest tests/test_paper_reference_values.py -q`: 7 passed.
- Acceptance: `len(table3) == 45` assertion exits 0; `grep -c "comparable: true"` prints 0.
- Full experiments suite: `cd experiments && ../src/backend/.venv/bin/python -m pytest tests -q`: **695 passed** in 844 s (688 after 16-08 + 7 new), 0 failed, 0 skipped. Log: `16-09-exp-suite.txt` in the session scratchpad.
- The real held-out test is untouched: `data/eval_locks/` still does not exist; no command in this plan touched real data, a lock, a checkpoint or a test slide.

## Known Stubs

None. No placeholder, empty value or TODO in the new files.

## Threat Flags

None. The file holds public paper numbers; `yaml.safe_load` is the only loader used (T-16-22).

## Issues Encountered

None.

## Next Phase Readiness

16-22 (`heldout_report.py` section 8) and Phase 18 can load `experiments/configs/paper_reference_values.yaml` as the paper-values default; they must show each entry with its `comparable: false` label and the modality and protocol notes.

## Self-Check: PASSED

- FOUND: `experiments/configs/paper_reference_values.yaml`, `experiments/tests/test_paper_reference_values.py`
- FOUND commits: `5cdf6b8`, `0acad46`, `b5ab906` (`git log --grep="16-09"`)
- Task acceptance criteria and the plan-level verification re-run: pass.
