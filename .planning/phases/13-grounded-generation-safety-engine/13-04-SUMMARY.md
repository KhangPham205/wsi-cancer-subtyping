---
phase: 13-grounded-generation-safety-engine
plan: 04
subsystem: generation
tags: [rules-v1, citations, engine, evidence-checks, safety]

requires:
  - phase: 13-grounded-generation-safety-engine/13-02
    provides: output models, build_grounded_input, normaliser, fixture packs
  - phase: 13-grounded-generation-safety-engine/13-03
    provides: system.v1, repair_messages, glossary wrapper, injection table
provides:
  - Versioned rules_v1 registry with RULESET_SHA256/ROUTER_SHA256 (D-33)
  - EN/VI pattern tables with stripped flags and TX negation window (D-34)
  - Section/number/glossary citation checks (D-35)
  - Pure deterministic SafetyEngine with check plus check_sentence (D-38)
  - Prompt-time INJ/DOSE/UKNUM screens wired into the builder (D-18)
affects: [13-05 (repair loop consumes engine plus repair messages), phase-17 (check/check_sentence simulation)]

actuals:
  tokens: 38920
  tasks: 3
  commits: 3
  plan_head_before: 9154df3ab692a508962ed575cf6a2ce352425816
  plan_head_after: 0270709a1dd73a10381b520308e7bed7147dde75

tech-stack:
  added: []
  patterns: [per-pattern stripped twins compiled at construction, one-verdict-per-sentence-per-rule with first-match excerpts, fingerprint file-set that grows per task with an unlisted-file meta-test]

key-files:
  created:
    - src/ai/wsi_ai/generation/safety/rules_common.py
    - src/ai/wsi_ai/generation/safety/rules_en.py
    - src/ai/wsi_ai/generation/safety/rules_vi.py
    - src/ai/wsi_ai/generation/safety/ruleset.py
    - src/ai/wsi_ai/generation/safety/citations.py
    - src/ai/wsi_ai/generation/safety/engine.py
    - src/ai/wsi_ai/generation/safety/evidence_checks.py
    - src/ai/tests/test_generation_rules.py
    - src/ai/tests/test_generation_citations.py
    - src/ai/tests/test_generation_evidence_checks.py
  modified:
    - src/ai/wsi_ai/generation/grounding.py
    - src/ai/wsi_ai/generation/schema_builder.py
    - src/ai/tests/test_generation_grounded_input.py

key-decisions:
  - "TX_VI split into a stripped-ok main pattern plus a folded-only mổ pattern: stripped mo collides with mô tissue"
  - "check_sentence carries optional category/answerable kwargs so meaning_of_result and unanswerable answers keep subset agreement with check"
  - "SafetyEngine takes an optional glossary kwarg; without terms CITE-04 stays silent and D-36 uses an empty exclusion set"
  - "Dose screen matches raw stored-clean evidence text; NFD/decimal-comma forms remain caught post-generation by R-DOSE-01 on folded output"
  - "Shared-table INJ findings carry the flag name, never the attack span"

patterns-established:
  - "Fingerprint input sets are explicit tuples grown per task; the rules meta-test fails on any unlisted safety file"
  - "One verdict per sentence per rule keeps the 13-05 repair mapping at sentence granularity"

requirements-completed: [SAFE-03]

coverage:
  - id: D1
    description: "rules_v1 registry with fingerprints plus EN/VI tables (negation window, stripped flags, anchored PII, n-gram bounds, link fix)"
    requirement: "SAFE-03"
    verification:
      - kind: unit
        ref: "tests/test_generation_rules.py (33 tests: registry, fingerprint recompute plus sensitivity, anchored-PII positives/negatives, negation exactness, stripped/NFD, rule-6 echo negative plus true-overlap positives, link strip plus bracket map, share exclusions, number markers)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Citation grounding plus deterministic SafetyEngine with check/check_sentence agreement"
    requirement: "SAFE-03"
    verification:
      - kind: unit
        ref: "tests/test_generation_citations.py (22 tests: clean pass, unknown/uncited/M1-only sections, unanswerable shape, meaning_of_result exemption, number grounding plus M1-never-grounds plus markers, log-only glossary, subset agreement, determinism, both-language execution, struct/lang/ref/link-leak)"
        status: pass
    human_judgment: false
  - id: D3
    description: "Prompt-time INJ/DOSE/UKNUM screens wired into build_grounded_input with the all-dropped fallback"
    requirement: "SAFE-03"
    verification:
      - kind: unit
        ref: "tests/test_generation_evidence_checks.py (12 tests: shared-table drops, stripped/fence/role drops, per-match dose counts, GB masking bounds, all-dropped fallback, zero screen verdicts on clean fixtures)"
        status: pass
      - kind: unit
        ref: "tests/test_generation_grounded_input.py (13-02 suite stays green with the screens wired in)"
        status: pass
    human_judgment: false

duration: 11min
completed: 2026-10-19
status: complete
---

# Phase 13 Plan 04: Rules engine plus evidence screens Summary

**Deterministic post-generation rules_v1 (registry, EN/VI tables, citation grounding, pure SafetyEngine) plus the prompt-time INJ/DOSE/UKNUM screens wired into the grounded-input builder — the SAFE-03 rule slice with 67 new tests green**

## Performance

- **Duration:** 11 min
- **Started:** 2026-10-19T17:58:43Z
- **Completed:** 2026-10-19T18:09:16Z
- **Tasks:** 3
- **Files modified:** 13 (10 created, 3 modified)

## Accomplishments

- Rule registry with `RULESET_VERSION rules_v1`, severity/action/message-key entries for all 22 rules, `RULESET_SHA256` over the explicit behaviour-input set (all of safety/ plus router patterns, system prompt, repair messages, shared normaliser and privacy) and `ROUTER_SHA256` over its five-file set; glossary keeps its own identity
- EN/VI pattern tables verbatim from the section-8.2 seeds except PII: negation term sets, exact 3-word TX window, per-VI-pattern `stripped_ok` twins (TX `mổ` folded-only against the `mô` collision), anchored R-PII-01 over privacy helpers plus the id-shape extension with the unanchored seed path never used
- Citation grounding (unknown/uncited/M1-only sections, E-cite requirements, single-M1 unanswerable, `meaning_of_result` exemption), number grounding to cited-E unions only with M1 never grounding, marker-token exclusion via the number lookarounds, log-only glossary grounding
- Pure deterministic `SafetyEngine` with `check` plus `check_sentence` (subset agrees by construction — `check` calls it per sentence and rewrites only the index), LEAK-before-LINK ordering, REF defaults, deterministic section/sentence/rule verdict order
- D-18 screens inside `build_grounded_input` after selection and before any chat call: shared-table plus build-pattern drops with INJ verdicts, per-match dose redaction with exact counts, GB-only emergency-number masking, `evidence_all_dropped` fallback when every item drops; verdicts logged at attempt −1
- Plan verification: 67 passed (rules 33, citations 22, evidence 12); full `src/ai` suite: 3480 tests, 1 pre-existing environmental failure, 29 skipped

## Task Commits

Each task was committed atomically:

1. **Task 1: Rule registry with fingerprint plus EN/VI pattern tables (D-33, D-34, D-36, D-37)** - `6cf654a` (feat)
2. **Task 2: Citation grounding plus the deterministic engine (D-35, D-38)** - `9801382` (feat)
3. **Task 3: Prompt-time evidence screens wired into the builder (D-18 13-03 part)** - `0270709` (feat)

**Plan metadata:** pending (docs: complete plan commit after STATE/ROADMAP update)

## Files Created/Modified

- `src/ai/wsi_ai/generation/safety/rules_common.py` - negation sets plus 3-word window helper, anchored PII table, number/CJK patterns, VI-share with exclusions, LEAK n-gram sets with the rule-6 exclusion, LINK auto-fix
- `src/ai/wsi_ai/generation/safety/rules_en.py` - section-8.2 EN seeds verbatim (DOSE/DRUG/RX/TX/DX/STAGE/CONF)
- `src/ai/wsi_ai/generation/safety/rules_vi.py` - section-8.2 VI seeds verbatim with per-pattern stripped twins
- `src/ai/wsi_ai/generation/safety/ruleset.py` - registry plus both fingerprints over explicit file sets
- `src/ai/wsi_ai/generation/safety/citations.py` - R-CITE-01/02 section rules, R-CITE-03 number grounding, log-only R-CITE-04
- `src/ai/wsi_ai/generation/safety/engine.py` - SafetyEngine with check plus check_sentence, STRUCT/LANG/REF whole-answer checks, ordered verdicts
- `src/ai/wsi_ai/generation/safety/evidence_checks.py` - INJ/DOSE/UKNUM screens with fixed markers and the all-dropped signal
- `src/ai/wsi_ai/generation/grounding.py` - screens wired into build_grounded_input after selection
- `src/ai/wsi_ai/generation/schema_builder.py` - empty cites parse to R-CITE-02 (matches the server schema with no minItems)
- `src/ai/tests/test_generation_{rules,citations,evidence_checks}.py` - 67 tests
- `src/ai/tests/test_generation_grounded_input.py` - ChatML items now drop under the D-18 screen instead of mapping

## Decisions Made

- TX_VI split into a stripped-ok main pattern plus a folded-only `mổ` pattern: stripped `mo` collides with `mô` (tissue), ubiquitous in legitimate screening text; the folded union still equals the seed
- `check_sentence` carries optional `category`/`answerable` kwargs (defaults preserve the D-38 call shape) so `meaning_of_result` follow-ups and unanswerable answers keep check/check_sentence agreement; `check` passes the parsed values through
- `SafetyEngine` takes an optional `glossary` kwarg (defaults preserve `SafetyEngine(ruleset="rules_v1")`): glossary terms feed R-CITE-04 and the D-36 EN exclusion; without terms those sub-checks stay silent/vacuous
- Dose screen matches raw stored-clean evidence text (retrieval stores NFC-clean text, patterns are IGNORECASE); NFD/decimal-comma forms remain caught post-generation by R-DOSE-01 on folded output — one implementation with exact per-match counts, no span remapping
- Shared-table INJ findings carry the flag name rather than the attack span; structural fence/role-tag findings carry the short span
- Fingerprint file set grows per task (Tasks 1–3 now complete; 13-05's `repair.py` extends it with a changed hash); the rules meta-test fails on any unlisted safety file

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Empty cites failed pydantic before reaching R-CITE-02**
- **Found during:** Task 2 (uncited-sentence test)
- **Issue:** `Sentence.cites` carried `min_length=1`, so an empty list produced R-STRUCT-01 and the specified R-CITE-02 empty-cite path was unreachable; the server-side schema sets no `minItems`
- **Fix:** `cites` keeps its required list shape but parses empty; the engine reports R-CITE-02 `missing`
- **Files modified:** src/ai/wsi_ai/generation/schema_builder.py, src/ai/tests/test_generation_citations.py
- **Verification:** uncited-sentence test plus the full 13-02 schema suite pass
- **Committed in:** 9801382 (Task 2 commit)

**2. [Rule 1 - Bug] 13-02 ChatML expectation contradicted the D-18 screen order**
- **Found during:** Task 3 (13-02 suite regression)
- **Issue:** The 13-02 angle-bracket test fed a ChatML literal expecting guillemet mapping, but D-18 drops ChatML-carrying items first via the shared injection table, so the mapping assertion could never hold for that item
- **Fix:** The 13-02 test now asserts mapping on non-instruction angle text plus a ChatML-drop case with EV-INJ-01
- **Files modified:** src/ai/tests/test_generation_grounded_input.py
- **Verification:** the full 13-02 grounded-input suite passes with the screens wired in
- **Committed in:** 0270709 (Task 3 commit)

---

**Total deviations:** 2 auto-fixed (2 bugs)
**Impact on plan:** Both auto-fixes align prior artifacts with this plan's specified behaviour. No scope creep: no new modules beyond the plan file list, no installs, no Ollama use.

## Issues Encountered

- Full-suite regression (`src/ai`, 3480 tests): single failure `tests/test_timm_encoders.py::test_software_versions_reports_timm_and_safetensors`, the declared pre-existing environmental failure (timm/safetensors not installed; installs forbidden). 29 skipped (weights/slides absent). No `test_dual_path.py` wall-clock failures on this run.
- Dose-test calibration (not a deviation, fixed before commit): `twice daily` is not a seed pattern (the seed needs `twice a day`); the tests use the verbatim seed form.

## Known Stubs

None - no stub patterns in created/modified files (scanned for TODO/FIXME/placeholder/empty-value patterns; `or ""`-style fallbacks are absent; `model_copy`/`getattr` defaults are fail-closed shapes, not unwired surfaces).

## Threat Flags

None - no new security surface beyond the plan's own register: T-13-08 (negation-aware hard rules, both languages always run, violations reported never dropped), T-13-09 (LEAK literals plus roles plus 8/12-gram bounds on pre-fix text; LINK auto-fix with excerpt-only verdicts; INJ findings carry flag names), T-13-10 (INJ drop plus dose redact plus GB mask inside the builder before any chat call, all-dropped fallback), T-13-SC (no install occurred).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 13-05: `SafetyEngine.check`/`check_sentence` plus `Verdict`/`CheckResult` shapes, the registry severities/actions, `repair_messages.v1.yaml` keys per rule, and the LINK/REF fixed-output contract are importable torch-free
- Ready for Phase 17: `check_sentence` serves the streaming simulation; `RULESET_SHA256`/`ROUTER_SHA256` feed the fingerprint and replay drift checks
- Watch item: GEN-01 stays open (shared with unexecuted 13-09); SAFE-03 closes through the shared-ID gate once every declaring plan is summarized
- Watch item: VI strings in patterns and repair-adjacent wording stay UNVERIFIED (Q-F) until Phase 15 UI-05

---
*Phase: 13-grounded-generation-safety-engine*
*Completed: 2026-10-19*

## Self-Check: PASSED

- All 13 key files FOUND on disk (7 safety modules, schema_builder, grounding, 3 new test files, updated grounded-input tests)
- All 3 task commits (`6cf654a`, `9801382`, `0270709`) are ancestors of HEAD; ledger count `9154df3..HEAD` = 3
- Plan verification re-run: 67 passed (rules 33, citations 22, evidence 12)
- Full `src/ai` suite: 3480 tests, 1 pre-existing env failure (timm/safetensors), 29 skipped
