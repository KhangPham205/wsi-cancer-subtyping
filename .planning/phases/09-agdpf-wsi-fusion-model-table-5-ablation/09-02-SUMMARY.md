---
phase: 09-agdpf-wsi-fusion-model-table-5-ablation
plan: 02
subsystem: inference-pipeline
tags: [pipeline-version, single-bump, r-47, xr-07, fixture, golden-id, real-test-scaffold]

requires:
  - phase: 09-agdpf-wsi-fusion-model-table-5-ablation
    provides: "09-06 attention 1.1 artifacts, 09-07 multi-part inference, 09-08 dual-path API, 09-09 (the complete 1.1.0 inference path)"
provides:
  - "INFERENCE_PIPELINE_VERSION = 1.1.0, set once in exactly one commit (FUS-02, ROADMAP SC3 last clause)"
  - "src/ai/tests/fixtures/inference_pipeline_versions.json (inference-pipeline-cases/1.0): real_stale_1_0_0, real_current_1_1_0, synthetic_1_0_0 for the Phase 14 R-47 409 inference_pipeline_stale gate"
  - "Golden-id pins: CMU1_INFERENCE_ID_V1_0_0 (history) and CMU1_INFERENCE_ID = inf_0709addf0dadecc1"
  - "Skip-guarded test_real_v4_prediction_on_dev_slide (src/backend/tests/test_phase9_real_tcga.py) for 09-26"
affects: [09-18 --stage all preflight, 09-26 real V4 run, Phase 13, Phase 14 (409 inference_pipeline_stale), Phase 15]

actuals:
  tokens: 7335
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Pre-bump commit records golden ids under the old constant; the bump commit changes the constant, the pins and the fixture together"
    - "Fixture ids are recomputed through an explicit-version helper (versioned_inference_id) so a 1.0.0 id stays verifiable after the constant moves"
    - "Real-test scaffold: module-level skipif on _missing_prerequisite(), R-40 tmp tree, dev slide chosen from the frozen split excluding test ids"

key-files:
  created:
    - src/ai/tests/fixtures/inference_pipeline_versions.json
    - src/backend/tests/test_phase9_real_tcga.py
  modified:
    - src/ai/wsi_ai/inference/results.py
    - src/ai/tests/test_inference_results_v11.py
    - src/ai/tests/test_contract_regression_pins.py
    - src/ai/tests/test_inference.py
    - src/backend/tests/test_analysis_api.py

key-decisions:
  - "Pre-bump golden ids (pipeline 1.0.0): real-provenance fixture inf_4c389af20c047990, synthetic fixture inf_3209372899d8f8e9, Phase 5 pin inf_ec4db68eb1718257"
  - "Post-bump ids (1.1.0): real-provenance fixture inf_afcad0712fcb422b, Phase 5 pin inf_0709addf0dadecc1 (matches the plan's expected value)"
  - "test_versions_not_bumped was renamed test_versions_pinned because INFERENCE_PIPELINE_VERSION is now 1.1.0 (FEATURE_ALGORITHM_VERSION stays 1.0.0)"
  - "Real V4 test COPIES the pinned manifest, the two caches and the registered model dirs into tmp (the verified Phase 7 template) and symlinks only the encoder weights; the plan wording said 'linked'. Nothing under data/ is written either way"

patterns-established:
  - "One-way version bump: separate pre-bump commit for golden ids, single bump commit, git log -S pinned to one commit"

requirements-completed: [FUS-02]

coverage:
  - id: D1
    description: "INFERENCE_PIPELINE_VERSION is 1.1.0, assigned on exactly one line under src/ai/wsi_ai and introduced by exactly one commit; pins and the stored-version assertion move in that same commit"
    requirement: FUS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference_results_v11.py#test_pipeline_version_is_final_1_1_0"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_contract_regression_pins.py#test_versions_pinned"
        status: pass
      - kind: other
        ref: "git log --oneline -S 'INFERENCE_PIPELINE_VERSION = \"1.1.0\"' -- src/ai/wsi_ai/inference/results.py (1 commit: acd4954)"
        status: pass
    human_judgment: false
  - id: D2
    description: "R-47 hand-off fixture with the stale real 1.0.0, current real 1.1.0 and synthetic 1.0.0 cases; each loads through load_inference_result, validates against the backend InferenceResult and passes scan_public_payload"
    requirement: FUS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference_results_v11.py#test_pipeline_version_fixture_cases"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_analysis_api.py#test_pipeline_version_fixture_cases_validate_in_backend"
        status: pass
    human_judgment: false
  - id: D3
    description: "Golden inference ids: fixed literals for fixed inputs under 1.1.0, and the 1.0.0 ids stay recomputable"
    requirement: FUS-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_inference_results_v11.py#test_inference_id_golden"
        status: pass
    human_judgment: false
  - id: D4
    description: "Skip-guarded real V4 prediction test on a development slide, ready to run unskipped once 09-03 registers V4"
    requirement: FUS-02
    verification:
      - kind: unit
        ref: "src/backend/tests/test_phase9_real_tcga.py#test_real_v4_prediction_on_dev_slide (SKIPPED: no registered V4)"
        status: unknown
    human_judgment: true
    rationale: "The test cannot execute until V4 is registered (09-03); its assertions are unverified against a real model until 09-26 runs it unskipped. Only the dev-slide selection helper was exercised against the real cohort files."

duration: 59min
completed: 2026-10-18
status: complete
---

# Phase 9 Plan 02: Single pipeline-version bump to 1.1.0 and the R-47 hand-off fixture Summary

**INFERENCE_PIPELINE_VERSION bumped 1.0.0 to 1.1.0 in exactly one commit, with a pre-bump golden-id commit, the three-case Phase 14 stale/current/synthetic fixture, and a skip-guarded real V4 test.**

## Performance

- **Duration:** 59 min (includes a session restart between the Task 3 commit and the full-suite run)
- **Started:** 2026-10-18T10:37:27Z
- **Completed:** 2026-10-18T11:36:26Z
- **Tasks:** 3
- **Files modified:** 7 (2 created, 5 modified)

## Accomplishments

- Task 1 (tracer) recorded the pre-bump golden ids under 1.0.0 and wrote the fixture with `real_stale_1_0_0` and `synthetic_1_0_0`; the commit does not touch results.py.
- Task 2 is the single bump commit: results.py, the two test pins, the `real_current_1_1_0` fixture case (id `inf_afcad0712fcb422b`, D-21 keys) and the three finality tests. The Phase 5 pin inputs give `inf_0709addf0dadecc1` after the bump, `inf_ec4db68eb1718257` before.
- Task 3 added `test_real_v4_prediction_on_dev_slide`; today it SKIPS with the reason "no registered V4 model ... run 09-03 first".
- No stored 1.0.0 result was deleted, rewritten or re-labelled; stored 1.0.0 shapes still validate against `InferenceResult` (the stale and synthetic cases prove it) and the real V0 backend test passes.
- Tracer gate auto-approved (user policy: auto-approve if green): the tracer verify was re-run after the Task 1 commit (ai 11 passed, backend fixture test 1 passed) before the expansion tasks.

## Task Commits

1. **Task 1: pre-bump golden ids and the two 1.0.0 cases (tracer)** - `e2f1e2b` (test)
2. **Task 2: the bump commit, 1.1.0, pins, current case, finality tests** - `acd4954` (feat)
3. **Task 3: skip-guarded real V4 test** - `7e532b5` (test)

**Plan metadata:** the docs(09-02) commit that carries this file (see git log).

TDD note: Task 2 is `tdd="true"` but the plan requires pins, constant, fixture case and tests to land in ONE commit (D-17, R-08). The new tests were run to green against the bumped constant; a separate RED commit was deliberately not made, because a second commit touching the constant or its pins would break the "one commit" truth pinned by `git log -S`.

## Files Created/Modified

- `src/ai/wsi_ai/inference/results.py` - the constant, 1.0.0 to 1.1.0 (one line)
- `src/ai/tests/fixtures/inference_pipeline_versions.json` - R-47 hand-off fixture, three cases, synthetic ids only
- `src/ai/tests/test_inference_results_v11.py` - removed the 09-06 placeholder `test_pipeline_version_constant_unchanged_in_this_plan`; added `test_pipeline_version_fixture_cases`, `test_pipeline_version_is_final_1_1_0`, `test_inference_id_golden`
- `src/ai/tests/test_contract_regression_pins.py` - `CMU1_INFERENCE_ID_V1_0_0`, current pin, `test_versions_pinned`
- `src/ai/tests/test_inference.py` - version assertion 1.1.0
- `src/backend/tests/test_analysis_api.py` - `test_pipeline_version_fixture_cases_validate_in_backend`
- `src/backend/tests/test_phase9_real_tcga.py` - skip-guarded real V4 test

## Decisions Made

- Fixture ids use fixed synthetic ids (`slide_00000000000009a1`, `feat_00000000000009a1`), never a real slide; the test scans the whole file with `scan_public_payload(forbid_internal_ids=False)`.
- The test recomputes 1.0.0 ids with an explicit-version helper rather than the constant, so the stale case stays verifiable after the bump.
- The real V4 test copies pinned artifacts into tmp (Phase 7 template, known to work) and symlinks only encoder weights, instead of linking everything; the R-40 guarantee (nothing under `data/` written, real inference listing unchanged) is asserted at the end of the test.
- The dev slide is the first sorted slide that is not in the frozen split's `test.slide_ids`, is not partitioned `test`, and has its manifest dir and both dual caches (ConvNeXtV2-T, Swin-T) present (D-03, T-09-33).

## Deviations from Plan

None - plan executed exactly as written, apart from two judgement calls recorded under Decisions (copy rather than link in the real V4 test; Task 2 in a single commit with no separate RED commit, as the plan itself mandates).

## Issues Encountered

- The Claude Code session restarted after the Task 3 commit and stopped the first full-suite run; all suites were re-run from scratch on the committed tree. No code change was needed.
- `ruff check` reports I001 import ordering on the touched test files when run from the repo root; the pre-existing Phase 7 real test reports the same, so it is a root-vs-package config difference and was left as is.

## Verification Results (final tree)

- `grep -rn 'INFERENCE_PIPELINE_VERSION = ' src/ai/wsi_ai` shows one line (1.1.0); `git log -S` lists one commit (`acd4954`).
- src/ai: 1728 passed, 1 skipped (`tests/test_filelock.py:133`), baseline 1726 plus 3 new tests minus 1 removed placeholder.
- experiments: 567 passed.
- backend: 207 passed, 1 skipped (the new real V4 test, reason names the missing registered V4); the real V0 test passed.
- vitest: 35 passed.
- Real data: `data/` and `experiments/runs` are byte-identical except the known `test_phase2_real_svs.py` refresh of the CMU-1 `patches.h5`/`patch_manifest.json` mtime (sizes unchanged).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 09-18's `--stage all` preflight (pipeline 1.1.0) can now pass; Phases 13/14/15 may rely on the 1.1.0 constant and the fixture for the `409 inference_pipeline_stale` gate.
- 09-26 must run `test_real_v4_prediction_on_dev_slide` unskipped after 09-03 registers V4; its assertions have not yet run against a real model.

## Known Stubs

None. (The real V4 test is an intentional skip-guard until 09-03 registers V4; it is not a stub.)

## Self-Check: PASSED

- FOUND: src/ai/tests/fixtures/inference_pipeline_versions.json
- FOUND: src/backend/tests/test_phase9_real_tcga.py
- FOUND: commits e2f1e2b, acd4954, 7e532b5

---
*Phase: 09-agdpf-wsi-fusion-model-table-5-ablation*
*Completed: 2026-10-18*
