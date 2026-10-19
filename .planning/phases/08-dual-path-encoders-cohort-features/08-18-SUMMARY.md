---
phase: 08-dual-path-encoders-cohort-features
plan: 18
subsystem: exit-checks-traceability-docs
tags: [exit-checks, test-counts, traceability, licence-note, hand-off, test-isolation]

requires:
  - phase: 08-dual-path-encoders-cohort-features
    provides: "08-01..08-17: pinned encoders and licence record, multi-encoder extraction, worker/API/UI, cohort N/N run, REAL-VERIFIED benchmarks, phase report and ADR-39"
provides:
  - "All suites run in the main checkout with collected counts recorded in AGENTS.md and docs/TODO.md against the Phase 8 start baseline"
  - "Phase 8 exit checklist evidenced (regression pins, XR-09/XR-12/XR-17 tests by name, committed-JSON gates, no new exit 4/7/8/75)"
  - "ENC-01..ENC-05 ticked in REQUIREMENTS.md at the levels the committed evidence supports, one italic evidence line each, traceability rows updated"
  - "README Model weights and licences note and the AGENTS.md three-encoder convention with the CC-BY-NC propagation rule"
  - "09-CONTEXT.md registry and hand-off wording aligned with the real Phase 8 names"
  - "Two test-isolation fixes found by the suite run (real id sidecars overwritten by a benchmark test; real-embeddings test picking a 768-d cache)"
affects: [phase-09, phase-10]

actuals:
  tokens: 3500
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "A test that must undo some patches mid-test uses a second pytest.MonkeyPatch (scoped_monkeypatch) so the autouse isolation env of experiments/conftest.py is never dropped"
    - "Tests that read real data/processed caches select the encoder explicitly, because one extraction can hold several caches"

key-files:
  created: []
  modified:
    - AGENTS.md
    - docs/TODO.md
    - README.md
    - .planning/REQUIREMENTS.md
    - .planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md
    - experiments/tests/test_benchmark_multi.py
    - src/backend/tests/test_phase3_real_svs.py

key-decisions:
  - "ENC-01, ENC-02, ENC-04 recorded Complete at I,S,R, ENC-03 at I,S (its app run is supporting evidence only), ENC-05 at R; each verified against the committed files and the per-plan SUMMARYs before ticking"
  - "The two test defects were fixed in the tests (Rule 1) and the git-ignored real id sidecars were restored byte-identically, proven by sha256 equality with the refs in the committed benchmark JSON"

patterns-established:
  - "monkeypatch.undo() inside a test also drops fixture-level and autouse patches; use a scoped MonkeyPatch for mid-test undo"

requirements-completed: [ENC-01, ENC-02, ENC-03, ENC-04, ENC-05]

coverage:
  - id: D1
    description: "Every suite green in the main checkout and the collected counts recorded in AGENTS.md and docs/TODO.md with the skip reason"
    requirement: "ENC-04"
    verification:
      - kind: unit
        ref: "cd src/ai && pytest (1586 passed, 1 skipped); cd src/backend && pytest (196 passed); cd experiments && pytest tests (475 passed, run twice); vitest 28 passed; tsc clean; vite build ok"
        status: pass
      - kind: e2e
        ref: "cd src/frontend && npx playwright test (1 passed)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Regression and XR exit checks: fingerprint pins, FEATURE_ALGORITHM_VERSION and INFERENCE_PIPELINE_VERSION 1.0.0, pipeline.py untouched, XR-09/XR-12/XR-17 tests by name, committed-JSON clean, grep gates 0, no new exit 4/7/8/75"
    requirement: "ENC-05"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_contract_regression_pins.py (7 passed, none skipped)"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_benchmark_multi.py#test_benchmark_committed_json_role_labels_and_sidecar_ref, #test_phase8_benchmark_exit_codes_follow_shared_table, #test_benchmark_refuses_missing_upstream_artifacts; experiments/tests/test_prepare_features_multi.py#test_phase8_cli_exit_codes_follow_shared_table, #test_phase8_clis_refuse_missing_upstream_artifacts, #test_phase8_writers_exit_3_not_4; src/ai/tests/test_encoder_specs_dual.py#test_weights_cli_exit_codes_follow_shared_table; src/ai/tests/test_inference.py#test_multi_encoder_contract_refused_before_extraction"
        status: pass
    human_judgment: false
  - id: D3
    description: "ENC-01..ENC-05 traceability at evidenced levels with one evidence line each"
    requirement: "ENC-01"
    verification:
      - kind: other
        ref: "plan Task 2 automated verify (grep CC-BY-NC-4.0 in README.md; grep phase8_multi_encoder in REQUIREMENTS.md; five ticked ENC rows)"
        status: pass
    human_judgment: true
    rationale: "Whether each evidence line is an honest, adequate account of the level reached is a reviewer judgment; the greps prove only that the lines exist"
  - id: D4
    description: "README licence note and the 09-CONTEXT hand-off edits"
    verification:
      - kind: other
        ref: "plan Task 3 automated verify (three greps = 0); test_datasets_docs.py and test_privacy.py 131 passed after the README edit"
        status: pass
    human_judgment: true
    rationale: "Wording of the licence consequence and of the hand-off sentence is a human read"

duration: 30 min
completed: 2026-10-17
status: complete
---

# Phase 8 Plan 18: Exit checks, ENC traceability and hand-off Summary

**Phase 8 closed on evidence: every suite green with counts recorded (wsi_ai 1586+1 skipped, backend 196, experiments 475, vitest 28, Playwright 1), ENC-01..ENC-05 ticked at the levels the committed files support, the CC-BY-NC licence note in the README, and two test-isolation defects found and fixed along the way (one had overwritten the real benchmark id sidecars; they were restored byte-identically).**

## Performance

- **Duration:** 30 min (the suites account for most of it; experiments ran twice at about 8.5 min each)
- **Started:** 2026-10-17T17:10:23Z
- **Completed:** 2026-10-17T17:41Z
- **Tasks:** 3 (Task 1 is the tracer)
- **Files modified:** 7 (5 commits besides this SUMMARY)

## Accomplishments

- Ran every suite in the main checkout (real tests did not skip) and recorded the counts in `AGENTS.md` and `docs/TODO.md` with the Phase 8 start baseline beside them.
- Evidenced the exit checklist item by item (table below), including the regression pins and the XR-09/XR-12/XR-17 acceptance tests by name.
- Ticked ENC-01..ENC-05 only at the evidenced levels, each with one evidence line, and updated the traceability rows.
- Added the README "Model weights and licences" section and the AGENTS.md three-encoder convention, including the rule that the CC-BY-NC restriction propagates to every checkpoint trained on ConvNeXtV2 features.
- Aligned 09-CONTEXT.md with the real Phase 8 names.
- Found and fixed two test defects that only show once Phase 8's real artefacts exist (see Deviations).

## Suite results (main checkout, 2026-10-18 local)

| Suite | Result | Phase 8 start | Delta | Skips |
|-------|--------|---------------|-------|-------|
| `src/ai` pytest | 1586 passed, 1 skipped (1587 collected) | 1427 + 1 | +159 passed | `tests/test_filelock.py:133` "Linux reads /proc" |
| `src/backend` pytest | 196 passed (196 collected), including the real V0 test and `test_real_embeddings_flow_through_mil_predictor` after the fix | 177 | +19 | none |
| `experiments` pytest | 475 passed, run twice (before and after the sidecar fix) | 426 | +49 | none |
| vitest | 28 passed (4 files; AnalysisPanel 18) | 24 | +4 | none |
| `tsc --noEmit` | exit 0 | | | |
| `vite build` | built (index 425 kB) | | | |
| Playwright | 1 passed | 1 | +0 | none |

Counts come from the progress output and `--co -q -o addopts=""` (the project's pytest config prints no final count line in the src/ai and src/backend suites). The deltas exceed the CONTEXT estimates (about +64 / +9 / +9 / +4) because of parametrised tests and tests added during execution; they are reported as observed. The first backend run had 1 failure (see Deviation 2) and a full green re-run followed. No known-intermittent test (`test_gdc_test_doubles.py::test_data_requests_are_recorded_with_range_and_accept_encoding`, real-GPU `test_cuda_fp16_matches_fp32`) failed in these runs, and the GPU was free (`nvidia-smi` showed no compute apps), so no `gpu_busy` occurred.

## Exit checklist evidence

| Item | Command / test | Result | Amendment |
|------|----------------|--------|-----------|
| Resnet fingerprint `527fffca099d25b1` and CMU-1 `feat_4f087f39734f8c14` unchanged | `pytest tests/test_contract_regression_pins.py` | 7 passed, none skipped | |
| `FEATURE_ALGORITHM_VERSION == "1.0.0"`, `INFERENCE_PIPELINE_VERSION == "1.0.0"` | `python -c` assert (plan verify) | both `1.0.0` | |
| `pipeline.py` untouched by Phase 8 | `git diff --stat 53ab16e..HEAD -- src/ai/wsi_ai/inference/pipeline.py` | empty | |
| Phase 5 guard test green (05 D-25) | `test_inference.py::test_multi_encoder_contract_refused_before_extraction` | passed | |
| XR-09 | `test_benchmark_committed_json_role_labels_and_sidecar_ref` | passed | A3 (shape fixture matches the D-49 payload; the suite pins it) |
| XR-09 on real files | `assert_committed_json_clean` over both `phase8_multi_encoder_*.json`; `assert_public_payload_clean` over the three sidecars, `cohort_features_v1.json` and `failures.json` | all clean | |
| XR-09 sidecar shas | sha256 of `experiments/runs/phase8_benchmarks/phase8_bench_ids_{cmu1,tcga_40x_bench_a,tcga_j2k_bench_b}.json` against `inputs[]` | all three equal (after the restore in Deviation 1) | A2 (second J2K sidecar and its `inputs[]` ref present) |
| ENC-05 TCGA file holds the J2K block | `j2k.slide_role == tcga_j2k_bench_b`, `cohort_projection.by_compression{JPEG,J2K}` | present | A2 |
| XR-12 | `test_phase8_cli_exit_codes_follow_shared_table`, `test_phase8_benchmark_exit_codes_follow_shared_table`, `test_weights_cli_exit_codes_follow_shared_table` | passed | A1 |
| No Phase 8 addition exits 4 | `test_phase8_writers_exit_3_not_4`; the Phase 8 diff of `prepare_features.py` and the benchmark script touches `EXIT_LEAK` only in the comment of the existing Phase 7 constant (line `EXIT_LEAK = 4  # Phase 7 leak paths only ...`); the five Phase 7 uses (`run_dir_scan`, `benchmark_leak`, `report_leak`, `extractions_leak`) are not in the diff | passed; no literal exit 7/8/75 | A1 |
| XR-17 | `test_phase8_clis_refuse_missing_upstream_artifacts`, `test_benchmark_refuses_missing_upstream_artifacts` | passed | |
| `grep -c "TCGA-"` and the internal-id grep (`(slide|ext|feat|inf|job)_<16 hex>`) over both JSONs and `docs/phase8-report.md` | grep | 0 and 0 on all three files | |
| ENC-05 cohort | `cohort_features_v1.json`: `summary.n_ok 150`, `n_slides 150`, `n_failed 0`; `failures.json` is `[]` | N/N | |
| ENC-05 swap gate | `<= 0` rule (F-05) as used by `cohort_parameters` in 08-12 and 08-03 | recorded in 08-03 (rule chose 4 workers) | F-05 |
| Existing AnalysisPanel tests unchanged | vitest AnalysisPanel 18 passed (14 existing + 4 new; the plan text says 13) | passed | F-07 |
| Phase 8 baselines | AGENTS.md start counts 1427+1 / 177 / 426 / 24 / 1 compared above | recorded | F-07 |
| ENC-01 R | `weights status --dest data/models/encoders` re-run: both encoders `available: true`, installed size 114561694 / 114286722 | verified | |

## Task Commits

1. **Task 1: Phase exit checks, counts and encoder convention (tracer)** - `1e2dfbd` (docs); supporting test fixes `10e0bfa` and `defe2b4` (fix)
2. **Task 2: ENC traceability and README licence note** - `947dc99` (docs)
3. **Task 3: Hand-off edits for Phases 9 and 7** - `3d7a82c` (docs)

**Tracer gate:** Task 1 is `type="tracer"`; the user's standing Phase 8 decision pre-approves the tracer feedback gate when the automated verify passes. The plan verify (pipeline diff empty, both versions `1.0.0`, `Phase 8` in TODO.md, `convnextv2_tiny_in22k_imagenet` in AGENTS.md) exited 0 right after the commit-ready state and again before the commit, so execution continued to Task 2 on that pre-approval.

**Plan metadata:** the docs commit that carries this SUMMARY (and a second commit for STATE.md, ROADMAP.md and REQUIREMENTS.md).

## Files Created/Modified

- `AGENTS.md` - Phase 8 status line, new test counts and commands, three-encoder convention with the CC-BY-NC propagation rule.
- `docs/TODO.md` - new Phase 8 section: what shipped per plan, suite counts and skip, regression checks, remaining limitations.
- `README.md` - "Model weights and licences" section (BSD-3, CC-BY-NC-4.0 non-commercial with propagation, MIT).
- `.planning/REQUIREMENTS.md` - ENC-01..05 ticked with one evidence line each; traceability rows.
- `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md` - registry note reworded (no retired path), one sentence naming 08-02, 08-07 and 08-03.
- `experiments/tests/test_benchmark_multi.py` - `scoped_monkeypatch` fixture; three tests no longer call `monkeypatch.undo()`; two tests assert the final run's sidecars land under tmp.
- `src/backend/tests/test_phase3_real_svs.py` - the mechanics test selects the default-encoder cache.

## Decisions Made

- Requirement levels follow committed evidence only. ENC-03 stays at I,S although the 08-02 app run is real: the requirement text is I,S and nothing was rounded up.
- No classification or quality claim for any encoder is made anywhere (TODO, AGENTS, README, REQUIREMENTS).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] A benchmark test overwrote the real id sidecars**
- **Found during:** Task 1 (XR acceptance re-run: the `inputs[]` sha of the TCGA sidecars no longer matched the files)
- **Issue:** three tests in `test_benchmark_multi.py` call `monkeypatch.undo()`, which also dropped the autouse isolation env of `experiments/conftest.py`. The final successful run of `test_benchmark_refuses_missing_upstream_artifacts` (and the sibling missing-manifest test) therefore wrote its synthetic sidecars (9 patches) into the real, git-ignored `experiments/runs/phase8_benchmarks/`, so every full experiments run invalidated the sha256 refs in the committed `phase8_multi_encoder_tcga40x.json`. The committed JSON itself was never modified.
- **Fix:** a `scoped_monkeypatch` fixture (a second `pytest.MonkeyPatch`) is used for the patches that are undone mid-test, and the two final-run tests assert that the sidecars land under the tmp dir. The real sidecars were rebuilt from the cohort registry and the benchmark's own selection (slide ids from the recorded run output, extraction and feature ids from `cohort_extractions_v1.json` and `cohort_features_v1.json`) with the production `build_ids_sidecar` and `canonical_bytes`; both files were written only after their sha256 equalled the `inputs[]` refs of the committed JSON (the JPEG one first try; the J2K one with `resnet_parity: null`, which the J2K block has). The CMU-1 sidecar was never touched.
- **Files modified:** `experiments/tests/test_benchmark_multi.py`
- **Verification:** all three sidecar shas equal the committed refs; `test_benchmark_multi.py` 32 passed with the sidecar mtime unchanged; a full experiments run (475 passed) left all three sidecar mtimes unchanged and the shas equal.
- **Committed in:** `10e0bfa`

**2. [Rule 1 - Bug] Real-embeddings mechanics test picked a 768-d cache**
- **Found during:** Task 1 (first backend run: `IncompatibleCheckpointError: embedding_dim: model expects 1024, features have 768`)
- **Issue:** `test_real_embeddings_flow_through_mil_predictor` took the newest cache of the CMU-1 extraction. Since the 08-02 app run that extraction also holds ConvNeXtV2-T and Swin-T caches, so the newest one is 768-d. The test is mechanics-only and nothing about the product was wrong.
- **Fix:** the test filters on `encoder_id == DEFAULT_ENCODER_ID`.
- **Files modified:** `src/backend/tests/test_phase3_real_svs.py`
- **Verification:** backend re-run, 196 passed, 0 skipped.
- **Committed in:** `defe2b4`

**3. [Plan state differs from the plan text] 07-CONTEXT.md needed no edit; 09-CONTEXT.md needed less than planned**
- **Found during:** Task 3 reads
- **Issue:** the stale wording the plan lists was already corrected by earlier planning commits: 07-CONTEXT already reads "Phase 8 D-35 replaces `encoders[0]`", and 09-CONTEXT already names `test_inference.py::test_multi_encoder_contract_refused_before_extraction`. The only remaining match of the plan's verify grep was a historic note in 09-CONTEXT quoting the retired `coverage.json` path.
- **Fix:** that note was reworded without the path, and the requested sentence naming 08-02, 08-07 and 08-03 was added. 07-CONTEXT is unchanged (the three verify greps print 0).
- **Files modified:** `.planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md`
- **Committed in:** `3d7a82c`

**Plan text facts that did not hold (recorded, no action needed):** the existing AnalysisPanel tests number 14, not 13 (08-10 SUMMARY notes the same); the suite deltas exceed the CONTEXT estimates (above).

---

**Total deviations:** 3 (2 Rule 1 bugs, 1 plan-state difference)
**Impact on plan:** both bugs were test defects; fixing them was needed for "every suite green" and to keep the committed benchmark's sidecar refs verifiable. No scope creep: no production code changed.

## Issues Encountered

- The real id sidecars are git-ignored and had no backup, so reconstruction was by recomputation. It was accepted only because the recomputed bytes hash to the digests committed in the benchmark JSON; had they differed, the evidence would have been marked unverifiable instead.
- The working tree carries Phase 10 files from a concurrent session (`10-0x-PLAN.md`, `10-PATTERNS.md`) and `.planning/milestone.lock`; none was staged, edited or reverted.

## Known open items (carried honestly, also in `docs/TODO.md`)

- V0-versus-V1..V4 resolution confound (ResNet-50 at 256 px, dual-path encoders GPU-resized to 224).
- The ConvNeXtV2-T CC-BY-NC-4.0 non-commercial restriction propagates to every dual-path checkpoint.
- Phase 9 (09-02) must remove or invert the API multi-encoder predict guards and Phase 5's pipeline guard, and bump `INFERENCE_PIPELINE_VERSION` once.
- 08-03 observed a system-wide swap increase of +8.4 MiB during the cohort run (swap area already near full), cause unattributed.
- `qc_final_v1.json` has no `.sha256` sidecar.
- AGENTS.md test counts were stale (1427/177/426/24); now updated.
- Two known-intermittent src/ai tests remain logged in `deferred-items.md`.

## User Setup Required

None - no external service configuration required. No new `WSI_*` setting was introduced, so nothing is owed for `.env.example` (blocked for agents).

## Known Stubs

None. No stub, skipped test or unrun `<verify>` was introduced; the one skip (`test_filelock.py:133`) is the existing platform skip.

## Threat Flags

None. No network endpoint, auth path, file-access pattern or schema at a trust boundary was added; T-08-69 (one evidence line per requirement) and T-08-70 (final `assert_committed_json_clean` and grep gates, all clean) are mitigated as planned.

## Next Phase Readiness

- Phase 8 plan set complete (18/18); ready for phase verification.
- Phase 9 inputs are in place: `cohort_features_v1.json` N/N for resnet, ConvNeXtV2-T and Swin-T, `extract_features_multi`, the licence record, and the hand-off wording in 09-CONTEXT.md.

## Self-Check: PASSED

- Created/modified files exist: AGENTS.md, docs/TODO.md, README.md, `.planning/REQUIREMENTS.md`, 09-CONTEXT.md, `experiments/tests/test_benchmark_multi.py`, `src/backend/tests/test_phase3_real_svs.py` (all FOUND).
- Commits exist: `10e0bfa`, `defe2b4`, `1e2dfbd`, `947dc99`, `3d7a82c` (all FOUND).
- Plan `<verification>`: all suites green (table above), exit-checklist evidence recorded; the three task verify commands exit 0.

---
*Phase: 08-dual-path-encoders-cohort-features*
*Completed: 2026-10-17*
