# 19-S3 review packet for Hung and TV3 — 2026-11-15

**Status:** Technical review prepared; no renewed Hung acceptance, TV3 signature, K-04 cache
hash, labelled pilot, or ADR-75 promotion is recorded here. The source of the proposed rules
is `PHASE-19-S3-PRE-REG.draft.md`; this packet is a review aid, not a second protocol.

## Decisions ready to confirm together

| Topic | Proposed fixed rule | Source |
|---|---|---|
| Variants | P1 (Phikon-v2 ABMIL), P1-cls (`context_mil` + `identity`), T1 (real-grid TransMIL), M1 (two-way Mamba); P2/UNI, T1-orig and M ablations are supplementary | 19-S3 R2 |
| Four primary comparisons | P1–V4, T1–P1-cls, M1–P1-cls, T1–M1 on paired frozen CV units; Holm adjusts the four p-values | 19-S3 R3, ADR-42 |
| Win and candidate | Positive paired difference, Holm-adjusted p < 0.05 and corrected 95 % CI wholly above zero. If both mixers win, choose the higher mean CV AUC; a gap < 0.005 chooses lower full-bag inference seconds/slide. Otherwise P1 needs the same win rule over V4 or V4 stays | 19-S3 R4; `wsi_ai.evaluation.wording` |
| Held-out access 2 | Only after the rule selects a non-V4 candidate **and** the team decides to deploy it; TV2 opens one reasoned access to candidate and V4 only, descriptive results | 19-S3 R7 |

These rules follow the working plan's defaults. Hung's original 2026-11-12 approval is preserved
in the draft. The revised wording needs his renewed answer and TV3's own signature/date.

## Facts verified in this checkout

- `experiments/configs/phase19_dev_pins.yaml` still records the private
  `wsi-feat-phikon2-dev` hash as null and `pending_19_05`. K-04 extraction/verification
  results are not present here. Never invent a cache sha.
- `FeatureBagDataset` uses a uniform sample without replacement, seeded by unit seed,
  epoch and bag index, and applies the same kept indices to embeddings and coordinates.
  Validation and inference do not use this training subsample.
- Phase 7's `train_paper_defaults.yaml` has dropout 0.35 and `max_instances_train: 8192`.
  `ContextMILConfig` defaults to 0.25; the Phase 19 plan fixes 0.25 for the new variants.
- Real `run_cv.py` checks all model config keys against the selected defaults file and binds
  the existing frozen split to the protocol sha that created it. A Phase 19 defaults file
  alone therefore cannot make P1 and `context_mil` real preflight pass on the old split.
  The Phase 7 protocol and recipe must stay intact.
- `wsi_ai.evaluation.wording` already requires both Holm-adjusted p below alpha and a
  corrected CI on the claimed side of zero. Holm adjusts p-values, not that CI.

## Decisions and handoffs still open

1. **Hung:** provide the final private K-04 dataset version, full sha256 and `--verify-only`
   N/N evidence. TV3 verifies access to the same cache before a labelled pilot.
   **Proposed pin:** verify each file against K-04's `k04_manifest.json`, then record the
   exact Kaggle dataset version and SHA-256 of that manifest's bytes as the cache-set
   identity. Name this algorithm explicitly in `phase19_dev_pins.yaml` and every run
   manifest; do not treat a bare Kaggle slug as a stable version.
2. **Hung + TV3:** pre-register a resource-only N selection rule: test 8192, then
   4096, then 2048 on the same pinned T4 image with synthetic worst-case bags and
   full forward/backward/optimizer steps for P1, P1-cls, T1 and M1. Choose the first
   N for which every model has no OOM and peak reserved CUDA memory leaves at least
   2 GiB free; if none passes, stop and revise the architecture before labelled
   training. This ladder is a **proposal**, not a measured result. Record the final
   N and memory evidence before the first labelled pilot. Freeze the existing
   seeded uniform-without-replacement sampler for every new model. Independently
   prove full-bag validation/inference on the largest dev bag; training subsampling
   cannot excuse a truncated inference result.
3. **Hung + TV3:** recommended LR policy is **one shared rate** for P1, P1-cls,
   T1 and M1, chosen from {1e-4, 5e-4} by the five repeat-0 folds of P1-cls
   using mean validation ROC-AUC; if the absolute gap is at most 0.005, choose
   1e-4. The existing `select_learning_rate` uses an inclusive boundary, while
   the plan/draft prose had said `< 0.005`; this proposal resolves that edge case.
   This follows Phase 9's shared-rate pattern and keeps the mixer comparison's
   optimizer setting identical. It can under-tune P1 versus V4, so record that
   limitation. This is a proposed protocol choice requiring both people's approval
   **before** the labelled P1-cls pilot.
4. **TV3 + code reviewer:** prepare a Phase 19 training recipe/protocol with dropout
   0.25 and architecture-specific model keys; prove P1 and P1-cls `--preflight` pass
   without changing Phase 7/9 outcomes. Preserve the frozen split's membership through
   an explicit, tested protocol-binding/equivalence path. The existing V0/V4 protocol
   remains frozen.
5. **Hung + TV3:** pin the same T4 image and full-bag seconds/slide measurement method
   for the R4 tie-breaker before comparing results.
6. **TV3:** verify that the handed-off Phase 9 V4 per-fold outputs align with the same
   patient/site fold membership and repeat/fold keys used by the new-model comparison;
   keep the split-equivalence evidence with the comparison manifest.
7. **Both humans:** explicitly approve the revised 19-S3 draft and sign it with dates.
   Only then promote its rules to ADR-75, run docs checks, commit on `phase19-shared`
   and merge into `dev` before any labelled P/T/M pilot or CV.

The K-05 synthetic resume rehearsal and resource-only probes may proceed independently;
none supplies a model-performance number for this decision.
