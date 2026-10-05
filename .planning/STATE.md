---
gsd_state_version: 1.0
milestone: v1.0
milestone_name: ClinicGraphRAG-WSI
current_phase: 04
current_phase_name: Feasibility spikes & repo hygiene
status: executing
stopped_at: "Paused at 04-03 Task 4 checkpoint:human-action (user to pull qwen2.5:7b-instruct-q4_K_M + bge-m3:567m and free the GPU); 04-01, 04-02 complete; 04-03 Tasks 1-3 committed"
last_updated: "2026-10-05T05:52:30.917Z"
last_activity: 2026-10-05
last_activity_desc: Phase 04 execution started
state_head: 5b5aee0ccc1ff80123d6eb7ed8f34bc7bdb99232
progress:
  total_phases: 15
  completed_phases: 0
  total_plans: 4
  completed_plans: 2
  percent: 0
---

# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-09-28)

**Core value:** Everything the user sees is honest: real-data-trained predictions under a
leakage-safe protocol, evidence-cited and safety-filtered generation, or a plain "unavailable".
**Current focus:** Phase 04 — Feasibility spikes & repo hygiene

## Current Position

Phase: 04 (Feasibility spikes & repo hygiene) — EXECUTING
Plan: 3 of 4
Status: Ready to execute
Last activity: 2026-10-05 — Phase 04 execution started

Planning inventory: 48 prospective plan entries in ROADMAP.md; **4 executable PLAN.md files** on disk (Phase 4 only).
All 15 CONTEXT.md files exist and have completion markers.

Progress: [░░░░░░░░░░] 0%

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
| Phase 04 P01 | 15 min | 4 tasks | 22 files |
| Phase 04 P02 | 17 min | 5 tasks | 18 files |

## Accumulated Context

### Decisions

Decisions are logged in PROJECT.md Key Decisions; the canonical cross-area register is
`.planning/research/SUMMARY.md` (R-01..R-24).

- [Planning]: D1 AGDPF adapted to WSI (ConvNeXtV2 + Swin → channel-attention fusion → ABMIL)
- [Planning]: D2 Qwen2.5-7B-Instruct via local Ollama; D3 TCGA-NSCLC LUAD vs LUSC; D4 EN/VI output
- [Planning]: R-01 all RAG/LLM/PDF work in worker jobs; R-02 flock GPU lease + Ollama unload
- [Planning]: R-10 site-preserved 5×3 CV + site-disjoint test unlocked once
- [Phase 04]: ADR-26 Accepted: ordered data/ ignore block, anchored /lib/ and /lib64/, benchmark JSON policy enforced by spikelib.sanitize + global guard — Deny-by-default boundary proven by read-only git check-ignore --no-index test (R-04)
- [Phase 04]: R-43 as write-time switch: sanitize() default allows internal IDs, write_result() and benchmark guard forbid slide_/ext_/feat_/inf_/job_ — Committed JSON carries role labels only; drop-in for Phase 6 privacy scan
- [Phase 04]: ADR-27: mpp_tolerance bounds downsample shortfall (0.5263 accepted at 0.05); tolerance enters cache key/extraction_config only when it changed geometry; caps raise PatchCountLimitError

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

**Stopped at:** Paused at 04-03 Task 4 checkpoint:human-action (user to pull qwen2.5:7b-instruct-q4_K_M + bge-m3:567m and free the GPU); 04-01, 04-02 complete; 04-03 Tasks 1-3 committed

Last session: 2026-10-05T05:52:30.897Z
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
Resume file: .planning/phases/04-feasibility-spikes-repo-hygiene/.continue-here.md
