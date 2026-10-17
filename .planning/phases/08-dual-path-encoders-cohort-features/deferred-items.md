# Deferred items (Phase 8)

Out-of-scope discoveries logged by executors; not fixed in the plan that found them.

## From 08-06

- Flaky under the full `src/ai` run, green when run alone (different test each full run):
  - `tests/test_gdc_test_doubles.py::test_data_requests_are_recorded_with_range_and_accept_encoding` (recorded `[429, 0]` instead of `[429, 206]`).
  - `tests/test_encoder_and_dataset.py::TestRealResNetEncoder::test_cuda_fp16_matches_fp32` (real-GPU test).
  Neither touches code changed by 08-06. Investigate as test isolation or timing/GPU contention.

## From 08-11

- No new deferred items. Full `src/ai` run (known flakes deselected): 1462 passed, 1 skipped; neither known flake was hit.
