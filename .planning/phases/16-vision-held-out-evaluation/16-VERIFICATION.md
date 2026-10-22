---
phase: 16-vision-held-out-evaluation
verified: 2026-10-22T12:00:00Z
status: passed
score: 8/8 must-haves verified
behavior_unverified: 0
overrides_applied: 0
re_verification:
  previous_status: gaps_found
  previous_score: 7/8
  previous_verified: 2026-10-21T17:10:00Z
  gaps_closed:
    - "Truth 8: the model card and the UI show the attention checks (randomisation, deletion, stability) correctly labelled and complete. Closed by gap plans 16-30..16-34: the randomisation stage and level are named, the attention_uv rho is on the V0 and V4 cards and in the UI, the bracket is labelled '95 % CI of the per-slide mean', the six cards were re-applied with no test access, and the eight screenshots were re-captured and approved."
    - "Hardening warning CR-01 (spent-run preflight overwrote preflight.json): fixed in the review-fix round (commit 380b255) and kept in the 16-35 path."
    - "Hardening warning CR-02 (failure between acquire and publish): fixed in the review-fix round (commits 73e5426, 7c89956); user-confirmed at 16-39."
    - "Hardening warning WR-03 (small strata printed n and class counts): fixed (commit a40eddc); the published report now says 'Levels with fewer than 5 slides show neither their size nor their class counts' and prints 'suppressed'."
    - "KNOWN-LIMIT-A (no reasoned second access after access 1): resolved by 16-35, 16-36 and 16-38, proven on synthetic worlds only."
  gaps_remaining: []
  regressions: []
gaps: []
deferred: []
review_warnings_open:
  - id: WR-01
    severity: warning
    where: "experiments/evaluate_test.py:1601-1612 (_scan_reason), :3262, :3366, :3924"
    note: >-
      Confirmed here. scan_public_payload({'reason': 'retrained after look at ext_0123456789abcdef run'}) returns [] with the default
      profile and ['INTERNAL_ID'] with forbid_internal_ids=True, which is the profile heldout_report.py:1367 uses on the published
      text. So an internal-id-like reason of a FUTURE --new-test-access passes the pre-acquire gate and is then recorded in the lock
      before the report publish step can refuse it. --rerun and attention-rerun reasons get only the length check. Bears on no
      must-have of this phase: the real access has reason null, no second access exists, and the phase goal is "unlocked once".
      It weakens the 16-35 truth "a reason the privacy scanner flags exits 3" for one identifier class on a path proven on
      synthetic worlds only. Report, do not fix here.
  - id: WR-02
    severity: warning
    where: "src/backend/app/services/screening_service.py:248-256 (_attention_leaf), HeldOutBlock.tsx attentionLines, experiments/update_model_card.py:405-411"
    note: >-
      Confirmed in code (_attention_leaf projects a mapping as {value, ci95} and drops reason). A card with attention_uv_median_rho
      {value: null, reason: ...} would render 'median rho = n/a' plus the direction sentence with no 'not run' statement. Not
      reachable on the real cards: V0 (-0.2699) and V4 (-0.4974) both carry values, V1/V2/V3/V5 carry attention_checks null with a
      reason and render the not-run line. Bears on no must-have. Report, do not fix here.
info_open: "IN-01..IN-06 of 16-REVIEW.md (docstring drift, bare literals, advisory prepared-count check); none bears on a must-have."
human_verification: []
---

# Phase 16: Vision held-out evaluation Verification Report

**Phase Goal:** The site-disjoint held-out test is unlocked once, after every variant is frozen. It yields the only unbiased performance estimate for V0-V5 and the deployed model: CIs, calibration, strata, attention checks and an honest comparison with the paper's Tables 3-5. The deployed model card is updated with it.
**Verified:** 2026-10-22
**Status:** passed
**Re-verification:** Yes, after gap closure (plans 16-30..16-39)

## Verdict in one paragraph

The one failed truth of the first verification (truth 8, attention presentation on the cards and in the UI) is closed and evidenced in the real state, not only in the SUMMARYs. The six registered cards carry, for V0 and V4, `randomisation_stage: instance_encoder`, `randomisation_level: encoder_and_head`, `attention_uv_level: attention_head` and an `attention_uv_median_rho` leaf whose value and interval equal the run's `attention_checks.json` stage entry exactly (checked programmatically for V0 and V4, both leaves). The UI screenshots re-captured at 16-34 (V4 EN 640 px and V0 VI 380 px read here) show the pre-registered randomisation line, the attention-head line (V4 rho -0.497), the deletion line and the fold line, each rho bracket labelled "95 % CI of the per-slide mean", and the VI text wraps without clipping. The seven truths that passed before were re-checked and still hold: the lock is untouched (access_count 1, sha256 51def041de37...), the results are unchanged, and no regression was found. The two warnings of the fresh review (WR-01, WR-02) are real but bear on no must-have of this phase (a hypothetical second access and an unreachable card shape); they are reported below, not fixed.

## Goal Achievement

### Observable Truths (ROADMAP success criteria plus the plans' truths)

| #  | Truth | Status | Evidence |
|----|-------|--------|----------|
| 1  | SC1: exactly one access for the frozen checkpoint set, and every report prints the access count | VERIFIED (regression check) | Real lock read-only: access_count 1, one access (index 1, new_access_flag false, reason null, refusals empty, `evaluations` 2 entries of the same run = unlock + attention re-use, subject_kind heldout_access_set, 6 frozen members plus folds and seeds). Lock sha256 now 51def041de37... = the value recorded after the attention stage and before the 16-39 runs (hash identical before and after my targeted test runs). `lock.acquire(` occurs once in `experiments/evaluate_test.py` (line 3012, `_acquire_access`). "accessed 1 time" appears 7 times in the published report and 7 in REPORT.md; all six cards say "test accessed 1 time(s)"; the UI block shows it (screenshots). Behavioural support: `test_test_lock.py`, `test_heldout_eval.py` pass here (210 passed with model card and wording tests); `test_second_access_prepared...`, `test_subject_already_accessed...`, `test_prepared_count_drift...` pass in the 16-39 full-run junit (synthetic worlds only, real lock never touched). |
| 2  | SC2a: V0-V5 metrics with patient-cluster bootstrap CIs and Wilson intervals | VERIFIED (regression check) | Unchanged: `test/metrics.json` present; V4 card ROC-AUC 0.8267 [0.6533, 0.96] visible in the screenshot (0.827 [0.653-0.960], Bootstrap and Wilson rows). No file of the run directory was changed by the gap round (16-33 states and the sha checks in its SUMMARY; the manifest and result files carry the run's own times). |
| 3  | SC2b: calibration before and after T, institution / scanner / magnification strata, differences worded per the small-n rules | VERIFIED (regression check) | `test/calibration.json`, `test/strata.json` present; screenshot shows Brier raw 0.184 and temperature-scaled 0.173, calibration note, small-n warning ("cannot rank the models ... descriptive only"). Published report section 6 now suppresses n and class counts below 5 slides (WR-03 fixed, a40eddc). `test_evaluation_wording.py` passes (in the 210). |
| 4  | SC3a: attention randomisation, deletion and stability results are reported | VERIFIED (regression check) | `test/attention_checks.json` (V0 and V4; randomisation levels map attention_head -> attention_uv and encoder_and_head -> instance_encoder, flag rule "median abs rho >= 0.5 at instance_encoder"; deletion; fold and seed stability; caveats). Report section 7 present. Numbers unchanged by the gap round. |
| 5  | Honest comparison with the paper's Tables 3-5 | VERIFIED (regression check) | Published report section 8 ("Paper comparison (Tables 3 to 5, per-class AUC and AUPRC)") and section 9 (small-n statement) present; unchanged by the gap round. |
| 6  | The deployed model card (and all six registered cards) updated with the held-out result | VERIFIED | All six `data/models/checkpoints/*/model_card.json`: schema model-card/1.2, `held_out_test.status` evaluated, count 1, evaluated_at 2026-10-21T06:59:19Z (same as before the re-apply, so the re-apply did not look like a new evaluation). `test_model_card.py` and `test_update_model_card.py` (19 passed here) pass. |
| 7  | SC3b part 1: the UI shows the test metrics | VERIFIED | Backend `test_phase16_heldout_card.py` 8 passed, 0 skipped (was 7; the new real-state test `test_registered_attention_cards_name_the_randomisation_level` is included and runs against the real cards read-only). Vitest `heldOut.test.ts`, `ModelCard.test.tsx`, `i18n.test.tsx` 111 passed. V4 EN 640 px screenshot read: evaluated badge, "test accessed 1 time(s)", ROC-AUC 0.827 with CI, accuracy Bootstrap and Wilson, Brier before/after T, small-n warning. |
| 8  | SC3b part 2 (the previously failed truth): attention results on the card and in the UI are correctly labelled and complete | VERIFIED | (a) Stage named: V0 and V4 cards carry `randomisation_stage instance_encoder` and `randomisation_level encoder_and_head`; the UI selects the line "Model randomisation, instance encoder and attention head re-initialised (the pre-registered check)" only when both tokens match (`attentionLines`, HeldOutBlock.tsx). (b) attention_uv rho present: V0 -0.2699 [-0.3202, -0.2348], V4 -0.4974 [-0.5460, -0.4633]; both `value` and `ci95` of both randomisation leaves are exactly equal to the `attention_checks.json` stage entries `instance_encoder` and `attention_uv` (checked in code here; the median is copied, not recomputed). The attention-head line carries no flag statement or threshold (screenshot: "A rho near 0 means ... The pre-registered check also re-initialises the instance encoder."). (c) Label: EN catalogue `modelcard.held_out.ci_of_mean` = "95 % CI of the per-slide mean", VI "KTC 95 % của giá trị trung bình theo slide"; the screenshot shows "median rho = 0.013 (95 % CI of the per-slide mean: -0.020 to 0.051)"; the deletion line keeps "(95 % CI 0.072 to 0.300)" because its value is the mean d. The card caveat names both levels and says the rho values are medians with the interval of the per-slide mean. V1, V2, V3, V5 keep `attention_checks` null with a reason (no new keys). Backend projection allowlists the level tokens against `HELD_OUT_RANDOMISATION_LEVELS`; no 64-hex or raw token reaches the DOM. |

**Score:** 8/8 truths verified (0 present, behavior-unverified). The behavior-dependent truth 1 (once) rests on the real lock state plus passing lock tests and the single production acquire, not on symbol presence.

### Gap-plan must-haves (16-30..16-39), regression-level evidence

| Plan | Must-have (short) | Status | Evidence |
|------|-------------------|--------|----------|
| 16-30 | Builder names levels, adds attention_uv leaf, copies floats exactly; absent stage gives null value with reason, never 0; non-pre-registered level map exits 7 and leaves the card byte-identical; validator all-or-none; torch-free | VERIFIED | Real cards (above). `test_update_model_card_names_the_randomisation_level_and_adds_attention_uv`, `..._refuses_levels_outside_the_preregistration`, `..._attention_null_for_members_without_checks`, `..._is_torch_free` pass in the 16-39 junit; the file passes here (19 passed). Validator tests in `test_model_card.py` pass here. Prohibition (no number changed, no stage run, lock untouched): lock sha identical. |
| 16-31 | Card endpoint projects the attention_uv leaf and allowlisted tokens; older card unchanged; typed `HeldOutRocAuc`; real-state test follows the lock count; no torch in the backend | VERIFIED | `screening_service._held_out_attention_checks` read (emits uv leaf and tokens only if present; token outside allowlist becomes null); `HeldOutRocAuc` in `analysis.py`; backend 8 passed here, 373 passed and 0 skipped in the 16-39 junit. |
| 16-32 | EN/VI CI-of-the-mean label, four ordered lines, attention_head line without flag, H6 states, guard rule 5 fails closed, vitest/tsc/build green | VERIFIED | `HeldOutBlock.tsx` read (order randomisation, attention_uv, deletion, fold; `named` requires both tokens; unknown token selects the generic text); vitest 111 passed here, 421 passed with tsc and build ok in the 16-39 log; screenshots. |
| 16-33 | Six cards re-applied after user approval; only V0 and V4 changed inside attention_checks; weights, run files, report, lock keep sha; real-state test | VERIFIED | Cards on disk match; lock sha identical; published report sha unchanged since a40eddc (git log shows no later commit); user decision "Approved" and "approve" recorded in the SUMMARY (per the orchestrator). |
| 16-34 | Eight screenshots re-captured on scratch copies, approved by the user, in `uat/`, REQUIREMENTS EVV-02/03 back to Complete (L), gap item marked RESOLVED | VERIFIED | The eight `v0|v4_{en,vi}_{380px,wide640px}_screening_model-card_held-out-block.png` files carry the later mtime (Oct 22 09:16); the other 16 keep the 16-29 mtime. Two read here and match the live cards number for number. REQUIREMENTS.md lines 475-486 and the traceability rows (610-611) read Complete (L) with the closing evidence; `deferred-items.md` marks the item RESOLVED. The VI backstop truths (no clipping at 380 px) are confirmed by the user reply "approved" and by my reading of the V0 VI 380 px screenshot: all four attention lines wrap fully, nothing is cut. |
| 16-35 | Prepared second access (`--new-test-access --reason`) at preflight, seed-refits, freeze, run; refusals; subject_already_accessed; flag-less behaviour unchanged | VERIFIED (synthetic only, by design; WR-01 warning on the reason scan profile) | The nine tests listed above pass in the 16-39 junit (experiments 818 passed, 1 skipped, 0 failures, 0 errors). One production acquire. The real lock was not used (sha identical). |
| 16-36 | Help derived from STAGE_FLAGS; IN-02 positive class check; IN-03 deletion bootstrap seed; IN-04 guarded branch roles | VERIFIED | `test_flag_help_names_the_stages_that_take_it`, `test_positive_class_must_be_the_last_task_class_exit_2`, `test_branch_roles_tolerates_a_contract_without_model_config`, `test_real_heldout_plan_is_pinned` pass in the 16-39 junit. |
| 16-37 | `LOCK_TIMEOUT_S` used by acquire; `SYNTHETIC_BANNER` single-sourced | VERIFIED | `test_test_lock.py` passes here (in the 210); `test_report_is_torch_free` passes in the junit. |
| 16-38 | Runbook, DEV_GUIDE, ADR-49/50 amendments, CONTEXT pointers | VERIFIED | The three commits (82833ea, f14e0c2, b4c086b) exist; deferred-items marks the known limit RESOLVED. Documentation plan, no code truth; not re-read line by line. |
| 16-39 | Five suites after the last code change, user confirmation of CR-01/CR-02/WR-01/WR-05, validation map | VERIFIED | The junit and logs exist and were read here: experiments 819 tests, 0 failures, 0 errors, 1 skipped (rc 0); backend 373, 0 failures, 0 skipped; ai 218 failing or erroring testcases, all in `test_knowledge_*` and `test_retrieval_linking` (16 classes, none elsewhere), consistent with the known `[rag-build]` gap; frontend 22 files, 421 tests passed, build ok; Playwright 20 passed. The ai count of 218 is a known failure set carried since Phase 11 and not caused by this phase. |

### Deferred Items

None. Nothing failed, so nothing needs a later-phase match.

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `experiments/evaluate_test.py` | one-time unlock CLI plus prepared second access path | VERIFIED | One production `lock.acquire(`; STAGE_FLAGS-derived help; WR-01 warning on the reason scan profile. |
| `src/ai/wsi_ai/evaluation/test_lock.py` | lock keyed by test-set digest, `LOCK_TIMEOUT_S` | VERIFIED | Real lock exists and is intact; tests pass. |
| `src/ai/wsi_ai/models/model_card.py`, `evaluation/heldout.py`, `experiments/update_model_card.py` | attention block with level tokens and attention_uv leaf | VERIFIED | Real cards carry the block; builder and validator tests pass. |
| `src/backend/app/services/screening_service.py`, `schemas/analysis.py` | projection and typed `HeldOutRocAuc` | VERIFIED | Read; backend tests pass. |
| `src/frontend/.../HeldOutBlock.tsx`, `heldOut.ts`, `en.ts`, `vi.ts` | UI lines and labels | VERIFIED | Read; vitest passes; rendered output confirmed in screenshots. |
| `docs/vision-heldout-report.md`, `experiments/runs/20261021-0558_heldout_74321782/**` | published aggregates, full report and result files | VERIFIED | All ten `test/*` result files present, report sections 1-14 present, no per-slide row. |
| `.planning/phases/16-vision-held-out-evaluation/uat/*.png` and README | screenshot index | VERIFIED | 24 files, eight updated at 16-34. |

### Key Link Verification

| From | To | Via | Status | Details |
|------|----|-----|--------|---------|
| `attention_checks.json` stage entries | six cards | `update_model_card.py` `_attention_summary` -> `held_out_card_block` | WIRED | Values and intervals equal exactly for V0 and V4 (both leaves). |
| cards | API | `_held_out_attention_checks` | WIRED | Backend real-state test passes. |
| API | UI lines | `attentionLines` token selection, `attentionValue` label | WIRED | Screenshots show the card values in the real app. |
| run stage | lock | `_acquire_access` (single caller) | WIRED | Count 1. |
| requirements | evidence | REQUIREMENTS.md EVV-02/03 notes and rows | WIRED | Traceability rows read Complete (L). |

### Data-Flow Trace (Level 4)

| Artifact | Data Variable | Source | Produces Real Data | Status |
|----------|---------------|--------|--------------------|--------|
| `HeldOutBlock.tsx` attention lines | `view.attention_checks` | backend view of the registered card, built from `attention_checks.json` | Yes: V4 rho 0.013 / -0.497 / 0.704, d 0.183, V0 -0.006 / -0.270 / 0.560, d 0.120 equal the card JSON, which equals the run file | FLOWING |
| `HeldOutBlock.tsx` metrics | `view.metrics` | same card | Yes (ROC-AUC 0.827 in screenshot = `metrics.json`) | FLOWING |

### Behavioral Spot-Checks

| Behavior | Command | Result | Status |
|----------|---------|--------|--------|
| Real lock unchanged | `sha256sum data/eval_locks/*/*.json` before and after the runs | 51def041de37..., identical; `access_count` 1 | PASS |
| Card values equal run values | Python read of both JSON files (V0, V4, both leaves, value and ci95) | all `True` | PASS |
| Lock, held-out, model card, wording libraries | `pytest tests/test_model_card.py tests/test_heldout_eval.py tests/test_test_lock.py tests/test_evaluation_wording.py` (src/ai) | 210 passed | PASS |
| Backend held-out card test incl. the new real-state test | `pytest tests/test_phase16_heldout_card.py -rs` (src/backend) | 8 passed, 0 skipped | PASS |
| UI guards and catalogue | `vitest run heldOut.test.ts ModelCard.test.tsx i18n.test.tsx` | 111 passed | PASS |
| Card builder tests | `pytest tests/test_update_model_card.py` (experiments) | 19 passed (113 s) | PASS |
| Spent-lock preparation and refusals | `pytest tests/test_evaluate_test.py -k ...` here | not completed: my run hit the 590 s timeout because the synthetic worlds are slow; no result and no state changed. Evidence taken from the 16-39 junit (all nine selected tests ok, experiments exit 0) | SKIPPED, covered by junit |
| WR-01 reproduction | `privacy.scan_public_payload` with and without `forbid_internal_ids` on an `ext_<16 hex>` reason | `[]` versus `['INTERNAL_ID']` | CONFIRMED (warning) |

The full experiments suite was not re-run (about 80 min). No `evaluate_test.py` stage, no `update_model_card.py`, no `heldout_report.py --publish` and no `git stash/reset/restore/checkout --/clean` were run; the test-timeout kill left no process (checked with pgrep). `git status` shows only `.vscode/` untracked.

### Probe Execution

SKIPPED: the phase declares no `probe-*.sh` probes.

### Requirements Coverage

| Requirement | Source Plans | Description | Status | Evidence |
|-------------|--------------|-------------|--------|----------|
| EVV-01 | 16-01, 03, 05, 06, 07, 08, 11, 12, 13, 15, 17, 20, 24, 25, 26, 27, 29, 31, 35, 36, 37, 38, 39 | Test unlocked once for V0-V5; bootstrap and Wilson CIs, Brier/ECE before and after T, strata, descriptive McNemar and paired dAUC, access count | SATISFIED | Truths 1-3; lock count 1. |
| EVV-02 | 16-02, 04, 07, 13, 15, 21, 24, 25, 26, 27, 28, 29, 30, 32, 33, 34, 36, 39 | Attention checks reported with the caveat | SATISFIED | Truths 4 and 8; REQUIREMENTS.md Complete (L) with the closing note. |
| EVV-03 | 16-02, 03, 09, 10, 12, 14, 16, 18, 19, 22, 23, 24, 25, 29, 30, 31, 32, 33, 34, 38, 39 | Honest paper comparison; model card updated; UI shows results | SATISFIED | Truths 5-8; REQUIREMENTS.md Complete (L). |

All three IDs appear in PLAN frontmatter and in REQUIREMENTS.md (lines 467-486, rows 610-611). No orphaned requirement is mapped to Phase 16.

### Anti-Patterns Found

| File | Line | Pattern | Severity | Impact |
|------|------|---------|----------|--------|
| (diff 3df5069..HEAD, src and experiments, added lines) | n/a | TBD / FIXME / XXX / TODO / HACK scan | none | No debt marker added by the gap round. |
| `experiments/evaluate_test.py` | 1601-1612, 3262, 3366, 3924 | WR-01: reason scanned with the default privacy profile, report scans with `forbid_internal_ids=True`; rerun reasons length-checked only | Warning | Future second access only; real state unaffected. |
| `screening_service.py` / `HeldOutBlock.tsx` | 248-256 / attentionLines | WR-02: null attention_uv rho renders n/a with the direction sentence, reason dropped | Warning | Not reachable on the real cards. |
| `evaluate_test.py` docstrings, `run_manifest.py:403`, bare literal `"attention_head"`, `HeldOutRocAuc.ci95` length, token allowlist per key, advisory prepared-count check | various | IN-01..IN-06 | Info | Hardening and drift notes. |

### Do WR-01 and WR-02 bear on a must-have?

- **WR-01:** No ROADMAP success criterion and no must-have of a plan depends on it. The phase goal ("unlocked once") is met, and the real access carries no reason. It touches only the 16-35 truth about privacy scanning of a future reason, and only for internal-id-shaped text, which the default scanner profile does not flag. It is a real hardening defect in the code that protects any later access, so it should be a gap item before anyone makes a second access.
- **WR-02:** Unreachable with the two real cards (both carry values; the other four render the not-run line). It affects only a future card whose attention_uv stage did not run. Not a must-have failure.

### Human Verification Required

None. The user approved the 16-33 re-apply, the 16-34 screenshots, and the 16-38 and 16-39 checkpoints (decisions recorded in the SUMMARYs). The tracer stops of 16-30, 16-31, 16-32, 16-35, 16-36, 16-37 were skipped by their executors and the user accepted those plans on the evidence; I re-checked their outcomes in code, tests and real state above rather than relying on that acceptance.

### Gaps Summary

No gaps. The one failed truth of the first verification is closed and every previously passing truth still holds. Phase 16 achieves its goal: one access (count 1, lock intact), the V0-V5 held-out estimate with intervals, calibration, strata and descriptive-only comparisons, attention checks reported, an honest paper comparison, six evaluated cards and a UI that shows the metrics and the correctly labelled attention lines. Open items are advisory: WR-01 and WR-02 plus six info notes, to be handled in a later hardening step before any second access.

---

_Verified: 2026-10-22_
_Verifier: Claude (gsd-verifier)_
