---
phase: 08-dual-path-encoders-cohort-features
plan: 16
subsystem: real-data-benchmark
tags: [real-data, benchmark, cmu1, tcga-40x, j2k, thermal, gpu, cohort-projection]

requires:
  - phase: 08-dual-path-encoders-cohort-features
    provides: "08-01/08-02 multi-encoder extraction and real CMU-1 dual caches; 08-15 benchmark CLI with --auto-select 40x, thermal loop, cold-read labelling and cohort_parameters (D-43)"
provides:
  - "experiments/benchmarks/phase8_multi_encoder_cmu1.json: REAL-VERIFIED CMU-1 multi-encoder benchmark (role label cmu1)"
  - "experiments/benchmarks/phase8_multi_encoder_tcga40x.json: REAL-VERIFIED TCGA 40x JPEG + J2K benchmark with 30-minute thermal block and cohort_projection"
  - "Measured overnight parameters for 08-03: num_workers 4, projected_hours_dual 3.23, split_across_nights false"
affects: [08-03, 08-17, 08-18]

actuals:
  tokens: 16000
  tasks: 3
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Real benchmarks run detached with output to a git-ignored scratch log; exit code and artefacts verified afterwards"
    - "Committed benchmark files carry role labels and aggregates only; ids live in git-ignored sidecars under experiments/runs/phase8_benchmarks/"

key-files:
  created:
    - experiments/benchmarks/phase8_multi_encoder_cmu1.json
    - experiments/benchmarks/phase8_multi_encoder_tcga40x.json
  modified: []

key-decisions:
  - "D-43 worker rule chose 4 workers for the overnight cohort run (JPEG read_wait_share at 2 workers 0.084, J2K 0.515; memory evidence ok at 4 workers on both compressions)"
  - "Cohort projection: 1,534,322 patches, dual path 3.23 h at 4 workers (JPEG 141.94 patches/s, J2K 123.36 patches/s), split_across_nights false"

requirements-completed: []

coverage:
  - id: D1
    description: "CMU-1 multi-encoder benchmark committed REAL-VERIFIED: three caches from one pass (4524 rows), resnet identity parity, fp16 precision parity, throughput, read-wait share, VRAM and memory fields, role labels only"
    requirement: "ENC-05"
    verification:
      - kind: other
        ref: "plan Task 2 automated verify (assert_committed_json_clean + key asserts + inputs sha + grep gates + experiments/tests/test_benchmark_json_hygiene.py)"
        status: pass
    human_judgment: false
  - id: D2
    description: "TCGA 40x JPEG + J2K multi-encoder benchmark committed REAL-VERIFIED: configs at 2 and 4 workers on both slides, 30-minute thermal block with drift and throttling attribution, 256-row precision parity, cohort_projection, input refs matching the sidecar files"
    requirement: "ENC-05"
    verification:
      - kind: other
        ref: "plan Task 3 automated verify (assert_committed_json_clean + key asserts + cv_split_v1/cohort_extractions_v1 shas + precision parity + grep gates + hygiene test)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Whether the measured numbers justify the overnight parameters (4 workers, single night) for the cohort run"
    requirement: "ENC-05"
    verification: []
    human_judgment: true
    rationale: "The D-43 rule output is mechanical, but accepting 4 workers on a laptop with 6 GiB available RAM for an unattended multi-hour run is a judgment call for the 08-03 operator"

duration: 38min
completed: 2026-10-17
status: complete
---

# Phase 8 Plan 16: Real CMU-1 and TCGA 40x Benchmarks Summary

**REAL-VERIFIED multi-encoder benchmarks on the RTX 3050 laptop: CMU-1 triple path 123 patches/s, TCGA 40x JPEG dual 142 and J2K dual 123 patches/s at 4 workers, 30-minute thermal drift 1.54 percent (power cap only), projecting the 1.53M-patch cohort dual run at 3.23 h in one night**

## Performance

- **Duration:** 38 min (GPU time: CMU-1 about 1 min, TCGA about 35 min)
- **Started:** 2026-10-17T12:47Z
- **Completed:** 2026-10-17T13:25Z
- **Tasks:** 3 (1 user decision, 1 tracer, 1 auto)
- **Files modified:** 2 (both new committed JSONs)

## Task 1 decision (recorded verbatim)

The blocking-human checkpoint (approve the real benchmark session on the GPU) was presented to the user by the orchestrator before dispatch. The user's reply, verbatim: **"approve"** (2026-10-17). Task 1 has no code commit. Power state measured by the benchmarks themselves: AC online true, power profile `performance` (also read before launch with `powerprofilesctl get`).

## Accomplishments

- CMU-1 (role `cmu1`, 4524 patches, 20x JPEG): all encoders read once; `--multi` full extraction wrote three caches from one pass (resnet 18.38 MB, convnextv2 13.88 MB, swin 13.88 MB), `rows_loaded` 4524, `resnet_parity.feature_id_equal` true (min cosine 1.0 against the existing 08-02 resnet cache `feat_4f087f39734f8c14`), fp16 precision parity on 256 rows passes for all three encoders (min cosine 0.999905 swin, 0.999968 convnextv2, 0.999989 resnet).
- TCGA 40x (JPEG role `tcga_40x_bench_a`, 12,591 patches, 0.2525 mpp; strict J2K role `tcga_j2k_bench_b`, 8,516 patches, 0.252 mpp; D-42 candidates 44 JPEG and 74 J2K, no relaxation): configs at 2 and 4 workers on both slides, cold and warm reads, cold full extraction, 30-minute thermal block (60 samples), 256-row TCGA precision parity passes (min cosine 0.999921 swin, 0.99999 convnextv2, 0.999994 resnet), `cohort_projection` filled.
- Both committed files pass `assert_committed_json_clean`, the two grep gates (`TCGA-` count 0, internal-id regex count 0) and `experiments/tests/test_benchmark_json_hygiene.py` (4 passed); ids are in the three git-ignored sidecars.

## Headline numbers

### CMU-1 (warm, 2 workers, batch 32, fp16-autocast)

| Config | patches/s | read_wait_share | peak VRAM alloc / reserved MiB | process-tree PSS peak MiB |
|--------|-----------|-----------------|--------------------------------|---------------------------|
| resnet single | 491.84 | 0.083 | 501.2 / 638.0 | 1525.7 |
| convnextv2 single | 273.41 | 0.041 | 759.3 / 1156.0 | 1668.7 |
| swin single | 344.30 | 0.051 | 658.4 / 1156.0 | 1721.6 |
| dual (convnextv2 + swin) | 159.33 | 0.024 | 759.3 / 1156.0 | 1731.2 |
| triple (full set) | 123.36 | 0.019 | 759.3 / 1156.0 | see JSON |

- Raw read: 608 (0 workers), 1039 (2), 1609 (4) patches/s. Cold full extraction 36.5 s (124.31 patches/s, read_wait_share 0.0037), cache hit 2.2 ms. System available RAM minimum about 6.0 GiB, swap delta 0. Research comparison (VISION 7.1): dual 140-151, triple 117-118 patches/s; measured values are at or above it.

### TCGA 40x (cold passes, per the 08-15 design)

| Config | JPEG 2w | JPEG 4w | J2K 2w | J2K 4w |
|--------|---------|---------|--------|--------|
| resnet single | 173.41 | 270.74 | 84.87 | 133.57 |
| convnextv2 single | 177.36 | 221.94 | 82.01 | 123.19 |
| swin single | 180.12 | 259.21 | 81.07 | 129.77 |
| dual patches/s | 148.68 | 141.94 | 79.30 | 123.36 |
| triple patches/s | 107.34 | 99.91 | 78.46 | 108.85 |
| dual read_wait_share | 0.084 | 0.096 | 0.515 | 0.241 |
| triple read_wait_share | 0.058 | 0.072 | 0.377 | 0.132 |

- Raw reads (patches/s, cold then warm): JPEG 2 workers 194.6 / 199.0, 4 workers 328.9 / 344.4; J2K 2 workers 79.6 / 79.8, 4 workers 140.8 / 143.5. J2K reading is the bottleneck: at 2 workers its dual read_wait_share is 0.515.
- Memory evidence at 4 workers (dual configs): process-tree PSS peak 1889.7 MiB (JPEG) and 2007.8 MiB (J2K), swap delta -0.0 MiB, available RAM minimum 5361.7 and 5348.5 MiB. Single-encoder configs at 4 workers on JPEG showed swap deltas up to +92.3 MiB; the rule reads the dual configs.
- Peak VRAM: allocated 759.3 MiB, reserved 1156 MiB (JPEG) and 1434 MiB (J2K). Cold full extraction of the JPEG slide: 111.2 s, 12,591 rows, three caches (51.0, 38.5, 38.5 MB), 113.39 patches/s, read_wait_share 0.0048, cache hit 2.1 ms. Resnet identity parity true (min cosine 1.0).
- Thermal (dual config at 2 workers over the JPEG slide, 30 min, 30 s samples, AC online, performance profile): rate first 5 min 160.6, last 5 min 158.12, `drift_pct` 1.54. Temperature 78 to 82 C, SM clock 1822 to 1867 MHz, 79.5 W; every sample carries `clocks_event_reasons_active` 0x4 (software power cap) and `hw_thermal_slowdown` / `sw_thermal_slowdown` false, so the small drift is power-cap-limited, not thermal throttling.
- D-43 inputs and outcome: `read_wait_share_w2` JPEG 0.084 and J2K 0.515, `memory_ok_w4` true for both, rule chose `num_workers` 4. Projection: 1,534,322 patches (JPEG 747,552 at 141.94 patches/s, J2K 786,770 at 123.36 patches/s), `projected_hours_dual` 3.23, `split_across_nights` false.

## Real-data gate check (Task 3 precondition, recorded)

- `data/raw/tcga_nsclc/qc/qc_final_v1.json` status `complete`.
- `sha256sum -c cohort_extractions_v1.json.sha256 cv_split_v1.json.sha256` in `data/splits/tcga_nsclc_luad_lusc`: both OK.
- Committed input refs `cv_split_v1` and `cohort_extractions_v1` shas equal the files (checked by the verify command); the two TCGA sidecar refs are present. Lease held 2131.73 s on the TCGA run; GPU free beforehand (3.1 GiB free, no compute processes), lease free, Ollama idle (nothing loaded, nothing unloaded, no foreign processes).

## Task Commits

1. **Task 1: [USER] approve the real benchmark session** - no commit (user reply "approve" recorded above)
2. **Task 2: CMU-1 benchmark (tracer)** - `166cd48` (bench)
3. **Task 3: TCGA 40x JPEG + J2K benchmark with 30-min thermal run** - `4a13089` (bench)

**Tracer feedback gate:** the tracer's automated verify (assert_committed_json_clean, key asserts, inputs sha, both grep gates, hygiene test) passed before and after the commit; the user's standing Phase 8 pre-approval of tracer gates was applied and execution continued to Task 3.

**Plan metadata:** recorded in the docs commit that follows this file.

## Files Created/Modified

- `experiments/benchmarks/phase8_multi_encoder_cmu1.json` - REAL-VERIFIED CMU-1 multi-encoder benchmark, role labels only (9.0 kB)
- `experiments/benchmarks/phase8_multi_encoder_tcga40x.json` - REAL-VERIFIED TCGA 40x JPEG + J2K benchmark with thermal block and cohort_projection (55.0 kB)
- Git-ignored (not committed): `experiments/runs/phase8_benchmarks/phase8_bench_ids_{cmu1,tcga_40x_bench_a,tcga_j2k_bench_b}.json`

## Decisions Made

None beyond those recorded in `key-decisions` (the worker count and projection are outputs of the 08-12/08-15 rule, not new choices).

## Deviations from Plan

None - plan executed exactly as written. (The plan estimated 60-75 min for the TCGA run; it took about 35 min because the thermal loop and configs ran faster than the estimate.)

## Issues Encountered

- Shell quoting: the first post-run verify used an unquoted `$PWD`-based interpreter path (repository path contains a space) and failed with exit 127; it was re-run with a relative interpreter path and passed. No effect on artefacts.
- `requirements.ready-ids` reported 0/3 ready for ENC-05, ENC-02 and ENC-04 because sibling plans in this phase (08-03, 08-17, 08-18 and others) also declare them and have no SUMMARY yet; they were not marked complete here. ENC-05's benchmark part (ROADMAP SC3, second sentence) is delivered by this plan.

## User Setup Required

None - no external service configuration required.

## Known Stubs

None.

## Threat Flags

None. T-08-59 (committed JSON disclosure): writer profiles, `assert_committed_json_clean`, both grep gates and the hygiene test all clean on both files. T-08-60 (gate skipped): gate check recorded above, input shas verified. T-08-61 (precision drift): 256-row parity passed on TCGA rows for all three encoders, so no D-18 fallback was needed. T-08-62 (GPU/RAM DoS): user approval, lease held, no parallel suites, memory sampler evidence committed.

## Next Phase Readiness

- 08-03 (overnight cohort run) can use `num_workers` 4, dual path about 3.23 h, one night. J2K slides are about 13 percent slower than JPEG at 4 workers and read-bound at 2 workers.
- Note for the operator: the thermal run was power-cap-limited at 80 W on AC with the performance profile; unattended overnight runs should keep AC power and the same profile.

## Self-Check: PASSED

- Files exist: both committed benchmark JSONs and the three git-ignored sidecars.
- Commits exist: `166cd48`, `4a13089`.
- Both Task verify commands exit 0; TCGA-barcode and internal-id greps give 0 on both files; sidecars confirmed git-ignored (`.gitignore:239`).

---
*Phase: 08-dual-path-encoders-cohort-features*
*Completed: 2026-10-17*
