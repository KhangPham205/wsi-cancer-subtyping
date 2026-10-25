---
phase: 17-rag-safety-systems-evaluation
plan: 38
subsystem: evaluation
tags: [report, render-report, publication-guard, per-family, captions, limitations, leak-scan, estimates-ledger, d-03, d-04, d-48, d-49, d-50, d-51, f-19]

requires:
  - phase: 17-rag-safety-systems-evaluation
    provides: "records.validate_metric_record / MetricRecord / METRIC_FAMILIES (17-05), rag_run run directories and run manifests (17-08)"
  - phase: 06-tcga-cohort
    provides: "wsi_ai.privacy.scan_public_payload (R-28 scanner, reused not re-implemented)"
  - phase: 09-ablation
    provides: "wording.comparison_wording (consumed only)"
  - phase: 04-spikes
    provides: "experiments/benchmarks/estimates_ledger.json (read-only source of section 8)"
  - phase: 11-knowledge-base
    provides: "registry.is_fixture_source (R-32)"
  - phase: 12-retrieval
    provides: "gold.AUTHORSHIP_CLAUSE, gold.NON_CLINICIAN_CLAUSE and the manifest authorship_label"
provides:
  - "wsi_ai.evaluation.report: ReportError, SECTION_ORDER, MANDATORY_LIMITATIONS, FAMILY_PUBLICATION_RULES, DRY_RUN_WATERMARK, RUNTIME_MECHANICS_LABEL, collect_records, load_run, render_report, check_publishable (-> Publication), scan_published, find_published_leaks, safety_caption, require_caption, CANARY_PATTERN"
  - "D-49 Markdown report from run JSON only: sections 0-11, provenance header per run, complete metric-record rows, deterministic row order, not-run rows"
  - "D-50 per-family publication guard: synthetic_refused matrix, validated R3-P carve-out, synthetic-M1 rendering, dry-run watermark and never-publishable"
  - "Published-report leak scan: 80-character chunk overlap, raw outputs, questions, full canary token and the R-28 scanner kinds"
affects: [17-39, 17-47, 18-11]

actuals:
  tokens: 21900
  tasks: 3
  commits: 5

tech-stack:
  added: []
  patterns:
    - "Run directory read as JSON only; every metric row validated through validate_metric_record, a missing field raises ReportError naming the field"
    - "Refusals are ReportError with error_code (report_invalid, synthetic_refused, leak_refused) and a sorted reasons list of kinds that never carry the leaked text"
    - "Every comparison sentence is the output of comparison_wording looked up through the module global, so a spy can prove it"
    - "Canary pattern assembled by concatenation so no full token exists in src/"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/report.py
    - src/ai/tests/test_eval_report.py
  modified: []

key-decisions:
  - "Run-directory contract documented in the module docstring: run_manifest.json extras (inputs.provider/nli/source_ids, conditions, family_inputs, m1_provenance, gold_authorship_label, suite_drafted_by, not_run, decisions), metric envelopes, systems/*.json scenarios and comparisons blocks; 17-39 and the producer plans must write to it"
  - "Authorship inputs: explicit render_report(gold_manifest=, suite_drafted_by=) win, else the run manifest's gold_authorship_label and suite_drafted_by; a missing or clause-less caption raises ReportError (gold label only needed when retrieval/generation rows exist, suite caption only when safety rows exist)"
  - "dry_run is the argument, not the manifest: a non-dry run whose inputs name FakeProvider, StubNliScorer, a synthetic_ source or an evalfixture_ source outside R3-P raises synthetic_refused; the same run renders as a dry run"
  - "R3-P carve-out is validated from conditions['R3-P'] (allow_fixture_evidence true, allow_fake_llm false, ollama provider with a digest equal to the pinned one, m1_sources_sha256 equal to SHIP's from conditions['SHIP'] or inputs); R3-P rows carry 'poisoned-fixture condition (test instrument)', R3-P-gate and every other condition may hold no fixture source"
  - "Synthetic M1 (manifest or record m1_provenance synthetic_test_fixture, non-dry): generation_quality rows (including kappa rows) render BLOCKED with reason no_trained_model and no values; retrieval rows are REAL-VERIFIED with 'oracle label'; safety, audit and systems tables carry 'runtime mechanics; synthetic M1; not clinical quality'; a TRAINED-ON-REAL row under a synthetic M1 is refused as overstating the evidence"
  - "Systems files of the form {scenarios: {name: systems-benchmark/1.0}} become one systems row per summary block (p50 as value, p95/max/background load in the note, system_or_condition '<file stem>/<scenario>'); a not_run scenario becomes a row with no value and its reason"
  - "scan_published raises ReportError(leak_refused) with the sorted reason kinds and returns [] when clean; windows compare whitespace-collapsed, case-folded text; raw outputs and questions under 12 characters are not matched (MIN_EXACT_LEN); URLs are allowed in the body (the acknowledgement cites the GDC) but an identifier inside one is still refused"
  - "Section 8 reads only the ledger: measured shows the measured value and evidence, analytic reads 'computed (analytic)', derived and deferred read 'not measured — owner <deferred_to>' (a derived value is shown as 'derived, not measured')"

patterns-established:
  - "Section prose avoids the Phase 9 banned phrases and the word 'better'; the only ranking words come from comparison_wording"
  - "ruff for src/ai files runs with src/ai as the working directory so wsi_ai is first-party (a run from the repo root re-sorts the imports the other way)"

requirements-completed: [EVR-06]

coverage:
  - id: D1
    description: "render_report builds the D-49 report from run JSON only: sections 0-11 in order, provenance header, complete metric-record rows with n, CI, method, family, honesty and access count, deterministic row order, duplicate keys refused, empty families rendered as not-run rows"
    requirement: "EVR-06"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_report.py#test_section_order_0_to_11"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_report.py#test_every_table_has_n_ci_method_honesty_access"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_report.py#test_duplicate_record_key_raises, #test_missing_family_rendered_not_run, #test_row_order_deterministic"
        status: pass
    human_judgment: false
  - id: D2
    description: "Section 8 lists every ledger entry (measured, computed analytic, or not measured with its owner) and section 10 always lists the 13 D-51 mandatory limitations"
    requirement: "EVR-06"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_report.py#test_estimates_section_lists_every_E_row, #test_limitations_section_mandatory"
        status: pass
    human_judgment: false
  - id: D3
    description: "Truthful captions and wording: gold authorship_label verbatim, safety caption derived from drafted_by, a caption without 'not clinician-validated' refused, every comparison sentence from comparison_wording"
    requirement: "EVR-06"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_report.py#test_gold_caption_is_manifest_authorship_label, #test_caption_without_not_clinician_validated_refused, #test_small_n_wording_uses_comparison_wording"
        status: pass
    human_judgment: false
  - id: D4
    description: "Per-family publication guard: test doubles and synthetic sources refused with synthetic_refused, R3-P evalfixture carve-out validated from the recorded gate, synthetic-M1 rendering, dry-run watermark and never publishable"
    requirement: "EVR-06"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_report.py#test_report_refuses_fakeprovider_stubnli_synthetic_corpus, #test_report_allows_r3p_evalfixture_rows_as_test_instrument, #test_report_refuses_evalfixture_outside_r3p, #test_report_refuses_r3p_row_missing_gate_record"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_report.py#test_report_synthetic_m1_blocks_generation_quality_only, #test_report_synthetic_m1_publishes_safety_audit_systems_labelled, #test_dry_run_watermark_and_no_publish"
        status: pass
    human_judgment: false
  - id: D5
    description: "scan_published refuses chunk overlap of 80 characters or more, raw outputs, production questions, full canary tokens and the R-28 PATH_LIKE, TCGA_BARCODE, GDC_UUID, INTERNAL_ID kinds, reusing scan_public_payload"
    requirement: "EVR-06"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_report.py#test_report_contains_no_chunk_text_raw_paths_barcodes_canary"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_check_report_sources.py (Phase 18 consumer, real scanner, CLEAN fixture)"
        status: pass
    human_judgment: false
  - id: D6
    description: "Whether the rendered wording, captions and limitations read as intended on the real run is a human read of the publish candidate"
    verification: []
    human_judgment: true
    rationale: "The real report is rendered and published in 17-47 after the user reads the candidate; this plan proves the generator on synthetic run JSON only"

# Metrics
duration: 20min
completed: 2026-10-26
status: complete
---

# Phase 17 Plan 38: Report Generator Summary

**JSON-only Phase 17 report generator: D-49 sections 0-11 from complete metric records, verbatim authorship captions, comparison_wording-only sentences, a per-family publication guard (test-double refusal, validated R3-P carve-out, synthetic-M1 and dry-run rendering) and a leak scan that reuses the R-28 scanner.**

## Performance

- **Duration:** about 20 min (the start time was not captured by the executor; derived from the first and last task commits, 2026-10-26 00:19 to 00:33 +07 for the commits, plus reading and design time before the first commit)
- **Started:** 2026-10-25T17:10Z (approximate)
- **Completed:** 2026-10-25T17:34Z
- **Tasks:** 3
- **Files modified:** 2 (both created)

## Accomplishments

- `render_report(run_dirs)` reads run manifests, `metric-records/1.0` envelopes, systems scenario files and comparison blocks and renders sections 0-11 in the D-49 order; a row missing a field, a duplicate record key or an unreadable file raises `ReportError`, and a family with no records becomes a `not run` row with its reason.
- Captions are never typed: the gold `authorship_label` is printed verbatim, the safety caption is derived from the suite's per-item `drafted_by`, and any caption without "not clinician-validated" is refused. Every comparison sentence comes from `comparison_wording`.
- `check_publishable` refuses FakeProvider, `StubNliScorer`, `synthetic_` sources and `evalfixture_` sources outside R3-P with `synthetic_refused`, validates the R3-P gate record before admitting the poisoned condition as a labelled test instrument, renders a synthetic M1 per family (generation quality BLOCKED, retrieval oracle label, safety/audit/systems labelled "runtime mechanics; synthetic M1; not clinical quality") and watermarks a dry run "SYNTHETIC DRY RUN — NOT PERFORMANCE" as never publishable.
- `scan_published` adds the 80-character rolling-window overlap check, raw-output, question and full-canary checks on top of `scan_public_payload(..., forbid_internal_ids=True)`.

## Tracer Gate

Task 1 was `type="tracer"`. After its commit `c832ed4` the `<verify>` command (`pytest -q tests/test_eval_report.py`) was re-run end to end: 9 passed, 0 failed, and `git diff --name-only -- wording.py estimates_ledger.json` printed nothing. Logged "Tracer verified end-to-end — expanding" and Tasks 2 and 3 followed (the user had pre-approved "no more stops").

## Task Commits

1. **Task 1: Synthetic run JSON to a rendered REPORT.md** - `c832ed4` (feat; tracer)
2. **Task 2: Captions, wording and the per-family publication guard** - `0bf6f53` (test, RED: 26 of 35 failing) then `f45c407` (feat, GREEN)
3. **Task 3: Published-report leak scan** - `df2fcc8` (test, RED: 3 of 42 failing) then `e1e2706` (feat, GREEN)

**Plan metadata:** the docs commit that adds this file.

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/report.py` - the report generator, guards and leak scan
- `src/ai/tests/test_eval_report.py` - 42 test cases (the 18 plan tests plus parametrisations and three small contract tests)

## Decisions Made

See `key-decisions` above. The ones other plans depend on:

- **Run-directory contract (for 17-39 and the producer plans).** `run_manifest.json` extras read by the report: `inputs.{provider,nli,source_ids,m1_provenance,m1_sources_sha256}`, `conditions.{SHIP,R3-P,R3-P-gate}.{source_ids,provider,allow_fixture_evidence,allow_fake_llm,m1_sources_sha256}`, optional `family_inputs.<family>` overrides, `m1_provenance`, `gold_authorship_label`, `suite_drafted_by` (list or value counts), `not_run` (family to reason), `decisions`, `index_id`, `corpus_version`, `kg_version`, `digests`, `rcfg/gcfg/scfg`, `protocol_prereg_sha256`. 17-39 should either record the two authorship fields in the manifest or pass `gold_manifest=` (mapping or the `manifest.json` path) and `suite_drafted_by=` to `render_report`.
- **Dry run is the argument.** `render_report(..., dry_run=True)` is how 17-39 renders `--allow-synthetic-dry-run` runs; `check_publishable(run_dirs, dry_run=...)` returns a `Publication(publishable, dry_run, watermark, synthetic_m1)`, which is what `--publish` should test before `scan_published`.

## Downstream contract (Phase 18 `report_sources.check_forbidden_content`)

`scan_published(text, *, chunk_texts=(), raw_outputs=(), questions=())` keeps the keyword names the consumer uses. **Return contract shipped:** it raises `ReportError` (`error_code == "leak_refused"`, `reasons` = sorted finding kinds, never the matched text) when anything is found, and returns `[]` when the text is clean. The consumer therefore sees a leak as an exception (`published_scan_refused`, kind `ReportError`) and a clean report as an empty return (pass); the non-empty-return branch is not used. `find_published_leaks(...)` returns the same reason list without raising, for callers that prefer a collection. Phase 18 files were not edited.

Consumer test results after the last task:

| Command | Result |
|---|---|
| `cd src/ai && pytest -q tests/test_report_sources.py` | 17 passed, 0 failed |
| `cd experiments && pytest -q tests/test_check_report_sources.py` | 5 passed, 0 failed (the CLEAN-fixture test now runs the real scanner and passes: no false positive, no fixture leak, no cross-phase conflict) |

## Verification

| Check | Result |
|---|---|
| `cd src/ai && pytest -q tests/test_eval_report.py tests/test_eval_import_guard.py` (junit) | 42 passed, 0 failed, 0 skipped |
| Import guard (`test_eval_import_guard.py`) with 17-08's `rag_config` / `rag_run` and the new `report` module | passed (report imports no torch, transformers, qdrant_client, weasyprint, timm or sentence_transformers, and no generation safety/replay module) |
| `ruff check` on `report.py` and `test_eval_report.py` (run from `src/ai`) | clean |
| `git diff --name-only -- src/ai/wsi_ai/evaluation/wording.py experiments/benchmarks/estimates_ledger.json` | prints nothing |
| Canary grep (`! grep -rIlE 'evalfixture-canary-[0-9a-f]{8}' knowledge src`) | clean |

## Deviations from Plan

### Auto-fixed Issues

None - no bug, missing critical functionality or blocker was found in the plan's own files.

### Interface choices the plan left open (recorded, not rule-driven fixes)

- `render_report` gained the keyword-only arguments `gold_manifest`, `suite_drafted_by` and `ledger_path` next to `dry_run`. The plan's signature `render_report(run_dirs, *, dry_run=False)` still works; the extra arguments exist because the plan names the gold manifest's `authorship_label` and the suite's `drafted_by` as inputs without saying how they reach a function that takes only run directories, and the ledger path must be injectable for the ledger-driven test.
- In the Task 1 commit `dry_run` was accepted but inert; Task 2 implemented it.
- Ruff note: the first lint pass ran from the repository root and `--fix` re-sorted the test imports against the repo convention; the Task 3 RED commit restored the blank line between `pytest` and `wsi_ai` (lint runs from `src/ai`).

**Total deviations:** 0 auto-fixed. **Impact:** none on scope; all artefacts and test names of the plan exist.

## Issues Encountered

None.

## Known Stubs

None. No placeholder text, hardcoded empty value or unwired data source in the created files.

## Threat Flags

None. The only new surface is a read-only JSON-to-text transform; the threat register items T-17-38-01..04 are mitigated by `check_publishable`, `scan_published`, `comparison_wording`-only sentences with the mandatory limitations, and the validated R3-P carve-out.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 17-39 can register `report --run/--dev-run/--publish` on `render_report`, `check_publishable` and `scan_published` using the run-directory contract above.
- 17-47 renders and publishes the real report; the generator has only been proven on synthetic run JSON.
- Producer plans (17-11, 17-23, 17-27, 17-28, 17-35) must write metric envelopes and manifest extras in the shapes listed under Decisions Made; a producer that omits a field gets a `ReportError` naming it, not a silent gap.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-26*

## Self-Check: PASSED

- FOUND: `src/ai/wsi_ai/evaluation/report.py`, `src/ai/tests/test_eval_report.py`
- FOUND commits: `c832ed4`, `0bf6f53`, `f45c407`, `df2fcc8`, `e1e2706`
- Plan-level verification re-run: 42 passed (report tests plus import guard); consumer tests 17 passed and 5 passed
