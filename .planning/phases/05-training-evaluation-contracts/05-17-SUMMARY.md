---
phase: 05-training-evaluation-contracts
plan: 17
subsystem: docs
tags: [docs, adr, test-counts, traceability, honesty-levels]
requires:
  - phase: 05-training-evaluation-contracts
    provides: "05-01..05-15 contracts and suites; 05-16 RUN-01 live evidence (experiments/benchmarks/gpu_lease_live.json)"
provides:
  - "Measured suite counts in AGENTS.md and docs/DEV_GUIDE.md plus the two new conventions (WSI_* paths, every GPU consumer holds the lease)"
  - "ADR-32, ADR-33, ADR-34 in docs/DECISIONS.md (Phase 5 section, no ADR-25)"
  - "docs/ARCHITECTURE.md modules and on-disk state for Phase 5"
  - "DEV_GUIDE Paths and environment, GPU arbitration and Held-out test lock sections with the shared exit-code table"
  - "docs/TODO.md Phase 5 section and REQUIREMENTS.md Phase 5 traceability at the achieved levels"
  - "experiments/README.md train_mil keys, flags, exit codes, same-seed note and live-check command"
affects: [06-cohort-data, 07-baseline-protocol, 09-fusion, 14-assistant-runtime, 16-final-evaluation, 18-report]
actuals:
  tokens: 7000
  tasks: 3
  commits: 3
tech-stack:
  added: []
  patterns: ["documentation levels derived from committed evidence (RUN-01 R only from the committed live JSON)", "counts measured in one end-to-end run, never recalled"]
key-files:
  created: []
  modified:
    - AGENTS.md
    - docs/DEV_GUIDE.md
    - docs/DECISIONS.md
    - docs/ARCHITECTURE.md
    - docs/TODO.md
    - experiments/README.md
    - .planning/REQUIREMENTS.md
key-decisions:
  - "ADR numbers taken at landing: the highest existing heading was ADR-31, so Phase 5 uses ADR-32, ADR-33 and ADR-34 (ADR-25 stays reserved for Phase 14)"
  - "RUN-01 recorded at I,S,R (REAL-VERIFIED) citing experiments/benchmarks/gpu_lease_live.json, with the partial-VRAM-residency caveat carried into ADR-34 and TODO"
  - "Every other Phase 5 requirement recorded exactly at its achieved level: CV-01..03, CTR-01..04, TRN-01, EVL-01, EVL-02 as I,S; EVL-03 as I"
  - "The EVL traceability row was split in two (EVL-01, EVL-02 as I,S; EVL-03 as I) so the two levels are not blurred"
requirements-completed: [CV-01, CV-02, CV-03, CTR-01, CTR-02, CTR-03, CTR-04, TRN-01, EVL-01, EVL-02, EVL-03, RUN-01]
coverage:
  - id: D1
    description: "All five suites green with measured counts written into AGENTS.md and docs/DEV_GUIDE.md (wsi_ai 577+1 skipped, backend 153, experiments 237+1 skipped, vitest 16, Playwright 1)"
    requirement: "CV-01"
    verification:
      - kind: unit
        ref: "src/ai pytest -q; src/backend pytest -q (incl. test_api_process_does_not_import_torch); experiments pytest tests -q; vitest run; tsc --noEmit; vite build; playwright test (Task 1, commit 80d751e)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Three Phase 5 ADRs (ADR-32..34) in a Phase 5 section placed before 'Not yet decided', with Status/Decision/Rationale/Trade-off/Revisit-if, no ADR-25 heading"
    verification:
      - kind: other
        ref: "python structural check on docs/DECISIONS.md (section before 'Not yet decided', exactly three ADR headings 32,33,34 sorted, no ADR-25)"
        status: pass
    human_judgment: true
    rationale: "The structural check proves the format; whether the decision text is accurate and adequate is a reading judgment"
  - id: D3
    description: "ARCHITECTURE, DEV_GUIDE, TODO, experiments README and REQUIREMENTS traceability document the Phase 5 modules, state, variables, flags, exit codes and honesty levels"
    requirement: "RUN-01"
    verification:
      - kind: other
        ref: "Task 3 verify command: XR-19 file absent, STATE historical note, WSI_EVAL_LOCKS_DIR in DEV_GUIDE, --new-test-access in experiments/README.md, '## Phase 5' in TODO, Phase 16 context 75 hits only as retired, RUN-01 row contains R only because gpu_lease_live.json has passed true"
        status: pass
    human_judgment: true
    rationale: "Commands, flags and levels were checked against the code and the 05-16 evidence, but documentation clarity needs a reader"
duration: 25min
completed: 2026-10-11
status: complete
---

# Phase 5 Plan 17: Phase 5 Documentation Close-out Summary

**Measured suite counts in AGENTS.md and DEV_GUIDE, three Phase 5 ADRs (ADR-32 checkpoint 1.1 and multi-part bags, ADR-33 repeated CV with the content-keyed test lock and run manifest, ADR-34 GPU lease and repo-rooted paths), and every Phase 5 requirement recorded at its achieved honesty level, with RUN-01 at I,S,R taken from the committed live JSON.**

## Performance

- **Duration:** about 25 min (approximate; the plan start is taken as roughly 7 minutes before the Task 1 commit, which includes the full suite run)
- **Started:** about 2026-10-11T19:22:00Z (approximate)
- **Completed:** 2026-10-11T19:47:00Z
- **Tasks:** 3 (1 tracer, 2 auto)
- **Files modified:** 7 (no files created)

## Suite counts (Task 1, measured in one end-to-end run, not recalled)

| Suite | Pre-plan (AGENTS.md) | Measured | Delta | Floor |
|-------|----------------------|----------|-------|-------|
| wsi_ai (`src/ai`) | 234 | 577 passed, 1 skipped | +343 | +195 met |
| backend (`src/backend`) | 127 | 153 passed | +26 | +20 met |
| experiments | 212 | 237 passed, 1 skipped | +25 | +14 met |
| vitest | 16 | 16 passed | 0 | unchanged, met |
| Playwright | 1 | 1 passed | 0 | unchanged, met |
| `tsc --noEmit` / `vite build` | n/a | exit 0 / exit 0 | | |

- `test_api_process_does_not_import_torch` (`src/backend/tests/test_analysis_api.py`) passes.
- The wsi_ai skip is `tests/test_filelock.py:133` (the non-Linux `/proc` branch). The experiments skip is `tests/test_gpu_lease_cli.py:215` (it waits for `wsi_ai.privacy`, planned for 06-01).
- The suites were not re-run in the continuation (instruction from the caller); the counts above are the Task 1 measurements.

## ADR numbers used (SF-8)

The highest `## ADR-` heading before this plan was ADR-31 (Phase 4 landed ADR-26..31; ADR-25 stays reserved for Phase 14).

| ADR | Title |
|-----|-------|
| ADR-32 | Checkpoint contract 1.1, model factory and extraction-grouped multi-part bags |
| ADR-33 | Repeated site/patient CV, content-keyed test lock, run manifest and pre-registration |
| ADR-34 | GPU arbitration and repo-rooted paths |

The section `## Decisions for milestone v1.0 (Phase 5)` sits directly after the Phase 4 section and before `## Not yet decided`. Each ADR has Status, Decision, Rationale, Trade-off and Revisit-if.

## Recorded honesty level per requirement

| Requirement | Level recorded | Basis |
|-------------|----------------|-------|
| CV-01, CV-02, CV-03 | I,S | Implemented and synthetic-tested; no real labelled data |
| CTR-01, CTR-02, CTR-03, CTR-04 | I,S | Implemented and synthetic-tested |
| TRN-01 | I,S | Implemented and synthetic-tested |
| EVL-01, EVL-02 | I,S | Implemented and synthetic-tested |
| EVL-03 | I | A committed template; Phase 7 freezes it |
| RUN-01 | I,S,R (REAL-VERIFIED) | `experiments/benchmarks/gpu_lease_live.json`, committed in 56c2160 by 05-16, `passed: true`, both scenarios `completed_cuda` on `cuda:0` |

Nothing was rounded up. No requirement is recorded as trained or evaluated on real data.

RUN-01 caveat, carried into ADR-34 and the TODO entry: `qwen2.5:7b-instruct-q4_K_M` (4.68 GB) was only partly GPU-resident on the 4 GB card (about 2.0 GiB in VRAM), and the pass rule does not require full residency.

In `.planning/REQUIREMENTS.md` only the Phase 5 Traceability Status cells changed (the EVL row was split into two rows to keep the I,S and I levels apart). The requirement checkboxes are untouched and are left to the GSD phase-completion step.

## Accomplishments

- AGENTS.md and DEV_GUIDE carry the measured counts, and AGENTS.md states "Paths come from WSI_* (absolute only) or the repo root" and "Every GPU consumer holds the lease" (Task 1).
- ADR-32..34 record the contracts, the test lock and run manifest, and the GPU arbitration decisions, including the shared exit-code table with 5 = `gpu_busy`.
- ARCHITECTURE lists the new modules (`runtime/{paths,filelock,gpu_lease,gpu_session}`, `evaluation/{calibration,uncertainty,stats,protocol,run_manifest,test_lock}`, `models/factory`, `training/runner`, CV in `tasks/splits`) and the on-disk state (`data/jobs/gpu.lock{,.json}`, `data/eval_locks/<task_id>/<test_set_sha256>.json`, `data/splits/`, `experiments/runs/<run>/run_manifest.json`, `test/test_access.json`).
- DEV_GUIDE documents all ten `WSI_*` variables, the absolute-only rule, the backend launch-directory note, `python -m wsi_ai.runtime.paths --json`, `gpu_lease status|unload`, `test_lock status` and the exit-code table.
- experiments/README documents the new `train_mil` keys and flags, exit codes 0/2/3/4/5/6, the same-seed re-run note and the live-check command.

## Task Commits

1. **Task 1: Measure every suite and write the counts into AGENTS.md and DEV_GUIDE** - `80d751e` (docs)
2. **Task 2: Three Phase 5 ADRs and the architecture update** - `7b378d4` (docs)
3. **Task 3: Dev guide, TODO, experiments README and traceability** - `a0c5f62` (docs)

**Plan metadata:** committed separately as `docs(05-17): complete Phase 5 documentation close-out plan`.

## Files Created/Modified

- `AGENTS.md` - measured counts and the two new conventions
- `docs/DEV_GUIDE.md` - counts, Paths and environment, GPU arbitration, Held-out test lock, troubleshooting rows
- `docs/DECISIONS.md` - Phase 5 section with ADR-32, ADR-33 and ADR-34
- `docs/ARCHITECTURE.md` - Phase 5 modules, on-disk state and lease note
- `docs/TODO.md` - `## Phase 5 — Training & evaluation contracts (milestone v1.0)`
- `experiments/README.md` - train_mil keys and flags, exit codes, same-seed note, live check
- `.planning/REQUIREMENTS.md` - Phase 5 Traceability Status cells

## Decisions Made

- ADR numbers 32..34 (SF-8); the plan's expected numbers matched the landing state.
- The EVL traceability row was split so EVL-03 (I) is not shown at the I,S level of EVL-01 and EVL-02.
- Status wording in the Traceability table follows "Complete (levels)" so it stays consistent with the Phase 4 rows ("Complete").

## Deviations from Plan

None - plan executed exactly as written. The traceability row split is within the plan's instruction to record each requirement at its achieved level.

## Read-only checks (Task 3 verify)

- XR-19: `.planning/phases/_context_status.json` is absent and `.planning/STATE.md` carries the "historical" note. PASS.
- XR-12: the Phase 16 context has one line matching the 75/`gpu_busy` pattern and it describes 75 as retired. PASS.
- RUN-01 row check: `gpu_lease_live.json` has `passed: true`, and the RUN-01 row contains R. PASS.
- Task 2 verify: the Phase 5 section is before "Not yet decided" and holds exactly ADR-32, ADR-33, ADR-34 (sorted, no ADR-25); `eval_locks` is in ARCHITECTURE and the four-pattern grep prints 6 lines. PASS.
- Docs additions were scanned for host paths and user or host names: none.

## Issues Encountered

None.

## Authentication Gates

None.

## Known Stubs

None. The one open item is the skipped `test_gpu_lease_live_json_public`, which waits for `wsi_ai.privacy` (06-01); it is recorded in the TODO and in the suite counts, not a stub in this plan's files.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Phase 5 plans are all written up; the phase can go to verification and phase completion.
- Phase 7 freezes `eval_protocol.yaml` and builds the cohort split with `make_cv_split(full_dataset, SITE_CV_5X3)`; Phase 6 adds `wsi_ai.privacy`, which un-skips the live-JSON privacy test.
- Real labelled training and evaluation (level L) remain blocked until the cohort exists.

## Self-Check: PASSED

- FOUND: docs/DECISIONS.md, docs/ARCHITECTURE.md, docs/DEV_GUIDE.md, docs/TODO.md, experiments/README.md, AGENTS.md, .planning/REQUIREMENTS.md
- FOUND: commits 80d751e, 7b378d4, a0c5f62

---
*Phase: 05-training-evaluation-contracts*
*Completed: 2026-10-11*
