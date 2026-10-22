---
phase: 12-graphrag-retrieval
plan: 12
subsystem: docs
tags: [docs-closure, adr, suite-counts, phase-complete]

# Dependency graph
requires:
  - phase: 12-graphrag-retrieval plan 08
    provides: [retriever/config/qf pins, golden-pack mechanics baseline]
  - phase: 12-graphrag-retrieval plan 10
    provides: [frozen gold v1 manifest with authorship_label and real pins]
  - phase: 12-graphrag-retrieval plan 11
    provides: [REAL-VERIFIED mechanics record, suite counts, tau outcome (silent)]
provides:
  - Phase 12 docs contract (ARCHITECTURE/DEV_GUIDE/TODO/AGENTS retrieval rows, env keys, CLIs, freeze gate, counts, workers/CLI-only rule)
  - ADR-54..56 (deterministic retrieval, :memory: hydration amending ADR-53, gold v1)
  - Phase 12 marked complete in STATE/ROADMAP with recomputed plan totals
affects: [13-grounded-generation, 14-assistant-integration, 17-rag-safety-evaluation]

# Actuals (#2632)
actuals:
  tokens: 11670
  tasks: 2
  commits: 2
plan_head_before: 043131fd43c9fefb0405f1560f05fbd9b0493f4c
plan_head_after: pending-at-write

# Tech tracking
tech-stack:
  added: []
  patterns: [manifest-cited gold label (never retyped), measured-counts-only test reporting]

key-files:
  created:
    - .planning/phases/12-graphrag-retrieval/12-12-SUMMARY.md
  modified:
    - docs/ARCHITECTURE.md
    - docs/DEV_GUIDE.md
    - docs/DECISIONS.md
    - docs/TODO.md
    - AGENTS.md
    - .planning/STATE.md
    - .planning/ROADMAP.md

key-decisions:
  - "Phase 12 ADRs take ADR-54..56 (branch max ADR-53, origin max ADR-48; ADR-25 stays Phase 14's); no tau ADR, D-44 silent"
  - "Gold ADR cites the manifest authorship_label only; verbatim label removed from the ADR draft (prohibition)"
  - "Experiments hygiene unknown-schema failure pre-dates 12-12; documented, not fixed (hygiene-owner scope)"

patterns-established: []

requirements-completed: [RET-03, RET-04, RET-05]

# Coverage metadata (#1602)
coverage:
  - id: D1
    description: "ARCHITECTURE/DEV_GUIDE/TODO/AGENTS retrieval closure with truthful labels and measured counts"
    requirement: "RET-04"
    verification:
      - kind: other
        ref: "grep retrieval module rows + env keys + freeze-gate + authorship_label across the four docs (all non-zero, hand-typed label zero)"
        status: pass
      - kind: integration
        ref: "src/ai full suite 4556 passed + 29 skipped + 1 pre-existing failure; backend 327 passed + 21 skipped"
        status: pass
    human_judgment: false
  - id: D2
    description: "ADR-54 (deterministic retrieval), ADR-55 (:memory: hydration amending ADR-53), ADR-56 (gold v1) with no number collision"
    requirement: "RET-03"
    verification:
      - kind: other
        ref: "grep -c graphrag-rrf-1.0 docs/DECISIONS.md (=2) && grep -c authorship_label docs/DECISIONS.md (=2); no duplicate ADR numbers; ADR-25 untouched"
        status: pass
    human_judgment: false
  - id: D3
    description: "Phase 12 marked complete (12/12) in STATE/ROADMAP with recomputed totals and re-measured experiments count"
    requirement: "RET-05"
    verification:
      - kind: other
        ref: "ls .planning/phases/12-graphrag-retrieval/*-SUMMARY.md (12/12); experiments 628 passed + 39 skipped + 4 pre-existing failures, foreground"
        status: pass
    human_judgment: false

# Metrics
duration: 36min
completed: 2026-10-22
status: complete
---

# Phase 12 Plan 12: Docs Closure Summary

**Phase 12 docs closure with ADR-54..56, manifest-cited gold label, re-measured suite counts and Phase 12 marked complete 12/12**

## Performance

- **Duration:** 36 min
- **Started:** 2026-10-22T03:28:58Z
- **Completed:** 2026-10-22
- **Tasks:** 2
- **Files modified:** 7 (5 docs + STATE + ROADMAP)

## Accomplishments

- ARCHITECTURE: retrieval module rows (`retrieval/*`, `evidence_io`, `evaluation/gold`), GraphRAG data-flow
  section (formulate → embed → expand → RRF → provenance → budget → backed facts → EvidencePack), and
  on-disk entries for `knowledge/queries/templates.yaml`, `knowledge/eval/gold_v1/`, the committed
  `retrieval_real_smoke.json` and the git-ignored R-run/CLI `--out` files
- DEV_GUIDE: "GraphRAG retrieval" section — retrieval env keys (absolute-only, unknown `WSI_RAG_*`
  rejected, `.env.example` is the user's edit), retrieval + gold CLIs, freeze gate, opt-in `-m ollama`
  live tests and the R smoke command with its recorded outcome; testing counts re-measured
- DECISIONS: ADR-54 (deterministic retrieval `graphrag-rrf-1.0.0` + `qf-1.0.0`), ADR-55 (`:memory:`
  hydration amending ADR-53), ADR-56 (gold v1, label cited from the manifest); no τ ADR (D-44 silent,
  τ stays 0.40); numbers from next-free (branch ADR-53, origin ADR-48), ADR-25 untouched
- TODO: Phase 12 section (per-plan record, honesty levels, no-quality-claim + manifest-label rules) and
  the Phase 11 Qdrant hand-off ticked; AGENTS: repo map, Phase 12 CLIs, workers/CLI-only retrieval rule,
  and consistent re-measured counts (experiments 562-vs-625 inconsistency resolved to 628)
- STATE/ROADMAP: Phase 12 complete (12/12); stale counts recomputed from SUMMARY files (Phase 11 32/32,
  212/242 plans)

## Task Commits

Each task was committed atomically:

1. **Task 1: ARCHITECTURE, DEV_GUIDE, TODO and AGENTS updates** - `a7a35e1` (docs)
2. **Task 2: Phase 12 ADRs with correct numbering** - `52bc264` (docs)

**Plan metadata:** this SUMMARY + STATE/ROADMAP commit follows.

## Files Created/Modified

- `docs/ARCHITECTURE.md` - retrieval rows, GraphRAG data flow, queries/eval/evidence.json on-disk entries
- `docs/DEV_GUIDE.md` - retrieval env keys/CLIs/freeze gate/live tests, re-measured testing counts
- `docs/DECISIONS.md` - ADR-54..56 (no τ ADR; ADR-25 reserved)
- `docs/TODO.md` - Phase 12 section + hand-off tick
- `AGENTS.md` - repo map, Phase 12 CLIs, retrieval rule, re-measured counts
- `.planning/STATE.md` - Phase 12 complete, recomputed totals, 12-12 decisions
- `.planning/ROADMAP.md` - Phase 12 checked, 12/12 plans, 12-12 ticked

## Suite counts (measured foreground 2026-10-22, docs-only diff)

- src/ai (alone): 4586 collected, **4556 passed, 29 skipped, 1 pre-existing failure**
  (`test_timm_encoders.py::test_software_versions_reports_timm_and_safetensors` — timm/safetensors not
  installed; identical without this plan's diff)
- backend: 348 collected, **327 passed, 21 skipped, 0 failed**
- experiments: **628 passed, 39 skipped, 4 failed** — 3 pre-existing spike-constraints version drift
  (`torch-2.14.0`, `torchvision-0.29.0`, `pydantic-2.13.5` dist-metadata drift) + 1 pre-existing
  `test_spike_results_have_valid_envelope` unknown-schema for 12-11's committed
  `experiments/benchmarks/retrieval_real_smoke.json` (reproduced alone in 1.3 s; working tree at the
  time held only docs edits, so it pre-dates 12-12)
- Task 1 acceptance greps: module rows 6+6, env keys 5, freeze-gate in both files, manifest-cited
  `authorship_label` in ARCHITECTURE/TODO/AGENTS/DEV_GUIDE, hand-typed label 0 hits in docs

## Decisions Made

- ADR-54..56 numbering: next-free after this branch's ADR-53 and `origin/planning/v1-clinicgraphrag`'s
  ADR-48; ADR-25 stays reserved for Phase 14 (said in ADR-56 context and the Task 2 commit message)
- No τ ADR: the D-44 exception needs a decision_eligible `insufficient_evidence` majority; 12-11 shows
  0/114, so τ stays 0.40 with no bump and no ADR
- Gold-label prohibition enforced literally: the verbatim ai_assisted label was cut from the ADR-56
  draft mid-task, leaving the manifest citation plus the D-42 derivation rule

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Removed the hand-typed gold label from the ADR-56 draft**
- **Found during:** Task 2 (self-review against the plan prohibition: no hard-coded authorship label)
- **Issue:** the ADR-56 draft quoted the ai_assisted label verbatim instead of only citing the manifest
- **Fix:** replaced the quote with the manifest citation plus the D-42 clause-derivation rule
- **Files modified:** docs/DECISIONS.md
- **Verification:** `grep -rn "Drafted with AI assistance and reviewed" docs/ AGENTS.md` → 0 hits
- **Committed in:** 52bc264 (Task 2 commit)

---

**Total deviations:** 1 auto-fixed (1 Rule 1 bug).
**Impact on plan:** prohibition compliance; no scope creep (no code touched, no parameter changed).

## Issues Encountered

- `experiments/tests/test_benchmark_json_hygiene.py::test_spike_results_have_valid_envelope` fails with
  `retrieval_real_smoke.json: unknown schema`: the hygiene allowlist does not know 12-11's committed
  `retrieval-real-smoke/1.0` record. Pre-existing relative to 12-12 (introduced by 12-11's commit
  `986529e`; this plan's diff is docs-only). NOT fixed: allowlist changes belong to the hygiene owner.
  Recorded in TODO ("Suites green" line), AGENTS/DEV_GUIDE counts (as failed, not hidden) and STATE.
- The src/ai suite prints no final counts line on this host (same as 12-11): totals come from
  `--collect-only` (4586) minus the run log's 29 SKIPPED + 1 FAILED = 4556 passed.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Phase 12 is complete 12/12 (execution; verification deferred to another model per user choice):
  RET-01/RET-02/RET-04 at I,S, RET-03 at I,S,R-mechanics (no quality claim), RET-05 at I,S,R.
- Consumers unblocked: Phase 13 (`retrieval_signature` fold-in, `evidence_io` allowlist), Phase 14
  (`open_rag_index` + `evidence_io` round trip), Phase 17 (manifest label, unblinded report groups,
  retrieval-quality evaluation incl. τ tuning on dev).
- Open (not this plan): experiments hygiene allowlist for `retrieval-real-smoke/1.0`; Phase 12
  `verify-work` by another model.

## Self-Check: PASSED

- Key files exist: SUMMARY, ARCHITECTURE/DEV_GUIDE/DECISIONS/TODO/AGENTS edits, STATE/ROADMAP edits.
- Commits `a7a35e1`, `52bc264` are ancestors of HEAD (`git merge-base --is-ancestor`).
- Re-ran plan-level checks: `grep -c graphrag-rrf-1.0 docs/DECISIONS.md` = 2,
  `grep -c authorship_label docs/DECISIONS.md` = 2, both non-zero; no duplicate ADR numbers.

---
*Phase: 12-graphrag-retrieval*
*Completed: 2026-10-22*
