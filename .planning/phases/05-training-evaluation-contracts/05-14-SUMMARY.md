---
phase: 05-training-evaluation-contracts
plan: 14
subsystem: evaluation
tags: [pre-registration, eval-protocol, run-manifest, provenance, honesty-levels]

requires:
  - phase: 05-training-evaluation-contracts
    provides: "05-04 runtime/paths.py helpers (eval_protocol_path, assert_run_dir_allowed, assert_no_absolute_paths, relative_to_repo)"
provides:
  - "experiments/configs/eval_protocol.yaml D-37 pre-registration template"
  - "evaluation/protocol.py: fail-closed load_protocol, validate_protocol, protocol_file_sha256"
  - "evaluation/run_manifest.py: run-manifest/1.0 writer, update/load, run ids, honesty levels, snapshots"
affects: [05-training, phase-07-freeze, phase-09, phase-16, phase-17]

actuals:
  tokens: 14000
  tasks: 3
  commits: 5
plan_head_before: e7e6422ecc2cc6a311dc7ca62de741cca2f2c0ef
plan_head_after: 464e2c430adc816d782cc4388ff0724b1bc38068

tech-stack:
  added: []
  patterns:
    - "fail-closed protocol load (require_frozen=True default)"
    - "atomic manifest write via tmp file + os.replace"
    - "torch-free snapshots via importlib.metadata and nvidia-smi"

key-files:
  created:
    - experiments/configs/eval_protocol.yaml
    - src/ai/wsi_ai/evaluation/protocol.py
    - src/ai/wsi_ai/evaluation/run_manifest.py
    - src/ai/tests/test_eval_protocol_template.py
    - src/ai/tests/test_run_manifest.py
  modified: []

key-decisions:
  - "Template sha256 at commit time: e7cdc885aa46a532007970b06478fefb8e147f51589b81ff0bda94ce628ed9eb"
  - "test_access_count is read from test_access['test_access_count'] when a test_access mapping is given, else 0"

requirements-completed: [EVL-02, EVL-03]

coverage:
  - id: D1
    description: "Committed D-37 template validates as a template and the default load refuses it"
    requirement: EVL-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_protocol_template.py#test_default_load_refuses_template_and_reports_missing_keys"
        status: pass
    human_judgment: false
  - id: D2
    description: "Deterministic D-36 validation, frozen protocol accepted, file-bytes sha256"
    requirement: EVL-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_protocol_template.py"
        status: pass
    human_judgment: false
  - id: D3
    description: "run_manifest.json carries all D-38 core keys, protocol hash, honesty level, no absolute paths, torch-free snapshots"
    requirement: EVL-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_run_manifest.py"
        status: pass
    human_judgment: false

duration: 25min
completed: 2026-10-10
status: complete
---

# Phase 5 Plan 14: Pre-registration template and run manifest Summary

**Fail-closed eval-protocol/1.0 template and validator plus an atomic, path-free, torch-free run-manifest/1.0 writer that hashes the protocol file bytes into every run.**

## Performance

- **Tasks:** 3 (1 tracer, 2 TDD)
- **Files created:** 5
- **Tests added:** 17 (6 protocol, 11 manifest); src/ai suite 414 passed / 14 skipped (baseline 397 / 14)

## Accomplishments
- D-37 template committed verbatim (sha256 e7cdc885...ebed9eb); Phase 7 only fills values and freezes.
- `validate_protocol` enforces every D-36 rule, returns sorted problems; `load_protocol()` default refuses the template.
- `write_run_manifest` records git, command (absolute argv paths reduced), config, eval_protocol sha, data/split/models/encoders, hardware/software snapshots, honesty level and test-access count; guards on run dir, absolute paths, extra-key collisions and missing protocol file.

## Task Commits
1. **Task 1 (tracer): template to manifest end to end** - `75a8ab6` (feat)
2. **Task 2: protocol validation** - RED `8416577` (test), GREEN `31fba0c` (feat)
3. **Task 3: complete run manifest** - RED `985be45` (test), GREEN `464e2c4` (feat)

## TDD Gate Compliance
RED commits precede GREEN for tasks 2 and 3. Task 2 RED: three target tests failed on assertions (missing frozen/value checks). Task 3 RED: stubs raising NotImplementedError were committed with the tests so failures were on the planned behavior rather than import errors. No REFACTOR commits.

## Deviations from Plan
None - plan executed exactly as written. (The tracer verify was re-run end-to-end and passed before expansion.)

## Issues Encountered
None. The worktree sandbox rejects compound shell commands, so commits and test runs were issued as separate commands.

## Known Stubs
None.

## Threat Flags
None.

## Next Phase Readiness
Training and evaluation runs from 05-03 onward can call `write_run_manifest`; Phase 7 can freeze the template and use `load_protocol()`.

## Self-Check: PASSED
All five files exist; commits 75a8ab6, 8416577, 31fba0c, 985be45, 464e2c4 are in history; plan-level pytest and the no-torch import check pass.
