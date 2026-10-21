---
phase: 16-vision-held-out-evaluation
plan: 01
subsystem: evaluation
tags: [real-data, main-checkout, the-unlock, one-way, user-approval, test-lock, d-02, d-07, d-09, d-38, xr-01, xr-17, test-spent]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "16-26 real preflight (run 20261021-0558_heldout_74321782, 19 of 19 items pass at the time, lock count 0) and 16-27 seed refits plus the frozen, user-approved access set (subject 226dbafcb584)"
  - phase: 10-vision-product-integration
    provides: "10-03 closure (real development-slide parity reference)"
provides:
  - "THE unlock: the site-disjoint held-out test was accessed exactly once (access_index 1, is_new true) by run 20261021-0558_heldout_74321782"
  - "Real test/ outputs of the run directory (git-ignored): predictions for 38 members x 30 slides, attention, metrics, calibration, strata, comparisons, cv_vs_test, aux_metrics"
  - "The lock record at test_access_count 1 (git-ignored eval-locks directory), rendered in every label as 'test accessed 1 time(s)'"
affects: [16-28 attention checks under the existing access, 16-02 report, publish and model-card update]

actuals:
  tokens: 7000
  tasks: 3
  commits: 0

tech-stack:
  added: []
  patterns:
    - "One irreversible access, run detached and keyed on the process (not on a log word), verified from the lock and the run files, recorded as aggregates with the held-out label"

key-files:
  created:
    - ".planning/phases/16-vision-held-out-evaluation/16-01-SUMMARY.md"
  modified: []
  git-ignored-outputs:
    - "run directory 20261021-0558_heldout_74321782, test subdirectory (test_access, predictions, attention h5 file, metrics, calibration, strata, comparisons, cv_vs_test, aux_metrics; the access set from 16-27)"
    - "run directory 20261021-0558_heldout_74321782, run manifest (updated by the unlock)"
    - "eval-locks directory, task tcga_nsclc_luad_lusc, lock record named 809bb4c70f2f (written by TestLock only)"

key-decisions:
  - "16-01: the user approved THE unlock at the blocking checkpoint; reply recorded verbatim: \"approve\""
  - "The consumer identity '16-01' means: the held-out test has been accessed exactly once by this run (run 20261021-0558_heldout_74321782, subject 226dbafcb584, access_index 1)"
  - "From now on nothing may be re-selected, re-tuned, re-calibrated or re-registered because of these results; any code fix is a user-approved --rerun --reason in a gap-closure plan, any model change is a counted second access"

patterns-established:
  - "Aggregates-only evidence: the SUMMARY of the unlock carries counts, ROC-AUC with CIs and the held-out label; no slide id, patient key, inference id or TCGA identifier"

requirements-completed: [EVV-01]

coverage:
  - id: D1
    description: "The user approved THE unlock before it ran (reply recorded verbatim)"
    requirement: "EVV-01"
    verification: []
    human_judgment: true
    rationale: "A consent decision of the user (T-16-92); there is no automated check of consent, the verbatim reply is the audit record"
  - id: D2
    description: "--stage run --confirm-unlock ran exactly once, exited 0, and the held-out test shows test_access_count 1, is_new true, one lock file named after test_set_sha256 (no file named after cv_split_sha256), and every EVV-01 artifact exists"
    requirement: "EVV-01"
    verification:
      - kind: integration
        ref: "Task 2 verify command (test_access.json count 1 and test_set_sha256, six JSON files load, predictions file non-empty, attention h5 file present) -> TASK2-PY-OK; python -m wsi_ai.evaluation.test_lock status ... | grep '\"access_count\": 1' -> LOCKSTATUS-OK"
        status: pass
    human_judgment: false
  - id: D3
    description: "The EVV-01 evidence is recorded as aggregates only with the held-out label; the run directory scan found no identifier"
    requirement: "EVV-01"
    verification:
      - kind: integration
        ref: "wsi_ai.evaluation.cv_analysis.scan_run_dir on the run directory (25 files, 0 test-id hits, 0 identifier hits, clean) and the Task 3 scan_public_payload(forbid_internal_ids=True) on this SUMMARY (no findings)"
        status: pass
    human_judgment: false

# Metrics
duration: 17min
completed: 2026-10-21
status: complete
---

# Phase 16 Plan 01: THE unlock Summary

**The site-disjoint held-out test was accessed exactly once (access 1, test accessed 1 time(s)): 38 members scored on the same 30 test slides in 194 s on cpu, every EVV-01 artifact written, deployed V4 ROC-AUC 0.827 (95% CI 0.653 to 0.960) and V0 0.716 (0.511 to 0.884), shortcut review not triggered**

## Performance

- **Duration:** about 17 min of active execution (the unlock stage itself 194.2 s; the checkpoint wait is excluded)
- **Unlock started (lock acquired):** 2026-10-21T06:59:19Z; **outputs published (metrics.json last):** 2026-10-21T07:02:31Z
- **Tasks:** 3 (1 blocking-human decision, 1 tracer, 1 auto)
- **Files modified:** 0 tracked other than this SUMMARY and the planning state files

## Accomplishments

- Task 1: the user approved THE unlock (reply "approve").
- Task 2: the unlock command ran once and exited 0; the held-out test is spent at access 1.
- Task 3: the EVV-01 evidence below, aggregates only, with the held-out label.
- The consumer identity `16-01` now means: the held-out test has been accessed exactly once by this run.

## Task Commits

No task produced a tracked file change (the plan declares only git-ignored outputs):

1. **Task 1: [USER] Approve THE unlock** - no commit (decision only)
2. **Task 2: Run --stage run --confirm-unlock once and verify** - no commit (git-ignored outputs and lock)
3. **Task 3: Record the EVV-01 evidence** - recorded by the docs commit that adds this SUMMARY

**Plan metadata:** the docs commit that adds this SUMMARY, STATE.md and ROADMAP.md.

## Task 1: the decision (blocking-human)

Presented to the user before the reply (no identifiers):

- **16-26 real preflight** of run `20261021-0558_heldout_74321782`: PASS, 20 of 20 items (plan_git_check, plan_protocol, split_provenance, test_set_identity, test_identity, frozen_set, extraction_pins, test_lock, gate_frozen_set, gate_registrations_v1_v5, gate_deployed_v4, gate_split_and_v0, members, leakage, coverage, gate_phase8_test_caches, prior_test_inferences, sanitisation_dry_run, parity, recipe_dry_check), TRAINED-ON-REAL, device cpu.
- **16-27 frozen access set** (user reply "approved"): heldout-access-set/1.0, 38 members (6 frozen, 30 fold, 2 seed), 6 registered aliases, 20 derived recipes, deployed frozen:V4, subject_sha256 prefix 226dbafcb584 (`226dbafcb584ce2ea09bac34deea385f9bfa6df394ed4a05f8788457a98648b0`), evv02_partial false.
- **16-24 pre-real suite baseline:** src/ai 4466 passed with exactly the 218 known `[rag-build]` failures, 1 skipped; experiments 795 passed + 1 skipped; backend 367 passed + 1 skipped; vitest 413; Playwright 20.
- `git status --porcelain` clean; HEAD d7493ac1b0e13967c6e185a0e8b83785242546dc; stash empty; the eval-locks directory absent (test access count 0); the six real model cards unchanged; no other test, benchmark or stage process running.

**User reply (verbatim):** "approve"

Meaning: the unlock was authorised once, for the frozen subject 226dbafcb584.

## Task 2: THE unlock and the single-access check

**Precondition (re-checked immediately before the command):** the main checkout (`.git` is a directory), branch `planning/v1-clinicgraphrag`, HEAD d7493ac1b0e1, `git status --porcelain` empty, stash empty, lock file and the eval-locks directory absent, no evaluate/pytest/attention process running, run directory holds `test/test_access_set.json` only.

**Command (run once, detached with `setsid nohup`, repo root, device cpu from the plan):**
`src/backend/.venv/bin/python experiments/evaluate_test.py --config experiments/configs/heldout_eval.yaml --stage run --run-dir 20261021-0558_heldout_74321782 --confirm-unlock`

- **Exit:** 0 on the first and only run. No retry was needed, no `--rerun`, `--reason` or `--new-test-access` was used, no code, plan, member or recipe was touched.
- **stdout last line:** `Held-out test accessed 1 time(s)`
- **Summary JSON on stdout:** stage run, status pass, honesty_level TRAINED-ON-REAL, is_new true, access_index 1, test_access_count 1, rerun_count 0, n_members 38, n_slides 30, n_predictions 1140 (38 x 30), device cpu, torch_threads 12, subject_sha256 prefix 226dbafcb584.
- **Stage time:** run 194.2 s (manifest `stage_seconds`); run manifest status completed, deviations empty, evv02_partial false.

### Single-access evidence

| Check | Result |
|---|---|
| `test/test_access.json` | schema test-access/1.0; test_access_count 1; access_index 1; is_new true; reason null; acquired_at 2026-10-21T06:59:19Z |
| test_set_sha256 | prefix 809bb4c70f2f (equals the plan's pin) |
| subject_sha256 | prefix 226dbafcb584 (equals the frozen subject; the lock's one access entry carries the same) |
| lock sha256 after (`lock_file_sha256_after`) | prefix 3d47997e574a |
| `test_lock status --cv-split ...` | access_count 1, task tcga_nsclc_luad_lusc, key = test_set_sha256 (exit 0) |
| Lock file content | schema test-lock/1.0; access_count 1; exactly one access; refusals empty; git_commit d7493ac1b0e1; honesty TRAINED-ON-REAL; subject_kind heldout_access_set; new_access_flag false |
| listing of the task's lock directory | exactly one lock record named after the test_set_sha256 (prefix 809bb4c70f2f), plus its zero-byte advisory-lock sidecar with the same stem and a lock suffix (a zero-byte file TestLock creates for locking, same stem); no file named after cv_split_sha256 (0 matches) |
| the eval-locks directory | contains only the `tcga_nsclc_luad_lusc` subdirectory |
| Test subdirectory files present | test_access_set, test_access, predictions (679 080 bytes), attention h5 (51 455 656 bytes), metrics, calibration, strata, comparisons, cv_vs_test, aux_metrics (all JSON except the predictions JSON-lines and the h5) |
| Run top level | preflight.json, preflight_coverage.json, parity.json, run_manifest.json, config.yaml, eval_protocol.yaml, aux/ |
| Count and label in each JSON | test_access_count 1 in test_access.json, run_manifest.json, metrics, calibration, strata, comparisons, cv_vs_test, aux_metrics; the label "held-out estimate (site-disjoint test; 30 patients, 5 institutions; test accessed 1 time(s))" on the six result files |

Note on `preflight.json`: it is the pre-unlock record written by 16-26 and keeps its original `test_access_count` 0 and label "preflight check; no held-out result exists yet" (a historical record, deliberately not rewritten); it is the only JSON of the run that does not read count 1. `test_access_set.json` (frozen in 16-27) and `parity.json` and `preflight_coverage.json` carry no count field.

**Task 2 verify:** the plan's automated command printed `TASK2-PY-OK`; the `test_lock status | grep '"access_count": 1'` check printed `LOCKSTATUS-OK`. (A first attempt of my own re-run mis-quoted the interpreter path with its space and ran nothing; it was repeated correctly and read only.)

## Task 3: the EVV-01 evidence (aggregates only)

All figures: **held-out estimate (site-disjoint test; 30 patients, 5 institutions; test accessed 1 time(s))**, positive class LUSC, calibrated with each checkpoint's own temperature (never fitted on the test), patient-cluster stratified bootstrap B=10 000 with a percentile 95% interval, seed 1337.

### Test set

| Item | Value |
|---|---|
| Patients / slides / institutions | 30 / 30 / 5 |
| Class counts | LUAD 15, LUSC 15 |
| Members scored | 38 (6 frozen, 30 fold, 2 seed); predictions 38 x 30 = 1140 |
| Deployed member | frozen:V4 (weights sha256 prefix 1d7b92f4cc49, temperature 1.7577) |

### V4 (deployed) and V0

| Member | ROC-AUC (95% CI) | Accuracy (95% CI) | Balanced accuracy (95% CI) | Confusion matrix (rows true LUAD, LUSC; columns predicted LUAD, LUSC) | Brier (95% CI) | ECE equal-mass 5 bins (95% CI) |
|---|---|---|---|---|---|---|
| V4 deployed (weights 1d7b92f4cc49) | 0.8267 (0.6533 to 0.9600) | 0.7667 (0.6000 to 0.9000), Wilson 0.5907 to 0.8821 | 0.7667 (0.6000 to 0.9000) | [[11, 4], [3, 12]] | 0.1845 (0.0877 to 0.2954) | 0.1110 (0.0581 to 0.2914) |
| V0 (weights dd5681a1820a) | 0.7156 (0.5111 to 0.8844) | 0.6000 (0.4333 to 0.7667) | 0.6000 (0.4333 to 0.7667) | [[9, 6], [6, 9]] | 0.2273 (0.1479 to 0.3123) | 0.1812 (0.1047 to 0.3655) |

With 30 slides every interval is wide; no interval excludes the value of the other member.

### Other frozen variants (descriptive only, ROC-AUC with 95% CI)

V1 0.8133 (0.6311 to 0.9600); V2 0.8578 (0.7021 to 0.9733); V3 0.8133 (0.6354 to 0.9556); V5 0.7956 (0.6089 to 0.9467).

### Comparisons (descriptive only, family "none", no multiplicity correction)

Paired ROC-AUC difference with a paired patient-cluster stratified bootstrap, plus an exact two-sided McNemar test on the discordant slides. Every 95% interval includes 0.

| Pair | Delta ROC-AUC (95% CI) | McNemar discordant (b, c), exact p |
|---|---|---|
| T-H1 V4 minus V3 | 0.0133 (-0.0178 to 0.0533) | 1, 1; p 1.0 |
| T-H2 V3 minus V1 | 0.0000 (-0.0444 to 0.0400) | 0, 1; p 1.0 |
| T-H3 V4 minus V0 | 0.1111 (-0.0222 to 0.2622) | 5, 0; p 0.0625 |
| T-D1 V1 minus V2 | -0.0444 (-0.1422 to 0.0356) | 3, 0; p 0.25 |
| T-D2 V5 minus V4 | -0.0311 (-0.0978 to 0.0311) | 1, 0; p 1.0 |

### Model-selection estimate beside the held-out estimate (cv_vs_test.json)

| Member | CV mean ROC-AUC, 5x3 site-preserved CV, development set (corrected 95% CI) | Held-out ROC-AUC | CV minus held-out |
|---|---|---|---|
| V4 | 0.8236 (0.7586 to 0.8886) | 0.8267 | -0.0031 |
| V0 | 0.7370 (0.6178 to 0.8563) | 0.7156 | 0.0215 |

The two quantities answer different questions (model-selection versus site-disjoint held-out); the table reports the recorded difference only.

### Shortcut trigger

`shortcut_review_required` is **false** for every variant, including deployed V4 (threshold 0.95; the deployed held-out ROC-AUC is 0.8267). 16-02's card decision therefore does not need a `--shortcut-review-note`.

### Run-directory scan and sanitisation

`scan_run_dir(run_dir, check_test_ids=False)` over the finished run directory: 25 text files scanned, 0 test-id hits, 0 identifier hits, clean. The unlock stage performed the same scan after publishing and would have exited 3 `sanitisation_failed` otherwise.

### What this plan did not do

No attention checks, no report, no publish and no model-card write (16-28 and 16-02). No selection, threshold, temperature or registration was changed from these results.

## Decisions Made

- The user's "approve" authorises the single access of the frozen subject; the test is now spent at access 1.
- `16-01` means "the held-out test has been accessed exactly once by this run".
- The pre-registered deployed variant stays V4; nothing is re-selected from the results above.

## Deviations from Plan

None - plan executed exactly as written. No code changes, no tracked file changes outside the planning state files, no task commits.

## Issues Encountered

None for the unlock. One procedural slip, read-only: my first copy of the Task 2 verify command ran with the interpreter path unquoted (the path contains a space) and executed nothing; it was run again with quotes and passed. The `.json.lock` sidecar next to the lock record is TestLock's own advisory-lock file, not a second lock record.

## Hand-offs

- **16-28 (attention checks under the existing access):** `--stage attention --run-dir 20261021-0558_heldout_74321782` reuses the grant and the count stays 1. It is slow (about 84 forwards per slide per variant on the test set; expect far longer than the 194 s unlock). Use cpu unless a GPU lease is free; a contended GPU exits 5 and never falls back. Never use `attention_checks.py` on the test set.
- **16-02 (report, publish, cards):** `heldout_report.py --run-dir ...` then `--publish` (read the output before committing), then `update_model_card.py --dry-run` first for V4 (`tcga_nsclc_v4_dual_path_abmil_convnextv2t_swint_v1`) and V0 (`tcga_nsclc_v0_abmil_resnet50trunc_v1`), read the card, then write. No shortcut note is needed (shortcut_review_required false for V4, deployed ROC-AUC 0.8267 below 0.95).
- **Two backend test follow-ups:** `test_registered_deployed_card_evaluated_access_count_1` must now run unskipped at the closure; `src/backend/tests/test_phase10_real_heatmap.py` (about lines 258 and 273) must follow the lock read-only once the real V0 card is updated (see `.planning/phases/16-vision-held-out-evaluation/deferred-items.md`).
- **After the unlock:** a code-only fix is a user-approved `--rerun --reason` in a gap-closure plan; a model change is a counted second access in a new run directory (and the documented known limit applies: preflight, seed-refits and freeze need a gap plan to prepare a second access after a spent lock).

## User Setup Required

None - no external service configuration required.

## Known Stubs

None. No stub was introduced (no code or UI files changed).

## Threat Flags

None. No new network endpoint, auth path, file access pattern or trust-boundary schema change; the plan ran an existing CLI. Threat register: T-16-92 (unlock without consent) mitigated by the blocking decision checkpoint and the verbatim reply; T-16-93 (second access through a retry) not triggered, one run, exit 0, count 1, one lock record; T-16-94 (identifiers in the committed SUMMARY) mitigated by aggregates and prefixes only plus the scan; T-16-95 (decisions after seeing the test) mitigated, no plan, member, threshold or temperature change.

## Next Phase Readiness

- Ready: 16-28 (attention checks) and 16-02 (report, publish, card update).
- Blocker: none. Any use of `--rerun`, `--new-test-access`, `update_model_card.py` without `--dry-run` or `heldout_report.py --publish` still needs the user's explicit go.

## Self-Check: PASSED

- FOUND: the access record `test_access.json` in the test subdirectory of run 20261021-0558_heldout_74321782 (count 1, is_new true, test_set_sha256 prefix 809bb4c70f2f)
- FOUND: the other nine `test/` artifacts listed above; `metrics.json` carries the held-out label
- FOUND: exactly one lock record named after test_set_sha256 (plus its zero-byte sidecar); none named after cv_split_sha256
- CONFIRMED: `test_lock status` reads access_count 1; stdout last line `Held-out test accessed 1 time(s)`
- CONFIRMED: `git status --porcelain` clean before this SUMMARY (the run directory and the data directory are git-ignored); no task commits expected, none missing

---
*Phase: 16-vision-held-out-evaluation*
*Completed: 2026-10-21*
