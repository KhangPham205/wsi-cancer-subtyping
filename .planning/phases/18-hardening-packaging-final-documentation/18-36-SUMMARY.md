---
phase: 18-hardening-packaging-final-documentation
plan: 36
subsystem: tooling
tags: [gap-closure, doc-02, cr-01, r-32, run-demo, demo-smoke-guard, adr-71, d-22, d-23, d-35, d-45, user-decision-2026-10-29, verification-gap-2]

requires:
  - phase: 18-35
    provides: the gap Wave 1 state (73 ADR headings) this plan leaves unchanged
provides:
  - "demo_smoke.py guard subcommand: loopback-only live check of assistant-status/1, reads no file, writes no record"
  - "scripts/run_demo.sh step [5] live test-mode check after /api/health; refuses the demo and stops both process groups"
  - "26 backend tests: 21 guard unit tests and 5 end-to-end launcher tests against a loopback stdlib stub API"
  - "DEV_GUIDE sections 3, 9, 10, 15 and ADR-71 describe the two-layer gate and name the switches neither layer can see"
affects: [18-37, 18-38, DOC-02]

actuals:
  tokens: 10000
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "The guard reuses _guard_real_app and active_doubles; it is dispatched in main before repo_root, the selection and the release"
    - "End-to-end launcher tests run the real run_demo.sh and the real demo_smoke.py inside a tmp repository (name with a space) through a bash shim for the venv python"

key-files:
  created: []
  modified:
    - src/backend/scripts/demo_smoke.py
    - scripts/run_demo.sh
    - src/backend/tests/test_demo_smoke.py
    - src/backend/tests/test_setup_scripts.py
    - docs/DEV_GUIDE.md
    - docs/DECISIONS.md

key-decisions:
  - "CR-01 closed by user decision 2026-10-29 (add the test_mode check): the launcher checks what the running API reports and fails closed"
  - "The docs claim the two layers, not an unconditional guarantee; three switches that leave no mark in the status are named"

requirements-completed: [DOC-02]

metrics:
  duration: about 20 min
  completed: 2026-10-29

status: complete
---

# Phase 18 Plan 36: live test_mode guard in run_demo.sh and truthful two-layer docs Summary

`scripts/run_demo.sh` now refuses, end to end, a running API that reports a test double or cannot report its status (new `demo_smoke.py guard` step after `/api/health`, fail closed, switch names only), and DEV_GUIDE plus ADR-71 describe the doctor layer and the live layer exactly as the code implements them.

## Commits

| Task | Commit | Files |
| ---- | ------ | ----- |
| 1a (tracer; guard + unit tests, RED then GREEN) | 0be15c0 | `src/backend/scripts/demo_smoke.py`, `src/backend/tests/test_demo_smoke.py` |
| 1b (tracer; launcher step + end-to-end tests) | 087c480 | `scripts/run_demo.sh`, `src/backend/tests/test_setup_scripts.py` |
| 2 | 21224ab | `docs/DEV_GUIDE.md`, `docs/DECISIONS.md` |

Task 1 was split in two commits as the plan-checker asked. The interactive tracer stop was waived by the user (Phase 18 straight through); the tracer verify was run before each commit.

## RED and GREEN evidence

**Task 1 RED** (both test files, before any implementation): 25 new tests failed and 1 passed vacuously.
- `test_demo_smoke.py`: 20 of the 21 guard tests failed (the `guard` command did not exist: the parser raised a usage error, exit 2 with code `usage`). The one that passed was `test_guard_takes_no_selection_or_release_arguments`, which a usage error satisfies trivially.
- `test_setup_scripts.py`: the three refusal rows each hit the 60 s guard of the test ("the launcher did not refuse within 60 s": the old launcher printed its ready line and waited); the clean-status test failed because the output had no `live test-mode check` line; the dry-run test failed with no `demo_smoke.py guard --base-url http://127.0.0.1:8000` line.
- A first RED attempt used `subprocess.run(..., timeout=120)`; its timeout left stub processes alive and made the next launcher tests skip on a busy port. I killed those strays and rewrote the refusal test with `Popen` plus a `killpg` and pid-file kill safety net, so no stub outlives a failing run (not a plan deviation: test harness only).

**GREEN, guard** (`demo_smoke.py` only): `tests/test_demo_smoke.py` 103 passed (82 before, plus 21).
**GREEN, launcher** (`run_demo.sh`): `tests/test_setup_scripts.py` 23 passed (18 before, plus 5); the verify command (both files): **126 passed, 0 failed, 0 skipped, 1 warning**, no SKIPPED line; the run took 20.66 s.
**Task 2**: `tests/test_docs_consistency.py` **21 passed, 0 skipped, 0 failed**.

### Targeted test counts

| File | Passed | Failed | Skipped |
| ---- | ------ | ------ | ------- |
| `tests/test_demo_smoke.py` | 103 | 0 | 0 |
| `tests/test_setup_scripts.py` | 23 | 0 | 0 |
| `tests/test_docs_consistency.py` | 21 | 0 | 0 |

## Dry-run output (guard after uvicorn)

`bash scripts/run_demo.sh --dry-run --no-build` exits 0. Plan lines in order: line 11 is `+ cd <backend> && <venv python> -m uvicorn app.main:app --host 127.0.0.1 --port 8000 > <api log>`; line 14 is `+ <venv python> <backend>/scripts/demo_smoke.py guard --base-url http://127.0.0.1:8000` (the vite line sits between them, followed by the `[5]` and `[6]` step lines).

## Grep acceptance

- `grep -c '0.0.0.0' scripts/run_demo.sh` returns 0; `test_run_demo_binds_localhost_only` passes.
- `grep -nF 'can never show fakes' scripts/run_demo.sh` prints nothing.
- `grep -nF 'show a fake as real' docs/DEV_GUIDE.md` prints nothing; `grep -nF 'cannot show fakes as real' docs/DECISIONS.md` prints nothing.
- `grep -c 'demo_smoke.py guard' docs/DEV_GUIDE.md` returns 3 (was 0); `grep -c 'assistant-status/1' docs/DECISIONS.md` returns 2 (was 1).
- `grep -c '^## ADR-' docs/DECISIONS.md` is 73 before and 73 after; `git diff -U0 -- docs/DECISIONS.md | grep '^[-+]## '` prints nothing.
- `git diff --name-only` before each commit listed only that commit's files; no `.env*` path appeared in any command.

## Visible and not-visible switches (verified against the code)

Visible to the launcher's live check (`src/backend/app/services/assistant_status.py`):
- fake LLM provider (`WSI_LLM_PROVIDER=fake`): `fake = generation.provider == "fake"` at line 138; `test_mode.fake_provider` at line 245; `llm.provider` at line 207.
- fixture retriever (`WSI_RETRIEVER=fixture`): `fixture_mode` at line 139; `index.reason_code = "fixture"` at line 169; `test_mode.fixture_retriever` at line 246.
- allowed synthetic models (`WSI_ALLOW_SYNTHETIC_MODELS`): `test_mode.synthetic_models_allowed` at line 247.
- an index refused as synthetic: lines 300-301 (`synthetic_corpus_refused` only when `manifest.synthetic` and the corpus is not allowed).

Not visible when set only in `src/backend/.env` (named in DEV_GUIDE section 9 and ADR-71):
1. `WSI_ALLOW_FAKE_LLM` on its own: `assistant_status.py` never reads `allow_fake_llm` (a grep of the file finds no use); `config.py` only declares it (line 115) and uses it as a startup gate (lines 169, 173, 175-176), and `generation_env` passes it on (line 300). No `test_mode` flag or other field carries it.
2. `WSI_ALLOW_SYNTHETIC_CORPUS` with an allowed synthetic index: `assistant_status.py` lines 300-301 raise the reason code only when the corpus is not allowed, and lines 320-323 return `ready` with `reason_code` None for an allowed synthetic corpus (the comment at 321-322 says so); `config.py` line 108 field, lines 173-174 require `WSI_ALLOW_FAKE_LLM`.
3. A `fake` `WSI_ASSISTANT_QUERY_EMBEDDER` with a real provider: `assistant_status.py` line 347 reads `settings.assistant_query_embedder` only in the `tags is None` branch (the fake-provider branch of `_embedder_state`, where `test_mode.fake_provider` already shows); `config.py` line 111 field, lines 175-181 require `WSI_ALLOW_FAKE_LLM` and `WSI_ALLOW_SYNTHETIC_CORPUS`.

Also confirmed: `config.py` lines 169-172 refuse to start when `llm_provider="fake"` or `retriever="fixture"` is set without `WSI_ALLOW_FAKE_LLM`, so those two cannot reach a running API alone; the plan's expected list matched the code with no correction needed.

## Figures for plan 18-37

- **N36 (backend tests added by this plan): 26** (21 in `test_demo_smoke.py`, 5 in `test_setup_scripts.py`).
- **Backend `pytest --collect-only -q` total: 940** (914 before, plus 26). The command prints per-file counts under the project's addopts; their sum is 940 over 45 files. The backend record to re-measure in 18-37 is therefore 940 collected (it was 914 collected and 901 passed).

## Deviations from Plan

None - plan executed exactly as written. Judgement calls inside the plan's discretion:
- The guard's stdout summary is discarded by the launcher (`>/dev/null`); the exit code decides and the guard's stderr line (names only) stays on the terminal. On success the launcher prints `no test double reported`.
- The launcher steps were renumbered `[5]` live check and `[6]` ready (the dry-run plan prints `[5]` and `[6]` the same way).
- Task 1 was committed in two commits (plan-checker warning 2); the `guard` dispatch test (`test_guard_dispatches_before_the_repo_root_the_selection_and_the_release`) covers plan-checker warning 1 by trapping `repo_root`, `_demo_slides`, `_derive`, `load_release` and `load_prediction_rows` and running from a cwd with no repository.
- No `.env*` file was opened, read, printed or edited; no app was started (the stub is a stdlib server inside the test); no install, download or Ollama call; `data/` was not touched.

## Known Stubs

None. The loopback stub API exists only inside `test_setup_scripts.py`.

## Threat Flags

None. The plan's threat register (T-18-36-01..06) is mitigated: refusal on a reported double and on an unreadable or unreachable status, names-only output (regex test, value-absence test), loopback-only URL (exit 2 before any client), both groups stopped (pid and port checks).

## Issues Encountered

The first RED run left stub processes behind (see RED evidence); they were killed and port 8000 verified free before continuing. At the end `pgrep -af 'stub_api|sleep 300|run_demo'` finds nothing and ports 8000, 8001, 4173 and 4174 are all free (/dev/tcp probe).

## Self-Check: PASSED

- Commits 0be15c0, 087c480 and 21224ab exist on `planning/v1-clinicgraphrag`.
- The six files of `files_modified` changed; `git status --short` was clean before this SUMMARY was added.
- Scope: only CR-01 was addressed; WR-01..WR-08 and IN-01..IN-06 of 18-REVIEW.md were not touched.
