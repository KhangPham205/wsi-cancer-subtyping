# Phase 16 deferred items

Out-of-scope discoveries logged by plan executors; none blocks the plan that found it.

## From 16-14 (backend held-out fields)

- `src/backend/tests/test_phase10_real_heatmap.py` lines 258 and 273 assert that the real V0 card's screening summary and
  card body still carry `HELD_OUT_NOT_EVALUATED`. The test passes today. Once 16-23 writes the evaluated block into the
  real V0 card it will fail, so 16-23 (or the 16-01 closure) must change those assertions to follow the real held-out lock
  read-only, as `expected_held_out_status` / `real_test_lock_access_count` in `src/backend/tests/test_phase7_real_tcga.py`
  now do. Not edited by 16-14: the file is outside that plan's declared files.
