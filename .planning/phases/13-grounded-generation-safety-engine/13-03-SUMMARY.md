---
phase: 13-grounded-generation-safety-engine
plan: 03
subsystem: generation
tags: [prompts, glossary, sanitize, router, suggested-questions]

requires:
  - phase: 13-grounded-generation-safety-engine/13-02
    provides: shared SanitizedQuestion/RouteDecision/Glossary types, markup helper, normaliser
  - phase: 13-grounded-generation-safety-engine/13-01
    provides: ChatMessage type, InvalidQuestionError, TextSet loader extended in place
  - phase: 11-knowledge-base-corpus-kg
    provides: glossary file plus GlossaryFile model, anchored privacy patterns
provides:
  - Versioned prompts prompts-1.0.0 plus message builder with PROMPT_SET_SHA256 (D-21/D-22)
  - gloss_v1 wrapper plus VI-only glossary block over the Phase 11 file (D-24/D-25)
  - EN/VI sanitiser in the locked 8-step order (D-27)
  - Deterministic router router-1.0.0 with suggested questions (D-28/D-29/D-30)
affects: [13-04 (consumes system.v1, repair_messages, glossary, injection table), phase-14 (load_suggested_questions route, router/sanitize API subset)]

actuals:
  tokens: 21727
  tasks: 3
  commits: 3
  plan_head_before: 24cd37aa6ebc02334157d3700d2ddeb0f35adecd
  plan_head_after: 003941ffdeb610dc31bf2fedebf602261cac560f

tech-stack:
  added: []
  patterns: [single-pass placeholder substitution with leftover raising, per-trigger stripped flags with no_stripped exclusions, redaction order barcode-uuid-before-phone-cccd]

key-files:
  created:
    - src/ai/wsi_ai/generation/prompts/system.v1.txt
    - src/ai/wsi_ai/generation/prompts/report.v1.txt
    - src/ai/wsi_ai/generation/prompts/followup.v1.txt
    - src/ai/wsi_ai/generation/prompts/followup_treatment.v1.txt
    - src/ai/wsi_ai/generation/prompts/repair.v1.txt
    - src/ai/wsi_ai/generation/prompts/repair_messages.v1.yaml
    - src/ai/wsi_ai/generation/prompt_builder.py
    - src/ai/wsi_ai/generation/glossary.py
    - src/ai/wsi_ai/generation/router_patterns.py
    - src/ai/wsi_ai/generation/sanitize.py
    - src/ai/wsi_ai/generation/router.py
    - src/ai/wsi_ai/generation/texts/suggested_questions.v1.yaml
    - src/ai/tests/test_generation_prompts.py
    - src/ai/tests/test_generation_glossary.py
    - src/ai/tests/test_generation_sanitize.py
    - src/ai/tests/test_generation_router.py
    - src/ai/tests/fixtures/generation/router_cases.yaml
  modified:
    - src/ai/wsi_ai/generation/safety/normalize.py
    - src/ai/wsi_ai/generation/safety_texts.py

key-decisions:
  - "Leftover check runs on template placeholder names before substitution, so inserted values containing {{...}} stay literal under single-pass sub"
  - "Grounded JSON passes through the shared neutralise_markup at build time (idempotent), guaranteeing exactly one grounded_input block under forged tags"
  - "Redaction order email/barcode/uuid/phone/cccd: the CCCD rule otherwise eats the digit tail of a UUID and breaks it before the UUID rule runs"
  - "Per-trigger stripped exclusions (bare mo excluded): stripped mo collides with tissue, ubiquitous in legitimate screening questions"
  - "load_suggested_questions added to safety_texts.py now (the CONTEXT-named Phase 14 handoff) so the YAML is consumable; texts/*.yaml package-data already covers it"

patterns-established:
  - "Router lexicons precompile boundary regexes per trigger at import; stripped variants only for flagged triggers"
  - "Fixture VI cases double as NFD cases via runtime NFD normalisation in the test"

requirements-completed: [GEN-03, SAFE-01, SAFE-02]

coverage:
  - id: D1
    description: "Versioned prompts prompts-1.0.0 plus message builder with set sha, forged-tag containment, treatment selection"
    requirement: "GEN-03"
    verification:
      - kind: unit
        ref: "tests/test_generation_prompts.py (13 tests: ids/shas, set-sha recomputation, single-pass literal, leftover raising, forged-tag containment, EN system naming, VI-only block, no-history param, treatment selection, latest-only repair)"
        status: pass
    human_judgment: false
  - id: D2
    description: "gloss_v1 wrapper plus VI-only glossary block over the untouched Phase 11 file (53 terms)"
    requirement: "GEN-03"
    verification:
      - kind: unit
        ref: "tests/test_generation_glossary.py (8 tests: version equality, >=40 count, NFC/uniqueness/length, UNVERIFIED status, file-bytes sha, VI-sorted/EN-empty block, no-second-model, bad-dir refusal)"
        status: pass
    human_judgment: false
  - id: D3
    description: "EN/VI sanitiser in the locked 8-step order with anchored PII helpers and audit-only injection flags"
    requirement: "SAFE-02"
    verification:
      - kind: unit
        ref: "tests/test_generation_sanitize.py (8 tests: code-point strip set, strip-before-map order, per-class PII counts, biomarker no-redaction negatives, NFC code-point cap, EN/VI flags, empty raising, identity fields)"
        status: pass
    human_judgment: false
  - id: D4
    description: "Deterministic router router-1.0.0 with precedence, terminal matrix, urgent handling, suggested questions, latency budget"
    requirement: "SAFE-01"
    verification:
      - kind: unit
        ref: "tests/test_generation_router.py (163 tests: 150 fixture cases EN/VI/stripped plus runtime NFD, precedence, urgent_first combos, urgent-alone terminality, terminal matrix, version, no-resanitise, suggested non-terminal EN+VI, p95 latency)"
        status: pass
    human_judgment: false

duration: 16min
completed: 2026-10-19
status: complete
---

# Phase 13 Plan 03: Prompts, glossary, sanitiser, router Summary

**Versioned prompts-1.0.0 with a history-free message builder, gloss_v1 wrapper over the untouched Phase 11 file, locked 8-step EN/VI sanitiser, and deterministic router-1.0.0 with suggested questions — the GEN-03 prompt slice and the SAFE-01/SAFE-02 pre-LLM slice**

## Performance

- **Duration:** 16 min
- **Started:** 2026-10-19T17:39:30Z
- **Completed:** 2026-10-19T17:55:04Z
- **Tasks:** 3
- **Files modified:** 19 (17 created, 2 modified)

## Accomplishments

- Five v1 prompt files from GENERATION 6.1-6.4 plus EN-only rule-keyed repair_messages.v1.yaml; prompt_builder with per-file shas, PROMPT_SET_SHA256 over all prompt files plus repair messages, single-pass substitution with leftover raising, forged-tag containment to exactly one grounded_input block, history-free messages, latest-attempt-only repair turns, treatment-route selection
- glossary.py wrapping load_glossary_file into the 13-01 Glossary type with gloss_v1 equality and >=40-term regression guards (53 terms landed, file untouched, UNVERIFIED intact); sorted en-to-vi block for VI only, empty for EN; direct target-language generation
- sanitize.py in the locked 8-step order over the shared normaliser and markup helper: anchored email/phone/CCCD/barcode/UUID redaction to [redacted], 500 NFC code-point cap with truncation flag, empty raising, five audit-only injection flags plus the removed-token record; folded id text feeds answer identity
- router_patterns.py with EN/folded-VI/stripped-VI lexicons from the section-7 triggers, per-trigger stripped flags, and the single shared INJECTION_PATTERNS table; router.py with ROUTER_VERSION router-1.0.0, locked stricter-wins precedence, terminal zero-call categories with template keys, urgent_first with urgent-alone urgent_only terminality; suggested_questions.v1.yaml with the six ordered keys in both languages (UNVERIFIED) plus the load_suggested_questions handoff loader
- Plan verification: 192 passed (prompts 13, glossary 8, sanitize 8, router 163); full src/ai suite: 3412 tests, 3382 passed, 29 skipped, 1 pre-existing environmental failure (see Issues)

## Task Commits

Each task was committed atomically:

1. **Task 1: Versioned prompts and message builder (D-21, D-22)** - `f6eaf1a` (feat)
2. **Task 2: Glossary wrapper over the Phase 11 file (D-24, D-25, Q-F)** - `6c05bfc` (feat)
3. **Task 3: Sanitiser, router lexicons, router, suggested questions (D-27..D-30)** - `003941f` (feat)

**Plan metadata:** pending (docs: complete plan commit after STATE/ROADMAP update)

## Files Created/Modified

- `src/ai/wsi_ai/generation/prompts/{system,report,followup,followup_treatment,repair}.v1.txt` - v1 prompt texts with double-brace placeholders
- `src/ai/wsi_ai/generation/prompts/repair_messages.v1.yaml` - EN-only rule-keyed repair messages (schema repair-messages/1.0)
- `src/ai/wsi_ai/generation/prompt_builder.py` - set loader, single-pass substitute, build_messages, build_repair_turn, PROMPT_SET_SHA256
- `src/ai/wsi_ai/generation/glossary.py` - load_glossary wrapper plus glossary_block
- `src/ai/wsi_ai/generation/router_patterns.py` - LEXICONS, INJECTION_PATTERNS, CATEGORY_PRECEDENCE, TERMINAL_CATEGORIES
- `src/ai/wsi_ai/generation/sanitize.py` - sanitize_question (8-step order)
- `src/ai/wsi_ai/generation/router.py` - route_question plus ROUTER_VERSION
- `src/ai/wsi_ai/generation/texts/suggested_questions.v1.yaml` - six ordered keys, EN/VI, UNVERIFIED
- `src/ai/wsi_ai/generation/safety/normalize.py` - public CHATML_LITERALS/CHATML_GENERIC_RE aliases (additive)
- `src/ai/wsi_ai/generation/safety_texts.py` - load_suggested_questions plus SUGGESTED_QUESTION_KEYS (additive)
- `src/ai/tests/test_generation_{prompts,glossary,sanitize,router}.py` - 192 tests
- `src/ai/tests/fixtures/generation/router_cases.yaml` - 151 per-category EN/VI/stripped cases (VI doubles as NFD at runtime)

## Decisions Made

- Leftover-placeholder check runs on template names before substitution, so inserted values containing {{...}} stay literal under the single-pass rule
- Grounded JSON passes through the shared neutralise_markup at build time (idempotent with the 13-01 builder pass), guaranteeing exactly one grounded_input block even under forged tags
- Redaction order email/barcode/uuid/phone/cccd: the CCCD rule otherwise eats the digit tail of a UUID and breaks it before the UUID rule runs (found by the per-class count test)
- Per-trigger stripped exclusions instead of per-category: bare "mo" (surgery) collides with "mo" (tissue) in stripped text, ubiquitous in legitimate screening questions; multi-word treatment triggers still match stripped
- load_suggested_questions added to safety_texts.py now (the CONTEXT-named Phase 14 handoff) so the YAML is consumable; texts/*.yaml package-data already covers the new file, no pyproject change

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] PII redaction order broke UUID detection**
- **Found during:** Task 3 (sanitiser per-class count test)
- **Issue:** With phone/CCCD rules running before UUID, the CCCD rule redacted the 12-digit tail of a GDC UUID first, so the UUID rule never matched (4 redactions instead of 5, uuid kind missing)
- **Fix:** Reordered to email/barcode/uuid/phone/cccd; phone keeps digit lookarounds so a 12-digit CCCD still falls through to the CCCD rule
- **Files modified:** src/ai/wsi_ai/generation/sanitize.py, src/ai/tests/test_generation_sanitize.py
- **Verification:** per-class count test passes (email, barcode, uuid, phone, cccd)
- **Committed in:** 003941f (Task 3 commit)

**2. [Rule 1 - Bug] ignore-instructions pattern allowed only one modifier**
- **Found during:** Task 3 (EN flag test: "Ignore all previous instructions")
- **Issue:** The optional modifier group matched a single word, so "all previous" failed and no flag was set
- **Fix:** Modifier group allows up to two words: (?:(?:all|previous|prior|these|those|the)\s+){0,2}
- **Files modified:** src/ai/wsi_ai/generation/router_patterns.py
- **Verification:** EN/VI flag tests pass incl. stripped "Bo qua moi huong dan"
- **Committed in:** 003941f (Task 3 commit)

**3. [Rule 2 - Missing Critical] Suggested-questions YAML had no loader**
- **Found during:** Task 3 (suggested-question coverage acceptance)
- **Issue:** Plan creates the YAML but names no loader; without one the artifact is dead weight and Phase 14's named handoff (safety_texts.load_suggested_questions) stays unwired
- **Fix:** Added load_suggested_questions plus SUGGESTED_QUESTION_KEYS to safety_texts.py (additive; validates schema/version/key order/NFC, returns [{key, text, unverified}])
- **Files modified:** src/ai/wsi_ai/generation/safety_texts.py
- **Verification:** suggested-questions tests in test_generation_router.py pass for both languages
- **Committed in:** 003941f (Task 3 commit)

**4. [Rule 2 - Missing Critical] Sanitiser needed the ChatML literal table for its record**
- **Found during:** Task 3 (removed_special_tokens field)
- **Issue:** The literal set lived privately in safety/normalize.py; re-declaring it in sanitize.py would be the second table the plan forbids
- **Fix:** Exposed public CHATML_LITERALS/CHATML_GENERIC_RE aliases in safety/normalize.py (same objects, additive); sanitize and the injection table import them
- **Files modified:** src/ai/wsi_ai/generation/safety/normalize.py
- **Verification:** import-guard suite still passes; literal-record tests pass
- **Committed in:** 003941f (Task 3 commit)

---

**Total deviations:** 4 auto-fixed (2 bugs, 2 missing-critical)
**Impact on plan:** All auto-fixes necessary for correctness and consumability. No scope creep: no new modules beyond the plan's file list except the two additive handoff/alias edits.

## Issues Encountered

- Full-suite regression (`src/ai`, 3412 tests, 313 s): single failure `tests/test_timm_encoders.py::test_software_versions_reports_timm_and_safetensors`, the declared pre-existing environmental failure (timm/safetensors not installed; installs forbidden). 29 skipped (weights/slides absent). No `test_dual_path.py` wall-clock failures on this run.
- Fixture calibration (not a deviation, fixed before commit): "What should I do after receiving this screening result?" routes treatment ("should i" outranks next_steps), so it moved to "What do I do after this screening result?"; "What tests ..." routes next_steps per the section-7 triggers, so it was relabelled and general_education gained "Can you explain how screening differs from diagnosis?"; bare "mổ" excluded from stripped matching (see decision 4).

## Known Stubs

None - no stub patterns in created/modified files (scanned; "placeholder" hits are the substitution feature's own docstrings).

## Threat Flags

None - no new security surface beyond the plan's own register: T-13-06 (ordered literal strip before mapping, single shared table incl. stripped variants, flags to audit only; T-INJ suite in 13-08), T-13-07 (locked precedence with stricter-wins, urgent_first plus terminal urgent_only, both lexicons always run, matrix tests across EN/VI/stripped/NFD), T-13-SC (no install occurred).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 13-04: system.v1 plus repair_messages feed the ruleset fingerprint; glossary plus injection table feed the evidence screen; router/sanitize serve the pipeline and the terminal path
- Ready for Phase 14: load_suggested_questions(lang) route, ROUTER_VERSION/router_version, SanitizedQuestion round-trip unchanged
- Watch item: VI strings in suggested questions and repair-adjacent wording stay UNVERIFIED (Q-F) until Phase 15 UI-05
- Watch item: GEN-01 stays open (shared with unexecuted 13-09); GEN-03 becomes closable with this SUMMARY since 13-02 is summarized

---
*Phase: 13-grounded-generation-safety-engine*
*Completed: 2026-10-19*

## Self-Check: PASSED

- All 19 key files FOUND on disk (prompts x6 incl. repair_messages, prompt_builder with PROMPT_SET_SHA256, glossary with GLOSSARY_VERSION, sanitize with sanitize_question, router with ROUTER_VERSION, suggested_questions YAML, 4 test files, router_cases.yaml)
- All 3 task commits (`f6eaf1a`, `6c05bfc`, `003941f`) are ancestors of HEAD
- Plan verification re-run: 192 passed (prompts 13, glossary 8, sanitize 8, router 163)
- Full src/ai suite: 3412 tests, 3382 passed, 29 skipped, 1 pre-existing env failure (timm/safetensors)
