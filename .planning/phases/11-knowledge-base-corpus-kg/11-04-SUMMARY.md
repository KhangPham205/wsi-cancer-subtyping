---
phase: 11-knowledge-base-corpus-kg
plan: 04
subsystem: knowledge-registry
tags: [registry, sources-1.0, pydantic, licence-rules, lock-file, review-records, fixture-policy]

requires:
  - phase: 11-knowledge-base-corpus-kg (11-03)
    provides: "errors.RegistryIssue / RegistryError and _yaml.load_strict"
provides:
  - "wsi_ai.knowledge.registry: sources/1.0 and sources-lock/1.0 models, validate_registry (V1-V15, 33 issue codes), load_registry, Registry, SnapshotEntry, load_review_record"
  - "R-32 fixture policy: FIXTURE_SOURCE_PREFIXES, is_fixture_source, synthetic_corpus_allowed (single WSI_ALLOW_SYNTHETIC_CORPUS=1 switch)"
  - "LICENCE_CLASS_MAX, LICENCE_ATTRIBUTION_REQUIRED, AI_APPROVER_DENYLIST, is_denylisted_url, citation_template_valid, render_citation"
  - "Valid test knowledge tree src/ai/tests/fixtures/knowledge/registries/valid/** (4 active + 1 excluded source, lock, CHANGELOG, 4 review records)"
affects: [11-05 guards, 11-11 sources CLI, 11-18 payload, 11-index build, phase-12 retrieval, phase-13 attribution, phase-14 api, phase-15, phase-17]

actuals:
  tokens: 22875
  tasks: 3
  commits: 6

tech-stack:
  added: []
  patterns:
    - "Validator returns sorted RegistryIssue(code, source_id, JSON-pointer detail); loader raises RegistryError; details never echo values"
    - "Each rule test mutates a tmp copy of one valid fixture tree and asserts the exact issue-code set"
    - "Lock pins merged into frozen entries through a pydantic PrivateAttr, so sources.yaml cannot carry a pin key"

key-files:
  created:
    - src/ai/wsi_ai/knowledge/registry.py
    - src/ai/tests/test_knowledge_registry.py
    - src/ai/tests/fixtures/knowledge/registries/valid/sources.yaml
    - src/ai/tests/fixtures/knowledge/registries/valid/sources.lock.yaml
    - src/ai/tests/fixtures/knowledge/registries/valid/CHANGELOG.md
    - src/ai/tests/fixtures/knowledge/registries/valid/reviews/test_nci_page.md
    - src/ai/tests/fixtures/knowledge/registries/valid/reviews/test_pmc_article.md
    - src/ai/tests/fixtures/knowledge/registries/valid/reviews/test_cdc_manual.md
    - src/ai/tests/fixtures/knowledge/registries/valid/reviews/firstparty_test_note.md
  modified: []

key-decisions:
  - "SourceEntry.repo_file (^firstparty/[a-z0-9_.-]+\\.md$) added as a D-10 completion; non-null iff first-party (V8)"
  - "D-12 completions: efetch needs identifiers.pmcid; review.record must be reviews/<id>.md; pin.method must equal acquisition; raw_file a basename; pinned_at UTC; lock schema failures are lock_invalid; missing lock = no pins; V11 also covers non_commercial_use.confirmed_by"
  - "Lock pins are cross-checked (V12) only when every entry id passes V1, so one broken id reports exactly its V1 code"
  - "A fixture-prefix/flag mismatch reports only fixture_flag_mismatch; fixture_in_production fires only for consistent fixtures without allow_fixtures"
  - "Citation templates require a strftime spec on {retrieved_at} (D-10 wording); bare {retrieved_at} is citation_template_invalid"
  - "Registry.get returns None for an unknown id; snapshot_entry raises KeyError for unknown and RegistryError(pin_missing) for unpinned"

patterns-established:
  - "Registry rule tests: one valid tree, one mutation per test_rule[<code>] case, exact code-set assertion"

requirements-completed: [KB-01]

coverage:
  - id: D1
    description: "sources/1.0 pydantic models (extra=forbid, frozen) with strict YAML load and lock merge into a frozen Registry"
    requirement: KB-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_registry.py#test_load_registry_merges_lock_and_get"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_registry.py#test_valid_fixture_registry_zero_issues"
        status: pass
    human_judgment: false
  - id: D2
    description: "validate_registry reports each of the 33 D-12 issue codes with its own failing case (69 test_rule cases)"
    requirement: KB-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_registry.py#test_rule"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_registry.py#test_every_issue_code_has_a_rule_case"
        status: pass
    human_judgment: false
  - id: D3
    description: "Licence class maximum table and attribution requirements (D-12 V5)"
    requirement: KB-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_registry.py#test_licence_class_max_table"
        status: pass
    human_judgment: false
  - id: D4
    description: "R-32 fixture policy helpers with no bypass parameter"
    requirement: KB-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_registry.py#test_is_fixture_source_prefixes_and_flags"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_registry.py#test_synthetic_switch_only_env_value_1"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_registry.py#test_fixture_helpers_have_no_bypass_parameter"
        status: pass
    human_judgment: false
  - id: D5
    description: "SnapshotEntry covers the Phase 13 D-45 attribution fields and requires a pin"
    requirement: KB-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_registry.py#test_snapshot_entry_fields_cover_phase13_resolver"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_registry.py#test_snapshot_entry_requires_pin"
        status: pass
    human_judgment: false
  - id: D6
    description: "KB-01 empty edge: empty sources list, missing registry file, single excluded entry"
    requirement: KB-01
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_registry.py#test_empty_registry_rejected"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_registry.py#test_missing_registry_file"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_registry.py#test_single_excluded_entry_valid"
        status: pass
    human_judgment: false

commits: 6
plan_head_before: 8b390188b8f2c97815e39d4d23a86c0e7b61995c
plan_head_after: 83aae420f76f850fd43f4b5e684124c1bcf3a72e

duration: 14min
completed: 2026-10-18
status: complete
---

# Phase 11 Plan 04: sources/1.0 Registry Summary

**`sources/1.0` registry: frozen pydantic models, strict YAML and lock merge, all 33 D-12 V1–V15 issue codes, licence-class ceilings, the R-32 single-switch fixture policy and the D-36 `SnapshotEntry` API, pinned by 107 tests over a fictional four-source fixture tree.**

## Performance

- **Duration:** 14 min
- **Started:** 2026-10-18T12:19:36Z
- **Completed:** 2026-10-18T12:34:04Z
- **Tasks:** 3
- **Files modified:** 9 (all created)

## Accomplishments

- `registry.py` (API-safe: stdlib, pydantic, PyYAML through `_yaml`) defines every model the plan names: `RegistryFile`, `SourceEntry`, `SourceFlags`, `Licence`, `Permissions`, `Attribution`, `SectionRule`, `ExcludedSectionRule`, `HtmlOptions`, `HeadingRule`, `ApiOptions`, `Review`, `SecondApproval`, `Refetch`, `Exclusion`, `LockFile`, `Pin`, `ReviewRecord`, `SnapshotEntry`, plus `Identifiers`, `ApiTerm`, `NonCommercialUse`.
- `validate_registry(knowledge_dir, *, allow_fixtures=False)` returns a sorted list of `RegistryIssue` covering V1–V15. Details are JSON pointers or file labels and never contain values (`test_issues_never_echo_values`).
- `load_registry` merges lock pins into frozen entries (`entry.pin`), exposes `.knowledge_dir/.file/.lock/.entries/.labels/.get/.active/.pin/.snapshot_entry`, and raises `RegistryError(issues)` on any issue.
- `LICENCE_CLASS_MAX` covers all ten `LICENCE_IDS`, with the D-12 V5 cells pinned. MIT is accepted only for first-party sources and the synthetic licence only for fixture sources.
- `FIXTURE_SOURCE_PREFIXES`, `is_fixture_source` and `synthetic_corpus_allowed(environ=None)`: only `"1"` opens the switch, and neither function takes a bypass parameter.
- `SnapshotEntry` is the `SourceEntry` without section rules, format options, review, refetch and notes, plus `source_sha256`, `retrieved_at` and `fetch`. Its field set is pinned exactly in the test.

## Task Commits

1. **Task 1: Registry tracer (models, strict load, lock merge, V1/V3/V15, fixture tree)**: `71071bc` (feat). The tracer gate re-ran `<verify>`, which passed, before expanding.
2. **Task 2: Licence, permission, attribution, denylist, first-party, AI-approver and VN-host rules, plus the R-32 helpers**: `7052d02` (test, RED), `ecdc458` (feat, GREEN)
3. **Task 3: Section rules, format options, lock rules, review records, active requirements, CHANGELOG and Snapshot API**: `16a86ad` (test, RED, including the four review records), `dc48015` (feat, GREEN)
4. **Docstring of the D-12 completions**: `83aae42` (docs)

**Plan metadata:** the final docs commit (SUMMARY, STATE, ROADMAP, REQUIREMENTS)

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/registry.py`: models, rules, loader, `Registry`, `SnapshotEntry`, fixture helpers, citation render
- `src/ai/tests/test_knowledge_registry.py`: 69 `test_rule` cases (all 33 codes) plus the loader, licence table, fixture, review-record, snapshot and citation tests
- `src/ai/tests/fixtures/knowledge/registries/valid/{sources.yaml, sources.lock.yaml, CHANGELOG.md, reviews/*.md}`: the fictional valid tree (approvers "Test Curator" and "Test Supervisor"; no source text)

## Decisions Made

See `key-decisions` in the frontmatter. All of them fill gaps in D-10/D-12 and are recorded in the module docstring.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Test helper `Tree.set_review` became a no-op when the review file is absent**
- **Found during:** Task 2 (RED)
- **Issue:** the Task 2 `q_c_unconfirmed` case updates a review record's `licence_id`, but the review records are Task 3 files.
- **Fix:** `set_review` skips missing records. Once Task 3 added the records, the case also exercised the review match.
- **Files modified:** src/ai/tests/test_knowledge_registry.py
- **Commit:** 7052d02

**2. [Process] Root-pin guard ran late on the first edits and commit**
- **Found during:** Task 1
- **Issue:** the first Write calls ran before the `<project_root_pin>` script. `git rev-parse --show-toplevel` had already been checked and matched the pinned root. The extracted guard script for commit `71071bc` was truncated (a shell syntax error) and did not run.
- **Fix:** the guard was re-extracted and passed (`PIN_OK`) right after `71071bc`. It then ran before every later commit. The repository root never changed.
- **Commit:** n/a

---

**Total deviations:** 1 auto-fixed (test-ordering, Rule 3) and 1 process note.
**Impact on plan:** none on the delivered behaviour.

## Issues Encountered

- `ruff format` defaults to 88 columns when run without a config under `src/ai/`. The two files were reformatted at `--line-length 100`, matching `src/backend/pyproject.toml` and the existing code. Lint runs from the repo root, matching the import-sort convention of the existing tests.

## User Setup Required

None. No external service configuration is required.

## Next Phase Readiness

- 11-05 (guards G1–G4; 300-character rule) can import `load_registry` and `SourceEntry.repo_file`. 11-11 (`sources` CLI: `validate`/`pin`) can use `validate_registry`, `LockFile`/`Pin` and `LOCK_FILE`. 11-18 must pin `SECTION_TOPICS == payload.TOPICS` and can use `render_citation`.
- The real `knowledge/` tree does not exist yet; the D-16 content lands in a later plan.

## Self-Check: PASSED

- All 9 key-files.created exist on disk.
- Commits 71071bc, 7052d02, ecdc458, 16a86ad, dc48015 and 83aae42 are ancestors of HEAD.
- Acceptance: `grep -c "^def validate_registry\|^def load_registry"` prints 2; `FIXTURE_SOURCE_PREFIXES = ("synthetic_", "evalfixture_")` appears once; `synthetic_corpus_allowed(environ: Mapping[str, str] | None = None)` has no boolean parameter; `-k test_rule` gives 69 passed (at least 33 required); the `class SnapshotEntry|class Registry` grep prints 2.
- Verification: `pytest -q tests/test_knowledge_registry.py` gives 107 passed; the full `src/ai` suite gives 1543 passed and 14 skipped.
