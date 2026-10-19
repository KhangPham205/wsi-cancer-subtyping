---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 31
subsystem: evaluation-protocol
tags: [gap-closure, gap-1, gap-2, real-data, protocol-v3, adr-38, pre-registration, user-commit, main-checkout]

requires:
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-21 real CV run 20261015-2325_cv_v0_1d848a6d (source of E and of the v2 byte copy); 07-22 halted refit 20261016-1203_refit_v0_1d848a6d (evidence); 07-25/07-27/07-28/07-29 refit_rule library, --record-refit-rule, registration gate (exit 9) and --dry-run"
provides:
  - "experiments/configs/eval_protocol.yaml protocol v3 (cv.refit canonical block; second amendment record) committed as a user-approved pre-registration"
  - "docs/DECISIONS.md ADR-38 (refit rule, E = 39 for V0, chance-level guard thresholds, back-test, honesty consequences, supersedes 07-CONTEXT D-28/D-29)"
  - "Post-commit proof that --check-protocol, the CV-mode --preflight and the refit-mode check_preregistration all pass under v3"
affects: [07-32, 07-23, phase-09, phase-16]

actuals:
  tokens: 2900
  tasks: 3
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Pre-registration as ONE user-approved commit of exactly the protocol file plus its DECISIONS entry, before the outcome-producing run"
    - "Rule and thresholds written by the CLI (run_cv.py --record-refit-rule), never hand-edited; chain verified against the pilot and CV run byte copies"

key-files:
  created: []
  modified:
    - experiments/configs/eval_protocol.yaml
    - docs/DECISIONS.md

key-decisions:
  - "Protocol v3 fixes the refit rule: fixed E epochs (lower median of the variant's CV-unit best epochs), constant shared lr, final-epoch weights, no early stopping; inner-val is monitoring plus guard only (ADR-38)"
  - "Chance-level guard thresholds (train NLL margin 0.025 below ln k, train balanced accuracy >= 0.6, inner-val ROC-AUC required, chance AUC <= 0.5 with NLL tolerance 0.005) fixed before the v3 refit; stated honestly in ADR-38 as chosen after reading CV-unit and halted-refit metrics"
  - "E = 39 for V0; a guard refusal of the v3 refit is a designed stop, and any further rule change needs protocol_version 4"

requirements-completed: [BAS-04]

coverage:
  - id: D1
    description: "Guard back-test on the real CV units and the halted refit reproduces the planned separation with the canonical v3 thresholds (14/15 CV units pass; fold 0 / repeat 1 and the halted refit refused) and E = 39"
    requirement: BAS-04
    verification:
      - kind: other
        ref: "Task 1 verify block (evaluate_refit_guard over the 15 CV reports and the halted report; refit_epochs == 39)"
        status: pass
    human_judgment: false
  - id: D2
    description: "eval_protocol.yaml is protocol v3 written by --record-refit-rule: canonical cv.refit, one amendment, chain v1 -> v2 -> v3 verified, shared-hparams file and training defaults unchanged"
    requirement: BAS-04
    verification:
      - kind: other
        ref: "experiments/run_cv.py --config experiments/configs/tcga_nsclc_v0_cv.yaml --check-protocol (exit 0, all PASS)"
        status: pass
    human_judgment: false
  - id: D3
    description: "ADR-38 records the rule, E, thresholds, back-test, honesty note, XR-03 exception, exit 9, Phase 9/16 consequences and Supersedes D-28/D-29, with no identifiers"
    requirement: BAS-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_datasets_docs.py (9 passed: ADR numbering, identifier scan)"
        status: pass
    human_judgment: true
    rationale: "Whether the ADR wording states the pre-registration honestly was judged by the user at the Task 2 decision, not by a test"
  - id: D4
    description: "Protocol v3 plus ADR-38 are ONE commit of exactly two files; afterwards both are git-clean and the CV-mode preflight and refit-mode check_preregistration pass before any re-refit"
    requirement: BAS-04
    verification:
      - kind: other
        ref: "Task 3 verify block (git show --name-only HEAD == the two files; --check-protocol, --preflight exit 0; check_preregistration('refit') -> protocol_version 3, canonical refit_rule)"
        status: pass
    human_judgment: false
  - id: D5
    description: "Halted refit run dir and CV run dir read only (sha256 prefixes unchanged)"
    requirement: BAS-04
    verification:
      - kind: other
        ref: "sha256 prefixes before and after (table below), identical"
        status: pass
    human_judgment: false

duration: ~35 min (Task 1 and the continuation; excludes the wait for the user's reply)
completed: 2026-10-17
status: complete
---

# Phase 7 Plan 31: Protocol v3 pre-registration Summary

**Protocol v3 (fixed E = 39 epochs, constant lr, final weights, chance-level guard) plus ADR-38 committed as one user-approved pre-registration commit before the re-refit, after a read-only back-test showed the guard refuses the halted refit and the one failed CV unit while passing the other 14.**

## Performance

- **Duration:** ~35 min active (Task 1 by the first executor, Tasks 2-3 by the continuation; the exact start time was not captured, the ADR amendment record_at is 2026-10-17T02:24:43Z)
- **Completed:** 2026-10-17T02:35:38Z
- **Tasks:** 3 (Task 1 tracer, Task 2 decision checkpoint, Task 3 commit and checks)
- **Files modified:** 2 (`experiments/configs/eval_protocol.yaml`, `docs/DECISIONS.md`)

## Accomplishments

- Guard back-test (read-only, canonical v3 thresholds) over the 15 CV units of `20261015-2325_cv_v0_1d848a6d` and the halted refit `20261016-1203_refit_v0_1d848a6d`, with the outcome the plan required (no threshold changed).
- E computed from the CV unit reports: sorted best epochs [1, 17, 23, 29, 30, 38, 39, 39, 40, 42, 46, 52, 53, 58, 73], lower median E = 39 (the orchestrator recomputed it independently: 39).
- Protocol v3 written by `run_cv.py --record-refit-rule`, chain-checked, and committed together with ADR-38 in one commit approved by the user.
- Post-commit checks all pass; the evidence run directories are byte-identical to before.

## Back-test (Task 1 evidence)

CV units: 14 of 15 pass the guard. Fold 0 / repeat 1 is refused on three checks: train NLL 0.691 vs the 0.668 threshold, train balanced accuracy 0.500 vs 0.6, inner-val ROC-AUC 0.367 (inner_val_not_at_chance).

| Check | Pass / fail over 15 CV units |
|-------|------------------------------|
| train_nll_below_chance | 14 / 1 |
| train_balanced_accuracy | 14 / 1 |
| inner_val_auroc | 15 / 0 |
| inner_val_not_at_chance | 14 / 1 |

Passing CV units: train NLL <= 0.650, train balanced accuracy >= 0.695, lowest passing inner-val AUC 0.469 (with NLL 0.683).

Halted refit: refused by `train_nll_below_chance` (0.688 vs 0.668) and `train_balanced_accuracy` (0.559 vs 0.6); its inner-val AUC 0.531 passes the AUC checks, so the refusal rests on the train-side checks.

Context correction recorded in ADR-38: 14 units reached epoch 7 with inner-val loss 0.684-0.693 and the 15th stopped at epoch 6 on the plateau; 12 of 15 units left the plateau between epochs 10 and 37 (median 14); in 11 of 15 the lr was still 1e-4 at the best epoch; 2 of 16 trainings failed under v2.

## v2 -> v3 semantic diff

- `protocol_version`: 2 -> 3 (plus a header comment naming ADR-38).
- `cv.refit` gains the canonical block: rule `fixed_epochs`, `epochs_from: cv_median_best_epoch`, median `lower`, weights `final_epoch`, `lr_scheduler: none`, `early_stopping: none`, `inner_val_role: monitoring_and_guard`, guard {train_nll_margin_below_ln_k 0.025, train_balanced_accuracy_min 0.6, inner_val_auroc_required true, inner_val_chance_auroc_max 0.5, inner_val_chance_nll_tolerance 0.005}.
- `amendments`: one record appended (from_version 2, from_sha256 `ce45108841ca...`, changed_keys [cv.refit], cv_run_id `20261015-2325_cv_v0_1d848a6d`, decision ADR-38, recorded_at 2026-10-17T02:24:43Z).
- Nothing else changed: `check_protocol_chain` returns `[]`; the shared-hparams file and `training_defaults_sha256` are unchanged; `refit_epochs_preview` is 39.

## Hashes

| Item | sha256 prefix |
|------|---------------|
| v2 protocol (committed before; equals the CV run's byte copy) | `ce45108841ca` |
| v3 protocol (committed) | `bc8594450a82` |

Evidence run directories, before this plan's commit and again after the post-commit checks (identical):

| File | Before | After |
|------|--------|-------|
| halted refit `report.json` | `b484c24d1e8f` | `b484c24d1e8f` |
| halted refit `run_manifest.json` | `04128d0a6b1a` | `04128d0a6b1a` |
| halted refit `checkpoint.json` | `e32f4b102dc7` | `e32f4b102dc7` |
| CV run `run_manifest.json` | `668fd2afafd6` | `668fd2afafd6` |

## Task Commits

1. **Task 1: Real back-test, E, v3 drafted by the CLI, chain checked, ADR-38 drafted** - no commit by design (drafts left in the working tree for the decision gate)
2. **Task 2: [USER] Approve protocol v3 and ADR-38** - checkpoint:decision (`gate="blocking-human"`), no commit. User reply, recorded verbatim: `approve-executor-commits`
3. **Task 3: One pre-registration commit and post-commit checks** - `c5627c6` (pre-register): "pre-register(07): protocol v3 - fixed-epoch refit rule + chance-level guard (approved at 07-31)", exactly `docs/DECISIONS.md` (+96) and `experiments/configs/eval_protocol.yaml` (+27/-2).

**Plan metadata:** recorded in the `docs(07-31)` commit that adds this SUMMARY with STATE.md and ROADMAP.md.

## Post-commit checks (Task 3)

- `git status --porcelain` on the two files: empty; `git show --name-only HEAD` is exactly the two files.
- `run_cv.py --check-protocol`: exit 0, every line PASS (protocol, training_defaults, cv_config, amendment chain v1 -> v2 -> v3, refit_rule equals the canonical block, shared_hparams).
- `run_cv.py --preflight` (CV mode): exit 0, all PASS (protocol[cv] now v3, test lock access_count 0, gpu lock free, 120 development slides resolved).
- `cv_common.check_preregistration("refit", ...)`: returns `protocol_version` 3 and the canonical `refit_rule`.
- `tests/test_datasets_docs.py`: 9 passed.

## Decisions Made

- The user approved the pre-registration with `approve-executor-commits`, so the executor made the one commit.
- From this commit the rule and thresholds are fixed; 07-32 runs the refit once, a guard refusal is a designed stop, and any further change needs protocol_version 4.
- 07-CONTEXT.md was not edited here (dated pointer notes for D-28/D-29 come in 07-23 Task 3), so the commit stays exactly two files.

## Deviations from Plan

None - plan executed exactly as written. The back-test outcome, E and the chain check all matched the plan's expectations, so no stop condition fired.

**Total deviations:** 0
**Impact on plan:** none.

## Issues Encountered

None. The unrelated pre-existing modification of `.planning/milestone.lock` was left unstaged and uncommitted throughout.

## Known Stubs

None.

## Threat Flags

None. No new network endpoint, auth path or file-access surface; only a protocol file and a DECISIONS entry changed. Committed text carries counts, metric values, run ids and 12-hex prefixes only (identifier scan test passes).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 07-32 may run: protocol v3 is the committed, user-approved pre-registration; the v3 refit (E = 39), the guard, `--dry-run`, user-approved registration, real backend test and app check follow there.
- BAS-04 closes only in the 07-32 / 07-23 outcome (registered checkpoint, real test, app check); it is not marked complete by this plan.
- The honest limits stay in ADR-38: the refit is not one of the early-stopped fold models behind the 0.739 estimate, and T = 1.205 from fold models is an approximation for the refit.

## Self-Check: PASSED

- `experiments/configs/eval_protocol.yaml` and `docs/DECISIONS.md`: present and git-clean at HEAD of commit `c5627c6`.
- Commit `c5627c6` exists and contains exactly the two files.
- Evidence sha256 prefixes before and after are identical.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-17*
