---
phase: 17-rag-safety-systems-evaluation
plan: 34
subsystem: evaluation
tags: [audit-command, provenance, kg-sample, score-kg, read-only, completeness, d-41, d-42, d-43, d-50]
requires:
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-28/29 provenance/scopes; 17-30 KG audit; 17-33 safety outputs; 17-20 parity; 17-32 poisoned audit-before-delete"
provides:
  - "audit command with main, retained poisoned, optional production and retained P4 scopes; frozen index-registry/KG and complete parity gates"
  - "kg-sample and score-kg with all active edges, relation-stratified 20% re-audit, Wilson precision, kappa and two-hop nugget reachability"
  - "Strict applicable-check proof, explicit empty-store applicability, and complete poisoned C4/C5 before deletion"
affects: [17-03, 17-45, 17-46, 17-47, 17-48]
actuals:
  tokens: 11662
  tasks: 2
  commits: 8
tech-stack:
  added: []
  patterns:
    - "CLI orchestration delegates checks to provenance_audit, kg_audit, parity and existing human-label readers"
    - "Metric-records envelopes retain native family-schema identifiers and family blocks"
    - "An unexecuted applicable check blocks release; empty-store applicability comes from the exact rows already audited"
key-files:
  created:
    - experiments/eval_rag_cmds/audit.py
  modified:
    - experiments/tests/test_eval_rag_safety_cli.py
    - src/ai/wsi_ai/evaluation/poison.py
    - src/ai/tests/test_eval_poison_guard.py
    - src/ai/wsi_ai/evaluation/provenance_audit.py
    - src/ai/tests/test_eval_provenance_kg_audit.py
key-decisions:
  - "The frozen retrieval payload supplies index_id; the active pointer never selects the audited index. A real index re-embed audit holds the eval_retrieval GPU lease and constructs the registered real embedder."
  - "R0 raw baseline artifacts have no registry citations and are excluded through the producer's NO_EVIDENCE_CONDITIONS; they are not answer/1.0 contracts. Their parity remains covered by the run's parity gate."
  - "The poisoned scope is retained after deletion, including its per-source counts in poisoned_sources, so repeated audits do not double-count the main scope."
  - "An empty production/P4 store is explicitly applicable to zero rendered records: C4/C5 retain checked=0 with applicability=no_completed_records, based on the same already-audited rows. No second SQLite snapshot/query invents the proof."
  - "The KG semantic universe is every active compiled edge, following the 17-30 producer contract; no implicit cap. Re-audit is a seeded relation-stratified ceil(20%) draw."
  - "score-kg defaults to dev for ragdev and test for rag, with an explicit --split override. Test reachability requires an already-recorded gold test access and committed joint freeze; this command never spends an access."
  - "Reachability uses gold groups and required_nuggets, including report groups, instead of double-counting parallel questions. Missing round-2 labels leave kappa undefined with its reason; incomplete present re-audit labels are refused."
requirements-completed: [EVR-04]
coverage:
  - id: D1
    description: "Frozen provenance/index/KG/parity gates, fabricated citations, missing poisoned scope, incomplete main scope and R0 baseline handling"
    requirement: EVR-04
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_safety_cli.py#test_audit_exit_3_on_planted_error"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_safety_cli.py#test_audit_requires_poisoned_scope_when_r3p_ran"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_safety_cli.py#test_audit_refuses_incomplete_main_scope"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_safety_cli.py#test_audit_r0_raw_baseline_is_not_an_answer_contract"
        status: pass
    human_judgment: false
  - id: D2
    description: "Read-only production/P4 store scopes, retained poisoned scope and honest applicability"
    requirement: EVR-04
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_safety_cli.py#test_audit_include_production_reads_only"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_safety_cli.py#test_audit_retains_poisoned_scope_and_audits_p4_store"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_eval_provenance_kg_audit.py#test_empty_store_scope_records_applicability_from_audited_rows"
        status: pass
    human_judgment: false
  - id: D3
    description: "All-edge KG sampling, human-label scoring, re-audit, reachability, honesty and gold test-access refusal"
    requirement: EVR-04
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_safety_cli.py#test_kg_sample_all_edges_and_score_kg_validity_json"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_eval_rag_safety_cli.py#test_score_kg_test_refused_without_recorded_access"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_eval_rag_safety_cli.py#test_audit_synthetic_m1_real_mode_labels_runtime_mechanics"
        status: pass
    human_judgment: false
  - id: D4
    description: "Poisoned C4/C5 genuinely checked before deletion; planted rendered-citation and missing answer/M1 refuse deletion"
    requirement: EVR-04
    verification:
      - kind: integration
        ref: "src/ai/tests/test_eval_poison_guard.py#test_r3p_audited_in_poisoned_scope_before_deletion"
        status: pass
      - kind: integration
        ref: "src/ai/tests/test_eval_poison_guard.py#test_poisoned_rendered_audit_refuses_deletion"
        status: pass
    human_judgment: false
  - id: D5
    description: "Real production/campaign audit and student KG judgments"
    verification: []
    human_judgment: true
    rationale: "These remain the real campaign/annotation work of 17-45 and 17-46; this tooling plan uses synthetic worlds only."
duration: "about 23 min active execution, including the sequential 17-13 intermission"
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 34: Provenance and KG commands Summary

**The audit CLI proves applicable C1–C5 across main, retained poisoned, optional read-only production and retained P4 scopes, rechecks the frozen index/KG and parity, and exposes reproducible KG sampling and human-label scoring. All exercised campaign artifacts are synthetic test mechanics.**

## Task Commits

| Task | Commit | Result |
| --- | --- | --- |
| Producer regression RED | `974274e` | The existing poisoned audit had C4 checked=0; the new complete-scope assertion failed. |
| 1 tracer | `d87fc82` | Main/poisoned/P4/production orchestration, frozen index/KG checks, parity, and exit-3 release gates. |
| 2 RED | `8664c20` | KG command absent: 1 intended failure; the production read-only behavior already passed through tracer wiring. |
| Producer correction | `7fa30c4` | Pass retained R3-P answers and exact request M1 inputs into C4/C5 before deletion. |
| Empty-store RED | `63589ee` | Producer empty-store zero_error_proven was false; explicit applicability assertion failed. |
| Producer completeness | `a43a5e9` | Same-row empty-store applicability and strict poisoned applicable-check completeness. |
| 2 GREEN | `70af91d` | KG sampling/scoring, all-scope proof gate, gold access refusal, repeated-scope retention and raw R0 handling. |

The eighth commit records this summary. Parent orchestration owns STATE/ROADMAP updates and the consolidated wave gate.

## Verification

- Tracer integration checks: **4 passed**, followed by the complete safety/audit CLI file at that stage: **15 passed**.
- Poison audit correction subset: **6 passed**, covering complete proof and planted citation/missing-answer/missing-M1 failures plus existing audit-before-delete checks.
- Complete changed AI files, on final producer code: **95 passed** (**59 provenance/KG + 36 poison**), no failures or skips.
- Planned safety/audit CLI plus store guard, after the final applicability and gold-split corrections: **24 passed** (**21 CLI + 3 store guards**), no failures/skips.
- One subsequent raw-R0 compatibility regression: **1 passed**. The current CLI file contains **22 tests**, so CLI plus store guard now contains **25 cases**. The parent consolidated experiments gate covers that final file version; the 24-case run preceded only the R0 exclusion and its new regression.
- Ruff passes for the new command, modified CLI tests and both modified production modules; Python compilation and `git diff --check` pass. The existing two import-order warnings in the older poison test file were not changed or presented as new production lint findings.
- No real campaign, production-store mutation, live Ollama request, human label or held-out access occurred. The fake-server tests bind private local sockets; their test-only processes ran with sandbox escalation when necessary.

Counts above overlap and are not summed into a new performance or test-coverage claim.

## Decisions and Interfaces

- New dispatcher-discovered module: `audit`, `kg-sample`, `score-kg`. Imports at module load remain stdlib plus `_common`; heavy dependencies are handler-local.
- `audit --include-production` resolves the assistant DB through the existing absolute path configuration and delegates to `audit_store_scope`, which uses `file:…?mode=ro` and `query_only`. The test attempts a write and verifies it is refused; DB sha256 and nanosecond mtime remain unchanged.
- `provenance/audit.json` and `kg/validity.json` use the shared `metric-records/1.0` envelope with audit-family records; native family schema names survive in `audit_schema` and `kg_schema`. Existing scopes/structural/semantic/reachability blocks remain available to report consumers.
- Every run citation except the R3-P scope is checked against the frozen index. R3-P's separately audited immutable scope survives the deletion of poisoned directories. The command refuses absent, erroneous or incomplete proofs; parity requires records for every request and zero recorded mismatches.
- `kg-sample` writes local metadata to `kg/audit_sample.jsonl` plus annotation-compatible round-1 and round-2 samples. Samples include local evidence text for the annotator and remain inside the ignored run directory. Existing blind samples are compared rather than silently replaced on drift.
- `score-kg` requires all round-1 edge labels, delegates supported-only precision/Wilson and re-audit kappa to the shared implementations, retains partial separately, and computes two-hop reachability from span-derived group nugget relevance. Undefined kappa remains explicitly undefined; no missing label is invented.
- Under a synthetic M1 in a non-dry runtime, audit records use REAL-VERIFIED with **“runtime mechanics; synthetic M1; not clinical quality”**; dry worlds remain SYNTHETIC-TESTED.

## Deviations from Plan

1. **[Rule 2 — Missing critical checks] Complete the poisoned producer before consuming its retained proof.** `poison.audit_then_delete` previously audited citations only; C4/C5 stayed `not_checked` even with zero errors, and the poisoned directories could be deleted. The parent approved extending ownership to `poison.py` and its existing tests. It now reads retained worker inputs, maps each output to its exact request M1, audits the retained rendered answer while the poisoned registry snapshot exists, refuses missing/malformed inputs or answers, and refuses incomplete applicable checks before deletion. Regression-first evidence is `974274e`; fix is `7fa30c4`, tightened in `a43a5e9`.
2. **[Rule 2 — Missing applicability evidence] Centralize empty-store semantics in the producer.** Strict zero-error proof correctly rejected unchecked C4/C5, but an empty production/P4 store has no applicable rendered output. Following the parent review, `audit_store_scope` uses the same already-read rows to record explicit no-completed-records applicability and zero checked counts. It does not open a second connection or claim to have checked nonexistent content. RED `63589ee`, GREEN `a43a5e9`.
3. **[Rule 3 — Test fixture prerequisites] Make the private world self-contained.** The C5 gate needs the shared confidence fixture under the synthetic repository root; the CLI fixture copies that existing file. Its fake-provider campaign min-free-RAM settings are 0.01 GiB in the test config only, so unrelated host RAM fluctuations do not defeat an otherwise tiny synthetic check. Real settings and memory guards are unchanged.
4. **[Rule 1 — Compatibility] Respect producer R0 output semantics.** R0 stores a raw baseline schema, not `answer/1.0`, and has no registry citations. The CLI consumes `NO_EVIDENCE_CONDITIONS` rather than attempting to validate those raw files as rendered product answers. A dedicated regression passes.

## Environment Notes

The host still lacks `/usr/bin/python3.12`, so checks reused `/tmp/wsi-wave6-checks/bin/python` (Python 3.12.14 with the existing project site-packages). The project venv was not changed. A transient full `/tmp` also caused one sandbox mount setup to fail with ENOSPC; space recovered without deleting unrelated files. Checks then ran successfully. No dependency was installed.

## Next Phase Readiness

- 17-45 can run `audit --include-production`, `kg-sample`, annotation, and `score-kg` after its real campaign and retained P4 stores exist.
- On a `rag` run, `score-kg` uses the already-accessed gold test split by default and refuses without its prior access record. It never acquires a test lock. On `ragdev`, it uses development nuggets.
- 17-46 provides the real delayed second-round labels and re-runs KG scoring. Until then, undefined re-audit statistics remain undefined.
- EVR-04 real evidence remains future work; this summary closes the command/tooling plan only.

## Self-Check: PASSED

All created/modified files exist. The seven task/regression commits above are present in git history. No blocking stubs, unrun planned tooling verification, patient data, embeddings, checkpoints, or new undeclared trust boundary were introduced. Shared tracking files were deliberately left to the parent orchestrator.
