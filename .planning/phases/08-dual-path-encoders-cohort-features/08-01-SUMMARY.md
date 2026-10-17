---
phase: 08-dual-path-encoders-cohort-features
plan: 01
subsystem: ai-encoders
tags: [real-data, licence, q-c, golden, precision, fp16, timm, convnextv2, swin, cc-by-nc]

requires:
  - phase: 08-dual-path-encoders-cohort-features
    provides: "08-04 weights CLI (accept, sha-bound LICENSE_ACCEPTED.json) and specs; 08-05 timm_backbones, preprocess_uint8_batch and the skip-guarded real-weight tests"
provides:
  - "ConvNeXtV2 licence acceptance recorded (git-ignored, sha-bound) after the user's own Q-C confirmation"
  - "Both dual-path encoders available offline on real weights (768-d)"
  - "Committed numbers-only golden embeddings (src/ai/tests/data/encoder_golden.json)"
  - "Precision decision D-18: fp16 autocast for both encoders, measured on 256 real CMU-1 rows"
  - "DEV_GUIDE dual-path encoder weights section (download/accept/status, licences, Q-C, offline, exit codes, golden rule)"
affects: [08-02, 08-03, phase-09-V1-V3-V5]

actuals:
  tokens: 4500
  tasks: 3
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Real-weight tests are skip-guarded and un-skipped by the licence record; golden written once with WSI_TEST_WRITE_GOLDEN=1 then compared"
    - "Parity test prints min/mean cosine per encoder so the precision decision is evidence-based"

key-files:
  created:
    - src/ai/tests/data/encoder_golden.json
  modified:
    - src/ai/tests/test_timm_encoders.py
    - docs/DEV_GUIDE.md

key-decisions:
  - "Q-C confirmed by the user in their own message (2026-10-17): non-commercial use only; licence acceptance recorded only after that reply"
  - "D-18: auto_precision stays None (fp16) for both encoders; no encoder_specs change and no ADR"

requirements-completed: [ENC-01, ENC-04]

coverage:
  - id: D1
    description: "Q-C confirmation obtained from the user in their own words and ConvNeXtV2 licence acceptance recorded sha-bound and git-ignored; status shows available true, license_accepted true (ConvNeXtV2) / null (Swin), sizes 114561694 / 114286722"
    requirement: "ENC-01"
    verification:
      - kind: other
        ref: "python -m wsi_ai.features.weights status --dest data/models/encoders | assertion script (plan Task 2 verify) -> status OK; git check-ignore LICENSE_ACCEPTED.json exit 0"
        status: pass
    human_judgment: false
  - id: D2
    description: "Both encoders load offline from local safetensors on this host and emit 768-d finite embeddings with sockets patched to fail"
    requirement: "ENC-01"
    verification:
      - kind: integration
        ref: "src/ai/tests/test_timm_encoders.py#test_real_dual_encoders_output_768_offline"
        status: pass
    human_judgment: false
  - id: D3
    description: "Golden embeddings written once (D-08 recipe, clamped resize) and compared on later runs; file holds numbers, versions, weights sha256 and the recipe only"
    requirement: "ENC-04"
    verification:
      - kind: integration
        ref: "src/ai/tests/test_timm_encoders.py#test_golden_embeddings"
        status: pass
    human_judgment: false
  - id: D4
    description: "fp16 vs fp32 cosine >= 0.999 on 256 real CMU-1 rows for both encoders and GPU resize equals CPU resize (atol 1e-4); precision decision recorded"
    requirement: "ENC-04"
    verification:
      - kind: integration
        ref: "src/ai/tests/test_timm_encoders.py#test_fp16_matches_fp32_on_real_cmu1_patches"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_timm_encoders.py#test_gpu_resize_matches_cpu_resize"
        status: pass
    human_judgment: false
  - id: D5
    description: "DEV_GUIDE documents the weights workflow for all three encoders"
    verification:
      - kind: other
        ref: "grep -q -- '--accept-license cc-by-nc-4.0' docs/DEV_GUIDE.md && grep -q swin_tiny_in22k_imagenet docs/DEV_GUIDE.md && grep -q HF_HUB_OFFLINE docs/DEV_GUIDE.md"
        status: pass
    human_judgment: true
    rationale: "Documentation accuracy and completeness (CC-BY-NC propagation wording, exit-code table) needs a human read; greps only prove the key strings exist"

duration: 12min
completed: 2026-10-17
status: complete
---

# Phase 8 Plan 01: Real weights, licence record, golden and precision Summary

**ConvNeXtV2 CC-BY-NC acceptance recorded after the user's own Q-C reply, both dual-path encoders verified offline on real weights with a committed numbers-only golden, and fp16 autocast confirmed for both (min cosine 0.99997 / 0.99996 on 256 real CMU-1 rows).**

## Performance

- **Duration:** ~12 min
- **Completed:** 2026-10-17
- **Tasks:** 3 (Task 1 decision checkpoint resolved by the user's reply, no code commit; Tasks 2 and 3 committed)
- **Files modified:** 3 (1 created, 2 modified); 2 task commits

## Task 1: Q-C decision (checkpoint:decision, blocking-human)

The orchestrator presented the checkpoint to the user before dispatch. The user's own reply, verbatim, dated 2026-10-17:

> non-commercial use only

This is the "confirm" option. No licence record existed before this reply (the `before` status showed `license_accepted: false` and ConvNeXtV2 `available: false` with reason "Licence cc-by-nc-4.0 has not been accepted"). The acceptance was recorded only after the reply, by the executor, as authorized.

## Accomplishments

- **Licence record (git-ignored):** `weights accept --encoder convnextv2_tiny_in22k_imagenet --dest data/models/encoders --accept-license cc-by-nc-4.0` exited 0 and bound the record to weights sha256 `6652fd90fc9c23977659e58515778e16fbbcd43f0b01fc693089cebe6d64c2a9`. `git check-ignore` on `LICENSE_ACCEPTED.json` exits 0, so it is never committed.
- **Status after (repo-relative `data/models/encoders`):**
  - `convnextv2_tiny_in22k_imagenet`: available true, license_accepted true, installed_size_bytes 114561694.
  - `swin_tiny_in22k_imagenet`: available true, license_accepted null, installed_size_bytes 114286722 (`download` reported "already installed and verified", exit 0).
  - `resnet50_trunc_imagenet`: available true (unchanged).
- **Real tests:** `tests/test_timm_encoders.py` reports 18 passed, 0 skipped, including `test_real_dual_encoders_output_768_offline`, `test_golden_embeddings`, `test_fp16_matches_fp32_on_real_cmu1_patches`, `test_gpu_resize_matches_cpu_resize`.
- **Golden:** written once with `WSI_TEST_WRITE_GOLDEN=1` (CPU fp32, D-08 recipe), then compared on the normal run (atol/rtol 1e-4). Contains per encoder: `weights_sha256`, `timm_version` 1.0.30, `torch_version` 2.14.0+cu130, `recipe`, `row_l2`, `row_sum`, `row0_first8`. Numbers only.
- **Precision decision (D-18):** fp16 autocast for both encoders; `auto_precision` stays `None` on both specs (no change to `encoder_specs.py`, no ADR, `git diff --stat` empty for `encoder_specs.py` and `DECISIONS.md`).

| Encoder | Precision | Real CMU-1 rows | min cosine (vs fp32) | mean cosine |
|---------|-----------|-----------------|----------------------|-------------|
| convnextv2_tiny_in22k_imagenet | fp16 | 256 | 0.999968 | 0.999997 |
| swin_tiny_in22k_imagenet | fp16 | 256 | 0.999956 | 0.999998 |

Both clear the 0.999 gate, consistent with SPK-03 (0.99998 / 0.99992). GPU resize equals CPU resize within 1e-4 on 16 real rows.

- **DEV_GUIDE:** new "Dual-path encoders" subsection under Encoder weights with download/accept/status for all three encoders from the repo root, a licence table (CC-BY-NC propagation, Swin MIT, ResNet BSD-3), the Q-C requirement, offline loading (`HF_HUB_OFFLINE`, `HF_HUB_DISABLE_TELEMETRY`), the `[ml]` install line, exit codes 0-3, the golden rule and the fp16 note.

## Task Commits

1. **Task 1: Q-C decision** - no commit (user reply quoted above)
2. **Task 2: real weights end to end (tracer)** - `6ee995a` (test): golden JSON + parity-test print
3. **Task 3: precision decision and DEV_GUIDE** - `d2de957` (docs)

**Plan metadata:** committed by the final docs commit (SUMMARY, STATE, ROADMAP, REQUIREMENTS).

**Tracer gate:** Task 2 is `type="tracer"`; the user's standing Phase 8 decision pre-approves the tracer feedback gate when the automated verify passes. The verify (status assertion script plus `pytest tests/test_timm_encoders.py -q -rs`) was re-run after the commit-ready state and passed (status OK, 18 passed, no skips), so the gate was passed on that pre-approval and execution continued to Task 3.

## Files Created/Modified

- `src/ai/tests/data/encoder_golden.json` - committed numbers-only golden embeddings for both encoders
- `src/ai/tests/test_timm_encoders.py` - parity test now prints rows, min and mean cosine per encoder (8 lines, no behavior change)
- `docs/DEV_GUIDE.md` - dual-path encoder weights workflow, licences, Q-C, offline loading, exit codes, golden rule, precision

## Decisions Made

- Q-C confirmed in the user's own message; acceptance recorded only after it (T-08-38).
- fp16 kept for both encoders per D-18 on real-patch evidence; no ADR.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking/Minor] Parity-test print included in the golden commit**
- **Found during:** Task 2
- **Issue:** The plan says to commit only the golden JSON, but also instructs adding a `print` of the cosines to the test if 08-05 did not have one. 08-05 did not, so the test file changed.
- **Fix:** Added the print and committed it together with the golden in `6ee995a` (the test file is the only other file in that commit; weights, embeddings and the licence record are not committed).
- **Files modified:** `src/ai/tests/test_timm_encoders.py`
- **Verification:** the test still passes; the numbers above come from that print.

---

**Total deviations:** 1 minor (instructed print landed in the same commit as the golden).
**Impact on plan:** None on scope or outcome.

## Issues Encountered

None. The GPU was free (lease `{"held": false}`, 466 MiB used of 4096), so the real CUDA tests ran without skips and no GPU checkpoint was needed.

## Verification

- Plan-level: `cd src/ai && python -m pytest -q -rs` exits 0, a single skip (`tests/test_filelock.py:133`, "Linux reads /proc", platform-conditional and unrelated); the three previously licence-gated skips are gone.
- No `git clean`, no `--no-verify`; `.planning/milestone.lock` untouched.

## User Setup Required

None - no external service configuration required. No new `WSI_*` setting was needed (`.env.example` untouched).

## Threat Flags

None. No new network endpoints, auth paths or trust-boundary schema changes; the only new file is the numbers-only golden JSON (T-08-39 mitigated, check-ignore criterion passed).

## Next Phase Readiness

- 08-02 (real cache extraction) is unblocked: licence recorded, precision settled (fp16 for both) before any real cache is persisted.
- Phase 9 V1 and V3-V5 inherit the CC-BY-NC-4.0 non-commercial restriction for ConvNeXtV2-trained checkpoints.

## Self-Check: PASSED

- `src/ai/tests/data/encoder_golden.json` tracked (`git ls-files`), `docs/DEV_GUIDE.md` and this SUMMARY exist.
- Commits `6ee995a` and `d2de957` exist in `git log`.
- All acceptance criteria re-run: no skips in `test_timm_encoders.py`; `LICENSE_ACCEPTED.json` is git-ignored; golden has both encoder keys; DEV_GUIDE greps pass; `encoder_specs.py` and `DECISIONS.md` unchanged.

---
*Phase: 08-dual-path-encoders-cohort-features*
*Completed: 2026-10-17*
