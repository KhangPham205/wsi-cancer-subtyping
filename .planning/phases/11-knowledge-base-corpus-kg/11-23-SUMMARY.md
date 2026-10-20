---
phase: 11-knowledge-base-corpus-kg
plan: 23
subsystem: knowledge-index
tags: [index-build, staged-validation, atomic-publish, verify-index, synthetic-index, kb-05]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg (11-15)
    provides: packaged synthetic corpus and prepare_synthetic_knowledge
  - phase: 11-knowledge-base-corpus-kg (11-16)
    provides: normalize_source with the D-21 reuse rule
  - phase: 11-knowledge-base-corpus-kg (11-20)
    provides: compile_kg, validate_kg, kg versioning
  - phase: 11-knowledge-base-corpus-kg (11-21)
    provides: RagVectorsIdentity/RagIndexIdentity, IndexManifest, SourcesSnapshot
  - phase: 11-knowledge-base-corpus-kg (11-22)
    provides: run_audits/failed_audits, build_corpus_report/report_bytes
provides:
  - Immutable RAG index builder (BuildRequest/BuildResult/BuildPlan, plan_build, build_index, D-37 steps 1-11)
  - Private staged validator with SHARED_CHECKS plus the public collecting verifier (D-39, R-46)
  - No-overwrite atomic publish under the per-index lock with fsync
  - build_synthetic_index, the one synthetic builder later phases wrap (D-42)
affects: [11-24 (public opener + corruption matrix), 11-25 (lease/reuse/crash tests), 11-26 (index CLI wiring activate), phase-12 (retrieval hydration), phase-17 (poisoned builds)]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
actuals:
  tokens: 22414
  tasks: 3
  commits: 3

# Tech tracking
tech-stack:
  added: []
  patterns: [staged-validate-then-audit-then-single-rename, shared-check-function-objects, collecting-verifier-report]

key-files:
  created:
    - src/ai/wsi_ai/knowledge/_index_checks.py
    - src/ai/wsi_ai/knowledge/index_store.py
    - src/ai/wsi_ai/knowledge/index_build.py
    - src/ai/tests/test_knowledge_index_build.py
  modified:
    - src/ai/wsi_ai/knowledge/testing/synthetic.py

key-decisions:
  - "Default kg_path follows the build registry's knowledge_dir, not settings (registry overrides carry their own tree)"
  - "Verifying manifest pins 4 content files; corpus_report.json joins at completed time after audits (staged check 5 sees only written files)"
  - "Ollama path takes GpuLease purpose kb_index_build with unload-first; vector-reuse copy stays 11-25"

patterns-established:
  - "Staged validator and public verifier iterate the same SHARED_CHECKS function objects over the same _Ctx"
  - "Publish is os.rename under the held lock after an existence check; os.replace never publishes"

requirements-completed: [KB-05]

# Coverage metadata (#1602) — one entry per shipped deliverable.
coverage:
  - id: D1
    description: "Builder pipeline D-37 steps 1-11 with no-overwrite atomic publish (fake embedder)"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_index_build.py (22 tests)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Private staged validator, SHARED_CHECKS 3-10 plus spec-12, and the public collecting verify_index"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_index_build.py (22 tests)"
        status: pass
    human_judgment: false
  - id: D3
    description: "build_synthetic_index producing byte-identical, path-free synthetic indexes in any root"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_index_build.py (22 tests)"
        status: pass
    human_judgment: false
  - id: D4
    description: "Builder guards (fixture policy, raw verification, exists-invalid, lock busy, empty selection) and plan_build dry run"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_index_build.py (22 tests)"
        status: pass
    human_judgment: false

# Metrics
duration: 30min
completed: 2026-10-19
status: complete
commits: 3
plan_head_before: 589944b28cee198603166142a51682c11f9c919d
plan_head_after: bc63d24f3cc479546966ec97a8e98aa98710f2c3
---

# Phase 11 Plan 23: Index builder, staged validation and atomic publish Summary

**Immutable RAG index builder with private staged validation, shared check functions, no-overwrite atomic publish, and the one synthetic index builder — 22 tests green, full src/ai suite 1919 passed**

## Performance

- **Duration:** 30 min
- **Started:** 2026-10-19T04:03:11Z
- **Completed:** 2026-10-19T04:32:36Z
- **Tasks:** 3
- **Files modified:** 5

## Accomplishments

- `index_build.py`: `BuildRequest` (no `activate` field), `BuildResult`, `BuildPlan`, `plan_build` dry run, and `build_index` running D-37 steps 1-11 — fixture policy, raw verification, normalise-or-reuse, chunking, both identities, `already_built` no-op, non-blocking per-index lock, embed, KG compile, verifying-staged-audits-completed lifecycle, fsync, single-rename publish, public re-verify
- `_index_checks.py` (private): `VerifyReport`, `CheckFailure`, checks 3-10 plus the spec half of 12 as module-level functions in one ordered `SHARED_CHECKS` tuple, and `verify_staged_index` with the `.tmp-idx_<id>-<8hex>` / `verifying`-only lifecycle gate
- `index_store.py`: `write_index_files` (canonical JSONL, `<f4` C-order npy, sha read-back) and the public collecting `verify_index` (checks 1-2 gate, same `SHARED_CHECKS` objects, live registry check 11 with drift rows, live embedder check 12, optional audits); re-exports `VerifyReport`
- `testing/synthetic.py`: `SyntheticIndex` and `build_synthetic_index` (production-root refusal, synthetic environ, manifest synthetic, `activate=True` refused until 11-26)
- `test_knowledge_index_build.py`: 22 tests covering the tracer, XR-06 ordering, staged/audit failure cleanup, the validator privacy boundary, and every Task 3 guard

## Task Commits

Each task was committed atomically:

1. **Task 1: Build tracer — build_synthetic_index end to end** - `0cef382` (feat)
2. **Task 2: R-46 staging — order, failures, validator boundary** - `74abc58` (test)
3. **Task 3: Builder guards — fixture policy, refusals, plan_build** - `bc63d24` (test)

**Plan metadata:** pending (docs: complete plan, committed after STATE/ROADMAP updates)

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/_index_checks.py` - shared checks 3-10 + spec-12, `VerifyReport`, private `verify_staged_index`
- `src/ai/wsi_ai/knowledge/index_store.py` - `write_index_files`, public `verify_index`, `VerifyReport` re-export
- `src/ai/wsi_ai/knowledge/index_build.py` - `BuildRequest/Result/Plan`, `plan_build`, `build_index`, `_publish_checkpoint` hook
- `src/ai/wsi_ai/knowledge/testing/synthetic.py` - added `SyntheticIndex`, `build_synthetic_index`
- `src/ai/tests/test_knowledge_index_build.py` - 22 plan tests

## Decisions Made

- Default `kg_path` follows the build registry's `knowledge_dir`, not `settings.knowledge_dir`, so registry overrides (Phase 17 parameters) resolve their own KG file. Found by `test_registry_override_raw_dirs_normalized_dir` (Rule 1 bug, fixed in Task 3 commit).
- The `verifying` manifest pins the 4 staged content files; `corpus_report.json` is written after audits pass and joins the `completed` manifest. This keeps staged check 5 (file shas) truthful about what exists at staged time.
- No `atomic_publish_dir` anywhere in the builder (acceptance grep = 0); publish is an existence check plus `os.rename` under the held lock, since `os.replace` silently replaces an empty dir (RESEARCH Pattern 5).
- `build_synthetic_index(activate=True)` raises `ConfigError(invalid_value)` until 11-26 wires activation — an explicit refusal, not a stub.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Default kg_path ignored the registry override's tree**
- **Found during:** Task 3 (`test_registry_override_raw_dirs_normalized_dir`)
- **Issue:** The default KG path resolved against `settings.knowledge_dir`, so a build with a registry override loaded from another tree failed with `KgValidationError(schema_invalid)` on a missing file.
- **Fix:** Resolve the default from `registry.knowledge_dir / "kg" / f"{corpus_id}.kg.yaml"`.
- **Files modified:** `src/ai/wsi_ai/knowledge/index_build.py`
- **Verification:** The override test passes; all 22 plan tests green.
- **Committed in:** `bc63d24` (part of task commit)

**2. [Rule 1 - Bug] keep_failed_tmp flag was not honored**
- **Found during:** Task 2 (`test_staged_verify_failure_removes_tmp_exit_3[True]`)
- **Issue:** The pre-rename failure path always removed the tmp dir, ignoring `keep_failed_tmp`.
- **Fix:** Skip `shutil.rmtree` when `req.keep_failed_tmp` is set.
- **Files modified:** `src/ai/wsi_ai/knowledge/index_build.py`
- **Verification:** Both parametrizations pass.
- **Committed in:** `74abc58` (part of task commit)

---

**Total deviations:** 2 auto-fixed (2 bugs)
**Impact on plan:** Both were correctness fixes required by the plan's own acceptance tests. No scope creep.

## Issues Encountered

- TDD RED confirmation: the 4 Task-2 ordering/hook tests failed before the reorder and hook placement (hook never called, tamper never planted), then passed — recorded here, not as deviations.
- Full-suite summary line is swallowed by this harness's output truncation; the count (1919 tests, 0 failures, 0 errors, 14 pre-existing ResNet-weight skips) was read from `--junitxml` output instead.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 11-24 (public opener `open_verified_index` + corruption matrix through `verify_index`) and 11-25 (lease/reuse/crash tests against `_publish_checkpoint` and the Ollama branch).
- 11-26 wires `index build/verify/activate` CLIs on `build_index`/`plan_build`/`verify_index`, including `activate=True`.
- GPU lease, vector reuse and crash/kill tests are 11-25's scope; the builder records `vectors_reused_from: None` and `embed_calls` for them.

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-19*

## Self-Check: PASSED
