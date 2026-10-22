---
phase: 06-tcga-nsclc-cohort-acquisition-qc
plan: 16
subsystem: data-acquisition
tags: [real-data, gdc-freeze, frame, annotation-reconciliation, institution-aliases, sign-off, dr46]

requires:
  - phase: 06-13
    provides: build_selection.py freeze / frame CLI chain, exit codes, one JSON stdout object
  - phase: 06-07
    provides: ANNOTATION_EXCLUDE / ANNOTATION_KEEP / classify_annotation with the 17 pre-seeded DR46 categories
  - phase: 06-06
    provides: INSTITUTION_ALIASES, KEEP_DISTINCT, canonical_key
provides:
  - "data/raw/tcga_nsclc/metadata/* and freeze_v1.json: the real DR46 metadata freeze with a sha256 per file (git-ignored)"
  - "data/raw/tcga_nsclc/manifest/frame_v1.csv: the real frame, 792 rows (425 LUAD / 367 LUSC) (git-ignored)"
  - "docs/dataset-tcga-nsclc.md: first two runbook sections (expected vs actual counts; annotation and institution reconciliation) with the single User sign-off line"
  - "User sign-off on the D-11 eligibility rules and D-14 institution decisions, recorded before any draw (06-18 Task 2 checks the line)"
affects: [06-18, 06-20, 06-21, 06-22, phase-7-real-data]

actuals:
  tokens: 3002
  tasks: 3
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Reconciliation doc carries counts, category names and institution names only; the verify command scans it with privacy.TCGA_BARCODE / GDC_UUID and a .svs token regex (D-57)"
    - "Sign-off recorded as exactly one line starting 'User sign-off:' with option id and date, no identifier"

key-files:
  created:
    - docs/dataset-tcga-nsclc.md
  modified: []

key-decisions:
  - "Freeze accepted at GDC Data Release 46.0 (API tag 8.5.0, released 2026-08-10, dbGaP phs000178): no release drift, --accept-release not needed, nothing for the ADR to record about drift"
  - "All 17 DR46 annotation categories stand as pre-seeded: 10 exclude, 7 keep; no category added, no code change"
  - "Institution decisions stand: Fox Chase alias kept (mandatory); OICR trailing-acronym rule kept; St Joseph's punctuation rule kept; KEEP_DISTINCT Mayo Clinic - Rochester vs Washington University - Mayo Clinic kept"
  - "OICR/Ottawa stays a SEPARATE site (user chose approve, not approve-merge-ottawa): 39 institutions / 28 dual-class, 792 frame rows (an in-memory merge would give 38 / 27 and the same 792 rows)"

patterns-established:
  - "Real-data checkpoint plans: user approves network use first, executor freezes and reconciles, user signs off the eligibility rules in a blocking-human decision before any draw"

requirements-completed: [DATA-01]

duration: 5h 22m wall clock (includes the two user checkpoint waits; about 35 min of executor work)
completed: 2026-10-14
status: complete

coverage:
  - id: D1
    description: "Real GDC metadata frozen at DR46 with a sha256 per file; load_frozen_metadata re-verifies and succeeds"
    requirement: DATA-01
    verification:
      - kind: other
        ref: "load_frozen_metadata(raw_data_dir()/'tcga_nsclc') prints: 46.0 1053 956 626"
        status: pass
    human_judgment: false
  - id: D2
    description: "Real frame built offline: frame exits 0, no E_UNKNOWN_ANNOTATION_CATEGORY, 792 rows (425/367), 39 institutions / 28 dual-class, rerun after sign-off identical"
    requirement: DATA-01
    verification:
      - kind: other
        ref: "build_selection.py frame (exit 0; rows 792; exclusions 261; frame_v1.csv 792 data rows)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Runbook first sections are identifier-free and complete (expected vs actual table, reconciliation tables, one User sign-off line)"
    requirement: DATA-01
    verification:
      - kind: other
        ref: "doc scan with privacy.TCGA_BARCODE / GDC_UUID / .svs regex passes; grep -c '^User sign-off:' = 1"
        status: pass
    human_judgment: false
  - id: D4
    description: "Governance sign-off on the annotation classification and institution merges before any draw"
    requirement: DATA-01
    verification: []
    human_judgment: true
    rationale: "Eligibility rules are a data-governance decision the user owns (D-11); the user replied 'approve' at the blocking-human checkpoint"
  - id: D5
    description: "src/ai suite stays green after the reconciliation (no code or test change was needed)"
    verification:
      - kind: unit
        ref: "cd src/ai && ../backend/.venv/bin/python -m pytest  -> 1165 passed, 1 skipped"
        status: pass
    human_judgment: false
---

# Phase 6 Plan 16: Real GDC freeze, frame and eligibility sign-off Summary

**Real DR46 metadata frozen (1,053 files / 956 cases / 626 annotations, sha256-checked), a 792-patient frame built offline (425 LUAD / 367 LUSC across 28 dual-class sites), every count equal to the RESEARCH expectation, and the user's sign-off on the 10-exclude / 7-keep annotation rules and the institution merges recorded before any draw.**

## Performance

- **Duration:** 5h 22m wall clock, dominated by the two user checkpoint waits (executor work about 35 min)
- **Started:** 2026-10-14T11:40:29Z
- **Completed:** 2026-10-14T17:03Z
- **Tasks:** 3 (1 checkpoint:human-action, 1 auto, 1 checkpoint:decision blocking-human)
- **Files modified:** 1 tracked file created (`docs/dataset-tcga-nsclc.md`); git-ignored data written under `data/raw/tcga_nsclc/`

## User replies (verbatim)

**Task 1 (approve the live GDC freeze and the release policy)**

> Approve, accept current (Recommended)

This was the option "Run freeze now (~3 MB) and the 06-18 probe. If GDC is past DR46, accept the current release (--accept-release) and record the drift in the ADR." GDC still served Data Release 46.0, so `--accept-release` was not needed and there is no drift to record. The reply also approves the 06-18 header probe.

**Task 3 (sign off the annotation classification and institution merges)**

> approve

Option `approve`: categories and merges stand as written, OICR/Ottawa stays a separate site. No alias or classification changed; counts stay 39 institutions / 28 dual-class and 792 frame rows. The doc's reconciliation section carries `User sign-off: approve, 2026-10-14`.

## Frozen release

| Item | Value |
|---|---|
| GDC data release | 46.0 (DR46), no drift |
| API tag / release date | 8.5.0 / 2026-08-10 |
| dbGaP accession | phs000178 |
| Retrieved at | 2026-10-14T11:41:06Z |
| Frozen metadata | 1,053 files, 956 cases, 626 annotations, 2 projects, 1,053 manifest rows |
| `load_frozen_metadata` | prints `46.0 1053 956 626` |

## Expected vs actual

| Quantity | RESEARCH expectation | Actual |
|---|---|---|
| Pool | 1,053 files / 956 patients | 1,053 files / 956 patients |
| `X_SAMPLE_TYPE` | 1 file | 1 file |
| `X_METASTASIS_MIMIC` | 6 files (3 patients) | 6 files (3 patients) |
| `X_ANNOT` | 47 patients | 47 patients (59 files) |
| `X_EXTRA_SLIDE` | 81 files | 81 files (27 patients) |
| Eligible before site filter | 906 (453 / 453) | 906 (453 / 453) |
| Institutions | 39 total, 28 dual-class | 39 total, 28 dual-class |
| `X_SITE_SINGLE_CLASS` | not listed in RESEARCH | 114 patients at 11 single-class institutions |
| Frame rows | 792 (425 LUAD / 367 LUSC) | 792 (425 LUAD / 367 LUSC) |

All equal. The one quantity RESEARCH did not list (`X_SITE_SINGLE_CLASS`, 114 patients) is the difference 906 - 792 and is explained in the doc: those sites have eligible patients of only one class and cannot sit on both sides of a site-disjoint split (D-13). Exclusion accounting: 1,053 files - 261 excluded files = 792 frame rows.

## Annotation and institution decisions (signed off)

- **Annotations (D-11):** all 17 DR46 categories were already classified by the 06-07 pre-seeded sets, so frame ran without `E_UNKNOWN_ANNOTATION_CATEGORY`. 10 categories exclude (47 patients, 59 files excluded in total), 7 keep (flag only). The exact category table is in the doc's "Annotation categories" section.
- **Institutions (D-14):** 42 raw names resolve to 40 keys by the rules and to 39 sites after the mandatory Fox Chase alias. Kept: Fox Chase alias, OICR trailing-acronym rule, St Joseph's punctuation rule, `KEEP_DISTINCT` for Mayo Clinic - Rochester vs Washington University - Mayo Clinic.
- **OICR/Ottawa:** kept as a separate site by the user's `approve`. A merge would give 38 / 27 and an unchanged 792-row frame, so the choice does not move any patient.

## Accomplishments

- Real DR46 freeze with tamper-checkable sha256 per metadata file and a recorded release, tag and date.
- Real frame (`frame_v1.csv`, 792 rows) built offline; rerun after the sign-off is identical (exit 0, rows 792, exclusions 261, 39 / 28).
- `docs/dataset-tcga-nsclc.md` first two sections written with counts and names only; privacy scan clean (0 barcode, 0 UUID, 0 `.svs` tokens).
- User sign-off recorded before any draw, unblocking 06-18.

## Task Commits

1. **Task 1: [USER] Approve the live GDC freeze and release policy** - no commit (approval only)
2. **Task 2: Freeze, build the real frame, reconcile, write the runbook sections** - `a0a21c7` (docs)
3. **Task 3: [USER] Sign-off** - `86b860e` (docs: one `User sign-off:` line replaces the pending text)

**Plan metadata:** recorded in the final `docs(06-16)` commit below.

## Files Created/Modified

- `docs/dataset-tcga-nsclc.md` - runbook first sections (frozen release and expected vs actual counts; annotation and institution reconciliation; sign-off)
- Git-ignored, not committed: `data/raw/tcga_nsclc/metadata/{gdc_status.json, gdc_projects_dr46.json, gdc_files_dr46.json, gdc_cases_dr46.json, gdc_annotations_dr46.json, gdc_manifest_dr46.tsv, freeze_v1.json}` and `data/raw/tcga_nsclc/manifest/frame_v1.csv`

## Decisions Made

See `key-decisions` above. No code, alias or annotation-set change; hence no new test (the plan requires tests only for a change).

## Deviations from Plan

None - plan executed exactly as written. Every frozen annotation category was already classified and every alias already matched, so the conditional code-change branches of Task 2 and Task 3 (`approve-merge-ottawa`, `revise`) did not run.

## Issues Encountered

None. The single GDC freeze request set succeeded first time (about 3 MB); no network access happened in this continuation (frame is offline).

## Verification

- `build_selection.py frame` after sign-off: exit 0, `rows` 792, `exclusions` 261, `institutions` 39 listed / 28 dual-class, `frame_v1.csv` 792 data rows.
- `cd src/ai && ../backend/.venv/bin/python -m pytest`: **1165 passed, 1 skipped** (the skip is `tests/test_filelock.py:133`, Linux /proc).
- Doc scan (`privacy.TCGA_BARCODE`, `privacy.GDC_UUID`, `.svs` regex): pass. `grep -c '^User sign-off:'` = 1; "Annotation and institution reconciliation" and "expected vs actual" headings present once each.

## Known Stubs

None.

## Threat Flags

None. No new network endpoint, auth path or trust boundary beyond the planned GDC freeze (T-06-44, T-06-45 and T-06-46 mitigations held: unknown categories fail closed, doc scan clean, release recorded in `freeze_v1.json`).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 06-18 (probe, draw) is unblocked on the DATA-01 side: freeze and frame exist, the sign-off line is in the doc, and the user already approved the header probe. WSI_DATA_DIR must stay unset (default `<repo>/data/raw`) or point to that absolute path.
- Real-data plans 06-18, 06-21 and 06-22 must run in the main checkout (`data/raw` is git-ignored).

## Self-Check: PASSED

- FOUND: `docs/dataset-tcga-nsclc.md`, `data/raw/tcga_nsclc/metadata/freeze_v1.json`, `data/raw/tcga_nsclc/manifest/frame_v1.csv`
- FOUND commits: `a0a21c7`, `86b860e`

---
*Phase: 06-tcga-nsclc-cohort-acquisition-qc*
*Completed: 2026-10-14*
