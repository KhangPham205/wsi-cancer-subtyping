---
phase: 10-explainability-screening-output-ui
plan: 37
subsystem: experiments
tags: [gap-closure, real-verified, performance, tile-latency, frame-time, success-criterion-2, not-met, xai-03]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "10-33 reader-pool fix (overview and patch reads no longer wait on the tile lock), 10-34 App changes, 10-35 viewer changes, 10-30 baseline measurements"
provides:
  - "heatmap_overhead.json re-measured with the byte-identical D-54 instrument on cmu1 and dense after the 10-33 fix (gate (a) NOT MET on both roles, comparability (b) holds on cmu1)"
  - "heatmap_frame_time.json re-measured on the post-10-34/10-35 viewer (D-53 MET at DPR 1 and DPR 2)"
  - "Recorded user decision 'Select: investigate' and the residual-cause evidence for a /gsd-debug session on the tile-latency tail"
affects: [10-38, 10-39, 10-VERIFICATION gap 1, XAI-03]

actuals:
  tokens: 5000
  tasks: 3
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Re-measure with the unchanged instrument and report the gate verdict exactly as the JSON writes it; never re-round, re-run or select by ratio"
    - "Uncommitted stability repeats reported as stability information only"

key-files:
  created: []
  modified:
    - experiments/benchmarks/heatmap_overhead.json
    - experiments/benchmarks/heatmap_frame_time.json

key-decisions:
  - "Select: investigate. Criterion 2 is recorded as NOT MET for the tile half (gate (a) fails on cmu1 and dense) and MET for the frame half; XAI-03 stays Pending; a /gsd-debug session on the residual tile-latency tail (GIL vs lock vs cache) comes before another fix is planned. record-met was not offered because gates.cmu1.ratio_met and gates.dense.ratio_met are both false."

patterns-established:
  - "Decision checkpoints record the option id verbatim with the committed numbers it rests on"

requirements-completed: [XAI-03]

coverage:
  - id: D1
    description: "Tile-latency half of criterion 2 re-measured with the unchanged heatmap_overhead.py on cmu1 and dense and committed identifier-free; the measured outcome is NOT MET (the gate is a recorded result, not a pass)"
    requirement: "XAI-03"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmark_json_hygiene.py and experiments/tests/test_heatmap_overhead.py (34 passed)"
        status: pass
      - kind: other
        ref: "experiments/benchmarks/heatmap_overhead.py --manifest <dense manifest> (run detached, exit 0; blob 7399a4f0 equals d1810b9:experiments/benchmarks/heatmap_overhead.py)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Frame-time half of criterion 2 re-measured on the changed viewer (heatmap-perf.spec.ts then record_frame_time.py), MET at DPR 1 and DPR 2, committed identifier-free"
    requirement: "XAI-03"
    verification:
      - kind: automated_ui
        ref: "playwright test --project=seeded heatmap-perf.spec.ts (1 passed) then experiments/benchmarks/record_frame_time.py"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_benchmark_json_hygiene.py (5 passed)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Decision record: how criterion 2 stands after the gap fixes (user selected 'investigate'; XAI-03 stays Pending)"
    requirement: "XAI-03"
    verification: []
    human_judgment: true
    rationale: "Choosing between recording NOT MET, routing to another gap plan, or opening a debug session on the residual tail is a user judgment; the gate verdicts themselves are automated, but what to do about a failed gate is not"

duration: "about 8h wall-clock (includes waits at the tracer and decision checkpoints)"
completed: 2026-10-20
status: complete
---

# Phase 10 Plan 37: Criterion 2 re-measurement after the gap fixes Summary

**After the 10-33 reader-pool fix the tile-latency gate still fails (cmu1 ratio 1.216, dense 1.497, both above 1.10) while the frame half holds at DPR 1 and 2 (heatmap-on p95 0.4 and 0.5 ms); criterion 2 is recorded NOT MET, XAI-03 stays Pending, and the user chose `Select: investigate`, a /gsd-debug session on the residual tile-latency tail.**

## Performance

- **Duration:** about 8h wall-clock, dominated by waits at the checkpoints; the two measurement runs themselves took minutes
- **Tile run measured_at:** 2026-10-19T19:43:50Z
- **Frame run measured_at:** 2026-10-20T03:25:35Z
- **Completed:** 2026-10-20
- **Tasks:** 3 (Task 3 is the recorded decision)
- **Files modified:** 2

## Outcome (stated plainly)

- Success criterion 2, tile half (D-54 gate (a)): **NOT MET** on both cmu1 and dense.
- Success criterion 2, frame half (D-53): **MET at DPR 1 and DPR 2**.
- Comparability (b) on cmu1: holds (idle p95 11.19 ms within 9.12..13.68 ms).
- XAI-03 stays **Pending**. This plan did not edit REQUIREMENTS.md, the gate, the criterion, or the benchmark scripts.

## Accomplishments

- Re-ran the tile benchmark with the unchanged instrument and committed the scanned JSON with the exact gate verdicts written by `evaluate_gates`.
- Re-ran the frame measurement on the changed viewer and committed the scanned JSON.
- Recorded the user's decision with the numbers it rests on, and the residual-cause evidence for the next step.

## Instrument identity

`experiments/benchmarks/heatmap_overhead.py` blob `7399a4f01ee485f71ef7602a79371f509b403f3e`, equal to `d1810b9:experiments/benchmarks/heatmap_overhead.py` (the instrument 10-30 ran). The gate (ratio limit 1.10, +/-20 % comparability, 11.4 ms baseline), traffic pattern, tile count and run-selection rule are unchanged.

## Tile half (D-54), committed in 58ff187

Detached run, default `--tiles 100 --max-runs 3`, exit 0. Run 1 was comparable and selected (`selected_run` 1); `baseline_comparable` true; `measured_at` 2026-10-19T19:43:50Z. Values are exactly as written in the JSON.

| Role | Honesty | idle p95 | traffic p95 (max) | ratio | ratio_met | comparable | p50 idle / traffic | 10-30 ratio |
|------|---------|----------|-------------------|-------|-----------|------------|--------------------|-------------|
| cmu1 | REAL-VERIFIED | 11.19 ms | 13.61 ms (18.57) | 1.2162645218945487 | false | true (range 9.12..13.68) | 9.92 / 10.22 ms | 16.43 (traffic p95 196.78 ms) |
| dense | SYNTHETIC-TESTED | 3.1 ms | 4.64 ms (9.73) | 1.496774193548387 | false | null | 2.44 / 2.59 ms | 1.63 |

Traffic accounting and overview latency:

- cmu1: 10 traffic cycles, 187 requests, 0 errors, busy_fraction 1.0; cold overview 233.652 ms, warm about 2.7 ms.
- dense: 0 complete cycles (16 requests, 0 errors), busy_fraction 1.0 (as in 10-30); cold overview 46.38 ms, warm about 5.4 ms.

The 10-33 fix removed the dominant effect on cmu1 (traffic p95 196.78 ms in 10-30, 13.61 ms now, ratio 16.43 down to 1.216) and moved dense from 1.63 to 1.497, but neither role meets 1.10.

### Stability repeats (uncommitted, stability information only)

Never committed, never used for selection, never replaced the committed file.

| Repeat | cmu1 idle / traffic p95 (max), ratio | dense idle / traffic p95 (max), ratio |
|--------|--------------------------------------|---------------------------------------|
| 1 | 10.39 / 12.47 ms (21.19), 1.200 | 3.16 / 4.73 ms (11.78), 1.497 |
| 2 | 10.4 / 12.18 ms (21.59), 1.171 | 2.61 / 4.24 ms (11.14), 1.625 |

Across the committed run and both repeats the cmu1 ratio stays in 1.17..1.22 and the dense ratio in 1.50..1.63; the failure is stable, not a one-off.

### Load conditions

load1 0.06 before the committed run and 0.16 after the repeats; no GPU compute process; no Ollama model loaded; no other suite, dev server or Playwright run. `competing_load` is null in the tile JSON because the script writes no such block (the plan's `competing_load` expectation was not met by the script; conditions are recorded here instead).

## Frame half (D-53), committed in 3031f73

`npx vite build`, then the seeded `heatmap-perf.spec.ts` run detached, exit 0 (1 passed); `record_frame_time.py`; hygiene test 5 passed; identifier grep 0. `measured_at` 2026-10-20T03:25:35Z; `frame_half_status` "MET at DPR 1 and DPR 2"; `t0_source` viewport.update.

| DPR | heatmap-on p95 (n) | heatmap-off p95 (n) | on minus off | overlay_ms p95 | long animation frames on / off | status | 10-30 on / off |
|-----|--------------------|---------------------|--------------|----------------|-------------------------------|--------|----------------|
| 1 | 0.4 ms (403) | 0.9 ms (416) | -0.5 ms | 0.1 ms | 0 / 0 | MET | 0.4 / 0.955 ms |
| 2 | 0.5 ms (419) | 1.3 ms (436) | -0.8 ms | 0.1 ms | 0 / 0 | MET | 0.5 / 1.3 ms |

## Decision recorded (Task 3)

User response, verbatim: `Select: investigate`

This selects the option "Open a /gsd-debug session on the residual tile-latency tail before recording anything as met". It rests on these committed numbers: cmu1 ratio 1.216 (ratio_met false), dense ratio 1.497 (ratio_met false), frame half MET at both DPRs. `record-met` was not offered because `gates.cmu1.ratio_met` and `gates.dense.ratio_met` are both false.

Consequences:

- Criterion 2 is recorded NOT MET (tile half); the frame half is MET.
- XAI-03 stays Pending; this plan did not mark it complete. Sibling plans 10-38 and 10-39 also declare XAI-03, and 10-39 decides from the committed evidence and the user's choice.
- Next step after this phase run: a /gsd-debug session on the residual tile-latency tail (GIL vs lock vs cache), before another fix is planned.

### Residual-cause evidence (not proven)

- cmu1: the tail is small in absolute terms (traffic p95 13.61 ms against idle 11.19 ms, a 2.4 ms difference) and the p50 is nearly unchanged (9.92 vs 10.22 ms), so most requests are unaffected and the ratio is driven by the upper tail.
- dense: with a 3.1 ms idle p95 the 1.10 limit leaves about 0.3 ms of headroom; a 1.5 ms tail difference fails it, and p50 moves only 0.15 ms (2.44 vs 2.59 ms).
- Consistent with the plan's GIL-contention hypothesis: a single in-process TestClient benchmark whose traffic thread runs Python continuously (busy_fraction 1.0 on both roles) now contends for the interpreter once reads no longer wait on the tile lock. This is not distinguished from remaining lock or cache effects; the debug session should separate them.

## Task Commits

1. **Task 1 (tracer): Re-run the tile-latency benchmark on cmu1 and dense** - `58ff187` (test). Tracer approved by the user ("approved") before expansion.
2. **Task 2: Re-run the frame-time measurement on the changed viewer** - `3031f73` (test)
3. **Task 3: Record how criterion 2 stands (checkpoint:decision)** - no code commit; the decision is recorded in this SUMMARY.

**Plan metadata:** committed with this SUMMARY and the STATE and ROADMAP updates (see git log, docs(10-37)).

## Files Created/Modified

- `experiments/benchmarks/heatmap_overhead.json` - re-measured tile-latency evidence (schema heatmap-overhead/1.0)
- `experiments/benchmarks/heatmap_frame_time.json` - re-measured frame-time evidence (schema heatmap-frame-time/1.0)

## Decisions Made

- `Select: investigate` (see above). Evidence-first: the gate and criterion are untouched, no override is applied (consistent with the user's 10-30 decision "Record; fix via gap plan").

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking, command form only] Playwright `--project` argument form**
- **Found during:** Task 2 (frame-time re-measurement)
- **Issue:** the plan's literal `npx playwright test --project seeded heatmap-perf.spec.ts` fails because `--project` is variadic and the spec was treated as a second project ("Project(s) heatmap-perf.spec.ts not found", exit 1). No test ran and no measurement was taken.
- **Fix:** re-ran as `npx playwright test --project=seeded heatmap-perf.spec.ts`, exit 0. No code or config changed.
- **Files modified:** none
- **Verification:** 1 passed; record_frame_time.py and hygiene tests passed
- **Committed in:** n/a (command form only)

### Plan-expectation gap (not a code deviation)

- The plan expected a `competing_load` block in the tile JSON; the unchanged script writes none (value null). Load conditions are recorded in this SUMMARY instead, and the script was not edited because the plan forbids changing the instrument.

---

**Total deviations:** 1 auto-fixed (1 blocking, command form only)
**Impact on plan:** none on measurements or committed files.

## Issues Encountered

- The gate failed on both roles after the fix; handled by the plan's designed stop at the decision checkpoint, not by changing the gate.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Phase 10 remains gaps_found for criterion 2 (tile half). XAI-03 Pending.
- Next: /gsd-debug on the residual tile-latency tail (GIL vs lock vs cache), then another gap plan if warranted.
- 10-38 and 10-39 can proceed; 10-39 decides XAI-03 from this committed evidence and the user's choice.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-20*

## Self-Check: PASSED

- FOUND: experiments/benchmarks/heatmap_overhead.json (measured_at 2026-10-19T19:43:50Z, committed in 58ff187)
- FOUND: experiments/benchmarks/heatmap_frame_time.json (measured_at 2026-10-20T03:25:35Z, committed in 3031f73)
- FOUND commits 58ff187 and 3031f73 in git log
- Hygiene and heatmap_overhead tests: 34 passed; identifier grep on the tile JSON: 0
- `git diff --name-only -- .planning/REQUIREMENTS.md .planning/ROADMAP.md` printed nothing before this commit
