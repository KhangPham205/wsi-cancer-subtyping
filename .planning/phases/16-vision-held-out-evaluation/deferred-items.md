# Phase 16 deferred items

Out-of-scope discoveries logged by plan executors; none blocks the plan that found it.

## From 16-14 (backend held-out fields)

- `src/backend/tests/test_phase10_real_heatmap.py` lines 258 and 273 assert that the real V0 card's screening summary and
  card body still carry `HELD_OUT_NOT_EVALUATED`. The test passes today. Once 16-23 writes the evaluated block into the
  real V0 card it will fail, so 16-23 (or the 16-01 closure) must change those assertions to follow the real held-out lock
  read-only, as `expected_held_out_status` / `real_test_lock_access_count` in `src/backend/tests/test_phase7_real_tcga.py`
  now do. Not edited by 16-14: the file is outside that plan's declared files.

## From 16-25 (held-out runbook and ADRs)

- `experiments/evaluate_test.py --help` describes `--reason` and `--rerun` as "(stage run only)", but `STAGE_FLAGS["attention"]`
  accepts both (an attention rerun, 16-21) and the module docstring says so. The runbook documents the code (`--stage attention
  --rerun --reason TEXT`); the two argparse help strings are stale. A one-line help-text fix belongs to a later code plan or the
  gap plan; docs-only 16-25 did not touch `experiments/evaluate_test.py`.
- The stdout closing line is `Held-out test accessed N time(s)` (`access_count_line`), while 16-CONTEXT D-27 words it
  `test accessed N time(s)`. The runbook uses the code's text; the label and access line inside reports and cards
  (`test accessed N time(s)`) are a different string and unchanged.
