---
phase: 19-pathology-encoder-shared-context-mil-base
plan: 04
subsystem: ai
tags: [phikon, dinov2, transformers, encoder, offline-loader, licence-gate, phase19]

# Dependency graph
requires:
  - phase: 19-pathology-encoder-shared-context-mil-base
    provides: 19-CONTEXT.md D1-D12 plus the 19-04 notebook prototype (offline from_pretrained, aux config pin)
provides:
  - "phikon_v2 EncoderSpec with pinned revision/sha/size plus config.json aux pin and owkin-phikon-v2-nc gate"
  - "Offline transformers CLS loader (hf_dinov2.py) plus library == transformers branch in encoder.py"
  - "Licence-gated aux download/verify in weights.py plus dev-only experiments/configs/phase19_dev_pins.yaml"
affects: [19-05, 19-06, phase20-mixers]

# Actuals (#2632)
actuals:
  tokens: 11202
  tasks: 3
  commits: 3
plan_head_before: 2a5ef5dffba815a22e51030d9ae5589ec22d9a5c
plan_head_after: 285ab8da7e6e89e279f061bf66575580b45345ad

# Tech tracking
tech-stack:
  added: []
  patterns: ["offline Dinov2Model.from_pretrained(local dir, local_files_only=True) with empty loading-info refusal (transformers 5.x)", "aux-file pin omitted-when-None in EncoderSpec.to_dict (PreprocessingConfig pattern)"]

key-files:
  created:
    - src/ai/wsi_ai/features/hf_dinov2.py
    - src/ai/tests/test_encoder_specs_phikon.py
    - src/ai/tests/test_hf_dinov2.py
    - experiments/configs/phase19_dev_pins.yaml
  modified:
    - src/ai/wsi_ai/features/encoder_specs.py
    - src/ai/wsi_ai/features/encoder.py
    - src/ai/wsi_ai/features/weights.py
    - src/ai/tests/test_encoder_specs_dual.py
    - experiments/configs/release_v1.yaml

key-decisions:
  - "Build with Dinov2Model.from_pretrained(local dir, local_files_only=True, output_loading_info=True) under HF_HUB_OFFLINE=1 and refuse unless missing/unexpected/mismatched are all empty — never raw load_state_dict (transformers 5.x renamed Dinov2 keys; notebook finding overrides task text)"
  - "Aux pin as four defaulted EncoderSpec fields (aux_filename/aux_sha256/aux_url/aux_size_bytes) omitted from to_dict() when None; acceptance record binds both digests when aux is present"
  - "Freeze reason names 19-04 (plan text says 19-03; corrected as a typo — the edited file is this plan's spec)"

patterns-established:
  - "Phikon-v2 loads offline from the local encoder dir only (model.safetensors + config.json); the API process never imports transformers (lazy branch like timm)"
  - "Aux-file licence gate: refused before any network access without the exact --accept-license id; tampered aux revokes availability"

requirements-completed: [PFM-01]

# Coverage metadata (#1602)
coverage:
  - id: D1
    description: "phikon_v2 EncoderSpec registered with all pins and the owkin-phikon-v2-nc licence gate"
    requirement: PFM-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_encoder_specs_phikon.py (11 passed) + tests/test_encoder_specs_dual.py (registry + fingerprints)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Offline transformers CLS loader with empty loading-info refusal and shape-checked [B,1024] output"
    requirement: PFM-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_hf_dinov2.py (10 passed, 1 skipped real-weights smoke) + tests/test_encoder_and_dataset.py"
        status: pass
    human_judgment: false
  - id: D3
    description: "Licence-gated aux download/verify, dev-pins config, and D10(b)(c) freeze record with deferred check 2"
    requirement: PFM-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_hf_dinov2.py::test_weights_aux_download_and_accept_bind_both_digests"
        status: pass
      - kind: other
        ref: "python -m wsi_ai.release freeze/check outputs recorded below (freeze ok; check ok=false with deferred llm_unavailable, never green)"
        status: pass
    human_judgment: true
    rationale: "release check is not green (Ollama unreachable, model artefacts absent on this host); a human must see the deferred check 2, not a green claim."

# Metrics
duration: 7min
completed: 2026-11-12
status: complete
---

# Phase 19 Plan 04: Phikon-v2 encoder spec plus offline loader Summary

**Phikon-v2 pathology encoder registered, gated and loadable offline (transformers CLS), with aux-pinned config, dev pins and a re-frozen manifest.**

## Performance

- **Duration:** 7 min
- **Started:** 2026-11-12T18:31:51Z
- **Completed:** 2026-11-12T18:39:16Z
- **Tasks:** 3 completed (2 auto + 1 checkpoint auto-approved)
- **Files modified:** 9 (4 created, 5 modified)

## Accomplishments

- `phikon_v2` spec in `encoder_specs.py`: version 1.0.0, `pretraining_domain="pathology"`, transformers Dinov2 ViT-L/16 CLS architecture, 1024-d, `model.safetensors` at revision `2ae989a9c40cffaa27f0a6cb29cc94d1d6f9a5fd` with full sha256 `261ae680fa699b3b951597fd57aa19c02ef735805acb104b93af69b36d928569` (1213455560 B), `config.json` aux pin sha256 `31b069a93e6b68741aba703e9b44b01c2e0d00a251023fde2af8e6fd80bc77fc` (1214 B), licence `owkin-phikon-v2-nc` with `license_requires_acceptance=True`, `library="transformers"`, `pooling="cls"`, `preprocessing=DUAL_PATH_PREPROCESSING`.
- Offline loader `hf_dinov2.py` plus the `library == "transformers"` branch in `encoder.py`: `HF_HUB_OFFLINE=1` / `HF_HUB_DISABLE_TELEMETRY=1` before any hub import, `Dinov2Model.from_pretrained(local dir, local_files_only=True, output_loading_info=True)`, refusal unless missing/unexpected/mismatched keys are all empty, eval mode, CLS pooling `last_hidden_state[:, 0]`.
- Licence-gated aux support in `weights.py` and `encoder_specs.py`: aux verify, aux-aware availability (aux missing/checksum precedes licence), aux download under the same gate, acceptance record bound to both digests, aux-aware status.
- Dev-only `experiments/configs/phase19_dev_pins.yaml`: phikon revision/sha/size pins, Owkin licence acceptance (HungPham-VNU 2026-11-10), `wsi-feat-phikon2-dev` sha placeholder (`null`, `pending_19_05`).
- D10(b) re-freeze recorded; D10(c) approval recorded below (auto-approved per standing instruction).

## Task Commits

Each task was committed atomically:

1. **Task 1: phikon_v2 EncoderSpec + pin/licence/fingerprint tests (PFM-01)** - `db3eeea` (feat)
2. **Task 2: offline transformers CLS loader + weights aux-file support (PFM-01)** - `9886aa6` (feat)
3. **Task 3: [USER] D10 freeze + approval for the encoder_specs.py edit** - auto-approved (no code commit; freeze + pins in `285ab8d`)

**Plan production commits:** `db3eeea`, `9886aa6`, `285ab8d` (3 commits, measured `git rev-list --count 2a5ef5d..HEAD`).

## Files Created/Modified

- `src/ai/wsi_ai/features/encoder_specs.py` - phikon_v2 spec, aux fields + helpers, aux-bound record/availability
- `src/ai/wsi_ai/features/hf_dinov2.py` - offline Dinov2 CLS backbone (created)
- `src/ai/wsi_ai/features/encoder.py` - lazy transformers branch
- `src/ai/wsi_ai/features/weights.py` - aux download/verify/status/record
- `src/ai/tests/test_encoder_specs_phikon.py` - 11 pins/gate/fingerprint tests (created)
- `src/ai/tests/test_encoder_specs_dual.py` - registry order/len updated for the fourth encoder
- `src/ai/tests/test_hf_dinov2.py` - 10 passed + 1 skipped (created)
- `experiments/configs/phase19_dev_pins.yaml` - dev-only pins (created)
- `experiments/configs/release_v1.yaml` - frozen-tree re-freeze (history entry 3)

## Decisions Made

- Notebook-first override honoured: the loader uses offline `from_pretrained` with empty loading-info, never a raw `load_state_dict` (transformers 5.22.2 renamed the 4.40 Dinov2 keys; strict load fails).
- Aux pin lives on the spec as four defaulted fields omitted from `to_dict()` when `None`; the licence record gains `aux_sha256` only when the spec has an aux file, so all pre-existing records keep their exact 9-key shape.
- Freeze reason uses `19-04` (the plan text says `19-03`; recorded here as a plan typo — the edited file is this plan's spec).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Dual registry tests pinned the three-encoder world**
- **Found during:** Task 1 (phikon_v2 spec registration)
- **Issue:** `test_registry_order_default_first` asserted an exact three-entry list and `test_no_contingency_specs_registered` asserted `len == 3`; registering the fourth encoder broke both.
- **Fix:** Assert the first three entries plus `phikon_v2` fourth, and `len == 4`.
- **Files modified:** src/ai/tests/test_encoder_specs_dual.py
- **Verification:** `pytest tests/test_encoder_specs_phikon.py tests/test_encoder_specs_dual.py -q` → 43 passed
- **Committed in:** db3eeea (Task 1 commit)

---

**Total deviations:** 1 auto-fixed (1 bug — test pins for the pre-existing registry)
**Impact on plan:** Necessary for correctness; no scope creep. No v1 identity touched; `tcga_nsclc_luad_lusc.yaml` byte-unchanged.

## Issues Encountered

- `test_offline_builder_on_tiny_save_pretrained` first failed on layout (saved to `tiny_dinov2/` but the spec expects `<encoder_id>/`) and on wrapper training mode (`Dinov2CLSBackbone` defaults to training). Fixed by saving to `tmp_path/<encoder_id>` and returning the wrapper in `eval()` mode. No plan impact.

## D10 evidence (frozen `encoder_specs.py` edit)

- D10(a) evidence: the K-02a parity result (notebook `19-04_phikon_v2_encoder.ipynb`: CLS `[B,1024]`, fp16 vs fp32 cosine ≥ 0.99999, 76 patches/s batch 32, peak 2.0 GiB on RTX 3050 Ti) plus the 19-06 V0/V4 equivalence pointer. D10(a) is a pointer, not a re-run here.
- D10(b) freeze: `python -m wsi_ai.release freeze --release experiments/configs/release_v1.yaml --reason "19-04 phikon_v2 spec (additive, non-semantic)"` → `{"command": "freeze", "files": 114, "frozen_tree_sha256": "3b338bdde813105a86a6359509b438927c5c5e56332fc22133799cc335be3075", "history_entries": 3, "ok": true}`. Frozen diff is exactly one file (`encoder_specs.py` sha `2fa0aad…` → `e819b1f…`) plus the history entry; committed in `285ab8d`.
- `release check` outcome (honest, never green): exit 1, `{"command": "check", "frozen_tree_sha256": "3b338bdde813105a86a6359509b438927c5c5e56332fc22133799cc335be3075", "issues": ["rcfg/gcfg: unavailable (owner 17-05/17-08): rag_run.live_fingerprints() could not be computed (llm_unavailable)", "weights tcga_nsclc_v0_abmil_resnet50trunc_v1: unavailable (owner 09-02): the checkpoint of tcga_nsclc_v0_abmil_resnet50trunc_v1 is missing or not valid JSON", "weights tcga_nsclc_v0_abmil_resnet50trunc_v1: unavailable (owner 16-02): the model card of tcga_nsclc_v0_abmil_resnet50trunc_v1 is missing or not valid JSON", "weights tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1: unavailable (owner 09-02): the checkpoint of tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1 is missing or not valid JSON", "weights tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1: unavailable (owner 16-02): the model card of tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1 is missing or not valid JSON"], "ok": false}`. Check 1 (frozen tree) holds — no frozen-tree issue is listed and the sha matches the freeze. Check 2 is deferred: Ollama is unreachable on this host (`curl -m 5 http://localhost:11434/api/tags` → exit 7, connection refused), so `rag_run.live_fingerprints()` reports `llm_unavailable` — recorded as deferred, never claimed green. Check 3 is unavailable on this host (no registered V0/V4 checkpoints or model cards here).
- Frozen-pattern verification: `encoder_specs.py` frozen (True); `encoder.py`, `weights.py`, `hf_dinov2.py`, `phase19_dev_pins.yaml` not frozen (False); `tcga_nsclc_luad_lusc.yaml` frozen but `git diff --name-only` does not list it (byte-unchanged).

## User Setup Required

None - no external service configuration required.

## Approval (Task 3 checkpoint, auto-approved per standing instruction)

User instruction quoted: "Continue the work, accept approval with \"HungPham-VNU\"". Standing instruction (2026-10-22): "Every phase need my sign: use HungPham-VNU with auto approval" — human-verify / approval checkpoints (including the ADR-72 D10(c) approval line) are approved, signed HungPham-VNU, quoting that sentence and "auto-approved per standing instruction".

`D10(c) approval: HungPham-VNU (auto-approved 2026-10-22 standing instruction) — 2026-11-13`.

This covers the approval line only. It never covers facts: `release check` check 2 is recorded above as deferred (Ollama unreachable), never green; no test results, equivalence evidence or teammate signatures are fabricated.

## Next Phase Readiness

- Ready for 19-05 (K-04 extraction notebook + the 120-slide dev run once TV2's dev-only `summary_v1.json` handoff lands): `prepare_features.py --encoder-id phikon_v2` now resolves against the registered spec and the offline loader.
- Local env note (not a claim): `transformers` 5.22.2 is installed in `src/backend/.venv` and real weights exist at `data/models/encoders/phikon_v2/` (git-ignored). Unit tests never require them or the network; the optional real-weights smoke skips when absent.
- No push performed. Another `experiments/` pytest process may be running in the background; ignored, not touched. All test runs in this plan were in the foreground.

## Self-Check: PASSED

- `test_encoder_specs_phikon.py` + `test_encoder_specs_dual.py` re-run exit 0 (43 passed).
- `test_hf_dinov2.py` + `test_encoder_and_dataset.py` re-run exit 0 (10 passed + encoder/dataset suite, 1 skipped real-weights smoke).
- `phase19_dev_pins.yaml` exists; `git diff --name-only` does not list `tcga_nsclc_luad_lusc.yaml`.
- Production commits `db3eeea`, `9886aa6`, `285ab8d` are ancestors of HEAD.

---
*Phase: 19-pathology-encoder-shared-context-mil-base*
*Completed: 2026-11-12*
