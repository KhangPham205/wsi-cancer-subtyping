---
phase: 18-hardening-packaging-final-documentation
plan: 09
subsystem: infra
tags: [doctor, health-check, d-22, r-25, r-32, r-42, ollama-read-only, packaging, pytest]

requires:
  - phase: 18-hardening-packaging-final-documentation
    provides: "18-03 wsi_ai.committed_json.git_state, active_test_doubles and TEST_DOUBLE_SWITCHES; 18-04 wsi_ai.release.load_release and compute_frozen_tree"
  - phase: 13-grounded-generation
    provides: "wsi_ai.generation.ollama_provider.verify_ollama_model and llm_specs.LLM_SPECS (digest-pinned model)"
  - phase: 11-knowledge-base
    provides: "wsi_ai.knowledge.index_files.read_active_index/read_index_manifest and registry.validate_registry"
  - phase: 08-encoders
    provides: "wsi_ai.features.encoder_specs.encoder_availability (weights plus licence status)"
provides:
  - "src/backend/scripts/doctor.py: Check/CHECKS registry, run_checks, DoctorReport and main; schema doctor/1; exit 0/1/2; --scope {install,runtime,full} [--json PATH] [--release PATH]"
  - "Every D-22 check id across the three scopes (11 install, 17 runtime, 4 full) with read-only probes"
  - "env.test_doubles_off required check on the single active_test_doubles definition (R-32): a demo can never show test doubles as real"
affects: [18-13, 18-14, 18-21, run_demo, bootstrap, reproduce_v1]

actuals:
  tokens: 21578
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Check registry with level downgrade: a failing non-required check is reported as warn; only required failures give exit 1"
    - "One injectable httpx transport for all Ollama GETs, with a path allow-list asserted in code and by MockTransport"
    - "Release-dependent checks return skip with the owner in the hint while release_v1.yaml is absent"

key-files:
  created:
    - src/backend/scripts/doctor.py
    - src/backend/tests/test_doctor.py
  modified: []

key-decisions:
  - "Levels: required = python.version, pkg.extras.ml/rag, sys.openslide, paths.consistent, weights.*, models.*, ollama.*, index.active, knowledge.registry, frontend.deps, env.test_doubles_off and the four full checks; recommended = venv_config, constraints, extras.report, pango, poppler, node, gpu, disk, frontend.build, env.unknown_wsi_keys"
  - "gpu.nvidia_smi is recommended (AGENTS lists the CUDA GPU as optional); GPU consumers still refuse without a GPU, so the warning names that"
  - "Ollama reuse: verify_ollama_model (Phase 13) for the llm digest through the shared transport, plus one own three-GET snapshot for server, tags and ps; OllamaProvider.status() is not built because it needs generation RunnerOptions and the app-free doctor has no use for them"
  - "backend Settings is built with _env_file=None so no .env file is ever opened; only src/backend/.env existence is reported (observed on env.unknown_wsi_keys)"
  - "A relative --release resolves against the repo root, never the CWD (R-25); --json PATH is the only CWD-relative argument"
  - "Stdout prints the doctor/1 JSON without --json and a short text summary with --json"
  - "index.active and ollama.embedder_digest run without a release (publication state and manifest chain); only the id comparison with the release is skipped"

patterns-established:
  - "Doctor output is CWD independent and path-free: scrub() plus assert_no_absolute_paths on the whole report, exception messages never copied (class name only)"
  - "Tests load the script by path and drive run_checks(only=...) so each test touches only the checks it names"

requirements-completed: [DOC-01]

coverage:
  - id: D1
    description: "doctor.py writes schema doctor/1 with the D-22 exit codes (0 no required failure, 1 required failure, 2 usage) and repo-relative paths only"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/backend/tests/test_doctor.py#test_doctor_json_schema_and_exit_codes"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_doctor.py#test_doctor_output_has_no_absolute_paths"
        status: pass
    human_judgment: false
  - id: D2
    description: "Install scope: python.version, python.venv_config (warn on the mixed venv), pkg.constraints, pkg.extras.{ml,rag,report}, sys.openslide/pango/poppler/node and paths.consistent (a relative WSI_* value fails instead of resolving against the CWD)"
    requirement: DOC-01
    verification:
      - kind: command
        ref: "src/backend/.venv/bin/python src/backend/scripts/doctor.py --scope install --json <scratch>/d.json (exit 0, schema_version doctor/1)"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_doctor.py#test_doctor_registers_every_d22_check_id"
        status: pass
    human_judgment: false
  - id: D3
    description: "Runtime and full scopes implement every remaining D-22 check id; Ollama is probed with GET /api/version, /api/tags and /api/ps only"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/backend/tests/test_doctor.py#test_doctor_never_calls_mutating_ollama_endpoints"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_doctor.py#test_doctor_flags_unknown_wsi_env_keys"
        status: pass
    human_judgment: false
  - id: D4
    description: "Any enabled test double fails env.test_doubles_off and exits 1 in runtime scope; the report lists switch names only"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/backend/tests/test_doctor.py#test_doctor_fails_when_test_doubles_enabled"
        status: pass
    human_judgment: false
  - id: D5
    description: "The doctor process stays torch-free"
    requirement: DOC-01
    verification:
      - kind: unit
        ref: "src/backend/tests/test_doctor.py#test_doctor_does_not_import_torch"
        status: pass
    human_judgment: false
  - id: D6
    description: "Release-dependent checks are exercised only against a synthetic release manifest; the real release_v1.yaml does not exist until 18-21, so their real-data behaviour (digest chain, frozen tree, cohort hashes) is verified by later plans"
    requirement: DOC-01
    verification: []
    human_judgment: true
    rationale: "release_v1.yaml, the active index and the cohort full-scope checks cannot run for real until 18-21 and the reproduction plans; the live runtime smoke only proved the skip and fail paths"

duration: 16min
completed: 2026-10-23
status: complete
---

# Phase 18 Plan 09: Doctor Summary

**Read-only `doctor.py` (schema doctor/1, exit 0/1/2) covering every D-22 check id across install, runtime and full scopes, with GET-only Ollama probes, a test-double gate that blocks the runtime verdict, and a torch-free, path-free report.**

## Performance

- **Duration:** 16 min
- **Started:** 2026-10-23T13:20:43Z (approximate, taken from the previous commit time)
- **Completed:** 2026-10-23T13:37:00Z
- **Tasks:** 2 (1 tracer, 1 auto)
- **Files modified:** 2 (both created)

## Accomplishments

- `src/backend/scripts/doctor.py`: `Check`/`CHECKS` registry, `run_checks(scope, ctx, only=)`, `DoctorReport`, `main(argv)`; scopes nest (install, runtime, full); a failing non-required check is a `warn`, a missing input is a `skip` with its owner in the hint, a raising check is a `fail` carrying only the exception class name.
- Install scope (11 ids): `python.version`, `python.venv_config` (warn, never fail, for the mixed venv of Pitfall 6), `pkg.constraints`, `pkg.extras.{ml,rag,report}` (child-process imports; `report` is skipped with owner Phase 15 because `src/ai/pyproject.toml` does not declare it), `sys.openslide`, `sys.pango`, `sys.poppler`, `sys.node`, `paths.consistent` (backend Settings resolved from `src/backend` against `wsi_ai.runtime.paths` including `gpu_lock_path()`; a relative `WSI_*` value fails through `PathConfigError`).
- Runtime scope (17 ids): `gpu.nvidia_smi` (fixed argv, 10 s, no CUDA context), `weights.<encoder_id>` x3 (Phase 8 availability, nothing downloaded), `models.deployed/baseline/synthetic_hidden`, `ollama.server` (>= the LLM_SPECS floor), `ollama.llm_digest` (installed == `LLM_SPECS[tag]` == `release.llm.digest` through `verify_ollama_model`), `ollama.embedder_digest` (installed == release == active index manifest), `index.active` (publication state only), `knowledge.registry` (offline `validate_registry`), `disk.free`, `frontend.deps`, `frontend.build` (presence and staleness, never a build), `env.unknown_wsi_keys` and `env.test_doubles_off`.
- Full scope (4 ids): `cohort.labels`, `cohort.slides` (verified-sidecar count, never a slide name), `git.data_ignored` (counts only), `release.frozen_tree` (recomputed through `compute_frozen_tree`).
- 16 test functions (21 cases) in `src/backend/tests/test_doctor.py`: the six CONTEXT tests plus tests of scope nesting, a raising check, a non-loopback Ollama host, the synthetic-models spelling gap, absent and invalid release manifests, unregistered models, the index publication state, GPU/git/disk probes, frontend checks and the registered id list.

## Task Commits

1. **Task 1: install scope end to end with the doctor/1 report and exit codes** (tracer) - `14f0b1f` (feat)
2. **Task 2: runtime and full scopes with read-only Ollama probes and env checks** - `94ef516` (feat)

**Plan metadata:** the SUMMARY commit that follows this file (docs).

Tracer gate (auto-mode branch, user approved "no more stops"): after `14f0b1f` the Task 1 verify was re-run (pytest green, `doctor.py --scope install` exit 0, `schema_version` "doctor/1"), then Task 2 started.

## Files Created/Modified

- `src/backend/scripts/doctor.py` - the doctor (registry, checks, report, CLI)
- `src/backend/tests/test_doctor.py` - the six D-22 tests plus supporting tests

## Decisions Made

See `key-decisions` in the frontmatter. In short: levels as listed there, GPU recommended, `OllamaProvider.status()` not built, `.env` never opened (Settings built with `_env_file=None`), relative `--release` resolves against the repo root.

## Deviations from Plan

None - plan executed exactly as written, with these notes on the plan's "confirm before relying" items:

- `verify_ollama_model` (line 90) takes an injectable `transport`, not a client; the "same client" of the plan is therefore the same transport (a `MockTransport` records every request of both the doctor's own snapshot and `verify_ollama_model`). No other mismatch with `read_active_index` (:203), `read_index_manifest` (:151), `load_release` (:532), `git_state` (:241), `active_test_doubles` (:252) or `TEST_DOUBLE_SWITCHES` (:75).
- `OllamaProvider.status()` was not used (see Decisions); the plan allowed either, under "Claude's discretion".
- No file outside the plan's two source files was touched.

**Total deviations:** 0.

## Issues Encountered

- A first test assertion compared the switch value `"1"` with the whole JSON text and matched unrelated digits; fixed in the test (quoted-value check on the check entry). Test-only.
- A first unpacking of the GPU/git/disk test assumed registry order git-before-disk; fixed by unpacking in registry order (runtime checks precede full ones). Test-only.

## Live smoke (read-only, run once at the end, after the mutating-endpoint test passed)

`doctor.py --scope runtime --json <scratch>/p18-09-runtime.json` on this machine, exit 1, ok 20, warn 1, fail 2, skip 5. Check ids and statuses only:

- ok: python.version, pkg.extras.ml, pkg.extras.rag, sys.openslide, sys.pango, sys.poppler, sys.node, paths.consistent, gpu.nvidia_smi, weights.resnet50_trunc_imagenet, weights.convnextv2_tiny_in22k_imagenet, weights.swin_tiny_in22k_imagenet, models.synthetic_hidden, ollama.server, knowledge.registry, disk.free, frontend.deps, frontend.build, env.unknown_wsi_keys, env.test_doubles_off
- warn: python.venv_config
- skip: pkg.constraints, pkg.extras.report, models.deployed, models.baseline, ollama.llm_digest
- fail: ollama.embedder_digest, index.active (no activated index on this host: `data/indexes/rag` is absent, as AGENTS.md already records)

The skips and the two failures are honest states of this machine, not doctor defects. No JSON from the smoke is committed.

## Issues for the orchestrator to present

1. The runtime doctor exits 1 on this host until a real index is built and activated (11-31 area) and `release_v1.yaml` exists (18-21). 18-14's `run_demo.sh` requires a passing runtime doctor, so it cannot start on this host before then; that is the intended gate, but it affects any live demo rehearsal.
2. Check levels are my choice within D-22 (see key-decisions). In particular `pkg.extras.rag` is required and `gpu.nvidia_smi` is recommended. 18-14 should confirm that matches what `bootstrap.sh --extras ...` installs.
3. For 18-14's planned `test_scripts_resolve_paths_independent_of_cwd`: the doctor report is CWD independent, but `generated_at`, `commit` and `dirty` differ between runs, so compare the `checks` array (and note `pkg.extras.*` spawns child interpreters with `-I`).
4. `pkg.constraints` is `skip` until `requirements/constraints-linux-py312.txt` exists (18-14/18-20); its hint names both plans.
5. `python.venv_config` warns on this machine (pyvenv.cfg says 3.14.6, the interpreter is 3.12.3), as Pitfall 6 predicted.

## Known Stubs

None. (`WINDOWS.md` was not written, per the shared-checkout rules.)

## Threat Flags

None. The new surface is loopback GET requests to Ollama, already covered by T-18-09-01; T-18-09-02 (never opened `.env`, grep acceptance returns 0 and a test spies on `builtins.open`), T-18-09-03 (`env.test_doubles_off` required) and T-18-09-04 (path-free report, asserted by test) are mitigated as planned.

## Next Phase Readiness

- Ready: 18-13 follows in Wave 3; 18-14 (bootstrap, run_demo) can call `doctor.py --scope install` and `--scope runtime`; 18-21 can create `release_v1.yaml` and the release-dependent checks activate automatically.
- Open: the release-dependent checks have only run against a synthetic manifest (coverage D6).

## Self-Check: PASSED

- Files found: `src/backend/scripts/doctor.py`, `src/backend/tests/test_doctor.py`
- Commits found: `14f0b1f`, `94ef516`
- Verification re-run before this file: `tests/test_doctor.py` 21 passed, `ruff --isolated --select F,B --ignore B008` clean, the `.env` grep returns 0, `experiments/configs/release_v1.yaml` still absent, `git stash list` empty.

---
*Phase: 18-hardening-packaging-final-documentation*
*Completed: 2026-10-23*
