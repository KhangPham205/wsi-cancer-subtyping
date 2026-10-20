---
phase: 10-explainability-screening-output-ui
plan: 28
subsystem: testing
tags: [playwright, two-backend-harness, vite-loadenv, test-isolation, r-40]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-01 seed_e2e_fixture.py seeder; 10-02 Screening tab composition and test ids"
provides:
  - "vite.config.ts proxy target for dev and preview read from WSI_API_PROXY_TARGET via loadEnv (default :8000)"
  - "Two-backend Playwright harness: backend A :8000 + preview :4173 (clean), backend B :8001 + preview :4174 (seeded, synthetic models)"
  - "playwright.config.ts projects clean and seeded, workers 1"
  - "screening-clean.spec.ts: no_slide and no_patch_data rows on the clean backend"
affects: [10-30, 10-31, phase-15]

actuals:
  tokens: 9000
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Environment-driven Vite proxy target through loadEnv(mode, '.', 'WSI_') (no process or node types in vite.config.ts)"
    - "Every WSI_* directory variable of a spawned test backend overridden under its own mkdtemp root"

key-files:
  created:
    - src/frontend/tests/browser/screening-clean.spec.ts
  modified:
    - src/frontend/vite.config.ts
    - src/frontend/playwright.config.ts
    - src/frontend/tests/browser/global.setup.ts

key-decisions:
  - "WSI_E2E_FIXTURE_JSON propagated to Playwright workers through process.env (verified); the test-results/e2e-fixture-path.txt file is written anyway as the documented fallback"
  - "Global setup cleanup runs on any setup failure and in teardown, removing both temp roots and SIGKILLing every spawned process"

patterns-established:
  - "Seeded specs read process.env.WSI_E2E_FIXTURE_JSON, falling back to test-results/e2e-fixture-path.txt"

requirements-completed: [XAI-04]

coverage:
  - id: D1
    description: "vite.config.ts reads the /api proxy target from loadEnv WSI_API_PROXY_TARGET without process or node types"
    requirement: XAI-04
    verification:
      - kind: automated_ui
        ref: "cd src/frontend && npx tsc --noEmit && npx vite build"
        status: pass
    human_judgment: false
  - id: D2
    description: "Two isolated backends and two previews start from global setup; backend B is seeded and reachable through preview :4174"
    requirement: XAI-04
    verification:
      - kind: e2e
        ref: "playwright --project clean (global setup) plus a temporary seeded probe spec (deleted) listing the seeded slides through :4174/api/slides"
        status: pass
    human_judgment: false
  - id: D3
    description: "clean project runs viewer.spec.ts and screening-clean.spec.ts; the no_slide and no_patch_data rows render on backend A"
    requirement: XAI-04
    verification:
      - kind: e2e
        ref: "src/frontend/tests/browser/screening-clean.spec.ts#no slide and no patch data rows"
        status: pass
      - kind: e2e
        ref: "src/frontend/tests/browser/viewer.spec.ts#viewer opens a WSI and renders real Deep Zoom tiles"
        status: pass
    human_judgment: false

duration: 14min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 28: Two-backend Playwright harness Summary

**Two-backend Playwright harness (clean backend A on :8000/:4173, seeded synthetic backend B on :8001/:4174) with a loadEnv-driven Vite proxy target and the clean-backend Screening spec.**

## Performance

- **Duration:** 14 min
- **Tasks:** 2
- **Files modified:** 4 (3 modified, 1 created)

## Accomplishments

- `vite.config.ts` now uses the function form and `loadEnv(mode, ".", "WSI_").WSI_API_PROXY_TARGET ?? "http://localhost:8000"` for both `server.proxy` and `preview.proxy`; no `process` reference, passes `tsc`.
- `global.setup.ts` keeps backend A and preview A as before (but now also isolates every `WSI_*` directory variable under its temp root) and adds backend B: root B via `mkdtemp`, `seed_e2e_fixture.py --root <rootB>`, uvicorn on :8001 with every `WSI_*` directory under rootB, `WSI_ALLOW_SYNTHETIC_MODELS=1` and a closed Ollama port, plus a second vite preview on :4174 with `WSI_API_PROXY_TARGET=http://localhost:8001`.
- Fixture path exported as `WSI_E2E_FIXTURE_JSON` and written to `test-results/e2e-fixture-path.txt`; RSS of the four processes logged; teardown (and any setup failure) kills all four and removes both roots.
- `playwright.config.ts` projects `clean` (baseURL 4173: viewer, screening-clean) and `seeded` (baseURL 4174: screening, heatmap-perf), workers 1.
- `screening-clean.spec.ts` "no slide and no patch data rows": banner and "Select a slide" in `screening-state-no_slide` before selection; after selecting the synthetic slide the `no_patch_data` row shows, no `no_model` row (precedence) and no `%` text inside `screening-tab`.

## Task Commits

1. **Task 1 (tracer): second seeded backend and preview behind clean and seeded projects** - `ca67ae2` (feat)
2. **Task 2: no-slide and no-patch-data rows on the clean backend** - `abc0e27` (test)

**Tracer gate:** ran in autonomous form per the user decision (2026-10-19). The tracer `<verify>` (`tsc --noEmit`, `vite build`, `playwright test --project clean`) passed on the final committed code; "Tracer verified end-to-end - expanding".

## Files Created/Modified

- `src/frontend/vite.config.ts` - function-form config, loadEnv proxy target
- `src/frontend/playwright.config.ts` - clean and seeded projects
- `src/frontend/tests/browser/global.setup.ts` - two backends, two previews, seeder, fixture path export, RSS log, teardown
- `src/frontend/tests/browser/screening-clean.spec.ts` - clean-backend Screening rows

## Measurements recorded (as the plan's output spec asks)

- **WSI_E2E_FIXTURE_JSON propagation (UNVERIFIED in CONTEXT, now verified):** the variable set in `globalSetup` via `process.env` reached the Playwright worker (a temporary probe spec printed the same path as the fallback file `test-results/e2e-fixture-path.txt`). The file fallback was not needed but is still written. The probe spec was deleted, not committed.
- **Seeded backend through preview B:** the probe `GET http://localhost:4174/api/slides` returned the seeded slides (badcard, dense, noattn, ...), so the vite proxy target override works.
- **RSS (kB, at setup completion, idle):** backend A about 95,700, preview A about 86,100, backend B about 95,600, preview B about 86,100 (sum about 363 MB before Chromium; figures from four runs varied by under 1 %). These are idle figures; heavy seeded specs (dense slide) will add to backend B.

## Decisions Made

- Fixture path delivered both ways (env and file) because only the file is guaranteed across worker processes in other Playwright setups.
- Global setup was restructured with a single try/catch cleanup (kills every spawned process, removes both roots) instead of cleaning up only the first two.

## Deviations from Plan

None - plan executed exactly as written. (The acceptance grep `WSI_ALLOW_SYNTHETIC_MODELS` = 1 required keeping that name out of the header comment; the comment was reworded.)

## Issues Encountered

None. Ports 8000, 8001, 4173 and 4174 were confirmed free and the temp roots (`/tmp/wsi-browser-*`) removed after every run.

## User Setup Required

None - no external service configuration required. `WSI_API_PROXY_TARGET` is a test-harness / developer override read by `vite.config.ts`; if the user wants it documented in `.env.example`, that file is deny-listed for agents, so that edit is a user action (optional).

## Known Stubs

None. `screening.spec.ts` and `heatmap-perf.spec.ts` are matched by the `seeded` project but are created by later plans (10-30, 10-31); `--project seeded` currently has no tests of its own.

## Next Phase Readiness

- 10-30 and 10-31 can add `screening.spec.ts` / `heatmap-perf.spec.ts`, reading the fixture JSON through `WSI_E2E_FIXTURE_JSON` (fallback `test-results/e2e-fixture-path.txt`).
- Phase 15 can reuse the harness (D-64).

## Self-Check: PASSED

- Files exist: vite.config.ts, playwright.config.ts, global.setup.ts, screening-clean.spec.ts.
- Commits found: ca67ae2, abc0e27.
- Acceptance criteria: loadEnv count 4 and process.env count 0 in vite.config.ts; WSI_ALLOW_SYNTHETIC_MODELS count 1 and WSI_EVAL_LOCKS_DIR count 1 in global.setup.ts; spec title grep count 1; tsc, vite build and `playwright test --project clean` (2 passed) green.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
