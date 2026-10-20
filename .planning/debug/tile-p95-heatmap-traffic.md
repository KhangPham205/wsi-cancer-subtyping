---
status: investigating
trigger: "Phase 10 criterion 2: tile p95 under heatmap traffic is 1.22x idle on cmu1 and 1.50x on dense (limit 1.10) after the 10-33 reader pool; overview reads now come from cache (review WR-01)"
created: 2026-10-20
updated: 2026-10-20
---

## Current Focus

hypothesis: (none yet) candidates: GIL contention from in-process decode/encode of patch and overview reads; a remaining shared lock (OpenSlide library-level, tile cache, render cache); cache eviction or memory pressure; TestClient single-process scheduling artifact
test: (pending)
expecting: (pending)
next_action: gather initial evidence

## Symptoms

expected: |
  Success criterion 2 (XAI-03) tile half, gate D-54: tile p95 under heatmap traffic / idle tile p95 <= 1.10
  on both cmu1 and dense roles, with comparability holding against the Phase 3 baseline (11.4 ms idle).
actual: |
  After 10-33 (dedicated explainability reader handles via SlideManager.lease_reader, own _reader_lock,
  shared_cache=False; _thumbnail / patch_image re-check the cache under reader.lock, never take entry.lock),
  measured by 10-37 (experiments/benchmarks/heatmap_overhead.json):
    cmu1: idle p95 11.19 ms, traffic p95 13.61 ms, ratio 1.216 (was 16.43 before 10-33)
    dense: idle p95 3.1 ms, traffic p95 4.64 ms, ratio 1.497
  Stability repeats: cmu1 1.17..1.22, dense 1.50..1.63. Failure is stable.
  Measurement caveat (10-REVIEW WR-01): max_size snaps to buckets (256, 512, 1024, 2048), so the
  traffic worker's OVERVIEW_SIZES = range(2048, 255, -64) (heatmap_overhead.py:94-95) hits only four
  buckets; after ~4 cycles both overview.jpg calls per cycle are served from the render cache. Only the
  12 uncached patch reads per cycle still reach the slide. So the real residual (with cold overviews)
  is likely larger than measured.
errors: none; gate failure only (gates.cmu1.ratio_met false, gates.dense.ratio_met false)
reproduction: |
  Run experiments/benchmarks/heatmap_overhead.py (in-process TestClient benchmark; idle tile phase vs
  tile phase with TrafficWorker issuing overview.jpg + patch thumbnail requests). Compare gates in the
  output JSON. Fix WR-01 first (cold overview each cycle: purge client.app.state render/thumbnail caches
  per cycle, or touch slide mtime) or any re-measurement is optimistic.
timeline: |
  10-30 instrument: cmu1 ratio 16.43 (reader contention on entry.lock). 10-33 reader-pool fix cut it to
  1.216. Never met 1.10 on either role.
constraints: |
  User decision (verbatim): 'Select: investigate' — separate GIL contention vs remaining lock vs cache
  effects BEFORE planning another fix. Do NOT relax the criterion or the gate; do not edit criterion text.
  If the 1.10 gate turns out unreachable for a single in-process TestClient benchmark, that is a user
  decision (override / reworded gate), surfaced via checkpoint — not something to grant here.
  Do not run concurrent GSD phases in this checkout. Prefer an idle machine for measurements; record load.
relevant_files:
  - src/backend/app/services/explainability_service.py
  - src/backend/app/services/slide_manager.py
  - experiments/benchmarks/heatmap_overhead.py
  - experiments/benchmarks/heatmap_overhead.json
  - .planning/phases/10-explainability-screening-output-ui/10-VERIFICATION.md (truth 2, gap 1)
  - .planning/phases/10-explainability-screening-output-ui/10-REVIEW.md (WR-01)
  - .planning/phases/10-explainability-screening-output-ui/10-33-SUMMARY.md, 10-37-SUMMARY.md

## Eliminated

## Evidence

- timestamp: 2026-10-20 (static read, before any measurement)
  checked: heatmap_overhead.py, viewer_responsiveness.sample_tiles, slide_manager.py, explainability_service.py, tile route, environment
  found: |
    (1) Tile and heatmap handlers are sync routes in ONE process (TestClient portal + anyio threadpool), CPython 3.12.3 with a
    GIL, sys.getswitchinterval()=0.005 s (5 ms). (2) Tile path takes _manager_lock (brief) + entry.lock; heatmap reads take
    _reader_lock (brief) + reader.lock; separate OpenSlide handles, shared_cache=False and openslide_cache_bytes=0 so NO shared
    OpenSlide cache object. render/thumbnail caches (ExplainCaches) are touched only by heatmap code. (3) p95 = lat[int(0.95*(n-1))]
    = lat[94] of 100 = the 6th-largest sample: 6 slow tiles out of 100 move the gate. (4) Dense: traffic worker did only 16 requests,
    0 complete cycles in the sampling window (100 tiles x ~2.5 ms), so the 'traffic' on dense is the FIRST partial cycle (cached
    summary/png/cells, then a cold 2048 overview pair + patch reads). (5) Host: 16 logical CPUs (i5-12500H hybrid P/E), governor
    powersave, turbo enabled; load average 0.45 at session start.
  implication: |
    Lock-level isolation is verifiable by instrumentation (wait time on entry.lock / _manager_lock in the tile path). GIL
    contention predicts a dependence on the switch interval and on in-process pure-Python load; a hardware / frequency / shared
    cache effect predicts the same inflation from a separate-process CPU spinner. Noise floor of a 100-sample p95 is unknown and
    must be measured (idle vs idle).

## Resolution

root_cause:
fix:
verification:
files_changed:
