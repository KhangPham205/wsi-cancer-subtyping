---
phase: 11-knowledge-base-corpus-kg
plan: 06
subsystem: knowledge
tags: [dosage-drop, drug-lexicon, prompt-injection, quarantine, regex, en-vi]

requires:
  - phase: 11-02
    provides: "wsi_ai.text.normalize.{clean_text, fold}"
provides:
  - "wsi_ai.knowledge.dosage: DOSAGE_RULES_VERSION dose-1.0.0, EN/VI/whitelist pattern constants, DRUG_LEXICON (45), DosageHit, scan_dosage"
  - "wsi_ai.knowledge.quarantine: QUARANTINE_RULES_VERSION inj-1.0.0, QUARANTINE_PATTERNS, scan_instruction_like"
affects: [11-12, 11-16, 11-22, 11-26, normalisers, exclusions.json, version_pins]

actuals:
  tokens: 4960
  tasks: 2
  commits: 3
plan_head_before: b16e51f9ff57617e920907edf88562ba62ec5535
plan_head_after: d28b067431686f9552426248d60e24aa27a51c0b

tech-stack:
  added: []
  patterns:
    - "Module-level compiled pattern tuples scanned in order; first hit wins; matched excerpt capped at 40 chars"
    - "Whitelist spans blanked with equal-length spaces so offsets stay stable"

key-files:
  created:
    - src/ai/wsi_ai/knowledge/dosage.py
    - src/ai/wsi_ai/knowledge/quarantine.py
    - src/ai/tests/test_knowledge_dosage_quarantine.py
  modified: []

key-decisions:
  - "scan_dosage tries every dose pattern (EN then VI) before the drug-list rule, so a block with both reports dosage_pattern"
  - "Drug-list matched = distinct lexicon names (lower case, first-use order) joined with ', ', truncated to 40 chars"
  - "VI dose patterns compiled case-insensitively (sentence-initial 'Liều'); whitelist kept case-sensitive as written in D-24 (lower-case '22 g' is not whitelisted as a gauge)"
  - "DRUG_LEXICON has 45 names (the plan's 41 plus mobocertinib, ensartinib, repotrectinib, tislelizumab) to match D-24's ≈45; nab-paclitaxel is one hit via longest-first alternation"

patterns-established:
  - "Rule modules carry a version constant whose source sha is pinned later (D-43); import only stdlib + wsi_ai.text.normalize (enforced by an AST test)"

requirements-completed: [KB-03]

coverage:
  - id: D1
    description: "Layer-2 EN/VI dose patterns + whitelist detect every D-24 mandatory positive and pass every mandatory negative"
    requirement: KB-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_dosage_quarantine.py#test_dose_positive / test_dose_negative / test_lowercase_g_only / test_vi_cycle_never_bare / test_vi_unit_tail_unicode"
        status: pass
    human_judgment: false
  - id: D2
    description: "Drug-list rule: ≥ 3 distinct DRUG_LEXICON names (whole word, case-insensitive) is a drug_list hit; 2 or a repeat is not"
    requirement: KB-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_dosage_quarantine.py#test_drug_list_three_hits / test_drug_list_two_hits_not_enough / test_same_drug_repeated_not_enough / test_drug_lexicon_min_40"
        status: pass
    human_judgment: false
  - id: D3
    description: "Instruction-like quarantine on fold(text): each D-24 pattern (EN+VI) has a positive, mid-block role tag caught, medical prose kept"
    requirement: KB-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_dosage_quarantine.py#test_injection_patterns_en_vi / test_role_tag_mid_block_quarantined / test_medical_text_not_quarantined"
        status: pass
    human_judgment: false

duration: 10min
completed: 2026-10-18
status: complete
---

# Phase 11 Plan 06: Dosage Drop and Quarantine Rules Summary

**Pure, versioned KB-03 screening rules: D-24 EN/VI dose regexes with an mSv/percentage/gauge whitelist, a 45-name NSCLC drug-list rule (≥ 3 distinct names), and an instruction-like quarantine run on `fold(text)`.**

## Performance

- **Duration:** ~10 min
- **Started:** 2026-10-18T12:01:23Z
- **Completed:** 2026-10-18T12:10:58Z
- **Tasks:** 2 (Task 1 tracer, Task 2 TDD)
- **Files modified:** 3 (all created)

## Accomplishments
- `dosage.py` (`dose-1.0.0`): 8 EN and 5 VI layer-2 patterns verbatim from D-24 (lower-case-`g` and `BID/TID/QID` case-sensitive), whitelist blanked offset-preserving, `scan_dosage -> DosageHit | None`.
- `DRUG_LEXICON` (45 lower-case names) with whole-word, longest-first matching; ≥ 3 distinct names → `drug_list`.
- `quarantine.py` (`inj-1.0.0`): all D-24 quarantine patterns (override requests, sentence-start role tags, special tokens, code fences, prompt-attack words, exfiltration links, VI `bỏ qua … hướng dẫn` and `lời nhắc hệ thống`).
- 69 tests pinning every D-24 mandatory example, the Pitfall 9 unit tails (`500 mg/m²)`, `mg/m2,`), 40-char truncation, and an AST import-budget check.

## Task Commits

1. **Task 1: EN dosage tracer** - `fa619e7` (feat)
2. **Task 2: VI patterns, drug list, quarantine** - `6401f9f` (test, RED) → `d28b067` (feat, GREEN)

## Files Created/Modified
- `src/ai/wsi_ai/knowledge/dosage.py` - layer-2 dose patterns, whitelist, drug lexicon, `scan_dosage`
- `src/ai/wsi_ai/knowledge/quarantine.py` - instruction-like block quarantine, `scan_instruction_like`
- `src/ai/tests/test_knowledge_dosage_quarantine.py` - parametrised positives/negatives, drug-list and quarantine tests

## Decisions Made
See `key-decisions` above. Tracer gate (end-of-phase mode, automated verify): re-ran Task 1 verify — passed — expanded to Task 2.

## Deviations from Plan

None - plan executed exactly as written. (The lexicon has 45 names instead of the 41 listed; the plan sets a floor of 40 and D-24 says ≈45.)

## TDD Gate Compliance
RED `6401f9f` failed at collection (`ImportError: DRUG_LEXICON`, no `quarantine` module); GREEN `d28b067` passes. No refactor commit was needed.

## Verification
- `cd src/ai && ../backend/.venv/bin/python -m pytest -q tests/test_knowledge_dosage_quarantine.py` → 69 passed.
- Full `pytest -q` in `src/ai` → exit 0, 0 FAILED (14 skipped: missing ResNet-50 weights etc., pre-existing).
- `ruff check` clean on the three files. Acceptance greps: `DOSAGE_RULES_VERSION = "dose-1.0.0"` ×1, `QUARANTINE_RULES_VERSION = "inj-1.0.0"` ×1, `len(DRUG_LEXICON) = 45`.

## Issues Encountered
None.

## User Setup Required
None - no external service configuration required.

## Next Phase Readiness
Normalisers (11-12, 11-16) can call `scan_dosage` / `scan_instruction_like` per block and record `kind`/`matched` in `exclusions.json`; 11-26 pins both source shas to their version constants. Pitfall 8 applies: biomarker prose listing ≥ 3 TKIs is dropped by design.

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-18*

## Self-Check: PASSED
