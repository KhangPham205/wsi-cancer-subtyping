---
phase: 18-hardening-packaging-final-documentation
plan: 20
subsystem: packaging
tags: [constraints, rag-build, package-legitimacy, d-20, t-18-sc, xr-06, user-decision-7]

requires:
  - phase: 18-14
    provides: src/backend/scripts/freeze_constraints.py (the generator run for real here)
  - phase: 18-07
    provides: the green gates this plan builds on
provides:
  - requirements/constraints-linux-py312.txt (105 exact pins of the verified main venv, D-20 header, no hashes)
  - user-approved [rag-build] versions recorded (T-18-SC)
  - XR-06 builder-side acceptance (three Phase 11 tests) green with [rag-build] installed
  - src/ai suite green in the main venv (5502 passed, 15 skipped, 0 failed, 0 errors)
affects: [18-21 first freeze, 18-01 and 18-25 interpreter fragility, 18-14 bootstrap.sh constraints gate]

actuals:
  tokens: 700
  tasks: 3
  commits: 1

tech-stack:
  added: []
  patterns:
    - "constraints file frozen from the verified venv by freeze_constraints.py and never hand-edited"

key-files:
  created:
    - requirements/constraints-linux-py312.txt
  modified: []

key-decisions:
  - "Keep the already-installed [rag-build] versions (user choice 'Keep installed') instead of churning a green venv"
  - "Skip the scratch-venv pass 1: freeze the constraints directly from src/backend/.venv (no /usr/bin/python3.12 on this host)"

requirements-completed: [DOC-01, DOC-04]

coverage:
  - id: D1
    description: "requirements/constraints-linux-py312.txt exists with the D-20 header and 105 exact pins including beautifulsoup4, lxml and pypdf, and no editable, file://, pip, setuptools or wheel line"
    requirement: DOC-01
    verification:
      - kind: other
        ref: "Task 2 verify chain (grep pins, grep forbidden lines, diff of freeze_constraints.py --dry-run pin lines against the file: empty)"
        status: pass
    human_judgment: false
  - id: D2
    description: "The main venv equals the file (pip check clean, doctor pkg.constraints ok with 105 pinned and 0 drifted) and wsi-ai and wsi-backend report 1.0.0"
    requirement: DOC-01
    verification:
      - kind: other
        ref: "doctor.py --scope install --json (pkg.constraints ok); importlib.metadata version assertion"
        status: pass
    human_judgment: false
  - id: D3
    description: "XR-06 builder-side acceptance: public reader rejects .tmp-/verifying, staged and public share check functions, crash before publish never exposes a completed index"
    requirement: DOC-04
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_index_open.py::test_public_reader_rejects_tmp_and_verifying"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_index_open.py::test_staged_and_public_share_check_functions"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_index_build_runtime.py::test_crash_before_publish_never_exposes_completed_index (4 parametrisations)"
        status: pass
    human_judgment: false
  - id: D4
    description: "The full src/ai suite run alone reports 0 failed and 0 errors"
    requirement: DOC-04
    verification:
      - kind: unit
        ref: "pytest -q in src/ai: junit tests=5517 failures=0 errors=0 skipped=15 (5502 passed)"
        status: pass
    human_judgment: false
  - id: D5
    description: "The package-legitimacy approval for beautifulsoup4, lxml and pypdf was given by the user at the blocking-human checkpoint, not by an agent"
    requirement: DOC-01
    verification: []
    human_judgment: true
    rationale: "T-18-SC is a human gate by design; the approval is the user's recorded reply, which no test can assert"

duration: 9min
completed: 2026-10-29
status: complete
---

# Phase 18 Plan 20: Constraints freeze and [rag-build] acceptance Summary

**v1 constraints file of 105 exact pins frozen from the verified Python 3.12.14 main venv (beautifulsoup4 4.15.0, lxml 6.1.3, pypdf 6.21.2 as user-approved), with the XR-06 builder tests and the full src/ai suite green.**

## Performance

- **Duration:** 9 min (continuation after the Task 1 checkpoint; the src/ai suite alone took 7 min)
- **Started:** 2026-10-29T00:30:00Z (approximate)
- **Completed:** 2026-10-29T00:39:00Z
- **Tasks:** 3 (Task 1 answered by the user, Task 2 and Task 3 executed)
- **Files modified:** 1 (created)

## Task 1: package legitimacy approval (T-18-SC)

The orchestrator showed the user these facts on 2026-10-29: all three packages were already installed in
`src/backend/.venv` inside their declared ranges (beautifulsoup4 4.15.0 uploaded 2026-06-07, lxml 6.1.3 uploaded
2026-09-02, pypdf 6.21.2 uploaded 2026-10-21); the newest pypdf is 6.21.4 (2026-10-28) and the newest pypdf at least
14 days old is 6.20.1 (2026-10-12); PyPI pages and the expected source repositories were given.

User reply (choice "Keep installed"), recorded verbatim as:

`approved: beautifulsoup4==4.15.0, lxml==6.1.3, pypdf==6.21.2`

Each version lies inside its declared range (beautifulsoup4 >=4.15,<5; lxml >=6.1.3,<7 so the XXE fix floor holds;
pypdf >=6.19,<7). The approval was the user's, not an agent's.

## Accomplishments

- `requirements/constraints-linux-py312.txt`: 116 lines (10 header lines, one blank, 105 pins). The header carries the
  generation date (2026-10-29), the commit it was frozen at (6b05f54542f76bdec257c6caad8bc371b5bc880e), Python 3.12.14,
  the regeneration command, the `pip install -c` usage, "No hashes in v1 (deferred)" and the torch 2.14.0 / nvidia
  cu13-from-PyPI note. 15 `nvidia-*` pins are included. No editable, `file://`, `@`, pip, setuptools or wheel line.
- Pinned [rag-build] versions: beautifulsoup4==4.15.0, lxml==6.1.3, pypdf==6.21.2.
- Evaluated packages (unchanged by this plan, nothing was installed): torch==2.14.0, torchvision==0.29.0,
  numpy==2.5.3, timm==1.0.30, qdrant-client==1.19.1.
- `pip check`: "No broken requirements found." `importlib.metadata` reports wsi-ai 1.0.0 and wsi-backend 1.0.0.
- Verify of Task 2: the pin lines of `freeze_constraints.py --python "$PY" --out requirements/constraints-linux-py312.txt --dry-run`
  diff empty against the file (the script requires `--out` even with `--dry-run`).
- XR-06 builder-side acceptance, six passed (the crash test has four parametrisations):
  `test_public_reader_rejects_tmp_and_verifying`, `test_staged_and_public_share_check_functions`,
  `test_crash_before_publish_never_exposes_completed_index[files_written | staged_verified | audits_passed | completed_written]`.
- Full `src/ai` suite, run alone and detached: junit `tests=5517 failures=0 errors=0 skipped=15`, i.e. 5502 passed,
  15 skipped, 0 failed, 0 errors; this equals the 17-04 baseline (5502 passed, 15 skipped, 14 deselected, 0 failed).
  The junit file does not carry the deselected count; the run used the project addopts unchanged.
- `doctor --scope install`: ok 10, warn 1, fail 0, exit 0. `pkg.constraints` ok (`pinned: 105, drifted: 0`).
  `pkg.extras.ml`, `pkg.extras.rag` and `pkg.extras.report` ok. The one warning is described under Issues Encountered.

## Task Commits

1. **Task 1: package legitimacy and version approval** - no commit (user checkpoint, answered "Keep installed")
2. **Task 2: constraints freeze** - `70239fb` (feat)
3. **Task 3: src/ai suite and XR-06 builder tests** - no commit (verification only; the plan edits no file here)

**Plan metadata:** the SUMMARY commit follows this file (docs).

## Files Created/Modified

- `requirements/constraints-linux-py312.txt` - pip `-c` constraints for the v1 venv, generated, not hand-edited

## Decisions Made

- Keep the installed [rag-build] versions rather than moving pypdf down to 6.20.1 (see Deviations 1).
- Freeze directly from the main venv rather than through a scratch venv (see Deviations 2).

## Deviations from Plan

None were code fixes (no Rule 1-3 auto-fixes); the three below are user-approved departures from the plan text.

**1. [User decision - Task 1] pypdf 6.21.2 is 8 days old, not at least 14**
- **Found during:** Task 1
- **Issue:** The plan proposed the newest pypdf at least 14 days old (research A7); that would be 6.20.1 (2026-10-12).
  The installed 6.21.2 was uploaded 2026-10-21, 8 days before this run.
- **Decision:** the user chose "Keep installed" to avoid churning a venv that is already green.
- **Consequence:** the 14-day-old rule of must_haves truth 1 and T-18-SC is not met for pypdf; the user accepted it knowingly.

**2. [User decision - Task 2] Pass 1 (scratch venv) and the pass-2 re-install were skipped**
- **Found during:** Task 2 precondition
- **Issue:** `/usr/bin/python3.12` does not exist on this host. The venvs' `python3.12` links into
  `~/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3.12` (3.12.14), a runtime owned by the
  ChatGPT/Codex app.
- **Decision:** the user chose "Skip pass 1": the three packages are already in the main venv, so the constraints were
  frozen directly from `src/backend/.venv`.
- **Consequence:** the seeded two-pass proof (a fresh venv resolving to the same pins) was not performed. Pass 2 became
  the plan's verify only (dry-run diff empty, `pip check` clean, wsi-ai and wsi-backend 1.0.0, doctor `pkg.constraints`
  ok); no `pip install` was run, so T-18-20-01 holds trivially (no evaluated package moved). A clean-venv install from
  the file is still unproven in this plan; 18-01 (optional real bootstrap) and 18-25 (manual clean setup) are where it
  would be shown.

**3. [Observation - Task 3] The [rag-build] failures named by the plan are not in 18-BASELINE.json**
- `18-BASELINE.json` records src/ai failing ids only for the gold-set tests (`test_gold_v1_*`) and one experiments smoke
  test, all Phase 17 freeze-state items. This run has 0 failures, so none of them fail now. Nothing here changes.

**Total deviations:** 0 auto-fixed, 3 user-approved or observed departures.
**Impact on plan:** the constraints file and the green gates are delivered; the "pass 1 resolves the same pins in a fresh
venv" evidence is not.

## Issues Encountered

- **Interpreter fragility (open item for 18-01 and 18-25).** The venv's Python 3.12.14 is the Codex app's cached
  runtime, not a system or conda interpreter. Doctor's `python.venv_config` warns: `pyvenv.cfg` records Python 3.14.6
  (home `~/miniconda3/bin`, created 2026-09-20) while the running interpreter is 3.12.14, a mixed venv. The interpreter
  is what runs, so every gate passed, but an update or cleanup of that app runtime would break the venv, and
  `bootstrap.sh` on a clean machine still needs a real `python3.12`. Fix path: recreate the venv from a stable 3.12
  (`bootstrap.sh --recreate`) and re-run `freeze_constraints.py`; the file should then regenerate with unchanged pins.
- The constraints file's `# Commit:` line records 6b05f54 (the HEAD before this plan's commit), as the script
  intends (the commit the freeze ran at).
- Task 3 ran the `src/ai` suite once; it was green on the first run, so no repair attempt was needed.

## User Setup Required

None - no external service configuration required.

## Known Stubs

None.

## Threat Flags

None. No new network endpoint, auth path or trust-boundary file access was added; the only new file is a text
constraints list.

## Next Phase Readiness

- 18-21's first freeze may run: the src/ai suite is green and the venv matches the constraints file.
- 18-14's `bootstrap.sh` constraints gate and doctor's `pkg.constraints` now have the file they were waiting for.
- Open: stable Python 3.12 interpreter and a clean-venv install from the constraints file (18-01, 18-25).

---
*Phase: 18-hardening-packaging-final-documentation*
*Completed: 2026-10-29*

## Self-Check: PASSED

- FOUND: requirements/constraints-linux-py312.txt
- FOUND: commit 70239fb (feat(18-20): add the v1 constraints file frozen from the main venv)
- Task 2 verify chain exit 0; Task 3 XR-06 tests 6 passed; src/ai junit 0 failed, 0 errors; doctor pkg.constraints ok
