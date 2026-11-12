---
phase: 19-pathology-encoder-shared-context-mil-base
plan: 01
subsystem: ai
tags: [coords, grid, torch-free, numpy, context-mil, phase19]

# Dependency graph
requires:
  - phase: 19-pathology-encoder-shared-context-mil-base
    provides: 19-CONTEXT.md decisions D1-D12 and the 19-S1 draft contract (D4, D11, Q1-Q7 defaults signed by HungPham-VNU)
provides:
  - "Torch-free models/coords.py: grid_coords plus coords_for_cache (D4)"
  - "tests/test_grid_coords.py: 15 green tests incl. loader error paths and the D11 torch-free seam (D12-grid)"
affects: [19-S2a, 19-S2b, phase20-mixers]

# Actuals (#2632)
actuals:
  tokens: 3377
  tasks: 2
  commits: 2
plan_head_before: 0a560d4ab80d667616e02b50f412a513c57579ac
plan_head_after: 610e61ab6660e7f53a57bee6c1a49bd9a6cb477f

# Tech tracking
tech-stack:
  added: []
  patterns: ["torch-free numpy-only helper with subprocess import-guard test (D11 seam)"]

key-files:
  created:
    - src/ai/wsi_ai/models/coords.py
    - src/ai/tests/test_grid_coords.py
  modified: []

key-decisions:
  - "coords_for_cache refuses (never defaults) a missing/non-positive manifest stride (T-19-01-01)"
  - "Non-integer cells and duplicate cells raise CoordinateGridError, never rounded or deduplicated (T-19-01-02)"
  - "module stays numpy-only; torch-free proven by a clean-interpreter subprocess test (D11 seam)"

patterns-established:
  - "Grid cells are (row, col) relative to the bag minimum, returned as int64 [N, 2]"
  - "Frozen feature_store.py is read-only: coords use load_patch_table() plus the manifest stride"

requirements-completed: [CTX-02]

# Coverage metadata (#1602)
coverage:
  - id: D1
    description: "Torch-free models/coords.py with CoordinateGridError, grid_coords and coords_for_cache per D4"
    requirement: CTX-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_grid_coords.py (exact lattice, error paths, loader, torch-free)"
        status: pass
    human_judgment: false
  - id: D2
    description: "tests/test_grid_coords.py: 15 tests covering D4 exactness, loader errors and the D11 torch-free seam"
    requirement: CTX-02
    verification:
      - kind: unit
        ref: "pytest tests/test_grid_coords.py -q → 15 passed"
        status: pass
    human_judgment: false

# Metrics
duration: 8min
completed: 2026-11-12
status: complete
---

# Phase 19 Plan 01: Torch-free grid coordinates Summary

**Torch-free `grid_coords` plus manifest-stride loader with 15 green tests, no frozen-file edit.**

## Performance

- **Duration:** 8 min
- **Started:** 2026-11-12T15:58:44Z
- **Completed:** 2026-11-12T16:06:33Z
- **Tasks:** 2
- **Files modified:** 2 (both created)

## Accomplishments

- `src/ai/wsi_ai/models/coords.py` (D4): `CoordinateGridError`, `grid_coords` mapping level-0 patch origins to int64 `(row, col)` cells relative to the bag minimum, and `coords_for_cache` reading the patch table via `FeatureCacheEntry.load_patch_table()` plus `stride_x`/`stride_y` from `source_patch_manifest.extraction_config`. Numpy only; `feature_store.py` untouched.
- `src/ai/tests/test_grid_coords.py` (D4, D12-grid): 15 tests, all passing — exact integer lattice, bag-minimum-relative cells, non-integer and duplicate error paths, single-patch `[[0, 0]]`, synthetic `FeatureCacheEntry` loader success, missing/zero/negative/None stride refusals, and a clean-interpreter torch-free import test (D11 seam).
- V0/V4 behaviour unchanged by construction: the diff against the base is exactly the two new files; no call-site change, no frozen-file edit.

## Task Commits

Each task was committed atomically:

1. **Task 1: torch-free models/coords.py (D4)** - `8590d8d` (feat)
2. **Task 2: grid_coords tests incl. loader errors (D4, D12-grid)** - `610e61a` (test)

**Plan metadata:** follows in the docs commit after STATE/ROADMAP updates.

## Files Created/Modified

- `src/ai/wsi_ai/models/coords.py` - grid helper (D4), numpy-only, torch-free
- `src/ai/tests/test_grid_coords.py` - 15 synthetic-only tests, no cohort data

## Decisions Made

- `coords_for_cache` refuses (never defaults) a missing or non-positive manifest stride (T-19-01-01); it does not fall back to the footprint even though `stride_x/y` may be `None` in extraction configs.
- Non-integer cells and duplicate cells raise `CoordinateGridError`, never rounded or deduplicated (T-19-01-02).
- The D11 torch-free seam is a clean-interpreter subprocess test plus a no-`torch`-import source assertion, matching the repo's existing import-guard pattern.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Docstring prose tripped the new torch-free source assertion**
- **Found during:** Task 2 (grid_coords tests)
- **Issue:** The new `test_coords_source_has_no_torch_import` assertion matched the Task 1 docstring sentence "must never import torch" (English prose, not an import).
- **Fix:** Reworded the docstring to "must stay free of the deep-learning stack" — no code change.
- **Files modified:** src/ai/wsi_ai/models/coords.py
- **Verification:** `pytest tests/test_grid_coords.py -q` → 15 passed.
- **Committed in:** 610e61a (Task 2 commit)

---

**Total deviations:** 1 auto-fixed (1 wording fix, no behaviour change)
**Impact on plan:** None — the module API and semantics are exactly as planned.

## Issues Encountered

- Plan Task 1's `<verify>` names `tests/test_grid_coords.py`, which is created in Task 2; Task 1 was verified with a direct `grid_coords` sanity script (lattice, errors, offset origin, torch-free) before commit, and the full suite passed after Task 2. No plan change needed.
- `git status` shows pre-existing untracked files (`.planning/BAO-CAO-*.vi.md`, `.planning/HANDOFF-*.md`, `docs/bao-cao-*.md`, `docs/diagrams/`, `rag-data.tgz`) that were already present at the base commit `0a560d4` before execution. They were left untouched and unstaged (never `git add -A`); `rag-data.tgz` in particular was never committed per the repo rules.
- `python -m wsi_ai.release check --release experiments/configs/release_v1.yaml` (orchestrator-requested record run) returns `ok: false` with issues: `rcfg/gcfg: unavailable ... (llm_unavailable)` and four `weights ... unavailable` lines (the V0/V4 checkpoints and model cards are absent on this host, which holds no cohort or trained models). Check 2 (live Ollama identity) is therefore recorded as **deferred: Ollama unreachable** — the release check is not green and is not claimed green. No frozen file was touched, so no `freeze` was needed.
- No checkpoints fired (autonomous plan, 2 tasks); no frozen-file edit, so the ADR-72 D10(c) approval line does not apply. Standing sign-off instruction noted; nothing required a signature.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- D4 helper and its D12-grid tests are ready for 19-S2a coordinate plumbing (`bag_dataset.py`, trainer/predictor) and the 19-S2b contract suite.
- CTX-02 is a multi-plan requirement (this plan delivers its D4 slice); the REQUIREMENTS.md mark-complete follows the shared-ID gate below.
- Ready for 19-02.

## Self-Check: PASSED

- `src/ai/wsi_ai/models/coords.py` FOUND; `src/ai/tests/test_grid_coords.py` FOUND.
- Commits `8590d8d`, `610e61a` are ancestors of HEAD (measured `rev-list --count plan_head_before..HEAD` = 2).
- Plan `<verification>`: `pytest tests/test_grid_coords.py -q` exits 0 (15 passed); working tree carries no modifications — only the two committed files plus the pre-existing untracked files noted above.

---
*Phase: 19-pathology-encoder-shared-context-mil-base*
*Completed: 2026-11-12*
