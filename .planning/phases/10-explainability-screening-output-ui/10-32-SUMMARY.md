---
phase: 10-explainability-screening-output-ui
plan: 32
subsystem: docs
tags: [docs, adr, architecture, dev-guide, agents-md, todo, phase-10]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "The Phase 10 code and its SUMMARY files (10-01, 10-02, 10-04..10-29, 10-31) that the documents describe; routes, modules, harness, seeder, i18n and the attention-check CLI"
provides:
  - "docs/ARCHITECTURE.md: Phase 10 section with every route (parameters, ETag family, Cache-Control, error codes), the fresh-first data flow, the render caches, the wsi_ai and backend modules and the frontend i18n, screening and tabs structure"
  - "docs/DEV_GUIDE.md: WSI_EXPLAIN_CACHE_BYTES and WSI_API_PROXY_TARGET, seed_e2e_fixture.py, the two-backend Playwright projects, i18n rules, the XR-11 confidence-display contract, the heatmap-caption rule, the dev-only attention-check CLI, the real-data check and the tile-latency gate, measured test counts"
  - "docs/DECISIONS.md: ADR-43 (1 px/cell heatmap), ADR-44 (safety texts v0 and typed i18n), ADR-45 (attention sanity-check protocol and wording)"
  - "docs/TODO.md Phase 10 section with open items; AGENTS.md repo map, conventions, commands and measured counts"
affects: [10-03, 10-30, 13-01, 14-02, 14-03, 15-03, 16-02]

actuals:
  tokens: 13800
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Docs describe each route once, in the ARCHITECTURE Phase 10 table; DEV_GUIDE links to it instead of repeating it"
    - "Test counts are always re-measured at the plan that writes them (src/ai run alone), never copied from an older document"

key-files:
  created: []
  modified:
    - docs/ARCHITECTURE.md
    - docs/DEV_GUIDE.md
    - docs/DECISIONS.md
    - docs/TODO.md
    - AGENTS.md

key-decisions:
  - "ADR numbers taken: ADR-43 (1 px/cell heatmap), ADR-44 (safety texts v0 and typed i18n), ADR-45 (attention sanity-check protocol); highest earlier ADR was ADR-42, ADR-25 stays reserved for Phase 14"
  - "TODO records success criterion 2 (30,000-cell frame time and tile latency) as an open item with no status, because no timed run exists yet (10-30 owns it); it does not claim MET or NOT MET"
  - "The V4 contribution-layer addendum is listed as pending but actionable: its prerequisites 09-02 and 09-03 are done"
  - "AGENTS.md and DEV_GUIDE test counts were re-measured and written now (the plan text said to leave AGENTS.md counts to 10-03; the orchestrator note asked for measured numbers, and the stale 208/1728/599/35/1 figures were wrong)"

patterns-established:
  - "One doc statement per cross-phase contract, written so the executable grep joins lines, drops backticks and collapses spaces (XR-11 sentence)"

requirements-completed: [XAI-01, XAI-02, XAI-03, XAI-04, XAI-05, XAI-06]

coverage:
  - id: D1
    description: "ARCHITECTURE documents every Phase 10 route with status codes and caching, the wsi_ai.visualization and wsi_ai.generation (texts only) modules, and the frontend i18n, features/screening and tabs structure"
    requirement: "XAI-04"
    verification:
      - kind: other
        ref: "grep -q 'attention/summary' docs/ARCHITECTURE.md && grep -q 'assistant/safety-texts' docs/ARCHITECTURE.md (both succeed)"
        status: pass
    human_judgment: false
  - id: D2
    description: "DEV_GUIDE documents WSI_EXPLAIN_CACHE_BYTES, the clean and seeded Playwright projects, seed_e2e_fixture.py, the i18n rules, the heatmap-caption rule, the dev-only attention-check CLI and the XR-11 confidence-display contract sentence"
    requirement: "XAI-05"
    verification:
      - kind: other
        ref: "grep -q WSI_EXPLAIN_CACHE_BYTES / seed_e2e_fixture.py docs/DEV_GUIDE.md; the tr/grep -cF XR-11 check prints 1"
        status: pass
    human_judgment: false
  - id: D3
    description: "Three ADRs with the next free numbers (43, 44, 45; never 25) whose headings contain '1 px/cell', 'Safety texts v0' and 'Attention sanity-check', and the text 'association, not localisation'"
    requirement: "XAI-06"
    verification:
      - kind: other
        ref: "grep -E '^## ADR-[0-9]+: .*1 px/cell' etc. docs/DECISIONS.md (all succeed)"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_repo_hygiene.py; src/ai/tests/test_datasets_docs.py (both pass)"
        status: pass
    human_judgment: false
  - id: D4
    description: "No barcode, slide file name or internal id in the new text, and no retyped acknowledgement or citation"
    requirement: "XAI-04"
    verification:
      - kind: other
        ref: "grep -cE 'TCGA-[A-Z0-9]{2}-' on the five files prints 0 for each; test_datasets_docs.py passes"
        status: pass
    human_judgment: false
  - id: D5
    description: "TODO and AGENTS.md reflect Phase 10 (repo map, commands, open items) with re-measured test counts"
    verification:
      - kind: other
        ref: "src/ai alone 1799 passed + 1 skipped; backend 316; experiments 648; vitest 328; tsc clean; vite build ok; playwright 19 passed"
        status: pass
    human_judgment: false
  - id: D6
    description: "Readability and completeness of the prose for a developer arriving at Phase 13-16"
    verification: []
    human_judgment: true
    rationale: "Whether the docs are the clearest navigation aid is a reader judgment no test asserts"

duration: 25min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 32: Phase 10 documentation and ADRs Summary

**ARCHITECTURE, DEV_GUIDE, DECISIONS (ADR-43 heatmap rendering, ADR-44 safety texts and typed i18n, ADR-45 attention sanity checks and wording), TODO and AGENTS.md now describe every Phase 10 route, module, harness rule and open item, with test counts re-measured instead of copied.**

## Performance

- **Duration:** about 25 min (the start time was not captured at spawn; estimated from the first read; the suite measurements ran in the background, about 27 min of wall time overlapped with the writing)
- **Completed:** 2026-10-19T16:13Z
- **Tasks:** 2 (1 tracer, 1 auto)
- **Files modified:** 5 (all docs; 529 insertions, 18 deletions)

## Accomplishments

- **ARCHITECTURE** gained a "Phase 10: explainability and the Screening tab" section: a route table (query parameters, `hm1-`/`sc1-`/`mc1-`/`st1-` ETags, Cache-Control), a status and error-code table (`inference_not_found`, `model_unavailable`, `patch_not_found`, `model_card_not_found`, `stale_inference`, `heatmap_unavailable` with its six reasons, `model_card_invalid`, `invalid_heatmap_params`), the fresh-first data flow, the render-cache and slide-lock notes, and the frontend tabs, state matrix, heatmap layer and i18n. Component, module, API-table, on-disk and cache-strategy tables each gained their Phase 10 rows.
- **DEV_GUIDE** gained the two settings (`WSI_EXPLAIN_CACHE_BYTES`, `WSI_API_PROXY_TARGET`), a Phase 10 section (seeder, clean and seeded Playwright projects with ports, i18n rules, the XR-11 confidence-display contract sentence, the heatmap-caption rule, the dev-only attention-check CLI with exit codes and run directory, the real-data test and the tile-latency gate), and a corrected Testing block.
- **DECISIONS** gained ADR-43, ADR-44 and ADR-45 in the ADR-38/39 format (Status, Context, Decision, Consequences, Alternatives, Revisit if).
- **TODO** gained a Phase 10 section; **AGENTS.md** gained the repo-map entries, a conventions bullet, the new commands and the measured counts.

## Task Commits

1. **Task 1 (tracer): ARCHITECTURE and DEV_GUIDE describe the Phase 10 routes, modules, harness and rules** - `2643edd` (docs)
2. **Task 2: Three ADRs, TODO and AGENTS.md** - `956f78a` (docs)

**Plan metadata:** the docs(10-32) commit that follows this file.

### Tracer gate

Ran in its AUTONOMOUS form per the user decision of 2026-10-19: after committing Task 1 (`2643edd`) the tracer `<verify>` (the four greps and the XR-11 joined-lines check) was re-run end to end and passed, then Task 2 started ("Tracer verified end-to-end - expanding"). No human checkpoint was returned.

## ADR numbers taken

| ADR | Title (short) | Implements |
|-----|---------------|------------|
| ADR-43 | Server-rendered 1 px/cell heatmap PNG drawn into the overlay canvas; keyed DOM overlays; `update-viewport` redraw with `current = true`; why `max-age=3600` on images is safe | XAI-01, XAI-03 |
| ADR-44 | Safety texts v0 behind a backend-owned route and an in-house typed i18n; scope text from the safety texts, not the card; VI UNVERIFIED until reviewed | XAI-04, XAI-05 |
| ADR-45 | Attention sanity-check protocol, "association, not localisation" wording on every heatmap surface, no confidence bands without model-card thresholds | XAI-06, XAI-03, XAI-04 |

The highest earlier ADR was ADR-42 (Phase 9, already landed), so the numbers are 43 to 45; none is 25.

## Measured test counts (written into DEV_GUIDE, AGENTS.md and TODO)

| Suite | Measured 2026-10-19 | Notes |
|-------|---------------------|-------|
| `src/ai` (run alone) | 1799 passed, 1 skipped (1800 collected) | the skip is `test_filelock.py:133`; the load-sensitive timing tests passed, so no re-run was needed |
| `src/backend` | 316 passed, 0 skipped | 10-01 reported 315; one test was added by a later plan |
| `experiments` | 648 passed | 12 min 45 s |
| vitest | 328 passed in 20 files | the stale "16 passed" DEV_GUIDE line (research F12) is corrected |
| `tsc --noEmit`, `vite build` | clean, ok | |
| Playwright | 19 passed (2 clean + 17 seeded) | ports 8000, 8001, 4173, 4174 free before and after; no leftover temp roots |

## Files Created/Modified

- `docs/ARCHITECTURE.md` - header, diagram, component tables, new Phase 10 section, API contracts, on-disk and cache rows
- `docs/DEV_GUIDE.md` - settings rows, Phase 10 developer section, corrected Testing block
- `docs/DECISIONS.md` - ADR-43, ADR-44, ADR-45 before "Not yet decided"
- `docs/TODO.md` - Phase 10 section with open items
- `AGENTS.md` - roadmap line, repo map, conventions bullet, commands, counts

## Decisions Made

See `key-decisions`. In short: ADR numbers 43 to 45; criterion 2 recorded as an open item without a status; the V4 addendum listed as pending but actionable; counts re-measured and written now.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Stale test counts in AGENTS.md written now, not left to 10-03**
- **Found during:** Task 2
- **Issue:** The plan text says to leave AGENTS.md test counts to 10-03, but AGENTS.md still stated 208 backend, 1728 ai, 599 experiments, 35 vitest and 1 Playwright test, which are wrong today, and the orchestrator note for this plan asked for re-measured numbers. 10-01 had already flagged the drift.
- **Fix:** Re-measured every suite (src/ai alone) and wrote the numbers into AGENTS.md, DEV_GUIDE and TODO. 10-03 can overwrite them with its own measure at phase exit.
- **Files modified:** `AGENTS.md`, `docs/DEV_GUIDE.md`, `docs/TODO.md`
- **Verification:** the measured runs listed above.
- **Committed in:** `956f78a` (AGENTS.md, TODO), `2643edd` (DEV_GUIDE)

---

**Total deviations:** 1 auto-fixed (Rule 1, documentation accuracy)
**Impact on plan:** none beyond the larger counts edit; no code or fixture file changed (both commits list only docs and AGENTS.md).

## Issues Encountered

None. The `src/ai` run printed no summary line (the repo's `addopts` already carries `-q`), so the passed and skipped counts were taken from the progress characters (1799 dots, 1 `s`) with exit 0.

## Known Stubs

None. One statement is deliberately forward-looking and honest: the DEV_GUIDE harness table notes that `heatmap-perf.spec.ts` is matched by the `seeded` project but lands with 10-30 (the file does not exist yet).

## Threat Flags

None. Docs only; T-10-32-01 (information disclosure through committed text) is mitigated: `grep -cE 'TCGA-[A-Z0-9]{2}-'` prints 0 on all five files, the new text carries no slide file name or internal id, the acknowledgement and citation are referenced by constant and never retyped, and `test_repo_hygiene.py` and `test_datasets_docs.py` pass.

## User Setup Required

**User action, optional but recommended: add these lines to `.env.example`** (agents are blocked from editing that file by a deny rule):

```
WSI_EXPLAIN_CACHE_BYTES=67108864
WSI_API_PROXY_TARGET=http://localhost:8000
```

Both have working defaults, so nothing fails until it is done. The first is a backend setting (10-14); the second is read only by `src/frontend/vite.config.ts` (10-28). Both are documented in `docs/DEV_GUIDE.md`.

## Next Phase Readiness

- Phases 13 to 16 can find the Phase 10 contracts from the docs: route table, error codes, safety-texts keys, `assistantSlot`, the seeder, the import guard, the caption rule and the confidence-display fixture contract.
- Still open and recorded in `docs/TODO.md`: success criterion 2 (no timed run yet; 10-30), the real-slide UAT (10-03), the V4 `contribution:*` addendum, the VI review (Phase 15), attention checks on a real model.
- No blockers.

## Self-Check: PASSED

- Modified files exist: `docs/ARCHITECTURE.md`, `docs/DEV_GUIDE.md`, `docs/DECISIONS.md`, `docs/TODO.md`, `AGENTS.md` (FOUND).
- Commits exist: `2643edd`, `956f78a` (FOUND); `git show --name-only` of each lists only docs and AGENTS.md.
- Acceptance greps: the four route and setting greps succeed; the XR-11 joined-lines check prints 1; the three ADR heading greps and "association, not localisation" succeed; `TCGA-XX-` pattern count is 0 on every file.
- Plan-level verification: `tests/test_repo_hygiene.py` and `tests/test_datasets_docs.py` pass.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
