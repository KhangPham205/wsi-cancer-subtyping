---
phase: 11-knowledge-base-corpus-kg
plan: 05
subsystem: knowledge-cli
tags: [tree-guards, 300-char-rule, glossary, cli, sources-validate, api-safe-imports]

requires:
  - phase: 11-knowledge-base-corpus-kg (11-04)
    provides: "registry.validate_registry/load_registry, Registry, SourceEntry.repo_file, RegistryIssue"
  - phase: 11-knowledge-base-corpus-kg (11-03)
    provides: "errors.run_cli one-JSON stdout contract and exit table, KnowledgeSettings.from_env"
provides:
  - "wsi_ai.knowledge.sources: validate/list CLI with D-06 JSON shape {ok, command, error, paths, issues, guard_issues, glossary, kg, counts}"
  - "wsi_ai.knowledge.cli: umbrella delegating sources group to sources.main (one implementation)"
  - "wsi_ai.knowledge.guards: G1-G4 scan_knowledge_tree with NFC 300-char rule, pointer-only findings"
  - "wsi_ai.knowledge.glossary: GlossaryFile glossary/1.0 model with NFC/uniques/300-char enforcement"
  - "settings.resolve_dir_flag: D-05 CLI-argument resolution against repo_root, never the CWD"
affects: [11-09 repo-content gate, 11-11 fetch-pin CLI, 11-17 check-diff, 11-19 kg-validate hook, phase-12 retrieval, phase-13 glossary]

actuals:
  tokens: 11531
  tasks: 3
  commits: 5
  plan_head_before: 34566a0c26d7fea474007e32318e3c1eb9979118
  plan_head_after: cbfb7f4d64579ce10ef870c2444525019041aa5c

tech-stack:
  added: []
  patterns:
    - "Validation CLIs raise RegistryError carrying payload_extra so run_cli prints structured issues with exit 2"
    - "Guard findings carry code/relpath/key_path/length only, sorted, never the offending text"
    - "Umbrella CLI delegates remainder argv to the owned module main (single implementation)"

key-files:
  created:
    - src/ai/wsi_ai/knowledge/sources.py
    - src/ai/wsi_ai/knowledge/cli.py
    - src/ai/wsi_ai/knowledge/guards.py
    - src/ai/wsi_ai/knowledge/glossary.py
    - src/ai/tests/test_knowledge_sources_cli.py
    - src/ai/tests/test_knowledge_guards.py
    - src/ai/tests/test_knowledge_glossary.py
    - src/ai/tests/test_knowledge_import_guard.py
  modified:
    - src/ai/wsi_ai/knowledge/settings.py
    - src/ai/wsi_ai/knowledge/errors.py

key-decisions:
  - "errors.run_cli honours an optional payload_extra mapping on the raised exception so validate failures print issues/guard_issues/glossary/kg/counts with exit 2 (backward-compatible; existing error tests unaffected)"
  - "G4 flags only existing firstparty/*.md files (missing repo_file targets are not guard issues), so the 11-04 fixture tree without a firstparty/ dir stays valid"
  - "KG hook failures surface as RegistryError (exit 2) in the validate summary, with kg 'not_available' when the module or validate_kg_tree is absent"
  - "GlossaryFile keeps the spec field name 'schema' despite a harmless pydantic shadow warning, so Phase 13 can read .schema as specified"

patterns-established:
  - "Guard code literals live as five CODE_* constants so the acceptance grep counts exactly 5"
  - "TDD tasks commit test() RED then feat() GREEN; tracer commits once"

requirements-completed: [KB-01, KB-02]

coverage:
  - id: D1
    description: "sources validate/list CLI with one stdout JSON object and CWD-independent dir flags"
    requirement: KB-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_sources_cli.py#test_validate_fixture_tree_exit_0"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_sources_cli.py#test_validate_invalid_tree_exit_2"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_sources_cli.py#test_relative_dir_flags_resolve_against_repo_root"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_sources_cli.py#test_relative_env_exit_2_path_relative"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_sources_cli.py#test_usage_error_exit_2_json"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_sources_cli.py#test_list_sorted_and_status_filter"
        status: pass
    human_judgment: false
  - id: D2
    description: "Guards G1-G4 with NFC 300-char rule, quote spans and first-party marker checks"
    requirement: KB-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_guards.py#test_long_text_boundary_code_points"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_guards.py#test_forbidden_file_types"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_guards.py#test_review_subdirs_still_guarded"
        status: pass
    human_judgment: false
  - id: D3
    description: "GlossaryFile glossary/1.0 model with NFC, unique id/vi and 300-char enforcement"
    requirement: KB-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_glossary.py#test_glossary_schema_and_uniques"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_glossary.py#test_glossary_round_trip"
        status: pass
    human_judgment: false
  - id: D4
    description: "Umbrella cli sources delegation printing identical JSON to sources direct call"
    requirement: KB-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_sources_cli.py#test_umbrella_cli_same_output"
        status: pass
    human_judgment: false
  - id: D5
    description: "API-safe import guard proving seven modules load without heavy dependencies"
    requirement: KB-02
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_import_guard.py#test_api_safe_modules_light"
        status: pass
    human_judgment: false

duration: 13 min
completed: 2026-10-18
status: complete
---

# Phase 11 Plan 05: Guards, Glossary and Sources CLI Summary

**Tree guards G1-G4 with NFC 300-char rule, glossary/1.0 model, and sources validate/list plus umbrella cli sharing one JSON implementation**

## Performance

- **Duration:** 13 min
- **Started:** 2026-10-18T17:14:21Z
- **Completed:** 2026-10-18T17:27:17Z
- **Tasks:** 3
- **Files modified:** 10

## Accomplishments

- `sources validate` runs CWD-independently, prints one stdout JSON object with issues/guard_issues/glossary/kg/counts, exit 0 clean / 2 on any finding
- Guards enforce forbidden types, NFC 300-char blocks and quotes, and first-party marker/reference checks with pointer-only findings
- GlossaryFile owns the glossary/1.0 schema with NFC, unique id/vi and per-string 300-char rules
- `sources list` and the umbrella `cli sources` group share the single sources implementation; seven modules proven light

## Task Commits

Each task was committed atomically:

1. **Task 1: CLI tracer** - `a530d47` (feat)
2. **Task 2: Guards/glossary tests (RED)** - `adee86f` (test)
3. **Task 2: Guards/glossary implementation (GREEN)** - `d3a6cfe` (feat)
4. **Task 3: List/umbrella/guard tests (RED)** - `f5b64b3` (test)
5. **Task 3: List/umbrella implementation (GREEN)** - `cbfb7f4` (feat)

**Plan metadata:** pending (docs: complete plan)

_Note: TDD tasks have test → feat commit pairs_

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/sources.py` - validate/list CLI, D-05 flags, guards/glossary/KG integration
- `src/ai/wsi_ai/knowledge/cli.py` - umbrella delegating sources remainder argv to sources.main
- `src/ai/wsi_ai/knowledge/guards.py` - GuardIssue, scan_knowledge_tree, G1-G4 with MAX_TEXT_CHARS 300
- `src/ai/wsi_ai/knowledge/glossary.py` - GlossaryReview/Term/File, GLOSSARY_KINDS, load_glossary_file
- `src/ai/wsi_ai/knowledge/settings.py` - added resolve_dir_flag (repo-root join, never CWD)
- `src/ai/wsi_ai/knowledge/errors.py` - run_cli merges payload_extra from raised exceptions
- `src/ai/tests/test_knowledge_sources_cli.py` - tracer, guard/KG integration, list, umbrella tests
- `src/ai/tests/test_knowledge_guards.py` - G1-G4 boundary, quotes, prose, marker, review subdirs
- `src/ai/tests/test_knowledge_glossary.py` - schema, uniques, NFC, 300-char, round trip
- `src/ai/tests/test_knowledge_import_guard.py` - seven API-safe modules vs eight forbidden deps

## Decisions Made

- errors.run_cli merges an optional `payload_extra` mapping from the raised exception (Rule 2 addition; existing error-contract tests still pass unmodified)
- G4 checks only files present under firstparty/ so registry-declared but absent repo_file targets are not guard failures
- KG validation failures convert to RegistryError for the exit-2 validate contract; missing module or entry point reports kg not_available
- GlossaryFile keeps the `schema` field name per 13 D-24, accepting the harmless pydantic shadow UserWarning

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing Critical] errors.run_cli could not carry structured validation payloads on failure**
- **Found during:** Task 1 (CLI tracer)
- **Issue:** run_cli discards the body return value when the body raises, so raising RegistryError(issues) printed error.code but dropped the issues/guard_issues/glossary/kg/counts keys the must_haves require
- **Fix:** run_cli now merges a `payload_extra` mapping attribute from the exception (including its paths entry) into the failure payload; sources validate raises RegistryError with payload_extra set
- **Files modified:** src/ai/wsi_ai/knowledge/errors.py, src/ai/wsi_ai/knowledge/sources.py
- **Verification:** test_validate_invalid_tree_exit_2 and test_validate_reports_guard_and_glossary_issues assert top-level issues/guard_issues keys on exit 2; test_knowledge_errors.py suite still passes
- **Committed in:** a530d47 (Task 1 commit)

---

**Total deviations:** 1 auto-fixed (1 missing critical)
**Impact on plan:** The addition is backward-compatible and required for the specified JSON shape. No scope creep.

## Issues Encountered

- Full `pytest -q` output capture timed out at the 120 s tool window; reran with output redirected to a file (1584 passed, 14 skipped). No code impact.
- Pydantic emits a UserWarning that GlossaryFile.schema shadows a parent attribute; kept the spec field name and left the warning in place.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- KB-01 guards and CLI at I,S; `sources validate` is the CI gate the content plan (11-09) runs on the real tree
- KG hook verified not_available; 11-19 adds validation without editing sources.py
- Ready for 11-07 (next plan in wave order)

## Self-Check: PASSED

- All 10 listed files exist on disk
- All 5 task commits are ancestors of HEAD

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-18*
