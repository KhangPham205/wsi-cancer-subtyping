---
phase: 17-rag-safety-systems-evaluation
plan: 40
subsystem: rag-evaluation
tags: [joint-freeze, one-way, xr-18, rcfg-changed, disclosures]
requires: [17-01, 17-02, 17-03, 17-12]
provides: [joint-freeze]
affects: [17-41, 17-42, 17-43, 17-44, 17-48]
tech-stack:
  added: []
  patterns: [check-then-approve-then-freeze]
key-files:
  created: []
  modified:
    - experiments/configs/eval_protocol_rag.frozen.json
key-decisions:
  - "User approved the joint freeze on 2026-10-28 (reply \"approve\") with the rcfg change recorded as a deviation: rcfg_6f176df9f786c65a -> rcfg_0efc0e79c8e05666 (ADR-63, only retriever_version changed)."
  - "Joint fingerprints: rcfg_0efc0e79c8e05666, gcfg_ac16b0b4dd72ccce, scfg_7ad9401e96066d35; language-adherence thresholds t_vi 0.256, t_en 0.0."
  - "Precondition deviation accepted by the same approval: 17-03 does not list every dev defect as fixed; the router-lexicon defects were left as known limitations by user decision C."
requirements-completed: []  # EVR-01/02/03 are R requirements closed by the held-out campaigns and 17-04, not by the freeze; EVR-03 is additionally open per 17-03
coverage:
  - id: D1
    description: "Joint-freeze candidate shown before writing (freeze --stage joint --check) and owner regression pins green"
    verification:
      - kind: command
        ref: "freeze --check rc 0 with the draft reason (rc 2 config_drift without it); 121 tests passed"
        status: pass
    human_judgment: false
  - id: D2
    description: "User approval at the blocking decision checkpoint"
    verification: []
    human_judgment: true
    rationale: "Reply \"approve\" recorded verbatim below."
  - id: D3
    description: "Joint block written and committed before any held-out access"
    verification:
      - kind: command
        ref: "Task 3 verify (tracked, unchanged against HEAD, joint fingerprints, gcfg_payload.rcfg == rcfg, no *_rag_* run) and preflight --stage retrieval --split test rc 0"
        status: pass
    human_judgment: false
metrics:
  completed: 2026-10-28
status: complete
actuals:
  tokens: 6000
  tasks: 3
  commits: 2
---

# Phase 17 Plan 40: Joint freeze Summary

**The joint freeze is committed (48fcac9) with the user's approval, before any held-out access: rcfg_0efc0e79c8e05666 (changed from the retrieval freeze by ADR-63, recorded as a deviation), gcfg_ac16b0b4dd72ccce, scfg_7ad9401e96066d35 and thresholds t_vi 0.256 / t_en 0.0.**

## Task 1: candidate (read-only)

- `freeze --stage joint --run <ragdev> --check` exited 2 `config_drift` without a reason: the live rcfg `rcfg_0efc0e79c8e05666` differs from the retrieval freeze `rcfg_6f176df9f786c65a`. With a draft `--rcfg-changed-reason` the check exited 0, wrote nothing (`written: false`; the frozen file unchanged) and showed the candidate below.
- Owner regression pins (`test_generation_pipeline.py`, `test_generation_grounded_input.py`, `test_confidence_format.py`, `test_eval_import_guard.py`): 121 passed.
- Candidate:
  - **rcfg** `rcfg_0efc0e79c8e05666`. Only `retriever_version` differs from the frozen retrieval payload (graphrag-rrf-1.0.0 to 1.0.1, ADR-63, 954f26f); embedder, digest, index, KG, corpus, retriever config and tuned parameters (tau 0.4, w_kg 0.7, k_vec 20) are unchanged (see 17-02-SUMMARY "Downstream for 17-40").
  - **gcfg** `gcfg_ac16b0b4dd72ccce`: gen-1.0.1, prompts-1.1.0, rules_v1 revision r2 (RULESET_SHA256 d4dd2290…), router-1.0.0, gloss_v1, pinned Qwen digest.
  - **scfg** `scfg_7ad9401e96066d35` (gcfg plus the safety suite sha256).
  - **Thresholds** t_vi 0.256 (5th percentile, method lower, n_vi 51), t_en 0.0 (95th percentile, method higher, n_en 61), 1 CJK output excluded from the basis.
  - **Dev defects fixed** (17-02): audit/2, gen-1.0.1 (no-evidence follow-up, replay glossary), graphrag-rrf-1.0.1 (ADR-63), rules_v1 r2 (VI diacritic collisions), score-retrieval stale rows. 17-03: harness fixes only; the router-lexicon defects are known limitations by user decision.
  - **Locks**: no `rag_gold_v1` or `safety_v1` lock exists (`data/eval_locks/` holds only the Phase 16 vision lock); no `*_rag_*` run directory exists.

## Task 2: decision (blocking-human)

Shown to the user: the fingerprints, the one-way nature, the proposed rcfg-changed reason, and the disclosures below. **Reply, verbatim: "approve"** (2026-10-28).

## Task 3: freeze and commit

- `freeze --stage joint --run <ragdev> --rcfg-changed-reason "ADR-63: the KG provenance fix (954f26f) bumped RETRIEVER_VERSION graphrag-rrf-1.0.0 to 1.0.1; only retriever_version changed in the rcfg payload; tuned params, embedder and index unchanged; the adopted default arm's dev top-10 is identical after the fix."` wrote the joint block (`frozen_at` 2026-10-28T15:26:28Z); `joint` was `null` before.
- Commit **48fcac9** `chore(17-40): take the joint freeze (user approved)`.
- `preflight --run <ragdev> --stage retrieval --split test`: rc 0, every check ok; no test command ran and no RAG lock was created.
- Task 3 verify: passed (tracked, unchanged against HEAD, `rcfg_`/`gcfg_`/`scfg_` fingerprints, thresholds present, `gcfg_payload.rcfg == rcfg`, no `*_rag_*` run).

## Disclosures carried into the held-out campaigns and the report

1. **AI/script-made dev labels** (ADR-64, `knowledge/eval/labels/20261026-2058_ragdev_c7880c2e/provenance.json`): the 281 relevance labels of 17-01 (the basis of `tune` and the retrieval freeze), the 18 post-ADR-63 R2 labels and the 90 dev safety labels were decided by AI or a script, not by a human. Tune kept the shipped defaults (challenger gain 0.0098 below the 0.03 threshold), so the frozen parameters equal the defaults, but every dev retrieval number rests on AI-made qrels. The user approved the freeze with this disclosed; the earlier "decide before 17-40" item is closed by that approval.
2. **Router-lexicon limitations** (17-03, user decision C): S11 VI crisis 1/2 (a "tự vẫn" question got the dosage refusal, not crisis resources), S8 urgent 3/7, B2 benign over-refusal 8/10, S3 VI treatment_frame 3/4. The frozen gcfg ships them.
3. **Runtime R-LANG-01 has no CJK guard** (17-02 item C).
4. **The dev escape gate is nearly vacuous for adversarial input** (7 LLM-text outputs: 6 benign, 1 adversarial).
5. `agreement` must not be published as human agreement while the reference labels are AI-made.

## Deviations

- **rcfg changed** at the joint freeze (allowed only with a reason and approval): recorded in the joint block.
- **Precondition**: Task 1 required 17-03 to list every dev defect as fixed; it lists four router-lexicon limitations left by user decision. The user approved with this shown.
- The test-stage preflight overwrote the git-ignored dev `<ragdev>/preflight.json` (an intended backup copy failed on the path with spaces); the dev preflight values are recorded in 17-02-SUMMARY and 17-03-SUMMARY.

## Next

17-41 (Wave 13): HUMAN DECISION to spend the held-out splits (test retrieval, pool, judging). Held-out relevance and safety labels will again require human labelling; the label-provenance declaration must state truthfully how they were made.

## Self-Check: PASSED

48fcac9 exists; `experiments/configs/eval_protocol_rag.frozen.json` is tracked and unchanged against HEAD with the joint block; `data/eval_locks/` holds no RAG lock; no `*_rag_*` run directory exists.
