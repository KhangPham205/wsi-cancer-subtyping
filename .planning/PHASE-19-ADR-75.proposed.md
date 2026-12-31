# Proposed ADR-75 text for review — not accepted

**Status 2026-11-15:** This is a promotion candidate for `docs/DECISIONS.md`, not an ADR entry.
The revised 19-S3 draft still needs Hung's renewed acceptance, TV3's signature, the K-04
cache pin, the training-bag N and the learning-rate selection unit. No labelled P/T/M pilot
or CV is authorised by this proposal.

## ADR-75: Phase 19–20 model-comparison pre-registration (proposed)

**Decision.** Compare the new Phikon-v2 models on the same frozen development folds,
cache version, seed, training-bag policy, class weighting, calibration and pinned Kaggle
T4 image. The reference V4 result stays frozen. New models use the shared ContextMIL
projection and class-specific head, except P1, which is ABMIL on the same Phikon-v2
features. Validation and inference use whole bags. Any training subsample uses one
precommitted `max_instances_train` N and seeded uniform-without-replacement rule across
new variants. Mixer parameters are at most 1.0 M and total parameters at most 1.5 M.
The new-model dropout is 0.25. The optimizer is AdamW with the shared Phase 19 recipe.
The training N is chosen once from 8192, 4096, 2048 in that order using synthetic
worst-case bags and complete train steps on the pinned T4 image; the first N for
which every new model avoids OOM and leaves at least 2 GiB free at peak reserved
CUDA memory is pinned before a labelled pilot. If none passes, training stops.
The only tuning grid is learning rate {1e-4, 5e-4}, with **one shared rate** chosen
on the five P1-cls repeat-0 folds by mean validation AUC and the lower-rate tie
rule for an absolute gap at most 0.005. This may under-tune P1 versus V4 and
is disclosed. CV uses the Phase 7/9 early-stopping rule;
refit uses the protocol-v3 lower median best epoch.

**Variants.** P1 is Phikon-v2 ABMIL and P1-cls is ContextMIL with the identity mixer.
T1 uses TransMIL with true-grid PPEG; T1-orig uses the paper's square-grid/CLS version
and has approximate heatmaps. M1 uses bidirectional, Hilbert-ordered Mamba without
positional encoding. P2 (UNI, if access is granted), T1-orig and M1-uni/M1-pe ablations
are supplementary only.

**Confirmatory family.** The four paired 5×3 CV comparisons are P1 versus V4,
T1 versus P1-cls, M1 versus P1-cls, and T1 versus M1. Use the Nadeau–Bengio
corrected repeated-CV test and corrected 95 % CI. Apply Holm to the four p-values
at alpha 0.05. A positive superiority claim requires both Holm-adjusted p < 0.05
and the corrected 95 % CI of the paired difference wholly above zero. Undefined
statistics are not wins. The supplementary variants are descriptive and outside the
Holm family. P1 versus V4 carries the Phikon-v2/TCGA unlabelled-pretraining caveat.

**Candidate rule.** A mixer can displace P1-cls only under the win rule above. If
T1 and M1 both win, choose higher mean CV AUC; if the difference is below 0.005,
choose the one with lower measured full-bag inference seconds/slide on the same T4
image. If neither mixer wins, choose P1 only when it wins over V4 by the same rule;
otherwise keep V4. A corrected CI containing zero is reported as “no detectable
difference at this sample size”, with negative results included.

**Held-out access.** A second access opens only if the candidate rule selects a
non-V4 model **and** the team decides to deploy it. TV2 then uses a reasoned
`--new-test-access` to evaluate only that candidate and V4 in one access. Those
estimates are descriptive and the access counter reads 2. Otherwise the new model
card says “not evaluated” for held-out performance.

**Promotion conditions.** Verify every listed file in K-04's `k04_manifest.json` and
fill the exact Kaggle dataset version plus the SHA-256 of that manifest's bytes, the common
training N, the learning-rate pilot selection unit, the Phase 19 recipe/protocol hash
and the split-binding/equivalence proof in the final signed record. Both people must
approve the revised 19-S3 text; commit ADR-75 to `phase19-shared` and merge to `dev`
before any labelled pilot or CV of P1/P1-cls/P2/T1/M1 or their ablations. The
existing Phase 7/9 protocol and V4 checkpoint remain unchanged.
