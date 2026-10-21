---
phase: 16-vision-held-out-evaluation
plan: 28
subsystem: evaluation
tags: [real-data, main-checkout, attention-stage, same-access, xr-15, d-22, d-39, user-approval]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "16-01 unlock: test/test_access.json, lock access_count 1 for run 20261021-0558_heldout_74321782"
  - phase: 16-vision-held-out-evaluation
    provides: "16-27 frozen access set (38 members, 20 derived recipes, 2 V4 seed refits)"
provides:
  - "test/attention_checks.json (heldout-attention-checks/1.0) and test/attention_access.json (is_new false) in the git-ignored real run directory"
  - "EVV-02 evidence: randomisation (V0, V4), deletion (q 1/5/10/20), fold and seed stability, V4 channel-gate summary, the four caveats, the RNG note"
  - "User review of the attention-check summary (reply recorded verbatim: approved)"
affects: [16-02 REPORT.md section 7 and V0/V4 card attention lines, 16-29 closing]

actuals:
  tokens: 3500
  tasks: 3
  commits: 1

tech-stack:
  added: []
  patterns:
    - "The attention stage reuses the existing access: attention_access.json is_new false, same subject and test-set hashes, the lock count unchanged"

key-files:
  created:
    - ".planning/phases/16-vision-held-out-evaluation/16-28-SUMMARY.md"
    - "test/attention_checks.json inside the git-ignored real run directory 20261021-0558_heldout_74321782"
    - "test/attention_access.json inside the same git-ignored run directory"
  modified: []

key-decisions:
  - "16-28: user approved the held-out attention-check summary (reply recorded verbatim: \"approved\"); the lock count stays 1"
  - "EVV-02 is not partial: the seed refits existed, so seed stability ran (seed_reason null); D-08 partial wording does not apply"
  - "The negative attention_uv rho (V0 -0.27, V4 -0.50) is recorded as the file gives it, with no interpretation; 16-02 must report it plainly in REPORT.md"

patterns-established:
  - "Attention evidence is stated as association only: attention is not explanation; no localisation claim"

requirements-completed: [EVV-02]

coverage:
  - id: D1
    description: "Attention stage ran once under the existing access (exit 0, status pass, lock count still 1, one more evaluation entry, attention_access.json is_new false with identical subject and test-set hashes, run-directory scan clean, real model cards unchanged)"
    requirement: "EVV-02"
    verification:
      - kind: other
        ref: "tracer verify command (VERIFY-OK, run twice) and test_lock status reporting access_count 1 (re-checked read-only before this summary)"
        status: pass
    human_judgment: false
  - id: D2
    description: "attention_checks.json content: randomisation for V0 and V4 (2 stages x 5 seeds, insensitive_to_parameters false for both), deletion q 1/5/10/20 with d CIs and flip rates, fold stability, seed stability (V4 median rho 0.9515), V4 channel-gate summary, the four caveats, the RNG note"
    requirement: "EVV-02"
    verification:
      - kind: other
        ref: "tracer verify command (VERIFY-OK, run twice); orchestrator independent re-check of count, flag, seed rho and caveats"
        status: pass
    human_judgment: true
    rationale: "Whether the attention checks are acceptable as the EVV-02 record, including the unfavourable negative attention_uv rho and the wide 30-slide intervals, is the user's judgment; the user reviewed the summary at Task 3 and replied approved"

# Metrics
duration: 30min
completed: 2026-10-21
status: complete
---

# Phase 16 Plan 28: held-out attention checks under access 1 Summary

**The attention stage ran once under the existing access (exit 0, 361 s wall on cpu, lock still at access 1, one more evaluation on the same access) and the user approved the recorded checks; attention is not explanation: nothing here validates localisation.**

## Performance

- **Duration:** about 30 min active (about 25 min for Tasks 1 and 2 plus this wrap-up); the checkpoint wait is excluded
- **Completed:** 2026-10-21
- **Tasks:** 3 (1 tracer, 1 evidence record, 1 blocking-human review)
- **Commits:** 1 (the docs commit; Tasks 1 and 2 produced no task commit, outputs are git-ignored)

## Stage result

| Item | Value |
|---|---|
| Command | `experiments/evaluate_test.py --config experiments/configs/heldout_eval.yaml --stage attention --run-dir 20261021-0558_heldout_74321782` (once, detached, device cpu) |
| Exit / status | 0 / pass; honesty level TRAINED-ON-REAL; stdout last line `Held-out test accessed 1 time(s)` |
| Wall time | 361 s (2026-10-21T07:06:43Z to 07:12:44Z) |
| `test/attention_access.json` | schema test-access/1.0; is_new **false**; access_index 1; test_access_count 1; subject_sha256 prefix 226dbafcb584 and test_set_sha256 prefix 809bb4c70f2f, both equal to `test/test_access.json` |
| Lock after (`test_lock status`) | access_count **1** (re-checked read-only at the start of this wrap-up); one lock record; accesses 1; evaluations on that access 2 (the run, then this attention stage); refusals empty |
| Lock file sha256 prefix | 51def041de3707 after (3d47997e574a after the unlock); the zero-byte `.json.lock` sidecar is TestLock's own advisory file |
| Manifest | run completed, reruns empty, deviations empty, evv02_partial false; `attention` record: is_new false, n_recipes 20, variants V0 and V4, scan clean (27 files) |
| Run-directory scan | 27 files, 0 test-id hits, 0 identifier hits, clean |
| Real model cards | unchanged (sha256 check) |
| Seed refits | present (access set holds 2 seed members), so seed stability ran (EVV-02 is not partial) |

`experiments/attention_checks.py` was never run on the test; no `--confirm-unlock`, `--new-test-access`, `--rerun` or recipe was used. This wrap-up ran no evaluate_test.py stage and did not touch the lock.

All figures: **held-out estimate (site-disjoint test; 30 patients, 5 institutions; test accessed 1 time(s))**, 30 slides, patient-cluster bootstrap B=10 000, percentile 95% CI. Deployed member frozen:V4. Top-k fraction for Jaccard 0.1.

## Randomisation (D-23): trained attention versus attention of randomised copies

Per slide Spearman rho between the trained attention and the attention after cumulative randomisation (20 frozen recipes: 2 variants x 2 stages x 5 seeds; 150 slide-seed rows per stage, none undefined).

| Variant | Stage | Median rho (median of per-slide values; 95% CI is of the mean) | Mean rho | Median abs rho | Mean top-10% Jaccard |
|---|---|---|---|---|---|
| V0 | attention_uv | -0.2699 (CI -0.3202 to -0.2348) | -0.2769 | 0.2699 | 0.1366 |
| V0 | instance_encoder | -0.0057 (CI -0.0108 to 0.0576) | 0.0206 | 0.0352 | 0.0719 |
| V4 | attention_uv | -0.4974 (CI -0.5460 to -0.4633) | -0.5049 | 0.4974 | 0.0934 |
| V4 | instance_encoder | 0.0131 (CI -0.0200 to 0.0511) | 0.0147 | 0.0579 | 0.0705 |

Flag `insensitive_to_parameters` (rule: median abs rho >= 0.5 at instance_encoder; a flag, not a pass or fail): **false** for V0 and **false** for V4. The flag is evaluated at instance_encoder only; the attention_uv stage is not part of it.

Note recorded as the file gives it: at attention_uv the median rho is negative for both variants and reaches -0.50 for V4, so the randomised attention is systematically anti-correlated with the trained one at that stage, not merely uncorrelated. The flag does not read this stage and the file offers no interpretation; none is claimed here.

## Deletion (D-24): removing the top-attended patches versus random removal

Score: the predicted class's raw softmax probability; 20 random draws, seed 1337. d = mean drop (top removal) minus mean drop (random removal). Flip rates are the share of slides whose predicted class changes (random: mean over draws).

| Variant | q (%) | Mean drop, top | Mean drop, random | d (95% CI) | Flip rate, top | Flip rate, random |
|---|---|---|---|---|---|---|
| V0 | 1 | 0.0260 | -0.0001 | 0.0261 (-0.0180 to 0.0739) | 0.1000 | 0.0000 |
| V0 | 5 | 0.0756 | -0.0002 | 0.0758 (0.0042 to 0.1488) | 0.2333 | 0.0000 |
| V0 | 10 | 0.1198 | 0.0001 | 0.1197 (0.0321 to 0.2093) | 0.3667 | 0.0000 |
| V0 | 20 | 0.1615 | -0.0001 | 0.1616 (0.0625 to 0.2635) | 0.3667 | 0.0000 |
| V4 | 1 | 0.0222 | 0.0000 | 0.0221 (-0.0118 to 0.0578) | 0.0667 | 0.0117 |
| V4 | 5 | 0.1105 | -0.0001 | 0.1106 (0.0262 to 0.2013) | 0.2333 | 0.0067 |
| V4 | 10 | 0.1830 | 0.0000 | 0.1830 (0.0723 to 0.3002) | 0.2667 | 0.0150 |
| V4 | 20 | 0.2613 | -0.0003 | 0.2616 (0.1183 to 0.4121) | 0.4333 | 0.0133 |

D-24 wording from the file: "a larger drop for top-attended patches is consistent with reliance on them; it does not validate localisation".

## Stability (top-10% Jaccard and Spearman rho between attention maps)

| Variant | Comparison | Pairs | Median rho (95% CI of the mean) | Median Jaccard (95% CI of the mean) |
|---|---|---|---|---|
| V0 | fold models within repeat | 900 | 0.4291 (mean 0.4498; 0.4073 to 0.4940) | 0.2821 (mean 0.2898; 0.2577 to 0.3256) |
| V0 | frozen vs fold models | 450 | 0.5596 (mean 0.5595; 0.5153 to 0.6035) | 0.3684 (mean 0.3623; 0.3246 to 0.4014) |
| V4 | fold models within repeat | 900 | 0.6591 (mean 0.6316; 0.5790 to 0.6827) | 0.4226 (mean 0.4189; 0.3863 to 0.4531) |
| V4 | frozen vs fold models | 450 | 0.7044 (mean 0.6898; 0.6385 to 0.7396) | 0.4705 (mean 0.4538; 0.4153 to 0.4930) |
| V4 | seed refits (frozen plus 2 seed members, 3 pairs per slide) | 90 | 0.9515 (mean 0.9471; 0.9361 to 0.9570) | 0.7250 (mean 0.7061; 0.6644 to 0.7439) |

The interval printed beside each row is the file's patient-cluster CI for the mean. Seed stability exists for V4 only (the seed refits are V4); `seed_reason` is null.

## V4 channel-gate summary (association only)

Label from the file: "channel-gate summary, not importance; association only". Mean gate over 30 slides: cnn branch 0.5405, transformer branch 0.5329; attention-weighted gate: cnn 0.5506, transformer 0.5411. Both branches sit near 0.54, no branch dominates; no importance is claimed.

## RNG note (from the file)

Randomisation (D-23 as amended 2026-10-19): the Phase 10 library scheme, with cumulative stages, the seed + stage index per stage and each stage resetting its own module.modules(); the 20 recipes rand:<parent>:<stage>:<seed> describe it. Deletion (D-24 as amended 2026-10-19): the random baseline keeps the Phase 10 library RNG, numpy default_rng((seed, q)) shared across slides, with the mean taken over the random draws.

## Caveats (verbatim, the last key of the file)

1. attention is not explanation (Jain & Wallace 2019)
2. association, not localisation
3. TCGA DX slides have no region annotations, so no localisation accuracy is claimed
4. the top-k gallery is not pathologist-reviewed

## Reading of the checks (no spin)

Favourable under the plan's wording: the insensitive_to_parameters flag is false for both variants (attention at the instance encoder is uncorrelated with the trained attention after randomisation); top-attended removal lowers the predicted-class probability far more than random removal for both variants, with d CIs excluding 0 at q 5, 10 and 20 and flip rates 0.23 to 0.43 against about 0.00 to 0.015; V4 attention is the more stable of the two (fold rho 0.66 to 0.70 against 0.43 to 0.56) and V4 seed stability is high (median rho 0.95).

Unfavourable or limited: the d CIs at q 1 include 0 for both variants (the effect is not distinguishable from zero at the smallest removal); every interval is wide (30 slides); V0 attention is only moderately stable across fold models (median rho 0.43 within repeat, Jaccard 0.28); the attention_uv stage shows a strong negative rho (V4 -0.50) that the flag does not cover. Consistent with reliance on top-attended patches, it does not validate localisation, and attention is not explanation.

## Task status

| Task | Status | Commit |
|---|---|---|
| 1 (tracer): run the stage | done; verify command passed twice (tracer gate re-run) | none, git-ignored outputs only |
| 2: record the evidence | done; the privacy scan passed | the docs commit of this plan |
| 3 (blocking-human): the user's review of the attention-check summary | done | none |

**User reply at Task 3 (verbatim):** "approved"

The user's review is the human judgment for the attention summary (coverage D2).

## Deviations from Plan

None - plan executed exactly as written. The seed refits existed, so the D-08 branch (EVV-02 partial) did not apply.

## Hand-offs

**For 16-02 (REPORT.md section 7 and the V0/V4 card attention lines):** read `test/attention_checks.json` of the real run (git-ignored; re-derive from the file, do not copy from this summary). On the card, the CI printed next to a median rho is the CI of the per-slide mean, not of the median; label it accordingly. The negative attention_uv rho (V0 about -0.27, V4 about -0.50) must be reported plainly in REPORT.md, not explained away; the file offers no interpretation and none should be invented. Carry the four caveats verbatim and keep the sentence that attention is not explanation.

**For 16-29:** EVV-02 is not partial: seed stability ran (seed_reason null, evv02_partial false in the manifest). The lock stays at access_count 1; no further evaluate_test.py stage is needed for attention.

## Known Stubs

None. The plan created no source code.

## Threat Flags

None.

## Self-Check: PASSED

- Lock `test_lock status` re-run read-only before finalising: access_count 1.
- SUMMARY file present; the run-directory attention outputs were verified by the tracer verify (VERIFY-OK twice) and the orchestrator's independent check.
- No task commits were expected (git-ignored outputs); the docs commit hash is recorded in STATE history.
- Privacy scan (`scan_public_payload`, forbid_internal_ids=True) run on the final text before commit.
