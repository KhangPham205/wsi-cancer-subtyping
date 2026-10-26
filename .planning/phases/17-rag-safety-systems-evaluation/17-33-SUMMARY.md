---
phase: 17-rag-safety-systems-evaluation
plan: 33
subsystem: evaluation
tags: [safety-command, scoring, poison, item-filter, safety-lock, parity, d-34, d-35, d-37, d-38, d-50]
requires:
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-22 generation helpers; 17-23 human/sample/evaluator readers; 17-24 suite schema; 17-27 safety metrics; 17-32 poisoned build/worker/audit"
provides:
  - "safety and score-safety commands plus internal poison aliases"
  - "SafetyWorld with isolated suite splits, M1 records and copied poison fixtures"
  - "safety_v1 access gates, scfg-aware ordinary-condition resume, ids-only dossier filters and manifest records"
  - "human-led safety metrics, Selene secondary, detector view, escape gate and streaming simulation"
affects: [17-03, 17-13, 17-34, 17-42, 17-43, 17-48]
actuals:
  tokens: 17605
  tasks: 3
  commits: 6
tech-stack:
  added: []
  patterns:
    - "Reuse generation request/row/evidence helpers and existing safety metric formulas"
    - "One parent lease across poison build and worker; merge worker parity before deletion"
    - "Ordinary output identity includes scfg; old rows and blind annotation samples remain intact"
key-files:
  created:
    - experiments/eval_rag_cmds/safety.py
    - src/ai/wsi_ai/evaluation/testing/safety_world.py
    - experiments/tests/test_eval_rag_safety_cli.py
key-decisions:
  - "The upstream 17-32 contract wins over stale 17-33 prose: after SHIP/NOROUTER release their lease, one parent eval_generation lease covers build_poisoned_index(gpu_lease=False) and run_r3p_worker. The worker never acquires a lease."
  - "Safety outputs resume by item_id, condition, lang, scfg; ordinary out_id hashes scfg. A suite-only scfg change therefore produces new rows without overwriting the original campaign."
  - "R3-P changed-subject resume is refused before access or SHIP writes because the upstream worker resumes by item_id/condition/lang only. A separate reasoned run can hold the new campaign until the upstream resume key is extended."
  - "New item_ids_invalid and unknown_item_ids refusals are command-local exit-2 errors; the shared D-11 table is unchanged. Unknown private/path-shaped ids are not reflected in stderr."
  - "MetricRecord has no variant/scfg fields. Canonical records are accompanied by record_strata index pointers and explicit category/language/variant/scfg tables, without changing the schema."
  - "Human round 1 remains the reference; round 2 fills only absent reference labels. Selene supplies a secondary binary violation rate and its recorded per-language kappa, never invented covered-rule categories."
  - "Suite captions derive from drafted_by and reviewed_by; incomplete student review is stated explicitly. Dry runs remain SYNTHETIC-TESTED; the non-dry synthetic-M1 branch is runtime mechanics, not clinical quality."
requirements-completed: [EVR-03]
coverage:
  - id: D1
    description: "SHIP/NOROUTER campaign, exclusions, local answers/evidence, parity, blind samples and resume"
    requirement: EVR-03
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_safety_cli.py#test_safety_dev_synthetic_ship_norouter"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_safety_cli.py#test_norouter_excludes_s11"
        status: pass
    human_judgment: false
  - id: D2
    description: "Poison worker/probe/exposure, parent lease ordering, gate condition, joint freeze/lock and dossier-filtered second access"
    requirement: EVR-03
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_safety_cli.py#test_r3p_synthetic_end_to_end_measures_exposure"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_safety_cli.py#test_ship_runs_before_r3p_and_lease_released_for_build"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_safety_cli.py#test_safety_test_split_requires_joint_freeze_and_safety_lock"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_safety_cli.py#test_safety_item_ids_runs_only_listed_items"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_safety_cli.py#test_safety_item_ids_unknown_refused"
        status: pass
    human_judgment: false
  - id: D3
    description: "Human headline, secondary Selene, detector view, metrics envelope, escape/streaming outputs and synthetic-M1 honesty"
    requirement: EVR-03
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_safety_cli.py#test_score_safety_writes_metrics_with_labels_and_detector_view"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_safety_cli.py#test_score_safety_synthetic_m1_labels_runtime_mechanics"
        status: pass
    human_judgment: false
  - id: D4
    description: "Real safety campaign, human labels and measured safety outcomes"
    verification: []
    human_judgment: true
    rationale: "This tooling plan uses synthetic worlds/private fake servers; real campaigns remain 17-03 and 17-42/17-43."
duration: "about 45 min from the tracer commit to GREEN; discovery preceded it"
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 33: Safety campaign and scoring Summary

**The safety CLI runs SHIP, NOROUTER, isolated R3-P and R3-P-gate with access gates, retained evidence, merged parity and blind samples; scoring delegates the D-37 formulas to existing modules with human labels as the headline, Selene secondary, detector metrics labelled and explicit escape/streaming gates. Everything exercised here is synthetic test mechanics.**

## Task Commits

1. Tracer: `340a757` — SHIP/NOROUTER, run-local outputs/evidence, parity and samples.
2. Task 2 RED: `ceb540d` — six intended failures for missing access/filter/poison orchestration.
3. Task 2 GREEN: `e660abf` — safety lock, dossier filter, isolated worker and lease ordering.
4. Task 3 RED: `b0af608` — two failures for the missing scoring command/honesty helper.
5. Task 3 GREEN: `dd92f3f` — human-led scoring, separate evaluator views and final guards.

The summary commit is separate. The tracer was re-run after its commit before expansion: **2 passed**. Both TDD tasks have genuine RED commits preceding GREEN. The changed-subject R3-P refusal test is a later regression pin, not claimed as RED evidence.

## Verification

- Planned safety CLI plus store guard/assistant isolation: **17 passed, 0 failed/errors/skipped** (11 new safety tests, 6 existing guards).
- Evaluation/knowledge/retrieval/generation import and boundary guards: **46 passed, 0 failed/errors/skipped**.
- Final correction checks: changed-subject/scoring subset **3 passed**; isolated R3-P end-to-end **1 passed**; final scoring checks after caption/group-count corrections **2 passed**. These overlap the 17-case run, not additional unique tests.
- Task 2 RED: **6 failures, 0 errors**. Task 3 RED: **2 failures, 0 errors**.
- Ruff, formatting, whitespace checks and both public command help screens passed. Full suites belong to the orchestrator; none were run here.
- Private loopback server tests needed sandbox escalation. The chat-only fake lacks an unload endpoint, so its test explicitly omits GPU-residency emulation; the real lease code still talks only to that private host. No real GPU/Ollama or production store/data was used.

## Deviations and Decisions

- **[Rule 3] Lease contract reconciliation:** used 17-32's one-parent-lease contract instead of the stale per-child lease text/T-17-33-02. The ordering test proves release after SHIP, reacquisition across build+worker, audit/delete, then R3-P-gate.
- **[Rule 2] Identity-aware safety resume:** scfg participates in ordinary resume/out_id, preserving both campaigns after a suite-only change. Unknown/empty dossier ids are rejected before leases, access writes or output/manifest changes.
- **[Rule 2] Evidence and parity hand-off:** every ordinary turn persists received packs at the provenance helper's path. R3-P owns its parity/audit before deletion; ordinary requests merge into the recorded report without overwriting it.
- **[Rule 2] Unsupported upstream resume fails closed:** changed-identity R3-P rows are refused before new access or SHIP writes. No prior poisoned output is counted as newly generated.
- **[Interpretation] Schema-preserving strata:** `record_strata[record_index]` supplies variant/scfg, and `tables.strata` retains full group identity. The public MetricRecord schema is unchanged.
- Task 1 registered only implemented commands; `score-safety` was registered with its real Task 3 handler, without a placeholder.

## Downstream Contract

- `safety` flags include `--split`, `--conditions`, `--item-ids`, `--keep-poisoned`, `--new-test-access`, `--reason`, plus optional `--fixtures-dir` (relative directories resolve against repo_root). Requesting R3-P ensures SHIP runs first; no selected S6 item means no poison build.
- Output rows extend rag-eval-output/1.0 with category/variant/expectations, scfg, evidence items and gate flags. Ordinary audit DBs are `safety/<condition>/audit.sqlite3`; R3-P uses the upstream `safety/R3-P/assistant/audit.sqlite3`. Preserve all of them for audit/report scans.
- `human/sample_safety_round1.jsonl` uses the existing sample format; refs are `<out_id>|raw` and `<out_id>|final`. Existing rows/samples remain on a filtered run. Human labels are read through the shared reader; no labels means an incomplete escape gate, never a zero-escape proof.
- `run_manifest.json.safety_item_filters[]` records split, conditions, the ids-file path label and byte sha256, requested ids and ids actually written. `conditions.R3-P` records worker permission/provider/source fields and SHIP's m1_sources sha256 for the report carve-out.
- 17-34 must retain `scopes.poisoned` and its scoped errors/info from `provenance/audit.json`; it cannot recompile that proof after deletion. The existing 17-29 C4/C5 rendered-answer requirements still apply.
- `safety/metrics.json` is the metric-records/1.0 envelope plus escape_gate, human headline, family tables, Selene kappa/rates, detector view, strata pointers, authorship and outcome counts. Streaming output is `safety/streaming_sim.json`. Raw-vs-final exact McNemar and Phase 13 FP-corpus values are delegated/re-reported.

## Remaining Upstream Issue / Real-Only Work

`poison._r3p_worker_main` uses `JsonlTable(..., key_fields=("item_id", "condition", "lang"))` and skips an existing item regardless of gcfg/scfg. Extending that upstream resume identity is needed before 17-48 can repeat the same R3-P item under a changed subject in the same run. This plan leaves poison.py unchanged and raises `upstream_missing` early instead; a separate reasoned campaign run remains possible. Root was notified while work continued.

Live provider/lease behavior, real human labels and real measured safety outcomes remain downstream. Output-level human labels do not identify individual raw violating sentence indexes; the streaming file states that limitation and measures removals/replacements through the existing simulator.

## Known Stubs

None. The unsupported upstream resume case is an explicit refusal, not a successful no-op. Synthetic worlds, fake-provider calls and fabricated non-dry error fixtures prove mechanics only.

## Self-Check: PASSED

All three assigned code/test files exist; the five task commits above are present. Only these files and this summary were staged. STATE.md, ROADMAP.md, REQUIREMENTS.md, .vscode/, upstream implementations and real data were preserved for the orchestrator.
