# Downstream consistency regularisation & feature-space augmentation/generators (incl. novelty check)

## Q1 — Henriksen, Skrede et al. verification (arXiv 2602.22347)

### Takeaway
Paper exists and all load-bearing claims check out: 27,042 WSIs / 6,155 patients, 8 FMs, InfoNCE instance-level + MSE output-level losses, per-FM λ tuned with score c-index − 0.627·Inc on a multi-scanner tuning set; Virchow2 LNM prose numbers are AUC 0.63→0.73 (proposal says 0.64 — minor discrepancy, likely rounding/table precision), inconsistency 0.22→0.08. Without paired scans they rely on heavy synthetic distortion (DENEB) and only *hypothesise* synthetic variants could work.

### Cited Findings
- Title/authors/venue: "Enabling clinical use of foundation models for computational pathology", Henriksen, Skrede et al., arXiv:2602.22347 (v1 25 Feb 2026, v2 12 May 2026), CC BY-NC-ND 4.0 — [abs](https://arxiv.org/abs/2602.22347), [full HTML](https://arxiv.org/html/2602.22347v2).
- Scale: "27,042 whole-slide images from 6,155 patients … systematic tuning of about 350,000 models" — [full text (Abstract/Intro)](https://arxiv.org/html/2602.22347v2).
- 8 FMs: H-Optimus-0, H-Optimus-1, Hibou-L, Phikon-v2, Prov-GigaPath, UNI, UNI2, Virchow2 — [full text (Results)](https://arxiv.org/html/2602.22347v2).
- Losses: "a contrastive loss on tile-level embeddings, based on InfoNCE, that pulls together features of the same physical area imaged on different scanners while pushing apart features from different patients, and a mean squared error loss on the prediction scores" — [full text (Results)](https://arxiv.org/html/2602.22347v2). Details: "modified InfoNCE … on the tile-level embeddings taken from the final layer of the encoder", InfoNCE temperature 0.1, 5 negative samples, InfoNCE loss weight range 0–1000 — [full text (Methods)](https://arxiv.org/html/2602.22347v2).
- Virchow2 LNM replication: "largest change in average AUC, improving from 0.63 without robustness loss to 0.73 with robustness loss …, inconsistency decreases from 0.22 to 0.08 and classification agreement increases from 80% to 97%" — [full text (Results §Replication)](https://arxiv.org/html/2602.22347v2).
- Model selection: "weight for each foundation model by optimising a score combining inconsistency and c-index in the tuning dataset", "Throughout, we use k=0.627, which was found in internal experiments to balance the 5 to 95 percentile ranges of the c-index values", tuning on the QUASAR 2 multi-scanner cohort — [full text (Results/Methods)](https://arxiv.org/html/2602.22347v2). Per-FM optimal weights (survival): 40, 25, 40, 125, 150, 20, 30, 100 for Phikon-v2, Hibou-L, UNI, Prov-GigaPath, Virchow2, H-Optimus-0, H-Optimus-1, UNI2; LNM: 25, 7.5, 100, 40, 150, 75, 125, 75 — [full text](https://arxiv.org/html/2602.22347v2).
- Ablation embedding-vs-score: embedding loss alone gives "modest and variable benefits … relative improvement ranging from 2% to 105%" on inconsistency; score loss alone "168% to 265%"; combined gives most consistent overall improvement — [full text (Results §Impact)](https://arxiv.org/html/2602.22347v2).
- No-paired-scans fallback: Discussion — "We further hypothesise that synthetically generating a variant of each WSI … will be sufficient to increase robustness, although likely not to the same extent as leveraging the natural variation present in multiple real WSIs" — [full text (Discussion)](https://arxiv.org/html/2602.22347v2). DENEB cohort: "only one WSI was available for each slide and an artificial second WSI was created for each slide by applying heavy random distortion" — [full text (Methods/DENEB)](https://arxiv.org/html/2602.22347v2). Feature-extraction augmentation: HSV-space hue shift Δh with modulo, contrast adjustment, per-pixel additive noise ηp — [full text (Methods §Augmentation)](https://arxiv.org/html/2602.22347v2).
- Related-work positioning inside the paper: Carloni et al. "applied this at the embedding level using a contrastive loss", Ryu et al. "combined style-based augmentation with a prediction-level consistency loss for paired tiles in a tissue segmentation setting" — [full text (Discussion)](https://arxiv.org/html/2602.22347v2).

### Inferences
- The "0.64→0.73 / 0.182→0.084" figures in the proposal are consistent with the paper's rounded prose (0.63→0.73 / 0.22→0.08); the extra decimal likely comes from Extended Data Table 4.
- Score-level consistency carries almost all the robustness gain; the proposal's L_inst-only ablations should be expected to be weak — matches its E1/E2 design (generator must beat affine before L_cons matters).
- The paper explicitly leaves the synthetic-view hypothesis untested, which is exactly the student's central gap.

### Gaps
- 3-decimal figures (0.64, 0.182→0.084) not directly re-extracted from Extended Data Table 4 (HTML tables render means±SD per loss setting; prose rounds to 2 dp). Treat as consistent-but-unreconciled.
- No code-availability statement captured (Methods has a "Code availability" section — not read).

## Q2 — ScanGen, SCORPION + SimCons

### Takeaway
Both verified. ScanGen (MedAGI 2025 workshop @ MICCAI, oral) is a paired-specimen contrastive projector loss for MIL (EGFR/lung) with large CoV drops and small AUC gains. SCORPION (UNSURE 2025 workshop @ MICCAI) is 480 samples × 5 scanners = 2,400 aligned patches with a paired-consistency protocol; SimCons = style augmentation + prediction consistency loss (Dice, segmentation task — not MIL), λ≈0.3–0.5 with mode-collapse degradation above that.

### Cited Findings
- ScanGen: Carloni et al., "Pathology Foundation Models are Scanner Sensitive: Benchmark and Mitigation with Contrastive ScanGen Loss", arXiv:2507.22092, accepted Oral at MedAGI 2025 workshop at MICCAI — [abs](https://arxiv.org/abs/2507.22092), [full HTML](https://arxiv.org/html/2507.22092v1).
- ScanGen data: 323 specimens (EGFR PCR/NGS), 6 scanners @40× (Leica AT2, Leica GT450, Hamamatsu S360MD, 3DHistech P1000, Philips UFS B300, Roche DP200) + GT450 @20× = 2,261 WSIs; splits 54 train / 45 val / 224 held-out test — [full text §3.1](https://arxiv.org/html/2507.22092v1).
- ScanGen loss: L = (1−α)·d(h(x_m^s1),h(x_m^s2))² [attract, cosine distance] + α·max(0, r−d(h(x_m^s1),h(x_n^s1)))² [repel]; α≈0.12–0.21, r≈0.9–1.1, λ≈0.5–1.0; 3-layer MLP projector before GAP/AB-MIL/DS-MIL/SlotMIL — [full text §2.2–2.3](https://arxiv.org/html/2507.22092v1).
- ScanGen results (held-out): e.g. Phikon CoV 0.389→0.121 (−68.9%), AUC 0.738→0.768; H-Optimus-0 AUC 0.821→0.835, CoV 0.324→0.215; GigaPath barely moves (CoV −8%); 3 training scanners already give +27% generalisation; monotonic gain to 5 scanners — [full text §3.2–3.3](https://arxiv.org/html/2507.22092v1).
- SCORPION: Ryu et al., "SCORPION: Addressing Scanner-Induced Variability in Histopathology", arXiv:2507.20907 (v2 18 Sep 2025), accepted UNSURE 2025 workshop at MICCAI — [abs](https://arxiv.org/abs/2507.20907), [full HTML](https://arxiv.org/html/2507.20907v2).
- SCORPION data: 48 H&E slides × 10 regions × 5 scanners (AT2, GT450, DP200, P1000, B300; ORB+affine registration, 1024² px ≈ 800 µm) = 480 samples / 2,400 patches; public at doi:10.5281/zenodo.16517924 — [full text §2.1 + abstract](https://arxiv.org/html/2507.20907v2); DOI record: [Zenodo](https://doi.org/10.5281/zenodo.16517924).
- SCORPION protocol: 10 scanner-pair consistency scores (avg + min), proposed because CAMELYON17/MIDOG-style DG evals "do not assess whether the model produces consistent outputs when only the scanner changes" — [full text §2.3](https://arxiv.org/html/2507.20907v2).
- SimCons: L_total = L_supervised + λ·L_consistency(F(x), F(SA(x))); SAs tested: ColorJitter, RandStainNA, FDA; backbone DeepLabV3+/ResNet34, Dice for both losses, tissue segmentation on internal HTS set — [full text §3–4](https://arxiv.org/html/2507.20907v2). λ trade-off: consistency rises with λ, primary task improves until λ≈0.3 then degrades ("mode collapse … trivial but consistent prediction"); optimal range 0.3–0.5 — [full text §4.3](https://arxiv.org/html/2507.20907v2).

### Inferences
- ScanGen is an embedding-level method of exactly the kind Henriksen found weak alone — consistent with its modest AUC gains; the proposal's multi-level loss (inst+att+out) is positioned as the fix, with Henriksen's ablation as evidence.
- SCORPION's paired design + avg/min protocol directly supports proposal E2 (pseudo-bag Inc_real) and the "same tissue, scanner varies" evaluation logic; but SimCons evidence is segmentation-only, so MIL transfer is an extrapolation.

### Gaps
- ScanGen is a workshop paper (MedAGI@MICCAI), not main-track; SCORPION is a workshop paper (UNSURE@MICCAI). Cite venue precisely.
- SCORPION scanners overlap the student's likely test beds (AT2/GT450/P1000/B300) — leakage/disjointness planning (proposal §10) must treat SCORPION-trained generators accordingly.

## Q3 — HistAug, AugDiff, MixUp-MIL, FEATMAP, EXPOSE, ComBat

### Takeaway
All verified. HistAug (ICCV 2025, code out) is the architectural template for Direction A (chunked-token cross-attention generator, recon+identity loss, cosine ~80 UNI/~90 CONCH, WSI-wise consistency matters, 300× faster than AugDiff). FEATMAP (bioRxiv Jul 2026) is the paired-affine post-hoc corrector — but an Oct 2026 paired study found ridge affine maps do NOT transfer to PLISM, a direct caution for Direction A generalisation claims. EXPOSE (Aug 2026) is SAE-masking post-hoc, no generator. LSA (Mar 2025, found via search) trains a "Stain Transformer" stain-style mapper — the single closest prior to Direction A.

### Cited Findings
- HistAug: Boutaj et al., "Controllable Latent Space Augmentation for Digital Pathology", arXiv:2508.14588, accepted ICCV 2025; code at [github.com/MICS-Lab/HistAug](https://github.com/MICS-Lab/HistAug) — [abs](https://arxiv.org/abs/2508.14588), [full HTML](https://arxiv.org/html/2508.14588v1), [ICCV paper PDF](https://openaccess.thecvf.com/content/ICCV2025/papers/Boutaj_Controllable_Latent_Space_Augmentation_for_Digital_Pathology_ICCV_2025_paper.pdf).
- HistAug architecture/loss: patch embedding split into C chunk tokens + sinusoidal PE; per-transform linear projections φ_Tk of parameters αk; L transformer blocks of cross-attention (chunks query, transform tokens key/value); MLP head; loss = reconstruction ‖ρ(z,·)−E(τ(x))‖² + λ_id·identity term — [full text §3.2–3.3](https://arxiv.org/html/2508.14588v1).
- HistAug fidelity: cosine(generated, true augmented) ~81 UNI / ~90 CONCH @10×, ~75/~88 @20× (train @10× only), incl. unseen organs (LUAD/UCEC/KIRC); FM invariance cosine only ~11–15 UNI / ~20–33 CONCH — [full text §5.1/Table 1](https://arxiv.org/html/2508.14588v1).
- HistAug MIL: WSI-wise (uniform) augmentation ≥ instance-wise; ablation confirms learned > noise and WSI-uniformity matters; 1M patches <10 s, ~300× faster than AugDiff, far less memory (AugDiff saturates 32 GB @11k patches); AugDiff 100%-data run ≈ 60+ GPU-h/fold — [full text §5.2–5.3](https://arxiv.org/html/2508.14588v1).
- AugDiff: Shao et al., "AugDiff: Diffusion based Feature Augmentation for MIL in WSI", arXiv:2303.06371 (2023 preprint, no venue on arXiv page) — [abs](https://arxiv.org/abs/2303.06371). First diffusion model into MIL feature augmentation; tested 3 cancers × 2 extractors × 3 MIL — [abs](https://arxiv.org/abs/2303.06371).
- MixUp-MIL: Gadermayr et al., "MixUp-MIL: A Study on Linear & Multilinear Interpolation-Based Data Augmentation for WSI Classification", arXiv:2311.03052; 10 dataset configs × 2 extractors × stain-norm × 2 MIL; "extraordinarily high variability in the effect of the method"; code: [gitlab.com/mgadermayr/mixupmil](https://gitlab.com/mgadermayr/mixupmil) — [abs](https://arxiv.org/abs/2311.03052).
- FEATMAP: "Feature Embedding Affine Transformations for … (FEATMAP): Targeted Correction of Acquisition Signatures Harmonizes Medical Foundation Model Embeddings", bioRxiv 2026.07.02.736184 (MDC Berlin); single global affine Z·W+b per FM fit by OLS on paired data (biology fixed, acquisition varies), closed-form, composable across conditions/domains; validated on PLISM subset (~10.6k matched pairs, 3 routine-H&E-like stains, 2 overlapping scanners) — [bioRxiv full text](https://www.biorxiv.org/content/10.64898/2026.07.02.736184v1.full) + [MDC record](https://www.mdc-berlin.de/research/publications/featmap-targeted-correction-acquisition-signatures-harmonize).
- FEATMAP transfer caveat: Lee et al., PanNormal (103 slides / 37 tissue types / 6 scanners, 95,780 matched locations), bioRxiv Oct 2026: "Fitted … paired affine map with ridge regularization, as in FEATMAP … also … ComBat with the target scanner as reference batch … [affine] gave the largest gains within PanNormal … However … ridge maps did not transfer to PLISM" — [bioRxiv](https://www.biorxiv.org/content/10.64898/2026.10.07.757122v1).
- EXPOSE: Witte et al., "EXPOSE: Explainable and Domain-Robust Embeddings from Pathology VFMs using Sparse Autoencoders", arXiv:2608.28191; SAE bottleneck + linear probe to find domain latents, mask them pre-relapse-prediction, no backbone retraining; prostate cancer multi-domain; Domain Robustness Index (DoRI); code: [github.com/imsb-uke/expose](https://github.com/imsb-uke/expose) — [abs](https://arxiv.org/abs/2608.28191).
- ComBat for embeddings: Johnson et al. 2007 batch-effect method, applied in the PanNormal study as feature-level baseline ("ComBat with the target scanner as reference batch") — [bioRxiv](https://www.biorxiv.org/content/10.64898/2026.10.07.757122v1); original: [doi:10.1093/biostatistics/kxj037](https://doi.org/10.1093/biostatistics/kxj037); implementation: [sva (Bioconductor)](https://bioconductor.org/packages/sva).
- LSA (closest Direction-A prior, via search): "LSA: Latent Style Augmentation Towards Stain-Agnostic Cervical Cancer Screening", arXiv:2503.06563: WSI-level WSAug stain augmentation → train "Stain Transformer" (MoE style mapper) with L1 to target-style WSI features; MAE UNI 1.01→0.4478, GigaPath 0.71→0.3142, H-optimus 0.59→0.2619; train-on-single-scanner, test cross-scanner — [HTML](https://arxiv.org/html/2503.06563v1).

### Inferences
- Direction A = HistAug-style architecture + LSA-style stain/scanner-conditioned mapping + FEATMAP-style paired supervision, repurposed from augmentation/correction to *consistency training*. Each half exists; the combination with multi-level MIL consistency appears new (see novelty section).
- The PanNormal non-transfer result is the strongest evidence against "train G on PLISM/SCORPION, deploy anywhere": the proposal's scanner-disjoint evaluation (§10/E3) is not optional, it is the experiment the literature demands.
- E1's "G must beat global affine" bar is exactly the FEATMAP-vs-identity/mean baseline comparison; FEATMAP gives the closed-form OLS reference implementation.

### Gaps
- FEATMAP author list not captured (MDC Berlin group); cite as bioRxiv 2026.07.02.736184 until confirmed.
- Whether LSA was published beyond arXiv (venue) not checked; treat as preprint.
- fmMAP (Nguyen 2026, PMLR, site-bias removal from FMs, stain-norm + UMAP transform) surfaced in search but not read — possible additional post-hoc baseline; [PDF](https://raw.githubusercontent.com/mlresearch/v316/main/assets/nguyen26a/nguyen26a.pdf).

## Q4 — NOVELTY CHECK (a) paired-data feature-space shift generator + consistency MIL; (b) attention-distribution consistency across views; (c) synthetic-inconsistency proxy for λ

### Takeaway
(a) Closest prior is LSA's Stain Transformer (synthetic WSAug pairs, single-level augmentation, no consistency loss, no unseen-scanner conditioning) — the proposal's *paired-real-data conditional generator used to drive multi-level consistency losses* looks novel, with FEATMAP/ScanGen/HistAug covering only parts. (b) No cross-view attention-distribution consistency in MIL found; closest is ASMIL (ICLR 2026, KL anchor-vs-online temporal stabilisation) and continual-learning AKD — different problem. (c) No synthetic-inconsistency proxy for λ found; everyone tunes λ on labelled or paired validation (Henriksen QUASAR-2, SimCons HTS-val, ScanGen val split).

### Cited Findings
- (a) LSA trains its mapper on *synthetic* WSAug stain pairs with L1 to the target style and uses it for augmentation only — no contrastive/consistency loss, no conditioning embedding for unseen scanners — [HTML](https://arxiv.org/html/2503.06563v1). FEATMAP learns from *real* paired data but is post-hoc correction (no MIL training, no generator — one OLS affine) — [bioRxiv](https://www.biorxiv.org/content/10.64898/2026.07.02.736184v1.full). ScanGen uses real paired data for a contrastive loss but learns no transfer operator (no G_ω, no synthesis) — [HTML](https://arxiv.org/html/2507.22092v1). HistAug learns a conditional generator but conditioned on *hand-specified* transforms, trained without any paired-scanner data — [HTML](https://arxiv.org/html/2508.14588v1). ContriMix mixes content/attribute with consistency losses but needs no domain labels and no paired data (unpaired synthesis) — [PDF](https://raw.githubusercontent.com/mlresearch/v254/main/assets/nguyen24a/nguyen24a.pdf).
- (a) Real paired multi-scanner resources the proposal builds on are confirmed to exist: SCORPION (2,400 aligned patches, public) — [HTML](https://arxiv.org/html/2507.20907v2); PLISM tile subset (46 tissues, 13 stains, 7 scanners, >3,400 aligned WSI-scanner patches per proposal) — [bioRxiv FEATMAP](https://www.biorxiv.org/content/10.64898/2026.07.02.736184v1.full); canine multi-scanner set (Wilm et al.) cited as SCORPION ref [22] — [HTML](https://arxiv.org/html/2507.20907v2).
- (b) ASMIL (Ye et al., ICLR 2026, arXiv:2603.06658): "encourage the online model to mimic the anchor by minimizing the KL divergence between their attention distributions" + normalised sigmoid + token dropping; up to +6.49% F1 — [HTML](https://arxiv.org/html/2603.06658) + [ICLR page](https://proceedings.iclr.cc/paper_files/paper/2026/hash/dea9b4b6f55ae611c54065d6fc750755-Abstract-Conference.html). This is temporal self-distillation (anchor vs online across epochs), NOT consistency between two acquisition views of the same tissue. Continual-learning MIL uses Attention Knowledge Distillation (AKD) across sessions, same non-cross-view character — [CVPR 2025 paper](https://openaccess.thecvf.com/content/CVPR2025/papers/Li_Advancing_Multiple_Instance_Learning_with_Continual_Learning_for_Whole_Slide_CVPR_2025_paper.pdf). No OT/Sinkhorn/JS-between-views MIL paper surfaced in 2024–2026 searches.
- (c) λ selection everywhere needs held-out signal: Henriksen k=0.627 score on QUASAR-2 tuning — [HTML](https://arxiv.org/html/2602.22347v2); SimCons λ∈[0.3,0.5] picked on HTS validation with primary-task degradation beyond — [HTML](https://arxiv.org/html/2507.20907v2); ScanGen α/r/λ ranges picked on 45-specimen validation — [HTML](https://arxiv.org/html/2507.22092v1). Searched phrasings ("feature-space stain augmentation foundation model", "attention consistency MIL", "scanner translation embedding", "latent augmentation MIL consistency", "synthetic inconsistency proxy") surfaced no target-free λ-selection method.

### Inferences
- Novelty claim (a) should be phrased precisely: "first *conditional* feature-space acquisition-shift generator trained on *real paired* multi-scanner data and used to *drive multi-level consistency losses* in MIL" — LSA is the must-cite differentiator (synthetic pairs, augmentation-only, unconditional on unseen scanners); FEATMAP is the must-beat baseline (E1).
- Novelty claim (b) stands with ASMIL as closest-related (KL on attentions, different axis: time/anchor vs acquisition-view); proposal should cite ASMIL and state the distinction explicitly, since reviewers will surface it.
- Novelty claim (c) stands but is the riskiest: Spearman(synthetic Inc, real Inc) on SCORPION (E3-stage check) is the honest validation; without it the proxy is speculation. SimCons' mode-collapse finding (>0.3 λ hurts primary task) is the failure mode to watch for.
- Compositional generalisation (H4: interpolate condition embeddings to unseen scanners) has no found prior — flag as speculative; PanNormal non-transfer suggests interpolated conditions may silently produce in-distribution styles.

### Gaps
- Search was arXiv/web-search based (no Google Scholar access, no Semantic Scholar API walk); a full SOTA/citation-graph pass could still surface an (a)-competitor, especially 2026 workshop papers. LSA venue/status unchecked.
- "Scanner translation embedding" style generative image-level translators (StainGAN/StainNet/G-SAN) deliberately excluded as image-level; G-SAN (Laplacian-pyramid AdaIN stain augmentation, +15.7% F1 patch classification) noted only via search — [HTML](https://arxiv.org/html/2305.14301v2).
- PLISM primary reference (Ochi et al., Sci Data 11:330, 2024) details taken second-hand via FEATMAP/SCORPION citations; DOI link not verified — verify before citing.

## Q5 — Feature-level style-transfer baselines (WCT, AdaIN, MixStyle, DSU) for bag-level style swap (Direction B)

### Takeaway
MixStyle (ICLR 2021) and DSU (ICLR 2022) are verified with links and are directly portable to Direction B (statistics mixing/uncertainty on bag features); AdaIN link verified via the MixStyle repo; WCT link not verified — flagged.

### Cited Findings
- MixStyle (Zhou et al., ICLR 2021): "probabilistically mixing instance-level feature statistics of training samples across source domains … Mixing styles … results in novel domains being synthesized implicitly"; style = channel mean/std of early CNN layers; α∈{0.1,0.2,0.3} — [arXiv](https://arxiv.org/abs/2104.02008) (id 2104.02008), [OpenReview/ICLR poster](https://iclr.cc/virtual/2021/poster/2738), code: [KaiyangZhou/mixstyle-release](https://github.com/KaiyangZhou/mixstyle-release).
- DSU (Li et al., ICLR 2022): feature statistics modelled as Gaussian with estimated uncertainty, resampled during training; "each feature statistic is no longer a deterministic value, but a probabilistic point"; PACS 79.0→84.1; drop-in module, off at test — [arXiv](https://arxiv.org/html/2202.03958v2), code: [lixiaotong97/DSU](https://github.com/lixiaotong97/DSU).
- AdaIN (Huang & Belongie, ICCV 2017): arbitrary style transfer by aligning channel statistics; referenced as the mechanism under DSU ("implementation … by means of AdaIN") and G-SAN — [arXiv:1703.06868](https://arxiv.org/abs/1703.06868) (link as cited by the MixStyle repo docs: [mixstyle-release](https://github.com/KaiyangZhou/mixstyle-release)).
- CSU (2024, TMLR-family) extends MixStyle/pAdaIN/DSU line by modelling channel correlations; MixStyle 82.8 / DSU 84.1 / CSU 85.2 on PACS — [PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC11230655). Candidate upgrade over DSU for Direction B if correlations matter.

### Inferences
- Direction B (whitening–colouring of slide statistics from housekeeping/background tiles + covariance shrinkage) is MixStyle/pAdaIN logic moved from batch-level CNN statistics to bag-level MIL statistics with a pathology-specific style source; DSU's uncertainty version gives a no-tuning stochastic baseline. All are training-time feature ops with zero FM/WSI cost — matching the proposal's "strong cheap baseline" role.
- Caveat to state in proposal: MixStyle mixes *within-batch* statistics (needs multi-domain batches); slide-statistic swap needs the housekeeping-tissue assumption (H1) to hold or it injects biology — no pathology-MIL precedent found.

### Gaps
- WCT ("Universal Style Transfer via Feature Transforms", Li et al., NIPS 2017, whitening–colouring transform) working link NOT verified — do not cite URL until checked.
- No evidence found of MixStyle/DSU applied to FM-embedding MIL bags in pathology; transfer is plausible but untested (state as such).

## Q6 — Image-level baselines: RandStainNA, HED jitter, Macenko, Vahadane

### Takeaway
RandStainNA verified (MICCAI 2022 + arXiv + MIT code, HED/HSV/LAB + random colour-space). HED jitter / Macenko / Vahadane are standard references with confident-but-unverified DOI links — flagged accordingly.

### Cited Findings
- RandStainNA (Shen et al., MICCAI 2022): unifies stain normalisation + augmentation via random virtual templates from pre-estimated stain-style distributions (6 params: per-channel mean/std), applicable in HED/HSV/LAB with random colour-space selection; CRC classification + nuclei segmentation; code MIT: [github.com/yiqings/RandStainNA](https://github.com/yiqings/RandStainNA) — [arXiv](https://arxiv.org/abs/2206.12694), [MICCAI page](https://conferences.miccai.org/2022/papers/406-Paper1231.html), [Springer](https://link.springer.com/chapter/10.1007/978-3-031-16434-7_21).
- HED jitter: Tellez et al., "Quantifying the effects of data augmentation and stain color normalization in CNNs for computational pathology", MedIA 58:101544 (2019) — H&E-specific channel perturbation used as SA baseline in RandStainNA (SA1) and HistAug transform list — [DOI (verify)](https://doi.org/10.1016/j.media.2019.101544), usage confirmed in [RandStainNA text](https://arxiv.org/html/2206.12694v1) and [HistAug suppl. Table S1](https://openaccess.thecvf.com/content/ICCV2025/supplemental/Boutaj_Controllable_Latent_Space_ICCV_2025_supplemental.pdf).
- Macenko normalisation (ISBI 2009, OD-space stain-vector estimation) and Vahadane (TMI 2016, structure-preserving SN): both standard; Macenko used as inference-time baseline in EXAPath study ("Macenko … not sufficient … collapse remains") — [EXAPath](https://arxiv.org/html/2408.00380v2); both benchmarked in the Oct 2026 PanNormal study alongside Reinhard — [bioRxiv](https://www.biorxiv.org/content/10.64898/2026.10.07.757122v1). DOI links: Macenko [10.1109/ISBI.2009.5193250 (verify)](https://doi.org/10.1109/ISBI.2009.5193250); Vahadane [10.1109/TMI.2016.2529665 (verify)](https://doi.org/10.1109/TMI.2016.2529665).
- Context quotable in proposal: "Input-level normalization fails to eliminate acquisition signatures from embeddings" (FEATMAP) — [bioRxiv](https://www.biorxiv.org/content/10.64898/2026.07.02.736184v1.full); "Stain normalisation does not consistently improve matched-location retrieval" (Meng et al., bioRxiv Oct 2026) — [bioRxiv](https://www.biorxiv.org/content/10.64898/2026.10.13.758918v1).

### Inferences
- Image-level baselines are correctly positioned in the proposal as *controls that prior work already shows to be insufficient* (FEATMAP, EXAPath, PanNormal, Meng et al.) — the "HSV aug + Henriksen loss" ERM config is the honest version of "what you get without paired data".
- RandStainNA belongs in the no-paired-data config list alongside HSV jitter (proposal lists HSV aug; adding RandStainNA strengthens E3).

### Gaps
- Tellez/Macenko/Vahadane DOI links are high-confidence but NOT click-verified in this pass — re-verify before the proposal's reference list is frozen.
- Reinhard (2001) link not collected; trivially available if needed.
