---
phase: 16-vision-held-out-evaluation
plan: 10
subsystem: evaluation
tags: [model-card-1.2, held-out-block, validator, r-29, privacy, d-33]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: wording.HELD_OUT_LABEL_PREFIX and held_out_label (16-03), the D-33 block spec (16-CONTEXT.md)
provides:
  - model_card.MODEL_CARD_SCHEMA_1_2 = "model-card/1.2", HELD_OUT_RUN_ID_PATTERN, HELD_OUT_LIMITATION, HELD_OUT_HONESTY_CLAUSE
  - model_card.apply_held_out_results(card, block) -> new 1.2 card (top-level held_out_test, honesty_note, one limitation)
  - validate_model_card rules for an evaluated 1.2 block (count, label, n_patients, run id, weights-bound member prefix, ci95, 12-hex prefixes, once-phrase)
  - the 1.1 gates accept 1.1 or 1.2, so 1.2 dual-path cards still load; a 1.0-shaped card moved to 1.2 keeps loading
affects: [16-12 heldout_card_block, 16-14 backend projection, 16-16 and 16-18 UI, 16-23 update_model_card, Phase 18 report]

actuals:
  tokens: 7000
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Schema-additive card revision: a new schema string accepted by the same gates, never rebuilt by build_model_card"
    - "Evaluated-block validation reports appended error strings (never raises) and binds the block to the card's weights prefix"

key-files:
  created: []
  modified:
    - src/ai/wsi_ai/models/model_card.py
    - src/ai/tests/test_model_card.py

key-decisions:
  - "The D-33 evaluated-block rules apply to model-card/1.2 cards only; a 1.0/1.1 card that says evaluated keeps the Phase 7 rule (count >= 1), because the pre-existing test_evaluated_status_requires_access pins that minimal block as valid"
  - "The 1.1 rules (licences, encoder count, deployment, run_honesty_levels) apply to a 1.2 card that is dual-path or whose encoders carry licence fields; a real 1.0 V0 card moved to 1.2 keeps its 1.0 shape and still loads"
  - "honesty_note replaces 'held-out test not yet evaluated' with 'held-out estimate from a counted access to the site-disjoint test set' (no claim of a single access: the count lives in the block and can exceed 1)"
  - "A metric entry with value null needs no ci95 (it states a reason); every entry with a value needs a ci95 of two finite numbers, at any nesting depth under held_out_test.metrics"

patterns-established:
  - "apply_held_out_results never validates and never calls build_model_card; the caller validates (or loads a temp copy) before writing"

requirements-completed: [EVV-03]

coverage:
  - id: D1
    description: "Schema 1.2 gates: the run_honesty_levels and dual-path rules accept 1.1 or 1.2, so a 1.2 dual-path card (V1 and V4) validates and load_model_card returns it"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_model_card_1_2_dual_path_validates_and_loads"
        status: pass
    human_judgment: false
  - id: D2
    description: "apply_held_out_results returns a new 1.2 card with the block at top-level held_out_test, updated honesty_note and one idempotent limitation, and the card loads next to its checkpoint"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_apply_held_out_results_sets_evaluated_block_v1_2"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_apply_held_out_results_v0_1_0_and_v4_1_1_to_1_2"
        status: pass
    human_judgment: false
  - id: D3
    description: "An evaluated block needs access count >= 1, ci95 of length 2 on every valued metric, the held-out label prefix, n_patients >= 1, a matching run id and the card's own weights prefix; the once-phrase is rejected above one access"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_evaluated_block_requires_access_ci_and_label"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_evaluated_once_rejected_when_access_count_gt_1"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_evaluated_block_of_another_weights_file_is_refused"
        status: pass
    human_judgment: false
  - id: D4
    description: "The whole 1.2 card stays privacy-clean: the default label and text pass; a TCGA barcode, GDC UUID, data/ path, attention.h5 name or slide_/inf_ id in the block is rejected without echoing the match"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_default_held_out_label_and_text_pass_validation_and_privacy_scan"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_held_out_block_rejects_barcodes_uuids_paths_internal_ids"
        status: pass
    human_judgment: false
  - id: D5
    description: "model-card/1.0 and 1.1 cards (including the real-V0-shaped fixture) still validate and load, and build_model_card is unchanged (never emits 1.2)"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/ai/tests/test_model_card.py#test_model_card_1_0_and_1_1_still_validate"
        status: pass
      - kind: integration
        ref: "cd src/backend && .venv/bin/python -m pytest -q -> 348 passed (backend loads cards via load_model_card)"
        status: pass
    human_judgment: false

duration: 12min
completed: 2026-10-20
status: complete
---

# Phase 16 Plan 10: Model Card Schema 1.2 Summary

**model-card/1.2: an `apply_held_out_results` mutator and a weights-bound, count-carrying, privacy-clean evaluated `held_out_test` validator, with the 1.1 gates widened so no 1.0, 1.1 or 1.2 card drops out of `load_model_card`**

## Performance

- **Duration:** 12 min
- **Started:** 2026-10-20T18:42:15Z
- **Completed:** 2026-10-20T18:54:37Z
- **Tasks:** 2 (a tracer and a TDD task)
- **Files modified:** 2

## Accomplishments

- `MODEL_CARD_SCHEMA_1_2 = "model-card/1.2"`. The two former `schema == 1.1` gates (the `run_honesty_levels` rule and the dual-path rule) now accept 1.1 or 1.2, so an evaluated 1.2 dual-path card (V1 and V4 tested) validates and `load_model_card` returns it instead of `None` (RESEARCH C2, T-16-25).
- `apply_held_out_results(card, block)` deep-copies the card, sets the schema to 1.2 from 1.0 or 1.1, writes the block at top-level `held_out_test` (RESEARCH C1; `status`, `text`, `test_access_count` stay readable for existing consumers), updates `honesty_note` and appends the limitation "held-out n≈30: wide CIs; cannot rank variants" once; applying the same block twice is a no-op. It never calls `build_model_card` and does not validate.
- The evaluated-block validator (appended error strings, never raised): `test_access_count >= 1`; `label` starts with `wording.HELD_OUT_LABEL_PREFIX`; `n_patients >= 1`; `test_run_id` full-matches `HELD_OUT_RUN_ID_PATTERN` (`\d{8}-\d{4}_heldout_[0-9a-f]{8}`); `member_weights_sha256_prefix` equals the card's `model.weights_sha256_prefix` (T-16-23); `subject_sha256_prefix` and `lock_file_sha256_after_prefix`, when present, are 12-hex; every metric entry with a non-null `value` has a `ci95` of two finite numbers at any depth under `metrics`; the once-phrase (`evaluated\s+once`, case-insensitive, any whitespace) anywhere in the block is an error when `test_access_count > 1` (T-16-26).
- The whole card still goes through `scan_public_payload(..., forbid_internal_ids=True)` (T-16-24): the default label and text pass; barcode, GDC UUID, `data/eval_locks/...`, `attention.h5` and `slide_`/`inf_` ids are rejected in `text`, `comparison_note` and `label`, and the matched text is never echoed.
- 44 new tests (87 in `test_model_card.py`); the 43 pre-existing tests pass unchanged.

## Exact held-out block field list (read by 16-12, 16-14, 16-16)

`card["held_out_test"]` of an evaluated 1.2 card (top-level key, not `metrics.held_out_test`):

- `status` = `"evaluated"`, `label` (from `wording.held_out_label`), `text`, `test_access_count` (int >= 1), `rerun_count`, `evaluated_at`
- `test_run_id` (`YYYYMMDD-HHMM_heldout_<8 hex>`), `subject_sha256_prefix`, `lock_file_sha256_after_prefix` (12-hex each), `member_id`, `member_weights_sha256_prefix` (12-hex, must equal the card's `model.weights_sha256_prefix`)
- `n_patients` (int >= 1), `n_slides`, `n_institutions`, `class_counts`
- `metrics`: `roc_auc`, `balanced_accuracy`, `accuracy` (+ `wilson95`), `macro_f1`, `pr_auc{LUAD, LUSC}`, `brier{before_t, after_t}`, `nll{before_t, after_t}`, `ece_em5{before_t, after_t}`, `ece_ew10{before_t, after_t}`; every leaf is `{value, ci95, ci_method, reason}` (`ci95` of two numbers whenever `value` is not null; `reason` explains a null value)
- `calibration_note` ("T fitted on pooled CV out-of-fold logits, never on the test"), `comparison_note`, `small_n_note`
- `shortcut_review` (`{note}` or null), `attention_checks` (`{randomisation_median_rho, deletion_d_q10, fold_stability_median_rho as {value, ci95}, caveat}` or null) and `attention_checks_reason` when null

Only `status`, `test_access_count` and the rules above are enforced; the remaining fields are the shape the producer (16-12) and consumers (16-14, 16-16) agree on. Card-level changes: `schema` = `model-card/1.2`, `honesty_note` carries "held-out estimate from a counted access to the site-disjoint test set" in place of "held-out test not yet evaluated", and `limitations` gains the held-out limitation once.

## Task Commits

1. **Task 1: Schema 1.2 gates and apply_held_out_results (tracer)** - `321f839` (feat). The tracer verify (`pytest tests/test_model_card.py`) was re-run after the commit and passed (46 passed) before Task 2 started.
2. **Task 2: Evaluated-block validation, privacy, backward compatibility (TDD)**
   - RED: `2c95c72` (test) - 17 of the 87 tests failed for the right reason (no evaluated-block rules yet)
   - GREEN: `14db226` (feat) - 87 passed; no refactor commit was needed

**Plan metadata:** the docs commit that carries this file (docs: complete plan).

## Files Created/Modified

- `src/ai/wsi_ai/models/model_card.py` - schema 1.2, `apply_held_out_results`, `_carries_v11_rules`, `_v12_plain_errors`, `_held_out_errors(held_out, card)` with `_evaluated_block_errors` and `_metric_errors`; imports `wsi_ai.evaluation.wording` (still torch-free, tested)
- `src/ai/tests/test_model_card.py` - 44 new tests, the `evaluated_block` and `saved_dual_card` helpers

## Decisions Made

- **Strict D-33 rules are gated on schema 1.2.** `test_evaluated_status_requires_access` (Phase 7) pins `{"status": "evaluated", "text": "evaluated", "test_access_count": 1}` as valid on a 1.0 card, and the plan requires every pre-existing test to pass. The count and once-phrase rules apply to every schema; label, run id, weights binding and intervals apply to 1.2, which is the only schema `apply_held_out_results` writes.
- **A 1.0 V0 card moved to 1.2 stays a 1.0-shaped card.** See deviation 1.
- **No "single access" claim in `honesty_note`.** The plan's gloss said "from a single, counted access", but a card with `test_access_count` 2 would then be untrue and `wording` bans the once-phrase; the sentence says "a counted access" and the count is in the block.
- **Metric intervals are checked structurally** (any mapping with a `value` key under `metrics`), so 16-12 may add metrics without touching the validator.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] A literal "1.1 or 1.2" gate would make the real V0 card vanish after the unlock**
- **Found during:** Task 1 (writing the V0 1.0 to 1.2 test against the real card shape)
- **Issue:** The real V0 card is `model-card/1.0` with no `provenance.run_honesty_levels` and encoders without licence fields (checked read-only in `data/models/checkpoints/*/model_card.json`, nothing rewritten). Applying the 1.1 gates to every 1.2 card as the plan words them would reject the V0 card at 1.2 ("a 1.2 TRAINED card requires provenance.run_honesty_levels", encoder licence-field errors), `load_model_card` would return `None`, and V0 would disappear from the API, which is exactly T-16-25. The plan's own `test_apply_held_out_results_v0_1_0_and_v4_1_1_to_1_2` requires V0 to load at 1.2. The pre-existing `test_load_model_card_ignores_unknown_keys` (a 1.2 V0 card with an arbitrary `ablation` block) also needs unknown content ignored.
- **Fix:** `_carries_v11_rules(card, contract)`: the 1.1 rules (run levels, encoders, ablation, deployment, fusion) apply to 1.1 cards and to 1.2 cards that are dual-path or whose encoders carry `license_requires_acceptance`; any other 1.2 card gets `_v12_plain_errors` (licence notice derived from the contract, fusion name). Dual-path 1.2 cards still get every 1.1 rule (tested: dropping `license_notice` makes a 1.2 V4 card unloadable).
- **Files modified:** `src/ai/wsi_ai/models/model_card.py`
- **Verification:** `test_apply_held_out_results_v0_1_0_and_v4_1_1_to_1_2`, `test_model_card_1_2_dual_path_validates_and_loads`, `test_load_model_card_ignores_unknown_keys`
- **Committed in:** `321f839`

**2. [Rule 1 - Bug] Plan's evaluated rules would break a pre-existing test on 1.0/1.1 cards**
- **Found during:** Task 2 design
- **Issue:** Applying the D-33 evaluated rules to every schema fails `test_evaluated_status_requires_access`.
- **Fix:** gated on `schema == 1.2` (see Decisions); count >= 1 and the once-phrase rule apply to all schemas.
- **Files modified:** `src/ai/wsi_ai/models/model_card.py`
- **Verification:** `test_model_card_1_0_and_1_1_still_validate` (legacy minimal evaluated block still valid), the unchanged pre-existing test
- **Committed in:** `14db226`

**3. [Rule 1 - Honesty] `honesty_note` sentence worded for any access count**
- **Found during:** Task 1
- **Issue:** "single, counted access" is false at `test_access_count` > 1.
- **Fix:** "held-out estimate from a counted access to the site-disjoint test set".
- **Files modified:** `src/ai/wsi_ai/models/model_card.py`
- **Committed in:** `321f839`

**4. [Rule 3 - Blocking/cosmetic] Test import block re-sorted**
- ruff's `I001` autofix added one blank line in the test imports (the file already failed `I001` before this plan); the three `C408` warnings in the file are pre-existing and untouched.

---

**Total deviations:** 4 (3 Rule 1 behaviour/honesty fixes, 1 cosmetic)
**Impact on plan:** All needed for the plan's own goal (no card disappears, every pre-existing test passes, honest wording). No scope creep; only the two declared files changed.

## Verification

- `cd src/ai && ../backend/.venv/bin/python -m pytest tests/test_model_card.py -q`: 87 passed (43 pre-existing + 44 new).
- Acceptance greps: `MODEL_CARD_SCHEMA_1_2 = "model-card/1.2"` 1, `def apply_held_out_results` 1, `HELD_OUT_LABEL_PREFIX` 2 (>= 1).
- Full `src/ai` suite (own run, `16-10-ai-suite.txt` in the session scratchpad): 4674 collected, 4667 selected (7 deselected), 218 failed or errored (124 FAILED + 94 ERROR, all in `test_knowledge_*` and 3 `test_retrieval_linking` errors, the known `[rag-build]` set; none in a model-card, backend-card or Phase 16 file), 1 skipped (`test_filelock.py:133`), so 4448 passed (4404 after 16-07 plus the 44 new tests).
- Backend suite: 348 collected, all passed (no F or E in the run).
- `ruff check` on `model_card.py`: clean.
- Real held-out test untouched: `data/eval_locks/` still absent; no file under `data/` was written or rewritten (the six real cards were only read to check their shape).

## Issues Encountered

None.

## Known Stubs

None.

## Threat Flags

None - the plan's four threats are covered (T-16-23 prefix and sha check, T-16-24 whole-card privacy scan, T-16-25 gates and load tests, T-16-26 count rule and once-phrase rule); no new network, auth or file surface.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- 16-12 can build the block against the field list above and call `apply_held_out_results`; its output validates with `validate_model_card` when the prefix fields are 12-hex, the label comes from `wording.held_out_label`, the run id matches `HELD_OUT_RUN_ID_PATTERN` and `member_weights_sha256_prefix` is the card's own prefix.
- 16-23 may validate through `load_model_card` on a temp copy; V0 (1.0) and V1-V5 (1.1) both reach 1.2 and load.
- The real registered cards are untouched; they move to 1.2 only through 16-23's tool after the unlock.

---
*Phase: 16-vision-held-out-evaluation*
*Completed: 2026-10-20*

## Self-Check: PASSED

- FOUND: `src/ai/wsi_ai/models/model_card.py`, `src/ai/tests/test_model_card.py`
- FOUND commits: `321f839`, `2c95c72`, `14db226`
- All acceptance criteria and the plan verification re-run green (87 passed); full-suite failing set equals the known 218 (Phase 11 knowledge tests and 3 `test_retrieval_linking` errors).
