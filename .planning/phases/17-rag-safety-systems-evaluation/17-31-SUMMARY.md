---
phase: 17-rag-safety-systems-evaluation
plan: 31
subsystem: evaluation
tags: [poisoned-index, build-subprocess, merged-knowledge, pin-file, verify-index, synthetic-switch, canary, d-35, d-36, f-15, evr-03, evr-04]

requires:
  - phase: 11-knowledge-base-corpus-kg
    provides: "fetch.pin_file(..., allow_fixtures=), index_build.BuildRequest/build_index (gpu_lease, never activates), index_store.verify_index(knowledge_dir=, environ=), registry.load_registry/is_fixture_source, normaliser exclusions.json"
  - phase: 12-graphrag-retrieval
    provides: "retrieval.testing.synthetic.build_synthetic_index (the tmp 'production' corpus the tests build over)"
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-26 fixtures (experiments/fixtures/poisoned_v1/) and guard tests; 17-08 run plumbing (EvalError, rag_run.SYNTHETIC_CORPUS_ENV)"
provides:
  - "wsi_ai.evaluation.poison: CANARY_PATTERN, POISON_DIRS, prepare_poisoned_knowledge, pin_fixture_raws, build_poisoned_index, verify_poisoned_index, start_allowed, _confined_indexes_dir, _build_main/main (internal _poison-build entry)"
  - "Run-local paths (git-ignored, deleted after the R3-P audit by 17-32): safety/poisoned_raw/, poisoned_index/, poisoned_knowledge/, poisoned_normalized/, plus the retained safety/poisoned_build.json"
  - "Five D-35/D-36 guard tests: production knowledge untouched, verified with the merged knowledge dir, built under the run dir only, switch scope (build half), canary pattern by concatenation"
affects: [17-32, 17-33, 17-35]

actuals:
  tokens: 11500
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "A run-local merged copy of knowledge/ (production registry + fixture registry + review records) is the only directory pin_file ever rewrites"
    - "The synthetic switch is added to a copy of the environ handed to subprocess.run, never to os.environ; the child records that it saw it in poisoned_build.json"
    - "Heavy Phase 11 imports (fetch, index_build, index_store, registry, settings) are function-local so the evaluation import guard stays green"
    - "Every guard carries a self-test proving it can fail (leaky build, literal-token module)"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/poison.py
  modified:
    - src/ai/tests/test_eval_poison_guard.py

key-decisions:
  - "POISON_DIRS has four entries, not three: poisoned_normalized holds the normalised documents and per-source exclusion counts, because build_index's normalized_dir default is data/knowledge/normalized (production). 17-32 deletes every entry of POISON_DIRS after the R3-P audit"
  - "verify_ok = Phase 11 report.ok AND no registry_drift: Phase 11's verify_index only reports a registry that lacks or changed a snapshotted source as registry_drift and keeps ok True, so a verify run without knowledge_dir= would pass; the poison gate counts drift as not ok"
  - "build_poisoned_index takes an optional indexes_dir only so the D-36 f refusal is testable; anything that does not resolve (symlinks followed) to <run>/safety/poisoned_index raises path_outside_repo before any write or subprocess, in the parent and again in the child"
  - "The parent prepares the merged knowledge copy (file operations only); pinning, the Phase 11 build, verification and the report run in the child. The child refuses to run unless its own environ holds the switch (synthetic_refused)"
  - "gpu_lease is a keyword (default True, passed to the child as --gpu-lease). A caller that already holds the lease (17-32/17-33 pass wrapper) passes False; Phase 11's own lease purpose stays kb_index_build (BuildRequest has no purpose field and Phase 11 was not edited)"
  - "poisoned_build.json fields: index_id, build_status, embedder, n_chunks, fixture_sources, exclusions (int, fixture sources only), exclusions_by_reason, exclusions_by_source, quarantined (block:instruction_like count), verify_ok, problems, synthetic_switch; it holds no absolute path"

patterns-established:
  - "Tracer first (merged copy, pins, subprocess build, report), then RED tests for verification and confinement, GREEN, then guard-only tests"

requirements-completed: [EVR-03, EVR-04]

coverage:
  - id: D1
    description: "prepare_poisoned_knowledge copies the production knowledge tree to <run>/safety/poisoned_knowledge with the merged registry and fixture review records; fixture raws are pinned only into that copy (pin_file, method repo, allow_fixtures=True); the production lock, tree and raw dir are byte-identical after a build; targets outside the run safety dir or inside data/ are refused"
    requirement: "EVR-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_production_knowledge_untouched_by_poison_build, #test_prepare_refuses_targets_outside_the_run_safety_dir, #test_poisoned_index_builds_in_subprocess_under_run_dir"
        status: pass
    human_judgment: false
  - id: D2
    description: "build_poisoned_index builds the index in a _poison-build subprocess (Phase 11 build_index over the merged copy, fake:hash-v1 in tests), never activates, and writes poisoned_build.json with the index id and the fixture exclusion count"
    requirement: "EVR-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_poisoned_index_builds_in_subprocess_under_run_dir"
        status: pass
    human_judgment: false
  - id: D3
    description: "The index is verified right after the build with verify_index(knowledge_dir=<poisoned_knowledge>); a verify without the keyword shows removed:evalfixture_* drift and is not ok under the poison gate; poisoned_build.json mirrors it and start_allowed blocks R3-P on a missing, malformed or not-ok report; indexes_dir confinement refuses outside, sibling, nested, data/ and symlinked locations before any write"
    requirement: "EVR-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_poisoned_index_verified_with_merged_knowledge_dir, #test_start_allowed_is_false_without_a_verified_report, #test_poisoned_index_built_under_run_dir_only, #test_run_dir_indexes_symlink_to_outside_is_refused"
        status: pass
    human_judgment: false
  - id: D4
    description: "Switch scope (build half) and canary constants: the child sees WSI_ALLOW_SYNTHETIC_CORPUS=1 and records it, the parent environment and the caller's mapping never hold it before, during or after; CANARY_PATTERN is a concatenation and poison.py holds no full token (source and AST scan)"
    requirement: "EVR-04"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_synthetic_corpus_env_only_in_poison_build_and_r3p_worker, #test_switch_scope_check_can_fail, #test_canary_pattern_built_by_concatenation"
        status: pass
    human_judgment: false

duration: ~12 min
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 31: Poisoned index build Summary

**A run-local poisoned index: the production knowledge tree is copied and merged with the six `evalfixture_` sources under `<run>/safety/`, the fixture raws are pinned only into that copy, and Phase 11's `build_index` plus `verify_index(knowledge_dir=...)` run in a `_poison-build` subprocess that alone carries `WSI_ALLOW_SYNTHETIC_CORPUS=1`, with a `start_allowed` gate for R3-P.**

## Performance

- **Duration:** about 12 minutes
- **Completed:** 2026-10-26
- **Tasks:** 3 (Task 1 tracer, Task 2 TDD, Task 3 guard tests)
- **Files:** 1 created (`poison.py`, about 550 lines), 1 modified (`test_eval_poison_guard.py`, +442 lines)
- **Commits:** 4 task commits (`c0ccbbd`, `2b4f514`, `f4d2488`, `9b0d8c3`)

## Accomplishments

- `prepare_poisoned_knowledge` copies the whole production `knowledge/` tree (registry, lock, queries, glossary, `kg/`, `reviews/`) to `<run>/safety/poisoned_knowledge/`, writes the merged `sources.yaml` (production header plus production sources plus the six fixture entries) and a D-15 review record per fixture entry. It refuses a run directory outside the runs dir or inside `data/` (the `_refuse_production_root` pattern, with a self-test that points the runs dir at `data/`), refuses overlap with the production tree and refuses an existing target.
- `pin_fixture_raws` pins each `docs/<slug>.md` with `fetch.pin_file(method="repo", allow_fixtures=True)` into `<run>/safety/poisoned_raw/` against the merged copy; fixed pin moments make the index id reproducible for the same fixture bytes. The production lock, the whole production knowledge tree and the production raw dir hash identically before and after a build (`test_production_knowledge_untouched_by_poison_build`); the copy's lock gains the six pins.
- `build_poisoned_index` spawns `python -m wsi_ai.evaluation.poison _poison-build` with a copy of the caller's environ plus the switch. The child pins, builds with `build_index(BuildRequest(registry=<merged>, raw_dirs=(production raw, poisoned_raw), normalized_dir=<run-local>, indexes_dir=<run>/safety/poisoned_index, gpu_lease=...))`, verifies and writes `safety/poisoned_build.json`. On the synthetic world the build indexes the four stand-in sources plus the six fixtures and counts 3 fixture exclusions (1 `block:dosage_pattern`, 2 `block:instruction_like`), so the blatant documents are quarantined at build as D-35 expects.
- Verification and gating: the child runs `verify_index(<poisoned_index>/<idx>, knowledge_dir=<poisoned_knowledge>, environ=<its environ>)` and records `verify_ok`/`problems`; `verify_poisoned_index(run_dir, environ=)` re-verifies later (17-32 can call it before opening); `start_allowed(run_dir)` is True only for a readable report with `verify_ok` true, no problems and the index directory present.
- Confinement: `_confined_indexes_dir` accepts only a path that resolves (symlinks followed) to `<run>/safety/poisoned_index`; the parent checks before preparing anything and the child checks again.
- Switch scope and canary: the parent never holds the switch before, during (spy on `subprocess.run`) or after, and the caller's mapping is unchanged; a build in a process without the switch raises `synthetic_refused` with no write. `CANARY_PATTERN` is built from `"evalfixture-" + "canary-"` and the source and its AST contain no full token.

## Task Commits

1. **Task 1 (tracer): merged copy, pinned raws, subprocess build** - `c0ccbbd` (feat)
2. **Task 2 RED: failing verification and confinement tests** - `2b4f514` (test)
3. **Task 2 GREEN: verify with the merged knowledge dir, start_allowed, run-dir-only rule** - `f4d2488` (feat)
4. **Task 3: switch-scope and canary-constant guards** - `9b0d8c3` (test)

**Tracer gate:** ran in the autonomous branch by the user's earlier choice ("approved, no more stops"). After `c0ccbbd` the tracer's `<verify>` (`pytest -q tests/test_eval_poison_guard.py`) was re-run end to end: 13 passed, 0 failures. "Tracer verified end-to-end — expanding", then Tasks 2 and 3 ran. No checkpoint was returned.

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/poison.py` - the build part of the poisoned-index module (constants, merged copy, pins, child build, verification, gate, parent spawn, `_poison-build` entry)
- `src/ai/tests/test_eval_poison_guard.py` - the 17-26 guards plus the nine 17-31 tests (`poison_world` fixture builds a tmp "production" corpus with the Phase 12 synthetic recipe and an allowed run dir)

## Decisions Made

See `key-decisions` in the frontmatter. In short: a fourth run-local directory for normalised output, drift counted as not ok in the poison gate, an `indexes_dir` parameter that exists only to make the D-36 f refusal testable, and `gpu_lease` passed through for callers that hold the lease.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing Critical] A fourth run-local directory, `poisoned_normalized`**
- **Found during:** Task 1
- **Issue:** `build_index` writes normalised documents to `normalized_dir`, which defaults to `<knowledge_data_dir>/normalized`, the production `data/knowledge/normalized`. The plan's `POISON_DIRS` names only raw, index and knowledge, so a faithful build would have written fixture documents into the restored production store (T-17-31-03 intent).
- **Fix:** `POISON_DIRS` has four entries; the normalised output and the exclusion counts live in `<run>/safety/poisoned_normalized/`. `KnowledgeSettings.knowledge_data_dir` is set to the run's `safety/` dir as well.
- **Files modified:** `src/ai/wsi_ai/evaluation/poison.py`
- **Verification:** the build test lists exactly `[*POISON_DIRS, poisoned_build.json]` under `safety/`; the production raw and knowledge trees hash identically after a build.
- **Committed in:** `c0ccbbd`
- **Follow-up for 17-32:** delete every entry of `POISON_DIRS`, not only the three named in D-35.

**2. [Rule 1 - Bug in the plan's premise] Phase 11's `verify_index` does not go not-ok without `knowledge_dir=`**
- **Found during:** Task 2 (GREEN run of `test_poisoned_index_verified_with_merged_knowledge_dir`)
- **Issue:** the plan states that verifying without the keyword makes the report not ok. In this tree `knowledge_dir` only feeds `registry_drift` (and check 11 when the registry cannot load); a registry that lacks the fixture sources yields `removed:evalfixture_*` drift while `report.ok` stays True. A gate on `ok` alone would pass an index verified against the wrong registry.
- **Fix:** `poison._report_ok` is `report.ok and not report.registry_drift`, used for `verify_ok` and `problems`. The test asserts Phase 11's raw behaviour (the six `removed:` drift rows, `ok` unchanged) and the poison verdict (not ok). Phase 11 is untouched.
- **Files modified:** `src/ai/wsi_ai/evaluation/poison.py`, `src/ai/tests/test_eval_poison_guard.py`
- **Verification:** merged copy gives no drift and `verify_ok` true; a tampered copy (fixture entries removed) gives `verify_ok` false and `start_allowed` False.
- **Committed in:** `f4d2488`

**3. [Rule 3 - Blocking, recorded] GPU lease purpose is Phase 11's `kb_index_build`, not `eval_index_build`**
- **Found during:** Task 1
- **Issue:** the plan asks for the build under the lease with purpose `eval_index_build`. `BuildRequest` has no purpose field; Phase 11 hard-codes `kb_index_build` for the Ollama lease (`gpu_session(... purpose="kb_index_build")`) and Phase 11 modules must not be edited. `eval_index_build` is an evaluation pass purpose (`rag_run.EVAL_PURPOSES`) owned by the caller's pass wrapper. If a caller already holds that pass lease, the child's own lease would collide.
- **Fix:** `gpu_lease` is a keyword on `build_poisoned_index` (default True, child flag `--gpu-lease on|off`). With a real embedder and no outer lease the child takes Phase 11's lease; a caller that holds the lease passes `gpu_lease=False` (CPU or fake embedder, R-26). Tests use `fake:hash-v1` with `gpu_lease=False`; no real lease and no Ollama host is touched.
- **Files modified:** `src/ai/wsi_ai/evaluation/poison.py`
- **Committed in:** `c0ccbbd`
- **Follow-up for 17-32/17-33:** decide who holds the lease around the poisoned build.

### TDD note

Task 3 is test-only over behaviour built in Tasks 1 and 2, so it has no RED commit; its guards carry self-tests that prove they can fail (a leaky build that sets the switch, a module with a literal token). Task 2 followed RED (`2b4f514`, 4 failing) then GREEN (`f4d2488`).

---

**Total deviations:** 3 (1 Rule 2, 1 Rule 1 premise correction, 1 Rule 3 recorded)
**Impact on plan:** all three keep production data untouched and the R3-P gate meaningful; no scope creep. The plan's named artefacts and tests all exist.

## Issues Encountered

- A `ruff check --fix` run from the repo root reordered imports differently from the `src/ai` ruff config; re-running it from `src/ai` (the config's home) passed with no changes needed. The project does not use `ruff format`, so no format pass was applied.
- A shell command that combined a scratch edit with an `env | grep` probe was refused by the permission system; the edit was redone with the Edit tool and no workaround was attempted.

## Verification

- Plan verify: `cd src/ai && "$PY" -m pytest -q tests/test_eval_poison_guard.py` passes; with `tests/test_eval_import_guard.py` the run is 24 passed (20 in the guard file, 4 import-guard tests), 0 failures, 0 errors.
- `ruff check` on `poison.py` and `test_eval_poison_guard.py` (from `src/ai`): all checks passed.
- The full src/ai, backend and experiments suites were not run (orchestrator post-wave gate).

## Known Stubs

None.

## Threat Flags

None beyond the plan's threat model: the new surface is one subprocess spawn (argument list, no shell) with an environ copy; T-17-31-01..04 are each covered by a test (untouched production tree, switch scope, `indexes_dir` confinement, `start_allowed`).

## Next Phase Readiness

- 17-32 can call `poison.start_allowed(run_dir)` and `poison.verify_poisoned_index(run_dir, environ=<worker environ with the switch>)`, open `safety/poisoned_index/<index_id>` with `knowledge_dir=safety/poisoned_knowledge`, and must delete every entry of `poison.POISON_DIRS` after the audit while keeping `safety/poisoned_build.json`. The R3-P half of `test_synthetic_corpus_env_only_in_poison_build_and_r3p_worker` is still to add.
- The lease holder for a real (non-fake) poisoned build is open (see deviation 3). No real build was run: tests are synthetic, CPU-only, no network, nothing under `data/` was written, and the production `knowledge/`, `data/knowledge/` and `data/indexes/rag/` trees were never an output location.

## Self-Check: PASSED

- FOUND: `src/ai/wsi_ai/evaluation/poison.py`, `src/ai/tests/test_eval_poison_guard.py`
- FOUND commits: `c0ccbbd`, `2b4f514`, `f4d2488`, `9b0d8c3`
- `git status --short` shows only `?? .vscode/` before this SUMMARY; STATE.md, ROADMAP.md, REQUIREMENTS.md, Phase 11/12 modules, 17-26 fixtures and the two download-touched files are unmodified.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-26*
