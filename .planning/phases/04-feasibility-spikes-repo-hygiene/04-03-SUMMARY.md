---
phase: 04-feasibility-spikes-repo-hygiene
plan: 03
subsystem: infra
tags: [ollama, qwen2.5, bge-m3, qdrant, measurement, adr-draft, spike]

requires:
  - phase: 04-feasibility-spikes-repo-hygiene
    provides: "04-01 spikelib (make_envelope, write_result, ResourceSampler, resolve_evidence_pointer), benchmark JSON hygiene test, constraints/requirements files, D-41 does_not_import_torch guard"
provides:
  - "experiments/spikes/ollamalib.py: allowlisted, pull-free Ollama HTTP client (ALLOWED_PATHS, no pull method)"
  - "SPK-01 spike plus llm_runtime.json (REAL-VERIFIED, verdict fallback, swap criterion only, decode criterion passed)"
  - "SPK-02 embedder spike plus embedder_runtime.json (REAL-VERIFIED, verdict go, num_gpu 0 honoured, Qwen not evicted)"
  - "SPK-02 qdrant :memory: spike plus qdrant_memory.json (REAL-VERIFIED, verdict go, 2000 and 5000 points)"
  - "ADR-28/29/30 drafts (Proposed) with 20 resolving evidence pointers; DEV_GUIDE Local LLM runtime (Ollama) section"
  - "Approved spike install (timm 1.0.30, qdrant-client 1.19.1, weasyprint 70.0, 28 additive packages) with the CUDA/numpy/pydantic/httpx stack unchanged"
affects: [04-04, phase-12-graphrag-retrieval, phase-13-llm-generation, phase-14, phase-15]

actuals:
  tokens: 60400
  tasks: 11
  commits: 13

tech-stack:
  added: [timm 1.0.30, qdrant-client 1.19.1, weasyprint 70.0, huggingface_hub 2.2.0, safetensors 0.8.0, httpx2 2.13.1]
  patterns:
    - "Pull-free external-runtime client: a path allowlist enforced before any request is built, pinned by a test"
    - "Spike result envelope with a conditions snapshot taken before the measurement, never at write time"
    - "Evidence-linked ADR drafts: every number in the ADR is copied from a benchmark JSON and each pointer is resolved by spikelib.resolve_evidence_pointer"

key-files:
  created:
    - experiments/spikes/ollamalib.py
    - experiments/spikes/spike_llm_runtime.py
    - experiments/spikes/spike_embedder_runtime.py
    - experiments/spikes/spike_qdrant_memory.py
    - experiments/spikes/fixtures/llm_prompt_en.json
    - experiments/spikes/fixtures/llm_prompt_vi.json
    - experiments/spikes/fixtures/embed_texts.json
    - experiments/tests/test_spike_llm_logic.py
    - experiments/tests/test_spike_retrieval_logic.py
    - experiments/tests/test_spike_constraints.py
    - experiments/benchmarks/llm_runtime.json
    - experiments/benchmarks/embedder_runtime.json
    - experiments/benchmarks/qdrant_memory.json
  modified:
    - experiments/spikes/spikelib.py
    - experiments/spikes/constraints-spikes.txt
    - experiments/tests/test_spikelib.py
    - docs/DECISIONS.md
    - docs/DEV_GUIDE.md

key-decisions:
  - "ADR-29 (draft): SPK-01 verdict fallback on the swap criterion only (swap-out delta 513995 pages vs limit 2560); warm ctx 8192 decode 10.515 tok/s vs 2.0 passed; proposed tag qwen2.5:7b-instruct-q4_K_S is unmeasured; takes effect only after the user accepts the ADR at phase verification"
  - "ADR-30 (draft): bge-m3:567m on CPU (num_gpu 0, truncate false, keep_alive 5m, digest 7907646426...146bab) and qdrant-client 1.19.1 :memory: both verdict go"
  - "The swap-out counter is the system-wide pswpout counter and cannot be attributed to Ollama; the causal interpretation is recorded as UNVERIFIED"
  - "constraints-spikes.txt pins torch and torchvision to the distribution-metadata versions (2.14.0 / 0.29.0) because pip matches constraints against metadata, not torch.__version__"

patterns-established:
  - "Verdict is computed by a pure function from measured numbers; secondary findings (structured_output_ok) are recorded without changing the verdict"
  - "A failed or refused measurement is a BLOCKED envelope with a reason, never a hand-written number"

requirements-completed: [SPK-01, SPK-02]

coverage:
  - id: D1
    description: "SPK-01: Qwen2.5-7B q4_K_M measured on this machine with full matrix and R-15 verdict (fallback, swap criterion only)"
    requirement: SPK-01
    verification:
      - kind: unit
        ref: "experiments/tests/test_spike_llm_logic.py (36 tests incl. test_decision_thresholds_inclusive, test_ollamalib_never_calls_pull)"
        status: pass
      - kind: other
        ref: "jq envelope assertion on experiments/benchmarks/llm_runtime.json (Task 5) plus test_benchmark_json_hygiene.py"
        status: pass
    human_judgment: true
    rationale: "A FALLBACK verdict changes locked decision D2; the user must accept or reject ADR-29 at phase verification"
  - id: D2
    description: "SPK-02 embedder: bge-m3:567m CPU latency, batch throughput, cosine, co-residency, truncate:false overflow and digest pin measured"
    requirement: SPK-02
    verification:
      - kind: unit
        ref: "experiments/tests/test_spike_retrieval_logic.py (21 tests incl. test_cosine_target_is_inclusive, test_num_gpu0_honoured_requires_zero_vram)"
        status: pass
      - kind: other
        ref: "jq envelope assertion on experiments/benchmarks/embedder_runtime.json (Task 7) plus test_benchmark_json_hygiene.py"
        status: pass
    human_judgment: false
  - id: D3
    description: "SPK-02 qdrant :memory: hydration, unfiltered and MatchAny-filtered query latency, exact top-1 agreement, no torch import"
    requirement: SPK-02
    verification:
      - kind: unit
        ref: "experiments/tests/test_spike_retrieval_logic.py#test_qdrant_memory_small_roundtrip"
        status: pass
      - kind: other
        ref: "jq envelope assertion on experiments/benchmarks/qdrant_memory.json (adjusted key paths, see Deviations 4) plus test_benchmark_json_hygiene.py"
        status: pass
    human_judgment: false
  - id: D4
    description: "Spike packages installed only after user approval; pinned torch/torchvision/numpy/pydantic/httpx unchanged; API process still imports none of them"
    requirement: SPK-02
    verification:
      - kind: integration
        ref: "src/backend/tests/test_analysis_api.py -k does_not_import_torch"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_spike_constraints.py"
        status: pass
    human_judgment: false
  - id: D5
    description: "ADR-28/29/30 drafts with evidence pointers that resolve, and the DEV_GUIDE Ollama section"
    verification:
      - kind: other
        ref: "Task 11 verify: spikelib.resolve_evidence_pointer over 20 pointers, ADR order, Proposed (draft) count"
        status: pass
    human_judgment: true
    rationale: "ADR content is a proposal; acceptance is a user decision at phase verification (04-04)"

duration: "1h 46m active (6d 9h 51m wall-clock including a 6-day pause at the Task 4 checkpoint)"
completed: 2026-10-11
status: complete
---

# Phase 4 Plan 03: LLM, Embedder and Qdrant Feasibility Spikes Summary

**Measured on the RTX 3050 4 GB laptop: Qwen2.5-7B q4_K_M decodes at 10.5 tok/s warm but trips the swap criterion (verdict FALLBACK, unmeasured q4_K_S proposal), bge-m3 on CPU coexists with the loaded LLM and qdrant :memory: matches brute force exactly (both verdict go); ADR-28/29/30 are evidence-linked drafts and the approved spike packages are installed without moving the CUDA stack**

## Performance

- **Duration:** 1h 46m active; 6d 9h 51m wall-clock because the plan paused at the Task 4 user checkpoint (2026-10-05T05:51Z) and resumed on 2026-10-11 (about 13:55Z)
- **Started:** 2026-10-05T04:51:43Z
- **Completed:** 2026-10-11T14:42:25Z (last measurement/ADR commit f2408b8; SUMMARY follows)
- **Tasks:** 11 (8 automated including the tracer, 3 user checkpoints: Tasks 4, 6, 9)
- **Files modified:** 18 (13 created, 5 modified); 13 commits

## User replies (verbatim)

- **Task 4** (2026-10-11, via /gsd-resume-work): the user selected "Pulled, run now (Recommended)", presented as the Task 4 resume signal "pulled" (window ready). The user ran the pulls themselves; no executor or orchestrator ran `ollama pull`.
- **Task 6** (2026-10-11): the user selected "continue (Recommended)", resume signal "continue": keep the measured FALLBACK verdict; no fallback pull; no q-i. ADR-29 stays a draft.
- **2026-10-11**, for the mislabelled conditions block in llm_runtime.json: the user selected "Annotate, keep JSON (Recommended)".
- **Task 9** (2026-10-11): the user replied "approved".

## Accomplishments

- **SPK-01 (llm_runtime.json, REAL-VERIFIED, measured_at 2026-10-11T14:09:34Z):** verdict **fallback**, sole reason `swap_out_pages_above_limit`; warm `num_ctx` 8192 decode median 10.515 tok/s (threshold 2.0, passed), prefill 691.087 tok/s, TTFT 2.865 s; cold load 24.303 s; swap-out delta over the ctx 8192 stage 513995 pages (limit 2560); `structured_output_ok` true; 11 of 29 layers offloaded, gpu_fraction 0.41685; recommended `num_thread` 12 (warm decode 12.962 vs auto 10.596); digest matches the pin; `proposed_tag` `qwen2.5:7b-instruct-q4_K_S` (unmeasured).
- **SPK-02 embedder (embedder_runtime.json, REAL-VERIFIED, measured_at 2026-10-11T14:19:34Z):** verdict **go**; `num_gpu` 0 honoured (bge-m3 `size_vram` 0); Qwen not evicted (`size_vram` 2242012773 before and after); warm CPU p50 205.649 ms / p95 221.855 ms; cold CPU median 1783.904 ms; batch of 16 x about 320 tokens 14782.528 ms (`per_item_ms` 923.908); cosine min 0.9999999999999989 (batched vs single) and 0.9999874 (CPU vs GPU), both meet 0.999; dim 1024; `truncate: false` over-length input returns HTTP 400 (`the input length exceeds the context length`); full digest `7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab`.
- **SPK-02 qdrant (qdrant_memory.json, REAL-VERIFIED, 2026-10-11T14:35:39Z to 14:36:44Z, 65 s):** verdict **go**; 2000 x 1024: hydrate total 0.2636 s (upload_points 0.1967 s), unfiltered p50/p95 4.905/7.553 ms, MatchAny-filtered 26.751-27.148 / 27.221-27.729 ms, exact top-1 agreement 1.0, RSS delta 126.45 MB, `torch_in_sys_modules_after_import` false; optional 5000-point run: hydrate 0.5904 s, unfiltered 14.827/15.072 ms, filtered 70.979-73.220 / 71.383-73.958 ms, RSS delta 295.64 MB, agreement 1.0. Random unit vectors, so timings say nothing about retrieval quality.
- **Install (T-04-SC):** after the user's "approved", `pip install -r requirements-spikes.txt -c constraints-spikes.txt` installed exactly 28 additive packages (Pyphen, brotli, cffi, cssselect2, fonttools, grpcio, h2, hf-xet, hpack, httpcore2, httpx2, huggingface_hub, hyperframe, portalocker, protobuf, pycparser, pydyf, qdrant-client, safetensors, timm, tinycss2, tinyhtml5, tqdm, truststore, urllib3, weasyprint, webencodings, zopfli), the same count as the dry run. `pip check`: no broken requirements. Version table after install:

  | Package | Expected | Observed |
  |---------|----------|----------|
  | timm (metadata) | 1.0.30 | 1.0.30 |
  | qdrant-client (metadata) | 1.19.1 | 1.19.1 |
  | weasyprint (metadata) | 70.0 | 70.0 |
  | torch `__version__` / metadata | 2.14.0+cu130 / 2.14.0 | 2.14.0+cu130 / 2.14.0 |
  | torchvision `__version__` / metadata | 0.29.0+cu130 / 0.29.0 | 0.29.0+cu130 / 0.29.0 |
  | numpy | 2.5.3 | 2.5.3 |
  | pydantic | 2.13.5 | 2.13.5 |
  | httpx | 0.28.1 | 0.28.1 |

  D-41 guard: `tests/test_analysis_api.py -k does_not_import_torch` gave `1 passed, 20 deselected`.
- **ADR drafts and docs:** ADR-28 (Task 1), ADR-29 and ADR-30 (Task 11) in the Phase 4 section, all `Proposed (draft)`, 20 evidence pointers all resolved by `spikelib.resolve_evidence_pointer`; ADR-29 carries the D2 acceptance sentence verbatim and the measured digest; DEV_GUIDE gained "Local LLM runtime (Ollama)" (server 0.32.4, both pull commands with full digests, never-pull rule, store outside `data/`, unload command, three spike commands, D-20 window rules).

## Measurement windows

| Spike | Window end (measured_at) | GPU used before | MemAvailable before | Swap used before | Source |
|-------|--------------------------|-----------------|---------------------|------------------|--------|
| SPK-01 | 2026-10-11T14:09:34Z | 516 MiB | 9213415424 B | 2235707392 B | `llm_runtime.json#/results/preflight/baseline` |
| SPK-02 embedder | 2026-10-11T14:19:34Z | 415 MiB | 10686054400 B | 3847372800 B | `embedder_runtime.json#/results/preflight/baseline` |
| SPK-02 qdrant (CPU only) | 2026-10-11T14:36:44Z (start 14:35:39Z) | 411 MiB | 11152531456 B | 4109590528 B | `qdrant_memory.json#/conditions` |

For `llm_runtime.json` the window conditions come from `results.preflight.baseline`, not from `conditions.*_before`: that block was written by code that took the snapshot after the run (fixed in 6120104, see Deviations 1), so its values are post-run. Preflight limits were GPU at most 1024 MiB non-Ollama use and MemAvailable at least 3758096384 B (warn below 4831838208 B); all three windows passed. Peak GPU use in the SPK-01 ctx 8192 stage was 2759 MiB and its MemAvailable minimum 8905289728 B.

Observation from this run, not a finding: swap used at the start of the successive windows was 2235707392 B (SPK-01 baseline), 3847372800 B (embedder baseline), 4109590528 B (qdrant) and about 3927 MiB of 4095 MiB (`free -m` at the start of this run), i.e. swap did not drain between windows while MemAvailable stayed at or above about 9.2 GB. This is consistent with ADR-29's unverified interpretation (cold pages of idle processes swapped out) but does not prove it.

## Task Commits

Each task was committed atomically (TDD tasks have RED then GREEN commits):

1. **Task 1 (tracer): End-to-end offline SPK-01 path and ADR-28 draft** - `fb269fc` (feat)
2. **Task 2: Full SPK-01 matrix, metrics and R-15 decision** - `3142f4a` (test, RED), `172a245` (feat, GREEN)
3. **Task 3: SPK-02 embedder and qdrant scripts** - `ef71bf2` (test, RED), `5b5aee0` (feat, GREEN)
4. **Task 4: [USER] pulls and measurement window** - no commit (checkpoint)
5. **Task 5: SPK-01 measured, llm_runtime.json** - `e6a80c5` (feat)
6. **Task 6: [USER] verdict path** - no commit (checkpoint)
7. **Rule-1 fix: conditions snapshot before the measurement** - `a945ab8` (test, RED), `6120104` (fix, GREEN)
8. **Task 7: SPK-02 embedder measured, embedder_runtime.json** - `234e65f` (feat)
9. **Task 8: dry-run of the constrained install** - no commit (local-only `data/spikes/pip/dry_run_report.json`, venv unchanged, pip freeze md5 7730edec9036b89b6b6678cb10158d81 before and after the dry run)
10. **Rule-3 fix: constraints pinned to installed metadata versions** - `4654f10` (test, RED), `96021d1` (fix, GREEN)
11. **Task 9: [USER] package legitimacy and dry-run approval** - no commit (checkpoint)
12. **Task 10: approved install and qdrant measured** - `31690ae` (feat)
13. **Task 11: ADR-29/ADR-30 drafts and DEV_GUIDE Ollama section** - `f2408b8` (docs)

**Plan metadata:** committed separately (docs: complete plan).

## Files Created/Modified

- `experiments/spikes/ollamalib.py` - allowlisted, pull-free Ollama client (`ALLOWED_PATHS`, `OllamaPolicyError`, `parse_ps`, `normalise_digest`)
- `experiments/spikes/spike_llm_runtime.py` - SPK-01 matrix, metrics, `decide_verdict` (R-15), fallback mode
- `experiments/spikes/spike_embedder_runtime.py`, `spike_qdrant_memory.py` - SPK-02 measurements
- `experiments/spikes/fixtures/{llm_prompt_en,llm_prompt_vi,embed_texts}.json` - synthetic, student-written fixtures
- `experiments/tests/test_spike_llm_logic.py`, `test_spike_retrieval_logic.py`, `test_spike_constraints.py` - offline logic tests; `test_spikelib.py` extended for the snapshot fix
- `experiments/spikes/spikelib.py` - `conditions_snapshot()` and `start_snapshot` support
- `experiments/spikes/constraints-spikes.txt` - torch/torchvision pins corrected to metadata versions
- `experiments/benchmarks/{llm_runtime,embedder_runtime,qdrant_memory}.json` - committed measurement envelopes
- `docs/DECISIONS.md` - ADR-28, ADR-29, ADR-30 drafts
- `docs/DEV_GUIDE.md` - Local LLM runtime (Ollama) section

## Decisions Made

- ADR-29 is a draft with verdict fallback; the fallback candidate is an unmeasured proposal because the user chose "continue" at Task 6. It changes locked decision D2 only after the user accepts the ADR at phase verification.
- ADR-29 records the swap criterion as a measured failure whose cause is not attributed: `pswpout` is system-wide; the interpretation is labelled UNVERIFIED. "Revisit if" lists options (re-measure with fewer background processes, review the swap criterion, pull q4_K_S, change the KV cache type) without choosing one.
- ADR-29 hands three findings to Phase 13 as facts: the overflow at `num_ctx` 8192 is truncated silently (estimated 9556 input tokens, `prompt_eval_count` 4098), so the client must count and trim tokens itself; determinism is false at seed 42 and temperature 0; structured output was valid on every run measured.
- ADR-30 states the bge-m3 digest pin, the `num_gpu` 0 and no-eviction facts, the `truncate: false` HTTP 400 behaviour and both qdrant series; CPU batch throughput (`per_item_ms` 923.908) is given as the input for Phase 12 indexing time and no total is computed.
- The annotation requested for the mislabelled conditions block lives in ADR-29 ("Data caveat") and in this SUMMARY; `llm_runtime.json` itself is unchanged, as the user chose "Annotate, keep JSON".

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Conditions snapshot was taken after the measurement**
- **Found during:** Task 5 (SPK-01 measured)
- **Issue:** `make_envelope` took the conditions snapshot (GPU MiB, MemAvailable, swap used) when the envelope was built, i.e. after the run, so `conditions.*_before` in `llm_runtime.json` held post-run values.
- **Fix:** RED tests first (`a945ab8`), then `spikelib.conditions_snapshot()` taken at the start of each spike and passed as `start_snapshot` (`6120104`) in the SPK-01, embedder and qdrant spikes. The already-measured `llm_runtime.json` was not re-measured and not edited (user: "Annotate, keep JSON"); the true pre-run values are at `results.preflight.baseline`, and ADR-29 and this SUMMARY say so. `embedder_runtime.json` and `qdrant_memory.json` were measured after the fix.
- **Files modified:** experiments/spikes/spikelib.py, spike_llm_runtime.py, spike_embedder_runtime.py, spike_qdrant_memory.py, experiments/tests/test_spikelib.py, test_spike_llm_logic.py, test_spike_retrieval_logic.py
- **Verification:** offline suite green after the fix; later JSONs show matching `conditions` and `preflight.baseline` values
- **Committed in:** a945ab8, 6120104

**2. [Rule 3 - Blocking] Constraints file pin spelling made the dry-run unresolvable**
- **Found during:** Task 8 (first dry-run attempt)
- **Issue:** `pip install --dry-run` failed with ResolutionImpossible: `torch==2.14.0+cu130` does not match the installed distribution-metadata version `2.14.0` (pip matches constraints against metadata, not `torch.__version__`).
- **Fix:** RED test that every pin equals the installed metadata version (`4654f10`), then `torch==2.14.0` and `torchvision==0.29.0` (PEP 440 `==2.14.0` matches both spellings) with an explanatory comment (`96021d1`). The post-install check still asserts `torch.__version__ == "2.14.0+cu130"`.
- **Files modified:** experiments/spikes/constraints-spikes.txt, experiments/tests/test_spike_constraints.py
- **Verification:** second dry-run listed 28 additive packages with torch, torchvision, numpy, pydantic and httpx absent; venv unchanged (pip freeze md5 7730edec9036b89b6b6678cb10158d81); the real install later left every pinned version unchanged
- **Committed in:** 4654f10, 96021d1

**3. [Plan extension] Task 5 also ran `--cpu-only-test`**
- **Found during:** Task 5
- **Issue:** the plan makes `--overflow-test` mandatory and `--cpu-only-test` conditional on its RAM guard.
- **Fix:** both flags were passed; the RAM guard (MemAvailable at least 6.5 GiB) allowed the CPU-only run, recorded at `llm_runtime.json#/results/optional/cpu_only` (prefill 24.302 tok/s, decode 7.114 tok/s, TTFT 79.470 s, `size_vram` 0).
- **Committed in:** e6a80c5

**4. [Rule 1 - Plan defect] Task 10 jq expression referenced keys the Task 3 script does not write**
- **Found during:** Task 10 (verify)
- **Issue:** the plan's jq asserts `.results.points` and `.results.query.unfiltered/filtered.*` (with a single flat `filtered.p95_ms`), but `spike_qdrant_memory.py` (tested in Task 3) writes `results.n_points`, `results.unfiltered` and `results.filtered.{source_id,applicable_labels,topic}`; the literal expression therefore exits 1 on a correct envelope.
- **Fix:** no script or data change. The equivalent expression on the real layout was run instead (`.results.n_points==2000`, `.results.unfiltered.p50_ms` number, three `filtered[*].p95_ms` numbers, same remaining checks) and passes; ADR-30 cites the real pointers. The planned second-run option `--points-extra 5000` was used and is recorded under `results.extra`.
- **Files modified:** none
- **Committed in:** n/a (verification only)

---

**Total deviations:** 4 (1 Rule 1 bug, 1 Rule 3 blocker, 1 plan extension, 1 Rule 1 plan-verify defect)
**Impact on plan:** The two code fixes were necessary for correct condition evidence and for the install review to be possible; neither changed a measured number. No scope creep.

## Authentication Gates

None. The three user checkpoints (pulls, verdict path, package approval) are planned interaction points, recorded above.

## Issues Encountered

- The SPK-01 verdict rests on the system-wide swap-out counter, which this single measurement cannot attribute to Ollama; ADR-29 documents the caveat and the options.
- Swap stayed nearly full after the first window (see Measurement windows); no action taken, outside this plan's scope.

## Known Stubs

None. Fixtures are intentional synthetic inputs marked `"synthetic": true`.

## Threat Flags

None. No new network endpoint, auth path or trust-boundary file access beyond the plan's threat model (T-04-SC mitigated by the dry-run report, the blocking-human approval, the constraints file, the post-install version checks and the D-41 guard; T-04-10 by the allowlist and `test_ollamalib_never_calls_pull`; T-04-11 by keeping ADR-29 a draft).

## User Setup Required

None remaining. The user already pulled `qwen2.5:7b-instruct-q4_K_M` and `bge-m3:567m` (Task 4). Optional options for the user, recorded in ADR-29 and not blocking: pull `qwen2.5:7b-instruct-q4_K_S` for a measured fallback, re-measure SPK-01 with fewer background processes.

## Final verification

- Offline experiments suite at f2408b8: **129 passed** (previously 128 passed, 1 skipped; `test_qdrant_memory_small_roundtrip` now runs and passes).
- Backend suite 127 passed; `src/ai` suite 234 passed (run after the install as a sanity check).
- `GET /api/ps` returns `{"models":[]}`; `git status --short data/` prints nothing.

## Next Phase Readiness

- 04-04 (encoder, GDC and PDF spikes SPK-03/04/05) can start: timm, qdrant-client and weasyprint are installed, the GPU is idle and Ollama holds no model.
- ADR-28, ADR-29 and ADR-30 are drafts awaiting the user's acceptance at phase verification; ADR-29 in particular decides whether D2 changes (fallback) or the measured q4_K_M stays.
- Phase 13 must count and trim tokens itself (silent truncation) and not rely on byte-identical outputs; Phase 12 can pin bge-m3 by the recorded digest and use the per-item CPU embedding cost.

## Self-Check: PASSED

- Created files exist: ollamalib.py, spike_llm_runtime.py, spike_embedder_runtime.py, spike_qdrant_memory.py, the three fixtures, the three test modules and the three benchmark JSONs (checked with `[ -f ]`).
- All 13 commit hashes (fb269fc, 3142f4a, 172a245, ef71bf2, 5b5aee0, e6a80c5, a945ab8, 6120104, 234e65f, 4654f10, 96021d1, 31690ae, f2408b8) are present in `git log`.

---
*Phase: 04-feasibility-spikes-repo-hygiene*
*Completed: 2026-10-11*
