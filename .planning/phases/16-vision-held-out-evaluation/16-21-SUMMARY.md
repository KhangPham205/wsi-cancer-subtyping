---
phase: 16-vision-held-out-evaluation
plan: 21
subsystem: evaluation
tags: [attention-stage, evaluation-grant-reuse, xr-15, r-49, randomisation, deletion, stability, channel-gate, d-22, d-23, d-24, d-25, d-26, d-39, t-16-68, t-16-69, t-16-70, t-16-71]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "evaluate_test.py preflight, seed-refits, freeze, run and rerun stages (16-11, 16-13, 16-15, 16-17, 16-20): _open_stage, _read_access_set, _frozen_members, _check_bags, _acquire_access, _code_changes, publish_outputs, _write_stage_manifest, test/test_access_set.json (derived[]), test/attention.h5, test/predictions.jsonl; write_test_access_record(relpath=) and the content-keyed TestLock (16-07); the synthetic held-out world (16-08)"
  - phase: 16-vision-held-out-evaluation
    provides: "attention library semantics of 16-04: topk_jaccard, summarize_randomization_seeded, summarize_stability_ci, channel_gate_summary, summarize_deletion with flip rates, DeletionRecord flip fields"
  - phase: 10-explainability-screening-output-ui
    provides: "randomize_cascade, attention_for_bag, deletion_probe, spearman, stability (the XAI-06 library)"
provides:
  - "evaluate_test --stage attention: the only route to held-out attention, in process under the EXISTING evaluation grant (read-only subject check first, then acquire with new_access=False and confirm_first_access=False, count stays 1, one more evaluation), with test/attention_access.json from the one writer"
  - "test/attention_checks.json (heldout-attention-checks/1.0): randomisation over exactly the 20 frozen derived recipes per variant, deletion (4 q, flip rates, CIs), fold stability (within repeat and frozen-vs-fold) and seed stability (null with the D-08 reason when skipped), the V4 channel-gate summary, an RNG note and the four D-26 caveats last"
  - "evaluate_test.ATTENTION_CHECKS_SCHEMA, run_attention_stage, compute_attention_checks, attention_settings, AttentionSettings, ATTENTION_CAVEATS; reason code attention_before_unlock wired; STAGES, STAGE_FLAGS['attention'] and _CARRIED_MANIFEST_KEYS['attention']"
  - "--stage attention --rerun --reason: versioned test/rerun_<n>/attention_checks.json under the same access, reruns[] entry with stage attention, numbering shared with run reruns"
affects: [16-22 report (reads test/attention_checks.json, manifest.attention, reruns[]), 16-23 card update (attention line per card), 16-25 docs, 16-26 real preflight, 16-28 real attention run]

actuals:
  tokens: 15400
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Read-only subject check BEFORE any acquire: the frozen access set is read from disk without the freeze-record comparison, the lock must already hold its subject (exit 4 attention_before_unlock), only then the freeze record (exit 3) and this run's unlock outputs are checked"
    - "Recipes come from derived[] of the access set on disk, never from the plan: a tampered set is another subject (exit 4), an edited plan is refused by the preflight/plan check before anything is read"
    - "One bag load per slide per variant: the randomised copies (one per frozen recipe) are built once, each slide's bag is loaded once and feeds the randomisation and the deletion probe; stability and the channel gate read only attention.h5"
    - "Run reruns and attention reruns share one test/rerun_<n>/ numbering (a rerun directory is complete when metrics.json or attention_checks.json exists); an unfinished run rerun blocks an attention rerun into the same directory"

key-files:
  created: []
  modified:
    - experiments/evaluate_test.py
    - experiments/tests/test_evaluate_test.py

key-decisions:
  - "The stage never makes an access: with no access of the run's subject in the lock it exits 4 attention_before_unlock from the read-only accesses() list, so a SYNTHETIC-TESTED subject is never granted a first access (D-39); --confirm-unlock and --new-test-access are not flags of this stage (exit 2)"
  - "A run directory without a completed run stage (no run record in the manifest, or a missing metrics.json, attention.h5 or predictions.jsonl) is also exit 4 attention_before_unlock; attention.h5 and predictions.jsonl must match the sha256 the run stage recorded (exit 3 otherwise)"
  - "Deletion runs for both attention variants (frozen:V0 and frozen:V4) with the plan's q, draws and seed; the originally predicted class comes from predictions.jsonl; the bootstrap seed of summarize_deletion is the plan's deletion seed, that of the randomisation and stability CIs the protocol bootstrap seed, and B is the protocol B"
  - "The channel gate is summarised only for variants whose attention.h5 group stores channel_gate_mean (V4); V0 is skipped without calling the library"
  - "A rerun of the attention stage is disclosed in reruns[] (stage attention) at the moment it is evaluated, like the run rerun; it does not overwrite manifest.attention, which keeps the access-1 attention record"
  - "The plan's attention block is validated before anything runs (q_percent, random_draws, seed, score = predicted_class_probability_raw, stability flags, channel_gate_summary flag); it only chooses what to compute, never which recipes"

patterns-established:
  - "A stage that must never create the resource it follows checks the resource's recorded state from a read-only list before the call that could create it"
  - "Tests that pin a read-only refusal use a scenario where the later defence line would not fire (a tampered access set with the unlock outputs present), because the unlock-outputs check alone also refuses an un-run directory"

requirements-completed: [EVV-02]

coverage:
  - id: D1
    description: "--stage attention reuses the evaluation grant: same subject, count still 1, one more evaluation on the same access, test/attention_access.json from the one writer (same test_set_sha256 and subject_sha256, is_new false), unlock outputs untouched, manifest keeps the run record and gets the attention record"
    requirement: EVV-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_attention_stage_same_subject_no_new_access"
        status: pass
    human_judgment: false
  - id: D2
    description: "XR-15 acceptance (R-49): TestLock.acquire is called once and only with new_access=False and confirm_first_access=False, the library functions (randomize_cascade, deletion_probe, stability, summarize_*, channel_gate_summary) run in this process, no subprocess names experiments/attention_checks.py and evaluate_test.py does not import that script"
    requirement: EVV-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_attention_stage_reuses_evaluation_grant_in_process"
        status: pass
    human_judgment: false
  - id: D3
    description: "attention_checks.json holds every EVV-02 quantity: 2 stages x 5 seeds per variant from the 20 frozen recipes with the flag, deletion for q 1, 5, 10, 20 with CIs of d and both flip rates and the D-24 wording, fold stability pair counts (within repeat and frozen-vs-fold) and 3 seed pairs with rho and Jaccard CIs, the V4-only channel-gate summary with its label, the rng_scheme note (both 2026-10-19 amendments) and the four D-26 caveats as the last key; no absolute path, no identifier, run-directory scan clean"
    requirement: EVV-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_attention_checks_json_schema_recipes_and_caveats"
        status: pass
    human_judgment: false
  - id: D4
    description: "Seed stability is null with 'seed stability not run; fold stability only' when the run has no seed members (D-08 skip, evv02_partial), while fold stability is still computed"
    requirement: EVV-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_attention_seed_stability_null_when_seed_refits_skipped"
        status: pass
    human_judgment: false
  - id: D5
    description: "No recipe can be added after the freeze: the run holds exactly the 20 derived recipes, a recipe added to the access set is another subject (exit 4, nothing logged, no evaluation appended), a plan edited to add a seed is refused before anything is read"
    requirement: EVV-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_attention_stage_cannot_add_a_recipe"
        status: pass
    human_judgment: false
  - id: D6
    description: "Held-out attention can never be the first access: before the unlock the stage exits 4 attention_before_unlock for SYNTHETIC-TESTED and trained-provenance runs and for a lock holding another subject, the lock file is never created or changed, --confirm-unlock and --new-test-access are refused as flags"
    requirement: EVV-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_attention_before_unlock_exit_4"
        status: pass
    human_judgment: false
  - id: D7
    description: "Existing attention outputs without --rerun exit 2 outputs_exist_without_rerun; --rerun --reason (at least 10 non-space characters) writes test/rerun_<n>/attention_checks.json and attention_access.json under the same access (count 1), access-1 files byte-identical, reruns[] entries with stage attention, numbering 1 then 2"
    requirement: EVV-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_evaluate_test.py#test_attention_outputs_exist_without_rerun_exit_2_and_rerun_versioned"
        status: pass
    human_judgment: false
  - id: D8
    description: "Behaviour on the real data: the real attention numbers on the 30 real test slides with the real members and real bags, and whether they are a useful or an uninformative sanity check"
    requirement: EVV-02
    verification: []
    human_judgment: true
    rationale: "Every test runs on the synthetic world under tmp with a stubbed GPU session; the real attention run is plan 16-28 after the user-approved unlock in 16-01, which this plan must not run. data/eval_locks/ is still absent."

duration: 57min
completed: 2026-10-21
status: complete
---

# Phase 16 Plan 21: attention stage Summary

**`evaluate_test.py --stage attention` computes the Phase 10 attention checks on the held-out test bags in process under the existing evaluation grant (read-only subject check first, count stays 1, no second access): seeded randomisation over the 20 frozen recipes, deletion against random removal, fold and seed stability and the V4 channel-gate summary, written to `attention_checks.json` with the D-26 caveats last**

## Performance

- **Duration:** 57 min (start estimated from the first command of the run, 2026-10-21T00:58Z; the clock was not read at the start)
- **Started:** 2026-10-21T00:58:00Z
- **Completed:** 2026-10-21T01:55:00Z
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 2

## Accomplishments

- `--stage attention --run-dir RUN [--rerun --reason TEXT] [--device cpu|cuda]`: reads the frozen access set from disk and, read only, requires that `TestLock.accesses()` already holds an access of its subject (exit 4 `attention_before_unlock` otherwise, lock untouched). Then the freeze record and the run's own unlock outputs (hashes recorded by the run stage), outputs-exist (exit 2) or the rerun checks, live members equal to the frozen ones, every bag, the device, and one `acquire(new_access=False, confirm_first_access=False)` under the frozen subject (`is_new` false, one more evaluation, count 1), the access record at `test/attention_access.json` through the one writer, then the checks.
- Randomisation: only the recipes of `derived[]` (2 variants x 2 stages x 5 seeds = 20): each randomised copy is built once, each test bag loaded once; per slide Spearman rho and top-10 % Jaccard against the trained attention of `test/attention.h5`; `summarize_randomization_seeded` gives median, mean, patient-cluster CI, median |rho| and the `insensitive_to_parameters` flag (a flag, not a gate).
- Deletion: `deletion_probe` for q in 1, 5, 10, 20, 20 random draws, seed 1337, the predicted class's raw softmax probability (class from `predictions.jsonl`); `summarize_deletion` with protocol B gives mean drop of top and of random removal, mean d with a CI and both flip rates, with the D-24 wording. Stability from `attention.h5` alone: fold pairs within each repeat and frozen-vs-fold, and the three seed pairs (null with the D-08 reason when the seed refits were skipped), each with rho and Jaccard CIs. The V4 channel-gate summary is labelled "channel-gate summary, not importance; association only".
- `attention_checks.json` (`heldout-attention-checks/1.0`) carries the D-28 header, the RNG note stating both 2026-10-19 amendments and, as its last key, the four D-26 caveats. It is scanned (identifier profile, absolute paths) in the staging directory before it is published. `--rerun --reason` writes `test/rerun_<n>/` under the same access with a `reruns[]` entry `{stage: attention}`.
- Verified on the synthetic and trained-provenance tmp worlds: 71 tests in `test_evaluate_test.py` (7 new), experiments suite 765 passed, `data/eval_locks/` still absent, `git status --porcelain data/ experiments/runs/` empty.

## Task Commits

1. **Task 1 (tracer): the evaluation grant reused in process, randomisation end to end** - `c98ffec` (feat). The tracer feedback gate re-ran `-k attention_stage` (2 passed) before the expansion task.
2. **Task 2 (TDD): deletion, fold and seed stability, channel gate and caveats**
   - RED - `a90e17e` (test): 4 failed (the three new tests and the extended in-process spy test: no `by_variant` layout, no deletion, stability or channel-gate section).
   - GREEN - `333ec56` (feat): all pass; no refactor commit.
3. **Task 3 (TDD): refusal before the unlock and versioned attention reruns** - `375e22d` (test). The behaviour was already in the tracer (see TDD Gate Compliance).

**Plan metadata:** the docs(16-21) commit that holds this file, STATE.md and ROADMAP.md.

## Files Created/Modified

- `experiments/evaluate_test.py` - `run_attention_stage`, `_attention`, `compute_attention_checks`, `_attention_variant`, `_attention_stability`, `_attention_channel_gate`, `_attention_payload`, `attention_settings`/`AttentionSettings`, `_check_attention_modes`, `_check_unlocked_outputs`, `_read_predicted_classes`, `_check_freeze_record` (split out of `_read_access_set`, which gets `verify_freeze=`), `_completed_reruns` shared numbering, `ATTENTION_*` constants, `attention` in `STAGES`, `STAGE_FLAGS`, `_CARRIED_MANIFEST_KEYS`, the dispatcher and the module docstring
- `experiments/tests/test_evaluate_test.py` - 7 new tests and the helpers `unlocked_run`, `attention_stage`, `attention_summary`, `read_attention_checks`

## Decisions Made

See `key-decisions`. In short: the stage can never be an access (read-only check first, no flag that could make one), recipes come from the frozen file only, the unlock outputs are checked by hash, deletion runs for both attention variants, and an attention rerun is disclosed in `reruns[]` like a run rerun.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical] The unlock outputs of this very run are checked by hash before the lock is used**
- **Found during:** Task 1
- **Issue:** the plan checks only that the lock holds the subject. Two run directories frozen from the same plan and members share a subject; a run directory whose run stage crashed (or whose `attention.h5` or `predictions.jsonl` was replaced) would otherwise be scored against outputs that are not the evidence of the access.
- **Fix:** `_check_unlocked_outputs`: the manifest must carry the run record and `metrics.json`, `attention.h5` and `predictions.jsonl` must exist (else exit 4 `attention_before_unlock`) and the last two must match the sha256 the run stage recorded (else exit 3 `frozen_set_mismatch`).
- **Files modified:** `experiments/evaluate_test.py`
- **Verification:** `test_attention_before_unlock_exit_4` (an un-run directory), the full attention tests (the hash path runs on every successful run)
- **Committed in:** `c98ffec`

**2. [Rule 2 - Missing critical] Flag combinations and the rerun directory cannot open a back door**
- **Found during:** Task 1
- **Issue:** `--confirm-unlock` or `--new-test-access` reaching this stage would let it be the first or a second access; `--rerun` and `--reason` must go together; an attention rerun landing in a `rerun_<n>/` that holds a half-finished run rerun would hide that rerun (a directory counted complete by `attention_checks.json`).
- **Fix:** `STAGE_FLAGS["attention"]` has neither flag (exit 2 `config_invalid`), `_check_attention_modes` couples `--rerun` and `--reason`, `_completed_reruns` shares one numbering between the two kinds of rerun, and an attention rerun refuses (exit 2) a `rerun_<n>/` that holds anything but its own access record.
- **Files modified:** `experiments/evaluate_test.py`
- **Verification:** `test_attention_before_unlock_exit_4` (flags), `test_attention_outputs_exist_without_rerun_exit_2_and_rerun_versioned` (numbering 1, 2, flag coupling, short reason); the unfinished-run-rerun guard has no dedicated test
- **Committed in:** `c98ffec`

**3. [Rule 2 - Missing critical] Plan attention block validated; deletion score pinned**
- **Found during:** Task 2
- **Issue:** `deletion_probe` always scores the raw softmax probability; a plan naming another score would be silently ignored, and a malformed `q_percent` or stability flag would fail deep inside the stage after the lock was used.
- **Fix:** `attention_settings` validates `q_percent`, `random_draws`, `seed`, `score == predicted_class_probability_raw`, the stability flags and `channel_gate_summary` before anything runs (exit 2 `config_invalid`).
- **Files modified:** `experiments/evaluate_test.py`
- **Verification:** the plan values are exercised by every successful attention test; the refusal paths have no dedicated test
- **Committed in:** `333ec56`

**4. [Process note - TDD gate]** Task 3's two tests passed at their first run because the read-only check, the outputs-exist check and the shared rerun numbering were already implemented by the tracer (Rule 2 items 1 and 2 above). There is a `test(16-21)` commit and no later `feat(16-21)` commit for Task 3. Soundness was checked by mutation: replacing the outputs-exist guard by `False` makes `test_attention_outputs_exist_without_rerun_exit_2_and_rerun_versioned` fail (exit 0 where 2 is expected). Replacing the recorded-subject guard by `False` did NOT fail `test_attention_before_unlock_exit_4`, because the un-run directory is then still refused by `_check_unlocked_outputs` (defence in depth); that guard is pinned by `test_attention_stage_cannot_add_a_recipe` (a tampered access set with the unlock outputs present must exit 4, not 3). The mutations were reverted (the working file equals `HEAD`).

**5. [Process note - tests beyond the plan's seven]** None: exactly the seven named tests were written. The in-process spy test (Task 1) was extended in Task 2's RED commit to also spy `deletion_probe`, `stability`, `summarize_deletion`, `summarize_stability_ci` and `channel_gate_summary`.

**6. [Process note - mixed numbering of reruns]** The plan says the attention rerun reuses the 16-20 numbering without saying how a run rerun and an attention rerun interleave. They share one sequence (a `rerun_<n>/` is complete when `metrics.json` or `attention_checks.json` exists); a rerun directory of one kind never receives the other kind's files. The same `reruns[]` list holds both, told apart by `stage`.

---

**Total deviations:** 3 auto-fixed (all Rule 2) plus 3 process notes
**Impact on plan:** All three protect the single, counted access or the honesty of the attention numbers; no file outside the plan's two was touched and no `src/ai` change was needed.

## Issues Encountered

- Each test that builds an unlocked world takes 60-110 s; the module now takes about 9 minutes and the suite 34 min 44 s (16-20 measured 27 min 52 s; host load differed and 7 tests were added).
- Ruff reports the pre-existing I001 on both files and three RUF059 warnings in 16-11 tests only (found before this plan, left as they were); the new code adds no finding.
- A first draft of the in-process test counted the recipes twice (the Counter of `derived` already holds one entry per variant); fixed in the test, not in the code.
- The completion of a backgrounded `&` command was reported as soon as the launching shell returned, not when pytest ended; the tracer gate was therefore read from its log file after the process had finished.

## Known Stubs

None. Nothing in the attention stage returns placeholder data: a branch name list is `null` only when the checkpoint records no matching `branch_roles`, and undefined statistics are `null` plus a counted reason (the library convention).

## Threat Flags

None. T-16-68 (attention granted the first or a second access: read-only subject check first, `acquire` only with `new_access=False, confirm_first_access=False`, spy test, lock-never-created test), T-16-69 (a second route via the Phase 10 CLI: no import, no subprocess, AST and spy tests), T-16-70 (a stage or seed added after the freeze: recipes only from `derived[]`, tampered set exits 4, edited plan refused) and T-16-71 (attention read as explanation: the four caveats and the deletion wording in the file, tested) are mitigated as planned. The real held-out test was not touched: no lock acquired outside tmp worlds, `data/eval_locks/` absent, no real stage run, no `--confirm-unlock`, `--rerun` or `--new-test-access` outside a tmp world, no attention or inference on a real slide.

## Hand-offs

- 16-22 (report): read `test/attention_checks.json` (`randomisation.by_variant.<V>.stages[]` with `median`, `ci95`, `median_abs_rho`, `mean_jaccard` and `flag`; `deletion.by_variant.<V>.per_q[]` with `mean_drop_top`, `mean_drop_random`, `mean_diff`, `ci95`, `flip_rate_top`, `flip_rate_random`; `stability.fold.<V>.{within_repeat,frozen_vs_fold}.{rho,jaccard}` and `stability.seed` or `stability.seed_reason`; `channel_gate_summary.by_variant.V4`), the `caveats` list, `rng_scheme` (state the two 2026-10-19 amendments in REPORT.md) and `manifest.attention` / `reruns[]` (entries with `stage: attention`). A failed randomisation or deletion check must be shown as it is: the flag and the numbers are in the file, there is no pass or fail field.
- 16-23 (card update): the attention line of each card is its own variant's block (`by_variant.V0`, `by_variant.V4`).
- 16-25 (docs): document `--stage attention [--rerun --reason]`, that it needs the unlock first and never makes an access, and the shared rerun numbering; `experiments/README.md` and `docs/DEV_GUIDE.md` do not describe it yet.
- 16-28 (real attention run): `--stage attention --run-dir <the real run>` after the user-approved unlock (16-01, 16-27); no `--confirm-unlock`. On real data the deletion pass is about 84 forwards per slide per variant (30 slides x 2 variants), so expect it to take far longer than the unlock itself; use `--device cuda` only under a free GPU lease.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 16-22 and the report/card plans: held-out attention exists only through this stage, under the existing access, with every quantity and caveat, tested on the synthetic world.
- The held-out test is unspent: `data/eval_locks/` does not exist and `git status --porcelain data/ experiments/runs/` is empty after the experiments suite.

## TDD Gate Compliance

Task 2: `test(16-21)` commit `a90e17e` precedes `feat(16-21)` commit `333ec56` (RED had 4 failures). Task 1 is a tracer (single feat commit that includes its tests). Task 3 has a `test(16-21)` commit `375e22d` but no later `feat(16-21)` commit, because its behaviour already existed from the tracer (process note 4); this is a warning, not a failure of the plan's tests, and a mutation shows one of its two tests is sensitive to the guard it names.

## Test Counts

- `experiments/tests/test_evaluate_test.py`: 71 passed (64 before, 7 new).
- Full experiments suite: 765 passed in 34 min 44 s (758 after 16-20 plus 7). The `src/ai` suite was not run: no `src/ai` file was touched.

## Self-Check: PASSED

- Files: `experiments/evaluate_test.py` and `experiments/tests/test_evaluate_test.py` exist; `grep -c 'ATTENTION_CHECKS_SCHEMA = "heldout-attention-checks/1.0"'` 1, `grep -c "attention_before_unlock"` 8, `grep -c "def run_attention_stage"` 1, `grep -cE "^import attention_checks|^from attention_checks|import_module\(.attention_checks"` 0.
- Commits: `c98ffec`, `a90e17e`, `333ec56`, `375e22d` are in `git log`.
- Acceptance: the two Task 1 tests, the three Task 2 tests and the two Task 3 tests pass together with every earlier test (71 in the module, 765 in the suite); the written `attention_checks.json` caveats equal the four D-26 sentences (asserted).
- Real state: `data/eval_locks/` absent; `git status --porcelain data/ experiments/runs/` empty.

---
*Phase: 16-vision-held-out-evaluation*
*Completed: 2026-10-21*
