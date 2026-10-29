---
phase: 18-hardening-packaging-final-documentation
plan: 26
subsystem: docs
tags: [docs, adr, decisions, d-36, d-37, d-38, user-decision-5, f-6]

requires:
  - phase: 18-25
    provides: the DEV_GUIDE and the shared helpers of test_docs_consistency.py
  - phase: 17-04
    provides: ADR-65..ADR-70 (dev-only closure), so the next free numbers were 71 and 72
  - phase: 18-21
    provides: release_v1.yaml and wsi_ai.release, which ADR-72 documents
  - phase: 18-27
    provides: the demo block of release_v1.yaml
provides:
  - "ADR-71 v1 packaging and deployment target"
  - "ADR-72 Post-evaluation change policy (release freeze)"
  - "R-01..R-52 traceability table in docs/DECISIONS.md (46 rows to ADRs, 6 SUMMARY only)"
  - "The former 'Not yet decided' list rewritten as resolved or deferred"
  - "test_adr_numbers_unique_and_contiguous and test_adr_references_resolve"
affects: [18-28, 18-29, 18-34 (cite ADR-71 and ADR-72)]

actuals:
  tokens: 5500   # chars/4 over the realized diff 8156356..fdfed57 (22098 chars)
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "the ADR log is guarded by two torch-free tests reading docs only (never .planning/)"

key-files:
  created: []
  modified:
    - docs/DECISIONS.md
    - src/backend/tests/test_docs_consistency.py

key-decisions:
  - "ADR-A is ADR-71 and ADR-B is ADR-72 (max existing 70, plus 1 and plus 2), as expected"
  - "R-23, R-33, R-37, R-40, R-51 and R-52 are 'SUMMARY only' with a reason; no ADR was invented for them"
  - "The 'Not yet decided' heading was renamed 'Previously undecided: resolved or deferred' because nothing in it is undecided any more; no document or test referenced the old heading"

requirements-completed: [DOC-02]

coverage:
  - id: D1
    description: "The ADR log is unique and contiguous (ADR-1..ADR-72) and every ADR-N cited in docs/*.md, README.md, AGENTS.md and experiments/README.md has a heading"
    requirement: DOC-02
    verification:
      - kind: unit
        ref: "src/backend/tests/test_docs_consistency.py#test_adr_numbers_unique_and_contiguous"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_docs_consistency.py#test_adr_references_resolve"
        status: pass
    human_judgment: false
  - id: D2
    description: "ADR-71 and ADR-72 exist in the house format and match what shipped (bootstrap.sh, constraints file, run_demo.sh, release_v1.yaml, release check and freeze, demo block)"
    requirement: DOC-02
    verification:
      - kind: other
        ref: "grep for the two ADR titles in docs/DECISIONS.md (the plan's verify chain)"
        status: pass
    human_judgment: true
    rationale: "Whether the prose matches the shipped scripts and manifest is a reading judgment; the tests only guard numbering and references"
  - id: D3
    description: "R-01..R-52 traceability table with exactly one row per R-id; every ADR number in it resolves to a heading"
    requirement: DOC-02
    verification:
      - kind: other
        ref: "the plan's regex check: 52 rows, set equals R-01..R-52 (python -c in the plan verify)"
        status: pass
    human_judgment: true
    rationale: "Which ADR implements which R-id is a mapping judgment; only row presence and ADR existence are checked"
  - id: D4
    description: "'Not yet decided' rewritten: foundation encoder deferred to V2-01, evaluation protocol resolved, deployment resolved by ADR-71"
    requirement: DOC-02
    verification: []
    human_judgment: true
    rationale: "Prose resolution of three open items; no test asserts its content"

duration: 12 min
completed: 2026-10-29
status: complete
---

# Phase 18 Plan 26: ADR audit, ADR-71, ADR-72 and the R-xx traceability table Summary

**ADR-71 (v1 packaging and deployment target) and ADR-72 (post-evaluation change policy, release freeze) appended after ADR-70, with an R-01..R-52 to ADR table (46 mapped, 6 "SUMMARY only") and two tests that keep the ADR log contiguous and its references resolvable.**

## Performance

- **Duration:** 12 min
- **Started:** 2026-10-29T03:38Z
- **Completed:** 2026-10-29T03:50Z
- **Tasks:** 2
- **Files modified:** 2

## Accomplishments

- **ADR audit (nothing to fix).** `docs/DECISIONS.md` held ADR-1..ADR-70, unique and contiguous, with ADR-25 (Phase 14) and ADR-63..ADR-70 (Phase 17) present. No document cited a missing ADR, no placeholder such as ADR-A or ADR-B existed, and every existing ADR carried an Accepted status. No existing ADR was edited or renumbered. The only edit to existing text is the rename of the last section heading (below).
- **ADR-71** records the shipped packaging: a single-user local Linux workstation with one Python 3.12 venv, `scripts/bootstrap.sh` (real Python 3.12 or `--python`, constraints install, `doctor.py --scope install`), `requirements/constraints-linux-py312.txt` (105 pins frozen from the main venv; a clean-venv install is unproven and owned by 18-01), `scripts/run_demo.sh` (the `doctor --scope runtime` gate, API on 127.0.0.1:8000, UI on 127.0.0.1:4173, `npx --no-install`), no authentication, and Ollama cited from ADR-28. It cites 18-14, 18-20 and 18-27 and says plainly that the clean-clone reproduction (18-15/16/31) is deferred and no result from it is claimed.
- **ADR-72** records the release freeze as built in 18-21: allowed and forbidden changes, `release_v1.yaml` (114 files over 47 patterns, tree sha256 beginning `8cfad94a`, two history entries: the initial freeze and the D-17 `engine.py` ruff exemption), `release check` with its three checks (check 2 needs a reachable Ollama), `release freeze --reason`, the D-04 evidence kinds (no equivalence file exists because no runtime fix was made), and the 18-27 demo block (roles plus `slide_ids_sha256`). Per the de-scope it records the `gold.py` U-7 decision as deferred (18-19, with 18-17/18/33, deferred 2026-10-28; `gold.py` unchanged, a v2 item) and cites no `phase18_perf_v1.json` or profiling artefact. Its caveat paragraph keeps the Phase 17 limits: development-split numbers, AI/script labels (ADR-64), held-out 17-41..17-48 deferred, RAG and safety test locks at 0.
- **Traceability table:** 52 rows, one per R-id. 46 rows name ADR numbers (every number resolves to a heading, checked by script); 6 rows are "SUMMARY only" with a reason: R-23 (honesty-level labelling rule), R-33 (pytest marker convention), R-37 (GSD planning rule), R-40 (test isolation fixtures), R-51 (offline reproduction, deferred with 18-15/16/31, so none is claimed) and R-52 (a list of small details owned by their own ADRs).
- **Resolved section:** the three early open items are now resolved or deferred (foundation encoder to V2-01, evaluation protocol to ADR-33/36/57 plus the ADR-65 harness, deployment to ADR-71).
- **Tests:** `test_adr_numbers_unique_and_contiguous` (names a missing number and its owning plan) and `test_adr_references_resolve` were added to `test_docs_consistency.py` and its module docstring.

## Task Commits

1. **Task 1: ADR tests, then ADR-A and ADR-B** - `27ab12b` (docs)
2. **Task 2: R-01..R-52 traceability table and the resolved section** - `fdfed57` (docs)

**Plan metadata:** the docs commit carrying this SUMMARY (STATE.md, ROADMAP.md and REQUIREMENTS.md are left to the orchestrator).

## Files Created/Modified

- `docs/DECISIONS.md` - ADR-71, ADR-72, the resolved section and the R-01..R-52 table
- `src/backend/tests/test_docs_consistency.py` - the two ADR tests and their helpers (`adr_numbers`, `ADR_OWNERS`)

## ADR numbers for 18-28, 18-29 and 18-34

- ADR-A = **ADR-71** "v1 packaging and deployment target"
- ADR-B = **ADR-72** "Post-evaluation change policy (release freeze)"

## Verification

- Plan verify, Task 1 and Task 2 chains: pass (`-k adr` 2 passed; whole `test_docs_consistency.py` 11 passed; the table regex check passed with 52 rows).
- Tests are torch-free and read only `docs/*.md`, `README.md`, `AGENTS.md`, `experiments/README.md` and the code they compare with.
- Full backend suite (detached, junit in the session scratchpad): tests=903, failures=0, errors=0, skipped=13, that is 890 passed and 13 skipped against the baseline of 888 passed and 13 skipped (+2 new tests).
- Scan of `docs/DECISIONS.md` for absolute host paths, TCGA barcodes and slide ids: none.

## Decisions Made

- ADR-A and ADR-B took ADR-71 and ADR-72 (max existing heading 70).
- Six R-ids are "SUMMARY only"; no ADR was invented for them.
- The final section was renamed from "Not yet decided" to "Previously undecided: resolved or deferred".

## Deviations from Plan

None - plan executed exactly as written. (The task-1 tracer stop was waived by the user's instruction to run de-scoped Phase 18 straight through; the verify chain was still run before each commit.)

## Issues Encountered

None.

## User Setup Required

None - no external service configuration required.

## Known Stubs

None.

## Next Phase Readiness

- 18-28, 18-29 and 18-34 can cite ADR-71 and ADR-72.
- ADR-71 and ADR-72 describe the clean-venv install and the clean-clone reproduction as unproven or deferred; if 18-01 or the reproduction plans later run, ADR-71's Revisit line applies.

## Self-Check: PASSED

- `docs/DECISIONS.md` and `src/backend/tests/test_docs_consistency.py` exist and contain the changes.
- Commits `27ab12b` and `fdfed57` exist on `planning/v1-clinicgraphrag`.
- All acceptance criteria re-run: the Task 1 chain exits 0, the Task 2 chain exits 0.

---
*Phase: 18-hardening-packaging-final-documentation*
*Completed: 2026-10-29*
