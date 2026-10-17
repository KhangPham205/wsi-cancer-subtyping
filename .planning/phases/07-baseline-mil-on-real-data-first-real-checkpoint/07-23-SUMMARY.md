---
phase: 07-baseline-mil-on-real-data-first-real-checkpoint
plan: 23
subsystem: docs-phase-close
tags: [gap-closure, gap-6, docs, phase-report, traceability, test-counts, xr-03-exception, exit-checklist, protocol-v3, branch-a]

requires:
  - phase: 07-baseline-mil-on-real-data-first-real-checkpoint
    provides: "07-32 registered V0 (branch A Outcome block), 07-31 protocol v3 / ADR-38, 07-24 restore_best exception, 07-21 CV run, 07-14 pilot benchmark"
provides:
  - "Phase 7 exit checks proven on the main checkout: five suites green with exact counts, XR-03 verified on the trainer.py diff with its one recorded exception"
  - "AGENTS.md and docs/TODO.md state exactly what Phase 7 delivered (branch A); the two Phase 3 BLOCKED items closed at L"
  - "docs/phase7-report.md: Vietnamese phase report with measured results, honesty levels and an explicit honesty section"
  - "BAS-01..04 complete in REQUIREMENTS.md at their target levels (R / I,S,R / L / L,R) and research Key numbers for V0"
  - "Dated protocol-v3 notes in 09-CONTEXT, 16-CONTEXT and 07-CONTEXT (D-28, D-29, XR-03 exit line)"
affects: [phase-09, phase-16, phase-08]

actuals:
  tokens: 40000
  tasks: 3
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Branch-selector read once from the 07-32 Outcome block; all docs follow the branch"
    - "Report numbers copied from run JSON, acknowledgement text substituted programmatically from wsi_ai.datasets.tcga_nsclc constants"

key-files:
  created:
    - docs/phase7-report.md
    - .planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-23-SUMMARY.md
  modified:
    - AGENTS.md
    - docs/TODO.md
    - .planning/REQUIREMENTS.md
    - .planning/research/SUMMARY.md
    - .planning/phases/09-agdpf-wsi-fusion-model-table-5-ablation/09-CONTEXT.md
    - .planning/phases/16-vision-held-out-evaluation/16-CONTEXT.md
    - .planning/phases/07-baseline-mil-on-real-data-first-real-checkpoint/07-CONTEXT.md
    - src/ai/tests/test_eval_protocol_template.py

key-decisions:
  - "Branch A taken: BAS-04 closes at L,R and the two Phase 3 TODO blockers close at L (CV estimate; held-out test pending Phase 16)"
  - "Every performance number in every doc is labelled model-selection estimate; held-out test: not yet evaluated, accessed 0 times"
  - "The two older Phase 5/6 'real labelled training' TODO lines were also closed with a pointer to Phase 7 (beyond plan text, kept at the user's approval at the tracer gate)"

patterns-established:
  - "Docs state the 07-22 halt and the v3 amendment openly: thresholds were chosen after reading metrics and fixed before the v3 refit"

requirements-completed: [BAS-01, BAS-02, BAS-03, BAS-04]

coverage:
  - id: D1
    description: "All suites green with exact counts recorded; XR-03 holds on the diff with its one recorded exception"
    requirement: BAS-04
    verification:
      - kind: other
        ref: "Task 1 verify block: five suites, XR-03 diff check, branch-consistent TODO, real test 1 passed ('XR-03 diff ok 7 12 2 | branch A')"
        status: pass
    human_judgment: false
  - id: D2
    description: "Vietnamese Phase 7 report with measured results, honesty levels and the honesty section"
    requirement: BAS-03
    verification:
      - kind: other
        ref: "Task 2 verify block: required phrases, privacy scan (no TCGA_BARCODE, GDC_UUID, INTERNAL_ID, PATIENT_KEY), tests/test_datasets_docs.py 9 passed"
        status: pass
    human_judgment: true
    rationale: "Wording honesty and Vietnamese phrasing need a human reader; numbers were checked against the JSON files, wording is judgment"
  - id: D3
    description: "BAS-01..04 traceability and research Key numbers"
    requirement: BAS-04
    verification:
      - kind: other
        ref: "Task 2 verify block: branch A traceability consistent (BAS-01..03 [x], BAS-04 [x])"
        status: pass
    human_judgment: false
  - id: D4
    description: "Protocol-v3 notes in 09-CONTEXT, 16-CONTEXT and 07-CONTEXT, additions only"
    requirement: BAS-04
    verification:
      - kind: other
        ref: "Task 3 verify block: phrase greps, 3 amendment notes in 07-CONTEXT, 0 removed lines in 07 and 09, 16 diff +2/-1, test_datasets_docs.py 9 passed"
        status: pass
    human_judgment: false

duration: 22min
completed: 2026-10-17
status: complete
---

# Phase 7 Plan 23: Phase close documentation Summary

**Phase 7 closed in the docs under branch A: exact suite counts, XR-03 proven on the trainer.py diff, a Vietnamese measured-results report (CV model-selection estimate ROC-AUC 0.739, corrected 95 % CI 0.624-0.855, held-out test not evaluated), BAS-01..04 complete at their levels, and Phases 9, 16 and the locked 07 decisions pointed at protocol v3.**

## Performance

- **Duration:** 22 min (this continuation and the earlier tracer segment, measured from the recorded plan start)
- **Started:** 2026-10-17T03:03:31Z
- **Completed:** 2026-10-17T03:25:32Z
- **Tasks:** 3 (Task 1 tracer in the earlier segment, Tasks 2 and 3 in the continuation)
- **Files modified:** 9 (plus this SUMMARY)

## Branch taken and the five Outcome lines

Branch **A**. Basis: the 07-32 SUMMARY has `status: complete` (no `status: halted`), the model card file exists at `data/models/checkpoints/tcga_nsclc_v0_abmil_resnet50trunc_v1/model_card.json`, and the `## Outcome (read by 07-23)` block reads:

- Registered: yes
- Real backend test: 1 passed
- App visual check: CONFIRMED
- User answer (verbatim): "confirmed"
- Screenshot: 07-32-analysis-panel.png

## Accomplishments

- **Exit checks (Task 1, tracer, user-approved at the gate).** Suites on the main checkout, before (07-RESEARCH baseline) to after:

| Suite | Before | After |
|---|---|---|
| src/ai (wsi_ai) | 1180 passed, 1 skipped | **1427 passed, 1 skipped** (skip: `test_filelock.py:133`, Linux `/proc`) |
| src/backend | 160 passed | **177 passed**, 0 skipped (includes the real V0 test) |
| experiments | 308 passed | **426 passed** |
| vitest | 16 | **24** |
| Playwright | 1 | **1 passed** |

  `tsc --noEmit` and `vite build` clean; `test_api_process_does_not_import_torch` passed; `tests/test_phase7_real_tcga.py -rs` reported 1 passed in 2.84 s (no skip).
- **XR-03 (diff from phase base `19cd0710b287`).** `bag_dataset.py`, `runtime/paths.py`, `runtime/gpu_lease.py`: no diff. Only commit `c1163fb` touches `trainer.py` (subject has "07-24" and "XR-03 exception"); 7 hunks, +12/-2 lines, every hunk names `restore_best`, `last_val` or `last_value`; no change to the early-stopping counter, scheduler, class weighting or imports. Verify output: `XR-03 diff ok 7 12 2 | branch A | TODO consistent`. No new `WSI_*` setting was added in Phase 7 (base..HEAD diffed).
- **AGENTS.md and docs/TODO.md (863abb2).** Roadmap line (Phase 7 done: V0 trained, calibrated, registered under protocol v3, CV ROC-AUC 0.739 with corrected 95 % CI 0.624-0.855, held-out test pending Phase 16), repository map (`refit_rule.py`, `run_cv.py --record-refit-rule`, `register_model.py --dry-run`), exact counts. TODO: both Phase 3 BLOCKED items marked `[x]` with "closed at L (Phase 7): CV estimate; held-out test pending Phase 16"; new Phase 7 section (BAS-01 R, BAS-02 I,S,R, BAS-03 L, BAS-04 L,R with evidence pointers); open items: held-out test, CV below the 0.85-0.93 context range, card `git_dirty: true` caused only by the tracked `.planning/milestone.lock`.
- **Vietnamese report (7fcd6bc).** `docs/phase7-report.md` follows the phase3 structure: status table, data (aggregates only, acknowledgement and citation substituted from the `wsi_ai.datasets.tcga_nsclc` constants), feature preparation, pre-registration (v1, v2 with lr-selection pilot not a performance estimate, v3 with the 07-22 halt told openly and the after-the-fact thresholds stated), CV results labelled "model-selection estimate (site-preserved 5×3 CV on the development set)", bias probes, refit and registration, an "Đọc kết quả một cách trung thực" section, limitations, tests, open items.
- **Traceability and Key numbers (7fcd6bc).** BAS-01 (R), BAS-02 (I,S,R), BAS-03 (L), BAS-04 (L,R) ticked with evidence pointers; traceability rows split per requirement. Research Key numbers gained the V0 CV ROC-AUC model-selection estimate, the pilot-G unit time, and E = 39.
- **Protocol-v3 notes (d07c431).** 09-CONTEXT amendment block (v3 pin, v1 -> v2 -> v3 chain, D-02(c) still v2 sha in the shared-hparams file, D-35 superseded by the fixed-E final-weights rule, guard, exit 9); 16-CONTEXT pin text now "protocol v3 (ADR-38), as Phase 9 pins it" plus one dated line; 07-CONTEXT three additions-only notes under D-28, D-29 (keys as built in 07-28) and the XR-03 exit line.

## Numbers used in the report and their sources

| Number | Source file and key |
|---|---|
| CV ROC-AUC mean 0.7394, SD 0.0959, corrected CI 0.6236-0.8551; repeat means 0.7278, 0.7056, 0.7847 | `experiments/runs/20261015-2325_cv_v0_1d848a6d/cv/summary.json` `metrics.roc_auc` |
| Balanced accuracy = accuracy 0.6556 (0.5456-0.7655); macro-F1 0.6327 (0.4862-0.7793); Brier 0.2143 (0.1710-0.2577) | same, `metrics.*` |
| Pooled OOF ROC-AUC per repeat 0.7372 [0.6456, 0.8239], 0.6492 [0.5492, 0.7445], 0.7631 [0.6744, 0.8447] | same, `pooled_oof.rep_*.roc_auc` |
| 120 slides, 23 institutions, 60/60; 15 of 15 units stopped early; best epochs 1 / 39 / 73; test access 0; epoch median 2.156 s | same, `n_slides`, `n_institutions`, `class_counts`, `stopped_early_count`, `best_epoch_distribution`, `test_access_count`, `epoch_seconds` |
| T 1.2048 (per repeat 1.186, 0.981, 1.286), not at bound; Brier 0.2143 -> 0.2181, ECE 0.0360 -> 0.0420, NLL 0.6216 -> 0.6307 | `calibration/temperature.json` |
| Site probe 0.351 vs chance 0.043; scanner probe 0.329 vs 0.091; confounder-only pooled OOF AUCs (compression 0.425, 0.490, 0.448; scan year 0.466, 0.472, 0.510; scanner id 0.469, 0.517, 0.526; magnification and site 0.5), flags empty | `bias/site_probe.json`, `bias/scanner_probe.json`, `bias/confounder_baselines.json` |
| Pilot G: lr 1e-4, fold-AUC means 0.7278 vs 0.7306, projection median unit 171.59 s | `20261015-1902_pilot_g_v0_1d848a6d/pilot_g.json` |
| Pilot benchmark 171.74 / 69.11 patches/s, patches per slide median 6643, mean 8712.3, p90 14054, max 24100, projected 1.39 h | `experiments/benchmarks/tcga_resnet_pilot.json` |
| Full prepare 150 ok, 0 failed, 7656.9 s; 1 534 322 patches | `experiments/runs/tcga_nsclc_prepare_resnet_v1/prepare_report.json`; patch total from 07-01-SUMMARY |
| Refit: E 39, lr 1e-4, train n 102, inner-val n 18; train ROC-AUC 0.908, bal. acc. 0.794, NLL 0.418; inner-val ROC-AUC 0.593, bal. acc. 0.500, NLL 0.816; four guard checks passed | `20261017-0237_refit_v0_1d848a6d/report.json` `metrics.*`, `refit_guard.checks` |
| Model id, v1.0.0, weights sha prefix `dd5681a1820a`, held-out `not_yet_evaluated`, access 0 | registered `model_card.json` |
| v2 refit halt (epoch 7, best epoch 2, inner-val ROC-AUC 0.531, NLL 0.694, 17 of 18 predicted LUAD, train NLL 0.688, bal. acc. 0.559); back-test 14 of 15 units pass; thresholds | `07-22-SUMMARY.md`, `docs/DECISIONS.md` ADR-38 |
| Cohort 150 patients, 28 institutions; development 120 on 23; held-out 30 (15 + 15) on 5 institutions | `docs/dataset-tcga-nsclc.md`, 07-01-SUMMARY |
| Suite counts | Task 1 runs (above) |

## Task Commits

1. **Task 1 (tracer): exit checks, suite counts, XR-03 with the recorded exception, AGENTS and TODO for branch A** - `863abb2` (docs)
   - **Rule 1 fix inside Task 1:** `9e38485` (fix) - see Deviations.
2. **Task 2: Vietnamese phase report, Key numbers, requirement traceability** - `7fcd6bc` (docs)
3. **Task 3: protocol-v3 notes in 09, 16 and 07 CONTEXT** - `d07c431` (docs)

**Plan metadata:** recorded in the docs(07-23) completion commit that carries this SUMMARY, STATE.md and ROADMAP.md.

## Files Created/Modified

- `docs/phase7-report.md` - Vietnamese Phase 7 report (new)
- `AGENTS.md`, `docs/TODO.md` - Phase 7 status, repository map, exact counts, closed blockers, Phase 7 section
- `.planning/REQUIREMENTS.md` - BAS-01..04 ticked with evidence, traceability rows
- `.planning/research/SUMMARY.md` - three Key numbers rows
- `.planning/phases/09-.../09-CONTEXT.md`, `16-.../16-CONTEXT.md`, `07-.../07-CONTEXT.md` - dated protocol-v3 notes (additions only; 16 changes one placeholder line and adds one comment line)
- `src/ai/tests/test_eval_protocol_template.py` - fixture test accepts the v3 `cv.refit` keys

## Decisions Made

- Branch A chosen from the recorded Outcome block; BAS-04 and the Phase 3 blockers close accordingly, held-out test stays pending Phase 16.
- The report carries the 07-22 halt and the v3 amendment openly, including that the guard thresholds were chosen after reading metrics and fixed before the v3 refit.
- Inner-validation n = 18 and the refit's training figures are labelled as not a performance estimate; T = 1.205 is labelled an approximation with no cross-fitted gain.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Template fixture test failed after protocol v3**
- **Found during:** Task 1 (full src/ai suite run)
- **Issue:** `test_fixture_is_byte_copy_while_template` compared the whole frozen `cv` block to the template; ADR-38 (07-31) added `cv.refit` keys and 07-31 had not rerun the full src/ai suite.
- **Fix:** every other `cv` key must still equal the template, and the template's refit keys are kept.
- **Files modified:** `src/ai/tests/test_eval_protocol_template.py`
- **Verification:** full src/ai suite 1427 passed, 1 skipped
- **Committed in:** `9e38485`

### Beyond plan text (kept at the user's approval)

**2. [Scope extension, user-approved] Two older Phase 5/6 TODO lines closed**
- **Found during:** Task 1 (TODO review)
- **What:** the "Real labelled training and evaluation (L) stays BLOCKED until Phase 7 ..." lines in the older Phase 5 and Phase 6 sections were marked closed with a pointer to the Phase 7 section, in addition to the two Phase 3 items the plan names.
- **Why kept:** the user answered "approved" at the tracer gate with the instruction to keep them. Leaving them open would have contradicted the closed Phase 3 items.
- **Committed in:** `863abb2`

### Tool behaviour (no plan change)

**3. `requirements.mark-complete` rewrote REQUIREMENTS.md with ~90 extra blank lines and did not update the traceability table** (`table_unmatched` for all four IDs). The tool output was discarded (`git checkout` of that one file, nothing else lost) and the checkbox, evidence and traceability edits were made by hand, so BAS-01..04 are marked per branch A with a clean diff (+12/-5).

---

**Total deviations:** 1 auto-fixed (Rule 1), 1 user-approved scope extension, 1 tool workaround.
**Impact on plan:** none on results; the Rule 1 fix was needed for a green suite.

## Flagged assumptions (for the verifier)

The BAS-01 probes (adjacency, empty, ordering) and the BAS-02 / BAS-03 "unclassified" probes were not re-opened by the gap closure; their evidence is the executed 07-01..07-21 plans and the real run files (07-VERIFICATION truths 1 and 2). The BAS-04 probes are resolved in 07-25. Nothing in this plan changed BAS-01..03 behaviour: the only code change is the test fixture in `9e38485`, and `git diff --stat` of the 07-22 and 07-32 SUMMARYs is empty.

## Issues Encountered

- The privacy scan flags one `URL_OUTSIDE_ALLOWED_FIELD` finding in the report: the mandated TCGA acknowledgement text carries its URL. It is not one of the identifier kinds the plan's verify block forbids (TCGA_BARCODE, GDC_UUID, INTERNAL_ID, PATIENT_KEY).
- `.planning/milestone.lock` stays modified and uncommitted by design; the registered card's `git_dirty: true` is caused only by it (stated in TODO and the report).

## Known Stubs

None. No stub, skipped test (other than the pre-existing Linux `/proc` skip) or unrun verify was introduced; nothing appended to `.planning/WINDOWS.md`.

## Threat Flags

None. Docs only; the report is aggregates without identifiers (T-07-82), levels were not rounded up (T-07-83), the XR-03 exception was verified on the diff (T-07-120), downstream notes added (T-07-121, T-07-123).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Phase 7 is documented complete under branch A. Phase 8 and Phase 9 start from the registered V0 and protocol v3; Phase 16 evaluates the registered V0 on the held-out set (never touched so far, access count 0).
- Open, stated in the docs: held-out test pending Phase 16; CV estimate below the 0.85-0.93 context range; Vietnamese class names on the card UNVERIFIED.

## Self-Check: PASSED

- Files: `docs/phase7-report.md`, `AGENTS.md`, `docs/TODO.md`, `.planning/REQUIREMENTS.md`, `.planning/research/SUMMARY.md`, the three CONTEXT files, `src/ai/tests/test_eval_protocol_template.py` exist.
- Commits `9e38485`, `863abb2`, `7fcd6bc`, `d07c431` exist in `git log`.
- Docs tests: `tests/test_datasets_docs.py` 9 passed after Tasks 2 and 3; 07-22 and 07-32 SUMMARYs unchanged.

---
*Phase: 07-baseline-mil-on-real-data-first-real-checkpoint*
*Completed: 2026-10-17*
