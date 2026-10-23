---
phase: 18-hardening-packaging-final-documentation
plan: 11
subsystem: testing
tags: [report, provenance, d-42, f-9, user-decision-3, r-28, r-39, r-23, torch-free, snapshot, artifact-ref]

requires:
  - phase: 18-03
    provides: wsi_ai.committed_json (resolve_pointer, honesty_tokens, write_committed_json) and the report-sources/1 schema name
  - phase: 06-03
    provides: wsi_ai.privacy (patterns, artifact_ref, committed-JSON profile) and TCGA_ACKNOWLEDGEMENT / GDC_CITATION
  - phase: 05-14
    provides: wsi_ai.evaluation.run_manifest.HONESTY_LEVELS
provides:
  - "wsi_ai.evaluation.report_sources: parse_report, check_sources, check_requirements, check_forbidden_content, check_acknowledgement, snapshot, verify_origins (torch-free)"
  - "experiments/check_report_sources.py {check,snapshot} CLI with exit 0/1/2 and one JSON object on stdout"
  - "fixture report, requirements and artefacts under src/ai/tests/fixtures/report_sources/"
  - "Appendix A note convention origin=<logical_name>#<pointer>; report-sources/1 rows {sid, value, unit, origin{artifact, sha256}, pointer, honesty_level}"
affects: [18-29, 18-34, docs/v1-report.md, DOC-03 exit criterion]

actuals:
  tokens: 22500
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "check functions return list[Issue]; an Issue is a code plus sid/req (optional kind, line, fixed detail) and never echoes report or artefact text"
    - "injectable is_tracked callable (default git ls-files --error-unmatch, argv, cwd=repo_root) and injectable scan_published"
    - "lazy import of the Phase 17 guard: a missing scan_published is an issue, never a pass"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/report_sources.py
    - src/ai/tests/test_report_sources.py
    - src/ai/tests/fixtures/report_sources/report.md
    - src/ai/tests/fixtures/report_sources/requirements.md
    - src/ai/tests/fixtures/report_sources/artefacts/fixture_vision_metrics.json
    - src/ai/tests/fixtures/report_sources/artefacts/fixture_systems_probe.json
    - experiments/check_report_sources.py
    - experiments/tests/test_check_report_sources.py
  modified: []

key-decisions:
  - "Snapshot pointer is the list of decoded RFC 6901 tokens, not the /a/b string: the committed-JSON scan reads any string of two or more slash segments as PATH_LIKE and write_committed_json would refuse it (deviation Rule 1, below)"
  - "Appendix A value is the raw artefact value (scale 1); a body rendering with % is times 100 unless the row unit is '%', which declares the artefact already holds percentage points (paper values)"
  - "A mixed honesty label is its lowest token (BLOCKED < IMPLEMENTED < SYNTHETIC-TESTED < REAL-VERIFIED < TRAINED-ON-REAL); rows must carry that normalised level"
  - "Rows that cite the snapshot use pointer /rows/<i>/value (i = position among origin rows in Appendix A order) and must name the same origin=<logical_name> as the snapshot row"
  - "URLs and DOIs are stripped before the path scan and never flagged by themselves (the acknowledgement carries the GDC citation and the paper DOI); a barcode inside a URL is still found"
  - "Appendix A pointer cells are masked before the forbidden-content scan: '/metrics/roc_auc' alone is PATH_LIKE in the privacy profile"
  - "ORIGIN_ARTIFACTS ships empty; 18-29 and 18-34 add entries (helper name from wsi_ai.runtime.paths plus a glob); every function takes an explicit origins mapping for tests"

patterns-established:
  - "Appendix B row: | REQ-ID | level (I|S|R|L, comma list = highest counts) | reason |; below target needs a non-empty reason; v2 IDs are requirement_unknown"
  - "check --only PART narrows the parts and the output lists the parts that ran, so a narrowed run can never be mistaken for the full gate"

requirements-completed: [DOC-03]

duration: 31min
completed: 2026-10-23
status: complete

coverage:
  - id: D1
    description: "Torch-free parser and source checks: tracked artefact, pointer, value to the displayed decimals (percent), honesty equality, synthetic never backs performance, BLOCKED rows, unused and undefined S-IDs"
    requirement: DOC-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_report_sources.py#test_parse_sids_and_appendix"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_report_sources.py#test_unresolved_pointer_is_an_issue"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_report_sources.py#test_value_mismatch_is_an_issue"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_report_sources.py#test_percent_rendering_accepted"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_report_sources.py#test_synthetic_artefact_cannot_back_performance"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_report_sources.py#test_unused_and_undefined_sids_reported"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_report_sources.py#test_report_sources_imports_no_torch"
        status: pass
    human_judgment: false
  - id: D2
    description: "Requirement coverage (96 v1 IDs exactly once, valid level, reason below target), forbidden content with the lazy Phase 17 guard, and the verbatim acknowledgement"
    requirement: DOC-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_report_sources.py#test_requirement_coverage_exactly_once"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_report_sources.py#test_lower_than_target_requires_reason"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_report_sources.py#test_forbidden_content_detected"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_report_sources.py#test_acknowledgement_must_match_constants"
        status: pass
    human_judgment: false
  - id: D3
    description: "Snapshot of git-ignored sources in the artifact_ref shape (user decision 3) and sha256-matched origin verification with ambiguity as an issue"
    requirement: DOC-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_report_sources.py#test_untracked_artefact_or_snapshot_origin_mismatch_is_an_issue"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_report_sources.py#test_snapshot_rows_are_artifact_refs_and_refusals_write_nothing"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_check_report_sources.py#test_cli_snapshot_and_verify_origins"
        status: pass
    human_judgment: false
  - id: D4
    description: "check|snapshot CLI with exit codes 0, 1 and 2 and one JSON object that never echoes report text"
    requirement: DOC-03
    verification:
      - kind: integration
        ref: "experiments/tests/test_check_report_sources.py#test_cli_exit_codes_on_fixture_report"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_check_report_sources.py#test_cli_forbidden_requirements_and_acknowledgement_parts"
        status: pass
    human_judgment: false
---

# Phase 18 Plan 11: Report provenance checker Summary

**Torch-free D-42 checker for docs/v1-report.md: S-ID parser, source/requirement/forbidden/acknowledgement checks, a report-sources/1 snapshot whose origins are artifact_ref plus sha256, and a check|snapshot CLI, all proven on a fixture report**

## Performance

- **Duration:** 31 min
- **Started:** 2026-10-23T09:25Z (approx.)
- **Completed:** 2026-10-23T09:56Z
- **Tasks:** 2 (Task 1 tracer, Task 2 auto)
- **Files modified:** 8 created, 0 modified outside this plan

## Accomplishments

- `wsi_ai.evaluation.report_sources` parses `[Sxx]` markers with the rendered value in front of them (comma or point decimals, `%`, a unit word, `—`), Appendix A, Appendix B, the section 3 table and the closing section, then checks them; a fresh interpreter confirms no torch, numpy, scipy or other heavy import.
- `check_sources` enforces tracked artefact, RFC 6901 pointer, Appendix A value and every body rendering against the resolved value rounded to the displayed decimals (half-up or half-even), honesty equality on the lowest token of a mixed label, BLOCKED rows (value `—`, no artefact), unused/undefined/duplicate S-IDs, and the R-23 prohibition: a SYNTHETIC-TESTED, IMPLEMENTED or BLOCKED artefact never backs a row noted `performance...` or cited in the section 3 table.
- `check_requirements` reads the 96 v1 REQ-IDs of the real `.planning/REQUIREMENTS.md` (v2 excluded, asserted in a test) and demands each exactly once in Appendix B with a valid level and a reason when below target.
- `check_forbidden_content` reuses `wsi_ai.privacy` (TCGA_BARCODE, GDC_UUID, PATH_LIKE, INTERNAL_ID) plus the D-27 user paths and the repo root, then the Phase 17 `scan_published` guard through a lazy import; `check_acknowledgement` compares the closing section with the imported constants.
- `snapshot` writes `report-sources/1` through `write_committed_json` with `origin = artifact_ref(name, sha256)`; `verify_origins` picks the one file whose sha256 matches (zero or several is an issue) and re-reads pointer, value and honesty level.
- `experiments/check_report_sources.py {check,snapshot}` prints one JSON object and exits 0, 1 or 2 (usage errors as JSON on stderr).

## Task Commits

1. **Task 1: parse a fixture report and check its sources through the CLI (tracer)** - `0273663` (feat)
2. **Task 2: requirements, forbidden content, acknowledgement, snapshot and origin verification** - `64f3071` (feat)

**Tracer gate:** after `0273663` the Task 1 verify (both pytest commands) was re-run end to end and passed (5 library tests, 1 CLI test) before Task 2 started; no checkpoint was returned (user approved "no more stops").

**Plan metadata:** the SUMMARY commit that follows this file (docs).

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/report_sources.py` - the library (SID_MARKER, ParsedReport, AppendixRow, Issue, ORIGIN_ARTIFACTS, parse_report, check_*, snapshot, verify_origins, pointer helpers)
- `src/ai/tests/test_report_sources.py` - 17 library tests (the 11 CONTEXT names plus clean fixture, hook, snapshot shape, BLOCKED/honesty, YAML/string values)
- `src/ai/tests/fixtures/report_sources/` - `report.md` (Vietnamese, three S-IDs, one percent cell), `requirements.md` (three IDs plus a v2 line), `artefacts/fixture_vision_metrics.json` and `fixture_systems_probe.json` (the latter with a mixed-wording honesty label); no real id, barcode or absolute path
- `experiments/check_report_sources.py` - the CLI
- `experiments/tests/test_check_report_sources.py` - 5 subprocess tests on throw-away git repositories (clean 0, tampered 1, missing path 2, parts, snapshot plus verify-origins, bad paths)

## Decisions Made

See `key-decisions` above. The two that later plans must honour: Appendix A rows that cite the snapshot use `/rows/<i>/value` with `origin=<logical_name>#<pointer>` in the note, and `ORIGIN_ARTIFACTS` entries (helper name from `wsi_ai.runtime.paths` plus a glob) are added by 18-29 and 18-34.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Snapshot `pointer` is a token list, not an RFC 6901 string**
- **Found during:** Task 2 design (probed `scan_committed_json` before writing the snapshot)
- **Issue:** the plan and user decision 3 give `pointer` as a separate string field, but the committed-JSON profile flags any string with two or more `/` segments as `PATH_LIKE` (`"/metrics/roc_auc"` and `"/rows/0/value"` both fail; so does `#/data/x`). `write_committed_json`, which the plan mandates, would refuse nearly every real pointer.
- **Fix:** the snapshot field `pointer` holds the list of decoded reference tokens (`["metrics", "roc_auc"]`); `pointer_tokens` / `pointer_from_tokens` convert; Appendix A keeps the RFC 6901 string. The field is still separate from `origin`, still re-read by `--verify-origins`.
- **Files modified:** `src/ai/wsi_ai/evaluation/report_sources.py`, `src/ai/tests/test_report_sources.py`
- **Verification:** `test_snapshot_rows_are_artifact_refs_and_refusals_write_nothing` (written through the guard, `scan_committed_json` clean)
- **Committed in:** `64f3071`

**2. [Rule 2 - Missing Critical] Appendix A pointer cells are masked before the forbidden-content scan**
- **Found during:** Task 2
- **Issue:** the same PATH_LIKE rule makes every multi-segment pointer cell of Appendix A a false forbidden-content hit, which would fail every real report.
- **Fix:** `_masked_lines` replaces each parsed pointer cell with `PTR` before the privacy and `scan_published` scans.
- **Verification:** `test_forbidden_content_detected` (the fixture is clean) and `test_forbidden_content_scan_published_hook` (the guard never sees the pointer)
- **Committed in:** `64f3071`

**3. [Rule 3 - Blocking] `check --only PART` added to the CLI**
- **Found during:** Task 2
- **Issue:** Phase 17 plan 17-38 has not run, so `wsi_ai.evaluation.report.scan_published` does not exist and the full `check` correctly returns `scan_published_unavailable`; the required test needs exit 0 on the clean fixture.
- **Fix:** repeatable `--only {sources,requirements,forbidden,acknowledgement}`; the JSON output names the parts that ran (`checks`), so a narrowed run is visible. The full default run is also tested: exit 1 with `scan_published_unavailable` while the guard is missing, exit 0 once it is importable.
- **Files modified:** `experiments/check_report_sources.py`, `experiments/tests/test_check_report_sources.py`
- **Committed in:** `64f3071`

**4. [Rule 2 - Missing Critical] Origin rows must use the snapshot and name their origin**
- **Found during:** Task 2
- **Issue:** without a rule, an `origin=` row could cite the git-ignored source's tracked-looking path or point at the wrong snapshot row and still pass on this machine but fail on a clean clone.
- **Fix:** `origin_requires_snapshot`, `snapshot_row_sid_mismatch`, `origin_name_mismatch` and `snapshot_row_unresolved` issues in `check_sources`.
- **Committed in:** `64f3071`

---

**Total deviations:** 4 (2 missing critical, 1 bug, 1 blocking). No file outside the plan's list was touched.
**Impact on plan:** all four keep the plan's contract intact; the first one changes the on-disk spelling of one snapshot field and is the only one the later plans must know to read the snapshot.

## Issues Encountered

- `wsi_ai.evaluation.report.scan_published` (17-38) is not yet present, so the Phase 17 guard half of `check_forbidden_content` could be exercised only through an injected stand-in. Its return contract is not known: the code treats an empty or falsy result as pass, a non-empty result as one `published_scan_finding` issue and an exception as `published_scan_refused` (exception type only). Re-check this when 17-38 lands (the CLI test already switches on availability).
- The CLI does not load active-index chunk texts, raw LLM outputs or production questions for `scan_published`; the library takes them as `chunk_texts`, `raw_outputs`, `questions`, and the plan that runs the real exit check (18-29/18-34) must pass them.
- Ruff with the user's default configuration shows eight style-only findings (SIM102 and similar, five auto-fixable); the plan's `--isolated --select F,B --ignore B008` command passes. Not changed.
- No test flake and no unrelated suite was run (the orchestrator owns the post-wave gate).

## Known Stubs

None. `ORIGIN_ARTIFACTS` is intentionally empty until 18-29 and 18-34 register the git-ignored sources the report cites.

## Threat Flags

None beyond the plan's register (T-18-11-01..04 are all mitigated and tested).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for the report plans (18-29, 18-34): write Appendix A/B in the documented shapes, register origins in `ORIGIN_ARTIFACTS`, run `check_report_sources.py snapshot` then `check --verify-origins` on this machine, and pass the real chunk texts to `scan_published` once 17-38 exists.
- No real snapshot was written to the repository in this plan (fixture snapshots exist only inside test temp directories); `docs/v1-report.md` was not created.

## Self-Check: PASSED

- Created files exist: `report_sources.py`, `test_report_sources.py`, `check_report_sources.py`, `test_check_report_sources.py`, fixture `report.md`, `requirements.md`, both artefact JSONs (verified with `[ -f ]`).
- Commits found: `0273663`, `64f3071`.
- Plan verify chain: library 17 passed, CLI 5 passed, `ruff --isolated --select F,B --ignore B008` clean, `grep -c artifact_ref` = 2.

---
*Phase: 18-hardening-packaging-final-documentation*
*Completed: 2026-10-23*
