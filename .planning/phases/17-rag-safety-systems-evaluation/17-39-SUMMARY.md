---
phase: 17-rag-safety-systems-evaluation
plan: 39
subsystem: evaluation
tags: [report-command, publish, leak-scan, systems-v1, hygiene-registration, estimates-ledger, d-48, d-49, d-50, f-07, f-19]

requires:
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-38 wsi_ai.evaluation.report (render_report, check_publishable, scan_published); 17-09 eval_rag CLI (_common, auto-discovered command modules); 17-35 resource_sampler (SYSTEMS_SCHEMA, PrivacyRefusal, record builder)"
  - phase: 10-explainability
    provides: "the privacy-gated writer pattern of benchmarks/heatmap_overhead.write_result (scan_public_payload + assert_committed_json_clean + tmp + os.replace)"
  - phase: 04-spikes
    provides: "estimates_ledger.json and test_estimates_ledger.py (the contract of a measured row)"
provides:
  - "experiments/eval_rag_cmds/report.py: report --run [--dev-run] [--publish PATH] (register, cmd_report, scan_inputs); REPORT.md atomically in the run dir; publish only through the dry-run refusal, check_publishable (inside render_report) and scan_published fed with real chunk texts, raw outputs and questions"
  - "experiments/benchmarks/systems_summary.py: SUMMARY_SCHEMA systems-summary/1.0, build_systems_v1, write_systems_v1, update_ledger_entries, main (--run, --output, --allow-synthetic)"
  - "systems-benchmark/1.0 and systems-summary/1.0 registered in MEASUREMENT_SCHEMAS, so the first committed systems_v1.json cannot break the glob guard"
affects: [17-44, 17-47, 18-29, 18-34]

actuals:
  tokens: 18000
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "Command module = one new file in eval_rag_cmds with register(subparsers); the dispatcher is untouched; top-level imports stay stdlib plus _common"
    - "Leak-scan inputs read fail-closed: a store that exists but cannot be read refuses the publish (internal), a missing index refuses it (index_unavailable)"
    - "Headline summaries copy whitelisted numeric fields and fixed strings only; a free-text field (a not-run reason) is the only way text can reach the file and the privacy gate covers it"
    - "A ledger update verifies the pointer against the file it points at (value equal, REAL-VERIFIED) before it writes, so the ledger cannot be left invalid for test_estimates_ledger.py"

key-files:
  created:
    - experiments/eval_rag_cmds/report.py
    - experiments/benchmarks/systems_summary.py
    - experiments/tests/test_eval_rag_report_cli.py
    - experiments/tests/test_systems_summary.py
  modified:
    - experiments/tests/test_benchmark_json_hygiene.py

key-decisions:
  - "report maps ReportError codes to the D-11 table without touching rag_config: synthetic_refused to exit 2, leak_refused to the existing fixture_leak (exit 3, message lists the sorted reason kinds only), any other report_invalid to upstream_missing (exit 4)"
  - "--publish is checked for containment (repo or tmp) and for dry run before anything is rendered; a refused invocation, including a leak refusal, writes neither REPORT.md nor the target"
  - "Leak-scan inputs: chunk texts from <indexes_dir>/<index_id>/chunks.jsonl (index id from the run manifests, else the config pin, else the freeze file's rcfg payload; none means index_unavailable), raw outputs from every one-level <run>/*/audit.sqlite3 (raw_output_text, mode=ro) plus generation/R0/raw.jsonl text, questions from the production assistant.sqlite3 qa_turns (mode=ro, resolved assistant_dir) plus gold questions and safety-suite questions"
  - "The live gold manifest.json and the suite's per-item drafted_by are passed to render_report as the authorship inputs when the files exist; run manifests that record them still work"
  - "systems_v1.json layout: scenarios P1..P9 each with status measured or not run; P5 and P6 carry parts (P5 per load, P6 a/b/c always present, b/c not run unless recorded); headline = n, p50, p95, max, unit, by_metric, background_load, honesty_level, run_id, commit, measured_at; file-level honesty is the weakest measured level"
  - "write_systems_v1 refuses a summary whose measured scenario is SYNTHETIC-TESTED or below unless allow_synthetic is set (tests only), so a dry run is never committed as a result"
  - "update_ledger_entries drops the derived/deferred fields, sets status measured, REAL-VERIFIED, evidence (pointer into systems_v1.json), measured_value and unit, keeps what the row said before in superseded_estimate, recomputes counts, and refuses an unknown id, an analytic row, a foreign pointer, a value that differs from the pointer or a pointer to a non-REAL-VERIFIED item"
  - "The unit of a measured ledger row is the unit of the systems value (ms for P3/P4), not the planning unit (s): test_estimates_ledger.py requires measured_value to equal the pointed JSON number"

patterns-established:
  - "A tmp world for CLI report tests needs a copy of estimates_ledger.json inside the tmp repository (section 8 reads the ledger of the repository the process runs in)"
  - "Registering a schema in the hygiene guard puts each schema literal on exactly one line of the test file (the acceptance grep counts lines)"

requirements-completed: [EVR-05, EVR-06]

coverage:
  - id: D1
    description: "report --run <rag> --dev-run <ragdev> renders <rag>/REPORT.md through render_report; an --allow-synthetic-dry-run pair carries the dry-run watermark and SYNTHETIC-TESTED rows, and the same synthetic pair is refused with synthetic_refused outside a dry run"
    requirement: "EVR-06"
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_report_cli.py#test_report_cli_renders_run_report_dry_run_watermarked"
        status: pass
    human_judgment: false
  - id: D2
    description: "--publish is refused in a dry run (exit 2), scans the rendered text with real chunk texts, raw outputs (run-local audit, R0 raw.jsonl) and questions (assistant store mode=ro, gold, suite), exits 3 on a finding with reason kinds only, refuses a missing index or a target outside the repo, and otherwise writes the target atomically"
    requirement: "EVR-06"
    verification:
      - kind: integration
        ref: "experiments/tests/test_eval_rag_report_cli.py#test_report_publish_refused_in_dry_run, #test_report_publish_scans_and_writes_atomically, #test_report_publish_refuses_a_missing_index_and_a_target_outside_the_repo, #test_report_publish_scans_raw_outputs_and_questions"
        status: pass
    human_judgment: false
  - id: D3
    description: "build_systems_v1 compiles P1-P9 headlines from systems/*.json with run_id, commit, honesty level and explicit not-run entries (P6 b/c, P9, any missing scenario); write_systems_v1 is privacy-gated and atomic, refuses an inf_ id before writing and refuses a synthetic run unless allowed"
    requirement: "EVR-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_systems_summary.py#test_systems_v1_built_from_systems_json_and_privacy_gated, #test_systems_v1_write_refuses_an_internal_id_before_writing, #test_systems_v1_refuses_a_synthetic_run_unless_allowed, #test_systems_v1_missing_files_are_not_run_never_invented, #test_systems_v1_main_builds_and_writes"
        status: pass
    human_judgment: false
  - id: D4
    description: "systems-benchmark/1.0 and systems-summary/1.0 are in MEASUREMENT_SCHEMAS in the same series of commits as the builder; a valid summary and record pass the glob guard's checks and an internal id fails with its pointer only"
    requirement: "EVR-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_benchmark_json_hygiene.py#test_systems_schema_registered_in_hygiene_guard"
        status: pass
    human_judgment: false
  - id: D5
    description: "update_ledger_entries switches report_latency_s and followup_latency_s to measured with a systems_v1.json pointer on a tmp copy, leaves every other entry unchanged, passes the checks of test_estimates_ledger.py against the tmp repository, and an invalid request changes nothing; the committed ledger is untouched"
    requirement: "EVR-05"
    verification:
      - kind: unit
        ref: "experiments/tests/test_systems_summary.py#test_ledger_update_keeps_ledger_valid, #test_ledger_update_refuses_bad_input_and_leaves_the_ledger_alone, #test_real_ledger_is_not_touched_by_the_tests"
        status: pass
    human_judgment: false
  - id: D6
    description: "Whether the layouts assumed for the not-yet-built P6 and P7 systems files (gpu_arbitration.json, evaluator_throughput.json) match what 17-44 produces, and the real publish on the real index and stores"
    verification: []
    human_judgment: true
    rationale: "17-37 (P6/P7 scripts) and the real run are later plans; this plan proves the summary builder on synthetic systems JSON in the shapes of 17-35/17-36 and tolerant readers for P6/P7, and the real publish happens in 17-47"

duration: 27min
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 39: Report Command, Systems Summary and Ledger Update Summary

**`eval_rag.py report` with a guarded publish path (dry-run refusal, real chunk/raw-output/question inputs for the leak scan, atomic write), a privacy-gated `systems_summary.py` that compiles P1-P9 headlines into `systems-summary/1.0`, both systems schemas registered in the hygiene guard, and a pointer-verifying one-call ledger update.**

## Performance

- **Duration:** about 27 min (the executor did not capture a start time; derived from the first read to the SUMMARY)
- **Started:** 2026-10-26T04:08Z (approximate)
- **Completed:** 2026-10-26T04:35Z
- **Tasks:** 3 (Task 1 tracer, Tasks 2 and 3 TDD)
- **Files:** 4 created, 1 modified (all under `experiments/`)
- **Commits:** 5 task commits

## Accomplishments

- `report --run R [--dev-run D] [--publish PATH]` writes `<R>/REPORT.md` atomically through `render_report`. `--publish` is refused in a dry run before any work, then runs `scan_published` with the three inputs the Phase 18 wiring note (18-29/18-34) said were still open: chunk texts from the index's `chunks.jsonl`, raw LLM outputs from the run-local audit databases and `generation/R0/raw.jsonl`, and question texts from the production assistant store (opened `mode=ro`), the gold set and the safety suite. A finding exits 3 (`fixture_leak`) naming the reason kinds only and writes nothing.
- `build_systems_v1(run_dir)` turns `systems/*.json` into one `systems-summary/1.0` document: per scenario P1-P9 a `measured` headline (n, p50, p95, max, unit, `by_metric`, background load, honesty level, run id, commit) or an explicit `not run` entry with its reason; P5 has one part per load (idle and busy tile p95, ratio, failed-tile gate), P6 always has parts a, b, c.
- `write_systems_v1` is the heatmap_overhead writer pattern (`scan_public_payload(..., forbid_internal_ids=True)`, `assert_committed_json_clean`, temporary file plus `os.replace`) and additionally refuses a SYNTHETIC-TESTED summary unless told otherwise.
- `systems-benchmark/1.0` and `systems-summary/1.0` are in `MEASUREMENT_SCHEMAS` (F-07) with a new guard test.
- `update_ledger_entries` makes the 17-47 E-row reconciliation a tested one-call update that cannot leave the ledger invalid.

## Task Commits

1. **Task 1 (tracer): report command, end to end on a synthetic run pair** - `781f9e1` (feat)
2. **Task 2 (TDD): systems_v1 builder and hygiene registration** - `a6ad840` (test, RED: 5 errors plus the guard test failing) then `e6e8538` (feat, GREEN)
3. **Task 3 (TDD): estimates-ledger update helper** - `2057305` (test, RED: 2 of 3 failing, the third is the not-touched guard) then `0e3851a` (feat, GREEN)

**Plan metadata:** the docs commit that adds this file.

## Tracer Gate

Task 1 was `type="tracer"`. After `781f9e1` its `<verify>` (`pytest -q tests/test_eval_rag_report_cli.py`) was re-run end to end: 5 passed, 0 failed. Logged "Tracer verified end-to-end — expanding", then Tasks 2 and 3 followed (the user had pre-approved "no more stops"). The cross-phase guard suites were run at that point (46 passed in `src/ai`, 11 passed in `experiments`) and again before this SUMMARY with the same counts.

## Files Created/Modified

- `experiments/eval_rag_cmds/report.py` - the `report` command, the leak-scan input readers and the ReportError to D-11 exit mapping
- `experiments/benchmarks/systems_summary.py` - the summary builder, writer, ledger update and CLI
- `experiments/tests/test_eval_rag_report_cli.py` - 5 subprocess tests in the synthetic RAG world (the 3 plan tests plus the missing-index/outside-repo and raw-output/question tests)
- `experiments/tests/test_systems_summary.py` - 8 tests: the 2 plan tests plus synthetic refusal, missing files, CLI, bad ledger input and the committed-files-untouched guard
- `experiments/tests/test_benchmark_json_hygiene.py` - two schema registrations and `test_systems_schema_registered_in_hygiene_guard`

## Decisions Made

See `key-decisions`. The ones other plans depend on:

- **For 17-47:** write `systems_v1.json` first (`systems_summary.py --run <rag>`), then call `update_ledger_entries(ledger, {"report_latency_s": {"value": <P4 p50>, "unit": "ms", "artefact": "experiments/benchmarks/systems_v1.json#/scenarios/P4/p50"}, "followup_latency_s": {... "#/scenarios/P3/p50" ...}})`; the helper reads the pointer from the committed file, so the order matters. `estimates_ledger.json` is a generated file (`experiments/spikes/build_estimates_ledger.py` rebuilds it from its ENTRIES specs and would turn the two rows back into `derived`): after a rebuild, apply the update again rather than rebuilding last.
- **For 17-44/17-47:** a run whose systems files were produced by `--dry-run-fake` is SYNTHETIC-TESTED and `write_systems_v1` refuses it; only a real run can produce the committed file.
- **For Phase 18 (18-29/18-34):** `report.scan_inputs(ctx, run_dirs)` returns exactly the `chunk_texts`, `raw_outputs` and `questions` keyword inputs of `scan_published` and can be reused by `check_report_sources` callers.

## Deviations from Plan

### Auto-fixed Issues

None - no bug, missing critical functionality or blocker was found in existing code.

### Interface and design choices the plan left open (recorded, not rule-driven fixes)

- The plan's line reference for the privacy-gated writer (`heatmap_overhead.py` 619-646) is stale (the writer is `write_result` at line 1341). The pattern is reproduced in `systems_summary._scan_refusal` and `_atomic_write` instead of imported, because `heatmap_overhead` imports the backend app at module level; `resource_sampler.PrivacyRefusal` is reused as the refusal type.
- `ReportError` has no exit code in `EXIT_BY_CODE`; the leak refusal reuses `fixture_leak` (exit 3) and an incomplete run input `upstream_missing` (exit 4) rather than adding a code to `rag_config.py` (out of this plan's files).
- A measured ledger row carries the systems unit (ms) instead of the planning unit (s), because the existing test requires `measured_value` to equal the number the pointer resolves to.
- The P6 and P7 file layouts are not final (17-37 is a later plan): the reader accepts `{scenarios: {p6a|p6b|p6c|...}}` (part from `options.policy`, a trailing a/b/c or a keyword) and a flat `evaluator_throughput.json` with `nli.pairs_per_s`, `nli.peak_rss_mib`, `selene.items_per_s`. Files it cannot place are listed under `unrecognised_sources`, never dropped silently.
- The RED commit of Task 3 held one wrong test entry (`expected_auc` is `deferred`, not analytic); the fix went into the GREEN commit.

**Total deviations:** 0 auto-fixed. **Impact:** none on scope; every artefact and test name of the plan exists.

## Issues Encountered

- The first run of the report tests failed on section 8: the tmp world's repository has no `estimates_ledger.json`. The tests copy the committed ledger into the tmp repository (read-only copy); nothing under the real repository was touched.
- A heredoc edit through Bash was denied by the permission system once; the same edit was made with the Edit tool.

## Verification

| Check | Result |
|---|---|
| Plan verification: `tests/test_eval_rag_report_cli.py tests/test_systems_summary.py tests/test_benchmark_json_hygiene.py tests/test_estimates_ledger.py` (junit) | 30 passed, 0 failed, 0 errors, 0 skipped |
| `grep -c "systems-summary/1.0" experiments/tests/test_benchmark_json_hygiene.py` | 1 |
| `git diff --name-only -- experiments/benchmarks/estimates_ledger.json` | prints nothing; no `systems_v1.json` exists |
| `src/ai`: `test_eval_import_guard`, `test_knowledge_import_boundaries`, `test_knowledge_import_guard`, `test_retrieval_import_guard`, `test_generation_import_guard` | 46 passed, 0 failed (after Task 1 and before this SUMMARY) |
| `experiments`: `test_eval_store_guard`, `test_assistant_isolation`, `test_check_report_sources` | 11 passed, 0 failed (same two points) |
| `ruff check` on the five touched files | clean |
| `systems_summary.py --help` | lists `--run`, `--output`, `--allow-synthetic` |

The full `src/ai`, backend and experiments suites were not run (the orchestrator's post-wave gate does).

## Known Stubs

None. No placeholder text, hardcoded empty value or unwired data source in the created files.

## Threat Flags

None beyond the plan's register. `report --publish` opens the production `assistant.sqlite3` read-only (`mode=ro`) to read question texts; the test pins that the bytes are unchanged. T-17-39-01 (identifiers in systems_v1.json), T-17-39-02 (dry-run report or synthetic systems published) and T-17-39-03 (ledger corruption) are mitigated and tested.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 17-44 runs P1-P9 on the frozen configuration; 17-47 then runs `systems_summary.py`, `update_ledger_entries` and `report --publish docs/phase17-report.md` on the real runs.
- Open for later plans: the real-run P6/P7 file layouts (see the deviation note), and the Phase 18 `ORIGIN_ARTIFACTS` registration still ships empty (not this plan's scope).

## Self-Check: PASSED

- FOUND: `experiments/eval_rag_cmds/report.py`, `experiments/benchmarks/systems_summary.py`, `experiments/tests/test_eval_rag_report_cli.py`, `experiments/tests/test_systems_summary.py`, `experiments/tests/test_benchmark_json_hygiene.py`
- FOUND commits: `781f9e1`, `a6ad840`, `e6e8538`, `2057305`, `0e3851a`
- Plan-level verification re-run: 30 passed; guard suites 46 and 11 passed
