---
phase: 16-vision-held-out-evaluation
plan: 26
subsystem: evaluation
tags: [real-data, main-checkout, rehearsal, plan-pin-approval, seed-refit-approval, real-preflight, user-approval, d-08, d-09, d-10, d-38, test-unspent]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "16-24 opt-in real development-slide rehearsal (experiments/tests/test_heldout_real_dev_rehearsal.py) and 16-11/16-13 preflight stage and items"
  - phase: 16-vision-held-out-evaluation
    provides: "16-25 runbook (experiments/README.md, Phase 16 held-out evaluation) and ADR-49/ADR-50"
  - phase: 10-vision-product-integration
    provides: "10-03 closure (real development-slide parity reference results)"
provides:
  - "Real development-slide rehearsal passed in the main checkout (scoring, bootstrap and rendering path), no test slide touched"
  - "User approval of the committed held-out plan pins and of the V4 seed refits (reply recorded verbatim)"
  - "Real preflight run directory experiments/runs/20261021-0558_heldout_74321782 (git-ignored) with a passing preflight.json, TRAINED-ON-REAL, test_access_count 0"
affects: [16-27 seed-refits and freeze, 16-01 unlock, 16-28 report and card update]

actuals:
  tokens: 6500
  tasks: 3
  commits: 0

tech-stack:
  added: []
  patterns:
    - "Real-data readiness proven by a read-only preflight whose run directory is git-ignored; the plan file stays byte-identical to its commit (1eb5370) and the lock tree never appears"

key-files:
  created:
    - ".planning/phases/16-vision-held-out-evaluation/16-26-SUMMARY.md"
  modified: []

key-decisions:
  - "16-26: user approved the committed experiments/configs/heldout_eval.yaml pins as committed (1eb5370) and the V4 seed refits; reply recorded verbatim: \"approve\" (seed_refits.enabled stays true; the refits run in 16-27)"
  - "The real preflight is the gate to the freeze: run id 20261021-0558_heldout_74321782 is the --run-dir for 16-27; the test stays unspent (lock directory data/eval_locks does not exist)"

patterns-established:
  - "Counts-only evidence: the SUMMARY of a real-data readiness plan carries timings, counts, hashes prefixes and residuals, never a metric value, slide id or TCGA identifier"

requirements-completed: [EVV-01, EVV-02]

coverage:
  - id: D1
    description: "Real development-slide rehearsal passes in the main checkout without scoring any test slide (subset-of-development and disjoint-from-test assertions, deployed parity 4.77e-07 against 1e-3, clean scan profiles, real data/models/runs/locks unchanged)"
    requirement: "EVV-01"
    verification:
      - kind: integration
        ref: "cd experiments && HELDOUT_REAL_DEV_REHEARSAL=1 $PY -m pytest tests/test_heldout_real_dev_rehearsal.py -rs -s  (1 passed in 646.88s, EXIT=0)"
        status: pass
    human_judgment: false
  - id: D2
    description: "The user confirmed the frozen plan pins and decided the seed refits (reply recorded verbatim)"
    requirement: "EVV-02"
    verification: []
    human_judgment: true
    rationale: "A consent decision of the user (T-16-87); there is no automated check of consent, the verbatim reply is the audit record"
  - id: D3
    description: "Real --stage preflight (no fixture flag, TRAINED-ON-REAL) exited 0 and wrote a run directory whose preflight.json has every item pass and test_access_count 0, with the lock absent"
    requirement: "EVV-01"
    verification:
      - kind: integration
        ref: "$PY experiments/evaluate_test.py --config experiments/configs/heldout_eval.yaml --stage preflight (EXIT=0), then the Task 3 verify command (VERIFY-OK) and test ! -e $LOCK"
        status: pass
    human_judgment: false

# Metrics
duration: 35min
completed: 2026-10-21
status: complete
---

# Phase 16 Plan 26: Real preparation Summary

**Real held-out readiness proven with the test still unspent: a passing real development-slide rehearsal, the user's "approve" on the frozen plan pins and the V4 seed refits, and a TRAINED-ON-REAL preflight (run 20261021-0558_heldout_74321782) with all 19 items pass and the test lock never acquired**

## Performance

- **Duration:** about 35 min of active execution (rehearsal wall time 647 s; preflight under 1 min; the checkpoint wait is excluded)
- **Completed:** 2026-10-21
- **Tasks:** 3 (1 tracer, 1 blocking-human decision, 1 auto)
- **Files modified:** 0 tracked (only this SUMMARY and the planning state files)

## Accomplishments

- Task 1 (tracer): the real development-slide rehearsal passed in the main checkout. Label for every figure below: development, in-sample for refit members, not performance. No metric value is recorded.
- Task 2: the user approved the pins and the seed refits (reply "approve").
- Task 3: the real preflight exited 0 and wrote `experiments/runs/20261021-0558_heldout_74321782/` with `preflight.json` status pass.
- The test is unspent: `data/eval_locks/` does not exist, the lock file is absent, `test_access_count` is 0.

## Task Commits

No task produced a tracked file change (the plan declares only git-ignored outputs):

1. **Task 1: Real development-slide rehearsal** - no commit (run only, test file unchanged)
2. **Task 2: [USER] pins and seed-refit decision** - no commit (plan file stays as committed in `1eb5370`)
3. **Task 3: Real preflight to PASS** - no commit (git-ignored run directory)

**Plan metadata:** recorded by the docs commit that adds this SUMMARY, STATE.md and ROADMAP.md.

## Task 1 results (development, in-sample for refit members, not performance)

Run detached in the main checkout, log in the session scratchpad (`16-26-rehearsal.txt`).

| Item | Value |
|---|---|
| Outcome | `1 passed in 646.88s`, EXIT=0 (not skipped) |
| Slides scored | 120 development slides, 0 test slides (subset-of-development and disjoint-from-test assertions passed twice, including the raw split file) |
| Members scored | 36 (6 frozen + 30 fold + 0 seed) = 4320 prediction rows |
| Deployed parity | max abs logit difference 4.77e-07 against tolerance 1e-3, against 1 stored development result |
| Prediction time | 557.3 s (15.48 s per member; about 588 s for a 38-member equivalent) |
| Bootstrap | B = 10 000 over the 6 frozen artifacts: 87.4 s |
| Peak RSS | 1360 MB |
| Scan profiles | run-dir and published profiles clean |
| Report | 14 sections rendered; V4 and V0 card blocks validated in memory, nothing written |
| Real state | lock absent; `git status --porcelain data/ experiments/runs/ docs/` empty; the six real `model_card.json` sha256 byte-identical to the before-snapshot |

## Task 2: the decision (blocking-human)

Every recomputable pin in `experiments/configs/heldout_eval.yaml` (committed in `1eb5370`) was recomputed read-only and matched, then presented to the user:

| Pin | Value (prefix where long) | Recomputed |
|---|---|---|
| eval_protocol_sha256 | bc8594450a82... (protocol v3) | match |
| cv_split_sha256 | f3f3b5dd45e0... (provenance) | match |
| test_set_sha256 | 809bb4c70f2f... (lock key) | match |
| ablation_run_id | 20261018-1435_ablation_6369376e | match |
| ablation_frozen_set_sha256 | 6db0600fd7af... | match |
| deployed model | tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1 | match |
| frozen variants / fold models | V0-V5; V0, V4 x 3 repeats x 5 folds | match |
| bootstrap, Wilson, ECE, calibration | B 10 000, protocol v3 settings | match |
| inference device | cpu | match |

Seed-refit estimate shown to the user: V4 seeds 3337 and 3338 on cpu (Phase 9 manifest), about 327.6 s each, about 655 s total against the 10 800 s budget.

**User reply (verbatim):** "approve"

Meaning: the pins are approved as committed and the seed refits WILL run (in 16-27). `seed_refits.enabled` was not changed; the plan file stays exactly as committed (`git status --porcelain experiments/configs/heldout_eval.yaml` is empty; last commit `1eb5370`).

## Task 3 results: real preflight

Command (repo root, no `--allow-synthetic-fixture`, default device cpu): `"$PY" experiments/evaluate_test.py --config experiments/configs/heldout_eval.yaml --stage preflight`. Exit 0; log `16-26-preflight.txt` in the session scratchpad. It finished within about one minute.

- **Run id:** `20261021-0558_heldout_74321782` (plan sha256 prefix 74321782...), directory `experiments/runs/20261021-0558_heldout_74321782/` (git-ignored; check-ignore confirmed)
- **Files:** `preflight.json`, `preflight_coverage.json`, `parity.json`, `config.yaml`, `eval_protocol.yaml`, `run_manifest.json`
- **Status:** pass; honesty level TRAINED-ON-REAL; device cpu; test_access_count 0; rerun_count 0; label "preflight check; no held-out result exists yet"
- **Prohibitions kept:** no `--stage run`, no lock acquire (the lock count is read through `access_count()` read-only), no test_lock status CLI, no `attention_checks.py` on test data

### preflight.json items (19, all pass; counts and prefixes only)

| Item | Status | Detail |
|---|---|---|
| plan_git_check | pass | plan committed |
| plan_protocol | pass | protocol v3, sha256 bc8594450a82, agrees |
| split_provenance | pass | split sha f3f3b5dd45e0; sidecar, plan pin and frozen-set pin equal |
| test_set_identity | pass | sha 809bb4c70f2f; n_test 30; plan pin and frozen-set pin equal |
| test_identity | pass | 30 test slides, 30 test patients, 5 test sites, 23 development sites |
| frozen_set | pass | sha 6db0600fd7af; 6 variants; deployed model, sidecar and plan pin equal |
| extraction_pins | pass | 150 pinned, 30 of them test |
| test_lock | pass | key test_set_sha256; access_count 0; mode read_only |
| gate_frozen_set | pass | 6 variants |
| gate_registrations_v1_v5 | pass | V1..V5 registered |
| gate_deployed_v4 | pass | deployed variant V4 |
| gate_split_and_v0 | pass | split sha f3f3b5dd45e0; V0 registered |
| members | pass | 36 members: 6 frozen, 30 fold, 0 seed; deployed member frozen:V4 |
| leakage | pass | 36 members checked, 0 test overlap, test ids absent from all source runs |
| coverage | pass | 30 slides, 30 ok, 0 missing, 0 misaligned; encoders resnet50_trunc_imagenet, convnextv2_tiny_in22k_imagenet, swin_tiny_in22k_imagenet |
| gate_phase8_test_caches | pass | 30 of 30 ok over the same 3 encoders |
| prior_test_inferences | pass | 0 prior inferences, per-model disclosure empty |
| sanitisation_dry_run | pass | 1080 records, 36 members, 30 slides, 0 findings |
| parity | pass | max abs logit difference 4.77e-07 against 1e-3; slide is a development slide; device_eval cpu, device_app cuda:0 |
| recipe_dry_check | pass | 4 recipes (V0 and V4 x attention_uv and instance_encoder), all status ok, attention sums 1.0000 |

`real_data_gates` (frozen_set, registrations_v1_v5, deployed_v4, split_and_v0, phase8_test_caches): all pass. `disclosure` is empty: no prior test inference exists for any model (counts per model: none).

## Real-state checks after Task 3

- `data/eval_locks/` does not exist; the lock file `.../809bb4c70f2f....json` does not exist
- six real `data/models/checkpoints/*/model_card.json` sha256: unchanged (`sha256sum -c --quiet` against the before-snapshot printed nothing)
- `git status --porcelain` empty (whole tree, including data, experiments/runs and docs at the time of the check)
- Task 3 verify command: VERIFY-OK; plan-level verification: Task 1 verify (the same rehearsal test, run with `-s` instead of `-q`, passed; lock absent and tracked tree clean re-checked after Task 3) and Task 3 verify pass, lock file absent

## Decisions Made

- The user's "approve" freezes the committed plan pins as they stand and commits the project to running the two V4 seed refits (EVV-02 can then close with seed stability included, D-08).
- The preflight run directory `20261021-0558_heldout_74321782` becomes the single run directory for 16-27 (seed refits, freeze) and the later unlock.

## Deviations from Plan

None - plan executed exactly as written. No code changes, no tracked file changes outside the planning state files.

## Issues Encountered

None. The preflight passed on the first run, so no gap-closure plan is needed.

## Hand-offs for 16-27

- `RUN_ID` = `20261021-0558_heldout_74321782`; pass it as `--run-dir 20261021-0558_heldout_74321782` to the following stages.
- Seed refits are approved: run `--stage seed-refits` for V4 seeds 3337 and 3338 on cpu (about 11 min, about 655 s against the 10 800 s budget; development set only), then `--stage freeze` and the user review of the freeze summary.
- The members count will become 38 (6 frozen + 30 fold + 2 seed) at the freeze; the preflight counted 36 because the seed members do not exist yet.
- The lock still does not exist and must not be acquired in 16-27 (the unlock is 16-01 with `--confirm-unlock`).
- Another session may hold uncommitted Phase 18 planning files; none were touched here.

## User Setup Required

None - no external service configuration required.

## Known Stubs

None. No stub was introduced (no code or UI files changed).

## Threat Flags

None. No new network endpoint, auth path, file access pattern or trust-boundary schema change; the plan only ran existing read-only CLIs. Threat register: T-16-86 (test touched early) mitigated by the dev-only rehearsal with disjointness assertions and lock-absence checks after every task; T-16-87 (pins frozen without consent) mitigated by the blocking checkpoint with the verbatim reply above; T-16-88 (preflight bypass by fixture mode) mitigated by running the real preflight without the fixture flag.

## Next Phase Readiness

- Ready: 16-27 (seed refits and freeze) can start from the run directory above.
- Blocker: none. The unlock (16-01) stays blocked until 16-27 completes and the user reviews the freeze summary.

## Self-Check: PASSED

- FOUND: `experiments/runs/20261021-0558_heldout_74321782/preflight.json` (status pass, no failing item)
- FOUND: the committed plan pin file unchanged (`git status --porcelain experiments/configs/heldout_eval.yaml` empty; last commit `1eb5370`)
- CONFIRMED absent: `data/eval_locks/` and the lock file
- CONFIRMED unchanged: six real model card sha256
- No task commits expected (no tracked outputs), none missing

---
*Phase: 16-vision-held-out-evaluation*
*Completed: 2026-10-21*
