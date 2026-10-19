# Phase 10 deferred items (out of scope, found during execution)

## Found during 10-04 (2026-10-19)

Full `src/ai` suite after the 10-04 commits: 4 failed, 1752 passed, 1 skipped. None of the failures touches
`wsi_ai.visualization`; they sit in files no Phase 10 plan has modified.

- `tests/test_gdc_test_doubles.py::test_data_requests_are_recorded_with_range_and_accept_encoding`: fails
  deterministically, also in isolation (`assert [429, 0] == [429, 206]`). Phase 6 GDC test double.
- `tests/test_dual_path.py::test_v4_learns_branch_two_signal_tracer`,
  `::test_signal_only_in_branch_two_is_learned`, `::test_constant_shift_signal_is_invisible_under_layernorm`:
  each asserts its own wall-time budget (`TIME_BUDGET_S = 20`, T-09-10) and failed with 31.4 s on a loaded
  machine (the full suite had been running a long time; one of them failed again in isolation at 31.4 s).
  A machine-speed flake of the Phase 9 budget, not a behaviour failure.

Neither group was fixed (scope boundary). The Phase 10 owner of the "full ai suite green" exit check (10-03 /
10-26) should either rerun on an idle machine or schedule a fix of the two test files.

## Found during 10-09 (2026-10-19)

- Full `src/ai` suite after the 10-09 commits: 1799 passed, 1 skipped, 0 failed (the four timing-sensitive tests above
  passed on this run, so they are load flakes, not regressions).
- `ruff check` on `src/ai/tests/test_visualization_heatmap.py` reports UP031 (percent format) at the 10-04 legend
  test (`"#%02x%02x%02x" % ...`). Pre-existing, not touched by 10-09; cosmetic.

## Found during 10-24 (2026-10-19) - RESOLVED in 10-02 (2026-10-19)

Resolved: `ScreeningOutput.tsx` `cardMessages` now splits on `/\n| \| /` like `ModelCard`; the test
`card invalid splits the backend's ' | '-joined messages into separate lines` pins it.

- `ScreeningOutput.tsx` `cardMessages` (10-22) splits the 409 `model_card_invalid` detail on newlines only, but the backend
  (`screening_service._read_card`) joins the at-most-three messages with `" | "`, so a real invalid card renders as ONE
  mono line instead of up to three. `ModelCard.tsx` (10-24) splits on both separators. Not changed here (10-22 file, out of
  scope); the Phase 10 E2E / seeded-smoke plan should confirm the Screening-card line, and `ScreeningOutput` can adopt the
  same `/\n| \| /` split.
