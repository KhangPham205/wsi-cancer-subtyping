# 261216-CCN SUMMARY: 20E UI polish — readable model names, collaboration UX

status: complete

All U1–U7 implemented on branch `phase20e-ui-polish` in 7 atomic commits.
Frontend verified by `tsc` + full `vitest` (619 passed); backend by the
touched suites (64 passed) plus `test_docs_consistency.py` (only the known
pre-existing `test_adr_references_resolve` failure, confirmed on the clean
tree) and the import-guard test; `vite build` succeeds so the running
preview serves the new `dist`. Nothing was restarted; `data/` and
`experiments/runs` were only read.

## Commits

- `24d0c28` feat(20E-01): readable model display fields on ModelInfo
- `c2424c4` feat(20E-01): tag development-cohort slides in SlideSummary
- `45d4154` feat(20E-01): catalogue keys, api types and model label helper
- `baa433f` feat(20E-01): AnalysisPanel polish (U1 labels, U2 details, U4 jobs, U7 results)
- `1c4ff81` feat(20E-01): screening model line, calibration details, cohort tag
- `d9f58b9` feat(20E-01): workflow stepper above the right panel (U3)
- `ecfe9efb` fix(20E-01): chrome test follows the new app subtitle (U5)

## Per-suite results

- `src/frontend`: `tsc --noEmit` clean; `vitest run` 46 files / 619 tests passed
  (was 602: +17 new/updated).
- `src/backend`: `test_analysis_api.py` + `test_api_slides.py` 64 passed.
- `test_docs_consistency.py` + `test_import_guard.py`: 27 passed, 1 failed —
  `test_adr_references_resolve`, pre-existing (fails identically with my changes
  stashed).
- `vite build`: ok (chunk-size warning pre-existing).
- Not run: Playwright (forbidden — same ports as the live demo), experiments
  suite (no experiment code touched).

## Deviations from plan

- U1 encoder shorts are the encoder-spec display names cut at `" ("`, so V4
  reads "ConvNeXt V2-Tiny + Swin-T" (example said "ConvNeXtV2-T"; examples were
  non-normative). M1's "M1" comes from data — card protocol / checkpoint
  `training.refit.epochs_source.variant` — not a hard-coded table; a model
  with no derivable variant falls back to its `model_id` (test-covered).
- U5 needed no fallback: manifest-membership tagging worked, tagging only the
  `tcga_nsclc/slides/` slides listed in `selection_v1.csv`; no identifiers
  leak (test asserts the payload carries no GDC id, file name or barcode).
- Removed `analysis.other_results.empty` (section renders only when non-empty)
  and `analysis.job.failed` (replaced by per-code keys + raw details);
  `analysis.model.option` now interpolates `{label}` instead of `{id}`.
- Mid-work backend runs tripped the R-40 session guard because the live demo
  writes `data/jobs/jobs.sqlite3` on its own (verified with the tree idle);
  unrelated to these changes — final runs passed with no guard error.

## Left undone

- Nothing from the brief. Note for the user: the backend changes
  (display fields, cohort tag) need a backend restart to go live — the demo
  on :8000 is still serving the previous build by design.
