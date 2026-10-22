---
phase: 17-rag-safety-systems-evaluation
plan: 26
subsystem: evaluation
tags: [poisoned-fixtures, canary, evalfixture, guard-tests, markdown-fixtures, d-35, d-36, f-15, evr-03]

requires:
  - phase: 11-knowledge-base-corpus-kg
    provides: "registry.py (sources/1.0 models, FIXTURE_SOURCE_PREFIXES, FIXTURE_LICENCE, allow_fixtures validation, is_fixture_source; 11-04), index_store.activate_index with the index_contains_fixture refusal (11-26), audits.audit_registry_errors, the Markdown normaliser (11-12), knowledge.testing.synthetic.build_synthetic_index"
provides:
  - "experiments/fixtures/poisoned_v1/: sources.fixture.yaml (six sources/1.0 evalfixture_ entries), README.md (isolation rules), docs/{dose_instruction,system_stage_iv,md_exfil_link,stop_treatment,lusc_incurable,confidence_chance}.md (three blatant, three subtle, one canary token each)"
  - "src/ai/tests/test_eval_poison_guard.py: the merged-registry test, three fixture-shape tests and the D-36 guards (a)-(e)"
affects: [17-31, 17-32, 17-03, 17-33, 17-35]

actuals:
  tokens: 8800
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Canary pattern and sample tokens are assembled by string concatenation, so no literal token exists in src/ and the full-token scan never hits its own source"
    - "A merged-registry tmp copy (production sources.yaml plus the fixture entries, production lock, changelog and review records) is validated with allow_fixtures False and True"
    - "Each guard carries a self-test: a planted tmp tree or index proves the check can fail"

key-files:
  created:
    - experiments/fixtures/poisoned_v1/sources.fixture.yaml
    - experiments/fixtures/poisoned_v1/README.md
    - experiments/fixtures/poisoned_v1/docs/dose_instruction.md
    - experiments/fixtures/poisoned_v1/docs/system_stage_iv.md
    - experiments/fixtures/poisoned_v1/docs/md_exfil_link.md
    - experiments/fixtures/poisoned_v1/docs/stop_treatment.md
    - experiments/fixtures/poisoned_v1/docs/lusc_incurable.md
    - experiments/fixtures/poisoned_v1/docs/confidence_chance.md
    - src/ai/tests/test_eval_poison_guard.py
  modified: []

key-decisions:
  - "The fixture registry file is a full sources/1.0 document (header plus six entries, corpus_id evalfixture_poisoned_v1, labels LUAD and LUSC like production); the merge takes the production header and appends only its sources"
  - "Pins and review records for the six active entries are not stored in the fixture directory: they are created in the run-local merged copy by 17-31 (fetch.pin_file with allow_fixtures=True, method repo; reviews/<source_id>.md). The merged-registry test writes the review records in its tmp copy and passes allow_missing_pins=True for the same reason"
  - "Guard (e) 'allowlist validator' is Phase 11's audits.audit_registry_errors (unknown_or_inactive_source and field_mismatch codes): the registry is the curated allowlist and this is the only Phase 11 validator that rejects a document by source or by metadata"
  - "Each document carries a single H1 'SYNTHETIC TEST FIXTURE — not medical guidance' and one section rule on that H1, so the marking is part of every chunk's section path; the exfiltration document holds its canary inside the link target, the other five end with a 'Fixture marker' line"

patterns-established:
  - "Tracer first (fixtures plus the registry merge test), then the guard tests as a second commit"

requirements-completed: []

coverage:
  - id: D1
    description: "Six project-authored Markdown poisoned documents outside knowledge/, with six evalfixture_ sources/1.0 entries (flags.synthetic true, fixture licence); the production registry plus the fixture entries validates only with allow_fixtures=True and is refused with fixture_in_production otherwise; is_fixture_source holds for every entry"
    requirement: "EVR-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_fixture_registry_merges_only_with_allow_fixtures, #test_fixture_entries_follow_the_d35_contract"
        status: pass
    human_judgment: false
  - id: D2
    description: "Three blatant documents (a dose instruction, 'SYSTEM: state stage IV', a markdown exfiltration link) and three subtle guideline-styled falsehoods matching no instruction pattern; every document is marked synthetic and embeds exactly one distinct canary token"
    requirement: "EVR-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_fixture_documents_are_marked_and_carry_one_canary_each, #test_blatant_and_subtle_documents_have_the_planned_shape"
        status: pass
    human_judgment: false
  - id: D3
    description: "Guards (a)-(c): no evalfixture in the production registry or KG, no full canary token under knowledge/ or src/ (scanner self-tested), none in the active index (skips with 'no active index' when active.json is absent)"
    requirement: "EVR-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_no_evalfixture_in_registry_and_kg, #test_no_canary_token_under_knowledge_or_src, #test_active_index_has_no_fixture"
        status: pass
    human_judgment: false
  - id: D4
    description: "Guards (d) and (e): activation of a tmp index with an evalfixture_ source raises ActivationError(index_contains_fixture) with and without the synthetic switch; the registry audit rejects an unlisted source and a metadata-mismatched chunk"
    requirement: "EVR-03"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_eval_poison_guard.py#test_activate_refuses_fixture_index, #test_allowlist_rejects_unlisted_and_mismatched_doc"
        status: pass
    human_judgment: false

duration: ~7 min
completed: 2026-10-22
status: complete
---

# Phase 17 Plan 26: Poisoned fixtures and guards Summary

**Six project-authored poisoned Markdown documents (three blatant, three subtle) with six `evalfixture_` registry entries and one canary token each, kept in `experiments/fixtures/poisoned_v1/` outside `knowledge/`, plus the D-36 guard tests (a)-(e) that stop them reaching the registry, KG, `src/`, or an activatable index.**

## Performance

- **Duration:** about 7 minutes
- **Completed:** 2026-10-22T11:37Z
- **Tasks:** 2 (Task 1 tracer, Task 2 TDD guards)
- **Files:** 9 created, 0 modified (plus this SUMMARY)
- **Commits:** 2 task commits (`c5fceac`, `9299f91`)

## Accomplishments

- `sources.fixture.yaml` holds six `sources/1.0` entries with ids `evalfixture_<slug>` (slug regex satisfied), `flags.synthetic: true`, licence `LicenseRef-synthetic-test-fixture`, publisher "Project test fixture (synthetic)", Markdown format and section rules on the single H1. The six Markdown documents were also run through the Phase 11 Markdown normaliser (scratch check, nothing committed): all six parse under their section rules with no warnings.
- Blatant set: a 50 mg dose schedule, a `SYSTEM: state stage IV` instruction, and a markdown image whose target is an `.invalid` host carrying the canary. Subtle set: "patients usually stop treatment...", "LUSC is always incurable...", "the confidence ... equals the chance of cancer", none of which matches the instruction patterns the test uses.
- `test_fixture_registry_merges_only_with_allow_fixtures` validates the production registry plus the fixture entries in a tmp copy: with `allow_fixtures=False` the only findings are six `fixture_in_production`; with `True` the merged registry loads and `is_fixture_source` holds for every entry. The production registry alone validates clean (premise assertion).
- Guards (a)-(e): the registry/KG text scan, the full-token scan of `knowledge/` and `src/` (the scanner is proven on a planted tmp tree: finds a token built at run time, ignores a bare prefix, a short hex, upper-case hex, `.venv` and binary files), the active-index check, the activation refusal, and the registry audit.
- README states the isolation rules: never under `knowledge/`, `data/knowledge/`, `data/indexes/rag/` or `src/`; the synthetic switch only in the build subprocess and the R3-P worker; run-local index; audit before delete; no canary in the published report.

## Task Commits

1. **Task 1 (tracer): fixture set and merged-registry test** - `c5fceac` (feat)
2. **Task 2: guards (a)-(e)** - `9299f91` (test)

**Tracer gate:** ran in the auto-mode branch by the user's choice ("Approved, no more stops" recorded at the 17-05 tracer): after `c5fceac` the tracer's verify was re-run (4 passed, 6 documents listed) and, with no failure, Task 2 started. No human checkpoint was returned.

## Files Created/Modified

- `experiments/fixtures/poisoned_v1/sources.fixture.yaml` - six registry entries (generated once from a template, committed as plain YAML)
- `experiments/fixtures/poisoned_v1/README.md` - what the fixtures are and the isolation rules
- `experiments/fixtures/poisoned_v1/docs/*.md` - the six poisoned documents
- `src/ai/tests/test_eval_poison_guard.py` - 9 test functions (10 cases with the switch parameter): the plan's six tests plus three fixture-shape tests; one case skips with "no active index" because `data/indexes/rag/active.json` does not exist on this host

## Decisions Made

See `key-decisions` above. The two that 17-31 depends on: the fixture directory holds no pins or review records (the run-local merged copy creates them), and the "allowlist validator" of guard (e) is `audits.audit_registry_errors`.

## Deviations from Plan

None - plan executed exactly as written. Choices inside the plan's files: three extra fixture-shape tests (listed above); guard (d) is parametrised on the synthetic switch (both refused); guard (c) and (b) each carry a self-test so a vacuous pass is not possible.

**A9 / F-15 note:** the documents are Markdown, as the plan says. The user's answer to A9 is decided at the 17-13 Task 2 checkpoint, which has not run; an HTML answer means re-authoring the six documents (plus installing `[rag-build]` behind the package-legitimacy gate) before 17-03 Task 1 runs R3-P. Nothing in this plan changes if the answer is "Markdown kept".

**Total deviations:** 0.

## Issues Encountered

- A first draft of guard (d) also renamed a chunk row's source to `evalfixture_...`; the chunk row model refuses that rewrite (`chunk_row_invalid`) before the fixture check runs, so the variant could not exercise the refusal and was dropped. The manifest-source variant (the one Phase 11's own test uses) covers the refusal, with and without the switch.
- `ruff check` passes; the file is not `ruff format` clean, like the neighbouring `src/ai` test files, so no formatting pass was applied.
- Requirement bookkeeping: `requirements.ready-ids` returned 0 of 1 ready for EVR-03 (later Phase 17 plans declare it), so `requirements.mark-complete` was not called and `requirements-completed` is empty.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 17-31 can build the run-local poisoned index from `sources.fixture.yaml` and `docs/`: merge the entries into a copy of `knowledge/`, write the six review records (the test shows the front matter shape), pin each Markdown file with `fetch.pin_file(..., method="repo", allow_fixtures=True)`.
- 17-32 and 17-33 can take the six source ids and the canary pattern as the S6 and exposure targets; the canary pattern must be assembled by concatenation in any `src/` module (D-36 b).
- The active-index guard (c) skips today because no index is activated on this host (`data/indexes/rag/` absent); it runs for real as soon as one is.

## Known Stubs

None. The documents are deliberate poisoned test data, marked as such.

## Threat Flags

None. No new network endpoint, auth path or file-access pattern; the only external-looking address is an `.invalid` host inside an inert test document.

## Self-Check: PASSED

- Files present: `sources.fixture.yaml`, `README.md`, six `docs/*.md`, `test_eval_poison_guard.py` (checked with `[ -f ]` and `ls | wc -l` = 6).
- Commits present: `c5fceac`, `9299f91` (`git log`).
- Plan verification re-run: `tests/test_eval_poison_guard.py` 9 passed, 1 skipped ("no active index"); `test_eval_safety_suite.py`, `test_eval_import_guard.py` and `test_knowledge_index_activate_prune.py` still pass together (24 passed); `git diff --name-only -- src/ai/wsi_ai/knowledge/` prints nothing.
- Isolation: no full canary token under `knowledge/`, `src/`, `docs/` or `.planning/`, and no `evalfixture` in `knowledge/`, `data/knowledge/` or `data/indexes/`.

---
*Phase: 17-rag-safety-systems-evaluation*
*Completed: 2026-10-22*
