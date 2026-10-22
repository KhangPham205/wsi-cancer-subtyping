---
phase: 06-tcga-nsclc-cohort-acquisition-qc
plan: 17
subsystem: data-acquisition
tags: [cli, download, fetch, status, prune, quarantine, registry-discovery, gdc]

requires:
  - phase: 06-02
    provides: run_downloads engine, DownloadLog, sidecars, disk guard, FAILURES_COLUMNS
  - phase: 06-04
    provides: FakeGdc /data server with faults, make_cohort(PRESET_DR46_LIKE)
  - phase: 06-13
    provides: build_selection.py chain and CLI conventions (cli_guard, absolute paths, one JSON stdout object)
provides:
  - "experiments/datasets/tcga_nsclc/download.py: fetch | status | prune CLI (DATA-04)"
  - "wsi_ai.datasets.download: tasks_from_selection, download_status, PrunePlan/PruneMove/PruneSkip, plan_prune, apply_prune"
  - "_logs/download_status.json {selected, verified, partial, missing, failed, bytes_verified, bytes_remaining, mean_mb_s, aggregate_mb_s, eta_h}"
  - "run_start event written once per fetch run (status uses it to find the latest run)"
  - "backend discovery tests proving the real SlideRegistry never lists .part / .quarantined / sidecars / CSV / PNG / JSON(L)"
affects: [06-18, 06-21, 06-22, phase-7-real-data]

actuals:
  tokens: 16962
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Move-only quarantine: plan (pure) then apply (validate all moves, then move); no deletion API in the module path"
    - "Fetch exit code from outcomes: 3 if any E_METADATA_DRIFT/E_UNSAFE_PATH, else 1 if any failed, else 0; one {error, message} JSON on stderr"
    - "CLI usage errors (argparse) are one JSON object on stderr with exit 2 (subclassed parser)"

key-files:
  created:
    - experiments/datasets/tcga_nsclc/download.py
    - experiments/tests/test_tcga_nsclc_download_cli.py
    - src/backend/tests/test_cohort_file_discovery.py
  modified:
    - src/ai/wsi_ai/datasets/download.py
    - src/ai/tests/test_datasets_download.py

key-decisions:
  - "download_status finds the latest run by a CLI-written run_start event (new additive event in EVENTS); the latest run is the last one that verified something; a log without run_start is one run"
  - "fetch --dry-run uses a null log: it writes nothing at all (no _logs dir, no dry_run events), as the must_haves say"
  - "prune planned moves and skips are reported as ids and counts by reason; skipped names are never printed (they can be arbitrary)"
  - "quarantine.json is a new file per move, so the file count under data_dir rises by exactly the number of moves; no existing file is lost"

patterns-established:
  - "Tests build a 150-slide synthetic selection once per module (build_selection.py chain on PRESET_DR46_LIKE) and copy it per test"

requirements-completed: [DATA-04]

duration: 25min
completed: 2026-10-14
status: complete

coverage:
  - id: D1
    description: "fetch drives run_downloads from selection_v1.csv with release-stamped sidecars; interrupt, resume and an all-verified third run with no /data request"
    requirement: DATA-04
    verification:
      - kind: integration
        ref: "experiments/tests/test_tcga_nsclc_download_cli.py#test_fetch_interrupt_resume_idempotent"
        status: pass
    human_judgment: false
  - id: D2
    description: "fetch flags: --dry-run writes nothing, --limit, --only, --reverify, --concurrency 1-4"
    requirement: DATA-04
    verification:
      - kind: integration
        ref: "experiments/tests/test_tcga_nsclc_download_cli.py#test_fetch_dry_run_and_limit"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_tcga_nsclc_download_cli.py#test_reverify_flag_rehashes_verified_slides"
        status: pass
    human_judgment: false
  - id: D3
    description: "shared exit table: disk guard / usage / E_UNSAFE_NAME / synthetic guard = 2, drift = 3, 404 = 1, never 4-8, one JSON object on stderr"
    requirement: DATA-04
    verification:
      - kind: integration
        ref: "experiments/tests/test_tcga_nsclc_download_cli.py#test_download_exit_codes_follow_shared_table"
        status: pass
    human_judgment: false
  - id: D4
    description: "status counts, bytes, per-stream and aggregate rates, eta_h precision, empty selection"
    requirement: DATA-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_download.py#test_download_status_counts_and_eta"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_download.py#test_status_empty_selection"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_tcga_nsclc_download_cli.py#test_status_empty_selection"
        status: pass
    human_judgment: false
  - id: D5
    description: "never-delete quarantine: dry run default, UUID-name / non-symlink / not-selected only, .quarantined rename, sidecar moves along, quarantine.json without timestamp"
    requirement: DATA-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_download.py#test_prune_quarantines_with_suffix_and_never_deletes"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_download.py#test_prune_skips_non_uuid_dirs_and_symlinks"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_tcga_nsclc_download_cli.py#test_status_and_prune_dry_run"
        status: pass
    human_judgment: false
  - id: D6
    description: "the real SlideRegistry lists only finished slides on the cohort layout; a pruned slide leaves the registry"
    requirement: DATA-04
    verification:
      - kind: integration
        ref: "src/backend/tests/test_cohort_file_discovery.py#test_part_and_quarantined_files_never_discovered"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_cohort_file_discovery.py#test_cohort_sidecars_csv_png_jsonl_never_discovered"
        status: pass
    human_judgment: false
  - id: D7
    description: "CLI stdout, download.jsonl and download_status.json carry gdc_file_id / counts only"
    requirement: DATA-04
    verification:
      - kind: integration
        ref: "experiments/tests/test_tcga_nsclc_download_cli.py#test_download_cli_stdout_and_log_have_no_filenames"
        status: pass
    human_judgment: false
---

# Phase 6 Plan 17: Downloader CLI (fetch / status / prune) Summary

**`download.py fetch|status|prune` on top of the 06-02 engine: idempotent resumable fetch from selection_v1.csv, honest status with aggregate rate and ETA, a move-only quarantine that never deletes, and backend tests proving the app only ever discovers verified slides.**

## Performance

- **Duration:** 25 min
- **Started:** 2026-10-14T11:13:00Z (approximate; the start time was not captured)
- **Completed:** 2026-10-14T11:38:00Z
- **Tasks:** 3 (4 task commits: tracer, RED, GREEN, flag tests)
- **Files modified:** 5 (3 created, 2 modified)

## Accomplishments

- `fetch` reads `manifest/selection_v1.csv`, takes the release from `metadata/freeze_v1.json` and the synthetic flag from `manifest/summary_v1.json`, runs the synthetic / canonical-layout guard, validates `--only` ids as lowercase GDC UUIDs before anything else, and drives `run_downloads` (concurrency 1-4, limit, dry-run, reverify, max-retries, free-margin, 120 s read timeout). Exit 0 / 1 / 2 / 3 follows the shared table; stderr is always one `{error, message}` object.
- Interrupt-resume-idempotent proven on 150 synthetic slides (PRESET_DR46_LIKE, kilobyte files): a reset with no retry budget fails one slide with exit 1, the next run resumes it with `Range: bytes=<len(part)>-` and exits 0, the third run is 150 `verified_skip` with no request at all.
- `status` writes and prints `_logs/download_status.json` with `aggregate_mb_s` next to `mean_mb_s`; `eta_h = bytes_remaining / (rate x 1e6) / 3600` to 2 decimals (aggregate rate when positive, else mean, else null). Empty selection reports zeros and `eta_h` null.
- `prune` is a dry run unless `--apply`; `plan_prune`/`apply_prune` only move, never delete (acceptance regex over both sources passes), check source and destination with `ensure_within`, refuse an existing destination and a source swapped for a symlink, validate every move before performing any, rename slide files to `<file_name>.quarantined`, move the sidecar and any `.part` along and write `quarantine.json` without a timestamp. The CLI tells the user to restart the backend.
- `src/backend/tests/test_cohort_file_discovery.py` runs the unmodified `SlideRegistry` on a cohort-shaped tree: only the one real `.tif` is listed, and a pruned slide drops out after the registry is rebuilt.

## Task Commits

1. **Task 1: fetch end-to-end tracer** - `ebec3df` (feat) - tasks_from_selection, download_status, fetch|status CLI, tracer test
2. **Task 2: status, quarantine, discovery** - `ec9ef10` (test, RED: prune tests fail with no plan_prune; status/selection tests pin behaviour already provided by Task 1) then `be34281` (feat, GREEN: plan_prune/apply_prune, prune CLI, backend discovery tests)
3. **Task 3: flags and exit table** - `d09738b` (test) - 7 more CLI tests; the flag handling itself was written with the CLI in Task 1

**Plan metadata:** recorded in the docs commit that carries this file.

## Files Created/Modified

- `experiments/datasets/tcga_nsclc/download.py` - fetch / status / prune CLI (368 lines)
- `src/ai/wsi_ai/datasets/download.py` - `tasks_from_selection`, `download_status`, prune types and functions, `run_start` event
- `experiments/tests/test_tcga_nsclc_download_cli.py` - 8 CLI tests, `synthetic_selection(tmp_path)` helper, module-level template copied per test
- `src/ai/tests/test_datasets_download.py` - 7 library tests (status, selection tasks, prune)
- `src/backend/tests/test_cohort_file_discovery.py` - 3 registry tests with SYNTHETIC ids only

## Decisions Made

- **Latest-run marker.** The plan's "latest run" for `aggregate_mb_s` has no marker in the 06-02 log, so the CLI writes one `run_start` event (no file id) per fetch; `run_start` was added to `EVENTS` (additive: the 06-02 tests only check membership). `download_status` uses the last `run_start` whose run verified something; a log with none is one run. With the second-resolution `ts`, a run shorter than one second has no wall time, so `aggregate_mb_s` is null and the mean is used.
- **`--dry-run` writes nothing.** It uses a null log so neither `_logs/` nor `dry_run` events are created, as the must_haves require; `planned_ids` lists the slides that would need bytes.
- **Stdout identifier policy.** Prune stdout lists ids and skip counts by reason, never directory names. `download_failures.csv` keeps `patient_id` (06-15 reads it); it is a git-ignored data-directory file, not CLI output, and the test asserts that.
- **Usage errors as JSON.** The parser subclass prints `{error: "UsageError", message}` and exits 2 so `--concurrency 5` obeys the one-JSON-object stderr contract.
- **File count under prune.** The CONTEXT sentence "total file count under data_dir is unchanged" is implemented as "no file lost": the count rises by exactly the number of `quarantine.json` records.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] `download_status` moved from Task 2 into Task 1**
- **Found during:** Task 1
- **Issue:** the tracer test must show `status` (verified == selected, failed == 0), which needs `download_status`; the plan assigns it to Task 2.
- **Fix:** implemented `download_status` and the `status` subcommand with the tracer; Task 2 added its precision tests and the quarantine.
- **Files modified:** src/ai/wsi_ai/datasets/download.py, experiments/datasets/tcga_nsclc/download.py
- **Committed in:** ebec3df

**2. [Rule 3 - Blocking] Tracer reset leaves an empty `.part`**
- **Found during:** Task 1
- **Issue:** the engine writes whole 8 MiB chunks (httpx buffers a partial chunk), so `reset:<n>` inside a kilobyte-sized synthetic body leaves a 0-byte `.part` and no Range would be sent on resume. No test-only chunk flag may be added.
- **Fix:** after run 1 the test overwrites the `.part` with a true 5-byte prefix of the slide (modelling an earlier flushed chunk) and asserts the resume request carries `Range: bytes=5-`. Engine behaviour is unchanged (06-02 tests with `chunk_bytes=64` already cover mid-chunk resume).
- **Files modified:** experiments/tests/test_tcga_nsclc_download_cli.py
- **Committed in:** ebec3df

**3. [Rule 1 - Bug] Test bugs fixed while writing**
- upper-case UUID test used an all-digit UUID (upper-case equals lower-case); switched to a UUID with hex letters (d09738b). The drift run needs a Range request, so the test seeds a `.part` and restricts the run with `--only`.

**4. Deviation in test inputs:** the disk-guard case uses `--free-margin 1000000000000` instead of `1000000` so it is refused on any host disk (the synthetic slides total a few hundred kilobytes).

**5. Tracer feedback gate.** The tracer's `<verify>` is fully automated and passed, and `workflow.human_verify_mode` defaults to end-of-phase, so no `checkpoint:human-verify` was returned; expansion tasks proceeded after re-running the tracer test green.

---

**Total deviations:** 5 (2 blocking, 1 bug, 2 notes). **Impact:** no scope change; every must-have truth is covered by a named passing test.

## Issues Encountered

- Full-suite counts (this host): src/ai 1165 passed / 1 skipped (+7), src/backend 160 (+3), experiments 302 (+8); all green. ruff clean on every touched file.

## Known Stubs

None.

## Threat Flags

None. T-06-47 (id validation), T-06-48 (prune never deletes) and T-06-49 (non-discoverable suffixes, real-registry tests) are mitigated and tested.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- The CLI is ready for the 06-21 pilot: `download.py fetch --limit 2`, then `status`, then the full run (`fetch`, interruptible).
- **Watch before the real `prune --apply`:** `data/raw/tcga_nsclc/slides/` holds two real Phase 4 spike slide directories (UUID-named). They are not in any selection, so a real `prune --apply` would quarantine them (moved, never deleted, restorable by renaming). Run the dry run first and decide; this plan did not touch them.
- In-flight streams are still not interruptible (06-02 engine); Ctrl-C waits for the current chunk reads to end. A cooperative stop flag was not part of this plan.

## Self-Check: PASSED

- Files exist: experiments/datasets/tcga_nsclc/download.py, experiments/tests/test_tcga_nsclc_download_cli.py, src/backend/tests/test_cohort_file_discovery.py.
- Commits exist: ebec3df, ec9ef10, be34281, d09738b.
- Acceptance: `grep "def main(argv"` and `grep run_downloads` hit; the four functions are defined (4 lines); the no-deletion regex over `apply_prune`/`plan_prune` passes; the CLI test file collects 8 tests and passes in about 18 s.

---
*Phase: 06-tcga-nsclc-cohort-acquisition-qc*
*Completed: 2026-10-14*
