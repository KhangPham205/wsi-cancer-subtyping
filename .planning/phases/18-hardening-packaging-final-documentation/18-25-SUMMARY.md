---
phase: 18-hardening-packaging-final-documentation
plan: 25
subsystem: docs
tags: [docs, dev-guide, doc-02, d-25, d-26, d-27, d-29, d-34, user-decision-1, user-decision-2]

requires:
  - phase: 18-14
    provides: scripts/bootstrap.sh and scripts/run_demo.sh (flags, steps and the loopback-only launcher documented in sections 2, 9 and 14)
  - phase: 18-09
    provides: src/backend/scripts/doctor.py (scopes, check ids and exit codes documented in section 3)
  - phase: 18-20
    provides: requirements/constraints-linux-py312.txt (105 pins, documented in section 2)
  - phase: 18-21
    provides: release check and freeze (python -m wsi_ai.release, documented in section 12)
  - phase: 18-24
    provides: test_docs_consistency.py helpers (numbered_section, table_with_header, strip_code, load_script)
provides:
  - "docs/DEV_GUIDE.md as the 15 numbered sections of D-29, with a manual clean setup (bootstrap.sh, doctor, run_demo.sh) as section 14"
  - "five docs-consistency tests keeping section 14, the settings table, the WSI key names, the error-code table and the lint command in sync with the code"
  - "experiments/README.md pointer to DEV_GUIDE section 14"
affects: [18-26, 18-28, 18-30, 18-01, DOC-02]

actuals:
  tokens: 20800
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Doc tables are checked against code: Settings.model_fields (name and default), WsiError subclasses plus KNOWN_ERROR_CODES, RUFF_GATE_ARGV"
    - "A documented-keys allowlist carries a reason per key and fails when a listed key is no longer read by any source file"

key-files:
  created: []
  modified:
    - docs/DEV_GUIDE.md
    - experiments/README.md
    - src/backend/tests/test_docs_consistency.py

key-decisions:
  - "Section 14 is a manual path built only from shipped scripts; it states that the scripted reproduction (reproduce_v1, R01-R12, repro_v1.json) does not exist in v1 and that a clean-venv install from the constraints file is unproven on this host"
  - "The experiments and other suites are documented with an absolute interpreter path (\"$PY\"), with the reason, and with a disk-backed TMPDIR note"
  - "The Phase 17 evaluation-environment exception lives in section 11 (Testing); Phase 4 spikes, Phase 8 and 17 benchmarks live in section 12; earlier Phase 10 to 15 developer notes live in section 9"
  - "The lint command is non-gating; the guide cites no suite counts and points to AGENTS.md and docs/test-counts.json instead"

requirements-completed: [DOC-02]

coverage:
  - id: D1
    description: "DEV_GUIDE has the 15 numbered sections in D-29 order, with the earlier Phase 4-17 content kept under the new headings and no host path"
    requirement: DOC-02
    verification:
      - kind: other
        ref: "Task 2 verify chain: headings 1-9 and 11-13 present, both per-file-ignores flags, non-gating, venv-eval, zero /home/ or /media/ lines (VERIFY-OK)"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_datasets_docs.py (9 passed)"
        status: pass
    human_judgment: true
    rationale: "The prose of sections 1-9 and 11-13 (commands, caveats, the Python 3.12 advice) is checked against the scripts by the executor, but no test asserts it; a reader should confirm it reads correctly"
  - id: D2
    description: "Section 14 manual clean setup names scripts/bootstrap.sh, doctor.py --scope runtime and scripts/run_demo.sh in order, the three files exist and every flag written for a script is that script's"
    requirement: DOC-02
    verification:
      - kind: unit
        ref: "src/backend/tests/test_docs_consistency.py#test_dev_guide_clean_setup_uses_shipped_scripts"
        status: pass
    human_judgment: false
  - id: D3
    description: "Section 10 has one row per Settings field with the field's real default, and every WSI_* name in the guide is defined (Settings, runtime.paths or the allowlist with a reason)"
    requirement: DOC-02
    verification:
      - kind: unit
        ref: "src/backend/tests/test_docs_consistency.py#test_every_setting_is_documented"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_docs_consistency.py#test_documented_wsi_keys_exist"
        status: pass
    human_judgment: false
  - id: D4
    description: "Section 15 has one row with cause and fix for every WsiError code and every KNOWN_ERROR_CODES code (82 codes)"
    requirement: DOC-02
    verification:
      - kind: unit
        ref: "src/backend/tests/test_docs_consistency.py#test_every_api_error_code_is_documented"
        status: pass
    human_judgment: false
  - id: D5
    description: "The section 11 lint command equals collect_test_counts.RUFF_GATE_ARGV token for token (one --per-file-ignores flag per rule code) and is called non-gating"
    requirement: DOC-02
    verification:
      - kind: unit
        ref: "src/backend/tests/test_docs_consistency.py#test_dev_guide_lint_command_matches_ruff_gate_argv"
        status: pass
    human_judgment: false
  - id: D6
    description: "experiments/README.md carries a v1 clean setup pointer to DEV_GUIDE section 14 and the 17-04 eval_rag runbook is untouched"
    requirement: DOC-02
    verification:
      - kind: other
        ref: "grep -c DEV_GUIDE.md experiments/README.md returns 12; git diff shows 5 added lines and none removed"
        status: pass
    human_judgment: false

duration: 42min
completed: 2026-10-29
status: complete
---

# Phase 18 Plan 25: DEV_GUIDE rewrite and docs-consistency tests Summary

**docs/DEV_GUIDE.md is now the 15 numbered sections of D-29 (bootstrap flags and constraints, doctor scopes, Ollama D-26, a manual bootstrap -> doctor -> run_demo clean setup, a Settings table checked field by field, and 82 error codes with cause and fix), guarded by five docs-consistency tests.**

## Performance

- **Duration:** about 42 min (including two full backend runs of about 6 min each)
- **Started:** 2026-10-29T02:55Z (approximate; the start time was not captured by the harness)
- **Completed:** 2026-10-29T03:37Z
- **Tasks:** 3 (Task 1 is the tracer; the interactive stop was waived by the user)
- **Files modified:** 3

## Accomplishments

- **Section list of `docs/DEV_GUIDE.md`** (verified by `grep -n '^## '`): 1 Prerequisites, 2 Bootstrap, 3 Doctor, 4 Weights, 5 Ollama, 6 Knowledge and index, 7 Cohort, 8 Features, training and registration, 9 Running, 10 Configuration, 11 Testing, 12 Benchmarks and profiling, 13 Maintenance, 14 Clean setup (manual), 15 Troubleshooting.
- **Python 3.12 rule** (section 1): the project needs 3.12; provide a real interpreter first (`uv python install 3.12` or the distro package) and pass it with `bash scripts/bootstrap.sh --python <that interpreter>`. The `python.venv_config` warning is explained without any host path.
- **Bootstrap** (section 2): every flag of `scripts/bootstrap.sh` (`--python`, `--allow-python-minor`, `--venv`, `--recreate`, `--extras`, `--with-frontend`, `--dry-run`), the five steps, the constraints file (105 pins, frozen from the main venv; a real run refuses without it) and an honest statement that a clean-venv install from it is unproven (18-01 owns that evidence).
- **Doctor** (section 3): scopes and their check ids (verified against a live `--scope full` run, 31 ok and 1 warning on this host), levels, statuses, exit codes 0/1/2, the read-only rules and the test-double gate.
- **Ollama** (section 5): D-26 (user-only pulls, digests verified by the doctor, a differing digest is a hard failure under U-7 and never an `LLM_SPECS` edit, server-wide settings stay at defaults under U-10).
- **Running** (section 9): the dev run, the loopback-only `run_demo.sh` (doctor gate, 127.0.0.1:8000 and :4173, `npx --no-install`) and the `demo_smoke.py` select, prepare and run commands with the 18-27 record.
- **Testing** (section 11): suites run from their own directories with `"$PY"` (absolute interpreter path, with the `sys.executable` reason), a disk-backed `TMPDIR` note, the `ollama` marker and optional suites, the lint command (non-gating, one `--per-file-ignores` flag per rule code, ruff 0.16.8 reason) and the Phase 17 eval-env exception. No suite counts are cited; AGENTS.md and `docs/test-counts.json` are the sources.
- **Benchmarks and profiling** (section 12): `perf_triage.py`, `profile_api.py`, `benchmark_inference_e2e.py`, the release check and freeze (check 2 needs a reachable Ollama), with the deferred profiling runs named as not run and no output claimed.
- **Configuration and troubleshooting** (sections 10 and 15): 56 `Settings` rows with real defaults, a table of keys read outside `Settings`, and 82 error-code rows.

## Task Commits

1. **Task 1 (tracer): section 14, its test and the experiments/README pointer** - `def81bf` (docs)
2. **Task 2: sections 1-9 and 11-13** - `62dc5de` (docs)
3. **Task 3: sections 10 and 15 and four docs tests (plus the lint-command test)** - `2077082` (docs)

**Plan metadata:** the SUMMARY commit follows this file (the orchestrator owns STATE.md, ROADMAP.md and REQUIREMENTS.md).

Tracer gate: the tracer's `<verify>` (`pytest -k "clean_setup or route or package"`) was re-run after the later tasks and passes (the file now passes in full, 9 tests).

## Verification

- `pytest tests/test_docs_consistency.py -rs` (run from `src/backend`): **9 passed, none skipped** (4 from 18-24, `test_dev_guide_clean_setup_uses_shipped_scripts`, `test_every_setting_is_documented`, `test_documented_wsi_keys_exist`, `test_every_api_error_code_is_documented`, `test_dev_guide_lint_command_matches_ruff_gate_argv`). Each new test was seen to fail first against the earlier DEV_GUIDE, and a negative probe (unknown key, renamed code, wrong default, renamed script) fails the right test.
- Task 2 acceptance chain (headings 1-9 and 11-13, both `--per-file-ignores` flags, `non-gating`, `venv-eval`, zero `/home/` or `/media/` lines): exit 0.
- `src/ai/tests/test_datasets_docs.py`: 9 passed (it scans DEV_GUIDE for slide-file names and barcodes).
- Full backend suite, once and alone (`setsid nohup`, junit in the scratchpad): **888 passed, 13 skipped, 3 deselected, 0 failed, 0 errors** (junit `tests=901`), against the 882 / 13 baseline; the 6 added tests account for the difference.

## Files Created/Modified

- `docs/DEV_GUIDE.md` - rewritten into 15 numbered sections; Phase 4 to 17 content kept verbatim under the new headings; stale suite counts removed
- `experiments/README.md` - the v1 clean setup pointer (5 added lines); the 17-04 eval_rag runbook is unchanged
- `src/backend/tests/test_docs_consistency.py` - five new tests, `WSI_KEY_ALLOWLIST` with a reason per key, and `load_script` now registers its module

## Decisions Made

- Section 14 claims only what is scripted: the three shipped scripts, the user actions they rely on, and the explicit absence of the deferred reproduction and of measured durations or sizes.
- `docs/test-counts.json` is named as the future record of counts (plan 18-30 writes it); the guide never quotes a count.
- The Python 3.12 advice has no host path: `uv python install 3.12` or the distro package, then `--python`.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] `load_script` could not import a script that defines dataclasses**
- **Found during:** Task 3 (`test_dev_guide_lint_command_matches_ruff_gate_argv`)
- **Issue:** the 18-24 helper executed the module without registering it in `sys.modules`; `collect_test_counts.py` uses dataclasses with postponed annotations, which look their module up by name (`AttributeError: 'NoneType' object has no attribute '__dict__'`).
- **Fix:** register the module in `sys.modules` before `exec_module`.
- **Files modified:** `src/backend/tests/test_docs_consistency.py`
- **Verification:** all 9 docs tests pass; the existing 4 are unchanged.
- **Committed in:** `2077082`

**2. [Rule 2 - Missing critical] A fifth test and stricter checks than the plan names**
- **Found during:** Task 2 and Task 3
- **Issue:** the plan names four tests, but the lint command is a copy of `RUFF_GATE_ARGV` and the settings table has defaults that can rot, and an allowlist can hide a removed key.
- **Fix:** added `test_dev_guide_lint_command_matches_ruff_gate_argv`; `test_every_setting_is_documented` also checks each default against the field; `test_documented_wsi_keys_exist` fails when an allowlisted key is read by no source file; `test_dev_guide_clean_setup_uses_shipped_scripts` also checks the runtime doctor sits between bootstrap and the demo launcher and that every flag written for a script is that script's.
- **Files modified:** `src/backend/tests/test_docs_consistency.py`
- **Committed in:** `def81bf`, `2077082`

**3. [Plan drift] "Six docs tests collected" is now nine**
- **Found during:** Task 3 acceptance
- **Issue:** the acceptance line was written before 18-24 added tests to the same file; the file holds 4 earlier tests plus 5 new ones.
- **Fix:** none needed; the criterion's intent (all collected, none skipped, exit 0) is met: 9 passed, `-rs` shows no SKIPPED.

### Content placement (not a deviation of behaviour)

- The eval-env exception sits in section 11 (the plan allows section 1 or 11) and section 1 points to it. The `/usr/bin/python3.12` of the earlier text became a `"$PY312"` placeholder, because the reference host has no such interpreter.
- The prerequisites table states the verified Python as 3.12.3 (D-29) and also the 3.12.14 the constraints were frozen on, and poppler 24.02 and 26.01, because the host shows the newer values.

---

**Total deviations:** 3 (1 blocking fix, 1 added coverage, 1 stale acceptance count)
**Impact on plan:** no scope creep; all changes are inside the three planned files.

## AGENTS.md

Not touched. Line 243 still carries the relative interpreter form `cd experiments && ../src/backend/.venv/bin/python -m pytest tests`; no docs test of this plan cross-checks it, so it is left for plan 18-28 (DEV_GUIDE section 11 documents the absolute form and why).

## Issues Encountered

- **Two backend suites ran at once.** My first detached launch captured the `setsid` wrapper PID instead of pytest's, so the wait loop ended at once and a relaunch started a second pytest on the same tree. Both finished with 888 passed; a request to stop one was refused by the permission classifier, so I let both end and ran the suite once more alone, which is the recorded result. No test failed in any run.
- The plan's acceptance and verify lines use `cd "$REPO/src/backend" && .venv/bin/python`; all pytest runs used `TMPDIR=/home/khangpt4/.cache/gsd-pytest-tmp` and never `-o addopts=""`.

## Known Stubs

None. Sections of DEV_GUIDE that describe deferred work (the scripted reproduction, the profiling runs, the lint clean-up, the Phase 17 systems benchmarks) say so and describe no output as existing.

## Threat Flags

None. The edits add no endpoint, auth path or file access; the docs carry no absolute host path (grep gate returns 0) and no slide barcode or GDC UUID.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for the next Wave 8 plans. 18-28 should fix AGENTS.md line 243 (relative interpreter) and may add the absolute-path scan over DEV_GUIDE; 18-30 writes `docs/test-counts.json` and the non-gating `ruff_gate` record that section 11 refers to.
- `requirements-completed: [DOC-02]` copies the plan's frontmatter verbatim; whether DOC-02 flips to complete is the orchestrator's call under the shared-ID gate, since sibling plans (18-24, 18-26, 18-28) also carry DOC requirements.

---
*Phase: 18-hardening-packaging-final-documentation*
*Completed: 2026-10-29*

## Self-Check: PASSED

- Files exist: `docs/DEV_GUIDE.md`, `experiments/README.md`, `src/backend/tests/test_docs_consistency.py`.
- Commits exist: `def81bf`, `62dc5de`, `2077082`.
- All acceptance criteria re-run: the Task 1 pytest selection (3 passed), the Task 2 verify chain (exit 0), the full docs test file (9 passed, none skipped), `grep -c DEV_GUIDE.md experiments/README.md` (12).
