---
phase: 16-vision-held-out-evaluation
plan: 14
subsystem: backend
tags: [backend, model-info, model-card-view, held-out-view, privacy, torch-free, d-35]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "model-card/1.2 schema, apply_held_out_results and the evaluated-block validator (16-10); the block shape built by heldout.held_out_card_block (16-12)"
  - phase: 10-explainability-screening-output-ui
    provides: "HeldOutTestSummary, MetricsView, the card projection and card endpoint (10-21), the screening summary (10-23), ModelInfo card summary and its mtime-keyed cache (Phase 7/10)"
provides:
  - "ModelInfo.held_out_roc_auc {value, ci95, n_patients, n_institutions, label}, held_out_test_access_count, held_out_rerun_count (null unless the validated card carries them; UI-SPEC O1 default applied)"
  - "HeldOutMetricEntry and HeldOutTestView (HeldOutTestSummary plus 17 named optional fields and the flattened metric entries); MetricsView.held_out_test retyped"
  - "screening_service._held_out_metric_entries: roc_auc, balanced_accuracy, accuracy, accuracy_wilson, macro_f1, pr_auc_<CLASS> in class order, <brier|nll|ece_em5|ece_ew10>_<before|after>_t"
  - "read-only real-lock helpers expected_held_out_status / real_test_lock_access_count / real_split_path in test_phase7_real_tcga.py and the skip-guarded real evaluated-card test"
affects: [16-16 and 16-18 UI (api.ts types and the two surfaces), 16-23 update_model_card, 16-01 closure, Phase 18 report]

actuals:
  tokens: 9500
  tasks: 3
  commits: 6

tech-stack:
  added: []
  patterns:
    - "Named-field projection with presence semantics: a model_serializer on the view drops declared-but-unset fields, so a not-yet-evaluated card serialises byte-for-byte as in Phase 10 and an evaluated one carries only what the card block has"
    - "Metric leaves are re-built, never copied: value is a finite number or null, ci95 two finite numbers or null, ci_method/reason/n_patients only when the leaf has them"
    - "Real-state tests read the held-out lock only through TestLock.access_count() on a path they never create, locating it from data_root() because the autouse fixture redirects every WSI_* path to tmp"

key-files:
  created:
    - src/backend/tests/test_phase16_heldout_card.py
  modified:
    - src/backend/app/schemas/analysis.py
    - src/backend/app/services/analysis_service.py
    - src/backend/app/schemas/explainability.py
    - src/backend/app/services/screening_service.py
    - src/backend/tests/test_analysis_api.py
    - src/backend/tests/test_screening_api.py
    - src/backend/tests/test_phase7_real_tcga.py

key-decisions:
  - "A4 resolved: the 10-21 and 10-23 SUMMARYs and the code confirm the card projection reads the top-level held_out_test and drops unknown keys, so option (a) flattening is done in the view (HeldOutTestView) and Phase 10's generic ModelCard table contract is untouched"
  - "HeldOutTestView uses extra='allow' (the UI type keeps its index signature; pr_auc_<CLASS> keys are open) but the projection builds every key by explicit reads, so allow never admits a raw card key; the model_serializer omits unset declared fields"
  - "held_out_roc_auc exists only for an evaluated block, with null value/ci95 when they are not finite numbers (panel shows n/a); the two counts are read whenever the block holds an integer, so a 1.0 card shows held_out_test_access_count 0 and held_out_rerun_count null"
  - "accuracy_wilson is built from the accuracy leaf with ci95 = wilson95 and ci_method 'Wilson score interval'; pr_auc entries follow task.class_names and only keys matching a conservative class-name pattern become pr_auc_<CLASS>"
  - "The V0 real test expects evaluated as soon as the real lock reports >= 1 access (RESEARCH C15), so between plan 16-01 (unlock) and 16-23 (card update) it fails by design; a missing real split counts as 0 accesses"
  - "The new real-card test copies the registered V0 and V4 directories into tmp before the app reads them (R-40), mirroring the Phase 7 and 9 real tests, so no real card or registry file can be touched"

patterns-established:
  - "One shared evaluated_block / rewrite_card_evaluated test helper (test_analysis_api.py) builds a validator-clean D-33 block and replaces model_card.json via os.replace, as update_model_card.py will"

requirements-completed: [EVV-03]

coverage:
  - id: D1
    description: "GET /api/models exposes held_out_roc_auc (value, two-number ci95, n_patients, n_institutions, label), held_out_test_access_count and held_out_rerun_count for an evaluated model-card/1.2 card, and null for a card without an evaluated block; malformed or undefined leaves never become numbers"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/backend/tests/test_analysis_api.py#test_models_list_exposes_held_out_metrics_when_evaluated"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_analysis_api.py#test_held_out_fields_never_invent_numbers"
        status: pass
    human_judgment: false
  - id: D2
    description: "The card projection serves HeldOutTestView: every named field and flat metric entry of the evaluated block (accuracy_wilson, pr_auc_<CLASS> in class order, before/after-T calibration entries), unknown block and metric keys dropped, a not-yet-evaluated card unchanged (three keys), full 64-hex digests cut to 12 characters"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_card_projection_flattens_held_out_metrics"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_card_projection_held_out_entries_never_invent_numbers"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_held_out_projection_cuts_full_digests_to_prefixes"
        status: pass
    human_judgment: false
  - id: D3
    description: "The card endpoint and GET /api/models bodies for an evaluated card pass scan_public_payload(forbid_internal_ids=True) and hold no 64-hex string; the screening summary's held_out_test_text carries the block text with no new field"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_model_card_endpoint_includes_held_out_block_privacy_clean"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_screening_summary_carries_evaluated_held_out_text"
        status: pass
    human_judgment: false
  - id: D4
    description: "A card rewritten in place is served evaluated on the next GET /api/models and card GET without a restart, and the card ETag changes"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_card_cache_refreshes_after_in_place_card_update"
        status: pass
    human_judgment: false
  - id: D5
    description: "No route, setting or torch import is added: the import guard test stays green; the real V0 test follows the read-only lock count (not_yet_evaluated at 0, evaluated from 1)"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/backend/tests/test_analysis_api.py#test_api_process_does_not_import_torch"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_phase16_heldout_card.py#test_expected_held_out_status_follows_the_lock_count"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_phase16_heldout_card.py#test_lock_count_is_read_only_and_never_creates_the_lock"
        status: pass
      - kind: integration
        ref: "src/backend/tests/test_phase7_real_tcga.py#test_real_v0_prediction_on_dev_slide"
        status: pass
    human_judgment: false
  - id: D6
    description: "The real evaluated-card test (V4 and V0 evaluated, access count 1, a two-number ci95 through GET /api/models) is in place and skips with an explicit reason while the real lock reports 0 accesses; it has not run against a real evaluated card"
    requirement: EVV-03
    verification:
      - kind: other
        ref: "src/backend/tests/test_phase16_heldout_card.py#test_registered_deployed_card_evaluated_access_count_1"
        status: unknown
    human_judgment: true
    rationale: "No evaluated real card exists until plan 16-01 unlocks the held-out test and 16-23 updates the cards; the assertion body is unexecuted until then, so plan 16-01's closure must run it unskipped and read the result"

duration: 12min
completed: 2026-10-21
status: complete
---

# Phase 16 Plan 14: Backend held-out fields Summary

**An evaluated model-card/1.2 block now reaches both UI surfaces from the existing backend routes: three optional `ModelInfo` fields for the AnalysisPanel and a typed, flattened `HeldOutTestView` in the card projection, torch-free, privacy-clean and refreshed on the next GET after an in-place card rewrite**

## Performance

- **Duration:** 12 min
- **Completed:** 2026-10-21
- **Tasks:** 3 (a tracer and two TDD tasks)
- **Files:** 8 (1 created, 7 modified; all declared in the plan)

## Accomplishments

- **Panel fields (D-35, UI-SPEC O1).** `ModelInfo` gains `held_out_roc_auc`, `held_out_test_access_count` and `held_out_rerun_count`. `_card_public_fields` fills them from the card's top-level `held_out_test` by explicit `.get()` reads (`_held_out_public_fields`); `held_out_roc_auc` exists only for an `evaluated` block and its value or interval is null unless finite numbers. The existing mtime-keyed `list_models` cache needed no change: a card replaced in place is served evaluated on the next poll.
- **Typed card view (RESEARCH C1 option (a)).** `HeldOutMetricEntry` and `HeldOutTestView(HeldOutTestSummary)` carry the 17 named fields and the flat entries `roc_auc`, `balanced_accuracy`, `accuracy`, `accuracy_wilson`, `macro_f1`, `pr_auc_<CLASS>` (class order) and the eight before/after-T calibration entries. `_held_out_metric_entries` builds each entry from its leaf; unknown block keys and unknown metric keys stay dropped. Unset fields are omitted from the body, so the not-yet-evaluated card is exactly the three Phase 10 keys.
- **Privacy (T-16-42).** Bodies of `GET /api/models` and `GET /api/models/{id}/card` for an evaluated card pass `scan_public_payload(forbid_internal_ids=True)` and hold no 64-hex string; a full digest placed in any new field is cut to 12 characters by the existing scrubbing. The raw `metrics`, `member_id` and `test_run_id` of `ModelInfo` are never copied.
- **Real-state tests (T-16-44).** `expected_held_out_status(count)` and the read-only `real_test_lock_access_count()` make the real V0 test follow the lock; the new skip-guarded `test_registered_deployed_card_evaluated_access_count_1` copies the registered V4 and V0 into tmp and skips with an explicit reason while the lock reports 0.

## Assumption A4 (RESEARCH Q3) — resolved

The 10-21 and 10-23 SUMMARYs and the code (`_held_out`, `HeldOutTestSummary`, `_card_summary`) confirm: the card projection reads the **top-level** `held_out_test`, with defaults, and drops unknown keys; the screening summary only carries `held_out_test_text`. So option (a) holds: flattening happens in the view and Phase 10's generic ModelCard table keeps its contract. No Phase 10 test needed editing.

## Task Commits

1. **Task 1: Evaluated card to GET /api/models held-out fields (tracer)** - `875e925` (feat). The tracer verify (`pytest tests/test_analysis_api.py`) was re-run after the commit: all pass, so expansion went ahead.
2. **Task 2: HeldOutTestView with flattened metric entries (TDD)**
   - RED: `1bbcfa6` (test) - 3 new tests failed on the Phase 10 projection
   - GREEN: `22f61fb` (feat) - 82 passed across the two files
   - REFACTOR: `196a829` (refactor) - flat calibration keys named explicitly (also satisfies the plan's `grep brier_before_t` criterion)
3. **Task 3: Real-state tests (TDD)**
   - RED: `0f2ad5b` (test) - collection fails: the helpers do not exist
   - GREEN: `641b53a` (feat) - Phase 7 and Phase 16 files pass, one explicit skip

**Plan metadata:** the docs commit that carries this file.

## Verification

- Full backend suite: **367 passed, 1 skipped** (348 before; 19 new tests). The skip is `test_registered_deployed_card_evaluated_access_count_1`: "the real held-out lock reports 0 accesses: no evaluated real card exists before plan 16-01 unlocks the test". The real V0 and V4 tests ran and passed. The suite ran in 117 s; log kept in the scratchpad as `16-14-backend-suite.txt`.
- Task acceptance criteria: tracer and all of `test_analysis_api.py` incl. the torch import guard pass; `grep -c held_out_roc_auc schemas/analysis.py` = 1; `grep -c "class HeldOutTestView" schemas/explainability.py` = 1; `grep -c brier_before_t services/screening_service.py` = 1; Phase 7 and Phase 16 files pass (real V0 test with lock count 0 still asserts not_yet_evaluated).
- Real held-out test untouched: `test ! -e data/eval_locks` held before and after every run, `git status --porcelain data/` is empty, no real card or registry file was written, no TestLock was acquired.

## Deviations from Plan

None - plan executed exactly as written, with two points of interpretation recorded here:

- The null-safety test of the card projection runs at the projection level (`_held_out` plus `HeldOutTestView`), not through HTTP: `load_model_card` already refuses a card with malformed metric leaves, so such a card never reaches the endpoint. The test pins the projection's own defence.
- `test_card_cache_refreshes_after_in_place_card_update` and the privacy and screening-summary tests passed at RED (they pin behaviour the Phase 10 and Task 1 code already had, as the plan expected); only the three flattening/null-safety/scrubbing tests were genuinely red.

**Total deviations:** 0.

## Deferred Issues

- `src/backend/tests/test_phase10_real_heatmap.py` (lines 258 and 273) asserts the real V0 card still says "not yet evaluated" (`HELD_OUT_NOT_EVALUATED`) in the screening summary and the card body. It is outside this plan's files and passes now, but it will fail once 16-23 writes the evaluated block into the real V0 card. 16-23 or the 16-01 closure must make that assertion follow the lock the way `test_phase7_real_tcga.py` now does (logged in `deferred-items.md`).
- Between the real unlock (16-01) and the card update (16-23), `test_real_v0_prediction_on_dev_slide` fails by design (lock count 1, card still not_yet_evaluated); this is the C15 contract, not a defect.

## Known Stubs

None. The only unexecuted assertion body is the skip-guarded real evaluated-card test (coverage D6, human-judgment), which is a deliberate test-first guard, not a stub in shipped code.

## Threat Flags

None. No new route, setting, auth path or file access: the new fields are projections of data the card endpoints already served (T-16-42 mitigated by tests, T-16-43 by the unchanged import guard, T-16-44 by read-only lock access).

## Next Phase Readiness

Wave 3 plans are done; 16-16 and 16-18 can type `ModelInfo` and `HeldOutTestView` against these response shapes (flat entries have `value`/`ci95` always, `ci_method`/`reason`/`n_patients` only when the leaf had them; unset named fields are absent, not null).

## Self-Check: PASSED

- Created file present: `src/backend/tests/test_phase16_heldout_card.py`.
- Commits found in git log: 875e925, 1bbcfa6, 22f61fb, 196a829, 0f2ad5b, 641b53a.
- Full backend suite re-run after the last commit: 367 passed, 1 skipped; `data/eval_locks` absent; `git status --porcelain data/` empty.
