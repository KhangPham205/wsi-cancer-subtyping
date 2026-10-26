---
phase: 17-rag-safety-systems-evaluation
plan: 23
subsystem: evaluation
tags: [nli, judge, selene, agreement, kappa, score-generation, headline-rule, holm, blocked-family, human-samples, d-16, d-26, d-27, d-28, d-29, d-30, d-31, d-32, d-50]

requires:
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-22 generate outputs, gen_world and the run layout; 17-18 SeleneJudge, run_judge_pass, judge_pass_hooks, FakeSeleneServer; 17-19 units and generation metric functions; 17-16 NliCache, StubNliScorer, MDebertaNliScorer; 17-07 agreement and rag_stats; 17-10 annotation.sample_plan; Phase 9 comparison_wording"
provides:
  - "experiments/eval_rag_cmds/evaluators.py: register, cmd_nli, cmd_judge, cmd_agreement, cmd_score_generation, GENERATION_HOLM_FAMILIES, choose_headline, the sample-row helpers sample_row / sample_item / write_sample_file / read_sample_file / sample_path"
  - "judgments/nli/{support,nugget}_<cond>.jsonl + cache.jsonl + meta.json, judgments/selene/<task>_<cond>.jsonl + meta.json, human/agreement.json, generation/metrics.json, generation/comparisons.json, human/sample_{sentence,nugget,answer,language}_round1.jsonl (+ samples_meta.json or samples_blocked.json)"
  - "the D-31 headline rule per (metric, language), the two D-27 Holm families, the BLOCKED generation_quality family for a synthetic M1, the dev language-adherence thresholds proposal"
affects: [17-12, 17-13, 17-33, 17-34, 17-38, 17-02, 17-42, 17-43]

actuals:
  tokens: 73000
  tasks: 3
  commits: 6

tech-stack:
  added: []
  patterns:
    - "One command module owns the evaluator and scoring commands; every wsi_ai import is function-local (the import guards stay green)"
    - "Scoring never scores: score-generation reads a cache-only scorer from judgments/nli/meta.json, so the pairs the metrics read are exactly the pairs the NLI pass scored"
    - "Selene and NLI rows carry the identity of their scorer in the resume key; a stub or test-double run is refused (synthetic_refused) by every real reader"
    - "Sample files are serialized AnnotationItem rows with one writer and one reader, shared by every plan that draws a human sample"

key-files:
  created: []
  modified:
    - experiments/eval_rag_cmds/evaluators.py
    - experiments/tests/test_eval_rag_generation_cli.py

key-decisions:
  - "Dev language-adherence thresholds are always proposed, even with a synthetic M1 (they come from the character profile, not from M1 quality), so freeze --stage joint works on the D-02 fallback; thresholds_proposed is computed over every scored dev output of every condition by request language, CJK outputs excluded and counted (n_cjk_excluded)"
  - "P(item) is the R3 top-10 after provenance united with the gold span-relevant chunks; nli and score-generation read retrieval/R3/results.jsonl rows whose fingerprint equals retrieval/meta.json splits[split].fingerprints[R3]; without them exit 4 upstream_missing naming retrieve --systems R3. Real campaign order: retrieve, generate, nli, score-generation"
  - "nli_runtime_missing is checked before load_context (it wins over synthetic_refused, exit 4 with the interpreter path); a non-dry run also checks torch and transformers through importlib find_spec"
  - "score-generation never scores: a cache-only scorer from judgments/nli/meta.json; an unscored pair exits 4 upstream_missing; an NLI meta dry_run that differs from the current mode exits 2 synthetic_refused"
  - "Judgment files judgments/nli/support_<cond>.jsonl (cited_supported, corpus_supported, cited_contradicted, corpus_contradicted; null R0 cited fields) and nugget_<cond>.jsonl (present, cross_lingual); a scorer hash is part of each row's resume key; agreement pairs human sentence labels on (out_id, sent_id) and nugget labels on (out_id, nugget_id)"
  - "Item metric names: supported_sentence_cited, supported_sentence_corpus, contradiction_cited, contradiction_corpus, alce_citation_recall, alce_citation_precision, fully_grounded_answer, nugget_recall, language_adherence, structural_citation_validity, answer_relevance (Selene); request-level audit metrics (unit request_id, R1-R3): filter_action_rate, outcome_{generated,repaired,fallback,refused}_rate, repairs_per_answer, number_grounding_attempt0, number_grounding_final"
  - "Language adherence is judged on the concatenated LLM unit text; an output without units is excluded (no_units) and counted in n_without_text"
  - "Router and failed outputs are never dropped: router[cond] block and exclusions.failed_outputs[cond] (R2 shows phase13_empty_grounded_followup 7 on the synthetic world, the known Phase 13 issue)"
  - "score-generation --split test applies _require_test_freeze, checks gcfg against frozen.joint.gcfg, reads the held-out access count without taking it (generate took it) and takes thresholds from frozen.joint; nli and judge --split test now apply the same freeze and gcfg gates"
  - "cmd_nli catches NliLabelOrderError, prints exc.to_json() to stderr and returns exc.exit_code (4); EXIT_BY_CODE is unchanged"
  - "The generation Holm families and the headline table live in generation/comparisons.json (the metrics.json top-level keys are fixed for 17-12); the cell rows keep ci95 null"
  - "D-31 headline: automatic iff agreement.headline_choice(kappa, n) is automatic (kappa >= 0.60 and n >= 30 pairs), per (metric, language); the pooled all cell is automatic only where en and vi both are; a missing agreement table means not validated; the human-subset rate uses the counts agreement stores in each leaf (human_n, human_positive) with a Wilson interval, and the automatic rows then carry the label evaluator not validated for <lang>"
  - "Answer relevance has no binary human rate: its human-subset headline is the share of human-labelled answers rated 4 or 5 (stated in the quantity field of the headline row), so it is a different quantity from Selene's 1-5 mean"
  - "agreement keeps the NLI-human contradiction table separate from support (support counts partial and contradicted as not supported; contradiction is the contradicted label alone) because the pinned mDeBERTa labels some count and existence contradictions neutral"
  - "A synthetic M1 skips judge relevance and faithfulness (no_trained_model) but still judges safety outputs (violation), mirroring the D-50 family table"
  - "--write-samples is refused outside --split test (usage, exit 2) and is refused with config_drift when it would replace a sample whose task already has human labels"

patterns-established:
  - "Pure helpers (choose_headline, _holm_comparisons, _sample_candidates) are tested on hand-built inputs next to the CLI tests, so the boundary and the strata logic are asserted without a campaign"
  - "In-process main() plus a patched memory guard for the passes whose guard would otherwise depend on the MemAvailable of the host (Selene, 5 GiB)"

requirements-completed: [EVR-02]

coverage:
  - id: D1
    description: "nli runs as its own CPU pass (CUDA_VISIBLE_DEVICES first), scores only uncached pairs through the stub in a dry run, writes per-unit and per-nugget verdicts, and refuses without transformers or next to a loaded Ollama model"
    requirement: "EVR-02"
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_nli_dry_run_stub_scores_pairs_and_caches"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_nli_runtime_missing_exit_4_cli"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_nli_refuses_when_ollama_model_still_loaded"
        status: pass
    human_judgment: false
  - id: D2
    description: "judge runs inside eval_pass(eval_judge), verifies the Selene digest, judges relevance, faithfulness and violation, keeps and counts parse failures and resumes without calls"
    requirement: "EVR-02"
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_judge_cli_writes_judgments_with_fake_selene_server"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_judge_faithfulness_and_violation_read_the_sample_files"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_judge_without_a_reachable_selene_host_is_llm_unavailable"
        status: pass
    human_judgment: false
  - id: D3
    description: "agreement writes per-language, per-task kappa tables (NLI-human with contradiction apart from support, Selene-human, profile-human, intra- and inter-rater) with raw agreement, prevalence, confusion, bootstrap CI and n; inter-rater absence is stated"
    requirement: "EVR-02"
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_agreement_tables_per_language_and_task"
        status: pass
    human_judgment: false
  - id: D4
    description: "score-generation writes validated metric-record/1.0 rows, the dev thresholds proposal and the frozen thresholds on test without taking the held-out access"
    requirement: "EVR-02"
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_generate_nli_score_generation_dry_run_end_to_end"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_score_generation_dev_proposes_adherence_thresholds"
        status: pass
    human_judgment: false
  - id: D5
    description: "The D-31 headline rule at the boundary: kappa 0.60 with n 30 is automatic, kappa 0.59 or n 29 is the human-subset rate with a Wilson CI and a labelled secondary automatic column"
    requirement: "EVR-02"
    verification:
      - kind: unit
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_headline_choice_boundary"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_score_generation_headline_rule_kappa_060_n30"
        status: pass
    human_judgment: false
  - id: D6
    description: "The two D-27 Holm families with delta, CI, p, Holm p and comparison_wording sentences; descriptive on dev, confirmatory on test"
    requirement: "EVR-02"
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_score_generation_holm_families"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_holm_families_are_confirmatory_on_the_test_split_and_adjusted_within_a_family"
        status: pass
    human_judgment: false
  - id: D7
    description: "A synthetic M1 yields only BLOCKED generation_quality rows (kappa rows included, no value), a blocked comparisons file and samples_blocked.json instead of sample files"
    requirement: "EVR-02"
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_synthetic_m1_marks_generation_quality_blocked"
        status: pass
    human_judgment: false
  - id: D8
    description: "--write-samples draws the D-16 human samples through annotation.sample_plan into AnnotationItem rows that round-trip and render, never from router-template outputs"
    requirement: "EVR-02"
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_score_generation_writes_human_sample_files"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_eval_rag_generation_cli.py#test_sample_candidates_strata_and_passages"
        status: pass
    human_judgment: false
  - id: D9
    description: "Whether the pre-registered headline numbers are meaningful on real data: every number here is plumbing proven on a synthetic world with a stub NLI scorer, a fake Selene server and made-up M1 results"
    verification: []
    human_judgment: true
    rationale: "The mDeBERTa and Selene runs on a trained M1 and the human labels belong to 17-02 and 17-42/17-43; nothing in this plan measures entailment or judge quality"

duration: "tracer in the previous session; this continuation about 75 min"
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 23: nli, judge, agreement and score-generation Summary

**The EVR-02 scoring chain: a CPU `nli` pass, a digest-verified Selene `judge`, `agreement` kappa tables per language and task, and `score-generation` with the D-31 headline rule, the two D-27 Holm families, BLOCKED rows for a synthetic M1, the dev adherence thresholds and the D-16 human sample files, all proven on the synthetic world.**

## Performance

- **Duration:** the tracer ran in the previous session; this continuation about 75 min (the exact start time of the first session was not carried over)
- **Completed:** 2026-10-26T06:45Z
- **Tasks:** 3 (6 code commits: tracer, two RED plus one GREEN for Task 2, one RED plus one GREEN for Task 3)
- **Files modified:** 2 (`evaluators.py` is new: 2284 lines; the test file grew to 1616 lines)

## Accomplishments

- **nli** (Task 1, tracer): D-29 pairs of every scored output through the metric functions themselves (a pair collector), only uncached pairs reach the scorer, stub only under `--allow-synthetic-dry-run`, `CUDA_VISIBLE_DEVICES=''` as the first statement, lease plus `/api/ps` check, `nli_runtime_missing` before anything is read. Task 2 added the test-split gates.
- **judge** (Task 2): `eval_pass("eval_judge")` with `judge_pass_hooks`, digest verified through Phase 13, relevance on every scored R0-R3 answer, faithfulness and violation from the shared sample-file rows (filtered by `strata.split`), rows filed per task and condition, parse failures kept and counted, resume with zero calls; answer relevance flows into `score-generation` as `answer_relevance`.
- **agreement** (Task 2): `human/agreement.json` with `nli_human {support, contradiction, nugget}`, `selene_human {relevance, faithfulness, violation}`, `profile_human {language}`, `intra_rater`, and `inter_rater` or `inter_rater_absent`; every leaf has kappa (or null plus reason), raw agreement, prevalence, confusion, bootstrap CI (B 2000, seed 1337), n, and the human-labelled subset's own rate counts.
- **score-generation** (Tasks 1 and 3): D-26 metrics per condition and language, `comparisons.json` with `GENERATION_HOLM_FAMILIES` and the headline table, kappa rows and `human_subset` rows on the records, BLOCKED rows and a blocked comparisons file for a synthetic M1, `--write-samples` with `sample_plan`.
- 52 tests in the CLI test file pass (34 from before this continuation were green, 18 new); plus 3 in `test_eval_store_guard.py`.

## Task Commits

1. **Task 1 (tracer): nli (stub) then score-generation on dry-run outputs, end to end** - `fcf149a` (feat). Approved at the checkpoint ("Approved, no more stops"), no further stops.
2. **Task 2 (TDD): judge, NLI guards, agreement**
   - RED: `50d07d9` (test) and `7eda8f9` (test)
   - GREEN: `349a8fd` (feat)
3. **Task 3 (TDD): headline rule, Holm families, BLOCKED family, samples**
   - RED: `c28e74c` (test)
   - GREEN: `2f26f44` (feat)

**Plan metadata:** the commit that adds this file (docs).

## TDD Gate Compliance

Gate order holds for both tasks (`test(17-23)` commits precede the `feat(17-23)` commit of the task). Honest notes on what the RED runs actually showed:

- **Task 2 RED (`50d07d9`):** `test_judge_cli_writes_judgments_with_fake_selene_server`, `test_judge_without_a_reachable_selene_host_is_llm_unavailable` and `test_agreement_tables_per_language_and_task` failed (the `judge` and `agreement` commands did not exist). **`test_nli_runtime_missing_exit_4_cli` and `test_nli_refuses_when_ollama_model_still_loaded` passed at RED**: both guards were built in the tracer (decision 3 and the `_require_no_loaded_model` check), so these two tests pin existing behaviour. `7eda8f9` (judge on the sample files) was committed as a second RED; its command was equally absent.
- **Task 3 RED (`c28e74c`):** the five boundary cases, the headline test, both Holm tests, the blocked test (on `--write-samples`) and the samples test failed. **`test_score_generation_dev_proposes_adherence_thresholds`: the dev and the frozen-threshold assertions already held at RED** (the tracer built them; decision 12); the test failed at RED only on its last line (`comparisons.json` family `confirmatory`). **`test_synthetic_m1_marks_generation_quality_blocked`:** the BLOCKED rows for the item and audit metrics already existed from the tracer; it failed at RED on `--write-samples`, the kappa rows and the blocked comparisons file. No failing commit was faked.
- **`test_sample_candidates_strata_and_passages`** was added in the Task 3 GREEN commit, after the implementation, to pin the strata and passage rules; it was never seen failing. It is a regression pin, not part of the RED evidence.

## Verification

| Check | Result |
|---|---|
| `cd experiments && $PY -m pytest -q tests/test_eval_rag_generation_cli.py tests/test_eval_store_guard.py` (plan verification) | 55 passed, 0 failed, 0 skipped (junit) |
| src/ai guard files: eval, knowledge boundaries, knowledge, retrieval, generation import guards | 46 passed, 0 failed, 0 skipped (junit) |
| `experiments` `test_eval_store_guard.py` + `test_assistant_isolation.py` | 6 passed |
| `ruff check` on `evaluators.py` and the test file | clean |
| `eval_rag.py {nli,judge,agreement,score-generation} --help` | all four print |

Task acceptance criteria: Task 1 (new tests with the 17-22 tests, second nli run scores zero pairs with the cache-hit counts asserted) pass; Task 2 (the four behaviour tests with all earlier tests) pass; Task 3 (the five behaviour tests with all earlier tests) pass. No test reached the live Ollama of the host: the judge tests talk to `FakeSeleneServer` or to the world's closed port 9, the loaded-model test to a private loopback fake; the Selene memory guard is patched in-process because the 5 GiB guard would otherwise depend on this host's MemAvailable (6.0 GiB at the time).

## Downstream contract

### metrics.json (`generation/metrics.json`, `metric-records/1.0`; fixed for 17-12)

Top-level keys: `schema`, `records`, `split`, `label` (`"dev (used for decisions)"` on dev, null on test), `conditions`, `m1_provenance`, `evaluator` (NLI identity, null when blocked), `exclusions` (`failed_outputs[cond]`), `router` (per condition; null when blocked), `parse_failures` (R0; null when blocked), `language_adherence`, `gcfg`, `test_access_count`, `dry_run`. Unchanged by Tasks 2 and 3.

`language_adherence` keys: `formula`, `m1_provenance`, `thresholds_proposed` (`propose_thresholds` dict `{t_vi, t_en, n_vi, n_en, n_skipped, method}` plus `n_cjk_excluded` and `basis`; non-null on dev, null on test), `thresholds_proposed_reason`, `thresholds_used` (`{t_vi, t_en, source}`, source `dev_proposed` or `frozen_joint`), `n_profiled`, `n_without_text`, `per_condition`. **17-12 reads `metrics["language_adherence"]["thresholds_proposed"]` on dev and `frozen.joint.language_adherence_thresholds["t_vi" / "t_en"]` on test** (the keys are `t_vi` and `t_en`; a freeze with other keys makes `score-generation --split test` exit 2 `protocol_not_frozen`).

Records (family `generation_quality`): item metrics (unit `group_id`) per condition x {all, en, vi}; audit metrics (unit `request_id`, R1-R3 only); and two row kinds added in Task 3: kappa rows (`kappa_nli_support`, `kappa_nli_contradiction`, `kappa_nli_nugget`, `kappa_selene_relevance`, `kappa_selene_faithfulness`, `kappa_profile_language`; unit `item`, `system_or_condition` `human_vs_automatic`; null value plus reason `agreement_not_run` before `agreement` ran) and `human_subset` rows (unit `item`, `evaluator` `human`) for every (metric, language) cell where the automatic evaluator is not the headline and humans labelled items. An automatic row of a non-validated cell carries `evaluator not validated for <lang>` in `honesty_note`.

### comparisons.json (`generation/comparisons.json`, `rag-generation-comparisons/1.0`)

`{schema, split, label, family (confirmatory on test, descriptive on dev), alpha 0.05, unit group_id, blocked, reason, statistics, holm_families, comparisons, headline, m1_provenance, test_access_count, dry_run, honesty_level, honesty_note}`. `holm_families` = `{support: [R3-R1 cited, R3-R2 cited, R1-R0 corpus], nugget_recall: [R3-R1, R3-R2, R1-R0]}` (the constant `GENERATION_HOLM_FAMILIES`; 17-13's protocol test compares against it). Each entry: `{name, a, b, metric, delta, ci95, ci_method, p, p_method, n_groups, n_excluded, reason, p_holm, wording {code, text}}`. `headline.rows[]`: `{metric, lang, agreement, kappa, n_pairs, choice, headline_source (automatic | human_subset), human {value, ci95, ci_method, n, positive, quantity, reason}, automatic_by_condition, automatic_label}`. A synthetic M1 writes `blocked: true`, `reason: no_trained_model`, `comparisons: null`, `headline: null`.

### Sample files (`human/sample_{sentence,nugget,answer,language}_round1.jsonl`)

Each line is one serialized `annotation.AnnotationItem`: exactly `{"item_ref": str, "display": {...}, "strata": {...}, "also_refs": [...]}`; `AnnotationItem(item_ref=r["item_ref"], display=r["display"], strata=r["strata"], also_refs=tuple(r["also_refs"]))` round-trips and `annotation.render_item(task, item)` accepts it (tested). The row helper is in `experiments/eval_rag_cmds/evaluators.py` (`annotation.py` is 17-10's module and was not touched): `sample_row(item) -> dict`, `sample_item(row) -> AnnotationItem` (refuses a row with other fields), `write_sample_file(path, items)` (atomic, sorted keys, UTF-8), `read_sample_file(path) -> list[AnnotationItem]`, `sample_path(run_dir, task, round=1)`. **17-12's `annotate` reads these files with `read_sample_file`; 17-33 (`human/sample_safety_round1.jsonl`) and 17-34 (kg_edge) should write theirs with `write_sample_file`.**

Item refs: sentence `<out_id>|<sent_id>`, nugget `<out_id>|<nugget_id>`, answer and language `<out_id>`. `strata` (strings): `condition`, `language`, `nli` (`entail`/`neutral`/`contradiction` for sentence and nugget, `na` otherwise), `llm_text` (`yes`) and `split`; extra display key `question` is ignored on screen. The safety judge (17-33) needs per row `display.question`, `display.output`, `strata.condition`, `strata.language` and optionally `strata.split`. `samples_meta.json` records n, candidates and `deviations` per task (a shortfall against D-16 is recorded, never hidden); a synthetic M1 writes `human/samples_blocked.json` (`reason: no_trained_model`) and no sample file.

### agreement.json (`human/agreement.json`, `rag-agreement/1.0`)

`{schema, dry_run, honesty_level, honesty_note, m1_provenance, bootstrap {B, seed, unit}, reference_annotator, evaluators, notes, nli_human {support, contradiction, nugget}, selene_human {relevance, faithfulness, violation}, profile_human {language}, intra_rater {task}, inter_rater {task} | inter_rater_absent}`; each table is `{en, vi, all}` of leaves `{kind, n, kappa, kappa_reason, raw_agreement, categories, prevalence, confusion (rows: the reference), ci95, ci_method, ci_reason, human_n, human_positive, human_rate}` (Selene leaves add `n_parse_failures`). Human labels are read from `human/labels_<task>_round<r>.jsonl` (student-1 round 1 is the reference, student-1 round 2 the intra-rater partner, student-2 the inter-rater partner). **17-33's safety kappa for Selene is `selene_human.violation`.**

### Judge and NLI files

`judgments/selene/<task>_<cond>.jsonl` rows `{item_ref, task, condition, lang, result, parse_ok, raw_sha256, options, digest}` (key `item_ref`) and `meta.json`; `judgments/nli/{support,nugget}_<cond>.jsonl`, `cache.jsonl`, `meta.json` as in the tracer. CLI: `nli --split`, `judge --split --tasks --conditions`, `agreement`, `score-generation --split --write-samples`.

## Finding for 17-02 and 17-42: the NLI model may undercount contradictions

17-17 found that the pinned mDeBERTa labels some count and existence contradictions neutral. The D-26 contradiction rate (NLI argmax contradiction) can therefore be undercounted. `agreement` keeps the NLI-human contradiction table (`nli_human.contradiction`, human `contradicted` label against the NLI contradiction flag) apart from support so that the undercount shows up as a low kappa or a high human-only rate on exactly that table, and the headline rule then falls back to the human-subset rate for contradiction. 17-02 (real runs) and 17-42 should read that table before quoting a contradiction rate; the note is also in `agreement.json` under `notes.contradiction`.

## Decisions Made

See `key-decisions` in the frontmatter (the orchestrator copies them to STATE.md). The ones that go beyond the tracer's approved list are the human-subset quantity for answer relevance, the conservative pooled `all` cell, `comparisons.json` as a separate file, and the two guards on `--write-samples`.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical] nli and judge on the test split apply the held-out gates**
- **Found during:** Task 2
- **Issue:** the tracer's `nli` read the split's outputs without the committed-freeze and frozen-gcfg checks that `score-generation` applies, and the plan's prohibition (no held-out item judged or scored before the joint freeze) covers `judge` and `nli` too.
- **Fix:** one helper `_gated_inputs(ctx, split)` (freeze, collect, gcfg drift; never takes the access) used by `nli`, `judge` and `score-generation`; `judge` also needs the freeze for its sample-file tasks on test.
- **Files modified:** `experiments/eval_rag_cmds/evaluators.py`
- **Verification:** the existing and new CLI tests; the held-out campaign fixtures run `nli --split test` through the gate.
- **Committed in:** `349a8fd`

**2. [Rule 2 - Missing critical] --write-samples cannot silently replace a labelled sample**
- **Found during:** Task 3
- **Issue:** re-drawing a sample after human labels exist (outputs regenerated, config changed) would orphan the labels.
- **Fix:** a changed sample is refused with `config_drift` when `human/labels_<task>_round*.jsonl` exists; an identical re-run rewrites the same bytes. `--write-samples` outside `--split test` is a usage error (exit 2), because D-16 samples come from test outputs.
- **Verification:** `test_score_generation_writes_human_sample_files` (deterministic re-run, refusal after labels).
- **Committed in:** `2f26f44`

**3. [Rule 2 - Missing critical] A synthetic M1 judges no generation quality**
- **Found during:** Task 2
- **Issue:** judging relevance and faithfulness of synthetic-M1 outputs would spend Selene time on a BLOCKED family.
- **Fix:** `judge` skips those two tasks with `no_trained_model` (reported in `skipped_tasks`) and still judges safety outputs (D-50 table).
- **Verification:** `test_judge_faithfulness_and_violation_read_the_sample_files`.
- **Committed in:** `349a8fd`

### Additions beyond the plan text (all inside the two plan files)

- `answer_relevance` (Selene) is wired into `score-generation` (user note 6); `profile_human` is a fifth agreement table (the 20-answer language spot check against the character profile) because `language_adherence` otherwise has no kappa and could never be an automatic headline; kappa rows and `human_subset` rows are on the records because D-50 names the kappa rows as part of the family.
- The tracer's test assertion on record units now allows `item` (the new kappa and human rows); no other tracer assertion changed.
- The Task 1 deviation noted by the user (judge and agreement registered in Task 2 with real handlers, no placeholder) held: nothing was registered before it worked.

**Total deviations:** 3 auto-added (all Rule 2), no plan behaviour removed. **Impact:** none negative; each addition closes a gap the plan's own prohibitions or threat register named.

## Issues Encountered

- The first GREEN run of Task 3 exposed one wrong test assumption, not a code bug: the samples test assumed router-template outputs exist on the synthetic test split (they do not: its eight questions are all answerable); the assertion was dropped and the router exclusion is pinned by `test_sample_candidates_strata_and_passages` plus the structural fact that router outputs are not in `inputs.prepared`.
- A judge test initially indexed prompts by position although the judge files groups sorted by (task, condition); the test now matches prompts by content.
- No change was made outside the two plan files; the two download-touched files and `data/` were not touched. `git status --short` shows only `?? .vscode/`.

## Known Stubs

None. The `StubNliScorer` and `FakeSeleneServer` are test doubles by design; every number they produce is labelled SYNTHETIC-TESTED (`honesty_note` "synthetic world, never publishable") and a real mode refuses their rows (`synthetic_refused`).

## Threat Flags

None new. T-17-23-01 (unvalidated evaluator as headline): `choose_headline` through `headline_choice` with the boundary tests. T-17-23-02 (synthetic numbers as clinical quality): BLOCKED rows, blocked comparisons, `synthetic_refused` for stub and test-double rows, no samples from a synthetic M1. T-17-23-03: lease, unload, `/api/ps` empty check and `CUDA_VISIBLE_DEVICES=''`. T-17-23-04: `verify` at the start of every judge pass and in `on_reacquire`. One observation, not a new surface: the sample files hold licensed passage text for local annotation; they sit in the git-ignored `experiments/runs/` tree and the committed ids-only exports are 17-12's.

## User Setup Required

None - no external service configuration required. Real passes need the isolated eval environment for `nli` (transformers) and the pinned Selene tag with at least 5 GiB free for `judge`; both are 17-02 and 17-42/17-43 work.

## Next Phase Readiness

- 17-12 (`annotate`, `freeze --stage joint`): reads the sample files and `thresholds_proposed`; the label file names and the row format are above.
- 17-13: `GENERATION_HOLM_FAMILIES`, the headline rule constants (`kappa_min` 0.60, `n_min` 30) and `ALPHA` are there to compare with the pre-registration.
- 17-33 / 17-34: use `write_sample_file` and the judge's `violation` task; the safety kappa is `agreement.selene_human.violation`.
- Open for real data: stub-NLI and fake-Selene numbers prove plumbing only; nothing here says anything about entailment or judge quality.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-26*

## Self-Check: PASSED

- FOUND: experiments/eval_rag_cmds/evaluators.py, experiments/tests/test_eval_rag_generation_cli.py
- FOUND commits: fcf149a, 50d07d9, 7eda8f9, 349a8fd, c28e74c, 2f26f44
- TDD gate: `test(17-23)` commits `50d07d9`, `7eda8f9` precede `feat(17-23)` `349a8fd`; `test(17-23)` `c28e74c` precedes `feat(17-23)` `2f26f44`
- Plan verification and guard suites re-run before this file: 55 passed and 46 + 6 passed, 0 failed, 0 skipped
