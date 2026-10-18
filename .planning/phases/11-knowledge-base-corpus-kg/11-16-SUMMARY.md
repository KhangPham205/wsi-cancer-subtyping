---
phase: 11-knowledge-base-corpus-kg
plan: 16
subsystem: knowledge-base
tags: [normalize-run, dosage-layer-1-2, quarantine, exclusions-json, reuse, dry-run, cli]

# Dependency graph
requires:
  - phase: 11-05
    provides: cli.py sources group, settings.resolve_dir_flag, errors.run_cli
  - phase: 11-06
    provides: dosage.scan_dosage/DOSAGE_RULES_VERSION, quarantine.scan_instruction_like/QUARANTINE_RULES_VERSION
  - phase: 11-11
    provides: fetch.verify_pins first-match-wins semantics
  - phase: 11-15
    provides: testing.synthetic.prepare_synthetic_knowledge
provides:
  - Screened normalisation run (verify → parse → decide → screen → doc.json + exclusions.json)
  - rules_fingerprint reuse key, exclusions/1.0 writer, normalize_all_active
  - cli normalize with --source-id/--all-active/--dry-run for the 11-29 curator loop
affects: [11-29, chunking, kg-compile, index-build]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
actuals:
  tokens: 11510
  tasks: 3
  commits: 3

# Tech tracking
tech-stack:
  added: []
  patterns: [screening-precedence-over-section-exclude, fingerprint-reuse-no-rewrite, dry-run-collect-unknowns]

key-files:
  created:
    - src/ai/wsi_ai/knowledge/normalizers/run.py
    - src/ai/tests/test_knowledge_normalize_run.py
  modified:
    - src/ai/wsi_ai/knowledge/cli.py

key-decisions:
  - "Screening precedence: a section-excluded block that also hits layer-2 screening is recorded with the block reason (block:dosage_pattern/instruction_like), so the dose/injection paragraphs under the excluded Treatment section stay visible as safety drops rather than hiding inside section:treatment_regimen"
  - "Umbrella normalize flags defined directly on the cli.py subparser (shared add_normalize_flags) instead of REMAINDER delegation, because argparse rejects a leading-flag REMAINDER and Task 3 needs cli normalize --help to list every flag"
  - "NormalizeResult carries unmatched_includes alongside the six must_have fields so the dry-run CLI can print it without recomputing rule usage"

patterns-established:
  - "Screening precedence over section exclusion: every block gets a section decision, layer-2 screens every block, the most safety-relevant reason wins the record"
  - "Reuse without rewrite: matching (source_sha256, normalizer_version, textnorm_version, rules_fingerprint) returns the stored doc with empty excluded_texts and touches no file"

requirements-completed: [KB-03]

# Coverage metadata (#1602) — one entry per shipped deliverable. Drives DETERMINISTIC UAT routing in verify-work.
coverage:
  - id: D1
    description: "normalize_source with raw-sha verify, six-format parsing, section decide, dosage/quarantine screening, exclusions/1.0, fingerprint reuse and dry-run"
    requirement: "KB-03"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_normalize_run.py (14 tests)"
        status: pass
    human_judgment: false
  - id: D2
    description: "cli normalize group (--source-id, --all-active, --dry-run, --raw-dir, --normalized-dir) with per-source counts and heading tree"
    requirement: "KB-03"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_normalize_run.py subprocess CLI tests"
        status: pass
    human_judgment: false
  - id: D3
    description: "Full src/ai suite stays green with the new run module and CLI group"
    requirement: "KB-03"
    verification:
      - kind: unit
        ref: "src/ai pytest -q (exit 0)"
        status: pass
    human_judgment: false

# Metrics
duration: 12min
completed: 2026-10-18
status: complete
commits: 3
plan_head_before: f84d52b83c80abb6491d1d80e3338cb988f8f3a2
plan_head_after: 5a8771155a063a25eeaa22a6f0c9fd1aca18b620
---

# Phase 11 Plan 16: Screened normalisation run Summary

**One screened run per source (raw verify → parse → section decide → dosage/quarantine screen → doc.json + exclusions.json) with fingerprint reuse and a curator dry-run, wired as `cli normalize`.**

## Performance

- **Duration:** 12 min
- **Started:** 2026-10-18T20:35:27Z
- **Completed:** 2026-10-18T20:47:17Z
- **Tasks:** 3
- **Files modified:** 3

## Accomplishments

- `normalizers/run.py`: `PARSERS` keyed by format, `rules_fingerprint`, `EXCLUSION_COUNTER_KEYS` (all 18 D-25 keys, counts serialised sorted), frozen `NormalizeResult`, `normalize_source`, `normalize_all_active`, atomic `write_exclusions`
- `cli.py` `normalize` group sharing `add_normalize_flags`; registry loads with `allow_fixtures = synthetic_corpus_allowed`, dry-run writes nothing, integrity failures exit 3
- Synthetic corpus: Treatment section excluded, dose paragraph dropped, injection paragraph quarantined, near-miss negatives kept, all six sources with 0 unknown headings; second run reuses bytes/mtime-identical
- 14 tests in `test_knowledge_normalize_run.py`, full `src/ai` suite green (exit 0)

## Task Commits

Each task was committed atomically:

1. **Task 1: Normalise tracer** - `8d05a29` (feat)
2. **Task 2: All six formats, --all-active, reuse/idempotency, ordering and write atomicity** - `9344068` (feat)
3. **Task 3: --dry-run with the heading tree, and the in-process excluded-text hint** - `5a87711` (test)

**Plan metadata:** pending `docs(11-16)` close-out commit (STATE.md, ROADMAP.md, this SUMMARY)

## Files Created/Modified

- `src/ai/wsi_ai/knowledge/normalizers/run.py` - Screened run: verify, parse, decide, screen, assemble, atomic write, reuse, dry-run, all-active, CLI entry
- `src/ai/wsi_ai/knowledge/cli.py` - `normalize` group delegating to `run.normalize_from_namespace`
- `src/ai/tests/test_knowledge_normalize_run.py` - 14 tests (3 tracer + 8 Task-2 + 3 Task-3)

## Decisions Made

- Screening precedence over section exclusion (see key-decisions): the dose/injection paragraphs under the excluded Treatment section count as `block:dosage_pattern` / `block:instruction_like`, keeping the most safety-relevant cause visible. Without this, the must_have counts (`section:treatment_regimen`, `block:dosage_pattern`, `block:instruction_like` all ≥ 1) are unsatisfiable, since decide-then-screen alone never screens section-excluded blocks.
- Umbrella flags defined directly instead of REMAINDER delegation (argparse rejects a leading-flag REMAINDER; `cli normalize --help` must list every flag).
- `NormalizeResult.unmatched_includes` added beside the six must_have fields for the dry-run CLI row.

## Deviations from Plan

None - plan executed exactly as written. (The two implementation choices above are within the plan's stated discretion: Task 1/3 actions name the behaviours, not the internal precedence or parser wiring.)

## Issues Encountered

- `cli normalize --source-id …` first failed with `usage / unrecognized arguments` from the umbrella parser: `argparse.REMAINDER` does not capture a leading flag. Fixed by defining the flags on the subparser via the shared `add_normalize_flags` (Rule 1, part of the Task 1 commit).
- `test_excluded_texts_in_memory_only` first asserted no excluded text appears in `exclusions.json`, but short heading titles ("Treatment") legitimately coincide with their `section_path`. Scoped the assertion to content blocks longer than 40 chars (Rule 1, part of the Task 3 commit).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 11-29: `normalize --dry-run` iterates each pinned source until 0 unknown headings; the chunker and KG compile consume the resulting docs.
- `NormalizeResult.excluded_texts` is the in-memory source of D-32's `in_excluded_block` hint for same-process KG compiles.
- No blockers.

## Self-Check: PASSED

- All three created/modified files exist on disk.
- All three task commits (`8d05a29`, `9344068`, `5a87711`) are ancestors of HEAD.
- `test_knowledge_normalize_run.py`: 14 passed; `cli normalize --help` lists all five flags; full `src/ai` suite exits 0.

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-18*
