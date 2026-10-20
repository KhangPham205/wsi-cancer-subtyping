---
phase: 11-knowledge-base-corpus-kg
plan: 30
subsystem: knowledge
tags: [real-data, curated-kg, ncit, evs, find-quote, student-review, vi-aliases, kg-validated]

# Dependency graph
requires:
  - phase: 11-knowledge-base-corpus-kg plan 11-20
    provides: kg-schema/1.0 validator, compile_kg, kg find-quote/validate CLI
  - phase: 11-knowledge-base-corpus-kg plan 11-29
    provides: 21 active sources, normalised corpus at norm-1.1.0, student activation
provides:
  - reviewed KG v1 (52 nodes, 81 active + 1 retired edges, resolution 1.0) for the 11-31 index build
  - repo KG gates (test_knowledge_kg_repo.py) and the verbatim Task 2 review record
  - display_allowed curation on the 18 quotable active sources (V7-consistent)
affects: [11-31 real index build (compiles this KG), 11-32 docs and ADRs, Phase 12 retrieval]

# Actuals (#2632) — pairs with the plan's `estimate` to calibrate future estimates.
# Same estimateTokens scale (chars/4 over the realized diff), never a harness token count.
actuals:
  tokens: 31000
  tasks: 3
  commits: 2
  plan_head_before: 6cb6d78f7c9e035cd1c6d0c8edbcd5e51e69adc
  plan_head_after: b61e5dd

# Tech tracking
tech-stack:
  added: []
  patterns: [anchor-extracted-verbatim-quotes, draft-then-review-kg-curation, display_allowed-explicit-per-11-20-precedent]

key-files:
  created: [knowledge/kg/nsclc_luad_lusc.kg.yaml, src/ai/tests/test_knowledge_kg_repo.py,
    .planning/phases/11-knowledge-base-corpus-kg/11-30-SUMMARY.md]
  modified: [knowledge/sources.yaml, knowledge/CHANGELOG.md,
    knowledge/glossary/nsclc_terms.en-vi.yaml,
    src/ai/tests/fixtures/generation/version_pins.json]

key-decisions:
  - "Student approved all 82 draft edges (verbatim 'approve all', scope 'Yes, all of it (Recommended)', reviewer HungPham-VNU): 81 active, 1 retired by the executor to keep the next_step DAG (D-31)"
  - "display_allowed: true asserted on exactly the 18 quotable active sources under approval (a) (V7-consistent, 11-20 precedent); NHS-symptoms and first-party stay excluded from evidence"
  - "KG-02 gates green at R (resolve + v1-size exit 0, 81 active edges, resolution 1.0); formal mark-complete waits for 11-31 (shared-ID gate, 0/1 ready)"
  - "VI clinical wording stays UNVERIFIED pending a clinician (Q-F): glossary review.status untouched; KG vi_review is STUDENT_REVIEWED for the review act only"

patterns-established:
  - "Anchor-span quote extraction: candidate quotes are extracted from full_text by anchors (byte-verbatim by construction), then confirmed with the real kg find-quote CLI per kept quote (82/82 count=1 log kept in git-ignored working notes)"
  - "Draft-stage validation triage: orphan/active-only and proposed-edge findings are the designed pre-review state; the draft proof is the find-quote log, the gate proof is the post-review validate"

requirements-completed: [KG-02]

# Coverage metadata (#1602) — one entry per shipped deliverable.
coverage:
  - id: D1
    description: "Reviewed KG v1: 52 nodes, 81 active + 1 retired edges, every active quote resolves exactly once (rate 1.0), v1 size gate passes"
    requirement: "KG-02"
    verification:
      - kind: other
        ref: "kg validate --resolve (exit 0, 81/81 resolved) + kg validate --resolve --v1-size (exit 0)"
        status: pass
    human_judgment: false
  - id: D2
    description: "Student per-edge review recorded verbatim with reviewer name; all 82 edges decided"
    requirement: "KG-02"
    verification: []
    human_judgment: true
    rationale: "The review itself is a human governance act: automation verified the transcription (reviewer name, per-edge scope) but cannot vouch that the student judged each quote"
  - id: D3
    description: "Repo KG gates: schema/label/reviewers/resolution tests green"
    requirement: "KG-02"
    verification:
      - kind: unit
        ref: "tests/test_knowledge_kg_repo.py (3 passed)"
        status: pass
    human_judgment: false
  - id: D4
    description: "display_allowed curation on 18 sources; sources validate green with kg ok"
    requirement: "KG-02"
    verification:
      - kind: other
        ref: "sources validate (exit 0, 21 active, kg ok)"
        status: pass
    human_judgment: false

# Metrics
duration: 2 executor sessions, 2026-10-20 (Task 1 draft + checkpoint, Task 3 apply)
completed: 2026-10-20
status: complete
---

# Phase 11 Plan 30: Curated KG v1 Summary

**Student-reviewed KG v1 for LUAD/LUSC: 52 nodes, 81 active + 1 retired quote-resolved edges, both KG-02 gates green, reviewer HungPham-VNU.**

## Performance

- **Duration:** 2 executor sessions, both 2026-10-20 (Task 1 draft + Task 2 checkpoint; Task 3 apply)
- **Started:** 2026-10-20 (11-29 complete at `6cb6d78`)
- **Completed:** 2026-10-20
- **Tasks:** 3 (1 auto + 1 blocking-human checkpoint + 1 auto)
- **Files modified:** 6 (production commits `18e6d2d` + `7ccf921`)

## Accomplishments

- Task 1 (`18e6d2d`): drafted KG v1 from the pinned corpus — 52 nodes, 82 `proposed` edges over all 8 D-30 relations, every quote resolved exactly once with `kg find-quote` (82/82 CLI-confirmed), 20 NCIt codes EVS-verified (version `26.09d`), 19 KG-driven glossary terms added (VI UNVERIFIED).
- Task 2: student reply recorded verbatim below; no `reviewed_by` written before it.
- Task 3 (`7ccf921`): applied the review — 81 edges `active` with `reviewed_by HungPham-VNU` / `2026-10-20`, 1 edge retired to preserve the `next_step` DAG; `display_allowed: true` on the 18 quotable actives; `vi_review STUDENT_REVIEWED`; repo KG tests created (3 passed). `kg validate --resolve` and `--resolve --v1-size` both exit 0 (resolution 81/81 = 1.0); `sources validate` exits 0 with `kg: ok`.

## Task Commits

Each task was committed atomically:

1. **Task 1: Draft KG v1 (nodes, EVS codes, VI names, 82 find-quote-backed proposed edges)** - `18e6d2d` (feat)
2. **Task 2: [STUDENT] Review every KG edge and VI alias** — no commit (human reply; recorded below)
3. **Task 3: Apply review, display_allowed curation, KG-02 gate, repo KG tests** - `b61e5dd` (feat; includes the generation glossary-pin refresh below)

**Plan metadata:** this SUMMARY + STATE/ROADMAP/REQUIREMENTS update (docs commit follows).

## Task 2 record (student replies 2026-10-20, verbatim)

Reply 1:

> approve all

Reply 2 (scope confirmation — "Does "approve all" cover everything below, recorded with reviewer name HungPham-VNU?", where "everything" was defined as: all 82 edges approved; all VI names/aliases accepted as drafted, staying marked UNVERIFIED pending a Vietnamese-speaking clinician; (a) display_allowed on the 18 quotable sources approved; (b) pre-review validation state accepted):

> Yes, all of it (Recommended)

Interpretation (transcribed): every one of the 82 draft edges approved, reviewer name `HungPham-VNU` (not on the AI-name denylist; `kg validate` reports no `ai_reviewer`). No declines, no per-edge exceptions, no alias corrections. The drafted VI wording is accepted as drafted and stays UNVERIFIED — this is not a clinician validation (Q-F).

### Per-edge decisions (every edge id)

Student decision for all 82: **approve**. Applied status (81 active; 1 retired by the executor, see Deviations):

| Edge id | Decision | Applied |
|---|---|---|
| e:luad.is_a.nsclc | approve | active |
| e:lusc.is_a.nsclc | approve | active |
| e:luad.has_feature.gland_formation | approve | active |
| e:luad.has_feature.mucin_production | approve | active |
| e:luad.has_feature.lepidic_pattern | approve | active |
| e:luad.has_feature.acinar_pattern | approve | active |
| e:luad.has_feature.papillary_pattern | approve | active |
| e:luad.has_feature.micropapillary_pattern | approve | active |
| e:luad.has_feature.solid_pattern | approve | active |
| e:lusc.has_feature.keratinization | approve | active |
| e:lusc.has_feature.intercellular_bridges | approve | active |
| e:lusc.has_feature.basaloid_pattern | approve | active |
| e:luad.marker_positive.ttf1 | approve | active |
| e:luad.marker_positive.napsin_a | approve | active |
| e:lusc.marker_positive.p40 | approve | active |
| e:lusc.marker_positive.ck56 | approve | active |
| e:lusc.marker_positive.p63 | approve | active |
| e:luad.marker_negative.p40 | approve | active |
| e:luad.marker_negative.p63 | approve | active |
| e:lusc.marker_negative.ttf1 | approve | active |
| e:nsclc.confirmed_by.biopsy | approve | active |
| e:nsclc.confirmed_by.pathology_review | approve | active |
| e:nsclc.confirmed_by.bronchoscopy | approve | active |
| e:nsclc.confirmed_by.mediastinoscopy | approve | active |
| e:luad.confirmed_by.pathology_review | approve | active |
| e:luad.confirmed_by.bronchoscopy | approve | active |
| e:luad.confirmed_by.fna_biopsy | approve | active |
| e:luad.confirmed_by.mediastinoscopy | approve | active |
| e:luad.confirmed_by.transthoracic_biopsy | approve | active |
| e:luad.confirmed_by.pet_scan | approve | active |
| e:luad.confirmed_by.chest_ct | approve | active |
| e:luad.confirmed_by.brain_mri | approve | active |
| e:luad.confirmed_by.ebus_tbna | approve | active |
| e:luad.confirmed_by.surgical_biopsy | approve | active |
| e:lusc.confirmed_by.pathology_review | approve | active |
| e:lusc.confirmed_by.pet_scan | approve | active |
| e:lusc.confirmed_by.chest_ct | approve | active |
| e:lusc.confirmed_by.brain_mri | approve | active |
| e:lusc.confirmed_by.ebus_tbna | approve | active |
| e:lusc.confirmed_by.mediastinoscopy | approve | active |
| e:lusc.confirmed_by.bronchoscopy | approve | active |
| e:lusc.confirmed_by.fna_biopsy | approve | active |
| e:luad.typically_tested_for.egfr | approve | active |
| e:luad.typically_tested_for.alk | approve | active |
| e:luad.typically_tested_for.ros1 | approve | active |
| e:luad.typically_tested_for.ret | approve | active |
| e:luad.typically_tested_for.kras | approve | active |
| e:luad.typically_tested_for.braf | approve | active |
| e:luad.typically_tested_for.met | approve | active |
| e:luad.typically_tested_for.her2 | approve | active |
| e:luad.typically_tested_for.ntrk | approve | active |
| e:luad.typically_tested_for.pdl1_testing | approve | active |
| e:lusc.typically_tested_for.pdl1_testing | approve | active |
| e:nsclc.typically_tested_for.molecular_testing | approve | active |
| e:luad.typically_tested_for.molecular_testing | approve | active |
| e:nsclc.referred_to.pathologist | approve | active |
| e:lusc.referred_to.pathologist | approve | active |
| e:luad.referred_to.pathologist | approve | active |
| e:luad.referred_to.pulmonologist | approve | active |
| e:luad.referred_to.thoracic_surgeon | approve | active |
| e:luad.referred_to.medical_oncologist | approve | active |
| e:luad.referred_to.radiation_oncologist | approve | active |
| e:luad.referred_to.radiologist | approve | active |
| e:lusc.referred_to.pulmonologist | approve | active |
| e:lusc.referred_to.thoracic_surgeon | approve | active |
| e:lusc.referred_to.medical_oncologist | approve | active |
| e:lusc.referred_to.radiation_oncologist | approve | active |
| e:tumor_board.referred_to.pathologist | approve | active |
| e:tumor_board.referred_to.pulmonologist | approve | active |
| e:tumor_board.referred_to.thoracic_surgeon | approve | active |
| e:tumor_board.referred_to.medical_oncologist | approve | active |
| e:tumor_board.referred_to.radiation_oncologist | approve | active |
| e:tumor_board.referred_to.radiologist | approve | active |
| e:tumor_board.referred_to.molecular_biologist | approve | active |
| e:biopsy.referred_to.pathologist | approve | active |
| e:bronchoscopy.referred_to.pulmonologist | approve | active |
| e:diagnosis_confirmation.referred_to.pathologist | approve | active |
| e:specialist_referral.next_step.diagnosis_confirmation | approve | active |
| e:diagnosis_confirmation.next_step.staging_workup | approve | active |
| e:diagnosis_confirmation.next_step.second_opinion | approve | active |
| e:staging_workup.next_step.tumor_board | approve | active |
| e:tumor_board.next_step.specialist_referral | approve | **retired by executor (next_step cycle; see Deviations)** |

## Task 1 record: draft counts

Nodes by type: Subtype 3, HistologicFeature 10, IHCMarker 5, MolecularTest 11,
DiagnosticProcedure 11, SpecialistRole 7, CarePathwayStep 5 — total 52 (gate 40–70).
Proposed edges by relation: is_a 2, has_feature 10, marker_positive 5, marker_negative 3,
confirmed_by 22, typically_tested_for 13, referred_to 22, next_step 5 — total 82.
Dropped candidates (never padded, KGS rule): keratin_pearls node (no quotable body sentence),
ki67 6th marker (zero corpus hits), duplicate PD-L1 marker node (covered by the test node),
cryobiopsy node (heading-only mention), follow_up node (no follow-up sentence in corpus),
lusc napsin-negative edge (no resolving quote), lusc EGFR-testing edge (mutations rare <5%,
would mislead), lusc radiologist edge (no role-naming quote), reverse staging→diagnosis link
(would cycle), over-long gland sentence (re-backed shorter), NGS 11th test node (budget kept at 52).
All 11 recorded with reasons in the git-ignored review package
(`data/knowledge/review/kg_v1_review.md`, 82 per-edge rows + node table).

## Task 3 record: review application and gates

- All 82 edges: `reviewed_by HungPham-VNU`, `reviewed_at 2026-10-20`; 81 `active`,
  1 `retired` (cycle fix, see Deviations). `grep -c "status: proposed"` prints 0.
- `kg_label` is the exact D-33 string; `vi_review {STUDENT_REVIEWED, HungPham-VNU,
  2026-10-20}`. Glossary `review.status` stays UNVERIFIED (VI clinical wording, Q-F).
- Approval (a): `display_allowed: true` on exactly the 18 quotable actives (6 NCI, 3 CDC,
  6 PMC, 2 StatPearls, NHS tests); NHS-symptoms (explicit false, R-12) and both first-party
  explainers untouched and still excluded from evidence.
- `kg validate --resolve` → exit 0: 52 nodes, 81 active + 1 retired, 81/81 quotes resolved,
  rate 1.0, no warnings. `kg validate --resolve --v1-size` → exit 0 (no `## KG shortfall`
  needed: 81 active edges within 80–140). `sources validate` → exit 0 (21 active, `kg: ok`).
- Plan verify command (Task 3 `<verify>`, run verbatim) passes, including
  `tests/test_knowledge_kg_repo.py` (3 passed).
- Full per-edge review table with verbatim quotes lives git-ignored at
  `data/knowledge/review/kg_v1_review.md` (licensed quotes never committed).

## Files Created/Modified

- `knowledge/kg/nsclc_luad_lusc.kg.yaml` - KG v1: 52 nodes, 81 active + 1 retired edges (created Task 1, reviewed Task 3)
- `src/ai/tests/test_knowledge_kg_repo.py` - repo KG gates: schema/label/reviewers/resolution (created Task 3)
- `knowledge/sources.yaml` - `display_allowed: true` on the 18 quotable actives (Task 3, approval a)
- `knowledge/CHANGELOG.md` - `## 2026.10.0` bullet for the review + KG v1 (Task 3)
- `knowledge/glossary/nsclc_terms.en-vi.yaml` - 19 KG-driven terms, VI UNVERIFIED (Task 1)
- `src/ai/tests/fixtures/generation/version_pins.json` - refreshed glossary sha pin (Task 3, deviation 2)
- `data/knowledge/review/kg_v1_review.md` - git-ignored per-edge review package (Task 1, not committed)

## Decisions Made

- Student approved all 82 draft edges with reviewer name HungPham-VNU (verbatim replies above; denylist passes) — 81 activated, 1 retired for DAG validity with the reason recorded here and in the CHANGELOG.
- `display_allowed: true` asserted under approval (a); V7-consistent (every target has truthy `display_excerpt`); same fix shape as the 11-20 synthetic-registry Rule-2.
- KG-02: all R gates pass (`--resolve` and `--v1-size` exit 0, 81 active edges, resolution 1.0) — reported Complete at R; the formal REQUIREMENTS mark-complete waits for 11-31, which also declares KG-02 (shared-ID gate: 0/1 ready).
- VI clinical wording stays UNVERIFIED pending a Vietnamese-speaking clinician (Q-F); the STUDENT_REVIEWED flag records the review act only — no clinician-validated claim is made anywhere.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Drafted next_step edges formed a cycle; retired one approved edge**
- **Found during:** Task 3 (first `sources validate` after applying the review)
- **Issue:** the drafted chain referral → diagnosis → staging → board → referral (via
  `e:tumor_board.next_step.specialist_referral`, the onward-referral link) closes a loop;
  D-31 requires the `next_step` subgraph to be a DAG, so `sources validate` / `kg validate`
  reported `next_step_cycle` and no gate could pass.
- **Fix:** `e:tumor_board.next_step.specialist_referral` set to `retired` (reviewed_by/at kept,
  evidence kept in YAML and compiled evidence-free per D-32). The other four next_step links
  and all 81 remaining edges are active as approved.
- **Files modified:** knowledge/kg/nsclc_luad_lusc.kg.yaml
- **Verification:** `sources validate` exit 0 (`kg: ok`); `kg validate --resolve --v1-size` exit 0
- **Committed in:** b61e5dd (Task 3 commit)

**2. [Rule 3 - Blocking] Phase-13 version pins failed after the KG glossary extension**
- **Found during:** Task 3 (full `src/ai` suite run)
- **Issue:** the 19 KG-driven glossary terms changed `knowledge/glossary/nsclc_terms.en-vi.yaml`
  bytes, so Phase 13's D-64 pin tests failed (`test_versioned_artifacts_pinned`,
  `test_texts_and_glossary_shas_match_loaders`: pinned `11a40494…` vs new `d4d21120…`).
- **Fix:** refreshed the two glossary sha lines in
  `src/ai/tests/fixtures/generation/version_pins.json` (content extension within `gloss_v1`;
  no version bump — the file's `glossary_version` is unchanged, matching 13-02's extend-only pattern).
  Minor discipline note: D-64 wants the pin in the same commit as the source change, but the
  source change had already been committed as `18e6d2d` before the suite surfaced this; the
  refresh is folded into the Task-3 commit instead, disclosed here.
- **Files modified:** src/ai/tests/fixtures/generation/version_pins.json (2 lines)
- **Verification:** `tests/test_generation_versions.py` + `test_generation_glossary.py` +
  `test_knowledge_kg_repo.py`: 15 passed; full suite re-run below
- **Committed in:** b61e5dd (Task 3 commit, amended to include the refresh)

---

**Total deviations:** 2 auto-fixed (1 Rule-1 bug in the executor's own draft, 1 Rule-3 cross-phase pin fallout).
**Impact on plan:** both required for green gates; no scope creep (no source semantics changed).

## Issues Encountered

- Task 1's literal verify (`kg validate --resolve --allow-proposed` on the all-proposed draft) cannot pass by construction: orphan/triple/DAG checks count active edges only (D-31) and the compiler never resolves proposed quotes — so draft-stage proof rested on the per-edge `find-quote` log (82/82 exactly-once, real CLI), reported at the checkpoint and accepted under approval (b). No code was changed to work around this; the production gates run post-review as designed.
- `test_repo_kg_resolves_on_real_corpus` anchors to `REPO_ROOT/data/knowledge` instead of `KnowledgeSettings.from_env()` because conftest points `WSI_KNOWLEDGE_DATA_DIR` at a tmp dir (while `WSI_KNOWLEDGE_DIR` is deliberately left unset for real-tree tests); it skips with a reason when the git-ignored corpus is absent.
- Full-suite runs: see Next Phase Readiness (pre-existing failures recorded, not fixed).

## Threat Flags

| Flag | File | Description |
|------|------|-------------|
| governance: student-review-transcription | 11-30-SUMMARY.md (Task 2 record) | Reviewer name and per-edge scope transcribed from the student's verbatim replies; approver name recorded verbatim, V11 denylist passes (T-11-87 holds: no edge active without that review) |
| safety: treatment-adjacent quote wording | knowledge/kg/*.kg.yaml (4 next_step + 2 tested_for edges) | A few supporting quotes mention treatment planning/selection in passing (flagged §§ in the review package); the links themselves are explicit and student-approved; no dosage, regimen, or prognosis detail is quoted |

T-11-88 holds: every edge backed by an exactly-once verbatim quote (no padding; 11 dropped candidates listed). T-11-89 holds: quotes ≤ 300 chars from `quote_in_repo` sources only; the full-quote review file lives git-ignored under `data/`. T-11-SC holds: nothing installed; EVS reads only.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- KB-03 complete (11-29); **KB-01 stays open** — declared by 11-32 (no SUMMARY yet).
- **KG-02: all R gates pass** (resolve + v1-size exit 0, 81 active edges in 80–140, resolution 1.0, reviewer non-AI). Formal `mark-complete` deferred by the shared-ID gate: 11-31 also declares KG-02 and has no SUMMARY yet (`ready-ids` 0/1). No `## KG shortfall` section — none needed.
- 11-31 (real index build) can proceed: it compiles this KG (`kg_version` in the validate payload); `kg_unreviewed_edges` warning is gone (0 proposed).
- VI clinical wording still needs a Vietnamese-speaking clinician (Q-F); the 19 new glossary terms and all VI aliases are UNVERIFIED.
- Full `src/ai` suite (foreground, `--junitxml`): **1 failed, 4535 passed, 29 skipped,
  7 deselected in 341 s**. The single failure is the known pre-existing
  `test_timm_encoders::test_software_versions_reports_timm_and_safetensors`
  (timm/safetensors not installed on this host; install forbidden) — recorded, not fixed.
  The intermittent `test_gdc_test_doubles` flake and the `test_dual_path` wall-clock tests did
  not fail in this run. Backend suite: not run in full (nothing it imports changed — no
  `src/backend` or `wsi_ai` source touched); `tests/test_repo_hygiene.py` run instead for the
  new files' git-status compliance: 29 passed.

---
*Phase: 11-knowledge-base-corpus-kg*
*Completed: 2026-10-20*

## Self-Check: PASSED

- FOUND: `knowledge/kg/nsclc_luad_lusc.kg.yaml` (52 nodes, 81 active + 1 retired, 0 proposed).
- FOUND: commits `18e6d2d` (Task 1), `b61e5dd` (Task 3) — both ancestors of HEAD; `git show --diff-filter=D` on both is empty.
- Task 3 acceptance: `grep -c "status: proposed"` prints 0; SUMMARY states final counts and KG-02 status (gates green at R, formal close waits for 11-31).
- Plan verification: `kg validate --resolve` exit 0; `--resolve --v1-size` exit 0; `sources validate` exit 0; `tests/test_knowledge_kg_repo.py` 3 passed.
- No `reviewed_by` from the AI-name denylist; `.planning/milestone.lock` untouched; `data/knowledge/review/` git-ignored (`git check-ignore` confirmed).
