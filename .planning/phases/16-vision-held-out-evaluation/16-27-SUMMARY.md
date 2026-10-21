---
phase: 16-vision-held-out-evaluation
plan: 27
subsystem: evaluation
tags: [real-data, main-checkout, seed-refits, freeze, access-set-review, user-approval, d-05, d-06, d-08, test-unspent]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "16-26 real preflight run directory experiments/runs/20261021-0558_heldout_74321782 (pass 19/19, TRAINED-ON-REAL) and the user's approval of the plan pins and the V4 seed refits"
  - phase: 16-vision-held-out-evaluation
    provides: "16-25 runbook (experiments/README.md, Phase 16 held-out evaluation) and ADR-49/ADR-50"
provides:
  - "Two auxiliary V4 seed refits (seeds 3337 and 3338) trained on the development set only, in the git-ignored run directory"
  - "Frozen real access set test/test_access_set.json (heldout-access-set/1.0): 38 members, 6 aliases, 20 derived recipes, subject_sha256 226dbafc..."
  - "User review of the frozen set before the unlock (reply recorded verbatim: approved)"
affects: [16-01 unlock, 16-02 card update, 16-28 report and card update]

actuals:
  tokens: 6000
  tasks: 3
  commits: 0

tech-stack:
  added: []
  patterns:
    - "The freeze is a one-way pre-unlock artifact: written once, hashed twice in the manifest (top-level subject_sha256 and freeze.subject_sha256), reviewed by the user, and the lock stays absent until the separate unlock plan"

key-files:
  created:
    - ".planning/phases/16-vision-held-out-evaluation/16-27-SUMMARY.md"
    - "experiments/runs/20261021-0558_heldout_74321782/aux/seed_refits/V4_seed3337/ (git-ignored)"
    - "experiments/runs/20261021-0558_heldout_74321782/aux/seed_refits/V4_seed3338/ (git-ignored)"
    - "experiments/runs/20261021-0558_heldout_74321782/test/test_access_set.json (git-ignored)"
  modified:
    - "experiments/runs/20261021-0558_heldout_74321782/run_manifest.json (git-ignored; subject_sha256 and freeze block recorded)"

key-decisions:
  - "16-27: user approved the frozen access set (38 members: 6 frozen, 30 fold, 2 seed; 6 aliases; 20 recipes; subject 226dbafcb584) before the unlock; reply recorded verbatim: \"approved\""
  - "The access-set file sha256 679e2ac12eb0dc22e815a94731534054d54e857038e50558d1e3d88a87089a94 and subject_sha256 226dbafcb584ce2ea09bac34deea385f9bfa6df394ed4a05f8788457a98648b0 are the identity the unlock (16-01) must find unchanged on disk"

patterns-established:
  - "Counts-only evidence: this SUMMARY carries counts, timings and hash prefixes only; no metric value, slide id or TCGA identifier"

requirements-completed: [EVV-01, EVV-02]

coverage:
  - id: D1
    description: "Seed refits trained on the development set only (split.refit, 102 slides, val 18), fixed-epoch rule, temperature equal to frozen:V4's, test ids absent, weights differ from frozen:V4, not registered, refit manifests test_access_count 0"
    requirement: "EVV-02"
    verification:
      - kind: integration
        ref: "$PY experiments/evaluate_test.py --config experiments/configs/heldout_eval.yaml --stage seed-refits --run-dir 20261021-0558_heldout_74321782 (exit 0), then the Task 1 verify command (VERIFY-OK ['V4_seed3337','V4_seed3338']) and test ! -e $LOCK"
        status: pass
    human_judgment: false
  - id: D2
    description: "The real access set is frozen once with the complete, correct membership (6 frozen, 30 fold, 2 seed, 6 aliases, deployed frozen:V4, 20 derived recipes) and the leakage re-check passes 38/38"
    requirement: "EVV-01"
    verification:
      - kind: integration
        ref: "$PY experiments/evaluate_test.py --config experiments/configs/heldout_eval.yaml --stage freeze --run-dir 20261021-0558_heldout_74321782 (exit 0), then the Task 2 verify command (VERIFY-OK) and test ! -e $LOCK"
        status: pass
    human_judgment: false
  - id: D3
    description: "The user reviewed the frozen access set and confirmed nothing that should touch the test is missing (reply recorded verbatim)"
    requirement: "EVV-01"
    verification: []
    human_judgment: true
    rationale: "A consent decision of the user (T-16-90); there is no automated check of consent, the verbatim reply is the audit record"

# Metrics
duration: 25min
completed: 2026-10-21
status: complete
---

# Phase 16 Plan 27: Seed refits and real freeze Summary

**The real access set is frozen and user-approved with the test still unspent: two development-only V4 seed refits (3337, 3338), then a 38-member heldout-access-set/1.0 file (6 frozen, 30 fold, 2 seed; 6 aliases; 20 recipes; subject 226dbafcb584) approved by the user ("approved") before the unlock**

## Performance

- **Duration:** about 25 min of active execution (seed-refit stage 752.8 s; freeze under a minute; the checkpoint wait is excluded)
- **Completed:** 2026-10-21
- **Tasks:** 3 (1 tracer, 1 auto, 1 blocking-human review)
- **Files modified:** 0 tracked (only this SUMMARY and the planning state files)

## Accomplishments

- Task 1 (tracer): the two V4 seed refits trained on the development set only and passed the plan's verify.
- Task 2: the real access set was frozen once, with a passing leakage re-check over all 38 members.
- Task 3: the user reviewed the frozen set and replied "approved".
- The test is unspent: `data/eval_locks/` does not exist, the lock file is absent, `test_access_count` is 0.

## Task Commits

No task produced a tracked file change (the plan declares only git-ignored outputs):

1. **Task 1: Seed refits on the development set** - no commit (git-ignored output)
2. **Task 2: Freeze the real access set** - no commit (git-ignored output)
3. **Task 3: [USER] Review of the frozen access set** - no commit (decision only)

**Plan metadata:** recorded by the docs commit that adds this SUMMARY, STATE.md and ROADMAP.md.

## Task 1 results: seed refits (development, in-sample, not performance)

Command (repo root, default device from the Phase 9 V4 refit manifest, GPU lease not_required): `"$PY" experiments/evaluate_test.py --config experiments/configs/heldout_eval.yaml --stage seed-refits --run-dir 20261021-0558_heldout_74321782`. Exit 0. The tracer verify printed `VERIFY-OK ['V4_seed3337','V4_seed3338']` (re-run once, passed). Log: `16-27-seed-refits.txt` in the session scratchpad.

| Item | Seed 3337 | Seed 3338 |
|---|---|---|
| Exit | 0 | 0 |
| Duration | 366.8 s | 384.2 s |
| Epochs | 10 (fixed-epoch rule) | 10 (fixed-epoch rule) |
| training.refit.seed | 3337 | 3338 |
| Temperature | equal to frozen:V4's (1.7577173703790159) | equal to frozen:V4's |
| test_ids_absent | true | true |
| Training ids | split.refit (102 slides, val 18) | split.refit (102 slides, val 18) |
| Weights sha256 prefix | 1efe70191106 (not 1d7b92f4cc49, the frozen:V4 weights) | 6d12cd403907 (not 1d7b92f4cc49) |
| Registered | no | no |
| Refit manifest test_access_count | 0 | 0 |

- Checkpoints `tcga_nsclc_aux_v4_seed3337` and `tcga_nsclc_aux_v4_seed3338`; files per seed: `seed_refit.json`, `run_manifest.json`, checkpoint.
- Device cpu (Phase 9 V4 refit manifest); no GPU lease needed, so exit 5 handling did not apply (T-16-91 not triggered).
- Total stage time 752.8 s against the projection of 655.1 s and the limit of 10 800 s. `evv02_partial` false; `deviations` empty.

## Task 2 results: freeze

Command: same CLI with `--stage freeze --run-dir 20261021-0558_heldout_74321782`. Exit 0. The Task 2 verify printed `VERIFY-OK`. Log: `16-27-freeze.txt` in the session scratchpad.

| Item | Value |
|---|---|
| Schema | heldout-access-set/1.0 |
| Run | 20261021-0558_heldout_74321782 (TRAINED-ON-REAL) |
| Members | 38 = 6 frozen + 30 fold + 2 seed |
| Frozen members | V0 dd5681a1820a, V1 8ffa26551d31, V2 deef5c8eb58e, V3 e51d84ac94eb, V4 1d7b92f4cc49 (deployed), V5 8b275c759b34 |
| Fold members | V0 and V4 x repeats 0-2 x folds 0-4 (30) |
| Seed members | seed:V4:3337, seed:V4:3338 |
| Aliases | six `registered:<model_id>` aliases, one on each frozen member's `aliases` |
| deployed_member_id | frozen:V4 |
| Derived recipes | 20: `rand:frozen:{V0,V4}:{attention_uv,instance_encoder}:{1337..1341}` |
| subject_sha256 | 226dbafcb584ce2ea09bac34deea385f9bfa6df394ed4a05f8788457a98648b0, recorded in run_manifest.json top-level `subject_sha256` and in `freeze.subject_sha256` |
| Access-set file sha256 | 679e2ac12eb0dc22e815a94731534054d54e857038e50558d1e3d88a87089a94 |
| Pins | plan 74321782, protocol bc8594450a82, split f3f3b5dd45e0, test set 809bb4c70f2f, frozen set 6db0600fd7af, ablation run 20261018-1435_ablation_6369376e |
| Leakage re-check | 38/38 members; gates frozen_set, registrations_v1_v5, deployed_v4, split_and_v0 all pass |
| Preflight reference | preflight.json pass 19/19 (16-26) |
| Prior test inferences | none |
| Test access count | 0; lock file absent |
| Identifier hygiene | no TCGA identifiers in the access-set file |

The orchestrator independently confirmed: 38 members (6/30/2), 6 aliases, 20 derived recipes, deployed frozen:V4, subject recorded twice, lock absent, real cards unchanged.

## Task 3: the review (blocking-human)

The user was shown the freeze summary (counts per role, the aliases, the 20 recipe ids, the preflight pass items, the prior-peek counts per model, which are none) and asked to confirm that nothing that should touch the test is missing, since anything added after the unlock would be reported forever as access #2.

**User reply (verbatim):** "approved"

Meaning: the frozen subject 226dbafc... is the subject of the single access. A missing member would have required a new run directory and a new freeze; none was reported.

## Real-state checks (before writing this SUMMARY)

- `data/eval_locks/` does not exist (the lock file is absent)
- `experiments/runs/20261021-0558_heldout_74321782/test/test_access_set.json` exists; its sha256 equals 679e2ac12eb0... above
- six real `data/models/checkpoints/*/model_card.json` sha256 unchanged against the before-snapshot (`sha256sum -c --quiet` clean)
- `git status --porcelain` empty at the start of this finalisation; no `evaluate_test.py` stage, lock acquisition or test_lock status CLI was run during it

## Decisions Made

- The user's "approved" freezes the access set as it stands: 38 members, six aliases, 20 recipes, deployed frozen:V4.
- The freeze stands as written once; the unlock (16-01) must find the same subject (226dbafc...) on disk.

## Deviations from Plan

None - plan executed exactly as written. No code changes, no tracked file changes outside the planning state files, no task commits.

## Issues Encountered

None. Both stages exited 0 on the first run; the seed-refit total ran about 15% over its projection (752.8 s against 655.1 s), far inside the budget.

## Hand-offs for 16-01 (the unlock)

- 16-01 is THE unlock: `evaluate_test.py --stage run --run-dir 20261021-0558_heldout_74321782 --confirm-unlock`, per the runbook in `experiments/README.md`. Run it ONLY after the user's explicit approval at 16-01's own checkpoint; the approval recorded here covers the frozen set, not the unlock.
- The subject on disk is 226dbafc... (sha256 226dbafcb584ce2ea09bac34deea385f9bfa6df394ed4a05f8788457a98648b0); the expected member count is 38.
- After the unlock, the test `test_registered_deployed_card_evaluated_access_count_1` must run unskipped at the closure.
- `src/backend/tests/test_phase10_real_heatmap.py` (about 258/273) must follow the lock once the real card is updated in 16-02; see `.planning/phases/16-vision-held-out-evaluation/deferred-items.md`.
- The lock stays absent until 16-01; nothing in this plan acquired it.
- Another session may hold uncommitted Phase 18 planning files; none were touched here.

## User Setup Required

None - no external service configuration required.

## Known Stubs

None. No stub was introduced (no code or UI files changed).

## Threat Flags

None. No new network endpoint, auth path, file access pattern or trust-boundary schema change; the plan ran existing CLIs. Threat register: T-16-89 (seed refits touching test data) mitigated by split.refit only and the 38/38 leakage re-check at the freeze; T-16-90 (member missing, found after the unlock) mitigated by the blocking review above and its verbatim reply; T-16-91 (GPU busy treated as a reason to fall back to CPU) not triggered, device from the Phase 9 manifest and no lease needed.

## Next Phase Readiness

- Ready: 16-01 (the unlock) has its frozen, user-reviewed subject.
- Blocker: none for the plan itself; the unlock needs the user's separate explicit approval at 16-01's checkpoint.

## Self-Check: PASSED

- FOUND: `experiments/runs/20261021-0558_heldout_74321782/test/test_access_set.json` (sha256 679e2ac12eb0...)
- FOUND: `experiments/runs/20261021-0558_heldout_74321782/aux/seed_refits/V4_seed3337` and `V4_seed3338`
- CONFIRMED absent: `data/eval_locks/` and the lock file
- CONFIRMED unchanged: six real model card sha256
- No task commits expected (no tracked outputs), none missing

---
*Phase: 16-vision-held-out-evaluation*
*Completed: 2026-10-21*
