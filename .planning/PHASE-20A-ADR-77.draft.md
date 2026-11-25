# ADR-77 draft: TransMIL mixers in the shared ContextMIL pipeline

**Status:** Proposed for Phase 20C integration. ADR-76 is still a Phase 19 draft; this text must not be inserted into `docs/DECISIONS.md` until ADR-76 is accepted and recorded, because ADR numbering is contiguous. Hung and TV3 should review the integrated code and final T1-orig evidence before acceptance.

## Context

ADR-74 fixes the shared `context_mil` projection, class-specific attention head, coordinate and checkpoint 1.2 contracts. ADR-75 registers T1 (real-grid TransMIL) as primary and T1-orig (square-grid TransMIL) as supplementary. The mixer alone should supply contextual token representations without changing the shared head or feature-cache semantics.

## Proposed decision

1. T1 uses `transmil`, hidden dimension 256, two Nyström attention blocks with 8 heads and 256 landmarks, and depthwise 7/5/3 PPEG between them. Patches are ordered by their validated real grid cells and restored to input order after mixing. PPEG places tokens in their actual cells, zeroes empty cells and evaluates bounded 128-cell tiles with a 3-cell halo. The mixer requires `[N,2]` integer grid coordinates and returns `[N,256]` token vectors to the common head.
2. T1-orig uses `transmil_orig` as a descriptive adaptation: input-order square grid with repeated-token padding, a learned CLS token, the same two Nyström blocks and depthwise 7/5/3 PPEG. The CLS representation is added to patch outputs so that the common ContextMIL head can still consume `[N,256]`. Its output is input-order sensitive and does not use real slide geometry. Because CLS influences the bag logit, its patch map is approximate; the checkpoint must record `supports_exact_contribution=False` and `permutation_invariant=False`.
3. Both variants use the signed 19-S3 binding, the Phikon-v2 cache, the same 15 development folds and shared learning rate `1e-4`. T1-orig remains outside the four primary Holm comparisons. An older T1 CV run at model-selected `5e-4` is a descriptive protocol deviation and is not substituted for the signed run.
4. The final 20C implementation must keep `transmil_orig` in the mixer registry and checkpoint validation when 20A and 20B branches are reconciled. Held-out access is a separate guarded decision and is not part of this ADR.

## Evidence and limitations

- The shared T1 contract, synthetic training path and full-model T4 resource probe passed; details are in `20A-TRANS-RUN.md`.
- Signed T1 CV completed all 15 development folds: mean ROC-AUC 0.8421, corrected repeated-CV 95% CI [0.7571, 0.9272], held-out access 0. These are model-selection estimates, not proof of superiority over ABMIL or MambaMIL. The exact run hashes are in `20A-HANDOFF.md`.
- The T1-orig synthetic Kaggle contract passed. Its two-fold resource probe completed on Tesla T4×2 with a maximum peak reserved of 5472 MiB and 10.34–10.67 s/epoch; this is a hardware feasibility result only. Signed T1-orig CV completed 15/15 development folds with mean ROC-AUC 0.8208 and corrected repeated-CV 95% CI [0.7423, 0.8994], held-out access 0. It is supplementary and descriptive; no paired inference against T1 is claimed.
- Neither attention output should be called tumour localisation. T1-orig's map must be labelled approximate in every downstream result and UI.

## Consequences

The shared ContextMIL training and evaluation path can compare T1 with P1-cls and M1 under the signed pins. The separate T1-orig row tests the effect of ignoring real slide geometry, with weaker attribution semantics. Final cross-model statistics, candidate selection and report wording belong to 20C after M1's signed run is available.
