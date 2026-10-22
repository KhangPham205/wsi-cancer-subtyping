---
phase: 06-tcga-nsclc-cohort-acquisition-qc
plan: 18
subsystem: data-acquisition
tags: [real-data, header-probe, magnification-policy, q-a, q-b, real-draw, verify]

requires:
  - phase: 06-14
    provides: probe_headers.py run / finalize (Range-read header probe)
  - phase: 06-16
    provides: real DR46 freeze, 792-row frame, annotation/alias sign-off, network approval
  - phase: 06-13
    provides: build_selection.py draw / verify CLI
provides:
  - "data/raw/tcga_nsclc/qc/{headers.jsonl, headers_v1.jsonl, header_summary_v1.json}: header record for 792/792 frame slides (git-ignored)"
  - "Real v1 cohort draw (coh_992be6e06681e0e7): 75 LUAD + 75 LUSC, 75 pairs, 28 sites, test 15 + 15 on 5 whole institutions (git-ignored manifests and label CSV)"
  - "experiments/configs/tcga_nsclc_luad_lusc.yaml and experiments/datasets/tcga_nsclc/SHA256SUMS.v1 committed, identifier-free"
affects: [06-19, 06-20, 06-21, 06-22, phase-7-real-data]

actuals:
  tokens: 19000
  tasks: 3
  commits: 1

tech-stack:
  added: []
  patterns:
    - "Real-data decision plan: measure and simulate both policies, user decides at a blocking-human checkpoint, then draw with exactly the recorded flags"
    - "Only the generated YAML and SHA256SUMS.v1 cross into git; manifests, label CSV and header records stay under git-ignored data/raw"

key-files:
  created:
    - experiments/configs/tcga_nsclc_luad_lusc.yaml
    - experiments/datasets/tcga_nsclc/SHA256SUMS.v1
  modified: []

key-decisions:
  - "Q-A: 150 patients (75 + 75, per_site_cap 3, test 15 + 15)"
  - "Q-B: --mag-policy auto, which resolved to balance (balance_feasible true, fallback_reason null)"
  - "Q-G: no - only the YAML and SHA256SUMS.v1 are committed (D-57, R-27)"
  - "Pilot download (2 slides, about 1.5 GB, 06-21) approved"

patterns-established:
  - "Dry-run both policies at every offered cohort size before the user chooses"

requirements-completed: []

duration: "44 min wall clock for this continuation plus Task 1 (about 12 min of it was the header probe); Task 2 user wait excluded from executor work"
completed: 2026-10-14
status: complete

coverage:
  - id: D1
    description: "Header probe covers 100% of the frame: 792 probed, 792 ok, 0 error; headers_v1.jsonl has 792 lines and header_summary_v1.json holds the mag_class, scanner and compression by class tables"
    requirement: DATA-03
    verification:
      - kind: other
        ref: "wc -l headers_v1.jsonl == frame_v1.csv rows (792); probe_headers.py finalize exit 0"
        status: pass
    human_judgment: false
  - id: D2
    description: "Real cohort drawn with --cohort-size 150 --mag-policy auto (applied balance); build_selection.py verify exits 0 (10 files checked, reproducible true)"
    requirement: DATA-02
    verification:
      - kind: other
        ref: "build_selection.py draw --cohort-size 150 --mag-policy auto (exit 0); build_selection.py verify (exit 0)"
        status: pass
    human_judgment: false
  - id: D3
    description: "summary_v1.json shows LUAD == LUSC in every partition, fold and site, a whole-institution test set of 15 + 15, and 75 per class"
    requirement: DATA-02
    verification:
      - kind: other
        ref: "summary_v1.json per_partition / per_fold / per_site check (28 of 28 sites balanced); acceptance one-liner prints 75 3 auto auto"
        status: pass
    human_judgment: false
  - id: D4
    description: "Committed YAML and SHA256SUMS.v1 pass sha256sum -c, carry no barcode, UUID or slide file-name token, and git ls-files data/ lists only README files"
    requirement: DATA-02
    verification:
      - kind: other
        ref: "sha256sum -c --quiet SHA256SUMS.v1 (exit 0); privacy.TCGA_BARCODE / GDC_UUID / slide-file-name scan clean; git ls-files data/ | grep -v README empty"
        status: pass
      - kind: unit
        ref: "cd experiments && ../src/backend/.venv/bin/python -m pytest tests -> 308 passed"
        status: pass
    human_judgment: false
  - id: D5
    description: "Cohort size, magnification policy, manifest commit and pilot decisions taken by the user before any draw"
    requirement: DATA-02
    verification: []
    human_judgment: true
    rationale: "The cohort definition is the user's research decision (D-19, D-30); the user replied 'default' at the blocking-human checkpoint"
---

# Phase 6 Plan 18: Header probe, Q-A/Q-B decision and real v1 draw Summary

**All 792 frame slides header-probed (792 ok, 0 error), the user chose 150 patients with `--mag-policy auto`, and the real draw (resolved to balance) produced a verified 75 + 75 cohort across 28 sites with a 15 + 15 whole-institution test set; only the YAML and SHA256SUMS.v1 were committed, identifier-free.**

## Performance

- **Duration:** 44 min wall clock from plan start to the last test run (executor work only; the Task 2 user wait is not a clean figure and is excluded here). The header probe took about 12 min.
- **Started:** 2026-10-14T17:41:41Z
- **Completed:** 2026-10-14T18:26Z
- **Tasks:** 3 (2 auto, 1 checkpoint:decision blocking-human)
- **Files modified:** 2 tracked files created; git-ignored data written under `data/raw/tcga_nsclc/`

## User reply (verbatim)

**Task 2 (Q-A, Q-B, Q-G, pilot approval)**

> default

Option `default`: 150 patients (75 + 75, cap 3 per site per class, test 15 + 15), `--mag-policy auto` (resolves to balance), Q-G no (commit only the YAML and SHA256SUMS.v1), pilot download approved (runs in 06-21).

Flags Task 3 used, exactly: `build_selection.py draw --cohort-size 150 --mag-policy auto` (defaults for everything else: `--min-tissue-patches 50`, `WSI_DATA_DIR` unset so `<repo>/data/raw`, canonical YAML and SHA256SUMS.v1 paths).

Network consent for the probe came from the 06-16 Task 1 reply "Approve, accept current (Recommended)".

## Task 1: header probe (no commit; all outputs git-ignored)

- 792 probed, 792 ok, 0 error, 0 unprobed; no retry pass needed; concurrency 4; about 12 min; `finalize` exit 0. `headers_v1.jsonl` has 792 lines and `manifest/` held only `frame_v1.csv` before the decision.
- Frame magnification class by diagnosis:

| mag_class | LUAD | LUSC |
|---|---|---|
| 40x | 397 | 329 |
| 20x | 19 | 38 |
| unknown (no MPP) | 9 | 0 |

The 9 unknown-MPP slides were excluded at the header stage as `X_QC_NO_MPP`. Compression: J2K 293 LUAD / 232 LUSC, JPEG 132 / 135. The scanner by class table is in `header_summary_v1.json` (for example scanner SS1309 is LUSC-only, 0 / 13; SS1546 is 3 / 35).

- Dry-run simulations presented to the user:

| Cohort | Policy | Pairs | pairs_20x | Sites | Notes |
|---|---|---|---|---|---|
| 150 | balance | 75 | 4 | 28 | auto resolves here |
| 150 | 40x_only | 75 | 0 | 26 | loses both OICR sites |
| 100 | balance | 50 | 3 | 28 | auto resolves here |
| 100 | 40x_only | 50 | 0 | 26 | |

Test was reachable under both policies at both sizes; `balance_feasible` true and `fallback_reason` null for `auto`. The real draw reproduced the simulated shape (RESEARCH A7: 75 pairs, 4 pairs_20x, 28 sites).

## Task 3: real draw, verify, commit

- `draw --cohort-size 150 --mag-policy auto`: exit 0, 10 files written. `verify`: exit 0, `files_checked` 10, `reproducible` true, `qc_failures` false.
- Acceptance one-liner on `summary_v1.json` prints `75 3 auto auto` (target_per_class, per_site_cap, requested_policy, magnification_policy.requested) and matches the recorded reply.
- `sha256sum -c --quiet SHA256SUMS.v1`: exit 0. Identifier scan (`privacy.TCGA_BARCODE`, `privacy.GDC_UUID`, slide file-name regex) over both committed files: clean. `git ls-files data/ | grep -v README`: empty.
- Commit `dd3c4b9` lists exactly the YAML and SHA256SUMS.v1.

### Recorded cohort facts

| Item | Value |
|---|---|
| cohort_id | `coh_992be6e06681e0e7` |
| data release | 46.0 |
| Eligible after header stage | 416 LUAD / 367 LUSC |
| Selected | 75 LUAD / 75 LUSC (75 pairs) |
| Reserve | 44 LUAD / 43 LUSC |
| magnification_policy | requested `auto`, applied `balance`, balance_feasible true, fallback_reason null, pairs_20x 4 |
| frame_mag_by_class | 40x 397 / 329, 20x 19 / 38 |
| headers_sha256 | `c0e55265233cc07f989d17fc2c25d2858a1ce2661a3e392241cf8b10202f22a1` |
| Partitions (LUAD / LUSC) | train 48 / 48, val 12 / 12, test 15 / 15 (dev 60 / 60) |
| Folds 0-4 | each 12 / 12 (24 patients); sites per fold 4, 4, 5, 5, 5 |
| Sites | 28 selected: 23 dev, 5 test |
| Test institutions | Asterand, Fox Chase Cancer Center, Johns Hopkins, Ontario Institute for Cancer Research, Thoraxklinik at University Hospital Heidelberg |
| Bytes selected | 122,241,299,697 (about 122.2 GB; the plan's 127 GB was an estimate) |
| Per-site balance | LUAD == LUSC == pairs at 28 of 28 sites |
| Exclusions | frame X_SITE_SINGLE_CLASS 114; header X_QC_NO_MPP 9; metadata X_ANNOT 59, X_EXTRA_SLIDE 81, X_METASTASIS_MIMIC 6, X_SAMPLE_TYPE 1 |

Per-site pair counts are 1 to 4. International Genomics Consortium has 4 by design: `per_site_cap` 3 bounds the initial allocation (D-22 step 4) and the step-5 top-up adds one pair per site with spare capacity until the target is met (D-22 expects "IGC 4+4"). The OICR 20x slides sit at the two OICR / Ottawa sites (3 and 1), which stay separate per the 06-16 sign-off.

## Accomplishments

- DATA-03 header probe complete for 100% of the frame, summary tables recorded.
- First real DATA-02 draw, verified byte for byte (exit 0) with magnification policy recorded in `summary_v1.json`.
- Public description of the cohort (YAML + checksums) committed without identifiers; the 308-test experiments suite and the src/ai suite stay green with it present.

## Task Commits

1. **Task 1: Header probe, finalize, dry-run both policies** - no commit (all outputs git-ignored)
2. **Task 2: [USER] Q-A / Q-B / Q-G / pilot decision** - no commit (decision recorded above)
3. **Task 3: Real draw, verify, commit YAML and checksums** - `dd3c4b9` (data)

**Plan metadata:** the `docs(06-18)` commit that follows this file.

## Files Created/Modified

- `experiments/configs/tcga_nsclc_luad_lusc.yaml` - generated real task config (`dataset_manifest` points at the git-ignored label CSV by relative path)
- `experiments/datasets/tcga_nsclc/SHA256SUMS.v1` - checksums of the real cohort artifacts (16 entries)
- Git-ignored, not committed: `data/raw/tcga_nsclc/qc/{headers.jsonl, headers_v1.jsonl, header_summary_v1.json}`, `data/raw/tcga_nsclc/manifest/{selection_v1.csv, reserve_v1.csv, exclusions_v1.csv, replacements_v1.csv, summary_v1.json, selection_v1.sha256}`, `data/raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv`

## Decisions Made

See `key-decisions`. No code change was needed.

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

- `draw` emitted one warning: "25 (unit, class) reserve slots are empty: fewer spare patients than requested". Reserve is 44 LUAD / 43 LUSC in total, so some site x magnification units have no spare patient. This is informational and does not affect verify, but the 06-19 replacement loop and 06-22 should expect that some failed slides cannot be replaced within the same unit.
- The plan estimated about 127 GB; the real selection is about 122.2 GB.

## Requirements

DATA-02 and DATA-03 are NOT marked complete here. `requirements.ready-ids` returned 0 of 2 ready: sibling plans 06-20, 06-21 and 06-22 declare the same IDs and have no SUMMARY yet (shared-ID gate, #2388). DATA-02 reaches R only after the post-replacement verify in 06-22 (plan success criteria).

## Known Stubs

None.

## Threat Flags

None. T-06-50 held (two files committed, identifier scan clean, `git ls-files data/` shows READMEs only); T-06-51 held (blocking-human decision before the draw, verify exit 0 before commit). No new network access beyond the Task 1 probe the user approved in 06-16.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- The real cohort is defined and reproducible; the pilot download (user-approved) and the full download run in 06-21, QC and replacement in 06-19 / 06-22.
- Do not redraw once downloads start: redrawing means re-downloading different slides and, after Phase 7 pins the dataset sha256, redoing its split.

## Self-Check: PASSED

- FOUND: `experiments/configs/tcga_nsclc_luad_lusc.yaml`, `experiments/datasets/tcga_nsclc/SHA256SUMS.v1`, `data/raw/tcga_nsclc/qc/headers_v1.jsonl`, `data/raw/tcga_nsclc/manifest/summary_v1.json`
- FOUND commit: `dd3c4b9`
- Acceptance criteria re-run: verify exit 0, sha256sum -c exit 0, identifier scan clean, `git ls-files data/` README-only, `git log` commit lists exactly the two files.

---
*Phase: 06-tcga-nsclc-cohort-acquisition-qc*
*Completed: 2026-10-14*
