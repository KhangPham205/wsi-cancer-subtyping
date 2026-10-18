---
phase: 11-knowledge-base-corpus-kg
plan: 03
subsystem: knowledge
tags: [errors, exit-codes, settings, paths-r42, strict-yaml, atomic-write, pytest-marker, parity]
status: complete

requires:
  - "11-01 decision rows Q3 (q3-exit4) and Q4 (q4-unexpected)"
  - "11-02 wsi_ai.knowledge package marker and ids.INDEX_ID_PATTERN"
  - "Phase 5 wsi_ai.runtime.paths (05-04) and gpu_lease (05-09)"
provides:
  - "wsi_ai.runtime.paths.{knowledge_dir, knowledge_data_dir, rag_indexes_dir}(environ=None); _env_dir(..., environ=None)"
  - "wsi_ai.knowledge.errors: KnowledgeError + 12 D-06 subclasses, RegistryIssue, exit_code_for, error_payload, run_cli, EXIT_* constants, GPU_BUSY_EXIT_CODE = 4"
  - "wsi_ai.knowledge.settings.KnowledgeSettings.from_env (frozen; dirs(), summary(), allow_synthetic_corpus)"
  - "wsi_ai.knowledge._yaml.{StrictLoader, load_strict}; wsi_ai.knowledge._fsio.{atomic_write_bytes, ensure_within}"
  - "pyproject: pydantic core dep, rag-build extra, package-data, ollama marker (deselected by default)"
  - "conftest: tmp knowledge store/index dirs and the session guard _real_knowledge_state_unchanged"
  - "backend parity row knowledge_settings (6 EXPECTED rows)"
affects: [11-04, 11-05, 11-06, 11-08, 11-10, 11-21, 12-graphrag-retrieval, 14-assistant-service-integration]

actuals:
  tokens: 13627     # chars/4 over the added lines of the realized diff (54506 chars)
  tasks: 3
  commits: 4
plan_head_before: d96e4e770f6e410b10a40eca6e32017f71c8f5c5
plan_head_after: 5871343d5b9db3bb4cfa5c2d5aa84f3b8da7808e

tech-stack:
  added: ["pydantic>=2.6,<3 (declared; 2.14.0 already in the venv)", "rag-build extra declared, not installed"]
  patterns:
    - "Per-class DEFAULT_EXIT + EXIT_BY_REASON drive exit_code_for; prefixed IndexBuildError reasons validated by regex"
    - "run_cli prints one sorted JSON object on stdout; internal errors name only the exception type"
    - "Strict YAML: SafeLoader minus timestamp/YAML-1.1 bool resolvers, unique-key mapping constructor, errors chained from None"

key-files:
  created:
    - src/ai/wsi_ai/knowledge/errors.py
    - src/ai/wsi_ai/knowledge/settings.py
    - src/ai/wsi_ai/knowledge/_yaml.py
    - src/ai/wsi_ai/knowledge/_fsio.py
    - src/ai/tests/test_knowledge_settings_paths.py
    - src/ai/tests/test_knowledge_errors.py
    - src/ai/tests/test_knowledge_yaml.py
    - src/ai/tests/test_knowledge_fsio.py
  modified:
    - src/ai/wsi_ai/runtime/paths.py
    - src/ai/tests/test_runtime_paths.py
    - src/ai/pyproject.toml
    - src/ai/tests/conftest.py
    - src/backend/tests/test_paths_parity.py
    - AGENTS.md

key-decisions:
  - "gpu_busy (GpuBusyError) in the knowledge CLIs prints code gpu_busy with its reason and exits 4 (11-01 Q3 = q3-exit4); AGENTS.md now says each CLI family has its own exit table"
  - "FetchError.REASONS includes unexpected_content (11-01 Q4 = q4-unexpected), exit 4"
  - "IndexUnavailableError index_missing/registry_missing exit 4 (runtime unavailable); index_corrupt exit 3; IndexIncompatibleError embedder_* exit 4, synthetic_refused 2, the rest 3"
  - "KnowledgeSettings passes DEFAULT_OLLAMA_HOST explicitly, because resolve_ollama_host(None) would read os.environ and break the environ-mapping contract"
  - "_fsio.ensure_within refuses relative targets and any '..' below the root (stricter than cohort_io, which resolves relative paths against the CWD)"
  - "The three knowledge variables were added to _DIR_ENV_VARS, so relative_to_repo labels knowledge paths as $WSI_KNOWLEDGE_DATA_DIR/... (RESEARCH Pattern 2, additive)"

patterns-established:
  - "Every knowledge CLI wraps its body in errors.run_cli(command, body, paths=...)"
  - "Every curated YAML file is read through _yaml.load_strict(data, origin=<file>)"

requirements-completed: [KB-01, KB-02, KB-05]

duration: 13 min
completed: 2026-10-18

coverage:
  - id: D1
    description: "Phase 5 paths module extended with three absolute-only knowledge helpers and an optional environ mapping; probe prints them"
    requirement: KB-05
    verification:
      - kind: unit
        ref: "src/ai/tests/test_runtime_paths.py (37 passed, incl. the 3 new ENV_HELPERS rows) and test_knowledge_settings_paths.py::test_paths_helpers_extend_phase5_module"
        status: pass
      - kind: command
        ref: "grep -c '^def ' src/ai/wsi_ai/runtime/paths.py -> 29; PYTHONPATH=src/ai python -m wsi_ai.runtime.paths --json | grep -c rag_indexes_dir -> 1"
        status: pass
    human_judgment: false
  - id: D2
    description: "KnowledgeSettings.from_env: relative values refused naming the variable, ~ expanded, CWD-independent defaults, unknown WSI_KB_* / non-loopback host / bad idx_ refused, NCBI values hidden"
    requirement: KB-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_settings_paths.py"
        status: pass
    human_judgment: false
  - id: D3
    description: "D-06 hierarchy, reason vocabularies, exit table (gpu_busy 4, unexpected_content), run_cli one-JSON stdout contract and the R-46 defined-once AST test"
    requirement: KB-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_errors.py (incl. -k defined_once: 1 passed)"
        status: pass
    human_judgment: false
  - id: D4
    description: "Strict curated-YAML loader (duplicate keys, no bool/date coercion, value-free errors)"
    requirement: KB-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_yaml.py"
        status: pass
    human_judgment: false
  - id: D5
    description: "atomic_write_bytes and ensure_within (dotdot, symlink, dangling-link and escape refused with path-free ConfigError unsafe_path)"
    requirement: KB-05
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_fsio.py"
        status: pass
    human_judgment: false
  - id: D6
    description: "pyproject deps/extra/marker, conftest isolation + R-40 session guard, knowledge_settings parity row"
    requirement: KB-05
    verification:
      - kind: command
        ref: "cd src/ai && pytest (1367 passed, 14 skipped); cd src/backend && pytest tests/test_paths_parity.py (30 passed); pytest --markers | grep -c '^@pytest.mark.ollama' -> 1"
        status: pass
    human_judgment: false
  - id: D7
    description: "AGENTS.md exit-table sentence matches the shipped code"
    requirement: KB-02
    verification:
      - kind: command
        ref: "grep -c 'error_code: \"gpu_busy\"' AGENTS.md -> 1; grep -c '(exit 5), never a silent CPU fallback' AGENTS.md -> 0"
        status: pass
    human_judgment: false
---

# Phase 11 Plan 03: Errors, settings, paths extension and test foundation Summary

**The D-06 knowledge error/exit contract with a one-JSON-object `run_cli`, a strict `KnowledgeSettings.from_env` on top of three new absolute-only helpers in Phase 5's `wsi_ai.runtime.paths`, a duplicate-key-rejecting YAML loader, atomic/confined file helpers, the `ollama` marker, an R-40 real-data guard and the `knowledge_settings` parity row.**

## Performance

- **Duration:** 13 min
- **Started:** 2026-10-18T11:44:58Z
- **Completed:** 2026-10-18T11:57:40Z
- **Tasks:** 3 (Task 1 tracer, Task 2 TDD, Task 3 auto)
- **Files modified:** 14 (8 created, 6 modified)

## Task 0 interface audit (R-42)

| Interface | Status |
|---|---|
| `wsi_ai/runtime/paths.py` | reuse (05-04) |
| `wsi_ai/runtime/filelock.py` | reuse (05-04) |
| `wsi_ai/runtime/gpu_lease.py` | reuse (05-09) |
| `wsi_ai/runtime/gpu_session.py` | reuse (05-10) |
| `wsi_ai/privacy.py` | reuse (06-01) |
| `wsi_ai/text/normalize.py` | created in 11-02 |
| core `httpx` dependency | present |
| `pydantic` dependency | add in Task 3 (done) |
| `ollama` pytest marker | add in Task 3 (done) |
| Phase 4 `/data/*` ignore block | present (test_repo_hygiene.py) |

No `runtime/*` row reads "create here"; no new runtime module was created.

## Accomplishments

- `paths.py`: `_env_dir` gains `environ` (the only signature change); `knowledge_dir`, `knowledge_data_dir`, `rag_indexes_dir` appended, added to `_DIR_ENV_VARS` and the `--json` probe (26 → 29 functions).
- `errors.py`: `KnowledgeError` and the 12 D-06 subclasses with `error_code`, frozen `REASONS`, `.detail`; `RegistryIssue`; `exit_code_for` per (class, reason); `run_cli` printing one sorted JSON object on stdout. D-06 completions are listed in the module docstring.
- `settings.py`: frozen `KnowledgeSettings` with NCBI fields `repr=False`, read-only `environ` holding only `WSI_ALLOW_SYNTHETIC_CORPUS`.
- `_yaml.load_strict` and `_fsio.{atomic_write_bytes, ensure_within}`.
- pyproject, conftest isolation + `_real_knowledge_state_unchanged`, backend parity row; AGENTS.md exit-table amendment (user decision 2026-10-17).

## Task Commits

1. **Task 1: Settings tracer** - `766de20` (feat). Tracer gate: end-of-phase mode with automated-only verify; re-run passed → expanded.
2. **Task 2: D-06 hierarchy, YAML loader, fsio** - `4065b9d` (test, RED), `bd3e5b6` (feat, GREEN)
3. **Task 3: pyproject, guard, parity row** - `5871343` (chore)

## TDD Gate Compliance

- RED `4065b9d`: the three new test modules failed at collection (`ImportError: cannot import name '_fsio'`, missing classes).
- GREEN `bd3e5b6`: 102 tests across the four knowledge test modules pass. No refactor commit was needed.

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/errors.py` - D-06 classes, exit table, `run_cli`
- `src/ai/wsi_ai/knowledge/settings.py` - `KnowledgeSettings`
- `src/ai/wsi_ai/knowledge/_yaml.py` - `StrictLoader`, `load_strict`
- `src/ai/wsi_ai/knowledge/_fsio.py` - `atomic_write_bytes`, `ensure_within`
- `src/ai/wsi_ai/runtime/paths.py` - three helpers and the `environ` keyword
- `src/ai/tests/test_runtime_paths.py` - three `ENV_HELPERS` rows
- `src/ai/tests/test_knowledge_{settings_paths,errors,yaml,fsio}.py` - new tests
- `src/ai/pyproject.toml`, `src/ai/tests/conftest.py`, `src/backend/tests/test_paths_parity.py`, `AGENTS.md`

## Decisions Made

See `key-decisions` in the frontmatter. In short: the 11-01 Q3/Q4 rows are constants in `errors.py` (`GPU_BUSY_DECISION`, `BOT_PAGE_DECISION`), and the tests read those rows back from 11-01-SUMMARY.md when the file is present.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Ollama default would leak from os.environ into a mapping-built settings object**
- **Found during:** Task 1
- **Issue:** The plan specified `resolve_ollama_host(environ.get("WSI_OLLAMA_HOST"))`. When the key is absent, that passes `None`, and `resolve_ollama_host` then reads `os.environ`, so `from_env({})` would depend on the process environment.
- **Fix:** Pass `environ.get(...) or DEFAULT_OLLAMA_HOST`; `test_ollama_host_default_ignores_process_env` covers it.
- **Files modified:** src/ai/wsi_ai/knowledge/settings.py
- **Commit:** 766de20

**2. [Rule 2 - Security] ensure_within is stricter than cohort_io**
- **Found during:** Task 2
- **Issue:** cohort_io resolves a relative candidate against the CWD and applies `..` physically. The plan's interface note says the helper "refuses '..'", and D-05 forbids CWD-relative paths.
- **Fix:** A relative target, or any `..` component below the root, is refused with `ConfigError("unsafe_path")`. The symlink, dangling-link and escape checks are unchanged.
- **Files modified:** src/ai/wsi_ai/knowledge/_fsio.py
- **Commit:** bd3e5b6

**Total deviations:** 2 auto-fixed (1 bug, 1 security hardening). **Impact:** none on the interfaces; both make the helpers stricter.

Additive helpers beyond the plan text: `KnowledgeSettings.dirs()`, `.summary()` (NCBI shown only as `ncbi_configured`) and `.allow_synthetic_corpus`.

## Issues Encountered

None.

## Verification

- `cd src/ai && ../backend/.venv/bin/python -m pytest` → **1367 passed, 14 skipped** (pre-existing weight/data skips). The plan added 108 src/ai tests: 102 in the four new modules and 6 new `test_runtime_paths.py` cases.
- `cd src/backend && .venv/bin/python -m pytest tests/test_paths_parity.py` → **30 passed** (was 24; +6 knowledge_settings cells). `test_expected_table_is_total` and `test_single_gpu_lock_per_value_kind` pass.
- All per-task acceptance criteria were re-run and passed (counts are in the coverage block).

## User Setup Required

None. The `rag-build` extra is declared but not installed; installation is approved and happens at 11-08.

## Next Phase Readiness

- Every later Phase 11 module can raise D-06 classes, read `KnowledgeSettings`, load curated YAML strictly and write atomically.
- Live-Ollama tests must be marked `@pytest.mark.ollama` and run with `-m ollama` (RESEARCH Pitfall 12).
- Ready for 11-04.

## Self-Check: PASSED
