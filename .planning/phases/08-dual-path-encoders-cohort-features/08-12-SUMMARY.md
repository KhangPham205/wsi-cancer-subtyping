---
phase: 08-dual-path-encoders-cohort-features
plan: 12
subsystem: benchmark-artifacts
tags: [benchmark-artifacts, r-43, shape-fixture, xr-09, worker-rule, torch-free]

requires:
  - phase: 06-tcga-cohort
    provides: "wsi_ai.privacy (assert_committed_json_clean, assert_public_payload_clean, artifact_ref) and the R-43 shape fixture"
  - phase: 08-dual-path-encoders-cohort-features
    provides: "D-02 encoder ids (08-04), ProcessTreeMemorySampler key names (08-11)"
provides:
  - "wsi_ai.features.multi_encoder_benchmark: torch-free write_benchmark_artifacts (sidecars first, committed file last), build_ids_sidecar, canonical_bytes, sidecar_dir, BenchmarkArtifactError(code), cohort_parameters"
  - "committed_artifact_shapes.py aligned with the real payload: D-02 encoder ids, D-49 memory keys, ten software keys, thermal, cohort_projection.by_compression, j2k block"
  - "experiments hygiene test pinning every committed phase8_multi_encoder_benchmark/1.0 file to the deep key tree of its slide_role fixture"
affects: [08-03, 08-14, 08-15, cohort-features-cli, benchmark-cli]

actuals:
  tokens: 11300
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Writer computes sidecar bytes and sha first; committed inputs[] refs are derived from the exact bytes written"
    - "Both privacy profiles run on the JSON round-trip of exactly what would be written, before any byte is written"
    - "Deep key tree (lists through their first element) compared between writer output and the shape fixture"

key-files:
  created:
    - src/ai/wsi_ai/features/multi_encoder_benchmark.py
    - src/ai/tests/test_multi_encoder_benchmark.py
  modified:
    - src/ai/tests/fixtures/committed_artifact_shapes.py
    - experiments/tests/test_benchmark_json_hygiene.py

key-decisions:
  - "Dual-config rate for projected_hours_dual is taken at the chosen worker count (2 or 4), per compression"
  - "split_across_nights follows the published 2-decimal projected_hours_dual (8.002 h rounds to 8.0 and does not split)"
  - "Missing dual configs raise ValueError; missing memory/read_wait values fail closed to 2 workers"
  - "write_benchmark_artifacts works on a copy: the caller's payload dict is not mutated; inputs[] is built from the sidecar bytes"

patterns-established:
  - "A schema change edits the shape fixture and the writer in one commit; the writer never weakens a scanner (06 D-56)"
  - "Synthetic-tested measurements are refused under <repo>/experiments/benchmarks by the writer itself, not by the caller"

requirements-completed: [ENC-05]

coverage:
  - id: D1
    description: "Benchmark writer computes sidecar bytes/sha, sets inputs[] refs, scans both profiles, then writes atomically; written key trees equal the shape fixtures"
    requirement: ENC-05
    verification:
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_benchmark.py#test_writer_round_trip_matches_fixture_shapes"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_benchmark.py#test_tcga_write_matches_fixture_with_j2k_sidecar"
        status: pass
    human_judgment: false
  - id: D2
    description: "Identifiers in the committed payload or a path/barcode in a sidecar raise privacy_leak and write nothing; synthetic payloads refused under experiments/benchmarks; invalid payloads refused; sidecars canonical"
    requirement: ENC-05
    verification:
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_benchmark.py#test_injected_slide_id_writes_neither_file"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_benchmark.py#test_synthetic_refused_in_committed_benchmarks_dir"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_benchmark.py#test_canonical_sidecar_bytes_stable_and_ref_order"
        status: pass
    human_judgment: false
  - id: D3
    description: "Shape fixture edited with the writer (D-02 ids, D-49 memory, software keys, thermal, J2K, per-compression projection); test_privacy stays green"
    requirement: ENC-05
    verification:
      - kind: unit
        ref: "src/ai/tests/test_privacy.py"
        status: pass
    human_judgment: false
  - id: D4
    description: "cohort_parameters applies the D-43 worker rule (F-05 swap reading) and the 8.0 h split boundary"
    requirement: ENC-05
    verification:
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_benchmark.py#test_cohort_parameters_worker_rule_boundaries"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_multi_encoder_benchmark.py#test_cohort_parameters_projection_and_split_boundary"
        status: pass
    human_judgment: false
  - id: D5
    description: "Committed-benchmark hygiene test checks the deep key tree of each phase8_multi_encoder_benchmark/1.0 file against its slide_role fixture"
    requirement: ENC-05
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmark_json_hygiene.py#test_benchmark_envelope_accepts_measurement_schemas"
        status: pass
    human_judgment: false

duration: 45min
completed: 2026-10-17
status: complete
---

# Phase 8 Plan 12: Benchmark artifact writer, shape fixture and D-43 worker rule Summary

**Torch-free Phase 8 benchmark writer (sidecar sha, then refs, then both privacy profiles, then atomic writes) with the R-43 shape fixture edited to the real payload and the D-43 overnight worker rule as a tested `cohort_parameters` function**

## Performance

- **Duration:** about 45 min
- **Completed:** 2026-10-17
- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files modified:** 4 (2 created, 2 modified)

## Accomplishments

- `write_benchmark_artifacts` refuses before writing: invalid payload, `privacy_leak` (committed profile on the payload, registry profile on each sidecar; pointers only, never matched text or paths) and `synthetic_in_committed_dir`. Sidecars are written atomically first, the committed file last; `inputs[]` carries `artifact_ref("phase8_bench_ids_<role>", sha256 of the written bytes)` followed by `extra_inputs`.
- The shape fixture now matches the real payload: `_BENCH_ENCODERS` are the D-02 ids, the D-49 memory block is on every `read_throughput[]` and `configs[]` entry (which also gain `cold`), `software` has the ten `software_versions()` keys, and the TCGA shape carries `thermal`, `cohort_projection.by_compression`, `j2k` (role `tcga_j2k_bench_b`) and four `inputs[]` refs (ids for both roles, `cv_split_v1`, `cohort_extractions_v1`). `test_privacy.py` stays green on the edited fixtures.
- `cohort_parameters(tcga_payload)` implements D-43: 4 workers only when some dual 2-worker config has `read_wait_share` > 0.10 and every dual 4-worker config (JPEG and J2K) has `system_mem_available_min_mib >= 1024`, `process_tree_peak_pss_mib <= 3584` and `swap_used_delta_mib <= 0`; missing values fail closed to 2. `projected_hours_dual` is rounded with `round(x, 2)`; `split_across_nights` is that figure `> 8.0`.
- `experiments/tests/test_benchmark_json_hygiene.py` compares the deep key tree of every committed `phase8_multi_encoder_benchmark/1.0` file with the fixture of its `slide_role` (unknown role: AssertionError "unknown slide_role").

## Task Commits

1. **Task 1 (tracer): writer path end to end plus fixture edit** - `fc04617` (feat)
2. **Task 2: refusals and canonical sidecars** - `6a7fd29` (test; behaviour already shipped by the tracer, see Deviations)
3. **Task 3 RED: failing tests for the D-43 worker rule** - `26d299f` (test)
4. **Task 3 GREEN: `cohort_parameters` and the hygiene key-tree check** - `897f741` (feat)

**Tracer feedback gate:** pre-approved by the user's standing Phase 8 decision; the tracer's automated verify (`test_multi_encoder_benchmark.py`, `test_privacy.py`, `test_benchmark_json_hygiene.py`) was re-run after the commit and passed, then expansion continued.

## Files Created/Modified

- `src/ai/wsi_ai/features/multi_encoder_benchmark.py` - constants, `BenchmarkArtifactError`, sidecar builder, canonical bytes, writer, `cohort_parameters`.
- `src/ai/tests/test_multi_encoder_benchmark.py` - key-tree round trips, refusal matrix, canonical sidecar and ref order, worker-rule boundary rows, projection and split boundary, dual-config requirements.
- `src/ai/tests/fixtures/committed_artifact_shapes.py` - Phase 8 shapes aligned with the writer (see Accomplishments).
- `experiments/tests/test_benchmark_json_hygiene.py` - `_deep_key_tree` and the per-role fixture check.

## Decisions Made

- Dual rates for the projection come from the dual config at the chosen worker count; the 2-worker configs decide the read-wait condition, the 4-worker configs decide the memory condition. Both counts must exist for both compressions or `cohort_parameters` raises `ValueError` naming the missing config.
- The split flag uses the rounded, published `projected_hours_dual` so the committed number and the flag cannot disagree (8.002 h publishes as 8.0 and does not split).
- The writer serialises with `allow_nan=False`; a NaN or non-serialisable value is `invalid_payload`, not a silently invalid JSON file.
- The J2K sidecar is accepted only for `tcga_40x_bench_a` payloads and only after the payload's own role; any other key set is `invalid_payload`.

## Deviations from Plan

**1. [Process - TDD gate] Task 2 RED gate not reproducible as a failing test**
- **Found during:** Task 2
- **Issue:** The plan's Task 1 action already specifies the full refusal behaviour (privacy profiles, synthetic rule, invalid payload), so the Task 2 tests passed on first run, which the TDD fail-fast rule flags.
- **Fix:** Investigated rather than skipping: the behaviour is real, delivered by the tracer. Added mutation checks instead of a RED commit: removing the committed-profile scan, the synthetic rule, or the sidecar scan each makes the new tests fail (verified, then restored with `git checkout -- <file>`). Task 2 is therefore a single `test(...)` commit.
- **Files modified:** none beyond the test file
- **Verification:** three mutations each produced failing tests; unmutated module passes
- **Commit:** `6a7fd29`

**2. [Rule 1 - Bug] RED commit for Task 3 failed for the wrong reason**
- **Found during:** Task 3 RED
- **Issue:** The test helper used `**` expansion with tuple keys, raising `TypeError` instead of failing on the missing `cohort_parameters`.
- **Fix:** Changed the helper to take a dict, confirmed all cohort tests then failed with `AttributeError` on the missing function, and amended the local RED commit before continuing (`26d299f`).
- **Files modified:** `src/ai/tests/test_multi_encoder_benchmark.py`
- **Commit:** `26d299f`

---

**Total deviations:** 2 (1 TDD-process note, 1 test-harness bug). **Impact:** none on scope; ENC-05 writer and rule delivered as specified.

## Issues Encountered

- `ruff check` from the repository root and from `src/ai` disagree on import grouping for `from fixtures...` versus `wsi_ai`; the new test file follows the `src/ai/pyproject.toml` config (the owning package). `tests/test_privacy.py` already carries an I001 under that config (pre-existing, untouched).
- The experiments suite takes about 8 minutes; it was run once at the end.

## Verification

- `cd src/ai && python -m pytest tests/test_multi_encoder_benchmark.py tests/test_privacy.py tests/test_cohort_batch.py -q` green (199 tests together; the new file has 46).
- `cd experiments && python -m pytest tests/test_benchmark_json_hygiene.py -q`: 4 passed.
- Full experiments suite: 426 passed (matches the pre-Phase-8 baseline).
- Acceptance greps: `def write_benchmark_artifacts` 1, `def cohort_parameters` 1, torch/timm imports 0, `convnextv2_base_fcmae_in22k` 0, `convnextv2_tiny_in22k_imagenet` 2, `process_tree_peak_pss_mib` 1, `rss_peak_mib` 0, `PHASE8_BENCH_TCGA40X` in the hygiene test 6, `synthetic_in_committed_dir` 3.

## User Setup Required

None - no external service configuration required.

## Threat Flags

None. The mitigations T-08-13..T-08-16 are implemented (committed profile before any write; registry profile for sidecars under `experiments_runs_dir()/phase8_benchmarks` via `assert_run_dir_allowed`; synthetic refusal; sidecar digest from the exact bytes written).

## Known Stubs

None. All fixture values are intentionally synthetic and identifier-free (documented in the fixture docstring); nothing is reported as a measurement.

## Next Phase Readiness

- 08-14/08-15 can call `build_ids_sidecar` / `write_benchmark_artifacts` and fill `cohort_projection` from `cohort_parameters`; 08-03 can call `cohort_parameters` on the committed 40x file.
- 08-15 must measure the dual config at 2 and 4 workers for both the JPEG slide and the J2K block, otherwise `cohort_parameters` raises.

## Self-Check: PASSED

---
*Phase: 08-dual-path-encoders-cohort-features*
*Completed: 2026-10-17*
