---
phase: 18-hardening-packaging-final-documentation
plan: 07
subsystem: packaging
tags: [version, packaging, importlib-metadata, editable-install, identity-invariance, d-19, f-8]

requires:
  - phase: 18-03
    provides: 18-BASELINE.json recorded before the editable reinstall
  - phase: 18-06
    provides: /api/health app_version read from importlib.metadata.version("wsi-backend")
provides:
  - "Version 1.0.0 in wsi-ai, wsi_ai.__version__, wsi-backend, the backend dependency wsi-ai[ml]>=1.0.0,<2, and the frontend package.json plus lockfile"
  - "FastAPI(version=importlib.metadata.version('wsi-backend')): OpenAPI version, /api/health app_version and the installed metadata are one value"
  - "Refreshed editable metadata in src/backend/.venv (wsi-ai and wsi-backend report 1.0.0)"
  - "test_version_identity_invariance.py: feat_, inf_ and idx_ ids ignore wsi_ai.__version__ (F-8)"
affects: [18-post-wave-gate, 18-release-docs, 18-packaging]

actuals:
  tokens: 1047
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Single release number read from installed package metadata, never retyped in application code"
    - "Static guard that identity modules never mention __version__, next to the behavioural invariance test"

key-files:
  created:
    - src/ai/tests/test_version_identity_invariance.py
  modified:
    - src/ai/pyproject.toml
    - src/ai/wsi_ai/__init__.py
    - src/backend/pyproject.toml
    - src/backend/app/main.py
    - src/frontend/package.json
    - src/frontend/package-lock.json

key-decisions:
  - "FastAPI version comes from importlib.metadata.version('wsi-backend'), so a version bump needs only pyproject.toml plus an editable refresh (D-19, D-12)"
  - "The stale git-ignored src/ai/wsi_ai.egg-info and src/backend/wsi_backend.egg-info were moved aside (not deleted) to the scratchpad, because they shadow the refreshed dist-info whenever the CWD is src/ai or src/backend"
  - "The invariance test adds a static guard (no identity module source contains __version__) in addition to the patch-and-recompute check"

requirements-completed: [DOC-01]

coverage:
  - id: D1
    description: "Version 1.0.0 across wsi-ai, wsi_ai.__version__, wsi-backend, the wsi-ai[ml]>=1.0.0,<2 dependency and the frontend package.json and lockfile"
    requirement: "DOC-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_version_identity_invariance.py#test_installed_metadata_reports_release_version"
        status: pass
      - kind: other
        ref: "node -e (package.json, package-lock.json root and packages[''] all 1.0.0) && npx tsc --noEmit"
        status: pass
    human_judgment: false
  - id: D2
    description: "API version read from installed metadata; editable metadata refreshed with no download"
    requirement: "DOC-01"
    verification:
      - kind: integration
        ref: "src/backend/tests/test_api_slides.py (8 passed) and app.main.app.version == '1.0.0' from src/backend"
        status: pass
    human_judgment: false
  - id: D3
    description: "Version string feeds no identity (feature_id, inference_id, index_id, INFERENCE_PIPELINE_VERSION unchanged under __version__ = 9.9.9)"
    requirement: "DOC-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_version_identity_invariance.py#test_identities_ignore_the_wsi_ai_version_string"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_version_identity_invariance.py#test_identity_modules_never_read_the_package_version"
        status: pass
    human_judgment: false

duration: 3min
completed: 2026-10-23
status: complete
---

# Phase 18 Plan 07: Version 1.0.0 Summary

**Release 1.0.0 across wsi-ai, wsi-backend, the API (version read from installed metadata) and the frontend, with an F-8 regression test proving no feat_, inf_ or idx_ identity depends on the version string.**

## Performance

- **Duration:** 3 min
- **Started:** 2026-10-23T09:01:27Z
- **Completed:** 2026-10-23T09:04:00Z
- **Tasks:** 2
- **Files modified:** 7 (6 modified, 1 created)

## Accomplishments

- `src/ai/pyproject.toml`, `wsi_ai.__version__`, `src/backend/pyproject.toml` and the frontend `package.json` plus lockfile all read 1.0.0; the backend now requires `wsi-ai[ml]>=1.0.0,<2`.
- `src/backend/app/main.py` builds `FastAPI(version=importlib.metadata.version("wsi-backend"))`; from `src/backend`, `app.version` is `1.0.0`, equal to the `/api/health` `app_version` added by 18-06.
- Editable metadata refreshed with `pip install --no-deps --no-build-isolation -e src/ai -e src/backend` (no download, exit 0); `importlib.metadata` reports 1.0.0 for both packages from any working directory.
- `test_version_identity_invariance.py` (5 tests): patches `wsi_ai.__version__` to `9.9.9` and shows `feature_id`, `inference_id`, `index_id` and `INFERENCE_PIPELINE_VERSION` (1.1.0) are unchanged; a static guard asserts the identity modules (`inference/results.py`, `features/feature_store.py`, `knowledge/identity.py`) never mention `__version__`.

## Task Commits

1. **Task 1 (tracer): Python and API version 1.0.0 from installed metadata, with the identity-invariance test** - `84b6e5f` (feat)
2. **Task 2: frontend version 1.0.0** - `5caa876` (chore)

**Tracer gate (auto-mode branch, user-approved "no more stops"):** Task 1's `<verify>` re-run after the commit passed (5 tests, metadata assertion, 8 backend tests), so expansion continued.

**Plan metadata:** the SUMMARY commit (docs: summary of the version 1.0.0 plan).

## Files Created/Modified

- `src/ai/pyproject.toml` - `version = "1.0.0"`
- `src/ai/wsi_ai/__init__.py` - `__version__ = "1.0.0"`
- `src/backend/pyproject.toml` - `version = "1.0.0"`, dependency `wsi-ai[ml]>=1.0.0,<2`
- `src/backend/app/main.py` - `import importlib.metadata`; FastAPI version from installed metadata (the plan said line ~98, the call is at line 122)
- `src/ai/tests/test_version_identity_invariance.py` - F-8 regression test
- `src/frontend/package.json`, `src/frontend/package-lock.json` - version 1.0.0 (3 changed lines in total, dependency tree unchanged)

## Decisions Made

- FastAPI reads its version from installed metadata, so one number in `pyproject.toml` plus an editable refresh moves OpenAPI, `/api/health` and the install together.
- Stale ignored `*.egg-info` directories were moved aside rather than deleted (see deviation 1).
- The invariance test adds a static source guard beside the behavioural check, so a later edit that feeds the version into an identity fails at once.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Stale git-ignored egg-info shadowed the refreshed editable metadata**
- **Found during:** Task 1 (first run of the verify chain)
- **Issue:** `src/ai/wsi_ai.egg-info` (0.2.0) and `src/backend/wsi_backend.egg-info` (0.3.0), written by an older install on 2026-10-22, sit first on `sys.path` when the working directory is `src/ai` or `src/backend`. `importlib.metadata.version("wsi-ai")` returned 0.2.0 under `cd src/ai && pytest`, so the plan's own verify failed, and `uvicorn` started from `src/backend` would have reported API version 0.3.0.
- **Fix:** moved both directories (git-ignored build artefacts, not tracked, not another session's work) to `/tmp/claude-1000/-media-Data-MyDocuments-D-Lecture-SE374-ComputerVisionInMedical-02--project-wsi-cancer-subtyping/f04f245c-34a3-4b88-9319-f66ee337675c/scratchpad/p18-07-stale-egg-info/` instead of deleting them. They can be moved back, but then every run from those directories sees the old versions again.
- **Files modified:** none tracked; no file added or committed.
- **Verification:** from `src/ai` and from `src/backend`, `importlib.metadata` reports `1.0.0 1.0.0`; the full verify chain exits 0.
- **Committed in:** not applicable (untracked, ignored files)

**Follow-up for the orchestrator:** anyone who re-creates those directories (a legacy `pip install -e` or `setup.py egg_info`) will reintroduce the shadowing; the post-wave gate should run from a tree without them.

---

**Total deviations:** 1 auto-fixed (1 blocking, outside git)
**Impact on plan:** Needed for the plan's own acceptance check and for a correct API version; no scope creep, no extra tracked file touched.

## Issues Encountered

- `ruff check app/main.py` reports I001 (import block un-sorted). This is pre-existing: the same single I001 is reported for `HEAD:src/backend/app/main.py` under the backend ruff config, and my one added `import importlib.metadata` line sits in the correct stdlib position. Left alone (scope boundary).
- `ruff check` on the new test initially failed for a long import line; fixed in the same task before commit. `ruff format --check` would reformat the test, but the project does not enforce `ruff format`, so it was not applied.
- No existing test hard-codes 0.2.0, 0.3.0 or 0.1.0 as a package version (the remaining matches are `texts-0.1.0`, Ollama `min_version`, and the historical `wsi_ai: "0.2.0"` software record in `tests/fixtures/model_card_v0_shape.json`, none compared to the live version).
- Pip reported no download during the reinstall; `git status --short` afterwards showed nothing new outside the plan's list.

## User Setup Required

None - no external service configuration required.

## Known Stubs

None.

## Threat Flags

None. T-18-07-01 is mitigated by `test_version_identity_invariance.py`; T-18-07-02 is mitigated by the local `--no-deps --no-build-isolation` install with no download, run with no other process using the venv (checked with `ps` and `lsof +D` immediately before).

## Next Phase Readiness

- Version 1.0.0 is live in the shared `src/backend/.venv`; the orchestrator's post-wave five-suite gate will exercise it.
- Release documentation plans can cite 1.0.0 for the Python packages, the API and the frontend.

## Self-Check: PASSED

- Created and modified files all exist on disk (7 of 7 found).
- Commits `84b6e5f` and `5caa876` exist in git history.
- Acceptance criteria re-run: verify chains for both tasks exit 0; `grep -c '"wsi-ai\[ml\]>=1.0.0,<2"' src/backend/pyproject.toml` = 1; `grep -c '__version__ = "1.0.0"' src/ai/wsi_ai/__init__.py` = 1; `git diff --numstat` for the lockfile showed 2 changed lines.
- `git stash list` is empty; no background process left running; STATE.md, ROADMAP.md and REQUIREMENTS.md untouched.

---
*Phase: 18-hardening-packaging-final-documentation*
*Completed: 2026-10-23*
