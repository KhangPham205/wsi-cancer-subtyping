---
phase: 18-hardening-packaging-final-documentation
plan: 05
subsystem: maintenance
tags: [maintenance, prune-tmp, du, h-5, d-16, u-8, flock, symlink-safety, torch-free]

requires:
  - phase: 18-03
    provides: committed-JSON privacy profile (the du --json file keeps to $DATA_ROOT-relative paths)
  - phase: 05-04
    provides: wsi_ai.runtime.filelock.FileLock and the feature-cache .tmp-<feature_id>-<8hex> / .lock-<feature_id> naming
  - phase: 11-04
    provides: .tmp-idx_<16hex>-<8hex> staging dirs and the sibling .lock-idx_<16hex>
provides:
  - "python -m wsi_ai.maintenance prune-tmp --data-root DIR [--min-age-hours 24] [--apply] (dry run by default)"
  - "python -m wsi_ai.maintenance du --data-root DIR [--json PATH] (bytes per class, feature caches per encoder_id)"
  - "wsi_ai.maintenance: TMP_PATTERNS, DU_CLASSES, Candidate, lock_id, prune_candidates, prune_tmp, du, main"
affects: [18-docs, release-readme, operator-runbook]

actuals:
  tokens: 14000
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "lock probe on an EXISTING sibling lock file only (a missing file is free), so a dry run never creates files"
    - "re-resolve and re-judge each candidate immediately before removal (containment, symlink, age, lock)"
    - "usage errors as one JSON object on stderr, exit 2; failed removal exit 1; stdout is always one JSON object"

key-files:
  created:
    - src/ai/wsi_ai/maintenance.py
    - src/ai/tests/test_maintenance.py
  modified: []

key-decisions:
  - "Task 1 (approved at the tracer checkpoint): age is computed in the scan, so the action is skip_young or remove before Task 2 adds the lock probe, --apply and du"
  - "Task 1 (approved): age is the newest mtime of the candidate and its direct entries, because a writer appending inside a staging dir does not touch the directory mtime"
  - "Task 1 (approved): usage-error JSON goes to stderr and stdout stays empty, matching wsi_ai.release from 18-04"
  - "Task 1 (approved): the lock probe only touches an EXISTING sibling .lock-<id> via FileLock.try_acquire() and releases it at once; a missing lock file is free; a probe error or non-regular lock entry counts as held (skip_locked); .<name>.tmp-<8hex> temp files have no lock id and are age-gated only"
  - "Task 2: the lock is probed only for candidates that already passed the age gate, so a young candidate is always skip_young and never costs a probe"
  - "Task 2: --apply re-resolves every candidate before removal: relpath has no empty/./.. part, the name still matches the same allowlist kind, the parent chain must realpath to exactly <resolved root>/<parents> (a symlinked intermediate directory is refused even if it lands inside the root), the entry is lstat-checked as a non-symlink dir or regular file, and age and lock are re-judged; changed ones are reported as skipped_on_recheck"
  - "Task 2: a removal failure makes ok false and exits 1 with the stdout object (failed[] lists relpath and error); the plan only named exit 0 and 2, exit 1 is the added partial-failure code"
  - "Task 2: du never writes into the data root: --json must be absolute, in an existing directory and outside the resolved root; the file is written through a temp file and os.replace, with data_root replaced by $DATA_ROOT; stdout carries the absolute root and the json path"
  - "Task 2: du counts apparent file sizes, counts a symlink as the link itself and never follows it; anything on a tmp-named path is tmp_leftovers only; classes are the plan's list plus an other class so the classes always sum to total_bytes; a feature cache whose feature_manifest.json is missing or unreadable is grouped under encoder unknown"

patterns-established:
  - "Destructive operator CLI shape: allowlist regex, dry run default, age gate, lock gate, resolved-path containment, re-check at the moment of removal, tested against symlinks"

requirements-completed: [DOC-01]

coverage:
  - id: D1
    description: "prune-tmp lists exactly the two D-16 tmp name patterns (feature-cache and Phase 11 staging dirs, patch-manifest and checkpoint temp files) and never look-alikes, normal dirs or the U-8 slide dir; a dry run writes nothing"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_maintenance.py#test_prune_tmp_dry_run_lists_only_tmp_patterns"
        status: pass
      - kind: other
        ref: "python -m wsi_ai.maintenance prune-tmp --data-root <synthetic root> (JSON ok true, apply false); relative --data-root exits 2"
        status: pass
    human_judgment: false
  - id: D2
    description: "candidates younger than --min-age-hours or whose sibling .lock-<id> is held are skipped; the probe creates no lock file; an in-progress write inside a staging dir keeps it young"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_maintenance.py#test_prune_tmp_skips_young_and_locked"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_maintenance.py#test_prune_tmp_age_follows_newest_entry_inside_a_staging_dir"
        status: pass
    human_judgment: false
  - id: D3
    description: "--apply removes only stale, unlocked, allowlisted entries, leaves every other byte identical, and re-checks age, lock and resolved containment immediately before each removal"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_maintenance.py#test_prune_tmp_apply_removes_only_candidates"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_maintenance.py#test_prune_tmp_apply_rechecks_age_and_lock_before_removing"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_maintenance.py#test_prune_tmp_apply_refuses_a_path_that_left_the_data_root"
        status: pass
    human_judgment: false
  - id: D4
    description: "symlinks are never candidates, never descended and never followed by removal; targets outside the root survive"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_maintenance.py#test_prune_tmp_never_follows_symlinks"
        status: pass
    human_judgment: false
  - id: D5
    description: "du reports bytes per class with feature caches grouped by manifest encoder_id and tmp leftovers apart; --json holds $DATA_ROOT-relative paths only and is refused inside the data root"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_maintenance.py#test_du_reports_classes"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_maintenance.py#test_du_cli_writes_relative_json_and_refuses_unsafe_targets"
        status: pass
    human_judgment: false
  - id: D6
    description: "the module is torch-free: a fresh interpreter importing it loads only the standard library and wsi_ai"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_maintenance.py#test_maintenance_imports_no_torch"
        status: pass
    human_judgment: false
  - id: D7
    description: "behaviour on the real data/ tree (real slides, features, checkpoints, indexes) was not exercised: every run used synthetic roots by design, so the real layout assumptions behind the du classes are unconfirmed there"
    requirement: DOC-01
    verification: []
    human_judgment: true
    rationale: "Running du or prune-tmp against the irreplaceable real data root was deliberately not done; an operator should run a read-only du (and a dry-run prune-tmp) there once before relying on the class split"

duration: 28min
completed: 2026-10-23
status: complete
---

# Phase 18 Plan 05: Disk report and tmp cleanup Summary

**Torch-free `python -m wsi_ai.maintenance` with `du` (bytes per data class, feature caches per manifest encoder_id) and a dry-run-by-default `prune-tmp` that only removes stale, unlocked, allowlisted `.tmp-*` leftovers after re-checking containment, symlinks, age and flock at the moment of removal.**

## Performance

- **Duration:** about 28 min including the tracer checkpoint pause (Task 1 commit 15:43 +07, Task 2 commit 15:49 +07; the plan started around 15:37 +07)
- **Started:** 2026-10-23T08:37:00Z (approximate, from the 18-04 summary commit time)
- **Completed:** 2026-10-23T08:50:00Z
- **Tasks:** 2 (1 tracer, 1 auto)
- **Files modified:** 2 (both created)

## Accomplishments

- `prune-tmp`: exact D-16 name allowlist (`^\.tmp-.+-[0-9a-f]{8}$`, `^\..+\.tmp-[0-9a-f]{8}$`, `fullmatch`), age gate on the newest mtime inside the entry, non-blocking flock probe of the sibling `.lock-<id>`, `--apply` removal with a fresh resolved-path containment and symlink check, JSON on stdout with `removed`, `skipped_on_recheck`, `failed`, `counts`, `unreadable`.
- `du`: twelve classes (raw slides, manifests, feature caches, inference results, assistant, indexes, encoders, checkpoints, job logs, knowledge raw, tmp leftovers, other) that sum to `total_bytes`; feature caches also split per `encoder_id` read from `feature_manifest.json` (JSON only, never the arrays); `--json PATH` writes a `$DATA_ROOT`-relative report outside the data root.
- 15 tests in `test_maintenance.py` including the six CONTEXT names; ruff F,B clean; the Task 1 and Task 2 verify chains pass.

## Task Commits

1. **Task 1 (tracer): prune-tmp dry run end to end through the CLI** - `c12a4e1` (feat)
2. **Task 2: age and lock skips, --apply, symlink safety, du classes** - `4b30a73` (feat)

**Plan metadata:** the SUMMARY commit that follows (docs). STATE.md, ROADMAP.md and REQUIREMENTS.md are written by the orchestrator after the wave.

## Files Created/Modified

- `src/ai/wsi_ai/maintenance.py` - `TMP_PATTERNS`, `DU_CLASSES`, `Candidate`, `lock_id`, `prune_candidates`, `prune_tmp`, `du`, `main` (380 lines of change in Task 2)
- `src/ai/tests/test_maintenance.py` - 15 tests; every one builds a synthetic root under `tmp_path`

## Decisions Made

See `key-decisions` in the frontmatter. In short: the four tracer decisions the user approved are kept unchanged, and Task 2 added the lock-after-age order, the strict parent-chain containment check with a re-judge before every removal, exit code 1 for a failed removal, and the du report rules (outside the root, `$DATA_ROOT`, apparent sizes, an `other` class, `unknown` encoder).

## Deviations from Plan

None - plan executed exactly as written. Two additions beyond the plan text are design choices inside Task 2's scope, not fixes: the exit code 1 for a partial `--apply` failure and the re-check before removal (both recorded in key-decisions); the plan's `<files>` list was not exceeded.

**Total deviations:** 0 auto-fixed.

## Issues Encountered

- One test of mine miscounted feature-cache bytes (a `set` of manifest sizes collapsed equal sizes); fixed in the test before the Task 2 commit, no code change. No other problems.
- The repo's pytest config hides the totals line; the 15-test pass was confirmed with `-o addopts=""` (`15 passed`).

## Data safety

Nothing under the real `data/` directory was read, listed, pruned or modified. The only CLI end-to-end runs that deleted anything used a `mktemp -d` root under the scratchpad (removed afterwards) or pytest `tmp_path` roots.

## Known Stubs

None.

## Threat Flags

None. The new filesystem-delete surface is exactly the one the plan's threat model covers (T-18-05-01, -02, -03), each with a test: containment and symlink tests, young/locked/re-check tests, and the `$DATA_ROOT` JSON test.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- H-5 (D-16) is complete; the operator documentation plan can cite both subcommands and their JSON shape.
- Before relying on the class split on real data, run a read-only `du` (and a dry-run `prune-tmp`) once against the real data root (coverage item D7). `--apply` on the default root deletes real leftovers, so pass `--data-root` explicitly.
- The post-wave five-suite gate stays with the orchestrator; no other suite was run here.

## Self-Check: PASSED

- `src/ai/wsi_ai/maintenance.py` and `src/ai/tests/test_maintenance.py` exist on disk.
- Commits `c12a4e1` and `4b30a73` are in `git log`.
- Plan `<verification>` (`pytest -q tests/test_maintenance.py`) passes: 15 tests; the six CONTEXT test names are collected; `grep -c 'follow_symlinks=False'` returns 6; ruff F,B with B008 ignored reports no findings on both files.

---
*Phase: 18-hardening-packaging-final-documentation*
*Completed: 2026-10-23*
