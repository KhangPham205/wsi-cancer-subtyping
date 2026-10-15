---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 04
subsystem: datasets
tags: [batch-prepare, pilot, failure-codes, redaction, committed-json, xr-09, privacy, cohort-extractions]

requires:
  - phase: 06-tcga-nsclc-data-pipeline
    provides: PREPARE_FAILURE_REASONS / NOT_REPLACEABLE_PREPARE_CODES, privacy profiles and artifact_ref, PHASE7_PILOT / PHASE7_COHORT_EXTRACTIONS shape fixtures, slides_qc.csv contract
provides:
  - "wsi_ai.datasets.cohort_batch (torch-free): select_pilot, pilot_roles, build_pilot_benchmark, assert_public_json"
  - "D-07 failure taxonomy: FAILURE_CODES (11), REPLACEABLE_CODES == set(PREPARE_FAILURE_REASONS), classify_failure (type or class name, never message), route_failure, precheck_mpp, check_patch_count, redact_error"
  - "Runtime aggregates and worker-trial rule: read_wait_share, summarize_runtime, needs_worker_trial, slowest_rows, adopt_num_workers, project_cohort_hours, is_real_cohort"
  - "Registry writers: check_prepare_report (P-1 reconciliation), write_cohort_extractions (canonical cohort-extractions/1.0 + sha256 sidecar, P-3 idempotence, CohortExtractionsConflict)"
affects: [07-09, 07-10, 07-11, 07-12, phase-08, phase-09, phase-16]

actuals:
  tokens: 15139
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "One torch-free module owns every slide-free decision of a batch CLI; the CLI is thin glue"
    - "Exceptions from heavy modules are recognised by class name over type(exc).__mro__, never imported, never by message"
    - "Committed JSON goes through one pure delegate (assert_public_json -> privacy.assert_committed_json_clean) and a key-tree test against the Phase 6 shape fixture"
    - "Canonical registry bytes (indent 2, sort_keys, ASCII, trailing newline) + '{sha}  {name}' sidecar; reruns compare pins, not run timings"

key-files:
  created:
    - src/ai/wsi_ai/datasets/cohort_batch.py
    - src/ai/tests/test_cohort_batch.py
  modified: []

key-decisions:
  - "build_pilot_benchmark reads report rows as a list (or slide_id-keyed mapping) carrying slide_id, pilot_role, status and the runtime keys; the report patch_config must hold the nine PHASE7_PILOT patch_config keys (07-09 must emit them)"
  - "write_cohort_extractions drops runtime-only patch_config keys (batch_size, precision, num_workers, prefetch_factor) from the pin, so adopting 4 workers on a rerun is not a pin conflict"
  - "check_prepare_report excuses only paths{} and lease.lock_file_rel from PATH_LIKE; they still reject absolute paths, barcodes, UUIDs and slide/table/tensor file names"
  - "is_real_cohort requires an explicit synthetic: false; an absent key is never treated as real"
  - "adopt_num_workers never adopts when the trial peak RSS or the gain is unmeasured"

patterns-established:
  - "Boundary tests assert the inclusive/exclusive side of every threshold (min_patches, 1-tol, 0.10, 15 %, 3 GiB)"
  - "A spy on the privacy module attribute proves a wrapper adds no flags"

requirements-completed: [BAS-01]

coverage:
  - id: D1
    description: "Deterministic class-balanced dev-only pilot (5+5), rare 20x/J2K first, one slide per site while possible; roles pilot_01..pilot_10 in class order"
    requirement: BAS-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_select_pilot_deterministic_class_balanced_dev_only"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_select_pilot_includes_rare_acquisition_kinds"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_pilot_roles_and_registry_order"
        status: pass
    human_judgment: false
  - id: D2
    description: "Committed pilot benchmark with the exact PHASE7_PILOT key tree, role labels and one artifact_ref only; assert_public_json is a pure delegate"
    requirement: BAS-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_build_pilot_benchmark_matches_phase7_pilot_shape"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_assert_public_json_is_assert_committed_json_clean"
        status: pass
    human_judgment: false
  - id: D3
    description: "D-07 failure codes, routing (REPLACEABLE_CODES pinned to the Phase 6 map) and token-based error redaction"
    requirement: BAS-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_classify_failure_codes"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_replaceable_codes_match_phase6_map"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_redact_error_strips_paths_barcodes_uuids"
        status: pass
    human_judgment: false
  - id: D4
    description: "Runtime aggregates, worker-trial rule and boundary adjacency (min_patches, MPP 1-tol, 0.10, 15 %, 3 GiB) and explicit empty-input behaviour"
    requirement: BAS-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_summarize_runtime_and_read_wait_share"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_boundaries_inclusive_as_specified"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_boundaries_worker_trial_adoption_inclusive_as_specified"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_empty_inputs_are_explicit"
        status: pass
    human_judgment: false
  - id: D5
    description: "Prepare-report registry check (ids and repo-relative paths allowed, barcodes/UUIDs/file names/absolute paths rejected) and the pinned cohort-extractions writer (canonical, idempotent, conflict on different pins)"
    requirement: BAS-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_prepare_report_registry_profile_allows_ids_rejects_barcodes_and_abs_paths"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_write_cohort_extractions_canonical_no_paths_no_labels"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_cohort_batch.py#test_run_registry_paths_are_git_ignored"
        status: pass
    human_judgment: false

duration: 15min
completed: 2026-10-15
status: complete
---

# Phase 7 Plan 04: cohort_batch Summary

**Torch-free `wsi_ai.datasets.cohort_batch`: deterministic 5+5 pilot and a committed `bench-tcga-prepare/1.0` builder pinned to the Phase 6 key tree, the 11-code D-07 failure taxonomy with token-based redaction, the worker-trial rule at its exact thresholds, and a canonical, idempotent `cohort-extractions/1.0` writer.**

## Performance

- **Duration:** 15 min
- **Started:** 2026-10-15T08:41:00Z (approximate; start stamp was not captured, taken from the previous plan's close-out commit)
- **Completed:** 2026-10-15T08:56:13Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 2 (both new)

## Accomplishments

- `select_pilot` is deterministic for any input row order, takes 5 dev slides per class, picks at most one 20x and one J2K slide first, then one per site while sites remain, and raises `ValueError` naming the class and its eligible count when short. `pilot_roles` maps `pilot_01..pilot_10` in class order.
- `build_pilot_benchmark` produces a payload whose key tree equals `PHASE7_PILOT`, keyed by role labels with one `artifact_ref`, and runs `assert_public_json` (a pure delegate to `privacy.assert_committed_json_clean`, spied in the test) before returning. `honesty_level` is required and never defaulted.
- Failure handling: `classify_failure` maps by type or class name over the MRO (never the message), `REPLACEABLE_CODES = frozenset(PREPARE_FAILURE_REASONS)`, `route_failure` returns replace / refetch / fix_and_rerun, and `redact_error` replaces paths, slide refs, barcodes, UUIDs and file names with placeholders (output scanned clean, at most 300 characters). A source-text test pins the foreign exception class names without importing their modules.
- Worker-trial and aggregate rules at their exact boundaries: median `read_wait_share` of exactly 0.10 does not trigger, a gain of exactly 15 % adopts, peak RSS of exactly 3 GiB does not, `min_patches` and `1 - tol` are inclusive.
- `check_prepare_report` implements decision P-1 and `write_cohort_extractions` decision P-3: canonical bytes with a `{sha}  {name}` sidecar, written only when every row is ok, identical pins are a no-op, different pins raise `CohortExtractionsConflict` with counts only.

## Task Commits

1. **Task 1: tracer, slides_qc rows to pilot to committed benchmark** - `7bb4239` (feat)
2. **Task 2: failure taxonomy, routing, redaction** - `bf503a7` (test, RED), `718d864` (feat, GREEN)
3. **Task 3: aggregates, worker trial, report check, extractions writer** - `aed17a9` (test, RED), `260f600` (feat, GREEN)

**Plan metadata:** recorded in the `docs(07-04)` close-out commit.

The tracer gate ran in auto-chain mode: the tracer `<verify>` was re-run after the commit and passed before the expansion tasks.

## Files Created/Modified

- `src/ai/wsi_ai/datasets/cohort_batch.py` - every slide-free decision of the batch prepare (pilot, failure taxonomy, redaction, aggregates, worker trial, committed benchmark, registry check and writer)
- `src/ai/tests/test_cohort_batch.py` - 22 tests: the 9 CONTEXT 07-01 cohort_batch tests, the three BAS-01 edge tests, the torch-free import test, and supporting boundary, class-name and git-ignore tests

## Decisions Made

- Report contract for 07-09: rows carry `slide_id`, `pilot_role`, `status` and the runtime keys; `patch_config` holds the nine `PHASE7_PILOT` keys. `build_pilot_benchmark` raises naming missing keys rather than guessing.
- Runtime-only patch config keys are not part of the extraction pin (see deviation 1).
- `adopt_num_workers` is conservative: an unmeasured gain or peak RSS means no adoption.
- `is_real_cohort` treats a missing `synthetic` key as not real.
- `pilot_rows` (mentioned in the Task 1 prose) was not created: it is not in the plan's artifact list, and `task_id` is validated by `select_pilot` only. The `patient_key` joins belong to the prepare script.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical] Runtime-only keys excluded from the extraction pin**
- **Found during:** Task 3 (write_cohort_extractions)
- **Issue:** Copying the report's whole `patch_config` into the pin would make a rerun with a different `--num-workers` (D-10 allows 2 or 4) or batch size raise `CohortExtractionsConflict`, defeating the D-09 idempotent rerun.
- **Fix:** `batch_size`, `precision`, `num_workers` and `prefetch_factor` are dropped from the pinned `patch_config`; all extraction-defining keys stay.
- **Files modified:** `src/ai/wsi_ai/datasets/cohort_batch.py`
- **Verification:** `test_write_cohort_extractions_canonical_no_paths_no_labels` asserts the pinned config equals the fixture's four keys.
- **Committed in:** `260f600`

**2. [Rule 2 - Missing critical] paths{} and lease.lock_file_rel still screened for identities**
- **Found during:** Task 3 (check_prepare_report)
- **Issue:** Decision P-1 removes those two blocks from the registry scan, which would also let a barcode, UUID or `.svs` name hide inside them; the plan's own test requires those to raise.
- **Fix:** an additional repo-relative check (`assert_no_absolute_paths` plus the scanner's `TCGA_BARCODE`/`GDC_UUID` kinds plus a file-name pattern) runs on exactly the excluded blocks.
- **Files modified:** `src/ai/wsi_ai/datasets/cohort_batch.py`
- **Verification:** `test_prepare_report_registry_profile_allows_ids_rejects_barcodes_and_abs_paths` injects each leak kind into both blocks.
- **Committed in:** `260f600`

**3. [Ordering note] Aggregate helpers landed in Task 1**
- `summarize_runtime`, `read_wait_share` and `project_cohort_hours` are listed under Task 3 but `build_pilot_benchmark` (Task 1) needs them, so they were implemented with the tracer; Task 3 added their dedicated tests. No scope change.

---

**Total deviations:** 2 auto-fixed (2 missing critical) plus 1 ordering note
**Impact on plan:** Both fixes are correctness requirements for D-09 idempotence and the D-05 leak check. No scope creep.

## Issues Encountered

None. The torch-free import assertion, the pilot key tree and the full `src/ai` suite (1253 passed, 1 skipped) are green.

## Known Stubs

None.

## Threat Flags

None. The module adds no endpoint, auth path or file access beyond the registry writer, which is covered by T-07-14 (canonical bytes, sidecar, conflict refusal).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 07-09 (`prepare_features.py`) can import every function here; its report must follow the row and `patch_config` contract above and call `check_prepare_report` before writing.
- Phase 8 extends this module (08 D-42) and re-uses `assert_public_json`, `check_prepare_report` and the pinned-extraction conventions.
- Real pilot and full-cohort runs remain user-approved steps in later plans; nothing here measured real data.

## Self-Check: PASSED

- Files exist: `src/ai/wsi_ai/datasets/cohort_batch.py`, `src/ai/tests/test_cohort_batch.py`.
- Commits found: `7bb4239`, `bf503a7`, `718d864`, `aed17a9`, `260f600`.
- Acceptance greps: 4 + 5 + 9 function definitions found, `REPLACEABLE_CODES = frozenset(PREPARE_FAILURE_REASONS)` present once, no `import torch`, 9 of 9 named CONTEXT tests present.
- `pytest tests/test_cohort_batch.py`: 22 passed; torch-free import check passed.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-15*
