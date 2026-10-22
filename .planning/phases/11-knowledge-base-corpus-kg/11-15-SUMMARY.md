---
phase: 11-knowledge-base-corpus-kg
plan: 15
subsystem: knowledge-base
tags: [synthetic-corpus, fixtures, package-data, auto-pin, r-32]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg plan 04
    provides: fixture rules V2, is_fixture_source, LicenseRef-synthetic-test-fixture, manual second_approval
  - phase: 11-knowledge-base-corpus-kg plan 11
    provides: fetch.pin_file with injectable pinned_at and V12-at-pin-time checks
  - phase: 11-knowledge-base-corpus-kg plan 14
    provides: load_raw_spec, make_docx, make_minimal_pdf, VI/EN raw specs
provides:
  - Packaged synthetic corpus synthetic_kb (fixture registry, reviews, glossary/MD raw specs)
  - prepare_synthetic_knowledge one-call pinned synthetic tree builder
  - Pin-time missing-pin tolerance, fixture repo-pin provenance, sources verify --allow-fixtures
affects: [11-16 normalize run, 11-20 KG compile, 11-22..11-26 index tests, 12-graphrag-retrieval, 14-evidence-api, 17-eval-harness]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
actuals:
  tokens: 12511
  tasks: 2
  commits: 4
  plan_head_before: 6ef29bb65b4cb8e56e1386338947fd4bbda0c3f5
  plan_head_after: 6d7bef828d34064809be3958f162f34057bde663

# Tech tracking
tech-stack:
  added: []
  patterns: [pin-time missing-pin tolerance, fixture repo-pin provenance, build-then-pin synthetic helper]

key-files:
  created:
    - src/ai/wsi_ai/knowledge/testing/corpus/knowledge/sources.yaml
    - src/ai/wsi_ai/knowledge/testing/corpus/knowledge/sources.lock.yaml
    - src/ai/wsi_ai/knowledge/testing/corpus/knowledge/CHANGELOG.md
    - src/ai/wsi_ai/knowledge/testing/corpus/knowledge/reviews/synthetic_html_guideline_a.md
    - src/ai/wsi_ai/knowledge/testing/corpus/knowledge/reviews/synthetic_jats_review_b.md
    - src/ai/wsi_ai/knowledge/testing/corpus/knowledge/reviews/synthetic_glossary_c.md
    - src/ai/wsi_ai/knowledge/testing/corpus/knowledge/reviews/synthetic_pdf_note_d.md
    - src/ai/wsi_ai/knowledge/testing/corpus/knowledge/reviews/synthetic_docx_vi_e.md
    - src/ai/wsi_ai/knowledge/testing/corpus/knowledge/reviews/synthetic_md_f.md
    - src/ai/wsi_ai/knowledge/testing/corpus/raw_specs/synthetic_glossary_c/terms.json
    - src/ai/wsi_ai/knowledge/testing/corpus/raw_specs/synthetic_md_f/note.md
    - src/ai/tests/test_knowledge_synthetic_corpus.py
  modified:
    - src/ai/wsi_ai/knowledge/testing/synthetic.py
    - src/ai/wsi_ai/knowledge/registry.py
    - src/ai/wsi_ai/knowledge/fetch.py
    - src/ai/wsi_ai/knowledge/sources.py

key-decisions:
  - "Pin-time loads tolerate missing pins (allow_missing_pins): the first pin of an active entry was unwritable"
  - "A repo-method pin on a fixture source is valid V12 provenance; all other method mismatches still fail"
  - "sources verify gains --allow-fixtures like every other subcommand; verify_pins threads it through"
  - "prepare pins in source_id order with fixed retrieved/pinned moments for byte-identical rebuilds"
  - "Production-root refusal runs before any write: inside data/ or equal to a production default dir"

patterns-established:
  - "Synthetic raws are generated from text specs at build time, never committed as binaries"
  - "Section rules verified by running the real normalisers over the fixture raws in-session"

requirements-completed: [KB-03, KB-05]

# Coverage metadata (#1602)
coverage:
  - id: D1
    description: "Fixture registry synthetic_kb with six active synthetic sources, reviews, glossary/MD raw specs"
    requirement: "KB-03"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_synthetic_corpus.py#test_corpus_validates_with_fixtures +refused_in_production +prefix +no_real_excerpt"
        status: pass
    human_judgment: false
  - id: D2
    description: "prepare_synthetic_knowledge one-call builder: copy, materialise, auto-pin, refuse production roots"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_synthetic_corpus.py#test_prepare_pins_all_and_verifies +reproducible_across_roots +refuses_production_roots +only_imports_pin_file"
        status: pass
    human_judgment: false
  - id: D3
    description: "Pin-time missing-pin tolerance, fixture repo-pin provenance, verify --allow-fixtures"
    requirement: "KB-05"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_synthetic_corpus.py#test_prepare_pins_all_and_verifies + full src/ai suite exit 0"
        status: pass
    human_judgment: false

# Metrics
duration: 10min
completed: 2026-10-18
status: complete
---

# Phase 11 Plan 15: Synthetic Corpus Builder Summary

**Packaged synthetic corpus `synthetic_kb` (six active fixture sources across all six formats) plus `prepare_synthetic_knowledge`, which materialises a reproducibly pinned synthetic knowledge tree in any tmp root through the operator's own `pin_file`.**

## Performance

- **Duration:** 10 min
- **Started:** 2026-10-18T20:23:02Z
- **Completed:** 2026-10-18T20:32:40Z
- **Tasks:** 2
- **Files modified:** 16

## Accomplishments

- Fixture registry `testing/corpus/knowledge/sources.yaml` (`synthetic_kb`, `2026.01.0`, labels `[LUAD, LUSC, synthetic_a, synthetic_b]`): six active synthetic sources with fixture flags, fixture licence, review records, fictional-human approvers, second approvals on the three manual entries, full section-rule coverage including the excluded `Treatment` section (`treatment_regimen`), empty `pins: {}` lock, `## 2026.01.0` changelog
- Remaining raw specs: `synthetic_glossary_c/terms.json` (`nci-glossary-bundle/1.0`, 5 prefixed definitions) and `synthetic_md_f/note.md` (headings, list, near-miss paragraph)
- `prepare_synthetic_knowledge(out_root, *, corpus_dir)` returning frozen `SyntheticKnowledge`: copies the registry, materialises raws (copied HTML/XML/JSON/MD, generated PDF/DOCX) under `inputs/`, pins each in `source_id` order via `pin_file` (`method="repo"`, fixed `2026-01-01T00:00:00Z` moments, `allow_fixtures=True`); refuses data-tree/production roots with `ConfigError("unsafe_path")` before any write
- `test_knowledge_synthetic_corpus.py`: 8 tests, all passing; full `src/ai` suite exit 0

## Task Commits

Each task was committed atomically (Task 2 TDD: RED then GREEN):

1. **Task 1: Corpus tracer** - `4681b2c` (feat)
2. **Task 2: prepare_synthetic_knowledge** - `78dcfe3` (test, RED: 5 failures) + `c4415f2` (fix, deviation repairs) + `6d7bef8` (feat, GREEN)

**Plan metadata:** pending `docs(11-15)` commit (STATE.md, ROADMAP.md + this SUMMARY).

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/testing/corpus/knowledge/sources.yaml` - fixture registry, six active synthetic sources
- `src/ai/wsi_ai/knowledge/testing/corpus/knowledge/sources.lock.yaml` - starts as `pins: {}`, rewritten by prepare
- `src/ai/wsi_ai/knowledge/testing/corpus/knowledge/CHANGELOG.md` - `## 2026.01.0` heading (V14)
- `src/ai/wsi_ai/knowledge/testing/corpus/knowledge/reviews/synthetic_*.md` (6) - D-15 review records, fictional-human approvers
- `src/ai/wsi_ai/knowledge/testing/corpus/raw_specs/synthetic_glossary_c/terms.json` - 5-term glossary bundle
- `src/ai/wsi_ai/knowledge/testing/corpus/raw_specs/synthetic_md_f/note.md` - markdown fixture
- `src/ai/wsi_ai/knowledge/testing/synthetic.py` - `SyntheticKnowledge`, `prepare_synthetic_knowledge`
- `src/ai/wsi_ai/knowledge/registry.py` - pin-time `allow_missing_pins`, fixture repo-pin provenance
- `src/ai/wsi_ai/knowledge/fetch.py` - pin loads tolerate missing pins; `verify_pins(allow_fixtures)`
- `src/ai/wsi_ai/knowledge/sources.py` - `verify --allow-fixtures`
- `src/ai/tests/test_knowledge_synthetic_corpus.py` - 8 tests (4 tracer + 4 builder)

## Decisions Made

- Pin-time loads tolerate missing pins (`allow_missing_pins`, default `False`): pinning creates the pin, so requiring it at pin time made the first pin of an active entry impossible. `validate` semantics are unchanged.
- A `repo`-method pin on a fixture source passes V12: the bytes are generated from specs shipped in the repo, so no URL/host rule applies. Non-fixture method mismatches still fail, and the CLI `--from-repo` first-party rule is untouched.
- `sources verify` gains `--allow-fixtures` like validate/list/pin/fetch; `verify_pins` threads it to its registry load. It was the only subcommand without the flag, so no fixture tree could ever verify.
- `pinned_at` is passed as `datetime(2026, 1, 1, tzinfo=utc)` (the `pin_file` signature takes a datetime, not the ISO string in the plan prose); the lock carries `2026-01-01T00:00:00Z` as required.
- JATS entry `licence.url` is the CC BY 4.0 URL from its `ali:license_ref` so the JATS licence re-check passes; the licence id stays the fixture licence.
- The VI DOCX entry uses jurisdiction INTL (a VN jurisdiction would require a `.gov.vn` host per V13).
- `second_approval.record` points at `reviews/approvals/supervisor_2026-01-01.md`, which is not shipped: V10 does not check that file, and this mirrors the 11-04 valid-tree fixture precedent.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Pin-time loads tolerated missing pins**
- **Found during:** Task 2 RED analysis (`pin_file` raised `pin_missing` on the first synthetic pin)
- **Issue:** `pin_file` validates through `load_registry`, and V10 requires every active entry to have a pin — so the first pin of an active entry could never be written (chicken-and-egg). The 11-27 operator flow never hit this because real entries pin while `proposed`.
- **Fix:** `allow_missing_pins` keyword through `validate_registry`/`load_registry`/`_validate`/`_check_active` (default `False`); `pin_file` passes `True` in both its loads, so `sources pin` inherits the same behaviour through the same code.
- **Files modified:** `src/ai/wsi_ai/knowledge/registry.py`, `src/ai/wsi_ai/knowledge/fetch.py`
- **Verification:** full `src/ai` suite exit 0; no existing pin/registry test changed behaviour (all defaults preserved)
- **Committed in:** `c4415f2` (part of task commit)

**2. [Rule 3 - Blocking] Fixture repo pins accepted by V12**
- **Found during:** Task 2 RED analysis (`_check_pin` rejected `method="repo"` against http/efetch/api/manual acquisitions)
- **Issue:** The plan requires all six pins with `method="repo"`, but V12 demanded `pin.method == entry.acquisition`, so no prepared tree could validate.
- **Fix:** `_check_pin` skips the method-equality finding only when the pin method is `repo` and the entry is a fixture source; URL/host rules never applied to repo pins anyway (no URL).
- **Files modified:** `src/ai/wsi_ai/knowledge/registry.py`
- **Verification:** prepared tree validates with `[]`; real registries unaffected (no fixture entries)
- **Committed in:** `c4415f2` (part of task commit)

**3. [Rule 1 - Bug] `sources verify` gains `--allow-fixtures`**
- **Found during:** Task 2 RED analysis (`verify` had no fixture flag; `verify_pins` loaded without it)
- **Issue:** `verify` was the only subcommand without `--allow-fixtures`, so `sources verify` on any fixture tree exited 2 with `fixture_in_production` and the plan's verify-exits-0 behaviour was unreachable.
- **Fix:** flag on the `verify` parser, threaded through `_cmd_verify` into a new `verify_pins(..., allow_fixtures=False)` keyword (default preserves current behaviour).
- **Files modified:** `src/ai/wsi_ai/knowledge/sources.py`, `src/ai/wsi_ai/knowledge/fetch.py`
- **Verification:** `sources verify --allow-fixtures` exits 0 on the prepared tree; without the flag it still exits 2
- **Committed in:** `c4415f2` (part of task commit)

---

**Total deviations:** 3 auto-fixed (2 bugs, 1 blocking)
**Impact on plan:** All three were required to reach the plan's own must_haves; each is narrow, default-preserving, and covered by the plan's tests. No scope creep.

## Issues Encountered

- The `_preamble` path needed explicit section rules for the HTML, JATS and PDF entries (lead paragraphs precede the first heading and parse under `_preamble`). Found by running the real normalisers over the fixture raws in-session; fixed before committing by adding the rules. All six formats now parse with zero unused-include failures.
- A `verify_pins` edit initially duplicated three lines (stale copy without the new keyword shadowed the fix); caught by the failing test, removed, diff re-checked. No other edit was affected.
- pytest v9 under `-q` prints no `N passed` line; suite health was read from exit code 0 plus zero `F`/`E` result lines (same convention as 11-14).

## Threat Flags

| Flag | File | Description |
|------|------|-------------|
| threat_flag: existing-register | `testing/synthetic.py`, `registry.py`, `fetch.py`, `sources.py` | New test-helper filesystem writer plus pin/verify tolerance paths, but covered by plan threats T-11-44 (production-root refusal tested, fixture flags, R-40 session guard) and T-11-45 (synthetic prefix in every text, tested); no new endpoints, auth paths or schema changes. |

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- The normalise run (11-16), KG compile (11-20) and index tests (11-22..11-26) can materialise a pinned synthetic tree with one `prepare_synthetic_knowledge(tmp)` call; section-rule coverage against the real normalisers was proven here.
- KB-03 fixture corpus and KB-05 synthetic build path are in place; the fixture KG (`kg/synthetic_kb.kg.yaml`) lands in 11-20.
- Ready for 11-16.

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-18*

## Self-Check: PASSED

- All 12 created + 4 modified key files exist on disk (`[ -f ]` verified below).
- All 4 task commits are ancestors of HEAD (`git merge-base --is-ancestor` verified below).
- `grep -c "synthetic: true"` prints 6; corpus file collects 8 tests, all passing; full `src/ai` suite exit 0.
