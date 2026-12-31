# Context for all researchers (written by the coordinator; not a research result)

## The user's original proposal (Vietnamese PDF, version 10/2026, summarised)

Title: "Tổng quát hóa xuyên miền cho phân tích ảnh WSI: Nhất quán đa cấp ở tầng downstream không phụ thuộc dữ liệu cặp"
(Cross-domain generalisation for WSI analysis: multi-level downstream consistency without paired data).

1. Motivation: site/lab "fingerprints" (cutting, fixation, staining, scanning) degrade models across sites (Howard 2021).
   Foundation models (FMs) do not remove it: PathoROB found robustness deficits in all 20 FMs; site predictable from FM
   features ~88-98%; linear probe >97% source accuracy on CAMELYON16 after stain normalisation; scanner shift distorts
   embeddings and calibration even when AUC looks stable. 2026 work: robust fine-tuning raised Robustness Index 0.72->0.87
   and aggregate performance +43% (Filiot, Mascaret); downstream consistency loss improved both consistency and accuracy
   over 8 FMs (Henriksen 2026).
2. Standard pipeline: tissue segmentation (CLAM / Otsu / AtlasPatch), tiling, optional stain normalisation/augmentation
   (Reinhard, Macenko, Vahadane, HED jitter, RandStainNA), frozen FM features (UNI, UNI2, Virchow2, H-optimus,
   Prov-GigaPath, CONCH...), MIL (ABMIL, CLAM, TransMIL).
3. Formulation: y = g(sum a_i z_i), z_i = phi(f_theta(T(x_i))), gated attention (Ilse 2018). Image formation
   X^(d) = Gamma_scan ∘ Gamma_stain ∘ Gamma_prep (B); Beer-Lambert OD = C M_d; feature decomposition
   h_i ≈ h_bio + delta_d + eps (scanner shift near-linear translation on PLISM, but invariance formed deep in transformer
   blocks so feature-level fixes are partial). DG objective = task + λc L_cons + adversarial + MMD; target condition is
   Z ⊥ d | y, not Z ⊥ d. Metrics: Robustness Index (de Jong), inconsistency Inc and agreement Agr (Henriksen), ECE.
4. State of the art per layer (image, encoder, post-hoc feature: ComBat/FEATMAP/EXPOSE, downstream: DANN-MIL, ScanGen,
   Henriksen, CATE/FLEX, HistAug, StructMIL; test-time: TTA, TTA-guided model merging Le et al. arXiv 2607.04755).
5. Why downstream: strong evidence, low cost (cached features), FM-agnostic, clear gap, public validation data.
6. Downstream formulation: L = task + λ1 [L_inst(InfoNCE between view a/b of same patch) + L_att (entropic OT /
   Sinkhorn between attention distributions over patch coordinates) + L_out (MSE on logits)] + λ2 L_inv + λ3 L_IB + λ4 R_arch.
   Model selection λ* = argmax Perf_val − k·Inc_val (Henriksen used c-index − 0.627·Inc on a multi-scanner tuning set).
   Map of works per component (DANN-MIL, Adapter+GRL MIDL 2026, StructMIL npj Digit Med 2026, ScanGen, Henriksen,
   SimCons/SCORPION, CATE/FLEX, AugDiff/HistAug, MixUp-MIL, IBMIL/CaMIL).
7. Gaps: G1 paired-data dependence (central); G2 attention-level consistency empty; G3 marginal vs conditional invariance;
   G4 site not treated as confounder in causal MIL; G5 choosing λ without target data; G6 fragmented evaluation, no
   calibration; G7 interaction with robustified FMs.
8. Central gap formalised: real consistency loss needs the same tissue through two acquisition operators (paired scans).
   Problem: approximate the feature-space acquisition transfer operator T_{s->s'} by a learned map T̂; Remark: error of the
   synthetic consistency loss is bounded by L·||ĥ' − h'|| if F is L-Lipschitz (heuristic).
9. Method. Direction A (main): conditional generator G_ω(h, e_s') trained on public twin data (PLISM, SCORPION, canine
   multi-scanner) with loss ||G(h_s, e_s') − h_s'||² + λ_id ||G(h_s, e_s) − h_s||² + λ_cos (1 − cos); source-agnostic;
   HistAug-style cross-attention architecture (chunks of h as tokens, condition as key/value); unseen scanner simulation by
   interpolating/extrapolating condition embeddings. Direction B (strong baseline): bag-level style swap (whitening/
   colouring of slide feature statistics computed on "housekeeping" tiles or background, covariance shrinkage).
   Direction C: mixture. Training: stage 1 train G per FM; stage 2 MIL with consistency losses, e sampled once per WSI,
   same patch indices so no registration; stage 3 choose λ via synthetic inconsistency proxy, check Spearman vs real Inc on
   SCORPION. Comparison with Henriksen 2026 table.
10. Data: PLISM (46 tissue types, 13 stain conditions, 13 devices; WSI-scanner subset >3,400 aligned patches across 91
   stain×scanner combos), SCORPION (480 samples × 5 scanners = 2,400 aligned patches, Zenodo), canine multi-scanner
   (44 samples × 5 scanners), CAMELYON16/17 (5 Dutch centres, 3 scanner types, leave-one-centre-out), TCGA optional.
   Leakage: scanners used for evaluation must be disjoint from those used to train G.
11. Experiments: E1 generator fidelity (Fid = E cos(G(h_s,e_s'), h_s'), Gain normalised vs identity; compare identity,
   mean translation, global affine FEATMAP-style, HistAug; if G not better than affine the rest loses its basis);
   E2 real label-free consistency on SCORPION pseudo-bags (Inc_real, AttAg = 1 − mean JS between attention maps);
   E3 CAMELYON16/17 leave-one-centre-out AUC, ECE, AttAg; E4 FM dependence (Phikon-v2 weak, UNI2/Virchow2 strong,
   Mascaret robust). Configs: ERM ABMIL; HSV aug + Henriksen loss; HistAug + Henriksen loss; style swap; Adapter+GRL;
   G_ω; G_ω + L_att. RQ1 generator vs augmentation (E1); RQ2 synthetic-view consistency reduces real inconsistency (E2);
   RQ3 performance + calibration on unseen centres vs no-paired-data baselines (E3, E4).
12. Contributions: formalise the gap as operator approximation with bound; learned shift generator enabling multi-level
   consistency on any cohort; label-free consistency protocol and target-free λ selection. Scope: scanner and stain only.
13. Risks table. 14. Extensions: H1 housekeeping-tissue normalisation at test time; H2 slide background as scanner
   fingerprint (HSIC/FiLM); H4 compositional generalisation on PLISM grid; D3 conditional invariance / site backdoor.
15. Original timeline 14-16 weeks.

Original reference list (to verify): [1] Howard et al. Nat Commun 12:4423 2021; [2] Kömen et al. PathoROB Nat Commun 2026
arXiv:2507.17845; [3] Kömen et al. arXiv:2411.05489; [4] de Jong, Marcus, Teuwen arXiv:2501.18055; [5] Thiringer et al.
arXiv:2601.04163; [6] Filiot et al. Robustifying pathology FMs via fine-tuning arXiv:2607.22861 (Mascaret);
[7] Henriksen, Skrede et al. Enabling clinical use of FMs in histopathology arXiv:2602.22347; [8] Carloni et al. ScanGen
arXiv:2507.22092; [9] Ryu et al. SCORPION arXiv:2507.20907, data doi:10.5281/zenodo.16517924; [10] Ochi et al. PLISM
Sci Data 11:330 2024; [11] Schönpflug et al. arXiv:2603.12886; [12] Wilm et al. canine multi-scanner arXiv:2301.04423;
[13] Boutaj et al. HistAug arXiv:2508.14588; [14] Shao et al. AugDiff arXiv:2303.06371; [15] Gadermayr MixUp-MIL
arXiv:2311.03052; [16] FEATMAP bioRxiv 2026; [17] EXPOSE arXiv:2608.28191; [18] M. Zhang MIDL PMLR 315 2026 adversarial
feature disentanglement; [19] Yu et al. StructMIL npj Digit Med 9:114 2026; [20] Hashimoto et al. CVPR 2020;
[21] CATE NeurIPS 2024; [22] Huang et al. FLEX Nat Commun 16:11485 2025; [23] Lin et al. IBMIL CVPR 2023; [24] Chen et al.
CaMIL AAAI 2024; [25] Le, Bui, Nguyen, Nguyen arXiv:2607.04755; [26] frozen hematology FMs under acquisition shift
arXiv:2608.25148; [27] Zamanitajeddin et al. DG benchmark arXiv:2409.17063; [28] Lu et al. CLAM Nat BME 2021;
[29] AtlasPatch arXiv:2602.03998; [30] Ilse et al. ICML 2018.

## Project constraints (the student's existing repo and resources)

- Today is 2026-11-26. Presentation of the proposal (with preliminary results) at the end of December 2026 (~5 weeks).
- Existing assets: TCGA-NSCLC LUAD vs LUSC cohort, 150 patients from many institutions (120 development slides from 23
  institutions in site-preserved 5x3 CV; 30-slide site-disjoint held-out test from 5 institutions, already opened once).
  Cohort was drawn class-balanced within each institution. Phikon-v2 (Owkin, ViT-L, pretrained on PANCAN-XL incl. ~29.5k
  TCGA slides, non-commercial licence) features extracted on Kaggle (T4 x2, ~30 GPU-h/week per account). Shared
  context-MIL code: projection, mixer (identity / TransMIL / bidirectional Mamba on Hilbert order), class-specific gated
  attention head, grid coordinates stored per patch. Signed CV results (ROC-AUC, 15 units): TransMIL 0.842
  [0.757, 0.927], MambaMIL 0.842 [0.766, 0.917]; older deployed V4 (ImageNet ConvNeXtV2+Swin fusion) CV 0.824, held-out
  0.827 [0.653, 0.960]. Stats tooling: Nadeau–Bengio corrected repeated-CV t, Holm, ECE/temperature scaling.
- Local GPU 4 GB only; no sudo. Gated models (UNI/UNI2/Virchow2/CONCH) need access approval.
- The user wants every proposed improvement direction backed by a paper with a working link.
