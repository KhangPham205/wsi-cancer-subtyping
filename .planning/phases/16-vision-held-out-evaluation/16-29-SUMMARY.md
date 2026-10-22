---
phase: 16-vision-held-out-evaluation
plan: 29
subsystem: evaluation
tags: [real-data, main-checkout, uat-screenshots, exit-checklist, traceability, test-counts, d-37, user-approval, phase-closure]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "16-01 THE unlock (run 20261021-0558_heldout_74321782, lock access_count 1), 16-28 attention checks under the same access, 16-02 report, published aggregates and the six evaluated cards"
provides:
  - "24 barcode-checked, cropped UAT screenshots of the real held-out UI (V4, V0, V1 x EN/VI x 380 px and a widened 640 px column x AI Analysis line and Screening model-card block) with a README table, committed in 0521438"
  - "The user's approval of the screenshots (reply recorded verbatim) with the extended card and UI gap item"
  - "EVV-01, EVV-02 and EVV-03 recorded at L in the requirements file and the TODO; the held-out key numbers (honesty M, D-37) in the research SUMMARY; the AGENTS summary line and measured suite counts"
  - "Exit-checklist evidence: lock access_count 1 (one access, two evaluations), one INFERENCE_PIPELINE_VERSION 1.1.0, empty XR-12 grep, five suites run with exact counts"
affects: [Phase 16 verification, Phase 16 gap plan (card attention block and UI attention labelling; spent-lock second-access path; two experiments real-state guard tests), Phase 17, Phase 18 report]

actuals:
  tokens: 9500
  tasks: 3
  commits: 3

tech-stack:
  added: []
  patterns:
    - "UAT on the real evaluated cards through scratch copies of the model and processed directories, the raw slide read only, a DOM identifier check on every crop before capture, the real data tree byte-identical afterwards"
    - "A long suite chain run detached and keyed on the process exit line, one log per suite"

key-files:
  created:
    - ".planning/phases/16-vision-held-out-evaluation/16-29-SUMMARY.md"
    - ".planning/phases/16-vision-held-out-evaluation/uat/ (24 PNG files and README.md, commit 0521438)"
  modified:
    - "AGENTS.md (Phase 16 summary line, suite counts)"
    - "docs/TODO.md (Phase 16 section, three ticked hand-offs)"
    - ".planning/research/SUMMARY.md (Key numbers: Expected LUAD-vs-LUSC performance, Test set)"
    - ".planning/REQUIREMENTS.md (EVV-01..03 at L, traceability rows)"
    - ".planning/phases/16-vision-held-out-evaluation/deferred-items.md (gap item extended, experiments guard item)"

key-decisions:
  - "16-29: the user approved the real held-out UI screenshots; reply recorded verbatim: \"approved + extend gap item (Recommended)\" (barcode-free; states S2-S5, which cannot occur on real cards, are covered by vitest fixtures only)"
  - "Extended gap item (user, 2026-10-21): the UI attention lines (EN and VI catalogue keys modelcard.held_out.attention_randomisation and modelcard.held_out.attention_fold) must label the bracket as the 95 % CI of the per-slide mean, not imply a CI of the median; added to the 16-02 card gap item (stage name, attention_uv rho) for the post-verification gap plan"
  - "16-29: the extra provenance-open screenshot was left out; reply recorded verbatim: \"Leave it out (Recommended)\" (not committed)"
  - "EVV-01, EVV-02 and EVV-03 are recorded at L; EVV-02 is not partial because seed stability ran in 16-28 (approve-partial does not apply)"
  - "The experiments suite is NOT fully green: two real-state guard tests fail because they assert the real lock directory and the real published report do not exist; recorded and routed to the gap plan, no fix made here (instruction: record and report)"

requirements-completed: [EVV-01, EVV-02, EVV-03]

coverage:
  - id: D1
    description: "24 cropped UAT screenshots of the real held-out UI exist, each preceded by a DOM text check (no barcode prefix, GDC UUID, slide file name, internal id or path), no horizontal scroll, on scratch copies; the real data tree is byte-identical afterwards"
    requirement: EVV-03
    verification:
      - kind: integration
        ref: "Task 1 verify command: 24 PNG files (at least 9 required) and git status over the data tree prints nothing -> exit 0"
        status: pass
    human_judgment: false
  - id: D2
    description: "The user confirmed the screenshots are barcode-free and that S2-S5 are covered by vitest fixtures only (reply recorded verbatim)"
    requirement: EVV-03
    verification: []
    human_judgment: true
    rationale: "A consent and visual-acceptance decision; there is no automated check of it, the verbatim reply is the audit record"
  - id: D3
    description: "VI held-out line and caption wrap without clipping at 380 px, the count badges wrap, the 4-column table fits with no horizontal scroll, VI text is not clipped at the Phase 10 line heights"
    requirement: EVV-03
    verification: []
    human_judgment: true
    rationale: "Visual layout adequacy; the DOM check proves no horizontal scroll and no identifier, but 'not clipped' is a judgment the user made on the screenshots"
  - id: D4
    description: "EVV-01, EVV-02 and EVV-03 are recorded at L in the requirements file and the TODO with evidence pointers; EVV-02 is not recorded as partial (seed stability ran)"
    requirement: EVV-02
    verification:
      - kind: other
        ref: "requirements.ready-ids reported 3 of 3 ready; requirements.mark-complete; Task 3 verify (EVV-01 present)"
        status: pass
    human_judgment: false
  - id: D5
    description: "The research SUMMARY Key numbers rows show the held-out values with CIs and the held-out label at honesty M, with the descriptive-only framing"
    requirement: EVV-03
    verification: []
    human_judgment: true
    rationale: "Wording and honesty-level judgment of recorded numbers; the numbers were taken from the published report, not an automated check"
  - id: D6
    description: "Exit checklist: lock access_count 1; one INFERENCE_PIPELINE_VERSION 1.1.0; the XR-12 grep empty; the API import guard green inside the backend suite; src/ai exactly the 218 known failures; backend 368 passed 0 skipped; vitest 413 passed with tsc and vite build clean; Playwright 20 passed"
    requirement: EVV-03
    verification:
      - kind: other
        ref: "Task 3 verify command parts: test_lock status access_count 1; grep INFERENCE_PIPELINE_VERSION one match; XR-12 grep exit 1 (no match)"
        status: pass
      - kind: other
        ref: "src backend suite 368 passed; frontend vitest 413 passed, tsc, vite build; Playwright 20 passed; src ai 4466 passed, 218 known"
        status: pass
    human_judgment: false
  - id: D7
    description: "The experiments suite passes (793 passed, 1 skipped, 2 failed): two real-state guard tests fail on the post-unlock tree (test-state dependence, no product code involved)"
    requirement: EVV-03
    verification:
      - kind: other
        ref: "experiments suite full run: 793 passed, 1 skipped, 2 failed; both failures re-run alone with the same result"
        status: fail
    human_judgment: true
    rationale: "Routing decision for the orchestrator and gap plan: the failures are post-unlock test-state dependence, not a product regression; whether to fix them before closing the phase is the orchestrator's call"
  - id: D8
    description: "The extended gap item (stage name, attention_uv rho, CI-of-the-mean label in the UI lines) is recorded in this SUMMARY, the deferred-items file and STATE.md for the post-verification gap plan"
    requirement: EVV-03
    verification: []
    human_judgment: true
    rationale: "A hand-off to the gap plan; nothing executes it yet, so only the planner and the user can judge that it is carried"

duration: 66min
completed: 2026-10-21
status: complete
---

# Phase 16 Plan 29: Closure, real UI evidence, traceability and exit checklist Summary

**The real held-out UI (V4, V0, V1 cards, EN and VI, 380 px and widened column) is captured in 24 barcode-checked screenshots the user approved, EVV-01 to EVV-03 are recorded at L with the held-out numbers (deployed V4 ROC-AUC 0.8267, 95 % CI 0.6533 to 0.9600; V0 0.7156, 0.5111 to 0.8844; test accessed 1 time(s)), and the exit checklist holds except that two experiments real-state guard tests fail on the post-unlock tree (routed, not fixed here).**

## Performance

- **Duration:** about 66 min wall clock including the user checkpoint and a 39 min experiments run (the suites ran detached, one after the other)
- **Tasks:** 3 (a tracer, a blocking-human checkpoint, an auto task)
- **Files:** 24 PNG files and a README (Task 1), 3 documents (Task 3), the requirements, deferred-items, STATE and ROADMAP files, this SUMMARY

## Task 1: capture the real held-out UI (tracer, commit 0521438)

- The app ran on scratch copies of the six registered model directories and of the development slide's processed directory, the raw slide read only (backend port 8011, frontend preview port 4181, Playwright with Chromium). Right-panel crops at 380 px and at a widened 640 px column.
- Before every capture the DOM text of the crop was checked for TCGA prefixes, barcodes, GDC UUIDs, .svs/.tif names, slide, inference, extraction, job and feature ids, paths and 40+ hex strings: 24 of 24 clean, no horizontal scroll.
- Files: V4, V0 and V1, each EN and VI, each at 380 px and the widened column, each in the AI Analysis tab (held-out line and caption) and the Screening Model card (held-out block) = 24 PNG files plus a README table. The real data tree is byte-identical afterwards (including the raw slide directory, 377 files); both servers were stopped and the scratch copies deleted.
- Verify: 24 PNG files (at least 9 required) and no change under the data tree, exit 0.
- Observations (by design or pre-existing, not contract failures): the backend-owned "Held-out test" row text and some notes stay English in VI (rendered with an English language tag); the row shows two decimals against three in the table; the native model selector truncates at 380 px; the V4 and V0 attention text does not name the randomisation stage and the attention_uv rho is not on the card (the 16-02 gap item). States S2 to S5 cannot occur on the real cards and are covered by the vitest fixtures (model card, analysis panel and held-out helper tests).
- An extra provenance-open screenshot was taken and held back; per the user's reply it is not committed.

## Task 2: user checkpoint (blocking-human)

Presented: the screenshot table above, the two UI observations, and an orchestrator-found labelling issue. The UI attention lines read "median rho = 0.013 (95 % CI -0.020 to 0.051)" (and the fold-stability line likewise, EN and VI), which implies a CI of the median, while the interval is the 95 % patient-cluster bootstrap CI of the per-slide MEAN (the report and the card JSON label it correctly; the frontend catalogue keys modelcard.held_out.attention_randomisation and modelcard.held_out.attention_fold do not).

**User reply 1 (screenshots and the labelling issue), verbatim:** "approved + extend gap item (Recommended)"

Meaning, as executed: the screenshots are accepted (barcode-free; S2 to S5 by fixtures only); the existing 16-02 gap item is EXTENDED with "the UI attention lines (EN and VI catalogue keys modelcard.held_out.attention_randomisation / attention_fold) must label the bracket as the 95 % CI of the per-slide mean, not imply a CI of the median". Recorded in the deferred-items file, the OPEN bullet of STATE.md (16-02 card gap item) and the hand-offs below.

**User reply 2 (extra provenance-open screenshot), verbatim:** "Leave it out (Recommended)"

Meaning: the extra screenshot is not committed. EVV-02 is not partial (seed stability ran in 16-28, seed_reason null, evv02_partial false), so "approve-partial" does not apply.

## Task 3: traceability, key numbers, counts and the exit checklist (commit 2bd2877)

### Edits (aggregates only, values from the published report and the plan SUMMARYs)

| File | Change |
|------|--------|
| requirements file | EVV-01, EVV-02, EVV-03 recorded at L with evidence pointers; traceability rows set to Complete (see "Requirements gate" below) |
| TODO | New Phase 16 section: EVV-01 (16-01 unlock), EVV-02 (16-28 attention, not partial), EVV-03 (report, cards, UI screenshots 0521438), key numbers, exit checklist, the open gap items; the three older "pending Phase 16" hand-offs ticked with pointers |
| AGENTS | Phase 16 summary line; "held-out pending" wording on the Phase 3, 7 and 9 lines made historical; measured suite counts in the repository map and the verified commands |
| research SUMMARY | Key numbers "Expected LUAD-vs-LUSC performance" and "Test set" now carry the held-out values, label "held-out estimate, site-disjoint test; 30 patients, 5 institutions; test accessed 1 time(s)", honesty M (D-37) |

Key numbers recorded (held-out estimate, site-disjoint test; 30 patients, 5 institutions; test accessed 1 time(s); descriptive only, wide CIs, cannot rank models): V4 (deployed) ROC-AUC 0.8267 (95 % CI 0.6533 to 0.9600), accuracy 0.7667 (bootstrap CI 0.600 to 0.900, Wilson 0.591 to 0.882); V0 ROC-AUC 0.7156 (0.5111 to 0.8844), accuracy 0.6000 (0.433 to 0.767); test set 30 patients, 30 slides, 5 institutions, LUAD 15, LUSC 15. The V4 point estimates lie just under the lower end of the planning ranges, their intervals contain the ranges, and the V0 and V4 intervals overlap.

### The five suites (exact counts, run on the main checkout, detached, one at a time)

| Suite | Result | Baseline (16-24 pre-real) | Prior AGENTS count + the plan's minimum delta |
|-------|--------|---------------------------|----------------------------------------|
| ai (run alone, `-o addopts=""`, `-m "not ollama"`) | 4466 passed, 1 skipped, 124 failed + 94 errors = **218**, 7 deselected, 5 min 55 s; exit 1 | 4466 passed / 218 known / 1 skipped | 4343 + 28 = 4371: met (4466) |
| experiments | **793 passed, 1 skipped, 2 failed**, 39 min 18 s; exit 1 | 795 passed + 1 skipped | 667 + 29 = 696: met (793 passed) |
| backend | **368 passed, 0 skipped** in 200 s; exit 0 | 367 passed + 1 skipped | 348 + 3 = 351: met (368) |
| frontend: vitest, tsc, vite build | **413 passed (22 files)**, tsc clean, build clean; exit 0 | 413 passed | 342 + 2 = 344: met (413) |
| Playwright | **20 passed** (2 clean + 18 seeded), 0 skipped; exit 0 | 20 passed | not applicable |

- **ai suite:** the failing set is exactly the 218 known `[rag-build]` failures: 215 across 15 knowledge test files plus 3 retrieval-linking errors (the 16-24 text said 18 files; the per-file counts here sum to 215 + 3 = 218), every failure traced to a missing optional module (bs4 283 mentions, lxml 20, pypdf 4); nothing else fails. The suite cannot exit 0 on this host.
- **experiments, the 2 failures:** `test_evaluate_test.py::test_allow_synthetic_fixture_refuses_real_dirs` (line 462: asserts the real eval-locks directory does not exist) and `test_heldout_report.py::test_publish_refuses_synthetic_run_and_passes_privacy_scan` (line 433: asserts the real published report file does not exist). Both held while the test was unspent and are false after the real unlock (16-01) and the real publish (16-02). Both re-ran alone with the same result (deterministic) and both passed at the 16-24 baseline; the code under test is unchanged since. This is test-state dependence, not a product regression. **Not fixed here** (the instruction is to record and report; the orchestrator routes it). Proposed fix, test-only: snapshot the real path before the call and assert it unchanged after, the pattern the `real_dirs_unchanged` fixture already uses. Logged in the deferred-items file and the TODO.
- Frontend, backend and Playwright results above reproduce the baselines with the two backend and Playwright deltas the plan expected; no suite read or wrote the real data tree (git status over data prints nothing; lock still at 1 after the runs).

### Exit checklist, item by item

| Item | Result |
|------|--------|
| `test_lock status` shows access_count 1 | PASS: `"access_count": 1` (checked at the start, after the suites and again before this SUMMARY); one lock record, one access, 2 evaluations (the run, then the attention stage), 0 refusals |
| Five suites green, counts recorded | PASS (after the post-plan fix `66a0d1a`): ai exactly the 218 known (as documented); backend, frontend, Playwright green; **experiments 795 passed, 1 skipped** (was 793 passed, 1 skipped, 2 failed, above) |
| One `INFERENCE_PIPELINE_VERSION = ` in the library | PASS: one match, "1.1.0" |
| API import guard green | PASS: inside the backend suite (368 passed) |
| XR-12 grep over the three CLIs, their tests and the experiments README | PASS: empty (grep exit 1) |
| `experiments/attention_checks.py` never run on the test | PASS (stated from the evidence): the run manifest shows the stages preflight, freeze, seed-refits, run and attention, status completed, deviations empty; the held-out attention evidence is the evaluate_test attention stage under the same access (attention_access is_new false); the lock holds 1 access with exactly 2 evaluations (run, attention); the dev-split CLI exits 4 on the test split and has no run on the test |
| UI evidence approved by the user | PASS (Task 2) |

### Requirements gate

`requirements.ready-ids` for EVV-01, EVV-02, EVV-03 reported "3/3 requirement(s) ready to mark complete" (no sibling plan of the phase is without a SUMMARY once this one is written); `requirements.mark-complete` was run for all three, and the evidence lines were made consistent (no contradictory Pending and Complete rows). Note for verification: EVV-03 states that the UI shows the numbers; the UI observations above (English backend text in VI, the attention label) are recorded gaps, not contract failures.

## Task Commits

1. **Task 1: Capture the real held-out UI (tracer)** - `0521438` (docs: 24 PNG files and README)
2. **Task 2: [USER] Confirm the screenshots** - no commit (decision recorded here)
3. **Task 3: Traceability, key numbers, counts and exit checklist** - `2bd2877` (docs: AGENTS, TODO, research SUMMARY)

**Plan metadata:** the docs commit that carries this file, deferred-items, STATE, ROADMAP and REQUIREMENTS.

## Deviations from Plan

### Auto-fixed Issues

None. No deviation rule 1 to 3 fix was applied: the one failure found (two experiments real-state guard tests) is a pre-existing test-state dependence outside the plan's files, recorded as a deferred item per the instruction rather than fixed.

**Total deviations:** 0 auto-fixed. **Impact on plan:** the exit checklist's "five suites green" item is PARTIAL because of the two guard tests; everything else holds. The orchestrator decides whether a test-only fix precedes verification or goes to the gap plan.

## Post-plan fix

The orchestrator chose "Fix now" for the two experiments guard failures above. Commit `66a0d1a` (test-only, no product code) makes `test_evaluate_test.py::test_allow_synthetic_fixture_refuses_real_dirs` and `test_heldout_report.py::test_publish_refuses_synthetic_run_and_passes_privacy_scan` assert "unchanged" instead of "absent": a new `real_path_state` helper (existence, sha256 of every file, mtime of the path and everything under it) is snapshotted before the refused call and compared after. Every other assertion (exit 2, `config_invalid` / `synthetic_run_refused`, nothing written) is kept. The helper was checked on copies of the real lock directory and report (the real ones were not touched): a created file, a same-size byte change, a deleted sidecar, a removed directory, an absent-to-present directory and a modified or deleted report are all detected. Both tests pass alone, and the full experiments suite is **795 passed, 1 skipped** (38 min 8 s, exit 0), the 16-24 baseline. The exit-checklist item "five suites green" is therefore PASS; the lock still reports access_count 1 and `git status --porcelain data/ docs/` is empty.

## Issues Encountered

- The full experiments run takes 39 min on this host (the plan estimated about 38); the two failures appeared at 25 % of the run and were confirmed by re-running them alone (2 min 40 s).
- `src/ai` run with the project addopts hides the summary line; run with the addopts emptied it prints "124 failed, 4466 passed, 1 skipped, 7 deselected, 94 errors".
- `scan_public_payload` reports PATH_LIKE for the repository documents (they legitimately name repository files); the scan was applied to this SUMMARY only, after rewording.

## Known Stubs

None.

## Threat Flags

None. The write surfaces are the committed screenshots (T-16-101: cropped, DOM check, user confirmation), the scratch copies (T-16-102: real data tree byte-identical, git status empty) and the EVV-02 status (T-16-103: recorded complete only because seed stability ran in 16-28).

## Hand-offs (phase level, for verification and the gap plan)

1. **Card and UI attention labelling gap (OPEN, user-approved, extended at this plan).** Route: `/gsd-plan-phase 16 --gaps` after verification. (a) The V0 and V4 card attention block must name its randomisation stage (instance_encoder, the pre-registered encoder_and_head flag level, D-23) next to the median randomisation rho, which carries no stage name today; (b) it must also show the attention_uv rho (V0 -0.27, V4 -0.50, absolute value 0.497), present in the report and published file but not on any card; (c) **extension from this plan:** the UI attention lines (EN and VI catalogue keys modelcard.held_out.attention_randomisation and modelcard.held_out.attention_fold) must label the bracket as the 95 % CI of the per-slide mean, not imply a CI of the median. Fix: the card builder and the attention summary contract it consumes, with the update_model_card summary builder and the card validator, and the frontend catalogue (EN/VI parity and the vitest fixtures that assert the lines); then re-apply the six cards with update_model_card (no test access involved, the lock stays at 1). The cards say nothing false as written; they omit the stage name and the attention_uv value, and the UI lines are misleading about what the bracket is.
2. **16-20 spent-lock second-access path (OPEN, user decision 2026-10-21: gap plan later).** A run directory for a second test access cannot be prepared after access 1 (preflight, seed-refits and freeze exit 4 on a spent lock); the gap plan adds a spent-lock new-test-access path with a recorded reason to preflight, seed-refits and freeze (count at least 1, run labelled with the count). Unchanged by this plan.
3. **Two experiments real-state guard tests (OPEN, test-only, new at this plan).** See Task 3; both assert the real lock directory and real published report do not exist. Fix by comparing the real path before and after instead of asserting absence. Until then the experiments suite reads 793 passed, 1 skipped, 2 failed.
4. **UI observations from Task 1** (by design or pre-existing): English backend-owned row text and notes in VI, two versus three decimals, the native selector truncating at 380 px. Vietnamese text remains an UNVERIFIED draft.
5. **Phase 18 and Phase 17 consumers** read the published held-out report and the evaluated cards: V4 0.8267 (0.6533 to 0.9600), V0 0.7156 (0.5111 to 0.8844) on 30 patients from 5 institutions, test accessed 1 time(s); descriptive only, not comparable across variants. The held-out test is spent: nothing may be re-selected, re-tuned or re-registered because of these results.
6. **The orchestrator runs verification and phase completion**; this plan did not run phase completion.

## Self-Check: PASSED

- Created files exist: this SUMMARY, the 24 screenshots and the README under the uat directory (24 PNG files counted).
- Commits exist: `0521438` and `2bd2877` (both found in the log).
- Task 3 verify re-run: EVV-01 present in the requirements file, one INFERENCE_PIPELINE_VERSION, XR-12 grep empty, lock access_count 1.
- The text of this SUMMARY was scanned with `scan_public_payload({'body': text}, forbid_internal_ids=True)`; result recorded in the final report.
- Known qualification: the experiments suite has 2 failing tests (recorded above); the self-check concerns the claims of this document, which state that failure.
