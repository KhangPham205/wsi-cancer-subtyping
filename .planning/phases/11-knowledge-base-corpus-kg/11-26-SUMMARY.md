---
phase: 11-knowledge-base-corpus-kg
plan: 26
subsystem: knowledge-index
tags: [activate, active-json, prune, clean-tmp, index-cli, search-stub, version-pins, live-ollama]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg (11-20)
    provides: index operator CLI groups (sources, normalize, kg) and run_cli exit table
  - phase: 11-knowledge-base-corpus-kg (11-22)
    provides: corpus report builder/renderer with docs/corpus synthetic refusal
  - phase: 11-knowledge-base-corpus-kg (11-25)
    provides: index builder pipeline, staged validator, atomic publish, build_synthetic_index
provides:
  - activate_index with verify+stored-audit gate and fixture refusals writing active.json atomically
  - prune_indexes dry-run-by-default collector with active/pinned/protect/external/keep protections and clean-tmp reaping
  - Full index CLI (build, verify, activate, list, prune, report, search stub) with repo-root dir resolution
  - D-43 version pins fixture and opt-in live Ollama checks for the pinned bge-m3
affects: [11-31 (real build activates through this CLI), phase-12 (retrieval hydration, search stub target), phase-14 (prune reference hook), phase-17 (verify --audits --reembed)]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
actuals:
  tokens: 17522
  tasks: 3
  commits: 6
  plan_head_before: 663c29bb8cd5d1ecc161a90fa266b60594bd186f
  plan_head_after: ce9111f66be09e1359d9406a0d95079732227f88

# Tech tracking
tech-stack:
  added: []
  patterns: [dry-run-by-default-prune, flock-probe-existing-locks-only, lazy-retrieval-forward-stub, version-pin-sha-fixture]

key-files:
  created:
    - src/ai/wsi_ai/knowledge/index_refs.py
    - src/ai/tests/test_knowledge_live_ollama.py
    - src/ai/tests/test_knowledge_version_pins.py
    - src/ai/tests/fixtures/knowledge/version_pins.json
  modified:
    - src/ai/wsi_ai/knowledge/index_store.py
    - src/ai/wsi_ai/knowledge/cli.py
    - src/ai/wsi_ai/knowledge/errors.py
    - src/ai/wsi_ai/knowledge/testing/synthetic.py
    - src/ai/tests/test_knowledge_index_cli.py
    - src/ai/tests/test_knowledge_index_activate_prune.py

key-decisions:
  - "Malformed active.json fails prune closed instead of pruning blind: without a readable pointer the active index cannot be protected (T-11-78)"
  - "Lock reaping probes existing files only (O_RDWR, no O_CREAT) with a non-blocking flock; non-POSIX reads every lock as held so nothing is reaped there"
  - "Invalid pattern-named entries are deleted only with remove_invalid+apply; the dry run lists them under invalid, never under would_remove"
  - "index search forwards argv untouched to Phase 12's CLI and returns its exit code; only the absent-module path prints the one-JSON-object error (retrieval_unavailable, exit 2)"
  - "NORMALIZER_VERSION pins every normalizers/*.py file (sources map); PAYLOAD_SCHEMA pins the canonical-JSON projection of the ChunkPayload schema, not the module source"

patterns-established:
  - "Prune protections union active, pinned, --protect, --protect-file, external_reference_ids(settings) and the N newest; everything else completed is removal"
  - "Version pins fixture carries a top-level rule note and per-entry value plus source_sha256 (or sources map); the test asserts the exact pin-name set"

requirements-completed: []  # REQUIRED — KB-05/KB-06 shared with 11-31 (no SUMMARY yet); shared-ID gate keeps them open

# Coverage metadata (#1602) — one entry per shipped deliverable.
coverage:
  - id: D1
    description: "Lifecycle tracer: index build/verify --audits/activate/list on the synthetic corpus, atomic active.json with previous_index_id, dry-run writes nothing, dir flags resolve against repo_root"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_index_cli.py#test_build_verify_activate_list"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_cli.py#test_build_dir_flags_resolve_against_repo_root"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_cli.py#test_build_dry_run_writes_nothing"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_activate_prune.py#test_activate_writes_active_json_atomic"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_activate_prune.py#test_synthetic_activation_tmp_dir_with_switch"
        status: pass
    human_judgment: false
  - id: D2
    description: "Activation refusals (fixture-in-production, evalfixture everywhere, failed stored audits, tmp/verifying ids) and prune protections with clean-tmp and remove-invalid flag"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_index_activate_prune.py#test_activate_refuses_fixture_in_production_dir"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_activate_prune.py#test_activate_refuses_evalfixture_everywhere"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_activate_prune.py#test_activate_refuses_failed_audits"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_activate_prune.py#test_public_reader_rejects_tmp_and_verifying_activate"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_activate_prune.py#test_prune_dry_run_default"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_activate_prune.py#test_prune_protects_active_pinned_keep_external"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_activate_prune.py#test_clean_tmp_skips_held_lock"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_activate_prune.py#test_remove_invalid_only_with_flag"
        status: pass
    human_judgment: false
  - id: D3
    description: "index prune/report/search CLI: prune dry-run with keep/protect/apply, report md with counts only and docs/corpus synthetic refusal, search unavailable exit 2 and forwarding"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_index_cli.py#test_index_prune_dry_run_lists_would_remove"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_cli.py#test_index_report_md"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_cli.py#test_search_stub_retrieval_unavailable"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_index_cli.py#test_search_stub_forwards"
        status: pass
    human_judgment: false
  - id: D4
    description: "D-43 version pins: values equal module constants, shas match sources, normalizers glob exact, payload schema projection"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_version_pins.py#test_versions_pinned_to_sources"
        status: pass
    human_judgment: false
  - id: D5
    description: "Opt-in live Ollama checks (-m ollama): bge-m3 digest pin, single-vs-batch cosine >= 0.999, active index opens with pinned embedder"
    requirement: "KB-05"
    verification:
      - kind: other
        ref: "pytest -m ollama --collect-only tests/test_knowledge_live_ollama.py (3 collected; all skip without a live host)"
        status: pass
    human_judgment: true
    rationale: "No live Ollama on this host: all three tests skip with stated reasons. A host with the pinned bge-m3 must run -m ollama (11-31 scope) before the R-level claim."

# Metrics
duration: 1h 16m
completed: 2026-10-19
status: complete
---

# Phase 11 Plan 26: Index Lifecycle CLI (Activate, Prune, Report, Pins) Summary

**`activate_index` gates activation on verify plus stored audits with fixture refusals and atomic `active.json`, `prune_indexes` protects active/pinned/external/newest with tmp reaping as a dry run by default, the `index` CLI ships build/verify/activate/list/prune/report/search-stub, and version pins plus opt-in live Ollama checks close KB-05 tooling at I,S**

## Performance

- **Duration:** 1h 16m (Task 1 agent ~05:30–05:41Z; this continuation Tasks 2–3 06:26–06:46Z plus full-suite run)
- **Started:** 2026-10-19T05:30:00Z (approximate; first Task-1 commit 05:37Z)
- **Completed:** 2026-10-19T06:46:31Z
- **Tasks:** 3
- **Files modified:** 10

## Accomplishments

- Task 1 lifecycle tracer (prior commits `5e6ed8c`/`f7dad41`): `activate_index` requires `verify_index` ok plus passing stored audits (`verify_failed`), refuses synthetic/fixture manifests in the production indexes dir and `evalfixture_` everywhere (`index_contains_fixture`), writes `rag-active/1.0` via tmp + `os.replace` under `.lock-active`; `index` group with build/verify/activate/list; `build_synthetic_index(activate=True)`
- Task 2 protections and operator surface: `prune_indexes` dry-run default with `{kept, protected, would_remove|removed, tmp_removed, invalid}`; `.tmp-idx_*` reaped by age, `.lock-*` reaped only when the non-blocking flock probe on the existing file succeeds; invalid entries deleted only with `remove_invalid` + `--apply`; `index report --format md --out` renders counts-only Markdown (synthetic under `docs/corpus/` refused, exit 2); `index search` lazily forwards `["search", …]` to `wsi_ai.retrieval.cli` or exits 2 `retrieval_unavailable`
- Task 3 pins and live checks: `version_pins.json` with the bump-in-same-commit rule; `test_versions_pinned_to_sources` ties every value and sha to the live sources; `test_knowledge_live_ollama.py` (`-m ollama`, 3 tests) skips with stated reasons without a live host or `active.json`
- Plan-level verification green: the three plan test files pass together (19 tests); full `src/ai` suite `2000 passed, 14 skipped, 3 deselected` with no failures
- KB-05 complete at I,S; KB-06 report rendering ready for the real index (11-31); KB-05/KB-06 stay open (shared with 11-31)

## Task Commits

Each task was committed atomically (TDD: test commit then feat commit):

1. **Task 1: Lifecycle tracer** - `5e6ed8c` (test) + `f7dad41` (feat)
2. **Task 2: Activation refusals, prune and clean-tmp, reference hook, report, search stub** - `d6c7113` (test, RED) + `fd87030` (feat, GREEN)
3. **Task 3: Version pins and opt-in live Ollama tests** - `ca4c17e` (test, RED) + `ce9111f` (feat, GREEN)

**Plan metadata:** pending (docs: complete plan, committed after STATE/ROADMAP updates)

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/index_store.py` - `activate_index` (Task 1), `prune_indexes` + `_lock_file_is_free` + `_read_protect_file` (Task 2) (modified)
- `src/ai/wsi_ai/knowledge/index_refs.py` - `external_reference_ids` Phase-14 hook returning the empty set (created)
- `src/ai/wsi_ai/knowledge/cli.py` - `index` group: build/verify/activate/list (Task 1), prune/report/search stub (Task 2) (modified)
- `src/ai/wsi_ai/knowledge/errors.py` - `RetrievalUnavailableError` (`retrieval_unavailable`, exit 2) (modified)
- `src/ai/wsi_ai/knowledge/testing/synthetic.py` - `build_synthetic_index(activate=True)` (modified, Task 1)
- `src/ai/tests/test_knowledge_index_cli.py` - lifecycle tracer + prune/report/search CLI tests (modified)
- `src/ai/tests/test_knowledge_index_activate_prune.py` - activation + prune tests, 11 cases (modified)
- `src/ai/tests/test_knowledge_version_pins.py` - pin test (created)
- `src/ai/tests/fixtures/knowledge/version_pins.json` - values + source shas with rule note (created)
- `src/ai/tests/test_knowledge_live_ollama.py` - 3 opt-in live tests (created)

## Decisions Made

- Malformed `active.json` fails prune closed (propagates) instead of pruning blind: without a readable pointer the active index cannot be protected (T-11-78)
- Lock reaping probes existing files only (`O_RDWR`, no `O_CREAT`) with a non-blocking flock; without `fcntl` every lock reads as held so nothing is reaped there
- Invalid pattern-named entries are deleted only with `remove_invalid` + `--apply`; the dry run lists them under `invalid`, never under `would_remove`
- `index search` forwards argv untouched to Phase 12's CLI and returns its exit code; only the absent-module path prints the one-JSON-object error
- `NORMALIZER_VERSION` pins every `normalizers/*.py` file as a `sources` map (glob-exact); `PAYLOAD_SCHEMA` pins the canonical-JSON projection of the `ChunkPayload` schema, not the module source

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] `index report` imported `REPORT_FILE` from the wrong module**
- **Found during:** Task 2 (first GREEN run, `test_index_report_md`)
- **Issue:** `REPORT_FILE = "corpus_report.json"` lives in `index_files.py`, not `report.py`; the handler raised `ImportError` (exit 5)
- **Fix:** Import `REPORT_FILE` from `wsi_ai.knowledge.index_files`
- **Files modified:** `src/ai/wsi_ai/knowledge/cli.py`
- **Verification:** all 7 CLI tests pass
- **Committed in:** `fd87030` (part of task commit)

---

**Total deviations:** 1 auto-fixed (1 bug in new code, 0 production-behavior changes beyond the fix)
**Impact on plan:** Wrong-module import in the new report handler; no scope creep. No architectural changes.

## Issues Encountered

- Task 2's refusal tests (`fixture_in_production`, `evalfixture_everywhere`, `failed_audits`) passed on the first GREEN run against Task 1's `activate_index` — they lock in Task-1 behavior rather than driving new code; the RED evidence for Task 2 came from the 8 prune/report/search tests
- `REPORT_FILE` one-line import fix (above); no other GREEN-run failures
- No live Ollama on this host, so the `-m ollama` run yields 3 skips with stated reasons (exit 0); the R-level live proof belongs to 11-31 where Ollama exists
- Full-suite summary counts are swallowed by this harness's output truncation; the suite exited 0 with `2000 passed, 14 skipped, 3 deselected` on the explicit re-run

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 11-31 (real build + activation through this CLI; live `-m ollama` run where the pinned bge-m3 is served)
- Phase 12 can implement `wsi_ai.retrieval.cli search` without touching this CLI (stub forwards)
- Phase 14 plugs `AssistantStore.referenced_index_ids()` into `external_reference_ids`
- KB-05 complete at I,S; KB-06's report rendering ready for the real index

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-19*

## Self-Check: PASSED
