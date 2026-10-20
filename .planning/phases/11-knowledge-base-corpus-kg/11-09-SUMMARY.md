---
phase: 11-knowledge-base-corpus-kg
plan: 09
subsystem: governance
tags: [curated-registry, allowlist, excluded-sources, review-records, glossary, first-party]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg (11-05)
    provides: "sources validate CLI, V1-V15 registry rules, G1-G4 guards, glossary model"
  - phase: 11-knowledge-base-corpus-kg (CORPUS research)
    provides: "licence table, per-source section lists and evidence, 20-document allowlist, governance"
provides:
  - "Curated git-tracked knowledge/ tree: 20 v1 entries proposed (BYT pending_acquisition), 2 first-party entries, 14 excluded with evidence, 22 review records, gloss_v1 (53 terms), EN/VI explainers, lock, CHANGELOG, README"
  - "test_knowledge_repo_content.py: 9 KB-01 repo-content gates, all passing"
affects: [11-28, 11-29, 11-30, 11-31, 12-graphrag-retrieval, 13-grounded-generation-safety-engine]

# Actuals (#2632) — same estimateTokens scale as the plan's estimate (chars/4 over the realized diff)
actuals:
  tokens: 32454
  tasks: 3
  commits: 3
plan_head_before: f1d9602f8834d56fb0c4876dd36b96a51746f322
plan_head_after: 600110b016cd7cf2b5dbd42a78726dcd0069a06d

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Curated YAML: quoted free text, true/false literals only, no fetch: key, quotes <= 300 chars"

key-files:
  created:
    - knowledge/sources.yaml
    - knowledge/sources.lock.yaml
    - knowledge/CHANGELOG.md
    - knowledge/README.md
    - knowledge/reviews/_TEMPLATE.md
    - knowledge/reviews/approvals/README.md
    - knowledge/reviews/nci_pdq_nsclc_treatment_hp.md
    - knowledge/reviews/nci_pdq_nsclc_treatment_patient.md
    - knowledge/reviews/nci_fs_pathology_reports.md
    - knowledge/reviews/nci_biomarker_testing.md
    - knowledge/reviews/nci_cancer_staging.md
    - knowledge/reviews/nci_dictionary_terms.md
    - knowledge/reviews/cdc_lung_cancer_basics.md
    - knowledge/reviews/cdc_lung_cancer_symptoms.md
    - knowledge/reviews/cdc_lung_cancer_treatment.md
    - knowledge/reviews/pmc5876647_inamura2018_ihc.md
    - knowledge/reviews/pmc5581350_inamura2017_who.md
    - knowledge/reviews/pmc8141968_kcpsg2021_biomarker.md
    - knowledge/reviews/pmc10948551_hofman2024_molpath.md
    - knowledge/reviews/pmc8525055_guirado2022_mdt.md
    - knowledge/reviews/pmc10608158_lalic2023_sampling.md
    - knowledge/reviews/statpearls_nbk519578_luad.md
    - knowledge/reviews/statpearls_nbk564510_lusc.md
    - knowledge/reviews/nhs_lung_cancer_symptoms.md
    - knowledge/reviews/nhs_lung_cancer_tests_next_steps.md
    - knowledge/reviews/byt_qd4825_2018_nsclc_vi.md
    - knowledge/reviews/firstparty_ai_output_explainer_en.md
    - knowledge/reviews/firstparty_ai_output_explainer_vi.md
    - knowledge/glossary/nsclc_terms.en-vi.yaml
    - knowledge/firstparty/ai_output_explainer.en.md
    - knowledge/firstparty/ai_output_explainer.vi.md
    - src/ai/tests/test_knowledge_repo_content.py
  modified: []

key-decisions:
  - "BYT registry URL stays the luatvietnam page with a replace-on-acquisition note: no verified .gov.vn host exists (CORPUS 3.12); honesty over the plan's literal official-URL wording"
  - "Dictionary entry carries the 31 API-verified terms from CORPUS 3.2, not approx 50; count honesty over the estimate"
  - "All 22 live entries drafted proposed/pending_acquisition with proposed_by claude-assisted; zero approval fields until the student instructs (D-15)"
  - "NHS entries display_allowed false (grounding-only, R-12); CDC and StatPearls display_translation false"

patterns-established:
  - "Review records: D-15 front matter plus licence-evidence blockquote (<= 300 chars), URL, date, section rationale, jurisdiction notes"

requirements-completed: [KB-01]

# Coverage metadata (#1602) — one entry per shipped deliverable
coverage:
  - id: D1
    description: "knowledge/ tree passes sources validate (registry V1-V15, G1-G4 guards, glossary)"
    requirement: "KB-01"
    verification:
      - kind: other
        ref: "PYTHONPATH=src/ai python -m wsi_ai.knowledge.sources validate (exit 0, ok true)"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_repo_content.py#test_repo_registry_validates"
        status: pass
    human_judgment: false
  - id: D2
    description: "20 v1 entries proposed (BYT pending_acquisition), 2 first-party entries, 14 excluded entries with evidence"
    requirement: "KB-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_repo_content.py#test_v1_allowlist_ids_present"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_repo_content.py#test_excluded_entries_present_with_evidence"
        status: pass
    human_judgment: true
    rationale: "Licence-choice and section-rule fidelity to the research needs the student review at 11-29; tests assert presence and shape only"
  - id: D3
    description: "22 review records with matching D-15 front matter, plus _TEMPLATE.md and approvals/README.md"
    requirement: "KB-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_repo_content.py#test_every_v1_entry_has_review_record"
        status: pass
    human_judgment: true
    rationale: "Evidence-quote and rationale fidelity needs the student review at 11-29; the test asserts presence and front-matter match only"
  - id: D4
    description: "Glossary gloss_v1 (53 NFC terms) and EN/VI explainers (marker line 1, 342/561 words, key phrases, labels match task config)"
    requirement: "KB-01"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_knowledge_repo_content.py#test_repo_glossary_min_40_nfc"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_repo_content.py#test_firstparty_explainers_marker_and_length"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_knowledge_repo_content.py#test_labels_match_task_config"
        status: pass
    human_judgment: false
  - id: D5
    description: "VI explainer and VI glossary wording quality"
    requirement: "KB-01"
    verification: []
    human_judgment: true
    rationale: "VI clinical wording stays UNVERIFIED until a Vietnamese medical reviewer is assigned (Q-F); no test can assert translation quality"

# Metrics
duration: 12 min
completed: 2026-10-18
status: complete
---

# Phase 11 Plan 09: Curated knowledge/ tree Summary

**Authored the git-tracked `knowledge/` registry (20 v1 entries proposed, BYT pending; 2 first-party; 14 excluded with evidence), 22 D-15 review records, the 53-term `gloss_v1` glossary, EN/VI AI-output explainers, lock/CHANGELOG/README, and 9 passing repo-content gates — `sources validate` exits 0**

## Performance

- **Duration:** 12 min
- **Started:** 2026-10-18T18:20:08Z
- **Completed:** 2026-10-18T18:31:35Z
- **Tasks:** 3
- **Files modified:** 32

## Accomplishments

- Content tracer: minimal real tree (one NCI entry, review, lock, CHANGELOG, README) passing `sources validate` with the test skeleton
- Full allowlist: 20 v1 entries with CORPUS licences, section include/exclude rules and refetch cadences; 2 first-party MIT repo entries; 14 excluded entries each with reason, evidence URL, quote and check date
- 22 review records with D-15 front matter (dosage_scan_count null), licence-evidence quotes, section rationale and jurisdiction notes, plus `_TEMPLATE.md` and `approvals/README.md`
- Glossary `gloss_v1` (53 NFC terms, unique ids/vi, UNVERIFIED) and EN/VI explainers (342/561 words, G4 marker, association-not-localisation, confidence-not-severity, VI UNVERIFIED)
- 9 repo-content tests green with 0 skipped; full `src/ai` suite green; `validate` reports `proposed 21, pending_acquisition 1, excluded 14`

## Task Commits

Each task was committed atomically:

1. **Task 1: Content tracer** - `eecf3cd` (feat)
2. **Task 2: All 20 v1 entries, first-party, excluded, 22 review records** - `99fecb6` (feat)
3. **Task 3: Glossary, explainers, remaining tests** - `600110b` (feat)

**Plan metadata:** committed separately (docs: complete plan)

## Files Created/Modified

- `knowledge/sources.yaml` - the curated v1 allowlist, first-party and excluded entries (999 lines)
- `knowledge/sources.lock.yaml` - empty pins file (`sources-lock/1.0`)
- `knowledge/CHANGELOG.md` - `## 2026.10.0` heading
- `knowledge/README.md` - layout, governance flow, guards, commands
- `knowledge/reviews/*.md` - 22 review records plus `_TEMPLATE.md`
- `knowledge/reviews/approvals/README.md` - supervisor record format and rules
- `knowledge/glossary/nsclc_terms.en-vi.yaml` - gloss_v1, 53 terms
- `knowledge/firstparty/ai_output_explainer.{en,vi}.md` - project-authored explainers
- `src/ai/tests/test_knowledge_repo_content.py` - 9 KB-01 repo-content gates

## Decisions Made

- BYT registry URL stays the luatvietnam page with a replace-on-acquisition note: no verified .gov.vn host exists (CORPUS 3.12); honesty over the plan's literal official-URL wording (deviation 1).
- Dictionary entry carries the 31 API-verified terms from CORPUS 3.2, not approx 50; count honesty over the estimate (deviation 2).
- All 22 live entries drafted proposed/pending_acquisition with `proposed_by: claude-assisted`; zero approval fields until the student instructs (D-15).
- NHS entries `display_allowed: false` (grounding-only, R-12); CDC and StatPearls `display_translation: false`; StatPearls and BYT licences left unverified with re-verification notes.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Correctness] BYT entry keeps the luatvietnam URL instead of an official .gov.vn URL**
- **Found during:** Task 2 (BYT entry)
- **Issue:** Task 2 requires an official .gov.vn URL, but CORPUS 3.12 records that no stable official host was found (Da Nang link 404s, Song Ma PDF 500s, Tuyen Quang lists a .doc). Inventing a .gov.vn URL would be unverified data in a governance file.
- **Fix:** Used the CORPUS 5.3 example URL with the replace-on-acquisition note already in the review record; status stays `pending_acquisition` so V13 never fires.
- **Files modified:** knowledge/sources.yaml, knowledge/reviews/byt_qd4825_2018_nsclc_vi.md
- **Verification:** `sources validate` exits 0; no invented URL anywhere
- **Committed in:** 99fecb6 (part of task commit)

**2. [Rule 2 - Correctness] Dictionary entry lists 31 verified terms, not approx 50**
- **Found during:** Task 2 (nci_dictionary_terms api.terms)
- **Issue:** CORPUS 3.2 verifies exactly 31 terms to exist; the approx-50 figure counts unverified additions. Adding 19 unverified terms would put unconfirmed API data in the registry.
- **Fix:** Listed the 31 verified terms with topics and labels; review record notes TTF-1/napsin/formalin live in the glossary instead.
- **Files modified:** knowledge/sources.yaml, knowledge/reviews/nci_dictionary_terms.md
- **Verification:** `sources validate` exits 0; `test_v1_allowlist_ids_present` passes
- **Committed in:** 99fecb6 (part of task commit)

---

**Total deviations:** 2 auto-fixed (2 correctness)
**Impact on plan:** Both keep unverified data out of governance files. No scope creep; all must-have truths hold.

## Issues Encountered

- Typo `CC-BY-NC-NC-ND-4.0` in the StatPearls LUAD review front matter, caught before verification and fixed inline (licence id now `CC-BY-NC-ND-4.0`).
- The `glossary.py` `UserWarning` (Field name "schema" shadows parent) is pre-existing 11-05 code, out of scope, left alone.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Ready for 11-28 (acquisition, pins, student downloads) and 11-29 (dry-run normalisation, student review, approvals, activation). Entries are proposed/pending with null dosage counts and unset HTML selectors, exactly as 11-02/11-29 expect.
- KB-01 holds at I,S on the real tree; activation (SC-1 fully) is 11-29. The shared-ID gate keeps KB-01 open until the sibling plans finish.
- Pre-existing full-suite skips (ResNet weights not installed) are unrelated to this plan.

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-18*

## Self-Check: PASSED

- FOUND: `knowledge/sources.yaml` (999 lines, 36 entries: 21 proposed, 1 pending_acquisition, 14 excluded)
- FOUND: 23 `knowledge/reviews/*.md` files (22 records + _TEMPLATE.md)
- FOUND: `knowledge/glossary/nsclc_terms.en-vi.yaml` (53 terms), both explainers (342/561 words)
- FOUND: commits `eecf3cd`, `99fecb6`, `600110b` (ancestors of HEAD)
- Task verifies re-run: `sources validate` exit 0 (`ok: true`); repo-content suite 9 passed, 0 skipped; full `src/ai` suite exit 0
- Acceptance: `list --status excluded` prints 14; `ls reviews/*.md | grep -v _TEMPLATE | wc -l` prints 22; `grep -cE "approved_by:"` prints 0; `-rs` reports 0 skipped; `head -1` prints the G4 marker
