---
phase: 17-rag-safety-systems-evaluation
plan: 12
subsystem: evaluation
tags: [pool, annotate, freeze, xr-18, test-lock, config-drift, qrels, round2, d-09, d-10, d-14, d-15, d-16, d-20, d-21, d-32]

requires:
  - phase: 17-rag-safety-systems-evaluation (17-10)
    provides: pooling (build_group_pool, unjudged, expand_group_judgments, write_qrels, load_qrels) and annotation (AnnotationSession, relevance_item, export_ids_only, check_round2_window, sample_round2)
  - phase: 17-rag-safety-systems-evaluation (17-11)
    provides: retrieve, score-retrieval, tune; tuning.json, gold_test_ids and the held-out gate helpers of retrieval.py
  - phase: 17-rag-safety-systems-evaluation (17-23)
    provides: sample-file helpers and the human-label reader of evaluators.py, generation/metrics.json with language_adherence.thresholds_proposed
  - phase: 17-rag-safety-systems-evaluation (17-08)
    provides: rag_run (require_committed, acquire_test_access, compute_fingerprints) and the frozen model
provides:
  - "experiments/eval_rag_cmds/annotate.py: pool and annotate (register, cmd_pool, cmd_annotate, record_deviation)"
  - "experiments/eval_rag_cmds/freeze.py: freeze --stage retrieval|joint with --check and --rcfg-changed-reason (register, cmd_freeze)"
  - "run-dir files: human/pool_<split>.json, human/labels_<task>_round<r>.jsonl, human/sample_<task>_round2.jsonl; tracked outputs knowledge/eval/qrels/pool_<split>_<sha8>.todo.jsonl, qrels_v1.jsonl and meta, knowledge/eval/labels/<run_id>/<task>_round<r>.jsonl, experiments/configs/eval_protocol_rag.frozen.json"
  - "XR-18 as executable tests: no --split test command before frozen.joint, no joint freeze after an access, one lock access per joint subject"
affects: [17-13, 17-14, 17-22, 17-33, 17-34, 17-40, 17-41, 17-46]

actuals:
  tokens: 22500
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "gates before access: committed protocol, joint freeze, drift check, then the idempotent joint-subject acquire last"
    - "the annotation screen goes to stderr and stdin is the input, so stdout stays one JSON result line"
    - "a persisted sample file is the resume contract: round 2 draws once, writes the file before the first label and never redraws"
    - "freeze computes the live rcfg exactly the way the test commands will (the index pinned by the retrieval block, tuned parameters applied), so a frozen rcfg is reproducible at test time"

key-files:
  created:
    - experiments/eval_rag_cmds/annotate.py
    - experiments/eval_rag_cmds/freeze.py
  modified:
    - experiments/tests/test_eval_rag_retrieval_cli.py

key-decisions:
  - "pool and annotate carry --new-test-access/--reason (and --qrels); annotate also --labels-dir. 17-11's retrieve and score-retrieval have no such flag, so the CLI proof that a changed rcfg is refused and then takes access 2 runs through pool on the first run's rows; a real second campaign cannot start with retrieve (see Issues)."
  - "Only the reference annotator (student-1, evaluators.PRIMARY_ANNOTATOR) writes qrels (rounds 1 and 2, merged by qid, chunk, round); student-2's relevance labels go to the labels file and the ids-only export only, so an inter-rater label never overwrites a scored grade."
  - "pool writes a run-local pointer human/pool_<split>.json (todo file name, index id, counts) that annotate reads; no to-do file is written when every pooled pair is judged."
  - "The round-2 window is checked on every round-2 session of any annotator; the persisted sample draws from the items that carry a student-1 round-1 label; every forced session appends one round2_forced_early deviation to the run manifest."
  - "record_deviation appends to the manifest's deviations through the manifest lock and the manifest's own file format, because update_run_manifest keeps deviations immutable."
  - "freeze --stage retrieval: missing tuning.json is protocol_not_frozen, all_judged false is unjudged_pool, a tuning over another index than the live one is config_drift, a synthetic tuning outside the dry run is synthetic_refused, a joint block already present is protocol_changed."
  - "freeze --stage joint takes the committed freeze file as input, refuses while any rag_gold_v1 or safety_v1 lock file shows access_count above 0 (scanned, not computed from test ids), and computes the live rcfg over the index pinned by the retrieval block, as retrieve does."
  - "freeze takes the dev run only (kind ragdev); a reason for a changed rcfg needs at least 10 non-space characters and is stored as joint.rcfg_changed_reason and as a run-manifest deviation."
  - "select of the synthetic M1 file: write_synthetic_m1_sources (as 17-11's tests do), not select-m1 --allow-synthetic-m1."

patterns-established:
  - "XR-18 test helpers: _run_test_command over the four held-out commands, _lock_counts, _joint_campaign (freeze through the CLI, commit, then a rag run)"
  - "Synthetic dev metrics.json and tuning.json writers shaped like the producers' outputs, for tests that do not need the producer"

requirements-completed: [EVR-01, EVR-02, EVR-03]

coverage:
  - id: D1
    description: "pool builds the blind group-level pool from every retrieval results.jsonl plus span-relevant chunks, keeps only unjudged pairs and writes the ids-only to-do file and the run pointer"
    requirement: EVR-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_init_preflight_retrieve_pool_score_dev_synthetic"
        status: pass
    human_judgment: false
  - id: D2
    description: "annotate runs the scripted blind relevance session into labels, the ids-only export and Phase 12 qrels rows, and score-retrieval then finds judged@10 = 1.0"
    requirement: EVR-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_init_preflight_retrieve_pool_score_dev_synthetic"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_relevance_round2_redraws_nothing_and_only_the_reference_writes_qrels"
        status: pass
    human_judgment: false
  - id: D3
    description: "annotate refuses protocol_not_frozen for an untracked, staged-only or modified protocol before any label and runs once it is committed"
    requirement: EVR-02
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_annotate_refused_before_protocol_committed"
        status: pass
    human_judgment: false
  - id: D4
    description: "sample-file tasks, the 7-day window, the persisted 20 % round-2 sample, --force-early deviation, student-2 on the same sample and the missing-sample exits"
    requirement: EVR-03
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_annotate_sample_tasks_round2_window_and_missing_samples"
        status: pass
    human_judgment: false
  - id: D5
    description: "freeze --stage retrieval records the dev tuning decision with the live rcfg; --check writes nothing"
    requirement: EVR-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_freeze_check_writes_nothing"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_freeze_retrieval_requires_dev_tuning_decision"
        status: pass
    human_judgment: false
  - id: D6
    description: "freeze --stage joint fixes rcfg, gcfg, scfg and the dev language thresholds, needs a reason for a changed rcfg (recorded as a deviation) and is refused after any held-out access"
    requirement: EVR-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_rcfg_changed_needs_reason_recorded_as_deviation"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_freeze_joint_inputs_and_gates"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_freeze_joint_refused_after_test_access"
        status: pass
    human_judgment: false
  - id: D7
    description: "XR-18: no test-split command before frozen.joint, retrieve/pool/annotate/score-retrieval share one rag_gold_v1 access, a new rcfg is refused unless --new-test-access carries a reason, drift is refused without spending the access"
    requirement: EVR-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_test_split_refused_before_joint_freeze"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_no_test_access_before_joint_freeze"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_joint_subject_single_lock_access_count_1"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_second_test_access_with_new_rcfg_refused"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_config_drift_refused"
        status: pass
    human_judgment: false
  - id: D8
    description: "Usability of the terminal annotation flow for a real 600-700 judgment session, and a real freeze against a live Ollama and the real index"
    verification: []
    human_judgment: true
    rationale: "Everything here ran on the synthetic world with scripted stdin, a closed Ollama port and the fake provider's synthetic version string; the first real session and the real freezes are 17-14, 17-01 and 17-40."

duration: "about 50 min"
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 12: pool, annotate and the staged freeze Summary

**`pool`, `annotate` and `freeze --stage retrieval|joint`: a blind group-level relevance pool that is judged on stdin into Phase 12 qrels and ids-only exports, the D-16 round-2 sample persisted before its first label, and a two-stage freeze whose joint stage cannot follow a held-out access, with XR-18 (no test-split command before `frozen.joint`, one lock access per joint subject) proved on the synthetic world.**

## Performance

- **Duration:** about 50 min (start not clocked; first file written 13:54 +07, last commit 14:13 +07)
- **Tasks:** 3 (Task 1 tracer, Tasks 2 and 3 TDD)
- **Commits:** 4 task commits plus this summary
- **Files:** 3 touched (`annotate.py` 558 lines and `freeze.py` 359 lines new; the CLI test file grew by 729 lines to 56 tests)

## Accomplishments

- **pool:** collects every `retrieval/**/results.jsonl` (systems, tuning grid, challenger), builds the D-14 pool with `build_group_pool` plus the span-relevant chunks, drops pairs already in the qrels and writes `pool_<split>_<sha8>.todo.jsonl` (`{group_id, chunk_id}` only, asserted free of any system, rank or score) next to the qrels file, with the run pointer `human/pool_<split>.json`. `--split test` applies `_require_test_freeze`, the drift check and the joint-subject acquire last.
- **annotate:** `require_committed(protocol)` first (D-09), then the held-out gates for `--split test`. Relevance items come from the pointer's to-do file and the frozen `chunks.jsonl`; the other six tasks read `human/sample_<task>_round<r>.jsonl` with 17-23's `read_sample_file`, and a missing sample exits 4 naming the producer (or `no_trained_model` when `samples_blocked.json` exists). `AnnotationSession` runs on stdin with the screen on stderr. Outputs: `human/labels_<task>_round<r>.jsonl`, the ids-only export under `knowledge/eval/labels/<run_id>/`, and, for student-1's relevance rows, expanded Phase 12 qrels plus meta.
- **Round 2 (D-16):** `check_round2_window` on every round-2 session, `--force-early` appends a `round2_forced_early` deviation to the run manifest, `sample_round2` draws 20 % of the items with a student-1 round-1 label, `write_sample_file` persists the draw before the first label, and a resume reads the file.
- **freeze:** the retrieval stage writes `{rcfg, rcfg_payload, tuned_params, embedder, frozen_at}` from `tuning.json` (`all_judged` true, `adopted`) and the live index; the joint stage adds `{rcfg, gcfg, scfg, gcfg_payload, scfg_payload, language_adherence_thresholds, rcfg_changed_reason, frozen_at}` after refusing any held-out access, recomputing the live rcfg and reading `t_vi`/`t_en` from the dev `generation/metrics.json`. `--check` applies every gate, prints the candidate and writes nothing. Neither stage runs git.
- **XR-18 tests:** the four held-out commands exit 2 `protocol_not_frozen` with no freeze file and after a committed retrieval-only freeze (lock absent), share one lock file at `access_count` 1 after the joint freeze, refuse a new subject until `--new-test-access` carries a reason (count 2), and refuse drift without spending the access.

## Tracer Gate

Task 1 (`9482225`) was committed, then its `<verify>` was re-run end to end before any expansion task: `test_eval_rag_retrieval_cli.py` 43 passed, 0 failed, 0 skipped (junit). Result: **Tracer verified end-to-end — expanding**. Per the user's "approved, no more stops" choice no interactive checkpoint was returned.

## Task Commits

1. **Task 1: pool and annotate on the synthetic dev split (tracer)** - `9482225` (feat)
2. **Task 2 RED: failing tests for freeze** - `03636b0` (test)
3. **Task 2 GREEN: freeze --stage retrieval|joint** - `b6baa2a` (feat)
4. **Task 3: XR-18, one-access-per-lock and drift tests** - `166a071` (test)

**Plan metadata:** the commit of this file (docs).

## Files Created/Modified

- `experiments/eval_rag_cmds/annotate.py` - `pool`, `annotate`, the stdin glue, `record_deviation`; imports `retrieval` and `evaluators` inside handlers, so the dispatcher stays lazy.
- `experiments/eval_rag_cmds/freeze.py` - `freeze`, the retrieval and joint stages, the lock scan and the threshold reader.
- `experiments/tests/test_eval_rag_retrieval_cli.py` - 13 new tests in the plan's list plus 5 extras (sample tasks and round 2, relevance round 2, the joint-stage input gates, and the joint-rcfg variant of the drift test); 56 tests in the file.

## Decisions Made

See `key-decisions` in the frontmatter (the orchestrator copies them to STATE.md).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical] pool and annotate carry `--new-test-access` and `--reason`**
- **Found during:** Task 3 (`test_second_test_access_with_new_rcfg_refused`)
- **Issue:** the plan says a run with a changed rcfg takes access 2 with `--new-test-access --reason`, but 17-11's `retrieve` and `score-retrieval` have no such flag and `retrieval.py` is not mine to edit; without a flag on one of my commands the second-access path cannot be exercised through the CLI.
- **Fix:** both of my commands take the two flags (same rules as `generate`: a reason without the flag is `test_access_refused`, a short reason is refused by the lock). The test freezes a second, consistent joint block, shows `retrieve` refused, takes access 2 through `pool` on the first run's rows, then shows `retrieve` and `score-retrieval` repeating the new subject with no flag.
- **Files modified:** `experiments/eval_rag_cmds/annotate.py`
- **Verification:** `test_second_test_access_with_new_rcfg_refused`
- **Committed in:** `9482225` (flags), `166a071` (test)

**2. [Rule 2 - Missing critical] The joint stage needs the retrieval block committed**
- **Found during:** Task 2
- **Issue:** the plan says neither stage runs git, but a joint block written over an uncommitted or edited retrieval block would let the pre-registered stage-one values change after the fact.
- **Fix:** `freeze --stage joint` calls `require_committed` on the freeze file before anything else is computed (untracked, staged-only and modified are refused `protocol_not_frozen`); `test_freeze_joint_inputs_and_gates` covers the untracked case, `test_rcfg_changed_needs_reason_recorded_as_deviation` the committed one.
- **Files modified:** `experiments/eval_rag_cmds/freeze.py`
- **Committed in:** `b6baa2a`

### Plan interpretations (not deviations)

- `annotate --split` and `--labels-dir`, `pool --split` and `--qrels`, `freeze --check` are flags beyond the plan's list; `--split` is what makes the XR-18 gate testable for `annotate`.
- The plan's "`--force-early` as a manifest deviation" is written into the manifest's core `deviations` list through a local helper, not through `update_run_manifest` (which keeps that list immutable).
- The tests write a synthetic `retrieval/tuning.json` (most tests) and `generation/metrics.json` (all joint-stage tests) in the shape their producers write; `test_freeze_check_writes_nothing` and `test_rcfg_changed_...` base on real `tune --apply` output only in the first case.
- `test_config_drift_refused` covers a retriever change by editing the frozen tuned parameters (`tau`, `w_kg`, `k_vec`, as 17-11's drift test does) and, in a second test, a joint rcfg that the live artefacts no longer give; a second synthetic index was not built, so a live index change is represented by the second case, not reproduced.

---

**Total deviations:** 2 auto-fixed (both Rule 2)
**Impact on plan:** both are small and local to this plan's files; neither touches an earlier plan's module.

## TDD Gate Compliance

Task 2 has `test(17-12)` `03636b0` followed by `feat(17-12)` `b6baa2a`; the RED run failed on the absent `freeze` command (`invalid choice: 'freeze'`), not on a test error. **Warning:** Task 3 has no RED commit. Every behaviour its tests assert (the four-command gate, the joint subject, the drift refusals, the `--new-test-access` flags) already existed after Tasks 1 and 2, so the tests passed on their first run and a failing run could only have been staged artificially; the one test failure on that first run was a test defect (two campaigns sharing a minute-stamped run id), fixed before the commit.

## Issues Encountered

- **A second held-out access cannot start with `retrieve`.** The first command of a new campaign is `retrieve`, which has no `--new-test-access` flag (17-11). Today a second access can be taken by `generate`, `pool` or `annotate`, but `pool` needs retrieval rows and `generate` needs them too. A small follow-up to `retrieval.py` (the same two flags on `retrieve` and `score-retrieval`, passed to `acquire_test_access`) would close it. Not done here: `retrieval.py` is not in this plan's files. **Closed** by the Wave 5 follow-up below (`8af2e3b`).
- **Dry-run writes to the repository-relative qrels and labels paths.** `pool` and `annotate` under `--allow-synthetic-dry-run` write `knowledge/eval/qrels/` and `knowledge/eval/labels/` of `WSI_REPO_ROOT`. The tests point that at the world's tmp repository; a dry run against the real checkout would write synthetic judgments into tracked paths, so use `--qrels` and `--labels-dir` for such a run. **Closed** by the Wave 5 follow-up below (`18be54e`).
- `ruff check` run from `experiments/` reports import-order findings in older tests (first-party detection depends on the working directory); from the repository root every touched file is clean.
- Run ids are minute-stamped (`<stamp>_<kind>_<cfgsha8>`), so two test campaigns in one minute need separate runs directories; the second-access test uses `runs2`.
- A real (non-dry-run) joint freeze asks the provider for the Ollama server version outside the GPU lease (`verify_model`, a light HTTP call); the dry run uses the fixed synthetic version string, so this branch has no test.

## Verification

- `experiments/tests/test_eval_rag_retrieval_cli.py` plus `tests/test_eval_store_guard.py`: 59 passed, 0 failed (junit); the file alone is 56 tests.
- Cross-phase guards after the last commit: `src/ai` import and boundary guards 46 passed; `experiments/tests/test_eval_store_guard.py`, `test_assistant_isolation.py` and 17-23's `test_eval_rag_generation_cli.py` 58 passed.
- `ruff check` from the repository root: clean on `annotate.py`, `freeze.py` and the test file.
- `test -e data/eval_locks/rag_gold_v1`: absent; `test_joint_subject_single_lock_access_count_1` also snapshots `data/eval_locks` before and after and asserts no change.
- Not run by this executor (the orchestrator's post-wave gate owns them): the full `src/ai`, backend and experiments suites.

## Known Stubs

None. No placeholder, hardcoded-empty data path or unwired component was left in the files of this plan, so nothing was appended to a broken-windows ledger (`.planning/WINDOWS.md` does not exist yet).

## Threat Model Coverage

| Threat | Mitigation in this plan | Evidence |
|---|---|---|
| T-17-12-01 held-out access before the joint freeze (XR-18) | `_require_test_freeze` in every `--split test` command, drift check and the access taken last | `test_test_split_refused_before_joint_freeze`, `test_no_test_access_before_joint_freeze` |
| T-17-12-02 joint freeze taken after seeing test results | `freeze --stage joint` scans the `rag_gold_v1` and `safety_v1` lock files first, even for `--check` | `test_freeze_joint_refused_after_test_access` |
| T-17-12-03 labels taken before pre-registration | `require_committed(protocol)` before any label, all three non-committed states | `test_annotate_refused_before_protocol_committed` |
| T-17-12-04 text in committed label exports | `export_ids_only` (closed fields, id regex, label vocabularies, `scan_committed_json`) and a `write_qrels` clean check; the screen text never reaches a committed file | `test_init_preflight_retrieve_pool_score_dev_synthetic` (scan of the to-do, qrels and export files) |

## Threat Flags

| Flag | File | Description |
|------|------|-------------|
| threat_flag: manifest-write | `experiments/eval_rag_cmds/annotate.py` | `record_deviation` appends to the core `deviations` list of a run manifest after it was written (under the manifest lock, atomic); the only writer of that list after creation, used by `annotate --force-early` and `freeze --rcfg-changed-reason`. |

## Downstream contract

- **`pool`:** `{run_dir, split, todo|null, pointer, n_groups, n_pool, n_judged, n_unjudged, test_access_count}`; the to-do file is `knowledge/eval/qrels/pool_<split>_<sha8>.todo.jsonl` (the sha8 is over the unjudged pairs), the pointer `human/pool_<split>.json` (`rag-pool/1.0`: `todo`, `todo_sha8`, `pool_sha8`, `index_id`, counts, `depth`, `seed`). Flags: `--split`, `--qrels`, `--new-test-access`, `--reason`.
- **`annotate`:** flags `--task`, `--round`, `--annotator` (required), `--force-early`, `--split`, `--labels-dir`, `--qrels`, `--new-test-access`, `--reason`; result `{task, round, annotator, n_items, labelled, skipped, remaining, quit, labels, exports, qrels, qrels_judgments}`. Label rows are `human-label/1.0` in `human/labels_<task>_round<r>.jsonl`; 17-23's `_Human` reads them (tested). Round-2 samples are `human/sample_<task>_round2.jsonl`; 17-46 can verify them there.
- **17-33 and 17-34:** write `human/sample_safety_round1.jsonl` and `human/sample_kg_edge_round1.jsonl` with `write_sample_file`; `annotate` for those tasks names `safety` and `kg-sample` when the file is missing. A `human/sample_kg_edge_round2.jsonl` written by `kg-sample` is used as is.
- **`freeze`:** `--stage retrieval|joint [--check] [--rcfg-changed-reason TEXT]` on a ragdev run; result `{stage, check, written, candidate, frozen, sha256?, rcfg_changed?}`. The file must then be committed by the plan that runs it (17-01 for retrieval, 17-40 for joint); the joint stage requires the retrieval block committed. Run `score-generation --split dev` before the joint stage: it needs `generation/metrics.json` with `language_adherence.thresholds_proposed.t_vi` and `.t_en`.
- **Error codes used:** `protocol_not_frozen`, `protocol_changed`, `config_drift`, `test_access_refused`, `unjudged_pool`, `synthetic_refused`, `upstream_missing`, `no_trained_model`, `too_early_for_round2`, plus `usage` (exit 2).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 17-13 (the protocol file the gates check) and 17-14 (the first real dev run, whose `tune --apply` feeds `freeze --stage retrieval`).
- Open points: the follow-up that gives `retrieve` and `score-retrieval` the second-access flags (Issues); the real annotation session and real freezes (17-14, 17-01, 17-40); `STATE.md`, `ROADMAP.md` and `REQUIREMENTS.md` were not touched, as instructed.

## Self-Check: PASSED

- Files: `experiments/eval_rag_cmds/annotate.py`, `experiments/eval_rag_cmds/freeze.py` and `experiments/tests/test_eval_rag_retrieval_cli.py` exist.
- Commits `9482225`, `03636b0`, `b6baa2a` and `166a071` are in `git log`.
- `cmd_pool`, `cmd_annotate`, `cmd_freeze` and `record_deviation` are defined; all eleven tests named in the plan exist and pass (`test_config_drift_refused` is parametrised over `tau`, `w_kg`, `k_vec`).
- `git status --short` shows only `?? .vscode/` before this file; `STATE.md`, `ROADMAP.md`, `REQUIREMENTS.md`, the two cohort files and `data/` were not modified.

## Post-wave follow-up (Wave 5 fix)

Two gaps that this plan reported outside its own files (Issues Encountered 1 and 2) were fixed after the wave, with the user's approval, as TDD pairs. No plan file, `STATE.md`, `ROADMAP.md`, `REQUIREMENTS.md` or `data/` was touched.

**Dry-run path hazard (Issue 2 above), `474dfea` test, `18be54e` fix.** A synthetic dry run of `pool` or `annotate` in the real checkout without `--qrels`/`--labels-dir` would have written synthetic qrels, a synthetic `qrels_v1.meta.json` (which makes `write_qrels` refuse the real annotation later), the to-do file and the label exports into the tracked `knowledge/eval/qrels` and `knowledge/eval/labels` trees, and `score-retrieval` and `tune --apply` would have read that default.
- Design: one shared rule, `_common.refuse_dry_run_default_in_checkout`. When the run is a dry run and `repo_root()` is the checkout that holds the code (the real checkout), the repository-relative defaults are refused with `path_outside_repo` (exit 2): the user must pass `--qrels` and, for `annotate`, `--labels-dir`. Every default goes through it (`retrieval._qrels_path` for `pool`, `annotate`, `score-retrieval`, `tune --apply`; `annotate._labels_dir` for the exports), and each command resolves the location before any gate, label or write, so a refusal leaves nothing behind. The four commands therefore agree on where a dry run's qrels live: the file named by `--qrels`, written by `pool`/`annotate` and read by `score-retrieval`/`tune --apply`.
- Real (non-dry) runs keep the tracked default (17-01 and 17-40 commit those files). Synthetic worlds set `WSI_REPO_ROOT` to a tmp repository, so there the default stays usable and no existing test or `rag_world.py` changed.
- `annotate` now settles the labels directory (and, for relevance, the qrels file) before the session instead of after it; the non-relevance tasks no longer resolve a qrels path they never write.
- Tests: `test_dry_run_defaults_inside_the_project_checkout_are_refused_and_write_nothing` (the world's repository stands in for the checkout; all four commands refuse, the tracked tree is byte-identical, nothing is created elsewhere) failed before the fix (`pool` exited 0 and wrote the tree). `test_dry_run_with_explicit_paths_writes_and_scores_the_same_qrels` (explicit paths, `score-retrieval` finds what `annotate` wrote) already passed before the fix and pins that path.

**Second held-out access from `retrieve` (Issue 1 above), `fcd00ef` test, `8af2e3b` fix.** `retrieve` and `score-retrieval` now accept `--new-test-access` and `--reason` and pass them to `acquire_test_access` through the one `retrieval._acquire_test_access`, which `pool` and `annotate` call too. The flag definitions and the "`--reason` needs `--new-test-access`" check moved into `_common` (`add_new_test_access_args`, `check_new_test_access_args`); the 10 non-space-character rule and the `test_access_refused` code stay in `acquire_test_access`, so no command has a copy. Without the flags the behaviour is unchanged. `generation.py` is untouched (`generate` repeats the subject once any command took it).
- Tests: `test_retrieve_takes_the_second_test_access_with_the_flags_and_the_other_commands_repeat_it` and `test_score_retrieval_takes_the_second_test_access_with_the_same_flags` (refused without flags, `--reason` alone refused, short or missing reason refused with the count at 1, a reasoned `--new-test-access` takes access 2, then `retrieve`, `score-retrieval` and `pool` repeat the new subject without a flag at count 2). Both failed before the fix (the flags were unrecognised arguments).

Verification after the last fix commit: `test_eval_rag_retrieval_cli.py`, `test_eval_rag_generation_cli.py`, `test_eval_store_guard.py` and `test_assistant_isolation.py`: 118 passed, 0 failed (junit); `ruff check` clean on `experiments/eval_rag_cmds` and the test file; `rag_world.py` and `src/ai` not touched.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-26*
