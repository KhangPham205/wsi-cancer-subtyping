---
phase: 17-rag-safety-systems-evaluation
plan: 11
subsystem: evaluation
tags: [retrieve, score-retrieval, tune, embedder-ab, b0, holm, en-vi-gap, d-17, d-18, d-19, d-20, d-21]

requires:
  - phase: 12-graph-rag-retrieval
    provides: GraphRAGRetriever.retrieve_with_trace, RetrieverConfig.mode, RetrievalSettings.from_env, open_rag_index
  - phase: 13-grounded-generation
    provides: sanitize_question
  - phase: 17-rag-safety-systems-evaluation (17-06, 17-07, 17-09)
    provides: retrieval metrics and relevance, rag_stats and BM25, dispatcher, run plumbing and the synthetic world
provides:
  - "experiments/eval_rag_cmds/retrieval.py: retrieve, score-retrieval and tune (register, cmd_retrieve, cmd_score_retrieval, cmd_tune, RETRIEVAL_HOLM_FAMILIES, gold_test_ids, decide_grid, decide_challenger, vi_en_ratio)"
  - "run-dir files: retrieval/{B0,R1,R2,R3}/results.jsonl, retrieval/{meta,metrics,comparisons,judged_at_k,tuning}.json, retrieval/tuning/<combo_id>/results.jsonl, retrieval/tuning/challenger/results.jsonl, retrieval/tuning/arms.json, retrieval/ADR_draft.md"
  - "synthetic-world helpers in rag_world.py: templates, group-level qrels, m1_sources.json, freeze with tuned parameters"
affects: [17-12, 17-13, 17-14, 17-16, 17-41]

actuals:
  tokens: 36500
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "pure decision functions (decide_grid, decide_challenger) separated from the I/O so the pre-registered rules are unit-tested at the boundary values"
    - "two-step tuning forced by the judgments: tune retrieves, pool/annotate judge, tune --apply scores without retrieving again"
    - "a refusal writes its diagnosis first (judged_at_k.json lists the unjudged pairs) and then exits 2"

key-files:
  created:
    - experiments/eval_rag_cmds/retrieval.py
  modified:
    - experiments/tests/test_eval_rag_retrieval_cli.py
    - src/ai/wsi_ai/evaluation/testing/rag_world.py

key-decisions:
  - "A dev run follows the freeze file when one exists: retrieval.tuned_params (tau, w_kg, k_vec) and the index id are applied on both splits; without a freeze file the code defaults are used. On the test split the R3 fingerprint equals frozen.joint.rcfg."
  - "m1-sources/1.0 is the shape retrieve reads from <run>/m1_sources.json; retrieval reads only buckets[label][bucket].value and .calibrated (17-22 select-m1 will write it)."
  - "gold_test_ids(gold_set) is the one lock-id set every command that spends rag_gold_v1 must pass, so they share one access."
  - "Resume key (item_id, intent, system, fingerprint); R1/R2/R3 each get their own rcfg; B0's fingerprint is an rcfg_-prefixed hash of the BM25 parameters and index, a row key only."
  - "Metric names Recall@{3,5,10}, MRR@10, nDCG@{5,10}, nugget_coverage@6, judged@10; records use lang all|en|vi, intent all|<gold intent>, unit group_id, ci95 None; default qrels path knowledge/eval/qrels/qrels_v1.jsonl."
  - "comparisons.json is worded confirmatory on the test split and descriptive on dev (a dev run is used for decisions, so it never reads better or worse, 09 D-33); ALPHA 0.05 is a module constant mirroring the 17-13 pre-registration."
  - "tune is two steps: without --apply it retrieves the 9 arms on R3 (k_vec 20) and the challenger at the shipped defaults; with --apply it scores those rows against the dev qrels without retrieving. The challenger is compared against the default arm because the A/B must run before any judgment exists."
  - "A challenger OOM or unavailable event is recorded in arms.json, accumulates across reruns and rejects the challenger whatever its scores."
  - "tune --split test exits 2 test_access_refused before the run, the gold set or any index is read."

patterns-established:
  - "Holm family constant in code (RETRIEVAL_HOLM_FAMILIES) for the 17-13 protocol test to compare with the pre-registration"
  - "Unblinded descriptive table for report groups, kept out of every denominator and every test"

requirements-completed: [EVR-01]

coverage:
  - id: D1
    description: "retrieve runs R1/R2/R3 (and optional B0) through the shipped retriever with production-mirroring inputs, resumable rows and R2 empties kept"
    requirement: EVR-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_retrieve_and_score_dev_synthetic"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_retrieve_rows_mirror_production_inputs"
        status: pass
    human_judgment: false
  - id: D2
    description: "retrieve and score-retrieval on the test split refuse before the joint freeze and on config drift, and share one rag_gold_v1 access"
    requirement: EVR-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_retrieve_test_split_refused_before_the_joint_freeze"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_retrieve_test_split_refuses_config_drift_without_spending_the_access"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_retrieve_and_score_test_split_share_one_access_after_the_synthetic_joint_freeze"
        status: pass
    human_judgment: false
  - id: D3
    description: "score-retrieval metrics.json as metric-record/1.0 rows with group-mean aggregation, exclusions, empty-ranking, drop-count and latency blocks"
    requirement: EVR-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_retrieve_and_score_dev_synthetic"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_r2_rows_with_no_evidence_counted_not_dropped"
        status: pass
    human_judgment: false
  - id: D4
    description: "comparisons.json: two Holm families with Phase 5 CI and permutation p, EN/VI gap, VI/EN Recall@5 ratio flag, descriptive B0 and per-intent tables, unblinded report-group table"
    requirement: EVR-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_comparisons_holm_families_and_en_vi_gap"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_vi_en_ratio_flags_a_limitation_below_point_nine"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_report_groups_scored_separately_unblinded"
        status: pass
    human_judgment: false
  - id: D5
    description: "judged_at_k.json and the unjudged_pool refusal on the test split (judged@10 = 1.0 for every scored system)"
    requirement: EVR-01
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_unjudged_pool_refused_on_test_split"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_unjudged_chunks_are_reported_but_not_refused_on_dev"
        status: pass
    human_judgment: false
  - id: D6
    description: "tune: dev-only grid on R3 and embedder A/B with the pre-registered adoption rules, tuning.json and ADR_draft.md, test split refused"
    requirement: EVR-01
    verification:
      - kind: unit
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_tune_small_gain_keeps_default"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_tune_runs_the_grid_on_r3_over_this_runs_dev_rows_and_adopts_a_large_gain"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_tune_challenger_adoption_rules"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_tune_challenger_events_reject_the_challenger"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_tune_refuses_test_split"
        status: pass
    human_judgment: false
  - id: D7
    description: "Phase 12 D-31 hooks present: mode, hybrid EvidencePack regression and determinism tests pass unchanged"
    requirement: EVR-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_retrieval_retriever.py#test_modes_vector_only_kg_only + test_hybrid_bytes_unchanged_by_mode_field + test_determinism_same_content_sha + test_trace_consistent_with_pack; test_retrieval_evidence_pack.py#test_mode_serialised_only_when_not_hybrid; test_retrieval_golden_packs.py#test_golden_packs_byte_identical"
        status: pass
    human_judgment: false
  - id: D8
    description: "Behaviour on the real index, the real qrels, a live Ollama embedder and the real challenger embedder"
    requirement: EVR-01
    verification: []
    human_judgment: true
    rationale: "Everything here ran on the synthetic world (fake hash embedder, closed Ollama port, synthetic KG that yields no valid kg_only evidence); the first real run is 17-14 (dev) and 17-41 (test), so rankings, latencies and the OOM classification of a real embedder are not yet exercised."

duration: "about 25 min for the continuation (Tasks 2 and 3); Task 1 ran in an earlier session"
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 11: Retrieval evaluation commands Summary

**`retrieve`, `score-retrieval` and `tune` for R1/R2/R3 (and optional B0) through the shipped Phase 12 retriever, with group-level IR metrics, two Holm families on Phase 5 statistics, the EN/VI gap, an unjudged-pool gate for the held-out split, and a dev-only two-step tuning grid with a pre-registered embedder A/B.**

## Performance

- **Duration:** about 25 min for the continuation (Tasks 2 and 3); Task 1 ran in an earlier session and is not re-timed.
- **Tasks:** 3 (Task 1 tracer, Tasks 2 and 3 TDD)
- **Commits:** 5 task commits plus this summary
- **Files:** 3 touched (`retrieval.py` new, 1849 lines; the CLI test file, 39 tests; `rag_world.py` extended in Task 1)

## Accomplishments

- **Task 1 (tracer, commit `2545747`):** `retrieve` runs every gold item of a split through `retrieve_with_trace` with `dataclasses.replace(cfg, mode=...)` (R1 `vector_only`, R2 `kg_only`, R3 `hybrid`); B0 is Okapi BM25 over the frozen chunk texts. Requests mirror production (sanitised question, gold label, M1 confidence, `follow_up`, item language). `score-retrieval` writes `metric-record/1.0` rows. The tracer checkpoint was approved by the user ("Approved, no more stops"), and Tasks 2 and 3 ran without further stops.
- **Task 2 (RED `1be013a`, GREEN `8ef1bbe`):** `RETRIEVAL_HOLM_FAMILIES`, `comparisons.json`, `judged_at_k.json`, the `unjudged_pool` gate, the descriptive tables and the unblinded report-group table.
- **Task 3 (RED `8486d53`, GREEN `2e49dee`):** `tune` with `decide_grid`, `decide_challenger`, `tuning.json`, `ADR_draft.md` and the test-split refusal. The six named Phase 12 tests pass unchanged, so every 12 D-31 hook is present and Phase 12 was not edited.

## Task Commits

1. **Task 1: retrieve R1/R2/R3 (+B0), then score-retrieval on the synthetic world** - `2545747` (feat)
2. **Task 2: comparisons, EN/VI gap, report groups, judged gate, R2 empties** - `1be013a` (test, RED), `8ef1bbe` (feat, GREEN)
3. **Task 3: dev-only tuning grid and embedder A/B** - `8486d53` (test, RED), `2e49dee` (feat, GREEN)

**Plan metadata:** the commit of this file (docs).

The two RED commits failed for the right reason (a missing attribute or file, not a test error): the Task 2 tests failed on the absent constant, function and `comparisons.json`; the Task 3 tests failed on the absent `tune` command.

## Files Created/Modified

- `experiments/eval_rag_cmds/retrieval.py` - the three commands, the pure decision rules, the Holm families, the held-out gates and every run-dir file listed under provides.
- `experiments/tests/test_eval_rag_retrieval_cli.py` - 39 tests (28 after the tracer, 6 in Task 2, 5 in Task 3), all subprocess runs in the synthetic world except the pure-rule and event tests.
- `src/ai/wsi_ai/evaluation/testing/rag_world.py` - Task 1 only: synthetic query templates, group-level qrels with a `skip` set, `write_synthetic_m1_sources`, and a freeze that records tuned parameters.

## Decisions Made

See `key-decisions` in the frontmatter. The two that shape later plans are the shape of `m1_sources.json` and the one lock-id set, both spelled out under Downstream contract.

Additional Task 2 and 3 decisions with their reasons:

- **Dev wording is descriptive.** A dev run is "dev (used for decisions)", so `comparison_wording` is called with `family="descriptive"` on dev and `confirmatory` on test; this keeps "better" and "worse" for the one held-out run (09 D-33). The Holm adjustment is computed in both.
- **Gate before access.** `score-retrieval --split test` computes the scores and the judged block, writes `judged_at_k.json`, and only then repeats the joint access; an `unjudged_pool` refusal spends nothing and leaves the list of unjudged `(group_id, chunk_id)` pairs for `pool`.
- **Challenger at the shipped defaults.** The embedder A/B has to run before any relevance judgment exists, so the grid winner is unknown; the challenger therefore runs at `RetrieverConfig()` defaults and is compared with the default arm.
- **Events accumulate.** An OOM or unavailable event stops the challenger run, is kept in `arms.json` across reruns and rejects the challenger permanently for that run directory (the pre-registered rule is "no event occurred").
- **Same-index challenger only in a dry run.** The synthetic world has one index, so `--challenger-index` may equal the default index when `--allow-synthetic-dry-run` is set; a real run refuses a challenger built with the default embedder (`upstream_missing`) or from another corpus or chunker.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Synthetic helpers added to `rag_world.py` (a file outside `files_modified`)**
- **Found during:** Task 1
- **Issue:** `open_rag_index` refused the production query templates on the 4-source synthetic index, and the plan needs synthetic qrels, `m1_sources.json` and a freeze with tuned parameters to test anything end to end.
- **Fix:** a copy of the Phase 12 retriever-test templates, `write_synthetic_qrels(world, skip=...)`, `write_synthetic_m1_sources(run_dir)` and a `retriever_config` argument on `write_synthetic_joint_freeze`.
- **Files modified:** `src/ai/wsi_ai/evaluation/testing/rag_world.py`
- **Verification:** the 17-09 tests and the cross-phase guards still pass.
- **Committed in:** `2545747`; user-approved at the tracer checkpoint.

**2. [Rule 3 - Blocking] Report items are retrieved in Task 1 and described in Task 2's separate table**
- **Found during:** Task 2
- **Issue:** report groups carry no nuggets and no qrels, so no ranked metric exists for them.
- **Fix:** their rows are retrieved like any item and summarised in `comparisons.json` under `report_groups` (rows, empties, mean selected and ranked counts, drop counts, latency), labelled "unblinded", with no statistic.
- **Files modified:** `experiments/eval_rag_cmds/retrieval.py`
- **Committed in:** `8ef1bbe`

### Interpretations, not deviations

- `tune` has `--split` (so the test refusal is a coded `test_access_refused` and not an argparse usage error) and `--qrels`; the plan's flag list names only `--apply` and `--challenger-index`.
- `ALPHA = 0.05` is a module constant because `eval_protocol_rag.yaml` does not exist until 17-13; the 17-13 protocol test can compare it.

---

**Total deviations:** 2 auto-fixed (both Rule 3, both on the synthetic test path)
**Impact on plan:** none on production behaviour; the extra synthetic helpers are test doubles that production modules never import.

## Issues Encountered

- Two mistakes in my own RED tests, fixed before the GREEN commit: a comparison of dict key order against a file written with sorted keys, and a `"p" not in text` substring check that meant the key `"p"`. The first was fixed in the GREEN commit; the second I fixed by amending my own fresh, unpushed RED commit before writing any implementation.
- The synthetic KG fixture yields no valid kg_only evidence, so R2 is empty for every synthetic row. That is counted, not dropped (D-18, Pitfall 9) and is what the R2-empties tests assert; it is a property of the fixture, not a defect.
- A shipped floor of 0.40 drops every vector hit on the synthetic corpus (cosines near 0.11), so the tests freeze `RetrieverConfig(similarity_floor=0.0)` for meaningful metrics, and one test covers the default-floor, all-empty case.

## Verification

- `experiments/tests/test_eval_rag_retrieval_cli.py`: 39 passed, 0 failed, 0 skipped (junit totals).
- The six Phase 12 tests of the plan's verify (`test_modes_vector_only_kg_only`, `test_hybrid_bytes_unchanged_by_mode_field`, `test_determinism_same_content_sha`, `test_trace_consistent_with_pack`, `test_mode_serialised_only_when_not_hybrid`, `test_golden_packs_byte_identical`): 6 passed, unchanged.
- Cross-phase guards: `src/ai` import and boundary guards 46 passed; `experiments/tests/test_eval_store_guard.py` and `test_assistant_isolation.py` 6 passed.
- `ruff check` clean on `retrieval.py`, the test file and `rag_world.py`; `git diff --name-only -- src/ai/wsi_ai/evaluation/wording.py` prints nothing.
- Not run by this executor (the orchestrator's post-wave gate owns them): the full `src/ai`, backend and experiments suites.

## Known Stubs

None. No placeholder, hardcoded-empty data path or unwired component was left in the files of this plan, so nothing was appended to `.planning/WINDOWS.md`.

## Threat Model Coverage

| Threat | Mitigation in this plan | Evidence |
|---|---|---|
| T-17-11-01 tuning on test results | `tune` refuses `--split test` before any read; it reads only this run's dev rows and the dev qrels | `test_tune_refuses_test_split` |
| T-17-11-02 unjudged chunks scored as irrelevant on test | `unjudged_pool` gate at judged@10 = 1.0 for every scored system | `test_unjudged_pool_refused_on_test_split` |
| T-17-11-03 eval retrieval differing from production | `sanitize_question`, gold label, M1 confidence, `follow_up`, shipped retriever only | `test_retrieve_rows_mirror_production_inputs` |
| T-17-11-04 test retrieve before the joint freeze | HEAD gate, `frozen.joint`, drift check, joint-subject lock, access taken last | the three `test_retrieve_test_split_*` tests |

## Threat Flags

None. No new network endpoint, auth path or trust boundary: the commands read the run directory, the committed qrels and the local index, and write only under the run directory.

## Downstream contract

### `m1_sources.json` (`m1-sources/1.0`), written by 17-22 `select-m1`, read by `retrieve` and `tune`

```json
{"schema": "m1-sources/1.0",
 "m1_provenance": "<string; the synthetic world writes synthetic_test_fixture>",
 "buckets": {"LUAD": {"high": {"value": 0.93, "calibrated": true, "inference_id": "...", "slide_id": "...", "model_id": "..."},
                      "low": {"value": 0.61, "calibrated": true, "...": "..."},
                      "mispredicted": null},
             "LUSC": {"high": {"...": "..."}, "low": {"...": "..."}, "mispredicted": null}}}
```

`retrieve` reads only `buckets[label][bucket].value` and `.calibrated` (`high` for every question, the report item's own `confidence_bucket` for report items); the other fields are free provenance. A run without the file is refused `upstream_missing` before anything is written. Its sha256 and `m1_provenance` go into `retrieval/meta.json`.

### The one lock-id set: `gold_test_ids(gold_set)`

`eval_rag_cmds.retrieval.gold_test_ids(gold_set)` returns the sorted test-split question ids plus the test-split report item ids. Every command that spends `rag_gold_v1` (retrieval here, generation and safety later) must pass exactly this list to `acquire_test_access`, so they share the one joint subject and one access (D-10, F-01). `_lock_count` reads the current count without spending it.

### Run-directory files

- `retrieval/<system>/results.jsonl`, resume key `(item_id, intent, system, fingerprint)`; row keys `item_id, group_id, split, lang, intent, kind (qa|report), system, fingerprint, status, status_reason, post_provenance [{chunk_id, rank, score, cosine, list_id}] (top 10), selected, drops, drop_stages, timings_ms, r2_ties`. R1/R2/R3 each carry their own `rcfg_` fingerprint; B0's is a row key only.
- `retrieval/meta.json` (`splits.<split>`): index id, vectors id, corpus and KG versions, embedder, `fingerprints`, `retriever_configs`, `m1_sources_sha256`, `m1_provenance`, `n_entries`, `depth`, `test_access_count`. `score-retrieval` reads it.
- `retrieval/metrics.json` (`metric-records/1.0`): family `retrieval`, `lang` all|en|vi, `intent` all|gold intent, `unit` group_id, `ci95` None, plus `exclusions`, `empty_rankings`, `drop_counts`, `timings_ms`, `authorship_label`, `test_access_count`.
- `retrieval/comparisons.json` (`rag-retrieval-comparisons/1.0`): `holm_families`, `comparisons.<metric>.<contrast>` with `delta, ci95, ci_method, p, p_method, p_holm, n_groups, n_excluded, reason, wording{code,text}`, `en_vi_gap.<system>`, `descriptive`, `report_groups` (label "unblinded", `test` null).
- `retrieval/judged_at_k.json` (`rag-retrieval-judged/1.0`): `judged_at_10`, `judged_at_5`, `unjudged {system: n}`, `unjudged_pairs {system: [[group_id, chunk_id]]}`. `pool` and `annotate` can read the pairs.
- Error codes: `unjudged_pool` (2), `test_access_refused` (2, `tune --split test`), `upstream_missing` (4: no `m1_sources.json`, no qrels, no results, `tune --apply` before `tune`), `config_drift` and `protocol_not_frozen` (2) on the held-out path.

### Tuning hand-off to 17-12, 17-13 and 17-14

1. `tune --run R [--challenger-index IDX]` retrieves. It writes `retrieval/tuning/<combo_id>/results.jsonl` (ids like `tau0.4_wkg0.7_kvec20`), `retrieval/tuning/challenger/results.jsonl` and `retrieval/tuning/arms.json`. `pool` collects every `results.jsonl` under `retrieval/`: the rows carry `group_id` and the top 10 of `post_provenance`.
2. After judging, `tune --run R --apply` scores those rows without retrieving and writes `retrieval/tuning.json` (`rag-retrieval-tuning/1.0`: `grid`, `default`, `winner`, `decision` keep_default|adopt, `adopted {tau, w_kg, k_vec}`, `challenger {decision adopt|reject|not_run, reasons, events, ...}`, `judged_at_10_dev`, `all_judged`, `never_tuned`) and `retrieval/ADR_draft.md`.
3. **For 17-12 `freeze --stage retrieval`:** read `all_judged` (true when no arm has an unjudged top-10 chunk), not "every `judged_at_10_dev` equals 1.0". An arm whose rankings are all empty has `judged_at_10 = null` (undefined, nothing is unjudged), so a strict 1.0 test would refuse a legitimate tuning.json. `adopted` is the `tuned_params` to freeze; `RetrieverConfig` defaults and `RETRIEVER_VERSION` change only through the promotion route in `ADR_draft.md`.
4. **For 17-13:** `RETRIEVAL_HOLM_FAMILIES` and `ALPHA` (0.05) are the constants the protocol test compares; the Holm statistics seeds and `B` come from `eval_rag_v1.yaml` through `rag_stats.phase5_kwargs`.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 17-12 (pool, annotate, freeze), which consumes the files above, and for 17-14 (the first real dev run, the challenger index and the grid).
- Open points for those plans: the real challenger index and its `EmbedderSpec` (17-14); the `eval_protocol_rag.yaml` pre-registration that fixes `alpha` (17-13); `select-m1` writing `m1_sources.json` (17-22).
- No blocker for the orchestrator's post-wave gate. `STATE.md`, `ROADMAP.md` and `REQUIREMENTS.md` were not touched, as instructed.

## Self-Check: PASSED

- Files: `experiments/eval_rag_cmds/retrieval.py`, `experiments/tests/test_eval_rag_retrieval_cli.py` and `src/ai/wsi_ai/evaluation/testing/rag_world.py` exist.
- Commits `2545747`, `1be013a`, `8ef1bbe`, `8486d53` and `2e49dee` are in `git log`.
- `RETRIEVAL_HOLM_FAMILIES`, `gold_test_ids`, `vi_en_ratio`, `decide_grid`, `decide_challenger`, `cmd_retrieve`, `cmd_score_retrieval` and `cmd_tune` are defined in `retrieval.py`.
- All nine tests named in the plan exist and pass; the six Phase 12 tests pass unchanged.

## TDD Gate Compliance

Tasks 2 and 3 each have a `test(17-11)` commit followed by a `feat(17-11)` commit (`1be013a` then `8ef1bbe`; `8486d53` then `2e49dee`); no refactor commit was needed.

**Post-wave follow-up (Wave 5 fix):** `retrieve` and `score-retrieval` now take `--new-test-access` and `--reason` with the rule of `pool` and `annotate` (shared in `_common`), so a second held-out campaign can start with `retrieve` (`fcd00ef` test, `8af2e3b` fix; see 17-12-SUMMARY).

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-26*
