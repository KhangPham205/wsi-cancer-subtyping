# Phase 5 — decoupling from Phase 4

Phase 4 (feasibility spikes & repo hygiene) is being executed by a teammate on a separate
branch. Phase 5 runs independently on `phase05` and must not create or edit any file that a
Phase 4 plan owns, so the two branches merge without conflicts.

## Coupling points and how they were cut

| Phase 5 plan | Former dependency on Phase 4 | Replacement |
|---|---|---|
| 05-04 Task 2 | extend `experiments/tests/conftest.py` (created by 04-01) | autouse `_isolate_wsi_env` lives in the Phase-5-owned `experiments/conftest.py`; `experiments/pytest.ini` makes pytest load it from any CWD. After the merge both conftests coexist. |
| 05-04 Task 3 | append to `src/backend/tests/test_repo_hygiene.py` (04-01) | new `src/backend/tests/test_repo_hygiene_runtime_state.py`; `/data/eval_locks/` rule in a top-of-file `.gitignore` block, away from the `data/` block 04-01 rewrites (redundant once 04-01's `/data/*` lands). |
| 05-06 Task 1 | `04-02-SUMMARY.md` precondition | dropped; the CMU-1 real-cache pin skips with a reason when the cache is absent. |
| 05-11 Task 1 | `04-02-SUMMARY.md` precondition | dropped; 05-11 edits only `main()` of `experiments/prepare_features.py`, never `prepare_manifest()` (04-02's region). |
| 05-11 Task 3 | `experiments/spikes/spikelib.py` (04-01) | `validate_live_payload` is self-sufficient; `spikelib.sanitize` is an extra pass only when importable. |
| 05-17 | edits docs that Phase 4 also edits (AGENTS.md, DEV_GUIDE, DECISIONS ADR numbering, ARCHITECTURE, TODO, experiments/README) | runs only after Phase 4 is merged (precondition on `04-04-SUMMARY.md`). |

## After the teammate's Phase 4 is merged into this branch

1. Run the full suites on the reference host; the CMU-1 pins in `test_contract_regression_pins.py`
   (05-06/05-02) must PASS, not skip, there.
2. Optionally fold `test_repo_hygiene_runtime_state.py` into 04-01's `test_repo_hygiene.py` and drop
   the now-redundant `/data/eval_locks/` rule.
3. Run 05-16 (live RUN-01 check) where Ollama is installed, then 05-17 (docs closure).
4. `.planning/STATE.md` / `ROADMAP.md` will conflict textually on merge (both phases update them);
   resolve by keeping both phases' progress lines.

## Local environment (Windows laptop)

`src/backend/.venv` is a uv venv (Python 3.12) with torch built for CUDA 12.6 (driver 560.70 supports
up to 12.6; the reference host uses cu130). `bin/python` and `bin/pip` are shell wrappers around
`Scripts/*.exe` so the plans' `.venv/bin/python` commands work in Git Bash.
