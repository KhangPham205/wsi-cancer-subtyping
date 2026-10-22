---
phase: 11-knowledge-base-corpus-kg
plan: 32
subsystem: docs
tags: [docs, adrs, architecture, dev-guide, phase-report, honesty-levels, vietnamese]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg plan 11-31
    provides: real index idx_8cf237528cb333ff, REAL-VERIFIED corpus report, SC-3 proof, chunker 1.1.0
  - phase: 11-knowledge-base-corpus-kg plan 11-30
    provides: reviewed KG v1 (52 nodes, 81 active + 1 retired edges, reviewer HungPham-VNU)
  - phase: 11-knowledge-base-corpus-kg plan 11-29
    provides: 21 active sources at norm-1.1.0, student activation
provides:
  - navigation docs for the knowledge subsystem (ARCHITECTURE rows, DEV_GUIDE CLI reference, AGENTS.md map/counts)
  - five Phase 11 ADRs (ADR-49..53) recording every D-03 deviation and execution amendment
  - TODO.md Phase 11 honesty levels and the Vietnamese docs/phase11-report.md
affects: [Phase 12 retrieval hydration, Phase 13 generation grounding, Phase 14 assistant integration]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
# Same estimateTokens scale (chars/4 over the realized diff), never a harness token count.
actuals:
  tokens: 15816
  tasks: 3
  commits: 3
  plan_head_before: ac78e17445130ba202a3f65ac1a36fe6a06047ee
  plan_head_after: 22be71ecff24eba56a742744e13c366b1df92fa9

# Tech tracking
tech-stack:
  added: []
  patterns: [adr-numbering-max-of-both-branches, measured-suite-counts-in-docs]

key-files:
  created: [docs/phase11-report.md,
    .planning/phases/11-knowledge-base-corpus-kg/11-32-SUMMARY.md]
  modified: [docs/ARCHITECTURE.md, docs/DEV_GUIDE.md, docs/DECISIONS.md, docs/TODO.md, AGENTS.md]

key-decisions:
  - "Phase 11 ADRs numbered ADR-49..53: max(this branch ADR-45, teammate branch ADR-48) + 1, per the dispatch instruction; the plan's D-44 slot assumed only the ADR-25 skip"
  - "Suite counts in AGENTS.md/DEV_GUIDE.md are the 11-32 measured runs (ai 4539/29/1, backend 209/20, experiments 562/39/3, vitest 71), not carried-over numbers"
  - "Honesty levels follow the must_haves exactly: KB-01 I,S; KB-02/KB-03/KB-05 I,S,R; KB-04 and KG-01 I,S; KB-06 R; KG-02 R (81 edges in gate, no shortfall)"
  - "Delegated second approval stated as not independent in TODO.md and the phase report, matching the in-file honesty notes"

patterns-established:
  - "Docs-as-navigation: every CLI flag and env key copied from --help output and settings.py, never from memory"

requirements-completed: [KB-01, KB-06]

# Coverage metadata (#1602) — one entry per shipped deliverable.
coverage:
  - id: D1
    description: "ARCHITECTURE AI-package rows for wsi_ai.text.normalize and every wsi_ai.knowledge module (API-safe set marked) plus on-disk entries for knowledge/, data/knowledge/{raw,staging,normalized}/ and data/indexes/rag/"
    requirement: "KB-01"
    verification:
      - kind: other
        ref: "grep -q 'wsi_ai.knowledge' docs/ARCHITECTURE.md (exit 0)"
        status: pass
    human_judgment: false
  - id: D2
    description: "DEV_GUIDE knowledge CLI reference (sources/normalize/kg/index), env keys, rag-build install, manual acquisition, user-space Ollama and -m ollama live tests"
    requirement: "KB-06"
    verification:
      - kind: other
        ref: "grep -q 'WSI_KNOWLEDGE_DATA_DIR' docs/DEV_GUIDE.md (exit 0)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Five Phase 11 ADRs (ADR-49..53) covering the D-44 topics and embedded amendments (D-06 unexpected_content, lxml floor, EVS NCIt version, Ollama-host outcome, Q1 identity)"
    verification:
      - kind: other
        ref: "grep -q 'open_verified_index' + 'full_text_sha256' + 'unknown_heading_policy' docs/DECISIONS.md; grep -c '^## ADR-' 44 -> 49"
        status: pass
    human_judgment: false
  - id: D4
    description: "AGENTS.md Phase 11 status, knowledge map entries, measured suite counts and the never-at-app-runtime rule (other phases' entries untouched)"
    verification:
      - kind: other
        ref: "grep -q 'knowledge/' AGENTS.md + error_code gpu_busy sentence intact (exit 0)"
        status: pass
    human_judgment: false
  - id: D5
    description: "TODO.md Phase 11 section with per-requirement honesty levels and Vietnamese docs/phase11-report.md (counts/ids only, links the corpus report)"
    requirement: "KB-06"
    verification:
      - kind: other
        ref: "test -s docs/phase11-report.md + corpus-report link + KB-06 in TODO (exit 0)"
        status: pass
    human_judgment: true
    rationale: "Vietnamese faithfulness to the English evidence and the honesty-level wording are judgment calls no test asserts"

# Metrics
duration: ~50min wall (≈30 min foreground suite runs)
completed: 2026-10-20
status: complete
---

# Phase 11 Plan 32: Documentation Close-out Summary

**Phase 11 closed in docs: ARCHITECTURE/DEV_GUIDE/AGENTS.md describe the knowledge subsystem as built, ADR-49..53 record every deviation, TODO.md pins per-requirement honesty levels, and the Vietnamese phase report summarises corpus/KG/index with counts only.**

## Performance

- **Duration:** ~50 min wall-clock (≈30 min foreground suite runs: src/ai ~6 min, backend ~2 min, experiments 11 min ×2, vitest seconds)
- **Started:** 2026-10-20T06:05:00Z (approx; suite junit timestamp 06:19Z)
- **Completed:** 2026-10-20T06:51:53Z
- **Tasks:** 3
- **Files modified:** 6 (3 task commits, no deletions)

## Accomplishments

- Task 1 (`d7842f2`): ARCHITECTURE AI-package rows for `text/normalize` + all 21 `wsi_ai.knowledge`
  modules (API-safe ★ set marked) and on-disk entries for `knowledge/`, `data/knowledge/{raw,staging,normalized}/`,
  `data/indexes/rag/` (idx_*/, .tmp-*, .lock-*, active.json) and the committed corpus report; DEV_GUIDE
  knowledge-CLI reference with all env keys, `rag-build` install, manual acquisition, user-space Ollama and
  `-m ollama` tests; AGENTS.md Phase 11 status, map entries, measured counts, never-at-runtime rule, CLI block.
- Task 2 (`a80cba9`): ADR-49 (registry/governance/lock/guards/fixtures + Q4 `unexpected_content`),
  ADR-50 (normalisation/dosage/quarantine + lxml floor + norm-1.1.0), ADR-51 (chunker/payload + D-03
  deviations + rule-8), ADR-52 (evidence-quoted KG + alias collisions + EVS version + KGS no-shortfall),
  ADR-53 (immutable index + Q1 identity + R-46 staged-vs-public + single exception owner + Ollama outcome).
- Task 3 (`22be71e`): TODO.md Phase 11 section (per-plan shipments, KB/KG levels, suite counts, open items) and
  `docs/phase11-report.md` in Vietnamese (scope, licences, EN/VI 0.9815/0.0185 with caveat, dosage counts,
  270 chunks, KG 52/81, index identity/audits/activation, SC-1..SC-4, delegation non-independence, Q-D/Q-F opens).

## Task Commits

Each task was committed atomically:

1. **Task 1: ARCHITECTURE, DEV_GUIDE and AGENTS.md updates** - `d7842f2` (docs)
2. **Task 2: The five Phase 11 ADRs** - `a80cba9` (docs)
3. **Task 3: TODO honesty levels and the Vietnamese phase report** - `22be71e` (docs)

**Plan metadata:** this SUMMARY + STATE/ROADMAP/REQUIREMENTS update (docs commit follows).

## Files Created/Modified

- `docs/ARCHITECTURE.md` - AI-package knowledge rows + on-disk knowledge/index entries (Task 1)
- `docs/DEV_GUIDE.md` - knowledge CLI/env/install/acquisition/Ollama reference + re-measured counts (Task 1)
- `AGENTS.md` - Phase 11 status, map, measured counts, runtime rule, CLI block (Task 1)
- `docs/DECISIONS.md` - ADR-49..53 (Task 2)
- `docs/TODO.md` - Phase 11 section with honesty levels (Task 3)
- `docs/phase11-report.md` - Vietnamese phase report, created (Task 3)

## Decisions Made

- ADR numbers ADR-49..53 = max(branch ADR-45, teammate-branch ADR-48) + 1, per the dispatch instruction
  (teammate's `origin/planning/v1-clinicgraphrag` holds ADR-43..48 with different content at 43..45 — a
  pre-existing cross-branch collision, left untouched; ADR-25 stays reserved for Phase 14 on both).
- Suite counts are the runs measured in this plan (junit-verified: ai 4569 total → 4539 passed/29 skipped/
  1 pre-existing timm failure; backend 209 passed/20 skipped; experiments 604 total → 562 passed/39 skipped/
  3 pre-existing spike-constraints drift on torch/torchvision/pydantic; vitest 71). Previous
  "229 passed" (backend) and "604 passed" (experiments) lines were collected-total imprecisions — corrected.
- Honesty levels exactly as the must_haves: KB-01 I,S; KB-02/KB-03/KB-05 I,S,R; KB-04 I,S; KB-06 R; KG-01 I,S;
  KG-02 R (81 active edges inside 80–140, no `## KG shortfall` needed, rule KGS).
- Delegation non-independence stated in TODO.md and the phase report, matching the 11-28 in-file honesty notes.

## Deviations from Plan

### Directed Adjustments

**1. [Directive - ADR numbering] ADR-49..53 instead of the plan's assumed local-next slot**
- **Found during:** Task 2 (number allocation)
- **Issue:** the plan text assumed N = local highest + 1 (skipping only ADR-25); the teammate branch
  `origin/planning/v1-clinicgraphrag` (fetched first) already holds ADR-43..48, so local-next numbers would
  collide on merge.
- **Fix:** numbered after the maximum of both branches (49..53) per the dispatch instruction; each ADR's Status
  line records the renumber and the reason.
- **Files modified:** docs/DECISIONS.md
- **Verification:** `grep -c '^## ADR-'` 44 → 49; `git show origin/planning/v1-clinicgraphrag:docs/DECISIONS.md` max ADR-48
- **Committed in:** a80cba9 (Task 2 commit)

---

**Total deviations:** 1 directed (ADR numbering, per dispatch instruction — not an auto-fix).
**Impact on plan:** numbering only; all five D-44 topics and amendments covered as specified. No scope creep
(no code, no installs, no downloads; `.planning/milestone.lock` untouched).

## Issues Encountered

- The plan's Task 1 `<verify>` (`grep -q "wsi_ai.knowledge" docs/ARCHITECTURE.md`) initially failed: the new
  table rows used the short `knowledge/*.py` form. Fixed with one summary sentence naming `wsi_ai.knowledge`
  (plus `wsi_ai.text.normalize`) before Task 1 commit — docs-only, no deviation.
- A DEV_GUIDE draft line referenced knowledge runbook rows in `docs/dataset-tcga-nsclc.md`; that file has no
  such rows, so the reference was corrected to `knowledge/README.md` before commit.
- Full-suite runs: only the three known pre-existing failures (timm/safetensors 1; spike-constraints drift 3);
  the intermittent `test_gdc_test_doubles` flake and `test_dual_path` wall-clock tests did not fail.
  Backend total is 229 collected (209 passed + 20 skipped); experiments total is 604 collected
  (562 passed + 39 skipped + 3 failed).

## Threat Flags

| Flag | File | Description |
|------|------|-------------|
| honesty: levels-not-rounded | docs/TODO.md, docs/phase11-report.md | Every KB/KG level matches SUMMARY evidence (T-11-93); KG-02 R only because 81 edges sit in-gate with no shortfall |
| disclosure: counts-only | docs/phase11-report.md | Counts and ids only; chunk text never quoted; links the metadata-only corpus report (T-11-94) |

T-11-SC holds: nothing installed, nothing downloaded (Ollama install was 11-31's, under its own approval).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Phase 11 ends 32/32 with this plan: KB-01 and KB-06 become ready via the shared-ID gate (`ready-ids`
  releases both — every declaring sibling has a SUMMARY); mark-complete runs in the metadata commit.
- Phase 12 can hydrate Qdrant from `idx_8cf237528cb333ff` via `open_verified_index`; its Qdrant ADR amends ADR-53.
- Phase 13 grounds generation on this corpus; VI strings stay UNVERIFIED (Q-F); BYT Q-D still pending.
- `.planning/milestone.lock` left out of every commit per the dispatch instruction.

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-20*

## Self-Check: PASSED

- FOUND: all six files on disk (`docs/ARCHITECTURE.md`, `docs/DEV_GUIDE.md`, `docs/DECISIONS.md`,
  `docs/TODO.md`, `docs/phase11-report.md`, `AGENTS.md`).
- FOUND: commits `d7842f2`, `a80cba9`, `22be71e` — all ancestors of HEAD; `git show --diff-filter=D` empty on all three.
- Plan `<verification>`: the three task verify commands all exit 0 (re-run post-commit).
- Measured commits from ledger: 3 production commits (`ac78e17..22be71e`); no uncommitted changes in scope.
- Task acceptance: AGENTS.md counts equal the measured runs (ai 4539/29/1, backend 209/20, exp 562/39/3,
  vitest 71); ADR count 44 → 49; every KB/KG requirement in TODO.md with an evidenced level.
