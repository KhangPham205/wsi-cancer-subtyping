# Domain-invariance, causal & architectural approaches for MIL generalisation + model selection without target data

Researcher notes (live-verified 2026-11-26 via publisher/arXiv/OpenAlex fetches unless flagged "canonical-ID, not live-fetched").
Notation: ✅ verified live; ⚠️ canonical identifier from prior knowledge, HTTP not re-checked in this session; ❌ could not verify as cited.

## 1. Verification of the seven cited works (Hashimoto, Zhang, StructMIL, CATE, FLEX, IBMIL, CaMIL)

### Takeaway
Five of seven verify cleanly (Hashimoto, Zhang, StructMIL incl. all quoted numbers, IBMIL, CaMIL); CATE (NeurIPS 2024) and FLEX (Nat Commun 16:11485, 2025) do **not** verify as cited — no matching record found; closest neighbours are reported instead.

### Cited Findings
- ✅ Hashimoto et al., "Multi-scale Domain-adversarial Multiple-instance CNN for Cancer Subtype Classification with Unannotated Histopathological Images", **CVPR 2020** — DOI [10.1109/CVPR42600.2020.00391](https://doi.org/10.1109/CVPR42600.2020.00391), arXiv copy at [arXiv:2001.01599](https://arxiv.org/abs/2001.01599). Method: DANN-style domain-adversarial branch on multi-scale MIL for subtype classification. (Bibliographic record live-verified via OpenAlex; CVF open-access slug pattern differs from the guessed URL, so use the DOI/arXiv links.)
- ✅ Zhang (Mengliang Zhang, UT Arlington), "Quantifying and Mitigating Hospital Domain Bias in Pathology Foundation Models using Adversarial Feature Disentanglement", **MIDL 2026 (9th MIDL), PMLR v315, paper zhang26d** — landing page [proceedings.mlr.press/v315/zhang26d.html](https://proceedings.mlr.press/v315/zhang26d.html), PDF at [raw.githubusercontent.com/mlresearch/v315/.../zhang26d.pdf](https://raw.githubusercontent.com/mlresearch/v315/main/assets/zhang26d/zhang26d.pdf). Adapter + gradient-reversal (GRL) disentanglement of hospital bias in FM features. (Venue, PMLR volume, author all live-verified.)
- ✅ Yu et al. (Zhenjun Yu et al.), "Structure-aware generalization for heterogeneous histopathology via prototype-based multiple instance learning" (StructMIL), **npj Digital Medicine, vol. 9, Article 114, published 15 Jan 2026** — [nature.com/articles/s41746-025-02289-4](https://www.nature.com/articles/s41746-025-02289-4) (DOI 10.1038/s41746-025-02289-4). All quoted numbers check out against the article text:
  - Camelyon16 cross-centre (train Radboud → test Utrecht): **AUC 0.967**, +3.2% over MIL baselines, drop only Δ=0.032 vs ABMIL Δ=0.14 and CHIEF Δ=0.060; official test AUC 0.967 vs CHIEF 0.946, CLAM 0.885 — [Source](https://www.nature.com/articles/s41746-025-02289-4)
  - PANDA cross-scanner (train Karolinska → test Radboud): in-domain Kappa 0.932 → OOD Kappa **0.886** (Δ=0.046); ablations on OOD Radboud: ABMIL 0.658 → +GNN 0.785 → +prototype-pooling **0.832** → +DG module **0.886**; abstract states the **+7.4% Kappa gain** vs prior MIL — [Source](https://www.nature.com/articles/s41746-025-02289-4)
  - DG module = contrastive alignment + adversarial confusion + consistency regularisation; backbone ResNet in ablations; compares against ABMIL/CLAM-SB/TransMIL/HIPT/CHIEF — [Source](https://www.nature.com/articles/s41746-025-02289-4)
- ❌ "CATE, NeurIPS 2024": **not found**. No 2024 title containing CATE matches a pathology/MIL paper (OpenAlex title+full-text searches return only treatment-effect/CaTe unrelated works). Do not cite as "CATE, NeurIPS 2024" without a corrected reference. Nearest verified MIL neighbours: "Dynamic Policy-Driven Adaptive Multi-Instance Learning for Whole Slide Image Classification", **CVPR 2024** ([10.1109/CVPR52733.2024.00767](https://doi.org/10.1109/CVPR52733.2024.00767), [arXiv:2403.07939](https://arxiv.org/abs/2403.07939)) and "CGRL: Concept-Guided Pruning and Representation Learning for WSI Classification" (2026, [arXiv:2607.12556](https://arxiv.org/abs/2607.12556)).
- ❌ "FLEX, Huang et al., Nature Communications 16:11485 (2025)": **not found as cited**. No 2025 FLEX-titled pathology/OOD paper in OpenAlex. Possibly confused with the verified Huang-coauthored paper "Knowledge-guided adaptation of pathology foundation models effectively improves cross-domain generalization and demographic fairness", **Nature Communications 2025** ([10.1038/s41467-025-66300-y](https://doi.org/10.1038/s41467-025-66300-y)) — candidate, but its connection to the "FLEX" name is unconfirmed; treat as a lead, not a citation.
- ✅ IBMIL (Lin et al.), "Interventional Bag Multi-Instance Learning on Whole-Slide Pathological Images", **CVPR 2023**, pp. 19830–19839 — CVF open access page [cvpr2023/thecvf.com page](https://openaccess.thecvf.com/content/CVPR2023/html/Lin_Interventional_Bag_Multi-Instance_Learning_on_Whole-Slide_Pathological_Images_CVPR_2023_paper.html), [arXiv:2303.06873](https://arxiv.org/abs/2303.06873). Core: bag contextual prior is a confounder; backdoor adjustment over confounder strata (K-means bag prototypes), orthogonal plug-in to any MIL aggregator. (Abstract + bib live-verified.)
- ✅ CaMIL (Chen et al.), "CaMIL: Causal Multiple Instance Learning for Whole Slide Image Classification", **AAAI 2024**, vol. 38(2) — [10.1609/aaai.v38i2.27873](https://doi.org/10.1609/aaai.v38i2.27873). Causal MIL with causal-intervention on instances. (Bibliographic record live-verified.)

### Inferences
- StructMIL is the strongest directly-usable precedent for the proposal: same task family, cross-centre/scanner protocol, combined contrastive+adversarial+consistency objective, and interpretable prototype pooling — citable as the "unified DG inside MIL" baseline.
- IBMIL/CaMIL give the causal framing (G4) but neither treats *site/scanner* as the confounder — that specific gap (site backdoor, extension D3) looks genuinely open.
- CATE/FLEX entries in the proposal reference list should be corrected or dropped before the December presentation.

### Gaps
- The exact identity of "CATE (NeurIPS 2024)" and "FLEX (Nat Commun 16:11485, 2025)" could not be established; the Nat Commun article-number 11485 was not confirmed to exist.
- Hashimoto's official CVF URL slug was not recovered (404 on guessed pattern); use DOI/arXiv links.

## 2. Conditional vs marginal invariance (G3: Z ⊥ d | y, not Z ⊥ d)

### Takeaway
Theory and the pathology literature both favour *class-conditional* (or label-aware) alignment over marginal alignment: marginal invariance provably hurts under label shift, and site–label correlation is documented in histology.

### Cited Findings
- ⚠️ Li et al., "Deep Domain Generalization via Conditional Invariant Adversarial Networks" (CDANN), **ECCV 2018** — class-conditional DANN (one discriminator per class): [arXiv:1807.02644](https://arxiv.org/abs/1807.02644). The canonical precedent for Z ⊥ d | y adversarial alignment.
- ⚠️ Zhao et al., "On Learning Invariant Representations for Domain Adaptation", **ICML 2019** (PMLR 97) — proves marginal invariance + label shift ⇒ joint-error lower bound grows; invariant reps must condition on y: [arXiv:1901.09453](https://arxiv.org/abs/1901.09453).
- ⚠️ Howard et al., "The impact of site-specific digital histology signatures on deep learning model accuracy and bias", **Nature Communications 12:4423 (2021)** — site predictable from slides; site–label correlation degrades/biases models: [10.1038/s41467-021-24698-1](https://doi.org/10.1038/s41467-021-24698-1). (Corroborated: cited as ref. 10 in the live-verified StructMIL article.)
- ✅ Lafarge et al., "Domain-adversarial neural networks to address the appearance variability of histopathology images", **DLMIA/ML-CDS 2017 (MICCAI workshop)** — early marginal DANN for stain variability in pathology, cited as the adversarial-alignment precedent by StructMIL (ref. 15) — [Source](https://www.nature.com/articles/s41746-025-02289-4).
- ✅ StructMIL's own DG module "unifies contrastive alignment and adversarial domain confusion" but the article text describes *domain* confusion, not explicitly class-conditional discrimination — [Source](https://www.nature.com/articles/s41746-025-02289-4). Whether its adversarial head is class-conditional is unresolved from the abstract/intro (needs full-text check).
- ✅ In-domain TCGA-NSCLC-style cohorts are typically class-balanced *within* each institution (cf. project context), which attenuates — but does not remove — the Zhao label-shift objection for marginal adversaries.

### Inferences
- G3 is well-motivated: the proposal's λ2 L_inv should be implemented class-conditionally (per-class GRL heads, or conditional MMD/contrastive positives restricted to same-class cross-site pairs), with a marginal-adversary ablation to demonstrate the failure mode.
- The student's site-preserved CV folds are exactly the supervision a conditional adversary needs (site labels per slide are known at train time).

### Gaps
- No pathology-MIL paper using an explicitly *class-conditional* adversary was confirmed in this session; Lafarge 2017 is marginal. This may be a genuine secondary gap or just an unsearched corner — flag for the report, do not claim "first".
- CDANN/Zhao/Howard links are canonical IDs not re-fetched live in this session.

## 3. Model selection without target data (G5: choosing λ)

### Takeaway
The DG literature standard (Gulrajani & Lopez-Paz) selects on *source-domain* validation (training-domain val / leave-one-domain-out) — never on the target; "accuracy-on-the-line" style proxies exist but transfer to the λ-selection problem only heuristically, which is precisely what the proposal's synthetic-inconsistency check (Spearman vs real Inc on SCORPION) is designed to test.

### Cited Findings
- ⚠️ Gulrajani & Lopez-Paz, "In Search of Lost Domain Generalization", **ICLR 2021** — ERM with careful model selection is a strong baseline; recommended practice is training-domain validation split or leave-one-domain-out CV, with test-domain-based selection explicitly disallowed: [arXiv:2007.01434](https://arxiv.org/abs/2007.01434). (Also corroborated: cited as the ERM reference, ref. 21, in the live-verified StructMIL article.)
- ⚠️ Miller et al., "Accuracy on the Line: on the Performance of Vision Models across Distribution Shift", **ICML 2021** — ID vs OOD accuracy/agreement are linearly correlated for standard models, motivating agreement-based OOD estimation: [arXiv:2107.02803](https://arxiv.org/abs/2107.02803).
- ⚠️ Baek et al., "Agreement-on-the-Line: Predicting the Performance of Neural Networks under Distribution Shift", **NeurIPS 2022** — extends the line to model *agreement* (no labels needed), the closest existing analogue of a label-free proxy metric: [arXiv:2206.13089](https://arxiv.org/abs/2206.13089).
- ✅ The proposal's selection rule λ* = argmax Perf_val − k·Inc_val mirrors a published precedent: Henriksen-style tuning with "c-index − 0.627·Inc on a multi-scanner tuning set" (per project context 00_context.md §6–7; Henriksen reference itself is another researcher's scope).

### Inferences
- The defensible protocol for the student: (a) select λ by source-domain validation (leave-one-institution-out within the 120-slide dev set, per Gulrajani); (b) use synthetic-view inconsistency Inc_synth only as a *diagnostic* whose rank-correlation with real inconsistency is measured on public twin data (SCORPION), exactly as the proposal's stage-3 plans (Spearman check). This keeps the target (held-out test) untouched.
- Agreement-on-the-Line suggests a concrete extra baseline: measure *prediction agreement* between the two synthetic views as a function of λ and test whether agreement-rank predicts OOD-AUC-rank — cheap, label-free, publishable as a negative or positive result.

### Gaps
- No paper was found that selects a *consistency-loss weight* λ via synthetic views; the Inc_synth→real-Inc rank-correlation experiment appears novel as formulated.
- Miller/Baek links are canonical IDs not re-fetched live.

## 4. Attention / explanation consistency (G2)

### Takeaway
Attention/saliency consistency under augmentation is established in general vision, and entropic-OT/Sinkhorn machinery is mature — but no pathology-MIL use of attention-distribution alignment (the proposal's L_att) was confirmed, supporting G2 as a real gap.

### Cited Findings
- ❌ "Guo et al., CVPR 2019, visual attention consistency": **could not verify** — no matching record retrieved; do not cite this reference as given.
- ⚠️ Cuturi, "Sinkhorn Distances: Lightspeed Computation of Optimal Transport", **NeurIPS 2013** — entropic regularisation of OT, the algorithm underlying any Sinkhorn L_att: [arXiv:1306.0895](https://arxiv.org/abs/1306.0895).
- ⚠️ Feydy et al., "Interpolating between Optimal Transport and MMD using Sinkhorn Divergences", **AISTATS 2019** (+ GeomLoss library, [kernel-operations.io/geomloss](https://www.kernel-operations.io/geomloss/)) — debiased, differentiable Sinkhorn divergences suitable as a loss: [arXiv:1810.08278](https://arxiv.org/abs/1810.08278).
- ✅ StructMIL reports an "attention stability evolution" analysis (locks onto tumour ROI by epoch ~10 vs 50+ for CLAM-SB) and boundary-entropy maps, but these are *diagnostics*, not a consistency *loss* — [Source](https://www.nature.com/articles/s41746-025-02289-4). No L_att-style objective in the verified components (GNN + prototype pooling + contrastive/adversarial/consistency DG).

### Inferences
- The proposal's L_att (entropic OT between attention distributions over patch coordinates across synthetic views) has clean mathematical footing (Cuturi/Feydy) and no verified pathology-MIL prior — G2 stands.
- Practical note for the student: Sinkhorn on ~1–5k patches/slide is feasible in feature space with KeOps/GeomLoss-style online kernels; full N×N cost matrices per slide per step are the cost risk to budget for.

### Gaps
- Whether *any* pathology MIL paper enforces saliency/attention consistency across augmentations is unconfirmed (likely none; needs a dedicated sweep, not done here).

## 5. Test-time and normalisation extensions (H1/H2/H4, TTA merging)

### Takeaway
Le et al. 2026 is verified and directly relevant (TTA-guided merging on TCGA cohorts), but it is about continual-learning model merging, not single-model test-time calibration — and test-time adaptation under label shift is a known hazard, which constrains the H1/H2 extensions to strictly label-free, per-slide normalisation designs.

### Cited Findings
- ✅ Le, Bui, Nguyen & Nguyen, "Continual Model Merging with Test-Time Adaptation for Whole-Slide Image Analysis", **arXiv:2607.04755 (6 Jul 2026)** — benchmark of TTA-guided model merging mapped to rehearsal-free continual WSI classification; six TCGA cancer-subtyping cohorts, CLASS-IL/TASK-IL, in-domain and OOD eval; TTA merging gives strong task-specific performance and retention without storing WSIs, but remains sensitive to task order and to adaptation-vs-retention trade-off — [Source](https://arxiv.org/abs/2607.04755).
- ⚠️ Perez et al., "FiLM: Visual Reasoning with a General Conditioning Layer", **AAAI 2018** — feature-wise affine conditioning, the mechanism behind any scanner-embedding-conditioned (H2) modulation: [arXiv:1709.07871](https://arxiv.org/abs/1709.07871).
- ⚠️ Gretton et al., "Measuring Statistical Dependence with Hilbert-Schmidt Norms", **ALT 2005** (JMLR 2007 journal version "A Kernel Statistical Test of Independence") — HSIC independence criterion for a scanner-fingerprint (H2) penalty: [jmlr.org/papers/v8/gretton07a](https://www.jmlr.org/papers/v8/gretton07a.html).
- ✅ StructMIL's stain-perturbation tests show its model "retains diagnostic consistency even under aggressive data augmentations, whereas baselines exhibit significant variance" — [Source](https://www.nature.com/articles/s41746-025-02289-4). Evidence that augmentation-robustness (the flip side of TTA stability) is measurable and differentiating.
- General TTA caveat (no single paper verified this session): entropy-minimisation TTA (TENT-style) is known to collapse under label shift / correlated batches — per-slide, reset-per-sample adaptation is the safe design pattern for H1/H2.

### Inferences
- Cite Le et al. for "TTA on TCGA subtyping cohorts is feasible and helps retention", but distinguish: the proposal's H1/H2 are *per-slide test-time normalisation* (housekeeping-tile statistics, background fingerprint), not model merging — lower risk, no adaptation-state leakage across slides.
- H2 (slide background as scanner fingerprint + HSIC/FiLM) is well-grounded mechanistically: adipose/background tiles carry stain/scanner signal with minimal biology, so whitening/colouring toward housekeeping statistics is a legitimate label-free test-time operation. The risk to name: backgrounds also carry site-specific preparation artefacts that may correlate with label (cf. §2).

### Gaps
- No dedicated "TTA failure under label shift in pathology" paper was verified; the caution rests on general ML knowledge.
- No prior "housekeeping-tissue normalisation" paper was found — likely a genuinely novel micro-contribution, but needs a literature sweep before claiming.
- FiLM/Gretton links are canonical IDs not re-fetched live.

## 6. Context-aware MIL architectures and cross-site evidence (relevance for E4/configs)

### Takeaway
TransMIL and MambaMIL are verified as the context-aware backbones in the student's codebase; StructMIL adds fresh evidence that *structural* context (graphs/prototypes) specifically improves cross-site stability beyond what scale alone gives.

### Cited Findings
- ⚠️ Shao et al., "TransMIL: Transformer based Correlated Multiple Instance Learning for Whole Slide Image Classification", **NeurIPS 2021 (vol. 34)** — correlated MIL via self-attention + PPEG: [arXiv:2106.00908](https://arxiv.org/abs/2106.00908). (Corroborated: cited as ref. 6 in the live-verified StructMIL article.)
- ⚠️ Yang et al., "MambaMIL: Enhancing Long Sequence Modeling with Sequence Reordering in Computational Pathology", **MICCAI 2024** — bidirectional Mamba over reordered patch sequences: [arXiv:2403.15595](https://arxiv.org/abs/2403.15595).
- ✅ StructMIL (graph + prototype context) vs Transformer context: StructMIL beats HIPT/CHIEF on OOD (Radboud Kappa 0.886, Δ=0.046; Camelyon cross-centre Δ=0.032) and its ablation attributes the largest OOD jump (+0.127 Kappa) to the structure-aware GNN encoder — [Source](https://www.nature.com/articles/s41746-025-02289-4).
- ✅ The student's signed CV numbers (TransMIL 0.842 [0.757, 0.927]; MambaMIL 0.842 [0.766, 0.917]) are consistent with context-aware models performing comparably on the TCGA-NSCLC dev set; no cross-site robustness claim for TransMIL/MambaMIL themselves was verified here.

### Inferences
- For E4 (FM dependence) and the December presentation: position TransMIL/MambaMIL as the *context axes* and StructMIL-style graph/prototype structure as the cited reason context helps OOD — the student's Hilbert-order Mamba vs TransMIL comparison is a legitimate small-scale analogue.
- Do not claim TransMIL/MambaMIL are "robust across sites" without a leave-one-centre experiment; the verified cross-site numbers belong to StructMIL.

### Gaps
- TransMIL/MambaMIL links are canonical IDs not re-fetched live; MambaMIL's arXiv ID is medium-confidence — re-verify before camera-ready citation.
- No head-to-head cross-site comparison of TransMIL vs MambaMIL vs graph-MIL was found.
