---
phase: 10-explainability-screening-output-ui
plan: 30
subsystem: testing
tags: [performance, frame-time, tile-latency, playwright, dpr, success-criterion-2, chromium, benchmark]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "WSIViewer perf hook (10-13), heatmap_overhead.py benchmark (10-26), dense fixture (10-28), seeded Playwright harness (10-31)"
provides:
  - "heatmap-perf.spec.ts: D-53 frame_main_ms instrument on dense.tif at DPR 1 and 2, heatmap on versus off"
  - "record_frame_time.py: scanned writer for heatmap-frame-time/1.0"
  - "heatmap_frame_time.json: committed frame-time evidence (frame half MET at DPR 1 and 2)"
  - "heatmap_overhead.json: committed tile-latency evidence (tile gate (a) NOT MET on cmu1 and dense)"
affects: [10-verification, gap-closure-planning, XAI-03, success-criterion-2]

actuals:
  tokens: 11600
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Frame-time instrument reads window.__WSI_PERF__ installed with page.addInitScript; contexts per DPR via deviceScaleFactor; WSI_PERF_CHROMIUM_ARGS adds launch flags and records them in the JSON"
    - "Benchmark JSON writers refuse to write unless scan_public_payload(obj, forbid_internal_ids=True) is empty"

key-files:
  created:
    - src/frontend/tests/browser/heatmap-perf.spec.ts
    - experiments/benchmarks/record_frame_time.py
    - experiments/tests/test_record_frame_time.py
    - experiments/benchmarks/heatmap_frame_time.json
    - experiments/benchmarks/heatmap_overhead.json
  modified: []

key-decisions:
  - "Criterion 2 is recorded as measured: frame half MET at DPR 1 and DPR 2, tile half NOT MET (D-54 gate (a)); the criterion text is not changed and the ROADMAP is not amended"
  - "User decision (verbatim): 'Record; fix via gap plan' - verification reports criterion 2 NOT MET and routes to /gsd-plan-phase 10 --gaps for a backend fix (render the overview outside the tile lock), then a re-measure"
  - "retry-gpu-flags was not needed: frames pass at both DPRs and the tile latency is not GPU-bound"

patterns-established:
  - "Evidence-first close-out: measured status is recorded with numbers; a failing gate routes to gap closure instead of relaxing the criterion"

requirements-completed: []  # XAI-03 declared by this plan, but its performance half (tile gate) is NOT MET; deliberately not marked complete

coverage:
  - id: D1
    description: "Frame-time instrument records frame_main_ms for >= 300 viewport-change frames on dense.tif at DPR 1 and 2, heatmap on and off, with t0_source confirmed"
    requirement: "XAI-03"
    verification:
      - kind: e2e
        ref: "src/frontend/tests/browser/heatmap-perf.spec.ts (npx playwright test heatmap-perf, 3 runs, identical pattern)"
        status: pass
    human_judgment: false
  - id: D2
    description: "record_frame_time.py writes heatmap-frame-time/1.0 only when the public-payload scan is empty"
    requirement: "XAI-03"
    verification:
      - kind: unit
        ref: "experiments/tests/test_record_frame_time.py (15 passed)"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_benchmark_json_hygiene.py (5 passed)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Frame half of success criterion 2 (D-53, frame_main_ms p95 < 16 ms at DPR 1 and DPR 2): MET"
    requirement: "XAI-03"
    verification:
      - kind: e2e
        ref: "experiments/benchmarks/heatmap_frame_time.json per_dpr[*].status == MET"
        status: pass
    human_judgment: false
  - id: D4
    description: "Tile half of success criterion 2 (D-54 gate (a), tile p95 under heatmap traffic <= 1.10 x idle): NOT MET on cmu1 (ratio 16.43) and dense (ratio 1.63)"
    requirement: "XAI-03"
    verification:
      - kind: integration
        ref: "experiments/benchmarks/heatmap_overhead.json gates.cmu1.ratio_met == false, gates.dense.ratio_met == false"
        status: fail
    human_judgment: true
    rationale: "Gate failed; routed to gap closure by user decision. A verifier must re-measure after the backend fix."

duration: 20min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 30: Criterion 2 Measurements Summary

**Frame half of success criterion 2 MET (frame_main_ms p95 0.4-0.5 ms at DPR 1 and 2 on a 31k-cell overlay) but the tile half is NOT MET (CMU-1 tile p95 jumps from 11.98 ms idle to 196.78 ms under heatmap traffic), so criterion 2 is recorded NOT MET and routed to a backend gap-closure plan.**

## Performance

- **Duration:** ~20 min (first task commit 2026-10-19T16:33Z to last 16:40Z, plus measurement and close-out)
- **Started:** 2026-10-19T16:30Z (approx.)
- **Completed:** 2026-10-19T16:51Z
- **Tasks:** 3 (1 tracer, 1 auto/TDD, 1 decision checkpoint)
- **Files modified:** 5 created, 0 modified

## Accomplishments

- Frame-time instrument (D-53) on dense.tif: t0_source `viewport.update` confirmed on OSD 4.1.1, at least 300 viewport-change frames per run, separate contexts at DPR 1 and 2, heatmap on and heatmap off baseline.
- `record_frame_time.py` (TDD, 15 tests) writes the scanned `heatmap-frame-time/1.0` JSON, recording hardware, Chromium version, launch flags and competing load.
- Tile benchmark (D-54) committed for CMU-1 (REAL-VERIFIED) and dense (SYNTHETIC-TESTED), 100 tiles, one committed run.
- Both JSON files pass hygiene: `test_benchmark_json_hygiene.py` 5 passed; grep for `slide_`, `ext_`, `inf_`, `data/`, `TCGA-`, `.svs`, `/home/` prints 0 on both files; both writers' `scan_public_payload` accepted the payloads.

## Measured results

### Frame half (D-53): MET at DPR 1 and DPR 2

Conditions: dense fixture 31,329 cells; Chromium 153.0.8010.12, default launch flags; gate `frame_main_ms` p95 < 16 ms.

| DPR | Heatmap on p95 | Heatmap off p95 | Delta (on - off) | overlay_ms p95 | Status |
| --- | --- | --- | --- | --- | --- |
| 1 | 0.4 ms (n=378) | 0.955 ms (n=390) | -0.555 ms | 0.1 ms | MET |
| 2 | 0.5 ms (n=419) | 1.3 ms (n=436) | -0.8 ms | 0.1 ms | MET |

- At least 300 viewport-change frames per run; long-animation-frame count 0; rAF interval p95 about 16.7-16.8 ms.
- on < off is attributed to tile-cache warm-up order. Read it as "no measurable cost of the heatmap", not as a speed-up.
- `frame_main_ms` excludes style, paint, composite and asynchronous tile decode (D-53); timer resolution is 0.1 ms.
- Two earlier identical runs reproduced the pattern; a third run during the tracer gate gave the same numbers.
- Research F6's 25-30 ms heatmap-off prediction at DPR 2 used a different instrument and did not occur here.

### Tile half (D-54): NOT MET

One committed run, `--tiles 100`.

| Role | Honesty | Idle p95 | Traffic p95 (max) | Ratio (limit 1.10) | Gate (a) | Comparability (b) |
| --- | --- | --- | --- | --- | --- | --- |
| cmu1 | REAL-VERIFIED | 11.98 ms | 196.78 ms (242.6) | 16.43 | NOT MET | 9.12-13.68 ms range: comparable (`baseline_comparable` true) |
| dense | SYNTHETIC-TESTED | 3.06 ms | 4.98 ms (136.14) | 1.63 | NOT MET | n/a |

- `busy_fraction` 1.0 for both (cmu1: 106 requests, 6 cycles, 0 errors; dense: 21 requests, 1 cycle).
- Two uncommitted repeats (no re-selection): cmu1 ratio 19.2 and 20.4, dense 2.67 and 2.81.
- cmu1 p50 is 10.23 ms idle versus 10.63 ms under traffic: the median is unaffected, the tail is hit.
- Cold overview render: 228.0 ms on cmu1, 41.8 ms on dense. Warm endpoints are all under 7 ms.
- Payloads: PNG 1,128 B (cmu1) / 809 B (dense); cells 100,555 B raw / 20,963 B gzip (cmu1), 698,548 B raw / 138,364 B gzip (dense).
- Wording: this SUMMARY does not claim "tile p95 ratio met" for either role. The "not comparable" wording does not apply because comparability (b) holds.

### Load conditions

GPU 0 percent, no Ollama model loaded, nothing else running. Frame run load1 0.64 to 0.60; tile run load1 0.31; repeats about 0.24-0.30. The run logs contain internal ids, are not committed and are not for sharing.

## Task Commits

1. **Task 1 (tracer): frame-time instrument** - `2600e36` (test: spec on dense.tif at DPR 1 and 2, heatmap on versus off), `cb25e8c` (record load around the frame run)
2. **Task 2 (TDD): record script and both JSON files**
   - RED: `cb25e8c` (test: failing tests for record_frame_time)
   - GREEN: `030243e` (feat: record_frame_time.py)
   - Measurements: `6e7e85f` (test: record criterion 2 measurements, frame time and tile latency)
3. **Task 3 (checkpoint:decision): how criterion 2 closes** - decision only, no commit (see below)

**Plan metadata:** committed separately (docs: complete plan).

The tracer feedback gate ran in its autonomous form: the tracer `<verify>` was re-run end to end, passed, and expansion proceeded.

## Files Created/Modified

- `src/frontend/tests/browser/heatmap-perf.spec.ts` - D-53 frame-time spec; `WSI_PERF_CHROMIUM_ARGS` adds Chromium launch flags, recorded in the JSON
- `experiments/benchmarks/record_frame_time.py` - writes the scanned frame-time JSON
- `experiments/tests/test_record_frame_time.py` - 15 tests for the writer
- `experiments/benchmarks/heatmap_frame_time.json` - committed frame-time evidence
- `experiments/benchmarks/heatmap_overhead.json` - committed tile-latency evidence

## Decisions Made

**Task 3 decision (recorded verbatim): "Record; fix via gap plan".**

- The SUMMARY records the frame half MET and the tile gate (a) NOT MET, with the numbers above and the suspected `entry.lock` cause below.
- Verification reports criterion 2 NOT MET and routes to `/gsd-plan-phase 10 --gaps` for a backend fix (render the overview outside the tile lock), followed by a re-measure.
- The criterion text is NOT changed; there is no ROADMAP criterion amendment.
- The plan's pre-written options (accept-recorded / retry-gpu-flags / change-criterion) assumed a DPR 2 frame failure ("NOT MET, environment-limited") that did not occur. The user chose to record the measured status, which is closest to accept-recorded with the correct wording (frame half MET, tile half NOT MET), plus a gap-closure fix. retry-gpu-flags was not needed: frames pass, and tile latency is not GPU-bound.

XAI-03 status: its performance half is NOT met (tile gate), so it is deliberately not marked complete in `requirements-completed`, REQUIREMENTS.md or STATE.md.

## Deviations from Plan

None in code or process. The plan's checkpoint options were written for a different anticipated outcome (see Decisions Made); the executor took no action beyond presenting the measured status and recording the user's choice.

**Total deviations:** 0 auto-fixed.
**Impact on plan:** The measurement evidence is complete and committed. Criterion 2 itself stays open pending the gap plan.

## Gap for verification / gap-closure planning

**Success criterion 2, tile half: NOT MET (D-54 gate (a)).**

- Evidence: `experiments/benchmarks/heatmap_overhead.json`, `gates.cmu1` (ratio 16.43, repeats 19.2 and 20.4) and `gates.dense` (ratio 1.63, repeats 2.67 and 2.81), both against a limit of 1.10. Comparability (b) holds, so the numbers are valid against the 11.4 ms Phase 3 baseline.
- Suspected cause (hypothesis, unproven): tile requests queue behind the cold overview render. Overview and patch reads hold `entry.lock` (D-15), which tile reads also take, and the benchmark requests a new overview size every cycle (worst case: cold overview 228.0 ms on cmu1 matches the 196.78 ms traffic p95 and 242.6 ms max). The median is unaffected (10.23 versus 10.63 ms), consistent with occasional blocking rather than a general slowdown.
- Suggested fix direction: render the overview and patch reads outside the tile `entry.lock`, or otherwise prevent cold overview renders from blocking tile reads (for example a separate lock or a pre-rendered or cached overview).
- After the fix: re-run `heatmap_overhead.py` on an idle machine and re-commit `heatmap_overhead.json`. The frame half does not need re-measuring unless the viewer code changes.
- Route: `/gsd-plan-phase 10 --gaps`.

## Issues Encountered

None blocking. The frame run's on < off ordering looked odd at first; it reproduced across three runs and is explained by tile-cache warm-up order, not a heatmap speed-up.

## Known Stubs

None.

## Threat Flags

None - no new network endpoints, auth paths or trust-boundary surface; both JSON files are public-payload scanned.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Frame-time evidence for criterion 2 is complete and committed.
- Blocker for closing criterion 2 and XAI-03: the tile-lock gap above must be fixed and re-measured through a gap-closure plan.

## Self-Check: PASSED

- FOUND: src/frontend/tests/browser/heatmap-perf.spec.ts, experiments/benchmarks/record_frame_time.py, experiments/tests/test_record_frame_time.py, experiments/benchmarks/heatmap_frame_time.json, experiments/benchmarks/heatmap_overhead.json
- FOUND commits: 2600e36, cb25e8c, 030243e, 6e7e85f

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
