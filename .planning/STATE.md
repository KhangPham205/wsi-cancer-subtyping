---
gsd_state_version: "1.0"
milestone: v1.0
milestone_name: ClinicGraphRAG-WSI
current_phase: 05
current_phase_name: Training & evaluation contracts
status: executing
stopped_at: Completed 05-01-PLAN.md
last_updated: "2026-10-10T08:39:46.454Z"
last_activity: 2026-10-10
last_activity_desc: Phase 05 execution started
state_head: 2dbfb8c6cd8f294ddf19bfeddd039ba0748c1a82
progress:
  total_phases: 15
  completed_phases: 3
  total_plans: 21
  completed_plans: 6
  percent: 20
---

# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-09-28)

**Core value:** Everything the user sees is honest: real-data-trained predictions under a
leakage-safe protocol, evidence-cited and safety-filtered generation, or a plain "unavailable".
**Current focus:** Phase 05 — Training & evaluation contracts

## Current Position

Phase: 05 (Training & evaluation contracts) — EXECUTING
Plan: 1 of 17
Status: Executing Phase 05
Last activity: 2026-10-10 — Phase 05 execution started

Planning inventory: 48 prospective plan entries in ROADMAP.md; **4 executable PLAN.md files** on disk (Phase 4 only).
All 15 CONTEXT.md files exist and have completion markers.

Progress: [██░░░░░░░░] 20%

## Performance Metrics

**Velocity:**

- Total plans completed: 0
- Average duration: -
- Total execution time: 0 hours

**By Phase:**

| Phase | Plans | Total | Avg/Plan |
|-------|-------|-------|----------|
| - | - | - | - |

*Updated after each plan completion*
**Per-Plan Metrics:**

| Plan | Duration | Tasks | Files |
|------|----------|-------|-------|
| Phase 05 P04 | 25min | 3 tasks | 13 files |
| Phase 05 P05 | 25 min | 3 tasks | 4 files |
| Phase 05 P06 | 17 min | 3 tasks | 5 files |
| Phase 05 P12 | 22 min | 3 tasks | 6 files |
| Phase 05 P13 | 6 min | 3 tasks | 4 files |
| Phase 05 P01 | 12 min | 3 tasks | 3 files |

## Accumulated Context

### Decisions

Decisions are logged in PROJECT.md Key Decisions; the canonical cross-area register is
`.planning/research/SUMMARY.md` (R-01..R-24).

- [Planning]: D1 AGDPF adapted to WSI (ConvNeXtV2 + Swin → channel-attention fusion → ABMIL)
- [Planning]: D2 Qwen2.5-7B-Instruct via local Ollama; D3 TCGA-NSCLC LUAD vs LUSC; D4 EN/VI output
- [Planning]: R-01 all RAG/LLM/PDF work in worker jobs; R-02 flock GPU lease + Ollama unload
- [Planning]: R-10 site-preserved 5×3 CV + site-disjoint test unlocked once
- [Phase 05]: 05-04: experiments suite isolation lives in Phase-5-owned experiments/conftest.py + experiments/pytest.ini; Phase 4's experiments/tests/conftest.py is never touched
- [Phase 05]: 05-04: runtime-state hygiene cases in test_repo_hygiene_runtime_state.py plus a top-of-file .gitignore /data/eval_locks/ block (Phase 4 files untouched)
- [Phase 05]: 05-04: feature_store._FileLock subclasses runtime.filelock.FileLock and keeps both legacy FeatureCacheBusyError messages via FileLock.uses_flock()
- [Phase 05]: 05-05: make_split pin sha256 7642a149...0534 recorded under numpy 2.5.2 before any tasks edit — Pin-first rule D-14; guards Generator-stream drift across the CV refactor
- [Phase 05]: 05-05: patient_key is the only patient identifier emitted by wsi_ai.tasks (pat_ + 16 hex of sha256 task_id|patient_id, UTF-8, no normalisation) — D-07 / R-27 privacy; raw ids removed from warnings and errors
- [Phase 05]: 05-05: public_task_dict strips path-like values (dataset_manifest and *_manifest/_path/_dir/_file/_csv in extra) to basenames — D-09; checkpoints and reports must not carry filesystem paths
- [Phase 05]: 05-06: legacy checkpoint encoder is kept as a mirror of encoders[0] (validate() enforces equality); new consumers read contract.encoders
- [Phase 05]: 05-06: contract 1.0 files must not contain encoders/calibration; to_dict drops the 1.1-only keys for 1.0; build_model is a lazy module:Class allow-list
- [Phase 05]: 05-12: calibration_summary adds n/reason keys; apply_temperature returns an empty array on n=0; classification_metrics reports brier/nll as None with reason on non-finite probs
- [Phase 05]: 05-13: cluster resampling is replicate-major on one default_rng(seed) stream (strata sorted by str(key)); malformed input raises ValueError, only statistically undefined cases return None + reason
- [Phase 05]: 05-13: corrected_cv_mean_ci reports mean with ci None + reason for J < 2 or zero variance instead of a zero-width interval; wilson_interval snaps exact boundaries 0.0 / 1.0
- [Phase 05]: 05-01: SF-1 site greedy scores total squared deviation over all folds; tolerances inclusive (violation only when > tol + 1e-12); CVFold.train is disjoint from inner_val
- [Phase 05]: 05-01: raw-patient-id scan sits in cv_split_canonical_bytes (covers write and consumer freeze/verify); fold-column reader checks patient-spans-folds before site-spans-folds

### Pending Todos

- Contracts reconciled 2026-09-29 (SUMMARY R-41..R-52; findings.json status `reconciled`). Re-review the affected scope after the executable plans exist.
- Generate executable plans for phases 5–18 (`/gsd-plan-phase <N> --reviews`) and review those artifacts; the cross-phase review covered context/plan breakdowns only.
- Phase 4 execution needs user actions: Ollama pulls, the constrained spike install approval, the `--accept-license cc-by-nc-4.0` fetch, the TCGA download approval and ADR-28..31 draft acceptance (04-CONTEXT <user_actions>).

### Blockers/Concerns

- [Review] The 19 cross-phase findings are reconciled at the planning level (R-41..R-52). Each acceptance check is a named test in a phase exit checklist and is proven only at execution. This is not execution approval.
- [Phase 4] Qwen2.5-7B feasibility on RTX 3050 4 GB + ~4.5 GB free RAM is UNVERIFIED; fallback per R-15.
- [Phase 6] Open user decisions Q-A (cohort size), Q-B (magnification policy), Q-G (commit manifest).
- [Phase 8/11] Q-C non-commercial confirmation (CC-BY-NC ConvNeXtV2 weights, CC BY-NC sources).
- [Phase 11] Q-D supervisor decision on Bộ Y tế 4825/QĐ-BYT (Art. 15); manual source acquisition.
- [Phase 13/15] Q-F native Vietnamese medical reviewer not yet assigned.
- [Env] `.env.example` is blocked for agents by a deny rule — the user must add new `WSI_*` settings.

## Deferred Items

| Category | Item | Status | Deferred At | Milestone |
|----------|------|--------|-------------|-----------|
| data-mgmt | Browser upload, dataset management, history (former Phase 6) | deferred | 2026-09-28 | v2.0 |
| model | Pathology foundation encoders, CPTAC external test, 300-patient cohort | deferred | 2026-09-28 | v2.0 |
| rag | SSE token streaming, reranker, guard model | deferred | 2026-09-28 | v2.0 |

## Session Continuity

**Stopped at:** Completed 05-01-PLAN.md

Last session: 2026-10-06T18:24:39.824Z
Source revision reviewed: `0968395d912461185c617c34bc1ac864871b4af5`.

- All 15 contexts are present with the completion markers from the previous revision round.
  `_context_status.json` is historical and stale; do not use it to rerun completed context agents.

- GSD `init.review` was run for phases 04–18, together with `roadmap analyze` and `validate health`.
- The original host review found 14 contract conflicts; Claude corroborated those and added five leads.
  The adjudicated register tracks 18 open findings and one known/deferred metadata issue (XR-19).
  Detailed evidence and acceptance checks are in `.planning/reviews/2026-09-29-cross-phase/findings.json`;
  each phase has an updated `NN-REVIEWS.md` handoff. No context or implementation fix was applied.

- Claude retry completed through `gsd-tools query review-lane invoke`; the raw response and original
  quota attempt are retained separately. Source inputs were unchanged. Claude saw the prior host
  report and inspected targeted sections; this round is **not blind consensus or execution approval**.

- Health: no errors; existing W019 for `.planning/OVERVIEW.vi.md` remains. No application tests were
  needed for review-only artifacts. The old issue files and `_crossphase_notes.md` remain until
  reconciliation is verified.

Update 2026-09-29 (reconciliation): six per-file-group agents plus orchestrator edits applied R-41..R-52 to all 15 contexts, ROADMAP (cross-track gates, plan bullets) and REQUIREMENTS (ENC-05). The temporary files `_context_status.json`, `*-REVIEW-ISSUES.json` and `_crossphase_notes.md` were removed; git history keeps them.

Update 2026-09-29 (Phase 4 planning): research → validation strategy → pattern map → planner → plan-checker (passed first iteration). The decision-coverage gate could not parse 04-CONTEXT `- **D-NN** …` bullets; they were normalized to the colon form (`- **D-NN:** …`, content unchanged) and the gate then passed 41/41. Post-planning gap analysis: 49/49 covered.

Next: `/gsd-execute-phase 4` (plans 04-01 → 04-04, one per wave), or plan the next phase with
`/gsd-plan-phase 5 --reviews`.
Resume file: None
