# 19-S3 — Pre-registration draft: fairness rules, variants, comparisons, selection, held-out (Hung drafts, both sign)

> **Status:** Hung drafted 2026-11-12; **awaiting both signatures** (HungPham-VNU and thành viên 3).
> This draft records the plan `.planning/PHASES-19-20-PLAN.vi.md` §5 fairness rules, the §0 defaults, the
> variant list, the 4 primary comparisons, the candidate-selection rule and the §8 held-out condition, so
> that only signatures and Phase 19 numbers are missing at merge time. When both sign, the rules below become
> ADR-75 (19-S3, extended with the Phase 20 result in 20C-04); the number 75 is reserved — see the reservation
> note in `docs/DECISIONS.md` and `ADR_OWNERS` in `src/backend/tests/test_docs_consistency.py`.
> **Not covered here:** the 19-S2b contract-suite specifics (TV3) and the P1/P1-cls runs themselves
> (TV3: 19-S2b, 19-05). This draft constrains those runs; it does not execute them.
>
> **How to sign:** read R1–R7, the variant list, the comparisons, the selection rule and the held-out
> condition below, then fill the signature table at the end. Edit this file directly through a PR into
> `phase19-shared`. thành viên 3's line is left empty and is never filled by an agent.
>
> **Commit-before-pilot rule (plan §4.3 19-S3, amended 2026-11-04):** this pre-registration must be committed
> (both signatures) **before the first labelled pilot or CV of every new variant (P, T, M)**. Before 19-S3 is
> signed, nobody runs a labelled pilot/CV of any new variant — only synthetic fixtures and 1–2 fold
> VRAM/time probes, whose results never enter the comparison table.

---

## 19-S3 pre-registration (draft for ADR-75): Phase 19–20 fairness rules

**Scope.** Research questions (plan §1, all answered by CV 5×3 on the frozen `cv_split_v1.json` folds):
(1) does the pathology encoder beat the ImageNet V4 (CV ROC-AUC 0.824)? (2) with the pathology encoder, does
TransMIL or MambaMIL context mixing beat patch-independent ABMIL? (3) TransMIL vs MambaMIL — which wins, or,
on a tie, which is cheaper and easier to explain?

### R1 Fairness rules (plan §5, verbatim in intent)

| Category | Rule |
|---|---|
| Data | Same dataset version `wsi-feat-phikon2-dev` (sha256), same `cv_split_v1.json`, same seed, same class weighting, same calibration |
| Environment | Same pinned Kaggle image, same GPU type (T4). Run manifest records `commit_sha`, image, `gpu_name` |
| Bag | Inference uses the full bag. If training must subsample for memory, every model uses the same policy and the same N |
| Parameters | Mixer ≤ 1.0 M, total ≤ 1.5 M; report the actual counts |
| Architecture | Fixed before the runs, no tuning (see 20A-01, 20B-02); dropout 0.25 |
| Tuning | Tune only the learning rate over {1e-4, 5e-4}, pilot on repeat 0; if the gap is < 0.005 AUC, take the lower lr (Phase 7 amendment v2) |
| Training | Shared optimizer; CV uses early stopping as in Phases 7/9; refit uses E = lower median best-epoch (protocol v3, ADR-38) |

### R2 Variants under comparison

- **P1** = ABMIL on Phikon-v2 features (TV3, 19-05).
- **P1-cls** = `context_mil` + `identity` mixer (TV3, 19-05). The shared-architecture control every context
  mixer is compared against.
- **P2** = ABMIL on UNI features — only if UNI access is granted (optional E2 cell, plan §1).
- **T1** = TransMIL with real-grid placement (TV3, 20A-01): tokens placed on the true grid cells, empty
  cells = 0, depthwise conv 7/5/3 (PPEG), tokens read back. The primary TransMIL variant (§0 default).
- **T1-orig** = square √N grid in input order + CLS token, as in the original TransMIL paper; heatmaps
  labelled approximate; `supports_exact_contribution=False`, exempt from the permutation and exactness
  contract tests (19-S1 Q4 default).
- **M1** = MambaMIL two-way, no positional encoding (Hung, 20B-02): Hilbert order → bidirectional Mamba
  (d = 256, d_state 16, d_conv 4, expand 2, forward + reversed sweep, residual + LN) → back to input order.
- **M ablations** (20B-03, pre-registered here): M1-uni (one-way), M1-pe (+ 2D grid positional encoding,
  small band count). All pass the shared contract suite.
- **Reference:** V4 (deployed, Phase 9/16) — compared against P1 only (comparison 1); V4 itself is frozen.

### R3 Primary comparisons (4, Holm-adjusted)

1. P1 vs V4 (does the pathology encoder beat the ImageNet baseline? — with the D6 caveat of ADR-76:
   Phikon-v2 likely saw TCGA morphology in pre-training, unlabelled).
2. T1 vs P1-cls (does TransMIL context beat patch-independent ABMIL on the same encoder?).
3. M1 vs P1-cls (does MambaMIL context beat patch-independent ABMIL on the same encoder?).
4. T1 vs M1 (which mixer wins?).

Corrected repeated-CV paired test (Nadeau–Bengio, as in ADR-42) with **Holm correction over the 4
comparisons**. Supplementary cells (P2, T1-orig, M ablations, cross-encoder "phụ" cells in plan §1) are
descriptive only and never enter the Holm family.

### R4 Candidate-selection rule

The deployment candidate is chosen by this rule, never by looking at more numbers:

- A mixer (T1 or M1) wins only if its difference CI against P1-cls **excludes 0 after Holm**.
- If both T1 and M1 win: the higher AUC is the candidate; on a gap < 0.005 AUC the cheaper model wins
  (seconds/slide at inference).
- If neither wins: the candidate is P1 if P1 beats V4, otherwise the deployed model stays V4.

### R5 Wording rule

No "expected" numbers. A CI containing 0 is reported as **"no detectable difference at this sample size"**
(standard wording from `wsi_ai.evaluation.wording`, as in ADR-42). Negative results are reported honestly.

### R6 Defaults awaiting both signatures (plan §0)

- TransMIL with real-grid placement is the primary variant T1; the original square grid is `T1-orig`.
- Mixer ≤ 1.0 M parameters, total ≤ 1.5 M.
- Tune only the lr over {1e-4, 5e-4} under the 0.005 tie rule; refit under protocol v3.
- Held-out access 2 opens only under the §8 condition below.

### R7 Held-out condition (plan §8, for 20C-05)

A second held-out access opens **only if both** hold:

1. The R4 selection rule yields a candidate **other than V4**.
2. The team decides to deploy that candidate instead of V4.

If opened: TV2 runs on their machine with `--new-test-access --reason "<reason>"`, evaluating **only the
candidate plus V4 as the reference in a single access**; results are descriptive only (ADR-58) and labelled
"test accessed 2 time(s)". If not opened, the model card records held-out as "not evaluated".

---

## What this draft does NOT cover

- The 19-S2b shared contract-suite specifics (`models/context_mil.py`, head, mixer registry, checkpoint
  1.2, `tests/test_context_mil_contract.py`) — TV3's 19-S2b.
- The P1 / P1-cls baseline runs (pilot lr → CV 5×3 → analyze → refit → calibration) — TV3's 19-05, after
  the 19-04 K-04 extraction, 19-S2b and this signed pre-registration.
- The 19-S1 contract decisions D1–D12 — accepted as ADR-74 in
  `docs/DECISIONS.md`; signed by Hung 2026-11-12 and thành viên 3 2026-11-15.

---

## Ký / Signatures

| Người | Đồng ý với R1–R7, danh sách biến thể, 4 so sánh, luật chọn và điều kiện held-out ở trên | Ngày |
|---|---|---|
| HungPham-VNU | Đồng ý R1–R7 theo mặc định của plan (§0, §5, §8) ("Continue the work, accept approval with "HungPham-VNU"", auto-approved per the 2026-10-22 standing instruction) | 2026-11-12 |
| thành viên 3 | | |
