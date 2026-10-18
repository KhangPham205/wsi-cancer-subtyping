---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 23
subsystem: experiments
tags: [real-data, main-checkout, user-approval, patient-split-freeze, preflight, estimate, gpu, ablation-run-id]

requires:
  - phase: 09-22
    provides: "run_ablation --stage refit/freeze and the complete stage set the real run now starts"
  - phase: 09-21
    provides: "the sensitivity stage and the patient-split preflight item (j)"
  - phase: 09-19
    provides: "run_ablation --estimate and --stage cv"
  - phase: 07
    provides: "frozen protocol v3, primary CV split, registered V0, reference V0 CV run"
  - phase: 08
    provides: "cohort_features_v1.json coverage N/N on three encoders"
provides:
  - "Patient-grouped sensitivity split frozen (cv_split_patient_v1.json, git-ignored) and its sha pinned in the committed ablation_table5.yaml"
  - "Real preflight PASS (D-02 a-j) on the real inputs"
  - "Ablation run 20261018-1435_ablation_6369376e with estimate.json (17.73 h, within budget, no D-40 overrides) and V4 r0f0 as a kept unit"
affects: [09-24, 09-25, 09-26, Phase 16]

actuals:
  tokens: 400
  tasks: 3
  commits: 1

tech-stack:
  added: []
  patterns:
    - "config sha is fixed by committing the patient-split sha BEFORE the preflight; the run id never changes afterwards (D-39)"
    - "long GPU stage run as one background invocation holding one lease (R-26), no orphan process afterwards"

key-files:
  created: []
  modified:
    - experiments/configs/ablation_table5.yaml

key-decisions:
  - "User approved protocol v3 unchanged and the executor-run compute sequence (reply 'executor'); no protocol change"
  - "Training device for the whole run is cpu (cpu_epoch_s 27.62 <= 1.5 x cuda_epoch_s 18.84 = 28.26); recorded as run_manifest.overrides.device"
  - "Projection 17.73 h <= 36 h: no D-40 reduction (v0_source import and sensitivity repeats 3 to 1 NOT applied); overrides and deviations[] stay empty beyond the device"

requirements-completed: [FUS-03, FUS-05]

coverage:
  - id: D1
    description: "User confirmed frozen protocol v3 and approved the compute sequence at the blocking-human checkpoint; reply recorded verbatim"
    requirement: "FUS-03"
    verification: []
    human_judgment: true
    rationale: "A human consent decision; recorded verbatim, not machine-verifiable"
  - id: D2
    description: "Patient-grouped sensitivity split frozen, --verify exit 0, test hash equal to the primary split, sha pinned and committed before preflight"
    requirement: "FUS-05"
    verification:
      - kind: other
        ref: "experiments/freeze_cv_split.py --grouping patient --purpose sensitivity ... (freeze exit 0; --verify exit 0)"
        status: pass
      - kind: other
        ref: "Task 2 verify: preflight exit 0 AND config git-clean AND yaml split_sha256 == sha256(cv_split_patient_v1.json)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Real preflight exits 0 with every D-02 item PASS on the real inputs"
    requirement: "FUS-03"
    verification:
      - kind: other
        ref: "experiments/run_ablation.py --config experiments/configs/ablation_table5.yaml --preflight (exit 0, result PASS)"
        status: pass
    human_judgment: false
  - id: D4
    description: "--estimate decided the device, trained V4 r0f0 as a kept unit, wrote estimate.json within budget; held-out lock count still 0"
    requirement: "FUS-03"
    verification:
      - kind: other
        ref: "Task 3 verify: estimate.json device/units_total/projected_hours valid AND test_lock access_count 0 AND config git-clean"
        status: pass
    human_judgment: false

duration: 70min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 23: Real ablation start Summary

**User-approved real start of the Table-5 ablation: patient-grouped sensitivity split frozen and sha-pinned (06567e0), real preflight PASS on all D-02 items, and --estimate (cpu, 17.73 h projected for 125 trainings, no D-40 reductions) with V4 r0f0 kept in run 20261018-1435_ablation_6369376e.**

## Performance

- **Duration:** about 70 min (continuation; Task 3 GPU estimate wall time about 21 min)
- **Started:** 2026-10-18T14:33Z (continuation agent)
- **Completed:** 2026-10-18T15:44Z (approx.)
- **Tasks:** 3 (Task 1 checkpoint decision, Task 2 tracer, Task 3 estimate)
- **Files modified:** 1 tracked (`experiments/configs/ablation_table5.yaml`); git-ignored: patient split + sidecar, patient-split run dir, ablation run dir

## Accomplishments

- Task 1 (checkpoint:decision, gate=blocking-human): protocol and compute approved by the user (verbatim reply below).
- Task 2 (tracer): patient-grouped split frozen with `--verify` exit 0, sha pinned and committed, real preflight exit 0 PASS; tracer verify re-run green.
- Task 3: `--estimate` measured the device, trained V4 r0f0 as a real kept unit and wrote `estimate.json`; the projection is within budget so no D-40 override applies; the held-out lock stayed at 0.

## Task 1 record (checkpoint:decision, gate=blocking-human)

**User reply, verbatim:** `executor`

Meaning per the plan: approve the frozen protocol v3 unchanged; the executor runs each GPU stage in the background. No protocol change, no deferral.

Automated read-only facts (previous executor; the cheap ones re-verified at the start of this continuation: lock status, git cleanliness, GPU lease free):

- **Held-out lock:** `test_lock status --cv-split data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` exit 0, access_count 0, test_set_sha256 `809bb4c70f2f7f690cf13421a30cb73645e7b4c211efe004bd40a0b145f7c3aa`.
- **Coverage registry** `cohort_features_v1.json`: n_slides 150, n_ok 150, n_failed 0, 3 encoders; `.sha256` sidecar matches (prefix 487507e63ea6); cv_split_sha256 `f3f3b5dd…` (primary split); dataset_sha256 `753356f0…` equals the protocol label_csv_sha256; `experiments/runs/features_tcga_nsclc_v1/failures.json` == [].
- **Protocol:** eval_protocol.yaml sha prefix `bc8594450a82`, protocol_version 3, status frozen; deployed_variant V4, baseline V0; H1 V4 vs V3, H2 V3 vs the better of V1/V2, H3 V4 vs V0; alpha 0.05 with Holm over H1-H3; primary test corrected_repeated_cv_t; primary metric cv_roc_auc; bootstrap B 10000 seed 1337; tie_tolerance 0.0; CV site-grouped 5x3; sensitivity patient-grouped V0 + V4; test set locked until Phase 16. Protocol and ablation_table5.yaml were git-clean vs HEAD.
- **Compute projection (before --estimate):** Phase 7 pilot-G upper bound 9.0085 h for 126 units; about 5.2 h with the warm V0 median 99.8 s; planned about 125 trainings (90 CV + 30 sensitivity + 5 refits). D-40: above 36 h the v0_source import and sensitivity repeats 3 to 1 apply as run-level overrides only; above 72 h stop and ask the user. R-11 values and max_instances_train never change.
- At the start: GPU lease free; `cv_split_patient_v1.json` absent; `sensitivity.patient_grouped.split_sha256` null; no `*_ablation_*` run dir yet.

## Task 2 record (tracer)

Precondition (main checkout, registry present, coverage N/N, lease `{"held": false}`) held.

- **Freeze:** `experiments/freeze_cv_split.py --grouping patient --purpose sensitivity --primary-split data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json --out data/splits/tcga_nsclc_luad_lusc/cv_split_patient_v1.json` exit 0 (REAL-VERIFIED): n_slides 150, n_dev_slides 120, n_test_slides 30, n_repeats 3, n_outer_folds 15, n_extraction_pins 150; **split_sha256 `8e5c5a44071757fa54f77d2c893adf1fdf676570664ecef7dc33b65d891b7020`**; test_set_sha256 `809bb4c7…` (equals the primary's `test.slide_ids_sha256`, checked); eval_protocol_sha256 `bc8594450a82…`; cohort_extractions_sha256 `831e48e8…`; primary_split_sha256 `f3f3b5dd…`; run dir `experiments/runs/tcga_nsclc_cv_split_patient_v1`.
- **Verify:** the identical command with `--verify` exit 0, `verified: true`, byte-identical shas.
- **Sidecar:** `cv_split_patient_v1.json.sha256` equals `sha256sum` of the file. `git check-ignore` exits 0: the split is git-ignored and never committed.
- **Pin:** `sensitivity.patient_grouped.split_sha256` filled with the sha above; nothing else changed in the config. Commit `06567e0` `chore(09-23): pin the patient-grouped sensitivity split sha` (one file; no deletions).
- **Preflight** (`run_ablation.py --config experiments/configs/ablation_table5.yaml --preflight`, exit 0, `result: PASS`, schema `ablation-preflight/1.0`, stage cv, honesty TRAINED-ON-REAL, 6 variants V0-V5). Items, all PASS unless stated:
  - config (ablation-config/1.0, test_policy locked); protocol_git_check (protocol, shared_hparams, ablation_config git-clean);
  - protocol v3 sha `bc8594450a82…`, deployed V4, primary cv_roc_auc; shared_hparams lr 0.0001; preregistration (amendment chain verified, training_defaults sha `5197b5c6…`);
  - split_sha256 `f3f3b5dd…` (120 dev, 30 held-out); split_config (grouping site, 5 folds, 3 repeats, equals protocol mapping); test_set_sha256 recomputed `809bb4c7…`; training_recipe equals the reference V0 run;
  - test_lock access_count 0; v0_reference `tcga_nsclc_v0_abmil_resnet50trunc_v1` (weights sha `dd5681a1…`);
  - encoders: resnet50_trunc_imagenet, convnextv2_tiny_in22k_imagenet (license_accepted true), swin_tiny_in22k_imagenet, all available;
  - feature_coverage: 120 dev slides x 3 encoders, registry sha `487507e6…`, registry cv_split_sha256 `f3f3b5dd…`;
  - patient_split (item j): sha `8e5c5a44…`, config patient 5x3, variants V0/V4;
  - inference_pipeline_version: not_applicable (not required for stage cv).
- **Tracer verify (re-run after the commit):** preflight exit 0 AND config git-clean vs HEAD AND yaml sha == sha256 of the split file: exit 0 (green). **Tracer gate auto-approved (user policy: auto-approve if green).**

## Task 3 record (--estimate)

Precondition (Task 2 verify passed, lease free, Ollama unloaded, 574 MiB of the 4096 MiB GPU in use by the desktop) held. One background invocation, exit 0, lease `{mode: per_invocation, wait_s ~2e-05, hold_s 689.3}`; lease free afterwards, no run_ablation or GPU compute process left.

- **Run id:** `20261018-1435_ablation_6369376e` (`experiments/runs/20261018-1435_ablation_6369376e/`, git-ignored)
- **estimate.json** (`ablation-estimate/1.0`): device **cpu**; cpu_epoch_s **27.622**; cuda_epoch_s **18.841** (cpu chosen because 27.62 <= 1.5 x 18.84 = 28.26); unit_seconds **510.55** (V4 r0f0); units_total **125** (cv 90, sensitivity 30, refit 5); projected_hours **17.728**; max_projected_hours 36; hard_stop_hours 72; result **within_budget**; overrides `{}`; units_total_after_overrides 125; projected_hours_after_overrides 17.728.
- **run_manifest.json:** status `estimated`, stage `estimate`; `overrides = {device: cpu, cpu_epoch_s, cuda_epoch_s}` (the D-29 device override; no D-40 override); `deviations = []`; test_access status `locked`, test_access_count 0, test_ids_absent true.
- **Kept unit:** `variants/V4/cv/fold_0_rep_0/` with report.json, oof.jsonl and the fold checkpoint (kept for Phase 16 stability checks). The unit early-stopped at epoch 15 (best epoch 10).
- **Budget rule:** 17.73 h is below 36 h, so neither D-40 reduction was applied (V0 is re-run, sensitivity keeps 3 repeats). The 72 h stop did not trigger.
- **Verify:** estimate.json valid AND `test_lock status` access_count 0 AND `git diff --quiet -- experiments/configs/ablation_table5.yaml`: exit 0 (green). `git status --porcelain data/ experiments/runs/` lists nothing.

## Task Commits

1. **Task 1: confirm protocol and approve compute** - no commit (checkpoint decision, reply "executor")
2. **Task 2: freeze and pin the patient split, pass the real preflight** - `06567e0` (chore)
3. **Task 3: --estimate on the GPU** - no commit (git-ignored outputs only; no tracked file changed)

**Plan metadata:** the docs(09-23) commit that carries this SUMMARY, STATE.md and ROADMAP.md.

## Files Created/Modified

- `experiments/configs/ablation_table5.yaml` - `sensitivity.patient_grouped.split_sha256` pinned to the frozen patient split (committed in `06567e0`)
- Git-ignored, not committed: `data/splits/tcga_nsclc_luad_lusc/cv_split_patient_v1.json` + `.sha256`; `experiments/runs/tcga_nsclc_cv_split_patient_v1/`; `experiments/runs/20261018-1435_ablation_6369376e/` (`estimate.json`, `run_manifest.json`, V4 r0f0 unit)

## Decisions Made

- Protocol v3 and R-11 recipe untouched; only the sha pin was added to the config (T-09-87).
- Device cpu for the run (fixed by --estimate, a run-level override, excluded from the config sha).
- The projected 17.73 h is within the 36 h budget, so the stages run with the default plan (V0 re-run, sensitivity 3 repeats). The real cost of a cpu unit is about 510 s; the Phase 7 projection (9.0 h) underestimated V4 (dual-path costs more than V0).

## Deviations from Plan

None - plan executed exactly as written.

One note, not a deviation: the previous executor's 09-19 observation that `_cuda_available()` wraps the private `wsi_ai.runtime.gpu_session._torch_cuda_available` (a public alias remains a follow-up) was not part of this plan's tasks and was left unchanged.

**Total deviations:** 0
**Impact on plan:** none.

## Authentication Gates

None.

## Issues Encountered

None. The real preflight passed on the first run against the real config.

## Known Stubs

None.

## Threat Flags

None. No new network endpoint, auth path or trust-boundary surface; the patient split and run outputs are git-ignored and carry counts and shas only here.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- The run `20261018-1435_ablation_6369376e` exists with a measured budget (17.73 h cpu) and one kept V4 unit; the next plan resumes it with `--stage cv --resume experiments/runs/20261018-1435_ablation_6369376e` (config sha fixed; the cpu device override is re-applied from run_manifest).
- Held-out lock at access_count 0; the held-out set remains locked until Phase 16.
- No blockers.

## Self-Check: PASSED

- `experiments/configs/ablation_table5.yaml` FOUND; split `cv_split_patient_v1.json` + sidecar FOUND (git-ignored); run dir with `estimate.json` and the V4 r0f0 unit FOUND.
- Commit `06567e0` FOUND in `git log`.
- Task 2 and Task 3 verify commands both exit 0; test_lock access_count 0; the config is git-clean; `git status --porcelain data/ experiments/runs/` empty.

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*
