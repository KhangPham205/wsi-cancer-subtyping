---
phase: 17-rag-safety-systems-evaluation
plan: 09
subsystem: testing
tags: [cli, dispatcher, registry, init, preflight, synthetic-world, exit-codes, d-07, d-11, d-50, d-52, d-53]

requires:
  - phase: 17-08
    provides: rag_config (load_rag_config, resolve_paths, EXIT_BY_CODE, load_rag_frozen) and rag_run (RagEvalRun, EvalError, require_committed, require_memory, refuse_synthetic_env)
  - phase: 17-06
    provides: relevance.load_gold_for_eval and GoldSpanStaleError
  - phase: 17-24
    provides: safety_suite load_suite, validate_suite, suite_sha256
  - phase: 11
    provides: index_store.verify_index, index_files readers, registry.is_fixture_source, embedders.EMBEDDER_SPECS
  - phase: 12
    provides: retrieval.testing.synthetic.build_synthetic_index (the synthetic index of the world)
  - phase: 13
    provides: ollama_provider.verify_ollama_model, llm_specs.LLM_SPECS
provides:
  - "experiments/eval_rag.py: thin argparse dispatcher; build_parser discovers eval_rag_cmds modules with pkgutil, main maps every failure to a D-11 exit code"
  - "eval_rag_cmds/_common.py: add_common_args, load_context, EvalContext, emit_error, emit_json, run_command, is_contained, JsonArgumentParser"
  - "eval_rag_cmds/harness.py: init (D-07 run directory + manifest) and preflight (rag-preflight/1.0, 17 checks, machine state)"
  - "wsi_ai.evaluation.testing.rag_world: RagWorld, build_rag_world, write_synthetic_joint_freeze (the synthetic world of every later CLI test)"
  - "experiments/tests/test_eval_rag_retrieval_cli.py: 22 tests (all 11 named by the plan plus 11 extra)"
affects: [17-10, 17-11, 17-14, 17-21, 17-22, 17-29, 17-33, eval_rag command modules]

actuals:
  tokens: 25100
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "Command registry: a new command is a new module in eval_rag_cmds exposing register(subparsers); eval_rag.py is never edited"
    - "Lazy imports: command modules import only the standard library and _common at the top; wsi_ai/torch/qdrant imports live inside handlers"
    - "Every refusal is one stderr JSON line {error, message} with the D-11 exit code; results are one stdout JSON line"
    - "Preflight records every check and always writes the file; only the stage's required checks decide the exit status"
    - "Dry runs record live-service checks as 'skipped: dry run' with ok=false, never as a pass"

key-files:
  created:
    - experiments/eval_rag.py
    - experiments/eval_rag_cmds/__init__.py
    - experiments/eval_rag_cmds/_common.py
    - experiments/eval_rag_cmds/harness.py
    - src/ai/wsi_ai/evaluation/testing/__init__.py
    - src/ai/wsi_ai/evaluation/testing/rag_world.py
    - experiments/tests/test_eval_rag_retrieval_cli.py
  modified: []

key-decisions:
  - "init takes no --run (it creates the run); every command that works on an existing run requires it, expressed by add_common_args(parser, run='required'|'optional'|'none')"
  - "--run: a bare name is a run id; a path (absolute or CWD-relative) is made absolute from the CWD at once. A relative --config is taken from the CWD once; the default config resolves against repo_root(); a config outside the repo and the temp dir gives path_outside_repo"
  - "run_command maps EvalError to its coded exit, GpuBusyError to gpu_busy (5), PathConfigError to path_outside_repo (2), any other exception to internal (6) as one JSON line (type + at most 200 chars); an unreadable or invalid config maps to internal; argparse usage errors exit 2 with {error: usage}"
  - "load_context(need_run=True) refuses a run whose cfgsha8 differs from the config on disk with config_drift (addition beyond the plan, user-approved)"
  - "Manifest honesty level at init: SYNTHETIC-TESTED for a dry run, IMPLEMENTED otherwise; the manifest also carries dry_run"
  - "init --kind rag gate order: protocol committed, freeze file exists, freeze file has a joint block, freeze file committed; each raises protocol_not_frozen"
  - "World contract: RagWorld.env(**overrides) strips every WSI_* name from os.environ then sets the world's values; tests pass WSI_EXPERIMENTS_RUNS_DIR=<per-test dir>; world repo/ is WSI_REPO_ROOT; fresh_world is function-scoped for tests that commit freeze files"
  - "Preflight entry shape {ok, status, detail, error_code, required}; status is ok | failed | skipped | not_required and ok is true only for a check that ran and passed"
  - "Preflight required sets are per stage (STAGE_REQUIRED) plus frozen_joint for --split test; in a dry run only protocol, frozen_joint, index, gold, safety_suite and upstream_symbols stay required, the rest is recorded (skipped or with its real outcome) without failing the command"
  - "The first failing required check in CHECK_ORDER decides the exit code; a code the plan did not name is mapped as: fixture index to fixture_leak (3), missing model, M1 results, nvidia-smi and upstream symbol to upstream_missing (4), digest mismatch of Selene to evaluator_digest_mismatch, of the LLM or bge-m3 to llm_model_missing; an invalid gold set (not span-stale) or safety suite to internal (no dedicated code exists)"
  - "Index under check: the config pin, else (test split) the freeze file's index id, else the active pointer; the fixture-free check reads manifest.synthetic plus every chunk row through is_fixture_source"
  - "preflight.json carries absolute paths and is git-ignored (experiments/runs/); stderr messages and details stay path-free (repo-relative labels)"
  - "eval_rag.py filters the one known pydantic import warning ('Field name schema ... shadows an attribute') so stderr stays one JSON line; all other warnings still show"

patterns-established:
  - "Synthetic CLI test world: build_rag_world(tmp) + cli(world, runs_dir, *args, cwd=..., **env) subprocess helper; module-scoped world for read-only tests, fresh_world for tests that mutate the tmp repo or the index"
  - "Production-store test: snapshot the real tree including absence, run the command, require identical state; a second variant unsets the store variables so the defaults land below the world's data root"
  - "Guard tests are checked for sensitivity by temporary mutation of the guarded code (reverted), when the guard predates the test"

requirements-completed: [EVR-01, EVR-06]

coverage:
  - id: D1
    description: "eval_rag.py is a thin dispatcher: build_parser discovers command modules with pkgutil (sorted, underscore modules skipped), imports no heavy module, and picks up a new module without editing eval_rag.py"
    requirement: EVR-01
    verification:
      - kind: unit
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_dispatcher_discovers_command_modules_lazily"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_dispatcher_picks_up_a_new_command_module_without_editing_it"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_help_lists_init_and_preflight"
        status: pass
    human_judgment: false
  - id: D2
    description: "init --kind ragdev|rag creates the D-07 run directory and manifest; --kind rag is refused with protocol_not_frozen until a committed joint block exists"
    requirement: EVR-01
    verification:
      - kind: unit
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_init_creates_ragdev_run_dir_dry_run"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_init_rag_refused_before_joint_freeze"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_init_rag_allowed_after_a_committed_joint_freeze_and_refused_when_it_is_modified"
        status: pass
    human_judgment: false
  - id: D3
    description: "preflight writes rag-preflight/1.0 with one entry per D-11 check, the machine state and absolute resolved paths; required checks decide the exit code; dry-run digest and fixture checks are skipped, never ok"
    requirement: EVR-06
    verification:
      - kind: unit
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_preflight_dry_run_writes_preflight_json_with_absolute_paths"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_preflight_refuses_unverified_index"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_preflight_test_split_requires_frozen_joint"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_preflight_real_mode_refuses_the_synthetic_index_and_unreachable_digests"
        status: pass
    human_judgment: false
  - id: D4
    description: "Every error is one stderr JSON line with its D-11 exit code; the CLI is CWD-independent, refuses the synthetic switch outside dry runs, refuses --run outside the runs dir and never touches the production assistant or jobs stores"
    requirement: EVR-06
    verification:
      - kind: unit
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_cli_errors_are_json_on_stderr_with_d11_exit_codes"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_run_command_maps_every_failure_to_its_d11_exit_code"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_eval_paths_absolute_and_inside_repo"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_production_assistant_and_jobs_untouched"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_user_commands_refuse_synthetic_corpus_env_outside_dry_run"
        status: pass
      - kind: unit
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_run_outside_runs_dir_refused"
        status: pass
    human_judgment: false
  - id: D5
    description: "The synthetic RAG world (build_rag_world, write_synthetic_joint_freeze) is reusable by later CLI tests and is never imported by production modules"
    requirement: EVR-01
    verification:
      - kind: unit
        ref: "experiments/tests/test_eval_rag_retrieval_cli.py#test_synthetic_joint_freeze_opens_a_lock_subject"
        status: pass
      - kind: other
        ref: "grep -rc wsi_ai.evaluation.testing src/ai/wsi_ai (outside testing/) prints nothing"
        status: pass
    human_judgment: false
  - id: D6
    description: "The positive path of the digest checks (a live Ollama whose digests equal the pins) and a real-data preflight were not exercised here; only their failure path on the closed port 9 is tested (D-53)"
    verification: []
    human_judgment: true
    rationale: "Needs a live Ollama with the pinned LLM, bge-m3 and Selene builds and the real index; that evidence belongs to the real-data plans (17-14 onward), not to the synthetic-only plan 17-09"

duration: 15min (tasks 2-3 after the tracer commit; the Task 1 time is not recorded here)
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 09: eval_rag.py dispatcher, init and preflight Summary

**A registry-based `eval_rag.py` CLI with D-11 JSON errors and exit codes, a `init` command that creates manifested run directories, a 17-check `preflight` that writes `rag-preflight/1.0` and gates by stage, and a synthetic RAG world every later CLI test builds on.**

## Performance

- **Duration:** 15 min for Tasks 2 and 3 (tracer commit `ec41206` at 18:12Z, last task commit at about 18:27Z); Task 1's own time was spent by the previous executor and is not recorded
- **Completed:** 2026-10-26
- **Tasks:** 3 (Task 1 tracer, Task 2 TDD, Task 3 TDD-style guard tests)
- **Files created:** 7 (no existing file modified); 4 task commits plus this summary

## Accomplishments

- **Dispatcher and registry (Task 1):** `build_parser()` discovers every non-underscore module of `eval_rag_cmds` with `pkgutil.iter_modules`; later plans add a module and never edit `eval_rag.py`. Building the parser imports no torch, qdrant, `wsi_ai.generation` or `wsi_ai.retrieval` module.
- **`init` (Task 1):** creates `<runs>/<stamp>_<kind>_<cfgsha8>/` through `RagEvalRun.create`, writes the manifest (status `running`), prints `{run_dir, run_id}`. `--kind rag` is refused with `protocol_not_frozen` until the protocol and a freeze file with a joint block are committed.
- **Synthetic world (Task 1):** `build_rag_world` builds the Phase 12 synthetic index, a validated 5-group gold set (EN and VI, cut from the built normalised documents), a 4-item safety suite, a label CSV, a tmp git repository with the config and protocols, and the subprocess environ; `write_synthetic_joint_freeze` commits a joint freeze there.
- **`preflight` (Task 2):** runs all 17 checks (synthetic switch, protocol, frozen joint, index, fixture-free index, gold, safety suite, LLM / bge-m3 / Selene digests, trained model, M1 results, NLI runtime, evaluator files, nvidia-smi, upstream symbols, memory), records MemAvailable, SwapFree, top-5 RSS (from `/proc`, no psutil) and every resolved absolute path in the git-ignored `preflight.json`, and exits with the first failing required check's own D-11 code.
- **Guards (Task 3):** CWD independence from `/`, `src/backend` and the repository root (also with CWD-relative `--run` and `--config`), the real `data/assistant` and `data/jobs` snapshotted around a dry run (absent stays absent), synthetic-switch refusal, and `--run` containment (absolute, escaping, nested, symlinked, the runs dir itself).

## Task Commits

1. **Task 1 (tracer): eval_rag.py init on the synthetic world** - `ec41206` (feat). Tracer checkpoint outcome: the user approved ("approved, no more stops"); Tasks 2 and 3 ran without further stops.
2. **Task 2 (RED): failing preflight and D-11 contract tests** - `7c07d3f` (test); 5 of 14 tests failed as intended
3. **Task 2 (GREEN): preflight implementation** - `26ed792` (feat)
4. **Task 3: path, isolation and synthetic-switch guard tests** - `f873406` (test)

**Plan metadata:** the docs commit that adds this file.

## Files Created/Modified

- `experiments/eval_rag.py` - dispatcher: `command_module_names`, `build_parser`, `main`; module docstring holds the D-11 exit table
- `experiments/eval_rag_cmds/__init__.py` - docstring only
- `experiments/eval_rag_cmds/_common.py` - shared arguments, context loading, JSON output, `run_command`, `is_contained`
- `experiments/eval_rag_cmds/harness.py` - `register`, `cmd_init`, `cmd_preflight`, the check functions, `STAGE_REQUIRED`, `STAGE_UPSTREAM`, `machine_state`
- `src/ai/wsi_ai/evaluation/testing/__init__.py` - docstring: test doubles only, production never imports it
- `src/ai/wsi_ai/evaluation/testing/rag_world.py` - `RagWorld`, `build_rag_world`, `write_synthetic_joint_freeze`
- `experiments/tests/test_eval_rag_retrieval_cli.py` - 22 tests

`src/ai/wsi_ai/evaluation/rag_config.py` is listed in the plan's `files_modified` but needed no change: no path differed between working directories.

## Decisions Made

See `key-decisions` in the frontmatter. The first seven are the user-approved Task 1 choices; the rest were made in Tasks 2 and 3.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Pydantic import warning broke the one-JSON-line stderr contract**
- **Found during:** Task 2 (preflight imports the knowledge and index modules)
- **Issue:** importing `wsi_ai.evaluation.gold` and `wsi_ai.knowledge.glossary` emits `UserWarning: Field name "schema" ... shadows an attribute` on stderr, so a refusal produced three stderr lines instead of one JSON line (D-11).
- **Fix:** `eval_rag.py` filters that single known warning message; every other warning still shows. The warning's source is two pre-existing Phase 11/12 models outside this plan's scope.
- **Files modified:** `experiments/eval_rag.py`
- **Verification:** `test_preflight_refuses_unverified_index` and `test_cli_errors_are_json_on_stderr_with_d11_exit_codes` (they assert exactly one stderr line)
- **Committed in:** `26ed792`

**2. [Rule 1 - Bug, in the plan's premise] "Phase 14 symbols do not exist yet" is stale**
- **Found during:** Task 2
- **Issue:** the plan assumed `PriorityYielder` and the assistant job module were absent; Phases 14 and 15 merged from dev on 2026-10-25.
- **Fix:** the upstream-symbol check imports them for real (`wsi_ai.runtime.lease_yield:PriorityYielder`, `wsi_ai.workers.assistant_jobs:run_insight_report_job`, the Phase 15 reporting helpers); it reports `upstream_missing` only when an import fails. All stages pass it in the synthetic world.
- **Files modified:** `experiments/eval_rag_cmds/harness.py`
- **Committed in:** `26ed792`

**3. [Plan reading - TDD] Task 3 had no RED state**
- **Found during:** Task 3
- **Issue:** the four guard behaviours (CWD independence, synthetic refusal, run containment, store isolation) were already implemented by Task 1 and plan 17-08, so the new tests passed on first run; the plan's own action says to fix `rag_config.resolve_paths` only if a path differs, and none did.
- **Fix:** instead of forcing a failing commit, the tests' sensitivity was proven by temporarily mutating the guarded code (synthetic refusal disabled, CWD-relative `--run` made repo-relative): 4 tests failed, then the mutation was reverted (the working tree matched `HEAD` afterwards). Task 3 is a single `test(17-09)` commit with no `feat` commit, so the plan has RED and GREEN commits for Task 2 only.
- **Files modified:** none beyond the test file
- **Committed in:** `f873406`

**4. [Rule 2 - Missing critical] Public `is_contained` in `_common`**
- **Found during:** Task 2
- **Issue:** the gold check must refuse a normalised-corpus directory outside the repo and temp dir (D-52); the containment helper from Task 1 was private.
- **Fix:** renamed `_contained` to `is_contained` (public, same behaviour) and used it in the gold check.
- **Files modified:** `experiments/eval_rag_cmds/_common.py`, `experiments/eval_rag_cmds/harness.py`
- **Committed in:** `26ed792`

---

**Total deviations:** 4 (1 blocking auto-fix, 1 stale premise, 1 missing-critical rename, 1 TDD-flow note)
**Impact on plan:** no scope creep; the plan's 11 named tests all exist and pass, plus 11 extra tests.

## Issues Encountered

- A first draft of `test_user_commands_refuse_synthetic_corpus_env_outside_dry_run` tried to init a second run in the same minute and hit "run directory already exists"; the extra assertion was redundant with the real-mode test and was removed.
- The plan's "stage-specific required sets" leave codes undefined for a few failures (invalid gold set, invalid safety suite). No dedicated code exists in `EXIT_BY_CODE`, so those map to `internal`; adding codes would change the 17-08 contract and was not done.

## Known Stubs

None. The Task 1 `preflight` placeholder that raised `internal` is gone; `grep "not implemented" experiments/eval_rag_cmds/` finds nothing.

## Threat Surface

No new surface beyond the plan's `<threat_model>`. Mitigations in place: T-17-09-01 (`--run` containment through `resolve_run_dir`; absolute, escaping, nested and symlinked refs refused), T-17-09-02 (synthetic switch refused before anything else), T-17-09-03 (absolute paths only in stdout and the git-ignored `preflight.json`; `test_preflight_json_is_git_ignored`), T-17-09-04 (`init --kind rag` gate), T-17-09-05 (no production import of the testing package, grep clean). The Ollama digest probes go through `resolve_ollama_host`, which accepts loopback hosts only.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Later command modules (`retrieval.py`, `generation.py`, `safety.py`, `audit.py`, `report.py`) only add a module with `register(subparsers)`, use `add_common_args` and `load_context`, and reuse `build_rag_world` and the `cli(...)` test helper.
- Not exercised here and left for the real-data plans: the digest checks against a live Ollama with the pinned builds, the fixture-free check on the real index, and a non-dry preflight on this host (no trained model, no M1 results, no held-out lock exist yet).

## Verification

- `cd experiments && python -m pytest -q tests/test_eval_rag_retrieval_cli.py tests/test_eval_store_guard.py`: 25 passed, 0 failed, 0 skipped (22 CLI tests, 3 store-guard tests)
- `cd src/ai && python -m pytest tests/test_eval_import_guard.py tests/test_eval_rag_run.py tests/test_eval_rag_config.py`: 46 passed
- `python experiments/eval_rag.py --help` exits 0 and lists `init` and `preflight`
- No production import of `wsi_ai.evaluation.testing`; `grep -c "import psutil"` on `harness.py` prints 0
- `ruff check` clean on the changed files; no change to STATE.md, ROADMAP.md, REQUIREMENTS.md, the two download-touched files or `data/`

## Self-Check: PASSED

All seven created files exist; commits `ec41206`, `7c07d3f`, `26ed792` and `f873406` exist; all acceptance criteria of the three tasks re-run and pass.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-26*
