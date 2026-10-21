---
phase: 16-vision-held-out-evaluation
plan: 31
subsystem: backend
tags: [gap-closure, g-1, g-3, held-out-view, in-05, in-06, main-checkout-read-only, d-35]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "16-30 card attention block (attention_uv_median_rho, randomisation_stage, randomisation_level, attention_uv_level inside model-card/1.2)"
provides:
  - "GET /api/models/{id}/card serves metrics.held_out_test.attention_checks.attention_uv_median_rho as {value, ci95} and the three level tokens, only when the card carries them"
  - "Level and stage tokens are allowlisted from HELD_OUT_RANDOMISATION_LEVELS (keys and values); any other value projects as null"
  - "app.schemas.analysis.HeldOutRocAuc, a closed five-key pydantic model typing ModelInfo.held_out_roc_auc (IN-06b)"
  - "The real-state evaluated-card test compares held_out_test_access_count with real_test_lock_access_count() (IN-05b)"
affects: [16-32, 16-33, 16-38]

estimate:
  tokens: 35000
  tasks: 2
actuals:
  tokens: 3700
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Additive named-key projection: new card keys are emitted only when present, so an older card projects byte-identically"
    - "Token allowlist imported from the torch-free wsi_ai.models.model_card, no raw card string reaches the API body"

key-files:
  created: []
  modified:
    - "src/backend/app/services/screening_service.py"
    - "src/backend/tests/test_screening_api.py"
    - "src/backend/app/schemas/analysis.py"
    - "src/backend/tests/test_analysis_api.py"
    - "src/backend/tests/test_phase16_heldout_card.py"

key-decisions:
  - "16-31: D-35 amendment, recorded not silent. D-35 locks held_out_roc_auc as dict[str, Any] | None with the five keys {value, ci95, n_patients, n_institutions, label}. IN-06b supersedes only the dict typing with HeldOutRocAuc (extra=forbid) over the same closed five-key set; field name, keys, values and the GET /api/models JSON are unchanged. 16-38 records the amendment in the ADR-50 amendment block and in a dated pointer under D-35 in 16-CONTEXT.md."
  - "16-31: attention_uv_median_rho and the three token keys are emitted only when the card mapping contains them; the three 16-02 leaves keep their always-present behaviour (null when absent)."
  - "16-31: the real-state test keeps its name (the VALIDATION map and the 16-02 SUMMARY cite it); only the assertion follows the lock, so a card still carrying count 1 fails against lock count 2 until 16-33 re-applies the cards (T-16-109)."

requirements-completed: [EVV-01, EVV-03]

coverage:
  - id: D1
    description: "The card endpoint serves the uv leaf as {value, ci95} and the three level tokens for a 1.2 card carrying the 16-30 keys; the body passes scan_public_payload(forbid_internal_ids=True) and holds no 64-hex string"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_card_projection_carries_the_randomisation_level_and_attention_uv"
        status: pass
    human_judgment: false
  - id: D2
    description: "A token outside HELD_OUT_RANDOMISATION_LEVELS projects as null; a 16-02-shape attention mapping projects without any new key; the attention-null card still projects attention_checks null"
    requirement: EVV-03
    verification:
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_card_projection_drops_an_unknown_level_token"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_card_projection_old_attention_shape_has_no_new_keys"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_screening_api.py#test_card_projection_flattens_held_out_metrics"
        status: pass
    human_judgment: false
  - id: D3
    description: "ModelInfo.held_out_roc_auc is HeldOutRocAuc | None with exactly five keys, an extra key is rejected, and the GET /api/models JSON for an evaluated and a not-evaluated card is unchanged"
    requirement: EVV-01
    verification:
      - kind: unit
        ref: "src/backend/tests/test_analysis_api.py#test_held_out_roc_auc_is_a_typed_model"
        status: pass
      - kind: unit
        ref: "src/backend/tests/test_analysis_api.py#test_models_list_exposes_held_out_metrics_when_evaluated"
        status: pass
    human_judgment: false
  - id: D4
    description: "The real-state test compares the served access count with real_test_lock_access_count() on copies of the registered V0 and V4 directories and passes on the real state (lock count 1); the full backend suite and the torch import guard are green, lock sha256 and count unchanged"
    requirement: EVV-03
    verification:
      - kind: integration
        ref: "src/backend/tests/test_phase16_heldout_card.py#test_registered_deployed_card_evaluated_access_count_1"
        status: pass
      - kind: other
        ref: "cd src/backend && .venv/bin/python -m pytest -q -o addopts='' -rs: 372 passed, 0 skipped; lock sha256 51def041de37... before and after, access_count 1"
        status: pass
    human_judgment: false

duration: 15min
completed: 2026-10-22
status: complete
---

# Phase 16 Plan 31: Backend serves the card attention keys, typed held_out_roc_auc, lock-following real-state test Summary

**The card endpoint now projects the 16-30 attention_uv rho and the allowlisted randomisation stage and level tokens (old cards project unchanged), `held_out_roc_auc` is a closed five-key `HeldOutRocAuc` model with an identical JSON body, and the real-state evaluated-card test follows the lock count instead of a literal.**

## Performance

- **Duration:** about 15 min (the full backend suite takes about 2 min)
- **Tasks:** 2 (a tracer, a TDD auto task)
- **Files:** 5 modified, none created

## Accomplishments

- Task 1 (tracer, 0d6fae7): `_held_out_attention_checks` keeps the three 16-02 leaves always present, and adds `attention_uv_median_rho` (`{value, ci95}` or a bare finite number) and the tokens `randomisation_stage`, `randomisation_level`, `attention_uv_level` only when the card mapping has them. A token is kept when it is a key or value of `HELD_OUT_RANDOMISATION_LEVELS` (imported from the torch-free `wsi_ai.models.model_card`), otherwise null. A small helper `_attention_leaf` replaces the inline leaf branch. Three tests: the full 16-30 card through the HTTP endpoint (privacy scan with `forbid_internal_ids=True`, no 64-hex), an unknown token (`"attention_w"`, an 80-character stage) projecting null, and the 16-02 shape projecting with exactly the old four keys.
- Task 2 (6cf1d48): `HeldOutRocAuc(BaseModel, extra="forbid")` with `value`, `ci95`, `n_patients`, `n_institutions`, `label`; `ModelInfo.held_out_roc_auc: HeldOutRocAuc | None`. `analysis_service._held_out_public_fields` is untouched and still builds the dict, which pydantic validates. The new test failed first (ImportError) and passes now. `test_registered_deployed_card_evaluated_access_count_1` reads the lock count once through `real_test_lock_access_count()`, asserts it is at least 1 and compares each served `held_out_test_access_count` with it, reading copies of the registered V0 and V4 directories as before.
- Full backend suite: 372 passed, 0 skipped (368 after Wave 1 plus four new tests); the real-state test ran and passed, so it is absent from the `-rs` skip list; the torch import guard passes.

## Verification

- `tests/test_screening_api.py -k "held_out or projection or card"`: 26 passed; whole file 35 passed.
- `tests/test_analysis_api.py` and `tests/test_phase16_heldout_card.py`: 58 passed, no skip.
- Full backend suite `cd src/backend && .venv/bin/python -m pytest -q -o addopts="" -rs`: 372 passed in 123.6 s.
- Lock: sha256 `51def041de3707fc51f9c20b49c8a1eb1f80ae1cd89fa4f1a728f2a62750159b` before and after; `test_lock status` reports `"access_count": 1`. No test spent an access; the registered card directories were only copied.
- Acceptance greps: `attention_uv_median_rho` 2 and `HELD_OUT_RANDOMISATION_LEVELS` 3 in `screening_service.py`; `class HeldOutRocAuc` 1; `real_test_lock_access_count()` 3 lines in `test_phase16_heldout_card.py`.

## Deviations from Plan

None - plan executed exactly as written. One addition beyond the listed tests: `test_card_projection_old_attention_shape_has_no_new_keys` pins the "old card projects exactly as before" truth directly at the projection level. The TDD task landed as one commit (the new typed-model test was seen failing with an ImportError before the schema change); the IN-05b assertion change is test-only and small, so it shares that commit.

## Known Stubs

None.

## Threat Flags

None. No new endpoint, auth path or file access; T-16-108 (named-key projection, tokens allowlisted, privacy-scanned body), T-16-109 (count follows the lock) and T-16-110 (copies in tmp_path, lock sha256 unchanged) are mitigated as planned.

## Self-Check: PASSED

- Commits 0d6fae7 (Task 1) and 6cf1d48 (Task 2) exist; the five modified files are present; no real registry, lock or run directory was written.

## Next Phase Readiness

Ready for 16-32 (UI) and 16-38 (records the D-35 amendment for the typed `held_out_roc_auc`). 16-33 re-applies the six real cards after 16-31 and 16-32; until then the real cards carry none of the new keys and the real-state test passes at lock count 1.
