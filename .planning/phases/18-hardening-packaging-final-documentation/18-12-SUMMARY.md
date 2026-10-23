---
phase: 18-hardening-packaging-final-documentation
plan: 12
subsystem: testing
tags: [test-counts, d-47, d-17, junit, vitest, playwright, ruff-gate, committed-json, doc-04]

requires:
  - phase: 18-03
    provides: wsi_ai.committed_json (write_committed_json, placeholderize, git_state, active_test_doubles)
provides:
  - "src/backend/scripts/collect_test_counts.py: Suite/SUITES (12 suites, fixed D-47 order), RUFF_GATE_ARGV, RUFF_GATE_EXEMPTION_REASON, parse_junit, parse_vitest_json, parse_playwright_json, normalize_skip_reason, run_suite, run_suites, check_record, main (--with-live, --out, --check, --repo-root)"
  - "test-counts/1 record writer through write_committed_json, ready for the real record in 18-30 and the clone run in 18-31"
  - "The one ruff gate command with the user-approved engine.py exemption (user decision 1), pinned and proven against the installed ruff"
affects: [18-17, 18-18, 18-25, 18-30, 18-31]

actuals:
  tokens: 18300
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "runner seam: run_suite(suite, runner=...) with RunRequest/RunOutput so tests inject canned reporter output; no suite is run in the unit tests"
    - "reporter dispatch table (_READERS) keyed by reporter name; a reader raising ReportError becomes errors=1 plus a note, never a green suite"
    - "commands recorded with bare 'python', the report as $TMP/<name> and repo-relative cwd, so the committed record carries no host detail"

key-files:
  created:
    - src/backend/scripts/collect_test_counts.py
    - src/backend/tests/test_collect_test_counts.py
    - src/backend/tests/fixtures/test_counts/junit.xml
    - src/backend/tests/fixtures/test_counts/vitest.json
    - src/backend/tests/fixtures/test_counts/playwright.json
  modified: []

key-decisions:
  - "RUFF_GATE_ARGV is the D-17 command plus one --per-file-ignores item per rule code for generation/safety/engine.py (F401 and F841 as separate string literals); engine.py itself is not edited, so RULESET_SHA256 and version_pins.json stay valid (user decision 1)"
  - "The recorded ruff commands carry the recorder's own '--output-format json' (findings are read from ruff's JSON, not console text); RUFF_GATE_ARGV itself stays the bare gate command quoted by DEV_GUIDE and the lint plans"
  - "honesty_level is conservative: REAL-VERIFIED only when nothing skipped and no test double switch is on; any skip, or an active double (wsi_ai.committed_json.active_test_doubles), gives SYNTHETIC-TESTED with the skip reasons kept; an unreadable or empty count gives BLOCKED (the vocabulary entry for 'could not be verified', as in perf_triage)"
  - "tsc, vite_build and the two ruff suites are single checks: collected=1 with passed or failed 1; the ruff finding count goes to conditions as findings=N so the non-gating backend-ruleset count is visible without changing the D-47 key set"
  - "A suite whose pytest or vitest exit status is non-zero while its report records no failure is an error (the report does not explain the failure); flaky Playwright tests count as failed"
  - "--check compares only collected and passed per suite id (spec), re-runs exactly the suite ids found in the record (live suites included when recorded), and a suite present on one side only is drift"
  - "The eval-env live suite is tests/test_eval_nli_mdeberta.py in src/ai run with experiments/.venv-eval/bin/python (the command Phase 17 plans name); it is defined, not run, here"

patterns-established:
  - "Skip reasons pass normalize_skip_reason before they become a key: placeholderize roots, '[path]' for leftover absolute paths and path-like tokens, '[id]' for internal ids, barcodes and GDC UUIDs, '[url]' for URLs, whitespace collapsed, 160-character cap, final committed-JSON scan as a backstop"
  - "A reporter's missing field is an error with a note (collected=0), never a zero counted as green"

requirements-completed: [DOC-04]

coverage:
  - id: D1
    description: "pytest junit parsing into a guard-clean test-counts/1 record with the D-47 keys, bare 'python' commands and repo-relative cwd values"
    requirement: DOC-04
    verification:
      - kind: unit
        ref: "src/backend/tests/test_collect_test_counts.py#test_parse_junit_counts"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_collect_test_counts.py#test_counts_json_schema"
        status: pass
    human_judgment: false
  - id: D2
    description: "vitest and Playwright JSON parsers; a missing reporter field is an error, never zeros-as-green (assumption A2)"
    requirement: DOC-04
    verification:
      - kind: unit
        ref: "src/backend/tests/test_collect_test_counts.py#test_parse_vitest_json"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_collect_test_counts.py#test_parse_playwright_json_tolerates_missing_fields"
        status: pass
    human_judgment: false
  - id: D3
    description: "RUFF_GATE_ARGV with the user-approved engine.py exemption: exact argv pinned, one rule code per --per-file-ignores, and accepted by the installed ruff"
    requirement: DOC-04
    verification:
      - kind: unit
        ref: "src/backend/tests/test_collect_test_counts.py#test_ruff_gate_argv_matches_d17_with_exemption"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_collect_test_counts.py#test_ruff_gate_argv_is_accepted_by_ruff"
        status: pass
    human_judgment: false
  - id: D4
    description: "DOC-04 edges: --check compares collected and passed per suite id (adjacency), empty or missing reporter output is an error (empty), suites in fixed order with sorted skip_reasons (ordering)"
    requirement: DOC-04
    verification:
      - kind: unit
        ref: "src/backend/tests/test_collect_test_counts.py#test_check_mode_detects_count_drift"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_collect_test_counts.py#test_empty_or_missing_reporter_output_is_an_error"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_collect_test_counts.py#test_suite_ids_unique_and_order_fixed"
        status: pass
    human_judgment: false
  - id: D5
    description: "Skip reasons normalised before they reach a committed record (roots, [path], [id], [url], 160 characters) and accepted by the committed-JSON guard; machine block has hardware names only"
    requirement: DOC-04
    verification:
      - kind: unit
        ref: "src/backend/tests/test_collect_test_counts.py#test_skip_reasons_are_normalized_and_guard_clean"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_collect_test_counts.py#test_machine_info_has_hardware_names_only"
        status: pass
    human_judgment: false
  - id: D6
    description: "Free-port preflight before Playwright, the --with-live suites and the exit-code rule (non-zero only for a failing or erroring gating suite)"
    requirement: DOC-04
    verification:
      - kind: unit
        ref: "src/backend/tests/test_collect_test_counts.py#test_playwright_ports_are_checked_before_the_suite_starts"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_collect_test_counts.py#test_with_live_adds_the_live_suites_and_exit_codes_follow_gating"
        status: pass
    human_judgment: false
  - id: D7
    description: "The script run against the real suites (real subprocess commands, the unverified Playwright JSON field names and PLAYWRIGHT_JSON_OUTPUT_NAME, the eval-env interpreter path)"
    requirement: DOC-04
    verification: []
    human_judgment: true
    rationale: "By instruction no suite was run through the script in this plan; the real record is produced in 18-30 and re-checked in 18-31, where the first real run exercises the subprocess runner, vitest and Playwright reporters and the eval-env suite."

duration: 10min
completed: 2026-10-23
status: complete
---

# Phase 18 Plan 12: Test-count collector Summary

**collect_test_counts.py runs the 9 default and 3 live suites through injectable runners, reads pytest junit, vitest JSON and Playwright JSON (never console text), and writes a guard-clean `test-counts/1` record with normalised skip reasons, a `--check` mode, a free-port preflight and the one ruff gate command with the user-approved engine.py exemption.**

## Performance

- **Duration:** 10 min
- **Started:** 2026-10-23T10:09:17Z
- **Completed:** 2026-10-23T10:19:30Z
- **Tasks:** 2 (Task 1 tracer, Task 2 auto)
- **Files modified:** 5 created, 0 modified

## Accomplishments

- A suite result flows from a reporter file into a guard-clean `test-counts/1` record (D-47 keys `{id, command, cwd, collected, passed, failed, skipped, errors, skip_reasons, duration_s, conditions, gating, honesty_level}`), written through `write_committed_json`; commands carry bare `python`, `$TMP/<report>` and repo-relative `cwd`, the machine block carries cpu, RAM, GPU, driver and OS only.
- All D-47 suites in a fixed order: `wsi_ai`, `backend`, `experiments`, `vitest`, `tsc`, `vite_build`, `playwright`, `ruff_gate`, `ruff_backend_ruleset` (non-gating), then with `--with-live` `wsi_ai_ollama`, `backend_ollama`, `eval_env`.
- `RUFF_GATE_ARGV` is a literal tuple with `--per-file-ignores` once per rule code (`engine.py:F401`, `engine.py:F841`); `RUFF_GATE_EXEMPTION_REASON` records why; two tests pin the tuple and prove the installed ruff 0.16.8 accepts it (the comma-joined form is rejected with exit 2, confirmed by hand).
- DOC-04 edges: `--check` per-suite-id exact comparison (exit 1 naming drifted suites), missing/empty/unparsable reporter output is an error and `collected == 0` is never green, identical suites blocks across runs apart from `duration_s`.
- `normalize_skip_reason` keeps skip reasons guard-clean (D-05a, R-43); Playwright is not started while any of ports 8000, 8001, 4173 or 4174 is busy (F-11).

## Task Commits

1. **Task 1: junit parsing to a guard-clean test-counts/1 record for one suite (tracer)** - `42a6cc4` (feat)
2. **Task 2: vitest/playwright parsers, ruff suites, --check, ports, live flags and the DOC-04 edges** - `cf4310a` (feat)

Tracer gate (auto-mode branch, per the run's "no more stops" approval): Task 1's `<verify>` was re-run after its commit (3 passed) before Task 2 started; no failure, no checkpoint.

**Plan metadata:** the SUMMARY commit that follows this file (`docs(18-12): summary of the test-count collector plan`).

## Files Created/Modified

- `src/backend/scripts/collect_test_counts.py` - the collector (suites, parsers, runner seam, normalisation, machine block, record writer, check mode, CLI)
- `src/backend/tests/test_collect_test_counts.py` - 33 tests (the ten plan-named tests plus status/ruff suites, ports, live flag, exit codes, honesty, machine block, vitest/junit edge cases)
- `src/backend/tests/fixtures/test_counts/junit.xml` - passed, failed, error and skipped cases (placeholder hostname)
- `src/backend/tests/fixtures/test_counts/vitest.json` - totals with pending and todo
- `src/backend/tests/fixtures/test_counts/playwright.json` - stats, one skip annotation, one skip without a reason

## Decisions Made

See `key-decisions` above. Points worth the user's eye:

- **Conservative honesty:** any skip makes a suite SYNTHETIC-TESTED (the plan says "skipped for a missing real artefact"; the script cannot tell a missing artefact from a platform skip such as `test_filelock.py:133`, so it never over-claims). The skip reasons stay in `skip_reasons`, so 18-30 can discuss them.
- **Ruff counts as data:** the recorded ruff commands include `--output-format json`; the gate command that docs quote is `RUFF_GATE_ARGV` without it.
- **Exit codes:** 0 all gating suites passed (or no drift), 1 a gating suite failed or errored (or drift), 2 usage error, unreadable record or a payload the guard refused (the record is written before the exit-1 decision, so a failing run still leaves its record).

## Deviations from Plan

None - plan executed exactly as written. No file outside the plan's list was touched.

**Total deviations:** 0.
**Impact on plan:** none.

## Issues Encountered

- A test of mine initially shared dict objects between the recorded and the "drifted" record, so a drift went undetected; fixed in the test (copy-per-suite helper) before the commit. No script change.
- No other issue. No flake, no unrelated failures (only this plan's test file and the plan's ruff commands were run, as instructed).

## Known Stubs

None. Nothing hardcoded flows to a rendered surface.

## Threat Flags

None. The script adds no endpoint or auth path; it reads reporter files it asked its own subprocesses to write, binds no port (the preflight only attempts a connect to 127.0.0.1) and its record passes `write_committed_json`.

## Open points for later plans

- **Unverified field names (A2):** Playwright's JSON `stats` fields and the `PLAYWRIGHT_JSON_OUTPUT_NAME` environment variable are the research's assumption, not executed here. A wrong name surfaces as `errors >= 1` on the `playwright` suite in the first real run (18-30), never as a silent zero.
- **Lint gate is red until the lint plans land:** per the probe of 2026-10-21 the gate reported 74 findings (files owned by 18-17, 18-18, 18-33, 18-19, 18-21), so a real run exits 1 on `ruff_gate` until they are fixed. The script itself and its tests are clean under both the gate and the backend rule set.
- **`eval_env` suite definition:** `tests/test_eval_nli_mdeberta.py` with `experiments/.venv-eval/bin/python` is taken from the Phase 17 plans; the file and the environment appear when Phase 17 finishes. Missing pieces show as an error on that suite, only under `--with-live`.
- `docs/test-counts.json` was not created (18-30 produces the real record).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 18-30 can run `python src/backend/scripts/collect_test_counts.py [--with-live]` and 18-31 can run `--check docs/test-counts.json`.
- DEV_GUIDE (18-25) and the lint plans (18-17, 18-18) can quote `RUFF_GATE_ARGV` as the one gate command.
- This is the last Wave 2 plan; the orchestrator runs the five suites as the post-wave gate.

## Self-Check: PASSED

All five created files exist on disk; commits `42a6cc4` and `cf4310a` exist; `grep -oE '"src/ai/wsi_ai/generation/safety/engine\.py:F(401|841)"' ... | sort -u | wc -l` returns 2; the plan's verify chain (pytest on the test file: 33 passed, ruff gate on the script, ruff with the exemption on engine.py) exits 0; `docs/test-counts.json` absent; `git stash list` empty.

---
*Phase: 18-hardening-packaging-final-documentation*
*Completed: 2026-10-23*
