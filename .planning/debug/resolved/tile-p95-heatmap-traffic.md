---
status: resolved
trigger: "Phase 10 criterion 2: tile p95 under heatmap traffic is 1.22x idle on cmu1 and 1.50x on dense (limit 1.10) after the 10-33 reader pool; overview reads now come from cache (review WR-01)"
created: 2026-10-20
updated: 2026-10-20T23:35
---

## Current Focus

bug_class: Mandelbug/Heisenbug-adjacent (non-deterministic tail latency; SBFL skipped, no test spectrum applies)
status_note: root cause established by experiment (Evidence E0-E12); user chose "B: amend how D-54 measures" (parts: separate server+client, paced viewer-like traffic, 20+ paired trials with a CI rule; no absolute dense budget); WR-01 fix committed (1cbd5da); amended instrument implemented and run (E13-E17): cmu1 MET, dense NOT MET, XAI-03 stays Pending
hypothesis: |
  CONFIRMED (benchmark-environment contention, not a product-code defect): tile p95 under heatmap traffic inflates because ANY concurrent
  request stream (heatmap, a /health loop, even a code-free CPU spinner process sharing the logical CPUs) costs the short tile request
  CPU/scheduler/event-loop time proportional to the stream's request rate; cold overview/patch slide reads add a smaller extra (+0.04..0.10
  over the /health floor, larger in a fresh process). Refuted as driver: locks (waits <= 21 us), GIL convoy (switch interval 0.5/5/50 ms changes
  nothing), shared caches (spinner reproduces without touching them), pure noise (idle-vs-idle CI on 1.0).
reasoning_checkpoint:
  hypothesis: "In-process TestClient D-54 instrument: back-to-back traffic (~150 req/s, busy 1.0) from a thread sharing the tile sampler's portal event loop, GIL and logical CPUs inflates tile p95 by the per-request contention cost; the explainability code adds <= ~0.02-0.03 of the ratio over a /health loop"
  confirming_evidence:
    - "cmu1 in-process: heatmap 1.13-1.15 vs /health loop 1.11-1.12 vs none 1.00 (pooled p95 ratios, 3 independent runs, CIs reported)"
    - "same heatmap traffic from a separate process against uvicorn: 1.051 [1.039, 1.064]; paced 15 req/s in-process 1.070; paced 43 req/s 1.100; unpaced 1.131 (monotone in rate)"
    - "code-free spinner in another process sharing the CPUs: 1.18-1.23; pinned away on an E-core: 1.006"
    - "entry.lock wait max 3.9 us, _manager_lock max 21 us over 2000/4000 acquires per condition"
  falsification_test: "a heatmap run that is statistically BELOW the /health loop at equal request rate, or lock waits >= 100 us, or a dependence on the switch interval would contradict it; none observed"
  fix_rationale: "No product-code change can lower the floor set by a trivial handler loop; the in-scope fix is to make the instrument do what it claims (WR-01: cold overviews each cycle) so a re-measurement is honest. The gate disposition (reword, re-instrument out-of-process or paced, waive) belongs to the user"
  blind_spots: "one host (i5-12500H hybrid, powersave/EPP performance, browsers idle in background, load 0.5-2); no root, so CPU frequency/governor not controlled; dense out-of-process still 1.31 (a code-free spinner gives 1.28) and was not decomposed further; real-browser concurrency not measured"
  candidate_causes:
    - "code: remaining lock or shared cache in explainability paths (refuted)"
    - "environment: CPU/scheduler contention of any concurrent request stream on a hybrid laptop CPU (supported)"
    - "config: TestClient in-process instrument design (shared portal loop and GIL) and back-to-back traffic rate (supported)"
    - "data: tile content mix / ordering (controlled by paired blocks and alternating order; no effect)"
  and_gate: "yes, two contributing conditions: (1) the instrument runs sampler and traffic through one TestClient at a non-viewer request rate AND (2) the host CPU has no isolation (shared logical CPUs); removing either one alone brings cmu1 to <= 1.07; dense stays above 1.10 out of process"
test: complete (E0-E17); amended instrument run once as committed evidence, controls recorded as informational
expecting: nothing further in this session; the dense half of the tile gate belongs to a gap-closure plan
next_action: session archived to resolved/; orchestrator to route dense (gate (a) NOT MET under the amended method) to /gsd-plan-phase 10 --gaps and to update the XAI-03 status lines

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

- hypothesis: H3 a remaining lock (entry.lock, _manager_lock, reader lock, cache lock, library-level) delays tiles under heatmap traffic
  evidence: timed lock wrappers over 2000 entry.lock and 4000 _manager_lock acquires per condition: entry.lock wait max 3.9 us, _manager_lock max 21 us, in every condition including the 190 ms GIL-convoy control; read wall minus read CPU is 0.13 ms at p50 (E4, E6a)
  timestamp: 2026-10-20 22:12
- hypothesis: H5 the tail is pure measurement noise (idle-vs-idle spread)
  evidence: idle-vs-idle pooled p95 ratio 0.992..1.013 with CIs on 1.0 in 6 independent runs, per-trial max 1.094; heatmap traffic gives 1.11-1.18 with CIs excluding 1.10. Noise is real but only about +/-9 % per single run on cmu1 and +/-15..40 % on dense (E0, E4, E6a, E7, E11)
  timestamp: 2026-10-20 22:12
- hypothesis: H1 GIL convoy from the heatmap handlers is the driver of the residual
  evidence: a pure-Python spinner thread gives 18.7x (so the mechanism exists) but the heatmap and /health loops give the same 1.11-1.15 at switch intervals 0.5, 5 and 50 ms (E8); stage data show CPU time of the unchanged tile code rising 5-9 %, wait only 0.1-0.6 ms
  timestamp: 2026-10-20 22:29
- hypothesis: hardware placement (E-core, SMT sibling) or power-budget pressure from another active core explains the inflation
  evidence: pinning the harness to one hardware thread of four P-cores does not move heatmap (1.147 -> 1.134) or /health (1.119 -> 1.110); an active spinner on an E-core outside the mask costs nothing (1.006) (E6a)
  timestamp: 2026-10-20 22:19
- hypothesis: the stale or optimistic WR-01 traffic is what makes the gate fail (cold overview would pass)
  evidence: the opposite: with WR-01 fixed the instrument reports a higher number (fresh-process median 1.43, warm 1.28, paired 1.16-1.21 vs 1.23 / 1.14 before); no variant of the traffic meets 1.10 in-process (E2, E10, E11, E12)
  timestamp: 2026-10-20 22:48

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

- timestamp: 2026-10-20 22:00-22:02 (E0+E1+E2, scratch harness exp.py tag E0_E1_E2, raw in scratchpad E0_E1_E2.json)
  checked: |
    Interleaved paired trials, 20 repeats x 3 conditions, 100 idle tiles + 100 tiles under condition per trial, same tile block per
    repeat across conditions, alternating idle-first / traffic-first order, cmu1 role, level 15, CPython 3.12.3, switch interval 5 ms,
    all 16 CPUs unpinned. Conditions: none (idle vs idle, no traffic at all = noise floor), heatmap_cached (the 10-37 instrument's
    TrafficWorker verbatim, WR-01 present), heatmap_cold (WR-01 FIXED: overview rendered entries and thumbnails purged every cycle,
    four size buckets walked in turn, so both overview.jpg calls per cycle are cold; summary/png/cells stay cached as in real use).
    Machine load recorded per trial: load_1m 0.9-2.2 (desktop apps: msedge/VS Code, ~0.4 busy CPUs over 1 s samples, GPU util 35 %),
    mean cpu freq 1.5-1.7 GHz sampled at idle, governor powersave (EPP performance).
  found: |
    none (E0 noise floor): per-trial ratio median 1.001, IQR 0.967-1.021, min 0.905, max 1.094 (so one trial can swing ~+/-9 %),
      pooled-p95 ratio 0.992, bootstrap 95 % CI [0.978, 1.007]; idle p95 median 12.3 ms.
    heatmap_cached (E1): per-trial ratio median 1.178, IQR 1.118-1.231, range 1.035-1.330, only 4/20 trials <= 1.10;
      pooled p95 ratio 1.151 CI [1.117, 1.199]; pooled p50 ratio 1.081; pooled p99 13.3 -> 18.4 ms.
    heatmap_cold (E2, WR-01 fixed): per-trial ratio median 1.174, IQR 1.128-1.223, range 1.039-1.285, 2/20 <= 1.10;
      pooled p95 ratio 1.181 CI [1.138, 1.212]; pooled p50 ratio 1.082; pooled p99 13.0 -> 18.1 ms.
    Order (idle-first vs traffic-first) makes no difference in any condition (medians within 0.02).
  implication: |
    (a) H5 (pure measurement noise) is REFUTED as the explanation: idle-vs-idle never exceeded 1.094 and its pooled CI sits on 1.0,
    while heatmap traffic reproduces 1.15-1.18 with CIs that exclude 1.10. The tail inflation is real and stable on this host.
    (b) WR-01 is not the driver: cold overviews (cold overview reads cost ~230 ms for the first heatmap overview) change the ratio by
    0.004, within noise (CIs overlap). Fixing the benchmark's cold-overview traffic makes the number slightly MORE honest but does not
    move the failure. (c) Still unseparated: GIL vs shared TestClient portal/event loop vs lock vs hardware. Note the noise floor of a
    SINGLE 100-tile p95 ratio has a +/-9 % envelope, so a gate of 1.10 on one run is a ~1-sigma test for any true effect near 1.05.

- timestamp: 2026-10-20 22:02-22:12 (E3+E4 controls with instrumented tile path, tag E4_controls, raw in scratchpad E4_controls.json)
  checked: |
    Same paired interleaved design (20 repeats x 6 conditions, n=100/100) with manager.get_tile replaced by a timed copy (identical
    logic; stage wall and thread CPU time of dzg.get_tile / _to_srgb / JPEG encode, lease, lock acquire) and TimedLock wrappers on
    _manager_lock and entry.lock. Conditions: none, heatmap_cached, py_spin_thread (in-process pure-python busy loop, no I/O),
    proc_spin (busy loop in a SEPARATE PROCESS, shares no GIL, no code of the app), cheap_route (in-process thread hammering
    /api/health through the same TestClient), sleepy (a blocked thread; control for mere thread presence). Load per trial 1.5-1.9.
  found: |
    LOCKS (H3): entry.lock wait p50 0.3 us, p99 0.8 us, max 2.8 us under heatmap traffic; _manager_lock max 8 us (n=2000 / 4000
    acquires). Even under the 190 ms GIL-convoy case the lock waits stay under 15 us. No tile ever waited on a lock.
    NOISE: none ratio median 1.007 CI [0.998, 1.024]; sleepy 1.010 [0.988, 1.017] -> a blocked thread costs nothing.
    heatmap_cached: median 1.160, pooled p95 ratio 1.147 [1.117, 1.177] (reproduces the first run).
    py_spin_thread: pooled p95 ratio 18.7 [18.3, 19.1], p50 191 ms vs 10 ms: dispatch_in 63 ms, lease 77 ms, read wall 45.6 ms vs read
      CPU 10.0 ms. This is the classic GIL convoy (each thread hop / C-call re-entry waits one 5 ms switch interval). It proves the
      in-process TestClient tile path is EXTREMELY GIL-sensitive, but the heatmap traffic is nowhere near that regime.
    proc_spin (separate process, NO shared GIL): pooled p95 ratio 1.228 [1.175, 1.263], p50 ratio 1.179; stage read wall == read CPU
      (9.89 vs 9.89 ms p50, idle 8.165): the SAME code simply runs 21 % slower in CPU time, with zero waiting -> a hardware /
      scheduler effect (SMT sibling, E-core placement, frequency/power, shared cache), not a code or lock effect.
    cheap_route: pooled p95 ratio 1.119 [1.093, 1.142]; read CPU 8.19 -> 8.81 ms (+7.6 %), wall 9.21 ms.
    heatmap_cached stage view (p50): read CPU 8.164 -> 8.571 (+5.0 %), read wall -> 8.754 (+7.2 %), so waiting (wall - CPU) is only
      0.18 ms at p50 (0.65 ms at p95 of the read stage; dispatch_in p95 1.56 -> 2.07 ms, lease p95 0.17 -> 0.38 ms).
  implication: |
    H3 (remaining lock) REFUTED: lock wait is three orders of magnitude below the effect. H1/GIL is a real mechanism (18x with a
    spinner) but heatmap traffic holds the GIL far less than a spinner; its GIL share is the smaller part (wait about 0.2 ms p50).
    The larger part of the heatmap-traffic inflation is on-CPU slowdown of the unchanged tile code (read CPU +5 %), the same kind of
    effect that a code-free separate-process spinner produces at +21 %, i.e. H4 (hardware / scheduler: SMT sibling, hybrid E-core,
    frequency) contributes at least as much as the GIL. A non-app CPU hog reproduces and exceeds the gate failure, so the failure
    cannot be fixed by changing explainability code alone. Needs pinning controls to attribute SMT vs E-core vs frequency, and an
    out-of-process server+client run to size the GIL share without TestClient artifacts.

- timestamp: 2026-10-20 22:14-22:19 (E6a, harness pinned with taskset to CPUs 0,2,4,6 = one hardware thread of each of four P-cores,
  no SMT sibling and no E-core available to the app; tag E6a_pinP, raw in scratchpad E6a_pinP.json; load_1m 0.5-1.5, bg busy 0.06-0.76 CPUs)
  checked: |
    20 repeats x 5 interleaved conditions, instrumented tile path. proc_spin_E8 = spinner process pinned to E-core 8 (not in the
    harness mask, shares no logical CPU and no core with any app thread); proc_spin = spinner process inheriting the harness mask
    (shares the four logical CPUs with the app threads).
  found: |
    none 0.998 [0.983, 1.008]; proc_spin_E8 1.006 [0.986, 1.028] with read CPU 7.883 -> 7.885 ms (NO effect);
    proc_spin (shares the 4 CPUs) 1.180 [1.126, 1.238], read CPU 7.997 -> 9.381 ms (+17 %), wall == CPU;
    heatmap_cached 1.134 [1.113, 1.157], read CPU 7.880 -> 8.546 (+8.4 %), wall 8.679 (wall - CPU only 0.13 ms at p50);
    cheap_route (/api/health loop, touches no slide, no explainability code, no cache) 1.110 [1.094, 1.124], read CPU 7.888 -> 8.609
      (+9.1 %), only 4/20 trials <= 1.10 on the median ratio (median 1.123).
    Lock waits again <= 21 us max (entry.lock max 3.9 us) in every condition.
    Compared with the unpinned E4 run, pinning to distinct P-cores changes nothing material (heatmap 1.147 -> 1.134, cheap 1.119 -> 1.110).
  implication: |
    The inflation is NOT an E-core placement artifact and NOT an SMT-sibling artifact of the benchmark host (SMT siblings and E-cores
    were excluded by the mask and the numbers did not move), and NOT shared-LLC or power-budget pressure from another active core
    (an active E-core spinner changes nothing). It appears exactly when another busy thread competes for the same logical CPUs
    (separate-process spinner +18 %) or runs inside the same process through the same TestClient portal (cheap_route +11 %,
    heatmap_cached +13 %): the unchanged tile code takes more on-CPU time (+8..+17 %) with wait only ~0.1-0.6 ms. The /health loop
    alone produces 90-95 % of the heatmap effect, so the explainability code (reader handles, caches, renders) accounts for at most
    about 0.02-0.03 of the ratio; the rest is CPU/scheduler contention that ANY concurrent request loop in this benchmark creates.

- timestamp: 2026-10-20 22:18-22:23 (E5 out-of-process cmu1, tag E5_oop; E7 dense in-process, tag E7_dense; load_1m 0.7-1.3, bg busy <= 0.08 CPUs)
  checked: |
    E5: uvicorn 0.53 serving the same app (same Settings, same synthetic-attention manifest copy) in its own process; the tile sampler
    (this process, http.client keep-alive, nothing else running in it) and the traffic generator (a separate forked process) are NOT in
    the server process: no TestClient, no shared portal/event loop, no client-side GIL. 20 repeats x 4 interleaved conditions, same
    tile blocks, alternating order: none, heatmap (the 10-37 TrafficWorker cycle verbatim, over HTTP), health (/api/health loop from
    another process), spin (CPU spinner process, unpinned). E7: dense role, in-process TestClient, same suite as E4 (heatmap_cached,
    heatmap_cold, cheap_route, proc_spin).
  found: |
    E5 cmu1 out-of-process: none 0.998 [0.980, 1.011]; heatmap 1.051 [1.039, 1.064] (per-trial median 1.061, 17/20 trials <= 1.10,
      max 1.113); health 1.100 [1.081, 1.122]; spin 1.162 [1.120, 1.191]. Idle p95 11.6 ms (within +/-20 % of the 11.4 ms baseline).
    E7 dense in-process: tile compute is only ~1.4 ms of a ~2.3 ms request (dispatch in/out ~0.7 ms is harness), idle p95 2.8-3.1 ms.
      none pooled 1.166 [1.009, 1.324] (per-trial 0.857..1.776: with a 2.3 ms tile a 1 ms stall is +40 %, so the noise floor of this
      gate is ~+/-15 %); heatmap_cached 1.591 [1.464, 1.796]; heatmap_cold 1.494 [1.335, 1.707]; cheap_route 1.526 [1.446, 1.590];
      proc_spin 1.391 [1.181, 1.637]. Heatmap traffic is statistically indistinguishable from the /health loop on dense too.
  implication: |
    With the traffic generator and the tile sampler OUTSIDE the server process, the real heatmap traffic costs 5 % at p95 (CI
    upper 1.064 < 1.10): the explainability server code, the reader-handle isolation and the render caches meet the gate. The
    1.13-1.18 (cmu1) and 1.5-1.6 (dense) of the 10-37 instrument is produced by running BOTH the traffic generator and the tile
    sampler through one in-process TestClient (one portal event loop, one GIL, the same few logical CPUs) at a back-to-back request
    rate (busy_fraction 1.0, ~150 req/s) that no viewer produces; a /health loop through the same TestClient gives the same inflation.
    A /health loop from a separate process still costs 10 % at p95 (event-loop work per request in the server process), so the
    server-side contribution scales with request RATE, not with what the endpoint does.

- timestamp: 2026-10-20 22:24-22:29 (E8 switch-interval sweep, in-process cmu1, tags E8_sw0005 / E8_sw050; load_1m 0.5-1.1, bg busy <= 0.1 CPUs)
  checked: |
    Same interleaved paired design (20 repeats; none, heatmap_cached, cheap_route; instrumented) with sys.setswitchinterval set to
    0.0005 s and 0.05 s (default and E4/E6 runs were 0.005 s). A GIL-convoy mechanism predicts the inflation scales with the interval
    (py_spin_thread at 5 ms was 18.7x).
  found: |
    heatmap_cached pooled p95 ratio: 0.5 ms 1.112 [1.086, 1.151]; 5 ms 1.134..1.147; 50 ms 1.127 [1.098, 1.164].
    cheap_route:                       0.5 ms 1.115 [1.099, 1.138]; 5 ms 1.110..1.119; 50 ms 1.117 [1.101, 1.133].
    none stays 1.00 at every interval. A 100x change of the switch interval moves neither condition outside overlapping CIs.
  implication: |
    H1 (GIL convoy) is REFUTED as the driver of the residual: it is real for a CPU-bound Python thread but the heatmap and /health
    request loops release the GIL at least every few hundred microseconds (I/O, C calls), so the interval does not matter and the
    residual is not a GIL hand-off cost. What remains is per-request CPU/event-loop contention from any concurrent request stream.

- timestamp: 2026-10-20 22:30-22:36 (E9 paced traffic in-process cmu1, tag E9_paced; E5d dense out-of-process, tag E5_oop_dense; load_1m 0.8-1.3, bg busy <= 0.09)
  checked: |
    E9: HeatmapTraffic with a sleep after every request: pace 10 ms (about 43 requests per 1 s sampling window, thread busy 60 %) and
    pace 50 ms (15 requests per window, busy 32 %, about one gallery burst per second) against the back-to-back instrument (159
    requests per window, busy 100 %). E5d: dense role served by uvicorn in its own process, sampler and traffic in other processes.
  found: |
    E9 cmu1 in-process, pooled p95 ratio: none 1.004 [0.995, 1.014]; unpaced 1.131 [1.109, 1.156]; pace 10 ms 1.100 [1.071, 1.129];
      pace 50 ms 1.070 [1.046, 1.090] (per-trial median 1.063, 15/20 trials <= 1.10). The effect falls monotonically with request RATE.
    E5d dense out-of-process: none 1.053 [0.963, 1.150] (per-trial 0.76..1.39); heatmap 1.312 [1.248, 1.423]; health 1.219
      [1.141, 1.271]; spin (code-free CPU spinner process) 1.277 [1.207, 1.357]; idle p50 2.0 ms, idle p95 2.5 ms, so the 1.10 limit is a
      +0.25 ms budget that a code-free CPU spinner in another process exceeds by 3x. Dense does NOT meet 1.10 even out of process.
  implication: |
    The residual is a rate-proportional CPU/event-loop contention cost that any concurrent request stream imposes on a short
    request. For the 10 ms cmu1 tile it is 5-7 % at viewer-like rates and 11-15 % at the instrument's ~150 req/s back-to-back rate; for
    the 2 ms dense tile it is 20-30 % even out of process because the tile compute (~1.4 ms) is smaller than ordinary scheduler noise.
    No explainability-side code change can beat the /health floor (cmu1 1.110-1.126) or the code-free spinner floor (dense 1.28).

- timestamp: 2026-10-20 22:34-22:48 (E10 paired harness with the repo's fixed TrafficWorker; E11 script-level controls; E12 warm-process run; WR-01 fix; load_1m 0.5-2.0, bg busy <= 0.64 CPUs)
  checked: |
    (a) E10, paired in-process harness, 20 repeats: none, heatmap_cached (old behaviour), heatmap_cold (my overview-only purge),
    script_fixed (the repo's TrafficWorker after the WR-01 edit, verbatim). (b) The repo script's own run_once (fresh app per role,
    first-2N row-major tile sets, idle then traffic, one process per run) with the traffic worker substituted: none / /health loop /
    CPU-spinner process, 6 runs each (E11), the committed (unfixed) script 6 runs, the fixed script 6 runs, and the fixed script 12
    consecutive run_once calls in ONE process (E12). Outputs are in the scratchpad, never in the committed JSON.
  found: |
    E10: none 0.999 [0.991, 1.005]; heatmap_cached 1.139 [1.107, 1.203]; heatmap_cold 1.212 [1.132, 1.298]; script_fixed 1.163
      [1.127, 1.204] (4 cycles and 72 requests per window vs 9 and 159 cached).
    Script-level cmu1 single-run ratios (each a fresh process): none 1.050 0.951 0.989 1.000 0.969 1.025 (median 0.99);
      /health loop 1.307 1.202 1.135 1.173 1.334 1.221 (median 1.21); CPU-spinner process 1.446 1.095 1.410 1.103 1.178 1.235
      (median 1.21); committed script (WR-01 present) 1.399 1.169 1.191 1.203 1.252 1.405 (median 1.23); fixed script 1.481 1.451
      1.415 1.388 1.602 1.242 (median 1.43). E12 fixed script in one process: 1.479 1.443 then 1.226 1.211 1.355 1.303 1.270
      1.348 1.293 1.242 1.305 1.222 (median of runs 3-12: 1.28): the first runs in a fresh process are about 0.15 higher.
    Script-level dense: none 0.80..1.25 (median 0.95), /health loop 1.30..1.94 (median 1.47), spinner 0.83..1.40 (median 1.04),
      committed script 1.33..1.88, fixed script 1.29..1.96. The dense idle p95 is 2.5-3.3 ms, so one stall of 1 ms is +30-40 %.
    Absolute view (additive cost at p95): cmu1 +1.7..2.0 ms (paired harness), +2.4..6.0 ms (fixed script, fresh process); dense
      +1.2..2.0 ms. A 1.10 limit allows only +1.0 ms on a 10 ms tile and +0.3 ms on a 2.8 ms tile.
  implication: |
    (1) With WR-01 fixed the instrument reports a HIGHER and noisier number (median 1.43 fresh-process, 1.28 warm) than before (1.23),
    as 10-REVIEW predicted: the old numbers understated the load. The paired warm harness sees a smaller step (+0.02..0.07) so the
    cold overview slide reads (whole-level thumbnail decode, hundreds of MB of allocation in a fresh process) are a REAL but
    minor contributor: about +0.05..0.10 over the /health floor in the warm case. (2) The floor itself (/health loop 1.12 paired,
    1.21 script-level) already exceeds 1.10, so even a zero-cost explainability path cannot pass the in-process hammer gate.
    (3) A single-run, 100-sample p95 ratio on this host has a run-to-run spread of 0.25-0.35 (fixed script 1.24..1.60), so the
    verdict of one run is not reproducible; the gate should be judged on paired repeated trials with an interval.

- timestamp: 2026-10-20 22:56-23:10 (E13 user decision, commit, amended instrument; machine idle: load_1m 0.2-0.5 at start, desktop apps only, no GSD or benchmark process; another Claude session committed phase-17 docs meanwhile, no CPU load from it)
  checked: |
    The orchestrator relayed the user's answers: Q1 "B: amend how D-54 measures", Q2 "Commit now", Q3 parts "Separate server + client", "Paced viewer-like traffic",
    "20+ paired trials, CI rule" (NOT selected: an absolute budget for dense). Done in this order: (1) WR-01 fix committed as 1cbd5da (two files only); (2) the amendment
    recorded in 10-CONTEXT.md under D-54 (a), user-authored, 1.10 limit and criterion sentence untouched, 10-VERIFICATION untouched; (3) the instrument rebuilt in
    experiments/benchmarks/heatmap_overhead.py (schema heatmap-overhead/1.1): uvicorn server process with a benchmark-only purge route that exists only in that process
    (build_benchmark_app), http.client sampler in the harness process, a third traffic process (JSON-line protocol, run/pause windows, start-to-start pacing at <= 15 req/s,
    purge at the start of every 17-request cycle, cycle position kept across windows), 2 unmeasured warm-up pairs, 20 paired trials per role with alternating order and
    swapped halves, pooled p95 ratio, 2000-resample trial bootstrap with a fixed seed, verdict = upper bound <= 1.10; the method, per-trial rows and load averages go in the JSON.
    Verified end to end that after the purge a cold cmu1 overview costs 166 ms in the server process and 2 ms when cached.
  found: |
    Probe run (scratch, not committed): cmu1 1.027 [1.006, 1.043] met; dense 1.075 [1.021, 1.121] not met.
    COMMITTED run (first run after the instrument was final; heatmap_overhead.json, selected_run 1, baseline_comparable true, competing load 0.23 at start):
      cmu1  idle p95 11.651 ms, traffic p95 11.879 ms, pooled ratio 1.0196, 95 % interval [1.0001, 1.0344] -> ratio_met TRUE; per-trial median 1.0195 (0.943..1.083), 20/20 trials <= 1.10;
            285 heatmap requests, 17 cycles, mean 14.3 req/s, smallest gap between starts 66.7 ms (pace limit 66.7), busy fraction 0.22; load_1m 0.45-0.83 (mostly the benchmark itself).
      dense idle p95 2.535 ms, traffic p95 2.663 ms, pooled ratio 1.0505, 95 % interval [0.9912, 1.1113] -> ratio_met FALSE (upper bound 1.111 > 1.10); per-trial median 1.0865
            (0.939..1.368), 11/20 trials <= 1.10; 80 requests, 5 cycles in 20 windows of about 0.25 s; load_1m 1.9-2.0 (the benchmark's own cmu1 phase still in the 1-minute average).
  implication: |
    Under the amended method cmu1 meets gate (a) with margin and is comparable to the 11.4 ms baseline (idle p95 11.65 ms). Dense does NOT meet it (upper bound 1.111); XAI-03 is not
    marked Complete. Whether that dense failure is noise or an effect is what E14-E17 examine.

- timestamp: 2026-10-20 23:10-23:30 (E14 null control, E15 dense n=60, E16 /health control, E17 request-type decomposition; scratch scripts control.py, health_child.py, variant_child.py in the scratchpad; informational, never written to the committed JSON; load_1m 0.8-2.2)
  checked: |
    Same instrument with the traffic process replaced by a no-op (idle vs idle, E14); dense at 60 trials with real traffic and with no traffic (E15); a /health stream paced
    identically in the same traffic process (E16); dense at 40 trials with the traffic restricted to one request type (E17).
  found: |
    E14 dense idle-vs-idle at 20 trials, 4 runs: 1.047 [0.972, 1.133], 0.970 [0.928, 1.014], 0.991 [0.964, 1.024], 1.109 [0.978, 1.189] -> the interval rule FAILED in 2 of 4 runs with no traffic at all.
        cmu1 idle-vs-idle at 20 trials: 0.989 [0.974, 1.004], 0.996 [0.980, 1.013], 1.003 [0.997, 1.013] -> passes every time (a 10 ms tile has far less relative noise).
    E15 dense at 60 trials, no traffic, 6 runs: upper bounds 1.086, 1.089, 1.059, 1.025, 1.070, 1.038 -> 6 of 6 pass. Dense with the real heatmap traffic, 3 runs: 1.209 [1.147, 1.273],
        1.124 [1.072, 1.178], 1.117 [1.070, 1.160] -> 3 of 3 fail (all point estimates above 1.10).
    E16 /health paced like the heatmap, dense at 60 trials: 1.048 [1.017, 1.088], 1.000 [0.972, 1.029], 1.056 [1.019, 1.095] -> 3 of 3 pass; cmu1 at 20 trials 0.995 [0.982, 1.008].
    E17 dense at 40 trials, single request type at the same pace: summary 1.055 [1.012, 1.094], PNG 1.069 [1.026, 1.107], cells 1.123 [1.063, 1.180], cold heatmap overview only 1.267 [1.215, 1.336],
        patches 1.079 [1.024, 1.131]; the full cycle in the same session 1.189 [1.133, 1.244].
  implication: |
    (1) The 20-trial dense verdict is not reproducible in either direction: a zero-cost run fails it half of the time and the committed 1.050 [0.991, 1.111] lies inside the same noise.
    (2) At 60 trials the instrument separates the cases: idle vs idle and a code-free /health stream at the same pace both pass dense, the heatmap traffic does not (1.12-1.21). So, unlike the
    in-process hammer of E5d/E7 where /health matched the heatmap, at a viewer-like rate and out of process the dense role shows a REAL heatmap-specific cost of roughly +0.3 to +0.5 ms at p95 on a
    2.5 ms tile. (3) The cold overview read dominates it (a stream of cold heatmap overviews alone gives 1.27; summary, PNG, cells and patches alone give 1.05-1.12), consistent with
    a tile queueing behind CPU-heavy, GIL-holding work (thumbnail read, composite, JPEG encode) of the same server process; the mechanism was not isolated further. (4) For cmu1 the same traffic
    is 1.02, so the 10 ms tile absorbs it. This revises E5d/E9: the dense failure is not only the scheduler floor.

## Resolution

root_cause: |
  Two separate things. (A) The 10-37 numbers (cmu1 1.22, dense 1.50) were mostly a property of the instrument, not of the explainability routes: sampler and traffic shared one in-process TestClient
  (one portal event loop, one GIL, a few logical CPUs) at about 150 back-to-back requests per second, a /health loop through that client reproduced 90-100 % of the inflation, a code-free CPU
  spinner in another process gave 1.18-1.23, entry.lock waits were at most 4 us, the GIL switch interval changed nothing, idle-vs-idle was 1.00; the same heatmap traffic from a separate process
  against uvicorn gave 1.051. AND-gate: in-process hammer AND no CPU isolation. (B) Measured properly (out of process, paced at 15 req/s, cold overviews each cycle, 20 paired trials) the cmu1 role
  meets the gate (1.020, upper bound 1.034), while the dense role (a 2.5 ms tile) does not reliably: the committed 20-trial run gives 1.050 [0.991, 1.111] (NOT MET), a 20-trial dense verdict is noise-limited
  (zero-traffic control fails the rule in 2 of 4 runs), and at 60 trials the heatmap traffic gives 1.12-1.21 while idle-vs-idle and a paced /health stream pass, so a real heatmap-specific cost remains for the
  dense role, dominated by the cold overview read (mechanism not isolated further: probably a tile queueing behind CPU- and GIL-heavy thumbnail/composite/encode work in the same server process).
fix: |
  Applied and committed: (1) WR-01, commit 1cbd5da (cold overviews every cycle). (2) The user's D-54 (a) amendment recorded in 10-CONTEXT.md (separate server+client, paced viewer-like traffic, 20+ paired
  trials with an upper-bound-of-the-bootstrap-interval rule; limit 1.10 and the criterion sentence unchanged; no absolute dense budget). (3) The amended instrument in experiments/benchmarks/heatmap_overhead.py
  (schema heatmap-overhead/1.1, 43 tests in experiments/tests/test_heatmap_overhead.py) and one measured run in heatmap_overhead.json with the method recorded in it. (4) DEV_GUIDE and ADR-43 updated to the
  new method and outcome. NOT done, by decision: no product code change (none was indicated for cmu1), no absolute budget for dense, XAI-03 NOT marked Complete (dense not met).
  Open (gap-closure plan): the dense role. Options for the user: more trials per role for the verdict (the rule allows 20 or more; 60 separates the cases), reduce the cold overview cost seen by concurrent
  tiles (a product change, measured against the dense role with the E17 decomposition), or reconsider the absolute budget that was declined.
verification: |
  target_test:          { result: pass }   # test_heatmap_overhead.py 43 passed (instrument, statistics, trial plan, traffic protocol, three-process wiring smoke); test_benchmark_json_hygiene.py 5 passed
  mutation_check:       { result: pass, reason: "Stryker is JS-only; hand-written Python mutants at the new logic sites (verdict by point estimate instead of the upper bound, halves never swapped, no purge per cycle, no pacing, upper bound replaced by the median) are each killed by a test; one mutant (no pacing) first survived because the stub server was Nagle-limited to 25 req/s and the stub was fixed", mutant_killed: true }
  no_op_deletion:       { result: pass, deletion_justified_by_rca: n/a }   # the in-process TrafficWorker/load_sampler were replaced, not deleted as no-ops: the RCA shows the in-process instrument measured the harness
  adjacent_tests:       { result: pass, suites_run: [experiments/tests/test_heatmap_overhead.py, experiments/tests/test_benchmark_json_hygiene.py], ruff: clean }
  revert_and_reconfirm: { result: pass, bug_returned_on_revert: true, fixed_on_reapply: true }   # WR-01 part, session 1; the instrument change is validated by the no-op traffic control (E14), not a revert
  guardrail_verdict: accepted   # WR-01 and the amended instrument; the tile gate verdict itself is cmu1 MET, dense NOT MET and is not overridden
  measured_outcome: "heatmap_overhead.json: cmu1 1.0196 [1.0001, 1.0344] MET; dense 1.0505 [0.9912, 1.1113] NOT MET; XAI-03 not Complete"
  machine_load: "committed run started at load_1m 0.23 (desktop apps only, no GSD or benchmark process; load 0.45-0.83 on cmu1 and 1.9-2.0 on dense are mostly the benchmark's own processes in the 1-minute average); controls load_1m 0.8-2.2; host i5-12500H hybrid, no root, frequency governor uncontrolled"
oracle_type: specified   # WR-01: each cycle's overview reads the slide again (read_thumbnail counted); D-54 amendment: verdict rule and design asserted in the new tests
files_changed:
  - experiments/benchmarks/heatmap_overhead.py
  - experiments/benchmarks/heatmap_overhead.json
  - experiments/tests/test_heatmap_overhead.py
  - experiments/tests/test_benchmark_json_hygiene.py
  - .planning/phases/10-explainability-screening-output-ui/10-CONTEXT.md
  - docs/DEV_GUIDE.md
  - docs/DECISIONS.md
scratch_artifacts: /tmp/claude-1000/-media-Data-MyDocuments-D-Lecture-SE374-ComputerVisionInMedical-02--project-wsi-cancer-subtyping/945086db-6359-4969-9336-719796fd7414/scratchpad (harness.py, exp.py, e5.py, serve_app.py, control.py, health_child.py, variant_child.py, amended_probe1.json, null_control.json, dense_n60.json, health_control.json, dense_variants.json, heatmap_overhead_10-37_backup.json; not committed)
