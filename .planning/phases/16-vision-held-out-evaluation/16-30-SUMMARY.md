---
phase: 16-vision-held-out-evaluation
plan: 30
subsystem: evaluation
tags: [gap-closure, g-1, model-card-1.2, attention-card-block, validator, main-checkout-read-only, d-23, d-33, d-34]

requires:
  - phase: 16-vision-held-out-evaluation
    provides: "16-02 card writer (update_model_card.py), 16-10 validator (model-card/1.2 evaluated block), 16-12 held_out_card_block, 16-23 attention summary"
provides:
  - "HELD_OUT_RANDOMISATION_LEVELS and HELD_OUT_RANDOMISATION_FLAG_LEVEL in wsi_ai.models.model_card (D-10, D-23)"
  - "Card builder: attention_checks carries randomisation_stage, randomisation_level, attention_uv_median_rho {value, ci95, reason} and attention_uv_level next to randomisation_median_rho, values copied from attention_checks.json unchanged"
  - "update_model_card exits 7 model_card_invalid when the run's randomisation levels or flag stage are not the pre-registered ones"
  - "Validator _attention_block_errors: 16-02 shape still valid, the four new keys all-or-none and pre-registered, two-number ci95 for every valued leaf, non-empty caveat, null attention_checks needs a reason"
affects: [16-31, 16-32, 16-33]

estimate:
  tokens: 50000
  tasks: 2
actuals:
  tokens: 4900
  tasks: 2
  commits: 2

tech-stack:
  added: []
  patterns:
    - "Additive optional keys inside model-card/1.2, validated all-or-none, so cards written before the change keep loading"

key-files:
  created: []
  modified:
    - "src/ai/wsi_ai/models/model_card.py"
    - "src/ai/wsi_ai/evaluation/heldout.py"
    - "experiments/update_model_card.py"
    - "src/ai/tests/test_model_card.py"
    - "src/ai/tests/test_heldout_eval.py"
    - "experiments/tests/test_update_model_card.py"

key-decisions:
  - "16-30: four additive keys inside model-card/1.2 (no 1.3 bump), validated all-or-none; randomisation_median_rho keeps its meaning and value (still the flag stage instance_encoder), attention_uv is added alongside as the descriptive attention_head level"
  - "16-30: a level or stage outside the pre-registered map is exit 7 in the builder and a validation error in the validator; the card never names a level other than the stage that produced the number next to it"
  - "16-30: leaves without a value need no reason in the validator (same tolerance as the metrics leaves); the builder always supplies one for the missing attention_uv stage"

requirements-completed: [EVV-02, EVV-03]

coverage:
  - id: D1
    description: "On the trained-provenance synthetic run, V4 and V0 cards carry randomisation_stage instance_encoder, randomisation_level encoder_and_head and attention_uv_median_rho (value and ci95 equal to the run file's attention_uv stage), attention_uv_level attention_head; V1 keeps attention_checks null with its reason"
    requirement: EVV-02
    verification:
      - kind: test
        ref: "experiments/tests/test_update_model_card.py#test_update_model_card_names_the_randomisation_level_and_adds_attention_uv"
        status: pass
    human_judgment: false
  - id: D2
    description: "A missing attention_uv stage gives value null, ci95 null and a non-empty reason, never 0; a run with other randomisation levels or flag stage exits 7 and leaves the card byte-identical"
    requirement: EVV-02
    verification:
      - kind: test
        ref: "experiments/tests/test_update_model_card.py#test_update_model_card_refuses_levels_outside_the_preregistration"
        status: pass
    human_judgment: false
  - id: D3
    description: "The validator accepts the 16-02 shape and the new shape, rejects partial key sets, non-preregistered pairs, valued leaves without a two-number ci95, empty caveat and null attention_checks without a reason"
    requirement: EVV-03
    verification:
      - kind: test
        ref: "src/ai/tests/test_model_card.py#test_evaluated_block_attention_old_shape_still_validates (and the five sibling test_evaluated_block_attention_* tests)"
        status: pass
      - kind: test
        ref: "src/ai/tests/test_heldout_eval.py#test_held_out_card_block_carries_randomisation_level_and_attention_uv, #test_held_out_card_block_partial_attention_keys_raise"
        status: pass
    human_judgment: false
  - id: D4
    description: "The six registered real cards, unchanged on disk, still load; lock sha256 51def041... and access_count 1 identical before and after; update_model_card.py stays torch-free"
    requirement: EVV-03
    verification:
      - kind: other
        ref: "Task 2 second verify command: prints 'six registered cards load', lock sha256 equal, access_count 1"
        status: pass
      - kind: test
        ref: "experiments/tests/test_update_model_card.py#test_update_model_card_is_torch_free"
        status: pass
    human_judgment: false

duration: 25min
completed: 2026-10-22
status: complete
---

# Phase 16 Plan 30: Model-card attention block (stage and level naming, attention_uv rho, validator) Summary

**The card builder now names the randomisation stage and level of randomisation_median_rho and adds the attention_uv rho (attention_head level) as four additive, all-or-none keys inside model-card/1.2, copied unchanged from attention_checks.json, and the 16-10 validator checks the attention block while the six registered cards still load unchanged.**

## Performance

- **Duration:** about 25 min (the experiments update_model_card suite takes about 2 min per run)
- **Tasks:** 2 (a tracer, a TDD auto task)
- **Files:** 6 modified, no file created

## Accomplishments

- Task 1 (tracer): `HELD_OUT_RANDOMISATION_LEVELS` and `HELD_OUT_RANDOMISATION_FLAG_LEVEL` live in `model_card.py` (imported by `heldout.py` like `HELD_OUT_RUN_ID_PATTERN`, no cycle). `_attention_summary` reads `randomisation.levels`, the flag stage and the attention_uv stage; `held_out_card_block` copies the four keys through `_randomisation_level_keys` (all or none, pre-registered pair only, else ValueError mapped to exit 7). The caveat note now names both randomisation levels and the 95 % patient-cluster bootstrap interval of the per-slide mean.
- Task 2 (TDD): the eight behaviour tests were written first and failed (24 failed, 8 passed on the parameterised set), then `_attention_block_errors` made them pass. Rules: valued leaves need a two-number ci95, caveat non-empty, four new keys all-or-none, level `encoder_and_head`, stage `instance_encoder`, second level `attention_head`; null attention_checks needs a non-empty attention_checks_reason.
- Read-only compatibility proof: the six registered cards under `data/models/checkpoints/` load, lock file sha256 `51def041de3707fc51f9c20b49c8a1eb1f80ae1cd89fa4f1a728f2a62750159b` unchanged, access_count 1.

## Verification

- `experiments/tests/test_update_model_card.py`: 19 passed (full file, run twice, once after each task).
- `src/ai/tests/test_model_card.py`, `test_heldout_eval.py`, `test_evaluation_wording.py`: 181 passed; `test_cv_analysis.py`, `test_privacy.py`, `test_synthetic_fixture.py`, `test_visualization_heatmap.py`: 195 passed.
- `src/backend/tests/test_phase16_heldout_card.py`, `test_analysis_api.py`, `test_screening_api.py`: 89 passed (the backend projection reads the new shape without change).
- The full `src/ai` suite was not run (the orchestrator's 218 known Phase 11 failures are unrelated); only the files that touch the card were run.

## Deviations from Plan

None - plan executed exactly as written. The `test_update_model_card_names_the_randomisation_level_and_adds_attention_uv` test also covers V0 through the existing `install_v0_card` helper as the plan lists V0 and V4. No pre-existing fixture violated a new rule.

## Self-Check: PASSED

- Commits 3728852 (Task 1) and 1c06b6c (Task 2) exist; the six modified files are present; no registered card, lock file or held-out data was written (lock access_count stays 1).

## Next Phase Readiness

Ready for 16-31 and 16-32 (consumers: backend projection and UI accept the new keys); 16-33 re-applies the six cards after both. Real cards carry none of the new keys until then.
