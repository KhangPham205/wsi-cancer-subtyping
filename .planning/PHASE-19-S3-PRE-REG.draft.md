# 19-S3 — Pre-registration draft: fairness rules, variants, comparisons, selection, held-out (Hung drafts, both sign)

> **Status:** HungPham-VNU accepted the 2026-11-15 revision on 2026-11-20; TV3's
> approval is still pending. Do not promote this draft to ADR-75 yet.
> This draft records the plan `.planning/PHASES-19-20-PLAN.vi.md` §5 fairness rules, the §0 defaults, the
> variant list, the 4 primary comparisons, the candidate-selection rule and the §8 held-out condition, so
> that the remaining signatures and run bindings can be reviewed before merge. When both sign the final text,
> the rules below become
> ADR-75 (19-S3, extended with the Phase 20 result in 20C-04); the number 75 is reserved — see the reservation
> note in `docs/DECISIONS.md` and `ADR_OWNERS` in `src/backend/tests/test_docs_consistency.py`.
> **Not covered here:** the 19-S2b contract-suite specifics (TV3) and the P1/P1-cls runs themselves
> (TV3: 19-S2b, 19-05). This draft constrains those runs; it does not execute them.
>
> **How to sign:** read R1–R7, the variant list, the comparisons, the selection rule, the held-out
> condition and the unresolved run bindings below, then fill the revised-approval table at the end. Edit this file through a PR into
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
| Data | Same dataset version `wsi-feat-phikon2-dev` (full sha256 pinned after K-04 verification), same frozen `cv_split_v1.json` fold membership, same seed, same class weighting, same calibration |
| Environment | Same pinned Kaggle image, same GPU type (T4). Run manifest records `commit_sha`, image, `gpu_name` |
| Bag | Validation and inference use the full bag. If training must subsample for memory, every new model uses the same policy and the same `max_instances_train` N; choose N from resource-only measurements before the first labelled pilot, never from AUC |
| Parameters | Mixer ≤ 1.0 M, total ≤ 1.5 M; report the actual counts |
| Architecture | Fixed before the runs, no tuning (see 20A-01, 20B-02); dropout 0.25 in each new model's committed config, including P1 |
| Tuning | Tune only the learning rate over {1e-4, 5e-4}, pilot on repeat 0; if the absolute gap is ≤ 0.005 AUC, take the lower lr (the inclusive Phase 7 `select_learning_rate` rule) |
| Training | Shared AdamW optimizer and training recipe, with architecture-specific model keys explicitly pinned; CV uses early stopping as in Phases 7/9; refit uses E = lower median best-epoch (protocol v3, ADR-38) |

The shared training recipe in `experiments/configs/train_phase19_defaults.yaml` keeps Phase 7's seed 1337, 100-epoch ceiling, AdamW with
weight decay 5e-4, inverse-frequency class weighting, one bag per optimizer step, validation-loss
selection, five-epoch early-stopping patience and reduce-on-plateau scheduler; it changes model
dropout to 0.25. The measured resource rule below selects `max_instances_train: 8192` for all new models.
The existing `experiments/configs/train_paper_defaults.yaml` and V0 config carry dropout 0.35; they
remain Phase 7/9 records and are **not** the new-model recipe. `ABMILConfig` and `ContextMILConfig`
both default to 0.25, but P1 and every mixer config must set 0.25 explicitly. The new recipe
and its sha-bound protocol must be
committed before a labelled pilot. The protocol fixes the learning-rate grid and selection rule before the P1-cls pilot; the selected numeric rate is written into the immutable run binding after that predeclared pilot and before the remaining CV units. The P1-cls repeat-0 pilot is authorized by the committed protocol, and its labels are used only for this predeclared rate choice. The current real-cohort `run_cv.py` pre-registration guard compares
every model key to its defaults file and binds the frozen split to the protocol that created it; it does
not yet accept a Phase 19 recipe with architecture-specific mixer keys on the old split. Resolve this
with a documented, tested Phase 19 protocol/split-equivalence path before claiming a real preflight pass.

**Operational bindings for TV3 review (the resource facts are measured; the signed protocol is still pending):**

1. K-04 passed `--verify-only` 120/120. The cache-set pin is Kaggle dataset
   `honolulu0630/wsi-feat-phikon2-dev` version 1 plus SHA-256
   `0e1c4fe141fab3ab26b1d894206cef70a06cc7faef1fbb28a02d4fe1878f5920`
   of the exact `k04/k04_manifest.json` bytes. The run verifies this pair and every listed cache file.
2. The fixed N ladder is 8192, 4096, 2048. Hung's synthetic K-20B probe v3 passed
   P1, P1-cls and M1 at N=8192; TV3's synthetic T1 full-model probe v1 passed
   forward/backward/AdamW at N=8192, with 1066 MiB peak reserved on T4 and
   13,846 MiB remaining. T1 full-bag inference at 28,345 patches also passed.
   By the predeclared first-passing-N rule, bind `max_instances_train: 8192` for
   every new model. Validation/inference use full bags; final labelled runs
   must use the same pinned Kaggle image and GPU type.
3. Use **one learning rate for all new models**, selected only by P1-cls on the five
   repeat-0 folds from {1e-4, 5e-4}; if the absolute mean-AUC gap is ≤ 0.005, take
   1e-4. This follows the shared-rate Phase 9 comparison pattern. Report that it may
   under-tune P1 in the encoder comparison against V4. The P1-cls pilot itself is a
   labelled pilot and may begin only after the signed ADR-75 is committed on `dev`.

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

Corrected repeated-CV paired test (Nadeau–Bengio, as in ADR-42) with **Holm adjustment of the four
primary p-values** at alpha 0.05. Report the corrected 95 % CI of each paired difference separately.
A confirmatory win requires both Holm-adjusted `p < 0.05` and a corrected 95 % CI wholly on the
winning side of zero, as `wsi_ai.evaluation.wording.comparison_wording` already requires. An undefined
test/CI is not a win. Supplementary cells (P2, T1-orig, M ablations, cross-encoder "phụ" cells in
plan §1) are descriptive only and never enter the Holm family.

The K-20B M1 CV run recorded on 2026-11-20 happened before TV3 signed this
pre-registration and selected its learning rate from M1 rather than P1-cls.
It remains a descriptive protocol-deviation result. For the four confirmatory
comparisons above, M1 must be rerun after this protocol is committed, using
the same P1-cls-selected learning rate and run bindings as T1 and P1-cls.

### R4 Candidate-selection rule

The deployment candidate is chosen by this rule, never by looking at more numbers:

- A mixer (T1 or M1) wins against P1-cls only if its paired difference is positive, its
  Holm-adjusted `p < 0.05`, and its corrected 95 % CI is wholly above zero.
- If both T1 and M1 win: the higher AUC is the candidate; on a gap < 0.005 AUC the cheaper model wins
  (seconds/slide at inference).
- If neither wins: the candidate is P1 only if P1 beats V4 by the same positive-difference,
  Holm-adjusted-p and corrected-CI rule; otherwise the deployed model stays V4.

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

### Run bindings required before any confirmatory pilot/CV

These are input and implementation gates, not results to choose from. A signed ADR-75 must name the
rule for resolving each gate. The required code, cache, split proof, image and recipe are now bound
below for review. The two existing T1/M1 labelled pilot/CV runs predate the final signature and remain
explicit protocol deviations; they do not satisfy confirmatory work. Do not use a partial synthetic
K-05 run as evidence for a real run.

| Gate | Current evidence | Required record before labelled pilot |
|---|---|---|
| Feature cache | K-04 `--verify-only` passed 120/120; private `honolulu0630/wsi-feat-phikon2-dev` version 1 and exact-byte `k04/k04_manifest.json` SHA-256 `0e1c4fe141fab3ab26b1d894206cef70a06cc7faef1fbb28a02d4fe1878f5920` are pinned in `experiments/configs/phase19_dev_pins.yaml` | Every confirmatory run checks this version and manifest digest before reading features; keep the accepted slide-110 grid deviation visible |
| Training bag | The fixed synthetic T4 ladder passed at N=8192 for P1, P1-cls and M1 (Hung's K-20B probe v3); TV3's T1 full-model probe v1 passed one forward/backward/AdamW step at N=8192; two real dev folds peaked at 5,392 MiB reserved. `FeatureBagDataset` samples the same seeded indices for embeddings and coordinates | Bind `max_instances_train: 8192` for all new models; validation/inference remain full-bag. The probes measure resources, not accuracy |
| New-model recipe | `experiments/configs/train_phase19_defaults.yaml` states the Phase 19/20 shared recipe with dropout 0.25 and N=8192; Phase 7/9 defaults remain unchanged | Commit the new recipe and its SHA-bound run protocol/config for P1 and `context_mil`; prove the real-data preflight accepts both without weakening V0/V4 checks |
| Frozen split | The TV2 dev-only handoff excludes all 30 held-out rows. `wsi_ai.datasets.dev_subset` proves its 120 rows and all 15 fold units plus refit match the frozen split (P1-P4); exact split SHA is recorded in the protocol draft. Hung used this path for M1 and TV3 for T1 as recorded deviations | The signed Phase 19 protocol binds this proof and unchanged fold membership; never regenerate folds silently or spend the held-out lock |
| Learning rate | Grid `{1e-4, 5e-4}` and lower-rate tie rule at absolute mean-AUC gap `<=0.005` are fixed here | Both people approve this selection procedure before the P1-cls repeat-0 pilot; record the resulting shared numeric rate in a new immutable run binding before the remaining CV units. Use that rate for P1, P1-cls, T1 and M1 |
| Inference cost | R4 uses seconds/slide as its tie-breaker | Both approve the same T4 image, full-bag input and timing method for T1/M1 before confirmatory CV |

`experiments/configs/phase19_context_protocol.draft.yaml` binds the measured
cache version, recipe SHA, N=8192, dev-only split SHA and common Kaggle image,
with `status: proposed`. The shared numeric learning rate remains null until
the predeclared P1-cls pilot is run after ADR-75 is committed. The normal signed-protocol path refuses this draft and any
missing pin. TV3 explicitly authorized a dev-only T1 run on 2026-11-20 with
the instruction "Chạy ngay, ghi sai lệch như M1". That authorization is not
a signature on R1–R7: the T1 runner's explicit deviation path records the
unsigned draft, T1-specific learning-rate pilot and dev-only split re-pin.
Its CV outputs are descriptive and cannot enter the four confirmatory
comparisons without a later signed-protocol rerun.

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

Hung's 2026-11-12 entry below applies to the original draft. Because this revision clarifies R1, R3,
R4 and the run bindings, obtain his explicit renewed acceptance and TV3's own signature/date before
promoting ADR-75. An agent must not fill either person's new approval.

| Historical original-draft approval | Scope | Date |
|---|---|---|
| HungPham-VNU | Đồng ý R1–R7 theo mặc định của plan (§0, §5, §8) ("Continue the work, accept approval with "HungPham-VNU"", auto-approved per the 2026-10-22 standing instruction) | 2026-11-12 |

| Revised-draft approver | Acceptance of R1–R7 and the run-binding resolution | Date |
|---|---|---|
| HungPham-VNU | Đồng ý R1–R7 và cách giải các run binding của bản sửa 2026-11-15 (TV3, commit `674a932`); recorded at the user's explicit request in chat ("Sign that for me") | 2026-11-20 |
| thành viên 3 | | |
