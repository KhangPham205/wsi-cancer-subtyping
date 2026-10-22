---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 03
subsystem: registry
tags: [real-data, main-checkout, user-approval, registration, deployed-v4, frozen-set, r-29, one-way]

requires:
  - phase: 09-25
    provides: "five guard-passed, calibrated, format-1.1 refit checkpoints refit/V1..V5 in run 20261018-1435_ablation_6369376e"
  - phase: 09-17
    provides: "register_model.py --ablation-run / --deployed checks"
  - phase: 09-02
    provides: "INFERENCE_PIPELINE_VERSION 1.1.0 (model-card/1.1)"
provides:
  - "V1-V5 registered non-overwriting in data/models/checkpoints with valid model-card/1.1 cards; only V4 deployed (selected by eval_protocol.deployed_variant)"
  - "refit/frozen_set.json (+ .sha256) listing V0-V5 as registry: refs by (model_id, full weights_sha256), keyed to the held-out test_set_sha256"
  - "Held-out lock still at access_count 0"
affects: [09-26, 09-28, 10, 16]

actuals:
  tokens: 6000
  tasks: 3
  commits: 0

tech-stack:
  added: []
  patterns:
    - "one-way registration run exactly as dry-run previewed (same arguments minus --dry-run), stop-on-first-nonzero loop"

key-files:
  created: []
  modified: []

key-decisions:
  - "Task 1 reply 'approve': all five refits registered, --deployed on V4 only; no shortcut-review note needed (review did not trigger)"
  - "Tracer gate (Task 2) auto-approved under the user policy (auto-approve if green) after re-running Task 2 verify"
  - "Frozen set keys V0 (registered_phase7) and V1-V5 (registered_phase9) by full weights sha256; deployed_variant V4 read from the protocol"

requirements-completed: []

coverage:
  - id: D1
    description: "User reply 'approve' recorded verbatim at the blocking-human decision after the five dry-run cards were shown"
    requirement: "FUS-04"
    verification: []
    human_judgment: true
    rationale: "A human consent decision for one-way registry entries; recorded verbatim, not machine-verifiable"
  - id: D2
    description: "V1-V5 registered; load_model_card not None for all; honesty TRAINED-ON-REAL; test_access_count 0; deployment deployed for V4 only and ablation_member otherwise; V4 has two encoders and a licence notice"
    requirement: "FUS-04"
    verification:
      - kind: other
        ref: "Task 2 verify (plan command): load_model_card on the five registry dirs and the V4 encoder/licence asserts (exit 0, 'VERIFY OK')"
        status: pass
    human_judgment: false
  - id: D3
    description: "run_ablation.py --stage freeze wrote refit/frozen_set.json + .sha256 with V0-V5 registry refs, deployed_variant V4, test_set_sha256 equal to the split test.slide_ids_sha256; lock access_count 0"
    requirement: "FUS-04"
    verification:
      - kind: other
        ref: "Task 3 verify (plan command): frozen flag, variants, sidecar sha, split sha, per-member weights sha vs registry checkpoint.json, plus test_lock status access_count 0 (exit 0)"
        status: pass
    human_judgment: false
  - id: D4
    description: "Whether the registered cards' wording and the app-side behaviour (GET /api/models deployed, AnalysisPanel default) meet FUS-04"
    requirement: "FUS-04"
    verification: []
    human_judgment: true
    rationale: "App-side evidence is owned by 09-26; the card wording review is an owner judgment"

duration: 25m
completed: 2026-10-19
status: complete
---

# Phase 9 Plan 03: Register V1-V5 (V4 deployed) and freeze the Phase 16 set Summary

**The five protocol-v3 refits were registered one-way as model-card/1.1 entries (V4 tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1 deployed, V1-V3/V5 ablation members) and the Phase 16 frozen set of six registered checkpoints (V0-V5, bound by full weights sha256 to the held-out test_set_sha256) was written, with the held-out lock still at access_count 0.**

These cards carry CV model-selection estimates on the 120-slide development set. They are not held-out test results; Phase 16 evaluates the test set, once.

## Performance

- **Duration:** about 25 minutes of executor time after the Task 1 reply (registration plus freeze plus verification)
- **Tasks:** 3 (Task 1 blocking-human decision, Task 2 tracer, Task 3 freeze)
- **Files modified:** 0 tracked files (registry and run outputs are git-ignored)

## Accomplishments

- Task 1: user approved all five registrations; V4 deployed only.
- Task 2 (tracer): five registrations exited 0, verify exited 0; tracer gate auto-approved before Task 3.
- Task 3: freeze wrote the frozen set; verify exited 0; lock access_count 0.

## Task 1 record (checkpoint:decision, gate=blocking-human)

**User reply, verbatim:** `approve`

Meaning: register all five refits; `--deployed` on tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1 only.

Facts established before the checkpoint (main checkout, INFERENCE_PIPELINE_VERSION = "1.1.0"): held-out lock access_count 0 (test_set_sha256 `809bb4c70f2f…c3aa`); eval_protocol.deployed_variant V4; the live protocol sha `bc8594450a82…4ea17` matches every card; the registry held only the V0 entry and the target dir did not exist for any of the five; `git status` showed only `.planning/milestone.lock`. All five `register_model.py ... --dry-run` runs exited 0 (V1-V3 and V5 with `--ablation-run`; V4 with `--ablation-run --deployed`; each with its D-26 id, `--cv-run $RUN/variants/$V`, `--refit-run $RUN/refit/$V`).

Dry-run card summary (the cards shown to the user): model-card/1.1; honesty TRAINED-ON-REAL; honesty_note "CV model-selection estimate; held-out test not yet evaluated"; held_out_test not yet evaluated, test_access_count 0; shortcut_review null (the review did not trigger: every variant's mean CV AUROC is 0.80-0.82, below 0.95, so no `--shortcut-review-note`); bias flags []; ablation estimate_label "model-selection estimate (site-preserved 5x3 CV on the development set)"; detectable_delta_note (about 0.06 AUROC half-width at 120 development slides); H1, H2, H3 each no_detectable_difference (H3 carries the R-24 confound note); licence notice "Non-commercial use only (ConvNeXtV2 weights CC-BY-NC-4.0)" on V1, V3, V4, V5 (V2 is MIT only); V4 ECE 0.101 before and 0.056 after temperature scaling.

## Task 2 record (tracer: registration)

Command per variant V with D-26 id ID (run `20261018-1435_ablation_6369376e`, models dir `data/models/checkpoints`): `register_model.py --checkpoint $RUN/refit/$V/checkpoint/$ID --models-dir data/models/checkpoints --cv-run $RUN/variants/$V --refit-run $RUN/refit/$V --ablation-run $RUN`, plus `--deployed` for V4 only. The sequence stopped on the first non-zero exit; none occurred (V1-V5 each exit 0, "Held-out test: not yet evaluated").

| Variant | model_id | weights sha256 prefix | deployment status | honesty | encoders |
|---|---|---|---|---|---|
| V1 | tcga_nsclc_v1_dual_path_abmil_convnextv2t_v1 | `8ffa26551d31` | ablation_member | TRAINED-ON-REAL | convnextv2_tiny_in22k_imagenet |
| V2 | tcga_nsclc_v2_dual_path_abmil_swint_v1 | `deef5c8eb58e` | ablation_member | TRAINED-ON-REAL | swin_tiny_in22k_imagenet |
| V3 | tcga_nsclc_v3_dual_path_abmil_convnextv2t_swint_v1 | `e51d84ac94eb` | ablation_member | TRAINED-ON-REAL | convnextv2_tiny_in22k_imagenet, swin_tiny_in22k_imagenet |
| V4 | tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1 | `1d7b92f4cc49` | deployed | TRAINED-ON-REAL | convnextv2_tiny_in22k_imagenet, swin_tiny_in22k_imagenet |
| V5 | tcga_nsclc_v5_dual_path_abmil_convnextv2t_swint_v1 | `8b275c759b34` | ablation_member | TRAINED-ON-REAL | convnextv2_tiny_in22k_imagenet, swin_tiny_in22k_imagenet |

V4 full weights sha256: `1d7b92f4cc49ec2e8070ba06ce2ed5a26db6dd7239c6e153ca373591b6ddac68`. The registry now lists six entries (V0 plus V1-V5); V0 was not touched or refit.

- **Verify:** the plan command exited 0 ("VERIFY OK"): `load_model_card` is not None for all five, honesty_level TRAINED-ON-REAL, test_access_count 0, deployment deployed for V4 only and ablation_member for the rest, V4 has 2 encoders and a license_notice. `git status --porcelain data/` lists nothing.
- **Tracer gate auto-approved (user policy: auto-approve if green).**

## Task 3 record (freeze)

`run_ablation.py --config experiments/configs/ablation_table5.yaml --stage freeze --resume $RUN` exited 0 (no exit 3 mismatch, no exit 4 lock breach); stage JSON: written true, test_ids_absent true.

Frozen set (`refit/frozen_set.json`, sidecar sha256 `6db0600fd7af…f7f5`):

| Variant | model_id | weights sha prefix | source | checkpoint_ref |
|---|---|---|---|---|
| V0 | tcga_nsclc_v0_abmil_resnet50trunc_v1 | `dd5681a1820a` | registered_phase7 | registry:<model_id> |
| V1 | tcga_nsclc_v1_dual_path_abmil_convnextv2t_v1 | `8ffa26551d31` | registered_phase9 | registry:<model_id> |
| V2 | tcga_nsclc_v2_dual_path_abmil_swint_v1 | `deef5c8eb58e` | registered_phase9 | registry:<model_id> |
| V3 | tcga_nsclc_v3_dual_path_abmil_convnextv2t_swint_v1 | `e51d84ac94eb` | registered_phase9 | registry:<model_id> |
| V4 | tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1 | `1d7b92f4cc49` | registered_phase9 | registry:<model_id> |
| V5 | tcga_nsclc_v5_dual_path_abmil_convnextv2t_swint_v1 | `8b275c759b34` | registered_phase9 | registry:<model_id> |

deployed_variant V4 (deployed_model_id tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1); test_set_sha256 prefix `809bb4c70f2f`, equal to the split's test.slide_ids_sha256; frozen true; other fields: ablation_run_id, cv_split_sha256, eval_protocol_sha256, created_at, task_id, schema.

- **Lock status:** `test_lock status` access_count 0 (test_set_sha256 `809bb4c70f2f…c3aa`), before registration, after registration and after the freeze.
- **Verify:** the plan command exited 0 ("FREEZE VERIFY OK"; sidecar sha matches, every member's weights sha equals the registry checkpoint.json).

## Task Commits

1. **Task 1: approve registration of V1-V5, V4 deployed** - no commit (blocking-human decision; reply "approve")
2. **Task 2: register V1-V5** - no commit (git-ignored registry entries only)
3. **Task 3: freeze the Phase 16 set** - no commit (git-ignored output only)

**Plan metadata:** the docs(09-03) commit that carries this SUMMARY, STATE.md and ROADMAP.md.

## Files Created/Modified

- No tracked file was created or modified by this plan.
- Git-ignored, not committed: `data/models/checkpoints/tcga_nsclc_v{1..5}_dual_path_abmil_*_v1/` (checkpoint.json, model_weights.pt, model_card.json); `experiments/runs/20261018-1435_ablation_6369376e/refit/frozen_set.json` and `frozen_set.json.sha256`.

## Decisions Made

- Registration ran with exactly the dry-run arguments minus `--dry-run`; no `--force`, no overwrite, no check weakened.
- Only V4 is deployed, selected by the pre-registered protocol (T-09-97); V0 stays registered, selectable and unmodified.

## Deviations from Plan

None - plan executed exactly as written.

## Authentication Gates

None.

## Issues Encountered

None blocking. Observations carried from the dry-run, all pre-existing and also present on the registered V0 card: `training_data.n_slides` is null; `provenance.git_dirty` is true (only `.planning/milestone.lock` is modified); the refit manifests carry the generic kind `refit_v0` (variant identity comes from `training.ablation`, not `kind`). Nothing was changed.

## Known Stubs

None.

## Threat Flags

None. No new network endpoint, auth path or trust-boundary surface; registry and run outputs are git-ignored, and this SUMMARY carries counts, model ids, run id and sha prefixes only (no TCGA barcodes, file names or paths).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- The app can now list V1-V5; V4 is the deployed default. 09-26 owns running the real V4 backend test unskipped and the app-side evidence.
- Phase 16 can bind the frozen set by (model_id, weights_sha256) and the held-out lock key `809bb4c70f2f…`; the held-out set stays locked until Phase 16.
- REQUIREMENTS: `requirements.ready-ids` reported FUS-04 blocked by the shared-ID gate (sibling plans 09-26 and 09-28 also declare FUS-04 and have no SUMMARY yet). FUS-04 stays unticked; this plan's registry-side contribution (V1-V5 registered, V4 deployed, frozen set written) is complete.

## Self-Check: PASSED

- Registry dirs FOUND for V1-V5; `refit/frozen_set.json` and `.sha256` FOUND (git-ignored).
- Task 2 and Task 3 verify commands exit 0; `test_lock status` access_count 0; `git status` shows only `.planning/milestone.lock`.
- No per-task commits exist by design (no tracked file changed).

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-19*
