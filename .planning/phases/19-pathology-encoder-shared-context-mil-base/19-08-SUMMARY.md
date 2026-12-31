---
phase: 19-pathology-encoder-shared-context-mil-base
plan: 08
subsystem: ai
tags: [coords, level0-stride, bag-dataset, with-coords, context-mil, phase19]
requires:
  - phase: 19-pathology-encoder-shared-context-mil-base
    provides: 19-02 4-tuple training plumbing plus the 14-failure experiments signal and the 19-08 notebook prototype (old rule 0/120, new rule 120/120 on real dev manifests, strides 256-565 px)
provides:
  - "level0_stride_for_cache + coords_for_cache on the source patch manifest top-level stride (never extraction_config)"
  - "with_coords=False default (None) with opt-in exact/aligned coords; trainer None-safe; runner unchanged apart from one comment"
  - "12-file experiments subset green (322 passed) and src/ai full-suite evidence plus the K-04 patch_manifest.json note in 19-05-PLAN"
affects: [19-S2b, phase20-mixers, K-04]

actuals:
  tokens: 6858
  tasks: 3
  commits: 3
plan_head_before: b20f7c728f99799016eb87ad18c8254e76b39726
plan_head_after: da0770b3c8404a60067c8bba8ecc0c116934a328

tech-stack:
  added: []
  patterns: ["opt-in coords seam (with_coords=False default; level-0 stride read lazily only when asked)"]

key-files:
  created:
    - .planning/phases/19-pathology-encoder-shared-context-mil-base/19-08-SUMMARY.md
  modified:
    - src/ai/wsi_ai/models/coords.py
    - src/ai/wsi_ai/training/bag_dataset.py
    - src/ai/wsi_ai/training/trainer.py
    - src/ai/wsi_ai/training/runner.py
    - src/ai/tests/test_grid_coords.py
    - src/ai/tests/test_multipart_bags.py
    - src/ai/tests/test_training.py
    - src/ai/tests/test_training_runner.py
    - .planning/phases/19-pathology-encoder-shared-context-mil-base/19-05-PLAN.md

key-decisions:
  - "Level-0 stride comes only from the source patch manifest top-level stride {x, y} via source_patch_manifest.extraction_id; extraction_config.stride_x/y is never read (None on all 120 real dev manifests, output pixels when set)"
  - "Default datasets return coords None so v1 ABMIL/dual-path training never touches the stride; with_coords=True computes on part 0 and shares the max_instances keep indices"
  - "19-02 fixture stride_x/y additions reverted (patch_signature excludes stride); with_coords tests write the sibling patch_manifest.json instead"
  - "K-04 must ship each slide's <extraction_id>/patch_manifest.json next to features/ or with_coords=True cannot work (19-05-PLAN notebook_findings)"

requirements-completed: [CTX-02]

coverage:
  - id: D1
    description: "level0_stride_for_cache + coords_for_cache from the source patch manifest top-level stride; extraction_config ignored; all refusal paths raise CoordinateGridError with no slide/GDC id"
    requirement: CTX-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_grid_coords.py (30 passed: 507 grid with None extraction_config, 224 ignored, missing id/file/stride, non-positive/non-int refusals)"
        status: pass
    human_judgment: false
  - id: D2
    description: "FeatureBagDataset with_coords=False default (None) and opt-in exact/aligned coords; train_mil/evaluate_bags None-safe; runner default with one-line 19-S2b comment"
    requirement: CTX-02
    verification:
      - kind: unit
        ref: "pytest tests/test_grid_coords.py tests/test_abmil_identity_coords.py tests/test_multipart_bags.py tests/test_training.py tests/test_training_runner.py tests/test_runner_dual_path.py tests/test_dual_path.py -q → 116 passed"
        status: pass
    human_judgment: false
  - id: D3
    description: "12-file experiments subset green, full src/ai suite at known-env-only failures, K-04 patch_manifest.json note recorded"
    requirement: CTX-02
    verification:
      - kind: integration
        ref: "experiments 12-file subset (HDF5_USE_FILE_LOCKING=FALSE): 322 passed, 2 skipped; src/ai full suite: 5567 passed, 2 failed (timm + wsi-ai metadata), 20 skipped, 14 deselected; grep patch_manifest.json 19-05-PLAN.md"
        status: pass
    human_judgment: false

duration: 2h04m
completed: 2026-11-12
status: complete
---

# Phase 19 Plan 08: Level-0 stride gap closure Summary

**Grid cells from the source patch manifest top-level stride with opt-in coords, unblocking the 14 failing experiments tests.**

## Performance

- **Duration:** 2h04m (dominated by the 60 min experiments subset + 9 min src/ai suite)
- **Started:** 2026-11-12T20:08:08Z
- **Completed:** 2026-11-12T22:12:26Z
- **Tasks:** 3
- **Files modified:** 9 (4 production, 4 test, 1 plan)

## Accomplishments

- `level0_stride_for_cache(entry)` reads `source_patch_manifest.extraction_id`, locates `entry.directory.parent.parent / extraction_id / patch_manifest.json`, returns top-level `stride {x, y}` as positive ints; missing id/file/stride (None, non-positive, non-int, missing x/y) raises `CoordinateGridError` naming the gap with no slide/GDC id. `coords_for_cache` uses it and never reads `extraction_config`. Numpy/stdlib only (D11).
- `FeatureBagDataset(..., with_coords=False)` stays a 4-tuple `(emb, coords, label, slide_id)` with `coords=None` by default; `with_coords=True` computes via `coords_for_cache` on part 0 and subsamples with the same `keep` indices. `train_mil`/`evaluate_bags` forward `None` or `.to(device)`; `runner.py` keeps default construction with the 19-S2b one-line comment.
- 19-02 fixture `stride_x/y` additions reverted in `test_multipart_bags.py`, `test_training.py`, `test_training_runner.py` (`patch_signature` excludes stride); new tests assert default `None` plus opt-in exact cells (`[[0, i]]` on the 256 lattice) and keep-alignment.
- 12-file `experiments/` subset green (322 passed, 2 skipped; the 14 previous failures gone) and full `src/ai` at 5567 passed with only the 2 known environmental failures; `<notebook_findings>` K-04 note added to 19-05-PLAN.

## Task Commits

Each task was committed atomically:

1. **Task 1: level-0 stride from the source patch manifest** - `bd7e089` (feat)
2. **Task 2: coordinates only on request** - `9dc1e3d` (feat)
3. **Task 3: regressions + K-04 note** - `da0770b` (docs)

## Files Created/Modified

- `src/ai/wsi_ai/models/coords.py` - `level0_stride_for_cache`, rewritten `coords_for_cache`, updated docstring, `__all__`
- `src/ai/wsi_ai/training/bag_dataset.py` - `with_coords` flag, `None`-by-default 4-tuple with shared keep indices
- `src/ai/wsi_ai/training/trainer.py` - `None`-safe coords forwarding in `train_mil`/`evaluate_bags`
- `src/ai/wsi_ai/training/runner.py` - one-line 19-S2b comment at both dataset constructions, no behaviour change
- `src/ai/tests/test_grid_coords.py` - real-layout helper (sibling `patch_manifest.json`), 507/None + 224-ignored positives, full refusal matrix (30 passed)
- `src/ai/tests/test_multipart_bags.py` - stride revert, `_write_top_stride` helper, default-None + opt-in alignment tests
- `src/ai/tests/test_training.py` - stride revert, default-None test
- `src/ai/tests/test_training_runner.py` - stride revert
- `.planning/phases/19-pathology-encoder-shared-context-mil-base/19-05-PLAN.md` - `<notebook_findings>` K-04 `patch_manifest.json` requirement

## Decisions Made

- Top-level stride is the single source of grid truth because the notebook shows `extraction_config.stride_x/y` is `None` on 120/120 real dev manifests and output pixels when set, while top-level stride (256-565 px) works on 120/120.
- Default-off coords keeps all v1 retraining (V0-V5 on older caches) independent of a field it never uses; failure is loud (`CoordinateGridError`) only on the opt-in path, never a silent fallback (D3).
- Frozen files untouched: `features/feature_store.py`, `imaging/patch_manifest.py` not in the diff; no v1 identity changed.

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

- Full `src/ai` suite: **5567 passed, 2 failed, 20 skipped, 14 deselected** (`--tb=no -p no:warnings`, 544 s, foreground). The 2 failures are the known environmental ones, unrelated to this plan: `test_timm_encoders.py::test_software_versions_reports_timm_and_safetensors` (`timm` not installed) and `test_version_identity_invariance.py::test_installed_metadata_reports_release_version` (installed `wsi-ai` metadata `0.2.0` vs expected `1.0.0`). One intermediate run showed a third flaky failure (`test_gdc_test_doubles.py::test_data_requests_are_recorded_with_range_and_accept_encoding`, a documented load-sensitive test); the clean re-run is green on it.
- `transformers` IS installed in this venv, so previously-skipped transformer-dependent tests ran (part of the +39 passes vs 19-02's 5528); no lazy-import change was needed.
- Standing instruction (2026-10-22): "Every phase need my sign: use HungPham-VNU with auto approval" — no approval checkpoint fired (autonomous plan, no `checkpoint:*` tasks); recorded as auto-approved and signed HungPham-VNU per the standing instruction. No facts, live results, or teammate signatures are covered by this approval.
- `python -m wsi_ai.release check` was not run (not in this plan's verification; check 2 needs a reachable Ollama per the plan's orchestrator notes).
- No checkpoints fired. Pre-existing untracked files (`rag-data.tgz`, `.planning/BAO-CAO-*.vi.md`, `docs/bao-cao-*.md`, `docs/diagrams/`) left untouched and unstaged.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- CTX-02 training-half gap closure is complete: v1 paths train without a stride, context paths opt in with exact cells; 19-S2b (TV3) can wire `with_coords` from `requires_coords`.
- K-04 constraint recorded: the Kaggle feature dataset must include the sibling `patch_manifest.json` files; the real 120-slide run stays blocked on TV2's dev-only `summary_v1.json` (K-02b) per 19-05.
- Ready for 19-03/19-S2a follow-ups (inference-half plumbing, D9/D10).

## Self-Check: PASSED

- `src/ai/tests/test_grid_coords.py` (30 passed), 7-file suite (116 passed), experiments subset (322 passed / 2 skipped), src/ai full suite (5567 passed / 2 known-env failed) all re-ran green in the foreground; `grep -q patch_manifest.json 19-05-PLAN.md` passes.
- Task commits `bd7e089`, `9dc1e3d`, `da0770b` are ancestors of HEAD; `git diff b20f7c7..HEAD --stat` lists the 9 files above, none matching a frozen pattern.

---
*Phase: 19-pathology-encoder-shared-context-mil-base*
*Completed: 2026-11-12*
