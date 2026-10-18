---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 27
subsystem: docs
tags: [docs, adr, architecture, runbook, dual-path, ablation, inference-1.1]

requires:
  - phase: 09-agdpf-wsi-fusion-model-table-5-ablation
    provides: "09-01..09-22: the shipped model, inference 1.1.0 path, model card 1.1, ablation stages, refit and frozen set"
provides:
  - "docs/DECISIONS.md: ADR-40 (inference pipeline 1.1.0), ADR-41 (dual_path_abmil), ADR-42 (Table-5 ablation protocol)"
  - "docs/ARCHITECTURE.md: multi-part prediction flow, attention.h5 1.1 and result.json 1.1.0 tables, dual-path model, ablation CLIs, run layout and file schemas"
  - "experiments/README.md: Phase 9 Table-5 ablation runbook with exit codes, exit-9 policy and the development-slide rule"
affects: [09-23, 09-24, 09-25, 09-26, 09-28, phase-10, phase-14, phase-16]

actuals:
  tokens: 18100
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "ADR numbers taken at landing (highest ADR + 1, never ADR-25); line references re-located by symbol"
    - "Docs verified against the code (result keys, attention datasets, CLI flags, exit and reason codes, frozen-set fields) before being written"

key-files:
  created: []
  modified:
    - docs/DECISIONS.md
    - docs/ARCHITECTURE.md
    - experiments/README.md

key-decisions:
  - "ADR numbering: Phase 8's ADR-39 had landed (precondition met), so the three ADRs are ADR-40 (b, inference), ADR-41 (a, model) and ADR-42 (c, protocol); ADR-25 stays reserved for Phase 14"
  - "ADR-42 records eight planning decisions against CONTEXT text: tie_tolerance 0.0 over D-32's 1e-12, refit_from_cv_run, exit 9 as a designed stop, the retained strict-< best-epoch rule, legacy_lock_key exit 3, the labelled H2 tie fallback to V1, the protocol-v3 refit replacing D-35's early stopping, and config details (training.seed, preflight-only --stage all)"
  - "The runbook and the ADRs describe the pre-registered design only; no Table-5 number, performance claim or registration of V4 is stated"

patterns-established:
  - "A runbook section states the ground rules (main checkout, lease, locked test set, dev-slide rule, honest labels) before the commands"

requirements-completed: [FUS-01, FUS-02, FUS-03, FUS-04, FUS-05]

coverage:
  - id: D1
    description: "ADR-40 documents the single 1.0.0 to 1.1.0 pipeline-version bump: composite bag key, per-part pipeline, attention.h5 1.1, result.json 1.1.0, exact class contributions, one torch-free reader, the Phase 14 fixture"
    requirement: FUS-02
    verification:
      - kind: other
        ref: "Task 1 verify: grep ADR-40 title and class_contribution in ARCHITECTURE; no ADR-25; diff gate prints 0 identifiers"
        status: pass
    human_judgment: true
    rationale: "Documentation accuracy against the code was checked by reading the code (results.py, pipeline.py) but no test asserts prose; a reviewer should confirm the wording."
  - id: D2
    description: "ADR-41 and ADR-42 document the dual-path model and the pre-registered ablation protocol including the eight planning decisions taken against CONTEXT text"
    requirement: FUS-03
    verification:
      - kind: other
        ref: "Task 2 verify: grep both titles, run_ablation.py in README, frozen_set.json in ARCHITECTURE; diff gate prints 0 identifiers"
        status: pass
    human_judgment: true
    rationale: "Prose; the prohibition against describing the outcome as superiority or equivalence is a judgment check."
  - id: D3
    description: "ARCHITECTURE and experiments/README describe the dual-path data flow, the ablation on-disk layout, file schemas, stages, exit codes and the development-slide rule"
    requirement: FUS-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_docs.py (9 passed; scans the docs for identifiers)"
        status: pass
    human_judgment: true
    rationale: "Runbook commands were not executed (no real-data or GPU command is allowed in this plan); flags were checked against the argparse definitions."

duration: 30min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 27: ADRs, architecture and the ablation runbook Summary

**ADR-40/41/42 (pipeline 1.1.0, dual_path_abmil, the Table-5 ablation protocol with its planning decisions), the Phase 9 architecture sections with the attention.h5 1.1 / result.json 1.1.0 / ablation file schemas, and the experiments runbook, all verified against the shipped code and containing no result.**

## Performance

- **Duration:** about 30 min
- **Started:** 2026-10-18T14:03Z (approximate; recorded after the 09-22 close-out)
- **Completed:** 2026-10-18T14:33Z
- **Tasks:** 2 (Task 1 tracer, Task 2 auto)
- **Files modified:** 3

## Accomplishments

- **ADR-40 (Task 1, tracer).** The single pipeline-version bump: composite `bag_feature_key` (one part is the id itself, several joined by `+` in contract order, never sorted), the per-part pipeline with the two guards removed, the one `1.0.0` to `1.1.0` commit pinned by `git log -S`, `attention.h5` 1.1 (datasets and attrs), `result.json` 1.1.0 keys, exact class contributions with stored logits, the one torch-free reader and `verify_inference.py`, the D-44 hand-off fixture for Phase 14, and the additive API and worker changes. No `calibrated` key, no second bump.
- **ADR-41.** `dual_path_abmil` (V1 to V5 in one class on a backward-compatible ABMIL hook), the per-patch forward, the exact parameter counts (V0 328,835; V1/V2 330,627; V3 594,563; V4/V5 627,875), config and contract rules, model card 1.1 with CR-01, the P1 to P6 and R-24 deviations, the LayerNorm-preserved test signal, licence propagation to V1/V3/V4/V5, V6/V7 not implemented.
- **ADR-42.** Identical frozen folds on one runner, the pre-registered H1-H3 with the corrected repeated-CV t-test and Holm, the labelled paper-style column, small-n wording as code, honesty labels, run layout, the refit rule per variant, the frozen refit set (`refit-set/1.0`), deployment by pre-registration, the FUS-05 sensitivity, budget and device, and the eight planning decisions taken against CONTEXT text.
- **ARCHITECTURE.** "Phase 9 multi-part prediction" flow, the `attention.h5` 1.1 and `result.json` 1.1.0 tables under On-disk artifacts, "Phase 9: the dual-path model and the ablation" (model diagram and variant table, command-to-output map, exit codes, run layout, schema table for `comparisons.json`, `table5.json`, `site_effect.json`, `frozen_set.json`, `cv_split_patient_v1.json`), refreshed component, CLI, API and on-disk rows. The stale Phase 8 "predict refuses multi-encoder models" row is corrected.
- **experiments/README.** Layout rows, status paragraph, and the "Phase 9 Table-5 ablation" runbook (ground rules, preconditions, the ten-step command sequence with quoted repo-root-relative paths, the registered-id table, stage descriptions, exit codes with reason codes, the exit-9 policy, outputs).

## Task Commits

1. **Task 1: ADR-40 and the ARCHITECTURE inference 1.1 sections (tracer)** - `240aa49` (docs)
2. **Task 2: ADR-41/42, dual-path and ablation architecture, runbook** - `4b573d2` (docs)

**Plan metadata:** the docs(09-27) commit that carries this file.

Tracer gate auto-approved (user policy: auto-approve if green): after committing Task 1 the tracer `<verify>` (ADR-40 title, `class_contribution` in ARCHITECTURE, no ADR-25, empty identifier diff gate) was re-run and was green before Task 2 started.

## Acceptance records

- ADR count before Task 1: 38 (`grep -c '^## ADR-'`); after Task 2: 41, an increase of exactly 3 (ADR-40, ADR-41, ADR-42). `grep -c '^## ADR-25'` is 0.
- Precondition `grep -c '^## ADR-39' docs/DECISIONS.md` = 1 was met.
- Diff gate over the added lines of the three files: 0 identifiers (`slide_/ext_/feat_/inf_/job_/pat_` + 16 hex, TCGA barcodes), checked before each commit.
- `src/ai/tests/test_datasets_docs.py` (scans the docs for identifiers): 9 passed after both tasks.

## Files Created/Modified

- `docs/DECISIONS.md` - ADR-40, ADR-41, ADR-42 inserted before "Not yet decided"
- `docs/ARCHITECTURE.md` - header, component and CLI rows, Phase 9 flow, artifact tables, dual-path/ablation section, API rows, on-disk tree
- `experiments/README.md` - status, layout rows, Phase 9 Table-5 ablation runbook

## Decisions Made

- ADR order follows the plan: (b) is ADR-40, (a) is ADR-41, (c) is ADR-42. ADR-41 and ADR-42 reference each other and ADR-39/38 by number.
- ADR (a)'s heading is written without backticks so the plan's verification string (`dual_path_abmil: AGDPF-Net adapted to WSI MIL`) matches literally.
- Wording rules for outcomes: the docs say the ablation "can report an interval and a conclusion code; it cannot establish equivalence"; the banned phrases appear only inside the description of the renderer's ban list. The deployed-variant text says the flag makes a model the UI default and "says nothing about which variant performed best".
- The runbook marks every command that depends on real data or a GPU as a user-run step; none was executed.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Stale statements in ARCHITECTURE corrected where this plan touched them**
- **Found during:** Task 1
- **Issue:** the API-contract row for `POST /predict` still described the Phase 8 refusal of multi-encoder models, which 09-07/09-08 removed, and the `/models`, `/inference`, `inference/results.py` and `pipeline.py` rows predated Phase 9.
- **Fix:** rewrote those rows from the shipped code (`submit_prediction`, `ModelInfo`, `InferenceResult`).
- **Files modified:** docs/ARCHITECTURE.md
- **Commit:** 240aa49

**2. [Rule 1 - Bug] Plan text wording replaced by the code's actual behaviour**
- **Found during:** Task 2
- **Issue:** CONTEXT says the source guard forbids `torch.optim`; the shipped guard test forbids importing `train_mil`, `run_cv` and `torch`. `experiments/README.md` described `eval_protocol.yaml` as frozen v1 with v2 as the only change; it is v3 (ADR-38).
- **Fix:** documented the code's behaviour and refreshed the layout row.
- **Files modified:** docs/DECISIONS.md, experiments/README.md
- **Commit:** 4b573d2

---

**Total deviations:** 2 auto-fixed (2 documentation corrections, Rule 1). **Impact on plan:** none on scope; both keep the docs equal to the code.

## Issues Encountered

- The first Task 2 verify run failed silently: the ADR (a) heading carried backticks around `dual_path_abmil`, so the literal title grep did not match. The heading was changed and the verify re-run to green before committing.
- One Bash call (a python heredoc followed by a verify chain) was denied by the permission layer; it was re-issued as separate edits and checks with no change in content.

## Known Open Items (not caused by this plan)

- `AGENTS.md` still says the API "refuses multi-encoder prediction until Phase 9" and carries the Phase 8 test counts; it is not in this plan's files and is owned by 09-28 (the `dual_path_abmil` convention, new CLIs, measured counts).
- `docs/TODO.md` and `.planning/REQUIREMENTS.md` traceability are 09-28's.
- `cv_common.check_protocol` (`run_cv.py --check-protocol`) is not role-aware for a `cv.role: sensitivity` config (09-21 deferred-items.md). The runbook does not use it for the sensitivity configs and ARCHITECTURE does not claim it does.
- `docs/DEV_GUIDE.md` still lists exit codes 0 to 8; exit 9 (`refit_uninformative`) is documented in the README runbook, ARCHITECTURE and ADR-38/42 but the shared table in DEV_GUIDE was outside this plan's file list.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 09-23..09-26 can follow the README runbook step by step; their real results must go into the run directory and their own reports, not into ADR-42.
- 09-28 owns AGENTS.md, docs/TODO.md and REQUIREMENTS.md; the stale AGENTS.md sentence above is the one to fix.

## Known Stubs

None. (The runbook placeholders `<run id printed by --estimate>` and `<inf id>` are operator inputs, not stubs.)

## Threat Flags

None. The only boundary crossed is run evidence into committed docs; only symbols, counts, plan ids and sha prefixes already present in earlier ADRs appear (T-09-104), and the ADR numbering precondition held (T-09-105).

## Self-Check: PASSED

- FOUND: docs/DECISIONS.md, docs/ARCHITECTURE.md, experiments/README.md
- FOUND commits: 240aa49, 4b573d2
- ADR-40, ADR-41 and ADR-42 headings present (3 new, 41 total); no ADR-25; identifier diff gate 0.

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*
