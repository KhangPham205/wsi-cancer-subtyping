---
phase: 10-explainability-screening-output-ui
plan: 06
subsystem: evaluation
tags: [attention-checks, randomisation, deletion, stability, cluster-bootstrap, r-49]

requires:
  - phase: 05-evaluation-protocol
    provides: "stats.cluster_bootstrap (05-04), run_manifest module (the plan's precondition gate)"
provides:
  - "wsi_ai.evaluation.attention_checks: torch-free, scipy-free numerics (spearman, summarize_randomization, summarize_deletion, stability, summarize_stability)"
  - "wsi_ai.inference.attention_probes: torch probes (randomize_cascade, attention_for_bag, DeletionRecord, deletion_probe)"
  - "src/ai/tests/test_attention_checks.py: 10 synthetic tests incl. the split-agnostic no-lock-import guard"
affects: [10-11 attention-checks CLI, 16-01, 16-02 held-out attention under Phase 16's own subject]

actuals:
  tokens: 7700
  tasks: 2
  commits: 4

tech-stack:
  added: []
  patterns:
    - "Torch-free numerics module + torch probe module split (API process never imports the probes)"
    - "CI delegated to stats.cluster_bootstrap, called through the module attribute so a spy can verify clusters"
    - "Undefined quantities are None plus a reason, never 0 or False"

key-files:
  created:
    - src/ai/wsi_ai/evaluation/attention_checks.py
    - src/ai/wsi_ai/inference/attention_probes.py
    - src/ai/tests/test_attention_checks.py
  modified: []

key-decisions:
  - "ci_method is the literal 'cluster_bootstrap_percentile' (stats.BootstrapResult.method is 'percentile'); B and seed recorded per q (R-36)"
  - "summarize_stability rows are {patient_key, inference_id, stability} where stability is the stability() output; pairwise_median_rho pools every defined (slide, pair) rho"
  - "summarize_randomization omits stages with no rows; differs_heuristic.by_stage is None (not False) when no rho is defined"
  - "deletion_probe takes records as DeletionRecord or Mapping (duck-typed), because the torch-free module cannot import the torch dataclass"

patterns-established:
  - "Library split-agnostic by signature: no split / label_csv / slide_ids parameter anywhere, enforced by a subprocess import test"

requirements-completed: [XAI-06]

coverage:
  - id: D1
    description: "torch-free spearman (average-rank Pearson, (None, reason) for constant or too-short input) and summarize_randomization in CASCADE_STAGES order"
    requirement: XAI-06
    verification:
      - kind: unit
        ref: "src/ai/tests/test_attention_checks.py#test_spearman_basic_and_constant_none"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_attention_checks.py#test_summarize_randomization_orders_stages_and_reports_undefined"
        status: pass
    human_judgment: false
  - id: D2
    description: "randomize_cascade works on a deep copy, cumulative classifier -> attention_w -> attention_uv -> instance_encoder, source model unchanged, and attention decorrelates on a tiny trained ABMIL"
    requirement: XAI-06
    verification:
      - kind: unit
        ref: "src/ai/tests/test_attention_checks.py#test_randomize_cascade_changes_only_target_layers"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_attention_checks.py#test_randomized_attention_decorrelates"
        status: pass
    human_judgment: false
  - id: D3
    description: "deletion_probe in raw softmax probability (top-attended beats random on a planted signal) and summarize_deletion with a cluster-bootstrap CI over patient clusters"
    requirement: XAI-06
    verification:
      - kind: unit
        ref: "src/ai/tests/test_attention_checks.py#test_deletion_top_beats_random_on_planted_signal"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_attention_checks.py#test_summaries_have_ci_and_method"
        status: pass
    human_judgment: false
  - id: D4
    description: "fold stability (pairwise rho, pooled median) and the split-agnostic, lock-free import guard (R-49)"
    requirement: XAI-06
    verification:
      - kind: unit
        ref: "src/ai/tests/test_attention_checks.py#test_stability_identical_models_rho_one"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_attention_checks.py#test_attention_library_split_agnostic_no_lock_import"
        status: pass
    human_judgment: false

duration: 25min
completed: 2026-10-19
status: complete
---

# Phase 10 Plan 06: Attention sanity-check library Summary

**Torch-free attention-check numerics (Spearman, randomisation, deletion with patient-cluster bootstrap CI, fold stability) plus torch probes (cascade randomisation, attention, deletion), proven split-agnostic with no lock import.**

## Performance

- **Duration:** about 25 min
- **Completed:** 2026-10-19
- **Tasks:** 2 (1 tracer, 1 TDD)
- **Files modified:** 3 created, 0 modified
- **Wave:** 1

## Accomplishments

- `wsi_ai.evaluation.attention_checks`: `CASCADE_STAGES`, `DIFFERS_RULE`, `CAVEAT`, `spearman`, `summarize_randomization`, `summarize_deletion`, `stability`, `summarize_stability`. No torch or scipy import, no resampling loop (`default_rng` count 0).
- `wsi_ai.inference.attention_probes`: `attention_for_bag`, `randomize_cascade`, frozen `DeletionRecord`, `deletion_probe`.
- `summarize_deletion` gets its 95 % CI only from `stats.cluster_bootstrap` with `patient_key` clusters (B = 2000, seed 1337 by default).
- Ten tests, all synthetic, on a tiny gated ABMIL trained 200 Adam steps on a planted class-1 feature.
- Full `src/ai` suite: 1777 passed, 1 skipped.

## Contract for Phase 16 (16-01 / 16-02) and the 10-11 CLI

- Cascade stage names (cumulative, in this order): `classifier`, `attention_w`, `attention_uv` (attention_u and attention_v), `instance_encoder`.
- `summarize_randomization(rows)` rows: `{patient_key, inference_id, stage, rho, reason}`; returns `{cascade: [{stage, median_rho, iqr, n, n_undefined, per_slide}], differs_heuristic: {rule: "median_rho < 0.5", by_stage}}`.
- `summarize_deletion(records, qs, *, groups, B=2000, seed=1337)` returns `{qs, per_q: [{q, n, n_clusters, mean_drop_top, mean_drop_random, mean_diff, ci95, ci_method, B, reason}]}`; `ci_method == "cluster_bootstrap_percentile"`. Records: `DeletionRecord` or a mapping with `qs`, `drop_top`, `drop_random`.
- `stability(attn_by_model)` returns `{pairs: [{a, b, rho, reason}], median_rho}`; `summarize_stability(per_slide)` takes `{patient_key, inference_id, stability}` rows and returns `{models, pairwise_median_rho, per_slide}`.
- `deletion_probe(model, bag, attention, target_index, qs=(1, 5, 10, 20), n_random=20, seed=1337, *, chunk=None)`; a q with `k_q >= N` is `None`.
- The 05-04 gate (`cluster_bootstrap` and `run_manifest.py` present) held at start.

## Task Commits

1. **Task 1 (tracer): spearman, summarize_randomization, randomize_cascade, attention_for_bag** - `01f8902` (feat)
2. **Task 2 RED: failing tests for deletion, stability, summaries, import guard** - `d7415b8` (test)
3. **Task 2 GREEN: deletion probe, cluster-bootstrap summaries, fold stability** - `7a8ec31` (feat)

**Plan metadata:** this SUMMARY commit (docs: complete plan).

The tracer feedback gate ran in its autonomous form per the user's 2026-10-19 decision: after committing Task 1 the tracer's `<verify>` was re-run end to end, passed, and the run logged `Tracer verified end-to-end - expanding` before Task 2. No `checkpoint:human-verify` was returned.

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/attention_checks.py` - torch-free, scipy-free numerics, split-agnostic, no lock.
- `src/ai/wsi_ai/inference/attention_probes.py` - torch probes for cascade randomisation, attention extraction, deletion.
- `src/ai/tests/test_attention_checks.py` - 10 synthetic tests including the subprocess no-lock-import and no `split` / `label_csv` / `slide_ids` parameter guard.

## Decisions Made

See `key-decisions` in the frontmatter. Notable: `ci_method` is spelled `cluster_bootstrap_percentile` explicitly rather than copied from `BootstrapResult.method`; undefined summaries use `None`, never `False` or 0.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing critical functionality] Added keyword-only `chunk=None` to `deletion_probe`**
- **Found during:** Task 2
- **Issue:** the planned signature has no way to pass `instance_chunk_size`; real whole-slide bags need chunked forward passes to fit memory, and the base probability and every after-removal probability must use the same evaluation path.
- **Fix:** added `*, chunk: int | None = None` after `seed`, forwarded to the model. The planned positional signature is unchanged.
- **Files modified:** `src/ai/wsi_ai/inference/attention_probes.py`
- **Verification:** all `deletion_probe` tests pass with the default.
- **Committed in:** `7a8ec31`

**2. [Precondition wording] The precondition grep prints 2, not 1**
- **Found during:** precondition check before Task 1
- **Issue:** `grep -c "def cluster_bootstrap" stats.py` matches both `cluster_bootstrap` and `cluster_bootstrap_indices`, so it prints 2.
- **Fix:** none needed. Treated the intent (05-04 landed: `cluster_bootstrap` exists, `run_manifest.py` exists) as met after reading the function.
- **Committed in:** n/a

---

**Total deviations:** 1 auto-fix (Rule 2), 1 precondition-wording note.
**Impact on plan:** none on the contract; the extra keyword is additive.

## Issues Encountered

None. The known timing-sensitive tests (`test_gdc_test_doubles`, `test_dual_path` wall-time budgets) passed in the full run.

## User Setup Required

None - no external service configuration and no new `WSI_*` setting.

## Known Stubs

None.

## Threat Flags

None. The only trust boundary (library caller to held-out data) is mitigated as planned: the API has no split, label or slide-list parameter, a subprocess test asserts no module ending in the Phase 5 lock module name is imported, and the XR-15 exit grep reports 0 for both files (T-10-06-01). The CI comes only from `stats.cluster_bootstrap` with B, seed and `ci_method` recorded (T-10-06-02). `per_slide` rows carry `patient_key` and `inference_id` only (T-10-06-03, scanned by the CLI in 10-11).

## Next Phase Readiness

- 10-11 can build `experiments/attention_checks.py` on this library; 16-01 and 16-02 consume the contract above.
- No blockers.

## Self-Check: PASSED

- Files present: `attention_checks.py`, `attention_probes.py`, `test_attention_checks.py`.
- Commits found: `01f8902`, `d7415b8`, `7a8ec31`.
- Acceptance greps: no torch/scipy import in `attention_checks.py` (0), `CASCADE_STAGES` line (1), `cluster_bootstrap(` (1), `default_rng` (0), XR-15 grep (0 and 0).
- Verification: `tests/test_attention_checks.py` 10 passed; full `src/ai` suite 1777 passed, 1 skipped.

---
*Phase: 10-explainability-screening-output-ui*
*Completed: 2026-10-19*
