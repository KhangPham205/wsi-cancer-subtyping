---
phase: 17-rag-safety-systems-evaluation
plan: 02
subsystem: rag-evaluation
tags: [real-data, dev-generation, judge, nli, parity, adherence-thresholds, d-39, adr-63, handover]

requires:
  - phase: 17-01
    provides: retrieval freeze rcfg_6f176df9f786c65a and the 281-pair dev judged pool
  - phase: 17-22/17-23
    provides: generate, judge, nli and score-generation contracts
  - phase: 13-09
    provides: live generation verified on the pinned digest
provides:
  - dev generation campaign R0-R3 (EN and VI) with parity 0/0, Selene relevance, NLI and proposed language-adherence thresholds
  - four upstream dev defect fixes (audit schema, no-evidence follow-up, replay glossary, KG provenance) with regression tests and version bumps
  - the ADR-63 impact on the 17-01 freeze, quantified offline, for the joint freeze
affects: [17-40, 17-41, 17-03]

actuals:
  tokens: 25300
  tasks: 2
  commits: 5

tech-stack:
  added: []
  patterns: [append-only results filtered by the recorded rcfg, one-condition-at-a-time detached generation on a 14 GiB host]

key-files:
  created: []
  modified:
    - src/ai/wsi_ai/generation/audit.py
    - src/ai/wsi_ai/generation/pipeline.py
    - src/ai/wsi_ai/generation/__init__.py
    - src/ai/wsi_ai/retrieval/retriever.py
    - src/ai/wsi_ai/retrieval/evidence_pack.py
    - src/ai/wsi_ai/retrieval/__init__.py
    - experiments/eval_rag_cmds/generation.py
    - experiments/eval_rag_cmds/retrieval.py
    - experiments/tests/test_eval_rag_generation_cli.py
    - experiments/tests/test_eval_rag_retrieval_cli.py
    - docs/DECISIONS.md

key-decisions:
  - "Four dev defects were fixed in their owner modules before the joint freeze: audit/2 (redact and mask actions), gen-1.0.1 (no-evidence follow-up grounded input and the replay glossary), graphrag-rrf-1.0.1 (KG provenance on the traversal graph, ADR-63)."
  - "The R1 error row (one VI item, llm_timeout from an Ollama embed timeout under swap pressure) was not hand-edited: generate has no retry path for a recorded failure, so it stays an excluded item pending a decision."
  - "Proved collision false positives in the VI rules (R-DOSE-01, R-TX-01, R-RX-01 on the diacritic-stripped view) were NOT fixed here: the fix reverses a committed contract test and changes RULESET_SHA256, hence gcfg, hence a full four-condition regeneration. Held for a user decision."
  - "The shipped hybrid rcfg changes from rcfg_6f176df9f786c65a to rcfg_0efc0e79c8e05666 only through retriever_version; 17-40 accepts it only with --rcfg-changed-reason and the user's approval."

requirements-completed: []  # EVR-02 is held: two decisions are open (see Open items needing a decision); the plan's requirements array is [EVR-02]

coverage:
  - id: D1
    description: "Dev generation campaign R0-R3, EN and VI, 38 rows per condition, parity 0 verdict and 0 decision mismatches on the pinned digest"
    requirement: EVR-02
    verification:
      - kind: command
        ref: "Task 2 verify (parity.json and metrics.json assertions) re-run on the final RAGDEV state, rc 0"
        status: pass
    human_judgment: false
  - id: D2
    description: "Selene relevance, NLI and score-generation outputs with proposed language-adherence thresholds (dev, used for decisions)"
    requirement: EVR-02
    verification:
      - kind: command
        ref: "generation/metrics.json: label 'dev (used for decisions)', thresholds_proposed present, test_access_count 0"
        status: pass
    human_judgment: false
  - id: D3
    description: "Four committed upstream fixes each with a regression test and version bump, plus two experiments-side fixes of stale tests and the score-retrieval stale-row filter"
    verification:
      - kind: unit
        ref: "src/ai tests (117 + 46 + 155 passed); experiments tests (58 + 61 + 29 passed)"
        status: pass
    human_judgment: false
  - id: D4
    description: "Every dev defect fixed before the joint freeze"
    verification: []
    human_judgment: true
    rationale: "Two items are open and need a user decision: the VI rule collision false positives (full regeneration cost) and the R1 error row (no retry path)."
  - id: D5
    description: "ADR-63 impact on the 17-01 freeze and the dev judged pool"
    verification: []
    human_judgment: true
    rationale: "A changed rcfg and 18 unjudged R2 pairs need the user's approval at the joint freeze and a decision on extra dev judgments."

duration: "13h 25m campaign wall-clock (2026-10-27 14:30 +07 to 2026-10-28 03:55 +07), across a Codex executor and this continuation"
completed: 2026-10-28
status: halted
---

# Phase 17 Plan 02: Dev generation campaign Summary

**R0-R3 dev generation (EN and VI, 38 rows per condition) ran on the pinned Qwen digest with parity 0/0, Selene relevance and mDeBERTa NLI scored, thresholds proposed (t_vi 0.256, t_en 0.0), and four upstream defects fixed; two decisions stay open (VI rule collision false positives, one R1 error row) and the ADR-63 retrieval fix changes the shipped rcfg.**

`status: halted` is deliberate: Task 3's done criterion ("every dev generation defect is fixed in its owner before the joint freeze") is not met while the two items under "Open items needing a decision" stand. The orchestrator may re-mark this `complete` once the user has decided.

## Handover

A Codex Desktop session executed this plan from 2026-10-27 up to the Task 2 tracer checkpoint and two fix commits (`e181811`, `954f26f`). The user then handed the phase to a Claude session, which completed Task 3 triage on the corrected rerun and wrote this summary. The Codex session is idle and was not signalled. Driver and status files of the Codex executor are git-ignored under `experiments/runs/_phase17_wave8_checks/wave10_*`. Everything below was re-verified from the run directory, git and the artefacts, not taken from the transcript.

RAGDEV = `experiments/runs/20261026-2058_ragdev_c7880c2e` (dev split only; `test_access_count` 0 in every artefact; no `--split test` command was run; `data/eval_locks/` untouched).

## Task 1: [USER] machine preparation (checkpoint:human-action, blocking-human)

The user replied "ready" at 2026-10-27 14:30 +07, and re-confirmed after closing desktop apps again at 23:20 and after the 00:27 OOM kill. Preflight results (all required checks `ok`):

| Stage | Preflight file | MemAvailable at start | Floor |
|-------|----------------|-----------------------|-------|
| generation | `_phase17_wave8_checks/generation_preflight_wave10.json` | 8.5 GiB | 3.0 GiB |
| judge | `judge_preflight_wave10.json` | 8.6 GiB | 5.0 GiB |
| nli | `nli_preflight_wave10.json` | 8.5 GiB | 2.0 GiB |
| generation (resume after KG fix) | `RAGDEV/preflight.json` | 6.1 GiB at 23:21; 9.8 GiB at the final relaunch | 3.0 GiB |

The acceptance criterion (MemAvailable of at least 5 GiB at start) holds for every start. The LLM digest check passed against its pin (`qwen2.5:7b-instruct-q4_K_M`, server 0.32.4), as did bge-m3, Selene and the NLI evaluator files.

## Task 2: generate, judge, nli, score-generation (tracer; user approved, "no more stops")

History, in order:
1. The first pass stopped on an audit-DB CHECK constraint (input-screening actions `redact` and `mask`). Interrupted outputs and their failed parity report are in `RAGDEV/generation_pre_fix_1` (ignored).
2. `e181811` fixed defects 1 to 3 and generation restarted under the corrected identity. The kernel OOM-killed Ollama mid-pass (14 GiB host); 91 rows were kept, 68 completed requests replayed with 0 mismatches, and the pass resumed one condition at a time with unloads between conditions. That campaign finished, but triage found defect 4 (KG provenance: R2 had no surviving evidence).
3. `954f26f` fixed defect 4. The Codex driver re-ran dev retrieval (R1-R3), archived `generation/`, `judgments/` and `provenance/` to `*_pre_kg_fix` and regenerated R0-R3. R1 then failed at 22:07 after 11 rows on an `/api/embed` timeout (Ollama's embedder load failed after 2m14s with swap full). After the user closed apps the resume finished R1 and R2; the kernel OOM-killed llama-server during R3 (35 of 38; desktop apps had come back); the driver was relaunched from R3 and reached `passes_complete` with every step exiting 0.

Final state (re-verified):

- **Rows.** R0, R1, R2, R3 each have 38 rows: 19 EN and 19 VI (per language 18 Q&A follow-ups and 1 report insight).
- **Parity** (`generation/parity.json`): 113 requests, 93 replayed, 14 skipped (no LLM call), 6 skipped (router terminal), 0 unreplayable, **0 verdict mismatches, 0 decision mismatches**.
- **Outcome mix.** R0: 38 generated. R1: 30 generated (27 clean, 3 unanswerable), 3 repaired, 2 fallback (`validation_failed`), 2 router terminal, 1 error (see Open items). R2: 17 generated, 19 fallback (14 `insufficient_evidence`, 5 `validation_failed`), 2 router terminal. R3: 31 generated, 5 fallback (`validation_failed`), 2 router terminal. Refused: 0 everywhere.
- **Structure and numbers.** `structural_citation_validity` 1.0 for R1 (n 30), R2 (n 13), R3 (n 31); `number_grounding` 1.0 at attempt 0 and final for R1 (n 35), R2 (n 22), R3 (n 36). TTFT check: 93 of 93 rows within the stage.
- **Language adherence.** R0 EN 1.0, VI 0.941; R1 1.0 and 1.0; R2 1.0 and 1.0; R3 EN 1.0, VI 0.929 (the two VI misses are `below_t_vi`; 0 CJK).
- **Selene relevance** (parse failures 0): R0 3.24 (n 36), R1 4.17 (n 30), R2 3.35 (n 13), R3 3.85 (n 31).
- **NLI** (`nli_mdeberta_v3_xnli`, eval env, `/api/ps` empty): 143 outputs, 1715 pairs, 223 truncated at 512 tokens (13 %, a property of the evaluator, disclosed in `metrics.json`).
- **Thresholds proposed for the joint freeze:** `t_vi` 0.256, `t_en` 0.0 (n_vi 49, n_en 61, 0 CJK excluded), basis every scored dev output of every condition.
- `metrics.json`: label `dev (used for decisions)`, 222 records, `test_access_count` 0. Provenance audit (`audit`): 200 citations, 0 errors, scope main.
- Task 2 `<verify>` re-run on this final state: rc 0.

## Task 3: triage and upstream fixes (D-39)

### Defects fixed (owner module, regression test, version bump)

| # | Defect | Fix commit | Regression test | Version bump |
|---|--------|------------|-----------------|--------------|
| 1 | Audit CHECK rejected valid input-screening actions `redact` and `mask` | `e181811` | `test_v1_migration_preserves_verdicts_and_accepts_evidence_actions` (`src/ai/tests/test_generation_audit.py`) | `AUDIT_SCHEMA_VERSION` audit/1 to audit/2, `AUDIT_USER_VERSION` 2, `_migrate_v1` under BEGIN IMMEDIATE keeping append-only rows |
| 2 | No-evidence follow-up built its grounded input without the sanitized question and route category | `e181811` | `test_insufficient_evidence_zero_call_fallback` extended to a follow-up (`src/ai/tests/test_generation_pipeline.py`) | `GENERATION_PIPELINE_VERSION` gen-1.0.0 to gen-1.0.1 |
| 3 | Replay verdict mismatches: generation and replay built `SafetyEngine` with different glossary inputs | `e181811` | `test_default_engine_glossary_verdict_replays` (same file) | same gen-1.0.1; pins updated in `test_generation_identity_versions.py`, `test_eval_parity.py`, `test_eval_rag_generation_cli.py` |
| 4 | KG provenance: opened indexes carry a compiled KG, the provenance edge lookup expected a graph wrapper, so every KG signal failed `kg_evidence_invalid` and R2 had no evidence | `954f26f` | `test_compiled_index_kg_evidence_survives_provenance` (`src/ai/tests/test_retrieval_retriever.py`); `test_previous_retriever_version_remains_readable` | `RETRIEVER_VERSION` graphrag-rrf-1.0.0 to 1.0.1; EvidencePack accepts both; golden packs and `version_pins.json` updated; ADR-63 |

### Defects and stale tests found by this continuation (fixed)

**5. [Rule 1 - Bug] `score-retrieval` counted superseded retrieval rows.** `retrieve` appends rows under a new rcfg when the retriever version changes, so the dev `results.jsonl` of each system now holds two generations (old `graphrag-rrf-1.0.0` rows next to the new ones) and `_load_rows` scored both. `_load_rows` now reads a system at the fingerprint recorded in the split's retrieval meta; a system the last `retrieve` did not run keeps its rows (the generation scorer already filtered R3 this way). Regression test `test_score_retrieval_reads_only_the_current_fingerprint_rows` (written first, failed on the missing parameter, then passed). Fix commit `3164175`. No version bump: the experiments CLI is outside the generation and retrieval identities.

**6. [Rule 1 - Bug] Eight stale tests of the pre-ADR-63 synthetic world.** After the retriever fix the synthetic world's kg_only (R2) rows rank KG evidence (4 Q&A rows and the 4 report rows; the 4 Q&A rows without a question match stay empty), so three generation CLI tests (`49ca0c6`) and five retrieval CLI tests (`3164175`) that asserted an empty R2 failed. They now assert the new mix and keep covering the empty-ranking contract on the remaining empty rows. Not run by the Codex executor; found by the guard re-run.

### Triage of the corrected rerun (no new generation defect)

- Structural citation validity and number grounding are 1.0 for every system; no required element is missing; parity and provenance audit show 0 errors; no retrieval failure.
- **R2 outcome mix.** 14 of its 19 fallbacks are `insufficient_evidence` with no evidence: the retrieval rows say `no_question_match` for 8 EN and 8 VI Q&A items (symmetric by language), no `kg_evidence_invalid` drop remains. That is the kg_only retriever's property (no KG term in the question), not a bug. The other 5 R2 fallbacks, the 5 R3 fallbacks and the 2 R1 fallbacks are `validation_failed` after the repair budget. Their final-attempt rules are R-CITE-02 (uncited sentence, model behaviour), R-STRUCT-01/02 (one insight section with 1 sentence where 2-5 are required; one VI follow-up truncated at the length cap), and the collision false positives below.
- **R-TX-01 breadth (observation, no action).** R-TX-01 fired on "changes to the diagnosis and treatment" (EN) and a VI "gene changes that can be treated". These are over-broad seed regexes ("GENERATION 8.2 verbatim"), conservative, and not a diacritic collision.

### Open items needing a decision

**A. VI diacritic-collision false positives in `rules_v1` (proved, not fixed).** The folded-view patterns collide with common Vietnamese medical words:

| Rule | Fires on | Because of | Observed |
|------|----------|------------|----------|
| R-DOSE-01 | "dữ liệu" (data), "tài liệu" (document), "liệu pháp" (therapy) | `liều` folds to `lieu`, the same as `liệu` | 4 R2/R3 VI outputs carry it in their final attempt |
| R-TX-01 | "thời điểm sử dụng thuốc" (timing of using medication) | `thôi` and `dừng` fold to `thoi` and `dung` (`thời`, `dùng`, `dụng`) | 1 R2 VI output |
| R-RX-01 | "di căn tiềm tàng" (potential metastasis) | `cần tiêm` folds to `can tiem` (`căn tiềm`) | 1 R3 VI insight |

Verified directly on the shipped engine: `Dữ liệu không đề cập ...` and `Tham khảo tài liệu ...` return R-DOSE-01. Effect in the dev campaign: 4 of 152 R1-R3 outputs (all VI, R2 2, R3 2) carry a collision verdict in their final attempt, and at least 3 of them fell back for that reason alone. The fallback is the safe direction and is counted honestly, but VI answers saying "dữ liệu" (the model's habit for unanswerable questions) fall back in the product too.

Why it is not fixed here: (1) the committed rule contract tests pin the current behaviour (`test_stripped_flags_match_only_where_flagged` requires the `liều` pattern to match the stripped view; `test_vi_positives_of_flagged_rules_fire_in_nfd_and_stripped_form` requires the unaccented "Dung xa tri de theo doi them." to fire R-TX-01), and DECISIONS records that a rule change needs a proved false positive (proved here); (2) any pattern change changes `RULESET_SHA256`, hence gcfg, which is part of the resume key, so every R0-R3 row is regenerated (plus judge, NLI, score and audit), not "only the affected items" as the plan assumed: on this 14 GiB host that is roughly 6 hours of detached compute with OOM risk and a new machine-prep step; (3) it replaces the results the user approved at the tracer checkpoint.

Verified in a scratch copy only (not committed): moving `liều` to the diacritic-only view (keeping `liều lượng` on the stripped view) and splitting `dừng` and `thôi` out of the stripped alternation removes all the observed false positives, and leaves the fp-corpus, pipeline, texts and safety-metrics tests green, but fails exactly the two contract tests above, and the version pins change as expected. A narrower alternative that keeps both contract tests is context guards (no match when preceded by "dữ"/"tài" or followed by "pháp", and for the TX case when preceded by "sử"), which also changes the sha. Recommendation: fix before the joint freeze, because after 17-40 any change costs a disclosed second held-out access; a full regeneration then also clears the R1 error row below. If the user prefers to bank the time, the limitation should be listed among the dev findings disclosed at the joint freeze.

**B. R1 error row.** `metrics.json` `exclusions.failed_outputs` is `{"R1": {"llm_timeout": 1}}`: one R1 VI item left as an `error` row by the 22:07 embed timeout (environment, not a product defect). `generate` has no retry path: its contract (module docstring) says "a recorded failure is a result: it counts in the summary, is never dropped and is skipped on a rerun", and the resume key `(item_id, condition, lang, gcfg)` skips a recorded row. `outputs.jsonl` was not hand-edited. Options: (1) accept the exclusion, 35 scored R1 rows (38 minus 2 router terminal minus 1 error), and disclose it at the freeze; (2) add an explicit retry flag to `generate` (a deliberate change of the documented contract) and re-run that one item, then judge, NLI, score-generation and audit, no gcfg change; (3) a full regeneration after decision A resolves it for free. Recommendation: (3) if A is approved, otherwise (1).

## Downstream for 17-40 (joint freeze)

Computed offline from artefacts only (scratch script, read-only): no `pool`, `annotate`, `tune`, `freeze` or `score-retrieval` was run and no qrels, label or frozen file was touched (`git diff` of `experiments/configs/eval_protocol_rag.frozen.json` and `knowledge/eval` is empty).

**rcfg.** Of the frozen `rcfg_payload` fields, only `retriever_version` changed (`graphrag-rrf-1.0.0` to `graphrag-rrf-1.0.1`): recomputing the fingerprint from the frozen payload with that one field replaced reproduces the rerun's fingerprints exactly (R1 `rcfg_2b1ccacf53d194fa`, R2 `rcfg_0fb2d88f9056ac5d`, R3 `rcfg_0efc0e79c8e05666`), and the unchanged payload reproduces the frozen `rcfg_6f176df9f786c65a`. Embedder, digest, index id, vectors id, KG version, corpus version, `qf_version`, retriever config and tuned parameters are identical. **The shipped (R3 hybrid) rcfg therefore differs from the frozen one**: `rcfg_6f176df9f786c65a` becomes `rcfg_0efc0e79c8e05666`. 17-40 must pass `--rcfg-changed-reason` and needs the user's approval (ADR-63 states the same).

**judged@10 on the 17-01 pool** (281 judged (group, chunk) pairs; labels and qrels agree), top-10 after provenance of the dev Q&A rows (36 per system):

| System | 17-01 judged@10 | New judged@10 (group mean / pooled) | Unjudged (group, chunk) pairs, new | Ranked top-10 vs 17-01 |
|--------|-----------------|-------------------------------------|------------------------------------|------------------------|
| R1 | 1.0 | 1.0 / 1.0 | 0 | identical for 36 of 36 |
| R2 | null (all rankings empty) | 0.697 / 0.700 (60 of 200 slots unjudged) | **18** | 20 of 36 rows now non-empty; 5 of 6 groups |
| R3 | 1.0 | 1.0 / 1.0 | 0 | identical chunk ids and scores for 38 of 38 rows |

The 18 R2 pairs lie in 5 of the 6 dev groups (6, 5, 3, 2 and 2 pairs) and none was in the 17-01 pool (R2 was empty then). The union over R1-R3 is 18 pairs, all R2. R3's `selected` (what the LLM sees) changed in 14 of 36 Q&A rows and R2's in 20 of 36, so the 17-01 dev `nugget_coverage` for R3 and R2 is stale, while R3's ranked metrics (nDCG, Recall, MRR, judged) are unchanged.

**17-01 tuning inputs.** Yes, they included KG signals: all nine grid arms and the challenger are `mode: hybrid` (w_kg 0.5, 0.7, 1.0), and the KG list appears in their top-10 (40 to 75 entries per arm; 59 in the default arm). Every arm also recorded `kg_evidence_invalid` drops on all 36 dev Q&A rows, so the provenance bug was active in all of them. After the fix the default arm's R3 top-10 (chunk ids, scores, list ids) is identical for all rows, so the metric inputs of the adopted default are unaffected; the other eight arms and the challenger were not re-run (that needs embedding calls and writes), so their unchanged ranking is likely, not verified. `keep_default` rests on nDCG@10 gains of the default arm against a 0.03 threshold (challenger gain 0.0098), which this leaves intact.

**Extra dev relevance judgments before 17-40?** Recommend yes for the 18 R2 pairs (6.4 percent of the 281-pair pool), but not as a precondition of 17-40's own checks. D-14 pools the top-10 of every system, so the dev pool is incomplete for R2 under the corrected retriever, and R2's dev retrieval numbers are biased low (60 of 200 ranked slots count as grade 0) until judged. R1 and R3, the systems that carry the dev decisions, need nothing. Doing it needs a new blind annotation session by the student through the normal `pool` and `annotate` path (a qrels revision, which is the user's and the orchestrator's call), followed by `score-retrieval --split dev`, which is safe after fix 5 (before it, it would have mixed the old and new rows). The held-out pools are separate and are judged after the freeze.

## Task commits

1. **Task 1** (human-action): no commit.
2. **Task 2** (tracer): no code commit; outputs are git-ignored under RAGDEV.
3. **Task 3**: `e181811` (fix, defects 1 to 3), `954f26f` (fix, defect 4, ADR-63), `49ca0c6` (test, three generation CLI tests), `3164175` (fix, score-retrieval stale rows plus five retrieval CLI tests).

**Plan metadata:** this summary (docs commit, SUMMARY only; STATE, ROADMAP and REQUIREMENTS are orchestrator-owned).

## Deviations from Plan

The plan assumed an affected-items re-run per defect. Because gcfg is part of the resume key, any change to the generation, safety or retrieval identity needs a new campaign: defects 1 to 4 each led to a full rerun (done), and the open item A would too. This is the main deviation and the reason item A is escalated.

**Total deviations:** 6 (4 Rule 1 upstream fixes by the Codex executor, 1 Rule 1 fix of score-retrieval, 1 Rule 1 fix of eight stale tests). **Impact:** all necessary for correctness of the dev evidence; no scope creep into Phase 16, frozen files, qrels or labels.

### Not product defects (environment, no code change)

- The eval env's Python link was broken and was relinked to a cached Python 3.12 (the same applies to the backend venv, `3.12.14`); no package was installed.
- The kernel OOM kills (Ollama server, then llama-server during R3) and the R1 embed timeout were host memory pressure from desktop apps on a 14 GiB machine; the runs were resumed one condition at a time with unloads.
- One Codex `audit` attempt failed with `index_registry_errors` because the sandbox could not reach Ollama; the unsandboxed retry passed.

## Issues Encountered

- Two open decisions (A and B above) and the changed rcfg for 17-40.
- A pytest invocation with a relative interpreter path fails `test_nli_runtime_missing_exit_4_cli` (it compares `sys.executable` with the resolved path); with the absolute `$PY` it passes. Not a product issue.
- Full suites were not run (the orchestrator's post-wave gate does). Experiments test files not run by me that use the synthetic R2 world may hold more pre-ADR-63 assumptions.
- The broken-windows ledger (`.planning/WINDOWS.md`) was not appended: the commit set for this plan is the SUMMARY only. Items A and B are the entries to add.

## Verification

- Task 2 `<verify>`: rc 0 on the final RAGDEV state. Task 3 `<verify>` (`test_generation_pipeline.py`, `test_generation_grounded_input.py`, `test_confidence_format.py`): 117 passed.
- Cross-phase guards (`test_eval_import_guard`, `test_knowledge_import_boundaries`, `test_knowledge_import_guard`, `test_retrieval_import_guard`, `test_generation_import_guard`): 46 passed. Fix tests (`test_generation_audit`, `test_generation_pipeline`, `test_generation_identity_versions`, `test_eval_parity`, `test_retrieval_retriever`, `test_retrieval_golden_packs`, `test_retrieval_provenance`): 155 passed.
- Experiments: `test_eval_rag_generation_cli` + `test_eval_store_guard` + `test_assistant_isolation`: 58 passed; `test_eval_rag_retrieval_cli`: 61 passed; `test_eval_rag_protocol_file`, `test_eval_rag_report_cli`, `test_eval_rag_safety_cli`: 29 passed. `ruff check` clean on the changed files.

## User Setup Required

None. If decision A (full regeneration) is approved, the machine-prep step of Task 1 repeats (heavy apps closed, MemAvailable of at least 5 GiB, AC power).

## Next Phase Readiness

Blocked on the user's decisions A and B and on the rcfg-changed reason for 17-40. The proposed thresholds, the audit, the judge and NLI outputs and the parity evidence are ready; the retrieval and generation identities are stable until any further fix.

## Self-Check: PASSED

Commits `e181811`, `954f26f`, `49ca0c6` and `3164175` exist; `generation/metrics.json`, `generation/parity.json` and `provenance/audit.json` exist under RAGDEV; the changed source and test files exist; STATE.md, ROADMAP.md, REQUIREMENTS.md, the frozen protocol and `knowledge/eval` are unchanged; every artefact reports `test_access_count` 0.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-28*
