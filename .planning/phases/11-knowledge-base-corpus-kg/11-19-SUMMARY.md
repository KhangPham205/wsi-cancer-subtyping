---
phase: 11-knowledge-base-corpus-kg
plan: 19
subsystem: knowledge-graph
tags: [knowledge-graph, kg-schema-1.0, quote-resolution, alias-collision, dag]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg (11-01)
    provides: "Q2=q2-evs decision (ncit_version is the EVS value, kg.py checks format only)"
  - phase: 11-knowledge-base-corpus-kg (11-04)
    provides: "Registry, AI_APPROVER_DENYLIST, fixture helpers and the valid fixture tree"
  - phase: 11-knowledge-base-corpus-kg (11-12)
    provides: "NormalizedDoc with exact full_text offsets that resolve_quote targets"
provides:
  - "kg-schema/1.0 models, validate_kg (D-31), validate_kg_tree and resolve_quote for 11-20 compile and 11-30 curation"
  - "Three two-node alias-collision fixtures reused by Phase 12 linking (12 D-12)"
affects: [11-20, 11-30, phase-12-retrieval, phase-17-evaluation]

# Actuals (#2632) — same estimateTokens scale as the plan's estimate (chars/4 over the realized diff)
actuals:
  tokens: 14979
  tasks: 3
  commits: 4
plan_head_before: e9e50f32dabfe3889d034fec7ca86af8789ca833
plan_head_after: 04ddea06885c7fd475a73b6461e237c94a248ad8

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "KgIssue subclasses RegistryIssue so quote/KG findings flow through errors.run_cli payload_extra and sources._issue_dicts with no sources.py edit"
    - "Collision keys via text.normalize alias_keys; one issue per node pair with first-match category (same_language, cross_language, stripped)"

key-files:
  created:
    - src/ai/wsi_ai/knowledge/kg.py
    - src/ai/wsi_ai/knowledge/quotes.py
    - src/ai/tests/test_knowledge_kg.py
    - src/ai/tests/test_knowledge_quotes.py
    - src/ai/tests/fixtures/knowledge/alias_collisions/per_language.kg.yaml
    - src/ai/tests/fixtures/knowledge/alias_collisions/cross_language.kg.yaml
    - src/ai/tests/fixtures/knowledge/alias_collisions/stripped_key.kg.yaml
  modified:
    - src/ai/tests/test_knowledge_sources_cli.py

key-decisions:
  - "KgIssue subclasses RegistryIssue (ref property aliases source_id) so validate_kg_tree output renders through the 11-05 sources hook untouched"
  - "quote errors carry RegistryIssue-shaped tuples, keeping quotes.py free of a kg import cycle"
  - "Task-label gate: production registries allow only tcga_nsclc_luad_lusc with labels == registry labels; registries holding fixture sources additionally allow synthetic_task with synthetic_a/synthetic_b"
  - "ncit_version checked against ^\\d{2}\\.\\d{2}[a-z]$ only (q2-evs); '26.08e' matches, nothing hard-coded"
  - "Orphan, triple, size and next_step-DAG checks count active edges only; self-loop and domain/range are structural over all edges"

patterns-established:
  - "KG test pattern: base_kg_dict() plus one mutation per rule, asserting the expected issue code is present"

requirements-completed: [KG-01, KG-02]

# Coverage metadata (#1602) — one entry per shipped deliverable
coverage:
  - id: D1
    description: "kg-schema/1.0 models, NODE_TYPES, ID_PREFIXES, RELATIONS and validate_kg with the full D-31 rule set (KG-01)"
    requirement: "KG-01"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_kg.py -k test_rule (12 passed)"
        status: pass
      - kind: unit
        ref: "tests/test_knowledge_kg.py (full file, part of src/ai suite exit 0)"
        status: pass
    human_judgment: false
  - id: D2
    description: "resolve_quote with exact-once semantics, QuoteSpan and the two KgValidationError subclasses (KG-02 evidence encoding)"
    requirement: "KG-02"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_quotes.py (5 passed: exactly-once, ambiguous, unresolved, excluded hint, NFD/whitespace)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Three two-node alias-collision fixtures, each failing with exactly one alias_collision in its D-08 category"
    requirement: "KG-01"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_kg.py -k alias_collision (3 passed)"
        status: pass
    human_judgment: false
  - id: D4
    description: "validate_kg_tree plus sources validate KG reporting with no edit to sources.py"
    requirement: "KG-01"
    verification:
      - kind: integration
        ref: "tests/test_knowledge_kg.py#test_sources_validate_reports_kg_issues"
        status: pass
    human_judgment: false

# Metrics
duration: 12min
completed: 2026-10-18
status: complete
---

# Phase 11 Plan 19: KG schema, validator and quote resolver Summary

**kg-schema/1.0 models, the full D-31 validator, exact-once quote resolution and three alias-collision fixtures — KG-01 validation complete at I,S, ready for 11-20 compile.**

## Performance

- **Duration:** 12 min
- **Started:** 2026-10-18T19:34:55Z
- **Completed:** 2026-10-18T19:46:27Z
- **Tasks:** 3
- **Files modified:** 8

## Accomplishments

- `kg.py`: `KG_SCHEMA_VERSION`, `NODE_TYPES`, `ID_PREFIXES`, `RELATIONS` with D-30 domains/ranges/priorities, forbid-extra models (`KnowledgeGraphFile`, `Node`, `NodeName`, `NodeAliases`, `NodeCodes`, `Edge`, `Evidence`, `Qualifier`, `ViReview`), `KgIssue`, `load_kg_file`, `validate_kg`, `validate_kg_tree`, `node_alias_keys`, `alias_collisions`
- `quotes.py`: `resolve_quote` (clean-text needle, exactly-once), `QuoteSpan`, `QuoteUnresolvedError` / `QuoteAmbiguousError` with `hint`, both `KgValidationError` subclasses (exit 3)
- Every D-31 rule pinned by tests: ids, edge-id format, prefix, domain/range, self-loop, duplicate active triple, orphan (active only), next_step DAG (Kahn), task labels (production + fixture registries), human-reviewer denylist, quotable-evidence sources, v1 size gate, proposed rejection, NCIt format
- Three `alias_collisions/*.kg.yaml` fixtures, each a minimal valid KG failing with exactly one `alias_collision` in its category (same_language:pdl1, cross_language:napsin a, stripped:hoa mo)
- `sources validate` reports KG issues through the 11-05 lazy hook with zero edits to `sources.py`; absent `kg/` dir validates to `kg: "ok"`
- Full `src/ai` suite: exit 0 (1775 collected, 14 pre-existing ResNet-weights skips, 0 failures)

## Task Commits

Each task was committed atomically:

1. **Task 1: KG tracer** - `bb431c4` (feat) — kg.py, quotes.py and both test files
2. **Task 2: D-31 rules** - `318fc2a` (test only) — 12 `test_rule` cases plus size/proposed/NCIt/quote-schema/fixture-registry tests; no production delta (tracer deviation below)
3. **Task 3: Alias collisions, fixtures, tree hook** - `c8256eb` (feat: the three fixtures, first so every commit stays green) then `04ddea0` (test: alias/quote/sources tests plus the stale-hook update)

**Plan metadata:** STATE/ROADMAP commit follows (docs scope).

_Note: Task 2 is test-only by design (see deviation 1); Task 3 splits feat-then-test so the fixture-loading tests never land on a red commit._

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/kg.py` - KG schema models and D-31 validation (599 lines)
- `src/ai/wsi_ai/knowledge/quotes.py` - exact-once quote resolution (98 lines)
- `src/ai/tests/test_knowledge_kg.py` - 30 tests: tracer, 12 `test_rule`, D-31 edge cases, alias fixtures, tree hook
- `src/ai/tests/test_knowledge_quotes.py` - 5 tests: exactly-once, ambiguous, unresolved, excluded hint, NFD/whitespace
- `src/ai/tests/fixtures/knowledge/alias_collisions/{per_language,cross_language,stripped_key}.kg.yaml` - two-node collision fixtures
- `src/ai/tests/test_knowledge_sources_cli.py` - stale KG-hook expectation updated (deviation 2)

## Decisions Made

- `KgIssue` subclasses `RegistryIssue` with a `ref` property aliasing `source_id`: quote/KG findings flow through `_IssuesError`, `errors.run_cli` `payload_extra` and `sources._issue_dicts` with no `sources.py` edit (the plan's must-have)
- Quote errors carry `RegistryIssue`-shaped tuples so `quotes.py` stays at stdlib + `text.normalize` + `errors` with no `kg` import cycle
- Task-label gate reads fixture presence from the registry itself (`is_fixture_source` over entries): production allows only `tcga_nsclc_luad_lusc` with labels == registry labels; fixture registries additionally allow `synthetic_task` → `synthetic_a`/`synthetic_b`
- `ncit_version` format-checked only (`^\d{2}\.\d{2}[a-z]$`, q2-evs); nothing hard-coded, `26.08e` accepted
- Active-edge scoping: orphan/triple/size/DAG count active edges only; self-loop and domain/range apply to all edges
- `test_ncit_version_check` renamed to the plan's `test_ncit_version_rule` (no `test_rule` substring collision with the -k gate)

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Scope] Tracer implemented the full D-31 rule set, not just its id/prefix/format/domain-range slice**
- **Found during:** Task 1
- **Issue:** The tracer action scoped `validate_kg` to four rule groups, but the validator landed complete (loops, triples, orphans, DAG, task labels, reviewers, evidence, size, proposed, NCIt, alias helpers, `validate_kg_tree`)
- **Fix:** Kept the superset (all specified behaviour, nothing contradictory); Tasks 2-3 became test/fixture-first with no Task 2 production delta
- **Files modified:** `src/ai/wsi_ai/knowledge/kg.py`
- **Verification:** Task 2-3 suites green against it; full `src/ai` suite exit 0
- **Committed in:** `bb431c4` (part of task commit)

**2. [Rule 1 - Bug] Stale `test_validate_kg_hook_not_available` broke once the hook activated**
- **Found during:** Task 3 (RED run: `assert 'ok' == 'not_available'`)
- **Issue:** The 11-05 test asserted `kg == "not_available"`; with `validate_kg_tree` present the hook correctly reports `"ok"` on a tree with no `kg/` dir
- **Fix:** Renamed to `test_validate_kg_hook_ok_without_kg_dir`, asserting the now-available contract
- **Files modified:** `src/ai/tests/test_knowledge_sources_cli.py`
- **Verification:** `tests/test_knowledge_sources_cli.py` green
- **Committed in:** `04ddea0` (part of task commit)

**3. [Rule 3 - Blocking] Task 3 committed fixtures before tests (feat `c8256eb` → test `04ddea0`)**
- **Found during:** Task 3
- **Issue:** Task 3 tests load the three fixtures; a test-first commit would land red and break bisectability
- **Fix:** Fixture-first order; both commits green
- **Files modified:** `src/ai/tests/fixtures/knowledge/alias_collisions/*.kg.yaml`
- **Verification:** each commit's suite run green
- **Committed in:** `c8256eb`, `04ddea0`

---

**Total deviations:** 3 auto-fixed (1 scope, 1 bug, 1 blocking).
**Impact on plan:** All auto-fixes necessary for correctness and green-commit ordering. No scope creep: no compile (`compile_kg`, 11-20), no curation content, no `sources.py` edit.

## Issues Encountered

- RED-phase test-helper bugs (fixed pre-commit, no production impact): `_copy_tree` collided with the `registry` fixture's `tmp_path/knowledge` (fixed with a `fixture/` subdir); the synthetic fixture registry's renamed review kept the old `licence_id` (fixed by rewriting it to the fixture licence).
- `grep -c "ambiguous_ok" src/ai/wsi_ai/knowledge/kg.py` prints 0; no `ambiguous_ok` string anywhere under `src/ai/wsi_ai/` (only the rejection test carries it).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 11-20 (KG compile: `resolve_quote` + `alias_collisions` + fixtures are its inputs; D-08 fixtures double as the D-39 `kg_alias_collision_*` opener matrix rows).
- KG-01 validation at I,S; KG-02 evidence encoding/empty rules pinned for the real curation (11-30). No retrieval-quality claim (Phase 17 owns it).

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-18*

## Self-Check: PASSED

- FOUND: all 7 created files on disk
- FOUND: commits `bb431c4`, `318fc2a`, `c8256eb`, `04ddea0` (ancestors of HEAD)
- Task 1 `<verify>` (kg + quotes suites) green; `grep -c ambiguous_ok` prints 0
- Task 2 acceptance: `-k test_rule` 12 passed; Task 3 acceptance: 3 fixtures, `-k alias_collision` 3 passed
- Plan `<verification>` (kg + quotes suites) green; full `src/ai` suite exit 0, 0 failures
- No stubs; no new threat surface (pure validation logic, no network/auth/schema-boundary change)
