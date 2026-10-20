---
phase: 16-vision-held-out-evaluation
plan: 04
subsystem: evaluation-attention
tags: [attention-checks, xai-06-owner-module, randomisation, deletion, stability, channel-gate, d-22, d-23, d-24, d-25, d-26]

requires:
  - phase: 10-explainability-screening-output-ui
    provides: "wsi_ai.evaluation.attention_checks and wsi_ai.inference.attention_probes (10-06), the XAI-06 library this plan extends"
  - phase: 05-evaluation-protocol
    provides: "stats.cluster_bootstrap (patient-cluster CIs, R-36)"
provides:
  - "attention_checks.topk_jaccard (k = max(1, ceil(fraction N)), ties by lower row index)"
  - "attention_checks.summarize_randomization_seeded (seed average per slide, median/mean/ci95, median |rho|, mean Jaccard, insensitive_to_parameters flag)"
  - "attention_probes.DeletionRecord.flip_top / flip_random_rate and summarize_deletion flip_rate_top / flip_rate_random"
  - "attention_checks.stability(jaccard_fraction=...), summarize_stability_ci, channel_gate_summary"
  - "src/ai/tests/test_heldout_attention.py (13 tests)"
affects: [16-13, 16-21, 16-22]

actuals:
  tokens: 10800
  tasks: 2
  commits: 3

tech-stack:
  added: []
  patterns:
    - "Additive extension of the Phase 10 owner modules: optional dataclass fields and keyword-only options keep the 10-06 tests and the 10-11 CLI unchanged"
    - "Undefined statistics are (None, reason) or None plus a counted n_undefined, never 0"
    - "One forward per removal yields both probability drop and argmax flip (_score)"

key-files:
  created:
    - src/ai/tests/test_heldout_attention.py
  modified:
    - src/ai/wsi_ai/evaluation/attention_checks.py
    - src/ai/wsi_ai/inference/attention_probes.py
    - src/ai/tests/test_attention_checks.py

key-decisions:
  - "RNG deviation kept as the user decided 2026-10-19: cascade seed + stage index per cumulative stage, deletion default_rng((seed, int(q))) shared across slides; recorded in the attention_checks module docstring; REPORT.md states it in 16-22"
  - "The two pre-registered levels map to existing stages (attention_head = attention_uv, encoder_and_head = instance_encoder), pinned by test_cascade_stages_map_to_preregistered_levels; the CONTEXT UNVERIFIED tag is resolved"
  - "Flip is measured against the argmax class of the full bag (not target_index), from the same forward as the probability"
  - "stability() gains a keyword-only jaccard_fraction instead of changing its pair records, so the 10-06 exact-dict test passes unchanged"
  - "channel_gate_summary returns (summary | None, reason) like spearman; a non-channel model (gate None) gives (None, 'no_channel_gate')"
  - "summarize_randomization_seeded takes an optional row field slide_id only to separate several slides of one patient; it never appears in the result"

patterns-established:
  - "topk_jaccard uses round(fraction * n, 9) before ceil, because 0.10 * 30 is 3.0000000000000004 in floating point"

requirements-completed: [EVV-02]

coverage:
  - id: D1
    description: "topk_jaccard with k = max(1, ceil(0.10 N)), ties by lower index, identical vectors 1.0, length mismatch (None, reason)"
    requirement: "EVV-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_attention_checks.py#test_topk_jaccard_identity_ties_and_mismatch"
        status: pass
    human_judgment: false
  - id: D2
    description: "Seed-averaged randomisation summary (median, mean, patient-cluster ci95, median |rho|, Jaccard, pre-registered flag), order independent, undefined counted not zeroed; library RNG unchanged and deterministic per seed with the parent untouched"
    requirement: "EVV-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_heldout_attention.py#test_seeded_randomisation_summary_end_to_end"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_heldout_attention.py#test_seeded_summary_averages_seeds_counts_undefined_and_flags"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_heldout_attention.py#test_randomisation_deterministic_per_seed_parent_untouched"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_heldout_attention.py#test_cascade_stages_map_to_preregistered_levels"
        status: pass
    human_judgment: false
  - id: D3
    description: "Classifier re-initialisation leaves attention unchanged and no parameter of the re-initialised V4 instance_encoder (aligners, fusion, projection) equals the parent's"
    requirement: "EVV-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_heldout_attention.py#test_classifier_reinit_leaves_attention_unchanged"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_heldout_attention.py#test_dual_path_instance_encoder_fully_reinitialised"
        status: pass
    human_judgment: false
  - id: D4
    description: "Deletion keeps at least one patch (k = max(1, ceil(qN/100)), N=1 gives None), top beats random on a planted signal with default_rng((seed, q)), flip rates per q in the record and the summary"
    requirement: "EVV-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_heldout_attention.py#test_deletion_count_ceil_min_one_keeps_one_patch"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_heldout_attention.py#test_deletion_top_drops_more_than_random_on_planted_signal"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_heldout_attention.py#test_deletion_flip_rates_reported_per_q"
        status: pass
      - kind: integration
        ref: "experiments/tests/test_attention_checks_cli.py (18 passed, unchanged)"
        status: pass
    human_judgment: false
  - id: D5
    description: "Stability pairs with top-10 % Jaccard and patient-cluster CIs (constant vector undefined, not 0) and the channel-gate summary labelled 'channel-gate summary, not importance; association only'"
    requirement: "EVV-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_heldout_attention.py#test_stability_pairs_and_topk_jaccard"
        status: pass
      - kind: unit
        ref: "src/ai/tests/test_heldout_attention.py#test_channel_gate_summary_only_for_channel_attention"
        status: pass
    human_judgment: false
  - id: D6
    description: "The library stays split-agnostic: no split, label_csv or slide_ids parameter and no lock import (XR-15, R-49)"
    requirement: "EVV-02"
    verification:
      - kind: unit
        ref: "src/ai/tests/test_attention_checks.py#test_attention_library_split_agnostic_no_lock_import"
        status: pass
    human_judgment: false

duration: 12min
completed: 2026-10-20
status: complete
---

# Phase 16 Plan 04: Held-out attention semantics Summary

**The Phase 10 XAI-06 library now carries every D-23..D-26 quantity the held-out attention stage needs (top-10 % Jaccard, seed-averaged randomisation with patient-cluster CIs and the |rho| flag, deletion flip rates, stability CIs, the channel-gate summary), added to its own modules with the Phase 10 RNG unchanged.**

## Performance

- **Duration:** 12 min
- **Started:** 2026-10-20T14:27:31Z
- **Completed:** 2026-10-20T14:40Z
- **Tasks:** 2 (tracer + TDD), 3 commits
- **Files modified:** 4 (1 created)

## Accomplishments

- `topk_jaccard(a, b, fraction=0.10)` returns `(float | None, reason)`; ties by lower row index (the `deletion_probe` order); a float-safe `k` (0.10 x 30 gives 3, not 4); length mismatch gives `(None, "length_mismatch")`.
- `summarize_randomization_seeded(rows, *, groups, B, seed, flag_abs_rho=0.5, flag_stage="instance_encoder")` averages rho and Jaccard over seeds per slide, then per stage reports `median`, `mean`, `ci95` (mean, `stats.cluster_bootstrap` over patient clusters), `median_abs_rho`, `mean_jaccard`, counts (`n_slides`, `n_rows`, `n_undefined`, `n_slides_undefined`) and the flag `insensitive_to_parameters = median |rho| >= 0.5` at the flag stage. Shuffled rows (with their groups) give an identical dict.
- `DeletionRecord` gained optional `flip_top` and `flip_random_rate` (default `None`); `deletion_probe` fills them from the same forward that gives the probability (new private `_score`), `summarize_deletion` adds `flip_rate_top` and `flip_rate_random` per q. A 1-patch bag gives `None` for every q.
- `stability(..., jaccard_fraction=None)`, `summarize_stability_ci(per_slide, *, groups, B, seed)` (rho and Jaccard: median, mean, ci95, undefined pairs counted) and `channel_gate_summary(gate_mean, attention)` (per-branch mean gate and attention-weighted mean, label constant `CHANNEL_GATE_LABEL`).
- The RNG deviation is stated in the `attention_checks` module docstring; `default_rng((seed, int(q)))` appears once and is pinned by a spy test, the cascade seeding is untouched.

## Task Commits

1. **Task 1 (tracer): seed-averaged randomisation end to end** - `ed067f3` (feat)
2. **Task 2 (TDD) RED: failing tests for flip rates, stability CIs, channel-gate summary** - `979715c` (test)
3. **Task 2 (TDD) GREEN: flip rates, stability CIs, channel-gate summary** - `b36eadb` (feat)

No REFACTOR commit. Tracer gate: the tracer verify (`test_heldout_attention.py` + `test_attention_checks.py`) passed after `ed067f3` and again at the end.

## Files Created/Modified

- `src/ai/wsi_ai/evaluation/attention_checks.py` - new functions and docstring deviation; `summarize_deletion` and `stability` extended additively
- `src/ai/wsi_ai/inference/attention_probes.py` - `DeletionRecord` flip fields, `_score`, flip computation in `deletion_probe`
- `src/ai/tests/test_heldout_attention.py` - 13 tests (the plan's 10 named tests plus 3 unit tests of the seeded summary's numerics and input validation)
- `src/ai/tests/test_attention_checks.py` - `test_topk_jaccard_identity_ties_and_mismatch` (the 10 pre-existing tests unchanged)

## Decisions Made

See `key-decisions`. The RNG deviation (D-22/D-23/D-24 amendments, user decision 2026-10-19, RESEARCH A3/C8) is the plan's recorded deviation and is implemented as written: no per-draw `default_rng([1337, draw, slide_index])`, no `named_modules()`-order reset. The `rand:<parent>:<stage>:<seed>` recipe ids describe the library scheme; 16-22 states this in REPORT.md.

## Deviations from Plan

None - plan executed exactly as written. Notes on judgment calls inside the plan's text:

- `summarize_randomization_seeded` accepts an optional `slide_id` row field (not in the plan's row shape) so several slides of one patient are not merged; rows without it behave as the plan describes.
- Two of the five TDD behaviour tests (`test_deletion_count_ceil_min_one_keeps_one_patch` apart from its flip assertions, and `test_deletion_top_drops_more_than_random_on_planted_signal`) pin behaviour the Phase 10 library already had, so they passed at the RED commit; the other three failed as expected (no `flip_top`, no `jaccard_fraction`, no `channel_gate_summary`). This is characterisation of existing behaviour, not a missed RED.
- The count test spies on the private `_score` instead of `_target_prob` because the probe now makes one forward per removal for both quantities; `_target_prob` is kept as a thin wrapper.

**Total deviations:** 0 auto-fixed. **Impact:** none.

## Issues Encountered

- `ruff check` reports I001 (import order) on the pre-existing `test_attention_checks.py` header, before and after this plan; not touched. The new test file is ruff-clean.

## Verification Results

- `src/ai/tests/test_heldout_attention.py` + `test_attention_checks.py`: 24 passed (13 + 11), run after each commit and again at the end.
- `experiments/tests/test_attention_checks_cli.py`: 18 passed, unchanged. The full experiments suite (about 14 min) was not run: only that CLI and its test import the library.
- `src/ai` suite run alone (junit XML): 4598 test cases, 4379 passed, 1 skipped, 218 failed or errored (124 failed + 94 errors, from pytest's totals line, which printed this time). The failing set is exactly the known Phase 11 set: 215 in 15 `test_knowledge_*` files plus 3 in `test_retrieval_linking.py`; causes `No module named 'bs4'`, `'lxml'`, `'pypdf'` (the `[rag-build]` extra). No attention, dual-path or wording test failed.
- Acceptance greps: `def topk_jaccard` 1, `def summarize_randomization_seeded` 1, `flip_top` 7 in `attention_probes.py`, `def channel_gate_summary` 1, `default_rng((seed, int(q)))` 1.
- Held-out test untouched: `data/eval_locks/` still absent; only synthetic tensors in tests.

## Known Stubs

None.

## Threat Flags

None. T-16-04 (no `split`/`label_csv`/`slide_ids` parameter, no lock import) is held by the unchanged guard test; T-16-05 by the per-seed determinism test and the unchanged RNG; T-16-06 by the `(None, reason)` and counted-undefined convention.

## Next Phase Readiness

16-13 (precondition imports `topk_jaccard`) and 16-21 (`--stage attention`) can import `topk_jaccard`, `summarize_randomization_seeded`, `summarize_stability_ci`, `channel_gate_summary`, `summarize_deletion` (flip keys) and the `DeletionRecord` flip fields. Ready for the next Wave 1 plan.

## Self-Check: PASSED

- Files exist: `attention_checks.py`, `attention_probes.py`, `test_heldout_attention.py`, `test_attention_checks.py`.
- Commits `ed067f3`, `979715c`, `b36eadb` present in `git log`; TDD gate: `test(16-04)` (979715c) precedes the GREEN `feat(16-04)` (b36eadb).
- Plan `<verification>` commands green; `data/eval_locks/` absent.
