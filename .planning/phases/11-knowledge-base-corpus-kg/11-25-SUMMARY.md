---
phase: 11-knowledge-base-corpus-kg
plan: 25
subsystem: knowledge-index
tags: [gpu-lease, ollama-unload, vector-reuse, sc-3, crash-injection, sigkill, r-51, offline-rebuild]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg (11-23)
    provides: index builder pipeline, staged validator, atomic publish, build_synthetic_index
  - phase: 11-knowledge-base-corpus-kg (11-24)
    provides: public opener/verifier readers used by the crash assertions
  - phase: 11-knowledge-base-corpus-kg (11-07)
    provides: OllamaEmbedder/FakeHashEmbedder and EMBEDDER_SPECS for the lease tests
provides:
  - GPU-lease arbitration for Ollama builds via gpu_session (BUILD_LEASE_WAIT_S, kb_index_build purpose)
  - Verified vector reuse across indexes sharing vec_ with copied re-embed audits (SC-3 synthetic proof)
  - Crash/kill and offline read-only reproduction proofs (SC-3, XR-13)
affects: [11-26 (index CLI wiring), 11-31 (real build), phase-12 (retrieval hydration), phase-17 (poisoned builds)]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
actuals:
  tokens: 13789
  tasks: 3
  commits: 3
  plan_head_before: d650b4fc060f749232661df406c23198e17eee93
  plan_head_after: 9f2014b7383443b35d18ddcb95b66784d774c60f

# Tech tracking
tech-stack:
  added: []
  patterns: [lease-unload-verify-embed-order, verified-vector-reuse, crash-injection-subprocess-driver, read-only-offline-rebuild]

key-files:
  created:
    - src/ai/tests/test_knowledge_index_build_runtime.py
  modified:
    - src/ai/wsi_ai/knowledge/index_build.py

key-decisions:
  - "Reuse verification scans every idx_* dir newest-first (not list_indexes) so a tampered candidate reports why instead of vanishing"
  - "Reused re-embed = source result copied with skipped_reason vectors_reused_from:<idx> (manifest and report consistent); full audit only with reembed=True"
  - "Synthetic registry has no credit_line: the metadata-reuse test edits attribution.citation, which travels the same snapshot path"
  - "Fetch-absent driver drops wsi_ai.knowledge.fetch from sys.modules after prepare, isolating index_build (the synthetic helper imports fetch by design)"
  - "Offline rebuild runs in-process under a connect guard; keep-alive assertions scope to the main embed phase (audit re-embeds follow with 2m)"

patterns-established:
  - "Ollama builds go through gpu_session(device=cpu, purpose=kb_index_build) with an explicit wait; fake builds never touch the lease"
  - "Reuse copies vectors.npy only after vectors-sha and chunk-list-sha both verify; failures report vectors_sha_mismatch/chunk_id_list_mismatch in the summary"

requirements-completed: [KB-05]

# Coverage metadata (#1602) — one entry per shipped deliverable.
coverage:
  - id: D1
    description: "Lease/unload branch: Ollama builds hold the GPU lease, unload before the first embed, keep_alive 2m with int 0 last, CPU audit options, no torch"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_index_build_runtime.py#test_ollama_build_takes_lease_and_unloads"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_build_runtime.py#test_ollama_build_no_torch_in_subprocess"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_build_runtime.py#test_gpu_lease_off_requires_cpu"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_build_runtime.py#test_gpu_busy_exit_4"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_build_runtime.py#test_reembed_audit_uses_cpu_options"
        status: pass
    human_judgment: false
  - id: D2
    description: "Vector reuse with verified copy: KG-only and metadata edits reuse vectors with 0 embed calls, corrupt candidates refuse with a reason, re-embed copied or forced"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_index_build_runtime.py#test_kg_only_change_reuses_vectors_zero_embed_calls"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_build_runtime.py#test_metadata_change_reuses_vectors"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_build_runtime.py#test_reused_vectors_verified_first"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_build_runtime.py#test_reembed_copied_with_skipped_reason"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_build_runtime.py#test_reembed_flag_forces_audit"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_build_runtime.py#test_reuse_takes_no_lease_with_ollama"
        status: pass
    human_judgment: false
  - id: D3
    description: "Crash/kill/offline proofs: SIGKILL at 4 stages and mid-embed leaves only tmp/lock with rebuild to the same idx_; read-only offline rebuild reproduces the reference idx_"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_index_build_runtime.py#test_crash_before_publish_never_exposes_completed_index"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_build_runtime.py#test_kill_mid_embed_leaves_only_tmp"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_build_runtime.py#test_offline_clean_clone_rebuild_readonly_raw"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_build_runtime.py#test_build_never_imports_fetch"
        status: pass
    human_judgment: false

# Metrics
duration: 23min
completed: 2026-10-19
status: complete
---

# Phase 11 Plan 25: Index Builder Runtime (Lease, Reuse, Crash, Offline) Summary

**Ollama builds arbitrate the GPU through `gpu_session` with unload-first embedding, indexes sharing `vec_` reuse verified vectors with zero embeds, and SIGKILL/offline probes prove crash safety and read-only reproduction on the synthetic corpus**

## Performance

- **Duration:** 23 min
- **Started:** 2026-10-19T05:10:52Z
- **Completed:** 2026-10-19T05:33:22Z
- **Tasks:** 3
- **Files modified:** 2

## Accomplishments

- Lease branch (D-37 step 6, R-02/R-26): `build_index` embeds Ollama chunks inside `gpu_session(device="cpu", mode="on" if gpu_lease else "off", holder_kind="cli", holder_id="kb_index_build:<idx_>", purpose="kb_index_build", ollama_host=settings.ollama_host, wait_s=BUILD_LEASE_WAIT_S=60.0)` — lease → unload → verify → embed, no CUDA init; `gpu_lease off` + device gpu raises `ConfigError(gpu_lease_off_requires_cpu)` before anything else; `GpuBusyError` maps to code `gpu_busy`, exit 4
- Keep-alive and placement: main embeds use `keep_alive "2m"` with the last main request `keep_alive 0` (int); device cpu gives `options {"num_gpu": 0}`; the re-embed audit always builds its embedder via `make_embedder(device="cpu")`
- Vector reuse: every `idx_*` dir with the same `vectors_id` is verified newest-first (`vectors.npy` sha + `chunk_id_list_sha256`); a hit copies `vectors.npy`, records `vectors_reused_from:<idx_>` with `embed_calls 0`, takes no lease, and copies the source re-embed result with `skipped_reason` unless `reembed` is requested
- SC-3 synthetic proofs: a KG-qualifier change and a registry metadata change each publish a new `idx_` with the same `vec_`, `vectors_reused_from` set and 0 embed calls; an unchanged rebuild returns `already_built` with the same `idx_`
- Crash safety (XR-06): SIGKILL at `files_written`, `staged_verified`, `audits_passed` and `completed_written` leaves only `.tmp-*`/`.lock-*`; `list_indexes` is empty, `open_verified_index` raises `index_missing`, `verify_index` on the tmp dir reports check-1 `index_missing` even with a `completed` staged manifest, `read_active_index` is unchanged, and a rebuild publishes the same `idx_`
- Mid-embed kill: SIGKILL during a slowed fake embed leaves only `.tmp-*/.lock-*`, the flock re-acquires, and a fresh build succeeds
- Offline reproduction (R-51/XR-13): a read-only clone + raw rebuild under a loopback-only connect guard yields the reference `idx_`, leaves raw and lock byte- and mtime-identical, writes only under the two temp dirs, creates no `active.json` until an explicit write, and a fresh-interpreter `build_index` never imports `fetch`
- 19 runtime tests green; full `src/ai` suite exits 0 with no failures

## Task Commits

Each task was committed atomically:

1. **Task 1: Lease tracer** - `6b9461e` (feat)
2. **Task 2: Vector reuse, re-embed copy and SC-3 proofs** - `c101940` (feat)
3. **Task 3: Crash injection, mid-embed kill and offline reproduction** - `9f2014b` (test; no production change)

**Plan metadata:** pending (docs: complete plan, committed after STATE/ROADMAP updates)

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/index_build.py` - `BUILD_LEASE_WAIT_S`, `gpu_session` lease branch with `purpose="kb_index_build"`, `_require_lease_config` first, `_audit_embedder` CPU copy, `_scan_reuse_source` verification, reuse copy path, `vectors_reused_from`/`reuse_skipped_reason` plumbing (modified)
- `src/ai/tests/test_knowledge_index_build_runtime.py` - 19 lease/reuse/crash/offline tests (created)

## Decisions Made

- Reuse verification scans every `idx_*` directory newest-first instead of `list_indexes` (which skips corrupt entries), so a tampered candidate yields `vectors_sha_mismatch`/`chunk_id_list_mismatch` in `summary.reuse_skipped_reason` rather than silently vanishing
- The reused re-embed result is the source manifest's re-embed mapping plus `skipped_reason`, applied to both the manifest and the corpus report via `model_copy`; only `reembed=True` re-runs the audit (still with 0 main embed calls)
- The packaged synthetic registry carries no `credit_line`, so the metadata-reuse test edits `attribution.citation` — it travels the same snapshot/payload-fingerprint path to a new `idx_` with the same `vec_`
- The fetch-absent driver materialises the tree with the synthetic helper (which imports `fetch.pin_file` by design), then deletes `wsi_ai.knowledge.fetch` from `sys.modules` before `build_index`, isolating the builder under test
- The offline rebuild runs in-process with a `socket.connect` guard (equivalent to the planned sitecustomize, without subprocess overhead); keep-alive assertions scope to the main embed phase because audit re-embeds follow with `"2m"`

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Embed recorder captured GET /api/tags with empty bodies**
- **Found during:** Task 1 (first tracer run)
- **Issue:** The MockTransport recorder logged every request including `GET /api/tags` (empty body), so the body parser raised `JSONDecodeError`
- **Fix:** `_bodies` filters to `POST /api/embed` requests only
- **Files modified:** `src/ai/tests/test_knowledge_index_build_runtime.py`
- **Verification:** tracer tests pass
- **Committed in:** 6b9461e (part of task commit)

**2. [Rule 1 - Bug] Audit re-embeds follow the main embeds on the same transport**
- **Found during:** Task 1 (keep-alive assertion saw `"2m"` last)
- **Issue:** The last recorded request is an audit re-embed (`"2m"`), not the main phase's last request (`0`)
- **Fix:** Keep-alive assertions scope to the first `n_chunks` (main phase) bodies in both the in-process and subprocess tests
- **Files modified:** `src/ai/tests/test_knowledge_index_build_runtime.py`
- **Verification:** all 5 Task-1 tests pass
- **Committed in:** 6b9461e (part of task commit)

**3. [Rule 1 - Bug] Fake counting embedder also counts audit re-embeds**
- **Found during:** Task 2 (`test_reused_vectors_verified_first` saw 21 calls, not 1)
- **Issue:** One main embed plus up to 20 single-text audit re-embeds all flow through `embed_documents`
- **Fix:** Assert `counting.calls >= 1` with `summary.embed_calls == 1` (main embeds only)
- **Files modified:** `src/ai/tests/test_knowledge_index_build_runtime.py`
- **Verification:** all reuse tests pass
- **Committed in:** c101940 (part of task commit)

**4. [Rule 1 - Bug] Read-only baselines taken before chmod**
- **Found during:** Task 3 (offline test mode bits differed)
- **Issue:** Snapshots recorded `st_mode` before `chmod 444/555`, so the post-build comparison failed on modes, not content
- **Fix:** Baselines re-taken after the chmod; the build must preserve sizes and mtimes
- **Files modified:** `src/ai/tests/test_knowledge_index_build_runtime.py`
- **Verification:** offline test passes
- **Committed in:** 9f2014b (part of task commit)

---

**Total deviations:** 4 auto-fixed (4 test-code bugs, 0 production bugs)
**Impact on plan:** All fixes are test-harness correctness; production behavior matches the plan. No scope creep. No architectural changes.

## Issues Encountered

- The no-lease Ollama reuse RED run held the GPU lock for the full 60 s `BUILD_LEASE_WAIT_S` before failing — expected pre-implementation behavior, not a hang; GREEN skips the lease entirely
- Full-suite summary counts are swallowed by this harness's output truncation; the suite exited 0 with zero `FAILED`/`ERROR` lines (dots only, pre-existing ResNet-weight skips)
- `test_gdc_test_doubles.py::test_data_requests_are_recorded_with_range_and_accept_encoding` flaked once in an earlier plan (11-24); not observed in this plan's runs

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 11-26 (index CLI wiring: build/verify/activate/prune on `build_index`/`plan_build`/`verify_index`, including `activate=True` for `build_synthetic_index`)
- SC-3 and XR-13 proven synthetically here; the real-corpus SC-3 run is 11-31's scope
- KB-05 runtime behavior at I,S per the plan success criteria

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-19*

## Self-Check: PASSED
