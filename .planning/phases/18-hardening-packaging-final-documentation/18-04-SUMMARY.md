---
phase: 18-hardening-packaging-final-documentation
plan: 04
subsystem: release-freeze
tags: [release-freeze, frozen-tree, d-02, d-03, adr-b, user-decision-6, r-29, torch-free]

requires:
  - phase: 18-03
    provides: committed-JSON privacy profile and registered schemas used by load_release
  - phase: 16-02
    provides: evaluated model cards (model_cards/<model_id>.after.json) read by the evaluated-weights probe
  - phase: 11
    provides: wsi_ai.knowledge.index_files.read_active_index used by the active-index probe
provides:
  - "src/ai/wsi_ai/release.py: torch-free D-02/D-03 release-freeze library and the check/freeze CLI"
  - "DEFAULT_FROZEN_PATTERNS covering the D-03 minimum, RULESET_FILES, ROUTER_FILES and every version-pinned knowledge source"
  - "ReleaseProbes seam with default_probes that report 'unavailable (owner <plan>)' instead of guessing"
  - "freeze_release (rewrites only the frozen_tree block, appends history) and write_demo_block (role labels + sha256 only)"
affects: [18-21 release_v1.yaml creation and real freeze, 18-27 demo block, any later edit to a frozen file]

actuals:
  tokens: 20500
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "git ls-files lister seam intersected with an own segment-aware glob matcher"
    - "text-level top-level-block rewrite so a freeze or demo write leaves every other byte of the YAML intact"
    - "injectable probe dataclass whose default raises ProbeUnavailable(owner, detail) and is reported as an issue"

key-files:
  created:
    - src/ai/wsi_ai/release.py
    - src/ai/tests/test_release.py
  modified: []

key-decisions:
  - "Task 1 (approved at the tracer checkpoint): own segment-aware glob matcher instead of Path.glob (trailing ** = every file below the prefix, a ** segment = zero or more directories, * ? [...] stay within one segment; repo-relative POSIX patterns only)"
  - "Task 1 (approved): frozen_tree.files is a YAML list of {path, sha256} mappings; FrozenTree.files is a tuple of tuples"
  - "Task 1 (approved): model_weights_sha256 must be non-empty and include deployed_model_id; load_release is strict (exact key sets) with demo optional and defaulting to {}"
  - "Task 1 (approved): exit 2 for a bad release file, an unreadable file or a non-git root; exit 1 only when check ran and found issues"
  - "Task 1 (approved): the torch-free test allow-lists cython_runtime and sitecustomize"
  - "Task 2: the default fingerprint probe calls a no-argument rag_run.live_fingerprints() (RAG_RUN_LIVE_FINGERPRINTS) and reports unavailable (owner 17-05/17-08) when rag_run, that function, or a usable return value is missing; no payload is ever re-assembled here"
  - "Task 2: registry weights sha256 is the checkpoint.json weights_sha256 (the value load_checkpoint verifies against the weights file), the evaluated sha256 is model.weights_sha256 of experiments/runs/<test_run_id>/model_cards/<id>.after.json with test_run_id read from the registered card's evaluated held_out_test block"
  - "Task 2: check_release with probes=None uses default_probes, so a fixture-only call reports unavailable issues; tests and main(argv, probes=, lister=) inject stub probes"
  - "Task 2: freeze and write_demo_block replace only their own top-level block of the file text and re-parse the result against the expected Release before the atomic replace"
  - "Task 2: demo block is complete or empty (roles, slide_ids_sha256, languages); role labels and languages are pattern-checked, then scanned with assert_committed_json_clean, so a slide id, barcode or absolute path is refused"
  - "Task 2: DEFAULT_FROZEN_PATTERNS adds experiments/configs/heldout_eval.yaml (the Phase 16 evaluated protocol) and src/ai/wsi_ai/knowledge/payload.py (PAYLOAD_SCHEMA is pinned in version_pins.json without a file path) beyond the plan's list, plus eval_rag_v1.yaml from the D-03 minimum list"

patterns-established:
  - "Probe seam: a fact that does not exist yet is an issue naming its owner plan, never a default (D-01, T-18-04-04)"
  - "Frozen-tree candidates come from git ls-files, so a clone of the same commit hashes identically"

requirements-completed: [DOC-01]

coverage:
  - id: D1
    description: "compute_frozen_tree hashes git-tracked, regular, non-symlink files matched by patterns (sha256-tree/1), order-independent and path-sensitive, ignoring untracked/ignored files and __pycache__"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_release.py#test_frozen_tree_is_order_independent_and_path_sensitive"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_release.py#test_frozen_tree_ignores_untracked_and_ignored_files"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_release.py#test_frozen_tree_clone_hashes_like_the_main_checkout"
        status: pass
    human_judgment: false
  - id: D2
    description: "check_release runs the three D-03 checks (frozen tree naming each changed file, rcfg/gcfg recomputation, pipeline version / index / registry == evaluated == release weights) through an injectable probe seam"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_release.py#test_check_release_reports_changed_file"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_release.py#test_check_release_fingerprint_drift_reported"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_release.py#test_check_release_weights_mismatch_reported"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_release.py#test_check_release_with_default_probes_never_guesses"
        status: pass
    human_judgment: false
  - id: D3
    description: "CLI python -m wsi_ai.release check/freeze with exit 0 ok, 1 issues, 2 usage or invalid input, one JSON object per run"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_release.py#test_cli_check_exit_codes"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_release.py#test_cli_freeze_exit_codes"
        status: pass
      - kind: other
        ref: "python -m wsi_ai.release check --release /nonexistent.yaml -> exit 2"
        status: pass
    human_judgment: false
  - id: D4
    description: "freeze rewrites only frozen_tree and appends {at, reason}; write_demo_block changes only the demo block and never holds a slide id (user decision 6)"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_release.py#test_freeze_rewrites_only_frozen_tree_and_appends_history"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_release.py#test_write_demo_block_has_no_slide_ids"
        status: pass
    human_judgment: false
  - id: D5
    description: "DEFAULT_FROZEN_PATTERNS cover the D-03 minimum, every RULESET_FILES/ROUTER_FILES path and every path pinned by version_pins.json, and match the real tracked tree"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_release.py#test_default_patterns_cover_ruleset_and_router_files"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_release.py#test_default_patterns_match_the_real_tracked_tree"
        status: pass
    human_judgment: false
  - id: D6
    description: "release.py is torch-free and the release YAML hygiene (no absolute path, barcode or internal id) holds"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_release.py#test_release_module_imports_no_torch"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_release.py#test_release_yaml_has_no_absolute_paths_or_barcodes"
        status: pass
    human_judgment: false
  - id: D7
    description: "The default fingerprint probe is contract-only: Phase 17 rag_run is not on this branch, so check 2 on the real tree reports 'unavailable (owner 17-05/17-08)' until 17-08 ships and 18-21 confirms the entry-point name"
    requirement: DOC-01
    verification: []
    human_judgment: true
    rationale: "Phase 17 plan 17-08 has not been executed; whether rag_run exposes live_fingerprints() with the assumed return shape can only be judged against 17-08-SUMMARY in 18-21"

duration: 9min (continuation; Task 1 recorded in its own commit)
completed: 2026-10-23
status: complete
---

# Phase 18 Plan 04: Release-freeze library Summary

**Torch-free `wsi_ai.release`: a git-tracked frozen-tree sha256 with changed-file naming, a probe-seamed three-part D-03 check, `freeze --reason` that rewrites only `frozen_tree`, a hash-only demo block, and default patterns covering every identity-bearing file.**

## Performance

- **Duration:** 9 min for this continuation (Task 2 and SUMMARY); Task 1 was executed and committed in the earlier run
- **Started (continuation):** 2026-10-23T08:30:02Z
- **Completed:** 2026-10-23T08:37Z
- **Tasks:** 2 (Task 1 tracer, Task 2 auto)
- **Files modified:** 2 (both created in Task 1, extended in Task 2)

## Accomplishments

- `compute_frozen_tree` over `git ls-files -z` intersected with the patterns (D-03, `sha256-tree/1`): untracked, ignored and `__pycache__` files never change the hash, and a clone of the same commit hashes identically.
- `check_release` runs all three D-03 checks. Item 1 names each added, removed or changed relpath. Item 2 compares `rcfg_`/`gcfg_` with Phase 17's recomputation. Item 3 compares the pipeline version, the active index and, per model, registry sha256 == Phase 16 evaluated sha256 == release (R-29). Every external fact comes through `ReleaseProbes`; the defaults report `unavailable (owner <plan>)` as an issue.
- `freeze_release` and `python -m wsi_ai.release freeze --release PATH --reason TEXT` rewrite only the `frozen_tree` block and append `{at, reason}`; a text-level block replacement keeps every other byte (comments included) unchanged.
- `write_demo_block` and `slide_ids_sha256` implement user decision 6: role labels, the sha256 of the sorted slide ids and languages only.
- `DEFAULT_FROZEN_PATTERNS` (47 patterns) cover the D-03 minimum list, every `RULESET_FILES`/`ROUTER_FILES` path, the research ledger, the identity-bearing modules and every source pinned by `version_pins.json`; on the real tree they select 99 tracked files.
- 81 collected tests (80 pass, 1 skip with reason "release_v1.yaml absent; created by 18-21").

## Task Commits

1. **Task 1: frozen tree, release model and the check CLI over a fixture repository** - `3c83eca` (feat, tracer, approved at the checkpoint)
2. **Task 2: checks 2 and 3 through probes, freeze, demo block, default patterns, YAML hygiene** - `c136706` (feat)

**Plan metadata:** the SUMMARY commit (docs(18-04)); STATE.md, ROADMAP.md and REQUIREMENTS.md are updated centrally by the orchestrator.

## Files Created/Modified

- `src/ai/wsi_ai/release.py` - release model, glob matcher, frozen tree, load/dump, probes, checks, freeze, demo block, CLI
- `src/ai/tests/test_release.py` - fixture-repository tests for every D-03 behaviour (81 collected)

## Decisions Made

See `key-decisions`. The Task 1 decisions were approved by the user at the tracer checkpoint. The Task 2 decisions were taken inside the plan's scope; the two to review are the assumed `live_fingerprints()` entry point (D7 above) and the two patterns added beyond the plan's list.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Phase 17 `rag_run` is not on this branch**
- **Found during:** Task 2 (default probes)
- **Issue:** `wsi_ai.evaluation.rag_run` (`rcfg_payload`, `gcfg_payload`, `check_drift`) does not exist because 17-08 has not been executed, and its function signatures are not specified in the plan, so no live fingerprint call can be written against a real interface.
- **Fix:** The default fingerprint probe imports `rag_run` lazily and calls a no-argument `live_fingerprints()` named by `RAG_RUN_LIVE_FINGERPRINTS`; an ImportError, a missing function or an unusable return value becomes `unavailable (owner 17-05/17-08)`. Nothing is re-assembled and no Phase 17 file was created or edited. The three states (absent, no entry point, entry point with the accepted shapes) are tested with fake modules, and the absent state with `check_release` end to end.
- **Files modified:** `src/ai/wsi_ai/release.py`, `src/ai/tests/test_release.py`
- **Verification:** `test_default_probes_report_unavailable_with_the_owner`, `test_default_fingerprint_probe_uses_the_phase17_entry_point_only`, `test_check_release_with_default_probes_never_guesses`
- **Committed in:** `c136706`

**2. [Rule 1 - Bug, test harness] Task 1 tests called `check_release`/`main` without probes**
- **Found during:** Task 2 (checks 2 and 3 became active)
- **Issue:** Task 1's tests ran item 1 only. With checks 2 and 3 on, a probe-less call on a fixture repo correctly reports unavailable artefacts.
- **Fix:** Added an `ok_probes(release)` stub helper and `main(argv, *, probes=None, lister=None)`; the Task 1 tests pass stub probes and keep their meaning.
- **Files modified:** `src/ai/tests/test_release.py`, `src/ai/wsi_ai/release.py`
- **Verification:** all Task 1 tests still pass unchanged in intent
- **Committed in:** `c136706`

**Additions beyond the plan's pattern list (D-03 discretion):** `experiments/configs/heldout_eval.yaml`, `src/ai/wsi_ai/knowledge/payload.py` and `experiments/configs/eval_rag_v1.yaml` (named in the D-03 minimum list; it matches nothing until it exists).

---

**Total deviations:** 2 auto-fixed (1 blocking, 1 test-harness), 1 discretionary pattern addition
**Impact on plan:** No scope creep and no Phase 17 file touched. Check 2 cannot be proven against real values until 17-08 ships.

## Issues Encountered

- The `default_probes(repo_root)` signature of the plan keeps `repo_root` positional but unused (data directories resolve through `wsi_ai.runtime.paths`, R-25); the keyword overrides `models_dir_path`, `indexes_dir_path`, `runs_dir_path` exist for tests.
- Registry weights are read from `checkpoint.json` (`weights_sha256`), not rehashed from the weight file; `load_checkpoint` already verifies file against contract on load.
- Not done by this executor: the optional `gsd windows append` ledger entry for the contract-only fingerprint probe (D7) was skipped under the shared-checkout rules (it writes `.planning/WINDOWS.md`, not a file of this plan). The orchestrator may record it: kind `stub`, file `src/ai/wsi_ai/release.py`, "default fingerprint probe contract-only until 17-08 (owner 17-08)".

## Known Stubs

- `src/ai/wsi_ai/release.py` (`default_probes.fingerprints`): contract-only adapter for Phase 17 `rag_run.live_fingerprints()`; reports `unavailable (owner 17-05/17-08)` until 17-08 exists. 18-21 must confirm the entry-point name and return shape against 17-08-SUMMARY before the real freeze. This is intentional and tracked by D7; it does not prevent this plan's goal (the library, the CLI and every check proven on fixtures).

## Threat Flags

None. `release.py` adds no network endpoint or auth path. The one new file read, `experiments/runs/<test_run_id>/model_cards/<id>.after.json`, is built from a pattern-checked run id and model id (no traversal) and its error text never echoes a path.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 18-21 can build `experiments/configs/release_v1.yaml` with `compute_frozen_tree(repo, DEFAULT_FROZEN_PATTERNS)`, `FrozenTreeRecord` and `dump_release`, then run `python -m wsi_ai.release check`; `test_frozen_tree_matches_release` and the real-file branch of the hygiene test activate automatically once the file exists.
- 18-21 requires a clean working tree before freezing (D-03) and must resolve the D7 entry-point question first.
- 18-27 writes the demo block with `slide_ids_sha256(...)` and `write_demo_block(...)`.

## Self-Check: PASSED

- `src/ai/wsi_ai/release.py` and `src/ai/tests/test_release.py` exist; commits `3c83eca` and `c136706` exist.
- Plan verification `pytest -q tests/test_release.py`: 80 passed, 1 skipped ("release_v1.yaml absent; created by 18-21"); `ruff check --isolated --select F,B --ignore B008` clean on both files.
- Task 2 acceptance commands all exit 0 (DEFAULT_FROZEN_PATTERNS contain `safety/engine.py` and `eval_protocol_rag.frozen.json`; the real-tree frozen set contains chunking.py, kg.py, selection.py, index_build.py); Task 1 acceptance (`check --release /nonexistent.yaml` exits 2) holds.

---
*Phase: 18-hardening-packaging-final-documentation*
*Completed: 2026-10-23*
