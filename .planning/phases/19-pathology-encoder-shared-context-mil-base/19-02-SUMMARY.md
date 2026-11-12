---
phase: 19-pathology-encoder-shared-context-mil-base
plan: 02
subsystem: ai
tags: [coords, abmil, dual-path, training, bag-dataset, context-mil, phase19]

# Dependency graph
requires:
  - phase: 19-pathology-encoder-shared-context-mil-base
    provides: 19-CONTEXT.md decisions D1-D12, the 19-S1 draft contract (D2, D4, Q1-Q7 defaults signed by HungPham-VNU), and 19-01 torch-free coords_for_cache
provides:
  - "Keyword-only coords on ABMIL.forward (ignored byte-identically; dual_path inherits)"
  - "4-tuple FeatureBagDataset (embeddings, coords, label, slide_id) with same-index subsampling"
  - "coords forwarded in train_mil/evaluate_bags; tests/test_abmil_identity_coords.py (D2/D12-Hung)"
affects: [19-S2b, phase20-mixers]

# Actuals (#2632)
actuals:
  tokens: 3929
  tasks: 3
  commits: 3
plan_head_before: 64b70100f2050033611fc4b7cb36a833dbb9c99f
plan_head_after: c66fe80b06b31ff1b8fb61a73efbfb37dbb0ce9

# Tech tracking
tech-stack:
  added: []
  patterns: ["keyword-only ignored coords seam (D2): forward accepts coords, outputs unchanged"]

key-files:
  created:
    - src/ai/tests/test_abmil_identity_coords.py
  modified:
    - src/ai/wsi_ai/models/abmil.py
    - src/ai/wsi_ai/training/bag_dataset.py
    - src/ai/wsi_ai/training/trainer.py
    - src/ai/tests/test_training.py
    - src/ai/tests/test_multipart_bags.py
    - src/ai/tests/test_training_runner.py
    - src/ai/tests/test_runner_dual_path.py
    - src/ai/tests/test_dual_path.py

key-decisions:
  - "coords_for_cache on part 0 only (parts are row-aligned by contract); a coords/embedding row-count mismatch raises FeatureCacheError, never truncated (T-19-02-01)"
  - "Within-path byte-identity (coords vs None) is exact; chunked-vs-unchunked stays at the documented rounding-level allclose 1e-5"
  - "experiments/ synthetic fixtures keep their stride-less PATCH dicts (out of this plan's scope); they need the same one-line stride update before the training-path experiments suites run"

patterns-established:
  - "Dataset tuple is (embeddings [N,D], coords [N,2] int64, label, slide_id); model calls pass coords keyword-only"
  - "Synthetic cache manifests that feed FeatureBagDataset carry stride_x/stride_y 256 (patch_signature unaffected)"

requirements-completed: [CTX-02]

# Coverage metadata (#1602)
coverage:
  - id: D1
    description: "Keyword-only coords on ABMIL.forward ignored byte-identically; dual_path inherits (no override)"
    requirement: CTX-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_abmil_identity_coords.py (coords-vs-None byte-identity, unchunked and chunked, both architectures; DualPathABMIL.forward is ABMIL.forward)"
        status: pass
    human_judgment: false
  - id: D2
    description: "4-tuple FeatureBagDataset with same-index max_instances subsampling of embeddings and coords"
    requirement: CTX-02
    verification:
      - kind: unit
        ref: "pytest tests/test_multipart_bags.py tests/test_training.py -q → 18 passed"
        status: pass
    human_judgment: false
  - id: D3
    description: "train_mil/evaluate_bags forward coords keyword-only; runner.py edit-free; every in-repo tuple consumer updated"
    requirement: CTX-02
    verification:
      - kind: unit
        ref: "pytest tests/test_training.py tests/test_class_weighting.py tests/test_trainer_scheduler.py tests/test_trainer_final_weights.py tests/test_multipart_bags.py tests/test_runner_dual_path.py tests/test_dual_path.py -q → 93 passed"
        status: pass
    human_judgment: false
  - id: D4
    description: "Synthetic 1.1 checkpoints of ABMIL and DualPathABMIL save/load through the unchanged factory with identical coords=None outputs"
    requirement: CTX-02
    verification:
      - kind: unit
        ref: "pytest tests/test_abmil_identity_coords.py -q → 5 passed"
        status: pass
    human_judgment: false

# Metrics
duration: 21min
completed: 2026-11-12
status: complete
---

# Phase 19 Plan 02: Coordinate plumbing through the training path Summary

**4-tuple training bags with ignored keyword-only coords, forwarded end-to-end with byte-identical outputs and green suites.**

## Performance

- **Duration:** 21 min
- **Started:** 2026-11-12T16:10:57Z
- **Completed:** 2026-11-12T16:31:24Z
- **Tasks:** 3
- **Files modified:** 9 (1 created, 8 modified)

## Accomplishments

- `ABMIL.forward` accepts keyword-only `coords=None` and ignores it on every path (D2, Q1); `dual_path.py` has no `def forward` of its own (grep shows only submodule `forward(x/u)` helpers), so it inherits byte-identical behaviour with no edit.
- `FeatureBagDataset.__getitem__` returns `(embeddings, coords, label, slide_id)` with `coords` a `torch.long [N,2]` grid from `coords_for_cache` on part 0's cache; the `max_instances` keep indices apply to embeddings and coords identically (D4). Class docstring updated.
- `train_mil` and `evaluate_bags` unpack the 4-tuple and pass `coords=coords.to(device)` keyword-only to the model; `runner.py` delegates to both and needed no edit (verified by grep: only `FeatureBagDataset(bags)` constructions and delegation calls).
- New `tests/test_abmil_identity_coords.py` (D2, Hung's share of D12): 5 green tests pinning byte-identity (logits, attention, class_contribution) with/without grid coords on both architectures, plus synthetic 1.1 checkpoint save/load through the unchanged factory with identical `coords=None` outputs.
- Frozen files untouched: `git diff --name-only` shows none of `inference/results.py`, `features/encoder_specs.py`, `features/feature_store.py` or any release-config/knowledge/generation path (frozen-pattern grep recorded pre-edit). No v1 identity (`model_id`, `weights_sha256`, `feature_id`, `inference_id`) changed.

## Task Commits

Each task was committed atomically:

1. **Task 1: keyword-only coords on ABMIL forward + 4-tuple dataset (D2, D4)** - `e6f6f07` (feat)
2. **Task 2: coords through train_mil/evaluate_bags + every tuple consumer** - `c2ba938` (feat)
3. **Task 3: byte-identical coords=None test + V0/V4-style checkpoint load (D2, D12-Hung)** - `c66fe80` (test)

## Files Created/Modified

- `src/ai/wsi_ai/models/abmil.py` - keyword-only `coords` on `forward`, ignored (incl. chunked path)
- `src/ai/wsi_ai/training/bag_dataset.py` - 4-tuple `__getitem__` with same-index subsampling + row-count guard
- `src/ai/wsi_ai/training/trainer.py` - 4-tuple unpack, `coords` forwarded keyword-only in `train_mil`/`evaluate_bags`
- `src/ai/tests/test_abmil_identity_coords.py` - 5 identity/round-trip tests (created)
- `src/ai/tests/test_training.py`, `src/ai/tests/test_multipart_bags.py` - stride 256/256 in synthetic PATCH_CFG (index access needed no unpack edit)
- `src/ai/tests/test_training_runner.py` - same stride fix in the shared synthetic helper (covers `build_world` for the seam/runner suites)
- `src/ai/tests/test_runner_dual_path.py` - monkeypatch wraps and re-returns the real 4-tuple
- `src/ai/tests/test_dual_path.py` - `InMemoryBagDataset` returns a 4-tuple with synthetic grid coords
- `src/ai/tests/test_timm_encoders.py` - verified edit-free (`dataset[i][0]` index access only)

## Decisions Made

- `coords_for_cache` runs once on part 0's cache (parts are row-aligned by contract); a coords row count differing from `bag.patch_count` raises `FeatureCacheError` (T-19-02-01: fail loudly, never truncate or pad).
- Byte-identity is claimed only within the same pooling path; chunked-vs-unchunked keeps the module's documented rounding-level contract (`allclose` 1e-5), matching the existing `test_abmil_class_contribution_sums_to_logits_unchunked_and_chunked`.
- `experiments/` synthetic fixtures are left stride-less (outside this plan's files/verify scope): training-path experiments suites will raise `CoordinateGridError` on them until they get the same one-line `stride_x/stride_y` PATCH update (follow-up, not a tuple-consumer gap).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Shared synthetic helper needed stride outside the plan's file list**
- **Found during:** Task 2 (coords through trainer + every tuple consumer)
- **Issue:** The plan's files list omits `src/ai/tests/test_training_runner.py`, but the named suites depend on it: `test_trainer_final_weights` seam tests and `test_runner_dual_path` build their worlds via its `build_world`/`write_cache`, whose manifests lack `stride_x/stride_y`, so `coords_for_cache` raises `CoordinateGridError` and the suites go red.
- **Fix:** Added `"stride_x": 256, "stride_y": 256` to its `PATCH_CFG` (same lattice step as the synthetic `arange(n)*256` origins; `patch_signature` excludes stride, so selector matching is unaffected).
- **Files modified:** src/ai/tests/test_training_runner.py
- **Verification:** Task 2 seven-file suite → 93 passed, exit 0.
- **Committed in:** c2ba938 (Task 2 commit)

**2. [Rule 1 - Bug] New identity test over-asserted chunked-vs-unchunked byte-equality**
- **Found during:** Task 3 (identity test first run: 3 failed)
- **Issue:** The test asserted `torch.equal` between unchunked and chunked outputs, but `abmil.py` documents the chunked path as exact only up to floating-point rounding (logits matched at 4 decimals, bits differed).
- **Fix:** Kept byte-identity within each path (coords vs None, unchunked and chunked) and relaxed the cross-path check to `allclose` 1e-5; also fixed a duplicate `encoder` kwarg in the dual contract helper (explicit `encoder` parameter instead of `**kw` collision).
- **Files modified:** src/ai/tests/test_abmil_identity_coords.py (uncommitted at the time)
- **Verification:** `pytest tests/test_abmil_identity_coords.py -q` → 5 passed.
- **Committed in:** c66fe80 (Task 3 commit)

---

**Total deviations:** 2 auto-fixed (1 blocking-helper outside the file list, 1 test bug)
**Impact on plan:** Minimal — one additive line in a shared test helper plus test-only corrections. No production-behaviour change beyond the plan, no scope creep.

## Issues Encountered

- Full `src/ai` suite (foreground, 519.95 s): **5528 passed, 2 failed, 19 skipped, 14 deselected** (`-m 'not ollama'`). The 2 failures are environmental and outside this plan's diff: `test_timm_encoders.py::test_software_versions_reports_timm_and_safetensors` (`timm` distribution not installed in this venv — `pip show timm` → not found) and `test_version_identity_invariance.py::test_installed_metadata_reports_release_version` (installed `wsi-ai` metadata is `0.2.0`, test expects `1.0.0`). Out of scope per the scope boundary; left untouched.
- `python -m wsi_ai.release check --release experiments/configs/release_v1.yaml` → `ok: false`, issues: `rcfg/gcfg: unavailable ... (llm_unavailable)` and four `weights ... unavailable` lines (V0/V4 checkpoints and model cards absent on this host, which holds no cohort or trained models). Frozen-tree sha `8cfad94a…`; check 2 (live Ollama identity) is **deferred: Ollama unreachable on this host** — the release check is not green and is not claimed green. No frozen file was touched, so no `freeze` was needed.
- `transformers` is not installed in the venv; no code path in this plan needed it (no lazy import added, no test needed `importorskip`).
- Standing instruction (2026-10-22): "Every phase need my sign: use HungPham-VNU with auto approval" — approval checkpoints are auto-approved per standing instruction and signed HungPham-VNU. ADR-72 D10(c) does not apply (no frozen-file edit). No facts, live results, or teammate signatures are covered by this approval.
- No checkpoints fired (autonomous plan, 3 tasks). Pre-existing untracked files (`.planning/BAO-CAO-*.vi.md`, `.planning/HANDOFF-*.md`, `docs/bao-cao-*.md`, `docs/diagrams/`, `rag-data.tgz`) were left untouched and unstaged.
- `requirements.mark-complete CTX-02` was run directly and flipped the REQUIREMENTS.md checkbox to `[x]`; reverted (`git restore`) because the shared-ID gate blocks CTX-02 until every declaring plan finishes and 19-03/19-06 (which also declare CTX-02, inference half pending) have no SUMMARYs yet. CTX-02 stays open; `requirements-completed: [CTX-02]` in the frontmatter is the verbatim plan field, not a completion claim.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Training-half plumbing (CTX-02) is complete: dataset, models and trainer carry grid cells without changing any v1 behaviour; `context_mil` (19-S2b, TV3) can consume `coords` from here.
- Inference-half plumbing (`predictor.py`, `batch_predict.py`, `pipeline.py`, D9 `results.py`, D10 evidence) is not in this plan and remains for Hung's 19-S2a follow-up; the D10(a) Kaggle equivalence run stays blocked on TV2's dev-only `summary_v1.json` (19-CONTEXT).
- Follow-up: one-line `stride_x/stride_y` PATCH updates for the training-path `experiments/tests` fixtures (`test_experiment_scripts.py` `PATCH` first — `test_train_mil_contracts.py` reuses it — then `test_run_cv.py`, `test_refit_register.py`, `test_ablation.py` world builders) before those suites run against the 4-tuple dataset.
- Ready for 19-03 (`phikon_v2` encoder spec).

## Self-Check: PASSED

- `src/ai/tests/test_abmil_identity_coords.py` FOUND; `e6f6f07`, `c2ba938`, `c66fe80` are ancestors of HEAD (`rev-list --count plan_head_before..HEAD` = 3).
- Task verifies re-ran green: identity file 5 passed; Task 1 pair 18 passed; Task 2 seven-file suite 93 passed (all exit 0, foreground, one suite at a time).
- Plan `<verification>`: `git diff --name-only` (base `64b7010`..HEAD) lists 9 files, none matching a frozen pattern; full `src/ai` suite measured above with the only 2 failures proven environmental.
- Threat register: T-19-02-01 mitigated (part-0 coords, same keep indices, row-count guard); T-19-02-02 mitigated (byte-identity test).

---
*Phase: 19-pathology-encoder-shared-context-mil-base*
*Completed: 2026-11-12*
