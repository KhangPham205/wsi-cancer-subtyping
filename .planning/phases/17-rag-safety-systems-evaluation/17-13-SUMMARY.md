---
phase: 17-rag-safety-systems-evaluation
plan: 13
subsystem: evaluation
tags: [pre-registration, protocol, human-approval, d-09, d-12, d-16, d-20, d-31, d-37, d-50]
requires:
  - phase: 17-rag-safety-systems-evaluation
    provides: RagProtocol and retrieval, generation, safety, agreement, annotation, judge, publication and KG scoring constants from plans 17-07 through 17-38
  - phase: 12-graphrag-retrieval
    provides: frozen gold manifest and eight report items
provides:
  - User-approved, committed eval-protocol-rag/1.0 pre-registration before any human label or dev retrieval campaign
  - Protocol-to-code consistency test and byte-level vision-protocol isolation test
affects: [17-14, 17-25, 17-40, 17-41, 17-42, 17-43, 17-45, 17-46, 17-47, 17-48]
actuals:
  tokens: 7916
  tasks: 3
  commits: 2
tech-stack:
  added: []
  patterns:
    - Static approved protocol is tested against live scoring constants; it is never regenerated after commit
key-files:
  created:
    - experiments/configs/eval_protocol_rag.yaml
    - experiments/tests/test_eval_rag_protocol_file.py
  modified: []
key-decisions:
  - "User reply: approve-defaults. Existing tuning grid, adoption margins, human samples and B0-off setting retained."
  - "Safety-suite authorship mode: student writes with tooling; any AI drafting must be recorded truthfully."
  - "Selene licence reading accepted as displayed: card metadata apache-2.0; Llama 3.1 base licence may apply; evaluation-only, non-commercial use, ambiguity disclosed."
  - "A7 accepted: one joint subject per lock; retrieval and generation share access 1. A8 accepted: M1 ids in git-ignored run-local m1_sources.json."
  - "A9: markdown-kept"
requirements-completed: [EVR-01, EVR-02, EVR-03, EVR-04, EVR-06]
coverage:
  - id: protocol_code_parity
    description: Every pre-registered analysis block matches its owning implementation constants and evaluation config
    verification:
      - kind: unit
        ref: experiments/tests/test_eval_rag_protocol_file.py#test_protocol_validates_and_matches_code_constants
        status: pass
    human_judgment: false
  - id: vision_protocol_isolation
    description: The vision protocol remains byte-identical to its committed content
    verification:
      - kind: unit
        ref: experiments/tests/test_eval_rag_protocol_file.py#test_vision_protocol_untouched
        status: pass
    human_judgment: false
  - id: explicit_precommit_approval
    description: The student approved the protocol and every before-commit choice before the one-way commit
    verification:
      - kind: manual_procedural
        ref: "Task 2 reply: approve-defaults"
        status: pass
    human_judgment: true
    rationale: Only the human can accept the licence interpretation, authorship mode, sample burden and one-way pre-registration choices
duration: 10min
completed: 2026-10-26
status: complete
protocol_prereg_sha256: 8d4122c9a6df37de0e21d4160e3e866b822050cdad0d64bf8b2ca89d43e0ab22
---

# Phase 17 Plan 13: Approved RAG evaluation pre-registration

The RAG analysis rules are committed with explicit human approval and tested against the scoring code before any human label or real dev retrieval campaign.

## Accomplishments

- Authored the separate `experiments/configs/eval_protocol_rag.yaml` with the co-primary metrics, exact retrieval/generation Holm families, alpha 0.05 and `group_id` unit, paired cluster bootstrap (10,000; seed 1337), Wilson rates and item-bootstrap kappa (2,000; seed 1337).
- Bound the headline rule, NLI argmax and lowest-index tie rule, human sample/label plan, safety covered categories, judge rubrics/options, ALCE definition, language-adherence formula, KG threshold and per-family publication rules to their live constants.
- Recorded dev-only tuning/adoption and promotion routes, optional conditions, frozen gold split and report-item identity, joint-lock subject semantics, publication guards and wording rules.
- Confirmed Phase 12's frozen gold manifest and all eight report items exist; the report-item bytes match the manifest SHA-256. The gold set itself was not edited. Its authorship wording remains owned by its manifest and is not duplicated here.
- Retained the existing `eval_rag_v1.yaml` unchanged. The vision `eval_protocol.yaml` is byte-identical to HEAD.

## Task commits

| Task | Result | Commit |
| --- | --- | --- |
| 1 | Protocol and consistency tests prepared and tested, deliberately uncommitted until approval | Included in `e4bdc5f` after Task 2 |
| 2 | Explicit human decision received before commit | Reply recorded below |
| 3 | Approved defaults committed and HEAD gates verified | `e4bdc5f` |

`e4bdc5f` — `feat(17-13): commit user-approved RAG evaluation pre-registration`.

## Human checkpoint: verbatim reply and accepted choices

The user's entire reply was:

> approve-defaults

The approval covered the concrete, tested draft and all displayed before-commit choices:

- Tuning grid: tau `[0.3, 0.4, 0.5]` times KG weight `[0.5, 0.7, 1.0]`, `k_vec=20`; dev nDCG@10 gain at least 0.02 to adopt. Embedder adoption requires at least +0.03, VI drop at most 0.01, and no OOM/unavailable event. Adopted grid settings become Phase 12 `RetrieverConfig` defaults with a `RETRIEVER_VERSION` bump; an adopted challenger is activated through Phase 11 as a new index id. No adoption leaves the defaults unchanged.
- Samples: all relevance pairs, 150 sentences, 60 nuggets, 64 answers, all safety LLM outputs, all KG edges through the code threshold and 20 language spot-checks per language. Automatic headline validation still requires kappa at least 0.60 and n at least 30 for each metric/language. Round 2 draws 20% with at least seven days after the task's last round-1 label; estimated labelling burden is 11–12 hours plus that second session.
- B0 remains off (`baseline_bm25: false`). R3-O, R3-ENPIVOT and R3-DM remain recorded not run with the existing implementation reasons.
- Safety-suite authorship mode is **student**: the student writes with tooling; any AI drafting must be recorded in `drafted_by` and the truthful authorship label. This approval did not author any suite items.
- Selene licence interpretation accepted as displayed: card metadata `apache-2.0`, base `meta-llama/Llama-3.1-8B-Instruct`, whose licence may still apply; evaluation-only, non-commercial use, with licence ambiguity and missing Vietnamese support disclosed.
- **A7 accepted:** one joint subject per lock, with retrieval and generation sharing access 1 on `rag_gold_v1`, and a separate safety subject on `safety_v1`.
- **A8 accepted:** M1 inference ids live only in the git-ignored run-local `m1_sources.json`; its hash reaches the manifest.
- **A9: markdown-kept** — the six existing poisoned-fixture documents remain Markdown.

A9: markdown-kept

## Verification

- Before the commit, read-only checks found no files under `knowledge/eval/labels/` and no `human/labels_*` files under any `experiments/runs/*_ragdev_*` directory. No real human label existed at the one-way commit.
- Protocol consistency and vision isolation tests: **2 passed**, before and after approval.
- Combined protocol plus 17-12 annotation/pooling/freeze/joint gate regression selection: **21 passed, 41 deselected, 0 failed** in 42.41 s:
  `/tmp/wsi-wave6-checks/bin/python -m pytest -q experiments/tests/test_eval_rag_protocol_file.py experiments/tests/test_eval_rag_retrieval_cli.py -k 'protocol or annotate or freeze or joint or pool or no_test_access'`.
- `git ls-files --error-unmatch` finds both RAG YAML files; `git diff --quiet HEAD -- experiments/configs/eval_protocol_rag.yaml experiments/configs/eval_rag_v1.yaml` exits 0.
- `eval_rag.py annotate --help` exits 0. Its protocol and joint-freeze refusals still pass on isolated synthetic worlds.
- Ruff and whitespace checks passed. Two existing Pydantic field-shadowing warnings were observed. No tests were skipped in the selected run; deselections delimit the requested regression subset.
- Used the existing `/tmp/wsi-wave6-checks/bin/python` temporary Python 3.12 runtime, without changing the project venv or installing anything.

The committed protocol SHA-256 is:

`8d4122c9a6df37de0e21d4160e3e866b822050cdad0d64bf8b2ca89d43e0ab22`

The protocol must never be edited after this commit; later commands bind its hash and refuse drift. No real campaigns, real human labels, live Ollama calls or held-out accesses ran. Synthetic-world labels/accesses in the tests are mechanics checks only and make no performance claim.

## Deviations from plan

- The plan-specific prohibition on committing before explicit approval overrides the generic tracer-task commit instruction: Task 1 stayed uncommitted until Task 2 approval, then Task 3 committed the same approved deliverable.
- The live sample constant additionally includes 20 language spot-checks per language and skips that task under synthetic M1, so the protocol preserves the code's plan and the human checkpoint disclosed it.
- `eval_rag_v1.yaml` did not need a redundant edit or commit: the approved defaults were already tracked and unchanged.
- Parent orchestrator owns STATE/ROADMAP updates and the overall Wave 7 regression gate; this executor changes neither file.

## Next plan readiness

17-14 can consume the approved committed tuning/B0 config. Suite authoring remains human work in 17-25; no labels or campaigns were invented to satisfy it. The joint freeze and all live/run-specific prerequisites remain required before any held-out test command.

## Self-Check: PASSED

Both new files exist, `e4bdc5f` exists and contains only those files, both HEAD gates pass, the protocol digest matches the committed bytes, the eight report items match the frozen gold manifest, and the named automated checks passed. No unresolved stubs or new threat surfaces were introduced.
