---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 05
subsystem: privacy
tags: [privacy, data-06, scanner-fail-open, review-closure, wave-0, path-like, download-cli, slide-registry]

requires:
  - phase: 06-tcga-nsclc-cohort-acquisition-qc
    provides: wsi_ai.privacy scanner and profiles, download.py CLI, slide registry, 06-REVIEW WR-02/03/04/08
provides:
  - "wsi_ai.privacy._walk_payload fail-closed: Mapping (incl. MappingProxyType), list, tuple, set, frozenset, bytes/bytearray (UTF-8, errors=replace) and bytes/tuple keys inspected; None/bool/numbers (and 0-d numpy scalars) skipped; anything else raises TypeError('unscannable payload type <name>')"
  - "Broadened PATH_LIKE (same name and flags): label:/abs, [/abs], ../ and ./ relative paths, file://, $HOME/, %VAR%\\, ~user/, and data/ | tcga_nsclc/ | experiments/runs/ after any boundary or path separator"
  - "download.py stdout without GDC UUIDs: fetch --dry-run planned_slide_ids, prune planned/moved as counts"
  - "Slide registry stat-error log line carries the exception class only"
affects: [07-04, 07-09, 07-10, 07-11, 07-20, phase-08, phase-10, phase-13, phase-14, phase-15, phase-16]

actuals:
  tokens: 4774
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "A leak scanner never reports clean for data it did not inspect: unknown types raise TypeError naming the type, never the content"
    - "Leaky or opaque mapping keys (bytes, tuple, frozenset) are rendered as *key<n> in every pointer"
    - "CLI tests route every successful invocation through one _ok() that scans stdout JSON with wsi_ai.privacy and rejects GDC_UUID, TCGA_BARCODE and .svs"

key-files:
  created: []
  modified:
    - src/ai/wsi_ai/privacy.py
    - src/ai/tests/test_privacy.py
    - experiments/tests/test_privacy_spikelib_parity.py
    - experiments/datasets/tcga_nsclc/download.py
    - experiments/tests/test_tcga_nsclc_download_cli.py
    - src/backend/app/services/slide_registry.py
    - src/backend/tests/test_registry.py

key-decisions:
  - "Pattern NAMES (PATH_LIKE, TCGA_BARCODE, GDC_UUID, INTERNAL_ID, PATIENT_KEY) are unchanged; the broadened PATH_LIKE is additive for Phase 13"
  - "The ~user/ home alternative requires a letter or underscore after ~, so prose such as '~3/4 of the slides' stays clean"
  - "The relative-parent alternative requires a further segment after ./ or ../, so '.../x' and 'e.g./' do not match"
  - "spikelib is not changed: the new path shapes are recorded in the parity SAMPLES table; file:// moves from spikelib-only to flagged-by-both"
  - "experiments/runs/ is now part of PATH_LIKE (both profiles), not only the committed profile's _RUNS_PATH, per the plan's WR-02 fix"
  - "prune keeps its per-directory record only in the git-ignored quarantine.json; stdout reports counts"

patterns-established:
  - "Fail-closed container dispatch (isinstance on collections.abc.Mapping / Set) instead of dict/list/tuple"
  - "Stdout privacy scan inside the shared _ok() test helper so a new CLI key cannot reintroduce an identifier unnoticed"

requirements-completed: [BAS-01]

coverage:
  - id: D1
    description: "scan_public_payload and scan_committed_json inspect every container type and raise TypeError for unknown types instead of reporting clean (WR-03)"
    requirement: BAS-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_privacy.py#test_walker_inspects_all_containers"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_privacy.py#test_walker_rejects_unknown_types"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_privacy.py#test_walker_decodes_invalid_utf8_with_replacement"
        status: pass
    human_judgment: false
  - id: D2
    description: "PATH_LIKE flags the twelve review path shapes and keeps legitimate text (LUAD/LUSC, 1/2, and/or, /api routes, ratios, TCGA acknowledgement and citation constants) clean (WR-02)"
    requirement: BAS-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_privacy.py#test_path_like_new_shapes"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_privacy.py#test_path_like_keeps_legit_text"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_privacy_spikelib_parity.py (SAMPLES rows)"
        status: pass
    human_judgment: false
  - id: D3
    description: "download.py fetch --dry-run and prune print counts and slide_ids, never GDC UUIDs; stdout scan finds no GDC_UUID or TCGA_BARCODE (WR-04)"
    requirement: BAS-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_tcga_nsclc_download_cli.py#test_fetch_dry_run_and_limit"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_tcga_nsclc_download_cli.py#test_status_and_prune_dry_run"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_tcga_nsclc_download_cli.py#test_download_cli_stdout_and_log_have_no_filenames"
        status: pass
    human_judgment: false
  - id: D4
    description: "Slide registry stat-error log line carries the exception class only, no file name and no path (WR-08)"
    requirement: BAS-01
    verification:
      - kind: unit
        ref: "src/backend/tests/test_registry.py#test_stat_error_log_has_no_file_name"
        status: pass
    human_judgment: false

duration: 20min
completed: 2026-10-15
status: complete
---

# Phase 7 Plan 05: Privacy scanner hardening Summary

**Fail-closed `wsi_ai.privacy` walker (Mapping/set/frozenset/bytes, TypeError on unknown types) with a broadened `PATH_LIKE`, a download CLI that prints slide_ids and counts instead of GDC UUIDs, and a slide-registry log line that names only the exception class**

## Performance

- **Duration:** about 20 min
- **Started:** 2026-10-15T08:58Z (approx.)
- **Completed:** 2026-10-15T09:19Z
- **Tasks:** 2 (Task 1 tracer, Task 2 TDD)
- **Files modified:** 7

## Accomplishments

- The scanner no longer reports "clean" for data it did not inspect. `MappingProxyType`, `set`, `frozenset`, `bytes`, `bytearray`, bytes dict keys and tuple dict keys are walked; any other non-scalar type (generator, `Path`, `object()`) raises `TypeError("unscannable payload type <name>")` with the type name only. Pointers never contain leaked text (a leaky or opaque key is `*key<n>`).
- `PATH_LIKE` now catches `../../data/raw/x`, `foo/data/raw/x`, `a/tcga_nsclc/slides/x`, `./data/x`, `path:/home/u/secret/x`, `error:/var/log/a`, `[/home/u/x/y]`, `<root>/data/raw`, `file:///home/u/a/b`, `~user/x/y`, `$HOME/x/y` and `%USERPROFILE%\x`, while `LUAD/LUSC`, `1/2`, `12/24`, `and/or`, `~3/4`, `/api/...` routes, `Held-out test: not yet evaluated`, `TCGA-LUAD`, `metadata/freeze_v1.json` and the acknowledgement and citation constants (inside `url_fields`) stay clean. Pattern names are unchanged.
- `download.py` no longer prints GDC file UUIDs, and the CLI test helper `_ok()` now scans every successful stdout with `wsi_ai.privacy`.
- The registry stat-error warning is `Cannot stat a slide file (<ExceptionClass>)`.

## Task Commits

1. **Task 1: Fail-closed walker and broadened PATH_LIKE** - `a383d3b` (feat, tracer; tests and implementation in one commit per the tracer protocol)
2. **Task 2: Download CLI and registry log (TDD)**
   - RED: `c5dda52` (test) - three CLI tests and the registry test failed as expected
   - GREEN: `890cd25` (feat)

**Plan metadata:** committed separately (docs: complete plan).

## Files Created/Modified

- `src/ai/wsi_ai/privacy.py` - fail-closed `_walk_payload` (+ `_is_scalar`, key tokenising), broadened `PATH_LIKE` built from `_B` / `_BS` boundary fragments, updated module docstring
- `src/ai/tests/test_privacy.py` - `test_path_like_new_shapes`, `test_path_like_keeps_legit_text`, `test_walker_inspects_all_containers`, `test_walker_decodes_invalid_utf8_with_replacement`, `test_walker_rejects_unknown_types`
- `experiments/tests/test_privacy_spikelib_parity.py` - SAMPLES rows for each new shape; `file_url` moved to flagged-by-both; difference-set assertions and docstring updated
- `experiments/datasets/tcga_nsclc/download.py` - `planned_slide_ids`, count-valued `planned`/`moved` for prune, docstring and `--dry-run` help text
- `experiments/tests/test_tcga_nsclc_download_cli.py` - stdout privacy-scan helper wired into `_ok()` and the failure-path tests; UUID-list assertions replaced
- `src/backend/app/services/slide_registry.py` - log line carries `type(exc).__name__` only
- `src/backend/tests/test_registry.py` - `test_stat_error_log_has_no_file_name`

## Decisions Made

See `key-decisions` above. The main judgement calls were narrowing `~user/` to a letter-initial name (so `~3/4` is not a path) and requiring a following segment for `./` and `../`, both recorded with regression strings in `test_path_like_keeps_legit_text`.

## Changed CLI stdout keys (for the Phase 6 runbook update in 07-20)

| Command | Before | After |
|---------|--------|-------|
| `download.py fetch --dry-run` | `planned` (count), `planned_ids` (list of GDC UUIDs), `planned_bytes` | `planned` (count), `planned_slide_ids` (sorted `slide_<16 hex>` list), `planned_bytes`; `planned_ids` removed |
| `download.py prune` | `planned`: list of GDC UUIDs, `moved`: list of GDC UUIDs | `planned`: integer count, `moved`: integer count (the dry-run note already quoted the count); per-directory record stays in the git-ignored `quarantine.json` |
| `download.py status`, `fetch` (non-dry-run) | unchanged | unchanged |

`06-17-SUMMARY.md` line 174 still describes `planned_ids`; it is a historical record and was left as is. `docs/dataset-tcga-nsclc.md` was not touched (07-20 owns the runbook).

## Newly flagged payloads

The broader patterns newly flagged no existing payload: the `src/ai` (1269 passed, 1 skipped), `src/backend` (161 passed) and `experiments` (320 passed) suites are green with no producer fixed and no pattern narrowed beyond the two designed narrowings above. The existing committed benchmark JSON scan (`test_existing_committed_benchmarks_pass_committed_scan`), the model-card scan, `public_dataset_summary` and the cohort_batch checks all still pass. No caller in `src/` passes an object type the fail-closed walker now rejects (callers: `cohort_batch`, `tcga_nsclc.public_dataset_summary`, `model_card`).

## Deviations from Plan

None - plan executed exactly as written. Two small additions inside the plan's intent: the walker also skips 0-d numpy scalars (so `numpy.bool_`, which is not a registered `numbers.Number`, does not trip the new TypeError), and the `--dry-run` argparse help text was reworded to say it reports counts and slide_ids.

**Total deviations:** 0 auto-fixed.
**Impact on plan:** none.

## Issues Encountered

- `pytest -q` with the repo's `addopts` suppresses the final summary line, so the totals above were read with `-o addopts=""`.
- Task 1 is `type="tracer"`, not `tdd="true"`: tests and implementation were committed together; the interactive tracer feedback checkpoint was not raised because the orchestrator runs in auto mode and the tracer `<verify>` was re-run green (privacy, parity, full src/ai, backend).

## Known Stubs

None.

## Threat Flags

None. The plan's threats T-07-08 (walker), T-07-09 (PATH_LIKE gaps), T-07-10 (download stdout, = T-06-64) and T-07-11 (registry log, = T-06-66) are mitigated; STATE.md's Phase 7 privacy blocker (06-REVIEW WR-02/03/04/08) is cleared.

## User Setup Required

None - no external service configuration required. Restart the backend so the slide registry picks up the new log line (already required by the existing STATE note).

## Next Phase Readiness

- `redact_error`, registry checks, the model card and API scans (D-05, D-08, D-30, D-35) can rely on a scanner that fails closed.
- 07-20 must update the Phase 6 runbook with the stdout key changes listed above.
- Phase 13 hashes `privacy.py`; its pin has to be taken from this version (pattern names unchanged).

## Self-Check: PASSED

- `src/ai/wsi_ai/privacy.py`, `experiments/datasets/tcga_nsclc/download.py`, `src/backend/app/services/slide_registry.py` and the four test files exist and carry the changes.
- Commits `a383d3b`, `c5dda52`, `890cd25` exist on `planning/v1-clinicgraphrag`.
- Acceptance criteria: `grep "unscannable payload type"` prints 1 line; 5 pattern names unchanged; no `planned_ids` in `download.py`; no `path.name` in a logger call in `slide_registry.py`.
- Verification: all three Python suites green (src/ai 1269 passed / 1 skipped, backend 161 passed, experiments 320 passed).

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-15*
