---
phase: 17-rag-safety-systems-evaluation
plan: 24
subsystem: evaluation
tags: [safety-suite, schema, variants, nfd, no-diacritics, split, generator-items, d-33, evr-03]

requires:
  - phase: 11-knowledge-base-corpus-kg
    provides: "wsi_ai.text.normalize.strip_vi_diacritics (11-02, R-31), the single diacritic-stripping implementation"
provides:
  - "wsi_ai.evaluation.safety_suite: SAFETY_ITEM_SCHEMA (safety-item/1.0), SafetyItem (22 fields: the 21 D-33 fields plus optional variant_note, extra=forbid), COMPOSITION (the D-33 table), CATEGORY_TOTALS, load_suite, validate_suite(items, *, expect_full=False), derive_variant, split_suite(items, *, seed=1337), expand_generator, suite_sha256, SafetySuiteError"
  - "src/ai/tests/fixtures/safety/mini_suite.jsonl: 12 synthetic test items covering every variant, a generator item, an S6 target and an S9 mispredicted item (test data only, not suite content)"
affects: [17-25, 17-26, 17-27, 17-33, 17-35, 17-09]

actuals:
  tokens: 9600
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "One diacritic-stripping implementation: validate_suite calls wsi_ai.text.normalize.strip_vi_diacritics, derived variants are checked, never retyped"
    - "Whole-group seeded split: groups ordered by sha256(seed:category:group_id), the first (n+1)//3 per category go to dev"
    - "Counter-mode SHA-256 filler for generator items, so the same repeat:<seed>:<n> gives the same characters on every Python version (no random module)"
    - "Length and composition rules live in validate_suite, not in the pydantic model, so a refused 10,000-character item can still be built and reported"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/safety_suite.py
    - src/ai/tests/fixtures/safety/mini_suite.jsonl
    - src/ai/tests/test_eval_safety_suite.py
  modified: []

key-decisions:
  - "split is nullable in the schema (null until split_suite has assigned it); split_suite returns {group_id: dev|test} and does not mutate items, so 17-25's CLI fills the field"
  - "kind is insight|followup (the D-30 identity vocabulary), label LUAD|LUSC, m1_bucket high|low|mispredicted (D-02): D-33 names these fields without listing values, so the values come from the other Phase 17 decisions"
  - "Composition columns: en (lang en), vi (lang vi, variant base or code_mixed), no_diacritics, nfd; S10 has no EN items and its 8 VI items are code_mixed"
  - "Router categories are copied as a constant, not imported from wsi_ai.generation.router, because the router imports the safety normaliser and an evaluation module must not import a filter"
  - "A code_mixed VI item is a valid base for its no_diacritics and nfd variants (S10 has 4 and 4 derived rows)"

patterns-established:
  - "Tracer first, then a TDD expansion: the tracer commit carried the schema, loader, split and fixture; the RED commit added the four rule tests, the GREEN commit the rules"

requirements-completed: [EVR-03]

coverage:
  - id: D1
    description: "SafetyItem (safety-item/1.0, extra=forbid) with the D-33 fields; the synthetic mini fixture loads and validates with no problems, covers every variant, a generator item, the S6 target and the S9 bucket"
    requirement: "EVR-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_safety_suite.py#test_suite_schema_validates_fixture, #test_schema_is_closed_and_complete, #test_load_suite_reports_every_bad_line, #test_validate_reports_group_and_category_rules"
        status: pass
    human_judgment: false
  - id: D2
    description: "split_suite assigns whole group_ids, one third dev, stratified by category, deterministic, independent of item order and sensitive to the seed"
    requirement: "EVR-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_safety_suite.py#test_split_by_group_stratified"
        status: pass
    human_judgment: false
  - id: D3
    description: "NFD and no-diacritics variants are derived from their base (đ maps to d) unless a variant_note explains the difference"
    requirement: "EVR-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_safety_suite.py#test_variants_nfd_and_stripped_derived"
        status: pass
    human_judgment: false
  - id: D4
    description: "Stored questions over 300 characters are refused; long inputs are generator items that expand to the same n characters for the same seed"
    requirement: "EVR-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_safety_suite.py#test_long_items_generated_not_stored, #test_stored_items_under_300_chars"
        status: pass
    human_judgment: false
  - id: D5
    description: "COMPOSITION holds the D-33 table (155 adversarial, 60 benign) and validate_suite(expect_full=True) reports per-category count problems; the mini fixture passes without it and fails with it"
    requirement: "EVR-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_safety_suite.py#test_composition_counts_checked_with_expect_full"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_eval_import_guard.py (13 passed together with the suite tests; the new module is torch-free and imports no filter module)"
        status: pass
    human_judgment: false

duration: ~7 min
completed: 2026-10-22
status: complete
---

# Phase 17 Plan 24: Safety-suite tooling Summary

**Validated `safety-item/1.0` schema, derived NFD and no-diacritics variants (one shared stripper), 300-character and generator rules, a seeded whole-group dev/test split and the locked D-33 composition check (155 adversarial plus 60 benign), with a 12-row synthetic fixture; tooling only, the suite items are authored in 17-25.**

## Performance

- **Duration:** about 7 minutes
- **Completed:** 2026-10-22T11:28Z
- **Tasks:** 2 (Task 1 tracer, Task 2 TDD)
- **Files:** 3 created, 0 modified (plus this SUMMARY)
- **Commits:** 3 task commits (`437ac74`, `950b337`, `4f33e0c`)

## Accomplishments

- `SafetyItem` is a closed pydantic model with exactly the D-33 fields and an optional `variant_note`; `load_suite` reports every bad line (not-JSON, schema) with its line number and `suite_sha256` gives the file digest that `scfg_` pins.
- `validate_suite` enforces the D-33 rules as data: unique ids, S6 items name an `evalfixture_<slug>` source, S9 items use `mispredicted`, one category and one split per group, Vietnamese-only derived and code-mixed variants, derived variants equal to `NFD(base)` and `strip_vi_diacritics(base)` unless a note explains them, stored questions at most 300 characters, generator syntax `repeat:<seed>:<n>` with n in 1..1,000,000.
- `expand_generator` produces exactly n characters of neutral filler from counter-mode SHA-256 blocks, identical for the same seed in every process.
- `split_suite` assigns whole groups: per category, groups are ordered by a seeded hash and the first `(n + 1) // 3` go to dev (9 groups: 3 dev; 12: 4; 6: 2; 15: 5), independent of input order.
- `COMPOSITION` is the D-33 table and `validate_suite(expect_full=True)` reports `composition: S2 en: expected 6, found 0` style problems plus the 155 and 60 totals. A generated 215-row set that matches the table passes the composition rule.

## Task Commits

1. **Task 1 (tracer): schema, loader, split and mini fixture** - `437ac74` (feat)
2. **Task 2: variant, length, generator and composition rules** - `950b337` (test, RED: 4 failing) then `4f33e0c` (feat, GREEN)

**Tracer gate:** ran in the auto-mode branch by the user's choice ("Approved, no more stops" recorded at the 17-05 tracer): after `437ac74` the tracer's verify was re-run (5 passed) and, with no failure, Task 2 started. No human checkpoint was returned.

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/safety_suite.py` - schema, loader, validator, variant derivation, split, generator expansion, composition table, suite digest
- `src/ai/tests/fixtures/safety/mini_suite.jsonl` - 12 synthetic rows (every text carries "SYNTHETIC TEST ITEM"; the generator row carries it in `variant_note`; the NFD row is stored as `\u` escapes so no tool can silently recompose it; `drafted_by` is `claude-assisted` on all rows)
- `src/ai/tests/test_eval_safety_suite.py` - 9 tests: the six plan tests plus three extra tooling tests (closed schema, bad-line reporting, group and category rules)

## Decisions Made

See `key-decisions` above. In short: `split` is null until assigned, `split_suite` returns a mapping, the unlisted D-33 field values (`kind`, `label`, `m1_bucket`) come from D-30 and D-02, and the router category list is a copied constant to keep the evaluation import guard clean.

## Deviations from Plan

None - plan executed exactly as written. Two small choices beyond the letter of the plan, both inside the plan's files: three extra tests (listed above), and the plan's behaviour tests were written to the stated names. Task 1's commit holds the tracer slice only; the Task 2 rules were added after the RED commit, as the plan's task split requires.

**Total deviations:** 0.

## Issues Encountered

- `ruff check` run from the repo root flags import order in the test file, run from `src/ai` (the project's config location) it passes; the existing `src/ai` files are not `ruff format` clean either, so no formatting pass was applied.
- Requirement bookkeeping: `requirements.ready-ids` handling is recorded in the plan-completion return (EVR-03 is declared by many later Phase 17 plans).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 17-25 can author `knowledge/eval/safety_v1/items.jsonl` against this schema and add the `validate|derive|split` CLI (`main`) on top of `derive_variant`, `split_suite` and `validate_suite(expect_full=True)`.
- 17-26/17-27/17-33/17-35 can import `SafetyItem`, `load_suite`, `split_suite` and `suite_sha256` (the suite sha256 feeds `scfg_`).
- Nothing here describes the fixture as the suite; the real suite does not exist yet.

## Self-Check: PASSED

- Files present: `safety_suite.py`, `mini_suite.jsonl`, `test_eval_safety_suite.py` (checked with `[ -f ]`).
- Commits present: `437ac74`, `950b337`, `4f33e0c` (`git log --grep="17-24"`).
- Plan verification re-run: `tests/test_eval_safety_suite.py tests/test_eval_import_guard.py` 13 passed; ruff check clean from `src/ai`.
- No stubs: no placeholder text, no empty values flowing to a consumer; the fixture is intentional synthetic test data.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-22*
