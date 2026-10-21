---
phase: 16-vision-held-out-evaluation
verified: 2026-10-21T17:10:00Z
status: gaps_found
score: 7/8 must-haves verified
behavior_unverified: 0
overrides_applied: 0
re_verification: null
gaps:
  - truth: "The model card and the UI show the attention checks (randomisation, deletion, stability) with correct labelling (ROADMAP SC3, second sentence; EVV-03 'the UI shows them')"
    status: partial
    reason: >-
      The test metrics (ROC-AUC, accuracy with bootstrap and Wilson, Brier, calibration, small-n warning, access count) are on the
      six cards and in the UI and are correct. The attention lines are present on the V0 and V4 cards and in the UI but are
      mislabelled or incomplete: (a) the randomisation value carries no stage name (the pre-registered stage is
      instance_encoder, encoder_and_head flag level); (b) the attention_uv rho (V0 -0.27, V4 -0.50, absolute value 0.497, in
      REPORT.md and the published report) is on no card; (c) the UI prints the bracket as "median rho = 0.013 (95 % CI -0.020
      to 0.051)", which reads as a CI of the median, while the interval is the 95 % patient-cluster bootstrap CI of the
      per-slide MEAN (REPORT.md and the card JSON caveat label it correctly, the UI catalogue does not). Recorded by the user as
      a gap item ("approve + gap item", "approved + extend gap item"); not an accepted deviation, so it is not an override.
    artifacts:
      - path: "src/ai/wsi_ai/evaluation/heldout.py"
        issue: "held_out_card_block / attention_summary carry no randomisation stage name and no attention_uv rho"
      - path: "experiments/update_model_card.py"
        issue: "summary builder feeds the same contract; the six cards must be re-applied after the builder fix (no access involved)"
      - path: "src/frontend/src/i18n/en.ts"
        issue: "modelcard.held_out.attention_randomisation and attention_fold: bracket not labelled as CI of the per-slide mean (VI twin in vi.ts)"
      - path: "src/frontend/src/features/screening/HeldOutBlock.tsx"
        issue: "attentionValue() prints '(95 % CI lo to hi)' after a median for randomisation and fold stability"
    missing:
      - "Card builder: name the randomisation stage next to randomisation_median_rho; add the attention_uv rho; extend the 16-10 validator"
      - "Re-apply the six cards with experiments/update_model_card.py (read-only on the lock; the before copy is kept)"
      - "EN and VI catalogue lines: label the interval as the 95 % CI of the per-slide mean; keep the i18n parity test and the vitest fixtures green"
hardening_warnings:
  - id: CR-01
    severity: warning
    where: "experiments/evaluate_test.py (_check_reusable, _record_failure)"
    note: >-
      Confirmed in code. A repeated --stage preflight --run-dir <spent run> goes through check_lock_state, raises on the spent lock
      and _record_failure overwrites preflight.json with status fail; _read_passing_preflight then refuses attention and --rerun for
      that run. Latent: the real run's preflight.json is intact today (status pass, 20 items pass), the lock is intact (count 1),
      and attention already ran. It is a one-command hazard to the evidence of the real run, not a defect in the achieved result.
  - id: CR-02
    severity: warning
    where: "experiments/evaluate_test.py (_unlock, _publish_scored, main)"
    note: >-
      Confirmed in code (compute_artifacts and publish run after acquire and score_members, the scored rows are persisted only at
      publish, main catches only CliError family). Did not happen: the real unlock published all files and the manifest is
      completed. It is a robustness defect in the code that protects the one access; it matters for any future access.
  - id: WR-03
    severity: warning
    where: "docs/vision-heldout-report.md section 6"
    note: >-
      Confirmed in the published file: levels with fewer than 5 slides have accuracy, Brier and AUC suppressed, but n and the class
      counts are printed (a scanner level of one slide shows its class). The same section says such levels 'show their size only'.
      No identifier is present (0 barcode matches); the contradiction is between the stated intent and the content.
  - id: KNOWN-LIMIT-A
    severity: warning
    where: "docs/DEV_GUIDE.md (known limit, decided 2026-10-21 'Gap plan later')"
    note: >-
      After access 1 a reasoned second access (--new-test-access --reason) cannot be prepared, because preflight, seed-refits
      and freeze refuse a spent lock. This is documented in the runbook, is consistent with 'unlocked once', and does not affect any
      success criterion. It is a capability for a later model change, not a defect of this phase.
human_verification: []
---

# Phase 16: Vision held-out evaluation Verification Report

**Phase Goal:** The site-disjoint held-out test is unlocked once, after every variant is frozen. It yields the only unbiased performance estimate for V0-V5 and the deployed model: CIs, calibration, strata, attention checks and an honest comparison with the paper's Tables 3-5. The deployed model card is updated with it.
**Verified:** 2026-10-21
**Status:** gaps_found
**Re-verification:** No, initial verification

## Verdict in one paragraph

The core of the goal is achieved and evidenced in the real state: the lock holds exactly one access for the frozen set, the V0-V5 estimate exists with the required intervals, calibration, strata and descriptive-only comparisons, the paper comparison is rendered with every row marked not comparable, the attention checks ran under the same access, and the six registered cards and the UI carry the held-out metrics. The status is `gaps_found` rather than `passed` for one reason: the attention lines on the cards and in the UI are partly mislabelled or incomplete (ROADMAP SC3 says the results are reported and shown; they are reported correctly in REPORT.md and the published report, but the card and UI presentation has the three defects the user already recorded as an open gap item). None of the gaps requires a new access, none changes a number, and none blocks Phase 17. They route to `/gsd-plan-phase 16 --gaps`.

## Goal Achievement

### Observable Truths

| #  | Truth | Status | Evidence |
|----|-------|--------|----------|
| 1  | SC1: exactly one access for the frozen checkpoint set, and every report prints the access count | VERIFIED | Real lock (read-only `test_lock status`): access_count 1, task tcga_nsclc_luad_lusc, test set digest 809bb4c70f2f. The lock file holds one access (index 1, subject = the frozen access set, `new_access_flag` false, `refusals` empty). Its `evaluations` list has two entries, both of the same run: the unlock (06:59:19Z) and the attention stage (07:06:44Z), which is a same-subject re-use, not a second access. `test/test_access.json`: access_index 1, is_new true, test_access_count 1. `test/attention_access.json`: access_index 1, is_new false, count 1. Manifest: status completed, stages preflight, freeze, seed-refits, run, attention, reruns empty, `prior_test_inferences` empty. The count is printed in REPORT.md (header, section 13), the published report (header, label, section 13), all six cards ("test accessed 1 time(s)") and the UI block (screenshot read). The lock sha256 now (51def041de37) equals the sha recorded after the attention stage; `test_access.json` records the earlier sha (3d47997e...) taken right after acquire, consistent with the attention evaluation entry that was appended later. Behavioural support: `src/ai/tests/test_test_lock.py` and `test_heldout_eval.py` pass (run here). |
| 2  | SC2a: V0-V5 metrics have patient-cluster bootstrap CIs and Wilson intervals | VERIFIED | `test/metrics.json` (heldout-metrics/1.0): 6 frozen members, bootstrap B=10000, seed 1337, percentile, stratified by class, clustered by patient key, shared by every member; accuracy carries `wilson95`. Published report section 2 table for V0-V5 (V4 ROC-AUC 0.827 [0.653, 0.960]; V0 0.716 [0.511, 0.884]); per-class recall/precision/F1/PR-AUC with intervals; confusion matrix of the deployed model. Matches REQUIREMENTS EVV-01 note and card JSON for V4 (0.8267 / [0.6533, 0.96]). |
| 3  | SC2b: calibration before and after T, and institution / scanner / magnification strata; differences worded per the small-n rules | VERIFIED | `test/calibration.json` has per member temperature, Brier, NLL, ECE (5 equal-mass and 10 equal-width bins) before and after T, with T fitted on CV out-of-fold logits, never on the test (stated in report section 5). `test/strata.json` and report section 6 (V4 and V0): site_id (5 institutions), scanner_id, mag_class, compression; levels under 5 slides suppressed for accuracy, Brier and AUC. Report sections 4 and 9: all comparisons descriptive (paired cluster bootstrap and exact McNemar), "the test cannot rank variants", minimum 6 discordant slides stated, R-24 confound named on T-H3. Wording tests (`test_evaluation_wording.py`) pass. |
| 4  | SC3a: attention randomisation, deletion and stability results are reported | VERIFIED | `test/attention_checks.json` (V0 and V4, 20 recipes, scan clean, seed stability ran so `evv02_partial` is false). Report section 7: randomisation per stage with mean rho and CI of the mean, deletion at 1/5/10/20 % with the random baseline and CIs, fold and seed stability, channel gate for V4, and the caveats "attention is not explanation", "association, not localisation", no region annotations, gallery not pathologist-reviewed. Amendment of D-23 and D-24 disclosed in section 10. |
| 5  | Honest comparison with the paper's Tables 3-5 | VERIFIED | Report section 8: Table 3 paper values reproduced with page numbers and "not comparable"; Table 4 and Table 5 rows next to our CV and test values with CIs, each marked not comparable (2-D CT 4-class versus whole-slide 2-class), the unreproduced ResNet50+MobileNetV2 row marked "not reproduced", paper statistics shown next to ours with "not computed" where V4 versus V2 or V1 is not in the pre-registered family, per-class AUC/AUPRC with the no-counterpart rows. Paper values are not presented as targets. |
| 6  | The deployed model card (and all six registered cards) updated with the held-out result | VERIFIED | All six `data/models/checkpoints/*/model_card.json`: schema model-card/1.2, `held_out_test.status` evaluated, count 1, evaluated_at 2026-10-21T06:59:19Z, run id of the real run, label "held-out estimate (site-disjoint test; 30 patients, 5 institutions; test accessed 1 time(s))", metrics with CI method and Wilson, calibration note, small-n note, comparison note, shortcut review, attention block (V0 and V4) or an explicit `attention_checks_reason` (V1, V2, V3, V5: not run). V4 text: "ROC-AUC 0.83 (95 % CI 0.65-0.96)". Before and after copies of each card are kept in the run directory. `src/ai/tests/test_model_card.py` passes. |
| 7  | SC3b (part 1): the UI shows the test metrics | VERIFIED | Data flow: card JSON -> backend `ModelInfo`/held-out view (named keys, digests cut to prefixes) -> `HeldOutBlock.tsx` rendering. Screenshot of the V4 card (EN, 640 px, read here) shows the evaluated badge, "test accessed 1 time(s)", the label, ROC-AUC 0.827 [0.653-0.960], balanced accuracy, accuracy with Bootstrap and Wilson rows, macro-F1, PR-AUC per class, Brier raw and temperature-scaled, the small-n warning, the attention list and the caveat. 24 screenshots (V0, V1, V4 x EN/VI x 380/640 px x two tabs) in `uat/`, approved by the user at 16-29. Run here: backend `test_phase16_heldout_card.py` 7 passed (reads the real lock and cards read-only); vitest `heldOut.test.ts`, `ModelCard.test.tsx`, `i18n.test.tsx` 103 passed. |
| 8  | SC3b (part 2): the attention results on the card and in the UI are correctly labelled and complete | FAILED (partial) | Present but defective, as the user recorded. UI text (en.ts, HeldOutBlock.tsx `attentionValue`) renders "Model randomisation: median rho = 0.013 (95 % CI -0.020 to 0.051)" and "Fold stability: median rho = 0.704 (95 % CI 0.639 to 0.740)". Those brackets are CIs of the per-slide mean, not of the median (REPORT.md and the card JSON caveat say so; the UI line does not). The card block has `randomisation_median_rho` with no stage name and nothing for the `attention_uv` stage (V4 median rho -0.497, V0 -0.270), which sits close to the 0.5 flag threshold and is shown in the report. The card therefore shows only the pre-registered instance_encoder stage without naming it. The text is not numerically wrong, but it is not fully accurate wording on an L-level, honesty-targeted surface. See gaps. |

**Score:** 7/8 truths verified (0 present, behavior-unverified). Behavior-dependent truth 1 (single access, once) rests on the real lock state plus passing lock tests, not on symbol presence alone.

### Deferred Items

None. The gap is not covered by any later phase of the milestone (Phase 17 is RAG, safety and systems evaluation; Phase 18 does not own held-out card wording), so it is a real gap, not a deferral.

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `experiments/evaluate_test.py` | one-time unlock CLI with preflight, freeze, seed refits, run, attention, rerun stages | VERIFIED (with CR-01, CR-02 warnings) | Exercised for real: all five stages ran once; acquire is reached only after read-only checks. |
| `src/ai/wsi_ai/evaluation/test_lock.py` | lock keyed by test-set digest | VERIFIED | Real lock file exists; tests pass. |
| `src/ai/wsi_ai/evaluation/heldout.py`, `wording.py`, `attention_checks.py` | metrics, wording, attention library | VERIFIED | Substantive, used by the run (outputs exist and are consistent with each other). |
| `experiments/heldout_report.py`, `docs/vision-heldout-report.md` | generated report and published aggregates copy | VERIFIED (WR-03 wording warning) | Published file exists (30 KB), no barcode-like string, no per-slide row. |
| `experiments/runs/<run>/REPORT.md` and `test/*.json` | full report and result files | VERIFIED | All 10 result files present; manifest completed. |
| `experiments/update_model_card.py`, six registered cards | cards carry model-card/1.2 held-out block | VERIFIED (attention block incomplete, see truth 8) | |
| `src/backend/app/schemas/analysis.py`, `services/*` | held-out view in API | VERIFIED | Backend suite claim not re-run in full; targeted held-out test passes. |
| `HeldOutBlock.tsx`, `heldOut.ts`, `ModelCard.tsx`, `AnalysisPanel.tsx`, `en.ts`, `vi.ts` | UI block | VERIFIED (attention label defect) | Rendered output read from screenshot. |

### Key Link Verification

| From | To | Via | Status | Details |
|------|----|-----|--------|---------|
| `evaluate_test.py` run stage | lock | `_acquire_access` after `_check_first_access` and `_check_bags` | WIRED | Single production caller; real lock shows exactly one access. |
| run outputs | report | `heldout_report.py` reads `test/*.json` | WIRED | Report numbers equal the card JSON numbers for V4 (spot-checked ROC-AUC, Wilson, T). |
| run outputs | six cards | `update_model_card.py` | WIRED | Cards carry the run id, count and values of the run. |
| cards | UI | backend held-out view -> `HeldOutBlock.tsx` | WIRED | Screenshot of the real app shows the card values. |
| attention card block | UI line | `ATTENTION_LINES` -> `attentionValue` | PARTIAL | Wired, but the bracket label is wrong (truth 8). |

### Data-Flow Trace (Level 4)

| Artifact | Data Variable | Source | Produces Real Data | Status |
|----------|---------------|--------|--------------------|--------|
| `HeldOutBlock.tsx` | `view.metrics`, `view.attention_checks` | backend view of the registered card, from run files | Yes (V4 ROC-AUC 0.827 in the screenshot equals `metrics.json`) | FLOWING |
| `AnalysisPanel.tsx` held-out line | `ModelInfo.held_out_*` | same card | Yes (screenshots, `test_phase16_heldout_card.py`) | FLOWING |

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| Real lock count | `test_lock status --cv-split data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json` | `access_count: 1` | PASS |
| Backend held-out card test | `pytest tests/test_phase16_heldout_card.py` (src/backend) | 7 passed | PASS |
| Lock, held-out, wording, card libraries | `pytest tests/test_test_lock.py tests/test_heldout_eval.py tests/test_evaluation_wording.py tests/test_model_card.py` (src/ai) | all passed | PASS |
| UI guards and catalogue | `vitest run heldOut.test.ts ModelCard.test.tsx i18n.test.tsx` | 103 passed | PASS |
| Real state untouched by this verification | sha256 of the lock file and the published report before and after; `git status` | identical; 0 changed files | PASS |

No `evaluate_test.py` stage, `update_model_card.py` or `heldout_report.py --publish` was run. The full experiments suite (39 min) was not re-run; the claim 795 passed, 1 skipped is taken from 16-29 and the guard-test fix commit and is not independently re-verified here (the two real-state guard tests invoke the CLI refusal path, which the read-only rules do not allow me to run).

### Probe Execution

SKIPPED: the phase declares no `probe-*.sh` probes.

### Requirements Coverage

| Requirement | Source Plans | Description | Status | Evidence |
|-------------|--------------|-------------|--------|----------|
| EVV-01 | 16-01, 03, 05, 06, 07, 08, 11, 12, 13, 15, 17, 20, 24, 25, 26, 27, 29 | Test unlocked once for every frozen variant (V0-V5); metrics with bootstrap and Wilson CIs, Brier/ECE before and after T, strata, McNemar and paired dAUC (descriptive), access count | SATISFIED | Truths 1-3. |
| EVV-02 | 16-02, 04, 07, 13, 15, 21, 24, 25, 26, 27, 28, 29 | Attention checks on the test set (randomisation, deletion with CIs, fold/seed stability) with the caveat | SATISFIED (reported); presentation on card and UI incomplete | Truth 4 verified; truth 8 gap concerns the card/UI presentation. REQUIREMENTS.md already notes the open gap items. |
| EVV-03 | 16-02, 03, 09, 10, 12, 14, 16, 18, 19, 22, 23, 24, 25, 29 | Model report vs paper Tables 3-5 honestly; model card updated; UI shows the results | SATISFIED for report, card metrics and UI metrics; PARTIAL for the attention labelling | Truths 5-8. |

All three phase requirement IDs appear in the PLAN frontmatter of at least one plan and in REQUIREMENTS.md (lines 467-481 and the traceability row `EVV-01, EVV-02, EVV-03 | Phase 16 | Complete (L)`). No orphaned requirement mapped to Phase 16. Note: REQUIREMENTS.md marks all three `[x]` and "Complete (L)"; because of truth 8, EVV-03 (and, for the card/UI presentation, EVV-02) should read "Complete (L) with an open gap item" until the gap plan lands. This is a documentation correction only, scoped to the gapped part; the verified statuses of EVV-01 stay.

### Anti-Patterns Found

| File | Line | Pattern | Severity | Impact |
|------|------|---------|----------|--------|
| (phase source files) | n/a | TBD / FIXME / XXX scan over the main modified source files | none | No debt markers found. |
| `experiments/evaluate_test.py` | 1550-1574, 1776-1789 | CR-01 (see hardening_warnings) | Warning | Latent hazard to the spent run's evidence; not triggered. |
| `experiments/evaluate_test.py` | 2951-3000, 3803-3820 | CR-02 (see hardening_warnings) | Warning | Latent; not triggered. |
| `docs/vision-heldout-report.md` | section 6 | WR-03: small levels print n and class counts | Warning | Stated intent contradicts content; aggregate-level, no identifier. |
| `src/frontend/src/i18n/en.ts`, `vi.ts` | 310-317 | CI bracket not labelled as CI of the mean | Warning (gap) | Truth 8. |

The other review items (WR-01 card/report count from the manifest not the lock, WR-02 mixed reruns in readers, WR-04 registry re-enumeration blocks attention/rerun after an unrelated registration, WR-05 access record overwritten on restart, WR-06 unused shortcut trigger value, IN-01..06) were read from 16-REVIEW.md and are advisory; none is reachable in the current real state (no rerun, no second access, one run directory) and none contradicts a success criterion. They should be folded into the same gap plan, together with CR-01 and CR-02, because the second-access work will make them reachable.

### Classification of the items the orchestrator asked about

- **Known limit (a), no reasoned second access after access 1:** does not affect the phase goal ("unlocked once") or any success criterion; documented in `docs/DEV_GUIDE.md` and deferred by the user. Warning-level only; not a gap against this phase's criteria.
- **Gap item (b), card and UI attention labelling:** affects ROADMAP SC3 and EVV-03 wording. The statistic is mislabelled in the UI, so this is recorded as a real (partial) gap and drives the `gaps_found` status. It changes no number and needs no access.
- **CR-01:** confirmed in code, latent; the real run's preflight.json is intact today. Does not defeat any success criterion. Warning. Fix before anyone runs another command against the spent run directory (do not run preflight on it in the meantime).
- **CR-02:** confirmed in code, latent; the real unlock completed and published every file. Warning. It must be fixed before any future access, because it could spend an access without persisted scores.

### Human Verification Required

None new. The UI evidence was approved by the user at 16-29, and the card update was approved at 16-02. The only open item is a fix, not a judgement.

### Gaps Summary

One partial gap, with a narrow, access-free fix: the card builder and the EN/VI catalogue must name the randomisation stage, show the attention_uv rho, and label the interval as the CI of the per-slide mean; the six cards must then be re-applied with `update_model_card.py`. The hardening items CR-01 and CR-02 (and the review warnings that become reachable with a second access) belong in the same gap plan. Phase 16's core deliverable (one unlock, the held-out estimate, report, cards and UI metrics) is achieved; the phase does not block Phase 17.

Route: `/gsd-plan-phase 16 --gaps`.

---

_Verified: 2026-10-21_
_Verifier: Claude (gsd-verifier)_
