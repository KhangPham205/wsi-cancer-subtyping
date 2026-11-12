---
phase: 19-pathology-encoder-shared-context-mil-base
plan: 07
subsystem: docs
tags: [adr-76, pre-registration, phikon, kaggle, privacy, phase19]

# Dependency graph
requires:
  - phase: 19-pathology-encoder-shared-context-mil-base
    provides: 19-S1 draft header to mirror, 19-04 pins/acceptance record, K-02a sizing, 19-08 K-04 stride note
provides:
  - ".planning/PHASE-19-ADR-76.draft.md (Hung-signed-draft-awaiting-TV3, promotion only after ADR-74/75)"
  - ".planning/PHASE-19-S3-PRE-REG.draft.md (both-sign draft, Hung signed, TV3 line empty)"
affects: [19-06, 19-S3, phase20-mixers]

# Actuals (#2632)
actuals:
  tokens: 9200
  tasks: 2
  commits: 3
plan_head_before: 4ed38532628302f52ce1ac3480093ed963295bc2
plan_head_after: 4353c4d96cf43bad4f98b8c4a0a64ed5441696e4

# Tech tracking
tech-stack:
  added: []
  patterns: ["drafts stay in .planning/ until ADR-74/75 land (contiguity gate); agent never fills a teammate's signature"]

key-files:
  created:
    - .planning/PHASE-19-ADR-76.draft.md
    - .planning/PHASE-19-S3-PRE-REG.draft.md
  modified:
    - .planning/STATE.md
    - .planning/ROADMAP.md

key-decisions:
  - "Both drafts in English (no UNVERIFIED VI medical wording); S1-style header with verbatim promotion rule"
  - "Hung's line signed HungPham-VNU per S1 precedent and standing instruction; TV3's line empty, never filled by an agent"
  - "PFM-03/PRE-01 stay open: these are draft shares; 19-06 and the signed 19-S3 complete them"

patterns-established:
  - "ADR draft header: Status + promotion rule (verbatim copy only after prior ADRs land) + Drafted-by + How-to-sign with empty teammate line"

requirements-completed: [PFM-03, PRE-01]

# Coverage metadata (#1602)
coverage:
  - id: D1
    description: "ADR-76 draft with exact pins, licence block, Kaggle infra, privacy and TCGA-overlap caveat"
    requirement: PFM-03
    verification:
      - kind: other
        ref: "grep owkin-phikon-v2-nc + weights-sha256 present; 'ADR-76' absent from docs/DECISIONS.md"
        status: pass
    human_judgment: true
    rationale: "Draft adequacy and the licence/caveat wording need TV3's read and both signatures; automation only proves the pins are present, not that the text is right."
  - id: D2
    description: "19-S3 pre-registration draft with rules, variants, comparisons, selection, held-out and empty TV3 line"
    requirement: PRE-01
    verification:
      - kind: other
        ref: "grep Holm + 'thành viên 3' present; 'ADR-75' absent from docs/DECISIONS.md"
        status: pass
    human_judgment: true
    rationale: "Pre-registration binds future labelled runs; both humans must read and sign before it constrains anything. Automation only proves the sections exist."

# Metrics
duration: 5min
completed: 2026-11-12
status: complete
---

# Phase 19 Plan 07: ADR-76 draft + 19-S3 pre-registration draft Summary

**Hung's ADR-76 draft and the both-sign 19-S3 pre-registration draft, both in `.planning/`, with exact pins and empty TV3 lines.**

## Performance

- **Duration:** 5 min
- **Started:** 2026-11-12T23:53:24Z
- **Completed:** 2026-11-12T23:58:00Z
- **Tasks:** 2 completed (2 auto)
- **Files modified:** 4 (2 created drafts, STATE + ROADMAP)

## Accomplishments

- `.planning/PHASE-19-ADR-76.draft.md`: D1–D8 (Phikon-v2 choice + full pin set, Owkin non-commercial
  ShareAlike block with revision + both shas + 2026-11-10 acceptance, pinned Kaggle image + private
  datasets + K-02a sizing, privacy rules, TCGA PANCAN-XL overlap caveat for P1-vs-V4, R-numbers pointer to
  TV3's phase19 report, D10 hygiene + K-04 `patch_manifest.json` note). Hung-signed-draft-awaiting-TV3.
- `.planning/PHASE-19-S3-PRE-REG.draft.md`: R1–R7 (plan §5 rules, variants P1/P1-cls/P2/T1/T1-orig/M1+M
  ablations, 4 Holm comparisons, selection + wording rules, §0 defaults, §8 held-out condition,
  commit-before-first-labelled-pilot rule) plus the does-NOT-cover note and the two-signature block
  (Hung signed, TV3 empty).
- `docs/DECISIONS.md` untouched: no ADR-75/76 headings (contiguity gate holds); PFM-03/PRE-01 stay open.

## Task Commits

Each task was committed atomically:

1. **Task 1: ADR-76 draft (Hung's 19-06 share)** - `5a80ca7` (docs)
2. **Task 2: 19-S3 pre-registration draft (both-sign, Hung drafts)** - `4353c4d` (docs)

**Plan metadata:** this commit (docs: complete 19-07 plan, STATE + ROADMAP + SUMMARY).

## Files Created/Modified

- `.planning/PHASE-19-ADR-76.draft.md` - ADR-76 draft, D1–D8 + signatures (created)
- `.planning/PHASE-19-S3-PRE-REG.draft.md` - 19-S3 pre-registration draft, R1–R7 + signatures (created)
- `.planning/STATE.md` - stopped_at 19-07, plans 333/336, metrics row, 2 decision lines
- `.planning/ROADMAP.md` - 19-07 checked, phase 19 row 6/8

## Decisions Made

- Drafts in English, mirroring the S1 header (Status/promotion/Drafted-by/How-to-sign) — no VI medical
  wording, so no UNVERIFIED burden.
- Hung's signature line filled as HungPham-VNU (S1 precedent: author signs his draft; 2026-10-22 standing
  instruction, auto-approved); TV3's line left empty and never filled by an agent.
- PFM-03/PRE-01 copied from the plan frontmatter into `requirements-completed` but left unchecked in
  REQUIREMENTS.md — draft shares only; 19-06 and the signed 19-S3 complete them.

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

- Standing instruction (2026-10-22): "Every phase need my sign: use HungPham-VNU with auto approval" —
  both draft signature lines and the approval are signed HungPham-VNU per that instruction. This covers
  signatures only, never facts: pins/shas/acceptance record are quoted from `encoder_specs.py`,
  `phase19_dev_pins.yaml` and 19-04-SUMMARY (verified by grep); K-02a numbers from the plan; no Kaggle
  runs, equivalence evidence, or teammate signatures are fabricated.
- Full `src/ai` / backend suites not re-run: docs-only drafts under `.planning/` touch no code, and
  `test_docs_consistency.py` reads `docs/` only, never `.planning/`. Plan verification is the six grep
  asserts, all passing.
- Pre-existing untracked files (`rag-data.tgz`, BAO-CAO/HANDOFF drafts, `docs/bao-cao-*`, `docs/diagrams/`)
  left untouched and unstaged; only the four plan files were staged explicitly. No push performed.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for TV3's read-and-sign on both drafts (signature tables at the end of each file); after ADR-74/75
  land, ADR-76 promotes verbatim into `docs/DECISIONS.md`, and after both S3 signatures the 19-S3 rules
  bind the P1/P1-cls runs (TV3: 19-S2b, 19-05 — still gated on TV2's dev-only `summary_v1.json`).
- Ready for 19-06 (D10(a) equivalence evidence, Kaggle-gated; Task 2 human-action checkpoint).

## Self-Check: PASSED

- Both task verify commands exit 0 (6/6 grep asserts, re-run after commits).
- `git status --short` shows only the two drafts' commits plus pre-existing untracked files (none staged).
- Task commits `5a80ca7`, `4353c4d` are ancestors of HEAD; `docs/DECISIONS.md` has no ADR-75/76 heading.

---
*Phase: 19-pathology-encoder-shared-context-mil-base*
*Completed: 2026-11-12*
