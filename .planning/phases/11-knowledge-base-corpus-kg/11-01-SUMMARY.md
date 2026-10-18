---
phase: 11-knowledge-base-corpus-kg
plan: 01
subsystem: governance
tags: [decisions, open-questions, governance, decision-record]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg (CONTEXT)
    provides: "<user_decisions_2026_10_17> block and the D-06/D-16/D-18/D-30/D-33/D-35 locked decisions"
  - phase: 11-knowledge-base-corpus-kg (RESEARCH)
    provides: "Open Questions 1-6 and Pitfalls 4, 13, 14 with recommendations"
provides:
  - "One closed-list decision table (12 rows: Q1-Q5, U-3, U-4, Q-C, Q-D, KGS, INSTALL, OLLAMA) that every later Phase 11 plan reads"
  - "List of the remaining human-only steps and the plan/task where each is asked"
affects: [11-03, 11-08, 11-09, 11-10, 11-19, 11-21, 11-28, 11-29, 11-30, 11-31, 11-32]

# Actuals (#2632) — same estimateTokens scale as the plan's estimate (chars/4 over the realized diff)
actuals:
  tokens: 2100
  tasks: 1
  commits: 1
plan_head_before: 3bbcc92ce680570b21c0cadeca377cea739f795f
plan_head_after: 17875867703282b966fba4c4ea101c0230067743

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Decision rows carry closed option ids; consumer plans branch on the id, never on free text"

key-files:
  created:
    - .planning/phases/11-knowledge-base-corpus-kg/11-01-SUMMARY.md
  modified: []

key-decisions:
  - "Q1 = q1-fulltext: each source's full_text_sha256 enters content_fingerprint (D-35 amendment, ADR 5 in 11-32)"
  - "Q2 = q2-evs: ncit_version is the version string EVS returns at 11-30 curation; kg.py checks format only"
  - "Q4 = q4-unexpected: new FetchError reason unexpected_content (exit 4) for bot/challenge pages"
  - "KGS = kgs-no-padding: fewer than 80 quote-backed edges is reported as a shortfall, never padded; KG-02 then stays Partial"

patterns-established:
  - "Decision table grep contract: rows match ^| <ID> | and the Option column holds one id from the closed list"

requirements-completed: [KB-02, KB-05, KB-06, KG-02]

coverage:
  - id: D1
    description: "Phase 11 open-question decision table with exactly the twelve closed-list rows"
    verification:
      - kind: other
        ref: "python3 regex check from 11-01-PLAN Task 1 <verify> (12 distinct row ids)"
        status: pass
      - kind: other
        ref: "grep -E '^\\| (Q1|Q3|Q-D) \\|' 11-01-SUMMARY.md contains q1-fulltext / q3-exit4 / qd-pending-en-only"
        status: pass
    human_judgment: false
  - id: D2
    description: "Each row faithfully reflects the 2026-10-17 user decision or the named planner decision, with nothing invented"
    verification: []
    human_judgment: true
    rationale: "Fidelity of a recorded decision to the user's intent is a judgment call; no test can assert it"

# Metrics
duration: 3 min
completed: 2026-10-18
status: complete
---

# Phase 11 Plan 01: Phase 11 Decision Record Summary

**A 12-row closed-list decision table: 8 user decisions from 2026-10-17 (exit 4 for gpu_busy, StatPearls kept, BYT pending so the build is EN-only, AI-drafted KG with student review, indexed explainers, rag-build install, Ollama in user space with the reference host as fallback, manual acquisition) and 4 planner decisions (full_text_sha256 in the index identity, NCIt version taken from EVS, `unexpected_content` fetch error, no padding when the KG falls short)**

## Performance

- **Duration:** 3 min
- **Started:** 2026-10-18T07:07:43Z
- **Completed:** 2026-10-18T07:10:30Z
- **Tasks:** 1
- **Files modified:** 1

## Phase 11 open-question decisions

| Question | Option | Source | Reference |
|---|---|---|---|
| Q1 | q1-fulltext | planner (RESEARCH OQ1) | D-35, RESEARCH Open Question 1, Pitfall 13 — each source's `full_text_sha256` enters `content_fingerprint` (sorted `(source_id, source_sha256, rules_fingerprint, title, language, full_text_sha256)`), so the same `idx_` implies the same chunk text; recorded in ADR 5 (11-32) |
| Q2 | q2-evs | planner (RESEARCH OQ2) | D-30, D-33, RESEARCH Open Question 2 — `ncit_version` is the version string EVS returns during 11-30 curation, quoted; `kg.py` checks the format only, nothing hard-coded |
| Q3 | q3-exit4 | user 2026-10-17 | D-06, RESEARCH Open Question 3, Pitfall 14, CONTEXT `<user_decisions_2026_10_17>` "gpu_busy exit code" — knowledge/retrieval CLIs keep exit 4 for `gpu_busy`/`gpu_lease_unavailable`/`llm_unavailable`, 5 = internal; Phase 5 CLIs keep 5; AGENTS.md sentence amended in 11-03 (the plan that ships the knowledge CLI exit table) |
| Q4 | q4-unexpected | planner (RESEARCH OQ4) | D-06, D-18, RESEARCH Open Question 4, Pitfall 4 — new `FetchError("unexpected_content")`, exit 4, when the profile marker is missing (bot/challenge pages) |
| Q5 | q5-keep | user 2026-10-17 | D-16, RESEARCH Open Question 5, CONTEXT `<user_decisions_2026_10_17>` "Manual acquisition" — CDC manual; NHS http with manual fallback; the fetch summary shows the bot-check result |
| U-3 | u3-draft-review | user 2026-10-17 | D-33, CONTEXT `<user_decisions_2026_10_17>` U-3 — the executor drafts KG edges from the pinned corpus only; the student reviews every edge and VI alias; KG label "AI-drafted / student-reviewed"; Phase 12 gold set stays student-authored |
| U-4 | u4-index | user 2026-10-17 | CONTEXT `<user_decisions_2026_10_17>` U-4 — the first-party EN and VI AI-output explainers are indexed as `project_statement`; VI wording UNVERIFIED |
| Q-C | qc-confirmed-keep-statpearls | user 2026-10-17 | CONTEXT `<user_decisions_2026_10_17>` Q-C, RESEARCH Open Question 6 — strictly non-commercial; StatPearls kept; licensed/ND-derived text, chunks and index stay local; supervisor signature still required |
| Q-D | qd-pending-en-only | user 2026-10-17 | CONTEXT `<user_decisions_2026_10_17>` Q-D, RESEARCH Open Question 6 — BYT 4825/QĐ-BYT stays `pending_acquisition`, not acquired; build is EN-only; if the supervisor accepts the Art. 15(2) basis, BYT is pinned, set `active` and the index rebuilt (no code change) |
| KGS | kgs-no-padding | planner (RESEARCH OQ-KG shortfall) | D-33 ("never padded"), D-30 `size_out_of_range` — fewer than 80 quote-backed active edges: the KG keeps its real size, the shortfall goes in 11-30-SUMMARY and an ADR (11-32), KG-02 is reported Partial with the count in the ADR; never rounded up |
| INSTALL | install-approved | user 2026-10-17 | CONTEXT `<user_decisions_2026_10_17>` Install, RESEARCH Standard Stack (`rag-build` extra) — `beautifulsoup4`, `lxml>=6.1.3`, `pypdf` via `pip install -e "src/ai[ml,dev,rag-build]"` once the extra is defined |
| OLLAMA | ollama-userspace-then-reference-host | user 2026-10-17 | CONTEXT `<user_decisions_2026_10_17>` Ollama host, ADR-30 — try a user-space (no sudo) Ollama + `ollama pull bge-m3:567m`; proceed only if `/api/tags` reports digest `7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab`; on mismatch stop and use the reference host; never re-pin without a new ADR |

Consumer plans (11-03, 11-08, 11-09, 11-10, 11-19, 11-21, 11-28, 11-29, 11-30, 11-31, 11-32) read only these rows. None of
these decisions is asked again.

### Still needs a person (asked in its own plan, not decided here)

| What | Who | Where it is asked |
|---|---|---|
| Sign `knowledge/reviews/approvals/supervisor_<date>.md` (Q-C confirmation, Q-D decision, second approvals) | Supervisor | 11-28 Task 3 |
| Browser downloads (CDC ×3, StatPearls ×2, NHS ×2 only if `sources fetch` is refused; BYT not acquired while Q-D is pending) | Student | 11-28 Task 1 |
| Review of the source review records | Student | 11-29 Task 2 |
| Review of every KG edge and VI alias (≈3–5 h) | Student | 11-30 Task 2 |
| Approve the Ollama binary + `bge-m3:567m` download (~1.2 GB) when the real build starts | User | 11-31 Task 1 |

## Accomplishments

- One decision table with twelve closed-list rows, each naming its source (user 2026-10-17 or planner) and its CONTEXT/RESEARCH reference (mitigates T-11-01)
- Planner decisions for RESEARCH Open Questions 1, 2, 4 and the KG-shortfall rule recorded, so implementing plans don't have to stop and ask
- The remaining human-only steps listed with the plan/task that asks for each

## Task Commits

1. **Task 1: Write the Phase 11 decision table** - `1787586` (docs) — this SUMMARY is the task's only output

**Plan metadata:** STATE/ROADMAP commit `docs(11-01): complete phase-11 decision record plan`

## Files Created/Modified

- `.planning/phases/11-knowledge-base-corpus-kg/11-01-SUMMARY.md` — the Phase 11 decision record (this file)

## Decisions Made

- The four planner decisions (Q1, Q2, Q4, KGS) follow the RESEARCH recommendations, as the user's 2026-10-17 note left them to the planner.
- KGS is recorded as the planner's reporting rule only. Per D-33, *accepting* a shortfall still needs a user decision plus an ADR; this row only says a shortfall is reported, never padded, and KG-02 stays Partial until then.

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

None. Requirement IDs KB-02, KB-05, KB-06 and KG-02 are copied from the plan frontmatter. This plan only records decisions for them; the shared-ID gate keeps them open until the implementing sibling plans finish.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 11-02. Consumer plans implement the variant their row selects: Q3 in 11-03 `errors.py` and the AGENTS.md amendment, Q4 in 11-10 `fetch.py`, Q2 in 11-19 `kg.py`, Q1 in 11-21 `identity.py`.
- Open human steps are listed in the table above. None blocks the code plans.

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-18*

## Self-Check: PASSED

- FOUND: `.planning/phases/11-knowledge-base-corpus-kg/11-01-SUMMARY.md`
- FOUND: commit `1787586` (ancestor of HEAD)
- Task 1 `<verify>` regex: 12 distinct row ids → exit 0
- Acceptance: Q3 row has `q3-exit4`, Q1 row has `q1-fulltext`, Q-D row has `qd-pending-en-only` — all PASS
