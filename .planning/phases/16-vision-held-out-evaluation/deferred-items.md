# Phase 16 deferred items

Out-of-scope discoveries logged by plan executors; none blocks the plan that found it.

## From 16-14 (backend held-out fields)

- `src/backend/tests/test_phase10_real_heatmap.py` lines 258 and 273 assert that the real V0 card's screening summary and
  card body still carry `HELD_OUT_NOT_EVALUATED`. The test passes today. Once 16-23 writes the evaluated block into the
  real V0 card it will fail, so 16-23 (or the 16-01 closure) must change those assertions to follow the real held-out lock
  read-only, as `expected_held_out_status` / `real_test_lock_access_count` in `src/backend/tests/test_phase7_real_tcga.py`
  now do. Not edited by 16-14: the file is outside that plan's declared files.
  **RESOLVED in 16-02** (commit `4fa30c3`, test-only): both assertions now follow the read-only lock count through
  `expected_held_out_status` / `real_test_lock_access_count` (0 accesses: exact "not yet evaluated"; from 1: the evaluated D-01
  wording with the same access count). Full backend suite after the fix: 368 passed, 0 skipped.

## From 16-25 (held-out runbook and ADRs)

- `experiments/evaluate_test.py --help` describes `--reason` and `--rerun` as "(stage run only)", but `STAGE_FLAGS["attention"]`
  accepts both (an attention rerun, 16-21) and the module docstring says so. The runbook documents the code (`--stage attention
  --rerun --reason TEXT`); the two argparse help strings are stale. A one-line help-text fix belongs to a later code plan or the
  gap plan; docs-only 16-25 did not touch `experiments/evaluate_test.py`.
- The stdout closing line is `Held-out test accessed N time(s)` (`access_count_line`), while 16-CONTEXT D-27 words it
  `test accessed N time(s)`. The runbook uses the code's text; the label and access line inside reports and cards
  (`test accessed N time(s)`) are a different string and unchanged.

## From 16-02 (post-unlock closure, user decision at the card checkpoint)

- **OPEN (gap plan, user reply "approve + gap item (Recommended)").** The six registered cards were updated as shown by the dry
  runs, with this known presentation gap: the attention block on the V0 and V4 cards should (a) name its randomisation stage
  (`instance_encoder`, the pre-registered `encoder_and_head` flag-level stage, D-23) next to `randomisation_median_rho`, which
  today carries no stage name, and (b) also show the `attention_uv` rho (V0 -0.27, V4 -0.50, absolute value 0.497), which is in
  REPORT.md and `docs/vision-heldout-report.md` but not on any card. Fix: change the card builder
  (`wsi_ai.evaluation.heldout.held_out_card_block` and the `attention_summary` contract it consumes, with the 16-23
  `update_model_card.py` summary builder and the 16-10 validator), then **re-apply the six cards with
  `experiments/update_model_card.py`** (the before copy of the first update is kept, the after copy is rewritten). Route:
  `/gsd-plan-phase 16 --gaps` after verification. The cards stay as written until then; they say nothing false, they omit the
  stage name and the attention_uv value. No access is involved (the lock stays at 1; a card rewrite reads the run files only).
