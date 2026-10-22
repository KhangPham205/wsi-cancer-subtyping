---
phase: 13-grounded-generation-safety-engine
plan: 01
subsystem: generation
tags: [skeleton, config, llm-specs, errors, import-guard, torch-free]

requires:
  - phase: 05-runtime-paths-gpu-lease
    provides: wsi_ai.runtime.paths (data_root/repo_root/knowledge_dir/PathConfigError) and gpu_lease.resolve_ollama_host
  - phase: 04-spikes
    provides: SPK-01 llm_runtime.json measured Ollama server version 0.32.4
provides:
  - Torch-free wsi_ai.generation foundation (GENERATION_PIPELINE_VERSION gen-1.0.0)
  - GenerationError taxonomy with locked D-07 codes plus error_code_for/exit_code_for and the D-60 exit table
  - Digest-pinned LLM_SPECS v1 K_M table with normalise_digest/digest_matches
  - Frozen GenerationSettings with from_env/from_mapping/to_mapping and KNOWN_ENV_KEYS
  - R-40 real-assistant-state session guard and generation import-guard/config tests (26 tests)
affects: [13-02 (imports errors/config/llm_specs), phase-14 (job-spec mapping, classify_error, audit_db), phase-17 (judge digest check)]

actuals:
  tokens: 12282
  tasks: 3
  commits: 3
  plan_head_before: ee0932052499acb4909d565204ff147c3bd479b0
  plan_head_after: 840cbc252f1a5fb64a1cff640ae0778807b483ba

tech-stack:
  added: []
  patterns: [frozen-dataclass settings with exact-inverse mapping, per-class DEFAULT_EXIT exit table, clean-subprocess import guard]

key-files:
  created:
    - src/ai/wsi_ai/generation/errors.py
    - src/ai/wsi_ai/generation/llm_specs.py
    - src/ai/wsi_ai/generation/config.py
    - src/ai/tests/test_generation_import_guard.py
    - src/ai/tests/test_generation_config.py
  modified:
    - src/ai/wsi_ai/generation/__init__.py
    - src/ai/wsi_ai/__init__.py
    - src/ai/pyproject.toml
    - src/ai/tests/conftest.py

key-decisions:
  - "Keep the code-reviewed min_ollama_version floor 0.5.0 against the SPK-01 measured server 0.32.4; never silently lower the check (reconciled for the ADR-46 note in 13-08)"
  - "Reuse gpu_lease.resolve_ollama_host for the loopback rule, so https loopback stays allowed and the host default never reads os.environ"
  - "Ship exit_code_for/error_payload companions mirroring knowledge/errors.py so CLI scripts match on error_code strings, never numbers"

patterns-established:
  - "Generation modules stay stdlib plus wsi_ai.runtime only; the import guard discovers modules dynamically so later plans inherit it"
  - "R-45 is structural: allow_fixture_evidence has no attribute, no env key, no mapping key, and no KNOWN_ENV_KEYS entry"

requirements-completed: [GEN-01, SAFE-06]

coverage:
  - id: D1
    description: "Torch-free skeleton, packaging, R-40 assistant guard, import-guard plus R-50 no-evidence-file-IO tests"
    requirement: "SAFE-06"
    verification:
      - kind: unit
        ref: "tests/test_generation_import_guard.py (3 tests)"
        status: pass
    human_judgment: false
  - id: D2
    description: "D-07 error taxonomy with locked codes, D-60 exit table, and the v1 K_M digest pin"
    requirement: "GEN-01"
    verification:
      - kind: unit
        ref: "tests/test_generation_config.py::test_error_code_for_mapping + ::test_exit_constants + ::test_digest_normalisation + ::test_spec_pin_fields"
        status: pass
      - kind: other
        ref: "python -c import plus digest-pin print (845dbda0 prefix)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Frozen GenerationSettings with env/mapping parity, exact-inverse round-trip, and three separate gates"
    requirement: "GEN-01"
    verification:
      - kind: unit
        ref: "tests/test_generation_config.py (20 settings tests incl. round-trip, CWD-independence, gate separation, R-45)"
        status: pass
      - kind: unit
        ref: "tests/test_generation_config.py::test_pytest_ollama_marker_and_addopts + ::test_dropped_ollama_gate_stays_dropped"
        status: pass
    human_judgment: false

duration: 3min
completed: 2026-10-19
status: complete
---

# Phase 13 Plan 01: Generation foundation Summary

**Torch-free wsi_ai.generation foundation: D-60 error taxonomy with exit table, digest-pinned qwen2.5:7b-instruct-q4_K_M spec, and frozen GenerationSettings with three separate test-double gates**

## Performance

- **Duration:** 3 min
- **Started:** 2026-10-19T15:46:00Z
- **Completed:** 2026-10-19T15:48:55Z
- **Tasks:** 3
- **Files modified:** 9 (5 created, 4 modified)

## Accomplishments

- Skeleton imports torch-free: `GENERATION_PIPELINE_VERSION = "gen-1.0.0"`, packaging covers prompts/texts/testing data files, R-40 session guard watches real `data/assistant` state
- Error taxonomy with all 16 D-07 classes locked to their codes, `error_code_for` (None for foreign), D-60 exits (0/2/3/4/5) with lease-busy on exit 3 and `inference_pipeline_stale` on exit 4
- LLM spec pin holds the exact v1 K_M fields; digest comparison strips `sha256:` and lowercases
- Settings build identically from env and job-spec mappings, round-trip exactly, reject unknown keys and non-loopback hosts, resolve paths via `data_root` (never CWD), and keep the three gates separate
- Plan verification: `pytest -q tests/test_generation_import_guard.py tests/test_generation_config.py` → 23 passed; Task 2 pin command prints the 845dbda0 digest

## Version floor reconciliation (for the ADR-46 note in 13-08)

- **Chosen floor:** `min_ollama_version = "0.5.0"` (the code-reviewed D-06 pin, kept as written)
- **Measured server:** `0.32.4` from `experiments/benchmarks/llm_runtime.json` `software.ollama_version` (SPK-01, Pitfall P-1)
- **Consequence:** a live `-m ollama` run against that server reports `unsupported_version` (`llm_unavailable`, exit 3) until ADR-46 revisits the floor. The check was never silently lowered.

## Task Commits

Each task was committed atomically:

1. **Task 1: Skeleton, packaging, R-40 guard, import-guard test** - `a56975f` (feat)
2. **Task 2: Error taxonomy plus LLM spec pin** - `458a875` (feat)
3. **Task 3: GenerationSettings with three gates** - `840cbc2` (feat)

**Plan metadata:** pending (docs: complete plan commit after STATE/ROADMAP update)

## Files Created/Modified

- `src/ai/wsi_ai/generation/__init__.py` - added `GENERATION_PIPELINE_VERSION = "gen-1.0.0"`, still no submodule imports
- `src/ai/wsi_ai/__init__.py` - docstring subpackage list gains the `generation` line
- `src/ai/pyproject.toml` - `wsi_ai.generation` package-data extended with prompts/testing globs; deps/marker/addopts untouched
- `src/ai/tests/conftest.py` - R-40 `_real_assistant_state_unchanged` session guard mirroring the knowledge guard
- `src/ai/wsi_ai/generation/errors.py` - 16-class taxonomy, `error_code_for`, `exit_code_for`, `error_payload`, D-60 constants
- `src/ai/wsi_ai/generation/llm_specs.py` - frozen `LLMSpec`, `LLM_SPECS` v1 pin, `normalise_digest`, `digest_matches`
- `src/ai/wsi_ai/generation/config.py` - frozen `GenerationSettings`, `KNOWN_ENV_KEYS`, `from_env`/`from_mapping`/`to_mapping`, `audit_db`
- `src/ai/tests/test_generation_import_guard.py` - clean-subprocess D-02 guard (discovers modules dynamically) plus R-50 AST test
- `src/ai/tests/test_generation_config.py` - 20 settings tests plus error/exit/digest/pin/marker coverage (Task 2's gates live here per plan)

## Decisions Made

- Kept the 0.5.0 Ollama floor against the measured 0.32.4 server; recorded here for ADR-46 instead of lowering the check
- Reused `gpu_lease.resolve_ollama_host` so the loopback rule (http/https, 127.0.0.1/localhost/::1) matches the Phase 11 precedent; fixed the host default to never read `os.environ` (the 11-01 trap: conftest sets `WSI_OLLAMA_HOST` to the :9 discard port)
- Added `exit_code_for`/`error_payload` companions mirroring `knowledge/errors.py`; added `__test__ = False` on the error base so the `Test*` subclass names are never collected as tests
- `fake_scenario` validates as a non-empty string only: the `FAKE_SCENARIOS` key check lands with 13-02's `fake_provider`

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] `default_factory` must be a callable**
- **Found during:** Task 3 (config.py authoring, pre-test review)
- **Issue:** `knowledge_dir` used `field(default_factory=paths.repo_root() / "knowledge")`, which evaluates at import and raises `TypeError` on instantiation
- **Fix:** Changed to `field(default_factory=lambda: paths.repo_root() / "knowledge")`
- **Files modified:** src/ai/wsi_ai/generation/config.py
- **Verification:** `test_defaults` passes
- **Committed in:** 840cbc2 (Task 3 commit)

**2. [Rule 1 - Bug] Host default read `os.environ`, breaking mapping/env isolation**
- **Found during:** Task 3 (`test_defaults` failed: host came back `http://127.0.0.1:9` from conftest's discard-port isolation)
- **Issue:** `_resolve_host(None)` delegated to `resolve_ollama_host(None)`, which reads `os.environ["WSI_OLLAMA_HOST"]`; both `from_env({})` and `from_mapping({})` leaked process env
- **Fix:** `_resolve_host` falls back to `DEFAULT_OLLAMA_HOST` on None (never `os.environ`); added `__test__ = False` on `GenerationError` to silence the `TestDoubleRefusedError` collection warning found in the same run
- **Files modified:** src/ai/wsi_ai/generation/config.py, src/ai/wsi_ai/generation/errors.py
- **Verification:** full 23-test file passes with no warnings
- **Committed in:** 840cbc2 (Task 3 commit)

---

**Total deviations:** 2 auto-fixed (2 bugs)
**Impact on plan:** Both fixes are correctness requirements (instantiation crash; env isolation leak). No scope creep.

## Issues Encountered

- The conftest discard-port isolation (`WSI_OLLAMA_HOST=http://127.0.0.1:9`) caught the host-default env leak in `test_defaults` before any commit — resolved as deviation 2 above. No open issues.

## Known Stubs

None - no stub patterns in created/modified files (scanned for TODO/FIXME/placeholder/empty-value patterns; the single match is a pre-existing docstring word in the untouched `safety_texts.py`).

## Threat Flags

None - no new security surface beyond the plan's own register: env/mapping parsing is T-13-01 (mitigated by unknown-key rejection, loopback-only host, absolute-only paths, all covered by the Task 3 tests); the pin table is T-13-02 (code-reviewed constants, no env override); no install occurred (T-13-SC).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 13-02: `errors`, `config`, `llm_specs` are importable torch-free; `GenerationSettings.to_mapping` feeds Phase 14 job specs; `audit_db` path is fixed at `<assistant_dir>/audit.sqlite3`
- Watch item: `fake_scenario` key validation against `FAKE_SCENARIOS` arrives with 13-02's `fake_provider`/`testing/fake_scenarios`
- Watch item: ADR-46 in 13-08 must resolve the 0.5.0 floor vs 0.32.4 measured server before live `-m ollama` runs can pass `verify_model`

---
*Phase: 13-grounded-generation-safety-engine*
*Completed: 2026-10-19*

## Self-Check: PASSED

- All 9 key files FOUND on disk; `GENERATION_PIPELINE_VERSION`, `error_code_for`, `KNOWN_ENV_KEYS`, `LLM_SPECS` all present
- All 3 task commits (`a56975f`, `458a875`, `840cbc2`) are ancestors of HEAD
- Plan verification re-run: 23 passed (`test_generation_import_guard.py` + `test_generation_config.py`)
