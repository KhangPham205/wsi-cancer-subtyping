---
phase: 19-pathology-encoder-shared-context-mil-base
plan: 03
subsystem: ai
tags: [coords, inference, attention-h5, schema-1-2, frozen-file, phase19]

# Dependency graph
requires:
  - phase: 19-pathology-encoder-shared-context-mil-base
    provides: 19-CONTEXT D1-D12 plus 19-S1 draft Q1-Q7 defaults, 19-01 coords_for_cache, 19-02 training-half coords plumbing with with_coords=False, and 19-08 level-0 stride from the source patch manifest
provides:
  - "Keyword-only coords on MILPredictor.predict forwarded to the model; conditional coords in batch_predict and pipeline (only when requires_coords)"
  - "attention.h5 schema 1.2 acceptance in frozen inference/results.py with class_attention checks; writer stays 1.1"
  - "tests/test_inference_coords.py (16 tests: coords threading plus 1.2 good and three tampers)"
affects: [19-S2b, phase20-mixers, K-04]

# Actuals (#2632)
actuals:
  tokens: 8632
  tasks: 3
  commits: 2
plan_head_before: 3f88ddccd613f777631761109ddf14d421e3e43d
plan_head_after: 168dab1de06487852912d9e31604024156697b06

# Tech tracking
tech-stack:
  added: []
  patterns: ["conditional coords seam (compute only when requires_coords, else None; v1 never reads a stride)", "frozen-validator widening with predicted-column rule (attention is predicted-class column)"]

key-files:
  created:
    - src/ai/tests/test_inference_coords.py
  modified:
    - src/ai/wsi_ai/inference/predictor.py
    - src/ai/wsi_ai/inference/batch_predict.py
    - src/ai/wsi_ai/inference/pipeline.py
    - src/ai/wsi_ai/inference/results.py
    - src/ai/wsi_ai/models/coords.py
    - experiments/configs/release_v1.yaml

key-decisions:
  - "Inference follows the 19-08 principle: coords are computed only when the loaded model has requires_coords True; v1 ABMIL/dual-path pass coords=None and never read a stride"
  - "A requires_coords model without coords fails loudly (MissingCoordinatesError, a CoordinateGridError); never a silent fallback"
  - "results.py change is additive only: accept 1.1 and 1.2, check class_attention shape plus column-sum 1e-4 and predicted-column 1e-6; writer stays 1.1 and INFERENCE_PIPELINE_VERSION stays 1.1.0"

requirements-completed: [CTX-02]

# Coverage metadata (#1602)
coverage:
  - id: D1
    description: "predictor, batch_predict and pipeline forward grid coords on the full bag in manifest order; v1 passes None and never reads a stride"
    requirement: CTX-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference_coords.py (11 coords-threading tests: forward spy, byte-identity ABMIL and dual-path, requires_coords raise, row mismatch, probes positional, batch exact and aligned, batch v1 never reads stride, batch requires uses cells and fails loudly, pipeline v1 never reads stride, pipeline requires row-aligned)"
        status: pass
    human_judgment: false
  - id: D2
    description: "attention.h5 schema 1.1 and 1.2 accepted; 1.1 files validate exactly as before; 1.2 class_attention shape, column sums and predicted-column rule enforced"
    requirement: CTX-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference_coords.py (5 schema tests: 1.1 unchanged plus 1.2 good, rows tamper, column-sum tamper, wrong-column tamper, class_attention requires 1.2)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Existing inference and verifier suites still green; 1.1 writer and pipeline version unchanged"
    requirement: CTX-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference_results_v11.py (12 passed); src/ai/tests/test_inference.py (39 passed); experiments/tests/test_verify_inference.py (9 passed)"
        status: pass
    human_judgment: false

# Metrics
duration: 1h12m
completed: 2026-11-12
status: complete
---

# Phase 19 Plan 03: Inference coords plus attention.h5 1.2 Summary

**Conditional grid coords through predictor, batch and pipeline plus additive 1.2 acceptance in the frozen verifier, with v1 behaviour byte-identical.**

## Performance

- **Duration:** 1h12m
- **Started:** 2026-11-12T22:28:30Z
- **Completed:** 2026-11-12T23:40:40Z
- **Tasks:** 3 (Task 3 checkpoint auto-approved)
- **Files modified:** 7 (1 created, 6 modified)

## Accomplishments

- `MILPredictor.predict` gains keyword-only `coords=None` and forwards it to the model; ABMIL/dual-path ignore it byte-identically; a `requires_coords` model without coords raises `MissingCoordinatesError` (new, in `models/coords.py`).
- `batch_predict` adds `_coords_for_bag` (part 0 via `coords_for_cache`, same rows, no resampling) computed only when `model.requires_coords` is True; `predict_member` passes `coords=None` for v1, so v1 never reads a stride. A missing stride on a requires-coords model raises `CoordinateGridError`.
- `pipeline.run_slide_inference` loads coords from the resolved entry only when `predictor.model.requires_coords` is True, checks row count, and passes `coords=None` for v1. `attention_probes` positional calls keep working.
- Frozen `inference/results.py` accepts `schema_version` 1.1 and 1.2; when `class_attention` is present it requires 1.2 and checks shape `[N,C]`, column sums to 1 within 1e-4, and `attention` equals the predicted-class column within 1e-6 (notebook 19-03 contract D6). New constants `ATTN_CLASS_ATTENTION`, `ATTN_REQUIRES_COORDS`, `ATTN_COORD_UNIT`, `ATTN_ORDERING`, `ATTN_SUPPORTS_EXACT_CONTRIBUTION`, `ATTENTION_SCHEMA_VERSIONS`. Writer still writes 1.1; `INFERENCE_PIPELINE_VERSION` stays `1.1.0`.
- New `src/ai/tests/test_inference_coords.py`: 16 green tests (11 threading plus 5 schema: good 1.2 and rows/column-sum/wrong-column tampers, plus class_attention-requires-1.2).
- D10(b) freeze recorded; D10(c) approval recorded below; D10(a) equivalence evidence is 19-06 (Kaggle, gated) — stated, not claimed here.

## Task Commits

Each task was committed atomically:

1. **Task 1: coords through predictor, batch_predict and pipeline (D2, D4)** - `cd04f5a` (feat)
2. **Task 2: attention.h5 schema 1.2 acceptance in frozen results.py (D9, D10)** - `168dab1` (feat)
3. **Task 3: [USER] D10(c) approval line for the frozen results.py edit** - auto-approved, no code commit (see approval line)

**Plan metadata:** SUMMARY commit follows (docs: complete 19-03 plan).

## Files Created/Modified

- `src/ai/wsi_ai/inference/predictor.py` - keyword-only `coords`, torch conversion, `MissingCoordinatesError` when required but missing, forward to model
- `src/ai/wsi_ai/inference/batch_predict.py` - `_coords_for_bag` helper plus conditional `needs_coords` in `predict_member`
- `src/ai/wsi_ai/inference/pipeline.py` - conditional coords from the resolved entry only when the model needs them
- `src/ai/wsi_ai/inference/results.py` - frozen, additive 1.2 acceptance plus `class_attention` checks (D9)
- `src/ai/wsi_ai/models/coords.py` - additive `MissingCoordinatesError(CoordinateGridError)` (D3 fail-loud)
- `src/ai/tests/test_inference_coords.py` - 16 tests (created Task 1, extended Task 2 with the 1.2 cases)
- `experiments/configs/release_v1.yaml` - D10(b) freeze history entry only

## Decisions Made

- Conditional coords per gap plan 19-08 (which post-dates 19-03): compute via `coords_for_cache` only when `getattr(model, "requires_coords", False)` is True; otherwise pass `None`. No model has it True yet (TV3's 19-S2b adds it), so v1 inference never reads a stride and never needs the sibling `patch_manifest.json`.
- Fail loudly with `CoordinateGridError`/`MissingCoordinatesError`, never fall back to input order (D3).
- `_load_bag` keeps its embeddings-only signature; coords travel via the new `_coords_for_bag` helper (same rows, full bag, manifest order). This realises the plan's "additionally returns coords" under the newer 19-08 constraint.
- Validator keeps the report shape unchanged so 1.1 files get exactly today's verdict; only `problems` gains the 1.2 entries.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Plan Task 2 verify names files that do not exist**
- **Found during:** Task 2 (schema acceptance verify)
- **Issue:** `<automated>` cites `tests/test_inference_results.py` and `tests/test_verify_inference.py`; the repo holds `src/ai/tests/test_inference_results_v11.py` and `experiments/tests/test_verify_inference.py`.
- **Fix:** Ran the real equivalents in the foreground: `test_inference_results_v11.py` 12 passed, `experiments/tests/test_verify_inference.py` 9 passed (with `HDF5_USE_FILE_LOCKING=FALSE`), plus `test_inference.py` 39 passed.
- **Files modified:** none (verify routing only)
- **Verification:** exit 0 on each suite
- **Committed in:** N/A (no code change)

**2. [Rule 2 - Missing Critical] Missing fail-loud error type for D3**
- **Found during:** Task 1 (predictor requires_coords path)
- **Issue:** `MissingCoordinatesError` named by D3 did not exist; only `CoordinateGridError` did.
- **Fix:** Added additive `MissingCoordinatesError(CoordinateGridError)` in torch-free `models/coords.py` with `__all__` export; predictor raises it when a requires-coords model gets `coords=None`.
- **Files modified:** src/ai/wsi_ai/models/coords.py
- **Verification:** `test_predictor_requires_coords_raises_without_coords` passes
- **Committed in:** cd04f5a (Task 1 commit)

**3. [Rule 3 - Blocking] Freeze reason with a slash is refused by the committed-JSON scan**
- **Found during:** Task 2 (D10 freeze)
- **Issue:** `--reason` containing `inference/results.py` fails with `PATH_LIKE` on `frozen_tree/history/reason`.
- **Fix:** Re-ran freeze with a slash-free reason naming the frozen results module; freeze ok.
- **Files modified:** experiments/configs/release_v1.yaml (history entry only)
- **Verification:** freeze exit 0, `frozen_tree_sha256 6c2e85fe1dcfb4451fd22b4563146285c3b28f05a144776d0e9e83391a3c6c47`, history entries 4
- **Committed in:** 168dab1 (Task 2 commit)

---

**Total deviations:** 3 auto-fixed (1 stale verify paths, 1 missing error type, 1 freeze-reason wording)
**Impact on plan:** Minimal and additive; no v1 behaviour change beyond the plan, no scope creep. `coords.py` and `release_v1.yaml` were outside the plan's `files_modified` but required by D3 fail-loud and D10(b) respectively.

## Issues Encountered

- Full `src/ai` suite (foreground): **5583 passed, 2 failed, 20 skipped** (dots 5583, `s` 20, `F` 2 in the reporter output). The 2 failures are the known environmental ones, unrelated to this plan: `test_timm_encoders.py::test_software_versions_reports_timm_and_safetensors` (`timm` not installed) and `test_version_identity_invariance.py::test_installed_metadata_reports_release_version` (installed `wsi-ai` metadata `0.2.0` vs expected `1.0.0`). Out of scope; left untouched.
- `python -m wsi_ai.release check` is not green and is not claimed green. Exact output: `{"command":"check","frozen_tree_sha256":"6c2e85fe1dcfb4451fd22b4563146285c3b28f05a144776d0e9e83391a3c6c47","issues":["rcfg/gcfg: unavailable (owner 17-05/17-08): rag_run.live_fingerprints() could not be computed (llm_unavailable)","weights tcga_nsclc_v0_abmil_resnet50trunc_v1: unavailable (owner 09-02): ...","weights tcga_nsclc_v0_abmil_resnet50trunc_v1: unavailable (owner 16-02): ...","weights tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1: unavailable (owner 09-02): ...","weights tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1: unavailable (owner 16-02): ..."],"ok":false}` (exit 1). Check 2 (rcfg/gcfg via Ollama) is **deferred: Ollama unreachable** (`curl localhost:11434` exit 7); the four weights issues are absent-cohort artefacts on this host (no TCGA slides or registered V0/V4). Freeze output: `{"command":"freeze","files":114,"frozen_tree_sha256":"6c2e85fe1dcfb4451fd22b4563146285c3b28f05a144776d0e9e83391a3c6c47","history_entries":4,"ok":true}` (exit 0).
- D10(a) equivalence evidence on real dev slides is 19-06 (Kaggle, gated) — stated here as the pointer only; no equivalence run is claimed on this host.
- `transformers` presence was not needed; no lazy import or `importorskip` change was made. No `pip install` was run.
- Standing instruction (2026-10-22): "Every phase need my sign: use HungPham-VNU with auto approval" — approval checkpoints are auto-approved per standing instruction and signed HungPham-VNU. This covers the D10(c) line only, never facts, live results, or teammate signatures.
- Pre-existing untracked files (`.planning/BAO-CAO-*.vi.md`, `.planning/HANDOFF-*.md`, `docs/bao-cao-*.md`, `docs/diagrams/`, `rag-data.tgz`) were left untouched and unstaged. Never ran `git add -A`; never edited `.env.example`; no `src/ai/tests/__init__.py`; no `pkill -f`.

## D10(c) approval

D10(c) approval: HungPham-VNU (auto-approved 2026-10-22 standing instruction) — 2026-11-12. Quoting the user: "Continue the work, accept approval with HungPham-VNU". Scope: the additive, non-semantic results.py edit (accept 1.2, writer still 1.1, pipeline version unchanged) with the D10(a) 19-06 pointer and the D10(b) freeze plus deferred check recorded above.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Inference-half plumbing (CTX-02) is complete under the 19-08 rule: v1 paths train and infer without a stride; context paths opt in with exact cells. TV3's 19-S2b (`ContextMIL`, checkpoint 1.2, contract suite) can wire `requires_coords` and the 1.2 writer against this seam.
- Ready for the 19-06 Kaggle equivalence run (V0/V4 probabilities within 1e-6, identical argmax and attention within 1e-6 on the same feature caches of 3 dev slides, base vs PR commit) once TV2's dev-only summary is available; this SUMMARY claims no such evidence.
- Threat register: T-19-03-01 mitigated (allowlist 1.1/1.2 only, 1.2 extras shape- and sum-checked, pipeline version pinned by the release check); T-19-03-02 mitigated (freeze history entry plus this D10(c) line plus check output recorded).

## Self-Check: PASSED

- `src/ai/tests/test_inference_coords.py` FOUND (16 passed); `cd04f5a` and `168dab1` are ancestors of HEAD; `git diff 3f88ddc..HEAD --stat` lists the 7 files above, with the only frozen production file being `src/ai/wsi_ai/inference/results.py` plus the `release_v1.yaml` freeze entry.
- Task verifies re-ran green in the foreground: `test_inference_coords.py` 16 passed; `test_inference_results_v11.py` 12 passed; `test_inference.py` 39 passed; `experiments/tests/test_verify_inference.py` 9 passed (with `HDF5_USE_FILE_LOCKING=FALSE`).
- `INFERENCE_PIPELINE_VERSION` is still `1.1.0` and `ATTENTION_SCHEMA_VERSION` is still `1.1`; `verify_inference.py` semantics unchanged (thin CLI over the shared verifier, still torch-free).

---
*Phase: 19-pathology-encoder-shared-context-mil-base*
*Completed: 2026-11-12*
