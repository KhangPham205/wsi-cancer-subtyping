---
phase: 06-tcga-nsclc-cohort-acquisition-qc
plan: 02
subsystem: data-acquisition
tags: [downloader, range-resume, md5, atomic-publish, sidecar, disk-guard, jsonl, httpx]

requires:
  - phase: 06-04
    provides: "fake_gdc_server.FakeGdc (/data Range semantics, fault queue) and streaming_response; gdc_fixtures.make_cohort"
  - phase: 06-06
    provides: "GdcClient.stream_range (yields the raw response), parse_content_range, md5_file"
  - phase: 06-07
    provides: "tcga_nsclc.slide_ref_for / validate_file_identity; cohort_io.ensure_within, atomic_write_bytes, canonical_json_bytes, csv_bytes"
provides:
  - "wsi_ai.datasets.download: DOWNLOADER, ACCEPTED_SIDECAR_DOWNLOADERS, SIDECAR_NAME, EVENT_KEYS, EVENTS, FAILURES_COLUMNS, DownloadTask, DownloadOutcome, DownloadLog, DiskCheck, check_free_space, target_paths, read_sidecar, mb_per_s, download_one, run_downloads"
  - "Resumable, idempotent, MD5-verified slide downloader that skips verified slides (including the Phase 4 spike/1 sidecars), adopts right-size slides, fails closed on drift"
affects: [06-17, 06-21, 06-22]

actuals:
  tokens: 17934
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "Identity + ensure_within guard for final/part/sidecar before any I/O (step 0); the guard raises, every other failure is a DownloadOutcome"
    - "One /data request per loop turn returns a _Step (complete | retry | restart | unavailable | drift | refused); the loop owns counters, backoff and md5 restarts"
    - "Disk margin in exact Fraction arithmetic so ceil() never rounds up through float error"
    - "Canonical JSONL (D-39 keys, identifier-free) and a header-once append-only failures CSV"

key-files:
  created:
    - src/ai/wsi_ai/datasets/download.py
    - src/ai/tests/test_datasets_download.py
  modified: []

key-decisions:
  - "Retry budget is per download_one call (max_retries total transient failures, then E_NETWORK), not reset by progress; a rerun resumes from the part, so a large slide on a flaky link is finished across runs rather than by an unbounded in-call loop"
  - "A protocol restart (206 with a wrong or malformed Content-Range, 416 on a partial part) truncates the part and restarts from byte 0 without backoff; it is bounded by the same max_retries so a misbehaving server cannot loop forever"
  - "Drift (Content-Range total or Content-MD5 differs from the manifest) deletes the stale part and fails with error E_METADATA_DRIFT and no reason_code; only 404/410 (X_QC_UNAVAILABLE) and md5 failure (X_QC_MD5 / E_MD5_MISMATCH) carry a D-10 reason code"
  - "limit counts only unverified tasks; already verified tasks are still passed through as cheap verified_skip outcomes so the CLI sees them (unless reverify is set, when every task is re-hashed)"
  - "A final with the manifest size counts as needing 0 bytes in check_free_space (verified or adoptable); a part longer than the size counts in full because it restarts"
  - "run_downloads validates every identity and target path up front (also in dry-run), so one unsafe task aborts the run before any other file is fetched"

patterns-established:
  - "Error text discipline: log/outcome details are HTTP statuses, exception class names, counts, or a 4xx JSON message scrubbed of the file name, barcodes and UUIDs"
  - "A worker abort Event plus a private _RunAborted exception keep a failing disk guard or guard exception from making queued files run (deterministic with a thread pool)"

requirements-completed: [DATA-04]

coverage:
  - id: D1
    description: "A fresh slide streams into .part, is verified (size, md5, Content-MD5), published through os.replace, gets a D-34 sidecar, and leaves an identifier-free JSONL trail"
    requirement: DATA-04
    verification:
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_fresh_download_md5_and_atomic_publish"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_jsonl_event_schema_no_filenames"
        status: pass
    human_judgment: false
  - id: D2
    description: "Unsafe identity or a symlinked slide directory is refused before any request or filesystem change (E_UNSAFE_NAME, E_UNSAFE_PATH)"
    requirement: DATA-04
    verification:
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_download_refuses_unsafe_identity_E_UNSAFE_NAME"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_download_refuses_target_outside_slides_root_E_UNSAFE_PATH"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_unsafe_task_aborts_before_any_download"
        status: pass
    human_judgment: false
  - id: D3
    description: "Resume, 200/206/416 branches, offset mismatch, part longer than size, zero-length part, mid-stream reset, malformed Content-Range"
    requirement: DATA-04
    verification:
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_resume_uses_range_offset"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_416_full_part_verifies"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_reset_mid_stream_resumes_from_part_length"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_part_longer_than_size_restarts"
        status: pass
    human_judgment: false
  - id: D4
    description: "Drift never accepted (E_METADATA_DRIFT), md5 mismatch restarts at most 3 times then X_QC_MD5, 404/410 X_QC_UNAVAILABLE, 429/5xx/transport backoff 5-80 s then E_NETWORK"
    requirement: DATA-04
    verification:
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_metadata_drift_size_or_content_md5"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_md5_mismatch_three_restarts_then_X_QC_MD5"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_404_X_QC_UNAVAILABLE"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_429_5xx_backoff_injected_sleep"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_retries_exhausted_fail_E_NETWORK"
        status: pass
    human_judgment: false
  - id: D5
    description: "Idempotent reruns: verified_skip (download/1 and spike/1 sidecars), adopt a right-size final, reverify re-hashes, unusable finals are re-downloaded"
    requirement: DATA-04
    verification:
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_skip_when_sidecar_matches"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_spike_sidecar_accepted_for_skip"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_adopt_existing_without_sidecar"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_reverify_rehashes"
        status: pass
    human_judgment: false
  - id: D6
    description: "Disk guard with exact margin and exact boundary, checked before the run and before each file"
    requirement: DATA-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_download.py#test_disk_guard_boundary_exact_free_space"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_download.py#test_check_free_space_margin_is_exact_not_float_rounded"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_disk_guard_refuses"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_disk_guard_is_checked_again_before_each_file"
        status: pass
    human_judgment: false
  - id: D7
    description: "Bounded concurrent runner: concurrency 1-4, limit over unverified tasks, dry run writes nothing, outcomes in task order, failures CSV appended with a single header, empty list writes nothing"
    requirement: DATA-04
    verification:
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_concurrency_bounds"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_concurrency_out_of_bounds_raises"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_limit_n"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_dry_run_writes_nothing"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_outcomes_in_task_order"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_failures_csv_appends_terminal_failures"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_datasets_download.py#test_empty_task_list"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_download.py#test_mb_s_rounding"
        status: pass
    human_judgment: false
  - id: D8
    description: "Real-network throughput and aggregate scaling at 2-4 streams (assumption A1) and the 1-3 day wall-clock estimate"
    verification: []
    human_judgment: true
    rationale: "Measured by the 06-21 pilot against the live GDC; this plan only ever talks to the synthetic fake server"

duration: 14min
completed: 2026-10-12
status: complete
---

# Phase 6 Plan 02: Downloader Engine Summary

**Resumable, MD5-verified GDC slide downloader (`wsi_ai.datasets.download`): Range resume with strict Content-Range checks, fail-closed drift handling, atomic publish with D-34 sidecar, skip/adopt of the Phase 4 spike slides, exact-margin disk guard, identifier-free JSONL log, and a 1-4 stream runner with a failures CSV.**

## Performance

- **Duration:** 14 min
- **Started:** 2026-10-12T14:45:30Z
- **Completed:** 2026-10-12T14:59:30Z
- **Tasks:** 3 (Task 1 tracer, Tasks 2 and 3 TDD)
- **Files modified:** 2 (both new)

## Accomplishments

- **Tracer (Task 1).** `download_one` validates the identity (D-13a) and `ensure_within`-checks final, part and sidecar before any open, write or replace; a fresh slide streams `iter_raw` chunks into `<name>.part` with fsync, is checked for size, `md5_file` and `Content-MD5`, then published by `os.replace`, followed by the sidecar (`atomic_write_bytes` of canonical JSON, which also does the best-effort directory fsync). `DownloadLog` writes one canonical JSON line per event with exactly the D-39 keys, under a lock, with no file name and no barcode.
- **Resume and failure modes (Task 2).** `Range: bytes=<len(part)>-` only for a non-empty part; 206 needs Content-Range start == len(part) and total == manifest size (the `bytes ` prefix is optional); 200 truncates and restreams; 416 on a full-size part goes straight to verification; a wrong or malformed Content-Range truncates and restarts; a part longer than the size is truncated first. Content-Range total or Content-MD5 drift fails `E_METADATA_DRIFT` (stale part deleted, never retried, never published). Md5 mismatch deletes the part and restarts at most 3 times, then `X_QC_MD5` / `E_MD5_MISMATCH` (4 GETs). 404/410 give `X_QC_UNAVAILABLE`. Transport errors, timeouts, 429 and 5xx resume from `len(part)` with injected backoff 5, 10, 20, 40, 80 s, then `E_NETWORK`; a short body ending without an error is retried the same way; ENOSPC becomes `DownloadError("E_DISK_SPACE")`.
- **Idempotence and runner (Task 3).** `verified_skip` needs a right-size final and a sidecar whose gdc_file_id, file_name, md5, size and downloader (`download/1` or `spike/1`) all agree; `adopted` hashes a right-size final without a trusted sidecar and writes the sidecar; `--reverify` (reverify=True) re-hashes first and re-downloads on a mismatch. `check_free_space` uses exact `Fraction` arithmetic (100 bytes at 10% is 110, not 111) and is checked before the run and before each file. `run_downloads` enforces concurrency 1-4, takes the first N unverified tasks, supports a dry run that touches nothing under the slides root, appends terminal failures to the CSV (header once), and returns outcomes in task order.
- **Spike compatibility checked beyond the tests.** A throwaway check (not committed, no network, `data/raw` untouched) rebuilt the two real Phase 4 spike sidecars in a tmp directory next to same-size sparse stand-ins: both gave `verified_skip`, so the real `spike/1` schema is accepted.

## Task Commits

1. **Task 1: One fresh slide end-to-end (tracer)** - `992936e` (feat)
2. **Task 2: Resume, HTTP edge cases, drift, MD5 restarts, retries** - `b7d8237` (test, RED), `889460a` (feat, GREEN)
3. **Task 3: Skip, adopt, reverify, disk guard, runner** - `d6a50d4` (test, RED), `5515ff2` (feat, GREEN)

**Plan metadata:** recorded in the docs(06-02) commit that follows this file.

## Files Created/Modified

- `src/ai/wsi_ai/datasets/download.py` - the engine (683 lines): records, guarded paths, sidecar read/validate, event log, `_stream_once` / `download_one`, disk guard, `run_downloads`.
- `src/ai/tests/test_datasets_download.py` - 61 tests against `FakeGdc` and `httpx.MockTransport` + `streaming_response` (no live network, sleep injected, about 12 s of test time).

## Decisions Made

See `key-decisions` above. The two most consequential: the retry budget is per call and not reset by progress (a rerun resumes), and drift carries an `E_` code but no `X_QC_` reason (only unavailable and md5 failures leave the cohort by a D-10 reason; Phase 6 plans 06-17/06-18 decide how a drift or network failure is surfaced).

## Deviations from Plan

### Interpretations recorded

**1. [Interpretation] Tracer feedback gate not run as a human checkpoint**
- **Found during:** Task 1 (tracer)
- **Issue:** config is `interactive`, so the tracer protocol asks for a `checkpoint:human-verify` after the tracer commit. The tracer `<verify>` is a fully automated pytest command, `workflow.human_verify_mode` is unset (default end-of-phase, no mid-flight halts), and the earlier tracer plans of this phase (06-06, 06-07) ran through without a halt.
- **Resolution:** the tracer verify (`pytest tests/test_datasets_download.py tests/test_datasets_torch_free.py`) was run at the tracer commit (18 passed) and again with the whole suite at close-out (all four tracer tests green); no expansion code was written on a failing tracer. The working slice is covered by the end-of-phase human-check harvest.
- **Commit:** `992936e`

### Auto-fixed Issues

**1. [Rule 2 - Missing critical] `DownloadOutcome.detail` added**
- **Found during:** Task 3 (failures CSV)
- **Issue:** the planned `DownloadOutcome` field list has no detail, but the D-37 failures CSV has a `detail` column and a failure without its HTTP status or 4xx message is hard to diagnose.
- **Fix:** trailing field `detail: str | None = None` (identifier-free: HTTP status, exception class name or a scrubbed 4xx `message`).
- **Files modified:** `src/ai/wsi_ai/datasets/download.py`
- **Verification:** `test_failures_csv_appends_terminal_failures`, `test_error_message_is_scrubbed_of_identifiers`
- **Committed in:** `992936e` (field), `889460a` (filled)

**2. [Rule 2 - Missing critical] Remote 4xx messages scrubbed before logging; extra guards**
- **Found during:** Task 2
- **Issue:** a GDC 4xx JSON `message` can echo the file name or id, which D-39/D-57 forbid in the log; a malformed `md5`/`size` in a task would waste four downloads before failing; two tasks with the same id would race on one path; a `slides_root` not ending in `tcga_nsclc/slides` would build a path outside the root.
- **Fix:** `_scrub` removes the file name, barcodes and UUIDs from remote messages; `DownloadTask.__post_init__` validates md5 (32 hex) and size; `run_downloads` rejects duplicate ids; `target_paths` requires the `<data>/tcga_nsclc/slides` shape (`E_UNSAFE_PATH`).
- **Files modified:** `src/ai/wsi_ai/datasets/download.py`
- **Verification:** `test_error_message_is_scrubbed_of_identifiers`, `test_duplicate_file_ids_are_refused`, tracer guard tests
- **Committed in:** `992936e`, `889460a`, `5515ff2`

**3. [Rule 1 - Bug avoided] Deterministic abort of queued work**
- **Found during:** Task 3 (per-file disk guard test design)
- **Issue:** with a thread pool, files queued behind a failing guard start before the main thread can cancel them (each would log its own `disk_guard` and keep running).
- **Fix:** an abort `Event` set by any failing worker makes later workers raise a private `_RunAborted` at start.
- **Files modified:** `src/ai/wsi_ai/datasets/download.py`
- **Verification:** `test_disk_guard_is_checked_again_before_each_file`
- **Committed in:** `5515ff2`

---

**Total deviations:** 1 interpretation, 3 auto-fixed (2 missing critical, 1 bug avoided). **Impact on plan:** additive and defensive; no change to any specified behaviour, no scope creep. Signature additions: `run_downloads(..., disk_usage=shutil.disk_usage)` (injectable for the boundary tests) and `download_one(..., clock=, now=)` as the plan lists.

## Issues Encountered

- `FakeGdc` fault `drift_total` only shows in a 206 `Content-Range`, so its test seeds a partial part (a fresh request is a 200 and would never see it).
- In-flight downloads are not interruptible: an exception or Ctrl-C in `run_downloads` cancels queued files but waits for the streams already running (at most `concurrency` files at 0.5-1.4 MB/s). Everything is resumable, so this only costs time. A cooperative stop flag checked per chunk is a candidate for the 06-17 CLI if the pilot shows it matters.

## Known Stubs

None.

## Threat Flags

None. No network endpoint, auth path or schema was added; the new filesystem writes are confined by `ensure_within` (T-06-20) and every threat in the plan register is mitigated: T-06-20 (guards before I/O, tested), T-06-21 (size, md5, Content-MD5, Content-Range total), T-06-22 (exact-margin disk guard, `.part` never discovered), T-06-23 (fixed log keys, file id only, scrubbed messages).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 06-17 can build `download.py fetch|status|prune` on `run_downloads`, `DownloadLog`, `read_sidecar` and `FAILURES_COLUMNS`; the CSV and JSONL paths are caller-supplied (`data/raw/tcga_nsclc/_logs/`).
- 06-21 (pilot) measures real MB/s and the aggregate scaling at 2-4 streams (assumption A1, Pitfall 6); this plan has only exercised the synthetic server.
- Before `fetch` runs for real, the two Phase 4 spike slides in the final layout are adopted/skipped without a download (verified on their real sidecars).

## Self-Check: PASSED

- Files: `src/ai/wsi_ai/datasets/download.py`, `src/ai/tests/test_datasets_download.py` exist.
- Commits `992936e`, `b7d8237`, `889460a`, `d6a50d4`, `5515ff2` exist (`git log --grep=06-02` returns 5).
- Acceptance: `^def download_one` once; `ensure_within` 6 occurrences; `E_METADATA_DRIFT` and `"spike/1"` present; 61 tests collected in `test_datasets_download.py`, all pass in about 12 s; `test_datasets_torch_free.py` collects `wsi_ai.datasets.download` and passes (httpx allowed, torch/openslide absent); full suite `cd src/ai && pytest` is 900 passed, 1 skipped (was 838 passed, 1 skipped); ruff clean on both files.

---
*Phase: 06-tcga-nsclc-cohort-acquisition-qc*
*Completed: 2026-10-12*
