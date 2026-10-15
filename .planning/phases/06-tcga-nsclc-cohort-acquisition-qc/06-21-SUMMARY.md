---
phase: 06-tcga-nsclc-cohort-acquisition-qc
plan: 21
subsystem: data-acquisition
tags: [real-data, pilot, full-download, qc, replacement-loop, prune, openslide]

requires:
  - phase: 06-17
    provides: download.py fetch / status / prune CLI
  - phase: 06-18
    provides: real v1 draw (coh_992be6e06681e0e7), 150 patients, --mag-policy auto, pilot approval
  - phase: 06-19
    provides: qc_slides.py run / finalize and the D-48 replacement loop
  - phase: 06-20
    provides: runbook with the throughput section the pilot subsection extends
provides:
  - "Real cohort on disk: 150 of 150 selected slides downloaded and md5-verified (122,241,299,697 B), git-ignored under data/raw/tcga_nsclc/slides/"
  - "Runbook subsection 'Pilot measurement (REAL-VERIFIED, ...)' with measured per-file and aggregate MB/s and the ETA"
  - "Quarantine-clean slides tree: the 2 unselected Phase 4 spike slides moved to quarantine/ (moves only, nothing deleted)"
  - "Real automatic QC: slides_qc.csv with 150 rows (150 pass, 0 fail), blinded contact sheet (5 pages, 150 tiles), manual_review.csv template, confounders_v1.{json,md}"
  - "Replacement loop converged at zero iterations: no automatic failure, replacements_v1.csv header-only"
affects: [06-22, phase-7-real-data, phase-8]

actuals:
  tokens: 9000
  tasks: 3
  commits: 1

tech-stack:
  added: []
  patterns:
    - "Real-data plan: executor measures, the user runs the multi-day download, the executor re-reads the regenerated status file instead of trusting the reply"
    - "Report prune moves and QC failures as counts and roles, never as identifiers"

key-files:
  created: []
  modified:
    - docs/dataset-tcga-nsclc.md

key-decisions:
  - "Download accepted as complete only from the regenerated download_status.json (verified == selected == 150, partial == missing == failed == 0), not from the reply text"
  - "Replacement loop needed no iteration because QC raised no automatic failure; the committed YAML and SHA256SUMS.v1 are unchanged, so no data(06) commit was made"

requirements-completed: []

coverage:
  - id: D1
    description: "Pilot of two real slides verified against the manifest md5 with measured per-file and aggregate MB/s and ETA recorded in the runbook as REAL-VERIFIED"
    requirement: DATA-04
    verification:
      - kind: other
        ref: "download.py fetch --limit 2 --concurrency 2 (exit 0, 2 verified, 0 failed); grep 'Pilot measurement (REAL-VERIFIED' docs/dataset-tcga-nsclc.md"
        status: pass
    human_judgment: false
  - id: D2
    description: "All 150 selected slides downloaded and verified: status shows selected 150, verified 150, missing 0, partial 0, failed 0, bytes_remaining 0; every slides/<id>/.verified.json md5 equals the selection md5 (150 of 150)"
    requirement: DATA-04
    verification:
      - kind: other
        ref: "download.py status (exit 0) re-run by the executor; sidecar md5 vs selection_v1.csv md5sum check over 150 slides"
        status: pass
    human_judgment: false
  - id: D3
    description: "Unselected slide directories quarantined by prune --apply (2 moves, 0 deletions); slides/ then holds exactly the 150 selected slides"
    requirement: DATA-04
    verification:
      - kind: other
        ref: "download.py prune (dry run, 2 planned) then prune --apply (dry_run false, 2 moved, skipped empty); quarantine/ 2 entries, slides/ 150 entries"
        status: pass
    human_judgment: false
  - id: D4
    description: "OpenSlide QC over all 150 selected real slides: slides_qc.csv has 150 rows, 150 pass, 0 fail, 0 pending; qc_failures.csv is header-only; replacement loop converged without an iteration; build_selection.py verify exits 0 and sha256sum -c passes"
    requirement: DATA-05
    verification:
      - kind: other
        ref: "qc_slides.py run --contact-sheet --workers 4 (exit 0); build_selection.py verify (exit 0, files_checked 10, reproducible true, qc_failures false); sha256sum -c --quiet SHA256SUMS.v1 (exit 0)"
        status: pass
    human_judgment: false
  - id: D5
    description: "Blinded manual contact-sheet review of the real slides (DATA-05 R) and the final qc_final_v1.json"
    requirement: DATA-05
    verification: []
    human_judgment: true
    rationale: "The review is a human visual judgement on the 5 contact-sheet pages and belongs to 06-22; the automatic QC alone does not make DATA-05 complete."

duration: "8h 55m wall clock from plan start to this SUMMARY (dominated by the user's multi-hour full download); executor work about 25 min (pilot and docs about 15 min, Task 3 about 10 min)"
completed: 2026-10-15
status: complete
---

# Phase 6 Plan 21: Real pilot, full download, quarantine and automatic QC Summary

**The user-run full download completed (150 of 150 real slides, 122.2 GB, all md5-verified); after quarantining 2 unselected spike slides, OpenSlide QC passed all 150 slides with no automatic failure, so the reserve-replacement loop converged at zero iterations and the committed YAML and checksums stayed valid and unchanged.**

## Performance

- **Duration:** 8h 55m wall clock (the user's download dominates); executor work about 25 min
- **Started:** 2026-10-14T18:57:58Z
- **Completed:** 2026-10-15T03:55Z
- **Tasks:** 3 (1 auto, 1 checkpoint:human-action, 1 auto)
- **Files modified:** 1 tracked file (the runbook); real data and QC outputs are git-ignored

## User reply (verbatim)

**Task 2 (full cohort download)**

> download complete

Accepted only after the executor re-ran `download.py status` and read the regenerated `_logs/download_status.json`, per the plan's acceptance criterion (see Task 2 counts below). The reply alone was not the evidence.

## Task 1: pilot (commit `3ed5897`)

`download.py fetch --limit 2 --concurrency 2`: exit 0, 2 verified, 0 failed, no rerun needed. Measured by role (no identifiers):

| Item | Bytes | Time | Rate |
|---|---|---|---|
| Pilot slide 1 | 313,852,628 | 188.5 s | 1.665 MB/s |
| Pilot slide 2 | 492,001,142 | 284.9 s | 1.727 MB/s |
| 2-stream aggregate | | | 2.828 MB/s |

After the pilot: selected 150, verified 2, missing 148, bytes_remaining 121,435,445,927, eta_h 11.93. Compared with Phase 4's 0.512 MB/s (J2K) and 1.402 MB/s (JPEG), the single-stream rates are better, so throughput did scale with streams (RESEARCH A1 measured, not assumed). The runbook subsection "Pilot measurement (REAL-VERIFIED)" records this.

## Task 2: full download (user action, no commit)

Counts from the regenerated status file (executor re-ran `download.py status`, exit 0, at 2026-10-15T03:49Z; the orchestrator's earlier read matched):

| selected | verified | missing | partial | failed | bytes_remaining | bytes_verified | aggregate MB/s | mean MB/s | eta_h |
|---|---|---|---|---|---|---|---|---|---|
| 150 | 150 | 0 | 0 | 0 | 0 | 122,241,299,697 | 4.185 | 1.552 | 0.0 |

"download complete" is therefore ACCEPTED: verified == selected and partial == missing == failed == 0. The executor also checked every `slides/<gdc_file_id>/.verified.json` against `manifest/selection_v1.csv`: gdc_file_id and md5 match for 150 of 150 (0 bad). No download process was running. Real aggregate throughput over the full run was 4.185 MB/s at the user's chosen `--concurrency 3`, above the pilot's 2.828 MB/s at 2 streams.

## Task 3: quarantine, QC and the replacement loop

### Prune (D-40)

- `download.py prune` (dry run): exit 0, `dry_run` true, 2 planned moves, 0 skipped. Both planned moves are the unselected Phase 4 spike slides (role only; no identifiers here).
- `download.py prune --apply`: exit 0, `dry_run` false, 2 moved, 0 skipped. `quarantine/` now holds 2 entries (about 518 MB), `slides/` holds exactly 150. Moves only; nothing was deleted.

### QC (D-41..D-46)

`qc_slides.py run --contact-sheet --workers 4`: exit 0, qc_new 150, qc_reused 0, pending 0, 85.8 s wall (mean 1.0 s per slide, max 3.2 s), `qc_records.jsonl` 150 lines, `synthetic` false.

| Result | Count |
|---|---|
| qc_status pass | 150 |
| qc_status fail | 0 |
| failures by reason (X_QC_*) | none |
| failures by class (LUAD / LUSC) | 0 / 0 |
| open_ok / md5_verified true | 150 / 150 |
| class mix | 75 LUAD / 75 LUSC |
| mag_class | 142 x 40x, 8 x 20x |
| compression | 82 J2K, 68 JPEG (all vendor aperio) |
| estimated tissue patches (LUAD) | min 1,399 / median 10,277 / max 25,811 |
| estimated tissue patches (LUSC) | min 663 / median 10,558 / max 28,345 |

All 150 clear the recorded `--min-tissue-patches 50` threshold by a wide margin (smallest estimate 663).

Non-failing flags worth the reviewer's attention: 3 LUAD 40x slides carry `appmag_mpp_mismatch` true and `mirax_converted` true (the same 3 slides, listed in `confounders_v1.md`). The tool treats both as informational columns, not failure reasons; header_mpp_delta is 0.0 for all 150.

Contact sheet: 5 pages, 150 tiles, `contact_sheet_index.csv` written, `manual_review.csv` template created (not filled), `manual_review_missing.csv` has 0 rows, confounder tables written.

### Replacement loop (D-46..D-48)

| Iteration | New automatic failures | Draw | Fetch | Notes |
|---|---|---|---|---|
| 0 (initial QC) | 0 | not run | not run | `qc_failures.csv` header-only; stop condition met immediately |

- Iterations run: 0. Replacements: 0 (`manifest/replacements_v1.csv` has only its header row). X_BALANCE_DROP: 0 (no row in any manifest). The orchestrator's safety cap (a single replacement fetch above 15 slides or 15 GB) was never reached because no fetch was needed.
- The 06-18 warning that 25 (unit, class) reserve slots are empty did not matter: no slide needed replacing.

### Verify and checksums

- `build_selection.py verify`: exit 0, `files_checked` 10, `reproducible` true, `qc_failures` false, cohort_id `coh_992be6e06681e0e7`.
- `sha256sum -c --quiet SHA256SUMS.v1` in `experiments/datasets/tcga_nsclc`: exit 0.
- `git status`: the YAML and SHA256SUMS.v1 are unchanged (only the unrelated tooling lock `.planning/milestone.lock` shows modified, never staged). No replacement happened, so the planned commit "data(06): post-QC replacements - task config and checksums" was skipped; the identifier scan was not needed again because no file changed since the clean scan in 06-18. `git ls-files data/ | grep -v README` is empty.
- Final `download_status.json` after the loop: failed 0, verified 150, selected 150.

## Accomplishments

- Real GDC throughput for this cohort measured by a pilot, with an honest ETA, then the full 122.2 GB cohort downloaded and verified byte for byte against the frozen manifest md5.
- Slides tree made quarantine-clean without deleting anything.
- First real OpenSlide QC of the cohort: 150 of 150 pass, no automatic failure to replace, the cohort definition stayed frozen and reproducible (verify exit 0).

## Task Commits

1. **Task 1: pilot, measured throughput and ETA in the runbook** - `3ed5897` (docs)
2. **Task 2: [USER] full download** - no commit (user action; git-ignored data)
3. **Task 3: prune, QC, replacement loop, verify** - no commit (all outputs git-ignored; YAML and SHA256SUMS.v1 unchanged so the planned data(06) commit was skipped)

**Plan metadata:** the `docs(06-21)` commit that follows this file.

## Files Created/Modified

- `docs/dataset-tcga-nsclc.md` - "Pilot measurement (REAL-VERIFIED)" subsection in the throughput section
- Git-ignored, not committed: `data/raw/tcga_nsclc/slides/` (150 slides + sidecars), `quarantine/` (2 spike slides), `_logs/download_status.json`, `qc/{slides_qc.csv, qc_records.jsonl, qc_run_v1.json, qc_failures.csv, contact_sheet_p01-p05.png, contact_sheet_index.csv, manual_review.csv, manual_review_missing.csv, confounders_v1.json, confounders_v1.md}`

## Decisions Made

See `key-decisions`. No code change was needed.

## Deviations from Plan

None - plan executed exactly as written. The only variations: QC ran with `--workers 4` (a wired flag the plan does not forbid) and the data(06) commit was skipped because the plan allows for an unchanged YAML and checksums when no replacement occurs.

## Issues Encountered

- A directory listing used to inspect the sidecar layout printed one slide file name into the executor's tool output. Nothing from it was copied into this SUMMARY, the runbook or any committed file.

## Requirements

DATA-04 and DATA-05 are NOT marked complete here. `requirements.ready-ids` returned 0 of 2 ready: sibling plan 06-22 declares the same IDs and has no SUMMARY yet (shared-ID gate, #2388), and DATA-05 additionally needs the blinded manual review (06-22).

- DATA-04: I, S, R reached on the real data for the download, verification and prune (150 of 150 verified, failed 0). Completion is recorded after 06-22 passes the gate.
- DATA-05: I, S; automatic QC at R (150 pass, 0 fail). Manual contact-sheet review and `qc_final_v1.json` complete are pending in 06-22.

## Known Stubs

None.

## Threat Flags

None. T-06-57 held (md5 vs frozen manifest, sidecars 150 of 150, verify and sha256sum -c pass after QC). T-06-58 held (no disk exhaustion; the disk guard and resumable fetch were not triggered). T-06-59 held (role labels and counts only; nothing identifier-bearing committed beyond the runbook pilot subsection, which is count/role based). No new network access in Task 3.

## User Setup Required

None - no external service configuration required. One operational follow-up: restart the backend so the slide registry lists the current slides (it caches the data/raw listing).

## Next Phase Readiness

- 06-22 can start the manual review: fill `data/raw/tcga_nsclc/qc/manual_review.csv` from the 5 contact-sheet pages (150 tiles), then `qc_slides.py finalize` must read `complete`, then the final `build_selection.py verify`.
- Do not redraw: downloads are done and the cohort is frozen at `coh_992be6e06681e0e7`.
- Note for the reviewer: 3 LUAD 40x slides carry the `appmag_mpp_mismatch` / `mirax_converted` informational flags.

---
*Phase: 06-tcga-nsclc-cohort-acquisition-qc*
*Completed: 2026-10-15*

## Self-Check: PASSED

- FOUND: `docs/dataset-tcga-nsclc.md` (contains "Pilot measurement (REAL-VERIFIED"), `data/raw/tcga_nsclc/qc/slides_qc.csv` (150 data rows), `contact_sheet_index.csv`
- FOUND commit: `3ed5897`
- Acceptance criteria re-run: download_status failed 0 / verified 150 / selected 150; verify exit 0; sha256sum -c exit 0; `git ls-files data/` README-only; SUMMARY free of barcodes, UUIDs and slide file names.
