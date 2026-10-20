# Phase 11 — Deferred Items (out of scope for the plan that found them)

| Found in | Item | Notes |
|---|---|---|
| 11-02 | `src/ai/tests/test_gdc_test_doubles.py::test_data_requests_are_recorded_with_range_and_accept_encoding` failed once in a full `src/ai` run (`[429, 0] != [429, 206]`: the second recorded data request had status 0) | Intermittent: passed alone and in the next full run (1259 passed, 14 skipped). Looks like a timing race in the fake GDC server's request recording under full-suite load. 11-02 touched none of these files; not fixed here. |
